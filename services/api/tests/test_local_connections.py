"""Requests to a service on this PC or in the home network go straight there, also when Windows uses a proxy."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import threading

import pytest

from app.models.domain import ProviderConnection
from app.providers.base import LLMRequest, Message
from app.providers.errors import ProviderError
from app.providers.factory import build_provider_adapter
from app.voice.tts.engines import SpeechSynthesisError, VoiceSpec, gpt_sovits_engine
from app.voice.tts.gemini_tts import gemini_tts_engine


@pytest.fixture
def listen():
    """Start a server that writes down what reaches it and has nothing to offer."""
    servers = []

    def start():
        reached = []

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                self.rfile.read(int(self.headers.get("Content-Length", 0)))
                reached.append(self.path)
                self.send_response(404)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, *_):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        server.daemon_threads = True
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)
        return server.server_port, reached

    yield start
    for server in servers:
        server.shutdown()
        server.server_close()


@pytest.fixture
def proxy(listen, monkeypatch):
    port, reached = listen()
    for name in ("no_proxy", "NO_PROXY"):
        monkeypatch.delenv(name, raising=False)
    for name in ("http_proxy", "https_proxy", "all_proxy"):
        monkeypatch.setenv(name, f"http://127.0.0.1:{port}")
        monkeypatch.setenv(name.upper(), f"http://127.0.0.1:{port}")
    return reached


async def ask_model(provider: str, base_url: str) -> None:
    now = datetime.now(UTC)
    adapter = build_provider_adapter(
        ProviderConnection(
            id="connection", provider=provider, label="Mine", base_url=base_url, created_at=now, updated_at=now,
        ),
        api_key="isolated-test-key",
    )
    if provider == "elevenlabs":
        async for _ in adapter.synthesize_speech_stream("voice-model", "Hello", "voice"):
            pass
        return
    request = LLMRequest(
        model="installed-model", system="Help.", messages=[Message(role="user", content="Hello")], max_tokens=16,
    )
    async for _ in adapter.stream(request):
        pass


async def speak(engine) -> None:
    async for _ in engine.synthesize("Hello", VoiceSpec(engine=engine.name, voice_id="voice")):
        pass


REQUESTS = {
    "openai-compatible": lambda url: ask_model("openai-compatible", f"{url}/v1"),
    "ollama": lambda url: ask_model("ollama", f"{url}/v1"),
    "lm-studio": lambda url: ask_model("lm-studio", f"{url}/v1"),
    "anthropic": lambda url: ask_model("anthropic", f"{url}/v1"),
    "elevenlabs": lambda url: ask_model("elevenlabs", f"{url}/v1"),
    "gemini voice": lambda url: speak(gemini_tts_engine(api_key="isolated-test-key", base_url=url)),
    "cloned voice": lambda url: speak(gpt_sovits_engine(url)),
}


def send(service: str, url: str) -> None:
    with pytest.raises((ProviderError, SpeechSynthesisError)):
        asyncio.run(REQUESTS[service](url))


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost"])
@pytest.mark.parametrize("service", REQUESTS)
def test_a_local_service_is_reached_without_the_proxy(listen, proxy, service, host):
    port, reached = listen()
    send(service, f"http://{host}:{port}")
    assert (len(reached), proxy) == (1, [])


@pytest.mark.parametrize("service", [name for name in REQUESTS if name != "cloned voice"])
def test_an_online_service_is_still_reached_through_the_proxy(proxy, service):
    """Many learners reach online services only through a proxy."""
    send(service, "http://models.example.com")
    assert len(proxy) == 1
    assert proxy[0].startswith("http://models.example.com/")
