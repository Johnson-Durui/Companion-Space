from __future__ import annotations

import base64
import binascii
import json
import re
from collections.abc import AsyncIterator, Mapping
from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx

from app.providers.base import iter_pcm16_audio_chunks
from app.providers.url_policy import is_local_endpoint, may_use_proxy, validate
from app.voice.tts.pipeline import EngineAudioChunk, SpeechEngine, SpeechSynthesisError, VoiceSpec

_RATE_PARAM = re.compile(r"rate\s*=\s*(\d+)", re.IGNORECASE)
_GEMINI_PREFIXES = ("gemini:", "gemini_")
_AUTO_GEMINI_TOKENS = frozenset({"auto", "default", "character", "gemini_auto", "gemini:auto"})
_EMOTION_DIRECTION: dict[str, str] = {
    "neutral": "natural, conversational, engaging",
    "warm": "warm, friendly, gently smiling",
    "cheerful": "cheerful, bright, spirited, delighted",
    "curious": "curious, lively, inquisitive",
    "focused": "clear, poised, attentive",
    "playful": "playful, animated, youthful",
    "concerned": "gentle, patient, soft, reassuring",
}
_PCM_SLICE_BYTES = 8192


@lru_cache(maxsize=1)
def _gemini_config() -> dict[str, Any]:
    path = Path(__file__).with_name("presets.json")
    raw = json.loads(path.read_text(encoding="utf-8"))
    cfg = raw.get("gemini_tts", {}) if isinstance(raw, dict) else {}
    return cfg if isinstance(cfg, dict) else {}


def default_gemini_tts_model() -> str:
    return str(_gemini_config().get("default_model") or "")


def gemini_voice_catalog() -> dict[str, dict[str, str]]:
    voices = _gemini_config().get("voices", {})
    return voices if isinstance(voices, dict) else {}


def resolve_gemini_voice_name(
    voice_id: str,
    *,
    character_id: str | None = None,
) -> str | None:
    voices = gemini_voice_catalog()
    by_lower = {name.lower(): name for name in voices}
    token = voice_id.strip()
    lowered = token.lower()

    if lowered in _AUTO_GEMINI_TOKENS:
        char_defaults = _gemini_config().get("character_defaults", {})
        if isinstance(char_defaults, dict) and character_id:
            mapped = char_defaults.get(character_id.strip())
            if isinstance(mapped, str) and mapped in voices:
                return mapped
        return next(iter(voices), None)

    for prefix in _GEMINI_PREFIXES:
        if lowered.startswith(prefix):
            stripped = lowered[len(prefix):]
            if stripped in by_lower:
                return by_lower[stripped]
            if stripped in {"auto", "default", "character"}:
                return resolve_gemini_voice_name("auto", character_id=character_id)
            return None

    return by_lower.get(lowered)


def is_gemini_voice_token(
    voice_id: str,
    *,
    model: str = "",
    options: Mapping[str, object] | None = None,
) -> bool:
    opts = options or {}
    if opts.get("gemini_tts") is True or opts.get("protocol") == "gemini_tts":
        return True
    lowered = voice_id.strip().lower()
    if lowered.startswith(_GEMINI_PREFIXES):
        return True
    clean_model = model.strip().lower()
    if "gemini" in clean_model and "tts" in clean_model:
        return True
    return resolve_gemini_voice_name(voice_id) is not None and bool(clean_model and "gemini" in clean_model)


def gemini_edge_fallback_alias(voice_id: str, *, character_id: str | None = None) -> str | None:
    resolved = resolve_gemini_voice_name(voice_id, character_id=character_id)
    if resolved is None:
        return None
    meta = gemini_voice_catalog().get(resolved, {})
    fallback = meta.get("edge_fallback")
    return str(fallback) if isinstance(fallback, str) and fallback else None


def normalize_gemini_api_root(base_url: str | None) -> str:
    default_root = str(_gemini_config().get("default_base_url") or "https://generativelanguage.googleapis.com")
    raw = (base_url or "").strip()
    validated = validate(raw or default_root, provider="gemini_tts")
    for suffix in ("/v1beta/openai", "/openai/v1", "/v1beta", "/v1"):
        if validated.lower().endswith(suffix):
            validated = validated[: -len(suffix)].rstrip("/")
            break
    return validated


def gemini_speech_part(text: str, style: str, *, model: str) -> dict[str, Any]:
    """The text to speak with the direction for the voice.

    The older preview models take the direction in front of the text. The present ones read the whole text aloud
    and take the direction in a field of its own.
    """
    if not style:
        return {"text": text}
    if "preview" in model:
        return {"text": f"{style}: {text}"}
    return {"text": text, "speech_metadata": {"style": style}}


def gemini_style(
    *,
    voice_name: str,
    rate: float = 1.0,
    options: Mapping[str, object] | None = None,
) -> str:
    opts = options or {}
    if opts.get("expressive_prosody") is False or opts.get("director_prompt") == "":
        return ""

    custom_style = opts.get("style_prompt") or opts.get("director_prompt")
    if isinstance(custom_style, str) and custom_style.strip():
        return f"Say in a {custom_style.strip()} tone"

    meta = gemini_voice_catalog().get(voice_name, {})
    persona = str(meta.get("director_persona") or "youthful anime tutor").strip()
    raw_emotion = opts.get("emotion") or opts.get("_prosody_emotion") or "warm"
    emotion_desc = _EMOTION_DIRECTION.get(str(raw_emotion).strip().lower(), _EMOTION_DIRECTION["warm"])

    if rate <= 0.94:
        pace_desc = "at a gentle, unhurried pace with soft natural breath pauses"
    elif rate >= 1.05:
        pace_desc = "at a lively, brisk conversational pace"
    else:
        pace_desc = "with natural short-drama conversational rhythm and subtle breath phrasing"

    return f"Speak as a {persona}, {emotion_desc}, {pace_desc}"


def _extract_audio_parts(payload: Any) -> list[tuple[bytes, int]]:
    if not isinstance(payload, dict):
        return []
    candidates = payload.get("candidates")
    if not isinstance(candidates, list):
        return []
    extracted: list[tuple[bytes, int]] = []
    default_sr = int(_gemini_config().get("sample_rate_hz", 24000))
    for candidate in candidates:
        if not isinstance(candidate, dict):
            continue
        content = candidate.get("content")
        parts = content.get("parts") if isinstance(content, dict) else None
        if not isinstance(parts, list):
            continue
        for part in parts:
            if not isinstance(part, dict):
                continue
            inline = part.get("inlineData") or part.get("inline_data")
            if not isinstance(inline, dict):
                continue
            b64_data = inline.get("data")
            if not isinstance(b64_data, str) or not b64_data.strip():
                continue
            mime = str(inline.get("mimeType") or inline.get("mime_type") or "")
            rate_match = _RATE_PARAM.search(mime)
            sample_rate = int(rate_match.group(1)) if rate_match else default_sr
            try:
                raw_bytes = base64.b64decode(b64_data, validate=False)
            except (ValueError, binascii.Error) as exc:
                raise SpeechSynthesisError("gemini_tts", "Gemini TTS returned invalid base64 audio.") from exc
            if raw_bytes:
                extracted.append((raw_bytes, sample_rate))
    return extracted


def _unwrap_wav_if_needed(audio_bytes: bytes, fallback_rate: int) -> tuple[bytes, int]:
    if len(audio_bytes) >= 44 and audio_bytes[:4] == b"RIFF" and audio_bytes[8:12] == b"WAVE":
        offset = 12
        sample_rate = fallback_rate
        while len(audio_bytes) >= offset + 8:
            kind = audio_bytes[offset:offset + 4]
            size = int.from_bytes(audio_bytes[offset + 4:offset + 8], "little")
            payload = offset + 8
            if kind == b"fmt " and size >= 16 and len(audio_bytes) >= payload + 16:
                sample_rate = int.from_bytes(audio_bytes[payload + 4:payload + 8], "little")
            elif kind == b"data":
                end = min(len(audio_bytes), payload + size) if size != 0xFFFFFFFF else len(audio_bytes)
                return audio_bytes[payload:end], sample_rate
            offset = payload + size + (size % 2)
    return audio_bytes, fallback_rate


def gemini_tts_engine(
    *,
    api_key: str | None,
    base_url: str | None = None,
    default_model: str | None = None,
    timeout: float = 35.0,
    transport: httpx.AsyncBaseTransport | None = None,
) -> SpeechEngine:
    api_root = normalize_gemini_api_root(base_url)
    clean_key = api_key.strip() if isinstance(api_key, str) else ""
    if not clean_key and not is_local_endpoint(api_root):
        raise ValueError("Gemini TTS requires an API key for non-local endpoints.")

    hostname = (urlsplit(api_root).hostname or "").lower()
    is_official_google = hostname == "generativelanguage.googleapis.com"
    headers: dict[str, str] = {}
    if clean_key:
        headers["x-goog-api-key"] = clean_key
        if not is_official_google:
            headers["authorization"] = f"Bearer {clean_key}"

    fallback_model = (default_model or "").strip() or default_gemini_tts_model()

    async def synthesize(text: str, voice: VoiceSpec) -> AsyncIterator[bytes | EngineAudioChunk]:
        if not text.strip():
            raise SpeechSynthesisError("gemini_tts", "Text is required for speech synthesis.")

        char_id = voice.options.get("_character_id")
        voice_name = resolve_gemini_voice_name(
            voice.voice_id,
            character_id=char_id if isinstance(char_id, str) else None,
        )
        if voice_name is None:
            fallback_voices = gemini_voice_catalog()
            voice_name = voice.voice_id.strip() or next(iter(fallback_voices), "Puck")

        raw_model = voice.model.strip()
        model_name = raw_model if ("tts" in raw_model.lower()) else fallback_model
        if model_name.startswith("models/"):
            model_name = model_name.split("/", 1)[1]

        style = gemini_style(voice_name=voice_name, rate=voice.rate, options=voice.options)
        payload: dict[str, Any] = {
            "contents": [
                {
                    "role": "user",
                    "parts": [gemini_speech_part(text, style, model=model_name)],
                }
            ],
            "generationConfig": {
                "responseModalities": ["AUDIO"],
                "speechConfig": {
                    "voiceConfig": {
                        "prebuiltVoiceConfig": {
                            "voiceName": voice_name,
                        }
                    }
                },
            },
        }

        endpoint = f"v1beta/models/{model_name}:generateContent"
        async with httpx.AsyncClient(
            base_url=f"{api_root}/",
            headers=headers,
            timeout=timeout,
            transport=transport,
            follow_redirects=False,
            trust_env=may_use_proxy(api_root),
        ) as client:
            try:
                response = await client.post(endpoint, json=payload)
            except httpx.TimeoutException as exc:
                raise SpeechSynthesisError("gemini_tts", "GeminiFlow TTS timed out.") from exc
            except httpx.RequestError as exc:
                raise SpeechSynthesisError("gemini_tts", "GeminiFlow TTS is unreachable.") from exc

        if response.status_code in {401, 403}:
            raise SpeechSynthesisError("gemini_tts", "GeminiFlow rejected the API key.")
        if response.status_code == 429:
            raise SpeechSynthesisError("gemini_tts", "GeminiFlow rate limit reached.")
        if not 200 <= response.status_code < 300:
            raise SpeechSynthesisError(
                "gemini_tts", f"GeminiFlow TTS failed ({response.status_code}).",
            )

        content_type = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
        audio_segments: list[tuple[bytes, int]] = []
        if content_type == "text/event-stream":
            for line in response.text.splitlines():
                stripped = line.strip()
                if not stripped.startswith("data:"):
                    continue
                data_str = stripped[5:].strip()
                if not data_str or data_str == "[DONE]":
                    continue
                try:
                    event_json = json.loads(data_str)
                except ValueError:
                    continue
                audio_segments.extend(_extract_audio_parts(event_json))
        else:
            try:
                body = response.json()
            except ValueError as exc:
                raise SpeechSynthesisError("gemini_tts", "GeminiFlow TTS returned invalid JSON.") from exc
            audio_segments.extend(_extract_audio_parts(body))

        if not audio_segments:
            raise SpeechSynthesisError("gemini_tts", "GeminiFlow TTS returned no audio data.")

        for raw_audio, detected_rate in audio_segments:
            pcm_bytes, sample_rate = _unwrap_wav_if_needed(raw_audio, detected_rate)

            async def _slice_stream(buf: bytes = pcm_bytes) -> AsyncIterator[bytes]:
                for offset in range(0, len(buf), _PCM_SLICE_BYTES):
                    yield buf[offset:offset + _PCM_SLICE_BYTES]

            try:
                async for aligned in iter_pcm16_audio_chunks(_slice_stream(), provider="gemini_tts"):
                    yield EngineAudioChunk(aligned, sample_rate)
            except Exception as exc:
                raise SpeechSynthesisError("gemini_tts", "GeminiFlow TTS returned unaligned PCM audio.") from exc

    return SpeechEngine(
        name="gemini_tts",
        format="pcm_s16le",
        synthesize=synthesize,
        sample_rate_hz=int(_gemini_config().get("sample_rate_hz", 24000)),
    )
