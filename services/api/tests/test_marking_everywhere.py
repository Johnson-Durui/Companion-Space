"""The same fair marking in review, placement, the skip quiz, solving, reading, the study room and lessons."""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone

import pytest

from app.analysis.course_data import CourseData
from app.analysis.models import CourseInput
from app.api.deps import get_container
from app.learning.review import answer_item
from app.providers.errors import ProviderUnavailableError
from app.services.repository import SQLiteRepository

ITEMS = {
    "speed": ("numeric", "diagnostic", {"stem": "10 m in 2 s. Speed in m/s?", "answer": "5", "solution": "10 / 2 = 5"}),
    "cell": ("short", "check", {"stem": "Which organelle releases energy?", "answer": "Mitochondria", "solution": "Mitochondria"}),
}
UNREADABLE = {
    "code": "invalid_answer", "reason": "calculation", "expected": {"kind": "number", "unit": "m/s"},
}


class Judge:
    def __init__(self):
        self.opinions: list = []

    async def complete_tagged(self, role, prompt_name, variables, *, parse, **_options):
        assert (role, prompt_name) == ("checker", "analysis/answer_check")
        opinion = self.opinions.pop(0)
        if isinstance(opinion, Exception):
            raise opinion
        return parse(f"<check><verdict>{opinion}</verdict><reason>Other word, same thing.</reason></check>")


@pytest.fixture
def school(client, owner_token, isolated_settings):
    repository = SQLiteRepository(isolated_settings)
    course_id = CourseData(repository).create_course(CourseInput(name="Marking")).id
    repository.upsert_course_enrollment(course_id, {"self_level": "basic"})
    stamp = datetime.now(timezone.utc).isoformat()
    with repository.connection() as conn:
        for number, (name, (kind, purpose, item)) in enumerate(ITEMS.items(), 1):
            conn.execute(
                """INSERT INTO knowledge_points(id,space_id,name,norm_name,kind,summary,importance,difficulty,ord,created_at,updated_at)
                   VALUES (?,?,?,?,'skill','','core',1,?,?,?)""", (f"kp-{name}", course_id, name, name, number, stamp, stamp),
            )
            conn.execute(
                """INSERT INTO item_bank(id,space_id,kp_id,origin,purpose,type,item_json,verify_status,created_at)
                   VALUES (?,?,?,'generated',?,?,?,'verified',?)""",
                (name, course_id, f"kp-{name}", purpose, kind, json.dumps({**item, "verify": {"status": "verified"}}), stamp),
            )
            conn.execute(
                """INSERT INTO review_cards(id,space_id,kp_id,kind,front,back,item_ref,due_at,state,created_at,updated_at)
                   VALUES (?,?,?,'item',?,?,?,?,'pending',?,?)""",
                (f"card-{name}", course_id, f"kp-{name}", item["stem"], item["solution"], name, stamp, stamp, stamp),
            )
        conn.execute("INSERT INTO study_plans(id,space_id,version,status,created_at) VALUES ('plan',?,1,'active',?)", (course_id, stamp))
        conn.execute(
            """INSERT INTO plan_items(id,plan_id,space_id,ord,kind,title,kp_ids_json,est_minutes)
               VALUES ('lesson','plan',?,1,'lesson','','["kp-speed"]',20)""", (course_id,),
        )
        conn.execute(
            """INSERT INTO solve_sessions(id,space_id,source_kind,stem,state_json,blueprint_json,mimic_item_refs_json,created_at,updated_at)
               VALUES ('solve',?,'text','?','{}','{"steps":[],"pitfalls":[]}','["cell","speed"]',?,?)""", (course_id, stamp, stamp),
        )
    return client, {"Authorization": f"Bearer {owner_token}"}, repository, course_id


@pytest.fixture
def judged(school, monkeypatch):
    client, headers, repository, course_id = school
    judge = Judge()
    monkeypatch.setattr(get_container(), "gateway", judge)

    def post(path, body, *, status=200):
        response = client.post(f"/api/v2{path}", json=body, headers=headers)
        assert response.status_code == status, response.text
        return response.json()

    return post, repository, course_id, judge


def _evidence(repository, item):
    with repository.connection() as conn:
        return [tuple(row) for row in conn.execute(
            "SELECT verdict, judged_by FROM evidence WHERE item_ref = ? ORDER BY created_at", (item,),
        )]


def _paths(course_id, item):
    return {
        "review": f"/review/cards/card-{item}/answer",
        "solve": f"/courses/{course_id}/solve/solve/mimic/{item}/answer",
        "reader": f"/courses/{course_id}/reader/quiz/{item}/answer",
    }


def _verdict(surface, body):
    return body["result"]["verdict"] if surface == "solve" else body["verdict"]


@pytest.mark.parametrize("surface", ["review", "solve", "reader"])
def test_a_single_answer_is_read_judged_and_explained(judged, surface):
    post, repository, course_id, judge = judged
    speed, cell = _paths(course_id, "speed")[surface], _paths(course_id, "cell")[surface]
    refused = post(speed, {"answer": "√25"}, status=400)
    assert {key: refused[key] for key in UNREADABLE} == UNREADABLE
    assert _evidence(repository, "speed") == []
    assert _verdict(surface, post(speed, {"answer": "18 km/h"})) == "correct"

    judge.opinions = ["correct"]
    assert _verdict(surface, post(cell, {"answer": "the powerhouse of the cell"})) == "correct"
    assert _evidence(repository, "cell") == [("correct", "model")]


@pytest.mark.parametrize("surface", ["review", "solve", "reader"])
def test_what_nobody_can_judge_is_shown_but_not_held_against_the_student(judged, surface):
    post, repository, course_id, judge = judged
    judge.opinions = [ProviderUnavailableError(provider="test", public_detail="offline")] * 2
    with repository.connection() as conn:
        due = conn.execute("SELECT due_at FROM review_cards WHERE id = 'card-cell'").fetchone()[0]
    body = post(_paths(course_id, "cell")[surface], {"answer": "the powerhouse of the cell"})
    result = body["result"] if surface == "solve" else body
    assert (result["verdict"], result["answer"]) == ("unjudged", "Mitochondria")
    assert _evidence(repository, "cell") == [("revealed", "exact")]
    with repository.connection() as conn:
        assert conn.execute("SELECT due_at FROM review_cards WHERE id = 'card-cell'").fetchone()[0] == due
    assert repository.mistake_cards(course_id) == []
    # The solution has been on the screen: typing it now is no proof.
    with repository.connection() as conn:
        p = conn.execute("SELECT p FROM kp_mastery WHERE kp_id = 'kp-cell'").fetchone()[0]
    answer_item(repository, "card-cell", "Mitochondria")
    with repository.connection() as conn:
        assert tuple(conn.execute("SELECT p, clean_days FROM kp_mastery WHERE kp_id = 'kp-cell'").fetchone()) == (p, 0)


def test_after_an_unjudged_review_answer_the_student_decides_when_it_comes_back(judged):
    post, repository, _, judge = judged
    post("/review/cards/card-cell/rate", {"rating": "good"}, status=404)  # only the app marks a question
    judge.opinions = ["unclear"]
    post("/review/cards/card-cell/answer", {"answer": "the powerhouse of the cell"})
    rated = post("/review/cards/card-cell/rate", {"rating": "good"})
    assert datetime.fromisoformat(rated["due_at"]) > datetime.now(timezone.utc)
    assert _evidence(repository, "cell") == [("revealed", "exact")]
    post("/review/cards/card-cell/rate", {"rating": "good"}, status=404)  # once


def test_the_placement_asks_again_instead_of_calling_an_unreadable_answer_wrong(judged):
    post, repository, course_id, _ = judged
    path = f"/courses/{course_id}/placement/answer"
    refused = post(path, {"item_id": "speed", "answer": "√25"}, status=400)
    assert {key: refused[key] for key in UNREADABLE} == UNREADABLE
    assert post(path, {"item_id": "speed", "answer": ""}, status=400)["reason"] == "empty"
    assert _evidence(repository, "speed") == []
    post(path, {"item_id": "speed", "answer": "5 m/s"})
    assert _evidence(repository, "speed") == [("correct", "exact")]


def test_an_open_answer_in_the_placement_changes_nothing_but_the_question_is_done(judged):
    post, repository, course_id, judge = judged
    with repository.connection() as conn:
        conn.execute("UPDATE item_bank SET item_json = json_set(item_json, '$.answer', '3.14') WHERE id = 'speed'")
    judge.opinions = ["unclear"]
    result = post(f"/courses/{course_id}/placement/answer", {"item_id": "speed", "answer": "3.1416"})
    assert result["status"] == "done"
    assert _evidence(repository, "speed") == [("revealed", "exact")]


def test_the_skip_quiz_says_which_answer_it_could_not_read(judged):
    post, repository, _, _ = judged
    body = post("/plan-items/lesson/skip-quiz", {"answers": {"speed": "√25"}})
    assert (body["passed"], body["readings"]["speed"]["reason"]) == (False, "calculation")
    assert _evidence(repository, "speed") == []
    assert post("/plan-items/lesson/skip-quiz", {"answers": {"speed": "5 m/s"}})["passed"] is True


def test_the_study_room_does_not_count_what_no_rule_can_decide(school):
    from app.compete.lan_room import get_room_manager

    _, _, repository, course_id = school
    rooms = get_room_manager(get_container().guest_tokens)
    room = rooms.create_room(repository, space_id=course_id, item_ids=["cell"])
    rooms.start_room(room.room_id)
    results = {
        typed: rooms.submit_answer(room_id=room.room_id, participant_id=typed, item_id="cell", answer=typed)
        for typed in ("mitochondria", "the powerhouse of the cell")
    }
    assert [(result.verdict, result.correct_count, result.answered_count) for result in results.values()] == [
        ("correct", 1, 1), ("unjudged", 0, 0),
    ]


def test_a_second_practice_on_the_same_day_proves_nothing_once_the_solutions_were_shown(school):
    from app.learning import practice

    _, _, repository, course_id = school
    now = datetime.now(timezone.utc)
    with repository.connection() as conn:
        conn.execute(
            """INSERT INTO plan_items(id,plan_id,space_id,ord,kind,title,kp_ids_json,est_minutes)
               VALUES ('work','plan',?,2,'practice','','["kp-speed"]',10)""", (course_id,),
        )
    first = practice.start_run(repository, "work", now=now)
    practice.submit_run(repository, first["id"], now=now)  # nothing answered, all solutions on the screen
    second = practice.start_run(repository, "work", now=now + timedelta(seconds=30))
    practice.save_answer(repository, second["id"], "speed", "5", now=now + timedelta(seconds=40))
    practice.submit_run(repository, second["id"], now=now + timedelta(seconds=50))
    with repository.connection() as conn:
        assert tuple(conn.execute("SELECT retry FROM evidence").fetchone()) == (1,)
        assert conn.execute("SELECT clean_days FROM kp_mastery").fetchone()[0] == 0


SOLVED = {
    "3 × 4 =": "12", "6 × 7 =": "42", "How fast is 120 km in 2 h?": "60 km/h", "What do plants give off?": "oxygen",
}


@pytest.fixture
def homework(judged, monkeypatch):
    post, repository, course_id, judge = judged

    async def verify(_self, item):
        return {"status": "verified", "solved_answer": SOLVED[item["stem"]], "reason": "Two independent solutions agree."}

    async def offline(*_args, **_options):
        raise ProviderUnavailableError(provider="test", public_detail="offline")

    monkeypatch.setattr("app.specialties.homework_check.ItemVerifier.verify", verify)
    judge.complete_text = offline
    base = f"/courses/{course_id}/specialties/homework-check"

    def check(**body):
        result = post(f"{base}/check", body, status=201)
        return result["check_id"], {item["item_no"]: item for item in result["items"]}

    return check, lambda body, **options: post(f"{base}/revise", body, **options), judge


def test_a_homework_page_is_read_as_students_write_it(homework):
    check, _, judge = homework
    judge.opinions = [ProviderUnavailableError(provider="test", public_detail="offline")]
    _, items = check(page_text=(
        "1. 3 × 4 = 12\n2、6 × 7 =\n3. How fast is 120 km in 2 h?\n解：120÷2=60\n答：60千米/时。\n"
        "4) What do plants give off? 我的答案：the gas that we breathe in"
    ))
    assert [(item["stem"], item["student_answer"], item["status"], item["is_correct"]) for item in items.values()] == [
        ("3 × 4 =", "12", "correct", True),
        ("6 × 7 =", "", "skipped", None),
        ("How fast is 120 km in 2 h?", "60千米/时。", "correct", True),
        ("What do plants give off?", "the gas that we breathe in", "uncertain", None),
    ]
    assert items["4"]["uncertain_reason"] == "not_comparable"


@pytest.mark.parametrize(("page", "expected"), [
    ("1.3×4=12\n2.6×7=42", [("1", "3×4=", "12"), ("2", "6×7=", "42")]),
    ("1. 1.5 × 2 = 3\n2. Area of the square?\n2.5 × 2.5\n= 6.25", [
        ("1", "1.5 × 2 =", "3"), ("2", "Area of the square?\n2.5 × 2.5\n= 6.25", ""),
    ]),
    ("(1) 2x + 1 = 7 解：x = 3\n（2） 了解：谁写了它？答：鲁迅", [
        ("1", "2x + 1 = 7", "x = 3"), ("2", "了解：谁写了它？", "鲁迅"),
    ]),
    ("1. What is the answer to life? Answer: 42", [("1", "What is the answer to life?", "42")]),
])
def test_questions_and_answers_of_a_page_are_kept_apart(page, expected):
    from app.specialties.homework_check import _split_page_into_items

    assert [(item["item_no"], item["stem"], item["student_answer"]) for item in _split_page_into_items(page)] == expected


def test_homework_that_cannot_be_read_costs_no_attempt(homework):
    check, revise, _ = homework
    check_id, items = check(items=[{"item_no": "2", "stem": "6 × 7 =", "type": "numeric", "student_answer": "6*7=?"}])
    assert (items["2"]["status"], items["2"]["reading"]["expected"]["kind"]) == ("unreadable", "number")
    assert "42" not in json.dumps(items["2"])
    entry = {"check_id": check_id, "item_no": "2"}
    assert revise({**entry, "revised_answer": "√1764"}, status=400)["reason"] == "calculation"
    assert revise({**entry, "revised_answer": " "}, status=400)["reason"] == "empty"
    solved = revise({**entry, "revised_answer": "４２"})
    assert (solved["status"], solved["attempt_count"]) == ("correct", 1)


def test_without_a_model_the_homework_hints_are_in_the_language_of_the_app(homework):
    check, revise, _ = homework
    check_id, _ = check(items=[{"item_no": "2", "stem": "6 × 7 =", "type": "numeric", "student_answer": "41"}])
    steps = [revise({"check_id": check_id, "item_no": "2", "revised_answer": answer}) for answer in ("40", "39", "38")]
    assert [step["degraded"] for step in steps] == [True, True, True]
    texts = [steps[0]["hint"], steps[1]["hint"], steps[2]["demonstration"]["worked_explanation"]]
    assert len(set(texts)) == 3
    assert all(text and not any(letter.isascii() and letter.isalpha() for letter in text) for text in texts)
    assert steps[2]["demonstration"]["verified_answer"] == "42"


def test_a_guided_solution_accepts_the_result_in_any_form(judged):
    post, repository, course_id, judge = judged
    blueprint = {"steps": [], "pitfalls": [], "hints": {}, "verified_answer": "0.5"}
    with repository.connection() as conn:
        conn.execute("UPDATE solve_sessions SET verify_status = 'verified', blueprint_json = ?", (json.dumps(blueprint),))
    body = post(f"/courses/{course_id}/solve/solve/action", {"action": "submit_idea", "text": "x = 1/2"})
    assert (body["solved"], body["turns"][-1]["verdict"]) == (True, "correct")
def test_a_lesson_lets_the_model_compare_and_asks_again_if_nobody_can(isolated_settings):
    from app.learning.answer_marking import InvalidAnswer
    from app.teaching.runtime import LessonRuntime

    judge = Judge()
    runtime = LessonRuntime.__new__(LessonRuntime)
    runtime.gateway = judge
    kind, _, item = ITEMS["cell"]
    item = {**item, "id": "cell", "type": kind, "verify": {"status": "verified"}}
    ask = {"kind": "item", "item_id": "cell", "purpose": "check"}
    event = {"type": "student_answer", "item_id": "cell", "value": "the powerhouse of the cell"}

    judge.opinions = ["correct"]
    result = asyncio.run(runtime._understand(event, {}, ask, item, {}))
    assert (result["verdict"], result["judged_by"]) == ("correct", "model")
    judge.opinions = ["unclear"]
    with pytest.raises(InvalidAnswer) as refused:
        asyncio.run(runtime._understand(event, {}, ask, item, {}))
    assert (refused.value.reason, refused.value.expected) == ("unjudged", {"kind": "text"})


def test_open_question_review_cards_grade_with_model_accept_dont_know_and_allow_self_rating_when_offline(judged):
    post, repository, course_id, judge = judged
    stamp = datetime.now(timezone.utc).isoformat()
    open_items = {
        "explain-card": (
            "explain",
            {
                "stem": "Explain why a pencil looks bent in water.",
                "answer": "Light changes speed and bends at the water-air surface.",
                "solution": "Light from under water refracts away from the normal on leaving water.",
                "verify": {"status": "verified"},
            },
        ),
        "steps-card": (
            "steps",
            {
                "stem": "Show the steps to solve 2x + 4 = 10.",
                "answer": "",
                "solution": "Subtract 4 to get 2x = 6, then divide by 2 to get x = 3.",
                "verify": {"status": "verified"},
            },
        ),
    }
    with repository.connection() as conn:
        for name, (kind, payload) in open_items.items():
            conn.execute(
                """INSERT INTO item_bank(id,space_id,kp_id,origin,purpose,type,item_json,verify_status,created_at)
                   VALUES (?,?,'kp-speed','generated','check',?,?,'verified',?)""",
                (name, course_id, kind, json.dumps(payload), stamp),
            )
            conn.execute(
                """INSERT INTO review_cards(id,space_id,kp_id,kind,front,back,item_ref,due_at,state,created_at,updated_at)
                   VALUES (?,?,'kp-speed','item',?,?,?,?,'active',?,?)""",
                (f"card-{name}", course_id, payload["stem"], payload["solution"], name, stamp, stamp, stamp),
            )

    # 1. Disconnected / unreachable model returns verdict="unjudged", rating=None, and unlocks self-rating
    judge.opinions = [ProviderUnavailableError(provider="test", public_detail="offline")]
    unjudged = post("/review/cards/card-explain-card/answer", {"answer": "Rays bend when leaving water."})
    assert unjudged["verdict"] == "unjudged"
    assert unjudged["rating"] is None
    assert unjudged["solution"] == open_items["explain-card"][1]["solution"]
    rated = post("/review/cards/card-explain-card/rate", {"rating": "good"})
    assert datetime.fromisoformat(rated["due_at"]) > datetime.now(timezone.utc)

    # 2. Connected model grades `steps` item (falling back to solution when answer is empty)
    judge.opinions = ["correct"]
    graded = post("/review/cards/card-steps-card/answer", {"answer": "2x = 6, so x = 3"})
    assert (graded["verdict"], graded["judged_by"], graded["rating"]) == ("correct", "model", "good")

    # 3. Both dont_know=True and typed "don't know" / "不会" / "不知道" succeed without calling the model
    judge.opinions = []
    assert post("/review/cards/card-explain-card/answer", {"answer": None, "dont_know": True})["verdict"] == "dont_know"
    for phrase in ("don't know", "不会", "不知道"):
        res = post("/review/cards/card-steps-card/answer", {"answer": phrase})
        assert (res["verdict"], res["judged_by"], res["rating"]) == ("dont_know", "exact", "again")
