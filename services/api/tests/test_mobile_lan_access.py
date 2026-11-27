"""Tests for opt-in Mobile LAN mode, single-use pairing, QR matrix generation, and PWA static serving."""

from __future__ import annotations

from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import keyring
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from keyring.backends.fail import Keyring

from app.api.deps import get_container
from app.core.config import Settings, get_settings
from app.main import _serve_web, create_app
from app.services.browser_session import is_allowed_browser_origin
from app.services.mobile_access import is_private_lan_ip, is_valid_local_mdns_host
from app.services.qr_svg import encode_qr_modules


def _build_settings(tmp_path: Path, *, lan: bool, lan_host: str = "192.168.1.10", tls: bool = False) -> Settings:
    return Settings(
        COMPANION_DATA_DIR=str(tmp_path / "storage"),
        COMPANION_LAN_ACCESS=lan,
        COMPANION_LAN_HOST=lan_host,
        COMPANION_PORT=8000,
        COMPANION_TLS_ENABLED=tls,
        builtin_neural_tts_enabled=False,
        _env_file=None,
    )


def _make_app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, lan: bool, lan_host: str = "192.168.1.10", tls: bool = False):
    settings = _build_settings(tmp_path, lan=lan, lan_host=lan_host, tls=tls)
    monkeypatch.setattr(keyring, "get_keyring", Keyring)
    get_settings.cache_clear()
    get_container.cache_clear()
    monkeypatch.setattr("app.api.deps.get_settings", lambda: settings)
    return create_app(settings=settings), settings


def _desktop_client(app: FastAPI) -> TestClient:
    return TestClient(app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 51000))


def _lan_phone_client(app: FastAPI, *, host: str = "192.168.1.10", peer: str = "192.168.1.55") -> TestClient:
    return TestClient(app, base_url=f"http://{host}:8000", client=(peer, 52000))


def _csrf_headers(client: TestClient) -> dict[str, str]:
    return {
        "Origin": str(client.base_url).rstrip("/"),
        "X-CSRF-Token": client.cookies["companion_csrf"],
    }


def test_default_loopback_mode_rejects_lan_peers_and_exposes_disabled_mobile_status(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    app, _ = _make_app(tmp_path, monkeypatch, lan=False)
    with _desktop_client(app) as desktop, _lan_phone_client(app) as phone:
        # Unauthenticated LAN peer is strictly denied when LAN mode is off.
        boot = phone.post("/api/v2/session/bootstrap")
        assert boot.status_code == 403
        assert boot.json()["code"] == "loopback_required"

        pair = phone.post("/api/v2/session/pair", json={"pin": "123456"})
        assert pair.status_code == 403
        assert pair.json()["code"] == "lan_access_disabled"

        # Desktop bootstrap preserves Strict cookies and reports mobile LAN disabled.
        d_boot = desktop.post("/api/v2/session/bootstrap")
        assert d_boot.status_code == 200
        assert d_boot.json()["state"] == "ready"
        assert all("samesite=strict" in header.lower() for header in d_boot.headers.get_list("set-cookie"))

        status = desktop.get("/api/v2/system/mobile-access")
        assert status.status_code == 200
        assert status.headers["cache-control"] == "no-store"
        body = status.json()
        assert body["enabled"] is False
        assert body["bind_host"] == "127.0.0.1"
        assert body["pair_pin"] is None
        assert body["pair_url"] is None
        assert body["qr_modules"] == []
        assert body["active_mobile_sessions"] == 0
        assert body["mic_requires_https_note"] is True
        assert "-Mobile" in body["launch_commands"]["powershell"]
        assert "--mobile" in body["launch_commands"]["posix"]

        rotate = desktop.post("/api/v2/system/mobile-access/rotate", headers=_csrf_headers(desktop))
        assert rotate.status_code == 403
        assert rotate.json()["code"] == "lan_access_disabled"


def test_lan_mode_end_to_end_qr_and_pin_pairing_session_isolation_and_revocation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    app, _ = _make_app(tmp_path, monkeypatch, lan=True, lan_host="192.168.1.10")
    with _desktop_client(app) as desktop, _lan_phone_client(app) as phone_a, _lan_phone_client(app, peer="192.168.1.56") as phone_b:
        # Before desktop bootstrap, an unauthenticated phone gets pairing_required without cookies.
        pre_boot = phone_a.post("/api/v2/session/bootstrap")
        assert pre_boot.status_code == 200
        assert pre_boot.json()["state"] == "pairing_required"
        assert "companion_owner_session" not in phone_a.cookies
        assert pre_boot.headers["cache-control"] == "no-store"

        # Public peer IP and spoofed external Host headers are strictly rejected.
        public_peer = TestClient(app, base_url="http://192.168.1.10:8000", client=("198.51.100.25", 53000))
        assert public_peer.post("/api/v2/session/bootstrap").status_code == 403
        assert public_peer.post("/api/v2/session/pair", json={"pin": "000000"}).status_code == 403

        rebound_host = TestClient(app, base_url="http://rebound.example:8000", client=("192.168.1.55", 53001))
        assert rebound_host.post("/api/v2/session/bootstrap").status_code == 403
        assert rebound_host.post("/api/v2/session/pair", json={"pin": "000000"}).status_code == 403

        # Desktop authenticates and fetches QR + PIN.
        assert desktop.post("/api/v2/session/bootstrap").json()["state"] == "ready"
        info = desktop.get("/api/v2/system/mobile-access").json()
        assert info["enabled"] is True
        assert info["bind_host"] == "0.0.0.0"
        assert info["base_url"] == "http://192.168.1.10:8000"
        assert info["pair_pin"] is not None and len(info["pair_pin"]) == 6 and info["pair_pin"].isdigit()
        assert info["pair_url"].startswith("http://192.168.1.10:8000/?pair=")
        assert len(info["qr_modules"]) >= 21
        assert all(len(row) == len(info["qr_modules"]) for row in info["qr_modules"])

        token = parse_qs(urlsplit(info["pair_url"]).query)["pair"][0]

        # Cross-origin pairing attempt is rejected even with valid token.
        bad_origin = phone_a.post(
            "/api/v2/session/pair",
            json={"token": token},
            headers={"Origin": "http://evil.example:8000"},
        )
        assert bad_origin.status_code == 403
        assert bad_origin.json()["code"] == "lan_origin_denied"

        # Phone A pairs via QR token.
        paired_a = phone_a.post(
            "/api/v2/session/pair",
            json={"token": token},
            headers={"Origin": "http://192.168.1.10:8000"},
        )
        assert paired_a.status_code == 200
        assert paired_a.json()["state"] == "ready"
        assert all("samesite=lax" in header.lower() for header in paired_a.headers.get_list("set-cookie"))

        # Replaying the same single-use token fails immediately.
        replay = phone_b.post("/api/v2/session/pair", json={"token": token})
        assert replay.status_code == 401
        assert replay.json()["code"] == "pairing_code_invalid"

        # Paired phone can reload (/bootstrap -> ready), read courses, and mutate with LAN Origin + CSRF.
        assert phone_a.post("/api/v2/session/bootstrap", headers={"Origin": "http://192.168.1.10:8000"}).json()["state"] == "ready"
        assert phone_a.get("/api/v2/courses").status_code == 200
        created = phone_a.post(
            "/api/v2/courses",
            json={"name": "手机配对测试课", "goal": "验证局域网写入"},
            headers=_csrf_headers(phone_a),
        )
        assert created.status_code == 201

        # Paired phone NEVER sees pairing secrets and CANNOT rotate, revoke, or change password.
        phone_status = phone_a.get("/api/v2/system/mobile-access")
        assert phone_status.status_code == 200
        assert phone_status.json()["pair_pin"] is None
        assert phone_status.json()["pair_url"] is None
        assert phone_status.json()["qr_modules"] == []
        assert phone_status.json()["active_mobile_sessions"] == 1

        assert phone_a.post("/api/v2/system/mobile-access/rotate", headers=_csrf_headers(phone_a)).status_code == 403
        assert phone_a.post("/api/v2/system/mobile-access/revoke-sessions", headers=_csrf_headers(phone_a)).status_code == 403
        assert phone_a.put(
            "/api/v2/settings/security/password",
            json={"password": "new-strong-password"},
            headers=_csrf_headers(phone_a),
        ).status_code == 403

        # Phone B pairs via freshly rotated 6-digit PIN (also tolerates whitespace formatting).
        next_info = desktop.get("/api/v2/system/mobile-access").json()
        pin = next_info["pair_pin"]
        paired_b = phone_b.post("/api/v2/session/pair", json={"pin": f"{pin[:3]} {pin[3:]}"})
        assert paired_b.status_code == 200
        assert paired_b.json()["state"] == "ready"

        assert desktop.get("/api/v2/system/mobile-access").json()["active_mobile_sessions"] == 2

        # Desktop revokes all mobile sessions without invalidating the desktop session.
        revoked = desktop.post("/api/v2/system/mobile-access/revoke-sessions", headers=_csrf_headers(desktop))
        assert revoked.status_code == 200
        assert revoked.json()["revoked"] == 2

        assert desktop.get("/api/v2/courses").status_code == 200
        assert phone_a.get("/api/v2/courses").status_code == 401
        assert phone_b.get("/api/v2/courses").status_code == 401
        assert phone_a.post("/api/v2/session/bootstrap").json()["state"] == "pairing_required"
        assert desktop.get("/api/v2/system/mobile-access").json()["active_mobile_sessions"] == 0


def test_pairing_rate_limit_lockout_and_desktop_rotation_recovery(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    app, _ = _make_app(tmp_path, monkeypatch, lan=True, lan_host="192.168.1.10")
    with _desktop_client(app) as desktop, _lan_phone_client(app) as phone:
        assert desktop.post("/api/v2/session/bootstrap").status_code == 200
        initial = desktop.get("/api/v2/system/mobile-access").json()
        wrong_pin = "000000" if initial["pair_pin"] != "000000" else "999999"

        for _ in range(4):
            attempt = phone.post("/api/v2/session/pair", json={"pin": wrong_pin})
            assert attempt.status_code == 401
            assert attempt.json()["code"] == "pairing_code_invalid"

        locked = phone.post("/api/v2/session/pair", json={"pin": wrong_pin})
        assert locked.status_code == 429
        assert locked.json()["code"] == "pairing_rate_limited"

        # Even the previously issued PIN is rejected while locked out.
        still_locked = phone.post("/api/v2/session/pair", json={"pin": initial["pair_pin"]})
        assert still_locked.status_code == 429
        assert still_locked.json()["code"] == "pairing_rate_limited"

        locked_status = desktop.get("/api/v2/system/mobile-access").json()
        assert locked_status["pairing_locked"] is True
        assert locked_status["pair_pin"] is None
        assert locked_status["qr_modules"] == []

        # Desktop rotates to issue a fresh unlocked PIN that succeeds.
        rotated = desktop.post("/api/v2/system/mobile-access/rotate", headers=_csrf_headers(desktop))
        assert rotated.status_code == 200
        rotated_body = rotated.json()
        assert rotated_body["pairing_locked"] is False
        assert rotated_body["pair_pin"] is not None

        ok = phone.post("/api/v2/session/pair", json={"pin": rotated_body["pair_pin"]})
        assert ok.status_code == 200
        assert ok.json()["state"] == "ready"


def test_pairing_refuses_password_locked_vault_without_consuming_code(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    app1, _ = _make_app(tmp_path, monkeypatch, lan=True, lan_host="192.168.1.10")
    with _desktop_client(app1) as desktop1:
        assert desktop1.post("/api/v2/session/bootstrap").status_code == 200
        set_pw = desktop1.put(
            "/api/v2/settings/security/password",
            json={"password": "vault-password-123"},
            headers=_csrf_headers(desktop1),
        )
        assert set_pw.status_code == 200
        assert set_pw.json()["password_enabled"] is True

    # Restart app so the password-protected vault starts locked.
    app2, _ = _make_app(tmp_path, monkeypatch, lan=True, lan_host="192.168.1.10")
    with _desktop_client(app2) as desktop2, _lan_phone_client(app2) as phone:
        # Grab app2's own startup pairing PIN from its wired ServiceContainer.
        container2 = app2.dependency_overrides[get_container]()
        _, startup_pin, _ = container2.mobile_access.ensure_startup_pairing_info()
        assert startup_pin is not None

        refused = phone.post("/api/v2/session/pair", json={"pin": startup_pin})
        assert refused.status_code == 423
        assert refused.json()["code"] == "vault_locked"

        # Once desktop unlocks the vault, the unconsumed PIN works.
        unlocked = desktop2.post("/api/v2/session/unlock", json={"password": "vault-password-123"})
        assert unlocked.status_code == 200
        assert unlocked.json()["state"] == "ready"

        ok = phone.post("/api/v2/session/pair", json={"pin": startup_pin})
        assert ok.status_code == 200
        assert ok.json()["state"] == "ready"


def test_private_ip_mdns_and_origin_validation(tmp_path: Path) -> None:
    assert is_private_lan_ip("192.168.1.10") is True
    assert is_private_lan_ip("10.0.0.5") is True
    assert is_private_lan_ip("172.16.4.2") is True
    assert is_private_lan_ip("127.0.0.1") is False
    assert is_private_lan_ip("8.8.8.8") is False
    assert is_private_lan_ip("100.64.0.1") is False
    assert is_private_lan_ip("not-an-ip") is False

    assert is_valid_local_mdns_host("study-pc.local") is True
    assert is_valid_local_mdns_host("evil.example.com") is False
    assert is_valid_local_mdns_host(".local") is False

    disabled = _build_settings(tmp_path, lan=False, lan_host="192.168.1.10")
    enabled = _build_settings(tmp_path, lan=True, lan_host="study-pc.local")

    assert is_allowed_browser_origin("http://192.168.1.10:8000", "http", "192.168.1.10", 8000, disabled) is False
    assert is_allowed_browser_origin("http://192.168.1.10:8000", "http", "192.168.1.10", 8000, enabled) is True
    assert is_allowed_browser_origin("http://study-pc.local:8000", "http", "study-pc.local", 8000, enabled) is True
    assert is_allowed_browser_origin("http://other-host.local:8000", "http", "other-host.local", 8000, enabled) is False
    assert is_allowed_browser_origin("http://evil.example:8000", "http", "evil.example", 8000, enabled) is False


@pytest.mark.parametrize(
    "payload",
    [
        "http://10.0.0.5:8000/?pair=short",
        "http://192.168.1.10:8000/?pair=AbCdEfGhIjKlMnOpQrStUvWxYz0123456789-_abcd",
        "https://192.168.100.250:8443/?pair=" + "x" * 96,
    ],
)
def test_qr_encoder_produces_valid_iso18004_structure(payload: str) -> None:
    modules = encode_qr_modules(payload)
    size = len(modules)
    assert size >= 21 and (size - 17) % 4 == 0
    assert all(len(row) == size and set(row) <= {"0", "1"} for row in modules)

    # Verify all three 7x7 finder patterns (outer ring 1, inner ring 0, 3x3 center 1).
    def check_finder(top: int, left: int) -> None:
        for dr in range(7):
            for dc in range(7):
                expected = (
                    "1"
                    if (dr in (0, 6) or dc in (0, 6) or (2 <= dr <= 4 and 2 <= dc <= 4))
                    else "0"
                )
                assert modules[top + dr][left + dc] == expected

    check_finder(0, 0)
    check_finder(0, size - 7)
    check_finder(size - 7, 0)

    # Verify dark module at (size - 8, 8) and alternating timing strips along row/col 6.
    assert modules[size - 8][8] == "1"
    for i in range(8, size - 8):
        expected = "1" if i % 2 == 0 else "0"
        assert modules[6][i] == expected
        assert modules[i][6] == expected


def test_pwa_manifest_service_worker_and_icons_served_with_expected_headers(tmp_path: Path) -> None:
    dist = tmp_path / "apps/web/dist"
    (dist / "icons").mkdir(parents=True)
    (dist / "index.html").write_text("<title>Companion Space</title>", encoding="utf-8")
    (dist / "manifest.webmanifest").write_text('{"name":"Companion Space"}', encoding="utf-8")
    (dist / "sw.js").write_text("self.addEventListener('fetch', () => {});", encoding="utf-8")
    (dist / "icons/icon-192.png").write_bytes(b"\x89PNG\r\n\x1a\n")

    application = FastAPI()
    _serve_web(application, tmp_path)

    with TestClient(application) as browser:
        manifest = browser.get("/manifest.webmanifest")
        assert manifest.status_code == 200
        assert manifest.headers["content-type"].startswith("application/manifest+json")
        assert manifest.headers["cache-control"] == "no-cache"

        sw = browser.get("/sw.js")
        assert sw.status_code == 200
        assert sw.headers["content-type"].startswith("application/javascript")
        assert "no-store" in sw.headers["cache-control"]
        assert sw.headers["service-worker-allowed"] == "/"

        icon = browser.get("/icons/icon-192.png")
        assert icon.status_code == 200
        assert icon.headers["cache-control"] == "public, max-age=86400"

        # Unknown file with extension stays 404 instead of falling back to index.html.
        assert browser.get("/icons/missing.png").status_code == 404
