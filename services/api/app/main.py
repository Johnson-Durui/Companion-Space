from __future__ import annotations

import asyncio
import logging
import mimetypes
import re
from contextlib import asynccontextmanager
from functools import lru_cache
from pathlib import Path

from fastapi import APIRouter, FastAPI, Request
from fastapi.routing import APIRoute
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException
from starlette.routing import Match

from app.api.deps import GatewayFactory, ServiceContainer, build_container, get_container
from app.api.v2 import router as v2_router
from app.core.config import Settings, get_settings
from app.core.errors import ResourceNotFoundError
from app.core.logging import configure_logging
from app.core.browser_protection import BrowserProtection
from app.core.local_peers import LocalPeers, local_peers
from app.core.tracing import trace_id_middleware
from app.llm.gateway import LLMGateway
from app.providers.antigravity_acp import aclose_all_acp_clients
from app.providers.codex_app_server import aclose_all_codex_clients
from app.providers.copilot_cli import aclose_all_copilot_clients
from app.providers.errors import ProviderError, provider_error_payload, provider_error_status
from app.services.repository import CharacterInUseError
from app.services.vault import (
    InvalidVaultPasswordError,
    VaultAlreadyInitializedError,
    VaultDependencyError,
    VaultError,
    VaultLockedError,
    VaultNotInitializedError,
    VaultPayloadError,
    VaultStateError,
)
from app.version import APP_ID, VERSION

_LOG = logging.getLogger(__name__)
_HTTP_CODES = {400: "invalid_request", 401: "unauthorized", 403: "forbidden", 404: "not_found",
               405: "method_not_allowed", 409: "conflict", 413: "payload_too_large", 415: "unsupported_media"}
_VAULT_ERRORS = {
    VaultAlreadyInitializedError: (409, "vault_already_initialized", "Vault already initialized"),
    VaultNotInitializedError: (409, "vault_not_initialized", "Vault is not initialized"),
    InvalidVaultPasswordError: (401, "vault_invalid_password", "Invalid vault password"),
    VaultLockedError: (423, "vault_locked", "Vault is locked"),
    VaultPayloadError: (409, "vault_payload_error", "Could not open encrypted credentials"),
    VaultStateError: (409, "vault_invalid_operation", "Check the current credential storage mode and password"),
    VaultDependencyError: (503, "vault_dependency_error", "Credential encryption is unavailable"),
}
_HASHED_ASSET = re.compile(r"^assets/.+-[A-Za-z0-9_-]{8,}\.[^/]+$")
_PWA_ICON_ASSET = re.compile(r"^(?:icons/[^/]+\.(?:png|svg|webp)|apple-touch-icon\.png|favicon\.svg)$")
# Names that Windows opens as a device in every folder, whatever ending follows.
_DEVICE_NAME = re.compile(
    r"(?:con|prn|aux|nul|conin\$|conout\$|(?:com|lpt)[0-9\u00b9\u00b2\u00b3]) *(?:\.|$)", re.IGNORECASE,
)


def _stays_below(path: str) -> bool:
    """Judge a requested path by its text alone.

    Windows signs in to a file server as soon as a path like \\\\host\\share is looked up, so a path that
    names another computer, a drive or a device has to be refused before anything touches the disk.
    """
    return not (
        path.startswith("/")
        or any(mark in path for mark in "\\:\0")
        or any(part == ".." or _DEVICE_NAME.match(part) for part in path.split("/"))
    )


def _error(status: int, code: str, message: str, *, headers=None, **extra) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content={"code": code, "message": message, "detail": message, **extra},
        headers=headers,
    )


async def http_error(_: Request, exc: HTTPException) -> JSONResponse:
    if isinstance(exc.detail, dict) and {"code", "message"} <= exc.detail.keys():
        code, message = exc.detail["code"], exc.detail["message"]
    else:
        code, message = _HTTP_CODES.get(exc.status_code, "request_error"), str(exc.detail)
    return _error(exc.status_code, code, message, headers=exc.headers)


async def validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
    errors = [{"loc": list(item["loc"]), "type": item["type"]} for item in exc.errors()]
    return _error(422, "validation_error", "Request validation failed", errors=errors)


async def provider_error(_: Request, exc: ProviderError) -> JSONResponse:
    payload = provider_error_payload(exc)
    return _error(provider_error_status(exc), payload["code"], payload.get("message") or payload["detail"])


async def vault_error(_: Request, exc: VaultError) -> JSONResponse:
    for kind, details in _VAULT_ERRORS.items():
        if isinstance(exc, kind):
            return _error(*details)
    return _error(400, "vault_error", "Credential operation failed")


async def character_in_use(_: Request, exc: CharacterInUseError) -> JSONResponse:
    return _error(409, "character_in_use", str(exc))


async def invalid_request(request: Request, exc: ValueError) -> JSONResponse:
    if code := getattr(exc, "code", None):
        return _error(getattr(exc, "status_code", 400), code, str(exc), **getattr(exc, "extra", {}))
    # Nobody wrote this text for the reader. It may come from a library and quote paths or what the learner wrote.
    _LOG.warning("%s %s was refused", request.method, request.url.path, exc_info=exc)
    return _error(400, "invalid_request", "The app could not use this request.")


class _WebRoute(APIRoute):
    def matches(self, scope):
        prefix = scope.get("path", "").lstrip("/").split("/", 1)[0]
        if prefix in {"api", "static", "healthz"}:
            return Match.NONE, {}
        return super().matches(scope)


async def missing_resource(_: Request, exc: ResourceNotFoundError) -> JSONResponse:
    return _error(404, getattr(exc, "code", "not_found"), str(exc))


class _AvatarFiles(StaticFiles):
    def get_path(self, scope) -> str:
        if not _stays_below(scope["path"].partition("/static/avatars/")[2]):
            raise HTTPException(404, "Not found")
        return super().get_path(scope)


def _name_file_types() -> None:
    """Python asks the Windows registry, which any program may change. Scripts sent as text leave the page blank."""
    for ending, kind in {
        ".js": "text/javascript", ".mjs": "text/javascript", ".css": "text/css", ".html": "text/html",
        ".json": "application/json", ".webmanifest": "application/manifest+json", ".wasm": "application/wasm",
        ".svg": "image/svg+xml", ".png": "image/png", ".jpg": "image/jpeg", ".webp": "image/webp",
        ".woff": "font/woff", ".woff2": "font/woff2", ".ttf": "font/ttf",
        ".wav": "audio/wav", ".mp3": "audio/mpeg", ".mp4": "video/mp4", ".webm": "video/webm", ".pdf": "application/pdf",
    }.items():
        mimetypes.add_type(kind, ending)


def _serve_web(app: FastAPI, root: Path) -> None:
    _name_file_types()
    avatars = root / "assets/avatars"
    dist = (root / "apps/web/dist").resolve()
    app.mount("/static/avatars", _AvatarFiles(directory=avatars, check_dir=False), name="avatars")

    router = APIRouter(route_class=_WebRoute)

    @router.api_route("/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    def web(path: str):
        if not _stays_below(path):
            raise HTTPException(404, "Not found")
        file = (dist / path).resolve()
        if file.is_relative_to(dist) and file.is_file():
            normalized = path.lstrip("/")
            if normalized == "sw.js":
                return FileResponse(
                    file,
                    media_type="application/javascript",
                    headers={
                        "Cache-Control": "no-cache, no-store, must-revalidate",
                        "Service-Worker-Allowed": "/",
                    },
                )
            if normalized.endswith(".webmanifest"):
                return FileResponse(
                    file,
                    media_type="application/manifest+json",
                    headers={"Cache-Control": "no-cache"},
                )
            if _HASHED_ASSET.fullmatch(normalized):
                cache = "public, max-age=31536000, immutable"
            elif _PWA_ICON_ASSET.fullmatch(normalized):
                cache = "public, max-age=86400"
            else:
                cache = "no-cache"
            return FileResponse(file, headers={"Cache-Control": cache})
        index = (dist / "index.html").resolve()
        if (
            not file.is_relative_to(dist) or not index.is_relative_to(dist) or not index.is_file()
            or path.split("/", 1)[0] == "assets" or Path(path).suffix
        ):
            raise HTTPException(404, "Not found")
        return FileResponse(index, headers={"Cache-Control": "no-cache"})

    app.include_router(router)


def create_app(gateway_factory: GatewayFactory | None = None, *, settings: Settings | None = None) -> FastAPI:
    app_settings = settings or get_settings()
    if gateway_factory is None and settings is None:
        container_factory = get_container
    else:
        @lru_cache
        def container_factory() -> ServiceContainer:
            return build_container(app_settings, gateway_factory or LLMGateway)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        configure_logging()
        container = await asyncio.to_thread(container_factory)
        try:
            await container.jobs.start()
            if container.mobile_access.enabled:
                base_url, pair_pin, _ = container.mobile_access.ensure_startup_pairing_info()
                if base_url and pair_pin:
                    print(
                        f"[Companion Space Mobile LAN] Open {base_url} on your phone | Pairing PIN: {pair_pin} "
                        "(or scan QR in Desktop Settings > Mobile)",
                        flush=True,
                    )
            yield
        finally:
            try:
                await container.aclose()
            finally:
                container_factory.cache_clear()
                # Provider pipes must close on the serving loop before Uvicorn exits it.
                await asyncio.gather(
                    aclose_all_acp_clients(current_loop_only=True),
                    aclose_all_codex_clients(current_loop_only=True),
                    aclose_all_copilot_clients(current_loop_only=True),
                )

    # No help pages: they load scripts of another host into the app. The description itself is at /openapi.json.
    application = FastAPI(title="Companion Space API", version=VERSION, lifespan=lifespan, docs_url=None, redoc_url=None)
    if container_factory is not get_container:
        application.dependency_overrides[get_container] = container_factory

    application.middleware("http")(trace_id_middleware)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=app_settings.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Audio-Sample-Rate", "X-Audio-Channels"],
        allow_credentials=True,
    )
    application.add_middleware(BrowserProtection)
    if peers := local_peers(app_settings.local_peers):
        application.add_middleware(LocalPeers, peers=peers)
    application.add_exception_handler(HTTPException, http_error)
    application.add_exception_handler(RequestValidationError, validation_error)
    application.add_exception_handler(ProviderError, provider_error)
    application.add_exception_handler(VaultError, vault_error)
    application.add_exception_handler(CharacterInUseError, character_in_use)
    application.add_exception_handler(ResourceNotFoundError, missing_resource)
    application.add_exception_handler(ValueError, invalid_request)
    application.include_router(v2_router)

    @application.get("/healthz")
    async def healthz() -> dict[str, bool | str]:
        return {"ok": True, "app": APP_ID, "version": VERSION}

    _serve_web(application, app_settings.repo_root)
    return application


app = create_app()
