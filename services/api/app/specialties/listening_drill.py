"""Intensive listening, sentence dictation, and text-only shadowing drill service (G7b, G-I14)."""

from __future__ import annotations

from difflib import SequenceMatcher
import json
from typing import Any
from uuid import uuid4

from app.core.errors import CodedValueError, ResourceNotFoundError
from app.services.repository import SQLiteRepository
from app.specialties._common import (
    now_iso,
    require_course,
    resolve_course_track,
    split_sentences,
    tokenize_mixed_text,
)
from app.voice.sherpa import LocalSpeechRecognizer

DEFAULT_SPEEDS = [0.75, 1.0]


def _score_token_alignment(reference_text: str, attempt_text: str) -> dict[str, Any]:
    ref_tokens = tokenize_mixed_text(reference_text)
    att_tokens = tokenize_mixed_text(attempt_text)
    if not ref_tokens:
        return {
            "accuracy": 1.0 if not att_tokens else 0.0,
            "is_exact": not att_tokens,
            "matched_count": 0,
            "total_tokens": 0,
            "missing_tokens": [],
            "extra_tokens": att_tokens,
        }

    matcher = SequenceMatcher(None, ref_tokens, att_tokens, autojunk=False)
    matched = 0
    missing: list[str] = []
    extra: list[str] = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            matched += i2 - i1
        elif tag == "delete":
            missing.extend(ref_tokens[i1:i2])
        elif tag == "insert":
            extra.extend(att_tokens[j1:j2])
        elif tag == "replace":
            missing.extend(ref_tokens[i1:i2])
            extra.extend(att_tokens[j1:j2])

    accuracy = round(matched / len(ref_tokens), 4)
    return {
        "accuracy": accuracy,
        "is_exact": ref_tokens == att_tokens,
        "matched_count": matched,
        "total_tokens": len(ref_tokens),
        "missing_tokens": missing,
        "extra_tokens": extra,
    }


def _hydrate_drill(row: Any) -> dict[str, Any]:
    sentences = json.loads(row["sentences_json"] or "[]")
    progress = json.loads(row["progress_json"] or "{}")
    return {
        "id": str(row["id"]),
        "course_id": str(row["space_id"]),
        "title": str(row["title"]),
        "audio_material_id": row["audio_material_id"],
        "source": progress.get("source", "material"),
        "speeds": list(progress.get("speeds") or DEFAULT_SPEEDS),
        "current_speed": float(progress.get("current_speed", 1.0)),
        "shadowing_audio_persistence": "never",
        "audio_persisted_from_mic": False,
        "sentences": sentences,
        "progress": progress,
        "completed_count": len(progress.get("completed_indices") or []),
        "total_sentences": len(sentences),
        "created_at": str(row["created_at"]),
        "updated_at": str(row["updated_at"]),
    }


def create_listening_drill(
    repository: SQLiteRepository,
    space_id: str,
    *,
    title: str,
    transcript_text: str = "",
    sentences: list[str | dict[str, Any]] | None = None,
    audio_material_id: str | None = None,
    track_id: str | None = None,
    source_audio_url: str | None = None,
) -> dict[str, Any]:
    """Create a listening drill bound to imported course audio material (source='material')."""
    _, pack, resolved_track_id, _ = resolve_course_track(
        repository,
        space_id,
        track_id_override=track_id,
    )
    mod = pack.modules.listening_drill if pack is not None else None
    speeds = list(mod.speeds) if mod is not None else list(DEFAULT_SPEEDS)
    do_split = mod.sentence_split if mod is not None else True

    built_sentences: list[dict[str, Any]] = []
    if sentences:
        for idx, item in enumerate(sentences):
            if isinstance(item, str):
                text = item.strip()
                if text:
                    built_sentences.append({"index": len(built_sentences), "text": text, "start_ms": None, "end_ms": None})
            else:
                text = str(item.get("text") or "").strip()
                if text:
                    built_sentences.append({
                        "index": len(built_sentences),
                        "text": text,
                        "start_ms": item.get("start_ms"),
                        "end_ms": item.get("end_ms"),
                    })
    elif transcript_text.strip():
        parts = split_sentences(transcript_text) if do_split else [transcript_text.strip()]
        for idx, text in enumerate(parts):
            built_sentences.append({"index": idx, "text": text, "start_ms": None, "end_ms": None})

    if not built_sentences:
        raise CodedValueError(
            "listening_transcript_required",
            "Provide a transcript or sentence list to create a listening drill.",
        )

    material_info: dict[str, Any] | None = None
    drill_id = str(uuid4())
    ts = now_iso()

    with repository.connection() as conn:
        require_course(conn, space_id)
        if audio_material_id:
            mat_row = conn.execute(
                "SELECT id, title, filename, kind FROM materials WHERE id = ? AND space_id = ?",
                (audio_material_id, space_id),
            ).fetchone()
            if mat_row is None:
                raise ResourceNotFoundError("Course audio material not found", code="material_not_found")
            material_info = {
                "material_id": str(mat_row["id"]),
                "title": str(mat_row["title"]),
                "filename": str(mat_row["filename"]),
                "kind": str(mat_row["kind"]),
                "source": "material",
            }

        progress = {
            "source": "material",
            "track_id": resolved_track_id,
            "audio_material": material_info,
            "speeds": speeds,
            "current_speed": 1.0 if 1.0 in speeds else speeds[0],
            "shadowing_audio_persistence": "never",
            "dictation_mode": mod.dictation_mode if mod is not None else True,
            "completed_indices": [],
            "dictation_results": {},
            "shadowing_results": {},
        }
        if source_audio_url:
            progress["source_audio_url"] = source_audio_url

        conn.execute(
            """INSERT INTO listening_drills (
                   id, space_id, title, audio_material_id, sentences_json,
                   progress_json, created_at, updated_at
               ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                drill_id,
                space_id,
                title.strip() or "Listening Drill",
                audio_material_id,
                json.dumps(built_sentences, ensure_ascii=False),
                json.dumps(progress, ensure_ascii=False),
                ts,
                ts,
            ),
        )
        row = conn.execute(
            "SELECT * FROM listening_drills WHERE id = ? AND space_id = ?",
            (drill_id, space_id),
        ).fetchone()
    return _hydrate_drill(row)


def update_listening_progress(
    repository: SQLiteRepository,
    space_id: str,
    drill_id: str,
    *,
    sentence_index: int | None = None,
    playback_speed: float | None = None,
    dictation_text: str | None = None,
    shadowing_transcript: str | None = None,
    mark_completed: bool | None = None,
    pcm16_bytes: bytes | None = None,
    sample_rate_hz: int = 16000,
    local_stt: LocalSpeechRecognizer | None = None,
) -> dict[str, Any]:
    """Update listening drill progress, grade sentence dictation, or score text-only shadowing (G-I14)."""
    if playback_speed is not None and not (0.5 <= playback_speed <= 2.0):
        raise CodedValueError("invalid_playback_speed", "Playback speed must be between 0.5 and 2.0.")

    effective_shadowing = shadowing_transcript
    if pcm16_bytes is not None and not (effective_shadowing or "").strip():
        if local_stt is None:
            raise CodedValueError("local_asr_unavailable", "Local speech recognizer is unavailable.")
        # Strictly in-memory recognition: zero microphone audio persisted to disk (G-I14).
        effective_shadowing = local_stt.recognize(pcm16_bytes, sample_rate_hz)

    ts = now_iso()
    latest_dictation: dict[str, Any] | None = None
    latest_shadowing: dict[str, Any] | None = None

    with repository.connection() as conn:
        require_course(conn, space_id)
        row = conn.execute(
            "SELECT * FROM listening_drills WHERE id = ? AND space_id = ?",
            (drill_id, space_id),
        ).fetchone()
        if row is None:
            raise ResourceNotFoundError("Listening drill not found", code="listening_drill_not_found")

        sentences = json.loads(row["sentences_json"] or "[]")
        progress = json.loads(row["progress_json"] or "{}")
        progress["source"] = "material"
        progress["shadowing_audio_persistence"] = "never"

        if playback_speed is not None:
            allowed_speeds = progress.get("speeds") or DEFAULT_SPEEDS
            if allowed_speeds and playback_speed not in allowed_speeds:
                # Allow valid range while recording track's configured speeds
                progress["current_speed"] = round(float(playback_speed), 2)
            else:
                progress["current_speed"] = float(playback_speed)

        if sentence_index is not None:
            if not (0 <= sentence_index < len(sentences)):
                raise CodedValueError("invalid_sentence_index", "Selected sentence index is out of bounds.")
            ref_text = str(sentences[sentence_index]["text"])
            idx_key = str(sentence_index)

            if dictation_text is not None:
                check = _score_token_alignment(ref_text, dictation_text)
                latest_dictation = {
                    "sentence_index": sentence_index,
                    "written": dictation_text,
                    **check,
                    "checked_at": ts,
                }
                dictation_map = dict(progress.get("dictation_results") or {})
                dictation_map[idx_key] = latest_dictation
                progress["dictation_results"] = dictation_map

            if effective_shadowing is not None:
                align = _score_token_alignment(ref_text, effective_shadowing)
                latest_shadowing = {
                    "sentence_index": sentence_index,
                    "transcript_text": effective_shadowing.strip(),
                    "score": align["accuracy"],
                    "is_estimate": True,
                    "basis": {
                        "kind": "transcript_token_alignment",
                        "matched_count": align["matched_count"],
                        "total_tokens": align["total_tokens"],
                    },
                    "pronunciation_note": "rough_estimate",
                    "audio_persisted": False,
                    "missing_tokens": align["missing_tokens"],
                    "checked_at": ts,
                }
                shadow_map = dict(progress.get("shadowing_results") or {})
                shadow_map[idx_key] = latest_shadowing
                progress["shadowing_results"] = shadow_map

            completed = set(int(i) for i in (progress.get("completed_indices") or []))
            if mark_completed is True or (latest_dictation is not None and latest_dictation["is_exact"]):
                completed.add(sentence_index)
            elif mark_completed is False:
                completed.discard(sentence_index)
            progress["completed_indices"] = sorted(completed)

        conn.execute(
            """UPDATE listening_drills
               SET progress_json = ?, updated_at = ?
               WHERE id = ? AND space_id = ?""",
            (json.dumps(progress, ensure_ascii=False), ts, drill_id, space_id),
        )
        updated = conn.execute(
            "SELECT * FROM listening_drills WHERE id = ? AND space_id = ?",
            (drill_id, space_id),
        ).fetchone()

    result = _hydrate_drill(updated)
    result["latest_dictation"] = latest_dictation
    result["latest_shadowing"] = latest_shadowing
    return result


def list_listening_drills(
    repository: SQLiteRepository,
    space_id: str,
    *,
    limit: int = 30,
    drill_id: str | None = None,
) -> list[dict[str, Any]]:
    with repository.connection() as conn:
        require_course(conn, space_id)
        rows = conn.execute(
            """SELECT * FROM listening_drills
               WHERE space_id = ? AND (? IS NULL OR id = ?)
               ORDER BY updated_at DESC, id DESC LIMIT ?""",
            (space_id, drill_id, drill_id, max(1, min(limit, 100))),
        ).fetchall()
    return [_hydrate_drill(row) for row in rows]
