"""One unusual answer never blocks a practice, and what was not answered is not counted as wrong."""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.analysis.course_data import CourseData
from app.analysis.models import CourseInput
from app.learning import practice
from app.providers.errors import ProviderUnavailableError
from app.services.repository import SQLiteRepository

NOW = datetime(2026, 11, 17, 9, tzinfo=timezone.utc)
VERIFIED = {"status": "verified"}
ITEMS = {
    "speed": ("numeric", {"stem": "10 m in 2 s. Speed in m/s?", "answer": "5", "solution": "10 / 2 = 5"}),
    "sum": ("choice", {"stem": "2 + 2 = ?", "options": {"A": "3", "B": "4"}, "answer": "B", "solution": "4"}),
    "cell": ("short", {"stem": "Which organelle releases energy?", "answer": "Mitochondria", "solution": "Mitochondria"}),
}


class Judge:
    """Stands in for the checking model and gives the opinions it was told to give."""

    def __init__(self, *opinions):
        self.opinions = list(opinions)
        self.asked: list[str] = []

    async def complete_tagged(self, role, prompt_name, variables, *, parse, **_options):
        assert (role, prompt_name) == ("checker", "analysis/answer_check")
        self.asked.append(variables["candidate_answer"])
        opinion = self.opinions.pop(0)
        if isinstance(opinion, Exception):
            raise opinion
        return parse(f"<check><verdict>{opinion}</verdict><reason>Because of the wording.</reason></check>")


@pytest.fixture
def course(isolated_settings):
    repository = SQLiteRepository(isolated_settings)
    course_id = CourseData(repository).create_course(CourseInput(name="Practice")).id
    repository.upsert_course_enrollment(course_id, {"self_level": "basic"})
    stamp = NOW.isoformat()
    with repository.connection() as conn:
        for number, kp in enumerate(ITEMS, 1):
            conn.execute(
                """INSERT INTO knowledge_points(id,space_id,name,norm_name,kind,summary,importance,difficulty,ord,created_at,updated_at)
                   VALUES (?,?,?,?,'skill','','core',1,?,?,?)""", (f"kp-{kp}", course_id, kp, kp, number, stamp, stamp),
            )
            conn.execute(
                "INSERT INTO kp_mastery(space_id,kp_id,p,status,evidence_count) VALUES (?,?,0.8,'shaky',2)", (course_id, f"kp-{kp}"),
            )
        conn.execute("INSERT INTO study_plans(id,space_id,version,status,created_at) VALUES ('plan',?,1,'active',?)", (course_id, stamp))
        conn.execute(
            """INSERT INTO plan_items(id,plan_id,space_id,ord,kind,title,kp_ids_json,est_minutes)
               VALUES ('work','plan',?,1,'practice','Timed work',?,10)""", (course_id, json.dumps([f"kp-{kp}" for kp in ITEMS])),
        )
        for item_id, (kind, item) in ITEMS.items():
            conn.execute(
                """INSERT INTO item_bank(id,space_id,kp_id,origin,purpose,type,item_json,verify_status,created_at)
                   VALUES (?,?,?,'generated','practice',?,?,'verified',?)""",
                (item_id, course_id, f"kp-{item_id}", kind, json.dumps({**item, "verify": VERIFIED}), stamp),
            )
    return repository, course_id


def _rows(repository, sql):
    with repository.connection() as conn:
        return [tuple(row) for row in conn.execute(sql)]


def _hand_in(repository, answers, *, now=NOW, **more):
    run = practice.start_run(repository, "work", now=now, **more)
    for item_id, answer in answers.items():
        assert practice.save_answer(repository, run["id"], item_id, answer, now=now)
    result = practice.submit_run(repository, run["id"], now=now + timedelta(minutes=1))
    return result, {entry["item_id"]: entry for entry in result["debrief"]}


def test_an_answer_with_its_unit_is_marked_like_the_plain_number(course):
    repository, _ = course
    result, debrief = _hand_in(repository, {"speed": "5 m/s", "sum": "B", "cell": "mitochondria"})
    assert {entry["verdict"] for entry in debrief.values()} == {"correct"}
    assert (result["score"], result["max_score"]) == (3, 3)


def test_an_unreadable_answer_does_not_block_the_others(course):
    repository, _ = course
    result, debrief = _hand_in(repository, {"speed": "about as fast as a bicycle", "sum": "B", "cell": "Mitochondria"})
    assert result["status"] == "submitted"
    assert debrief["speed"]["verdict"] == "unreadable"
    assert debrief["speed"]["expected"] == {"kind": "number", "unit": "m/s"}
    assert [debrief[item]["verdict"] for item in ("sum", "cell")] == ["correct", "correct"]
    assert (result["score"], result["max_score"]) == (2, 2)  # not counted, neither for nor against
    assert _rows(repository, "SELECT kp_id FROM evidence ORDER BY kp_id") == [("kp-cell",), ("kp-sum",)]
    assert _rows(repository, "SELECT p FROM kp_mastery WHERE kp_id='kp-speed'") == [(0.8,)]
    assert _rows(repository, "SELECT item_ref FROM review_cards") == []


def test_an_emptied_box_is_skipped_and_not_wrong(course):
    repository, _ = course
    result, debrief = _hand_in(repository, {"speed": "", "sum": "A"})
    assert {item: entry["verdict"] for item, entry in debrief.items()} == {
        "speed": "skipped", "sum": "incorrect", "cell": "skipped",
    }
    assert (result["score"], result["max_score"]) == (0, 3)
    assert _rows(repository, "SELECT item_ref, verdict FROM evidence") == [("sum", "incorrect")]
    assert _rows(repository, "SELECT item_ref FROM review_cards") == [("sum",)]
    assert _rows(repository, "SELECT p FROM kp_mastery WHERE kp_id='kp-cell'") == [(0.8,)]


def test_a_practice_that_was_opened_and_left_costs_nothing_and_can_be_done_later(course):
    repository, _ = course
    result, debrief = _hand_in(repository, {}, now=NOW)
    assert {entry["verdict"] for entry in debrief.values()} == {"skipped"}
    assert _rows(repository, "SELECT p FROM kp_mastery") == [(0.8,)] * 3
    assert _rows(repository, "SELECT id FROM evidence") == _rows(repository, "SELECT id FROM review_cards") == []
    assert _rows(repository, "SELECT status FROM plan_items") == [("todo",)]
    again = practice.start_run(repository, "work", now=NOW + timedelta(days=1))
    assert again["id"] != result["id"] and again["status"] == "active"


def test_a_practice_can_be_handed_in_after_the_time_is_up(course):
    repository, _ = course
    run = practice.start_run(repository, "work", now=NOW)
    assert practice.save_answer(repository, run["id"], "speed", "fast", now=NOW)
    assert practice.save_answer(repository, run["id"], "sum", "B", now=NOW)
    late = NOW + timedelta(hours=3)
    assert not practice.save_answer(repository, run["id"], "speed", "5", now=late)
    result = practice.submit_run(repository, run["id"], now=late)
    assert (result["status"], result["score"]) == ("submitted", 1)
    assert _rows(repository, "SELECT status FROM plan_items") == [("done",)]


def test_a_new_attempt_starts_only_when_the_student_asks_for_it(course):
    repository, _ = course
    first, _ = _hand_in(repository, {"speed": "6", "sum": "B", "cell": "Mitochondria"})
    assert practice.start_run(repository, "work", now=NOW)["id"] == first["id"]
    second = practice.start_run(repository, "work", now=NOW + timedelta(hours=1), restart=True)
    assert second["id"] != first["id"]
    assert all(item["saved_answer"] is None for item in second["items"])
    assert practice.save_answer(repository, second["id"], "speed", "5", now=NOW + timedelta(hours=1))
    result = practice.submit_run(repository, second["id"], now=NOW + timedelta(hours=1))
    assert {entry["item_id"]: entry["verdict"] for entry in result["debrief"]}["speed"] == "correct"
    # The solution was on the screen an hour ago: this is practice, not proof.
    assert _rows(repository, "SELECT retry FROM evidence WHERE item_ref='speed' ORDER BY created_at") == [(0,), (1,)]
    assert _rows(repository, "SELECT clean_correct_count FROM kp_mastery WHERE kp_id='kp-speed'") == [(0,)]


def test_the_next_practice_begins_with_what_was_wrong_and_ends_with_what_was_right(course):
    repository, course_id = course
    _hand_in(repository, {"cell": "Mitochondria", "speed": "6"})
    with repository.connection() as conn:
        conn.execute(
            """INSERT INTO plan_items(id,plan_id,space_id,ord,kind,title,kp_ids_json,est_minutes)
               SELECT 'next',plan_id,space_id,2,kind,title,kp_ids_json,est_minutes FROM plan_items WHERE id = 'work'""",
        )
    order = [item["id"] for item in practice.start_run(repository, "next", now=NOW + timedelta(days=1))["items"]]
    assert (order[0], order[-1], sorted(order)) == ("speed", "cell", sorted(ITEMS))


def test_a_question_that_cannot_be_marked_does_not_block_the_others(course):
    repository, _ = course
    with repository.connection() as conn:
        conn.execute("UPDATE item_bank SET item_json=? WHERE id='sum'", (json.dumps({"stem": "?", "options": {}, "answer": "B"}),))
    result, debrief = _hand_in(repository, {"speed": "5", "sum": "B"})
    assert result["status"] == "submitted"
    assert (debrief["speed"]["verdict"], debrief["sum"]["verdict"]) == ("correct", "unjudged")
    judge = Judge("correct")
    result = asyncio.run(practice.judge_run(repository, judge, result["id"], now=NOW))
    assert (judge.asked, result["max_score"]) == ([], 2)  # one right, one skipped; the broken one is not counted


def test_other_words_are_judged_by_the_model_instead_of_being_called_wrong(course):
    repository, _ = course
    result, debrief = _hand_in(repository, {"speed": "5", "sum": "B", "cell": "the powerhouse of the cell"})
    assert debrief["cell"]["verdict"] == "unjudged"
    assert (result["score"], result["max_score"]) == (2, 2)
    judge = Judge("correct")
    result = asyncio.run(practice.judge_run(repository, judge, result["id"], now=NOW))
    assert len(judge.asked) == 1 and "powerhouse" in judge.asked[0]
    assert {entry["item_id"]: entry["verdict"] for entry in result["debrief"]}["cell"] == "correct"
    assert (result["score"], result["max_score"]) == (3, 3)
    assert _rows(repository, "SELECT judged_by, verdict FROM evidence WHERE item_ref='cell'") == [("model", "correct")]
    # Asking again neither costs a call nor counts twice.
    asyncio.run(practice.judge_run(repository, judge, result["id"], now=NOW))
    assert _rows(repository, "SELECT COUNT(*) FROM evidence") == [(3,)]


def test_a_wrong_answer_in_other_words_becomes_a_mistake_once_it_is_judged(course):
    repository, _ = course
    result, _ = _hand_in(repository, {"cell": "chloroplast"})
    assert _rows(repository, "SELECT item_ref FROM review_cards") == []
    result = asyncio.run(practice.judge_run(repository, Judge("incorrect"), result["id"], now=NOW))
    entry = {entry["item_id"]: entry for entry in result["debrief"]}["cell"]
    assert (entry["verdict"], entry["score"], entry["max_score"]) == ("incorrect", 0, 1)
    assert _rows(repository, "SELECT item_ref FROM review_cards") == [("cell",)]


@pytest.mark.parametrize("opinion", ["unclear", ProviderUnavailableError(provider="test", public_detail="offline")])
def test_without_an_opinion_an_answer_stays_open_and_can_be_judged_later(course, opinion):
    repository, _ = course
    result, _ = _hand_in(repository, {"sum": "B", "cell": "the powerhouse of the cell"})
    result = asyncio.run(practice.judge_run(repository, Judge(opinion), result["id"], now=NOW))
    assert {entry["item_id"]: entry["verdict"] for entry in result["debrief"]}["cell"] == "unjudged"
    assert _rows(repository, "SELECT item_ref FROM evidence") == [("sum",)]
    result = asyncio.run(practice.judge_run(repository, Judge("correct"), result["id"], now=NOW))
    assert {entry["item_id"]: entry["verdict"] for entry in result["debrief"]}["cell"] == "correct"


def test_the_page_hears_at_once_that_an_answer_cannot_be_read(course, client: TestClient, owner_token: str):
    headers = {"Authorization": f"Bearer {owner_token}"}
    run = client.post("/api/v2/plan-items/work/practice", headers=headers).json()

    def save(item_id, answer):
        response = client.put(f"/api/v2/practice/{run['id']}/answer", headers=headers, json={"item_id": item_id, "answer": answer})
        assert response.status_code == 200
        return response.json()

    assert save("speed", "5 m/s") == {"saved": True, "reading": {"status": "ok"}}
    assert save("speed", "") == {"saved": True, "reading": {"status": "empty"}}
    assert save("speed", "√25") == {
        "saved": True,
        "reading": {"status": "unreadable", "reason": "calculation", "expected": {"kind": "number", "unit": "m/s"}},
    }
    submitted = client.post(f"/api/v2/practice/{run['id']}/submit", headers=headers)
    assert submitted.status_code == 200
    assert submitted.json()["counts"] == {"unreadable": 1, "skipped": 2}
    again = client.post("/api/v2/plan-items/work/practice", headers=headers, json={"restart": True}).json()
    assert again["id"] != run["id"]
