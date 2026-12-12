from __future__ import annotations

import json
import sqlite3
from contextlib import nullcontext
from typing import Any

from app.repositories.mixins.common import utcnow

MINIGAME_SESSIONS_DDL: tuple[str, ...] = (
    """CREATE TABLE IF NOT EXISTS minigame_sessions (
        id TEXT PRIMARY KEY,
        space_id TEXT NOT NULL REFERENCES study_spaces(id) ON DELETE CASCADE,
        lesson_id TEXT REFERENCES lessons(id) ON DELETE SET NULL,
        kp_id TEXT NOT NULL REFERENCES knowledge_points(id) ON DELETE CASCADE,
        deck_id TEXT,
        slide_no INTEGER,
        mechanic TEXT NOT NULL,
        verify_status TEXT NOT NULL CHECK(verify_status IN ('verified','unverified')),
        public_spec_json TEXT NOT NULL,
        private_ref_json TEXT NOT NULL,
        state_json TEXT NOT NULL DEFAULT '{}',
        status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active','completed','abandoned')),
        score INTEGER NOT NULL DEFAULT 0,
        max_score INTEGER NOT NULL DEFAULT 100,
        combo_max INTEGER NOT NULL DEFAULT 0,
        verdict TEXT,
        created_at TEXT NOT NULL,
        completed_at TEXT
    )""",
    """CREATE INDEX IF NOT EXISTS idx_minigame_sessions_space_lesson
        ON minigame_sessions(space_id, lesson_id, created_at)""",
)


def ensure_minigame_table(conn: sqlite3.Connection) -> None:
    """Ensure minigame_sessions exists (safe idempotent guard before v16 migration lands)."""
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'minigame_sessions'",
    ).fetchone()
    if row is not None:
        return
    for statement in MINIGAME_SESSIONS_DDL:
        conn.execute(statement)


def _encode_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


def _decode_minigame_row(row: sqlite3.Row) -> dict[str, Any]:
    raw = dict(row)
    raw["public_spec"] = json.loads(raw.pop("public_spec_json") or "{}")
    raw["private_ref"] = json.loads(raw.pop("private_ref_json") or "{}")
    raw["state"] = json.loads(raw.pop("state_json") or "{}")
    return raw


def save_minigame_session(
    repository: Any,
    *,
    game_id: str,
    space_id: str,
    kp_id: str,
    mechanic: str,
    verify_status: str,
    public_spec: dict[str, Any],
    private_ref: dict[str, Any],
    lesson_id: str | None = None,
    deck_id: str | None = None,
    slide_no: int | None = None,
    state: dict[str, Any] | None = None,
    max_score: int = 100,
) -> dict[str, Any]:
    if verify_status != "verified":
        raise ValueError("Only verified mini-game sessions may be saved for student play.")
    now = utcnow().isoformat()
    initial_state = state if state is not None else {}
    with repository.connection() as conn:
        ensure_minigame_table(conn)
        conn.execute(
            """INSERT INTO minigame_sessions (
                   id, space_id, lesson_id, kp_id, deck_id, slide_no,
                   mechanic, verify_status, public_spec_json, private_ref_json,
                   state_json, status, score, max_score, combo_max, verdict,
                   created_at, completed_at
               ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', 0, ?, 0, NULL, ?, NULL)""",
            (
                game_id,
                space_id,
                lesson_id,
                kp_id,
                deck_id,
                slide_no,
                mechanic,
                verify_status,
                _encode_json(public_spec),
                _encode_json(private_ref),
                _encode_json(initial_state),
                int(max_score),
                now,
            ),
        )
        row = conn.execute(
            "SELECT * FROM minigame_sessions WHERE space_id = ? AND id = ?",
            (space_id, game_id),
        ).fetchone()
    if row is None:
        raise RuntimeError("Failed to persist mini-game session.")
    return _decode_minigame_row(row)


def locate_minigame_space(repository: Any, game_id: str) -> str | None:
    with repository.connection() as conn:
        ensure_minigame_table(conn)
        row = conn.execute(
            "SELECT space_id FROM minigame_sessions WHERE id = ?",
            (game_id,),
        ).fetchone()
        return str(row["space_id"]) if row is not None else None


def load_minigame_session(
    repository: Any,
    space_id: str,
    game_id: str,
    *,
    transaction: sqlite3.Connection | None = None,
) -> dict[str, Any] | None:
    with (repository.connection() if transaction is None else nullcontext(transaction)) as conn:
        ensure_minigame_table(conn)
        row = conn.execute(
            "SELECT * FROM minigame_sessions WHERE space_id = ? AND id = ?",
            (space_id, game_id),
        ).fetchone()
    return _decode_minigame_row(row) if row is not None else None


def list_minigames_for_lesson(repository: Any, space_id: str, lesson_id: str) -> list[dict[str, Any]]:
    with repository.connection() as conn:
        ensure_minigame_table(conn)
        rows = conn.execute(
            """SELECT * FROM minigame_sessions
               WHERE space_id = ? AND lesson_id = ?
               ORDER BY created_at ASC, rowid ASC""",
            (space_id, lesson_id),
        ).fetchall()
    return [_decode_minigame_row(row) for row in rows]


def persist_minigame_update(
    repository: Any,
    space_id: str,
    game_id: str,
    *,
    state: dict[str, Any],
    status: str,
    score: int,
    max_score: int,
    combo_max: int,
    verdict: str | None,
    completed_at: str | None = None,
    transaction: sqlite3.Connection | None = None,
) -> dict[str, Any] | None:
    with (repository.connection() if transaction is None else nullcontext(transaction)) as conn:
        ensure_minigame_table(conn)
        conn.execute(
            """UPDATE minigame_sessions
               SET state_json = ?, status = ?, score = ?, max_score = ?,
                   combo_max = ?, verdict = ?, completed_at = COALESCE(?, completed_at)
               WHERE space_id = ? AND id = ?""",
            (
                _encode_json(state),
                status,
                int(score),
                int(max_score),
                int(combo_max),
                verdict,
                completed_at,
                space_id,
                game_id,
            ),
        )
        row = conn.execute(
            "SELECT * FROM minigame_sessions WHERE space_id = ? AND id = ?",
            (space_id, game_id),
        ).fetchone()
    return _decode_minigame_row(row) if row is not None else None


class MinigamesMixin:
    """Persistence helpers for course-isolated interactive classroom mini-game sessions."""

    def create_minigame_session(self, **kwargs: Any) -> dict[str, Any]:
        return save_minigame_session(self, **kwargs)

    def minigame_course(self, game_id: str) -> str | None:
        return locate_minigame_space(self, game_id)

    def get_minigame_session(self, space_id: str, game_id: str) -> dict[str, Any] | None:
        return load_minigame_session(self, space_id, game_id)

    def list_lesson_minigames(self, space_id: str, lesson_id: str) -> list[dict[str, Any]]:
        return list_minigames_for_lesson(self, space_id, lesson_id)

    def update_minigame_session(
        self, space_id: str, game_id: str, **kwargs: Any,
    ) -> dict[str, Any] | None:
        return persist_minigame_update(self, space_id, game_id, **kwargs)
