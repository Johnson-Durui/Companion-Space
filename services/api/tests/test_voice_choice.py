"""The tutor's words stay on this PC until the learner has chosen an online voice."""

from __future__ import annotations

import json

from fastapi.testclient import TestClient
import pytest

from app.api.deps import get_container
from app.llm.gateway import LLMGateway
from app.llm.presets import RoleAssignment
from app.main import create_app
from app.providers.errors import ProviderUnavailableError
from app.services.settings_store import put_setting
from app.voice.tts.pipeline import SpeechEngine, SpeechSynthesisError
from fakes.e2e import BrowserHarnessGateway, seed_classroom

TUTOR, OTHER_TUTOR = "tutor-xuechuan", "tutor-shenyan"
SENTENCE = "Force equals mass times acceleration."
ROOM = "/api/v2/lessons/browser-voice-lesson"


@pytest.fixture
def microsoft(monkeypatch):
    """Stand in for Microsoft's online voice and write down what reaches it."""
    heard = []

    class OnlineVoice:
        def __init__(self, text, voice, **_):
            heard.append((text, voice))

        async def stream(self):
            yield {"type": "audio", "data": b"online voice"}

    monkeypatch.setattr("app.voice.tts.edge.edge_tts.Communicate", OnlineVoice)
    return heard


@pytest.fixture
def learner(client, owner_token):
    client.headers["Authorization"] = f"Bearer {owner_token}"
    return client


def connect_model(*, online: bool) -> None:
    providers = get_container().providers
    if online:
        providers.save_connection(preset_id="deepseek", api_key="isolated-test-key")
    else:
        providers.save_connection(
            provider="ollama", label="Mine", base_url="http://127.0.0.1:11434/v1", role_models={"live": "installed"},
        )


def install_local_voice(monkeypatch, tmp_path, *, works: bool = True) -> None:
    async def synthesize(text, voice):
        if not works:
            raise SpeechSynthesisError("local_sherpa_tts", "The model cannot be loaded.")
        yield b"\x01\x02"

    engine = SpeechEngine("local_sherpa_tts", "pcm_s16le", synthesize, sample_rate_hz=24000)
    monkeypatch.setattr("app.voice.tts.engines.resolve_sherpa_tts_dir", lambda _settings: tmp_path)
    monkeypatch.setattr("app.voice.tts.engines.sherpa_runtime_available", lambda: True)
    monkeypatch.setattr("app.voice.tts.engines.local_sherpa_tts_engine", lambda *_, **__: engine)


def choose(learner, choice: str) -> dict:
    response = learner.put("/api/v2/voice/choice", json={"choice": choice})
    assert response.status_code == 200, response.text
    return response.json()


def state(learner, tutor: str = TUTOR) -> dict:
    return learner.get("/api/v2/voice/choice", params={"character_id": tutor}).json()


def speak(learner, tutor: str = TUTOR, **details) -> dict:
    response = learner.post("/api/v2/voice/speak", json={"character_id": tutor, "text": SENTENCE, **details})
    assert response.status_code == 200, response.text
    return response.json()


@pytest.mark.parametrize("online", [True, False], ids=["online model", "local model"])
def test_nothing_leaves_the_pc_before_a_choice(learner, microsoft, online):
    connect_model(online=online)
    assert speak(learner)["kind"] == "unavailable"
    assert speak(learner, voice_id="zh-CN-XiaoxiaoNeural")["kind"] == "unavailable"
    assert microsoft == []
    # With a model on this PC the learner has shown what they want, so the page has nothing to ask.
    assert state(learner) == {
        "ask": online, "choice": None, "engine": "browser", "leaves_this_pc": False, "service": None,
    }


def test_a_voice_on_this_pc_speaks_until_there_is_a_choice(learner, microsoft, monkeypatch, tmp_path):
    connect_model(online=True)
    install_local_voice(monkeypatch, tmp_path)
    spoken = speak(learner)
    assert (spoken["kind"], spoken["engine"]) == ("audio", "local_sherpa_tts")
    assert microsoft == []


def test_the_online_voice_speaks_when_it_was_chosen(learner, microsoft):
    connect_model(online=True)
    chosen = choose(learner, "online")
    assert chosen == {
        "ask": False, "choice": "online", "engine": "edge", "leaves_this_pc": True, "service": "Microsoft",
    }
    for tutor in (TUTOR, OTHER_TUTOR):
        assert speak(learner, tutor)["engine"] == "edge"
    assert [text for text, _ in microsoft] == [SENTENCE, SENTENCE]
    # Every tutor keeps their own voice.
    assert microsoft[0][1] != microsoft[1][1]
    assert state(learner, OTHER_TUTOR) == chosen


def test_the_choice_can_be_changed_and_keeps_the_voices_picked_for_single_tutors(learner, microsoft, monkeypatch, tmp_path):
    connect_model(online=True)
    install_local_voice(monkeypatch, tmp_path)
    picked = {"engine": "edge", "voice_id": "zh-CN-XiaoyiNeural"}
    learner.put("/api/v2/voice/settings", json={"default": None, "characters": {OTHER_TUTOR: picked}})
    choose(learner, "online")
    assert choose(learner, "this_pc")["engine"] == "local_sherpa_tts"
    assert speak(learner)["engine"] == "local_sherpa_tts"
    assert microsoft == []
    assert speak(learner, OTHER_TUTOR)["engine"] == "edge"
    assert microsoft == [(SENTENCE, "zh-CN-XiaoyiNeural")]


def test_captions_alone_are_a_choice_and_not_a_fault(learner, microsoft, monkeypatch, tmp_path):
    connect_model(online=True)
    install_local_voice(monkeypatch, tmp_path)
    assert choose(learner, "captions")["engine"] == "text"
    silent = speak(learner)
    assert (silent["kind"], silent["reason_code"], silent["warning"]) == ("unavailable", "captions_only", None)
    assert microsoft == []


class BrokenSpeech:
    """A speech service that the learner has connected and that does not answer."""

    name = "openai-compatible"

    async def synthesize_speech_stream(self, **_):
        raise ProviderUnavailableError(provider=self.name, public_detail="The provider is unavailable.")
        yield


@pytest.mark.parametrize(("general", "for_this_tutor"), [
    ({"engine": "local_sherpa_tts", "voice_id": "auto"}, None),
    ({"engine": "edge", "voice_id": "zh-CN-XiaoxiaoNeural"}, {"engine": "local_sherpa_tts", "voice_id": "auto"}),
    ({"engine": "openai_compat", "voice_id": "nova"}, None),
    ({"engine": "browser", "voice_id": ""}, None),
])
def test_a_voice_that_fails_is_not_replaced_by_microsoft(
    learner, microsoft, monkeypatch, tmp_path, general, for_this_tutor,
):
    connect_model(online=True)
    install_local_voice(monkeypatch, tmp_path, works=False)
    providers = get_container().providers
    connection = providers.save_connection(provider="openai-compatible", label="Speech", api_key="isolated-test-key")
    providers.set_roles({**providers.get_roles(), "tts": RoleAssignment(connection_id=connection["id"], model="voice")})
    monkeypatch.setattr("app.services.provider_registry.build_provider_adapter", lambda *_, **__: BrokenSpeech())
    characters = {TUTOR: for_this_tutor} if for_this_tutor else {}
    learner.put("/api/v2/voice/settings", json={"default": general, "characters": characters})
    assert speak(learner)["kind"] == "unavailable"
    assert microsoft == []


def test_a_speech_service_that_the_learner_assigned_needs_no_further_question(learner, microsoft):
    providers = get_container().providers
    connection = providers.save_connection(provider="elevenlabs", label="My voices", api_key="isolated-test-key")
    providers.set_roles({"tts": RoleAssignment(connection_id=connection["id"], model="voice")})
    assert state(learner) == {
        "ask": False, "choice": "online", "engine": "elevenlabs", "leaves_this_pc": True, "service": "My voices",
    }


def test_voices_saved_by_the_first_version_count_as_a_choice(learner, microsoft):
    connect_model(online=True)
    repository = get_container().repository
    voice = {"engine": "edge", "voice_id": "zh-CN-XiaoyiNeural", "model": "", "rate": 1.0, "pitch": 0, "options": {}}
    put_setting(repository, "voice_settings", {"default": None, "characters": {TUTOR: voice}})
    assert (state(learner)["ask"], state(learner, OTHER_TUTOR)["ask"]) == (False, True)
    assert speak(learner)["engine"] == "edge"
    put_setting(repository, "voice_settings", {"default": voice, "characters": {}})
    assert state(learner, OTHER_TUTOR)["ask"] is False


def test_listening_to_a_voice_before_choosing_it_sends_only_the_sample_line(learner, microsoft):
    connect_model(online=True)
    assert speak(learner, engine="edge")["engine"] == "edge"
    assert len(microsoft) == 1
    assert SENTENCE not in microsoft[0][0]
    assert state(learner)["ask"] is True


def test_the_overview_of_services_tells_where_the_words_go(learner, microsoft):
    connect_model(online=False)
    speech = lambda: learner.get("/api/v2/settings/runtime").json()["capabilities"]["tts"]  # noqa: E731
    assert speech()["local"] is True
    choose(learner, "online")
    assert speech()["local"] is False
    choose(learner, "captions")
    assert speech()["local"] is True


class ClassroomGateway(BrowserHarnessGateway):
    """The lessons of the harness, spoken by the app's own voices."""

    preview_voice = LLMGateway.preview_voice


@pytest.mark.parametrize("choice", [None, "captions", "online"])
def test_a_class_keeps_to_the_choice(isolated_settings, microsoft, choice):
    app = create_app(gateway_factory=ClassroomGateway, settings=isolated_settings)
    container = app.dependency_overrides[get_container]()
    seed_classroom(container, "voice")
    with TestClient(app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 51000)) as learner:
        container.vault.bootstrap()
        learner.headers["Authorization"] = f"Bearer {container.vault.issue_owner_token()}"
        if choice:
            choose(learner, choice)
        ticket = learner.post(f"{ROOM}/ticket").json()["ticket"]
        with learner.websocket_connect(
            f"{ROOM}/live", subprotocols=["companion-v1", f"ticket.{ticket}"],
            headers={"Origin": "http://127.0.0.1:8000"},
        ) as socket:
            socket.send_json({"type": "lesson.control", "data": {"action": "resume", "audio": True}})
            events = []
            while not events or events[-1]["type"] != "beat.end":
                message = socket.receive()
                if message.get("text"):
                    events.append(json.loads(message["text"]))
    formats = {event["data"]["format"] for event in events if event["type"] == "audio"}
    assert formats == {{None: "browser", "captions": "text", "online": "mp3"}[choice]}
    assert bool(microsoft) is (choice == "online")
    if choice == "captions":
        assert not any(event["type"] == "voice.fallback" for event in events)
