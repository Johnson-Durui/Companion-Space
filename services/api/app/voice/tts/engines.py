from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import aclosing
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING

import httpx

from app.core.config import APP_ROOT
from app.providers.base import ProviderAdapter, iter_pcm16_audio_chunks
from app.providers.errors import (
    ProviderError,
    ProviderProtocolError,
    ProviderTimeoutError,
    ProviderUnavailableError,
)
from app.providers.openai_compatible import OpenAICompatibleProvider
from app.providers.url_policy import is_local_endpoint, validate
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
from app.voice.tts.edge import DEFAULT_VOICE, EdgeUnavailableError, synthesize as edge_synthesize
from app.voice.tts.gemini_tts import (
    default_gemini_tts_model,
    gemini_edge_fallback_alias,
    gemini_tts_engine,
    is_gemini_voice_token,
    resolve_gemini_voice_name,
)
from app.voice.tts.pipeline import EngineAudioChunk, SpeechEngine, SpeechSynthesisError, TTSService, VoiceSpec
from app.voice.tts.prosody import resolve_edge_anime_alias

if TYPE_CHECKING:
    from app.api.deps import ServiceContainer

__all__ = [
    "ShortDramaTtsPreset",
    "StudioVoiceReference",
    "edge_engine",
    "format_openai_compat_voice",
    "gemini_tts_engine",
    "get_short_drama_tts_preset",
    "gpt_sovits_engine",
    "list_short_drama_tts_presets",
    "list_studio_voice_references",
    "provider_engine",
    "resolve_studio_voice_reference",
    "resolve_tts",
]

_PROVIDER_ENGINES = {
    "openai-compatible": "openai_compat",
    "elevenlabs": "elevenlabs",
    "local-neural": "local_neural",
}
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

    async def synthesize(text: str, voice: VoiceSpec) -> AsyncIterator[bytes]:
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
            async with aclosing(edge_synthesize(text, resolved_edge_voice, voice.rate, voice.pitch, volume)) as chunks:
                async for chunk in chunks:
                    yield chunk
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
            base_url=f"{root}/", timeout=timeout, transport=transport, follow_redirects=False,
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
            tts_model = assigned_model if "tts" in assigned_model.lower() else default_gemini_tts_model()
            return secret, base_url, tts_model
    return None


def _bind_character_voice_reference(
    voice: VoiceSpec,
    *,
    character_id: str,
    repo_root: Path,
) -> VoiceSpec:
    if is_gemini_voice_token(voice.voice_id, model=voice.model, options=voice.options) or voice.engine == "gemini_tts":
        resolved_name = resolve_gemini_voice_name(voice.voice_id, character_id=character_id)
        merged_options = {"_character_id": character_id, **voice.options}
        return replace(
            voice,
            engine="gemini_tts",
            voice_id=resolved_name or voice.voice_id,
            model=voice.model if "tts" in voice.model.lower() else default_gemini_tts_model(),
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


async def resolve_tts(container: ServiceContainer, character_id: str | None) -> tuple[TTSService, VoiceSpec]:
    repo_root = container.settings.repo_root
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
    settings = await asyncio.to_thread(get_setting, container.repository, "voice_settings", {})
    configured_default = settings.get("default", {}) if isinstance(settings, dict) else {}
    character_settings = settings.get("characters", {}) if isinstance(settings, dict) else {}
    override = character_settings.get(character_id, {}) if isinstance(character_settings, dict) else {}

    voice_data = character.voice.model_dump()
    if isinstance(override, dict) and override:
        voice_data.update(override)
    elif isinstance(configured_default, dict) and configured_default:
        if not voice_data.get("voice_id") or configured_default.get("engine") != voice_data.get("engine"):
            voice_data.update(configured_default)
    voice = _voice_spec(voice_data)
    if voice is None:
        raise ValueError("Character voice is incomplete")
    voice = _bind_character_voice_reference(voice, character_id=character_id, repo_root=repo_root)

    edge_fallback_id = gemini_edge_fallback_alias(voice.voice_id, character_id=character_id) or DEFAULT_VOICE
    engines: dict[str, SpeechEngine] = {"edge": edge_engine(container.gateway)}
    defaults: dict[str, VoiceSpec] = {
        "edge": VoiceSpec(
            engine="edge",
            voice_id=edge_fallback_id,
            rate=voice.rate,
            pitch=voice.pitch,
            options={"_character_id": character_id},
        ),
    }

    provider_default = None
    try:
        resolved = await asyncio.to_thread(container.providers.resolve_role, "tts")
    except ProviderError:
        resolved = None
    if resolved is not None:
        provider_default = _PROVIDER_ENGINES.get(resolved.connection.provider)
        if provider_default is not None:
            engines[provider_default] = provider_engine(
                provider_default,
                resolved.adapter,
                base_url=resolved.connection.base_url,
                repo_root=repo_root,
            )
            params = resolved.assignment.params
            defaults[provider_default] = VoiceSpec(
                engine=provider_default,
                voice_id=str(params.get("voice_id", "alloy")),
                model=resolved.assignment.model,
                rate=float(params.get("rate", 1)),
            )

    default_voice = _voice_spec(configured_default) if isinstance(configured_default, dict) else None
    if default_voice is not None:
        default_voice = _bind_character_voice_reference(
            default_voice, character_id=character_id, repo_root=repo_root,
        )

    explicit_gemini = voice.engine == "gemini_tts" or (
        default_voice is not None and default_voice.engine == "gemini_tts"
    )
    gemini_creds = await asyncio.to_thread(
        _find_gemini_tts_credentials,
        container,
        explicit_gemini_requested=explicit_gemini,
    )
    if gemini_creds is not None:
        g_key, g_base_url, g_model = gemini_creds
        override_url = voice.options.get("base_url") or (default_voice.options.get("base_url") if default_voice else None)
        effective_g_url = str(override_url) if isinstance(override_url, str) and override_url.strip() else g_base_url
        engines["gemini_tts"] = gemini_tts_engine(
            api_key=g_key,
            base_url=effective_g_url,
            default_model=g_model,
        )
        defaults["gemini_tts"] = VoiceSpec(
            engine="gemini_tts",
            voice_id=resolve_gemini_voice_name("auto", character_id=character_id) or "Puck",
            model=g_model,
            rate=voice.rate,
            pitch=voice.pitch,
            options={"_character_id": character_id},
        )

    if default_voice is not None:
        default_engine = default_voice.engine
        existing_default = defaults.get(default_engine)
        if not default_voice.model and existing_default is not None and existing_default.model:
            default_voice = replace(default_voice, model=existing_default.model)
        defaults[default_engine] = default_voice
    else:
        default_engine = provider_default or "edge"

    if not voice.model and voice.engine in defaults and defaults[voice.engine].model:
        voice = replace(voice, model=defaults[voice.engine].model)

    for candidate in (voice, default_voice):
        if candidate is not None and candidate.engine == "gpt_sovits":
            base_url = candidate.options.get("base_url")
            if isinstance(base_url, str) and base_url:
                engines["gpt_sovits"] = gpt_sovits_engine(base_url, repo_root=repo_root)
    return TTSService(
        engines, default_engine=default_engine, engine_defaults=defaults,
    ), voice


def _voice_spec(data: dict[str, object]) -> VoiceSpec | None:
    engine = data.get("engine")
    voice_id = data.get("voice_id")
    valid_voice = isinstance(voice_id, str) and bool(voice_id)
    if not isinstance(engine, str) or not engine or not (valid_voice or engine == "browser"):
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
