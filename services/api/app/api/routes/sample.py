from __future__ import annotations

import base64
import hashlib
import json
import wave
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse

from app.core.config import Settings, get_settings
from app.core.errors import ResourceNotFoundError

router = APIRouter()
AppSettings = Annotated[Settings, Depends(get_settings)]


def _narration(directory: Path, lines: dict[int, str]) -> dict:
    try:
        manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
        if not isinstance(manifest.get("character_id"), str) or manifest["sample_rate_hz"] != 24000:
            return {}
        for seq, text in lines.items():
            entry = manifest["lines"][str(seq)]
            if (entry["text_sha256"] != hashlib.sha256(text.encode()).hexdigest()
                    or not (directory / f"{seq}.wav").is_file()):
                return {}
        return manifest
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return {}


@router.get("/sample-lesson", include_in_schema=False)
def sample_lesson(settings: AppSettings, audio: Annotated[int | None, Query(ge=1)] = None) -> JSONResponse:
    directory = settings.repo_root / "content/sample-course/probability-basics"
    replay = directory / "replay.json"
    if not replay.is_file():
        raise ResourceNotFoundError("The sample recording is not included in this build.")
    payload = json.loads(replay.read_text(encoding="utf-8"))
    lines = {e["seq"]: e["data"]["text"].strip()[:240] for e in payload["events"] if e["type"] == "say"}
    narration_dir = directory / "narration"
    narration = _narration(narration_dir, lines)
    if audio is None:
        if narration:
            payload["narration"] = {"character_id": narration["character_id"]}
        return JSONResponse(payload, headers={"Cache-Control": "no-cache"})
    if not narration or audio not in lines:
        raise ResourceNotFoundError("This recorded utterance is unavailable.")
    try:
        with wave.open(str(narration_dir / f"{audio}.wav"), "rb") as clip:
            frames = clip.getnframes()
            if (clip.getframerate() != 24000 or clip.getnchannels() != 1 or clip.getsampwidth() != 2
                    or frames != narration["lines"][str(audio)]["frames"] or not 0 < frames <= 24000 * 120):
                raise ValueError("Invalid sample audio")
            pcm = clip.readframes(frames)
            if len(pcm) != frames * 2:
                raise ValueError("Incomplete sample audio")
    except (OSError, ValueError, KeyError, EOFError, wave.Error) as exc:
        raise ResourceNotFoundError("This recorded utterance is unavailable.") from exc
    return JSONResponse({
        "kind": "audio", "text": lines[audio], "engine": "sample_recording",
        "format": "pcm_s16le", "sample_rate_hz": 24000, "audio_b64": base64.b64encode(pcm).decode("ascii"),
    }, headers={"Cache-Control": "no-cache"})
