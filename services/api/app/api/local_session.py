from __future__ import annotations

import logging
from ipaddress import ip_address
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from app.api.deps import (
    ServiceContainer,
    SessionPrincipal,
    get_container,
    require_owner,
    require_roles,
)
from app.services.browser_session import (
    CSRF_COOKIE_NAME,
    OWNER_COOKIE_NAME,
    is_allowed_browser_origin,
    set_browser_session_cookies,
)
from app.services.mobile_access import MobilePairingError, is_private_lan_ip
from app.services.vault import KeyStorage, OwnerTokenState, SessionRole, VaultStatus

router = APIRouter()
_LOG = logging.getLogger(__name__)


class LocalSessionStatus(BaseModel):
    state: Literal["ready", "locked", "migration_required", "pairing_required"]
    password_enabled: bool
    key_storage: KeyStorage
    warning: str | None


class SessionIdentity(BaseModel):
    role: str
    scope: str | None = None
    read_only: bool = False


class PairMobileRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    pin: str | None = Field(default=None, min_length=6, max_length=12)
    token: str | None = Field(default=None, min_length=8, max_length=256)
    role: Literal["owner", "parent_ro"] | None = None


class UnlockRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    password: SecretStr = Field(min_length=1, max_length=200)


class SetPasswordRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    password: SecretStr | None = Field(min_length=8, max_length=200)
    current_password: SecretStr | None = Field(default=None, min_length=1, max_length=200)


def is_loopback(host: str | None) -> bool:
    if host == "localhost":
        return True
    try:
        return ip_address(host or "").is_loopback
    except ValueError:
        return False


def _request_host_port(request: Request) -> tuple[str | None, int | None]:
    try:
        return request.url.hostname, request.url.port
    except ValueError:
        return None, None


def _is_loopback_request(request: Request) -> bool:
    host, _ = _request_host_port(request)
    peer = request.client
    return peer is not None and peer.host != "localhost" and is_loopback(peer.host) and is_loopback(host)


def _is_lan_request(request: Request, container: ServiceContainer) -> bool:
    if not container.mobile_access.enabled:
        return False
    host, _ = _request_host_port(request)
    peer = request.client
    if peer is None or peer.host == "localhost":
        return False
    peer_ok = is_loopback(peer.host) or is_private_lan_ip(peer.host)
    host_ok = is_loopback(host) or container.mobile_access.is_allowed_lan_request_host(host)
    return peer_ok and host_ok


def require_local_http(request: Request, container: ServiceContainer) -> None:
    host, requested_port = _request_host_port(request)
    peer = request.client
    if peer is None or peer.host == "localhost" or not is_loopback(peer.host) or not is_loopback(host):
        _LOG.warning("Refused a request from %s to %s: not this PC.", peer.host if peer else "an unknown address", host)
        raise HTTPException(403, detail={"code": "loopback_required", "message": "A local connection is required."})
    origin = request.headers.get("origin")
    if origin is not None and not is_allowed_browser_origin(origin, request.url.scheme, host, requested_port, container.settings):
        raise HTTPException(403, detail={"code": "origin_denied", "message": "Request origin is not allowed."})


def _require_lan_or_local_origin(request: Request, container: ServiceContainer) -> None:
    host, requested_port = _request_host_port(request)
    origin = request.headers.get("origin")
    if origin is not None and not is_allowed_browser_origin(origin, request.url.scheme, host, requested_port, container.settings):
        raise HTTPException(403, detail={"code": "lan_origin_denied", "message": "Request origin is not allowed."})


def _state(status: VaultStatus) -> LocalSessionStatus:
    state = "migration_required" if status.key_storage == "legacy" else "ready" if status.unlocked else "locked"
    return LocalSessionStatus(
        state=state,
        password_enabled=status.password_enabled,
        key_storage=status.key_storage,
        warning=status.warning,
    )


def _complete_session(
    request: Request, response: Response, container: ServiceContainer,
    *,
    replace: bool = False,
    allow_issue: bool = True,
    session_prefix: str = "",
    role: SessionRole = "owner",
    samesite: Literal["strict", "lax"] = "strict",
) -> LocalSessionStatus:
    state = _state(container.vault.status())
    response.headers["Cache-Control"] = "no-store"
    if state.state == "ready":
        cookie = request.cookies.get(OWNER_COOKIE_NAME, "")
        token = container.vault.unprotect_browser_token(cookie) if cookie else None
        existing_valid = False
        if token is not None:
            token_state, existing_session = container.vault.resolve_session(token)
            existing_valid = (
                token_state is OwnerTokenState.valid
                and existing_session is not None
                and existing_session.role == role
            )
        if replace or token is None or not existing_valid:
            if not allow_issue:
                vault_status = container.vault.status()
                return LocalSessionStatus(
                    state="pairing_required",
                    password_enabled=vault_status.password_enabled,
                    key_storage=vault_status.key_storage,
                    warning=None,
                )
            token = container.vault.issue_owner_token(session_prefix=session_prefix, role=role)
        elif request.cookies.get(CSRF_COOKIE_NAME):
            return state
        set_browser_session_cookies(
            response,
            settings=container.settings,
            protected_token=container.vault.protect_browser_token(token),
            secure=request.url.scheme == "https",
            samesite=samesite,
        )
    return state


@router.post("/session/bootstrap", response_model=LocalSessionStatus)
def bootstrap(
    request: Request, response: Response,
    container: ServiceContainer = Depends(get_container),
) -> LocalSessionStatus:
    if _is_loopback_request(request):
        require_local_http(request, container)
        container.vault.bootstrap()
        return _complete_session(request, response, container, role="owner", allow_issue=True)

    if _is_lan_request(request, container):
        _require_lan_or_local_origin(request, container)
        response.headers["Cache-Control"] = "no-store"
        cookie = request.cookies.get(OWNER_COOKIE_NAME, "")
        token = container.vault.unprotect_browser_token(cookie) if cookie else None
        if token is not None:
            token_state, session = container.vault.resolve_session(token)
            if token_state is OwnerTokenState.valid and session is not None:
                session_role: SessionRole = "parent_ro" if session.role == "parent_ro" else "owner"
                return _complete_session(
                    request,
                    response,
                    container,
                    role=session_role,
                    allow_issue=False,
                    samesite="lax",
                )
        vault_status = container.vault.status()
        return LocalSessionStatus(
            state="pairing_required",
            password_enabled=vault_status.password_enabled,
            key_storage=vault_status.key_storage,
            warning=None,
        )

    require_local_http(request, container)
    return _complete_session(request, response, container, role="owner", allow_issue=True)


@router.post("/session/pair", response_model=LocalSessionStatus)
def pair_mobile_session(
    body: PairMobileRequest, request: Request, response: Response,
    container: ServiceContainer = Depends(get_container),
) -> LocalSessionStatus:
    response.headers["Cache-Control"] = "no-store"
    if not container.mobile_access.enabled:
        raise HTTPException(
            403,
            detail={"code": "lan_access_disabled", "message": "Mobile LAN access mode is not enabled."},
        )
    if not _is_lan_request(request, container):
        raise HTTPException(
            403,
            detail={"code": "lan_origin_denied", "message": "Pairing is restricted to devices on the local network."},
        )
    _require_lan_or_local_origin(request, container)

    has_pin = body.pin is not None and bool(body.pin.strip())
    has_token = body.token is not None and bool(body.token.strip())
    if has_pin == has_token:
        raise HTTPException(
            400,
            detail={"code": "invalid_request", "message": "Provide either a 6-digit pairing PIN or a QR pairing token."},
        )

    vault_status = container.vault.status()
    if vault_status.initialized and not vault_status.unlocked and vault_status.key_storage in {"password", "legacy"}:
        raise HTTPException(
            423,
            detail={"code": "vault_locked", "message": "Unlock the vault on your desktop before pairing a mobile device."},
        )

    try:
        paired_role = container.mobile_access.consume_pairing(
            pin=body.pin,
            token=body.token,
            role=body.role,
        )
    except MobilePairingError as exc:
        raise HTTPException(
            exc.status_code,
            detail={"code": exc.code, "message": str(exc)},
        ) from None

    if not container.vault.status().unlocked:
        container.vault.bootstrap()
    if not container.vault.status().unlocked:
        raise HTTPException(
            423,
            detail={"code": "vault_locked", "message": "Unlock the vault on your desktop before pairing a mobile device."},
        )

    is_local = _is_loopback_request(request)
    session_prefix = "parent:" if paired_role == "parent_ro" else "mobile:"
    return _complete_session(
        request,
        response,
        container,
        replace=True,
        session_prefix=session_prefix,
        role=paired_role,
        samesite="strict" if is_local else "lax",
    )


@router.get("/session/me", response_model=SessionIdentity)
def session_identity(
    response: Response,
    principal: SessionPrincipal = Depends(require_roles("owner", "parent_ro")),
) -> SessionIdentity:
    response.headers["Cache-Control"] = "no-store"
    return SessionIdentity(
        role=principal.role,
        scope=principal.scope,
        read_only=principal.role == "parent_ro",
    )


@router.post("/session/unlock", response_model=LocalSessionStatus)
def unlock(
    body: UnlockRequest, request: Request, response: Response,
    container: ServiceContainer = Depends(get_container),
) -> LocalSessionStatus:
    require_local_http(request, container)
    container.vault.unlock(body.password.get_secret_value())
    return _complete_session(request, response, container, replace=True)


@router.post("/session/skip-migration", response_model=LocalSessionStatus)
def skip_migration(
    request: Request, response: Response,
    container: ServiceContainer = Depends(get_container),
) -> LocalSessionStatus:
    require_local_http(request, container)
    container.vault.skip_migration()
    return _complete_session(request, response, container, replace=True)


@router.get("/settings/security", response_model=LocalSessionStatus)
def security(
    response: Response,
    _: str = Depends(require_owner),
    container: ServiceContainer = Depends(get_container),
) -> LocalSessionStatus:
    response.headers["Cache-Control"] = "no-store"
    return _state(container.vault.status())


@router.put("/settings/security/password", response_model=LocalSessionStatus)
def set_password(
    body: SetPasswordRequest, request: Request, response: Response,
    _: str = Depends(require_owner),
    container: ServiceContainer = Depends(get_container),
) -> LocalSessionStatus:
    require_local_http(request, container)
    container.vault.set_password(
        body.password.get_secret_value() if body.password is not None else None,
        body.current_password.get_secret_value() if body.current_password is not None else None,
    )
    return _complete_session(request, response, container, replace=True)
