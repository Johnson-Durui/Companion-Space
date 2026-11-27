"""Local-ASR recitation alignment service (G7a `recitation` module, strict G-I14 compliance)."""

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
    tokenize_mixed_text,
)
from app.voice.sherpa import (
    ENGINE,
    MODEL_DOWNLOAD_BYTES,
    MODEL_ID,
    MODEL_LICENSE_URL,
    MODEL_URL,
    LocalSpeechRecognizer,
)

DEFAULT_MIN_CONFIDENCE = 0.75
APPROX_MODEL_SIZE_MB = 250
MODEL_LICENSE_SPDX = "Apache-2.0"


def get_recitation_model_status(local_stt: LocalSpeechRecognizer) -> dict[str, Any]:
    """Report local ASR model availability plus download size (~250 MB) and Apache-2.0 license guide."""
    runtime_ok = bool(local_stt.runtime_available())
    model_ok = bool(local_stt.model_available())
    return {
        "engine": ENGINE,
        "model_id": MODEL_ID,
        "runtime_available": runtime_ok,
        "model_installed": model_ok,
        "ready": runtime_ok and model_ok,
        "approximate_size_mb": APPROX_MODEL_SIZE_MB,
        "download_bytes": MODEL_DOWNLOAD_BYTES,
        "license": MODEL_LICENSE_SPDX,
        "license_url": MODEL_LICENSE_URL,
        "download_url": MODEL_URL,
        "audio_persistence": "never",
        "download_guide": {
            "required": not (runtime_ok and model_ok),
            "approximate_size_mb": APPROX_MODEL_SIZE_MB,
            "license": MODEL_LICENSE_SPDX,
            "license_url": MODEL_LICENSE_URL,
            "settings_endpoint": "/api/v2/voice/stt",
        },
    }


def _compute_stars(matched: int, evaluated: int) -> int:
    if evaluated <= 0:
        return 0
    ratio = matched / evaluated
    if ratio >= 0.95:
        return 5
    if ratio >= 0.85:
        return 4
    if ratio >= 0.70:
        return 3
    if ratio >= 0.50:
        return 2
    if ratio >= 0.25:
        return 1
    return 0


def align_recitation_tokens(
    source_text: str,
    *,
    transcript_text: str = "",
    segments: list[dict[str, Any]] | None = None,
    min_confidence: float = DEFAULT_MIN_CONFIDENCE,
) -> dict[str, Any]:
    """Align spoken transcript against source text without penalizing low-confidence spans."""
    source_tokens = tokenize_mixed_text(source_text)
    if not source_tokens:
        raise CodedValueError("recitation_source_empty", "Recitation source text must contain readable tokens.")

    spoken_tokens: list[str] = []
    spoken_confidences: list[float] = []
    if segments:
        assembled_parts: list[str] = []
        for seg in segments:
            seg_text = str(seg.get("text") or "").strip()
            seg_conf = float(seg.get("confidence", 1.0))
            if seg_text:
                assembled_parts.append(seg_text)
            seg_toks = tokenize_mixed_text(seg_text)
            if seg_toks:
                for tok in seg_toks:
                    spoken_tokens.append(tok)
                    spoken_confidences.append(seg_conf)
            elif seg_conf < min_confidence:
                spoken_tokens.append("\x00unclear")
                spoken_confidences.append(seg_conf)
        effective_transcript = transcript_text.strip() or " ".join(assembled_parts).strip()
    else:
        effective_transcript = transcript_text.strip()
        spoken_tokens = tokenize_mixed_text(effective_transcript)
        spoken_confidences = [1.0] * len(spoken_tokens)

    matcher = SequenceMatcher(None, source_tokens, spoken_tokens, autojunk=False)
    alignment: list[dict[str, Any]] = []

    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            for offset in range(i2 - i1):
                src_idx = i1 + offset
                sp_idx = j1 + offset
                conf = spoken_confidences[sp_idx]
                status = "unclear" if conf < min_confidence else "matched"
                alignment.append({
                    "index": src_idx,
                    "expected": source_tokens[src_idx],
                    "spoken": spoken_tokens[sp_idx],
                    "confidence": round(conf, 4),
                    "status": status,
                })
        elif tag == "replace":
            span_confs = spoken_confidences[j1:j2]
            span_min_conf = min(span_confs) if span_confs else 1.0
            span_has_low_conf = span_min_conf < min_confidence
            src_len = i2 - i1
            sp_len = j2 - j1
            for offset in range(src_len):
                src_idx = i1 + offset
                if offset < sp_len:
                    sp_idx = j1 + offset
                    raw_tok = spoken_tokens[sp_idx]
                    sp_tok = "" if raw_tok == "\x00unclear" else raw_tok
                    conf = spoken_confidences[sp_idx]
                else:
                    sp_tok = ""
                    conf = span_min_conf
                if conf < min_confidence or span_has_low_conf:
                    status = "unclear"
                else:
                    status = "wrong"
                alignment.append({
                    "index": src_idx,
                    "expected": source_tokens[src_idx],
                    "spoken": sp_tok,
                    "confidence": round(conf, 4),
                    "status": status,
                })
        elif tag == "delete":
            # Check if immediately surrounded by low-confidence speech segments
            left_low = j1 > 0 and spoken_confidences[j1 - 1] < min_confidence
            right_low = j1 < len(spoken_confidences) and spoken_confidences[j1] < min_confidence
            for src_idx in range(i1, i2):
                if left_low and right_low:
                    conf = min(spoken_confidences[j1 - 1], spoken_confidences[j1])
                    status = "unclear"
                else:
                    conf = 1.0
                    status = "missing"
                alignment.append({
                    "index": src_idx,
                    "expected": source_tokens[src_idx],
                    "spoken": "",
                    "confidence": round(conf, 4),
                    "status": status,
                })
        elif tag == "insert":
            # Extra spoken tokens do not alter source token indices
            continue

    matched_count = sum(1 for item in alignment if item["status"] == "matched")
    wrong_count = sum(1 for item in alignment if item["status"] == "wrong")
    missing_count = sum(1 for item in alignment if item["status"] == "missing")
    unclear_count = sum(1 for item in alignment if item["status"] == "unclear")
    evaluated_count = matched_count + wrong_count + missing_count
    stars = _compute_stars(matched_count, evaluated_count)
    accuracy = round(matched_count / evaluated_count, 4) if evaluated_count > 0 else None

    return {
        "transcript_text": effective_transcript,
        "min_confidence": min_confidence,
        "alignment": alignment,
        "total_tokens": len(alignment),
        "evaluated_count": evaluated_count,
        "matched_count": matched_count,
        "wrong_count": wrong_count,
        "missing_count": missing_count,
        "unclear_count": unclear_count,
        "accuracy": accuracy,
        "stars": stars,
        "needs_manual_confirm": unclear_count > 0,
        "audio_persisted": False,
    }


def _hydrate_result(row: Any) -> dict[str, Any]:
    alignment = json.loads(row["alignment_json"] or "[]")
    matched = sum(1 for item in alignment if item.get("status") == "matched")
    wrong = sum(1 for item in alignment if item.get("status") == "wrong")
    missing = sum(1 for item in alignment if item.get("status") == "missing")
    unclear = sum(1 for item in alignment if item.get("status") == "unclear")
    evaluated = matched + wrong + missing
    return {
        "id": str(row["id"]),
        "course_id": str(row["space_id"]),
        "title": str(row["title"]),
        "source_text": str(row["source_text"]),
        "transcript_text": str(row["transcript_text"]),
        "alignment": alignment,
        "total_tokens": len(alignment),
        "evaluated_count": evaluated,
        "matched_count": matched,
        "wrong_count": wrong,
        "missing_count": missing,
        "unclear_count": unclear,
        "accuracy": round(matched / evaluated, 4) if evaluated > 0 else None,
        "stars": int(row["stars"]),
        "manual_confirmed": bool(row["manual_confirmed"]),
        "needs_manual_confirm": unclear > 0 and not bool(row["manual_confirmed"]),
        "audio_persisted": False,
        "created_at": str(row["created_at"]),
    }


def evaluate_recitation(
    repository: SQLiteRepository,
    space_id: str,
    *,
    title: str,
    source_text: str,
    transcript_text: str = "",
    segments: list[dict[str, Any]] | None = None,
    min_confidence: float | None = None,
    track_id: str | None = None,
    pcm16_bytes: bytes | None = None,
    sample_rate_hz: int = 16000,
    local_stt: LocalSpeechRecognizer | None = None,
) -> dict[str, Any]:
    """Evaluate recitation strictly in memory for audio (never writes audio to disk — G-I14)."""
    _, pack, _, _ = resolve_course_track(repository, space_id, track_id_override=track_id)
    mod = pack.modules.recitation if pack is not None else None
    eff_min_conf = (
        min_confidence
        if min_confidence is not None
        else (mod.min_confidence if mod is not None else DEFAULT_MIN_CONFIDENCE)
    )

    effective_transcript = transcript_text
    if pcm16_bytes is not None and not effective_transcript.strip() and not segments:
        if local_stt is None:
            raise CodedValueError("local_asr_unavailable", "Local speech recognizer is unavailable.")
        # Strictly in-memory recognition: zero temporary or persisted audio files on disk.
        effective_transcript = local_stt.recognize(pcm16_bytes, sample_rate_hz)

    evaluated = align_recitation_tokens(
        source_text,
        transcript_text=effective_transcript,
        segments=segments,
        min_confidence=eff_min_conf,
    )

    result_id = str(uuid4())
    ts = now_iso()
    with repository.connection() as conn:
        require_course(conn, space_id)
        conn.execute(
            """INSERT INTO recitation_results (
                   id, space_id, title, source_text, transcript_text,
                   alignment_json, stars, manual_confirmed, created_at
               ) VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?)""",
            (
                result_id,
                space_id,
                title.strip() or "Recitation",
                source_text,
                evaluated["transcript_text"],
                json.dumps(evaluated["alignment"], ensure_ascii=False),
                evaluated["stars"],
                ts,
            ),
        )
        row = conn.execute(
            "SELECT * FROM recitation_results WHERE id = ? AND space_id = ?",
            (result_id, space_id),
        ).fetchone()
    hydrated = _hydrate_result(row)
    hydrated["min_confidence"] = eff_min_conf
    return hydrated


def confirm_recitation_result(
    repository: SQLiteRepository,
    space_id: str,
    result_id: str,
    *,
    confirmed: bool = True,
    stars_override: int | None = None,
    resolved_statuses: dict[int, str] | None = None,
) -> dict[str, Any]:
    """Apply manual confirmation override for unclear spans or star rating."""
    if stars_override is not None and not (0 <= stars_override <= 5):
        raise CodedValueError("invalid_stars", "Stars override must be between 0 and 5.")

    with repository.connection() as conn:
        require_course(conn, space_id)
        row = conn.execute(
            "SELECT * FROM recitation_results WHERE id = ? AND space_id = ?",
            (result_id, space_id),
        ).fetchone()
        if row is None:
            raise ResourceNotFoundError("Recitation result not found", code="recitation_not_found")

        alignment = json.loads(row["alignment_json"] or "[]")
        if resolved_statuses:
            for item in alignment:
                idx = int(item.get("index", -1))
                if idx in resolved_statuses:
                    target_status = resolved_statuses[idx]
                    if target_status not in {"matched", "wrong", "missing", "unclear"}:
                        raise CodedValueError("invalid_token_status", "Unsupported token alignment status.")
                    item["status"] = target_status

        matched = sum(1 for item in alignment if item.get("status") == "matched")
        wrong = sum(1 for item in alignment if item.get("status") == "wrong")
        missing = sum(1 for item in alignment if item.get("status") == "missing")
        evaluated = matched + wrong + missing
        next_stars = stars_override if stars_override is not None else _compute_stars(matched, evaluated)

        conn.execute(
            """UPDATE recitation_results
               SET alignment_json = ?, stars = ?, manual_confirmed = ?
               WHERE id = ? AND space_id = ?""",
            (
                json.dumps(alignment, ensure_ascii=False),
                next_stars,
                1 if confirmed else 0,
                result_id,
                space_id,
            ),
        )
        updated = conn.execute(
            "SELECT * FROM recitation_results WHERE id = ? AND space_id = ?",
            (result_id, space_id),
        ).fetchone()
    return _hydrate_result(updated)


def list_recitation_results(
    repository: SQLiteRepository,
    space_id: str,
    *,
    limit: int = 30,
) -> list[dict[str, Any]]:
    with repository.connection() as conn:
        require_course(conn, space_id)
        rows = conn.execute(
            """SELECT * FROM recitation_results
               WHERE space_id = ? ORDER BY created_at DESC, id DESC LIMIT ?""",
            (space_id, max(1, min(limit, 100))),
        ).fetchall()
    return [_hydrate_result(row) for row in rows]
