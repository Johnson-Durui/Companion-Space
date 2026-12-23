"""Mastery needs two days on which the student really knew it, and what was learned comes back later."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from app.analysis.course_data import CourseData
from app.analysis.models import CourseInput
from app.learning import practice
from app.learning.review import answer_item
from app.services.repository import SQLiteRepository
from app.teaching import page_desk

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


CHINA = timezone(timedelta(hours=8))


@pytest.fixture
def in_china(monkeypatch):
    from app.core import days

    monkeypatch.setattr(days, "ZONE", CHINA)
    return days


def _at(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 11, day, hour, minute, tzinfo=CHINA).astimezone(timezone.utc)


def test_a_day_begins_at_the_students_midnight(in_china):
    assert in_china.local_day(_at(17, 0, 5)).isoformat() == "2026-11-17"
    assert in_china.local_day(_at(17, 23, 59).isoformat()).isoformat() == "2026-11-17"
    assert in_china.local_day(datetime(2026, 11, 16, 16, 0)).isoformat() == "2026-11-17"  # stored without a zone: UTC
    assert in_china.day_span(in_china.local_day(_at(17, 12))) == ("2026-11-16T16:00:00+00:00", "2026-11-17T16:00:00+00:00")


def test_five_to_eight_and_five_past_eight_are_the_same_morning(course, in_china):
    repository, _ = course
    answer_item(repository, "card-one", "B", now=_at(17, 7, 55))
    answer_item(repository, "card-two", "B", now=_at(17, 8, 5))
    assert _mastery(repository)["clean_days"] == 1
    answer_item(repository, "card-one", "B", now=_at(18, 0, 5))  # after midnight, though still the same day in UTC
    assert _mastery(repository)["clean_days"] == 2


def _study(repository, course_id, moment):
    with repository.connection() as conn:
        conn.execute(
            """INSERT INTO evidence(id,space_id,kp_id,item_ref,source,verdict,hint_level,item_type,judged_by,via,retry,p_before,p_after,detail_json,created_at)
               VALUES (?,?,'kp',?,'practice','correct',0,'choice','exact','control',0,0.5,0.6,'{}',?)""",
            (moment.isoformat(), course_id, moment.isoformat(), moment.isoformat()),
        )


def test_four_days_in_a_row_are_a_streak_of_four(course, in_china, client, owner_token):
    repository, course_id = course
    today = in_china.today()
    for days_ago, hour in ((3, 20), (2, 7), (1, 20), (0, 0)):
        day = today - timedelta(days=days_ago)
        _study(repository, course_id, datetime(day.year, day.month, day.day, hour, 1, tzinfo=CHINA).astimezone(timezone.utc))
    headers = {"Authorization": f"Bearer {owner_token}"}
    week = client.get("/api/v2/learner/week-summary", headers=headers).json()
    assert week["streak_days"] == 4
    assert [day["active"] for day in week["days"]] == [False, False, False, True, True, True, True]
    trend = client.get(f"/api/v2/courses/{course_id}/progress", headers=headers).json()["trend"]
    assert [entry["day"] for entry in trend] == [(today - timedelta(days=ago)).isoformat() for ago in (3, 2, 1, 0)]


def test_the_reward_streak_follows_the_same_days(course, in_china):
    from app.supervision.rewards import award_xp, record_valid_study_session

    repository, _ = course
    streaks = [
        record_valid_study_session(repository, completed_lesson=True, now=moment)["daily_streak"]
        for moment in (_at(17, 20), _at(18, 7), _at(18, 21), _at(19, 1))
    ]
    assert streaks == [1, 2, 2, 3]
    capped = [award_xp(repository, source="review_card", now=_at(20, hour))["awarded_xp"] for hour in (1, 9)]
    assert all(capped)


def test_what_is_due_this_evening_is_due_today(course, in_china):
    from app.learning.sprint import build_sprint_checklist

    repository, course_id = course
    with repository.connection() as conn:
        conn.execute("UPDATE review_cards SET due_at = ? WHERE id = 'card-one'", (_at(17, 23).isoformat(),))
        conn.execute("UPDATE review_cards SET due_at = ? WHERE id = 'card-two'", (_at(18, 6).isoformat(),))
    checklist = build_sprint_checklist(
        repository, course_id, {"goal_type": "exam", "exam_date": "2026-11-30"}, today=in_china.local_day(_at(17, 12)),
    )
    assert (checklist.items[0].kind, checklist.items[0].count) == ("due_review", 1)



def test_a_practice_that_was_opened_and_left_is_no_day_of_study(course, client, owner_token):
    repository, course_id = course
    with repository.connection() as conn:
        now = datetime.now(timezone.utc)
        conn.execute("INSERT INTO study_plans(id,space_id,version,status,created_at) VALUES ('p',?,1,'active',?)", (course_id, now.isoformat()))
        conn.execute(
            """INSERT INTO plan_items(id,plan_id,space_id,ord,kind,title,kp_ids_json,est_minutes)
               VALUES ('work','p',?,1,'practice','','["kp"]',10)""", (course_id,),
        )
    practice.start_run(repository, "work", now=now - timedelta(minutes=15))
    headers = {"Authorization": f"Bearer {owner_token}"}
    week = client.get("/api/v2/learner/week-summary", headers=headers).json()
    assert (week["total_minutes"], week["streak_days"]) == (0, 0)


@pytest.mark.parametrize(("change", "asked"), [
    ("UPDATE review_cards SET state = 'archived' WHERE id = 'card-one'", ["card-one", "card-two"]),
    ("UPDATE item_bank SET verify_status = 'withdrawn' WHERE id = 'two'", ["card-one"]),
], ids=["a learnt question returns after a long time", "a question with a doubtful answer waits"])
def test_every_count_of_due_cards_agrees_with_what_the_review_asks(course, monkeypatch, change, asked):
    repository, course_id = course
    with repository.connection() as conn:
        conn.execute(change)
    later = NOON + timedelta(days=90)
    assert sorted(card["id"] for card in repository.due_review_cards(course_id, due_at=later.isoformat())) == asked

    monkeypatch.setattr(page_desk, "PAGE_DESK_ID", course_id)
    assert page_desk.PageDesk.due_reviews(SimpleNamespace(repository=repository), later) == len(asked)
