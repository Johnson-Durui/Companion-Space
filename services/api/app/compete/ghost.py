"""Ghost race run persistence and exact timeline replay (G6)."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from app.core.errors import CodedValueError, ResourceNotFoundError


class GhostTimelineEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    item_id: str = Field(min_length=1, max_length=128)
    elapsed_ms: int = Field(ge=0, le=3_600_000)
    answer: str | list[str] | int | float | None = None
    is_correct: bool
    cumulative_ms: int | None = Field(default=None, ge=0)


class GhostRunRecord(BaseModel):
    id: str
    space_id: str
    item_set_key: str
    timeline: list[GhostTimelineEntry]
    total_ms: int
    correct_count: int
    total_count: int
    accuracy: float
    is_personal_best: bool
    created_at: str


class GhostReplayEvent(BaseModel):
    index: int
    item_id: str
    elapsed_ms: int
    offset_ms: int
    is_correct: bool
    cumulative_correct: int


class GhostReplay(BaseModel):
    source_run_id: str
    space_id: str
    item_set_key: str
    label: Literal["last_week", "personal_best", "selected", "challenge"]
    total_ms: int
    correct_count: int
    total_count: int
    is_personal_best: bool
    created_at: str
    events: list[GhostReplayEvent]


def _utcnow(value: datetime | None = None) -> datetime:
    current = value or datetime.now(timezone.utc)
    return current if current.tzinfo else current.replace(tzinfo=timezone.utc)


def _normalize_timeline(entries: list[GhostTimelineEntry]) -> tuple[list[GhostTimelineEntry], int]:
    if not entries:
        raise CodedValueError("ghost_timeline_empty", "Ghost run requires at least one timeline entry.")
    running = 0
    normalized: list[GhostTimelineEntry] = []
    for entry in entries:
        running += entry.elapsed_ms
        normalized.append(
            GhostTimelineEntry(
                item_id=entry.item_id,
                elapsed_ms=entry.elapsed_ms,
                answer=entry.answer,
                is_correct=entry.is_correct,
                cumulative_ms=running,
            )
        )
    return normalized, running


def _row_to_record(row) -> GhostRunRecord:
    raw_timeline = json.loads(row["timeline_json"] or "[]")
    timeline = [GhostTimelineEntry.model_validate(item) for item in raw_timeline]
    total_count = int(row["total_count"])
    correct_count = int(row["correct_count"])
    accuracy = round(correct_count / total_count, 4) if total_count > 0 else 0.0
    return GhostRunRecord(
        id=row["id"],
        space_id=row["space_id"],
        item_set_key=row["item_set_key"],
        timeline=timeline,
        total_ms=int(row["total_ms"]),
        correct_count=correct_count,
        total_count=total_count,
        accuracy=accuracy,
        is_personal_best=bool(row["is_personal_best"]),
        created_at=row["created_at"],
    )


def build_replay_events(timeline: list[GhostTimelineEntry]) -> list[GhostReplayEvent]:
    events: list[GhostReplayEvent] = []
    offset_ms = 0
    cumulative_correct = 0
    for index, entry in enumerate(timeline):
        offset_ms += entry.elapsed_ms
        if entry.is_correct:
            cumulative_correct += 1
        events.append(
            GhostReplayEvent(
                index=index,
                item_id=entry.item_id,
                elapsed_ms=entry.elapsed_ms,
                offset_ms=offset_ms,
                is_correct=entry.is_correct,
                cumulative_correct=cumulative_correct,
            )
        )
    return events


def record_ghost_run(
    repository,
    *,
    space_id: str,
    item_set_key: str,
    timeline: list[GhostTimelineEntry],
    total_ms: int | None = None,
    created_at: datetime | None = None,
) -> GhostRunRecord:
    cleaned_key = item_set_key.strip()
    if not cleaned_key:
        raise CodedValueError("invalid_item_set_key", "Item set key must be nonempty.")
    normalized, computed_total_ms = _normalize_timeline(timeline)
    resolved_total_ms = computed_total_ms if total_ms is None else max(computed_total_ms, int(total_ms))
    correct_count = sum(1 for entry in normalized if entry.is_correct)
    total_count = len(normalized)
    timestamp = _utcnow(created_at).isoformat()
    run_id = str(uuid4())

    with repository.connection() as conn:
        space = conn.execute("SELECT id FROM study_spaces WHERE id = ?", (space_id,)).fetchone()
        if space is None:
            raise ResourceNotFoundError("Course not found.", code="course_not_found")

        best_row = conn.execute(
            """SELECT id, correct_count, total_ms
               FROM ghost_runs
               WHERE space_id = ? AND item_set_key = ?
               ORDER BY correct_count DESC, total_ms ASC, created_at ASC
               LIMIT 1""",
            (space_id, cleaned_key),
        ).fetchone()
        is_pb = best_row is None or (correct_count, -resolved_total_ms) > (
            int(best_row["correct_count"]),
            -int(best_row["total_ms"]),
        )
        if is_pb:
            conn.execute(
                "UPDATE ghost_runs SET is_personal_best = 0 WHERE space_id = ? AND item_set_key = ?",
                (space_id, cleaned_key),
            )
        conn.execute(
            """INSERT INTO ghost_runs
               (id, space_id, item_set_key, timeline_json, total_ms, correct_count, total_count,
                is_personal_best, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                run_id,
                space_id,
                cleaned_key,
                json.dumps([entry.model_dump() for entry in normalized], ensure_ascii=False),
                resolved_total_ms,
                correct_count,
                total_count,
                1 if is_pb else 0,
                timestamp,
            ),
        )
        saved = conn.execute("SELECT * FROM ghost_runs WHERE id = ?", (run_id,)).fetchone()
    return _row_to_record(saved)


def list_ghost_runs(
    repository,
    *,
    space_id: str,
    item_set_key: str | None = None,
    limit: int = 50,
) -> list[GhostRunRecord]:
    capped_limit = max(1, min(200, int(limit)))
    with repository.connection() as conn:
        if item_set_key:
            rows = conn.execute(
                """SELECT * FROM ghost_runs
                   WHERE space_id = ? AND item_set_key = ?
                   ORDER BY created_at DESC LIMIT ?""",
                (space_id, item_set_key.strip(), capped_limit),
            ).fetchall()
        else:
            rows = conn.execute(
                """SELECT * FROM ghost_runs
                   WHERE space_id = ?
                   ORDER BY created_at DESC LIMIT ?""",
                (space_id, capped_limit),
            ).fetchall()
    return [_row_to_record(row) for row in rows]


def build_ghost_replay(
    repository,
    *,
    space_id: str,
    item_set_key: str,
    mode: Literal["last_week", "personal_best", "selected"] = "last_week",
    run_id: str | None = None,
    reference_time: datetime | None = None,
) -> GhostReplay:
    cleaned_key = item_set_key.strip()
    now = _utcnow(reference_time)
    week_ago = (now - timedelta(days=7)).isoformat()

    with repository.connection() as conn:
        row = None
        label: Literal["last_week", "personal_best", "selected"] = mode
        if mode == "selected" and run_id:
            row = conn.execute(
                "SELECT * FROM ghost_runs WHERE id = ? AND space_id = ?",
                (run_id, space_id),
            ).fetchone()
        elif mode == "personal_best":
            row = conn.execute(
                """SELECT * FROM ghost_runs
                   WHERE space_id = ? AND item_set_key = ?
                   ORDER BY is_personal_best DESC, correct_count DESC, total_ms ASC
                   LIMIT 1""",
                (space_id, cleaned_key),
            ).fetchone()
        else:
            row = conn.execute(
                """SELECT * FROM ghost_runs
                   WHERE space_id = ? AND item_set_key = ? AND created_at <= ?
                   ORDER BY created_at DESC
                   LIMIT 1""",
                (space_id, cleaned_key, week_ago),
            ).fetchone()
            if row is None:
                row = conn.execute(
                    """SELECT * FROM ghost_runs
                       WHERE space_id = ? AND item_set_key = ?
                       ORDER BY created_at ASC
                       LIMIT 1""",
                    (space_id, cleaned_key),
                ).fetchone()
                label = "last_week"

    if row is None:
        raise ResourceNotFoundError("No recorded ghost run available for replay.", code="ghost_run_not_found")
    record = _row_to_record(row)
    return GhostReplay(
        source_run_id=record.id,
        space_id=record.space_id,
        item_set_key=record.item_set_key,
        label=label,
        total_ms=record.total_ms,
        correct_count=record.correct_count,
        total_count=record.total_count,
        is_personal_best=record.is_personal_best,
        created_at=record.created_at,
        events=build_replay_events(record.timeline),
    )
