"""Family/group cooperative learning goals CRUD and progress updates (G6)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel

from app.core.errors import CodedValueError, ResourceNotFoundError

CoopGoalStatus = Literal["active", "completed"]


class CoopGoalRecord(BaseModel):
    id: str
    space_id: str | None
    title: str
    target_count: int
    current_count: int
    status: CoopGoalStatus
    progress_ratio: float
    created_at: str
    updated_at: str


def _row_to_goal(row) -> CoopGoalRecord:
    target = max(1, int(row["target_count"]))
    current = max(0, int(row["current_count"]))
    status: CoopGoalStatus = "completed" if row["status"] == "completed" or current >= target else "active"
    return CoopGoalRecord(
        id=row["id"],
        space_id=row["space_id"],
        title=row["title"],
        target_count=target,
        current_count=current,
        status=status,
        progress_ratio=round(min(1.0, current / target), 4),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def create_coop_goal(
    repository,
    *,
    title: str,
    target_count: int,
    space_id: str | None = None,
) -> CoopGoalRecord:
    cleaned_title = title.strip()
    if not cleaned_title or len(cleaned_title) > 100:
        raise CodedValueError("invalid_coop_goal", "Co-op goal title must be between 1 and 100 characters.")
    if target_count < 1 or target_count > 10_000:
        raise CodedValueError("invalid_coop_goal", "Co-op goal target must be between 1 and 10000.")

    goal_id = str(uuid4())
    now = datetime.now(timezone.utc).isoformat()
    with repository.connection() as conn:
        if space_id is not None:
            space = conn.execute("SELECT id FROM study_spaces WHERE id = ?", (space_id,)).fetchone()
            if space is None:
                raise ResourceNotFoundError("Course not found.", code="course_not_found")
        conn.execute(
            """INSERT INTO coop_goals
               (id, space_id, title, target_count, current_count, status, created_at, updated_at)
               VALUES (?, ?, ?, ?, 0, 'active', ?, ?)""",
            (goal_id, space_id, cleaned_title, int(target_count), now, now),
        )
        row = conn.execute("SELECT * FROM coop_goals WHERE id = ?", (goal_id,)).fetchone()
    return _row_to_goal(row)


def list_coop_goals(
    repository,
    *,
    space_id: str | None = None,
    status: CoopGoalStatus | None = None,
) -> list[CoopGoalRecord]:
    clauses: list[str] = []
    params: list[object] = []
    if space_id is not None:
        clauses.append("space_id = ?")
        params.append(space_id)
    if status is not None:
        clauses.append("status = ?")
        params.append(status)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with repository.connection() as conn:
        rows = conn.execute(
            f"SELECT * FROM coop_goals {where} ORDER BY created_at DESC",
            tuple(params),
        ).fetchall()
    return [_row_to_goal(row) for row in rows]


def increment_coop_goal(repository, *, goal_id: str, delta: int = 1) -> CoopGoalRecord:
    if delta < 1 or delta > 500:
        raise CodedValueError("invalid_coop_delta", "Co-op progress increment must be between 1 and 500.")
    now = datetime.now(timezone.utc).isoformat()
    with repository.connection() as conn:
        row = conn.execute("SELECT * FROM coop_goals WHERE id = ?", (goal_id,)).fetchone()
        if row is None:
            raise ResourceNotFoundError("Co-op goal not found.", code="coop_goal_not_found")
        new_count = int(row["current_count"]) + int(delta)
        new_status = "completed" if new_count >= int(row["target_count"]) else "active"
        conn.execute(
            "UPDATE coop_goals SET current_count = ?, status = ?, updated_at = ? WHERE id = ?",
            (new_count, new_status, now, goal_id),
        )
        updated = conn.execute("SELECT * FROM coop_goals WHERE id = ?", (goal_id,)).fetchone()
    return _row_to_goal(updated)


def delete_coop_goal(repository, *, goal_id: str) -> None:
    with repository.connection() as conn:
        cursor = conn.execute("DELETE FROM coop_goals WHERE id = ?", (goal_id,))
    if cursor.rowcount == 0:
        raise ResourceNotFoundError("Co-op goal not found.", code="coop_goal_not_found")
