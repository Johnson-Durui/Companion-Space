"""Course-scoped next-day practice for evidence produced by specialty tools."""

from __future__ import annotations

import json
from datetime import date, timedelta
from typing import Any, Literal
from uuid import uuid4

from app.core.days import today as local_today
from app.core.errors import CodedValueError, ResourceNotFoundError
from app.services.repository import SQLiteRepository
from app.specialties._common import now_iso, require_course

FollowupKind = Literal["rubric_grading", "oral_exam", "listening_drill"]


def _hydrate(row: Any) -> dict[str, Any]:
    return {
        "id": row["id"],
        "course_id": row["space_id"],
        "kind": row["kind"],
        "source_id": row["source_id"],
        "focus_key": row["focus_key"],
        "due_on": row["due_on"],
        "first": json.loads(row["first_json"]),
        "second": json.loads(row["second_json"]) if row["second_json"] else None,
    }


def _listening_source(
    conn: Any, space_id: str, source_id: str, focus: str, *, fallback_latest: bool = False,
) -> dict[str, Any] | None:
    row = conn.execute(
        "SELECT * FROM listening_drills WHERE space_id=? AND id=?", (space_id, source_id),
    ).fetchone()
    if row is None:
        return None
    sentences = json.loads(row["sentences_json"])
    progress = json.loads(row["progress_json"])
    dictation_results = progress.get("dictation_results") or {}
    attempt = None
    sentence_idx: int | None = None
    if focus.isascii() and focus.isdecimal() and len(focus) <= 6:
        idx = int(focus)
        if idx < len(sentences) and str(idx) == focus and str(idx) in dictation_results:
            attempt = dictation_results[str(idx)]
            sentence_idx = idx
    if attempt is None and fallback_latest and dictation_results:
        latest_key = max(
            dictation_results,
            key=lambda key: str((dictation_results[key] or {}).get("checked_at") or ""),
        )
        attempt = dictation_results[latest_key]
        sentence_idx = int(latest_key) if latest_key.isascii() and latest_key.isdecimal() else None
    if attempt is None:
        return None
    sentence_info = (
        sentences[sentence_idx]
        if sentence_idx is not None and 0 <= sentence_idx < len(sentences)
        else {}
    )
    return {
        "title": row["title"],
        "prompt": "",
        "answer": attempt["written"],
        "evidence": None,
        "feedback": " · ".join(attempt.get("missing_tokens") or []),
        "score": attempt["accuracy"],
        "checked_at": attempt["checked_at"],
        "audio_material_id": row["audio_material_id"],
        "source_audio_url": progress.get("source_audio_url"),
        "sentence_index": sentence_idx,
        "start_ms": sentence_info.get("start_ms"),
        "end_ms": sentence_info.get("end_ms"),
    }


def _course_citations(conn: Any, space_id: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        """SELECT id, title, filename, role FROM materials
           WHERE space_id = ?
           ORDER BY CASE role WHEN 'textbook' THEN 0 ELSE 1 END, created_at, id
           LIMIT 2""",
        (space_id,),
    ).fetchall()
    return [
        {"material_id": str(r["id"]), "title": str(r["title"] or ""), "filename": str(r["filename"] or "")}
        for r in rows
    ]


def _source(conn: Any, space_id: str, kind: FollowupKind, source_id: str, focus: str) -> dict[str, Any]:
    if kind == "rubric_grading":
        row = conn.execute(
            "SELECT * FROM essay_reviews WHERE space_id=? AND id=?", (space_id, source_id),
        ).fetchone()
        if row is not None:
            for dimension in json.loads(row["scores_json"]).get("dimensions", []):
                if dimension["id"] == focus:
                    return {
                        "title": dimension["name"],
                        "prompt": row["prompt_text"],
                        "answer": row["submission_text"],
                        "evidence": (dimension.get("evidence_quotes") or [None])[0],
                        "feedback": dimension.get("feedback"),
                        "score": dimension.get("score"),
                        "mode": row["mode"],
                        "track_id": row["track_id"],
                        "subject_id": row["subject_id"],
                        "rubric_path": json.loads(row["scores_json"]).get("basis", {}).get("rubric_path"),
                        "source_citations": _course_citations(conn, space_id),
                    }
    elif kind == "oral_exam":
        row = conn.execute(
            "SELECT * FROM oral_exam_sessions WHERE space_id=? AND id=? AND status='completed'",
            (space_id, source_id),
        ).fetchone()
        if row is not None:
            document = json.loads(row["parts_json"])
            parts = document if isinstance(document, list) else document.get("parts", [])
            part = next((item for item in parts if item.get("id") == focus), None)
            turns = [t for t in json.loads(row["transcripts_json"]) if t.get("part_id") == focus]
            if part and part.get("prompt_text") and turns:
                estimate = json.loads(row["band_estimate_json"])
                uses_text_dimensions = estimate.get("basis", {}).get("method") == "transcript_dimensions_only"
                return {
                    "title": part["name"],
                    "prompt": part["prompt_text"],
                    "answer": "\n".join(t["transcript_text"] for t in turns),
                    "evidence": None,
                    "feedback": estimate.get("summary_advice") if uses_text_dimensions else None,
                    "score": estimate.get("overall", {}).get("mid") if uses_text_dimensions else None,
                    "source_citations": _course_citations(conn, space_id),
                }
    else:
        listening = _listening_source(conn, space_id, source_id, focus)
        if listening is not None:
            listening["source_citations"] = _course_citations(conn, space_id)
            return listening
    raise ResourceNotFoundError("Practice evidence was not found.", code="specialty_followup_source_missing")


def list_due_followups(repository: SQLiteRepository, *, today: date | None = None) -> list[dict[str, Any]]:
    with repository.connection() as conn:
        rows = conn.execute(
            """SELECT * FROM specialty_followups WHERE due_on <= ? AND second_json IS NULL
               ORDER BY due_on, created_at, id LIMIT 30""",
            ((today or local_today()).isoformat(),),
        ).fetchall()
    return [_hydrate(row) for row in rows]


def list_completed_followups(repository: SQLiteRepository, space_id: str) -> list[dict[str, Any]]:
    with repository.connection() as conn:
        require_course(conn, space_id)
        rows = conn.execute(
            """SELECT id, space_id AS course_id, kind, due_on, json_extract(first_json, '$.title') AS title
               FROM specialty_followups WHERE space_id=? AND second_json IS NOT NULL
               ORDER BY due_on DESC, created_at DESC, id DESC LIMIT 30""",
            (space_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def get_followup(repository: SQLiteRepository, space_id: str, task_id: str) -> dict[str, Any]:
    with repository.connection() as conn:
        row = conn.execute(
            "SELECT * FROM specialty_followups WHERE space_id=? AND id=?", (space_id, task_id),
        ).fetchone()
    if row is None:
        raise ResourceNotFoundError("Practice task was not found.", code="specialty_followup_missing")
    return _hydrate(row)


def schedule_followup(
    repository: SQLiteRepository,
    space_id: str,
    kind: FollowupKind,
    source_id: str,
    focus: str,
    *,
    today: date | None = None,
    delay_days: int = 1,
) -> dict[str, Any]:
    clamped_days = max(1, min(30, int(delay_days)))
    with repository.connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        require_course(conn, space_id)
        first = _source(conn, space_id, kind, source_id, focus)
        conn.execute(
            """INSERT INTO specialty_followups (id, space_id, kind, source_id, focus_key, due_on, first_json, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(space_id, kind, source_id, focus_key) DO NOTHING""",
            (str(uuid4()), space_id, kind, source_id, focus, ((today or local_today()) + timedelta(days=clamped_days)).isoformat(),
             json.dumps(first, ensure_ascii=False), now_iso()),
        )
        row = conn.execute(
            "SELECT * FROM specialty_followups WHERE space_id=? AND kind=? AND source_id=? AND focus_key=?",
            (space_id, kind, source_id, focus),
        ).fetchone()
    return _hydrate(row)


def complete_followup(
    repository: SQLiteRepository, space_id: str, task_id: str, attempt_id: str,
) -> dict[str, Any]:
    task = get_followup(repository, space_id, task_id)
    if task["second"] is not None:
        return task
    kind, original_id, focus = task["kind"], task["source_id"], task["focus_key"]
    with repository.connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        is_new_audio_retest = False
        if kind == "rubric_grading":
            row = conn.execute(
                "SELECT revision_of_id FROM essay_reviews WHERE space_id=? AND id=?", (space_id, attempt_id),
            ).fetchone()
            valid = row is not None and row["revision_of_id"] == original_id
        elif kind == "oral_exam":
            row = conn.execute(
                "SELECT parts_json FROM oral_exam_sessions WHERE space_id=? AND id=?", (space_id, attempt_id),
            ).fetchone()
            parts = json.loads(row["parts_json"]) if row is not None else None
            valid = isinstance(parts, dict) and parts.get("meta", {}).get("repeat_of_session_id") == original_id
        else:
            if attempt_id == original_id:
                valid = True
            else:
                row = conn.execute(
                    "SELECT id FROM listening_drills WHERE space_id=? AND id=?", (space_id, attempt_id),
                ).fetchone()
                valid = row is not None
                is_new_audio_retest = valid
        if not valid:
            raise CodedValueError("specialty_followup_attempt_mismatch", "The attempt does not match this task.")
        if kind == "listening_drill" and is_new_audio_retest:
            second = _listening_source(conn, space_id, attempt_id, focus, fallback_latest=True)
            if second is None:
                raise CodedValueError(
                    "specialty_followup_attempt_missing",
                    "Submit a dictation answer on the new audio before completing this task.",
                )
            second["is_new_audio"] = True
        else:
            second = _source(conn, space_id, kind, attempt_id, focus)
        if kind == "listening_drill" and second["checked_at"] <= task["first"]["checked_at"]:
            raise CodedValueError("specialty_followup_attempt_missing", "Submit another answer before completing this task.")
        second["attempt_id"] = attempt_id
        conn.execute(
            """UPDATE specialty_followups SET second_json=?
               WHERE id=? AND space_id=? AND second_json IS NULL""",
            (json.dumps(second, ensure_ascii=False), task_id, space_id),
        )
    return get_followup(repository, space_id, task_id)
