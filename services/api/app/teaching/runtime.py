from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from time import time_ns

from app.analysis.retrieval import retrieve_for_kp, retrieve_with_structure
from app.core.days import today as local_today
from app.core.errors import CodedValueError
from app.learning.answer_marking import InvalidAnswer, grade_answer, invalid_answer
from app.learning.memory import build_compact_memory_summary
from app.learning.replanning import rebuild_course_plan
from app.llm.gateway import LLMGateway
from app.providers.errors import ProviderError
from app.repositories.mixins.minigames import list_minigames_for_lesson
from app.services.jobs import JobRunner
from app.services.repository import SQLiteRepository
from app.services.tutor_catalog import TutorCatalog
from app.supervision.focus import record_focus_aggregate, resolve_course_experience
from app.supervision.reports import (
    check_homework_in_lesson,
    consume_pending_praise,
    get_parent_settings,
    peek_pending_praise,
)
from app.teaching import one_page
from app.teaching.director import Decision, Director
from app.teaching.evidence import OBJECTIVE_TYPES
from app.teaching.finish import finish_lesson
from app.teaching.lsp_parser import LspEvent
from app.teaching.minigames import MinigameEngine
from app.teaching.misconceptions import note_belief, open_misconceptions
from app.teaching.preparation import prepare_upcoming_lessons, queue_upcoming_lessons
from app.teaching.realizer import Realizer
from app.teaching.speech_text import clean_speech
from app.teaching.slide_decks import build_slide_block_spec
from app.teaching.understanding import canonical_item_type, understand
from app.teaching.validators import board_lines, build_forbidden, validate_board

_INTRO = {"OPEN", "CHECK", "PRACTICE_ITEM", "VERIFY_SKIP", "BACKFILL"}
_FOCUS_EVENTS = frozenset({"focus_event", "micro_check_due"})
_QUICK_INTENTS = {
    "request_example": "example", "request_hint": "hint", "request_answer": "show_answer",
    "request_repeat": "repeat", "request_slower": "slower", "request_faster": "faster",
    "request_break": "break", "confusion": "confused", "skip_claim": "skip", "ack": "continue",
}


@dataclass(frozen=True)
class PreparedBeat:
    expected_seq: int
    move: str
    args: dict
    ask: dict | None
    events: tuple[LspEvent, ...]


def _item_for_ask(ask: dict | None, plan: dict) -> dict | None:
    if not ask or ask.get("kind") != "item":
        return None
    item = plan["items"].get(ask.get("item_id"))
    if not item or item.get("verify", {}).get("status") != "verified":
        raise ValueError("This classroom question has not been verified")
    kind = canonical_item_type(str(item.get("type", "")))
    if kind != item["type"]:
        item = {**item, "type": kind}
        item["forbidden"] = build_forbidden(item)
    return item


def _normalized_stem(text: str) -> str:
    return "".join(text.casefold().split())


def _includes_check(text: str, stems: set[str]) -> bool:
    normalized = _normalized_stem(text)
    return any(stem in normalized for stem in stems)


def _public_ask(ask: dict, plan: dict) -> dict:
    payload = {key: ask[key] for key in ("kind", "purpose", "item_id", "target") if key in ask}
    item = _item_for_ask(ask, plan)
    if item:
        payload["widget"] = {
            "type": item["type"],
            "stem": item["stem"],
            "options": [{key: option[key] for key in ("key", "text")} for option in item.get("options") or []],
        }
    return payload


def _resolve_selected_step(
    board: dict, target: str | None, *, selected_text: str | None = None, student_question: str | None = None,
) -> dict | None:
    if not isinstance(target, str) or not target.strip():
        return None
    clean_target = target.strip()
    block_id, sep, line_str = clean_target.partition(".")
    block = board.get(block_id)
    if not isinstance(block, dict):
        if selected_text:
            payload: dict = {"target": clean_target, "selected_line": selected_text}
            if student_question:
                payload["student_question"] = student_question
            return payload
        return None
    lines = board_lines(block)
    payload = {
        "target": clean_target,
        "block_id": block_id,
        "block_type": block.get("type"),
        "block_title": block.get("title"),
    }
    if sep and line_str.isascii() and line_str.isdecimal():
        idx = int(line_str) - 1
        if 0 <= idx < len(lines):
            payload["line_no"] = idx + 1
            payload["selected_line"] = lines[idx]
            if idx > 0:
                payload["previous_line"] = lines[idx - 1]
                payload["preceding_steps"] = lines[:idx]
        elif selected_text:
            payload["line_no"] = idx + 1
            payload["selected_line"] = selected_text
    else:
        payload["selected_line"] = selected_text or "\n".join(lines)[:500]
    if student_question:
        payload["student_question"] = student_question
    return payload


def _parked_item(queued: object, plan: dict) -> dict | None:
    if not isinstance(queued, list):
        return None
    for entry in queued:
        if not isinstance(entry, dict):
            continue
        ask = entry.get("ask")
        if isinstance(ask, dict) and ask.get("kind") == "item":
            try:
                found = _item_for_ask(ask, plan)
            except ValueError:
                found = None
            if found is not None:
                return found
    return None


def _plot_state(board: dict | None) -> list[dict]:
    if not isinstance(board, dict):
        return []
    plots: list[dict] = []
    for block_id, block in board.items():
        if not isinstance(block, dict) or block.get("type") != "plot":
            continue
        try:
            spec = json.loads(str(block.get("content") or "{}"))
        except ValueError:
            spec = {}
        if not isinstance(spec, dict):
            spec = {}
        declared = spec.get("params") if isinstance(spec.get("params"), list) else []
        defaults: dict[str, float] = {}
        for param in declared:
            if isinstance(param, dict) and isinstance(param.get("name"), str):
                default_val = param.get("default")
                if isinstance(default_val, (int, float)) and not isinstance(default_val, bool):
                    defaults[param["name"]] = float(default_val)
        overrides = block.get("param_values") if isinstance(block.get("param_values"), dict) else {}
        current = {**defaults}
        adjusted: dict[str, dict[str, float | None]] = {}
        for name, val in overrides.items():
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                fval = float(val)
                current[name] = fval
                default_val = defaults.get(name)
                if default_val is None or fval != default_val:
                    adjusted[name] = {"default": default_val, "current": fval}
        entry: dict = {
            "id": str(block.get("id") or block_id),
            "title": block.get("title"),
            "fn": spec.get("fn"),
            "param_values": current,
        }
        if adjusted:
            entry["adjusted_params"] = adjusted
        plots.append(entry)
    return plots


class LessonRuntime:
    """Run one durable turn at a time. The text client consumes committed events."""

    def __init__(
        self, repository: SQLiteRepository, gateway: LLMGateway, space_id: str, lesson_id: str,
        *, jobs: JobRunner | None = None,
    ) -> None:
        self.repository = repository
        self.gateway = gateway
        self.space_id = space_id
        self.lesson_id = lesson_id
        self.jobs = jobs
        self.realizer = Realizer(gateway)

    def _persist_focus_state_only(self, state: dict) -> None:
        with self.repository.connection() as conn:
            conn.execute(
                "UPDATE lessons SET state_json = ? WHERE space_id = ? AND id = ?",
                (json.dumps(state, ensure_ascii=False), self.space_id, self.lesson_id),
            )

    def _load_focus_config(self) -> tuple[str, int]:
        intensity = get_parent_settings(self.repository)["supervision_intensity"]
        exp = resolve_course_experience(self.repository, self.space_id)
        return intensity, int(exp["micro_check_minutes"])

    def _next_plan_lesson_title(self, current_plan_item_id: str) -> str | None:
        with self.repository.connection() as conn:
            row = conn.execute(
                """SELECT p.title FROM plan_items p
                   JOIN study_plans s ON s.id = p.plan_id AND s.space_id = p.space_id
                   WHERE s.space_id = ? AND s.status = 'active'
                     AND p.kind IN ('lesson', 'review') AND p.status = 'todo' AND p.id != ?
                   ORDER BY p.ord, p.id LIMIT 1""",
                (self.space_id, current_plan_item_id),
            ).fetchone()
        return str(row["title"]) if row is not None and row["title"] else None

    async def save_plot_parameter(self, selection: dict) -> list[dict]:
        lesson = await asyncio.to_thread(self.repository.get_lesson, self.space_id, self.lesson_id)
        generation = selection.get("gen")
        target, name, value = (selection.get(key) for key in ("target", "name", "value"))
        if (
            lesson is None or lesson["status"] != "active"
            or type(generation) is not int or generation != lesson["gen"]
            or type(value) not in (int, float)
        ):
            raise ValueError("Invalid classroom plot selection")

        board = lesson["board"] or {}
        current = board.get(target, {}).get("param_values", {}).get(name) if (
            isinstance(target, str) and isinstance(name, str)
        ) else None
        event = LspEvent("board_param", {"target": target, "name": name, "value": value, "source": "student"})
        if not validate_board(event, board):
            raise ValueError("The plot parameter is unavailable or outside its declared range")
        if current == event.data["value"]:
            return []
        recorded = await asyncio.to_thread(
            self.repository.append_lesson_events, self.space_id, self.lesson_id,
            gen=generation, expected_seq=lesson["seq"], state=lesson["state"], board=board, status="active",
            events=[{"type": event.type, "data": event.data, "t_ms": time_ns() // 1_000_000}],
            include_student_games=True,
        )
        if recorded is None:
            raise ValueError("The classroom is unavailable")
        return recorded

    async def step(
        self, event: dict, *, elapsed_ms: int = 0, split_speech: Callable[[str], list[str]] | None = None,
        on_say: Callable[[int, str], Awaitable[None]] | None = None,
        on_visual: Callable[[LspEvent], Awaitable[None]] | None = None,
        on_judge: Callable[[str], Awaitable[None]] | None = None,
        prepared: PreparedBeat | None = None,
    ) -> list[dict]:
        lesson = await asyncio.to_thread(self.repository.get_lesson, self.space_id, self.lesson_id)
        if lesson is None:
            raise ValueError("Lesson was not found in this course")
        if lesson["status"] in {"done", "abandoned"}:
            return []
        saved = await asyncio.to_thread(
            self.repository.get_lesson_plan, self.space_id, lesson["plan_item_id"], lesson_plan_id=lesson["lesson_plan_id"],
        )
        if saved is None:
            raise ValueError("The lesson's verified plan could not be loaded")
        plan = saved["plan"]
        state = lesson["state"]
        is_focus_turn = event.get("type") in _FOCUS_EVENTS

        if not is_focus_turn and elapsed_ms > 0 and lesson["status"] == "active" and (
            state.get("active_ask") or "playback_after_seq" in state
        ):
            state["active_ms"] = state.get("active_ms", 0) + elapsed_ms
            state["seg_active_ms"] = state.get("seg_active_ms", 0) + elapsed_ms
        if event["type"] == "time_up":
            state["time_up_sent"] = True
        board = lesson["board"] or {}
        if event["type"] == "interrupt" and type(event.get("heard_seq")) is int:
            history = await asyncio.to_thread(self.repository.list_lesson_events, self.space_id, self.lesson_id)
            # The commit merges student games added after the checkpoint. Do not replay them twice.
            history = [row for row in history if row["seq"] <= lesson["seq"]]
            heard = {
                row["gen"]: row["data"]["heard_seq"] for row in history
                if row["type"] == "beat.cancelled" and type(row["data"].get("heard_seq")) is int
            }
            heard[lesson["gen"]] = event["heard_seq"]
            board = {}
            for row in history:
                data = row["data"]
                student_selection = data.get("source") == "student" and (
                    row["type"] == "board_param" or (
                        row["type"] == "board" and data.get("op") == "add" and data.get("type") == "minigame"
                    )
                )
                if row["type"] in {"board", "board_param", "slide_step"} and (
                    student_selection or row["seq"] <= heard.get(row["gen"], lesson["seq"])
                ):
                    validate_board(LspEvent(row["type"], row["data"]), board)
        ask = state.get("active_ask")
        item = _item_for_ask(ask, plan)
        if event["type"] == "control" and event.get("action") == "resume":
            event = {"type": "lesson_resume"}
        resumes_focus_break = (
            isinstance(ask, dict)
            and ask.get("purpose") == "focus_break"
            and (
                (event["type"] == "ask_reply" and event.get("purpose") == "focus_break")
                or (event["type"] == "quick_action" and event.get("kind") == "continue")
            )
        )
        if (
            lesson["status"] == "paused"
            and event["type"] != "lesson_resume"
            and not (event["type"] == "control" and event.get("action") == "end")
            and not resumes_focus_break
        ):
            if is_focus_turn:
                return []
            raise ValueError("Resume the lesson before taking another action")
        if event["type"] == "lesson_start" and lesson["gen"]:
            event = {"type": "lesson_resume"}
        if event["type"] == "lesson_resume" and not lesson["gen"]:
            event = {"type": "lesson_start"}
        if event["type"] == "lesson_resume" and not ask and "playback_after_seq" in state:
            replay = await asyncio.to_thread(
                self.repository.list_lesson_events, self.space_id, self.lesson_id, after=state["playback_after_seq"],
            )
            appended = await self._commit(lesson, lesson["gen"], [], state, board, status="active")
            return [
                {**row, "data": {**row["data"], "paused": False}} if row["type"] == "state" else row
                for row in replay if row["gen"] == lesson["gen"]
            ] + appended

        if is_focus_turn and ("intensity" not in event or "micro_check_minutes" not in event):
            cfg_intensity, cfg_micro = await asyncio.to_thread(self._load_focus_config)
            event = {
                "intensity": cfg_intensity,
                "micro_check_minutes": cfg_micro,
                **event,
            }

        if one_page.is_page_plan(plan):
            state = one_page.keep_turn(one_page.keep_words(state, event), "learner", one_page.learner_turn(event, item))
        event = await self._understand(event, state, ask, item, plan)
        if event["type"] == "prefill":
            return [event]
        if event["type"] == "control" and event.get("action") == "pause":
            return await self._commit(lesson, lesson["gen"], [], state, board, status="paused")
        learner = await asyncio.to_thread(self._learner)
        decision = Director.decide(state, event, learner, plan)
        if prepared is None:
            plan, decision = await self._when_worked_out(lesson, plan, state, event, learner, decision, playing=False)
        next_state = {**state, **decision.state_patch}

        # G-I6: no-op focus events never emit raw lesson_events rows.
        if is_focus_turn and decision.move is None:
            if decision.state_patch:
                await asyncio.to_thread(self._persist_focus_state_only, next_state)
            return []

        # L1 GLANCE is silent (eye-contact cue only, no LLM/TTS, never alters silence or active_ask).
        if decision.move == "GLANCE":
            await asyncio.to_thread(self._persist_focus_state_only, next_state)
            await asyncio.to_thread(
                record_focus_aggregate,
                self.repository,
                self.space_id,
                self.lesson_id,
                l1_delta=1,
                intensity=(next_state.get("focus") or {}).get("intensity"),
            )
            return [{
                "lesson_id": self.lesson_id,
                "gen": lesson["gen"],
                "seq": lesson["seq"],
                "type": "cue",
                "data": {"gesture": "check_in", "look": "student", "emotion": "warm", "focus_level": "L1"},
                "t_ms": time_ns() // 1_000_000,
            }]

        if event["type"] in {"beat_done", "interrupt"}:
            next_state.pop("playback_after_seq", None)
        if (event["type"] == "time_up" or (event["type"] == "control" and event.get("action") == "end")) and (
            state.get("stage") == "teaching"
        ):
            next_state["carry_over"] = {"seg_idx": state.get("seg_idx", 0), "kp_cursor": state.get("kp_cursor", 0)}
        status = next_state.pop("status", "active")
        gen = lesson["gen"] + int(bool(decision.move))
        events: list[dict] = []

        def add(event_type: str, data: dict) -> None:
            events.append({"type": event_type, "data": data, "t_ms": time_ns() // 1_000_000})

        spoken = 0

        async def say(data: dict) -> None:
            nonlocal spoken
            for text in split_speech(data["text"]) if split_speech else (data["text"],):
                spoken += 1
                add("say", {**data, "text": text, "seg": spoken})
                if on_say is not None:
                    await on_say(spoken, text)

        stale = decision.args.get("judge")
        preview_verdict: str | None = None
        if stale:
            add("judge", stale)
            if isinstance(stale.get("verdict"), str):
                preview_verdict = stale["verdict"]
        elif event["type"] == "student_answer" and "verdict" in event:
            add("judge", {"item_id": event["item_id"], "verdict": event["verdict"]})
            preview_verdict = str(event["verdict"])
        if on_judge is not None and preview_verdict is not None:
            await on_judge(preview_verdict)

        delivered_praise_ids: list[str] = []
        launched_minigame: dict | None = None
        if decision.move == "MINIGAME":
            segments = plan.get("segments") or []
            seg_idx = next_state.get("seg_idx", 0)
            active_kp_id = segments[seg_idx]["kp_id"] if seg_idx < len(segments) else None
            mg_deck_id = next_state.get("deck_id") or plan.get("deck_id")
            mg_slide_no = (
                int(decision.args["slide_no"])
                if isinstance(decision.args.get("slide_no"), int)
                else (
                    int(event["slide_no"])
                    if isinstance(event.get("slide_no"), int)
                    else (int(next_state["slide_no"]) if isinstance(next_state.get("slide_no"), int) else None)
                )
            )
            mg_engine = MinigameEngine(self.repository, self.gateway)
            try:
                mg_view = await mg_engine.launch(
                    self.space_id,
                    kp_id=active_kp_id,
                    mechanic=decision.args.get("mechanic") or "auto",
                    lesson_id=self.lesson_id,
                    deck_id=mg_deck_id if isinstance(mg_deck_id, str) and mg_deck_id else None,
                    slide_no=mg_slide_no,
                )
                launched_minigame = {
                    "view": mg_view,
                    "block_id": f"mg_{mg_view.id[-8:]}",
                }
            except (CodedValueError, ProviderError):
                if event.get("type") == "beat_done":
                    next_state["active_ask"] = None
                    decision = Director.decide(next_state, {"type": "beat_done"}, learner, plan)
                    next_state = {**next_state, **decision.state_patch}
                    status = next_state.pop("status", "active")
                    gen = lesson["gen"] + int(bool(decision.move))
                else:
                    raise

        feedback_move = decision.move in {"HINT", "FEEDBACK_CORRECT", "FEEDBACK_PARTIAL", "PROBE"}
        decision_item_id = decision.args.get("item_id")
        if feedback_move and not decision_item_id:
            decision_item_id = (decision.args.get("evidence") or {}).get("item_id")
        decision_item = plan["items"].get(decision_item_id)
        outbound_item = _item_for_ask(decision.ask, plan)
        if decision.move:
            approach = decision.args.get("approach")
            add("beat.start", {
                "move": decision.move, "ask_after": bool(decision.ask),
                "approach": approach.get("kind") if isinstance(approach, dict) else None,
                "item_id": decision.args.get("item_id"),
            })
            recent_action = event.get("recent_avatar_action")
            if not isinstance(recent_action, str) and preview_verdict is not None:
                recent_action = "praise_thumbs_up" if preview_verdict == "correct" else "gentle_encourage"
            context = await asyncio.to_thread(
                self._context,
                lesson,
                plan,
                next_state,
                decision.args,
                recent_avatar_action=recent_action,
                move=decision.move,
                student_slide_no=event.get("slide_no") if isinstance(event.get("slide_no"), int) else None,
            )
            active_slide_ctx = context.get("active_slide")
            if one_page.is_page_plan(plan):
                context = await asyncio.to_thread(self._page_context, context, plan, next_state)
            if (
                isinstance(active_slide_ctx, dict)
                and isinstance(active_slide_ctx.get("slide_block_spec"), dict)
                and decision.move in {"OPEN", "EXPLAIN", "EXPLAIN_SLIDE", "REEXPLAIN", "ANSWER_QUESTION"}
            ):
                spec_obj = dict(active_slide_ctx["slide_block_spec"])
                if spec_obj.get("bullets") and "active_bullet" not in spec_obj:
                    spec_obj["active_bullet"] = 1
                spec_json = json.dumps(spec_obj, ensure_ascii=False)
                existing_slide = board.get("slide_main")
                cur_slide_no = None
                if isinstance(existing_slide, dict) and existing_slide.get("type") == "slide":
                    try:
                        cur_slide_no = json.loads(existing_slide.get("content", "{}")).get("slide_no")
                    except ValueError:
                        cur_slide_no = None
                if existing_slide is None:
                    board_ev = LspEvent("board", {
                        "op": "add", "id": "slide_main", "type": "slide",
                        "title": str(spec_obj.get("title") or ""), "content": spec_json,
                    })
                    if validate_board(board_ev, board):
                        add("board", board_ev.data)
                        if on_visual is not None:
                            await on_visual(board_ev)
                elif cur_slide_no != spec_obj.get("slide_no"):
                    board_ev = LspEvent("board", {
                        "op": "update", "target": "slide_main", "content": spec_json,
                    })
                    if validate_board(board_ev, board):
                        add("board", board_ev.data)
                        if on_visual is not None:
                            await on_visual(board_ev)
                    step_ev = LspEvent("slide_step", {
                        "target": "slide_main", "slide": int(spec_obj["slide_no"]),
                        **({"bullet": 1} if spec_obj.get("bullets") else {}),
                    })
                    if validate_board(step_ev, board):
                        add("slide_step", step_ev.data)
                        if on_visual is not None:
                            await on_visual(step_ev)
            target = decision.args.get("target")
            if decision.move == "REEXPLAIN" and isinstance(target, str):
                point = LspEvent("point", {"target": target})
                step_info = _resolve_selected_step(
                    board,
                    target,
                    selected_text=decision.args.get("selected_text"),
                    student_question=decision.args.get("student_question"),
                )
                if step_info is not None:
                    context["selected_step"] = step_info
                if validate_board(point, board):
                    block_id, _, line = target.partition(".")
                    lines = board_lines(board[block_id])
                    if line:
                        context["selected_passage"] = lines[int(line) - 1] if int(line) <= len(lines) else ""
                    else:
                        context["selected_passage"] = "\n".join(lines)
                    add("point", point.data)
                    if on_visual is not None:
                        await on_visual(point)
                elif step_info is not None and step_info.get("selected_line"):
                    context["selected_passage"] = step_info["selected_line"]
            elif decision.move == "EXPLAIN" and decision.args.get("student_next_step") and isinstance(target, str):
                step_info = _resolve_selected_step(board, target)
                if step_info is not None:
                    context["selected_step"] = step_info
                    if step_info.get("selected_line"):
                        context["selected_passage"] = step_info["selected_line"]
            if feedback_move:
                if event["type"] == "student_answer" and "verdict" in event:
                    context["current_submission"] = {
                        key: event[key] for key in ("value", "verdict", "right", "gap") if key in event
                    }
                elif event["type"] == "ask_reply" and event.get("purpose") == "probe":
                    context["current_submission"] = {
                        "explanation": str(event.get("value", ""))[:600],
                        "reason_verdict": event.get("reason_verdict"),
                    }
            if decision.move == "MINIGAME" and launched_minigame is not None:
                mg_view = launched_minigame["view"]
                mg_block_id = launched_minigame["block_id"]
                mg_ev = LspEvent("board", {
                    "op": "add",
                    "id": mg_block_id,
                    "type": "minigame",
                    "title": str(mg_view.public_spec.get("title") or mg_view.kp_name),
                    "content": json.dumps(mg_view.public_spec, ensure_ascii=False),
                })
                if validate_board(mg_ev, board):
                    add("board", mg_ev.data)
                    if on_visual is not None:
                        await on_visual(mg_ev)
                mg_pub = mg_view.public_spec
                mg_verif = mg_pub.get("verification") if isinstance(mg_pub.get("verification"), dict) else {}
                context["active_minigame"] = {
                    "game_id": mg_view.id,
                    "block_id": mg_block_id,
                    "mechanic": mg_view.mechanic,
                    "title": mg_pub.get("title"),
                    "prompt": mg_pub.get("prompt"),
                    "archetype": mg_pub.get("archetype"),
                    "style_pack": mg_pub.get("style_pack"),
                    "verification_passed": bool(mg_verif.get("passed", mg_view.verify_status == "verified")),
                    "violated_rules": {},
                    "last_cause": None,
                    "observe_text": "",
                }
            if decision.move == "OPEN":
                praise_items = context.get("parent_praise")
                if isinstance(praise_items, list):
                    delivered_praise_ids = [
                        str(entry["id"]) for entry in praise_items if isinstance(entry, dict) and entry.get("id")
                    ]
                hw_items = context.get("pending_homework")
                if isinstance(hw_items, list) and hw_items:
                    next_state["checked_homework_ids"] = [
                        str(entry["id"]) for entry in hw_items if isinstance(entry, dict) and entry.get("id")
                    ]
            if decision.move == "ANSWER_QUESTION":
                question_text = str(decision.args.get("question") or "").strip()
                if question_text and not one_page.is_page_plan(plan):
                    segments = plan.get("segments") or []
                    seg_idx = next_state.get("seg_idx", 0)
                    active_kp_id = segments[seg_idx]["kp_id"] if seg_idx < len(segments) else None
                    pages = await retrieve_with_structure(
                        self.repository,
                        self.gateway,
                        space_id=self.space_id,
                        query=question_text,
                        active_kp_id=active_kp_id,
                        max_pages=3,
                    )
                    if pages:
                        structured_entries = [
                            {
                                "material_id": page.material_id,
                                "page": page.page_no,
                                "section": page.section_title,
                                "has_image": page.has_image,
                                "source": page.source,
                                "text": page.markdown[:3500],
                            }
                            for page in pages
                        ]
                        context["question_sources"] = structured_entries
                        existing_excerpts = list(context.get("source_excerpts") or [])
                        seen_pages = {(item["material_id"], item["page"]) for item in structured_entries}
                        merged_excerpts = list(structured_entries)
                        for entry in existing_excerpts:
                            if (entry.get("material_id"), entry.get("page")) not in seen_pages:
                                merged_excerpts.append(entry)
                        context["source_excerpts"] = merged_excerpts[:6]
            cached = prepared is not None and (
                prepared.expected_seq == lesson["seq"]
                and prepared.move == decision.move
                and prepared.args == decision.args
                and prepared.ask == decision.ask
            )
            active_or_parked = decision_item or outbound_item or item
            if decision.move in {"REEXPLAIN", "EXPLAIN"}:
                parked = _parked_item(next_state.get("queued"), plan)
                if parked is not None:
                    active_or_parked = active_or_parked or parked
                    context["protect_parked_item"] = True
            generated_events = prepared.events if cached else self._speak(
                plan, decision, context=context, board=board, item=active_or_parked,
            )
            before_wrap_events = len(events) - 1
            before_wrap_board = {key: dict(value) for key, value in board.items()} if decision.move == "WRAP" else None
            skipped_wrap = False
            try:
                async for generated in _as_async(generated_events):
                    if generated.type == "say":
                        await say(generated.data)
                    elif validate_board(generated, board):
                        add(generated.type, generated.data)
                        if on_visual is not None and generated.type in {"board", "mark", "board_param", "slide_step"}:
                            await on_visual(generated)
            except ProviderError:
                if decision.move != "WRAP":
                    raise
                del events[before_wrap_events:]
                if before_wrap_board is not None:
                    board = before_wrap_board
                gen = lesson["gen"]
                next_state["stage"] = "done"
                next_state.pop("playback_after_seq", None)
                skipped_wrap = True
            if not skipped_wrap:
                if not spoken:
                    raise ValueError("The live model returned no usable classroom explanation")
                if outbound_item and decision.move in _INTRO:
                    stem = clean_speech(outbound_item.get("stem_spoken") or outbound_item["stem"], question=True)
                    if stem:
                        await say({"text": stem, "emotion": "neutral"})
                if decision.move in {"OPEN", "PREDICT", "REEXPLAIN"} and (decision.ask or {}).get("purpose") in {
                    "predict", "next_step",
                }:
                    next_state["active_ask"] = {
                        **next_state["active_ask"],
                        "spoken_prompt": [row["data"]["text"] for row in events if row["type"] == "say"],
                    }
                if decision.move == "SHOW_SOLUTION" and decision_item:
                    add("judge", {"item_id": decision.args["item_id"], "correct_answer": decision_item["answer"]})
                if decision.ask:
                    next_state.pop("playback_after_seq", None)
                else:
                    next_state["playback_after_seq"] = lesson["seq"]
        else:
            skipped_wrap = False

        if decision.ask and not skipped_wrap:
            add("ask", _public_ask(decision.ask, plan))
        if decision.move and not skipped_wrap:
            add("beat.end", {"ask": bool(decision.ask)})
        if event["type"] == "interrupt":
            add("beat.cancelled", {"gen": gen, "reason": "student", "heard_seq": event.get("heard_seq", 0)})

        if one_page.is_page_plan(plan):
            next_state = one_page.keep_turn(
                next_state, "tutor", "".join(row["data"]["text"] for row in events if row["type"] == "say"),
            )

        # G-I5 HARD INVARIANT: focus interventions NEVER produce evidence.
        observation = None
        if not is_focus_turn:
            proof = decision.args.get("evidence")
            retry = event["type"] == "student_answer" and decision.move != "PROBE"
            if proof and (proof.get("record", True) or retry):
                observed_item = _item_for_ask({"kind": "item", "item_id": proof["item_id"]}, plan)
                observation = {
                    **proof, "item": observed_item, "via": event.get("via", "text"), "judged_by": event.get("judged_by"),
                    "detail": {key: event[key] for key in ("value", "gap", "misconception") if key in event},
                }
                approaches = state.get("approaches_used", [])
                if (
                    proof.get("purpose") == "check" and proof.get("record", True)
                    and proof.get("hint_level", 0) == 0 and not state.get("approach_stat_recorded")
                    and approaches
                ):
                    observation["approach_kind"] = approaches[-1]
                    next_state["approach_stat_recorded"] = True

        # Persist aggregate focus intervention counters (G-I6).
        focus_level = decision.args.get("focus_level")
        if focus_level in {"L0", "L2", "L3", "L4"}:
            await asyncio.to_thread(
                record_focus_aggregate,
                self.repository,
                self.space_id,
                self.lesson_id,
                micro_checks_delta=1 if focus_level == "L0" else 0,
                l2_delta=1 if focus_level == "L2" else 0,
                l3_delta=1 if focus_level == "L3" else 0,
                l4_delta=1 if focus_level == "L4" else 0,
                intensity=(next_state.get("focus") or {}).get("intensity"),
            )

        recap, cards, believed = None, (), None
        if next_state.get("stage") == "done":
            status = "done"
            finishing = finish_lesson(
                self.repository, self.gateway, self.space_id, self.lesson_id, plan, next_state,
            )
            if one_page.is_page_plan(plan):
                (recap, cards), believed = await asyncio.gather(
                    finishing, one_page.wrong_belief(self.gateway, plan, next_state),
                )
                cards = one_page.cards_for_tomorrow(cards, plan, next_state)
                recap["review_cards_created"] = len(cards)
                recap |= {
                    "summary": recap["summary"] or plan["segments"][0]["goal"],
                    "believed": believed, "own_words": one_page.own_summary(next_state),
                }
            else:
                recap, cards = await finishing
        recorded = await self._commit(
            lesson, gen, events, next_state, board, status=status, observation=observation, recap=recap, cards=cards,
        )
        if believed:
            await asyncio.to_thread(self._remember_belief, plan["segments"][0]["kp_id"], believed)
        if delivered_praise_ids:
            await asyncio.to_thread(consume_pending_praise, self.repository, delivered_praise_ids)
        if status == "done" and not one_page.is_page_plan(plan):
            replanned = await rebuild_course_plan(
                self.repository, self.gateway, self.space_id, today=local_today(), reason="lesson_finished",
            )
            if replanned is not None:
                if self.jobs is None:
                    await prepare_upcoming_lessons(self.repository, self.gateway, self.space_id)
                else:
                    await queue_upcoming_lessons(self.jobs, self.repository, self.space_id)
        return recorded

    async def prepare_next(self) -> PreparedBeat | None:
        """Generate the deterministic post-playback beat without advancing durable state."""
        lesson = await asyncio.to_thread(self.repository.get_lesson, self.space_id, self.lesson_id)
        if lesson is None or lesson["status"] != "active" or "playback_after_seq" not in lesson["state"]:
            return None
        saved = await asyncio.to_thread(
            self.repository.get_lesson_plan, self.space_id, lesson["plan_item_id"],
            lesson_plan_id=lesson["lesson_plan_id"],
        )
        if saved is None:
            return None
        plan = saved["plan"]
        state = lesson["state"]
        event, learner = {"type": "beat_done"}, await asyncio.to_thread(self._learner)
        decision = Director.decide(state, event, learner, plan)
        plan, decision = await self._when_worked_out(lesson, plan, state, event, learner, decision, playing=True)
        if not decision.move or decision.move == "MINIGAME":
            return None
        decision_item = plan["items"].get(decision.args.get("item_id"))
        outbound_item = _item_for_ask(decision.ask, plan)
        next_state = {**state, **decision.state_patch}
        context = await asyncio.to_thread(
            self._context, lesson, plan, next_state, decision.args, move=decision.move,
        )
        if one_page.is_page_plan(plan):
            context = await asyncio.to_thread(self._page_context, context, plan, next_state)
        board = {key: dict(value) for key, value in (lesson["board"] or {}).items()}
        events = tuple([
            event async for event in self._speak(
                plan, decision, context=context, board=board, item=decision_item or outbound_item,
            )
        ])
        return PreparedBeat(
            expected_seq=lesson["seq"], move=decision.move, args=decision.args, ask=decision.ask, events=events,
        )

    async def _when_worked_out(
        self, lesson: dict, plan: dict, state: dict, event: dict, learner: dict, decision: Decision, *, playing: bool,
    ) -> tuple[dict, Decision]:
        """Give a lesson on one page a moment to finish what this beat would need."""
        waited = 0.0
        while waited < one_page.patience(plan, state, decision, playing=playing):
            await asyncio.sleep(one_page.POLL_SECONDS)
            waited += one_page.POLL_SECONDS
            saved = await asyncio.to_thread(
                self.repository.get_lesson_plan, self.space_id, lesson["plan_item_id"],
                lesson_plan_id=lesson["lesson_plan_id"],
            )
            if saved is None:
                break
            plan = saved["plan"]
            decision = Director.decide(state, event, learner, plan)
        return plan, decision

    def _speak(self, plan: dict, decision: Decision, **given):
        guide = one_page.guide_for(plan, decision)
        return self.realizer.run(decision, **given, **({"guide": guide} if guide else {}))

    def _remember_belief(self, kp_id: str, belief: str) -> None:
        with self.repository.connection() as conn:
            note_belief(conn, self.space_id, kp_id, belief)

    def _page_context(self, context: dict, plan: dict, state: dict) -> dict:
        with self.repository.connection() as conn:
            held = open_misconceptions(conn, self.space_id, plan["segments"][0]["kp_id"])
        return one_page.tell(context, plan, state, held_before=held)

    async def _commit(
        self, lesson: dict, gen: int, events: list[dict], state: dict, board: dict,
        *, status: str, observation: dict | None = None, recap: dict | None = None, cards=(),
    ) -> list[dict]:
        events.append({
            "type": "state",
            "data": {
                "stage": state.get("stage"),
                "seg_idx": state.get("seg_idx", 0),
                "kp_cursor": state.get("kp_cursor", 0),
                "style_id": state.get("style_id"),
                "paused": status == "paused",
                **({"deck_id": state["deck_id"]} if isinstance(state.get("deck_id"), str) and state["deck_id"] else {}),
                **({"slide_no": state["slide_no"]} if isinstance(state.get("slide_no"), int) else {}),
            },
            "t_ms": time_ns() // 1_000_000,
        })
        writing = asyncio.create_task(asyncio.to_thread(
            self.repository.append_lesson_events,
            self.space_id, self.lesson_id, gen=gen, events=events, state=state, board=board, status=status,
            expected_seq=lesson["seq"], observation=observation, recap=recap,
            carry_over=state.get("carry_over"), cards=cards, include_student_games=True,
        ))
        try:
            recorded = await asyncio.shield(writing)
        except asyncio.CancelledError:
            await writing
            raise
        if recorded is None:
            raise ValueError("Lesson was removed while preparing this turn")
        return recorded

    async def _understand(self, event: dict, state: dict, ask: dict | None, item: dict | None, plan: dict) -> dict:
        if event["type"] == "ask_reply" and event.get("purpose") == "probe" and (ask or {}).get("purpose") == "probe":
            probed_item = _item_for_ask({"kind": "item", "item_id": (state.get("item") or {}).get("id")}, plan)
            reply_text = str(event.get("value", "")).strip()
            if not reply_text:
                raise InvalidAnswer("The reason could not be understood. Try rephrasing it.")
            result = await understand(self.gateway, reply_text, item=probed_item, active_ask=ask)
            if result.get("intent") == "unclear":
                return {**event, "reason_verdict": "none"}
            return {**event, "reason_verdict": result.get("reason", "none")}
        if event["type"] == "student_utterance" and not event.get("intent"):
            result = await understand(self.gateway, event["text"], item=item, active_ask=ask)
            intent = result["intent"]
            if intent in _QUICK_INTENTS:
                quick_event: dict = {"type": "quick_action", "kind": _QUICK_INTENTS[intent]}
                if intent == "confusion":
                    if event.get("selected_target") is not None:
                        quick_event["selected_target"] = event["selected_target"]
                    if isinstance(event.get("text"), str) and event["text"].strip():
                        quick_event["text"] = event["text"].strip()
                return quick_event
            if intent == "request_style":
                return {"type": "quick_action", "kind": f"style:{result.get('style_id', '')}"}
            if intent == "stop":
                return {"type": "control", "action": "pause"}
            if event.get("prefill") and intent == "answer" and item and item["type"] in OBJECTIVE_TYPES:
                return {"type": "prefill", "data": {"item_id": ask["item_id"], "value": result["value"],
                                                     "via": event.get("via", "text")}}
            return {**event, "intent": "question" if intent == "answer" else intent}
        if event["type"] != "student_answer" or not item or event.get("item_id") != ask.get("item_id"):
            return event
        if item["type"] in OBJECTIVE_TYPES:
            result = await grade_answer(
                self.gateway, item, event.get("value"), dont_know=bool(event.get("dont_know")), patience=20,
            )
            if result["verdict"] == "unjudged":
                raise invalid_answer(item, "unjudged")  # the question stays open for other words
        elif event.get("dont_know"):
            result = {"verdict": "dont_know"}
        else:
            result = await understand(self.gateway, str(event.get("value", "")), item=item, active_ask=ask)
            if result.get("verdict") not in {"correct", "partial", "incorrect", "dont_know"}:
                raise InvalidAnswer("The explanation could not be graded. Try rephrasing or choose Don't know.")
        return {**event, **result}

    def _learner(self) -> dict:
        learner = self.repository.get_learner_profile() or {}
        with self.repository.connection() as conn:
            rows = conn.execute("SELECT kp_id, p FROM kp_mastery WHERE space_id = ?", (self.space_id,)).fetchall()
            approaches = conn.execute("SELECT kind, n, success FROM approach_stats").fetchall()
        return {
            **learner, "mastery": {row["kp_id"]: row["p"] for row in rows},
            "approach_stats": {row["kind"]: {"n": row["n"], "success": row["success"]} for row in approaches},
        }

    def _context(
        self,
        lesson: dict,
        plan: dict,
        state: dict,
        args: dict,
        *,
        recent_avatar_action: str | None = None,
        move: str | None = None,
        student_slide_no: int | None = None,
    ) -> dict:
        context = {
            "title": plan["title"], "objectives": plan.get("objectives", []),
            "style_id": state.get("style_id", "guided"), "pace": state.get("pace", "normal"),
            "move_data": {key: value for key, value in args.items() if key not in {"evidence", "judge"}},
            "resolved_questions": state.get("items_done", {}),
            "recent_board": list((lesson["board"] or {}).values())[-15:],
        }
        plot_state = _plot_state(lesson.get("board"))
        if plot_state:
            context["student_plot_state"] = plot_state
        if recent_avatar_action:
            context["recent_avatar_action"] = recent_avatar_action
        if move == "OPEN":
            context["greeting_policy"] = "guilt_free_welcome"
            pending_hw = check_homework_in_lesson(self.repository, self.space_id)
            if pending_hw:
                context["pending_homework"] = [
                    {"id": hw["id"], "title": hw["title"], "kind": hw["kind"], "due_at": hw["due_at"]}
                    for hw in pending_hw
                ]
            praise = peek_pending_praise(self.repository)
            if praise:
                context["parent_praise"] = praise
        elif move == "WRAP":
            next_title = self._next_plan_lesson_title(lesson["plan_item_id"])
            if next_title:
                context["next_lesson_preview"] = next_title
        if lesson.get("character_id"):
            character = TutorCatalog(self.repository).resolve_active_character(lesson["character_id"])
            if character:
                context["teacher"] = {"name": character.name, "persona": character.persona.model_dump()}
        segments = plan["segments"]
        idx = state.get("seg_idx", 0)
        if move == "WRAP":
            context.update(self._wrap_sources(segments, idx, state.get("kp_cursor", 0)))
        elif idx < len(segments):
            segment = segments[idx]
            context["segment"] = {
                key: segment[key] for key in ("goal", "keypoints", "misconceptions", "backfills") if key in segment
            }
            pending_stems = {
                _normalized_stem(item["stem"]) for ref, item in plan.get("items", {}).items()
                if ref not in state.get("items_done", {}) and (item.get("stem") or "").strip()
            }
            if move in {"EXPLAIN", "REEXPLAIN"} and (args.get("approach") or {}).get("kind") == "example":
                context["verified_examples"] = [
                    {key: example[key] for key in ("stem", "options", "answer", "solution") if key in example}
                    for example in segment.get("examples", [])
                    if example.get("verify", {}).get("status") == "verified"
                    and example.get("solution") and example.get("stem")
                    and not _includes_check(example["stem"], pending_stems)
                ]
            if segment.get("sources") and move in {
                None, "OPEN", "EXPLAIN", "REEXPLAIN", "REPEAT", "EXAMPLE", "BACKFILL", "ANSWER_QUESTION",
            }:
                excerpts = retrieve_for_kp(self.repository, space_id=self.space_id, kp_id=segment["kp_id"], k=4)
                if move != "ANSWER_QUESTION" or one_page.is_page_plan(plan):
                    # Related search results can include the exercise sheet and its answer key.
                    excerpts = [
                        part for part in excerpts if part.source_ref
                        and not _includes_check(part.content, pending_stems)
                    ]
                context["source_excerpts"] = [
                    {"material_id": part.material_id, "page": part.page_no, "text": part.content[:3000]}
                    for part in excerpts
                ]
        active_kp_id = segments[idx]["kp_id"] if idx < len(segments) else None
        deck_id = state.get("deck_id") or plan.get("deck_id")
        if isinstance(deck_id, str) and deck_id:
            target_slide_no = (
                int(args["slide_no"])
                if isinstance(args.get("slide_no"), int)
                else (
                    student_slide_no
                    if isinstance(student_slide_no, int) and student_slide_no >= 1
                    else int(state.get("slide_no") or 1)
                )
            )
            slide_info = self._load_slide_context(deck_id, plan, target_slide_no)
            if slide_info is not None:
                context["active_slide"] = slide_info
        lesson_minigames = (
            list_minigames_for_lesson(self.repository, self.space_id, self.lesson_id)
            if self.repository is not None and hasattr(self.repository, "connection")
            else []
        )
        if lesson_minigames:
            active_mg_row = next(
                (r for r in reversed(lesson_minigames) if r.get("status") == "active"),
                lesson_minigames[-1],
            )
            mg_pub = active_mg_row.get("public_spec") if isinstance(active_mg_row.get("public_spec"), dict) else {}
            mg_state = active_mg_row.get("state") if isinstance(active_mg_row.get("state"), dict) else {}
            mg_tel = mg_state.get("telemetry") if isinstance(mg_state.get("telemetry"), dict) else {}
            mg_verif = mg_pub.get("verification") if isinstance(mg_pub.get("verification"), dict) else {}
            if active_mg_row.get("mechanic") == "playable_world" or mg_tel:
                context["active_minigame"] = {
                    "game_id": active_mg_row["id"],
                    "block_id": f"mg_{active_mg_row['id'][-8:]}",
                    "mechanic": active_mg_row["mechanic"],
                    "status": active_mg_row.get("status"),
                    "title": mg_pub.get("title"),
                    "prompt": mg_pub.get("prompt"),
                    "archetype": mg_pub.get("archetype"),
                    "style_pack": mg_pub.get("style_pack"),
                    "verification_passed": bool(mg_verif.get("passed", active_mg_row.get("verify_status") == "verified")),
                    "violated_rules": dict(mg_tel.get("violated_rules") or mg_state.get("violated_rules") or {}),
                    "followed_rules": dict(mg_tel.get("followed_rules") or {}),
                    "last_cause": mg_tel.get("last_cause"),
                    "cause_rule_id": mg_tel.get("cause_rule_id"),
                    "observe_text": str(mg_tel.get("observe_text") or ""),
                    "coaching_nudge": mg_tel.get("coaching_nudge"),
                }
        memories = build_compact_memory_summary(
            self.repository, space_id=self.space_id, kp_id=active_kp_id, max_chars=150,
        )
        if memories:
            context["learner_memories"] = memories
        return context

    def _load_slide_context(self, deck_id: str, plan: dict, slide_no: int) -> dict | None:
        plan_slides = plan.get("deck_slides")
        if isinstance(plan_slides, dict) and str(slide_no) in plan_slides:
            cached = plan_slides[str(slide_no)]
            if isinstance(cached, dict):
                return cached
        deck = self.repository.get_slide_deck(self.space_id, deck_id)
        if deck is None:
            return None
        slides = deck.get("slides") or []
        if not slides:
            return None
        matched = next((s for s in slides if int(s["slide_no"]) == slide_no), slides[0])
        return {
            "slide_no": int(matched["slide_no"]),
            "title": str(matched.get("title") or ""),
            "layout_kind": str(matched.get("layout_kind") or "bullets"),
            "slide_block_spec": build_slide_block_spec(deck, matched),
            "speaker_notes": str(matched.get("speaker_notes") or "")[:1500],
            "ai_script": matched.get("ai_script") or {},
            "kp_ids": matched.get("kp_ids") or [],
        }

    def _wrap_sources(self, segments: list[dict], index: int, taught_count: int) -> dict:
        covered = [(segment, segment.get("keypoints", [])) for segment in segments[:index]]
        if index < len(segments) and taught_count > 0:
            active = segments[index]
            covered.append((active, active.get("keypoints", [])[:taught_count]))
        excerpts = {}
        for segment, _ in reversed(covered):
            if not segment.get("sources"):
                continue
            for part in retrieve_for_kp(self.repository, space_id=self.space_id, kp_id=segment["kp_id"], k=4):
                if part.source_ref:
                    excerpts.setdefault(part.id, {
                        "material_id": part.material_id, "page": part.page_no, "text": part.content[:3000],
                    })
                if len(excerpts) == 4:
                    break
            if len(excerpts) == 4:
                break
        return {
            "covered_keypoints": [point for _, points in covered for point in points],
            "source_excerpts": list(excerpts.values()),
        }


async def _as_async(events):
    if hasattr(events, "__aiter__"):
        async for event in events:
            yield event
        return
    for event in events:
        yield event
