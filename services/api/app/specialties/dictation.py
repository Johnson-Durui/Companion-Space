"""Read-aloud dictation & handwritten check service (G7a `dictation` capability module)."""

from __future__ import annotations

import asyncio
import json
from typing import Any
from uuid import uuid4

from app.core.errors import CodedValueError, ResourceNotFoundError
from app.learning.answer_marking import capitals_missing, same_spelling, spelling
from app.learning.dictation_cue import dictation_cue
from app.services.repository import SQLiteRepository
from app.specialties._common import (
    insert_specialty_review_card,
    now_iso,
    register_specialty_entrypoint,
    require_course,
    resolve_course_track,
)
from app.specialties.dictation_sheet import read_sheet

register_specialty_entrypoint(
    entrypoint_id="specialties.dictation_transcribe",
    module="app.specialties.dictation",
    method="transcribe_page",
    purpose="Transcribe handwritten dictation sheet image for character confirmation and grading",
    safety_policy="vision",
)

DEFAULT_PAUSE_MS = 4000
DEFAULT_REPEAT = 2
DEFAULT_UNCERTAIN_THRESHOLD = 0.75
_QUESTION_MARKS = ("?", "\uff1f")
_UNCERTAIN_MARKERS = ("[unreadable]", *_QUESTION_MARKS, "\u25a1", "\u25a0")


def _normalize_word(value: str) -> str:
    return spelling(value).casefold()


def _extract_course_words(conn: Any, space_id: str, limit: int) -> list[dict[str, Any]]:
    words: list[dict[str, Any]] = []
    seen: set[str] = set()

    kp_rows = conn.execute(
        """SELECT id, name, must_know_json FROM knowledge_points
           WHERE space_id = ? AND status = 'active' ORDER BY ord, id LIMIT ?""",
        (space_id, limit * 2),
    ).fetchall()
    for row in kp_rows:
        kp_id = str(row["id"])
        name = str(row["name"] or "").strip()
        if name and _normalize_word(name) not in seen:
            seen.add(_normalize_word(name))
            words.append({
                "word": name,
                "prompt": name,
                "kp_id": kp_id,
                "source_ref": {"kind": "knowledge_point", "kp_id": kp_id},
            })
        if len(words) >= limit:
            return words
        must_know = json.loads(row["must_know_json"] or "[]")
        if isinstance(must_know, list):
            for entry in must_know:
                term = str(entry or "").strip()
                if term and len(term) <= 40 and _normalize_word(term) not in seen:
                    seen.add(_normalize_word(term))
                    words.append({
                        "word": term,
                        "prompt": term,
                        "kp_id": kp_id,
                        "source_ref": {"kind": "knowledge_point", "kp_id": kp_id},
                    })
                    if len(words) >= limit:
                        return words

    card_rows = conn.execute(
        """SELECT id, kp_id, front, back FROM review_cards
           WHERE space_id = ? AND kind = 'flashcard' AND state != 'archived'
           ORDER BY updated_at DESC LIMIT ?""",
        (space_id, limit * 2),
    ).fetchall()
    for row in card_rows:
        term = str(row["back"] or row["front"] or "").strip()
        if term and len(term) <= 40 and _normalize_word(term) not in seen:
            seen.add(_normalize_word(term))
            words.append({
                "word": term,
                "prompt": str(row["front"] or term).strip(),
                "kp_id": row["kp_id"],
                "source_ref": {"kind": "review_card", "card_id": str(row["id"])},
            })
            if len(words) >= limit:
                return words
    return words


def _hydrate_session(row: Any) -> dict[str, Any]:
    raw_words = json.loads(row["words_json"] or "{}")
    if isinstance(raw_words, list):
        config: dict[str, Any] = {
            "pause_ms": DEFAULT_PAUSE_MS,
            "repeat": DEFAULT_REPEAT,
            "confirm_uncertain_chars": True,
        }
        items = raw_words
    else:
        config = dict(raw_words.get("config") or {})
        items = list(raw_words.get("items") or [])
    results = json.loads(row["results_json"] or "[]")
    return {
        "id": str(row["id"]),
        "course_id": str(row["space_id"]),
        "status": str(row["status"]),
        "config": config,
        "words": items,
        "results": results,
        "created_at": str(row["created_at"]),
        "updated_at": str(row["updated_at"]),
    }


def create_dictation_session(
    repository: SQLiteRepository,
    space_id: str,
    *,
    words: list[str | dict[str, Any]] | None = None,
    limit: int = 10,
    pause_ms: int | None = None,
    repeat: int | None = None,
    track_id: str | None = None,
    subject_id: str | None = None,
) -> dict[str, Any]:
    """Create a dictation session using track dictation module parameters (pause_ms, repeat)."""
    _, pack, resolved_track_id, resolved_subject_id = resolve_course_track(
        repository,
        space_id,
        track_id_override=track_id,
        subject_id_override=subject_id,
    )
    mod = pack.modules.dictation if pack is not None else None
    eff_pause_ms = pause_ms if pause_ms is not None else (mod.pause_ms if mod is not None else DEFAULT_PAUSE_MS)
    eff_repeat = repeat if repeat is not None else (mod.repeat if mod is not None else DEFAULT_REPEAT)
    confirm_uncertain = mod.confirm_uncertain_chars if mod is not None else True

    normalized_items: list[dict[str, Any]] = []
    seen: set[str] = set()
    if words:
        for entry in words:
            if isinstance(entry, str):
                word_text = entry.strip()
                prompt_text = word_text
                kp_id = None
                source_ref: dict[str, Any] = {"kind": "custom_word"}
            else:
                word_text = str(entry.get("word") or "").strip()
                prompt_text = str(entry.get("prompt") or word_text).strip()
                kp_id = entry.get("kp_id")
                source_ref = dict(entry.get("source_ref") or {"kind": "custom_word"})
            key = _normalize_word(word_text)
            if not key or key in seen:
                continue
            seen.add(key)
            normalized_items.append({
                "index": len(normalized_items),
                "word": word_text,
                "prompt": prompt_text,
                "kp_id": kp_id,
                "pause_ms": eff_pause_ms,
                "repeat": eff_repeat,
                "source_ref": source_ref,
            })
    else:
        with repository.connection() as conn:
            require_course(conn, space_id)
            extracted = _extract_course_words(conn, space_id, max(1, min(limit, 50)))
        for idx, item in enumerate(extracted):
            normalized_items.append({
                **item,
                "index": idx,
                "pause_ms": eff_pause_ms,
                "repeat": eff_repeat,
            })

    if not normalized_items:
        raise CodedValueError(
            "dictation_words_required",
            "Provide at least one dictation word or import course terms first.",
        )

    session_id = str(uuid4())
    ts = now_iso()
    payload = {
        "config": {
            "track_id": resolved_track_id,
            "subject_id": resolved_subject_id,
            "pause_ms": eff_pause_ms,
            "repeat": eff_repeat,
            "confirm_uncertain_chars": confirm_uncertain,
            "photo_grading": mod.photo_grading if mod is not None else True,
        },
        "items": normalized_items,
    }
    with repository.connection() as conn:
        require_course(conn, space_id)
        conn.execute(
            """INSERT INTO dictation_sessions (
                   id, space_id, words_json, results_json, status, created_at, updated_at
               ) VALUES (?, ?, ?, '[]', 'active', ?, ?)""",
            (session_id, space_id, json.dumps(payload, ensure_ascii=False), ts, ts),
        )
        row = conn.execute(
            "SELECT * FROM dictation_sessions WHERE id = ? AND space_id = ?",
            (session_id, space_id),
        ).fetchone()
    return _hydrate_session(row)


def list_dictation_sessions(
    repository: SQLiteRepository,
    space_id: str,
    *,
    limit: int = 30,
) -> list[dict[str, Any]]:
    with repository.connection() as conn:
        require_course(conn, space_id)
        rows = conn.execute(
            """SELECT * FROM dictation_sessions
               WHERE space_id = ? ORDER BY created_at DESC, id DESC LIMIT ?""",
            (space_id, max(1, min(limit, 100))),
        ).fetchall()
    return [_hydrate_session(row) for row in rows]


def _markers(target: str) -> tuple[str, ...]:
    """What a model puts where it could not read a letter. In a question, the question mark is no such sign."""
    asks = any(mark in target for mark in _QUESTION_MARKS)
    return tuple(mark for mark in _UNCERTAIN_MARKERS if not (asks and mark in _QUESTION_MARKS))


def _detect_uncertain_chars(
    written: str,
    *,
    overall_confidence: float,
    char_confidences: list[dict[str, Any]],
    threshold: float,
    markers: tuple[str, ...],
) -> list[dict[str, Any]]:
    flagged: list[dict[str, Any]] = []
    for idx, entry in enumerate(char_confidences):
        ch = str(entry.get("char") or "")
        conf = float(entry.get("confidence", 1.0))
        if ch and conf < threshold:
            flagged.append({"position": int(entry.get("position", idx)), "char": ch, "confidence": round(conf, 3)})

    for marker in markers:
        if marker in written:
            pos = written.find(marker)
            flagged.append({"position": pos, "char": marker, "confidence": round(min(overall_confidence, 0.3), 3)})

    if not flagged and overall_confidence < threshold:
        for idx, ch in enumerate(written):
            if ch.strip():
                flagged.append({"position": idx, "char": ch, "confidence": round(overall_confidence, 3)})
    return flagged


def _answers_on_sheet(text: str, words: list[dict[str, Any]]) -> dict[int, dict[str, Any]]:
    found = read_sheet(text, [str(entry["word"]) for entry in words])
    return {
        idx: {
            "index": idx,
            "written": written.text,
            "confidence": 0.45 if written.doubtful or any(mark in written.text for mark in _markers(words[idx]["word"])) else 0.92,
            "char_confidences": [],
            "confirmed": False,
        }
        for idx, written in found.items()
    }


def _put_card_away(conn: Any, card_id: str, ts: str) -> None:
    """The word turned out to be right. A card that the student has not used yet is not needed then."""
    conn.execute(
        """UPDATE review_cards SET state = 'archived', updated_at = ?
           WHERE id = ? AND state = 'active' AND json_extract(fsrs_json, '$.last_review') IS NULL""",
        (ts, card_id),
    )


def _meaning(conn: Any, space_id: str, kp_id: Any) -> str:
    row = conn.execute("SELECT summary FROM knowledge_points WHERE space_id = ? AND id = ?", (space_id, kp_id)).fetchone()
    return str(row["summary"] or "") if row else ""


async def grade_dictation_session(
    repository: SQLiteRepository,
    space_id: str,
    session_id: str,
    *,
    answers: list[str | dict[str, Any]] | None = None,
    confirmations: dict[int, str] | None = None,
    image_bytes: bytes | None = None,
    image_mime: str | None = None,
    gateway: Any = None,
    uncertain_threshold: float = DEFAULT_UNCERTAIN_THRESHOLD,
) -> dict[str, Any]:
    """Compare what was written with the words. Words that were wrong or left out come back as review cards."""

    def _load() -> dict[str, Any]:
        with repository.connection() as conn:
            require_course(conn, space_id)
            row = conn.execute(
                "SELECT * FROM dictation_sessions WHERE id = ? AND space_id = ?",
                (session_id, space_id),
            ).fetchone()
            if row is None:
                raise ResourceNotFoundError("Dictation session not found", code="dictation_not_found")
            return _hydrate_session(row)

    session = await asyncio.to_thread(_load)
    words = session["words"]
    config = session["config"]
    confirm_uncertain_enabled = bool(config.get("confirm_uncertain_chars", True))
    prior_by_index = {
        int(entry["index"]): entry
        for entry in session["results"]
        if isinstance(entry, dict) and "index" in entry
    }

    normalized_answers: dict[int, dict[str, Any]] = {}
    if image_bytes is not None:
        if gateway is None:
            raise CodedValueError("vision_gateway_required", "Configure a vision model to grade dictation photos.")
        transcribed = await gateway.transcribe_page(
            image_bytes,
            mime=image_mime or "image/jpeg",
            entrypoint="specialties.dictation_transcribe",
        )
        normalized_answers.update(await asyncio.to_thread(_answers_on_sheet, transcribed, words))

    if answers is not None:
        for pos, entry in enumerate(answers):
            if isinstance(entry, str):
                normalized_answers[pos] = {
                    "index": pos,
                    "written": entry,
                    "confidence": 1.0,
                    "char_confidences": [],
                    "confirmed": False,
                }
            else:
                idx = int(entry.get("index", pos))
                normalized_answers[idx] = {
                    "index": idx,
                    "written": str(entry.get("written") or ""),
                    "confidence": float(entry.get("confidence", 1.0)),
                    "char_confidences": list(entry.get("char_confidences") or []),
                    "confirmed": bool(entry.get("confirmed", False)),
                }

    if confirmations:
        for idx_key, confirmed_text in confirmations.items():
            idx = int(idx_key)
            existing = normalized_answers.get(idx) or prior_by_index.get(idx) or {}
            normalized_answers[idx] = {
                "index": idx,
                "written": str(confirmed_text),
                "confidence": 1.0,
                "char_confidences": [],
                "confirmed": True,
                "review_card_id": existing.get("review_card_id"),
            }

    if not normalized_answers and not prior_by_index:
        raise CodedValueError(
            "dictation_answers_required",
            "Provide written answers, confirmations, or a dictation sheet image.",
        )

    def _grade_and_persist() -> dict[str, Any]:
        graded_items: list[dict[str, Any]] = []
        created_card_ids: list[str] = []
        ts = now_iso()

        with repository.connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            for word_entry in words:
                idx = int(word_entry["index"])
                target = str(word_entry["word"])
                prior = prior_by_index.get(idx)
                submitted = normalized_answers.get(idx)

                written = str((submitted or {}).get("written") or "").strip()
                if not written and prior is not None:  # an empty place takes nothing back
                    graded_items.append(prior)
                    continue

                confidence = float((submitted or {}).get("confidence", 1.0))
                char_confs = list((submitted or {}).get("char_confidences") or [])
                confirmed = bool((submitted or {}).get("confirmed", False))
                existing_card_id = (prior or {}).get("review_card_id")

                uncertain_chars = (
                    []
                    if confirmed or not written or not confirm_uncertain_enabled
                    else _detect_uncertain_chars(
                        written,
                        overall_confidence=confidence,
                        char_confidences=char_confs,
                        threshold=uncertain_threshold,
                        markers=_markers(target) if confidence < 1 else (),
                    )
                )

                if uncertain_chars:
                    graded_items.append({
                        "index": idx,
                        "word": target,
                        "written": written,
                        "status": "needs_confirm",
                        "is_correct": None,
                        "needs_confirm": True,
                        "confirmed": False,
                        "confidence": round(confidence, 3),
                        "uncertain_chars": uncertain_chars,
                        "review_card_id": existing_card_id,
                        "note": None,
                    })
                    continue

                is_correct = same_spelling(written, target)
                review_card_id = existing_card_id
                if is_correct and review_card_id:
                    _put_card_away(conn, review_card_id, ts)
                    review_card_id = None
                if not is_correct and not review_card_id:
                    review_card_id = insert_specialty_review_card(
                        conn,
                        space_id=space_id,
                        card_subtype="dictation",
                        front=dictation_cue(
                            str(word_entry.get("prompt") or ""), target, _meaning(conn, space_id, word_entry.get("kp_id")),
                        ),
                        back=target,
                        kp_id=word_entry.get("kp_id"),
                        source_ref={
                            "kind": "dictation",
                            "session_id": session_id,
                            "word_index": idx,
                            "word": target,
                            "written": written,
                            "origin": word_entry.get("source_ref") or {},
                        },
                    )
                    created_card_ids.append(review_card_id)

                graded_items.append({
                    "index": idx,
                    "word": target,
                    "written": written,
                    "status": "correct" if is_correct else "missed" if written else "skipped",
                    "is_correct": is_correct if written else None,
                    "needs_confirm": False,
                    "confirmed": confirmed,
                    "confidence": round(confidence, 3),
                    "uncertain_chars": [],
                    "review_card_id": review_card_id,
                    "note": "capitals" if is_correct and capitals_missing(written, target) else None,
                })

            needs_confirm_count = sum(1 for item in graded_items if item["needs_confirm"])
            correct_count = sum(1 for item in graded_items if item["status"] == "correct")
            missed_count = sum(1 for item in graded_items if item["status"] == "missed")
            skipped_count = sum(1 for item in graded_items if item["status"] == "skipped")
            evaluated = correct_count + missed_count + skipped_count
            next_status = "needs_confirm" if needs_confirm_count > 0 else "graded"

            conn.execute(
                """UPDATE dictation_sessions
                   SET results_json = ?, status = ?, updated_at = ?
                   WHERE id = ? AND space_id = ?""",
                (json.dumps(graded_items, ensure_ascii=False), next_status, ts, session_id, space_id),
            )

        return {
            "id": session_id,
            "course_id": space_id,
            "status": next_status,
            "config": config,
            "total_words": len(words),
            "correct_count": correct_count,
            "missed_count": missed_count,
            "skipped_count": skipped_count,
            "needs_confirm_count": needs_confirm_count,
            "accuracy": round(correct_count / evaluated, 4) if evaluated > 0 else None,
            "created_review_card_ids": created_card_ids,
            "results": graded_items,
            "updated_at": ts,
        }

    return await asyncio.to_thread(_grade_and_persist)
