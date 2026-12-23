from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import lru_cache
from ipaddress import ip_address
from typing import Any

from fastapi import Depends, Header, HTTPException, Request, status

from app.analysis.course_data import CourseData
from app.analysis.pipeline import AnalysisPipeline
from app.avatar.sidecar_client import SidecarSessionRegistry
from app.core.config import Settings, get_settings
from app.llm.gateway import LLMGateway
from app.services.browser_session import (
    OWNER_COOKIE_NAME,
    SAFE_METHODS,
    is_allowed_browser_origin,
    require_cookie_csrf,
)
from app.services.characters import CharacterService
from app.services.guest_tokens import GuestTokenError, GuestTokenManager
from app.services.jobs import JobRunner
from app.services.mobile_access import MobileAccessService, is_private_lan_ip
from app.services.provider_registry import ProviderRegistryService
from app.services.repository import SQLiteRepository
from app.services.settings_store import get_setting
from app.services.tutor_catalog import TutorCatalog
from app.services.vault import OwnerTokenState, VaultService
from app.voice.sherpa import LocalSpeechRecognizer
from app.teaching.page_desk import PageDesk
from app.teaching.preparation import register_preparation_jobs
from app.teaching.slide_decks import register_deck_jobs

OWNER_SESSION_REQUIRED = "Owner session required"
OWNER_SESSION_INVALID = "Invalid owner session"
VAULT_LOCKED = "Vault is locked"
ROLE_FORBIDDEN = "This session role is not allowed to perform this action"
GUEST_TOKEN_HEADER = "X-Guest-Token"
type GatewayFactory = Callable[[ProviderRegistryService], LLMGateway]


@dataclass(frozen=True)
class SessionPrincipal:
    role: str
    token: str
    session_id: str | None = None
    scope: str | None = None
    room_id: str | None = None


@dataclass
class ServiceContainer:
    settings: Settings
    repository: SQLiteRepository
    vault: VaultService
    analysis: AnalysisPipeline
    characters: CharacterService
    tutors: TutorCatalog
    providers: ProviderRegistryService
    gateway: LLMGateway
    jobs: JobRunner
    pages: PageDesk
    local_stt: LocalSpeechRecognizer
    mobile_access: MobileAccessService
    guest_tokens: GuestTokenManager = field(default_factory=GuestTokenManager)
    sidecars: SidecarSessionRegistry = field(default_factory=SidecarSessionRegistry)
    settings_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    preparing_lessons: set[str] = field(default_factory=set)
    live_lessons: dict[str, Any] = field(default_factory=dict)

    async def aclose(self) -> None:
        self.guest_tokens.close_all()
        try:
            await self.sidecars.close_all()
        finally:
            try:
                await self.jobs.aclose()
            finally:
                try:
                    await self.providers.aclose()
                finally:
                    self.repository.close()

    def close(self) -> None:
        self.guest_tokens.close_all()
        self.providers.close()
        self.repository.close()


def build_container(settings: Settings, gateway_factory: GatewayFactory = LLMGateway) -> ServiceContainer:
    repository = SQLiteRepository(settings)
    repository.stay_open()
    vault = VaultService(settings, repository)
    providers = ProviderRegistryService(repository, vault, offline=settings.offline_mode)
    tutors = TutorCatalog(repository)
    tutors.seed()
    jobs = JobRunner(repository, concurrency=get_setting(repository, "analysis_concurrency", 4))
    gateway = gateway_factory(providers)
    preparing_lessons: set[str] = set()
    course_data = CourseData(repository)
    register_preparation_jobs(jobs, repository, gateway, preparing_lessons)
    register_deck_jobs(jobs, repository, gateway, course_data)
    analysis = AnalysisPipeline(course_data, jobs, gateway)
    return ServiceContainer(
        settings=settings,
        repository=repository,
        vault=vault,
        analysis=analysis,
        characters=CharacterService(repository),
        tutors=tutors,
        providers=providers,
        gateway=gateway,
        jobs=jobs,
        pages=PageDesk(course_data, gateway, jobs, tutors, settings, analysis.mutation_lock),
        local_stt=LocalSpeechRecognizer(settings.model_cache_dir, model_dir=settings.sherpa_stt_dir or None),
        mobile_access=MobileAccessService(settings),
        guest_tokens=GuestTokenManager(),
        preparing_lessons=preparing_lessons,
    )


@lru_cache
def get_container() -> ServiceContainer:
    return build_container(get_settings())


def _is_loopback_host(host: str | None) -> bool:
    if host == "localhost":
        return True
    try:
        return ip_address(host or "").is_loopback
    except ValueError:
        return False


def _require_lan_guest_network(request: Request, container: ServiceContainer) -> str:
    if not container.mobile_access.enabled:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "lan_access_disabled", "message": "LAN mode is not enabled for guest access."},
        )
    try:
        host = request.url.hostname
        port = request.url.port
    except ValueError:
        host, port = None, None
    peer = request.client
    if peer is None or peer.host == "localhost":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "lan_origin_denied", "message": "Guest access is restricted to the local network."},
        )
    peer_ok = _is_loopback_host(peer.host) or is_private_lan_ip(peer.host)
    host_ok = _is_loopback_host(host) or container.mobile_access.is_allowed_lan_request_host(host)
    if not (peer_ok and host_ok):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "lan_origin_denied", "message": "Guest access is restricted to the local network."},
        )
    origin = request.headers.get("origin")
    if origin is not None and not is_allowed_browser_origin(
        origin, request.url.scheme, host, port, container.settings,
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "lan_origin_denied", "message": "Request origin is not allowed."},
        )
    return peer.host


def _bearer_token(authorization: str | None) -> str | None:
    if authorization and authorization.lower().startswith("bearer "):
        return authorization.split(" ", 1)[1].strip() or None
    return None


def _owner_token(request: Request, authorization: str | None, container: ServiceContainer) -> tuple[str | None, bool]:
    bearer = _bearer_token(authorization)
    if bearer is not None:
        return bearer, False
    protected = request.cookies.get(OWNER_COOKIE_NAME)
    return (container.vault.unprotect_browser_token(protected), True) if protected else (None, False)


def _is_valid_role_pattern(role: str) -> bool:
    return role in {"owner", "parent_ro", "guest:*"} or (role.startswith("guest:") and len(role) > len("guest:"))


def _role_matches(actual_role: str, allowed_roles: tuple[str, ...]) -> bool:
    if actual_role in allowed_roles:
        return True
    return actual_role.startswith("guest:") and "guest:*" in allowed_roles


def require_owner(
    request: Request,
    authorization: str | None = Header(default=None),
    x_guest_token: str | None = Header(default=None, alias=GUEST_TOKEN_HEADER),
    container: ServiceContainer = Depends(get_container),
) -> str:
    token, from_cookie = _owner_token(request, authorization, container)
    if not token:
        if x_guest_token and container.guest_tokens.lookup_room_id(x_guest_token) is not None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={"code": "role_forbidden", "message": ROLE_FORBIDDEN},
            )
        detail, code = OWNER_SESSION_REQUIRED, "owner_session_required"
    else:
        owner_state, session = container.vault.resolve_session(token)
        if owner_state is OwnerTokenState.valid and session is not None:
            if session.role != "owner":
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail={"code": "role_forbidden", "message": ROLE_FORBIDDEN},
                )
            if from_cookie:
                require_cookie_csrf(request, container.settings)
            return token
        if owner_state is OwnerTokenState.vault_locked:
            detail, code = VAULT_LOCKED, "vault_locked"
        else:
            candidate_guest = (None if from_cookie else token) or x_guest_token
            if candidate_guest and container.guest_tokens.lookup_room_id(candidate_guest) is not None:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail={"code": "role_forbidden", "message": ROLE_FORBIDDEN},
                )
            detail, code = OWNER_SESSION_INVALID, "owner_session_invalid"
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail={"code": code, "message": detail},
        headers={"WWW-Authenticate": "Bearer"},
    )


require_owner.allowed_roles = ("owner",)  # type: ignore[attr-defined]
require_owner.is_role_guard = True  # type: ignore[attr-defined]


def require_roles(*allowed_roles: str) -> Callable[..., SessionPrincipal]:
    """Return a default-deny FastAPI dependency allowing only the explicitly listed roles."""
    normalized = tuple(dict.fromkeys(allowed_roles))
    for role in normalized:
        if not _is_valid_role_pattern(role):
            raise ValueError(f"Unsupported role specification: {role!r}")
    allows_guest = any(role.startswith("guest:") for role in normalized)

    def _enforce_roles(
        request: Request,
        authorization: str | None = Header(default=None),
        x_guest_token: str | None = Header(default=None, alias=GUEST_TOKEN_HEADER),
        container: ServiceContainer = Depends(get_container),
    ) -> SessionPrincipal:
        if not normalized:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={"code": "role_forbidden", "message": ROLE_FORBIDDEN},
            )

        token, from_cookie = _owner_token(request, authorization, container)
        if token:
            session_state, session = container.vault.resolve_session(token)
            if session_state is OwnerTokenState.valid and session is not None:
                if session.role == "parent_ro" and request.method.upper() not in SAFE_METHODS:
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail={"code": "role_forbidden", "message": "Read-only parent sessions cannot modify data."},
                    )
                if not _role_matches(session.role, normalized):
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail={"code": "role_forbidden", "message": ROLE_FORBIDDEN},
                    )
                if from_cookie:
                    require_cookie_csrf(request, container.settings)
                return SessionPrincipal(
                    role=session.role,
                    token=token,
                    session_id=session.id,
                    scope=session.scope,
                )
            if session_state is OwnerTokenState.vault_locked:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail={"code": "vault_locked", "message": VAULT_LOCKED},
                    headers={"WWW-Authenticate": "Bearer"},
                )

        guest_candidate = x_guest_token or (None if from_cookie else token)
        if guest_candidate:
            matched_room = container.guest_tokens.lookup_room_id(guest_candidate)
            if matched_room is not None:
                if not allows_guest:
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail={"code": "role_forbidden", "message": ROLE_FORBIDDEN},
                    )
                client_id = _require_lan_guest_network(request, container)
                try:
                    guest = container.guest_tokens.validate_token(
                        guest_candidate,
                        client_id=client_id,
                    )
                except GuestTokenError as exc:
                    raise HTTPException(
                        status_code=exc.status_code,
                        detail={"code": exc.code, "message": str(exc)},
                    ) from None
                if not _role_matches(guest.role, normalized):
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail={"code": "role_forbidden", "message": ROLE_FORBIDDEN},
                    )
                return SessionPrincipal(
                    role=guest.role,
                    token=guest_candidate,
                    session_id=guest.guest_id,
                    room_id=guest.room_id,
                )

        if token or x_guest_token:
            detail, code = OWNER_SESSION_INVALID, "owner_session_invalid"
        else:
            detail, code = OWNER_SESSION_REQUIRED, "owner_session_required"
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": code, "message": detail},
            headers={"WWW-Authenticate": "Bearer"},
        )

    _enforce_roles.allowed_roles = normalized  # type: ignore[attr-defined]
    _enforce_roles.is_role_guard = True  # type: ignore[attr-defined]
    return _enforce_roles


def require_guest_room(
    room_id: str = "room_id",
    *,
    allow_owner: bool = False,
) -> Callable[..., SessionPrincipal]:
    """Return a LAN-only dependency enforcing a room-bound guest token (optionally also owner)."""
    allowed = ("owner", f"guest:{room_id}") if allow_owner else (f"guest:{room_id}",)

    def _enforce_guest_room(
        request: Request,
        authorization: str | None = Header(default=None),
        x_guest_token: str | None = Header(default=None, alias=GUEST_TOKEN_HEADER),
        container: ServiceContainer = Depends(get_container),
    ) -> SessionPrincipal:
        target_room = str(request.path_params.get(room_id, room_id)).strip()
        client_id = _require_lan_guest_network(request, container)

        if allow_owner:
            owner_tok, from_cookie = _owner_token(request, authorization, container)
            if owner_tok:
                owner_state, session = container.vault.resolve_session(owner_tok)
                if owner_state is OwnerTokenState.valid and session is not None:
                    if session.role != "owner":
                        raise HTTPException(
                            status_code=status.HTTP_403_FORBIDDEN,
                            detail={"code": "role_forbidden", "message": ROLE_FORBIDDEN},
                        )
                    if from_cookie:
                        require_cookie_csrf(request, container.settings)
                    return SessionPrincipal(
                        role="owner",
                        token=owner_tok,
                        session_id=session.id,
                        scope=session.scope,
                        room_id=target_room,
                    )

        guest_token = x_guest_token or _bearer_token(authorization)
        if not guest_token:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail={"code": "guest_token_required", "message": "A valid guest room token is required."},
                headers={"WWW-Authenticate": "Bearer"},
            )
        try:
            guest = container.guest_tokens.validate_token(
                guest_token,
                room_id=target_room,
                client_id=client_id,
            )
        except GuestTokenError as exc:
            raise HTTPException(
                status_code=exc.status_code,
                detail={"code": exc.code, "message": str(exc)},
            ) from None
        return SessionPrincipal(
            role=guest.role,
            token=guest_token,
            session_id=guest.guest_id,
            room_id=guest.room_id,
        )

    _enforce_guest_room.allowed_roles = allowed  # type: ignore[attr-defined]
    _enforce_guest_room.is_role_guard = True  # type: ignore[attr-defined]
    return _enforce_guest_room


def optional_owner(
    request: Request,
    authorization: str | None = Header(default=None),
    container: ServiceContainer = Depends(get_container),
) -> str | None:
    token, _ = _owner_token(request, authorization, container)
    return token if token and container.vault.owner_token_state(token) is OwnerTokenState.valid else None
