from __future__ import annotations

import asyncio
import base64
import json
import struct
import wave
from collections.abc import AsyncIterator
from pathlib import Path

import httpx

from app.api.deps import get_container
from app.core.config import APP_ROOT
from app.providers.local_neural_tts import LOCAL_NEURAL_TTS_MODEL, LocalNeuralTTSProvider
from app.providers.openai_compatible import OpenAICompatibleProvider
from app.services.provider_registry import RoleAssignment
from app.teaching.speech_text import clean_speech
from app.voice.tts import edge as edge_module
from app.voice.tts.engines import (
    edge_engine,
    format_openai_compat_voice,
    gemini_tts_engine,
    gpt_sovits_engine,
    list_short_drama_tts_presets,
    list_studio_voice_references,
    provider_engine,
    resolve_studio_voice_reference,
    resolve_tts,
)
from app.voice.tts.gemini_tts import (
    default_gemini_tts_model,
    gemini_voice_catalog,
    normalize_gemini_api_root,
)
from app.voice.tts.pipeline import SpeechEngine, SpeechQueue, TTSService, VoiceSpec, split_speech
from app.voice.tts.prosody import derive_prosody, resolve_edge_anime_alias


def _streaming_wav_bytes(pcm: bytes = b"\x10\x00\x20\x00", sample_rate: int = 24000) -> bytes:
    byte_rate = sample_rate * 2
    header = (
        b"RIFF"
        + (36 + len(pcm)).to_bytes(4, "little")
        + b"WAVE"
        + b"fmt "
        + (16).to_bytes(4, "little")
        + struct.pack("<HHIIHH", 1, 1, sample_rate, byte_rate, 2, 16)
        + b"data"
        + len(pcm).to_bytes(4, "little")
    )
    return header + pcm


def test_clean_speech_oralizes_formulas_symbols_and_conversational_pauses() -> None:
    formula_spoken = clean_speech(r"先看 $\frac{1}{2}x^2 + \sqrt{3} = -5$，其中 $|a_1| \ge 85\%$。")
    assert "$" not in formula_spoken
    assert "\\" not in formula_spoken
    assert "2分之1" in formula_spoken
    assert "x的平方" in formula_spoken
    assert "根号3" in formula_spoken
    assert "等于负5" in formula_spoken
    assert "a1的绝对值" in formula_spoken
    assert "大于等于百分之85" in formula_spoken

    formatting_spoken = clean_speech(
        "【核心思路】记住一点：先看[示意说明](https://example.com/doc)（别漏掉隐藏边界）——"
        "再核对正数/负数在 3~5 之间的变化……\n- 第一步找条件\n- 第二步列关系"
    )
    assert "https://" not in formatting_spoken
    assert "【" not in formatting_spoken and "】" not in formatting_spoken
    assert "——" not in formatting_spoken and "……" not in formatting_spoken
    assert "核心思路，记住一点，先看示意说明，别漏掉隐藏边界，再核对正数或负数在3到5之间的变化" in formatting_spoken
    assert "第一步找条件，第二步列关系" in formatting_spoken

    fn_spoken = clean_speech("函数 f(x) 在区间内连续（注意端点取值）！")
    assert "f(x)" in fn_spoken
    assert "（" not in fn_spoken and "）" not in fn_spoken

    breathless = "我们先把题目里给出的两个已知条件摆在一起然后再一步一步往下推导结论"
    with_breath = clean_speech(breathless)
    assert "，然后" in with_breath


def test_split_speech_first_clause_limit_accelerates_opening_chunk() -> None:
    opening = "其实这道题一点也不难，我们先把前两个已知条件标出来，最后一步就能顺理成章解出来。接着试试看！"
    default_chunks = split_speech(opening, soft_limit=80)
    low_latency_chunks = split_speech(opening, soft_limit=80, first_clause_limit=16)

    assert len(default_chunks) == 2
    assert low_latency_chunks[0] == "其实这道题一点也不难，"
    assert len(low_latency_chunks[0]) < len(default_chunks[0])
    assert low_latency_chunks[-1] == "接着试试看！"


def test_dynamic_prosody_modulates_moods_anime_youth_aliases_and_cadence() -> None:
    praise = derive_prosody("太棒啦！这一步你抓得特别准！", base_rate=1.0, base_pitch=0)
    greeting = derive_prosody("早安，今天我们一起开始吧。", base_rate=1.0, base_pitch=0)
    comfort = derive_prosody("别急，没关系的，卡住很正常，我们慢慢来。", base_rate=1.0, base_pitch=0)
    hint = derive_prosody("不妨先看一看题干里的第一个条件。", base_rate=1.0, base_pitch=0)
    question = derive_prosody("如果把这个系数翻倍，结果会怎样？", base_rate=1.0, base_pitch=0)
    opted_out = derive_prosody(
        "太棒啦！",
        base_rate=1.0,
        base_pitch=0,
        options={"expressive_prosody": False},
    )

    assert praise.mood == "cheerful" and praise.rate > 1.0 and praise.pitch > 0 and praise.volume > 0
    assert greeting.mood == "warm" and greeting.rate > 1.0 and greeting.pitch > 0
    assert comfort.mood == "gentle" and comfort.rate < 1.0 and comfort.pitch <= 0 and comfort.volume < 0
    assert hint.mood == "patient" and hint.rate < 1.0
    assert question.mood == "curious" and question.pitch > 0
    assert opted_out.rate == 1.0 and opted_out.pitch == 0 and opted_out.volume == 0

    # Anime boy/girl aliases apply youthful lift over plain broadcast baseline
    plain = derive_prosody("我们看这道题的条件。", base_rate=1.0, base_pitch=0)
    genki_girl = derive_prosody("我们看这道题的条件。", base_rate=1.0, base_pitch=0, voice_id="anime-girl-genki")
    sunny_boy = derive_prosody("我们看这道题的条件。", base_rate=1.0, base_pitch=0, voice_id="anime-boy-sunny")
    assert genki_girl.rate > plain.rate and genki_girl.pitch > plain.pitch
    assert sunny_boy.rate > plain.rate and sunny_boy.pitch > plain.pitch
    assert resolve_edge_anime_alias("anime-girl-genki") is not None
    assert resolve_edge_anime_alias("anime-boy-sunny") is not None

    observed: list[tuple[float, int]] = []

    async def capture_engine(_: str, spec: VoiceSpec) -> AsyncIterator[bytes]:
        observed.append((spec.rate, spec.pitch))
        yield b"\x01\x00"

    async def run_queue() -> None:
        service = TTSService({"edge": SpeechEngine("edge", "mp3", capture_engine)})
        queue = SpeechQueue(service, max_in_flight=1)
        base_voice = VoiceSpec(engine="edge", voice_id="zh-CN-YunxiNeural", rate=1.0, pitch=0)
        clauses = [
            "我们先看第一条线索，",
            "把两个核心变量放进同一张表里仔细比对它们各自的变化方向，",
            "再顺手消去公共项，",
            "这样整体脉络就彻底清楚了。",
        ]
        for idx, clause in enumerate(clauses, start=1):
            await queue.enqueue(idx, clause, base_voice)
        await queue.close()
        _ = [item async for item in queue.stream()]

    asyncio.run(run_queue())
    assert len(observed) == 4
    assert len(set(observed)) >= 3


def test_edge_synthesize_passes_rate_pitch_volume_and_resolves_anime_aliases(monkeypatch) -> None:
    captured: dict[str, object] = {}

    class _StubCommunicate:
        def __init__(self, text: str, voice: str, **kwargs: object) -> None:
            captured["text"] = text
            captured["voice"] = voice
            captured.update(kwargs)

        async def stream(self):
            yield {"type": "audio", "data": b"MP3DATA"}

    monkeypatch.setattr(edge_module.edge_tts, "Communicate", _StubCommunicate)

    async def run_alias() -> list[bytes]:
        eng = edge_engine()
        service = TTSService({"edge": eng})
        spec = VoiceSpec(engine="edge", voice_id="anime-girl-genki", rate=1.0, pitch=0)
        return [c.data or b"" async for c in service.stream("太棒啦！", spec) if c.kind == "audio"]

    chunks = asyncio.run(run_alias())
    assert b"".join(chunks) == b"MP3DATA"
    alias = resolve_edge_anime_alias("anime-girl-genki")
    assert alias is not None
    assert captured["voice"] == alias.edge_voice
    assert captured["pitch"] != "+0Hz"
    assert captured["volume"] != "+0%"


def test_studio_voice_references_and_minimax_h3_wav_discovery(tmp_path: Path) -> None:
    refs = list_studio_voice_references(APP_ROOT)
    assert {"jimingge", "luzhixing", "yuwanci"} <= {ref.slug for ref in refs}

    for ref in refs:
        wav_path = ref.audio_path(APP_ROOT)
        assert wav_path.is_file()
        with wave.open(str(wav_path), "rb") as wf:
            assert wf.getnchannels() == 1
            assert wf.getsampwidth() == 2
            assert wf.getframerate() == 24000
            assert wf.getnframes() > 24000 * 3
        assert ref.prompt_text
        assert ref.audio_data_uri(APP_ROOT).startswith("data:audio/wav;base64,")
        assert resolve_studio_voice_reference(ref.slug, allow_plain_match=True) == ref
        assert resolve_studio_voice_reference(ref.clone_voice_id) == ref

    catalog_source = (APP_ROOT / "apps/web/src/features/tutors/voice-catalog.ts").read_text(encoding="utf-8")
    for ref in refs:
        assert ref.id in catalog_source
        assert ref.ref_audio_24k in catalog_source
        assert ref.clone_voice_id in catalog_source

    for voice_name in gemini_voice_catalog():
        assert f"gemini_{voice_name}" in catalog_source

    presets = list_short_drama_tts_presets()
    assert len(presets) >= 7
    for preset in presets:
        assert preset.id in catalog_source

    # Verify automatic discovery of newly dropped MiniMax H3 24 kHz dry WAV + sidecar .txt in an isolated repo dir
    isolated_voices = tmp_path / "assets" / "avatars" / "voices"
    isolated_voices.mkdir(parents=True)
    (isolated_voices / "voices_manifest.json").write_text("[]", encoding="utf-8")
    (isolated_voices / "xingye-ref-24k.wav").write_bytes(_streaming_wav_bytes(b"\x01\x00" * 240, 24000))
    (isolated_voices / "xingye-ref-24k.txt").write_text("这道题交给我，一步步带你拆开。", encoding="utf-8")

    discovered = resolve_studio_voice_reference("xingye", allow_plain_match=True, repo_root=tmp_path)
    assert discovered is not None
    assert discovered.id == "tutor-xingye"
    assert discovered.prompt_text == "这道题交给我，一步步带你拆开。"
    assert discovered.audio_path(tmp_path).is_file()


def test_gpt_sovits_auto_binds_studio_reference_and_expressive_options() -> None:
    captured_payload: dict[str, object] = {}

    class _WavStream(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield _streaming_wav_bytes(b"\x05\x00\x06\x00", sample_rate=24000)

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal captured_payload
        captured_payload = json.loads(request.content)
        return httpx.Response(
            200,
            request=request,
            headers={"content-type": "audio/wav"},
            stream=_WavStream(),
        )

    expected_ref = resolve_studio_voice_reference("tutor-luzhixing", allow_plain_match=True)
    assert expected_ref is not None

    async def run() -> list:
        engine = gpt_sovits_engine(
            "http://127.0.0.1:9880",
            transport=httpx.MockTransport(handler),
            repo_root=APP_ROOT,
        )
        spec = VoiceSpec(
            engine="gpt_sovits",
            voice_id="luzhixing",
            rate=1.05,
            options={"top_k": 15, "top_p": 0.9, "temperature": 0.85, "fragment_interval": 0.25},
        )
        return [chunk async for chunk in engine.synthesize("你好", spec)]

    chunks = asyncio.run(run())
    assert b"".join(c.data for c in chunks) == b"\x05\x00\x06\x00"
    assert captured_payload["ref_audio_path"] == str(expected_ref.audio_path(APP_ROOT))
    assert captured_payload["prompt_text"] == expected_ref.prompt_text
    assert captured_payload["prompt_lang"] == "zh"
    assert captured_payload["top_k"] == 15
    assert captured_payload["top_p"] == 0.9


def test_openai_compat_zero_shot_reference_cloning_and_voice_qualification() -> None:
    zero_shot_preset = next(
        p for p in list_short_drama_tts_presets()
        if p.engine == "openai_compat" and p.supports_zero_shot_reference
    )
    qualified = format_openai_compat_voice(
        zero_shot_preset.model,
        zero_shot_preset.default_voice_id if zero_shot_preset.default_voice_id != "ref_auto" else "anna",
        base_url=zero_shot_preset.base_url,
    )
    assert ":" in qualified

    recorded_bodies: list[dict[str, object]] = []

    class _WavStream(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield _streaming_wav_bytes(b"\x11\x00\x22\x00", sample_rate=24000)

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/audio/speech")
        recorded_bodies.append(json.loads(request.content))
        return httpx.Response(
            200,
            request=request,
            headers={"content-type": "audio/wav"},
            stream=_WavStream(),
        )

    adapter = OpenAICompatibleProvider(
        api_key="sk-test-zero-shot",
        base_url=zero_shot_preset.base_url,
        provider_name="openai-compatible",
        timeout=15.0,
        transport=httpx.MockTransport(handler),
    )
    engine = provider_engine("openai_compat", adapter, base_url=zero_shot_preset.base_url, repo_root=APP_ROOT)
    expected_ref = resolve_studio_voice_reference("yuwanci", allow_plain_match=True)
    assert expected_ref is not None

    async def synthesize_clone() -> list:
        service = TTSService({"openai_compat": engine}, default_engine="openai_compat")
        voice = VoiceSpec(
            engine="openai_compat",
            voice_id="ref_yuwanci",
            model=zero_shot_preset.model,
            rate=1.0,
        )
        return [chunk async for chunk in service.stream("遇到抽象概念，我们一起拆解。", voice)]

    chunks = asyncio.run(synthesize_clone())
    assert [c.kind for c in chunks] == ["audio"]
    assert chunks[0].data == b"\x11\x00\x22\x00"
    assert chunks[0].sample_rate_hz == 24000

    sent = recorded_bodies[-1]
    assert sent["voice"] == ""
    refs_payload = sent["references"]
    assert isinstance(refs_payload, list) and len(refs_payload) == 1
    assert refs_payload[0]["text"] == expected_ref.prompt_text
    decoded_wav = base64.b64decode(refs_payload[0]["audio"].split(",", 1)[1])
    assert decoded_wav[:4] == b"RIFF"


def test_local_neural_receives_dynamic_companion_emotion() -> None:
    captured_emotions: list[str] = []

    class _PcmStream(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b"\x01\x00\x02\x00"

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        captured_emotions.append(str(body.get("emotion")))
        return httpx.Response(
            200,
            request=request,
            headers={
                "content-type": "application/octet-stream",
                "x-audio-format": "pcm_s16le",
                "x-audio-channels": "1",
                "x-audio-sample-rate": "24000",
            },
            stream=_PcmStream(),
        )

    adapter = LocalNeuralTTSProvider(
        base_url="http://127.0.0.1:8001",
        transport=httpx.MockTransport(handler),
    )
    engine = provider_engine("local_neural", adapter, repo_root=APP_ROOT)
    service = TTSService({"local_neural": engine}, default_engine="local_neural")
    voice = VoiceSpec(engine="local_neural", voice_id="Chelsie", model=LOCAL_NEURAL_TTS_MODEL)

    async def run() -> None:
        _ = [chunk async for chunk in service.stream("太棒啦！完全正确！", voice)]
        _ = [chunk async for chunk in service.stream("别急，没关系的，我们慢慢来。", voice)]

    asyncio.run(run())
    assert captured_emotions == ["cheerful", "concerned"]


def test_geminiflow_native_tts_streams_24k_pcm_with_anime_emotion_direction() -> None:
    assert normalize_gemini_api_root("http://127.0.0.1:8317/v1") == "http://127.0.0.1:8317"
    assert normalize_gemini_api_root("https://proxy.example.com/gemini/v1beta/openai") == "https://proxy.example.com/gemini"

    captured_requests: list[tuple[str, dict[str, str], dict[str, object]]] = []
    pcm_raw = b"\x0a\x00\x0b\x00\x0c\x00\x0d\x00"

    def handler(request: httpx.Request) -> httpx.Response:
        captured_requests.append((
            request.url.path,
            dict(request.headers),
            json.loads(request.content),
        ))
        return httpx.Response(
            200,
            request=request,
            headers={"content-type": "application/json"},
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "inlineData": {
                                        "mimeType": "audio/L16;codec=pcm;rate=24000",
                                        "data": base64.b64encode(pcm_raw).decode("ascii"),
                                    }
                                }
                            ]
                        }
                    }
                ]
            },
        )

    engine = gemini_tts_engine(
        api_key="gf-test-key",
        base_url="http://127.0.0.1:8317/v1",
        transport=httpx.MockTransport(handler),
    )
    service = TTSService({"gemini_tts": engine}, default_engine="gemini_tts")

    async def run_boy_and_girl() -> tuple[bytes, bytes]:
        boy_chunks = [
            c.data or b""
            async for c in service.stream(
                "太棒啦！这一步完全正确！",
                VoiceSpec(engine="openai_compat", voice_id="gemini_Puck"),
            )
            if c.kind == "audio"
        ]
        girl_chunks = [
            c.data or b""
            async for c in service.stream(
                "别急，没关系的，我们慢慢来。",
                VoiceSpec(engine="edge", voice_id="gemini_Leda"),
            )
            if c.kind == "audio"
        ]
        return b"".join(boy_chunks), b"".join(girl_chunks)

    boy_audio, girl_audio = asyncio.run(run_boy_and_girl())
    assert boy_audio == pcm_raw
    assert girl_audio == pcm_raw
    assert len(captured_requests) == 2

    path_0, headers_0, body_0 = captured_requests[0]
    assert path_0 == f"/v1beta/models/{default_gemini_tts_model()}:generateContent"
    assert headers_0["authorization"] == "Bearer gf-test-key"
    assert headers_0["x-goog-api-key"] == "gf-test-key"
    gen_cfg_0 = body_0["generationConfig"]  # type: ignore[index]
    assert gen_cfg_0["responseModalities"] == ["AUDIO"]  # type: ignore[index]
    assert gen_cfg_0["speechConfig"]["voiceConfig"]["prebuiltVoiceConfig"]["voiceName"] == "Puck"  # type: ignore[index]
    # The model reads the whole text aloud, so the direction for the voice stands beside it.
    part_0 = body_0["contents"][0]["parts"][0]  # type: ignore[index]
    assert part_0["text"] == "太棒啦！这一步完全正确！"
    assert "anime boy" in part_0["speech_metadata"]["style"] and "cheerful" in part_0["speech_metadata"]["style"]

    _, _, body_1 = captured_requests[1]
    assert body_1["generationConfig"]["speechConfig"]["voiceConfig"]["prebuiltVoiceConfig"]["voiceName"] == "Leda"  # type: ignore[index]
    style_1 = body_1["contents"][0]["parts"][0]["speech_metadata"]["style"]  # type: ignore[index]
    assert "anime girl" in style_1 and "gentle" in style_1

    # An older model that was chosen takes the direction only within the text.
    async def with_an_older_model() -> None:
        voice = VoiceSpec(engine="gemini_tts", voice_id="gemini_Puck", model="an-older-preview-tts")
        async for _ in service.stream("第一步，先看题目。", voice):
            pass

    asyncio.run(with_an_older_model())
    older = captured_requests[-1][2]["contents"][0]["parts"][0]  # type: ignore[index]
    assert set(older) == {"text"}
    assert "anime boy" in older["text"] and older["text"].endswith("第一步，先看题目。")


def test_resolve_tts_reuses_geminiflow_live_connection_with_zero_extra_tts_key(
    client, owner_token, monkeypatch,
) -> None:
    headers = {"Authorization": f"Bearer {owner_token}"}
    container = get_container()

    # User ONLY connects GeminiFlow for `live` (no standalone `tts` role configured!)
    conn_id = container.providers.save_connection(
        label="GeminiFlow",
        provider="openai-compatible",
        base_url="http://127.0.0.1:8317/v1",
        api_key="gf-shared-live-key",
    )["id"]
    from app.llm.presets import get_preset

    live_gemini_model = get_preset("gemini").models["live"] or "live-model"
    container.providers.set_roles(
        {"live": RoleAssignment(connection_id=conn_id, model=live_gemini_model)},
    )

    seen_voices: list[str] = []

    def build_stub_gemini_engine(*, api_key: str | None, base_url: str | None = None, default_model: str | None = None):
        assert api_key == "gf-shared-live-key"
        assert base_url == "http://127.0.0.1:8317/v1"

        async def _synth(text: str, spec: VoiceSpec):
            seen_voices.append(spec.voice_id)
            yield b"\x21\x00\x22\x00"

        return SpeechEngine(name="gemini_tts", format="pcm_s16le", synthesize=_synth, sample_rate_hz=24000)

    monkeypatch.setattr("app.voice.tts.engines.gemini_tts_engine", build_stub_gemini_engine)

    # Configure global GeminiFlow voice auto-assignment via existing /api/v2/voice/settings schema
    saved = client.put(
        "/api/v2/voice/settings",
        headers=headers,
        json={
            "default": {
                "engine": "openai_compat",
                "voice_id": "gemini_auto",
                "model": "",
                "rate": 1.0,
                "pitch": 0,
                "options": {"gemini_tts": True},
            },
            "characters": {},
        },
    )
    assert saved.status_code == 200

    # Boy tutor (tutor-xuechuan) and girl tutor (tutor-chutang) automatically get distinct Gemini anime voices!
    resp_boy = client.post(
        "/api/v2/voice/speak",
        headers=headers,
        json={"character_id": "tutor-xuechuan", "text": "早安，一起开始吧！"},
    )
    resp_girl = client.post(
        "/api/v2/voice/speak",
        headers=headers,
        json={"character_id": "tutor-chutang", "text": "没关系的，我们慢慢来。"},
    )
    assert resp_boy.status_code == 200 and resp_boy.json()["kind"] == "audio"
    assert resp_boy.json()["engine"] == "gemini_tts"
    assert resp_girl.status_code == 200 and resp_girl.json()["kind"] == "audio"
    assert resp_girl.json()["engine"] == "gemini_tts"
    assert seen_voices == ["Puck", "Leda"]

    # All 6 new anime boy/girl tutors (07..12) also auto-map to distinct character-matched Gemini voices
    new_tutor_expected = {
        "tutor-lingyao": "Fenrir",
        "tutor-xiaxingye": "Puck",
        "tutor-guqingyan": "Orus",
        "tutor-tangling": "Zephyr",
        "tutor-lumian": "Leda",
        "tutor-sufeiyu": "Kore",
        "tutor-luzhixing": "Orus",
        "tutor-yuwanci": "Aoede",
        "tutor-jimingge": "Zephyr",
    }
    for tutor_id, expected_voice in new_tutor_expected.items():
        resp_new = client.post(
            "/api/v2/voice/speak",
            headers=headers,
            json={"character_id": tutor_id, "text": "一起开冲吧！"},
        )
        assert resp_new.status_code == 200 and resp_new.json()["engine"] == "gemini_tts"
        assert seen_voices[-1] == expected_voice


def test_resolve_tts_auto_binds_distinct_studio_references_per_character(client, owner_token) -> None:
    headers = {"Authorization": f"Bearer {owner_token}"}
    container = get_container()

    saved = client.put(
        "/api/v2/voice/settings",
        headers=headers,
        json={
            "default": {
                "engine": "gpt_sovits",
                "voice_id": "auto",
                "rate": 1.0,
                "pitch": 0,
                "options": {"base_url": "http://127.0.0.1:9880"},
            },
            "characters": {},
        },
    )
    assert saved.status_code == 200

    async def inspect_characters() -> tuple[VoiceSpec, VoiceSpec]:
        _, spec_a = await resolve_tts(container, "tutor-luzhixing")
        _, spec_b = await resolve_tts(container, "tutor-jimingge")
        return spec_a, spec_b

    luzhixing_spec, jimingge_spec = asyncio.run(inspect_characters())
    assert luzhixing_spec.options["ref_audio_path"] != jimingge_spec.options["ref_audio_path"]
    assert str(luzhixing_spec.options["ref_audio_path"]).endswith("luzhixing-ref-24k.wav")
    assert str(jimingge_spec.options["ref_audio_path"]).endswith("jimingge-ref-24k.wav")
    assert luzhixing_spec.options["prompt_text"] != jimingge_spec.options["prompt_text"]

    zero_shot_preset = next(
        p for p in list_short_drama_tts_presets()
        if p.engine == "openai_compat" and p.supports_zero_shot_reference
    )
    conn_id = container.providers.save_connection(
        label="CloudSpeech",
        provider="openai-compatible",
        base_url=zero_shot_preset.base_url,
        api_key="sk-test-cloud-clone",
    )["id"]
    container.providers.set_roles({"tts": RoleAssignment(connection_id=conn_id, model=zero_shot_preset.model)})

    saved_cloud = client.put(
        "/api/v2/voice/settings",
        headers=headers,
        json={
            "default": {
                "engine": "openai_compat",
                "voice_id": "ref_auto",
                "model": "",
                "rate": 1.0,
                "pitch": 0,
                "options": {"bind_reference": True},
            },
            "characters": {},
        },
    )
    assert saved_cloud.status_code == 200

    cloud_luzhixing, cloud_jimingge = asyncio.run(inspect_characters())
    assert cloud_luzhixing.voice_id == "ref_luzhixing"
    assert cloud_jimingge.voice_id == "ref_jimingge"
    assert cloud_luzhixing.model == zero_shot_preset.model
