"""Small adapter for the default online voice, using ephemeral MP3 audio."""

from __future__ import annotations

import asyncio
import re
from collections.abc import AsyncIterator
from contextlib import aclosing

import aiohttp
import edge_tts
from edge_tts import exceptions

DEFAULT_VOICE = "zh-CN-XiaoxiaoNeural"
_TICKS_PER_MS = 10_000.0
_EDGE_FUNC_CALL_RE = re.compile(r"\b([A-Za-z])\s*\(\s*([A-Za-z0-9,\s]+?)\s*\)")
_EDGE_PAREN_VAR_RE = re.compile(r"\(\s*([A-Za-z])\s*\)")


def prepare_edge_text(text: str) -> str:
    """Expand function notation like f(x) -> f x so Edge TTS never reads literal bracket names."""
    out = _EDGE_FUNC_CALL_RE.sub(lambda m: f"{m.group(1)} {m.group(2).replace(',', ' ')}", text)
    out = _EDGE_PAREN_VAR_RE.sub(r" \1 ", out)
    return " ".join(out.split()) if out != text else text


class EdgeUnavailableError(RuntimeError):
    pass


class EdgeVoiceUnavailableError(EdgeUnavailableError):
    pass


async def _stream_once(
    text: str,
    voice: str,
    rate: float,
    pitch: int,
    volume: int,
) -> AsyncIterator[tuple[bytes | None, dict[str, object] | None]]:
    communication = edge_tts.Communicate(
        prepare_edge_text(text),
        voice,
        rate=f"{round((rate - 1) * 100):+d}%",
        pitch=f"{pitch:+d}Hz",
        volume=f"{round(volume):+d}%",
        boundary="WordBoundary",
        connect_timeout=5,
        receive_timeout=6,
    )
    async with asyncio.timeout(10), aclosing(communication.stream()) as stream:
        async for event in stream:
            kind = event.get("type")
            if kind == "audio":
                data = event.get("data")
                if isinstance(data, (bytes, bytearray)) and data:
                    yield bytes(data), None
            elif kind == "WordBoundary":
                word = str(event.get("text") or "").strip()
                if word:
                    offset_ms = max(0, int(round(float(event.get("offset", 0)) / _TICKS_PER_MS)))
                    duration_ms = max(0, int(round(float(event.get("duration", 0)) / _TICKS_PER_MS)))
                    yield None, {"offsetMs": offset_ms, "durationMs": duration_ms, "text": word}


async def synthesize_with_timings(
    text: str, voice: str, rate: float = 1, pitch: int = 0, volume: int = 0,
) -> AsyncIterator[tuple[bytes | None, dict[str, object] | None]]:
    """Stream MP3 audio bytes and WordBoundary timings, retrying once at neutral pitch on NoAudioReceived."""
    attempts = ((rate, pitch, volume), (rate, 0, 0)) if (pitch != 0 or volume != 0) else ((rate, pitch, volume), (1.0, 0, 0))
    last_exc: Exception | None = None
    for idx, (att_rate, att_pitch, att_volume) in enumerate(attempts):
        yielded_audio = False
        try:
            async with aclosing(_stream_once(text, voice, att_rate, att_pitch, att_volume)) as events:
                async for audio_chunk, timing in events:
                    if audio_chunk:
                        yielded_audio = True
                    yield audio_chunk, timing
            if yielded_audio:
                return
            last_exc = exceptions.NoAudioReceived("Empty audio stream")
            if idx == len(attempts) - 1:
                raise EdgeVoiceUnavailableError("No speech audio returned")
        except exceptions.NoAudioReceived as exc:
            last_exc = exc
            if yielded_audio or idx == len(attempts) - 1:
                raise EdgeVoiceUnavailableError("No speech audio returned") from exc
        except (aiohttp.ClientError, exceptions.EdgeTTSException, TimeoutError, ValueError) as exc:
            raise EdgeUnavailableError("Online speech audio unavailable") from exc
    if last_exc is not None:
        raise EdgeVoiceUnavailableError("No speech audio returned") from last_exc


async def synthesize(
    text: str, voice: str, rate: float = 1, pitch: int = 0, volume: int = 0,
) -> AsyncIterator[bytes]:
    async with aclosing(synthesize_with_timings(text, voice, rate, pitch, volume)) as events:
        async for audio_chunk, _ in events:
            if audio_chunk:
                yield audio_chunk


async def preview_audio(
    text: str, voice: str, rate: float = 1, pitch: int = 0, volume: int = 0,
) -> bytes:
    data = bytearray()
    async with aclosing(synthesize(text, voice, rate, pitch, volume)) as chunks:
        async for chunk in chunks:
            if len(data) + len(chunk) > 1024 * 1024:
                raise EdgeUnavailableError("Speech preview is too large")
            data.extend(chunk)
    if not data:
        raise EdgeVoiceUnavailableError("No speech audio returned")
    return bytes(data)
