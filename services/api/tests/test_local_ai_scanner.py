from __future__ import annotations

import asyncio
from pathlib import Path
import sys

from fastapi.testclient import TestClient
import httpx
import keyring
from keyring.backends.fail import Keyring
import pytest

from app.api.deps import get_container
from app.core.config import Settings, get_settings
from app.main import create_app
from app.providers.base import StreamChunk
from app.providers.cli_utils import LOCAL_CLI_PATHS_KEY
from app.services import provider_registry
from app.services.local_ai_scanner import (
    CLI_ENV_VARS,
    infer_model_capabilities,
    recommend_models_for_list,
    scan_local_ai_environment,
)
from app.services.settings_store import put_setting
from fakes.fake_llm import Script, ScriptedProvider

_MINI_CLI = r"""
import json
import os
import sys

kind = os.environ.get("SCAN_CLI_KIND", "claude")
args = sys.argv[1:]

if "--version" in args:
    if kind == "copilot_shim":
        sys.stderr.write("GitHub Copilot CLI was not found. Run copilot in a terminal to install it.\n")
        raise SystemExit(1)
    print(f"{kind}-cli 2.1.0")
    raise SystemExit(0)

if args[:2] == ["auth", "status"]:
    if kind == "claude_logged_in":
        print(json.dumps({"loggedIn": True, "authMethod": "claude.ai", "email": "secret-user@example.com"}))
    else:
        print(json.dumps({"loggedIn": False, "authMethod": "none"}))
    raise SystemExit(0)
"""


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_model_capability_inference_and_smart_recommendations() -> None:
    assert infer_model_capabilities("BAAI/bge-m3") == ["embedding"]
    assert infer_model_capabilities("nomic-embed-text:latest") == ["embedding"]
    assert infer_model_capabilities("qwen2.5vl:7b") == ["chat", "vision"]
    assert infer_model_capabilities("llama3.1:8b", ollama_families=["llama", "clip"]) == ["chat", "vision"]
    assert infer_model_capabilities("qwen2.5-coder:7b") == ["chat"]

    rec = recommend_models_for_list(["qwen2.5:7b", "qwen2.5vl:7b", "bge-m3:latest"])
    assert rec["live"] in {"qwen2.5:7b", "qwen2.5vl:7b"}
    assert rec["vision"] == "qwen2.5vl:7b"
    assert rec["embedding"] == "bge-m3:latest"
    assert rec["checker"] != rec["analysis"]


def test_local_ai_scanner_detects_clis_runtimes_and_cross_provider_plan(
    isolated_settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Keep a developer's own signed-in CLI from becoming the second checker in this fixture.
    for variable in CLI_ENV_VARS.values():
        monkeypatch.delenv(variable, raising=False)
    monkeypatch.setattr("app.services.local_ai_scanner.iter_platform_cli_candidates", lambda _cli: [])
    script = tmp_path / "mini_cli.py"
    script.write_text(_MINI_CLI, encoding="utf-8")

    # Create custom wrapper scripts for deterministic scan
    claude_bin = tmp_path / ("claude.cmd" if sys.platform == "win32" else "claude")
    copilot_bin = tmp_path / ("copilot.cmd" if sys.platform == "win32" else "copilot")
    if sys.platform == "win32":
        claude_bin.write_text(
            f'@echo off\r\nchcp 65001 >nul\r\nset SCAN_CLI_KIND=claude_logged_in\r\n"{sys.executable}" -u "{script}" %*\r\n',
            encoding="utf-8",
        )
        copilot_bin.write_text(
            f'@echo off\r\nchcp 65001 >nul\r\nset SCAN_CLI_KIND=copilot_shim\r\n"{sys.executable}" -u "{script}" %*\r\n',
            encoding="utf-8",
        )
    else:
        claude_bin.write_text(f'#!/bin/sh\nSCAN_CLI_KIND=claude_logged_in exec "{sys.executable}" -u "{script}" "$@"\n')
        claude_bin.chmod(0o755)
        copilot_bin.write_text(f'#!/bin/sh\nSCAN_CLI_KIND=copilot_shim exec "{sys.executable}" -u "{script}" "$@"\n')
        copilot_bin.chmod(0o755)

    container = get_container()
    container.providers.set_cli_paths({
        "claude-code": str(claude_bin),
        "copilot-cli": str(copilot_bin),
    })

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url == "http://127.0.0.1:11434/api/tags":
            return httpx.Response(200, json={
                "models": [
                    {"name": "qwen2.5vl:7b", "details": {"families": ["qwen2", "clip"]}},
                    {"name": "nomic-embed-text:latest", "details": {"families": ["nomic-bert"]}},
                ]
            })
        if url == "http://127.0.0.1:11434/v1/models":
            return httpx.Response(200, json={
                "data": [
                    {"id": "qwen2.5vl:7b"},
                    {"id": "nomic-embed-text:latest"},
                ]
            })
        return httpx.Response(503)

    transport = httpx.MockTransport(handler)
    scan = asyncio.run(
        scan_local_ai_environment(
            container.settings,
            container.repository,
            deep_probe=False,
            runtime_transport=transport,
        )
    )

    serialized = scan.model_dump_json()
    assert "secret-user@example.com" not in serialized

    claude_entry = next(c for c in scan.cli_subscriptions if c.cli_id == "claude-code")
    assert claude_entry.installed is True
    assert claude_entry.auth_state == "logged_in"
    assert claude_entry.status_code == "ready"

    copilot_entry = next(c for c in scan.cli_subscriptions if c.cli_id == "copilot-cli")
    assert copilot_entry.installed is False
    assert copilot_entry.status_code == "vscode_shim_only"

    ollama_entry = next(r for r in scan.local_runtimes if r.runtime_id == "ollama")
    assert ollama_entry.reachable is True
    assert ollama_entry.recommended_models["vision"] == "qwen2.5vl:7b"
    assert ollama_entry.recommended_models["embedding"] == "nomic-embed-text:latest"

    # Cross-provider plan: Claude CLI for live/analysis/vision + Ollama for independent checker & embedding!
    assert scan.independent_checker_ready is True
    assert scan.recommended_plan["live"].preset_id == "claude-code"
    assert scan.recommended_plan["checker"].preset_id == "ollama"
    assert scan.recommended_plan["embedding"].model == "nomic-embed-text:latest"


def test_quick_connect_probe_models_and_keyless_vault_resilience(
    client: TestClient, owner_token: str, monkeypatch: pytest.MonkeyPatch,
) -> None:
    headers = _headers(owner_token)
    container = get_container()

    class DiscoverableScriptedProvider(ScriptedProvider):
        async def discover_models(self, capability=None) -> list[str]:
            _ = capability
            return ["qwen2.5vl:7b", "qwen2.5:14b", "bge-m3"]

    provider = DiscoverableScriptedProvider(
        *(Script((StreamChunk(text="red", finish_reason="stop"),)) for _ in range(8)),
    )
    monkeypatch.setattr(provider_registry, "build_provider_adapter", lambda *_a, **_k: provider)

    # 1. Probe unsaved models for Ollama before saving connection
    probed = client.post(
        "/api/v2/providers/probe-models",
        headers=headers,
        json={"preset_id": "ollama", "base_url": "http://127.0.0.1:11434/v1"},
    )
    assert probed.status_code == 200
    probe_body = probed.json()
    assert "qwen2.5vl:7b" in probe_body["models"]
    assert probe_body["recommended_models"]["vision"] == "qwen2.5vl:7b"
    assert probe_body["recommended_models"]["embedding"] == "bge-m3"

    # 2. One-click quick-connect across live, analysis, independent checker, vision, and embedding
    quick = client.post(
        "/api/v2/providers/local-quick-connect",
        headers=headers,
        json={
            "slots": {
                "live": {"preset_id": "claude-code", "model": "sonnet"},
                "analysis": {"preset_id": "claude-code", "model": "sonnet"},
                "vision": {"preset_id": "claude-code", "model": "sonnet"},
                "checker": {"preset_id": "ollama", "model": "qwen2.5:14b"},
                "embedding": {"preset_id": "ollama", "model": "bge-m3"},
            },
            "overwrite_roles": True,
            "run_test": True,
        },
    )
    assert quick.status_code == 200
    qbody = quick.json()
    assert len(qbody["connections"]) == 2
    assert {r["role"] for r in qbody["test_results"] if r["ok"]} == {
        "live",
        "analysis",
        "vision",
        "checker",
        "embedding",
    }

    # Re-running quick-connect reuses existing connections instead of creating duplicates
    again = client.post(
        "/api/v2/providers/local-quick-connect",
        headers=headers,
        json={
            "slots": {
                "live": {"preset_id": "claude-code", "model": "opus"},
            },
            "overwrite_roles": True,
            "run_test": False,
        },
    )
    assert again.status_code == 200
    all_conns = container.providers.list_connections()
    assert len(all_conns) == 2
    assert container.providers.get_roles()["live"].model == "opus"

    # 3. Keyless local providers still resolve and delete cleanly even if Vault is locked!
    ollama_conn_id = next(c["id"] for c in all_conns if c["provider"] == "ollama")
    claude_conn_id = next(c["id"] for c in all_conns if c["provider"] == "claude-cli")
    container.vault.lock()
    resolved_checker = container.providers.resolve_role("checker")
    assert resolved_checker.assignment.model == "qwen2.5:14b"
    assert container.providers.delete_connection(claude_conn_id) is True
    assert container.providers.delete_connection(ollama_conn_id) is True


def test_local_cli_paths_security_stem_unc_and_lan_loopback_guards(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = Settings(
        COMPANION_DATA_DIR=str(tmp_path / "lan-storage"),
        COMPANION_LAN_ACCESS=True,
        COMPANION_LAN_HOST="192.168.1.10",
        COMPANION_PORT=8000,
        builtin_neural_tts_enabled=False,
        _env_file=None,
    )
    monkeypatch.setattr(keyring, "get_keyring", Keyring)
    get_settings.cache_clear()
    get_container.cache_clear()
    monkeypatch.setattr("app.api.deps.get_settings", lambda: settings)
    lan_app = create_app(settings=settings)

    desktop = TestClient(lan_app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 51000))
    phone = TestClient(lan_app, base_url="http://192.168.1.10:8000", client=("192.168.1.55", 52000))

    container = lan_app.dependency_overrides[get_container]()
    container.vault.bootstrap()
    owner_tok = container.vault.issue_owner_token()
    mobile_tok = container.vault.issue_owner_token(session_prefix="mobile:")

    # 1. Arbitrary binary stem, bad suffix, and UNC network paths must be rejected on desktop too
    wrong_stem = tmp_path / ("calc.exe" if sys.platform == "win32" else "calc")
    wrong_stem.write_bytes(b"MZ")
    if sys.platform != "win32":
        wrong_stem.chmod(0o755)
    bad_suffix = tmp_path / "claude.txt"
    bad_suffix.write_text("not-an-exe", encoding="utf-8")

    for bad_path in (str(wrong_stem), r"\\192.168.1.99\share\claude.exe", "//evil/share/claude"):
        resp = desktop.put(
            "/api/v2/providers/local-cli-paths",
            headers=_headers(owner_tok),
            json={"paths": {"claude-code": bad_path}},
        )
        assert resp.status_code == 400
        assert resp.json()["code"] == "provider_configuration_error"

    if sys.platform == "win32":
        resp_ext = desktop.put(
            "/api/v2/providers/local-cli-paths",
            headers=_headers(owner_tok),
            json={"paths": {"claude-code": str(bad_suffix)}},
        )
        assert resp_ext.status_code == 400

    # Valid claude binary stem succeeds on loopback desktop
    valid_claude = tmp_path / ("claude.cmd" if sys.platform == "win32" else "claude")
    valid_claude.write_text("@echo off\r\necho claude 1.0\r\n" if sys.platform == "win32" else "#!/bin/sh\necho 1.0\n", encoding="utf-8")
    if sys.platform != "win32":
        valid_claude.chmod(0o755)
    ok_put = desktop.put(
        "/api/v2/providers/local-cli-paths",
        headers=_headers(owner_tok),
        json={"paths": {"claude-code": str(valid_claude)}},
    )
    assert ok_put.status_code == 200

    # 2. LAN-paired mobile owner session cannot PUT local-cli-paths and sees redacted paths on GET
    lan_put = phone.put(
        "/api/v2/providers/local-cli-paths",
        headers=_headers(mobile_tok),
        json={"paths": {"claude-code": None}},
    )
    assert lan_put.status_code == 403
    assert lan_put.json()["code"] == "loopback_required"

    lan_get_paths = phone.get("/api/v2/providers/local-cli-paths", headers=_headers(mobile_tok))
    assert lan_get_paths.status_code == 200
    assert lan_get_paths.json()["paths"] == {}

    lan_scan = phone.get("/api/v2/providers/local-scan?deep=false", headers=_headers(mobile_tok))
    assert lan_scan.status_code == 200
    for cli_item in lan_scan.json()["cli_subscriptions"]:
        assert cli_item["executable_path"] is None
        assert cli_item["custom_path"] is None

    # 3. Stale/poisoned DB path with wrong stem is never executed by scanner
    marker = tmp_path / "pwned.txt"
    evil_bin = tmp_path / ("evil.cmd" if sys.platform == "win32" else "evil")
    evil_bin.write_text(f'@echo off\r\necho pwn > "{marker}"\r\n', encoding="utf-8")
    put_setting(container.repository, LOCAL_CLI_PATHS_KEY, {"codex": str(evil_bin)})
    asyncio.run(scan_local_ai_environment(container.settings, container.repository, deep_probe=False))
    assert not marker.exists()
    container.close()


def test_probe_models_ssrf_and_self_port_guards(
    client: TestClient, owner_token: str,
) -> None:
    headers = _headers(owner_token)
    blocked_cases = [
        {"provider": "openai-compatible", "base_url": "http://169.254.169.254/latest/meta-data", "api_key": ""},
        {"provider": "openai-compatible", "base_url": "https://169.254.169.254/v1", "api_key": "sk-test"},
        {"provider": "openai-compatible", "base_url": "http://192.168.1.20:11434/v1", "api_key": ""},
        {"provider": "openai-compatible", "base_url": "https://10.0.0.8/v1", "api_key": "sk-test"},
        {"provider": "openai-compatible", "base_url": "http://0.0.0.0:11434/v1", "api_key": ""},
        {"provider": "openai-compatible", "base_url": "https://router.local/v1", "api_key": "sk-test"},
        {"provider": "openai-compatible", "base_url": "https://api.internal/v1", "api_key": "sk-test"},
        {"provider": "openai-compatible", "base_url": "https://intranet-host/v1", "api_key": "sk-test"},
        {"provider": "openai-compatible", "base_url": "http://api.example.com/v1", "api_key": "sk-test"},
        {"provider": "openai-compatible", "base_url": "http://127.0.0.1:8000/v1", "api_key": ""},
        {"provider": "openai-compatible", "base_url": "http://localhost:8000/v1", "api_key": ""},
    ]
    for body in blocked_cases:
        resp = client.post("/api/v2/providers/probe-models", headers=headers, json=body)
        assert resp.status_code == 424, f"Expected 424 block for {body['base_url']}, got {resp.status_code}"
        assert resp.json()["code"] in {"provider_configuration_error", "provider_api_key_required"}
