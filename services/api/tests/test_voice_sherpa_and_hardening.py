from __future__ import annotations

import asyncio
import importlib.util
import os
import sys
from collections.abc import AsyncIterator
from pathlib import Path
from types import SimpleNamespace

import httpx
import numpy as np
import pytest
from edge_tts import exceptions as edge_exceptions

from app.api.deps import get_container
from app.core.config import APP_ROOT, Settings
from app.providers.local_neural_tts import LOCAL_NEURAL_TTS_MODEL
from app.voice.tts import edge as edge_module
from app.voice.tts.engines import (
    NeuralHealth,
    clear_local_neural_health_cache,
    edge_engine,
    probe_local_neural_health,
    resolve_tts,
)
from app.voice.tts.pipeline import SpeechEngine, SpeechSynthesisError, TTSService, VoiceSpec
from app.voice.tts.prosody import derive_prosody
from app.voice.tts.sherpa_tts import (
    SHERPA_KOKORO_MODEL_ID,
    estimate_word_timings,
    local_sherpa_tts_engine,
    normalize_to_pcm16,
    prepare_kokoro_text,
    resolve_sherpa_speaker_id,
    resolve_sherpa_tts_dir,
    resolve_sherpa_voice_name,
    sherpa_speaker_catalog,
    split_kokoro_clauses,
)


def _create_stub_kokoro_dir(base: Path) -> Path:
    model_dir = base / SHERPA_KOKORO_MODEL_ID
    model_dir.mkdir(parents=True, exist_ok=True)
    (model_dir / "model.int8.onnx").write_bytes(b"onnx")
    (model_dir / "voices.bin").write_bytes(b"voices")
    (model_dir / "tokens.txt").write_text("a 0\n", encoding="utf-8")
    return model_dir


def test_sherpa_distinct_16_tutor_mapping_and_normalization() -> None:
    catalog = sherpa_speaker_catalog()
    assert len(catalog) >= 16

    tutor_ids = [
        "tutor-tangling",
        "tutor-lumian",
        "tutor-sufeiyu",
        "tutor-lanyue",
        "tutor-chutang",
        "tutor-lanyin",
        "tutor-panda",
        "tutor-rabbit",
        "tutor-robot",
        "tutor-xuechuan",
        "tutor-shenyan",
        "tutor-qingheng",
        "tutor-lingyao",
        "tutor-xiaxingye",
        "tutor-guqingyan",
        "tutor-hero",
        "tutor-luzhixing",
        "tutor-yuwanci",
        "tutor-jimingge",
    ]
    resolved_names = [resolve_sherpa_voice_name("auto", character_id=tid) for tid in tutor_ids]
    resolved_sids = [resolve_sherpa_speaker_id("auto", character_id=tid) for tid in tutor_ids]
    assert len(set(resolved_names)) == len(tutor_ids)
    assert len(set(resolved_sids)) == len(tutor_ids)
    # Male tutors use zm_* (sid >= 58), female tutors use zf_* (sid < 58)
    assert resolve_sherpa_voice_name("auto", character_id="tutor-xuechuan").startswith("zm_")
    assert resolve_sherpa_voice_name("auto", character_id="tutor-tangling").startswith("zf_")

    # Loudness normalization lifts quiet float32 waveform cleanly without clipping
    quiet = np.sin(np.linspace(0, 20 * np.pi, 4800, dtype=np.float32)) * 0.04
    pcm = normalize_to_pcm16(quiet)
    decoded = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32767.0
    rms_out = float(np.sqrt(np.mean(decoded * decoded)))
    assert rms_out > 0.08
    assert float(np.max(np.abs(decoded))) <= 0.96

    timings = estimate_word_timings("你好，世界！", 1200.0)
    assert [t["text"] for t in timings] == ["你", "好", "世", "界"]
    assert timings[0]["offsetMs"] == 0
    assert timings[-1]["offsetMs"] > timings[0]["offsetMs"]

    # Kokoro/ZipVoice text normalizer removes OOV math/function tokens, verbalizes numbers, minus, fractions, and 3时
    norm_fn = prepare_kokoro_text("二次函数 f(x) = x^2 - 2x + 1，条件 A、B、C，当 x 等于 3 时，y = -3，结果是 12，占 1/2")
    assert "f(x)" not in norm_fn and "=" not in norm_fn and "+" not in norm_fn and "^" not in norm_fn and "-" not in norm_fn
    assert "f x" in norm_fn and "二 x" in norm_fn and "A，B，C" in norm_fn
    assert "等于三的时候" in norm_fn and "结果是十二" in norm_fn
    assert "负三" in norm_fn and "减" in norm_fn and "二分之一" in norm_fn

    # Leading decimal numbers must not be stripped by _LINE_BULLET in clean_speech
    from app.teaching.speech_text import clean_speech

    decimal_cleaned = clean_speech("3.14 * 2 = 6.28")
    assert decimal_cleaned.startswith("3.14")
    decimal_norm = prepare_kokoro_text(decimal_cleaned)
    assert "三点一四" in decimal_norm and "乘以" in decimal_norm and "六点二八" in decimal_norm

    # Edge text normalizer prevents literal bracket reading on f(x)
    assert edge_module.prepare_edge_text("二次函数 f(x) 等于 x的平方") == "二次函数 f x 等于 x的平方"
    assert edge_module.prepare_edge_text("看 (x) 变化") == "看 x 变化"


def test_sherpa_tts_engine_streams_pcm_and_word_timings_and_handles_missing_dir(tmp_path: Path) -> None:
    import threading

    calls: list[tuple[str, int, float]] = []

    class _StubOfflineTts:
        sample_rate = 24000
        num_speakers = 103

        def generate(self, text: str, sid: int = 0, speed: float = 1.0, callback=None):
            calls.append((text, sid, speed))
            chunk_a = np.full(1200, 0.05, dtype=np.float32)
            chunk_b = np.full(1200, -0.05, dtype=np.float32)
            if callback is not None:
                callback(chunk_a, 0.5)
                callback(chunk_b, 1.0)
            return SimpleNamespace(samples=np.concatenate([chunk_a, chunk_b]), sample_rate=24000)

    stub_dir = _create_stub_kokoro_dir(tmp_path)
    engine = local_sherpa_tts_engine(
        stub_dir,
        loader=lambda: (_StubOfflineTts(), threading.Lock()),
    )
    service = TTSService({"local_sherpa_tts": engine}, default_engine="local_sherpa_tts")

    async def run() -> list:
        spec = VoiceSpec(
            engine="local_sherpa_tts",
            voice_id="auto",
            rate=1.05,
            options={"_character_id": "tutor-tangling"},
        )
        return [chunk async for chunk in service.stream("我们一起拆解这道题。", spec)]

    chunks = asyncio.run(run())
    audio_bytes = b"".join(c.data or b"" for c in chunks if c.kind == "audio")
    word_timings = [t for c in chunks if c.word_timings for t in c.word_timings]

    assert len(audio_bytes) == 2400 * 2
    assert len(word_timings) >= 6
    assert calls[0][1] == resolve_sherpa_speaker_id("auto", character_id="tutor-tangling")

    # Missing model directory raises SpeechSynthesisError cleanly
    missing_engine = local_sherpa_tts_engine(tmp_path / "does-not-exist")

    async def run_missing():
        return [c async for c in missing_engine.synthesize("你好", VoiceSpec(engine="local_sherpa_tts", voice_id="zf_001"))]

    with pytest.raises(SpeechSynthesisError):
        asyncio.run(run_missing())


def test_sherpa_clause_streaming_yields_first_clause_immediately_with_aligned_timings(tmp_path: Path) -> None:
    import threading

    long_text = "你好，我是唐零！我们先看题干里的第一条线索，再把两个核心变量摆在一起分析，最后直接代入结论。"
    clauses = split_kokoro_clauses(long_text)
    assert len(clauses) >= 3
    assert clauses[0] == "你好，我是唐零！"

    second_clause_gate = threading.Event()
    generated_clauses: list[str] = []

    class _GatedOfflineTts:
        sample_rate = 24000
        num_speakers = 103

        def generate(self, text: str, sid: int = 0, speed: float = 1.0, callback=None):
            _ = (sid, speed)
            generated_clauses.append(text)
            if len(generated_clauses) >= 2:
                second_clause_gate.wait(timeout=2.0)
            samples = np.full(2400, 0.08, dtype=np.float32)  # 100ms
            if callback is not None:
                callback(samples, 1.0)
            return SimpleNamespace(samples=samples, sample_rate=24000)

    stub_dir = _create_stub_kokoro_dir(tmp_path)
    engine = local_sherpa_tts_engine(
        stub_dir,
        loader=lambda: (_GatedOfflineTts(), threading.Lock()),
    )

    async def run() -> list:
        spec = VoiceSpec(engine="local_sherpa_tts", voice_id="zf_001")
        stream = engine.synthesize(long_text, spec)
        collected = []
        first = await anext(stream)
        collected.append(first)
        # First audio chunk MUST arrive before clause 2 is even unblocked (low TTFA!)
        assert first.data and len(first.data) > 0
        assert len(generated_clauses) <= 2
        second_clause_gate.set()
        async for rest in stream:
            collected.append(rest)
        return collected

    chunks = asyncio.run(run())
    timings = [t for c in chunks if c.word_timings for t in c.word_timings]
    assert len(generated_clauses) == len(clauses)
    assert len(timings) >= 10
    # Offsets strictly advance across clauses (accounting for inter-clause breath pause)
    offsets = [int(t["offsetMs"]) for t in timings]
    assert offsets[0] == 0
    assert offsets[-1] > 200
    assert offsets == sorted(offsets)


def test_edge_tts_retries_on_no_audio_and_extracts_word_boundaries_with_clamped_pitch(monkeypatch) -> None:
    calls: list[dict[str, object]] = []

    class _RetryingCommunicate:
        def __init__(self, text: str, voice: str, **kwargs: object) -> None:
            calls.append({"text": text, "voice": voice, **kwargs})
            self._attempt = len(calls)

        async def stream(self):
            if self._attempt == 1:
                raise edge_exceptions.NoAudioReceived("transient empty")
            yield {"type": "WordBoundary", "offset": 1_000_000, "duration": 2_500_000, "text": "太棒啦"}
            yield {"type": "audio", "data": b"MP3OK"}

    monkeypatch.setattr(edge_module.edge_tts, "Communicate", _RetryingCommunicate)

    # Pitch delta stays within [-2, +2] Hz even for stacked anime alias + praise mood
    profile = derive_prosody("太棒啦！完全正确！", base_rate=1.0, base_pitch=0, voice_id="anime-girl-genki")
    assert 0 < profile.pitch <= 2

    async def run() -> list:
        eng = edge_engine()
        service = TTSService({"edge": eng})
        spec = VoiceSpec(engine="edge", voice_id="anime-girl-genki", rate=1.0, pitch=0)
        return [c async for c in service.stream("太棒啦！", spec)]

    chunks = asyncio.run(run())
    assert len(calls) == 2
    assert calls[0]["boundary"] == "WordBoundary"
    assert calls[0]["pitch"] == "+2Hz"
    assert calls[1]["pitch"] == "+0Hz"
    assert calls[1]["volume"] == "+0%"

    audio = b"".join(c.data or b"" for c in chunks if c.kind == "audio")
    timings = [t for c in chunks if c.word_timings for t in c.word_timings]
    assert audio == b"MP3OK"
    assert timings == [{"offsetMs": 100, "durationMs": 250, "text": "太棒啦"}]


def test_smart_engine_preference_degraded_from_and_engines_probe(
    client, owner_token, tmp_path: Path, monkeypatch,
) -> None:
    headers = {"Authorization": f"Bearer {owner_token}"}
    container = get_container()
    clear_local_neural_health_cache()

    stub_dir = _create_stub_kokoro_dir(tmp_path)
    monkeypatch.setattr(container.settings, "builtin_neural_tts_enabled", True)
    monkeypatch.setattr(container.settings, "sherpa_tts_dir", str(stub_dir))
    monkeypatch.setattr("app.voice.tts.engines.sherpa_runtime_available", lambda: True)

    async def _sidecar_down(*args, **kwargs) -> bool:
        return False

    async def _model_loading(*args, **kwargs) -> NeuralHealth:
        return NeuralHealth("loading", "actual-configured-model")

    monkeypatch.setattr("app.voice.tts.engines.read_local_neural_health", _model_loading)
    monkeypatch.setattr("app.voice.tts.engines.probe_local_neural_health", _sidecar_down)
    monkeypatch.setattr("app.voice.tts.engines.resolve_zipvoice_tts_dir", lambda _settings=None: None)

    # 1. The voice installed on this PC speaks until an online voice is chosen. It also stands in for that one.
    service, voice = asyncio.run(resolve_tts(container, "tutor-yuwanci"))
    assert voice.engine == "local_sherpa_tts"
    assert "edge" not in service.engines
    client.put("/api/v2/voice/choice", headers=headers, json={"choice": "online"})
    service, voice = asyncio.run(resolve_tts(container, "tutor-yuwanci"))
    assert voice.engine == "edge"
    assert service.fallback_engines == ("local_sherpa_tts",)

    # 1b. Saving local_sherpa_tts (auto or ref_luzhixing) in Voice Settings preserves ZipVoice ref_<slug>
    # for anime tutors while mascots stay on distinct Kokoro speakers
    zv_stub = tmp_path / "zipvoice-stub"
    zv_stub.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr("app.voice.tts.engines.resolve_zipvoice_tts_dir", lambda _settings=None: zv_stub)
    saved_auto = client.put(
        "/api/v2/voice/settings",
        headers=headers,
        json={
            "default": {"engine": "local_sherpa_tts", "voice_id": "auto", "rate": 1.0, "pitch": 0, "options": {}},
            "characters": {
                "tutor-luzhixing": {"engine": "local_sherpa_tts", "voice_id": "ref_luzhixing", "rate": 1.0, "pitch": 0, "options": {}},
            },
        },
    )
    assert saved_auto.status_code == 200
    _, saved_yuwanci = asyncio.run(resolve_tts(container, "tutor-yuwanci"))
    _, saved_luzhixing = asyncio.run(resolve_tts(container, "tutor-luzhixing"))
    _, saved_panda = asyncio.run(resolve_tts(container, "tutor-panda"))
    assert saved_yuwanci.engine == "local_sherpa_tts" and saved_yuwanci.voice_id == "ref_yuwanci"
    assert saved_luzhixing.engine == "local_sherpa_tts" and saved_luzhixing.voice_id == "ref_luzhixing"
    assert saved_panda.engine == "local_sherpa_tts" and saved_panda.voice_id == "zf_007"
    # Reset voice settings back to clean defaults for subsequent checks
    client.put("/api/v2/voice/settings", headers=headers, json={"default": None, "characters": {}})
    monkeypatch.setattr("app.voice.tts.engines.resolve_zipvoice_tts_dir", lambda _settings=None: None)

    # 2. GET /api/v2/voice/engines reports live readiness cleanly (Sherpa speaks while the GPU sidecar is stopped)
    engines_resp = client.get("/api/v2/voice/engines", headers=headers)
    assert engines_resp.status_code == 200
    engines_data = engines_resp.json()
    assert engines_data["active_engine"] == "local_sherpa_tts"
    by_name = {item["engine"]: item for item in engines_data["engines"]}
    assert by_name["local_sherpa_tts"]["ready"] is True
    assert by_name["local_neural"]["ready"] is False
    assert by_name["local_neural"]["detail"] == "loading"

    # 3. When local_neural IS healthy, local_neural wins Tier 1 with ref_<slug> (tutors) and presets (mascots)
    async def _sidecar_ready(*args, **kwargs) -> bool:
        return True

    async def _model_on_cuda(*args, **kwargs) -> NeuralHealth:
        return NeuralHealth("ready", "actual-configured-model", "cuda", True)

    monkeypatch.setattr("app.voice.tts.engines.read_local_neural_health", _model_on_cuda)
    monkeypatch.setattr("app.voice.tts.engines.probe_local_neural_health", _sidecar_ready)
    engines_gpu_resp = client.get("/api/v2/voice/engines", headers=headers)
    assert engines_gpu_resp.status_code == 200
    assert engines_gpu_resp.json()["active_engine"] == "local_neural"
    neural = next(engine for engine in engines_gpu_resp.json()["engines"] if engine["engine"] == "local_neural")
    assert neural["model"] == "actual-configured-model"
    assert neural["device"] == "cuda"
    service_gpu, voice_gpu = asyncio.run(resolve_tts(container, "tutor-luzhixing"))
    _, voice_mascot_gpu = asyncio.run(resolve_tts(container, "tutor-panda"))
    assert voice_gpu.engine == "local_neural"
    assert voice_gpu.voice_id == "ref_luzhixing"
    assert voice_gpu.model == LOCAL_NEURAL_TTS_MODEL
    assert voice_mascot_gpu.engine == "local_neural"
    assert voice_mascot_gpu.voice_id == "Vivian"
    assert service_gpu.fallback_engines == ("local_sherpa_tts",)

    # 4. Falling back from edge -> local_sherpa_tts (offline Tier 3) records degraded_from in /api/v2/voice/speak
    monkeypatch.setattr("app.voice.tts.engines.probe_local_neural_health", _sidecar_down)

    def _failing_edge(*args, **kwargs) -> SpeechEngine:
        async def _synth(_text: str, _voice: VoiceSpec) -> AsyncIterator[bytes]:
            raise SpeechSynthesisError("edge", "simulated network offline")
            yield b""

        return SpeechEngine(name="edge", format="mp3", synthesize=_synth)

    def _ok_sherpa(*args, **kwargs) -> SpeechEngine:
        async def _synth(_text: str, _voice: VoiceSpec) -> AsyncIterator[bytes]:
            yield b"\x01\x00\x02\x00"

        return SpeechEngine(name="local_sherpa_tts", format="pcm_s16le", synthesize=_synth, sample_rate_hz=24000)

    monkeypatch.setattr("app.voice.tts.engines.edge_engine", _failing_edge)
    monkeypatch.setattr("app.voice.tts.engines.local_sherpa_tts_engine", _ok_sherpa)
    client.put("/api/v2/voice/choice", headers=headers, json={"choice": "online"})

    speak_resp = client.post(
        "/api/v2/voice/speak",
        headers=headers,
        json={"character_id": "tutor-yuwanci", "text": "你好，开始上课。"},
    )
    assert speak_resp.status_code == 200
    body = speak_resp.json()
    assert body["kind"] == "audio"
    assert body["engine"] == "local_sherpa_tts"
    assert body["degraded_from"] == "edge"
    assert body["warning"]


def test_local_neural_provider_engine_forwards_studio_ref_and_emits_word_timings() -> None:
    from app.providers.local_neural_tts import LocalNeuralTTSProvider
    from app.voice.tts.engines import provider_engine

    captured: list[dict[str, object]] = []
    # 0.5 seconds of 24kHz PCM16 mono = 24000 bytes
    pcm_payload = b"\x10\x00" * 12000

    def handler(request: httpx.Request) -> httpx.Response:
        import json

        captured.append(json.loads(request.content))
        return httpx.Response(
            200,
            request=request,
            headers={
                "content-type": "application/octet-stream",
                "x-audio-format": "pcm_s16le",
                "x-audio-channels": "1",
                "x-audio-sample-rate": "24000",
            },
            content=pcm_payload,
        )

    adapter = LocalNeuralTTSProvider(
        base_url="http://127.0.0.1:8001",
        transport=httpx.MockTransport(handler),
    )
    engine = provider_engine("local_neural", adapter, repo_root=APP_ROOT)
    service = TTSService({"local_neural": engine}, default_engine="local_neural")
    spec = VoiceSpec(
        engine="local_neural",
        voice_id="ref_yuwanci",
        model=LOCAL_NEURAL_TTS_MODEL,
        options={"_character_id": "tutor-yuwanci"},
    )

    async def run():
        return [c async for c in service.stream("欢迎来学习！", spec)]

    chunks = asyncio.run(run())
    assert len(captured) == 1
    assert captured[0]["voice"] == "ref_yuwanci"
    assert str(captured[0]["ref_audio_path"]).endswith("yuwanci-ref-24k.wav")
    assert captured[0]["prompt_text"]

    audio = b"".join(c.data or b"" for c in chunks if c.kind == "audio")
    timings = [t for c in chunks if c.word_timings for t in c.word_timings]
    assert len(audio) == len(pcm_payload)
    assert [t["text"] for t in timings] == ["欢", "迎", "来", "学", "习"]
    assert timings[0]["offsetMs"] == 0
    assert timings[-1]["offsetMs"] > 0


def test_probe_local_neural_health_parses_ready_json() -> None:
    def ok_handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/healthz"
        return httpx.Response(200, request=request, json={"status": "ready", "model": LOCAL_NEURAL_TTS_MODEL})

    def loading_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, request=request, json={"status": "loading"})

    assert asyncio.run(
        probe_local_neural_health("http://127.0.0.1:8001", transport=httpx.MockTransport(ok_handler))
    ) is True
    assert asyncio.run(
        probe_local_neural_health("http://127.0.0.1:8001", transport=httpx.MockTransport(loading_handler))
    ) is False


def test_services_tts_accepts_chelsie_ethan_cherry_and_studio_ref_tokens() -> None:
    sidecar_path = APP_ROOT / "services" / "tts" / "app.py"
    spec = importlib.util.spec_from_file_location("tts_sidecar_app", sidecar_path)
    assert spec is not None and spec.loader is not None
    tts_app = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = tts_app
    try:
        spec.loader.exec_module(tts_app)
    finally:
        sys.modules.pop(spec.name, None)

    for alias in ("Chelsie", "Ethan", "Cherry", "ref_luzhixing", "tutor-yuwanci"):
        req = tts_app.SpeechRequest(
            model=tts_app.MODEL_ID,
            input="你好，一起看这道题。",
            voice=alias,
            response_format="pcm",
        )
        assert req.voice == alias

    clone_calls: list[dict[str, object]] = []

    class _CloneCapableModel:
        def generate_voice_clone(self, **kwargs):
            clone_calls.append(kwargs)
            return [np.array([0.0, 0.25, -0.25, 0.1], dtype=np.float32)], 24_000

        def generate_custom_voice(self, **kwargs):
            raise AssertionError("Expected generate_voice_clone to be used for studio ref")

    runtime = tts_app.Runtime(loader=lambda: _CloneCapableModel())
    pcm = asyncio.run(
        runtime.synthesize(
            tts_app.SpeechRequest(
                model=tts_app.MODEL_ID,
                input="别急，我们慢慢推演。",
                voice="ref_luzhixing",
            )
        )
    )
    assert len(pcm) == 8
    assert len(clone_calls) == 1
    assert str(clone_calls[0]["ref_audio"]).endswith("luzhixing-ref-24k.wav")
    assert clone_calls[0]["ref_text"]

    # CustomVoice checkpoints expose generate_voice_clone() that raises ValueError -> must fall back cleanly
    custom_calls: list[dict[str, object]] = []

    class _CustomVoiceOnlyModel:
        tts_model_type = "custom_voice"

        def generate_voice_clone(self, **kwargs):
            raise ValueError("CustomVoice checkpoint does not support voice cloning")

        def generate_custom_voice(self, **kwargs):
            custom_calls.append(kwargs)
            return [np.array([0.0, 0.2, -0.2, 0.1], dtype=np.float32)], 24_000

    custom_runtime = tts_app.Runtime(loader=lambda: _CustomVoiceOnlyModel())
    pcm_fallback = asyncio.run(
        custom_runtime.synthesize(
            tts_app.SpeechRequest(
                model=tts_app.MODEL_ID,
                input="别急，我们慢慢推演。",
                voice="ref_luzhixing",
                ref_audio_path="C:/Windows/win.ini",
            )
        )
    )
    assert len(pcm_fallback) == 8
    assert len(custom_calls) == 1
    assert custom_calls[0]["speaker"] == "Dylan"
    assert tts_app._safe_ref_audio_path("C:/Windows/win.ini") is None


def test_sherpa_unbounded_queue_handles_over_40_clauses(tmp_path: Path) -> None:
    import threading

    long_many_clauses = "".join(f"第{i}步先整理核心条件，" for i in range(1, 45)) + "最后得出完整结论。"

    class _FastStubTts:
        sample_rate = 24000
        num_speakers = 103

        def generate(self, text: str, sid: int = 0, speed: float = 1.0, callback=None):
            _ = (text, sid, speed)
            samples = np.full(480, 0.05, dtype=np.float32)
            if callback is not None:
                callback(samples, 1.0)
            return SimpleNamespace(samples=samples, sample_rate=24000)

    stub_dir = _create_stub_kokoro_dir(tmp_path)
    engine = local_sherpa_tts_engine(stub_dir, loader=lambda: (_FastStubTts(), threading.Lock()))

    async def run() -> int:
        total_bytes = 0
        async for chunk in engine.synthesize(long_many_clauses, VoiceSpec(engine="local_sherpa_tts", voice_id="zf_001")):
            total_bytes += len(chunk.data)
        return total_bytes

    assert asyncio.run(run()) > 40 * 480 * 2


def test_resolve_sherpa_tts_dir_respects_builtin_flag(tmp_path: Path) -> None:
    disabled = Settings(
        COMPANION_DATA_DIR=str(tmp_path / "storage"),
        builtin_neural_tts_enabled=False,
        _env_file=None,
    )
    assert resolve_sherpa_tts_dir(disabled) is None

    stub = _create_stub_kokoro_dir(tmp_path)
    explicit = Settings(
        COMPANION_DATA_DIR=str(tmp_path / "storage"),
        builtin_neural_tts_enabled=False,
        sherpa_tts_dir=str(stub),
        _env_file=None,
    )
    assert resolve_sherpa_tts_dir(explicit) == stub.resolve()


@pytest.mark.skipif(
    importlib.util.find_spec("sherpa_onnx") is None
    or not Path(os.getenv("SHERPA_TTS_CACHE_DIR") or "no-models", "sherpa-onnx-zipvoice-distill-int8-zh-en-emilia/vocos_24khz.onnx").is_file(),
    reason="Real ZipVoice int8 model not present on F: cache",
)
def test_real_zipvoice_zero_shot_cloning_produces_clean_24k_pcm() -> None:
    zv_dir = Path(os.getenv("SHERPA_TTS_CACHE_DIR") or "no-models", "sherpa-onnx-zipvoice-distill-int8-zh-en-emilia")
    engine = local_sherpa_tts_engine(None, zipvoice_dir=zv_dir, num_threads=8)
    service = TTSService({"local_sherpa_tts": engine}, default_engine="local_sherpa_tts")

    async def synth() -> tuple[bytes, list[dict[str, object]]]:
        spec = VoiceSpec(
            engine="local_sherpa_tts",
            voice_id="auto",
            rate=1.0,
            options={"_character_id": "tutor-tangling"},
        )
        audio = bytearray()
        timings: list[dict[str, object]] = []
        async for chunk in service.stream("你好，我是唐零！今天第 1 步先看 f(x) = 2x + 1。", spec):
            if chunk.kind == "audio":
                if chunk.data:
                    audio.extend(chunk.data)
                if chunk.word_timings:
                    timings.extend(chunk.word_timings)
        return bytes(audio), timings

    pcm, timings = asyncio.run(synth())
    samples = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32767.0
    duration_s = len(samples) / 24000.0
    rms = float(np.sqrt(np.mean(samples * samples)))
    assert duration_s >= 1.5
    assert rms >= 0.08
    assert int(np.sum(np.abs(samples) >= 0.995)) == 0
    assert len(timings) >= 6


@pytest.mark.skipif(
    importlib.util.find_spec("sherpa_onnx") is None
    or not Path(os.getenv("SHERPA_TTS_CACHE_DIR") or "no-models", "kokoro-int8-multi-lang-v1_1/model.int8.onnx").is_file(),
    reason="Real Kokoro int8 model not present on F: cache",
)
def test_real_kokoro_int8_synthesis_produces_audible_24k_pcm() -> None:
    model_dir = Path(os.getenv("SHERPA_TTS_CACHE_DIR") or "no-models", "kokoro-int8-multi-lang-v1_1")
    engine = local_sherpa_tts_engine(model_dir, num_threads=4)
    service = TTSService({"local_sherpa_tts": engine}, default_engine="local_sherpa_tts")

    async def synth() -> tuple[bytes, list[dict[str, object]]]:
        spec = VoiceSpec(
            engine="local_sherpa_tts",
            voice_id="auto",
            rate=1.0,
            options={"_character_id": "tutor-tangling"},
        )
        audio = bytearray()
        timings: list[dict[str, object]] = []
        async for chunk in service.stream("你好，我是唐零！我们一起来看这道题。", spec):
            if chunk.kind == "audio":
                if chunk.data:
                    audio.extend(chunk.data)
                if chunk.word_timings:
                    timings.extend(chunk.word_timings)
        return bytes(audio), timings

    pcm, timings = asyncio.run(synth())
    samples = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32767.0
    duration_s = len(samples) / 24000.0
    rms = float(np.sqrt(np.mean(samples * samples)))
    assert duration_s >= 1.0
    assert rms >= 0.08
    assert len(timings) >= 6


def test_split_local_neural_clauses_and_incremental_streaming() -> None:
    from app.providers.local_neural_tts import LocalNeuralTTSProvider, split_local_neural_clauses
    from app.voice.tts.engines import provider_engine

    # Short utterance stays a single request
    assert split_local_neural_clauses("欢迎来学习！") == ["欢迎来学习！"]

    # Long utterance splits into a short opening clause + bounded follow-ups without splitting 3.14 or {HH,HT,TH}
    long_text = (
        "别急，这道题很有规律。我们先把样本空间 {HH,HT,TH,TT} 写清楚，"
        "再核对圆周率 3.14 的近似值，最后一步一步把概率算出来。"
    )
    clauses = split_local_neural_clauses(long_text)
    assert len(clauses) >= 2
    assert len(clauses[0]) <= 30
    assert any("3.14" in c for c in clauses)
    assert any("{HH,HT,TH,TT}" in c for c in clauses)

    # provider_engine('local_neural') streams clause-by-clause with cumulative word_timings offsets
    captured_inputs: list[str] = []
    # 0.25s per clause at 24kHz mono PCM16 = 12000 bytes
    pcm_clause = b"\x08\x00" * 6000

    def handler(request: httpx.Request) -> httpx.Response:
        import json

        captured_inputs.append(json.loads(request.content)["input"])
        return httpx.Response(
            200,
            request=request,
            headers={
                "content-type": "application/octet-stream",
                "x-audio-format": "pcm_s16le",
                "x-audio-channels": "1",
                "x-audio-sample-rate": "24000",
            },
            content=pcm_clause,
        )

    adapter = LocalNeuralTTSProvider(
        base_url="http://127.0.0.1:8001",
        transport=httpx.MockTransport(handler),
    )
    engine = provider_engine("local_neural", adapter, repo_root=APP_ROOT)
    service = TTSService({"local_neural": engine}, default_engine="local_neural")
    spec = VoiceSpec(
        engine="local_neural",
        voice_id="ref_xuechuan",
        model=LOCAL_NEURAL_TTS_MODEL,
        options={"_character_id": "tutor-xuechuan"},
    )

    async def run():
        first_chunk_calls = 0
        out = []
        async for chunk in service.stream(long_text, spec):
            if chunk.kind == "audio" and first_chunk_calls == 0:
                first_chunk_calls = len(captured_inputs)
            out.append(chunk)
        return first_chunk_calls, out

    first_chunk_calls, chunks = asyncio.run(run())
    assert first_chunk_calls == 1, "First audio chunk must yield before subsequent clauses synthesize"
    assert len(captured_inputs) >= 2
    assert captured_inputs[0] == "别急，这道题很有规律。"
    audio_chunks = [c for c in chunks if c.kind == "audio"]
    assert len(audio_chunks) >= len(captured_inputs)
    timings = [t for c in audio_chunks if c.word_timings for t in c.word_timings]
    assert timings[0]["offsetMs"] == 0
    # Cumulative timing advances past first 250ms clause + inter-clause breath pause
    assert timings[-1]["offsetMs"] >= 300
