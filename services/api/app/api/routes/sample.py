from __future__ import annotations

import base64
import hashlib
import json
import wave
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Path as PathParam, Query
from fastapi.responses import FileResponse, JSONResponse

from app.core.config import Settings, get_settings
from app.core.errors import ResourceNotFoundError

router = APIRouter()
AppSettings = Annotated[Settings, Depends(get_settings)]

SampleTrackId = Literal["flagship", "probability"]
_TRACK_DIRS: tuple[tuple[SampleTrackId, str], ...] = (
    ("flagship", "content/sample-course/flagship-showcase"),
    ("probability", "content/sample-course/probability-basics"),
)
_TRACK_DIR_MAP: dict[SampleTrackId, str] = dict(_TRACK_DIRS)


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


def _discover_available_tracks(repo_root: Path) -> list[dict[str, str]]:
    tracks: list[dict[str, str]] = []
    for track_id, rel in _TRACK_DIRS:
        replay_path = repo_root / rel / "replay.json"
        if not replay_path.is_file():
            continue
        try:
            meta = json.loads(replay_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        tracks.append({
            "id": track_id,
            "title": str(meta.get("title") or track_id),
            "subtitle": str(meta.get("subtitle") or meta.get("course") or ""),
        })
    return tracks


def _resolve_track(repo_root: Path, requested: SampleTrackId | None) -> tuple[SampleTrackId, Path]:
    if requested is not None:
        return requested, repo_root / _TRACK_DIR_MAP[requested]
    flagship_dir = repo_root / _TRACK_DIR_MAP["flagship"]
    if (flagship_dir / "replay.json").is_file():
        return "flagship", flagship_dir
    return "probability", repo_root / _TRACK_DIR_MAP["probability"]


def _load_optional_json(path: Path) -> dict | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


@router.get("/sample-lesson", include_in_schema=False)
def sample_lesson(
    settings: AppSettings,
    audio: Annotated[int | None, Query(ge=1)] = None,
    track: Annotated[SampleTrackId | None, Query()] = None,
) -> JSONResponse:
    selected_track, directory = _resolve_track(settings.repo_root, track)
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
        payload["track"] = selected_track
        payload["available_tracks"] = _discover_available_tracks(settings.repo_root)
        deck_doc = _load_optional_json(directory / "deck.json")
        if deck_doc is not None:
            payload["slide_deck"] = deck_doc
        minigames_doc = _load_optional_json(directory / "minigames.json")
        if minigames_doc is not None and isinstance(minigames_doc.get("minigame_solutions"), dict):
            payload["minigame_solutions"] = minigames_doc["minigame_solutions"]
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


@router.get("/sample-lesson/slides/{slide_no}", include_in_schema=False)
def sample_lesson_slide(
    settings: AppSettings,
    slide_no: Annotated[int, PathParam(ge=1, le=9)],
) -> FileResponse:
    slides_root = (settings.repo_root / _TRACK_DIR_MAP["flagship"] / "slides").resolve()
    target = (slides_root / f"slide-{slide_no:02d}.webp").resolve()
    if not target.is_relative_to(slides_root) or not target.is_file():
        raise ResourceNotFoundError("This sample slide is unavailable.")
    return FileResponse(
        target,
        media_type="image/webp",
        headers={"Cache-Control": "public, max-age=3600", "X-Content-Type-Options": "nosniff"},
    )
