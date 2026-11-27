from __future__ import annotations

import hmac
import secrets
import socket
from ipaddress import ip_address
from typing import Literal
from urllib.parse import urlsplit

from fastapi import HTTPException, Request, Response, status

from app.core.config import Settings
from app.services.mobile_access import is_private_lan_ip, is_valid_local_mdns_host

OWNER_COOKIE_NAME = "companion_owner_session"
CSRF_COOKIE_NAME = "companion_csrf"
CSRF_HEADER_NAME = "X-CSRF-Token"
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
DEFAULT_PORTS = {"http": 80, "https": 443}


def _is_loopback_host(host: str | None) -> bool:
    if host == "localhost":
        return True
    try:
        return ip_address(host or "").is_loopback
    except ValueError:
        return False


def _local_mdns_host() -> str | None:
    try:
        hn = socket.gethostname().strip().lower()
        return f"{hn}.local" if hn else None
    except OSError:
        return None


def _is_allowed_request_host(host: str | None, settings: Settings) -> bool:
    if not host:
        return False
    if _is_loopback_host(host):
        return True
    if not settings.lan_access_enabled:
        return False
    cleaned = host.strip().lower().strip("[]").rstrip(".")
    if is_private_lan_ip(cleaned):
        return True
    local_mdns = _local_mdns_host()
    if local_mdns and cleaned == local_mdns:
        return True
    override = (settings.lan_host_override or "").strip().lower().strip("[]").rstrip(".")
    return bool(override and is_valid_local_mdns_host(override) and cleaned == override)


def is_allowed_browser_origin(
    origin: str, request_scheme: str, request_host: str | None, request_port: int | None,
    settings: Settings,
) -> bool:
    try:
        parsed = urlsplit(origin)
        port = parsed.port
    except ValueError:
        return False
    if (
        parsed.scheme not in DEFAULT_PORTS or not parsed.hostname or parsed.username is not None
        or parsed.path or parsed.query or parsed.fragment
    ):
        return False
    if origin.lower() in settings.browser_allowed_origins:
        return True
    if not _is_allowed_request_host(request_host, settings):
        return False
    normalized_request_host = (request_host or "").strip().lower().strip("[]")
    return (
        parsed.scheme == request_scheme
        and parsed.hostname == normalized_request_host
        and (port or DEFAULT_PORTS[parsed.scheme]) == (request_port or DEFAULT_PORTS.get(request_scheme))
    )


def set_browser_session_cookies(
    response: Response,
    *,
    settings: Settings,
    protected_token: str,
    secure: bool | None = None,
    samesite: Literal["strict", "lax"] = "strict",
) -> None:
    if secure is None:
        secure = urlsplit(settings.app_base_url).scheme.lower() == "https"
    max_age = settings.owner_session_ttl_hours * 60 * 60
    response.set_cookie(
        OWNER_COOKIE_NAME, protected_token, max_age=max_age, httponly=True,
        secure=secure, samesite=samesite, path="/",
    )
    response.set_cookie(
        CSRF_COOKIE_NAME, secrets.token_urlsafe(24), max_age=max_age, httponly=False,
        secure=secure, samesite=samesite, path="/",
    )


def clear_browser_session_cookies(response: Response) -> None:
    response.delete_cookie(OWNER_COOKIE_NAME, path="/")
    response.delete_cookie(CSRF_COOKIE_NAME, path="/")


def require_cookie_csrf(request: Request, settings: Settings) -> None:
    if request.method.upper() in SAFE_METHODS:
        return
    csrf_cookie = request.cookies.get(CSRF_COOKIE_NAME)
    csrf_header = request.headers.get(CSRF_HEADER_NAME)
    if not csrf_cookie or not csrf_header or not hmac.compare_digest(
        csrf_cookie.encode(), csrf_header.encode()
    ):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid CSRF token")

    origin = request.headers.get("origin")
    try:
        allowed = origin is not None and is_allowed_browser_origin(
            origin, request.url.scheme, request.url.hostname, request.url.port, settings,
        )
    except ValueError:
        allowed = False
    if not allowed:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid request origin")
