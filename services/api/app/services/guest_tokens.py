"""In-memory LAN competition room guest token manager (G3b).

Guest tokens are room-bound, reusable while the room stays open, rate-limited,
never touch the Vault or SQLite, never issue owner cookies, and are immediately
invalidated when the room closes or expires.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from collections.abc import Callable
from dataclasses import dataclass, field
from threading import RLock
from time import monotonic

DEFAULT_GUEST_ROOM_TTL_SECONDS = 3600.0
DEFAULT_RATE_LIMIT_REQUESTS = 60
DEFAULT_RATE_LIMIT_WINDOW_SECONDS = 60.0
DEFAULT_JOIN_ATTEMPTS_PER_WINDOW = 20


class GuestTokenError(RuntimeError):
    code: str = "guest_token_invalid"
    status_code: int = 401


class GuestTokenRequiredError(GuestTokenError):
    code = "guest_token_required"
    status_code = 401


class GuestTokenInvalidError(GuestTokenError):
    code = "guest_token_invalid"
    status_code = 401


class GuestTokenExpiredError(GuestTokenError):
    code = "guest_token_expired"
    status_code = 401


class GuestRoomForbiddenError(GuestTokenError):
    code = "role_forbidden"
    status_code = 403


class GuestRateLimitedError(GuestTokenError):
    code = "guest_rate_limited"
    status_code = 429


@dataclass(frozen=True)
class GuestRoomAccess:
    room_id: str
    token: str
    join_code: str
    expires_at: float


@dataclass(frozen=True)
class GuestPrincipal:
    role: str
    room_id: str
    guest_id: str
    nickname: str = ""


@dataclass
class _IssuedGuest:
    guest_id: str
    token_hash: str
    nickname: str


@dataclass
class _RoomEntry:
    room_id: str
    token_hash: str
    join_code_hash: str
    expires_at: float
    max_requests_per_window: int
    window_seconds: float
    issued_guests: dict[str, _IssuedGuest] = field(default_factory=dict)
    request_windows: dict[str, list[float]] = field(default_factory=dict)
    join_windows: dict[str, list[float]] = field(default_factory=dict)


class GuestTokenManager:
    """Thread-safe in-memory manager for room-bound LAN guest tokens."""

    def __init__(self, *, clock: Callable[[], float] = monotonic) -> None:
        self._clock = clock
        self._mutex = RLock()
        self._rooms: dict[str, _RoomEntry] = {}
        self._token_index: dict[str, tuple[str, str]] = {}

    @staticmethod
    def _hash(raw: str) -> str:
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def _evict_room_locked(self, room_id: str) -> int:
        entry = self._rooms.pop(room_id, None)
        if entry is None:
            return 0
        removed = 0
        if self._token_index.pop(entry.token_hash, None) is not None:
            removed += 1
        for token_hash in list(entry.issued_guests):
            if self._token_index.pop(token_hash, None) is not None:
                removed += 1
        entry.issued_guests.clear()
        entry.request_windows.clear()
        entry.join_windows.clear()
        return removed

    def _check_window_locked(
        self,
        buckets: dict[str, list[float]],
        key: str,
        *,
        limit: int,
        window_seconds: float,
        now: float,
    ) -> None:
        cutoff = now - window_seconds
        timestamps = [ts for ts in buckets.get(key, ()) if ts > cutoff]
        if len(timestamps) >= limit:
            buckets[key] = timestamps
            raise GuestRateLimitedError("Too many guest requests. Please wait a moment.")
        timestamps.append(now)
        buckets[key] = timestamps

    def open_room(
        self,
        room_id: str,
        *,
        ttl_seconds: float = DEFAULT_GUEST_ROOM_TTL_SECONDS,
        max_requests_per_window: int = DEFAULT_RATE_LIMIT_REQUESTS,
        window_seconds: float = DEFAULT_RATE_LIMIT_WINDOW_SECONDS,
    ) -> GuestRoomAccess:
        cleaned_room = room_id.strip()
        if not cleaned_room or len(cleaned_room) > 64:
            raise ValueError("Room ID must be between 1 and 64 characters.")
        if ttl_seconds <= 0:
            raise ValueError("Room TTL must be positive.")
        if max_requests_per_window <= 0 or window_seconds <= 0:
            raise ValueError("Rate limit parameters must be positive.")

        token = secrets.token_urlsafe(32)
        join_code = f"{secrets.randbelow(1_000_000):06d}"
        token_hash = self._hash(token)
        join_code_hash = self._hash(join_code)

        with self._mutex:
            self._evict_room_locked(cleaned_room)
            expires_at = self._clock() + ttl_seconds
            entry = _RoomEntry(
                room_id=cleaned_room,
                token_hash=token_hash,
                join_code_hash=join_code_hash,
                expires_at=expires_at,
                max_requests_per_window=max_requests_per_window,
                window_seconds=window_seconds,
            )
            self._rooms[cleaned_room] = entry
            self._token_index[token_hash] = (cleaned_room, "room")
            return GuestRoomAccess(
                room_id=cleaned_room,
                token=token,
                join_code=join_code,
                expires_at=expires_at,
            )

    def is_room_open(self, room_id: str) -> bool:
        with self._mutex:
            entry = self._rooms.get(room_id)
            if entry is None:
                return False
            if self._clock() >= entry.expires_at:
                self._evict_room_locked(room_id)
                return False
            return True

    def join_with_code(
        self,
        room_id: str,
        join_code: str,
        *,
        nickname: str = "",
        client_id: str = "default",
    ) -> tuple[str, GuestPrincipal]:
        cleaned_code = "".join(ch for ch in join_code if ch.isdigit())
        with self._mutex:
            now = self._clock()
            entry = self._rooms.get(room_id)
            if entry is None:
                raise GuestTokenInvalidError("Competition room is closed or not found.")
            if now >= entry.expires_at:
                self._evict_room_locked(room_id)
                raise GuestTokenExpiredError("Competition room token has expired.")

            self._check_window_locked(
                entry.join_windows,
                client_id,
                limit=DEFAULT_JOIN_ATTEMPTS_PER_WINDOW,
                window_seconds=entry.window_seconds,
                now=now,
            )

            if len(cleaned_code) != 6 or not hmac.compare_digest(self._hash(cleaned_code), entry.join_code_hash):
                raise GuestTokenInvalidError("Competition room join code is invalid.")

            guest_token = secrets.token_urlsafe(32)
            guest_hash = self._hash(guest_token)
            guest_id = f"guest-{secrets.token_hex(6)}"
            clean_nick = nickname.strip()[:32]
            entry.issued_guests[guest_hash] = _IssuedGuest(
                guest_id=guest_id,
                token_hash=guest_hash,
                nickname=clean_nick,
            )
            self._token_index[guest_hash] = (room_id, guest_id)
            return guest_token, GuestPrincipal(
                role=f"guest:{room_id}",
                room_id=room_id,
                guest_id=guest_id,
                nickname=clean_nick,
            )

    def lookup_room_id(self, token: str) -> str | None:
        cleaned = token.strip()
        if not cleaned:
            return None
        token_hash = self._hash(cleaned)
        with self._mutex:
            match = self._token_index.get(token_hash)
            if match is None:
                return None
            room_id, _ = match
            entry = self._rooms.get(room_id)
            if entry is None:
                self._token_index.pop(token_hash, None)
                return None
            if self._clock() >= entry.expires_at:
                self._evict_room_locked(room_id)
                return None
            return room_id

    def validate_token(
        self,
        token: str,
        *,
        room_id: str | None = None,
        client_id: str = "default",
        check_rate_limit: bool = True,
    ) -> GuestPrincipal:
        cleaned = token.strip()
        if not cleaned:
            raise GuestTokenRequiredError("A valid guest room token is required.")
        token_hash = self._hash(cleaned)
        with self._mutex:
            now = self._clock()
            match = self._token_index.get(token_hash)
            if match is None:
                raise GuestTokenInvalidError("Guest room token is invalid or revoked.")
            matched_room_id, subject_id = match
            entry = self._rooms.get(matched_room_id)
            if entry is None:
                self._token_index.pop(token_hash, None)
                raise GuestTokenInvalidError("Guest room token is invalid or revoked.")
            if now >= entry.expires_at:
                self._evict_room_locked(matched_room_id)
                raise GuestTokenExpiredError("Guest room token has expired.")

            if room_id is not None and matched_room_id != room_id:
                raise GuestRoomForbiddenError("Guest token is restricted to another room.")

            if check_rate_limit:
                self._check_window_locked(
                    entry.request_windows,
                    client_id,
                    limit=entry.max_requests_per_window,
                    window_seconds=entry.window_seconds,
                    now=now,
                )

            issued = entry.issued_guests.get(token_hash)
            nickname = issued.nickname if issued is not None else ""
            return GuestPrincipal(
                role=f"guest:{matched_room_id}",
                room_id=matched_room_id,
                guest_id=subject_id,
                nickname=nickname,
            )

    def close_room(self, room_id: str) -> int:
        with self._mutex:
            return self._evict_room_locked(room_id)

    def close_all(self) -> None:
        with self._mutex:
            self._rooms.clear()
            self._token_index.clear()
