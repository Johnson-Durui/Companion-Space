"""Opt-in LAN mobile access discovery and single-use pairing service."""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import secrets
import socket
from dataclasses import dataclass
from threading import RLock
from time import monotonic
from typing import Literal

from app.core.config import Settings
from app.services.qr_svg import encode_qr_modules

PAIR_TTL_SECONDS = 600
MAX_FAILED_PAIR_ATTEMPTS = 5
PairingRole = Literal["owner", "parent_ro"]

_RFC1918_NETS = (
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
)
_PRIVATE_V6_NETS = (
    ipaddress.ip_network("fc00::/7"),
    ipaddress.ip_network("fe80::/10"),
)


class MobilePairingError(RuntimeError):
    code: str = "pairing_error"
    status_code: int = 400


class LanAccessDisabledError(MobilePairingError):
    code = "lan_access_disabled"
    status_code = 403


class PairingCodeInvalidError(MobilePairingError):
    code = "pairing_code_invalid"
    status_code = 401


class PairingRateLimitedError(MobilePairingError):
    code = "pairing_rate_limited"
    status_code = 429


def is_private_lan_ip(host: str | None) -> bool:
    """Return True strictly for RFC1918 IPv4 or ULA/link-local IPv6 LAN addresses."""
    if not host:
        return False
    cleaned = host.strip().strip("[]")
    if "%" in cleaned:
        cleaned = cleaned.split("%", 1)[0]
    try:
        addr = ipaddress.ip_address(cleaned)
    except ValueError:
        return False
    if addr.is_loopback or addr.is_unspecified or addr.is_multicast:
        return False
    if isinstance(addr, ipaddress.IPv4Address):
        return any(addr in net for net in _RFC1918_NETS)
    return any(addr in net for net in _PRIVATE_V6_NETS)


def is_valid_local_mdns_host(host: str | None) -> bool:
    """Return True for a syntactically valid single/multi-label `.local` mDNS hostname."""
    if not host:
        return False
    cleaned = host.strip().lower().rstrip(".")
    if not cleaned.endswith(".local") or len(cleaned) <= 6 or ".." in cleaned:
        return False
    labels = cleaned.split(".")
    return all(
        label
        and all(ch.isalnum() or ch == "-" for ch in label)
        and not label.startswith("-")
        and not label.endswith("-")
        for label in labels
    )


def _probe_default_route_ipv4() -> str | None:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.settimeout(0.2)
            # Non-transmitting UDP connect selects the OS default outbound interface.
            sock.connect(("192.0.2.1", 80))
            ip = sock.getsockname()[0]
            return ip if is_private_lan_ip(ip) else None
    except OSError:
        return None


def discover_lan_ipv4_candidates(override: str | None = None) -> list[str]:
    """Return private RFC1918 IPv4 candidates ordered with best Wi-Fi/LAN NIC first."""
    ordered: list[str] = []
    if override and is_private_lan_ip(override):
        ordered.append(override.strip())

    primary = _probe_default_route_ipv4()
    if primary and primary not in ordered:
        ordered.append(primary)

    discovered: list[str] = []
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = str(info[4][0])
            if is_private_lan_ip(ip) and ip not in ordered and ip not in discovered:
                discovered.append(ip)
    except OSError:
        pass

    def _rank(ip: str) -> tuple[int, str]:
        if ip.startswith("192.168.56."):
            return (3, ip)  # VirtualBox host-only default
        if ip.startswith("192.168."):
            return (0, ip)
        if ip.startswith("10."):
            return (1, ip)
        return (2, ip)  # 172.16-31 often WSL/Hyper-V/Docker bridges

    discovered.sort(key=_rank)
    ordered.extend(discovered)
    return ordered


@dataclass
class _PairingTicket:
    pin_plain: str
    pin_hash: str
    token_plain: str
    token_hash: str
    expires_at: float
    role: PairingRole = "owner"
    failed_attempts: int = 0
    locked_out: bool = False


class MobileAccessService:
    """In-memory single-use LAN pairing state + local NIC discovery."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._mutex = RLock()
        self._ticket: _PairingTicket | None = None
        self._qr_cache: tuple[str, list[str]] | None = None
        self._parent_ticket: _PairingTicket | None = None
        self._parent_qr_cache: tuple[str, list[str]] | None = None
        self._local_mdns_host: str | None = None
        try:
            hn = socket.gethostname().strip().lower()
            if hn:
                self._local_mdns_host = f"{hn}.local"
        except OSError:
            self._local_mdns_host = None

    @property
    def enabled(self) -> bool:
        return bool(self._settings.lan_access_enabled)

    def _hash(self, raw: str) -> str:
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def _new_ticket(self, *, role: PairingRole = "owner") -> _PairingTicket:
        pin = f"{secrets.randbelow(1_000_000):06d}"
        token = secrets.token_urlsafe(32)
        return _PairingTicket(
            pin_plain=pin,
            pin_hash=self._hash(pin),
            token_plain=token,
            token_hash=self._hash(token),
            expires_at=monotonic() + PAIR_TTL_SECONDS,
            role=role,
        )

    def _ensure_active_ticket_locked(self) -> _PairingTicket:
        now = monotonic()
        if self._ticket is None or (not self._ticket.locked_out and self._ticket.expires_at <= now):
            self._ticket = self._new_ticket()
            self._qr_cache = None
        return self._ticket

    def _preferred_lan_host(self, candidates: list[str]) -> str | None:
        override = (self._settings.lan_host_override or "").strip().strip("[]")
        if override:
            if is_private_lan_ip(override):
                return override
            if is_valid_local_mdns_host(override):
                return override.lower().rstrip(".")
        return candidates[0] if candidates else None

    def ensure_startup_pairing_info(self) -> tuple[str | None, str | None, str | None]:
        """Return (base_url, pair_pin, pair_url) for terminal startup banner when LAN mode is enabled."""
        if not self.enabled:
            return None, None, None
        candidates = discover_lan_ipv4_candidates(self._settings.lan_host_override)
        lan_host = self._preferred_lan_host(candidates)
        scheme = "https" if self._settings.tls_enabled else "http"
        port = self._settings.server_port
        base_url = f"{scheme}://{lan_host}:{port}" if lan_host else None
        with self._mutex:
            ticket = self._ensure_active_ticket_locked()
            pair_url = f"{base_url}/?pair={ticket.token_plain}" if base_url else None
            return base_url, ticket.pin_plain, pair_url

    def is_allowed_lan_request_host(self, host: str | None) -> bool:
        """Allow only this machine's RFC1918 LAN IPs or local mDNS hostname (blocks DNS rebinding)."""
        if not self.enabled or not host:
            return False
        cleaned = host.strip().lower().strip("[]").rstrip(".")
        if self._local_mdns_host and cleaned == self._local_mdns_host:
            return True
        override = (self._settings.lan_host_override or "").strip().lower().strip("[]").rstrip(".")
        if override and is_valid_local_mdns_host(override) and cleaned == override:
            return True
        if not is_private_lan_ip(cleaned):
            return False
        candidates = set(discover_lan_ipv4_candidates(self._settings.lan_host_override))
        if override and is_private_lan_ip(override):
            candidates.add(override)
        # If NIC discovery yields candidates, verify exact match; if empty (e.g. isolated container/test),
        # allow valid RFC1918 private IP only.
        return not candidates or cleaned in candidates

    def rotate(self) -> None:
        with self._mutex:
            if not self.enabled:
                raise LanAccessDisabledError("Mobile LAN access mode is not enabled.")
            self._ticket = self._new_ticket(role="owner")
            self._qr_cache = None

    def clear_parent_pairing(self) -> None:
        with self._mutex:
            self._parent_ticket = None
            self._parent_qr_cache = None

    def _ticket_matches(
        self,
        ticket: _PairingTicket,
        *,
        pin: str | None = None,
        token: str | None = None,
    ) -> bool:
        if token is not None:
            cleaned_token = token.strip()
            if cleaned_token and ticket.token_hash:
                return hmac.compare_digest(self._hash(cleaned_token), ticket.token_hash)
            return False
        if pin is not None:
            cleaned_pin = "".join(ch for ch in pin if ch.isdigit())
            if len(cleaned_pin) == 6 and ticket.pin_hash:
                return hmac.compare_digest(self._hash(cleaned_pin), ticket.pin_hash)
        return False

    def _record_failed_attempt_locked(self, ticket: _PairingTicket) -> bool:
        ticket.failed_attempts += 1
        if ticket.failed_attempts >= MAX_FAILED_PAIR_ATTEMPTS:
            ticket.locked_out = True
            ticket.pin_plain = ""
            ticket.token_plain = ""
            ticket.pin_hash = ""
            ticket.token_hash = ""
            if ticket.role == "parent_ro":
                self._parent_qr_cache = None
            else:
                self._qr_cache = None
            return True
        return False

    def _consume_ticket_locked(
        self,
        ticket: _PairingTicket | None,
        *,
        pin: str | None = None,
        token: str | None = None,
    ) -> _PairingTicket:
        if ticket is None:
            raise PairingCodeInvalidError("Pairing code is invalid or expired.")
        if ticket.locked_out:
            raise PairingRateLimitedError("Too many invalid pairing attempts. Refresh the code on desktop.")
        if monotonic() >= ticket.expires_at:
            raise PairingCodeInvalidError("Pairing code has expired. Refresh the code on desktop.")

        if not self._ticket_matches(ticket, pin=pin, token=token):
            if self._record_failed_attempt_locked(ticket):
                raise PairingRateLimitedError(
                    "Too many invalid pairing attempts. Refresh the code on desktop."
                )
            raise PairingCodeInvalidError("Pairing code is invalid or expired.")
        return ticket

    def consume_pairing(
        self,
        *,
        pin: str | None = None,
        token: str | None = None,
        role: PairingRole | None = None,
    ) -> PairingRole:
        with self._mutex:
            if not self.enabled:
                raise LanAccessDisabledError("Mobile LAN access mode is not enabled.")

            if role == "parent_ro":
                self._consume_ticket_locked(self._parent_ticket, pin=pin, token=token)
                self._parent_ticket = None
                self._parent_qr_cache = None
                return "parent_ro"

            if role == "owner":
                self._consume_ticket_locked(self._ticket, pin=pin, token=token)
                # Single-use: immediately rotate so the consumed QR/PIN cannot be replayed.
                self._ticket = self._new_ticket(role="owner")
                self._qr_cache = None
                return "owner"

            # role is None: evaluate every active unlocked ticket; charge every checked
            # ticket on mismatch so omitting `role` can never bypass lockout on parent_ro.
            candidates = [t for t in (self._parent_ticket, self._ticket) if t is not None]
            if not candidates:
                raise PairingCodeInvalidError("Pairing code is invalid or expired.")

            now = monotonic()
            open_candidates = [t for t in candidates if not t.locked_out and now < t.expires_at]
            if not open_candidates:
                if any(t.locked_out for t in candidates):
                    raise PairingRateLimitedError(
                        "Too many invalid pairing attempts. Refresh the code on desktop."
                    )
                raise PairingCodeInvalidError("Pairing code has expired. Refresh the code on desktop.")

            for candidate in open_candidates:
                if self._ticket_matches(candidate, pin=pin, token=token):
                    if candidate.role == "parent_ro":
                        self._parent_ticket = None
                        self._parent_qr_cache = None
                        return "parent_ro"
                    self._ticket = self._new_ticket(role="owner")
                    self._qr_cache = None
                    return "owner"

            triggered_lockout = False
            for candidate in open_candidates:
                if self._record_failed_attempt_locked(candidate):
                    triggered_lockout = True
            if triggered_lockout or any(t.locked_out for t in candidates):
                raise PairingRateLimitedError(
                    "Too many invalid pairing attempts. Refresh the code on desktop."
                )
            raise PairingCodeInvalidError("Pairing code is invalid or expired.")

    def _qr_for_url(self, url: str) -> list[str]:
        if self._qr_cache is not None and self._qr_cache[0] == url:
            return self._qr_cache[1]
        modules = encode_qr_modules(url)
        self._qr_cache = (url, modules)
        return modules

    def _parent_qr_for_url(self, url: str) -> list[str]:
        if self._parent_qr_cache is not None and self._parent_qr_cache[0] == url:
            return self._parent_qr_cache[1]
        modules = encode_qr_modules(url)
        self._parent_qr_cache = (url, modules)
        return modules

    def create_parent_pairing(
        self,
        *,
        request_scheme: str,
        request_port: int | None,
        active_parent_sessions: int,
    ) -> dict:
        with self._mutex:
            if not self.enabled:
                raise LanAccessDisabledError("Mobile LAN access mode is not enabled.")
            self._parent_ticket = self._new_ticket(role="parent_ro")
            self._parent_qr_cache = None
            return self.build_parent_status(
                include_secret=True,
                request_scheme=request_scheme,
                request_port=request_port,
                active_parent_sessions=active_parent_sessions,
            )

    def build_parent_status(
        self,
        *,
        include_secret: bool,
        request_scheme: str,
        request_port: int | None,
        active_parent_sessions: int,
    ) -> dict:
        candidates = discover_lan_ipv4_candidates(self._settings.lan_host_override)
        lan_host = self._preferred_lan_host(candidates)
        is_https = bool(self._settings.tls_enabled or request_scheme == "https")
        scheme = "https" if is_https else "http"
        port = request_port or self._settings.server_port
        base_url = f"{scheme}://{lan_host}:{port}" if lan_host else None

        pair_url: str | None = None
        pair_pin: str | None = None
        expires_in = 0
        qr_modules: list[str] = []
        locked_out = False
        active_ticket = False

        if self.enabled:
            with self._mutex:
                ticket = self._parent_ticket
                if ticket is not None:
                    now = monotonic()
                    if not ticket.locked_out and ticket.expires_at <= now:
                        self._parent_ticket = None
                        self._parent_qr_cache = None
                        ticket = None
                if ticket is not None:
                    locked_out = ticket.locked_out
                    active_ticket = not ticket.locked_out
                    if include_secret and not ticket.locked_out:
                        expires_in = max(0, int(ticket.expires_at - monotonic()))
                        pair_pin = ticket.pin_plain
                        if base_url:
                            pair_url = f"{base_url}/?pair={ticket.token_plain}&role=parent_ro"
                            qr_modules = self._parent_qr_for_url(pair_url)

        return {
            "enabled": self.enabled,
            "role": "parent_ro",
            "active_ticket": active_ticket,
            "base_url": base_url,
            "pair_url": pair_url,
            "pair_pin": pair_pin,
            "expires_in_seconds": expires_in,
            "pairing_locked": locked_out,
            "qr_modules": qr_modules,
            "active_parent_sessions": active_parent_sessions,
        }

    def build_status(
        self,
        *,
        include_secret: bool,
        request_scheme: str,
        request_port: int | None,
        active_mobile_sessions: int,
    ) -> dict:
        candidates = discover_lan_ipv4_candidates(self._settings.lan_host_override)
        lan_host = self._preferred_lan_host(candidates)
        is_https = bool(self._settings.tls_enabled or request_scheme == "https")
        scheme = "https" if is_https else "http"
        port = request_port or self._settings.server_port
        base_url = f"{scheme}://{lan_host}:{port}" if lan_host else None

        pair_url: str | None = None
        pair_pin: str | None = None
        expires_in = 0
        qr_modules: list[str] = []
        locked_out = False

        if self.enabled and include_secret:
            with self._mutex:
                ticket = self._ensure_active_ticket_locked()
                locked_out = ticket.locked_out
                if not ticket.locked_out:
                    expires_in = max(0, int(ticket.expires_at - monotonic()))
                    pair_pin = ticket.pin_plain
                    if base_url:
                        pair_url = f"{base_url}/?pair={ticket.token_plain}"
                        qr_modules = self._qr_for_url(pair_url)

        port_suffix = "" if port == 8000 else f" -Port {port}"
        posix_port_suffix = "" if port == 8000 else f" --port {port}"
        return {
            "enabled": self.enabled,
            "bind_host": "0.0.0.0" if self.enabled else "127.0.0.1",
            "port": port,
            "lan_ip": lan_host,
            "lan_candidates": candidates,
            "base_url": base_url,
            "pair_url": pair_url,
            "pair_pin": pair_pin,
            "expires_in_seconds": expires_in,
            "pairing_locked": locked_out,
            "qr_modules": qr_modules,
            "active_mobile_sessions": active_mobile_sessions,
            "is_https": is_https,
            "mic_requires_https_note": not is_https,
            "launch_commands": {
                "windows": f"start.bat -Mobile{port_suffix}",
                "powershell": f".\\start.ps1 -Mobile{port_suffix}",
                "posix": f"./start.sh --mobile{posix_port_suffix}",
            },
        }
