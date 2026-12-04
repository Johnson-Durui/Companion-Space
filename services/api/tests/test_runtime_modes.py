from __future__ import annotations

import asyncio

import pytest

from app.api.deps import get_container
from app.llm.presets import RoleAssignment
from app.providers.errors import MissingRoleError, OfflineProviderError
from app.providers.url_policy import is_loopback_endpoint
from app.services.provider_registry import ProviderRegistryService
from app.services.settings_store import put_setting
from app.voice.tts.engines import NeuralHealth, resolve_tts


def test_offline_roles_leave_online_configuration_intact(client, owner_token) -> None:
    container = get_container()
    online = container.providers
    cloud = online.save_connection(provider="openai-compatible", label="Remote", api_key="dummy-key")
    online_role = RoleAssignment(connection_id=cloud["id"], model="configured-remote-model")
    online.set_roles({"analysis": online_role})
    offline = ProviderRegistryService(container.repository, container.vault, offline=True)

    assert offline.get_roles() == {}
    with pytest.raises(MissingRoleError):
        offline.resolve_role("checker")
    with pytest.raises(OfflineProviderError):
        offline.set_roles({"live": online_role})
    with pytest.raises(OfflineProviderError):
        asyncio.run(offline.discover_models(cloud["id"]))
    with pytest.raises(OfflineProviderError):
        offline.save_connection(
            provider="ollama", label="Private server", base_url="http://192.168.1.3:11434/v1",
        )
    with pytest.raises(OfflineProviderError):
        offline.save_connection(provider="codex-app-server", label="Subscription")
    # A migrated or stale database value must be blocked when resolved as well.
    put_setting(container.repository, "offline_model_roles", {"analysis": online_role.model_dump()})
    with pytest.raises(OfflineProviderError):
        offline.resolve_role("checker")

    local = offline.save_connection(
        provider="ollama", label="Local", base_url="http://127.0.0.1:11434/v1",
    )
    local_role = RoleAssignment(connection_id=local["id"], model="installed-model")
    offline.set_roles({"live": local_role})
    resolved = offline.resolve_role("live")

    async def uses_system_proxy():
        async with resolved.adapter._client() as client:
            return client.trust_env

    assert asyncio.run(uses_system_proxy()) is False
    assert [entry["id"] for entry in offline.list_connections()] == [local["id"]]
    assert online.get_roles() == {"analysis": online_role}
    online.delete_connection(local["id"])
    assert offline.get_roles() == {}


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost:11434/v1",
        "http://192.168.1.100:11434",
        "http://127.0.0.1@example.com/",
        "http://127.0.0.1.example.com/",
        "http://127.0.0.1:bad",
    ],
)
def test_offline_loopback_validation_rejects_names_and_non_loopback(url) -> None:
    assert not is_loopback_endpoint(url)
    assert is_loopback_endpoint("http://[::1]:11434/v1")


def test_offline_voice_never_uses_external_or_browser_fallback(
    client, isolated_settings, owner_token, monkeypatch,
) -> None:
    headers = {"Authorization": f"Bearer {owner_token}"}
    container = get_container()
    monkeypatch.setattr(isolated_settings, "offline_mode", True)
    monkeypatch.setattr(isolated_settings, "builtin_neural_tts_enabled", True)
    for attr in ("resolve_zipvoice_tts_dir", "resolve_sherpa_tts_dir"):
        monkeypatch.setattr(f"app.voice.tts.engines.{attr}", lambda _settings: None)

    def external_disabled(*args, **kwargs):
        pytest.fail("offline voice reached an external engine")

    monkeypatch.setattr("app.voice.tts.engines.edge_engine", external_disabled)
    monkeypatch.setattr("app.voice.tts.engines._find_gemini_tts_credentials", external_disabled)
    monkeypatch.setattr(container.local_stt, "install", external_disabled)

    async def online_sidecar(*args, **kwargs):
        return NeuralHealth("ready", "model", "cuda", local_files_only=False)

    monkeypatch.setattr("app.voice.tts.engines.read_local_neural_health", online_sidecar)
    put_setting(container.repository, "voice_settings", {
        "characters": {"tutor-xuechuan": {"engine": "browser"}},
    })
    payload = {"character_id": "tutor-xuechuan", "voice_id": "zh-CN-XiaoxiaoNeural", "text": "Hello"}
    voice = client.post("/api/v2/voice/speak", headers=headers, json=payload)
    assert voice.status_code == 200
    assert voice.json()["kind"] == "unavailable"
    assert voice.json()["reason_code"] == "offline_tts_unavailable"
    assert voice.json()["engine"] == "text"

    preview = client.post("/api/v2/tts/preview", headers=headers, json=payload)
    assert preview.json()["kind"] == "unavailable"

    stt = client.put("/api/v2/voice/stt", headers=headers, json={
        "engine": "local_sherpa", "download_model": True,
    })
    assert stt.status_code == 409
    assert stt.json()["code"] == "offline_stt_only"

    runtime = client.get("/api/v2/settings/runtime?refresh=true", headers=headers)
    assert runtime.status_code == 200
    assert runtime.json()["mode"] == "offline"
    assert runtime.json()["capabilities"]["tts"]["label"] == "text"

    async def local_sidecar(*args, **kwargs):
        return NeuralHealth("ready", "model", "cuda", local_files_only=True)

    monkeypatch.setattr("app.voice.tts.engines.read_local_neural_health", local_sidecar)
    service, voice = asyncio.run(resolve_tts(container, "tutor-xuechuan"))
    assert voice.engine == "local_neural"
    assert service.final_fallback == "text"
    assert list(service.engines) == ["local_neural"]
