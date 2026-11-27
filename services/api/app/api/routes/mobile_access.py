"""Desktop mobile-access status, pairing rotation, and mobile session revocation routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel

from app.api.deps import ServiceContainer, get_container, require_owner
from app.api.local_session import is_loopback, require_local_http
from app.services.mobile_access import LanAccessDisabledError

router = APIRouter(prefix="/system/mobile-access", tags=["mobile-access"])


class LaunchCommands(BaseModel):
    windows: str
    powershell: str
    posix: str


class MobileAccessStatus(BaseModel):
    enabled: bool
    bind_host: str
    port: int
    lan_ip: str | None
    lan_candidates: list[str]
    base_url: str | None
    pair_url: str | None
    pair_pin: str | None
    expires_in_seconds: int
    pairing_locked: bool
    qr_modules: list[str]
    active_mobile_sessions: int
    is_https: bool
    mic_requires_https_note: bool
    launch_commands: LaunchCommands


class RevokeMobileSessionsResponse(BaseModel):
    revoked: int


class ParentPairingStatus(BaseModel):
    enabled: bool
    role: str
    active_ticket: bool
    base_url: str | None
    pair_url: str | None
    pair_pin: str | None
    expires_in_seconds: int
    pairing_locked: bool
    qr_modules: list[str]
    active_parent_sessions: int


def _is_loopback_peer(request: Request) -> bool:
    peer = request.client
    try:
        host = request.url.hostname
    except ValueError:
        host = None
    return peer is not None and peer.host != "localhost" and is_loopback(peer.host) and is_loopback(host)


@router.get("", response_model=MobileAccessStatus)
def get_mobile_access(
    request: Request,
    response: Response,
    _: str = Depends(require_owner),
    container: ServiceContainer = Depends(get_container),
) -> MobileAccessStatus:
    response.headers["Cache-Control"] = "no-store"
    include_secret = _is_loopback_peer(request)
    payload = container.mobile_access.build_status(
        include_secret=include_secret,
        request_scheme=request.url.scheme,
        request_port=request.url.port,
        active_mobile_sessions=container.vault.count_mobile_owner_sessions(),
    )
    return MobileAccessStatus(**payload)


@router.post("/rotate", response_model=MobileAccessStatus)
def rotate_mobile_pairing(
    request: Request,
    response: Response,
    _: str = Depends(require_owner),
    container: ServiceContainer = Depends(get_container),
) -> MobileAccessStatus:
    require_local_http(request, container)
    response.headers["Cache-Control"] = "no-store"
    try:
        container.mobile_access.rotate()
    except LanAccessDisabledError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": str(exc)},
        ) from None
    payload = container.mobile_access.build_status(
        include_secret=True,
        request_scheme=request.url.scheme,
        request_port=request.url.port,
        active_mobile_sessions=container.vault.count_mobile_owner_sessions(),
    )
    return MobileAccessStatus(**payload)


@router.post("/revoke-sessions", response_model=RevokeMobileSessionsResponse)
def revoke_mobile_sessions(
    request: Request,
    response: Response,
    _: str = Depends(require_owner),
    container: ServiceContainer = Depends(get_container),
) -> RevokeMobileSessionsResponse:
    require_local_http(request, container)
    response.headers["Cache-Control"] = "no-store"
    revoked = container.vault.revoke_mobile_owner_sessions()
    return RevokeMobileSessionsResponse(revoked=revoked)


@router.get("/parent-pairing", response_model=ParentPairingStatus)
def get_parent_pairing(
    request: Request,
    response: Response,
    _: str = Depends(require_owner),
    container: ServiceContainer = Depends(get_container),
) -> ParentPairingStatus:
    response.headers["Cache-Control"] = "no-store"
    include_secret = _is_loopback_peer(request)
    payload = container.mobile_access.build_parent_status(
        include_secret=include_secret,
        request_scheme=request.url.scheme,
        request_port=request.url.port,
        active_parent_sessions=container.vault.count_parent_sessions(),
    )
    return ParentPairingStatus(**payload)


@router.post("/parent-pairing", response_model=ParentPairingStatus)
def create_parent_pairing(
    request: Request,
    response: Response,
    _: str = Depends(require_owner),
    container: ServiceContainer = Depends(get_container),
) -> ParentPairingStatus:
    require_local_http(request, container)
    response.headers["Cache-Control"] = "no-store"
    try:
        payload = container.mobile_access.create_parent_pairing(
            request_scheme=request.url.scheme,
            request_port=request.url.port,
            active_parent_sessions=container.vault.count_parent_sessions(),
        )
    except LanAccessDisabledError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": str(exc)},
        ) from None
    return ParentPairingStatus(**payload)


@router.post("/revoke-parent-sessions", response_model=RevokeMobileSessionsResponse)
def revoke_parent_sessions(
    request: Request,
    response: Response,
    _: str = Depends(require_owner),
    container: ServiceContainer = Depends(get_container),
) -> RevokeMobileSessionsResponse:
    require_local_http(request, container)
    response.headers["Cache-Control"] = "no-store"
    container.mobile_access.clear_parent_pairing()
    revoked = container.vault.revoke_parent_sessions()
    return RevokeMobileSessionsResponse(revoked=revoked)
