"""A plan can set its own pace, and a learner can leave an open question unanswered."""
from __future__ import annotations

from copy import deepcopy

import pytest

from app.teaching.director import Decision, decide

VERIFIED = {"status": "verified"}
SHORT = {"ask_first": True, "summary_last": True, "auto_minigame": False, "test_out": False}


def _plan(**changes: object) -> dict:
    plan = {
        "deck_id": "deck",
        "pacing": dict(SHORT),
        "segments": [{
            "id": "s1", "kp_id": "page", "keypoints": ["why it looks broken", "where it really is"],
            "approaches": [
                {"kind": kind, "keypoint": "all", "outline": kind}
                for kind in ("intuition", "visual", "example", "contrast")
            ],
            "examples": [], "checks": ["c1", "c2", "c3"], "backfills": [], "slide_nos": [1],
        }],
        "practice": [],
        "items": {
            "c1": {"kp_id": "page", "keypoints": [0], "type": "numeric", "difficulty": 1, "verify": VERIFIED},
            "c2": {"kp_id": "page", "keypoints": [0, 1], "type": "numeric", "difficulty": 1, "verify": VERIFIED},
            "c3": {"kp_id": "page", "keypoints": [0, 1], "type": "numeric", "difficulty": 2, "verify": VERIFIED},
        },
    }
    plan.update(changes)
    return plan


def _start(**changes: object) -> dict:
    return {"stage": "opening", "seg_idx": 0, "kp_cursor": 0, "style_id": "guided", "deck_id": "deck", **changes}


def _run(plan: dict, state: dict, replies: dict, *, learner: dict | None = None, limit: int = 30) -> list[Decision]:
    """Play a lesson to its end. ``replies`` says what the learner does with each kind of question."""
    beats = []
    event: dict = {"type": "lesson_start"}
    for _ in range(limit):
        decision = decide(state, event, learner or {}, plan)
        state.update(deepcopy(decision.state_patch))
        if decision.move:
            beats.append(decision)
        if state["stage"] == "done":
            return beats
        ask = state.get("active_ask")
        event = {"type": "beat_done"} if ask is None else replies[ask["purpose"]](ask)
    raise AssertionError(f"The lesson did not end: {[beat.move for beat in beats]}")


def _says(purpose: str, value: str):
    return lambda ask: {"type": "ask_reply", "purpose": purpose, "value": value}


def _answers(verdict: str):
    return lambda ask: {"type": "student_answer", "item_id": ask["item_id"], "verdict": verdict}


def _presses(kind: str):
    return lambda ask: {"type": "quick_action", "kind": kind}


def test_a_short_lesson_asks_first_checks_each_point_and_ends_after_the_learners_own_words():
    beats = _run(_plan(), _start(), {
        "predict": _says("predict", "the water bends it"),
        "check": _answers("correct"),
        "summary": _says("summary", "light changes direction at the surface"),
    })

    assert [beat.move for beat in beats] == [
        "OPEN", "EXPLAIN", "CHECK", "FEEDBACK_CORRECT", "EXPLAIN", "CHECK", "FEEDBACK_CORRECT",
        "STUDENT_SUMMARY", "WRAP",
    ]
    assert beats[0].ask == {"kind": "open", "purpose": "predict"}
    assert beats[1].args["prediction"] == "the water bends it"
    assert beats[1].args["keypoint"] == 0
    assert beats[-1].args["student_summary"] == "light changes direction at the surface"
    assert beats[-1].args["summary_keypoints"] == ["why it looks broken", "where it really is"]


AHEAD = {**SHORT, "take_up": True, "ask_ahead": True}


def _ahead(**items: dict) -> dict:
    plan = _plan(pacing=dict(AHEAD))
    for item in plan["items"].values():
        item["type"] = "choice"
    for ref, change in items.items():
        plan["items"][ref] |= change
    return plan


RIGHT = {
    "predict": _says("predict", "the water bends it"), "check": _answers("correct"),
    "summary": _says("summary", "light changes direction at the surface"),
    "probe": lambda ask: {
        "type": "ask_reply", "purpose": "probe", "value": "the eye goes back in a line", "reason_verdict": "sound",
    },
}


def test_a_learner_who_has_understood_is_asked_on_and_not_told_again():
    beats = _run(_ahead(), _start(), RIGHT)

    assert [beat.move for beat in beats] == [
        "OPEN", "TAKE_UP", "EXPLAIN", "CHECK", "PROBE", "CHECK", "FEEDBACK_CORRECT", "STUDENT_SUMMARY", "WRAP",
    ]
    second, feedback = beats[5], beats[6]
    # The second question needs a point nobody has explained yet. Its reason follows the answer.
    assert second.args["item_id"] == "c2" and second.args["student_reason"] == "the eye goes back in a line"
    assert second.args["evidence"]["item_id"] == "c1" and second.args["evidence"]["verdict"] == "correct"
    assert feedback.args["still_unsaid"] == ["where it really is"]


def test_a_wrong_answer_to_the_question_ahead_brings_the_explanation_back():
    answers = iter(["correct", "dont_know", "incorrect", "correct", "correct"])
    beats = _run(_ahead(), _start(), {
        **RIGHT, "check": lambda ask: {
            "type": "student_answer", "item_id": ask["item_id"], "verdict": next(answers),
        },
    })
    moves = [beat.move for beat in beats]
    shown = moves.index("SHOW_SOLUTION")
    assert "EXPLAIN" in moves[shown:] and moves[-2:] == ["STUDENT_SUMMARY", "WRAP"]
    assert beats[moves.index("EXPLAIN", shown)].args["keypoint"] == 1


def test_without_another_question_the_rest_is_said_with_the_feedback():
    plan = _ahead()
    plan["segments"][0]["checks"] = ["c1"]
    beats = _run(plan, _start(), RIGHT)
    assert [beat.move for beat in beats] == [
        "OPEN", "TAKE_UP", "EXPLAIN", "CHECK", "PROBE", "FEEDBACK_CORRECT", "STUDENT_SUMMARY", "WRAP",
    ]
    assert beats[5].args["still_unsaid"] == ["where it really is"]


def test_questions_that_are_still_being_prepared_are_not_given_up():
    plan = _ahead()
    plan["segments"][0]["checks"], plan["preparing"] = ["c1"], True
    beats = _run(plan, _start(), RIGHT)
    assert [beat.move for beat in beats][5:7] == ["FEEDBACK_CORRECT", "EXPLAIN"]
    assert "still_unsaid" not in beats[5].args


def test_a_question_is_not_asked_when_the_explanation_before_it_was_its_answer():
    plan = _ahead(c1={"answered_by": 0}, c2={"answered_by": 1}, c3={"answered_by": 1})
    beats = _run(plan, _start(), RIGHT)
    asked_after = [
        (beats[index - 1].move, beats[index - 1].args.get("keypoint"), plan["items"][beat.args["item_id"]]["answered_by"])
        for index, beat in enumerate(beats) if beat.move == "CHECK"
    ]
    assert asked_after and all(move != "EXPLAIN" or told != answered for move, told, answered in asked_after)


def test_the_reply_to_the_opening_question_starts_the_teaching_stage():
    plan = _plan()
    state = _start()
    state.update(decide(state, {"type": "lesson_start"}, {}, plan).state_patch)
    assert state["stage"] == "opening"

    reply = decide(state, {"type": "ask_reply", "purpose": "predict", "value": "a guess"}, {}, plan)

    assert reply.move == "EXPLAIN"
    assert reply.state_patch["stage"] == "teaching"


@pytest.mark.parametrize("kind", ["skip", "show_answer", "continue", "confused", "hint"])
def test_not_knowing_the_answer_to_the_opening_question_leads_to_the_explanation(kind: str):
    plan = _plan()
    state = _start()
    state.update(decide(state, {"type": "lesson_start"}, {}, plan).state_patch)

    result = decide(state, {"type": "quick_action", "kind": kind}, {}, plan)

    assert result.move == "EXPLAIN"
    assert result.args["passed"] is True
    assert "prediction" not in result.args
    assert "evidence" not in result.args
    assert result.state_patch["active_ask"] is None
    assert result.state_patch["stage"] == "teaching"


def test_pointing_at_the_board_during_the_opening_question_still_explains_that_line():
    state = _start(active_ask={"kind": "open", "purpose": "predict", "nudged": False})
    event = {"type": "quick_action", "kind": "confused", "selected_target": {"target": "slide_main.2"}}

    result = decide(state, event, {}, _plan())

    assert result.move == "REEXPLAIN"
    assert result.args["target"] == "slide_main.2"


@pytest.mark.parametrize("purpose", ["summary", "probe", "next_step", "micro_recap", "focus_check"])
@pytest.mark.parametrize("kind", ["skip", "show_answer", "continue"])
def test_every_ungraded_question_can_be_left_open(purpose: str, kind: str):
    plan = _plan(pacing={})
    state = _start(
        stage="teaching", kp_cursor=1, active_ask={"kind": "open", "purpose": purpose, "nudged": False},
        item={"id": "c1", "hint_level": 0, "attempts": 1, "first_verdict": "correct", "evidence_deferred": True},
        items_done={"c1": "correct"},
    )

    result = decide(state, {"type": "quick_action", "kind": kind}, {}, plan)

    assert result.move not in {None, "ADJUST", "RESUME", "VERIFY_SKIP"}
    state.update(result.state_patch)
    waiting = state.get("active_ask")
    assert waiting is None or waiting["purpose"] != purpose


def test_leaving_the_why_question_open_explains_the_reason_and_asks_again_in_another_form():
    plan = _plan()
    plan["items"]["c2"]["variant_of"] = "c1"
    state = _start(
        stage="teaching", kp_cursor=2, active_ask={"kind": "open", "purpose": "probe", "nudged": False},
        item={"id": "c1", "hint_level": 0, "attempts": 1, "first_verdict": "correct", "evidence_deferred": True},
        items_done={"c1": "correct"},
    )

    result = decide(state, {"type": "quick_action", "kind": "skip"}, {}, plan)

    assert result.move == "FEEDBACK_PARTIAL"
    assert result.args["passed"] is True
    assert result.args["evidence"]["verdict"] == "partial"
    assert result.state_patch["queued"][0]["args"] == {"item_id": "c2"}


def test_a_short_lesson_without_any_checked_question_still_ends_in_order():
    plan = _plan(items={})
    plan["segments"][0]["checks"] = []

    beats = _run(plan, _start(), {"predict": _presses("skip"), "summary": _presses("skip")})

    assert [beat.move for beat in beats] == ["OPEN", "EXPLAIN", "EXPLAIN", "STUDENT_SUMMARY", "WRAP"]
    assert beats[-1].args["passed"] is True


def test_questions_that_arrive_during_the_summary_are_still_asked_once():
    plan = _plan()
    late = plan["segments"][0]["checks"]
    plan["segments"][0]["checks"] = []

    def summary(ask: dict) -> dict:
        plan["segments"][0]["checks"] = late[:1]
        return {"type": "ask_reply", "purpose": "summary", "value": "in my words"}

    beats = _run(plan, _start(), {
        "predict": _says("predict", "?"), "summary": summary, "check": _answers("correct"),
    })

    assert [beat.move for beat in beats] == [
        "OPEN", "EXPLAIN", "EXPLAIN", "STUDENT_SUMMARY", "TRANSITION", "CHECK", "FEEDBACK_CORRECT", "WRAP",
    ]
    assert beats[4].args["continues"] is True
    assert beats[4].args["student_summary"] == "in my words"


def test_a_page_asked_about_again_is_explained_again_and_not_turned_into_a_test():
    beats = _run(_plan(), _start(), {
        "predict": _says("predict", "?"), "check": _answers("correct"), "summary": _presses("skip"),
    }, learner={"mastery": {"page": {"p": 0.95}}})

    assert [beat.move for beat in beats][:2] == ["OPEN", "EXPLAIN"]
    assert "VERIFY_SKIP" not in [beat.move for beat in beats]


def test_a_plan_without_a_pace_of_its_own_keeps_the_course_rhythm():
    plan = _plan(pacing=None)

    opening = decide(_start(), {"type": "lesson_start"}, {}, plan)
    out_of_questions = decide(
        _start(stage="teaching", kp_cursor=2, items_done={"c1": "correct", "c2": "revealed", "c3": "revealed"}),
        {"type": "beat_done"}, {}, plan,
    )
    after_the_game = decide(
        _start(
            stage="teaching", kp_cursor=2, minigame_segs=[0],
            items_done={"c1": "correct", "c2": "revealed", "c3": "revealed"},
        ),
        {"type": "beat_done"}, {}, plan,
    )

    assert opening.ask is None
    assert out_of_questions.move == "MINIGAME"
    assert after_the_game.move == "TRANSITION"
    assert after_the_game.args == {"needs_practice": True}
