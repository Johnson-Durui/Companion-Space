"""Mastery needs two days on which the student really knew it, and what was learned comes back later."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from app.analysis.course_data import CourseData
from app.analysis.models import CourseInput
from app.learning import practice
from app.learning.review import answer_item
from app.services.repository import SQLiteRepository

NOON = datetime(2026, 11, 17, 4, tzinfo=timezone.utc)


@pytest.fixture
def course(isolated_settings):
    repository = SQLiteRepository(isolated_settings)
    course_id = CourseData(repository).create_course(CourseInput(name="Days")).id
    repository.upsert_course_enrollment(course_id, {"self_level": "strong"})
    stamp = NOON.isoformat()
    with repository.connection() as conn:
        conn.execute(
            """INSERT INTO knowledge_points(id,space_id,name,norm_name,kind,summary,importance,difficulty,ord,created_at,updated_at)
               VALUES ('kp',?,'Topic','topic','skill','','core',1,1,?,?)""", (course_id, stamp, stamp),
        )
        for name in ("one", "two"):
            item = {"stem": name, "options": {"A": "3", "B": "4", "C": "5", "D": "6"}, "answer": "B", "verify": {"status": "verified"}}
            conn.execute(
                """INSERT INTO item_bank(id,space_id,kp_id,origin,purpose,type,item_json,verify_status,created_at)
                   VALUES (?,?,'kp','generated','practice','choice',?,'verified',?)""", (name, course_id, json.dumps(item), stamp),
            )
            conn.execute(
                """INSERT INTO review_cards(id,space_id,kp_id,kind,front,back,item_ref,due_at,state,created_at,updated_at)
                   VALUES (?,?,'kp','item',?,'B',?,?,'pending',?,?)""", (f"card-{name}", course_id, name, name, stamp, stamp, stamp),
            )
    return repository, course_id


def _mastery(repository):
    with repository.connection() as conn:
        return dict(conn.execute("SELECT status, clean_correct_count, clean_days FROM kp_mastery").fetchone())


def test_two_questions_on_one_day_are_one_day(course):
    repository, _ = course
    answer_item(repository, "card-one", "B", now=NOON)
    answer_item(repository, "card-two", "B", now=NOON + timedelta(minutes=10))
    assert _mastery(repository) == {"status": "shaky", "clean_correct_count": 2, "clean_days": 1}
    answer_item(repository, "card-one", "B", now=NOON + timedelta(days=2))
    assert _mastery(repository) == {"status": "mastered", "clean_correct_count": 2, "clean_days": 2}


def test_an_answer_given_right_after_the_solution_proves_nothing(course):
    repository, _ = course
    wrong = answer_item(repository, "card-one", "A", now=NOON)
    again = answer_item(repository, "card-one", "B", now=NOON + timedelta(minutes=1))
    assert again["verdict"] == "correct"
    assert again["mastery"]["probability"] == wrong["mastery"]["probability"]
    assert _mastery(repository)["clean_days"] == 0
    answer_item(repository, "card-one", "B", now=NOON + timedelta(days=1))
    assert _mastery(repository)["clean_days"] == 1


def test_a_learned_mistake_leaves_the_book_but_comes_back_after_a_long_gap(course):
    repository, course_id = course
    answer_item(repository, "card-one", "A", now=NOON)
    assert [card["id"] for card in repository.mistake_cards(course_id)] == ["card-one"]
    first = answer_item(repository, "card-one", "B", now=NOON + timedelta(days=1))
    assert first["state"] == "active"
    second = answer_item(repository, "card-one", "B", now=NOON + timedelta(days=5))
    assert second["state"] == "archived"
    assert repository.mistake_cards(course_id) == []

    due = datetime.fromisoformat(second["due_at"])
    assert due > NOON + timedelta(days=12)  # a long gap, but not for ever
    before = repository.due_review_cards(course_id, due_at=(due - timedelta(days=1)).isoformat())
    assert "card-one" not in [card["id"] for card in before]
    after = repository.due_review_cards(course_id, due_at=due.isoformat())
    assert "card-one" in [card["id"] for card in after]

    forgotten = answer_item(repository, "card-one", "A", now=due)
    assert forgotten["state"] == "active"
    assert [card["id"] for card in repository.mistake_cards(course_id)] == ["card-one"]


def test_a_wrong_answer_in_a_practice_brings_the_old_card_back_at_once(course):
    repository, course_id = course
    for day in (0, 1, 5):
        answer_item(repository, "card-one", "A" if day == 0 else "B", now=NOON + timedelta(days=day))
    later = NOON + timedelta(days=6)
    item = {"id": "one", "kp_id": "kp", "stem": "one", "answer": "B"}
    with repository.connection() as conn:
        practice._add_wrong_card(conn, course_id, item, later)
        cards = [tuple(row) for row in conn.execute("SELECT id, state, due_at FROM review_cards WHERE item_ref = 'one'")]
    assert cards == [("card-one", "active", later.isoformat())]
