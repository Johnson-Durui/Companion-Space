from __future__ import annotations

import base64
import json
import mimetypes
import os
from pathlib import Path
from time import perf_counter

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.main import _serve_web, create_app
from fakes.e2e import BrowserHarnessGateway


def browser_client(isolated_settings, factory=None):
    return TestClient(
        create_app(gateway_factory=factory, settings=isolated_settings),
        base_url="http://127.0.0.1:8000",
        client=("127.0.0.1", 51000),
    )


def authenticate(client):
    state = client.post("/api/v2/session/bootstrap")
    assert state.status_code == 200
    assert state.json()["state"] == "ready"
    return {"Origin": str(client.base_url).rstrip("/"), "X-CSRF-Token": client.cookies["companion_csrf"]}


def stream_events(response):
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/x-ndjson")
    return [json.loads(line) for line in response.text.splitlines()]


def test_catalog_and_default_character_persist_across_a_fresh_app(isolated_settings):
    with browser_client(isolated_settings) as browser:
        headers = authenticate(browser)
        tutors = browser.get("/api/v2/characters").json()
        assert len(tutors) == 19
        assert all(tutor["schema_version"] == 3 for tutor in tutors)
        assert all(tutor["appearance"]["kind"] in {"portrait", "video_pack", "puppet"} for tutor in tutors)
        portrait = next(tutor for tutor in tutors if tutor["id"] == "tutor-chutang")
        assert browser.get(portrait["appearance"]["src"]).headers["content-type"] == "image/webp"
        legacy_path = f"/api/v1/characters/{portrait['id']}"
        assert browser.delete(legacy_path, headers=headers).status_code == 404
        changed = browser.put("/api/v2/settings/default-character", headers=headers, json={"character_id": portrait["id"]})
        assert changed.status_code == 200
        missing = browser.put("/api/v2/settings/default-character", headers=headers, json={"character_id": "retired"})
        assert missing.status_code == 404

    with browser_client(isolated_settings) as restarted:
        authenticate(restarted)
        assert restarted.get("/api/v2/settings").json()["default_character_id"] == portrait["id"]


def test_real_gateway_requests_configuration_when_no_model_is_connected(isolated_settings):
    with browser_client(isolated_settings) as browser:
        headers = authenticate(browser)
        response = browser.post("/api/v2/diagnostics/chat", headers=headers, json={"message": "你好"})
        events = stream_events(response)
        assert [event["type"] for event in events] == ["error"]
        assert events[0]["code"] == "model_role_missing"


def test_browser_fixture_exercises_role_settings_text_image_and_voice_fallback(isolated_settings):
    with browser_client(isolated_settings, BrowserHarnessGateway) as browser:
        headers = authenticate(browser)
        result = browser.post(
            "/api/v2/providers/connections", headers=headers,
            json={"provider": "openai-compatible", "base_url": "http://127.0.0.1:9183/v1", "label": "Isolated transport"},
        )
        assert result.status_code == 201
        connection_id = result.json()["id"]
        discovered = browser.get(f"/api/v2/providers/connections/{connection_id}/models")
        live, vision = discovered.json()["models"]
        roles = browser.put("/api/v2/settings/model-roles", headers=headers, json={
            "live": {"connection_id": connection_id, "model": live},
            "vision": {"connection_id": connection_id, "model": vision},
        })
        assert roles.status_code == 200
        tests = browser.post(f"/api/v2/providers/connections/{connection_id}/test", headers=headers)
        assert {result["role"] for result in tests.json() if result["ok"]} == {"live", "vision"}

        text = stream_events(browser.post("/api/v2/diagnostics/chat", headers=headers, json={"message": "ping"}))
        assert [event["type"] for event in text] == ["delta", "delta", "done"]
        data = base64.b64encode((isolated_settings.repo_root / "evals/fixtures/m1-vision.png").read_bytes()).decode("ascii")
        image_response = browser.post("/api/v2/diagnostics/chat", headers=headers, json={
            "message": "转写公式", "image": {"mime": "image/png", "data_b64": data},
        })
        assert "$x^2+1=0$" in "".join(event.get("text", "") for event in stream_events(image_response))
        bad = browser.post("/api/v2/diagnostics/chat", headers=headers, json={
            "message": "转写公式", "image": {"mime": "image/jpeg", "data_b64": data},
        })
        assert bad.status_code == 415

        preview = browser.post("/api/v2/tts/preview", headers=headers, json={"character_id": "tutor-xuechuan"})
        assert preview.json()["kind"] == "browser"
        assert preview.json()["warning"]
        assert preview.json()["audio_b64"] is None


def test_spa_fallback_revalidates_index_and_keeps_api_404(tmp_path):
    dist = tmp_path / "apps/web/dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "assets/bundle-q1w2e3r4.js").write_text("export {};", encoding="utf-8")
    (dist / "index.html").write_text("<title>Companion Space</title>", encoding="utf-8")
    application = FastAPI()
    _serve_web(application, tmp_path)

    with TestClient(application) as browser:
        page = browser.get("/settings/diagnostics")
        assert page.status_code == 200 and "<title>Companion Space</title>" in page.text
        assert page.headers["cache-control"] == "no-cache"
        asset = browser.get("/assets/bundle-q1w2e3r4.js")
        assert asset.status_code == 200 and "immutable" in asset.headers["cache-control"]
        assert browser.get("/api/v2/missing").status_code == 404
        assert browser.get("/assets/nonexistent.js").status_code == 404
        assert browser.get("/static/unknown/info").status_code == 404


@pytest.fixture()
def looked_up(monkeypatch):
    """Every path the operating system is asked about, before it answers."""
    seen: list[str] = []

    def record(module, name):
        original = getattr(module, name)

        def spy(path, *args, **kwargs):
            # Python opens its own source files when it writes a traceback.
            if not isinstance(path, int) and not os.fsdecode(path).endswith(".py"):
                seen.append(os.fsdecode(path))
            return original(path, *args, **kwargs)

        monkeypatch.setattr(module, name, spy)

    record(os.path, "realpath")
    record(os, "stat")
    return seen


# 192.0.2.0/24 is reserved for documentation: nobody answers there, so a single lookup takes about 20 seconds.
@pytest.mark.parametrize("address", [
    "/%5C%5C192.0.2.11%5Cshare%5Cx.png",
    "/%5c%5c192.0.2.12%5cshare%5cx.png",
    "/\\\\192.0.2.13\\share\\x.png",
    "///192.0.2.14/share/x.png",
    "/%2F%2F192.0.2.15%2Fshare%2Fx.png",
    "/%2f%5C192.0.2.16%5Cshare%2fx.png",
    "/%5C%5C192.0.2.17%40SSL%40443%5Cshare%5Cx.png",
    "/%5C%5C%3F%5CUNC%5C192.0.2.18%5Cshare%5Cx.png",
    "/%2F%2F%3F/UNC/192.0.2.19/share/x.png",
    "/%5C%5C.%5CUNC%5C192.0.2.20%5Cshare%5Cx.png",
    "/%5C%3F%3F%5CUNC%5C192.0.2.21%5Cshare%5Cx.png",
    "/assets/..%5C..%5C%5C192.0.2.22%5Cshare%5Cx.png",
    "/%5C%5C.%5CCOM1",
    "/%5CWindows%5Cwin.ini",
    "/C:/Windows/win.ini",
    "/C%3A%5CWindows%5Cwin.ini",
    "/C:win.ini",
    "/Z:/x.png",
    "/index.html::$DATA",
    "/index.html%3Aother",
    "/%2e%2e/%2e%2e/outside.txt",
    "/assets/%2E%2E/%2E%2E/outside.txt",
    "/index.html%00.png",
    "/CON", "/con", "/NUL", "/nul.txt", "/PRN.", "/assets/AUX", "/assets/aux%20.js", "/AUX/x",
    "/COM1", "/com9.js", "/COM0", "/COM%C2%B9", "/LPT1", "/lpt%C2%B2.txt", "/CONIN$", "/conout$.txt",
])
@pytest.mark.parametrize(("prefix", "folder"), [("", "apps/web/dist"), ("/static/avatars", "assets/avatars")])
def test_an_address_cannot_make_the_app_look_outside_its_folders(tmp_path, looked_up, prefix, folder, address):
    root = tmp_path / folder
    (root / "assets").mkdir(parents=True)
    (root / "index.html").write_text("<title>Companion Space</title>", encoding="utf-8")
    (tmp_path / "outside.txt").write_text("private", encoding="utf-8")
    application = FastAPI()
    _serve_web(application, tmp_path)

    with TestClient(application, raise_server_exceptions=False) as browser:
        for method in ("GET", "HEAD"):
            looked_up.clear()
            started = perf_counter()
            answer = browser.request(method, f"http://127.0.0.1:8000{prefix}{address}")
            assert perf_counter() - started < 1
            assert answer.status_code == 404
            assert [path for path in looked_up if not Path(path).is_relative_to(root)] == []


@pytest.mark.parametrize("address", [
    "/console", "/null", "/auxiliary", "/com", "/com10", "/lessons/nul-1", "/courses/3f0c-con/plan",
    "/settings/ai?tab=C:/x", "/tutors/%E6%A5%9A%E6%A3%A0",
])
def test_page_addresses_that_only_resemble_a_device_still_open(tmp_path, address):
    dist = tmp_path / "apps/web/dist"
    dist.mkdir(parents=True)
    (dist / "index.html").write_text("<title>Companion Space</title>", encoding="utf-8")
    application = FastAPI()
    _serve_web(application, tmp_path)

    with TestClient(application) as browser:
        page = browser.get(address)
        assert page.status_code == 200 and "<title>Companion Space</title>" in page.text


def test_windows_launcher_is_ascii_compatible(isolated_settings):
    root = isolated_settings.repo_root
    assert (root / "start.ps1").read_bytes().isascii()
    assert (root / "start.bat").read_bytes().isascii()


@pytest.mark.parametrize(("name", "kind"), [
    ("module-q1w2e3r4.js", "text/javascript"), ("worker.mjs", "text/javascript"), ("style.css", "text/css"),
    ("voice.wasm", "application/wasm"), ("tutor.webp", "image/webp"), ("letters.woff2", "font/woff2"),
    ("picture.svg", "image/svg+xml"), ("facts.json", "application/json"), ("film.webm", "video/webm"),
    ("app.webmanifest", "application/manifest+json"),
])
def test_files_keep_their_kind_whatever_windows_calls_them(tmp_path, name, kind):
    """Editors and other programs change the list of file types in the Windows registry."""
    dist = tmp_path / "apps/web/dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "assets" / name).write_bytes(b"x")
    (dist / "index.html").write_text("<title>Companion Space</title>", encoding="utf-8")
    mimetypes.add_type("text/plain", Path(name).suffix)
    application = FastAPI()
    _serve_web(application, tmp_path)
    with TestClient(application) as browser:
        answer = browser.get(f"/assets/{name}")
    assert answer.status_code == 200
    assert answer.headers["content-type"].partition(";")[0] == kind
