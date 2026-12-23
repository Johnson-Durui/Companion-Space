"""What an answer says about a topic is written down here, for every part of the app that marks answers."""

from __future__ import annotations

import asyncio
import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Literal
from uuid import uuid4

from app.core.days import day_span, local_day
from app.learning.answer_marking import grade_answer
from app.learning.mastery import (
    INITIAL_PRIORS,
    MAX_PROBABILITY,
    MIN_PROBABILITY,
    Evidence,
    EvidenceSource,
    ItemType,
    JudgedBy,
    MasteryStatus,
    Verdict,
    classify_mastery,
    initial_mastery_probability,
    update_mastery_probability,
)
from app.repositories.question_bank import ANSWERABLE


@dataclass(frozen=True, slots=True)
class MasteryChange:
    before: float
    after: float
    status_before: str
    status: MasteryStatus | None


def option_count(item: dict[str, Any]) -> int | None:
    """How many options a guess chooses from; only a choice question has them."""
    return len(item.get("options") or []) or None if item.get("type") == "choice" else None


def stored_item(repository, space_id: str, item_id: str) -> dict[str, Any] | None:
    """A question from the bank whose answer can be relied on, ready to be marked."""
    with repository.connection() as conn:
        row = conn.execute(
            f"SELECT id, kp_id, type, item_json FROM item_bank WHERE id = ? AND space_id = ? AND {ANSWERABLE}",
            (item_id, space_id),
        ).fetchone()
    if row is None:
        return None
    return {
        **json.loads(row["item_json"]), "id": row["id"], "kp_id": row["kp_id"], "type": row["type"],
        "verify": {"status": "verified"},
    }


async def mark_stored(
    repository, gateway, space_id: str, item_id: str, answer: object, *, dont_know: bool = False,
) -> dict[str, Any] | None:
    """Mark a single answer to a question of the bank, with the model's help where a rule cannot decide."""
    item = await asyncio.to_thread(stored_item, repository, space_id, item_id)
    return None if item is None else await grade_answer(gateway, item, answer, dont_know=dont_know)


def mastery_before(conn: sqlite3.Connection, space_id: str, kp_id: str) -> tuple[sqlite3.Row | None, float]:
    current = conn.execute(
        "SELECT * FROM kp_mastery WHERE space_id = ? AND kp_id = ?", (space_id, kp_id),
    ).fetchone()
    if current is not None:
        return current, min(MAX_PROBABILITY, max(MIN_PROBABILITY, float(current["p"])))
    enrollment = conn.execute(
        "SELECT enrollment_json FROM course_enrollment WHERE space_id = ?", (space_id,),
    ).fetchone()
    level = (json.loads(enrollment["enrollment_json"] or "{}") if enrollment else {}).get("self_level")
    return None, initial_mastery_probability(level if level in INITIAL_PRIORS else "never")


def record_evidence(
    conn: sqlite3.Connection,
    space_id: str,
    kp_id: str,
    *,
    item_ref: str,
    source: EvidenceSource,
    verdict: Verdict | Literal["unjudged"],
    item_type: ItemType,
    now: datetime,
    n_options: int | None = None,
    hint_level: int = 0,
    judged_by: JudgedBy = "exact",
    retry: bool = False,
    via: str = "control",
    lesson_id: str | None = None,
    taught: bool = False,
    objective: bool = True,
    detail: dict[str, Any] | None = None,
) -> MasteryChange:
    """Store one marked answer and what it changes in the student's mastery of the topic.

    The answer proves something only if it came without help: no hint, and not a second try at a
    question whose solution was on the screen earlier the same day.
    """
    if verdict == "unjudged":  # nobody knows whether it was right, but now the solution has been seen
        verdict, detail = "revealed", {**(detail or {}), "unjudged": True}
    current, before = mastery_before(conn, space_id, kp_id)
    day = local_day(now).isoformat()
    retry = retry or conn.execute(
        "SELECT 1 FROM evidence WHERE space_id = ? AND item_ref = ? AND created_at >= ? AND created_at < ? LIMIT 1",
        (space_id, item_ref, *day_span(local_day(now))),
    ).fetchone() is not None
    after = update_mastery_probability(
        before, Evidence(source, verdict, hint_level, item_type, judged_by, n_options, retry),
    )
    clean = verdict == "correct" and hint_level == 0 and not retry
    known_item = clean and conn.execute(
        """SELECT 1 FROM evidence WHERE space_id = ? AND item_ref = ? AND verdict = 'correct'
           AND hint_level = 0 AND retry = 0 LIMIT 1""",
        (space_id, item_ref),
    ).fetchone()
    last_day = current["last_clean_day"] if current else None
    count = (current["evidence_count"] if current else 0) + 1
    clean_count = (current["clean_correct_count"] if current else 0) + int(clean and not known_item)
    clean_days = (current["clean_days"] if current else 0) + int(clean and last_day != day)
    proven = bool(current and current["objective_clean"]) or (clean and objective and judged_by == "exact")
    status = classify_mastery(
        after, evidence_count=count, taught=taught or bool(current and current["taught_at"]),
        clean_correct_count=clean_count, clean_days=clean_days, objective_clean=proven,
    )
    stamp = now.astimezone(timezone.utc).isoformat()
    conn.execute(
        """INSERT INTO evidence(id, space_id, kp_id, lesson_id, item_ref, source, verdict, hint_level, item_type,
           n_options, judged_by, via, retry, p_before, p_after, detail_json, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (str(uuid4()), space_id, kp_id, lesson_id, item_ref, source, verdict, hint_level, item_type, n_options,
         judged_by, via, int(retry), before, after, json.dumps(detail or {}, ensure_ascii=False), stamp),
    )
    conn.execute(
        """INSERT INTO kp_mastery(space_id, kp_id, p, status, evidence_count, clean_correct_count,
           clean_days, last_clean_day, objective_clean, inferred, last_evidence_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?) ON CONFLICT(space_id, kp_id) DO UPDATE SET
           p=excluded.p, status=excluded.status, evidence_count=excluded.evidence_count,
           clean_correct_count=excluded.clean_correct_count, clean_days=excluded.clean_days,
           last_clean_day=excluded.last_clean_day, objective_clean=excluded.objective_clean,
           inferred=0, last_evidence_at=excluded.last_evidence_at""",
        (space_id, kp_id, after, status, count, clean_count, clean_days, day if clean else last_day,
         int(proven), stamp),
    )
    status_before = current["status"] if current and current["status"] else "unseen"
    return MasteryChange(before, after, status_before, status)
