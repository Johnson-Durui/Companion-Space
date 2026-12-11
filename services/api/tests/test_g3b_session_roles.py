"""G3b & G-I10 tests: default-deny session roles, parent read-only pairing, and LAN guest tokens."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import keyring
import pytest
from fastapi import Depends, FastAPI
from fastapi.routing import APIRoute, APIWebSocketRoute
from fastapi.testclient import TestClient
from keyring.backends.fail import Keyring

from app.api.deps import (
    SessionPrincipal,
    get_container,
    require_guest_room,
    require_owner,
    require_roles,
)
from app.core.config import Settings, get_settings
from app.main import app as default_app
from app.main import create_app
from app.services.guest_tokens import (
    GuestRateLimitedError,
    GuestRoomForbiddenError,
    GuestTokenExpiredError,
    GuestTokenInvalidError,
    GuestTokenManager,
)
from app.services.vault import VaultLockedError

PUBLIC_HTTP_ALLOWLIST: frozenset[tuple[str, str]] = frozenset({
    ("GET", "/healthz"),
    ("POST", "/api/v2/session/bootstrap"),
    ("POST", "/api/v2/session/pair"),
    ("POST", "/api/v2/session/unlock"),
    ("POST", "/api/v2/session/skip-migration"),
    ("GET", "/api/v2/sample-lesson"),
    ("GET", "/api/v2/sample-lesson/slides/{slide_no}"),
    ("GET", "/{path:path}"),
    ("HEAD", "/{path:path}"),
})

MUTATING_METHODS: frozenset[str] = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def _iter_api_routes(
    routes: list[Any],
    prefix: str = "",
    inherited_deps: tuple[Any, ...] = (),
) -> Iterator[tuple[str, APIRoute | APIWebSocketRoute, tuple[Any, ...]]]:
    """Recursively enumerate every mounted route, including FastAPI _IncludedRouter wrappers."""
    for route in routes:
        if hasattr(route, "original_router") and hasattr(route, "include_context"):
            ctx = route.include_context
            sub_prefix = prefix + (ctx.prefix or "")
            sub_deps = (
                tuple(inherited_deps)
                + tuple(ctx.dependencies or ())
                + tuple(route.original_router.dependencies or ())
            )
            yield from _iter_api_routes(route.original_router.routes, sub_prefix, sub_deps)
        elif isinstance(route, (APIRoute, APIWebSocketRoute)):
            yield prefix + route.path, route, inherited_deps


def _extract_declared_roles(route: APIRoute, inherited_deps: tuple[Any, ...]) -> list[tuple[str, ...]]:
    callables: list[Any] = []
    for dep in inherited_deps:
        if getattr(dep, "dependency", None) is not None:
            callables.append(dep.dependency)
    for dep in getattr(route, "dependencies", ()) or ():
        if getattr(dep, "dependency", None) is not None:
            callables.append(dep.dependency)
    stack = list(route.dependant.dependencies)
    while stack:
        current = stack.pop(0)
        if current.call is not None:
            callables.append(current.call)
        stack.extend(current.dependencies)

    declared: list[tuple[str, ...]] = []
    seen: set[int] = set()
    for fn in callables:
        if id(fn) in seen:
            continue
        seen.add(id(fn))
        allowed = getattr(fn, "allowed_roles", None)
        if isinstance(allowed, tuple) and getattr(fn, "is_role_guard", False):
            declared.append(allowed)
    return declared


def _build_lan_app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, lan: bool = True) -> FastAPI:
    settings = Settings(
        COMPANION_DATA_DIR=str(tmp_path / "storage"),
        COMPANION_LAN_ACCESS=lan,
        COMPANION_LAN_HOST="192.168.1.10",
        COMPANION_PORT=8000,
        builtin_neural_tts_enabled=False,
        _env_file=None,
    )
    monkeypatch.setattr(keyring, "get_keyring", Keyring)
    get_settings.cache_clear()
    get_container.cache_clear()
    monkeypatch.setattr("app.api.deps.get_settings", lambda: settings)
    return create_app(settings=settings)


def _desktop(app: FastAPI) -> TestClient:
    return TestClient(app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 51000))


def _lan_phone(app: FastAPI, *, peer: str = "192.168.1.55") -> TestClient:
    return TestClient(app, base_url="http://192.168.1.10:8000", client=(peer, 52000))


def _csrf_headers(client: TestClient) -> dict[str, str]:
    return {
        "Origin": str(client.base_url).rstrip("/"),
        "X-CSRF-Token": client.cookies["companion_csrf"],
    }


def test_g_i10_every_http_route_declares_explicit_role_guard_or_is_public_bootstrap() -> None:
    """G-I10 default-deny invariant: traverse EVERY HTTP route on app.routes."""
    inspected_http = 0
    missing_role_guard: list[str] = []
    parent_write_violations: list[str] = []
    guest_non_competition_violations: list[str] = []

    for full_path, route, inherited in _iter_api_routes(default_app.routes):
        if not isinstance(route, APIRoute):
            continue
        methods = sorted(m for m in (route.methods or set()) if m not in {"OPTIONS"})
        declared = _extract_declared_roles(route, inherited)

        for method in methods:
            inspected_http += 1
            if (method, full_path) in PUBLIC_HTTP_ALLOWLIST:
                continue
            if not declared:
                missing_role_guard.append(f"{method} {full_path}")
                continue
            all_roles = {role for roles in declared for role in roles}
            if method in MUTATING_METHODS and "parent_ro" in all_roles:
                parent_write_violations.append(f"{method} {full_path}")
            if any(role.startswith("guest:") for role in all_roles) and "/rooms/" not in full_path:
                guest_non_competition_violations.append(f"{method} {full_path}")

    assert inspected_http > 100, f"Expected full route traversal, only found {inspected_http} HTTP routes"
    assert missing_role_guard == [], f"Routes missing explicit role dependency: {missing_role_guard}"
    assert parent_write_violations == [], f"Mutating routes must never allow parent_ro: {parent_write_violations}"
    assert guest_non_competition_violations == [], (
        f"Non-competition routes must never allow guest roles: {guest_non_competition_violations}"
    )


def test_default_deny_empty_require_roles_rejects_even_owner(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _build_lan_app(tmp_path, monkeypatch, lan=False)

    @app.get("/api/v2/_test/locked-down")
    def locked_down(_: SessionPrincipal = Depends(require_roles())) -> dict[str, bool]:
        return {"ok": True}

    with _desktop(app) as desktop:
        assert desktop.post("/api/v2/session/bootstrap").status_code == 200
        denied = desktop.get("/api/v2/_test/locked-down")
        assert denied.status_code == 403
        assert denied.json()["code"] == "role_forbidden"


def test_parent_ro_pairing_is_direct_without_pin_gate_and_blocks_all_writes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _build_lan_app(tmp_path, monkeypatch, lan=True)

    @app.get("/api/v2/_test/parent-report")
    def parent_report(principal: SessionPrincipal = Depends(require_roles("owner", "parent_ro"))) -> dict[str, str]:
        return {"viewer": principal.role}

    @app.post("/api/v2/_test/misconfigured-parent-write")
    def misconfigured_parent_write(
        principal: SessionPrincipal = Depends(require_roles("owner", "parent_ro")),
    ) -> dict[str, str]:
        return {"actor": principal.role}

    with _desktop(app) as desktop, _lan_phone(app, peer="192.168.1.60") as parent_phone, _lan_phone(
        app, peer="192.168.1.61"
    ) as owner_phone:
        # Desktop owner bootstraps and initiates parent read-only pairing directly (NO PIN gate!).
        assert desktop.post("/api/v2/session/bootstrap").status_code == 200
        created = desktop.post(
            "/api/v2/system/mobile-access/parent-pairing",
            headers=_csrf_headers(desktop),
        )
        assert created.status_code == 200
        body = created.json()
        assert body["enabled"] is True
        assert body["role"] == "parent_ro"
        assert body["active_ticket"] is True
        assert body["pair_pin"] is not None and len(body["pair_pin"]) == 6
        assert body["pair_url"] is not None and "role=parent_ro" in body["pair_url"]
        assert len(body["qr_modules"]) >= 21

        # Owner's own mobile phone pairing still works independently.
        owner_mobile_info = desktop.get("/api/v2/system/mobile-access").json()
        assert owner_phone.post("/api/v2/session/pair", json={"pin": owner_mobile_info["pair_pin"]}).status_code == 200
        assert owner_phone.get("/api/v2/session/me").json() == {"role": "owner", "scope": None, "read_only": False}

        # Owner mobile phone CANNOT create or view parent pairing secrets (desktop loopback required).
        assert owner_phone.post(
            "/api/v2/system/mobile-access/parent-pairing",
            headers=_csrf_headers(owner_phone),
        ).status_code == 403
        mobile_parent_view = owner_phone.get("/api/v2/system/mobile-access/parent-pairing").json()
        assert mobile_parent_view["pair_pin"] is None
        assert mobile_parent_view["pair_url"] is None

        # Parent phone pairs via QR token -> receives parent_ro cookie.
        parent_token_param = parse_qs(urlsplit(body["pair_url"]).query)["pair"][0]
        paired = parent_phone.post(
            "/api/v2/session/pair",
            json={"token": parent_token_param, "role": "parent_ro"},
            headers={"Origin": "http://192.168.1.10:8000"},
        )
        assert paired.status_code == 200
        assert paired.json()["state"] == "ready"

        # Single-use: replaying the parent pairing token fails immediately.
        replay = parent_phone.post("/api/v2/session/pair", json={"token": parent_token_param, "role": "parent_ro"})
        assert replay.status_code == 401
        assert replay.json()["code"] == "pairing_code_invalid"

        # Reloading /session/bootstrap keeps parent_ro and NEVER escalates to owner.
        reloaded = parent_phone.post(
            "/api/v2/session/bootstrap",
            headers={"Origin": "http://192.168.1.10:8000"},
        )
        assert reloaded.status_code == 200
        assert reloaded.json()["state"] == "ready"

        # Parent CAN read explicitly allowed read-only endpoints.
        me = parent_phone.get("/api/v2/session/me")
        assert me.status_code == 200
        assert me.json() == {"role": "parent_ro", "scope": None, "read_only": True}
        assert parent_phone.get("/api/v2/_test/parent-report").json() == {"viewer": "parent_ro"}

        # Parent gets 403 role_forbidden on owner-only reads and ALL writes (even with valid CSRF!).
        for method, path, payload in (
            ("GET", "/api/v2/courses", None),
            ("GET", "/api/v2/settings", None),
            ("GET", "/api/v2/providers/connections", None),
            ("GET", "/api/v2/system/mobile-access", None),
            ("POST", "/api/v2/courses", {"name": "Blocked", "goal": "No write"}),
            ("PUT", "/api/v2/settings", {"analysis_concurrency": 2}),
            ("POST", "/api/v2/_test/misconfigured-parent-write", {}),
        ):
            headers = _csrf_headers(parent_phone) if method in MUTATING_METHODS else {}
            resp = parent_phone.request(method, path, json=payload, headers=headers)
            assert resp.status_code == 403, f"Expected 403 for parent_ro on {method} {path}, got {resp.status_code}"
            assert resp.json()["code"] == "role_forbidden"

        # Parent token cannot mint realtime WebSocket tickets.
        container = app.dependency_overrides[get_container]()
        raw_parent_token = container.vault.issue_parent_token()
        with pytest.raises(VaultLockedError):
            container.vault.issue_realtime_ticket(raw_parent_token, session_id="lesson-1")

        # Desktop revoking parent sessions revokes parent_ro without dropping owner desktop or owner mobile!
        assert desktop.get("/api/v2/system/mobile-access/parent-pairing").json()["active_parent_sessions"] == 2
        revoked = desktop.post(
            "/api/v2/system/mobile-access/revoke-parent-sessions",
            headers=_csrf_headers(desktop),
        )
        assert revoked.status_code == 200
        assert revoked.json()["revoked"] == 2

        assert parent_phone.get("/api/v2/session/me").status_code == 401
        assert owner_phone.get("/api/v2/courses").status_code == 200
        assert desktop.get("/api/v2/courses").status_code == 200


def test_session_token_expiry_rejects_expired_owner_and_parent_tokens(client: TestClient) -> None:
    vault = get_container().vault
    vault.bootstrap()
    expired_owner = vault.issue_owner_token(ttl_seconds=-5)
    expired_parent = vault.issue_parent_token(ttl_seconds=-5)

    resp_owner = client.get("/api/v2/courses", headers={"Authorization": f"Bearer {expired_owner}"})
    assert resp_owner.status_code == 401
    assert resp_owner.json()["code"] == "owner_session_invalid"

    resp_parent = client.get("/api/v2/session/me", headers={"Authorization": f"Bearer {expired_parent}"})
    assert resp_parent.status_code == 401
    assert resp_parent.json()["code"] == "owner_session_invalid"


def test_lan_guest_room_tokens_are_in_memory_room_bound_rate_limited_and_instantly_revoked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _build_lan_app(tmp_path, monkeypatch, lan=True)

    @app.get("/api/v2/rooms/{room_id}/state")
    def room_state(
        room_id: str,
        principal: SessionPrincipal = Depends(require_guest_room("room_id")),
    ) -> dict[str, str]:
        return {"room_id": room_id, "role": principal.role}

    @app.get("/api/v2/rooms/{room_id}/host-or-guest")
    def room_host_or_guest(
        room_id: str,
        principal: SessionPrincipal = Depends(require_guest_room("room_id", allow_owner=True)),
    ) -> dict[str, str]:
        return {"room_id": room_id, "role": principal.role}

    with _desktop(app) as desktop, _lan_phone(app, peer="192.168.1.70") as guest_phone:
        assert desktop.post("/api/v2/session/bootstrap").status_code == 200
        container = app.dependency_overrides[get_container]()

        # Open two LAN rooms in memory (no vault or owner_sessions rows created).
        before_sessions = container.repository.list_owner_session_hashes()
        room_a = container.guest_tokens.open_room("room-a", ttl_seconds=300, max_requests_per_window=4)
        room_b = container.guest_tokens.open_room("room-b", ttl_seconds=300, max_requests_per_window=4)
        assert container.repository.list_owner_session_hashes() == before_sessions

        # Reusable while room is open (room token AND multiple join_with_code guests work).
        headers_a = {"X-Guest-Token": room_a.token}
        r1 = guest_phone.get("/api/v2/rooms/room-a/state", headers=headers_a)
        assert r1.status_code == 200
        assert r1.json() == {"room_id": "room-a", "role": "guest:room-a"}
        assert "companion_owner_session" not in guest_phone.cookies

        guest_tok_1, _ = container.guest_tokens.join_with_code("room-a", room_a.join_code, nickname="Alice")
        guest_tok_2, _ = container.guest_tokens.join_with_code("room-a", room_a.join_code, nickname="Bob")
        assert guest_phone.get("/api/v2/rooms/room-a/state", headers={"Authorization": f"Bearer {guest_tok_1}"}).status_code == 200
        assert guest_phone.get("/api/v2/rooms/room-a/state", headers={"Authorization": f"Bearer {guest_tok_2}"}).status_code == 200

        # Room isolation: room-a token gets 403 on room-b.
        cross_room = guest_phone.get("/api/v2/rooms/room-b/state", headers=headers_a)
        assert cross_room.status_code == 403
        assert cross_room.json()["code"] == "role_forbidden"

        # Guest tokens CANNOT access owner endpoints (403 role_forbidden via both Bearer and X-Guest-Token).
        for guest_headers in (headers_a, {"Authorization": f"Bearer {guest_tok_1}"}):
            owner_resp = guest_phone.get("/api/v2/courses", headers=guest_headers)
            assert owner_resp.status_code == 403
            assert owner_resp.json()["code"] == "role_forbidden"

        # Non-LAN public client IP is rejected even with a valid guest token.
        public_client = TestClient(app, base_url="http://192.168.1.10:8000", client=("198.51.100.9", 53000))
        pub_resp = public_client.get("/api/v2/rooms/room-a/state", headers=headers_a)
        assert pub_resp.status_code == 403
        assert pub_resp.json()["code"] == "lan_origin_denied"

        # Rate limit triggers 429 guest_rate_limited once window budget (4) is exceeded for peer 192.168.1.70.
        r4 = guest_phone.get("/api/v2/rooms/room-a/state", headers=headers_a)
        assert r4.status_code == 200
        r5 = guest_phone.get("/api/v2/rooms/room-a/state", headers=headers_a)
        assert r5.status_code == 429
        assert r5.json()["code"] == "guest_rate_limited"

        # Owner can access allow_owner=True competition room endpoint.
        host_resp = desktop.get("/api/v2/rooms/room-b/host-or-guest")
        assert host_resp.status_code == 200
        assert host_resp.json() == {"room_id": "room-b", "role": "owner"}

        # Instant invalidation on room close: both room token and all joined guest tokens immediately fail!
        removed = container.guest_tokens.close_room("room-a")
        assert removed == 3
        for stale_headers in (headers_a, {"Authorization": f"Bearer {guest_tok_1}"}, {"Authorization": f"Bearer {guest_tok_2}"}):
            closed_resp = guest_phone.get("/api/v2/rooms/room-a/state", headers=stale_headers)
            assert closed_resp.status_code == 401
            assert closed_resp.json()["code"] == "guest_token_invalid"

        # Room B remains open and unaffected.
        assert guest_phone.get("/api/v2/rooms/room-b/state", headers={"X-Guest-Token": room_b.token}).status_code == 200


def test_guest_token_manager_expiry_rate_limit_and_lan_disabled(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = [100.0]
    manager = GuestTokenManager(clock=lambda: now[0])
    access = manager.open_room("room-1", ttl_seconds=10.0, max_requests_per_window=2, window_seconds=60.0)
    assert manager.is_room_open("room-1")

    p1 = manager.validate_token(access.token, room_id="room-1", client_id="192.168.1.2")
    assert p1.role == "guest:room-1"
    manager.validate_token(access.token, room_id="room-1", client_id="192.168.1.2")
    with pytest.raises(GuestRateLimitedError):
        manager.validate_token(access.token, room_id="room-1", client_id="192.168.1.2")

    with pytest.raises(GuestRoomForbiddenError):
        manager.validate_token(access.token, room_id="room-2", client_id="192.168.1.3")

    # Advance clock past TTL -> instant expiration.
    now[0] = 115.0
    with pytest.raises(GuestTokenExpiredError):
        manager.validate_token(access.token, room_id="room-1", client_id="192.168.1.4")
    assert not manager.is_room_open("room-1")
    with pytest.raises(GuestTokenInvalidError):
        manager.validate_token(access.token, room_id="room-1", client_id="192.168.1.4")

    # Guest room routes reject when LAN mode is disabled.
    lan_off_app = _build_lan_app(tmp_path / "lan_off", monkeypatch, lan=False)

    @lan_off_app.get("/api/v2/rooms/{room_id}/state")
    def room_state_off(
        room_id: str,
        _: SessionPrincipal = Depends(require_guest_room("room_id")),
    ) -> dict[str, str]:
        return {"room_id": room_id}

    with _desktop(lan_off_app) as desktop:
        resp = desktop.get("/api/v2/rooms/room-1/state", headers={"X-Guest-Token": "any"})
        assert resp.status_code == 403
        assert resp.json()["code"] == "lan_access_disabled"

    # Metadata contract check on require_owner.
    assert getattr(require_owner, "allowed_roles", None) == ("owner",)


def test_parent_ro_pairing_locks_out_after_five_wrong_roleless_guesses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _build_lan_app(tmp_path, monkeypatch, lan=True)
    with _desktop(app) as desktop, _lan_phone(app, peer="192.168.1.80") as attacker:
        assert desktop.post("/api/v2/session/bootstrap").status_code == 200
        owner_info = desktop.get("/api/v2/system/mobile-access").json()
        parent_info = desktop.post(
            "/api/v2/system/mobile-access/parent-pairing",
            headers=_csrf_headers(desktop),
        ).json()
        real_parent_pin = parent_info["pair_pin"]
        real_owner_pin = owner_info["pair_pin"]
        assert real_parent_pin is not None and real_owner_pin is not None

        wrong_pin = next(
            candidate
            for candidate in ("000000", "111111", "222222")
            if candidate not in {real_parent_pin, real_owner_pin}
        )

        # 4 wrong guesses omitting `role` fail with 401; 5th locks out BOTH active tickets.
        for _ in range(4):
            resp = attacker.post("/api/v2/session/pair", json={"pin": wrong_pin})
            assert resp.status_code == 401
            assert resp.json()["code"] == "pairing_code_invalid"

        fifth = attacker.post("/api/v2/session/pair", json={"pin": wrong_pin})
        assert fifth.status_code == 429
        assert fifth.json()["code"] == "pairing_rate_limited"

        # Even presenting the originally valid parent PIN (with or without role) is now locked out!
        retry_roleless = attacker.post("/api/v2/session/pair", json={"pin": real_parent_pin})
        assert retry_roleless.status_code == 429
        assert retry_roleless.json()["code"] == "pairing_rate_limited"

        retry_explicit = attacker.post(
            "/api/v2/session/pair",
            json={"pin": real_parent_pin, "role": "parent_ro"},
        )
        assert retry_explicit.status_code == 429
        assert retry_explicit.json()["code"] == "pairing_rate_limited"

        # Desktop status reports parent pairing locked and hides secrets.
        parent_status = desktop.get("/api/v2/system/mobile-access/parent-pairing").json()
        assert parent_status["pairing_locked"] is True
        assert parent_status["pair_pin"] is None
        assert parent_status["pair_url"] is None


def test_loopback_bootstrap_replaces_parent_cookie_and_lan_bootstrap_never_mints_on_revoked_session(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _build_lan_app(tmp_path, monkeypatch, lan=True)
    with _desktop(app) as desktop, _lan_phone(app, peer="192.168.1.81") as lan_client:
        assert desktop.post("/api/v2/session/bootstrap").status_code == 200
        container = app.dependency_overrides[get_container]()

        # 1. Loopback desktop holding a parent_ro cookie must recover to owner on /session/bootstrap.
        parent_tok = container.vault.issue_parent_token()
        desktop.cookies.clear()
        desktop.cookies.set(
            "companion_owner_session",
            container.vault.protect_browser_token(parent_tok),
            domain="127.0.0.1",
            path="/",
        )
        assert desktop.get("/api/v2/session/me").json()["role"] == "parent_ro"

        recovered = desktop.post("/api/v2/session/bootstrap")
        assert recovered.status_code == 200
        assert recovered.json()["state"] == "ready"
        assert any(h.startswith("companion_owner_session=") for h in recovered.headers.get_list("set-cookie"))
        assert desktop.get("/api/v2/session/me").json() == {"role": "owner", "scope": None, "read_only": False}

        # 2. LAN bootstrap must NEVER mint a session if the existing session vanishes mid-request.
        parent_info = desktop.post(
            "/api/v2/system/mobile-access/parent-pairing",
            headers=_csrf_headers(desktop),
        ).json()
        assert lan_client.post(
            "/api/v2/session/pair",
            json={"pin": parent_info["pair_pin"], "role": "parent_ro"},
        ).status_code == 200
        sessions_before = container.repository.list_owner_session_hashes()

        real_resolve = container.vault.resolve_session
        calls = 0

        def race_revoke_resolve(token: str):
            nonlocal calls
            calls += 1
            result = real_resolve(token)
            if calls == 1:
                # Simulate revocation/expiry between bootstrap check and _complete_session.
                container.vault.revoke_parent_sessions()
            return result

        monkeypatch.setattr(container.vault, "resolve_session", race_revoke_resolve)
        raced = lan_client.post(
            "/api/v2/session/bootstrap",
            headers={"Origin": "http://192.168.1.10:8000"},
        )
        assert raced.status_code == 200
        assert raced.json()["state"] == "pairing_required"
        assert "set-cookie" not in raced.headers
        assert len(container.repository.list_owner_session_hashes()) < len(sessions_before)
