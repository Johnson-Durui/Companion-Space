from __future__ import annotations

import asyncio
import inspect
import json
import logging
import re
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from contextlib import aclosing
from dataclasses import dataclass
from typing import Any

from app.core.config import APP_ROOT
from app.learning.memory import build_compact_memory_summary
from app.llm.gateway import LLMGateway
from app.llm.prompts import data_block, render_prompt
from app.providers.base import Message
from app.services.tutor_catalog import TutorCatalog
from app.teaching.director import Decision
from app.teaching.lsp_parser import (
    CANONICAL_EMOTIONS,
    LspEvent,
    LspParser,
    normalize_cue_data,
    normalize_emotion,
)
from app.teaching.speech_text import clean_speech
from app.teaching.validators import answer_leaks, board_words, build_forbidden, validate_board

# How much the tutor says in one beat, in Chinese characters. A sentence that has begun is always finished.
_BUDGET = {"slow": 90, "normal": 140, "fast": 200}
_RUN_OVER = 1.25  # how far the last sentence may go beyond the budget
_SENTENCE_END = re.compile(r"[.!?\u3002\uff01\uff1f\u2026][\"')\]\u201d\u2019\uff09\u300b\u300d\u300f]*\s*$")
_SPEECH_WORD = re.compile(r"[A-Za-z0-9]+(?:['’.-][A-Za-z0-9]+)*[.,!?;:]?")


def _char_time(char: str) -> float:
    """The time a character takes, compared with a Chinese one. Three letters are spoken in that time."""
    return 1.0 if char.isdigit() or char >= "\u2e80" else 1 / 3


def _speech_time(text: str) -> float:
    return sum(map(_char_time, text))


def _sentence_at(events: list[LspEvent], position: int) -> list[str]:
    """The clauses from here to the end of the sentence; the parser hands over one clause at a time."""
    clauses = []
    for event in events[position:]:
        if event.type != "say":
            break
        clauses.append(event.data["text"])
        if _SENTENCE_END.search(clauses[-1]):
            break
    return clauses


def _next_speech_clause(text: str, remaining: float) -> tuple[str, str]:
    """Split speech into lines, never inside a word that fits a line of its own."""
    width = 45
    end, used = 0, 0.0
    for char in text[:width]:
        used += _char_time(char)
        if used > remaining + 1e-6:
            break
        end += 1
    if end < len(text):
        for word in _SPEECH_WORD.finditer(text):
            if word.start() >= end:
                break
            if end < word.end():
                if word.start() or len(word.group()) <= width:
                    end = word.start()
                break
    return text[:end].rstrip(), text[end:].lstrip()


_PRIVATE = {"HINT", "FEEDBACK_CORRECT", "FEEDBACK_PARTIAL", "SHOW_SOLUTION", "PROBE"}
# PROBE fires only after the learner already selected the correct objective choice,
# so blocking the already-chosen option text causes false-positive retries and full-beat buffering.
_PROTECTED = {"HINT", "FEEDBACK_PARTIAL", "NUDGE", "RESUME", "CLARIFY"}
_ITEM_INTRO = {"CHECK", "PRACTICE_ITEM", "VERIFY_SKIP"}
_TEACH_MOVES = {"EXPLAIN", "EXPLAIN_SLIDE", "EXAMPLE", "REEXPLAIN", "REPEAT", "SHOW_SOLUTION", "BACKFILL", "ANSWER_QUESTION"}
_ASKING_MOVES = {"PREDICT", "PROBE", "HINT", "FEEDBACK_PARTIAL", "STUDENT_SUMMARY", "CLARIFY", "NUDGE", "CALL_NAME", "MICRO_RECAP", "MINIGAME"}

_STYLE = {
    "guided": (
        "Style [guided]: Conversational Socratic micro-steps. Anchor on one visible condition first, "
        "lead the learner step by step with natural spoken clauses, and leave room to follow along."
    ),
    "direct": (
        "Style [direct]: Crisp takeaway-first cadence. State the core conclusion in the opening clause, "
        "then pin down only the one or two decisive conditions without filler."
    ),
    "analogy": (
        "Style [analogy]: Vivid intuition-first storytelling. Open with the concrete comparison from the "
        "prepared outline, map it back to the exact concept, and state where the comparison stops applying."
    ),
    "exam": (
        "Style [exam]: Focused exam-coach rhythm. Connect to the assessed skill or marking trigger when "
        "supplied, highlight the trap contrast, and name the key verification step."
    ),
    "rigorous": (
        "Style [rigorous]: Calm, explicit logical progression. Separate assumptions and domain conditions "
        "from conclusions, stating why each step holds."
    ),
}
_PACE = {
    "slow": "Pace [slow]: Use extra-short, gentle oral clauses and unhurried transitions.",
    "normal": "Pace [normal]: Use lively, conversational 1v1 video-call clauses with natural rhythm.",
    "fast": "Pace [fast]: Keep clauses brisk, tight, and high-density without skipping conditions.",
}
_ENCOURAGEMENT = {
    "more": "Encouragement [more]: Offer warm reassurance, normalize difficulty, and affirm concrete effort.",
    "normal": "Encouragement [normal]: Keep tone naturally supportive and grounded in real steps.",
    "direct": "Encouragement [direct]: Skip emotional padding; keep feedback crisp, respectful, and direct.",
}
_AVATAR_BRIDGE = {
    "greet": "Your body just waved hello; let your opening clause flow straight from a warm greeting.",
    "wave": "Your body just waved hello; let your opening clause flow straight from a warm greeting.",
    "praise": "Your body just gave an affirming praise gesture; carry that warmth into naming what was right.",
    "praise_thumbs_up": "Your body just gave a thumbs-up; carry that warmth into naming what was right.",
    "praise_clap": "Your body just applauded; carry that celebratory energy into naming what worked.",
    "cheer": "Your body just celebrated; let your first clause ride that genuine enthusiasm.",
    "celebrate": "Your body just celebrated; let your first clause ride that genuine enthusiasm.",
    "surprise": "Your body just reacted with pleasant surprise; acknowledge the clean breakthrough warmly.",
    "comfort": "Your body just offered gentle comfort; soften pressure first before taking one small step.",
    "gentle_encourage": "Your body just offered gentle reassurance; ease tension first, then guide one small step.",
    "encourage": "Your body just leaned in to encourage retry; open with steady confidence in the learner.",
    "think_chin": "Your body just paused in a thoughtful chin-rest; open like sharing a focused clue.",
    "think": "Your body just shifted into a thinking pose; open with reflective curiosity.",
    "hint": "Your body just raised a hint finger; deliver one focused directional nudge.",
    "board_point": "Your hand just pointed to the board; tie your opening clause directly to that board line.",
    "point_board": "Your hand just pointed to the board; tie your opening clause directly to that board line.",
    "board_glance": "Your gaze just glanced at the board; connect your next clause to what is written there.",
    "glance_board": "Your gaze just glanced at the board; connect your next clause to what is written there.",
    "empathy_nod": "Your head just nodded attentively; pick up the learner's point naturally.",
    "ack": "Your head just nodded attentively; pick up the learner's point naturally.",
    "nod": "Your head just nodded attentively; pick up the learner's point naturally.",
}
_INSTRUCTIONS = {
    "OPEN": (
        "Welcome the learner warmly in character without ever scolding missed days. "
        "State the supplied objectives and why this lesson matters. If pending_homework or parent_praise "
        "is present in the lesson context, briefly check in on homework and warmly relay the parent's praise."
    ),
    "PREDICT": "Ask for a quick intuitive prediction in one lively spoken turn without giving away its result.",
    "EXPLAIN": "Explain the current keypoint using the selected approach with short spoken clauses.",
    "EXPLAIN_SLIDE": (
        "Walk through the requested slide in active_slide clearly in character. Spotlight key bullets in order "
        "using <slide_step slide=\"...\" bullet=\"...\"/> or <point target=\"slide_main.1\"/>, highlight "
        "key_takeaways and misconception_callouts naturally, and check in warmly without inventing graded questions."
    ),
    "MINIGAME": (
        "Invite the learner into the verified interactive mini-game already placed on the board in one or two "
        "upbeat spoken clauses in character. Point to active_minigame.block_id and mention its goal warmly "
        "without reading every option or revealing any pairing, order, bucket, action sequence, or answer."
    ),
    "EXAMPLE": "Walk through the supplied verified example step by step without adding another example.",
    "REEXPLAIN": "Switch cleanly to the selected new approach and break the keypoint into smaller, clearer steps.",
    "REPEAT": "Walk through the current explanation again more slowly, pointing back to existing board lines.",
    "HINT": (
        "Use the graded current_submission to target a single next step. Base feedback on the submitted "
        "value and the given gap. Do not assume why the learner chose it. Never reveal the answer, "
        "solution, or confirming option, and do not quote or spotlight a single stem phrase that uniquely "
        "matches the correct option; point only to the question's criterion or what to compare across options."
    ),
    "FEEDBACK_CORRECT": (
        "Refer to the learner's actual answer and the verified item. Credit reasoning only when the learner "
        "expressed it. If they corrected an answer after a hint, identify what changed and the condition "
        "that makes the correction work. Leave any upcoming independent check for the director."
    ),
    "FEEDBACK_PARTIAL": "Affirm the part that was right, then invite the learner to fill one specific gap.",
    "SHOW_SOLUTION": "Walk through the supplied verified solution in order without changing numbers or conclusions.",
    "PROBE": (
        "Ask a concrete question about the reasoning behind the submitted choice, tied to one "
        "condition or step in the verified item. Do not reveal the expected reasoning or answer."
    ),
    "BACKFILL": "Review the supplied prerequisite outline clearly. Do not create questions or solutions.",
    "ANSWER_QUESTION": (
        "Answer the learner's question using the supplied excerpts and question_sources. "
        "When a relevant page has has_image=true and clarifies the answer, you may display it with an image block."
    ),
    "RESUME": "Reconnect to the current activity smoothly in one sentence without giving away the answer.",
    "ADJUST": "Confirm the requested pace or style adjustment briefly in character.",
    "STUDENT_SUMMARY": (
        "Invite the learner to explain the key relationship and why it holds in their own words. "
        "Ask one specific question grounded in this segment, then stop and wait without giving the explanation."
    ),
    "TRANSITION": (
        "Recap the finished segment briefly and bridge naturally into the next activity. If a student_summary "
        "is supplied, compare it with summary_keypoints for the completed segment. Acknowledge only what the "
        "learner expressed and briefly address any omission or misunderstanding before moving on."
    ),
    "CLARIFY": "Gently ask the learner to clarify what they meant.",
    "NUDGE": "Offer unhurried time or a hint in one warm sentence without giving away the answer.",
    "NUDGE_FOCUS": (
        "Gently check in with one warm sentence and recap the current step in one brief clause without scolding."
    ),
    "CALL_NAME": (
        "Address the learner warmly by name and ask one light ungraded mini-question to reconnect with the step just covered."
    ),
    "SUGGEST_BREAK": (
        "Warmly suggest a short 3 to 5 minute break and reassure the learner they can return right to this spot anytime."
    ),
    "MICRO_RECAP": (
        "Ask one brief ungraded check-in prompt inviting the learner to summarize the idea just explained in their own words."
    ),
    "BREAK": "Empathize with the effort and acknowledge the break options warmly.",
    "WRAP": (
        "Sum up only what happened, note what still needs practice from the lesson record, "
        "do not infer first-attempt accuracy or mastery from the final item status, "
        "and close with a brief encouraging preview hook for the next lesson if supplied."
    ),
    **dict.fromkeys(
        _ITEM_INTRO,
        "Say one brief transition into the next activity. If mentioning an activity, use the next_question "
        "data as the sole reference. Leave names, dates, locations, and other case details to the question "
        "itself. The application reads the actual question. Do not repeat the question, options, or answers.",
    ),
}
_DEBRIEF_INSTRUCTIONS = {
    "SHOW_SOLUTION": "Explain the supplied verified solution in order.",
    "REEXPLAIN": "Explain the same supplied verified solution once more with smaller steps.",
    "CHECK": "Briefly explain why the submitted answer matches the supplied verified answer.",
}
_EMOTIONS = CANONICAL_EMOTIONS
_LOG = logging.getLogger(__name__)

type StreamObserver = Callable[[LspEvent], Awaitable[None] | None]


@dataclass(frozen=True, slots=True)
class BeatGuide:
    """What the application asks for in one beat, in place of the standard text of its move."""

    instruction: str
    choreography: str | None = None
    # Checks the spoken words of the whole beat. What it refuses is generated once more, with ``if_refused`` added.
    accepts: Callable[[str], bool] | None = None
    if_refused: str = ""


def _opening_cue_spec(move: str, *, saw_board: bool, recent_action: str | None) -> dict[str, str]:
    if recent_action in {"comfort", "gentle_encourage", "encourage"} and move in {"HINT", "REEXPLAIN", "SHOW_SOLUTION"}:
        return {"gesture": "comfort", "look": "student", "emotion": "warm"}
    if move == "OPEN":
        return {"gesture": "wave", "look": "student", "emotion": "cheerful"}
    if move == "FEEDBACK_CORRECT":
        return {"gesture": "praise", "look": "student", "emotion": "cheerful"}
    if move in {"FEEDBACK_PARTIAL", "BREAK", "SUGGEST_BREAK"}:
        return {"gesture": "comfort", "look": "student", "emotion": "warm"}
    if move == "NUDGE_FOCUS":
        return {"gesture": "check_in", "look": "student", "emotion": "warm"}
    if move == "HINT":
        return {"gesture": "hint", "look": "student", "emotion": "playful"}
    if move == "MINIGAME":
        return {"gesture": "encourage", "look": "board", "emotion": "playful"}
    if move in _ASKING_MOVES:
        return {"gesture": "check_in", "look": "student", "emotion": "curious"}
    if move in _TEACH_MOVES:
        if saw_board:
            return {"gesture": "glance_board", "look": "board", "emotion": "focused"}
        return {"gesture": "explain", "look": "student", "emotion": "focused"}
    return {"gesture": "nod", "look": "student", "emotion": "warm"}


def _followup_cue_spec(
    move: str,
    *,
    say_index: int,
    ask_after: bool,
    has_board: bool,
    last_gesture: str | None,
) -> dict[str, str]:
    if move in _TEACH_MOVES:
        cycle = (
            {"gesture": "point_list", "look": "student", "emotion": "focused"},
            {"gesture": "hint", "look": "student", "emotion": "playful"},
            {"gesture": "nod", "look": "student", "emotion": "warm"},
            {
                "gesture": "glance_board" if has_board else "think",
                "look": "board" if has_board else "thinking",
                "emotion": "focused" if has_board else "curious",
            },
            {"gesture": "explain", "look": "student", "emotion": "warm"},
            {"gesture": "check_in", "look": "student", "emotion": "curious"},
            {
                "gesture": "point_board" if has_board else "encourage",
                "look": "board" if has_board else "student",
                "emotion": "focused" if has_board else "warm",
            },
            {"gesture": "think", "look": "thinking", "emotion": "curious"},
        )
    elif ask_after or move in _ASKING_MOVES:
        cycle = (
            {"gesture": "check_in", "look": "student", "emotion": "curious"},
            {"gesture": "encourage", "look": "student", "emotion": "warm"},
            {"gesture": "hint", "look": "student", "emotion": "playful"},
            {"gesture": "think", "look": "thinking", "emotion": "curious"},
            {"gesture": "nod", "look": "student", "emotion": "warm"},
        )
    elif move == "FEEDBACK_CORRECT":
        cycle = (
            {"gesture": "praise", "look": "student", "emotion": "cheerful"},
            {"gesture": "nod", "look": "student", "emotion": "cheerful"},
            {"gesture": "explain", "look": "student", "emotion": "warm"},
            {"gesture": "encourage", "look": "student", "emotion": "cheerful"},
        )
    else:
        cycle = (
            {"gesture": "explain", "look": "student", "emotion": "warm"},
            {"gesture": "nod", "look": "student", "emotion": "warm"},
            {"gesture": "point_list", "look": "student", "emotion": "focused"},
            {"gesture": "check_in", "look": "student", "emotion": "curious"},
            {"gesture": "encourage", "look": "student", "emotion": "warm"},
        )
    chosen = cycle[(say_index - 1) % len(cycle)]
    if chosen["gesture"] == last_gesture:
        chosen = cycle[say_index % len(cycle)]
    return dict(chosen)


def _choreography_guide(move: str, *, ask_after: bool) -> str:
    if move == "OPEN":
        return (
            "Choreography: Start with <cue gesture=\"wave\" look=\"student\" emotion=\"cheerful\"/>, "
            "write the lesson goals on <board>, glance or <point> to the board, and reconnect to the learner."
        )
    if move in _TEACH_MOVES:
        return (
            "Choreography: Write or update <board> before speaking; use <point target=\"...\"/> when "
            "explaining a specific step line; interleave varied <cue> beats (explain, point_list, think, nod) "
            "between spoken clauses so posture and gaze evolve naturally."
        )
    if move == "FEEDBACK_CORRECT":
        return (
            "Choreography: Open with <cue gesture=\"praise\" look=\"student\" emotion=\"cheerful\"/> and "
            "optionally <point> or <mark> the key step on the board."
        )
    if move in {"FEEDBACK_PARTIAL", "BREAK", "SUGGEST_BREAK"}:
        return (
            "Choreography: Open with <cue gesture=\"comfort\" look=\"student\" emotion=\"warm\"/> and "
            "close with <cue gesture=\"check_in\" look=\"student\" emotion=\"curious\"/> when inviting a reply."
        )
    if move == "HINT":
        return (
            "Choreography: Use <cue gesture=\"hint\" look=\"student\" emotion=\"playful\"/> (and <point> to "
            "relevant board conditions if present), then <cue gesture=\"check_in\" look=\"student\"/> before inviting retry."
        )
    if ask_after or move in _ASKING_MOVES:
        return (
            "Choreography: Place <cue gesture=\"check_in\" look=\"student\" emotion=\"curious\"/> before the "
            "inviting clause so gaze meets the learner."
        )
    return "Choreography: Pair spoken turns with a natural <cue> gaze/gesture shift."


class Realizer:
    def __init__(
        self,
        gateway: LLMGateway,
        *,
        repository: Any = None,
        space_id: str | None = None,
    ) -> None:
        self.gateway = gateway
        self.repository = repository
        self.space_id = space_id
        self.prompt_dir = APP_ROOT / "libs" / "prompts" / "v3"
        self._stream_observer: StreamObserver | None = None

    def set_stream_observer(self, observer: StreamObserver | None) -> None:
        self._stream_observer = observer

    async def _notify_observer(self, event: LspEvent) -> None:
        observer = self._stream_observer
        if observer is None:
            return
        outcome = observer(event)
        if inspect.isawaitable(outcome):
            await outcome

    def _load_repo_personalization(self, character_id: str | None, active_kp_id: str | None) -> dict[str, Any]:
        if self.repository is None:
            return {}
        profile = self.repository.get_learner_profile() or {}
        enrollment = (
            self.repository.get_course_enrollment(self.space_id) or {}
            if self.space_id
            else {}
        )
        character = TutorCatalog(self.repository).resolve_active_character(character_id)
        memories = (
            build_compact_memory_summary(self.repository, space_id=self.space_id, kp_id=active_kp_id, max_chars=180)
            if self.space_id
            else []
        )
        tutor_extra: dict[str, Any] = {}
        if character is not None:
            tutor_extra = {
                "id": character.id,
                "name": character.name,
                "persona": character.persona.model_dump(),
                "default_style_id": character.default_style_id,
                "tagline": character.tagline,
                "greeting": character.greeting,
            }
        return {
            "profile": profile,
            "enrollment": enrollment,
            "tutor": tutor_extra,
            "memories": memories,
        }

    async def _personalize(self, context: dict) -> tuple[dict[str, Any], dict[str, Any]]:
        segment = context.get("segment") if isinstance(context.get("segment"), Mapping) else {}
        active_kp_id = segment.get("kp_id") if isinstance(segment.get("kp_id"), str) else None
        character_id = context.get("character_id") if isinstance(context.get("character_id"), str) else None

        repo_data = (
            await asyncio.to_thread(self._load_repo_personalization, character_id, active_kp_id)
            if self.repository is not None
            else {}
        )

        raw_teacher = context.get("teacher") if isinstance(context.get("teacher"), Mapping) else {}
        repo_tutor = repo_data.get("tutor") if isinstance(repo_data.get("tutor"), Mapping) else {}
        raw_persona = (
            raw_teacher.get("persona")
            if isinstance(raw_teacher.get("persona"), Mapping)
            else (context.get("persona") if isinstance(context.get("persona"), Mapping) else repo_tutor.get("persona") or {})
        )

        raw_learner = context.get("learner") if isinstance(context.get("learner"), Mapping) else {}
        repo_profile = repo_data.get("profile") if isinstance(repo_data.get("profile"), Mapping) else {}
        repo_enrollment = repo_data.get("enrollment") if isinstance(repo_data.get("enrollment"), Mapping) else {}

        nickname = str(raw_learner.get("nickname") or context.get("nickname") or repo_profile.get("nickname") or "").strip()
        address_user_as = str(raw_persona.get("address_user_as") or "").strip()
        if nickname and address_user_as in {"", "\u4f60"}:
            effective_address = nickname
        elif nickname and address_user_as:
            effective_address = f"{nickname} / {address_user_as}"
        else:
            effective_address = address_user_as

        persona_payload: dict[str, Any] = {}
        tutor_name = str(raw_teacher.get("name") or repo_tutor.get("name") or "").strip()
        if tutor_name:
            persona_payload["name"] = tutor_name
        for field in ("relationship", "traits", "catchphrases", "address_user_as"):
            value = raw_persona.get(field)
            if value:
                persona_payload[field] = value
        if effective_address:
            persona_payload["effective_address"] = effective_address
        for extra_field in ("default_style_id", "tagline", "greeting"):
            val = raw_teacher.get(extra_field) or repo_tutor.get(extra_field)
            if val:
                persona_payload[extra_field] = val
        custom_instructions = (
            context.get("custom_instructions")
            or raw_persona.get("custom_instructions")
            or raw_teacher.get("custom_instructions")
        )
        if isinstance(custom_instructions, str) and custom_instructions.strip():
            persona_payload["custom_instructions"] = custom_instructions.strip()[:300]

        memories: list[str] = []
        for source_list in (
            context.get("learner_memories"),
            context.get("memory_facts"),
            raw_learner.get("memory_facts"),
            repo_data.get("memories"),
        ):
            if isinstance(source_list, list):
                for entry in source_list:
                    text = (
                        str(entry.get("statement", "")).strip()
                        if isinstance(entry, Mapping)
                        else str(entry).strip()
                    )
                    if text and text not in memories:
                        memories.append(text)

        resolved = context.get("resolved_questions") if isinstance(context.get("resolved_questions"), Mapping) else {}
        recent_mistakes = [str(k) for k, v in resolved.items() if v in {"incorrect", "revealed"}]
        move_data = context.get("move_data") if isinstance(context.get("move_data"), Mapping) else {}

        learner_payload: dict[str, Any] = {}
        if nickname:
            learner_payload["nickname"] = nickname
        for key in ("level", "encouragement", "preferred_style_id", "interests"):
            val = raw_learner.get(key) if key in raw_learner else repo_profile.get(key)
            if val:
                learner_payload[key] = val
        for key in ("goal_type", "exam_name", "target_score", "teacher_hints"):
            val = (
                raw_learner.get(key)
                if key in raw_learner
                else (context.get(key) if key in context else repo_enrollment.get(key))
            )
            if val not in (None, "", []):
                learner_payload[key] = val
        if memories:
            learner_payload["memory_facts"] = memories[:4]
        if recent_mistakes:
            learner_payload["recent_mistakes"] = recent_mistakes[-4:]
        for diag_key in ("gap", "misconception"):
            if isinstance(move_data.get(diag_key), str) and move_data[diag_key].strip():
                learner_payload[diag_key] = move_data[diag_key].strip()
        recent_action = context.get("recent_avatar_action")
        if isinstance(recent_action, str) and recent_action.strip():
            learner_payload["recent_avatar_action"] = recent_action.strip()

        return persona_payload, learner_payload

    async def run(
        self,
        decision: Decision,
        *,
        context: dict,
        board: dict,
        item: dict | None = None,
        cancel: asyncio.Event | None = None,
        guide: BeatGuide | None = None,
    ) -> AsyncIterator[LspEvent]:
        move = decision.move
        if move is None:
            return
        if item and item.get("verify", {}).get("status") != "verified":
            raise ValueError("An unverified item cannot be presented")

        pace = str(context.get("pace") or "normal")
        budget = _BUDGET.get(pace, _BUDGET["normal"])
        is_debrief = context.get("mode") == "practice_debrief"

        persona_payload, learner_payload = (
            ({}, {}) if is_debrief else await self._personalize(context)
        )
        effective_style_id = str(
            context.get("style_id")
            or persona_payload.get("default_style_id")
            or learner_payload.get("preferred_style_id")
            or "guided"
        )
        style = _STYLE.get(effective_style_id, _STYLE["guided"])

        data = data_block("lesson", json.dumps(context, ensure_ascii=False))
        if item and move in _PRIVATE:
            data += "\n" + data_block("item_private", json.dumps(item, ensure_ascii=False))
        if item and move in _ITEM_INTRO and not is_debrief:
            data += "\n" + data_block("next_question", json.dumps({
                "stem": item.get("stem_spoken") or item["stem"],
                "type": item["type"],
            }, ensure_ascii=False))

        persona_block = (
            data_block("tutor_persona", json.dumps(persona_payload, ensure_ascii=False)) + "\n"
            if persona_payload
            else ""
        )
        learner_block = (
            data_block("learner_context", json.dumps(learner_payload, ensure_ascii=False)) + "\n"
            if learner_payload
            else ""
        )

        instruction_parts = [guide.instruction if guide else _INSTRUCTIONS[move], style]
        if is_debrief:
            instruction_text = (
                f"{_DEBRIEF_INSTRUCTIONS[move]} Use only the supplied verified item, answer, and solution. "
                "Do not invent examples, facts, questions, or follow-up exercises. Do not ask the learner anything."
            )
            instruction_parts = [instruction_text, style]
        else:
            instruction_parts.append(_PACE.get(pace, _PACE["normal"]))
            encouragement = str(learner_payload.get("encouragement") or "normal")
            if encouragement in _ENCOURAGEMENT:
                instruction_parts.append(_ENCOURAGEMENT[encouragement])
            if persona_payload:
                instruction_parts.append(
                    "Speak authentically in the supplied tutor_persona voice and address style, "
                    "using short natural video-call clauses rather than stiff textbook prose."
                )
            if learner_payload.get("memory_facts") or learner_payload.get("recent_mistakes"):
                instruction_parts.append(
                    "When directly relevant to this step, weave one brief, organic callback to the learner's "
                    "memory_facts or recent_mistakes without reciting raw profile fields."
                )
            move_data = context.get("move_data") if isinstance(context.get("move_data"), Mapping) else {}
            if move in {"EXPLAIN", "REEXPLAIN"}:
                instruction_parts.append(
                    "Use source excerpts for concepts and conditions. For a worked example use only a relevant "
                    "entry in verified_examples with its original inputs and solution. If none fits, explain "
                    "the concept without a new worked case. Leave independent exercises for the learner."
                )
            if move == "REEXPLAIN" and isinstance(context.get("selected_step"), Mapping):
                instruction_parts.append(
                    "Anchor your explanation strictly on selected_step (the exact board line the learner pointed to). "
                    "Explain why that step holds using the newly selected approach (different from earlier), address "
                    "student_question directly if supplied, and invite the learner to supply the next step without "
                    "revealing answers or later derivation steps."
                )
            elif move == "EXPLAIN" and isinstance(move_data.get("student_next_step"), str) and move_data["student_next_step"].strip():
                instruction_parts.append(
                    "Evaluate the learner's student_next_step against selected_step and the supplied sources. "
                    "Respond directly to what the learner actually wrote, confirming valid reasoning or gently "
                    "correcting any specific gap without revealing protected answers or inventing new exercises."
                )
            if context.get("active_slide") and move in {
                "OPEN", "EXPLAIN", "EXPLAIN_SLIDE", "REEXPLAIN", "REPEAT", "ANSWER_QUESTION",
            }:
                instruction_parts.append(
                    "Ground your spoken explanation in active_slide (title, bullets, key_takeaways, "
                    "misconception_callouts, and speaker_notes). Emit <slide_step slide=\"N\" bullet=\"K\"/> "
                    "or <point target=\"slide_main.K\"/> right before explaining bullet K so the slide spotlight "
                    "moves in sync with your voice."
                )
            if context.get("student_plot_state") and move in {
                "EXPLAIN", "PREDICT", "REEXPLAIN", "CHECK", "FEEDBACK_CORRECT", "FEEDBACK_PARTIAL", "PROBE",
            }:
                instruction_parts.append(
                    "Ground any graph discussion or follow-up question in the learner's actual current parameter "
                    "values from student_plot_state, highlighting any adjusted_params explicitly."
                )
            active_mg = context.get("active_minigame")
            if isinstance(active_mg, Mapping) and (
                active_mg.get("violated_rules") or active_mg.get("last_cause") or active_mg.get("archetype")
            ):
                instruction_parts.append(
                    "Use active_minigame live telemetry (archetype, violated_rules, last_cause, observe_text, "
                    "and coaching_nudge) to coach the learner's exact observed misconception in the simulation "
                    "world with Socratic guidance without revealing the winning action sequence."
                )
            recent_action = learner_payload.get("recent_avatar_action") or context.get("recent_avatar_action")
            if isinstance(recent_action, str) and recent_action in _AVATAR_BRIDGE:
                instruction_parts.append(_AVATAR_BRIDGE[recent_action])

        instruction_parts.append(
            f"Total spoken text: at most {budget} Chinese characters, or {budget // 2} words in a language with letters. "
            "End with a complete sentence."
        )
        instruction = " ".join(instruction_parts)
        choreo = "" if is_debrief else "\n" + (
            guide.choreography if guide and guide.choreography
            else _choreography_guide(move, ask_after=bool(decision.ask))
        )

        system = render_prompt(self.prompt_dir, "live/system", {})
        protected = item is not None and not is_debrief and (
            move in _PROTECTED or (move in {"REEXPLAIN", "EXPLAIN"} and bool(context.get("protect_parked_item")))
        )
        recent_action_str = (
            str(context.get("recent_avatar_action"))
            if isinstance(context.get("recent_avatar_action"), str)
            else None
        )

        refused = "Do not state any answer term, result, or option identifier." if protected else ""
        checked = bool(guide and guide.accepts) and not protected
        for attempt in range(2 if protected or checked else 1):
            retry = f"\n{refused or guide.if_refused}" if attempt else ""
            prompt = render_prompt(self.prompt_dir, "live/context", {
                "persona_context": persona_block,
                "learner_context": learner_block,
                "classroom_context": data,
                "classroom_instruction": instruction + retry,
                "choreography_guide": choreo,
            })
            events = self._generate(
                system,
                prompt,
                board,
                budget,
                cancel,
                move=move,
                ask_after=bool(decision.ask),
                auto_cue=not is_debrief,
                recent_action=recent_action_str,
            )
            if checked and not attempt:
                held = [event async for event in events]
                if not guide.accepts("".join(str(event.data.get("text", "")) for event in held if event.type == "say")):
                    continue
                for event in held:
                    await self._notify_observer(event)
                    yield event
                return
            if not protected:
                async with aclosing(events):
                    async for event in events:
                        await self._notify_observer(event)
                        yield event
                return
            buffered = [event async for event in events]
            forbidden = build_forbidden(item)
            visible = "\n".join(map(board_words, board.values()))
            text = " ".join(f"{event.data.get('text', '')} {board_words(event.data)}" for event in buffered)
            if text.strip() and not answer_leaks(text, forbidden, visible_text=visible):
                for event in buffered:
                    await self._notify_observer(event)
                    yield event
                return

        if move == "HINT":
            fallback = (item.get("fallback_hints") or {}).get(str(decision.args.get("level")), "")
        else:
            messages = json.loads((APP_ROOT / "services/api/app/i18n/zh-CN.json").read_text(encoding="utf-8"))
            fallback = messages["lesson_protected_reply"]
        fallback = clean_speech(fallback)
        if not fallback or answer_leaks(fallback, forbidden, visible_text=visible):
            raise ValueError("The teacher could not produce a safe hint")
        safe_cue = normalize_cue_data(
            {"gesture": "hint" if move == "HINT" else "comfort", "look": "student"}
        )
        if safe_cue is not None and not is_debrief:
            cue_event = LspEvent("cue", safe_cue)
            await self._notify_observer(cue_event)
            yield cue_event
        say_event = LspEvent("say", {"text": fallback, "emotion": "neutral"})
        await self._notify_observer(say_event)
        yield say_event

    async def _generate(
        self,
        system: str,
        prompt: str,
        board: dict,
        budget: int,
        cancel: asyncio.Event | None,
        *,
        move: str = "EXPLAIN",
        ask_after: bool = False,
        auto_cue: bool = True,
        recent_action: str | None = None,
    ) -> AsyncIterator[LspEvent]:
        parser = LspParser(board)
        blocks = {block_id: dict(block) for block_id, block in board.items()}
        spoken = 0.0  # in Chinese characters
        say_count = 0
        invalid_ops = 0
        budget_exhausted = False
        saw_board_in_beat = False
        has_gesture_since_last_say = False
        last_gesture: str | None = None

        def validate(events: list[LspEvent]):
            nonlocal spoken, say_count, invalid_ops, budget_exhausted
            nonlocal saw_board_in_beat, has_gesture_since_last_say, last_gesture

            clauses_left, endless = 0, False
            for position, event in enumerate(events):
                if event.type == "say":
                    text = clean_speech(event.data["text"])
                    if not clauses_left:  # a sentence begins: say all of it or nothing
                        sentence = _sentence_at(events, position)
                        clauses_left = len(sentence)
                        whole = spoken + sum(_speech_time(clean_speech(clause)) for clause in sentence)
                        complete = _SENTENCE_END.search(sentence[-1]) is not None
                        if say_count and (spoken >= budget or whole > budget * _RUN_OVER):
                            budget_exhausted = True
                        endless = whole > budget * (2 if complete else _RUN_OVER)
                    clauses_left -= 1
                    if endless and say_count and spoken + _speech_time(text) > budget:
                        budget_exhausted = True
                    if budget_exhausted or not text:
                        continue
                    emotion = normalize_emotion(event.data.get("emotion"), default="neutral")
                    while text:
                        phrase, text = _next_speech_clause(text, budget - spoken if endless else budget * 2)
                        if not phrase:
                            budget_exhausted = True
                            break
                        if auto_cue and not has_gesture_since_last_say:
                            spec = (
                                _opening_cue_spec(move, saw_board=saw_board_in_beat, recent_action=recent_action)
                                if say_count == 0
                                else _followup_cue_spec(
                                    move,
                                    say_index=say_count,
                                    ask_after=ask_after,
                                    has_board=bool(blocks),
                                    last_gesture=last_gesture,
                                )
                            )
                            synthesized = normalize_cue_data(spec)
                            if synthesized is not None:
                                last_gesture = synthesized.get("gesture")
                                yield LspEvent("cue", synthesized)
                        spoken += _speech_time(phrase)
                        say_count += 1
                        has_gesture_since_last_say = False
                        yield LspEvent("say", {"text": phrase, "emotion": emotion if emotion in _EMOTIONS else "neutral"})
                elif event.type == "cue":
                    if event.data.get("_invalid"):
                        invalid_ops += 1
                        continue
                    if budget_exhausted:
                        continue
                    cue_data = normalize_cue_data(event.data)
                    if cue_data is None:
                        invalid_ops += 1
                        continue
                    if "target" in cue_data and not validate_board(LspEvent("point", {"target": cue_data["target"]}), blocks):
                        cue_data.pop("target", None)
                    has_gesture_since_last_say = True
                    last_gesture = cue_data.get("gesture") or last_gesture
                    yield LspEvent("cue", cue_data)
                elif event.type == "pause":
                    if event.data.get("_invalid"):
                        invalid_ops += 1
                        continue
                    if budget_exhausted:
                        continue
                    yield event
                elif validate_board(event, blocks):
                    if event.type in {"board", "mark", "board_param", "slide_step"}:
                        saw_board_in_beat = True
                    if event.type in {"point", "slide_step"}:
                        has_gesture_since_last_say = True
                        last_gesture = "point_board"
                    yield event
                else:
                    invalid_ops += 1

        chunks = self.gateway.stream_text("live", system, [Message(role="user", content=prompt)], cancel=cancel)
        async with aclosing(chunks):
            async for chunk in chunks:
                for event in validate(parser.feed(chunk)):
                    yield event
        for event in validate(parser.finish()):
            yield event
        if parser.stray_text or parser.stray_ask or invalid_ops:
            _LOG.info(
                "lsp_stray_text=%d lsp_stray_ask=%d lsp_invalid_ops=%d", parser.stray_text, parser.stray_ask, invalid_ops,
            )
