from __future__ import annotations

import asyncio
from dataclasses import dataclass
from collections.abc import AsyncIterator
from contextlib import aclosing
from dataclasses import replace
from datetime import date
from pathlib import Path
from time import monotonic
from typing import TYPE_CHECKING

import httpx

from app.core.config import APP_ROOT
from app.llm.presets import announced_end
from app.providers.base import ProviderAdapter, iter_pcm16_audio_chunks
from app.providers.errors import (
    ProviderError,
    ProviderProtocolError,
    ProviderTimeoutError,
    ProviderUnavailableError,
)
from app.providers.factory import GEMINI_DEFAULT_BASE_URL
from app.providers.local_neural_tts import (
    LOCAL_NEURAL_TTS_MODEL,
    LocalNeuralTTSProvider,
    split_local_neural_clauses,
)
from app.providers.openai_compatible import OpenAICompatibleProvider
from app.providers.url_policy import is_local_endpoint, is_loopback_endpoint, validate
from app.services.settings_store import get_setting
from app.voice.tts.cloning import (
    ShortDramaTtsPreset,
    StudioVoiceReference,
    format_openai_compat_voice,
    get_short_drama_tts_preset,
    is_reference_voice_token,
    list_short_drama_tts_presets,
    list_studio_voice_references,
    resolve_studio_voice_reference,
)
from app.voice.tts.edge import (
    DEFAULT_VOICE,
    EdgeUnavailableError,
    synthesize_with_timings as edge_synthesize_with_timings,
)
from app.voice.tts.gemini_tts import (
    default_gemini_tts_model,
    gemini_edge_fallback_alias,
    gemini_tts_engine,
    is_gemini_voice_token,
    resolve_gemini_voice_name,
)
from app.voice.tts.pipeline import EngineAudioChunk, SpeechEngine, SpeechSynthesisError, TTSService, VoiceSpec
from app.voice.tts.prosody import resolve_edge_anime_alias
from app.voice.tts.sherpa_tts import (
    estimate_word_timings,
    local_sherpa_tts_engine,
    resolve_sherpa_tts_dir,
    resolve_sherpa_voice_name,
    resolve_zipvoice_tts_dir,
    sherpa_runtime_available,
)

if TYPE_CHECKING:
    from app.api.deps import ServiceContainer
    from app.services.provider_registry import ResolvedRole

__all__ = [
    "ShortDramaTtsPreset",
    "StudioVoiceReference",
    "clear_local_neural_health_cache",
    "describe_voice_choice",
    "edge_engine",
    "format_openai_compat_voice",
    "gemini_tts_engine",
    "get_short_drama_tts_preset",
    "gpt_sovits_engine",
    "list_short_drama_tts_presets",
    "list_studio_voice_references",
    "local_sherpa_tts_engine",
    "probe_local_neural_health",
    "probe_voice_engines",
    "provider_engine",
    "resolve_studio_voice_reference",
    "resolve_tts",
]

_PROVIDER_ENGINES = {
    "openai-compatible": "openai_compat",
    "elevenlabs": "elevenlabs",
    "local-neural": "local_neural",
}
# Two choices without an engine of their own: the best voice installed on this PC, and no voice at all.
ON_THIS_PC = "this_pc"
CAPTIONS = "text"
VOICELESS_ENGINES = frozenset({"browser", ON_THIS_PC, CAPTIONS})
_ALLOWED_COMPANION_EMOTIONS = frozenset(
    {"neutral", "warm", "cheerful", "curious", "focused", "playful", "concerned"}
)
_GPT_SOVITS_EXTRA_KEYS = (
    "top_k",
    "top_p",
    "temperature",
    "fragment_interval",
    "repetition_penalty",
    "seed",
    "super_sampling",
    "parallel_infer",
)
_OPENAI_SPEECH_EXTRA_KEYS = (
    "gain",
    "emotion",
    "instruction",
    "instructions",
    "style",
    "top_p",
    "temperature",
    "repetition_penalty",
)
@dataclass(frozen=True)
class NeuralHealth:
    state: str
    source_model: str = ""
    device: str = ""
    local_files_only: bool = False


_LOCAL_NEURAL_HEALTH_CACHE: dict[str, tuple[float, NeuralHealth]] = {}
_LOCAL_NEURAL_HEALTH_TTL_SEC = 15.0
_LOCAL_NEURAL_PCM_CHUNK_BYTES = 1920 * 4
_LOCAL_NEURAL_MASCOT_SPEAKERS: dict[str, str] = {
    "tutor-panda": "Vivian",
    "tutor-rabbit": "Serena",
    "tutor-hero": "Eric",
    "tutor-robot": "Dylan",
}


def clear_local_neural_health_cache() -> None:
    _LOCAL_NEURAL_HEALTH_CACHE.clear()


async def read_local_neural_health(
    base_url: str,
    *,
    force: bool = False,
    timeout: float = 0.35,
    transport: httpx.AsyncBaseTransport | None = None,
) -> NeuralHealth:
    """Read state of the optional local GPU neural TTS sidecar (:8001)."""
    root = base_url.strip().rstrip("/")
    try:
        if not root or not is_local_endpoint(root):
            return NeuralHealth("sidecar_stopped")
    except ProviderError:
        return NeuralHealth("sidecar_stopped")
    now = monotonic()
    if not force and transport is None:
        cached = _LOCAL_NEURAL_HEALTH_CACHE.get(root)
        if cached is not None:
            ttl = _LOCAL_NEURAL_HEALTH_TTL_SEC if cached[1].state == "ready" else 2.0
            if now - cached[0] < ttl:
                return cached[1]
    health = NeuralHealth("sidecar_stopped")
    try:
        async with httpx.AsyncClient(
            base_url=f"{root}/",
            timeout=timeout,
            transport=transport,
            follow_redirects=False,
            trust_env=False,
        ) as client:
            response = await client.get("healthz")
        if response.status_code in {200, 503}:
            payload = response.json()
            if isinstance(payload, dict):
                state = payload.get("status")
                if (state == "ready" and response.status_code == 200) or state in ("loading", "error"):
                    source = payload.get("source_model") or payload.get("model")
                    device = payload.get("device")
                    health = NeuralHealth(
                        state,
                        source[:240] if isinstance(source, str) else "",
                        device if device in ("cuda", "cpu") else "",
                        payload.get("local_files_only") is True,
                    )
    except (httpx.HTTPError, ValueError, OSError):
        health = NeuralHealth("sidecar_stopped")
    if transport is None:
        _LOCAL_NEURAL_HEALTH_CACHE[root] = (now, health)
    return health


async def probe_local_neural_health(
    base_url: str,
    *,
    force: bool = False,
    timeout: float = 0.35,
    transport: httpx.AsyncBaseTransport | None = None,
) -> bool:
    return (await read_local_neural_health(
        base_url, force=force, timeout=timeout, transport=transport,
    )).state == "ready"


async def _builtin_neural_health(container: ServiceContainer, *, force: bool = False) -> NeuralHealth:
    settings = container.settings
    if not settings.builtin_neural_tts_enabled:
        return NeuralHealth("disabled")
    base_url = settings.local_neural_tts_base_url
    if settings.offline_mode and not is_loopback_endpoint(base_url):
        return NeuralHealth("offline_blocked")
    health = await read_local_neural_health(base_url, force=force)
    if settings.offline_mode and health.state in {"ready", "loading"} and not health.local_files_only:
        return NeuralHealth("offline_blocked")
    return health


def _resolve_edge_voice_name(voice_id: str, *, character_id: str | None = None) -> str:
    alias = resolve_edge_anime_alias(voice_id)
    if alias is not None:
        return alias.edge_voice
    gemini_fallback = gemini_edge_fallback_alias(voice_id, character_id=character_id)
    if gemini_fallback is not None:
        mapped = resolve_edge_anime_alias(gemini_fallback)
        return mapped.edge_voice if mapped is not None else DEFAULT_VOICE
    return voice_id


def edge_engine(gateway: object | None = None) -> SpeechEngine:
    from app.llm.gateway import LLMGateway

    use_gateway_preview = False
    if gateway is not None and hasattr(gateway, "preview_voice"):
        is_default_impl = (
            isinstance(gateway, LLMGateway)
            and "preview_voice" not in vars(gateway)
            and type(gateway).preview_voice is LLMGateway.preview_voice
        )
        use_gateway_preview = not is_default_impl

    async def synthesize(text: str, voice: VoiceSpec) -> AsyncIterator[bytes | EngineAudioChunk]:
        char_id = voice.options.get("_character_id")
        resolved_edge_voice = _resolve_edge_voice_name(
            voice.voice_id,
            character_id=char_id if isinstance(char_id, str) else None,
        )
        try:
            if use_gateway_preview and gateway is not None:
                audio = await gateway.preview_voice(text, resolved_edge_voice, voice.rate, voice.pitch)  # type: ignore[attr-defined]
                if audio:
                    yield audio
                return
            raw_vol = voice.options.get("_prosody_volume", 0)
            volume = int(raw_vol) if isinstance(raw_vol, (int, float)) and not isinstance(raw_vol, bool) else 0
            pending_timings: list[dict[str, object]] = []
            async with aclosing(
                edge_synthesize_with_timings(text, resolved_edge_voice, voice.rate, voice.pitch, volume)
            ) as events:
                async for audio_chunk, timing in events:
                    if timing is not None:
                        pending_timings.append(timing)
                    if audio_chunk:
                        if pending_timings:
                            yield EngineAudioChunk(audio_chunk, word_timings=pending_timings)
                            pending_timings = []
                        else:
                            yield audio_chunk
            if pending_timings:
                yield EngineAudioChunk(b"", word_timings=pending_timings)
        except EdgeUnavailableError as error:
            raise SpeechSynthesisError("edge", str(error)) from error

    return SpeechEngine(name="edge", format="mp3", synthesize=synthesize)


def _needs_custom_openai_speech(voice: VoiceSpec, *, repo_root: Path) -> StudioVoiceReference | None:
    char_id = voice.options.get("_character_id")
    character_id = char_id if isinstance(char_id, str) else None
    if is_reference_voice_token(voice.voice_id, voice.options):
        return resolve_studio_voice_reference(
            voice.voice_id,
            character_id=character_id,
            options=voice.options,
            repo_root=repo_root,
        )
    return None


async def _stream_openai_compat_with_options(
    adapter: OpenAICompatibleProvider,
    *,
    text: str,
    voice: VoiceSpec,
    reference: StudioVoiceReference | None,
    repo_root: Path,
) -> AsyncIterator[bytes | EngineAudioChunk]:
    if not text.strip():
        raise SpeechSynthesisError("openai_compat", "Text is required for speech synthesis.")
    speed = max(0.25, min(4.0, float(voice.rate)))
    raw_sr = voice.options.get("sample_rate_hz", 24000)
    sample_rate = int(raw_sr) if isinstance(raw_sr, int) and not isinstance(raw_sr, bool) and raw_sr > 0 else 24000
    response_format = str(voice.options.get("response_format", "pcm")).strip().lower()
    if response_format not in {"pcm", "wav"}:
        response_format = "pcm"

    formatted_voice = format_openai_compat_voice(
        voice.model,
        voice.voice_id,
        base_url=adapter.base_url,
        options=voice.options,
    )
    payload: dict[str, object] = {
        "model": voice.model,
        "input": text,
        "voice": "" if reference is not None else formatted_voice,
        "speed": speed,
        "response_format": response_format,
        "sample_rate": sample_rate,
    }
    if reference is not None:
        prompt_override = voice.options.get("prompt_text")
        prompt_text = (
            prompt_override.strip()
            if isinstance(prompt_override, str) and prompt_override.strip()
            else reference.prompt_text
        )
        try:
            audio_uri = await asyncio.to_thread(reference.audio_data_uri, repo_root)
        except OSError as exc:
            raise SpeechSynthesisError("openai_compat", "Studio reference audio file is unavailable.") from exc
        payload["references"] = [{"audio": audio_uri, "text": prompt_text}]

    for extra_key in _OPENAI_SPEECH_EXTRA_KEYS:
        if extra_key in voice.options:
            payload[extra_key] = voice.options[extra_key]

    async with adapter._client() as client:
        try:
            async with client.stream("POST", "audio/speech", json=payload) as response:
                adapter._raise_for_status(response)
                content_type = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
                if content_type in {"audio/wav", "audio/x-wav"} or response_format == "wav":
                    async for wav_chunk in _wav_pcm_stream(response.aiter_bytes(), provider=adapter.name):
                        yield wav_chunk
                else:
                    async for pcm in iter_pcm16_audio_chunks(response.aiter_bytes(), provider=adapter.name):
                        yield EngineAudioChunk(pcm, sample_rate)
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError(
                provider=adapter.name,
                public_detail="The provider timed out. Please retry.",
            ) from exc
        except httpx.RequestError as exc:
            raise ProviderUnavailableError(
                provider=adapter.name,
                public_detail="The provider is unavailable. Please retry.",
            ) from exc


def provider_engine(
    name: str,
    adapter: ProviderAdapter,
    *,
    base_url: str | None = None,
    repo_root: Path = APP_ROOT,
) -> SpeechEngine:
    resolved_base_url = base_url or getattr(adapter, "base_url", None)

    async def synthesize(text: str, voice: VoiceSpec) -> AsyncIterator[bytes | EngineAudioChunk]:
        try:
            speed = voice.rate
            if name == "elevenlabs":
                speed = max(0.7, min(1.2, speed))
            else:
                speed = max(0.25, min(4.0, speed))

            if isinstance(adapter, OpenAICompatibleProvider):
                reference = _needs_custom_openai_speech(voice, repo_root=repo_root)
                has_extra = any(k in voice.options for k in _OPENAI_SPEECH_EXTRA_KEYS) or (
                    voice.options.get("response_format") == "wav"
                )
                if reference is not None or has_extra:
                    async with aclosing(
                        _stream_openai_compat_with_options(
                            adapter,
                            text=text,
                            voice=replace(voice, rate=speed),
                            reference=reference,
                            repo_root=repo_root,
                        )
                    ) as chunks:
                        async for chunk in chunks:
                            yield chunk
                    return
                if is_reference_voice_token(voice.voice_id, voice.options):
                    raise SpeechSynthesisError(name, "Requested studio voice reference was not found.")

            effective_voice_id = (
                format_openai_compat_voice(
                    voice.model,
                    voice.voice_id,
                    base_url=resolved_base_url if isinstance(resolved_base_url, str) else None,
                    options=voice.options,
                )
                if name == "openai_compat"
                else voice.voice_id
            )

            kwargs: dict[str, object] = {}
            if getattr(adapter, "supports_companion_emotion", False):
                raw_emotion = voice.options.get("emotion") or voice.options.get("_prosody_emotion")
                if isinstance(raw_emotion, str) and raw_emotion in _ALLOWED_COMPANION_EMOTIONS:
                    kwargs["emotion"] = raw_emotion
                if isinstance(adapter, LocalNeuralTTSProvider):
                    lowered_vid = voice.voice_id.strip().lower()
                    if is_reference_voice_token(voice.voice_id, voice.options) or lowered_vid in {
                        "",
                        "auto",
                        "default",
                        "character",
                    }:
                        char_id = voice.options.get("_character_id")
                        ref = resolve_studio_voice_reference(
                            voice.voice_id,
                            character_id=char_id if isinstance(char_id, str) else None,
                            options=voice.options,
                            allow_plain_match=True,
                            repo_root=repo_root,
                        )
                        if ref is not None:
                            effective_voice_id = ref.clone_voice_id
                            kwargs["ref_audio_path"] = str(ref.audio_path(repo_root))
                            kwargs["prompt_text"] = ref.prompt_text
                        elif lowered_vid in {"", "auto", "default", "character"}:
                            effective_voice_id = _LOCAL_NEURAL_MASCOT_SPEAKERS.get(
                                char_id if isinstance(char_id, str) else "",
                                "Vivian",
                            )

            if isinstance(adapter, LocalNeuralTTSProvider):
                clauses = split_local_neural_clauses(text)
                cumulative_ms = 0.0
                for clause_idx, clause in enumerate(clauses):
                    clause_stream = adapter.synthesize_speech_stream(
                        model=voice.model,
                        text=clause,
                        voice_id=effective_voice_id,
                        speed=speed,
                        **kwargs,  # type: ignore[arg-type]
                    )
                    pcm_buffer = bytearray()
                    async with aclosing(clause_stream) as chunks:
                        async for chunk in chunks:
                            if chunk:
                                pcm_buffer.extend(chunk)
                    if not pcm_buffer:
                        continue
                    pcm_bytes = bytes(pcm_buffer)
                    duration_ms = (len(pcm_bytes) / (2 * 24000)) * 1000.0
                    timings = estimate_word_timings(
                        clause,
                        duration_ms,
                        start_offset_ms=cumulative_ms,
                    )
                    pause_ms = 0.0
                    if clause_idx < len(clauses) - 1:
                        strong_end = clause[-1] in "\u3002\uff01\uff1f!?\uff1b;."
                        pause_ms = 90.0 if strong_end else 55.0
                        pause_samples = int(round(24000 * (pause_ms / 1000.0)))
                        if pause_samples > 0:
                            pcm_bytes += b"\x00\x00" * pause_samples
                    cumulative_ms += duration_ms + pause_ms
                    first_piece = True
                    for offset in range(0, len(pcm_bytes), _LOCAL_NEURAL_PCM_CHUNK_BYTES):
                        piece = pcm_bytes[offset:offset + _LOCAL_NEURAL_PCM_CHUNK_BYTES]
                        if piece:
                            yield EngineAudioChunk(
                                piece,
                                24000,
                                word_timings=timings if first_piece and timings else None,
                            )
                            first_piece = False
                return

            stream = adapter.synthesize_speech_stream(
                model=voice.model,
                text=text,
                voice_id=effective_voice_id,
                speed=speed,
                **kwargs,  # type: ignore[arg-type]
            )

            async with aclosing(stream) as chunks:
                async for chunk in chunks:
                    yield chunk
        except ProviderError as error:
            raise SpeechSynthesisError(name, error.public_detail) from error

    return SpeechEngine(name=name, format="pcm_s16le", synthesize=synthesize, sample_rate_hz=24000)


def gpt_sovits_engine(
    base_url: str,
    *,
    timeout: float = 45,
    transport: httpx.AsyncBaseTransport | None = None,
    repo_root: Path = APP_ROOT,
) -> SpeechEngine:
    root = validate(base_url, provider="gpt-sovits")
    if not is_local_endpoint(root):
        raise ValueError("GPT-SoVITS must use a local endpoint")

    async def synthesize(text: str, voice: VoiceSpec) -> AsyncIterator[bytes | EngineAudioChunk]:
        options = voice.options
        char_id = options.get("_character_id")
        reference = resolve_studio_voice_reference(
            voice.voice_id,
            character_id=char_id if isinstance(char_id, str) else None,
            options=options,
            allow_plain_match=True,
            repo_root=repo_root,
        )
        explicit_ref_path = options.get("ref_audio_path")
        if isinstance(explicit_ref_path, str) and explicit_ref_path.strip() and reference is None:
            ref_audio_path = explicit_ref_path.strip()
        elif reference is not None:
            ref_audio_path = str(reference.audio_path(repo_root))
        else:
            ref_audio_path = str(explicit_ref_path or voice.voice_id)

        explicit_prompt = options.get("prompt_text")
        prompt_text = (
            explicit_prompt
            if isinstance(explicit_prompt, str) and explicit_prompt.strip()
            else (reference.prompt_text if reference is not None else "")
        )
        explicit_lang = options.get("prompt_lang")
        prompt_lang = (
            explicit_lang
            if isinstance(explicit_lang, str) and explicit_lang.strip()
            else (reference.prompt_lang if reference is not None else "zh")
        )

        payload: dict[str, object] = {
            "text": text,
            "text_lang": options.get("text_lang", "zh"),
            "ref_audio_path": ref_audio_path,
            "prompt_text": prompt_text,
            "prompt_lang": prompt_lang,
            "text_split_method": options.get("text_split_method", "cut5"),
            "batch_size": int(options.get("batch_size", 1)) if isinstance(options.get("batch_size"), int) else 1,
            "speed_factor": voice.rate,
            "media_type": "wav",
            "streaming_mode": True,
        }
        for key in _GPT_SOVITS_EXTRA_KEYS:
            if key in options:
                payload[key] = options[key]

        async with httpx.AsyncClient(
            base_url=f"{root}/", timeout=timeout, transport=transport, follow_redirects=False, trust_env=False,
        ) as client:
            try:
                async with client.stream("POST", "tts", json=payload) as response:
                    if not 200 <= response.status_code < 300:
                        raise SpeechSynthesisError(
                            "gpt_sovits", f"GPT-SoVITS request failed ({response.status_code}).",
                        )
                    content_type = response.headers.get("content-type", "").split(";", 1)[0]
                    if content_type not in {"audio/wav", "audio/x-wav", "application/octet-stream"}:
                        raise SpeechSynthesisError("gpt_sovits", "GPT-SoVITS returned invalid audio.")
                    try:
                        async for chunk in _wav_pcm_stream(response.aiter_bytes(), provider="gpt-sovits"):
                            yield chunk
                    except ProviderProtocolError as error:
                        raise SpeechSynthesisError("gpt_sovits", error.public_detail) from error
            except httpx.TimeoutException as error:
                raise SpeechSynthesisError("gpt_sovits", "GPT-SoVITS timed out.") from error
            except httpx.RequestError as error:
                raise SpeechSynthesisError("gpt_sovits", "GPT-SoVITS is unavailable.") from error

    return SpeechEngine(name="gpt_sovits", format="pcm_s16le", synthesize=synthesize)


async def _wav_pcm_stream(
    chunks: AsyncIterator[bytes],
    *,
    provider: str = "gpt-sovits",
) -> AsyncIterator[EngineAudioChunk]:
    header = bytearray()
    iterator = chunks.__aiter__()
    async for chunk in iterator:
        header.extend(chunk)
        parsed = _parse_wav_header(header, provider=provider)
        if parsed is None:
            continue
        sample_rate, data_offset = parsed
        payload = bytes(header[data_offset:])

        async def pcm_chunks() -> AsyncIterator[bytes]:
            if payload:
                yield payload
            async for remaining in iterator:
                yield remaining

        async for pcm in iter_pcm16_audio_chunks(pcm_chunks(), provider=provider):
            yield EngineAudioChunk(pcm, sample_rate)
        return
    raise ProviderProtocolError(provider=provider, public_detail="Speech engine returned no WAV header.")


def _parse_wav_header(data: bytearray, *, provider: str = "gpt-sovits") -> tuple[int, int] | None:
    if len(data) < 12:
        return None
    if data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise ProviderProtocolError(provider=provider, public_detail="Speech engine returned invalid WAV audio.")
    offset = 12
    audio_format = channels = sample_rate = bits = None
    while len(data) >= offset + 8:
        kind = bytes(data[offset:offset + 4])
        size = int.from_bytes(data[offset + 4:offset + 8], "little")
        payload = offset + 8
        if kind == b"data":
            if (audio_format, channels, bits) != (1, 1, 16) or sample_rate is None:
                raise ProviderProtocolError(
                    provider=provider, public_detail="Speech engine returned unsupported WAV audio.",
                )
            return sample_rate, payload
        end = payload + size
        if len(data) < end:
            return None
        if kind == b"fmt ":
            if size < 16:
                raise ProviderProtocolError(
                    provider=provider, public_detail="Speech engine returned invalid WAV audio.",
                )
            audio_format = int.from_bytes(data[payload:payload + 2], "little")
            channels = int.from_bytes(data[payload + 2:payload + 4], "little")
            sample_rate = int.from_bytes(data[payload + 4:payload + 8], "little")
            bits = int.from_bytes(data[payload + 14:payload + 16], "little")
        offset = end + size % 2
    return None


def _is_gemini_like_connection(conn: dict[str, object], assigned_model: str = "") -> bool:
    provider = str(conn.get("provider") or "")
    if provider == "gemini":
        return True
    if provider != "openai-compatible":
        return False
    haystack = " ".join((
        str(conn.get("label") or ""),
        str(conn.get("base_url") or ""),
        assigned_model,
    )).lower()
    return "gemini" in haystack


def _find_gemini_tts_credentials(
    container: ServiceContainer,
    *,
    explicit_gemini_requested: bool,
) -> tuple[str | None, str | None, str] | None:
    """Locate an active Gemini or GeminiFlow connection (reusing live/analysis if tts role is unset)."""
    connections = {str(c["id"]): c for c in container.providers.list_connections()}
    if not connections:
        return None
    roles = container.providers.get_roles()

    candidates: list[tuple[dict[str, object], str]] = []
    for role_name in ("tts", "live", "analysis", "vision"):
        assignment = roles.get(role_name)  # type: ignore[arg-type]
        if assignment is None:
            continue
        conn = connections.get(assignment.connection_id)
        if conn is None:
            continue
        if _is_gemini_like_connection(conn, assignment.model):
            candidates.append((conn, assignment.model))

    if not candidates:
        for conn in connections.values():
            if _is_gemini_like_connection(conn):
                candidates.append((conn, ""))

    if not candidates and explicit_gemini_requested:
        for role_name in ("tts", "live", "analysis"):
            assignment = roles.get(role_name)  # type: ignore[arg-type]
            if assignment is None:
                continue
            conn = connections.get(assignment.connection_id)
            if conn is not None and conn.get("provider") in {"gemini", "openai-compatible"}:
                candidates.append((conn, assignment.model))

    for conn, assigned_model in candidates:
        conn_id = str(conn["id"])
        base_url = str(conn["base_url"]) if isinstance(conn.get("base_url"), str) else None
        secret = container.vault.get_provider_secret(conn_id)
        if secret or is_local_endpoint(base_url):
            tts_model = _living_speech_model(assigned_model)
            return secret, base_url, tts_model
    return None


def _living_speech_model(model: str) -> str:
    """The saved speech model, or the one to use instead once its maker has switched it off."""
    if "tts" not in model.lower():
        return default_gemini_tts_model()
    ending = announced_end("gemini", GEMINI_DEFAULT_BASE_URL, model.removeprefix("models/"))
    return ending.instead if ending and ending.on <= date.today() else model


def _bind_character_voice_reference(
    voice: VoiceSpec,
    *,
    character_id: str,
    repo_root: Path,
) -> VoiceSpec:
    if voice.engine == "local_sherpa_tts":
        raw_id = voice.voice_id.strip()
        lowered_id = raw_id.lower()
        if lowered_id in {"", "auto", "default", "character"} or is_reference_voice_token(raw_id, voice.options):
            ref = resolve_studio_voice_reference(
                raw_id if is_reference_voice_token(raw_id, voice.options) else character_id,
                character_id=character_id,
                options=voice.options,
                allow_plain_match=True,
                repo_root=repo_root,
            )
            resolved_id = (
                ref.clone_voice_id
                if ref is not None
                else resolve_sherpa_voice_name("auto", character_id=character_id)
            )
        else:
            resolved_id = resolve_sherpa_voice_name(raw_id, character_id=character_id)
        return replace(
            voice,
            voice_id=resolved_id,
            options={"_character_id": character_id, **voice.options},
        )
    if is_gemini_voice_token(voice.voice_id, model=voice.model, options=voice.options) or voice.engine == "gemini_tts":
        resolved_name = resolve_gemini_voice_name(voice.voice_id, character_id=character_id)
        merged_options = {"_character_id": character_id, **voice.options}
        return replace(
            voice,
            engine="gemini_tts",
            voice_id=resolved_name or voice.voice_id,
            model=_living_speech_model(voice.model),
            options=merged_options,
        )
    if voice.engine == "gpt_sovits":
        ref = resolve_studio_voice_reference(
            voice.voice_id,
            character_id=character_id,
            options=voice.options,
            allow_plain_match=True,
            repo_root=repo_root,
        )
        if ref is not None:
            merged_options = {
                "_character_id": character_id,
                "ref_audio_path": str(ref.audio_path(repo_root)),
                "prompt_text": ref.prompt_text,
                "prompt_lang": ref.prompt_lang,
                **voice.options,
            }
            return replace(voice, options=merged_options)
    elif voice.engine == "local_neural":
        raw_id = voice.voice_id.strip()
        lowered_id = raw_id.lower()
        if lowered_id in {"", "auto", "default", "character"} or is_reference_voice_token(raw_id, voice.options):
            ref = resolve_studio_voice_reference(
                raw_id if is_reference_voice_token(raw_id, voice.options) else character_id,
                character_id=character_id,
                options=voice.options,
                allow_plain_match=True,
                repo_root=repo_root,
            )
            resolved_id = (
                ref.clone_voice_id
                if ref is not None
                else _LOCAL_NEURAL_MASCOT_SPEAKERS.get(character_id, "Vivian")
            )
            return replace(
                voice,
                voice_id=resolved_id,
                options={"_character_id": character_id, **voice.options},
            )
    elif voice.engine == "openai_compat" and is_reference_voice_token(voice.voice_id, voice.options):
        ref = resolve_studio_voice_reference(
            voice.voice_id,
            character_id=character_id,
            options=voice.options,
            repo_root=repo_root,
        )
        if ref is not None:
            merged_options = {"_character_id": character_id, **voice.options}
            return replace(voice, voice_id=ref.clone_voice_id, options=merged_options)
    return voice


async def probe_voice_engines(container: ServiceContainer, *, force: bool = False) -> dict[str, object]:
    """Return live readiness status of each voice engine for the settings UI."""
    sherpa_dir = await asyncio.to_thread(resolve_sherpa_tts_dir, container.settings)
    zipvoice_dir = await asyncio.to_thread(resolve_zipvoice_tts_dir, container.settings)
    sherpa_ready = (sherpa_dir is not None or zipvoice_dir is not None) and sherpa_runtime_available()
    sherpa_detail = (
        "zipvoice-clone+kokoro-24k"
        if (zipvoice_dir is not None and sherpa_dir is not None)
        else "zipvoice-clone-24k"
        if zipvoice_dir is not None
        else "kokoro-v1.1-zh-24k"
        if sherpa_dir is not None
        else "model_missing"
    )

    offline = container.settings.offline_mode
    neural_health = await _builtin_neural_health(container, force=force)
    gemini_creds = None if offline else await asyncio.to_thread(
        _find_gemini_tts_credentials, container, explicit_gemini_requested=False,
    )
    gemini_ready = gemini_creds is not None

    roles = await asyncio.to_thread(container.providers.get_roles)
    openai_tts_ready = False
    elevenlabs_ready = False
    if "tts" in roles and not offline:
        try:
            resolved = await asyncio.to_thread(container.providers.resolve_role, "tts")
            mapped = _PROVIDER_ENGINES.get(resolved.connection.provider)
            openai_tts_ready = mapped == "openai_compat"
            elevenlabs_ready = mapped == "elevenlabs"
            if mapped == "local_neural":
                neural_health = await read_local_neural_health(
                    resolved.connection.base_url or container.settings.local_neural_tts_base_url,
                    force=force,
                )
        except ProviderError:
            pass

    local_neural_ready = neural_health.state == "ready"
    service, voice = await resolve_tts(container, None)
    active_engine = _heard_engine(service, voice)
    leaves_this_pc = active_engine == voice.engine and await asyncio.to_thread(_online_service, container, voice) is not None
    probes = [
        {
            "engine": "local_sherpa_tts",
            "ready": sherpa_ready,
            "active_default": active_engine == "local_sherpa_tts",
            "detail": sherpa_detail if sherpa_ready else "model_missing",
        },
        {
            "engine": "local_neural",
            "ready": local_neural_ready,
            "active_default": active_engine == "local_neural",
            "detail": neural_health.state,
            "model": neural_health.source_model or None,
            "device": neural_health.device or None,
        },
        {
            "engine": "edge",
            "ready": True,
            "active_default": active_engine == "edge",
            "detail": "online_neural",
        },
        {
            "engine": "gemini_tts",
            "ready": gemini_ready,
            "active_default": active_engine == "gemini_tts",
            "detail": default_gemini_tts_model() if gemini_ready else "not_connected",
        },
        {
            "engine": "openai_compat",
            "ready": openai_tts_ready,
            "active_default": active_engine == "openai_compat",
            "detail": "configured" if openai_tts_ready else "not_assigned",
        },
        {
            "engine": "elevenlabs",
            "ready": elevenlabs_ready,
            "active_default": active_engine == "elevenlabs",
            "detail": "configured" if elevenlabs_ready else "not_assigned",
        },
        {
            "engine": "gpt_sovits",
            "ready": False,
            "active_default": active_engine == "gpt_sovits",
            "detail": "local_endpoint",
        },
        {
            "engine": "browser",
            "ready": True,
            "active_default": active_engine == "browser",
            "detail": "web_speech_api",
        },
    ]
    if offline:
        probes = [entry for entry in probes if entry["engine"] in {"local_neural", "local_sherpa_tts"}]
    return {
        "mode": "offline" if offline else "online",
        "active_engine": active_engine,
        "leaves_this_pc": leaves_this_pc,
        "engines": probes,
    }


async def resolve_tts(
    container: ServiceContainer, character_id: str | None, *, engine: str | None = None,
) -> tuple[TTSService, VoiceSpec]:
    """Decide who speaks for a tutor.

    An online voice speaks only when the learner chose it: for this tutor, for all tutors, by assigning a speech
    service, or with `engine` for a single request. Whatever stands in for a voice that fails is on this PC.
    """
    repo_root = container.settings.repo_root
    offline = container.settings.offline_mode
    if character_id is None:
        character_id = await asyncio.to_thread(
            get_setting, container.repository, "default_character_id", None,
        )
    if character_id is None:
        catalog = await asyncio.to_thread(container.tutors.list_characters)
        character_id = catalog[0].id if catalog else None
    if character_id is None:
        raise ValueError("No character is available")
    character = await asyncio.to_thread(container.tutors.get_character, character_id)
    if character is None:
        raise ValueError("Character was not found")

    voice_data = character.voice.model_dump()
    chosen, for_this_tutor = (
        (standard_voice(engine), False) if engine
        else await asyncio.to_thread(_chosen_voice, container, character_id)
    )
    if chosen is None or chosen.get("engine") in {ON_THIS_PC, CAPTIONS}:
        voice_data = {"rate": voice_data.get("rate", 1), **standard_voice(str((chosen or {}).get("engine", ON_THIS_PC)))}
    elif for_this_tutor or chosen.get("engine") != voice_data.get("engine") or not voice_data.get("voice_id"):
        # Otherwise the tutor keeps the voice from their own pack.
        voice_data.update(chosen)
    voice = _voice_spec(voice_data)
    if voice is None:
        raise ValueError("Character voice is incomplete")
    voice = _bind_character_voice_reference(voice, character_id=character_id, repo_root=repo_root)

    engines: dict[str, SpeechEngine] = {}
    defaults: dict[str, VoiceSpec] = {}
    if voice.engine == CAPTIONS:
        return TTSService(engines, final_fallback="text"), voice

    def tutor_voice(name: str, voice_id: str, model: str = "") -> VoiceSpec:
        return VoiceSpec(
            engine=name, voice_id=voice_id, model=model, rate=voice.rate, pitch=voice.pitch,
            options={"_character_id": character_id},
        )

    sherpa_dir = await asyncio.to_thread(resolve_sherpa_tts_dir, container.settings)
    zipvoice_dir = await asyncio.to_thread(resolve_zipvoice_tts_dir, container.settings)
    if (sherpa_dir is not None or zipvoice_dir is not None) and sherpa_runtime_available():
        engines["local_sherpa_tts"] = local_sherpa_tts_engine(
            sherpa_dir,
            zipvoice_dir=zipvoice_dir,
            num_threads=container.settings.sherpa_tts_threads,
            repo_root=repo_root,
        )
        studio_ref = (
            resolve_studio_voice_reference(
                character_id,
                character_id=character_id,
                allow_plain_match=True,
                repo_root=repo_root,
            )
            if zipvoice_dir is not None
            else None
        )
        defaults["local_sherpa_tts"] = tutor_voice(
            "local_sherpa_tts",
            studio_ref.clone_voice_id if studio_ref is not None
            else resolve_sherpa_voice_name("auto", character_id=character_id),
        )

    assigned = None
    speech_service = None if offline else await asyncio.to_thread(_assigned_speech_service, container)
    if speech_service is not None:
        name, resolved = speech_service
        if chosen is None:
            assigned = name
        if name in {assigned, voice.engine} or is_local_endpoint(resolved.connection.base_url):
            engines[name] = provider_engine(
                name, resolved.adapter, base_url=resolved.connection.base_url, repo_root=repo_root,
            )
            params = resolved.assignment.params
            defaults[name] = VoiceSpec(
                engine=name,
                voice_id=str(params.get("voice_id", "alloy")),
                model=resolved.assignment.model,
                rate=float(params.get("rate", 1)),
            )

    if (
        "local_neural" not in engines
        and container.settings.builtin_neural_tts_enabled
        and (
            (await _builtin_neural_health(container)).state == "ready" if offline
            else await probe_local_neural_health(container.settings.local_neural_tts_base_url)
        )
    ):
        local_url = container.settings.local_neural_tts_base_url
        engines["local_neural"] = provider_engine(
            "local_neural",
            LocalNeuralTTSProvider(base_url=local_url),
            base_url=local_url,
            repo_root=repo_root,
        )
        studio_ref = resolve_studio_voice_reference(
            character_id,
            character_id=character_id,
            allow_plain_match=True,
            repo_root=repo_root,
        )
        defaults["local_neural"] = tutor_voice(
            "local_neural",
            studio_ref.clone_voice_id if studio_ref is not None
            else _LOCAL_NEURAL_MASCOT_SPEAKERS.get(character_id, "Vivian"),
            LOCAL_NEURAL_TTS_MODEL,
        )

    installed = tuple(name for name in ("local_neural", "local_sherpa_tts") if name in engines)
    if offline and voice.engine not in {"local_neural", "local_sherpa_tts"}:
        voice = defaults[installed[0]] if installed else replace(voice, engine="local_sherpa_tts")
    elif voice.engine == ON_THIS_PC:
        name = assigned or (installed[0] if installed else None)
        voice = defaults[name] if name else replace(voice, engine="browser")

    if voice.engine == "edge":
        engines["edge"] = edge_engine(container.gateway)
    elif voice.engine == "gemini_tts":
        credentials = await asyncio.to_thread(
            _find_gemini_tts_credentials, container, explicit_gemini_requested=True,
        )
        if credentials is not None:
            key, base_url, model = credentials
            override_url = voice.options.get("base_url")
            engines["gemini_tts"] = gemini_tts_engine(
                api_key=key,
                base_url=override_url if isinstance(override_url, str) and override_url.strip() else base_url,
                default_model=model,
            )
            defaults["gemini_tts"] = tutor_voice(
                "gemini_tts", resolve_gemini_voice_name("auto", character_id=character_id) or "Puck", model,
            )
    elif voice.engine == "gpt_sovits":
        base_url = voice.options.get("base_url")
        if isinstance(base_url, str) and base_url:
            engines["gpt_sovits"] = gpt_sovits_engine(base_url, repo_root=repo_root)

    if not voice.model and voice.engine in defaults and defaults[voice.engine].model:
        voice = replace(voice, model=defaults[voice.engine].model)
    return TTSService(
        engines,
        default_engine=voice.engine,
        engine_defaults=defaults,
        fallback_engines=tuple(name for name in installed if name != voice.engine),
        final_fallback="text" if offline else "browser",
    ), voice


def standard_voice(engine: str) -> dict[str, object]:
    """The setting for "speak with this engine", before the learner picks a certain voice of it."""
    voice_id = "" if engine in VOICELESS_ENGINES else DEFAULT_VOICE if engine == "edge" else "auto"
    return {"engine": engine, "voice_id": voice_id}


def _chosen_voice(container: ServiceContainer, character_id: str) -> tuple[dict[str, object] | None, bool]:
    """What the learner saved, and whether it is for this tutor alone. None: nothing has been chosen yet."""
    settings = get_setting(container.repository, container.settings.voice_settings_key, {})
    if not isinstance(settings, dict):
        return None, False
    characters = settings.get("characters")
    own = characters.get(character_id) if isinstance(characters, dict) else None
    if isinstance(own, dict) and own:
        return own, True
    general = settings.get("default")
    return (general if isinstance(general, dict) and general else None), False


def _assigned_speech_service(container: ServiceContainer) -> tuple[str, ResolvedRole] | None:
    try:
        resolved = container.providers.resolve_role("tts")
    except ProviderError:
        return None
    engine = _PROVIDER_ENGINES.get(resolved.connection.provider)
    return (engine, resolved) if engine is not None else None


@dataclass(frozen=True)
class VoiceChoice:
    """Where the tutor's words go. The page asks before the first class that speaks if `ask` is set."""

    ask: bool
    choice: str | None
    engine: str
    service: str | None

    @property
    def leaves_this_pc(self) -> bool:
        return self.service is not None


async def describe_voice_choice(container: ServiceContainer, character_id: str) -> VoiceChoice:
    service, voice = await resolve_tts(container, character_id)
    engine = _heard_engine(service, voice)
    online = await asyncio.to_thread(_online_service, container, voice) if engine == voice.engine else None
    decided = await asyncio.to_thread(_voice_is_decided, container, character_id)
    return VoiceChoice(
        ask=not decided and not container.settings.offline_mode and not await asyncio.to_thread(_model_is_local, container),
        choice=None if not decided else "online" if online else "captions" if engine == CAPTIONS else "this_pc",
        engine=engine,
        service=online,
    )


def _voice_is_decided(container: ServiceContainer, character_id: str) -> bool:
    return (
        _chosen_voice(container, character_id)[0] is not None
        or not container.settings.offline_mode and _assigned_speech_service(container) is not None
    )


def _heard_engine(service: TTSService, voice: VoiceSpec) -> str:
    """The engine that the learner hears when nothing breaks on the way."""
    if voice.engine in service.engines or voice.engine in VOICELESS_ENGINES:
        return voice.engine
    return next(iter(service.fallback_engines), service.final_fallback)


def _online_service(container: ServiceContainer, voice: VoiceSpec) -> str | None:
    """The name of the service on the internet that gets every sentence of the tutor."""
    if voice.engine == "edge":
        return "Microsoft"
    if voice.engine == "gemini_tts":
        credentials = _find_gemini_tts_credentials(container, explicit_gemini_requested=True)
        base_url = voice.options.get("base_url") or (credentials[1] if credentials else None)
        return None if isinstance(base_url, str) and is_local_endpoint(base_url) else "Google Gemini"
    if voice.engine in {"openai_compat", "elevenlabs"}:
        assigned = _assigned_speech_service(container)
        if assigned is None:
            return None
        connection = assigned[1].connection
        return None if is_local_endpoint(connection.base_url) else connection.label
    return None


def _model_is_local(container: ServiceContainer) -> bool:
    from app.providers.factory import provider_runs_locally

    try:
        connection = container.providers.resolve_role("live").connection
    except ProviderError:
        return False
    return provider_runs_locally(connection.provider, connection.base_url)


def _voice_spec(data: dict[str, object]) -> VoiceSpec | None:
    engine = data.get("engine")
    voice_id = data.get("voice_id")
    valid_voice = isinstance(voice_id, str) and bool(voice_id)
    if not isinstance(engine, str) or not engine or not (valid_voice or engine in VOICELESS_ENGINES):
        return None
    options = data.get("options", {})
    return VoiceSpec(
        engine=engine,
        voice_id=voice_id if isinstance(voice_id, str) else "",
        model=str(data.get("model", "")).strip(),
        rate=float(data.get("rate", 1)),
        pitch=int(data.get("pitch", 0)),
        options=options if isinstance(options, dict) else {},
    )
