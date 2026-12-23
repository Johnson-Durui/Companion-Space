from __future__ import annotations

import sqlite3

from app.learning.evidence import record_evidence
from app.repositories.mixins.common import utcnow

OBJECTIVE_TYPES = frozenset({"choice", "multi", "numeric", "short"})
_SOURCE = {"check": "lesson_check", "prereq": "backfill", "verify_skip": "skip_verify"}


def record_answer(conn: sqlite3.Connection, space_id: str, lesson_id: str, observation: dict) -> None:
    item = observation["item"]
    point_id, item_id = item["kp_id"], item["bank_id"]
    # The plan pinned the verified item before any later course analysis replaced the live bank.
    if not conn.execute(
        """SELECT 1 FROM lessons
           JOIN lesson_plans ON lesson_plans.id = lessons.lesson_plan_id AND lesson_plans.space_id = lessons.space_id
           JOIN json_each(lesson_plans.plan_json, '$.items') AS item
           WHERE lessons.id = ? AND lessons.space_id = ?
             AND item.value ->> '$.bank_id' = ? AND item.value ->> '$.kp_id' = ?
             AND item.value ->> '$.verify.status' = 'verified'""",
        (lesson_id, space_id, item_id, point_id),
    ).fetchone():
        raise ValueError("Evidence must reference a verified item from the saved lesson plan")
    seen = conn.execute(
        "SELECT 1 FROM evidence WHERE space_id = ? AND lesson_id = ? AND item_ref = ?",
        (space_id, lesson_id, item_id),
    ).fetchone()
    kind, verdict = item["type"], observation["verdict"]
    record_evidence(
        conn, space_id, point_id, item_ref=item_id, source=_SOURCE.get(observation["purpose"], observation["purpose"]),
        verdict=verdict, item_type=kind, n_options=len(item.get("options") or []) or None,
        hint_level=observation["hint_level"], 
        judged_by=observation.get("judged_by") or ("exact" if kind in OBJECTIVE_TYPES else "model"),
        retry=bool(seen), via=observation["via"], lesson_id=lesson_id, taught=True,
        detail=observation.get("detail"), now=utcnow(),
    )
    approach = observation.get("approach_kind")
    if approach:
        conn.execute(
            """INSERT INTO approach_stats(kind, n, success) VALUES (?, 1, ?)
               ON CONFLICT(kind) DO UPDATE SET n = n + 1, success = success + excluded.success""",
            (approach, int(verdict == "correct")),
        )
