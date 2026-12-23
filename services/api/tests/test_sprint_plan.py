"""The plan for the last days before an exam."""

from __future__ import annotations

import asyncio
import json
from datetime import date, datetime, timedelta, timezone

import pytest

from app.analysis.course_data import CourseData
from app.analysis.models import CourseInput
from app.learning.planner import PlanningPoint, build_plan
from app.learning.replanning import rebuild_course_plan, refresh_plan
from app.services.repository import SQLiteRepository
from app.teaching.planner import LessonPlanError, LessonPlanner

MONDAY = date(2026, 12, 21)
EVERY_DAY = [1, 2, 3, 4, 5, 6, 7]


def _topics(count=12, **changes):
    """Topic 0 counts most, the last one least."""
    return [PlanningPoint(**{
        "id": f"k{number}", "name": f"Topic {number}", "kind": "concept", "difficulty": 2, "order": number,
        "prerequisites": (), "weight": float(count - number), "probability": 0.1, **changes.get(f"k{number}", {}),
    }) for number in range(count)]


def _plan(points, days, **options):
    return build_plan(points, today=MONDAY, exam_date=MONDAY + timedelta(days=days), **{
        "weekly_days": EVERY_DAY, "session_minutes": 45, "has_practice": set(), "has_mock": False, **options,
    })


def _by_day(plan):
    days: dict[str, list] = {}
    for item in plan["items"]:
        days.setdefault(item["scheduled_date"], []).append(item)
    return days


def test_three_days_before_the_exam_every_day_has_several_short_classes_on_what_counts_most():
    plan = _plan(_topics(), 3)
    days = _by_day(plan)
    assert list(days) == ["2026-12-21", "2026-12-22", "2026-12-23"]  # today counts, the day of the exam does not
    assert [len(items) for items in days.values()] == [3, 3, 3]
    assert all(item["kind"] == "review" and 10 <= item["est_minutes"] <= 25 for item in plan["items"])
    assert [kp for item in plan["items"] for kp in item["kp_ids"]] == [f"k{number}" for number in range(9)]
    assert plan["deferred"] == ["k9", "k10", "k11"]  # what counts least, the heaviest of it first
    assert plan["deferred_weight"] == round(6 / 78, 4)
    assert plan["final_review_only"] is True
    assert plan["sprint"] == {
        "days": 3, "sessions_per_day": 3, "session_minutes": 20, "covered": 9, "covered_weight": round(72 / 78, 4),
        "unused_days": 0, "mistakes": 0,
    }


def test_the_last_week_already_has_several_sessions_a_day_but_ordinary_lessons_until_three_days_before():
    plan = _plan(_topics(20), 5)
    kinds = {day: {item["kind"] for item in items} for day, items in _by_day(plan).items()}
    assert kinds == {
        "2026-12-21": {"lesson"}, "2026-12-22": {"lesson"}, "2026-12-23": {"review"}, "2026-12-24": {"review"}, "2026-12-25": {"review"},
    }
    assert len(plan["items"]) == 15
    assert plan["final_review_only"] is False


def test_mistakes_come_first_and_yesterdays_topics_are_asked_the_next_day():
    points = _topics(k11={"status": "shaky", "probability": 0.5})
    plan = _plan(points, 3, has_practice={f"k{number}" for number in range(12)}, mistakes={"k11": 2})
    first, *_ = plan["items"]
    assert (first["kind"], first["kp_ids"], first["why"][0]["reason"], first["why"][0]["mistakes"]) == (
        "practice", ["k11"], "mistakes", 2,
    )
    today, tomorrow, last = _by_day(plan).values()
    assert tomorrow[0]["kind"] == "practice"
    assert tomorrow[0]["kp_ids"] == [kp for item in today[1:] for kp in item["kp_ids"]]
    assert {why["reason"] for why in tomorrow[0]["why"]} == {"yesterday"}
    assert (last[-1]["kind"], {why["reason"] for why in last[-1]["why"]}) == ("practice", {"check"})
    assert last[-1]["kp_ids"][0] == "k0"


def test_what_was_learned_before_is_practised_instead_of_taught_again():
    seen = {f"k{number}": {"status": "learning", "probability": 0.5} for number in range(4)}
    plan = _plan(_topics(**seen), 1, has_practice={"k0", "k1", "k2", "k3"})
    assert [(item["kind"], item["kp_ids"]) for item in plan["items"]] == [
        ("practice", ["k0", "k1", "k2", "k3"]), ("review", ["k4"]), ("review", ["k5"]),
    ]


def test_a_topic_is_only_planned_after_what_it_needs_and_not_at_all_without_the_time_for_both():
    chain = _topics(
        6, k0={"prerequisites": ("k4",)}, k1={"prerequisites": ("k2", "k3", "k5")}, k4={"prerequisites": ()},
    )
    order = [kp for item in _plan(chain, 1)["items"] for kp in item["kp_ids"]]
    assert order.index("k4") < order.index("k0")
    assert "k1" not in order  # four classes, and today has three


def test_a_small_course_is_gone_over_a_second_time():
    plan = _plan(_topics(4), 3)
    assert [(item["scheduled_date"][-2:], item["kp_ids"], item["why"][0]["reason"]) for item in plan["items"]] == [
        ("21", ["k0"], "new"), ("21", ["k1"], "new"), ("21", ["k2"], "new"),
        ("22", ["k3"], "new"), ("22", ["k0", "k1", "k2"], "again"), ("23", ["k3"], "again"),
    ]


def test_only_the_students_own_days_are_used_and_the_free_ones_are_named():
    plan = _plan(_topics(), 4, weekly_days=[6, 7])
    assert set(_by_day(plan)) == {MONDAY.isoformat()}
    assert (plan["sprint"]["days"], plan["sprint"]["unused_days"]) == (1, 3)


@pytest.mark.parametrize(("minutes", "expected"), [(15, (15, 3)), (30, (15, 3)), (60, (25, 3)), (120, (25, 5))])
def test_the_sessions_follow_the_time_the_student_has(minutes, expected):
    sprint = _plan(_topics(60), 3, session_minutes=minutes)["sprint"]
    assert (sprint["session_minutes"], sprint["sessions_per_day"]) == expected


def test_a_paper_is_kept_for_the_day_before_the_last_one():
    plan = _plan(_topics(), 3, has_mock=True)
    assert [(item["scheduled_date"], item["est_minutes"]) for item in plan["items"] if item["kind"] == "mock"] == [("2026-12-22", 45)]
    assert not any(item["kind"] == "mock" for item in _plan(_topics(), 1, has_mock=True)["items"])


def test_someone_who_knows_everything_only_keeps_warm():
    known = {f"k{number}": {"status": "mastered", "probability": 0.95} for number in range(12)}
    plan = _plan(_topics(**known), 3, has_practice={f"k{number}" for number in range(12)})
    assert [(item["kind"], item["kp_ids"][0]) for item in plan["items"]] == [("practice", "k0"), ("practice", "k4"), ("practice", "k8")]
    assert (plan["deferred"], plan["deferred_weight"]) == ([], 0)


@pytest.fixture
def course(isolated_settings):
    repository = SQLiteRepository(isolated_settings)
    course_id = CourseData(repository).create_course(CourseInput(name="Exam soon")).id
    stamp = datetime.now(timezone.utc).isoformat()
    with repository.connection() as conn:
        for number in range(12):
            conn.execute(
                """INSERT INTO knowledge_points(id,space_id,name,norm_name,kind,summary,importance,difficulty,ord,created_at,updated_at)
                   VALUES (?,?,?,?,'concept','','core',2,?,?,?)""",
                (f"k{number}", course_id, f"Topic {number}", f"topic {number}", number, stamp, stamp),
            )
            conn.execute(
                """INSERT INTO kp_exam_stats(space_id,kp_id,n_items,score_share,recency_weight,trend,weight,updated_at)
                   VALUES (?,?,0,0,0,'steady',?,?)""", (course_id, f"k{number}", (12 - number) / 78, stamp),
            )

    def enrol(exam: date | None, today: date):
        repository.upsert_course_enrollment(course_id, {
            "exam_date": exam.isoformat() if exam else None, "session_minutes": 45, "weekly_days": EVERY_DAY,
        })
        return asyncio.run(rebuild_course_plan(repository, None, course_id, today=today, reason="schedule_changed"))

    return repository, course_id, enrol


def _finish(repository, course_id, item, at):
    """A class that was taught to the end."""
    with repository.connection() as conn:
        conn.execute(
            "INSERT INTO lesson_plans(id,space_id,plan_item_id,status,plan_json,created_at) VALUES (?,?,?,'ready','{}',?)",
            (f"lp-{item['id']}", course_id, item["id"], at.isoformat()),
        )
        conn.execute(
            """INSERT INTO lessons(id,space_id,plan_item_id,lesson_plan_id,status,state_json,started_at,ended_at)
               VALUES (?,?,?,?,'done','{}',?,?)""",
            (f"l-{item['id']}", course_id, item["id"], f"lp-{item['id']}", at.isoformat(), at.isoformat()),
        )
        conn.execute("UPDATE plan_items SET status = 'done', lesson_id = ? WHERE id = ?", (f"l-{item['id']}", item["id"]))
        conn.execute(
            "UPDATE kp_mastery SET p = 0.5, status = 'learning' WHERE kp_id IN (%s)" % ",".join("?" * len(item["kp_ids"])),
            item["kp_ids"],
        )


def test_every_class_of_the_last_days_can_be_opened(course):
    repository, course_id, enrol = course
    plan = enrol(MONDAY + timedelta(days=3), MONDAY)
    assert len(plan["items"]) == 9
    for item in plan["items"]:
        assert repository.locate_teachable_plan_item(item["id"])["kp_ids"] == item["kp_ids"]
        assert repository.save_lesson_plan(course_id, item["id"], plan={"items": {}})
    assert plan["params"]["sprint"]["covered"] == 9
    with pytest.raises(LessonPlanError, match="source excerpt"):  # it is found, only this course has no material
        LessonPlanner(repository, None)._load_inputs(course_id, plan["items"][0]["id"])
    assert [entry["kp_id"] for entry in plan["deferred_items"]] == ["k9", "k10", "k11"]


def test_a_finished_class_takes_its_place_in_the_day(course, monkeypatch):
    monkeypatch.setattr("app.core.days.ZONE", timezone.utc)
    repository, course_id, enrol = course
    plan = enrol(MONDAY + timedelta(days=3), MONDAY)
    _finish(repository, course_id, plan["items"][0], datetime(2026, 12, 21, 9, tzinfo=timezone.utc))
    again = asyncio.run(rebuild_course_plan(repository, None, course_id, today=MONDAY, reason="lesson_finished"))
    today = [item for item in again["items"] if item["scheduled_date"] == MONDAY.isoformat()]
    assert [(item["status"], item["kp_ids"]) for item in today] == [("done", ["k0"]), ("todo", ["k1"]), ("todo", ["k2"])]
    assert len(again["items"]) == 9


def test_the_last_days_begin_by_themselves(course, monkeypatch):
    monkeypatch.setattr("app.core.days.ZONE", timezone.utc)
    repository, course_id, enrol = course
    before = enrol(MONDAY + timedelta(days=3), MONDAY - timedelta(days=10))
    assert "sprint" not in before["params"]
    assert refresh_plan(repository, course_id, today=MONDAY) is True
    plan = repository.current_plan(course_id)
    assert (plan["reason"], plan["params"]["sprint"]["days"]) == ("last_days", 3)
    assert refresh_plan(repository, course_id, today=MONDAY) is False  # once a day
    assert refresh_plan(repository, course_id, today=MONDAY + timedelta(days=1)) is True
    assert [item["scheduled_date"] for item in repository.current_plan(course_id)["items"]][:3] == ["2026-12-22"] * 3
    assert refresh_plan(repository, course_id, today=MONDAY + timedelta(days=4)) is False  # the exam is over


def test_a_plan_far_from_the_exam_stays_as_it_is(course):
    repository, course_id, enrol = course
    enrol(MONDAY + timedelta(days=60), MONDAY)
    assert refresh_plan(repository, course_id, today=MONDAY + timedelta(days=5)) is False


def test_a_prepared_class_and_a_started_one_survive_a_new_plan(course):
    repository, course_id, enrol = course
    plan = enrol(MONDAY + timedelta(days=3), MONDAY)
    started, prepared = plan["items"][:2]
    for item in (started, prepared):
        repository.save_lesson_plan(course_id, item["id"], plan={"items": {}, "title": item["title"]})
    lesson = repository.create_or_resume_lesson(course_id, started["id"], state={})
    again = asyncio.run(rebuild_course_plan(repository, None, course_id, today=MONDAY, reason="lesson_finished"))
    items = {tuple(item["kp_ids"]): item for item in again["items"]}
    now_started, now_prepared = items[tuple(started["kp_ids"])], items[tuple(prepared["kp_ids"])]
    assert (now_started["status"], now_started["lesson_id"]) == ("active", lesson["id"])
    assert repository.get_lesson_by_plan_item(course_id, now_started["id"])["id"] == lesson["id"]
    assert repository.get_lesson_plan(course_id, now_prepared["id"])["plan"]["title"] == prepared["title"]
    assert json.loads(json.dumps(now_prepared["status"])) == "todo"
