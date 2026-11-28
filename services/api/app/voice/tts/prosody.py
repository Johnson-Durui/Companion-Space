from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from app.teaching.speech_text import speech_terms

ProsodyMood = Literal["neutral", "warm", "cheerful", "gentle", "patient", "curious", "focused"]
CompanionEmotionTag = Literal["neutral", "warm", "cheerful", "curious", "focused", "playful", "concerned"]

_HAN_CHAR = re.compile(r"[\u3400-\u9fff]")
_EXPLICIT_MOOD_MAP: dict[str, ProsodyMood] = {
    "neutral": "neutral",
    "warm": "warm",
    "greeting": "warm",
    "cheerful": "cheerful",
    "playful": "cheerful",
    "praise": "cheerful",
    "concerned": "gentle",
    "gentle": "gentle",
    "comfort": "gentle",
    "patient": "patient",
    "hint": "patient",
    "curious": "curious",
    "focused": "focused",
}
_COMPANION_EMOTION_MAP: dict[ProsodyMood, CompanionEmotionTag] = {
    "neutral": "neutral",
    "warm": "warm",
    "cheerful": "cheerful",
    "gentle": "concerned",
    "patient": "warm",
    "curious": "curious",
    "focused": "focused",
}
_MOOD_MODULATION: dict[ProsodyMood, tuple[float, int, int]] = {
    "neutral": (1.0, 0, 0),
    "warm": (1.02, 1, 1),
    "cheerful": (1.04, 2, 2),
    "gentle": (0.94, -1, -1),
    "patient": (0.96, 0, 0),
    "curious": (0.99, 1, 0),
    "focused": (0.98, 0, 0),
}
_ARCHETYPE_TUNING: dict[str, tuple[float, int, int]] = {
    "anime_girl": (1.03, 2, 1),
    "anime_boy": (1.03, 2, 1),
    "anime_youth": (1.03, 2, 1),
}
_CADENCE_PITCH_WAVE = (1, 0, -1, 1)
_MAX_PROSODY_PITCH_SHIFT_HZ = 2


@dataclass(frozen=True)
class EdgeAnimeAlias:
    alias_id: str
    edge_voice: str
    archetype: str
    rate_mult: float
    pitch_hz: int
    volume_pct: int


@dataclass(frozen=True)
class ProsodyProfile:
    mood: ProsodyMood
    rate: float
    pitch: int
    volume: int = 0
    companion_emotion: CompanionEmotionTag = "warm"

    @property
    def is_modulated(self) -> bool:
        return self.mood != "neutral" or self.volume != 0


@lru_cache(maxsize=1)
def _edge_anime_aliases() -> dict[str, EdgeAnimeAlias]:
    path = Path(__file__).with_name("presets.json")
    raw: Any = json.loads(path.read_text(encoding="utf-8"))
    entries = raw.get("edge_anime_aliases", {}) if isinstance(raw, dict) else {}
    if not isinstance(entries, dict):
        return {}
    result: dict[str, EdgeAnimeAlias] = {}
    for key, val in entries.items():
        if not isinstance(val, dict):
            continue
        result[key.lower()] = EdgeAnimeAlias(
            alias_id=key,
            edge_voice=str(val["edge_voice"]),
            archetype=str(val.get("archetype", "anime_youth")),
            rate_mult=float(val.get("rate_mult", 1.0)),
            pitch_hz=int(val.get("pitch_hz", 0)),
            volume_pct=int(val.get("volume_pct", 0)),
        )
    return result


def resolve_edge_anime_alias(voice_id: str) -> EdgeAnimeAlias | None:
    return _edge_anime_aliases().get(voice_id.strip().lower())


def _clamp_rate(value: float) -> float:
    return round(max(0.5, min(2.0, value)), 3)


def _clamp_pitch(value: int) -> int:
    return max(-50, min(50, int(value)))


def _clamp_volume(value: int) -> int:
    return max(-20, min(20, int(value)))


def _match_cue_group(text: str, group: str) -> bool:
    cues_map = speech_terms().get("prosody_cues", {})
    if not isinstance(cues_map, dict):
        return False
    cues = cues_map.get(group, [])
    if not isinstance(cues, list):
        return False
    return any(isinstance(cue, str) and cue and cue in text for cue in cues)


def detect_prosody_mood(text: str, *, explicit_mood: str | None = None) -> ProsodyMood:
    if explicit_mood:
        mapped = _EXPLICIT_MOOD_MAP.get(explicit_mood.strip().lower())
        if mapped is not None:
            return mapped

    stripped = text.strip()
    if not stripped:
        return "neutral"

    if _match_cue_group(stripped, "comfort"):
        return "gentle"
    if _match_cue_group(stripped, "praise"):
        return "cheerful"
    if _match_cue_group(stripped, "hint"):
        return "patient"
    if _match_cue_group(stripped, "greeting"):
        return "warm"
    if _match_cue_group(stripped, "curious") or stripped.endswith(("？", "?")):
        return "curious"
    return "neutral"


def derive_prosody(
    text: str,
    *,
    base_rate: float = 1.0,
    base_pitch: int = 0,
    voice_id: str = "",
    options: dict[str, object] | None = None,
    segment_index: int = 0,
) -> ProsodyProfile:
    opts = options or {}
    if opts.get("expressive_prosody") is False or opts.get("prosody") == "flat":
        return ProsodyProfile(
            mood="neutral",
            rate=_clamp_rate(base_rate),
            pitch=_clamp_pitch(base_pitch),
            volume=0,
            companion_emotion="warm",
        )

    raw_explicit = opts.get("emotion") or opts.get("mood")
    explicit = raw_explicit if isinstance(raw_explicit, str) else None
    mood = detect_prosody_mood(text, explicit_mood=explicit)
    rate_mult, pitch_delta, volume_delta = _MOOD_MODULATION[mood]

    alias = resolve_edge_anime_alias(voice_id)
    if alias is not None:
        if abs(base_rate - 1.0) < 1e-6 and base_pitch == 0:
            rate_mult *= alias.rate_mult
            pitch_delta += alias.pitch_hz
        volume_delta += alias.volume_pct
    else:
        raw_style = opts.get("voice_style") or opts.get("archetype")
        if isinstance(raw_style, str):
            style_tuning = _ARCHETYPE_TUNING.get(raw_style.strip().lower())
            if style_tuning is not None:
                rate_mult *= style_tuning[0]
                pitch_delta += style_tuning[1]
                volume_delta += style_tuning[2]

    stripped = text.strip()
    han_count = len(_HAN_CHAR.findall(stripped))

    if mood == "neutral":
        if stripped.endswith(("！", "!")) and han_count >= 2:
            rate_mult *= 1.02
            pitch_delta += 2
            volume_delta += 1
        elif segment_index > 0 or (han_count >= 6 and stripped.endswith(("，", "、"))):
            if segment_index == 0 and stripped.endswith(("，", "、")):
                rate_mult *= 1.02
                pitch_delta += 1
            elif segment_index > 0:
                if han_count >= 22:
                    rate_mult *= 0.97
                elif 0 < han_count <= 10 and stripped.endswith(("，", "、")):
                    rate_mult *= 1.02
                elif stripped.endswith(("。", ".")):
                    rate_mult *= 0.98
                pitch_delta += _CADENCE_PITCH_WAVE[segment_index % len(_CADENCE_PITCH_WAVE)]
    elif segment_index > 0 and han_count >= 20:
        rate_mult *= 0.98

    clamped_pitch_delta = max(-_MAX_PROSODY_PITCH_SHIFT_HZ, min(_MAX_PROSODY_PITCH_SHIFT_HZ, int(pitch_delta)))
    final_rate = _clamp_rate(base_rate * rate_mult)
    final_pitch = _clamp_pitch(base_pitch + clamped_pitch_delta)
    final_volume = _clamp_volume(volume_delta)
    return ProsodyProfile(
        mood=mood,
        rate=final_rate,
        pitch=final_pitch,
        volume=final_volume,
        companion_emotion=_COMPANION_EMOTION_MAP[mood],
    )
