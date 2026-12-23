"""A wrong belief is written down when it shows, and goes only after a right answer on another day."""
from __future__ import annotations

import json
from datetime import timedelta

import pytest

from app.repositories.mixins.common import utcnow
from app.services.repository import SQLiteRepository
from app.teaching import misconceptions
from app.teaching.misconceptions import note_answer, open_misconceptions
from test_teaching_storage import _seed_plan

BELIEF = "以为铅笔在水里真的弯了"
ITEM = {
    "bank_id": "bank-1", "kp_id": "kp1", "type": "choice", "stem": "水里的铅笔", "answer": "A",
    "options": [{"key": "A", "text": "光转了弯"}, {"key": "B", "text": "铅笔弯了"}],
    "distractors": {"B": {"text": BELIEF}}, "keypoints": [0], "verify": {"status": "verified"},
}


@pytest.fixture
def repository(isolated_settings):
    return SQLiteRepository(isolated_settings)


def _course(conn, space_id: str) -> None:
    now = utcnow().isoformat()
    conn.execute(
        "INSERT INTO study_spaces(id, name, topic, goal, created_at, updated_at) VALUES (?, 'C', '', '', ?, ?)",
        (space_id, now, now),
    )


def _rows(conn, space_id: str = "course") -> list[dict]:
    return [dict(row) for row in conn.execute(
        "SELECT kp_id, text, count, resolved_at FROM misconceptions WHERE space_id = ? ORDER BY rowid", (space_id,),
    )]


def _answer(verdict: str, *, gap: str = "", hint_level: int = 0, kp_id: str = "kp1") -> dict:
    return {"item": {**ITEM, "kp_id": kp_id}, "verdict": verdict, "hint_level": hint_level, "detail": {"gap": gap}}


def test_the_same_belief_is_counted_and_not_listed_twice(repository):
    with repository.connection() as conn:
        _course(conn, "course")
        note_answer(conn, "course", _answer("incorrect", gap=BELIEF))
        note_answer(conn, "course", _answer("incorrect", gap=f" {BELIEF}\n"))
        note_answer(conn, "course", _answer("dont_know", gap=BELIEF))
        note_answer(conn, "course", _answer("incorrect"))

        assert _rows(conn) == [{"kp_id": "kp1", "text": BELIEF, "count": 2, "resolved_at": None}]


def test_a_right_answer_minutes_later_keeps_the_belief_open_and_one_the_next_day_settles_it(repository, monkeypatch):
    today = utcnow()
    with repository.connection() as conn:
        _course(conn, "course")
        note_answer(conn, "course", _answer("incorrect", gap=BELIEF))
        note_answer(conn, "course", _answer("correct"))
        assert open_misconceptions(conn, "course", "kp1") == [BELIEF]

        monkeypatch.setattr(misconceptions, "utcnow", lambda: today + timedelta(days=1))
        note_answer(conn, "course", _answer("correct", hint_level=1))
        assert open_misconceptions(conn, "course", "kp1") == [BELIEF]

        note_answer(conn, "course", _answer("correct"))
        assert open_misconceptions(conn, "course", "kp1") == []

        note_answer(conn, "course", _answer("incorrect", gap=BELIEF))
        assert _rows(conn) == [{"kp_id": "kp1", "text": BELIEF, "count": 2, "resolved_at": None}]


def test_beliefs_stay_with_their_course_and_their_point(repository, monkeypatch):
    with repository.connection() as conn:
        for space_id in ("course", "other"):
            _course(conn, space_id)
            note_answer(conn, space_id, _answer("incorrect", gap=BELIEF))
        note_answer(conn, "course", _answer("incorrect", gap="另一处", kp_id="kp2"))
        later = utcnow() + timedelta(days=2)
        monkeypatch.setattr(misconceptions, "utcnow", lambda: later)

        note_answer(conn, "course", _answer("correct"))

        assert open_misconceptions(conn, "course", "kp1") == []
        assert open_misconceptions(conn, "course", "kp2") == ["另一处"]
        assert open_misconceptions(conn, "other", "kp1") == [BELIEF]


def test_a_wrong_answer_in_a_lesson_is_remembered_with_its_belief(repository):
    now = utcnow().isoformat()
    with repository.connection() as conn:
        _seed_plan(conn, "course", "plan-item")
        conn.execute(
            """INSERT INTO knowledge_points(id, space_id, name, norm_name, kind, summary, importance,
                                            difficulty, ord, created_at, updated_at)
               VALUES ('kp1', 'course', '折射', '折射', 'concept', '光在水面转弯', 'core', 1, 1, ?, ?)""", (now, now),
        )
        conn.execute(
            """INSERT INTO item_bank(id, space_id, kp_id, origin, purpose, type, item_json, verify_status, created_at)
               VALUES ('bank-1', 'course', 'kp1', 'generated', 'check', 'choice', ?, 'verified', ?)""",
            (json.dumps(ITEM, ensure_ascii=False), now),
        )
    repository.save_lesson_plan("course", "plan-item", plan={"segments": [], "items": {"q1": ITEM}})
    lesson = repository.create_or_resume_lesson("course", "plan-item", state={"stage": "teaching"})

    repository.append_lesson_events(
        "course", lesson["id"], gen=1, state={"stage": "teaching"}, board={}, status="active",
        events=[{"type": "judge", "data": {"item_id": "q1", "verdict": "incorrect"}, "t_ms": 1}],
        observation={
            "item": ITEM, "item_id": "q1", "purpose": "check", "verdict": "incorrect", "hint_level": 0, "via": "text",
            "detail": {"value": "B", "gap": BELIEF},
        },
    )

    with repository.connection() as conn:
        assert open_misconceptions(conn, "course", "kp1") == [BELIEF]
