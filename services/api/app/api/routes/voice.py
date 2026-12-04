from __future__ import annotations

import asyncio
import base64
import json
from contextlib import aclosing
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field, StringConstraints, model_validator

from app.api.deps import ServiceContainer, get_container, require_owner
from app.providers.url_policy import is_local_endpoint
from app.services.settings_store import get_setting, put_setting
from app.voice.sherpa import ENGINE, MODEL_DOWNLOAD_BYTES, MODEL_LICENSE_URL
from app.voice.stt import MAX_PCM_BYTES, STT_SETTING_KEY, SttEngine, VoiceTranscriber, get_stt_engine
from app.voice.tts.engines import probe_voice_engines, resolve_tts

router = APIRouter(prefix="/voice", dependencies=[Depends(require_owner)])
Container = Annotated[ServiceContainer, Depends(get_container)]
VoiceEngine = Literal[
    "edge",
    "openai_compat",
    "gemini_tts",
    "elevenlabs",
    "local_neural",
    "local_sherpa_tts",
    "gpt_sovits",
    "browser",
]


class VoiceSetting(BaseModel):
    engine: VoiceEngine = "edge"
    voice_id: str = Field(default="", max_length=240)
    model: str = Field(default="", max_length=240)
    rate: float = Field(default=1, ge=0.5, le=2)
    pitch: int = Field(default=0, ge=-100, le=100)
    options: dict[str, str | int | float | bool] = Field(default_factory=dict, max_length=12)

    @model_validator(mode="after")
    def validate_engine_options(self) -> VoiceSetting:
        if self.engine != "browser" and not self.voice_id.strip():
            raise ValueError("Choose a voice for the selected engine.")
        if self.engine == "gpt_sovits":
            endpoint = self.options.get("base_url")
            if not isinstance(endpoint, str) or not is_local_endpoint(endpoint):
                raise ValueError("Set a local GPT-SoVITS endpoint.")
        if any(len(key) > 80 or isinstance(value, str) and len(value) > 1_000 for key, value in self.options.items()):
            raise ValueError("Voice options are too long.")
        return self


class VoiceSettings(BaseModel):
    default: VoiceSetting | None = None
    characters: dict[str, VoiceSetting] = Field(default_factory=dict, max_length=100)


class VoiceStatus(BaseModel):
    stt_configured: bool
    tts_configured: bool
    input_modes: list[Literal["push_to_talk", "hands_free"]]
    sample_rate_hz: Literal[16000] = 16000


class SttSettings(BaseModel):
    mode: Literal["online", "offline"] = "online"
    engine: SttEngine
    local_runtime_available: bool
    local_model_available: bool
    license_url: str = MODEL_LICENSE_URL
    download_bytes: int = MODEL_DOWNLOAD_BYTES


class SttSettingUpdate(BaseModel):
    engine: SttEngine
    download_model: bool = False


class MicrophoneTestResult(BaseModel):
    accepted: bool
    text: str = ""
    discard_reason: Literal["too_short", "silence", "empty", "echo"] | None = None


class VoicePreviewRequest(BaseModel):
    character_id: str = Field(min_length=1, max_length=120)
    text: str | None = Field(default=None, min_length=1, max_length=240)


class VoicePreviewResult(BaseModel):
    kind: Literal["audio", "browser", "unavailable"]
    text: str
    engine: str
    format: Literal["pcm_s16le", "mp3"] | None = None
    sample_rate_hz: int | None = None
    audio_b64: str | None = None
    warning: str | None = None


class VoiceSpeakRequest(BaseModel):
    character_id: str | None = Field(default=None, min_length=1, max_length=120)
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=240)] | None = None
    voice_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{2,60}$")


class VoiceSpeakResult(BaseModel):
    kind: Literal["audio", "unavailable"]
    text: str
    engine: str
    format: Literal["pcm_s16le", "mp3"] | None = None
    sample_rate_hz: int | None = None
    audio_b64: str | None = None
    warning: str | None = None
    reason_code: str | None = None
    word_timings: list[dict[str, object]] | None = None
    degraded_from: str | None = None


class VoiceEngineProbe(BaseModel):
    engine: VoiceEngine
    ready: bool
    active_default: bool = False
    detail: str = ""
    model: str | None = None
    device: str | None = None


class VoiceEnginesStatus(BaseModel):
    mode: Literal["online", "offline"] = "online"
    active_engine: str
    engines: list[VoiceEngineProbe]


def load_voice_settings(container: ServiceContainer) -> VoiceSettings:
    value = get_setting(container.repository, container.settings.voice_settings_key, None)
    return VoiceSettings.model_validate(value) if value is not None else VoiceSettings()


async def _bounded_pcm_body(request: Request) -> bytes:
    pcm16 = bytearray()
    async for chunk in request.stream():
        if len(pcm16) + len(chunk) > MAX_PCM_BYTES:
            raise HTTPException(
                413,
                detail={"code": "audio_too_large", "message": "Speech input is limited to 60 seconds."},
            )
        pcm16.extend(chunk)
    return bytes(pcm16)


@lru_cache
def _voice_copy(root: Path) -> dict[str, str]:
    path = root / "services/api/app/i18n/zh-CN.json"
    return json.loads(path.read_text(encoding="utf-8"))


@router.get("/settings", response_model=VoiceSettings)
def get_voice_settings(container: Container) -> VoiceSettings:
    return load_voice_settings(container)


@router.put("/settings", response_model=VoiceSettings)
async def update_voice_settings(payload: VoiceSettings, container: Container) -> VoiceSettings:
    if container.settings.offline_mode:
        requested = [voice for voice in [payload.default, *payload.characters.values()] if voice is not None]
        if any(voice.engine not in {"local_neural", "local_sherpa_tts"} for voice in requested):
            raise HTTPException(
                409,
                detail={"code": "offline_tts_only", "message": "Choose an installed local speech engine."},
            )
    known = {character.id for character in container.tutors.list_characters()}
    unknown = payload.characters.keys() - known
    if unknown:
        raise HTTPException(
            404,
            detail={"code": "character_not_found", "message": "A configured teacher is unavailable."},
        )
    async with container.settings_lock:
        await asyncio.to_thread(
            put_setting,
            container.repository,
            container.settings.voice_settings_key,
            payload.model_dump(mode="json"),
        )
    return payload


@router.get("/stt", response_model=SttSettings)
def get_stt_settings(container: Container) -> SttSettings:
    return SttSettings(
        mode="offline" if container.settings.offline_mode else "online",
        engine=get_stt_engine(container.repository),
        local_runtime_available=container.local_stt.runtime_available(),
        local_model_available=container.local_stt.model_available(),
    )


@router.put("/stt", response_model=SttSettings)
async def update_stt_settings(payload: SttSettingUpdate, container: Container) -> SttSettings:
    if container.settings.offline_mode and (payload.engine != ENGINE or payload.download_model):
        raise HTTPException(
            409,
            detail={"code": "offline_stt_only", "message": "Offline mode uses preinstalled local recognition."},
        )
    if payload.engine == ENGINE and not container.local_stt.model_available():
        if not payload.download_model:
            raise HTTPException(409, detail={"code": "model_download_required", "message": "Review the license and download the model first."})
        await asyncio.to_thread(container.local_stt.install)
    if payload.engine == ENGINE and not container.local_stt.runtime_available():
        raise HTTPException(409, detail={"code": "local_stt_required", "message": "Install the optional local STT runtime."})
    if not container.settings.offline_mode:
        async with container.settings_lock:
            await asyncio.to_thread(put_setting, container.repository, STT_SETTING_KEY, payload.engine)
    return await asyncio.to_thread(get_stt_settings, container)


@router.get("/status", response_model=VoiceStatus)
def get_voice_status(container: Container) -> VoiceStatus:
    stt = get_stt_settings(container)
    ready = (
        stt.local_model_available and stt.local_runtime_available
        if stt.engine == ENGINE else "stt" in container.providers.get_roles()
    )
    return VoiceStatus(
        stt_configured=ready,
        tts_configured=True,
        input_modes=["push_to_talk", "hands_free"],
    )


@router.get("/engines", response_model=VoiceEnginesStatus)
async def get_voice_engines(container: Container, refresh: bool = False) -> VoiceEnginesStatus:
    probed = await probe_voice_engines(container, force=refresh)
    return VoiceEnginesStatus.model_validate(probed)


async def synthesize_tutor_speech(
    container: ServiceContainer,
    *,
    character_id: str | None = None,
    text: str | None = None,
    voice_id: str | None = None,
) -> VoiceSpeakResult:
    if character_id:
        character = await asyncio.to_thread(container.tutors.get_character, character_id)
    else:
        default_id = await asyncio.to_thread(get_setting, container.repository, "default_character_id", None)
        character = await asyncio.to_thread(container.tutors.resolve_active_character, default_id)
    if character is None:
        raise HTTPException(
            404,
            detail={"code": "character_not_found", "message": "Teacher is unavailable."},
        )
    spoken_text = text or _voice_copy(container.settings.repo_root)["preview_sample"].format(name=character.name)
    configured = await asyncio.to_thread(load_voice_settings, container)
    override = configured.characters.get(character.id)
    offline = container.settings.offline_mode
    unavailable_code = "offline_tts_unavailable" if offline else "tts_unavailable"
    if not offline and voice_id is None and override is not None and override.engine == "browser":
        return VoiceSpeakResult(
            kind="unavailable", text=spoken_text, engine="browser", reason_code="browser_engine",
        )
    service, voice = await resolve_tts(container, character.id)
    if voice_id and not offline:
        target_engine = "edge" if voice.engine == "browser" else voice.engine
        lowered_vid = voice_id.strip().lower()
        if lowered_vid.startswith(("zh-", "en-", "anime-")):
            target_engine = "edge"
        elif (
            lowered_vid.startswith(("zf_", "zm_", "kokoro_", "sherpa_"))
            and "local_sherpa_tts" in service.engines
        ):
            target_engine = "local_sherpa_tts"
        elif lowered_vid.startswith(("ref_", "ref:")):
            if target_engine not in {"local_neural", "local_sherpa_tts", "openai_compat", "gpt_sovits"}:
                if "local_neural" in service.engines:
                    target_engine = "local_neural"
                elif "local_sherpa_tts" in service.engines:
                    target_engine = "local_sherpa_tts"
        voice = voice.__class__(
            engine=target_engine,
            voice_id=voice_id,
            model=voice.model,
            rate=voice.rate,
            pitch=voice.pitch,
            options=voice.options,
        )
    if not offline and voice.engine == "browser":
        return VoiceSpeakResult(
            kind="unavailable", text=spoken_text, engine="browser", reason_code="browser_engine",
        )

    audio = bytearray()
    requested_engine = voice.engine
    engine = voice.engine
    degraded_from: str | None = None
    word_timings: list[dict[str, object]] = []
    audio_format: Literal["pcm_s16le", "mp3"] | None = None
    sample_rate = None
    warning = None
    try:
        async with aclosing(service.stream(spoken_text, voice)) as chunks:
            async for chunk in chunks:
                engine = chunk.engine
                if chunk.kind == "fallback":
                    warning = chunk.reason
                    if degraded_from is None and requested_engine != "browser":
                        degraded_from = requested_engine
                    if chunk.engine == "browser":
                        return VoiceSpeakResult(
                            kind="unavailable",
                            text=spoken_text,
                            engine="browser",
                            warning=warning,
                            reason_code=unavailable_code,
                            degraded_from=degraded_from,
                        )
                    continue
                if chunk.format is not None:
                    audio_format = chunk.format
                if chunk.sample_rate_hz is not None:
                    sample_rate = chunk.sample_rate_hz
                if chunk.word_timings:
                    word_timings.extend(chunk.word_timings)
                if chunk.data:
                    audio.extend(chunk.data)
                if len(audio) > 10 * 1024 * 1024:
                    return VoiceSpeakResult(
                        kind="unavailable",
                        text=spoken_text,
                        engine=engine,
                        reason_code=unavailable_code if offline else "tts_too_large",
                        degraded_from=degraded_from,
                    )
    except Exception:
        return VoiceSpeakResult(
            kind="unavailable",
            text=spoken_text,
            engine=engine,
            reason_code=unavailable_code,
            degraded_from=degraded_from or requested_engine,
        )
    if not audio or audio_format is None:
        return VoiceSpeakResult(
            kind="unavailable",
            text=spoken_text,
            engine=engine,
            warning=warning,
            reason_code=unavailable_code if offline else "tts_empty",
            degraded_from=degraded_from,
        )
    return VoiceSpeakResult(
        kind="audio",
        text=spoken_text,
        engine=engine,
        format=audio_format,
        sample_rate_hz=sample_rate,
        audio_b64=base64.b64encode(audio).decode("ascii"),
        warning=warning,
        reason_code=None,
        word_timings=word_timings or None,
        degraded_from=degraded_from,
    )


@router.post("/speak", response_model=VoiceSpeakResult)
async def speak_text(payload: VoiceSpeakRequest, request: Request, container: Container) -> VoiceSpeakResult:
    async def disconnected() -> None:
        while (await request.receive())["type"] != "http.disconnect":
            pass

    synthesis = asyncio.create_task(synthesize_tutor_speech(
        container,
        character_id=payload.character_id,
        text=payload.text,
        voice_id=payload.voice_id,
    ))
    disconnect = asyncio.create_task(disconnected())
    try:
        await asyncio.wait({synthesis, disconnect}, return_when=asyncio.FIRST_COMPLETED)
        if synthesis.done():
            return synthesis.result()
        raise HTTPException(499, detail={"code": "speech_cancelled", "message": "Speech playback was cancelled."})
    finally:
        disconnect.cancel()
        synthesis.cancel()
        await asyncio.gather(disconnect, synthesis, return_exceptions=True)


@router.post("/preview", response_model=VoicePreviewResult)
async def preview_voice(payload: VoicePreviewRequest, container: Container) -> VoicePreviewResult:
    result = await synthesize_tutor_speech(
        container,
        character_id=payload.character_id,
        text=payload.text,
    )
    if result.kind == "unavailable":
        return VoicePreviewResult(
            kind="unavailable" if container.settings.offline_mode else "browser",
            text=result.text,
            engine=result.engine,
            warning=result.warning,
        )
    return VoicePreviewResult(
        kind="audio",
        text=result.text,
        engine=result.engine,
        format=result.format,
        sample_rate_hz=result.sample_rate_hz,
        audio_b64=result.audio_b64,
        warning=result.warning,
    )


@router.post("/microphone-test", response_model=MicrophoneTestResult)
async def microphone_test(
    request: Request,
    container: Container,
    content_length: Annotated[int | None, Header()] = None,
) -> MicrophoneTestResult:
    if content_length is not None and content_length > MAX_PCM_BYTES:
        raise HTTPException(
            413,
            detail={"code": "audio_too_large", "message": "Speech input is limited to 60 seconds."},
        )
    content_type = request.headers.get("content-type", "").partition(";")[0].strip().lower()
    if content_type not in {"audio/pcm", "application/octet-stream"}:
        raise HTTPException(
            415,
            detail={"code": "unsupported_audio", "message": "Send little-endian 16 kHz PCM audio."},
        )
    pcm16 = await _bounded_pcm_body(request)
    result = await VoiceTranscriber(
        container.gateway, local=container.local_stt, repository=container.repository,
    ).transcribe_pcm16(pcm16)
    return MicrophoneTestResult(
        accepted=result.accepted,
        text=result.text,
        discard_reason=result.discard_reason,
    )
