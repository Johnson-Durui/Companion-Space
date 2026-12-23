from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from typing import Any, Mapping

from app.teaching.timers import focus_thresholds
from app.teaching.understanding import canonical_item_difficulty

State = Mapping[str, Any]
Event = Mapping[str, Any]
LessonPlan = Mapping[str, Any]
VALID_STYLES = frozenset({"guided", "direct", "analogy", "exam", "rigorous"})
VALID_MINIGAME_MECHANICS = frozenset({
    "auto", "concept_match", "sequence_order", "bucket_sort", "spot_error", "speed_blitz", "playable_world",
})
# Questions without a grade. A learner may leave one unanswered and go on.
_PASSABLE_ASKS = frozenset({"predict", "summary", "probe", "next_step", "micro_recap", "focus_check"})


@dataclass(frozen=True, slots=True)
class Decision:
    move: str | None
    args: dict[str, Any]
    ask: dict[str, Any] | None
    state_patch: dict[str, Any]


class Director:
    @staticmethod
    def decide(state: State, event: Event, learner: Mapping[str, Any], plan: LessonPlan) -> Decision:
        return decide(state, event, learner, plan)


def decide(state: State, event: Event, learner: Mapping[str, Any], plan: LessonPlan) -> Decision:
    """Return the next deterministic teaching action without mutating its inputs."""
    current = deepcopy(dict(state))
    event = _flatten_event(event)
    event_type = str(event.get("type", "unknown"))
    patch: dict[str, Any] = {}

    if event_type == "lesson_resume":
        if current.get("active_ask"):
            ask = deepcopy(current["active_ask"])
            ask.pop("asked_seq", None)
            ask["nudged"] = False
            return Decision(None, {"reissue_ask": True}, ask, {"active_ask": ask})
        event_type = "beat_done"

    if event_type == "interrupt":
        patch["heard"] = {"gen": event.get("gen", 0), "seq": event.get("heard_seq", 0)}
        pending = current.get("pending_beat")
        if pending and float(event.get("heard_fraction", 0)) >= 0.7:
            _commit_pending(current, patch)
        elif pending:
            patch["pending_beat"] = None
        return Decision(None, {}, None, patch)

    active_ask = current.get("active_ask")
    active_item = active_ask if isinstance(active_ask, Mapping) and active_ask.get("kind") == "item" else None

    if event_type == "student_answer" and (
        not active_item
        or event.get("item_id") != active_item.get("item_id")
        or active_item.get("item_id") in current.get("items_done", {})
    ):
        return Decision(None, {"judge": {"item_id": event.get("item_id"), "stale": True}}, None, {})

    if event_type == "time_up" or (event_type == "control" and event.get("action") == "end"):
        if current.get("stage") == "wrap":
            return Decision(None, {"finish": True}, None, {"stage": "done"})
        if current.get("stage") == "done":
            return Decision(None, {"finish": True}, None, {})
        if active_item and event_type == "time_up":
            return Decision(None, {}, deepcopy(active_ask), {"wrap_pending": True})
        return _move("WRAP", patch={"stage": "wrap", "wrap_pending": False, "active_ask": None, "queued": []})

    action = _quick_action(event)
    if action in {"slower", "faster"} or action.startswith("style:"):
        if action.startswith("style:"):
            style_id = action.partition(":")[2]
            if style_id not in VALID_STYLES:
                return Decision(None, {"invalid_style": style_id}, None, {})
            patch["style_id"] = style_id
        else:
            pace = str(current.get("pace", "normal"))
            levels = ("slow", "normal", "fast")
            index = levels.index(pace) if pace in levels else 1
            index += -1 if action == "slower" else 1
            patch["pace"] = levels[max(0, min(index, len(levels) - 1))]
        _queue_resume(patch, current)
        return _move("ADJUST", args={"action": action}, patch=patch)
    if action == "break":
        _queue_resume(patch, current)
        return _move("BREAK", ask={"kind": "ack", "purpose": "break"}, patch=patch)
    if action == "show_answer" and active_item:
        return _show_solution(current, plan, active_item, patch)
    if _passes_open_ask(action, event, active_ask):
        return _ask_reply(current, {"purpose": active_ask["purpose"], "passed": True}, learner, plan, patch)
    if action == "hint" and active_item:
        return _hint(current, active_item, patch)
    if action == "hint":
        action = "confused"
    if action == "confused":
        selected_target = _selected_target_id(event)
        if selected_target:
            return _reexplain_step(current, learner, plan, patch, selected_target, event)
        if current.get("stage") == "practice" and active_item:
            return _hint(current, active_item, patch)
        return _confused(current, learner, plan, patch)
    if action == "example":
        _queue_resume(patch, current)
        example = _unused_example(current, plan)
        if example:
            return _pending_move("EXAMPLE", current, {"example": example}, patch)
        return _reexplain(current, learner, plan, patch)
    if action == "repeat":
        _queue_resume(patch, current)
        return _pending_move("REPEAT", current, {}, patch)
    if action.startswith("locate:"):
        target = action.partition(":")[2]
        return _reexplain_step(current, learner, plan, patch, target, event)
    if action.startswith("slide_explain:"):
        raw_slide = action.partition(":")[2].strip()
        if raw_slide.isascii() and raw_slide.isdecimal() and 1 <= int(raw_slide) <= 500:
            slide_no = int(raw_slide)
            _queue_resume(patch, current)
            patch["slide_no"] = slide_no
            return _move("EXPLAIN_SLIDE", args={"slide_no": slide_no}, patch=patch)
    if action == "minigame" or action.startswith("minigame:"):
        req_mech = action.partition(":")[2].strip() if ":" in action else "auto"
        if req_mech in VALID_MINIGAME_MECHANICS:
            _queue_resume(patch, current)
            mg_args: dict[str, Any] = {"mechanic": req_mech}
            if type(event.get("slide_no")) is int and 1 <= event["slide_no"] <= 500:
                mg_args["slide_no"] = event["slide_no"]
            return _move(
                "MINIGAME",
                args=mg_args,
                ask={"kind": "minigame", "purpose": "minigame"},
                patch=patch,
            )
    if action == "skip":
        return _skip(current, learner, plan, patch)
    if action == "continue" and isinstance(active_ask, Mapping) and active_ask.get("purpose") in {"break", "focus_break", "minigame"}:
        return _ask_reply(current, {"purpose": active_ask.get("purpose"), "value": "continue"}, learner, plan, patch)

    if event_type == "focus_event":
        return _focus_event(current, event, plan, patch)

    if event_type == "micro_check_due":
        return _micro_check_due(current, event, plan, patch)

    if event_type == "ask_reply":
        return _ask_reply(current, event, learner, plan, patch)

    if event_type == "student_utterance":
        intent = str(event.get("intent") or event.get("understanding", {}).get("intent", "unclear"))
        selected_target = _selected_target_id(event)
        if selected_target and intent in {"question", "confusion"}:
            patch.update({"offtopic_streak": 0, "unclear_streak": 0})
            return _reexplain_step(current, learner, plan, patch, selected_target, event)
        if intent == "question":
            _queue_resume(patch, current)
            patch.update({"offtopic_streak": 0, "unclear_streak": 0})
            return _move("ANSWER_QUESTION", args={"question": event.get("text")}, patch=patch)
        if intent == "confusion":
            return _confused(current, learner, plan, patch)
        if intent == "unclear":
            count = int(current.get("unclear_streak", 0)) + 1
            patch["unclear_streak"] = count
            return _move("CLARIFY" if count < 2 else "RESUME", args={"input_fallback": count >= 2}, ask=deepcopy(active_ask), patch=patch)
        count = int(current.get("offtopic_streak", 0)) + 1
        patch["offtopic_streak"] = count
        return _move("RESUME" if count < 3 else None, args={"offtopic": True}, ask=deepcopy(active_ask), patch=patch)

    if event_type == "silence" and active_ask:
        if not active_ask.get("nudged"):
            ask = deepcopy(active_ask)
            ask["nudged"] = True
            return _move("NUDGE", ask=deepcopy(active_ask), patch={"active_ask": ask})
        return Decision(None, {}, None, {"status": "paused"})

    if event_type == "student_answer":
        return _answer(current, event, learner, plan, patch)

    if event_type == "lesson_start" and current.get("stage") == "opening":
        prereq = _lowest_mastery_backfill(learner, plan)
        if prereq:
            item_id = prereq.get("check")
            ask = _item_ask(str(item_id), "prereq")
            return _move("OPEN", ask=ask, patch=_ask_patch(ask))
        if _pacing(plan).get("ask_first"):
            return _move("OPEN", ask={"kind": "open", "purpose": "predict"}, patch={"predicted_kp": True})
        return _move("OPEN")

    if event_type == "beat_done":
        _commit_pending(current, patch)
        current.update(deepcopy(patch))
        if not current.get("active_ask") and current.get("queued"):
            queued = deepcopy(current["queued"])
            next_decision = queued.pop(0)
            patch["queued"] = queued
            patch.update(deepcopy(next_decision.get("state_patch", {})))
            ask = deepcopy(next_decision.get("ask"))
            if ask is not None and not patch.get("active_ask"):
                patch["active_ask"] = {**ask, "nudged": False}
            return Decision(next_decision.get("move"), next_decision.get("args", {}), ask, patch)
        stage = current.get("stage")
        if stage == "opening":
            patch["stage"] = "teaching"
            current["stage"] = "teaching"
            return _teaching_next(current, learner, plan, patch)
        if stage == "teaching":
            return _teaching_next(current, learner, plan, patch)
        if stage == "practice":
            item_id = _next_practice(current, plan)
            if item_id:
                ask = _item_ask(item_id, "practice")
                item = _item_state(item_id, hint_level=1)
                return _move("PRACTICE_ITEM", args={"item_id": item_id}, ask=ask, patch={**patch, **_ask_patch(ask, item)})
            return _move("WRAP", patch={**patch, "stage": "wrap"})
        if stage == "wrap":
            return Decision(None, {"finish": True}, None, {**patch, "stage": "done"})
        if stage == "done":
            return Decision(None, {"finish": True}, None, patch)

    if active_ask:
        return _move("RESUME", ask=deepcopy(active_ask), patch=patch)
    return Decision(None, {"director_unmatched": True}, None, patch)


def _ask_reply(
    current: dict[str, Any],
    event: Event,
    learner: Mapping[str, Any],
    plan: LessonPlan,
    patch: dict[str, Any],
) -> Decision:
    active = current.get("active_ask")
    purpose = str(event.get("purpose", ""))
    if not isinstance(active, Mapping) or active.get("kind") == "item" or purpose != active.get("purpose"):
        return Decision(None, {"reply_stale": True, "purpose": purpose}, None, {})
    patch.update({"active_ask": None, "offtopic_streak": 0, "unclear_streak": 0})
    # The learner left the question open. That is no mistake and no evidence.
    passed = bool(event.get("passed"))

    if purpose == "predict":
        if current.get("stage") == "opening":
            patch["stage"] = "teaching"
        if _pacing(plan).get("take_up") and not passed:
            return _move("TAKE_UP", args={
                "prediction": event.get("value"), "prediction_prompt": active.get("spoken_prompt", []),
            }, patch=patch)
        approach = _next_approach(current, learner, plan, patch)
        return _pending_move(
            "EXPLAIN",
            current,
            {
                "keypoint": current.get("kp_cursor", 0),
                "approach": approach,
                **({"passed": True} if passed else {"prediction": event.get("value")}),
                "prediction_prompt": active.get("spoken_prompt", []),
            },
            patch,
        )

    if purpose == "summary":
        report = {
            **({"passed": True} if passed else {
                "summary_omissions": deepcopy(event.get("omissions", [])),
                "student_summary": event.get("value"),
            }),
            "summary_keypoints": _segment(current, plan).get("keypoints", []),
        }
        if _pacing(plan).get("summary_last") and not current.get("items_done") and _select_check(current, plan):
            # The questions of a short lesson can arrive after its last explanation. One still belongs in it.
            return _move("TRANSITION", args={**report, "continues": True}, patch=patch)
        return _leave_segment(current, plan, patch, report)

    if purpose == "probe":
        item = deepcopy(current.get("item") or {})
        item_id = str(item.get("id", event.get("item_id", "")))
        sound = event.get("reason_verdict") == "sound"
        evidence = {
            "record": True,
            "item_id": item_id,
            "purpose": "probe",
            "verdict": "correct" if sound else "partial",
            "hint_level": item.get("hint_level", 0),
        }
        item["evidence_deferred"] = False
        patch["item"] = item
        if sound:
            patch.update(
                {
                    "seg_clean_streak": int(current.get("seg_clean_streak", 0)) + 1,
                    "confusion_streak": 0,
                    "failed_items": 0,
                }
            )
            _queue_wrap_if_pending(current, patch)
            return _after_a_right_answer(current, plan, patch, {"evidence": evidence}, reason=event.get("value"))
        variant = _variant_for(item_id, current, plan)
        if variant:
            ask = _item_ask(variant, "check")
            patch["queued"] = [
                {
                    "move": "CHECK",
                    "args": {"item_id": variant},
                    "ask": ask,
                    "state_patch": _ask_patch(ask),
                }
            ]
        _queue_wrap_if_pending(current, patch)
        return _move(
            "FEEDBACK_PARTIAL",
            args={"evidence": evidence, "explain_reason": True, **({"passed": True} if passed else {})},
            patch=patch,
        )

    if purpose in {"break", "focus_break"}:
        choice = str(event.get("value", "continue"))
        if choice in {"end", "today_end"}:
            return _move("WRAP", patch={**patch, "queued": [], "stage": "wrap", "wrap_pending": False})
        if choice == "easier":
            original = _queued_resume_ask(current)
            excluded = original.get("item_id") if original else None
            item_id = _select_check(current, plan, exclude={excluded} if excluded else set())
            if item_id:
                ask = _item_ask(item_id, "check")
                return _move(
                    "CHECK",
                    args={"item_id": item_id, "prefer_difficulty": 1},
                    ask=ask,
                    patch={**patch, "queued": [], **_ask_patch(ask)},
                )
            example = _unused_example(current, plan)
            if example:
                return _pending_move("EXAMPLE", current, {"example": example}, {**patch, "queued": []})
        resumed = _pop_queued(current, patch)
        if resumed:
            return resumed
        return Decision(None, {"continue": True}, None, patch)

    if purpose == "next_step":
        # Ungraded step-completion prompt after line-anchored REEXPLAIN: strictly ZERO mastery evidence.
        approach = _next_approach(current, learner, plan, patch)
        args: dict[str, Any] = {
            "keypoint": max(0, int(current.get("kp_cursor", 0)) - 1),
            "approach": approach,
            **({"passed": True} if passed else {"student_next_step": event.get("value")}),
            "next_step_prompt": active.get("spoken_prompt", []),
        }
        if isinstance(active.get("target"), str) and active["target"]:
            args["target"] = active["target"]
        return _move("EXPLAIN", args=args, patch=patch)

    if purpose in {"micro_recap", "focus_check", "minigame"}:
        # Ungraded focus/recap reply or self-graded minigame completion: zero duplicate director evidence.
        resumed = _pop_queued(current, patch)
        if resumed:
            return resumed
        current.update(deepcopy(patch))
        if current.get("stage") == "opening":
            patch["stage"] = "teaching"
            current["stage"] = "teaching"
        if current.get("stage") == "practice":
            item_id = _next_practice(current, plan)
            if item_id:
                ask = _item_ask(item_id, "practice")
                item = _item_state(item_id, hint_level=1)
                return _move("PRACTICE_ITEM", args={"item_id": item_id}, ask=ask, patch={**patch, **_ask_patch(ask, item)})
            return _move("WRAP", patch={**patch, "stage": "wrap"})
        return _teaching_next(current, learner, plan, patch)

    return Decision(None, {"reply_stale": True, "purpose": purpose}, None, {})


def _answer(current: dict[str, Any], event: Event, learner: Mapping[str, Any], plan: LessonPlan, patch: dict[str, Any]) -> Decision:
    active = deepcopy(current["active_ask"])
    purpose = str(active.get("purpose"))
    verdict = str(event.get("verdict", "incorrect"))
    item = deepcopy(current.get("item") or _item_state(str(active["item_id"])))
    first = item.get("first_verdict") is None
    item["attempts"] = int(item.get("attempts", 0)) + 1
    if first:
        item["first_verdict"] = verdict
    patch.update({"item": item, "offtopic_streak": 0, "unclear_streak": 0})
    evidence = {"record": first, "item_id": active["item_id"], "purpose": purpose, "verdict": verdict, "hint_level": item.get("hint_level", 0)}

    if purpose == "prereq":
        patch.update({"stage": "teaching", "active_ask": None})
        if verdict == "correct":
            return _move("FEEDBACK_CORRECT", args={"evidence": evidence}, patch=patch)
        return _move("BACKFILL", args={"kp_id": _item(plan, active["item_id"]).get("kp_id"), "evidence": evidence}, patch=patch)

    if purpose == "backfill":
        patch.update(
            {
                "active_ask": None,
                "backfill": None,
                "items_done": {
                    **current.get("items_done", {}),
                    active["item_id"]: "correct" if verdict == "correct" else "revealed",
                },
            }
        )
        if verdict == "correct":
            return _move("FEEDBACK_CORRECT", args={"evidence": evidence}, patch=patch)
        result = _show_solution(current, plan, active, patch)
        return Decision(result.move, {**result.args, "evidence": evidence}, result.ask, result.state_patch)

    if purpose == "verify_skip":
        patch["active_ask"] = None
        patch["skip_used"] = True
        if verdict == "correct":
            patch["segment_passed_by_skip"] = True
            return _move("FEEDBACK_CORRECT", args={"evidence": evidence}, patch=patch)
        return _move("ADJUST", args={"evidence": evidence}, patch=patch)

    if verdict == "correct":
        patch["items_done"] = {**current.get("items_done", {}), active["item_id"]: "correct"}
        patch["active_ask"] = None
        if first and int(item.get("hint_level", 0)) == 0:
            kp_id = _item(plan, active["item_id"]).get("kp_id")
            objective = _item(plan, active["item_id"]).get("type") in {"choice", "multi"}
            if objective and _mastery(learner, kp_id) < 0.6 and not current.get("probed_seg"):
                item["evidence_deferred"] = True
                patch.update({"item": item, "probed_seg": True})
                return _move("PROBE", args={"evidence": {**evidence, "record": False}}, ask={"kind": "open", "purpose": "probe"}, patch=patch)
            patch.update({"seg_clean_streak": int(current.get("seg_clean_streak", 0)) + 1, "confusion_streak": 0, "failed_items": 0})
            _queue_wrap_if_pending(current, patch)
            return _after_a_right_answer(current, plan, patch, {"evidence": evidence})
        elif not first and not current.get("wrap_pending"):
            variant = _variant_for(active["item_id"], current, plan)
            if variant:
                ask = _item_ask(variant, "check")
                patch["queued"] = [
                    {"move": "CHECK", "args": {"item_id": variant}, "ask": ask, "state_patch": _ask_patch(ask)},
                    *current.get("queued", []),
                ]
        _queue_wrap_if_pending(current, patch)
        return _move("FEEDBACK_CORRECT", args={"evidence": evidence}, patch=patch)

    if verdict == "partial" and int(item["attempts"]) < 2:
        return _move("FEEDBACK_PARTIAL", args={"evidence": evidence}, ask=active, patch=patch)

    patch["seg_clean_streak"] = 0
    next_level = int(item.get("hint_level", 0)) + 1
    if verdict == "dont_know":
        next_level = max(next_level, 2)
    if next_level <= 2:
        item["hint_level"] = next_level
        patch["item"] = item
        return _move("HINT", args={"item_id": active["item_id"], "level": next_level, "evidence": evidence}, ask=active, patch=patch)
    result = _show_solution(current, plan, active, patch)
    return Decision(result.move, {**result.args, "evidence": evidence}, result.ask, result.state_patch)


def _teaching_next(current: dict[str, Any], learner: Mapping[str, Any], plan: LessonPlan, patch: dict[str, Any]) -> Decision:
    segments = plan.get("segments", [])
    seg_idx = int(current.get("seg_idx", 0))
    if seg_idx >= len(segments):
        item_id = _next_practice(current, plan)
        if item_id:
            ask = _item_ask(item_id, "practice")
            item = _item_state(item_id, hint_level=1)
            return _move("PRACTICE_ITEM", args={"item_id": item_id}, ask=ask, patch={**patch, "stage": "practice", **_ask_patch(ask, item)})
        return _move("WRAP", patch={**patch, "stage": "wrap"})
    segment = segments[seg_idx]
    pacing = _pacing(plan)
    latest_keypoint = int(current.get("kp_cursor", 0)) - 1
    just_told = latest_keypoint if int(current.get("explains_since_check", 0)) >= 1 else None
    if just_told is not None:
        item_id = _select_check(
            current,
            plan,
            prefer_keypoint=latest_keypoint if latest_keypoint >= 0 else None,
            just_told=just_told,
        )
        if item_id:
            ask = _item_ask(item_id, "check")
            return _move("CHECK", args={"item_id": item_id}, ask=ask, patch={**patch, "explains_since_check": 0, **_ask_patch(ask)})
    cursor = int(current.get("kp_cursor", 0))
    keypoints = segment.get("keypoints", [])
    if cursor < len(keypoints):
        if (
            cursor == 0
            and pacing.get("test_out", True)
            and not current.get("skip_used")
            and _mastery(learner, segment.get("kp_id")) >= 0.7
        ):
            item_id = _select_check(current, plan, allow_all_keypoints=True, objective_only=True, highest=True)
            if item_id:
                ask = _item_ask(item_id, "verify_skip")
                return _move("VERIFY_SKIP", args={"item_id": item_id}, ask=ask, patch={**patch, **_ask_patch(ask)})
        if current.get("style_id") == "guided" and _mastery(learner, segment.get("kp_id")) >= 0.4 and not current.get("predicted_kp"):
            return _move("PREDICT", ask={"kind": "open", "purpose": "predict"}, patch={**patch, "predicted_kp": True})
        approach = _next_approach(current, learner, plan, patch)
        slide_nos = segment.get("slide_nos")
        if isinstance(slide_nos, list) and slide_nos:
            target_slide = slide_nos[min(cursor, len(slide_nos) - 1)]
            if isinstance(target_slide, int) and target_slide >= 1:
                patch["slide_no"] = target_slide
        return _pending_move("EXPLAIN", current, {"keypoint": cursor, "approach": approach}, patch)
    summary_last = bool(pacing.get("summary_last")) and seg_idx + 1 == len(segments)
    if int(current.get("seg_clean_streak", 0)) >= 2:
        if summary_last and not current.get("summary_asked"):
            return _ask_summary(patch)
        if (seg_idx + 1) % 2 == 0 and not summary_last:
            return _move("STUDENT_SUMMARY", ask={"kind": "summary", "purpose": "summary"}, patch=patch)
        return _leave_segment(current, plan, patch)
    item_id = _select_check(current, plan, just_told=just_told)
    if item_id:
        ask = _item_ask(item_id, "check")
        return _move("CHECK", args={"item_id": item_id}, ask=ask, patch={**patch, **_ask_patch(ask)})
    minigame_segs = list(current.get("minigame_segs") or [])
    seg_mg = segment.get("minigame")
    if (
        pacing.get("auto_minigame", True)
        and seg_idx not in minigame_segs
        and (seg_mg or current.get("deck_id") or plan.get("deck_id"))
    ):
        chosen_mech = seg_mg if isinstance(seg_mg, str) and seg_mg in VALID_MINIGAME_MECHANICS else "auto"
        return _move(
            "MINIGAME",
            args={"mechanic": chosen_mech},
            ask={"kind": "minigame", "purpose": "minigame"},
            patch={**patch, "minigame_segs": [*minigame_segs, seg_idx]},
        )
    if summary_last and not current.get("summary_asked"):
        return _ask_summary(patch)
    return _leave_segment(current, plan, patch, {"needs_practice": True})


def _pacing(plan: LessonPlan) -> Mapping[str, Any]:
    """The pace a plan sets for itself. A plan without one runs the way every course lesson does.

    ask_first      open with one small question and explain after the reply
    take_up        answer that reply in a beat of its own, before anything is explained
    ask_ahead      after a right answer with a sound reason ask on; explain only what that brings to light
    summary_last   ask for the learner's own words once before the lesson closes
    auto_minigame  offer a game when the questions have run out (default: yes)
    test_out       let a learner who seems to know the point skip it with a question (default: yes)
    reteach        after two questions that went wrong explain once more in another way (default: offer a break)
    """
    pacing = plan.get("pacing")
    return pacing if isinstance(pacing, Mapping) else {}


def _after_a_right_answer(
    current: Mapping[str, Any], plan: LessonPlan, patch: dict[str, Any], args: dict[str, Any], *, reason: Any = None,
) -> Decision:
    """Say what was right. With ``ask_ahead`` a learner who has understood is asked on, not told again.

    The next question then comes before its point is explained, and what is still unsaid goes into the
    feedback on the last answer. Two right answers in a row are enough for a short lesson.
    """
    feedback = _move("FEEDBACK_CORRECT", args=args, patch=patch)
    now = {**current, **patch}
    if not _pacing(plan).get("ask_ahead") or now.get("queued") or now.get("wrap_pending"):
        return feedback
    cursor = int(now.get("kp_cursor", 0))
    if int(now.get("seg_clean_streak", 0)) < 2:
        item_id = _select_check(now, plan, allow_all_keypoints=True, prefer_keypoint=cursor)
        if item_id:
            ask = _item_ask(item_id, "check")
            return _move(
                "CHECK",
                args={**args, "item_id": item_id, "after_right": True, **({"student_reason": reason} if reason else {})},
                ask=ask,
                patch={**patch, "explains_since_check": 0, **_ask_patch(ask)},
            )
        if plan.get("preparing"):
            return feedback
    unsaid = list(_segment(now, plan).get("keypoints", []))[cursor:]
    if not unsaid:
        return feedback
    return _move(
        "FEEDBACK_CORRECT", args={**args, "still_unsaid": unsaid}, patch={**patch, "kp_cursor": cursor + len(unsaid)},
    )


def _passes_open_ask(action: str, event: Event, active_ask: Any) -> bool:
    if not isinstance(active_ask, Mapping) or active_ask.get("kind") == "item":
        return False
    purpose = active_ask.get("purpose")
    if action in {"skip", "show_answer", "continue"}:
        return purpose in _PASSABLE_ASKS
    # "No idea" is a fair answer to a guess. What helps then is the explanation itself.
    return purpose == "predict" and action in {"confused", "hint"} and not _selected_target_id(event)


def _ask_summary(patch: dict[str, Any]) -> Decision:
    return _move(
        "STUDENT_SUMMARY", ask={"kind": "summary", "purpose": "summary"}, patch={**patch, "summary_asked": True},
    )


def _leave_segment(
    current: Mapping[str, Any], plan: LessonPlan, patch: dict[str, Any], args: dict[str, Any] | None = None,
) -> Decision:
    """Go on to the next segment. A short lesson closes at once, without a bridge to nothing."""
    seg_idx = int(current.get("seg_idx", 0))
    onward = {**patch, "seg_idx": seg_idx + 1, **_new_segment_patch()}
    last = seg_idx + 1 >= len(plan.get("segments", []))
    if last and _pacing(plan).get("summary_last") and not _next_practice(current, plan):
        return _move("WRAP", args=args, patch={**onward, "stage": "wrap"})
    return _move("TRANSITION", args=args, patch=onward)


def _confused(current: dict[str, Any], learner: Mapping[str, Any], plan: LessonPlan, patch: dict[str, Any]) -> Decision:
    count = int(current.get("confusion_streak", 0)) + 1
    patch["confusion_streak"] = count
    _queue_resume(patch, current)
    segment = _segment(current, plan)
    if count == 3:
        candidates = [entry for entry in segment.get("backfills", []) if entry.get("kp_id") not in current.get("backfilled", [])]
        if candidates:
            backfill = min(candidates, key=lambda entry: _mastery(learner, entry.get("kp_id")))
            item_id = str(backfill["check"])
            ask = _item_ask(item_id, "backfill")
            patch.update({"backfilled": [*current.get("backfilled", []), backfill["kp_id"]], "backfill": {"kp_id": backfill["kp_id"], "return": {"seg_idx": current.get("seg_idx", 0), "kp_cursor": current.get("kp_cursor", 0), "item_id": (current.get("active_ask") or {}).get("item_id")}}, **_ask_patch(ask)})
            return _move("BACKFILL", args={"kp_id": backfill["kp_id"]}, ask=ask, patch=patch)
    return _reexplain(current, learner, plan, patch)


def _selected_target_id(event: Mapping[str, Any]) -> str | None:
    raw = event.get("selected_target")
    if isinstance(raw, Mapping):
        target = raw.get("target")
        if isinstance(target, str) and target.strip():
            return target.strip()
        block_id = raw.get("block_id")
        line = raw.get("line")
        if isinstance(block_id, str) and block_id.strip():
            return f"{block_id.strip()}.{line}" if type(line) is int and line >= 1 else block_id.strip()
    elif isinstance(raw, str) and raw.strip():
        return raw.strip()
    return None


def _reexplain(current: dict[str, Any], learner: Mapping[str, Any], plan: LessonPlan, patch: dict[str, Any]) -> Decision:
    approach = _next_approach(current, learner, plan, patch)
    if approach.get("kind") in current.get("approaches_used", []):
        patch["approaches_used"] = []
    return _pending_move("REEXPLAIN", current, {"approach": approach}, patch)


def _reexplain_step(
    current: dict[str, Any],
    learner: Mapping[str, Any],
    plan: LessonPlan,
    patch: dict[str, Any],
    target: str,
    event: Mapping[str, Any],
) -> Decision:
    active = current.get("active_ask")
    if isinstance(active, Mapping) and active.get("purpose") != "next_step":
        _queue_resume(patch, current)
    approach = _next_approach(current, learner, plan, patch)
    used = list(current.get("approaches_used", []))
    if approach.get("kind") in used:
        used = []
    if approach.get("kind"):
        used = [*used, approach["kind"]]
    patch["approaches_used"] = used
    patch["approach_stat_recorded"] = False
    args: dict[str, Any] = {"approach": approach, "target": target}
    question = event.get("text")
    if isinstance(question, str) and question.strip():
        args["student_question"] = question.strip()
    raw_selected = event.get("selected_target")
    if isinstance(raw_selected, Mapping) and isinstance(raw_selected.get("text"), str) and raw_selected["text"].strip():
        args["selected_text"] = raw_selected["text"].strip()
    ask: dict[str, Any] = {"kind": "open", "purpose": "next_step", "target": target}
    return _move("REEXPLAIN", args=args, ask=ask, patch=patch)


def _hint(current: dict[str, Any], active_item: Mapping[str, Any], patch: dict[str, Any]) -> Decision:
    item = deepcopy(current.get("item") or _item_state(str(active_item["item_id"])))
    level = int(item.get("hint_level", 0))
    if level >= 2:
        return _move("RESUME", args={"hint_limit": True}, ask=deepcopy(active_item), patch=patch)
    item["hint_level"] = level + 1
    patch["item"] = item
    return _move("HINT", args={"item_id": active_item["item_id"], "level": level + 1}, ask=deepcopy(active_item), patch=patch)


def _show_solution(current: dict[str, Any], plan: LessonPlan, active_item: Mapping[str, Any], patch: dict[str, Any]) -> Decision:
    item_id = str(active_item["item_id"])
    item = deepcopy(current.get("item") or _item_state(item_id))
    first = item.get("first_verdict") is None
    if first:
        item["first_verdict"] = "revealed"
    evidence = {
        "record": first,
        "item_id": item_id,
        "purpose": active_item.get("purpose"),
        "verdict": "revealed",
        "hint_level": item.get("hint_level", 0),
    }
    patch.update(
        {
            "active_ask": None,
            "item": item,
            "items_done": {**current.get("items_done", {}), item_id: "revealed"},
            "failed_items": int(current.get("failed_items", 0)) + 1,
        }
    )
    variant = (
        None
        if current.get("wrap_pending") or active_item.get("purpose") in {"backfill", "prereq"}
        else _variant_for(item_id, current, plan)
    )
    failed_items = int(patch["failed_items"])
    if failed_items >= 2 and not current.get("wrap_pending") and _pacing(plan).get("reteach"):
        again: dict[str, Any] = {"failed_items": 0}
        explained = _pending_move("REEXPLAIN", current, {"approach": _next_approach(current, {}, plan, again)}, again)
        patch["queued"] = [
            {"move": explained.move, "args": explained.args, "ask": None, "state_patch": explained.state_patch},
        ]
    elif failed_items >= 2 and not current.get("wrap_pending"):
        break_ask = {"kind": "ack", "purpose": "break"}
        queued = [
            {
                "move": "BREAK",
                "args": {},
                "ask": break_ask,
                "state_patch": {"active_ask": {**break_ask, "nudged": False}},
            }
        ]
        if variant:
            ask = _item_ask(variant, "check")
            queued.append(
                {
                    "move": "CHECK",
                    "args": {"item_id": variant, "prefer_difficulty": 1},
                    "ask": ask,
                    "state_patch": _ask_patch(ask),
                }
            )
        patch["queued"] = queued
    elif variant:
        ask = _item_ask(variant, "check")
        patch["queued"] = [{"move": "CHECK", "args": {"item_id": variant}, "ask": ask, "state_patch": _ask_patch(ask)}]
    _queue_wrap_if_pending(current, patch)
    return _move("SHOW_SOLUTION", args={"item_id": item_id, "evidence": evidence}, patch=patch)


def _skip(current: dict[str, Any], learner: Mapping[str, Any], plan: LessonPlan, patch: dict[str, Any]) -> Decision:
    active = current.get("active_ask")
    if isinstance(active, Mapping) and active.get("purpose") == "minigame":
        return _ask_reply(current, {"purpose": "minigame", "value": "skipped"}, learner, plan, patch)
    if current.get("stage") == "teaching" and not current.get("skip_used"):
        item_id = _select_check(current, plan, allow_all_keypoints=True, objective_only=True, highest=True)
        if item_id:
            ask = _item_ask(item_id, "verify_skip")
            return _move("VERIFY_SKIP", args={"item_id": item_id}, ask=ask, patch={**patch, **_ask_patch(ask)})
    if current.get("stage") == "practice" and isinstance(active, Mapping) and active.get("kind") == "item":
        item_id = active["item_id"]
        return _move(None, patch={"items_done": {**current.get("items_done", {}), item_id: "skipped"}, "active_ask": None})
    return _move("ADJUST", args={"skip_denied": True}, patch=patch)


def _commit_pending(current: dict[str, Any], patch: dict[str, Any]) -> None:
    pending = current.get("pending_beat")
    if not pending:
        return
    move = pending.get("move")
    patch["pending_beat"] = None
    patch["explains_since_check"] = int(current.get("explains_since_check", 0)) + 1
    if move != "REPEAT" and pending.get("kind"):
        patch["approaches_used"] = [*current.get("approaches_used", []), pending["kind"]]
        patch["approach_stat_recorded"] = False
    if move == "EXAMPLE" and pending.get("example_id"):
        patch["examples_used"] = [*current.get("examples_used", []), pending["example_id"]]
    if move == "EXPLAIN":
        patch["kp_cursor"] = int(current.get("kp_cursor", 0)) + 1


def _pending_move(move: str, current: dict[str, Any], args: dict[str, Any], patch: dict[str, Any]) -> Decision:
    pending: dict[str, Any] = {"move": move}
    approach = args.get("approach")
    if isinstance(approach, Mapping):
        pending.update({"kind": approach.get("kind"), "keypoint": current.get("kp_cursor", 0)})
    example = args.get("example")
    if isinstance(example, Mapping):
        pending["example_id"] = example.get("id")
    patch["pending_beat"] = pending
    return _move(move, args=args, patch=patch)


def _select_check(
    current: Mapping[str, Any],
    plan: LessonPlan,
    *,
    allow_all_keypoints: bool = False,
    objective_only: bool = False,
    highest: bool = False,
    exclude: set[str] | None = None,
    prefer_keypoint: int | None = None,
    just_told: int | None = None,
) -> str | None:
    """The easiest open question the learner is ready for.

    ``just_told`` is the keypoint explained a moment ago. A question that this explanation has already
    answered (``answered_by``) would only test whether the last sentence was heard, so it waits.
    """
    segment = _segment(current, plan)
    taught = set(range(len(segment.get("keypoints", [])))) if allow_all_keypoints else set(range(int(current.get("kp_cursor", 0))))
    candidates = []
    for item_id in segment.get("checks", []):
        item = _item(plan, item_id)
        if (
            item_id in current.get("items_done", {})
            or str(item_id) in (exclude or set())
            or item.get("verify", {}).get("status") != "verified"
        ):
            continue
        if objective_only and item.get("type") not in {"choice", "multi", "numeric", "short"}:
            continue
        if just_told is not None and item.get("answered_by") == just_told:
            continue
        if set(item.get("keypoints", [])) <= taught:
            candidates.append((canonical_item_difficulty(item.get("difficulty")), str(item_id)))
    if not candidates:
        return None
    if prefer_keypoint is not None:
        preferred = [candidate for candidate in candidates if prefer_keypoint in set(_item(plan, candidate[1]).get("keypoints", []))]
        if preferred:
            candidates = preferred
    candidates.sort(reverse=highest)
    return candidates[0][1]


def _next_approach(
    current: State, learner: Mapping[str, Any], plan: LessonPlan, patch: dict[str, Any],
) -> dict[str, Any]:
    cursor = int(current.get("kp_cursor", 0))
    approaches = [entry for entry in _segment(current, plan).get("approaches", []) if entry.get("keypoint") in {"all", cursor}]
    used = set(current.get("approaches_used", []))
    available = [entry for entry in approaches if entry.get("kind") not in used]
    pool = available or approaches
    # A new segment resets local progress, but the learner just heard the previous explanation.
    recent = current.get("recent_approaches", [])
    fresh = [entry for entry in pool if entry.get("kind") not in recent]
    stats = learner.get("approach_stats", {})
    selected = max(
        fresh or pool, key=lambda entry: _approach_score(stats.get(entry.get("kind"), {})),
        default={"kind": "intuition", "keypoint": cursor},
    )
    patch["recent_approaches"] = [*recent[-2:], selected["kind"]]
    return deepcopy(selected)


def _approach_score(stats: Any) -> float:
    if not isinstance(stats, Mapping) or not stats.get("n"):
        return 0.5
    return (float(stats.get("success", 0)) + 1) / (float(stats["n"]) + 2)


def _unused_example(current: Mapping[str, Any], plan: LessonPlan) -> dict[str, Any] | None:
    used = set(current.get("examples_used", []))
    for example in _segment(current, plan).get("examples", []):
        if example.get("id") not in used and example.get("verify", {}).get("status") == "verified":
            return deepcopy(example)
    return None


def _variant_for(item_id: str, current: Mapping[str, Any], plan: LessonPlan) -> str | None:
    taught = set(range(int(current.get("kp_cursor", 0))))
    allowed: set[str] | None = None
    if current.get("stage") == "teaching":
        checks = _segment(current, plan).get("checks")
        if isinstance(checks, list) and checks:
            allowed = {str(check_id) for check_id in checks}
    for candidate_id, candidate in plan.get("items", {}).items():
        candidate_taught = taught
        if current.get("stage") == "practice":
            candidate_segment = next(
                (segment for segment in plan.get("segments", []) if segment.get("kp_id") == candidate.get("kp_id")),
                {},
            )
            candidate_taught = set(range(len(candidate_segment.get("keypoints", []))))
        if (
            candidate.get("variant_of") == item_id
            and candidate_id not in current.get("items_done", {})
            and (allowed is None or str(candidate_id) in allowed)
            and candidate.get("verify", {}).get("status") == "verified"
            and set(candidate.get("keypoints", [])) <= candidate_taught
        ):
            return str(candidate_id)
    return None


def _lowest_mastery_backfill(learner: Mapping[str, Any], plan: LessonPlan) -> Mapping[str, Any] | None:
    segments = plan.get("segments", [])
    backfills = segments[0].get("backfills", []) if segments else []
    return min(backfills, key=lambda entry: _mastery(learner, entry.get("kp_id")), default=None)


def _mastery(learner: Mapping[str, Any], kp_id: Any) -> float:
    value = learner.get("mastery", {}).get(kp_id, 0.0)
    return float(value.get("p", 0.0) if isinstance(value, Mapping) else value)


def _next_practice(current: Mapping[str, Any], plan: LessonPlan) -> str | None:
    return next((str(item_id) for item_id in plan.get("practice", []) if item_id not in current.get("items_done", {})), None)


def _segment(current: Mapping[str, Any], plan: LessonPlan) -> Mapping[str, Any]:
    segments = plan.get("segments", [])
    index = int(current.get("seg_idx", 0))
    return segments[index] if 0 <= index < len(segments) else {}


def _item(plan: LessonPlan, item_id: Any) -> Mapping[str, Any]:
    return plan.get("items", {}).get(str(item_id), {})


def _item_ask(item_id: str, purpose: str) -> dict[str, Any]:
    return {"kind": "item", "item_id": item_id, "purpose": purpose}


def _item_state(item_id: str, *, hint_level: int = 0) -> dict[str, Any]:
    return {"id": item_id, "hint_level": hint_level, "attempts": 0, "first_verdict": None, "evidence_deferred": False}


def _ask_patch(ask: Mapping[str, Any], item: Mapping[str, Any] | None = None) -> dict[str, Any]:
    active = {**ask, "nudged": False}
    return {"active_ask": active, "item": deepcopy(item or _item_state(str(ask["item_id"])))}


def _queue_resume(patch: dict[str, Any], current: Mapping[str, Any]) -> None:
    active = current.get("active_ask")
    if not active:
        return
    queued = [entry for entry in current.get("queued", []) if entry.get("move") != "RESUME"]
    patch["queued"] = [{"move": "RESUME", "args": {}, "ask": deepcopy(active), "state_patch": {}}, *queued]
    patch["active_ask"] = None


def _queued_resume_ask(current: Mapping[str, Any]) -> dict[str, Any] | None:
    for entry in current.get("queued", []):
        if entry.get("move") == "RESUME" and isinstance(entry.get("ask"), Mapping):
            return deepcopy(entry["ask"])
    return None


def _pop_queued(current: Mapping[str, Any], patch: dict[str, Any]) -> Decision | None:
    queued = deepcopy(current.get("queued", []))
    if not queued:
        return None
    entry = queued.pop(0)
    ask = deepcopy(entry.get("ask"))
    patch["queued"] = queued
    patch.update(deepcopy(entry.get("state_patch", {})))
    if ask is not None and not patch.get("active_ask"):
        patch["active_ask"] = {**ask, "nudged": False}
    return Decision(entry.get("move"), entry.get("args", {}), ask, patch)


def _queue_wrap_if_pending(current: Mapping[str, Any], patch: dict[str, Any]) -> None:
    if not current.get("wrap_pending"):
        return
    patch["queued"] = [
        {"move": "WRAP", "args": {}, "ask": None, "state_patch": {"stage": "wrap"}}
    ]
    patch["wrap_pending"] = False


def _new_segment_patch() -> dict[str, Any]:
    return {"kp_cursor": 0, "seg_clean_streak": 0, "explains_since_check": 0, "seg_active_ms": 0, "approaches_used": [], "examples_used": [], "confusion_streak": 0, "probed_seg": False, "skip_used": False}


def _move(move: str | None, *, args: dict[str, Any] | None = None, ask: dict[str, Any] | None = None, patch: dict[str, Any] | None = None) -> Decision:
    state_patch = patch or {}
    if ask is not None and not state_patch.get("active_ask"):
        state_patch["active_ask"] = {**ask, "nudged": False}
    return Decision(move, args or {}, ask, state_patch)


def _flatten_event(event: Event) -> dict[str, Any]:
    result = dict(event)
    data = result.pop("data", None)
    if isinstance(data, Mapping):
        result.update(data)
    return result


def _quick_action(event: Mapping[str, Any]) -> str:
    if event.get("type") != "quick_action":
        return ""
    return str(event.get("kind", ""))


def _focus_state_copy(current: Mapping[str, Any], event: Mapping[str, Any]) -> dict[str, Any]:
    raw = current.get("focus")
    base = deepcopy(dict(raw)) if isinstance(raw, Mapping) else {}
    intensity = str(event.get("intensity") or base.get("intensity") or "standard")
    if intensity not in {"quiet", "standard", "strict"}:
        intensity = "standard"
    return {
        "intensity": intensity,
        "l1_count": int(base.get("l1_count", 0)),
        "l2_count": int(base.get("l2_count", 0)),
        "l3_count": int(base.get("l3_count", 0)),
        "l4_count": int(base.get("l4_count", 0)),
        "micro_checks_count": int(base.get("micro_checks_count", 0)),
        "last_l1_ms": base.get("last_l1_ms"),
        "last_l2_ms": base.get("last_l2_ms"),
        "last_l3_ms": base.get("last_l3_ms"),
        "l2_pending_since_ms": base.get("l2_pending_since_ms"),
        "suggest_reschedule": bool(base.get("suggest_reschedule", False)),
    }


def _cooldown_ready(last_ms: Any, now_ms: int, cooldown_ms: int) -> bool:
    if last_ms is None:
        return True
    return (now_ms - int(last_ms)) >= cooldown_ms


def _focus_event(
    current: dict[str, Any],
    event: Event,
    plan: LessonPlan,
    patch: dict[str, Any],
) -> Decision:
    """Handle L1-L4 focus intervention ladder (G-I5: never emits evidence, never double-nudges awaiting)."""
    _ = plan
    focus = _focus_state_copy(current, event)
    thresholds = focus_thresholds(
        intensity=focus["intensity"],
        micro_check_minutes=int(event.get("micro_check_minutes") or 4),
    )
    stage = str(current.get("stage", ""))
    if not thresholds.enabled or stage not in {"opening", "teaching", "practice"}:
        patch["focus"] = focus
        return Decision(None, {"focus_recorded_only": True, "intensity": focus["intensity"]}, None, patch)

    f_state = str(event.get("state", "present"))
    away_ms = max(0, int(event.get("away_ms") or 0))
    source = str(event.get("source")) if event.get("source") else None
    now_ms = int(event.get("now_ms") if event.get("now_ms") is not None else current.get("active_ms", 0))
    l2_elapsed_ms = max(0, int(event.get("l2_elapsed_ms") or 0))
    active_ask = current.get("active_ask")

    # G-I5 HARD INVARIANT: in awaiting, existing silence -> NUDGE is the SOLE spoken prompt.
    # Only a silent L1 GLANCE on return is permitted; active_ask is never mutated.
    if active_ask is not None:
        if (
            f_state == "present"
            and away_ms >= thresholds.l1_away_ms
            and _cooldown_ready(focus["last_l1_ms"], now_ms, thresholds.l1_cooldown_ms)
        ):
            focus["l1_count"] += 1
            focus["last_l1_ms"] = now_ms
            patch["focus"] = focus
            return Decision(
                "GLANCE",
                {"focus_level": "L1", "silent": True, "source": source},
                None,
                patch,
            )
        return Decision(None, {"focus_suppressed": "awaiting"}, None, {})

    # Returning to present: L1 GLANCE (silent eye-contact cue, 60s cooldown)
    if f_state == "present":
        focus["l2_pending_since_ms"] = None
        if away_ms >= thresholds.l1_away_ms and _cooldown_ready(focus["last_l1_ms"], now_ms, thresholds.l1_cooldown_ms):
            focus["l1_count"] += 1
            focus["last_l1_ms"] = now_ms
            patch["focus"] = focus
            return Decision(
                "GLANCE",
                {"focus_level": "L1", "silent": True, "source": source},
                None,
                patch,
            )
        patch["focus"] = focus
        return Decision(None, {"focus_level": None}, None, patch)

    l3_plus = focus["l3_count"] + focus["l4_count"]

    # L4: >= 2m away / idle -> pause lesson and suggest break with return-to-previous button
    if away_ms >= thresholds.l4_away_ms:
        if l3_plus >= thresholds.max_l3_plus:
            focus["suggest_reschedule"] = True
            focus["l2_pending_since_ms"] = None
            patch["focus"] = focus
            return Decision(None, {"focus_capped": True, "suggest_reschedule": True}, None, patch)
        focus["l4_count"] += 1
        focus["l2_pending_since_ms"] = None
        patch["focus"] = focus
        patch["status"] = "paused"
        ask = {"kind": "ack", "purpose": "focus_break"}
        return _move(
            "SUGGEST_BREAK",
            args={
                "focus_level": "L4",
                "break_minutes": 3,
                "resume_action": "return_to_previous",
                "source": source,
            },
            ask=ask,
            patch=patch,
        )

    # L3: explanation stage only — 60s after L2 without response, or L2 >= 2 times in lesson
    l2_pending = focus["l2_pending_since_ms"]
    l2_timed_out = (
        l2_pending is not None
        and ((now_ms - int(l2_pending)) >= thresholds.l3_followup_ms or l2_elapsed_ms >= thresholds.l3_followup_ms)
    )
    repeated_l2 = away_ms >= thresholds.l2_away_ms and focus["l2_count"] >= 2
    if stage == "teaching" and (l2_timed_out or repeated_l2):
        if l3_plus >= thresholds.max_l3_plus:
            focus["suggest_reschedule"] = True
            focus["l2_pending_since_ms"] = None
            patch["focus"] = focus
            return Decision(None, {"focus_capped": True, "suggest_reschedule": True}, None, patch)
        if _cooldown_ready(focus["last_l3_ms"], now_ms, thresholds.l3_cooldown_ms):
            focus["l3_count"] += 1
            focus["last_l3_ms"] = now_ms
            focus["l2_pending_since_ms"] = None
            patch["focus"] = focus
            ask = {"kind": "open", "purpose": "focus_check"}
            return _move(
                "CALL_NAME",
                args={"focus_level": "L3", "ungraded": True, "source": source},
                ask=ask,
                patch=patch,
            )

    # L2: explanation stage only — >= 30s away/blur with 3m cooldown
    if stage == "teaching" and away_ms >= thresholds.l2_away_ms:
        if _cooldown_ready(focus["last_l2_ms"], now_ms, thresholds.l2_cooldown_ms):
            focus["l2_count"] += 1
            focus["last_l2_ms"] = now_ms
            focus["l2_pending_since_ms"] = now_ms
            patch["focus"] = focus
            return _move(
                "NUDGE_FOCUS",
                args={"focus_level": "L2", "source": source, "sidekick_nudge": True},
                ask=None,
                patch=patch,
            )

    patch["focus"] = focus
    return Decision(None, {"focus_level": None}, None, patch)


def _micro_check_due(
    current: dict[str, Any],
    event: Event,
    plan: LessonPlan,
    patch: dict[str, Any],
) -> Decision:
    """Handle L0 micro-check insertion after continuous explanation without a check."""
    focus = _focus_state_copy(current, event)
    thresholds = focus_thresholds(
        intensity=focus["intensity"],
        micro_check_minutes=int(event.get("micro_check_minutes") or 4),
    )
    if not thresholds.enabled or current.get("stage") != "teaching" or current.get("active_ask") is not None:
        return Decision(None, {"micro_check_skipped": True}, None, {})

    focus["micro_checks_count"] += 1
    patch["focus"] = focus
    latest_keypoint = int(current.get("kp_cursor", 0)) - 1
    item_id = _select_check(
        current,
        plan,
        prefer_keypoint=latest_keypoint if latest_keypoint >= 0 else None,
    )
    if item_id:
        ask = _item_ask(item_id, "check")
        return _move(
            "CHECK",
            args={"item_id": item_id, "focus_level": "L0", "micro_check": True},
            ask=ask,
            patch={**patch, "explains_since_check": 0, **_ask_patch(ask)},
        )
    # No verified check available -> insert an ungraded recap prompt (zero evidence!)
    ask = {"kind": "open", "purpose": "micro_recap"}
    return _move(
        "MICRO_RECAP",
        args={"focus_level": "L0", "ungraded": True},
        ask=ask,
        patch=patch,
    )
