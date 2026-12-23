"""Keep what a learner wrongly believed until they show, on another day, that it is gone."""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping
from datetime import timedelta
from typing import Any
from uuid import uuid4

from app.repositories.mixins.common import utcnow

# A right answer minutes after the explanation shows that it was heard. One on another day shows that it stayed.
_SETTLES_AFTER = timedelta(hours=12)
_LONGEST = 200


def note_answer(conn: sqlite3.Connection, space_id: str, observation: Mapping[str, Any]) -> None:
    """Record the belief behind a wrong answer, or settle older ones after a clean right answer.

    ``observation`` is what ``record_answer`` receives; both run in the same transaction.
    """
    kp_id = observation["item"]["kp_id"]
    now = utcnow()
    verdict = observation["verdict"]
    if verdict == "correct" and not observation.get("hint_level"):
        conn.execute(
            """UPDATE misconceptions SET resolved_at = ?
               WHERE space_id = ? AND kp_id = ? AND resolved_at IS NULL AND last_seen_at < ?""",
            (now.isoformat(), space_id, kp_id, (now - _SETTLES_AFTER).isoformat()),
        )
        return
    detail = observation.get("detail") or {}
    belief = " ".join(str(detail.get("misconception") or detail.get("gap") or "").split())[:_LONGEST]
    if verdict not in {"incorrect", "partial"} or not belief:
        return
    seen = conn.execute(
        """UPDATE misconceptions SET count = count + 1, last_seen_at = ?, resolved_at = NULL
           WHERE space_id = ? AND kp_id = ? AND text = ?""",
        (now.isoformat(), space_id, kp_id, belief),
    )
    if not seen.rowcount:
        conn.execute(
            """INSERT INTO misconceptions(id, space_id, kp_id, text, count, first_seen_at, last_seen_at)
               VALUES (?, ?, ?, ?, 1, ?, ?)""",
            (str(uuid4()), space_id, kp_id, belief, now.isoformat(), now.isoformat()),
        )


def open_misconceptions(conn: sqlite3.Connection, space_id: str, kp_id: str, *, limit: int = 3) -> list[str]:
    """What this learner still believed the last time this point came up, the most recent first."""
    return [
        str(row["text"]) for row in conn.execute(
            """SELECT text FROM misconceptions WHERE space_id = ? AND kp_id = ? AND resolved_at IS NULL
               ORDER BY last_seen_at DESC, count DESC LIMIT ?""",
            (space_id, kp_id, limit),
        )
    ]
