from __future__ import annotations

import asyncio
import json
import logging
import struct
from contextlib import suppress
from dataclasses import replace
from functools import lru_cache
from time import monotonic
from typing import TYPE_CHECKING

from starlette.websockets import WebSocket, WebSocketDisconnect

from app.core.config import APP_ROOT
from app.core.errors import CodedValueError
from app.providers.errors import ProviderError, provider_error_code
from app.supervision.focus import (
    VALID_FOCUS_SOURCES,
    VALID_FOCUS_STATES,
    record_focus_aggregate,
    resolve_course_experience,
)
from app.supervision.reports import get_parent_settings
from app.teaching.director import VALID_MINIGAME_MECHANICS, VALID_STYLES
from app.teaching.lsp_parser import CANONICAL_CUE_GESTURES, LspEvent, normalize_cue_data, normalize_emotion
from app.teaching.minigames import MinigameEngine, MinigameSubmitRequest, MinigameTelemetryRequest
from app.teaching.realizer import Realizer
from app.teaching.runtime import LessonRuntime, PreparedBeat
from app.teaching.timers import FocusTimerTracker, lesson_time_limit_ms, silence_delay_ms
from app.teaching.understanding import InvalidAnswer
from app.voice.stt import MAX_PCM_BYTES, VoiceTranscriber
from app.voice.tts.engines import resolve_tts
from app.voice.tts.pipeline import SpeechQueue, SpeechSynthesisError, VoiceSpec, split_speech

if TYPE_CHECKING:
    from app.api.deps import ServiceContainer

logger = logging.getLogger(__name__)
_QUICK = {"confused", "example", "hint", "show_answer", "repeat", "skip", "slower", "faster", "break", "continue", "minigame"}
_MAX_AWAY_MS = 86_400_000
_AVATAR_ACTIONS = frozenset({
    "greet",
    "empathy_nod",
    "think_chin",
    "praise_thumbs_up",
    "praise_clap",
    "gentle_encourage",
    "board_point",
    "farewell",
    "praise",
    "surprise",
    "comfort",
    "encourage",
    "hint",
    "ack",
    "board_glance",
    "celebrate",
    *CANONICAL_CUE_GESTURES,
})


@lru_cache(maxsize=1)
def _i18n_messages() -> dict[str, str]:
    path = APP_ROOT / "services/api/app/i18n/zh-CN.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _instant_ack_for_verdict(verdict: str) -> tuple[str, str, dict[str, str]] | None:
    msgs = _i18n_messages()
    if verdict == "correct":
        text = msgs.get("instant_ack_correct", "").strip()
        cue = normalize_cue_data({"gesture": "praise", "look": "student", "emotion": "cheerful"}) or {}
        return (text, "cheerful", cue) if text else None
    if verdict == "partial":
        text = msgs.get("instant_ack_partial", "").strip()
        cue = normalize_cue_data({"gesture": "encourage", "look": "student", "emotion": "warm"}) or {}
        return (text, "warm", cue) if text else None
    if verdict in {"incorrect", "dont_know"}:
        text = msgs.get("instant_ack_retry", "").strip()
        cue = normalize_cue_data({"gesture": "comfort", "look": "student", "emotion": "warm"}) or {}
        return (text, "warm", cue) if text else None
    return None


def _normalize_selected_target(raw: object) -> dict[str, object] | None:
    if not isinstance(raw, dict):
        return None
    target = raw.get("target")
    block_id = raw.get("block_id")
    line = raw.get("line")
    if isinstance(target, str) and 0 < len(target.strip()) <= 128:
        clean_target = target.strip()
        head, sep, tail = clean_target.partition(".")
        resolved_block = block_id.strip() if isinstance(block_id, str) and 0 < len(block_id.strip()) <= 64 else head
        resolved_line = (
            line if type(line) is int and line >= 1
            else (int(tail) if sep and tail.isascii() and tail.isdecimal() and int(tail) >= 1 else None)
        )
    elif isinstance(block_id, str) and 0 < len(block_id.strip()) <= 64:
        resolved_block = block_id.strip()
        resolved_line = line if type(line) is int and line >= 1 else None
        clean_target = f"{resolved_block}.{resolved_line}" if resolved_line is not None else resolved_block
    else:
        return None
    if not resolved_block:
        return None
    result: dict[str, object] = {"target": clean_target, "block_id": resolved_block}
    if resolved_line is not None:
        result["line"] = resolved_line
    text = raw.get("text")
    if isinstance(text, str) and text.strip():
        result["text"] = text.strip()[:500]
    return result


def _with_avatar_action(payload: dict, data: dict) -> dict:
    enriched = dict(payload)
    action = data.get("recent_avatar_action")
    if isinstance(action, str) and action in _AVATAR_ACTIONS:
        enriched["recent_avatar_action"] = action
    selected = _normalize_selected_target(data.get("selected_target"))
    if selected is not None:
        enriched["selected_target"] = selected
    raw_slide = data.get("slide_no")
    if type(raw_slide) is int and 1 <= raw_slide <= 500:
        enriched["slide_no"] = raw_slide
    return enriched


def _validate_focus_state(data: dict) -> dict:
    """Validate whitelisted focus.state WS payload (G-I6: zero frames/raw streams)."""
    allowed_keys = {"state", "away_ms", "source"}
    if not set(data.keys()) <= allowed_keys:
        raise ValueError("Invalid focus state")
    state = data.get("state")
    if not isinstance(state, str) or state not in VALID_FOCUS_STATES:
        raise ValueError("Invalid focus state")
    validated: dict[str, object] = {"state": state}
    if "away_ms" in data and data["away_ms"] is not None:
        away_ms = data["away_ms"]
        if type(away_ms) is not int or not (0 <= away_ms <= _MAX_AWAY_MS):
            raise ValueError("Invalid focus state")
        validated["away_ms"] = away_ms
    if "source" in data and data["source"] is not None:
        source = data["source"]
        if not isinstance(source, str) or source not in VALID_FOCUS_SOURCES:
            raise ValueError("Invalid focus state")
        validated["source"] = source
    return validated


def _point_to_cue_payload(point_data: dict) -> dict[str, str]:
    cue = normalize_cue_data({"gesture": "point_board", "look": "board", "emotion": "focused"}) or {
        "gesture": "point_board",
        "look": "board",
        "emotion": "focused",
    }
    target = point_data.get("target")
    if isinstance(target, str) and target.strip():
        cue["target"] = target.strip()
    return cue


def _merge_pending_cue(existing: dict[str, str] | None, incoming: dict[str, str]) -> dict[str, str]:
    if existing is None:
        return dict(incoming)
    merged = dict(incoming)
    if "target" not in merged and "target" in existing:
        merged["target"] = existing["target"]
    if (
        merged.get("emotion") in {None, "", "neutral", "focused"}
        and existing.get("emotion") not in {None, "", "neutral"}
        and merged.get("gesture") in {"point_board", "glance_board"}
    ):
        merged["emotion"] = existing["emotion"]
    return merged


def _continuation_cue(
    seg: int,
    emotion: str,
    *,
    has_board: bool,
    last_gesture: str | None,
) -> dict[str, str]:
    cycle: tuple[tuple[str, str], ...] = (
        ("explain", "student"),
        ("point_list", "student"),
        ("glance_board" if has_board else "nod", "board" if has_board else "student"),
        ("check_in", "student"),
        ("hint", "student"),
        ("nod", "student"),
        ("encourage", "student"),
    )
    index = max(0, seg - 1) % len(cycle)
    gesture, look = cycle[index]
    if gesture == last_gesture:
        gesture, look = cycle[(index + 1) % len(cycle)]
    resolved_emotion = emotion if emotion and emotion != "neutral" else ("focused" if look == "board" else "warm")
    return normalize_cue_data({"gesture": gesture, "look": look, "emotion": resolved_emotion}) or {
        "gesture": gesture,
        "look": look,
        "emotion": resolved_emotion,
    }


def _normalize_word_timings(raw: object) -> list[dict[str, object]]:
    if not isinstance(raw, (list, tuple)):
        return []
    timings: list[dict[str, object]] = []
    for entry in raw:
        if isinstance(entry, dict):
            offset = entry.get("offsetMs", entry.get("offset_ms"))
            duration = entry.get("durationMs", entry.get("duration_ms"))
            text = entry.get("text")
        else:
            offset = getattr(entry, "offset_ms", getattr(entry, "offsetMs", None))
            duration = getattr(entry, "duration_ms", getattr(entry, "durationMs", None))
            text = getattr(entry, "text", None)
        if not isinstance(text, str) or not text:
            continue
        try:
            offset_ms = max(0, int(round(float(offset))))
            duration_ms = max(0, int(round(float(duration))))
        except (TypeError, ValueError):
            continue
        timings.append({"offsetMs": offset_ms, "durationMs": duration_ms, "text": text})
    return timings


def _sanitize_outbound_row(row: dict) -> dict | None:
    if row.get("type") != "cue":
        return row
    data = row.get("data")
    if not isinstance(data, dict) or data.get("_invalid"):
        return None
    normalized = normalize_cue_data(data)
    if normalized is None:
        return None
    return {**row, "data": normalized}


def _student_event(command: str, data: dict) -> dict:
    match command:
        case "student.text":
            value = data.get("text")
            if isinstance(value, str) and 0 < len(value.strip()) <= 3000:
                return _with_avatar_action({"type": "student_utterance", "text": value.strip(), "via": "text", "prefill": True}, data)
        case "student.answer":
            value, item_id, via = data.get("value"), data.get("item_id"), data.get("via", "control")
            if isinstance(item_id, str) and 0 < len(item_id) <= 128 and via in ("control", "text", "voice"):
                unknown = data.get("dont_know") is True
                scalar = isinstance(value, str) and 0 < len(value.strip()) <= 3000
                choices = isinstance(value, list) and 0 < len(value) <= 32 and all(
                    isinstance(key, str) and 0 < len(key) <= 128 for key in value
                )
                if unknown or scalar or choices:
                    return _with_avatar_action(
                        {"type": "student_answer", "item_id": item_id, "via": via,
                         "value": None if unknown else value, "dont_know": unknown},
                        data,
                    )
        case "student.reply":
            purpose, value = data.get("purpose"), data.get("value")
            if isinstance(purpose, str) and 0 < len(purpose) <= 64 and isinstance(value, str) and 0 < len(value) <= 3000:
                return _with_avatar_action({"type": "ask_reply", "purpose": purpose, "value": value}, data)
        case "student.quick":
            action = data.get("kind")
            if isinstance(action, str) and (
                action in _QUICK
                or action.removeprefix("style:") in VALID_STYLES and action.startswith("style:")
                or action.startswith("locate:") and 0 < len(action.removeprefix("locate:")) <= 128
                or (
                    action.startswith("slide_explain:")
                    and action.removeprefix("slide_explain:").isascii()
                    and action.removeprefix("slide_explain:").isdecimal()
                    and 1 <= int(action.removeprefix("slide_explain:")) <= 500
                )
                or (
                    action.startswith("minigame:")
                    and action.removeprefix("minigame:") in VALID_MINIGAME_MECHANICS
                )
            ):
                return _with_avatar_action({"type": "quick_action", "kind": action}, data)
        case "lesson.control":
            if data.get("action") in ("pause", "resume", "end"):
                return {"type": "control", "action": data["action"]}
    raise ValueError("Invalid classroom action")


class LiveLesson:
    def __init__(self, socket: WebSocket, container: ServiceContainer, space_id: str, lesson_id: str) -> None:
        self.socket = socket
        self.container = container
        self.repository = container.repository
        self.runtime = LessonRuntime(self.repository, container.gateway, space_id, lesson_id, jobs=container.jobs)
        self.runtime.realizer = Realizer(
            container.gateway,
            repository=self.repository,
            space_id=space_id,
        )
        self.space_id = space_id
        self.id = lesson_id
        self.lesson: dict = {}
        # Silence / beat / time_up timer slot (reset ONLY by student.activity / normal turn transitions)
        self.waiting = 0.0
        self.deadline: float | None = None
        self.next_event: str | None = None
        # INDEPENDENT focus timer slot (completely separate from self.next_event / self.deadline — G-I5!)
        self.focus_tracker = FocusTimerTracker(started_at=monotonic())
        self.focus_deadline: float | None = None
        self.focus_next_event: str | None = None
        self._focus_started_monotonic = monotonic()
        self.beat: list[dict] = []
        self.audio = False
        self.pcm: bytearray | None = None
        self.interruptions = 0
        self.recording_interrupted = False
        self.selected_target: dict[str, object] | None = None
        self.time_limit_ms = 0
        self.prepared: asyncio.Task[PreparedBeat | None] | None = None

    async def _reload(self) -> None:
        lesson = await asyncio.to_thread(self.repository.get_lesson, self.space_id, self.id)
        if lesson is None:
            raise ValueError("Classroom no longer exists")
        self.lesson = lesson

    async def _send(self, kind: str, data: dict, *, gen: int | None = None, seq: int = 0) -> None:
        await self.socket.send_json({
            "v": 1, "lesson_id": self.id, "gen": self.lesson["gen"] if gen is None else gen,
            "seq": seq, "type": kind, "data": data,
        })

    def _arm(self, kind: str, delay: float) -> None:
        self.next_event, self.deadline = kind, monotonic() + delay

    def _refresh_focus_timer(self) -> None:
        """Recompute independent focus timer deadline without ever touching silence timer."""
        state = self.lesson.get("state") or {}
        due = self.focus_tracker.next_due(
            monotonic(),
            stage=str(state.get("stage") or ""),
            has_active_ask=bool(state.get("active_ask")),
            paused=self.lesson.get("status") != "active",
        )
        if due is None:
            self.focus_next_event, self.focus_deadline = None, None
        else:
            self.focus_next_event, self.focus_deadline = due

    def _focus_now_ms(self) -> int:
        return max(0, round((monotonic() - self._focus_started_monotonic) * 1000))

    async def _handle_focus_state(self, validated: dict, *, work_busy: bool) -> asyncio.Task | None:
        """Process focus.state strictly WITHOUT resetting silence timer or emitting evidence (G-I5/G-I6)."""
        now = monotonic()
        obs = self.focus_tracker.observe_state(
            now,
            str(validated["state"]),
            away_ms=validated.get("away_ms"),  # type: ignore[arg-type]
            source=validated.get("source"),  # type: ignore[arg-type]
        )
        if obs["away_count_delta"] or obs["away_seconds_delta"] or obs["drift_count_delta"]:
            await asyncio.to_thread(
                record_focus_aggregate,
                self.repository,
                self.space_id,
                self.id,
                away_count_delta=int(obs["away_count_delta"] or 0),
                away_seconds_delta=int(obs["away_seconds_delta"] or 0),
                drift_count_delta=int(obs["drift_count_delta"] or 0),
                intensity=self.focus_tracker.thresholds.intensity,
            )

        state = self.lesson.get("state") or {}
        has_active_ask = bool(state.get("active_ask"))
        thresholds = self.focus_tracker.thresholds
        effective_away_ms = int(obs["effective_away_ms"] or 0)

        # Silent L1 GLANCE on return (works in both explanation and awaiting; NEVER touches silence timer!).
        if (
            thresholds.enabled
            and self.lesson.get("status") == "active"
            and validated["state"] == "present"
            and effective_away_ms >= thresholds.l1_away_ms
            and (
                self.focus_tracker.last_l1_at is None
                or (now - self.focus_tracker.last_l1_at) * 1000 >= thresholds.l1_cooldown_ms
            )
        ):
            self.focus_tracker.mark_intervention("L1", now)
            await asyncio.to_thread(
                record_focus_aggregate,
                self.repository,
                self.space_id,
                self.id,
                l1_delta=1,
                intensity=thresholds.intensity,
            )
            await self._send(
                "cue",
                {"gesture": "check_in", "look": "student", "emotion": "warm", "focus_level": "L1"},
            )
            self._refresh_focus_timer()
            return None

        self._refresh_focus_timer()

        # G-I5: never trigger L2/L3/L4 spoken intervention during awaiting or when another beat is in-flight.
        if has_active_ask or work_busy or not thresholds.enabled or self.lesson.get("status") != "active":
            return None

        # Immediate L2 / L4 check if client already reported away_ms crossing threshold.
        if validated["state"] in {"away", "drifting"} and effective_away_ms >= thresholds.l2_away_ms:
            focus_event = {
                "type": "focus_event",
                "state": validated["state"],
                "away_ms": effective_away_ms,
                "source": validated.get("source"),
                "intensity": thresholds.intensity,
                "now_ms": self._focus_now_ms(),
            }
            return asyncio.create_task(self._step_focus(focus_event))
        return None

    async def _handle_focus_timer(self) -> asyncio.Task | None:
        """Fire independent focus timer event without ever touching self.deadline / self.next_event."""
        kind, self.focus_next_event, self.focus_deadline = self.focus_next_event, None, None
        if kind is None or self.lesson.get("status") != "active":
            return None
        state = self.lesson.get("state") or {}
        if state.get("active_ask") is not None:
            return None
        now = monotonic()
        thresholds = self.focus_tracker.thresholds
        if kind == "micro_check_due":
            self.focus_tracker.mark_check_happened(now)
            event = {
                "type": "micro_check_due",
                "intensity": thresholds.intensity,
                "now_ms": self._focus_now_ms(),
            }
            return asyncio.create_task(self._step_focus(event))
        away_ms = self.focus_tracker.current_away_ms(now)
        l2_elapsed_ms = (
            max(0, round((now - self.focus_tracker.l2_pending_since) * 1000))
            if self.focus_tracker.l2_pending_since is not None
            else 0
        )
        event = {
            "type": "focus_event",
            "state": self.focus_tracker.state,
            "away_ms": away_ms,
            "source": self.focus_tracker.away_source,
            "intensity": thresholds.intensity,
            "now_ms": self._focus_now_ms(),
            "l2_elapsed_ms": l2_elapsed_ms,
        }
        return asyncio.create_task(self._step_focus(event))

    async def _step_focus(self, event: dict) -> None:
        """Run a focus intervention beat while strictly preserving the silence timer slot."""
        saved_waiting, saved_deadline, saved_next = self.waiting, self.deadline, self.next_event
        try:
            await self._step(event, preserve_silence_timer=True)
        finally:
            if saved_next == "silence" and saved_deadline is not None:
                self.waiting, self.deadline, self.next_event = saved_waiting, saved_deadline, saved_next
            now = monotonic()
            focus_state = (self.lesson.get("state") or {}).get("focus") or {}
            if focus_state.get("l2_count", 0) > self.focus_tracker.l2_count:
                self.focus_tracker.mark_intervention("L2", now)
            if focus_state.get("l3_count", 0) > self.focus_tracker.l3_count:
                self.focus_tracker.mark_intervention("L3", now)
            if focus_state.get("l4_count", 0) > self.focus_tracker.l4_count:
                self.focus_tracker.mark_intervention("L4", now)
            if focus_state.get("micro_checks_count", 0) > self.focus_tracker.micro_checks_count:
                self.focus_tracker.mark_intervention("L0", now)
            self._refresh_focus_timer()

    async def _waiting_for_student(self) -> None:
        ask = self.lesson["state"].get("active_ask")
        if ask is None:
            return
        widget = next((row["data"].get("widget") for row in reversed(self.beat) if row["type"] == "ask"), None)
        item_type = (widget or {}).get("type")
        limit = silence_delay_ms(ask, item_type or ("explain" if ask.get("kind") == "item" else None))
        if limit:
            self.waiting = self.waiting or monotonic()
            state = self.lesson["state"]
            until_limit = (self.time_limit_ms - state.get("active_ms", 0)) / 1000 - (monotonic() - self.waiting)
            if not state.get("time_up_sent") and until_limit <= limit / 1000:
                self._arm("time_up", max(0, until_limit))
            else:
                self._arm("silence", limit / 1000)

    def _restore_parked_ask_sync(self, event: dict) -> None:
        with self.repository.connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT status, state_json FROM lessons WHERE space_id = ? AND id = ?",
                (self.space_id, self.id),
            ).fetchone()
            if row is None or row["status"] != "active":
                return
            state = json.loads(row["state_json"] or "{}")
            if state.get("active_ask"):
                return
            queued = state.get("queued")
            if not isinstance(queued, list) or not queued:
                return
            items_done = state.get("items_done") or {}
            match_idx = None
            for idx, entry in enumerate(queued):
                if not isinstance(entry, dict) or entry.get("move") != "RESUME":
                    continue
                ask = entry.get("ask")
                if not isinstance(ask, dict):
                    continue
                if (
                    event.get("type") == "student_answer"
                    and ask.get("kind") == "item"
                    and ask.get("item_id") == event.get("item_id")
                    and event.get("item_id") not in items_done
                ) or (
                    event.get("type") == "ask_reply"
                    and ask.get("kind") != "item"
                    and ask.get("purpose") == event.get("purpose")
                ):
                    match_idx = idx
                    break
            if match_idx is None:
                return
            restored_entry = queued.pop(match_idx)
            restored_ask = dict(restored_entry["ask"])
            restored_ask["nudged"] = False
            state["queued"] = queued
            state["active_ask"] = restored_ask
            state.pop("playback_after_seq", None)
            state.pop("pending_beat", None)
            conn.execute(
                "UPDATE lessons SET state_json = ? WHERE space_id = ? AND id = ?",
                (json.dumps(state, ensure_ascii=False), self.space_id, self.id),
            )

    async def _step(self, event: dict, *, preserve_silence_timer: bool = False) -> None:
        turn_started_at = monotonic()
        prepared = None
        if self.prepared is not None:
            task, self.prepared = self.prepared, None
            if event.get("type") == "beat_done":
                try:
                    prepared = await task
                except (ProviderError, ValueError) as exc:
                    logger.info("lesson_preparation_discarded=%s", type(exc).__name__)
            else:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
        if event.get("type") in {"student_answer", "ask_reply"}:
            await asyncio.to_thread(self._restore_parked_ask_sync, event)
            await self._reload()
        elapsed = 0
        if not preserve_silence_timer:
            elapsed = round((monotonic() - self.waiting) * 1000) if self.waiting else 0
            self.waiting = 0.0
            self.deadline = None
        queue: SpeechQueue | None = None
        voice: VoiceSpec | None = None
        speaker: asyncio.Task[None] | None = None
        sayings: dict[int, dict] = {}
        preview_gen = self.lesson["gen"] + 1
        latest_emotion = "neutral"
        pending_cue: dict[str, str] | None = None
        saw_board_visual = bool(self.lesson.get("board"))
        last_emitted_gesture: str | None = None

        prepared_seg_meta: dict[int, tuple[str, dict[str, str] | None]] = {}
        if prepared is not None:
            staged_cue: dict[str, str] | None = None
            prepared_has_board = saw_board_visual
            prepared_last_gesture: str | None = None
            seg_counter = 0
            for item_ev in prepared.events:
                if item_ev.type in {"board", "mark", "board_param"}:
                    prepared_has_board = True
                if item_ev.type == "cue":
                    normalized_prepared = normalize_cue_data(item_ev.data)
                    if normalized_prepared is not None:
                        staged_cue = _merge_pending_cue(staged_cue, normalized_prepared)
                elif item_ev.type == "point":
                    prepared_has_board = True
                    staged_cue = _merge_pending_cue(staged_cue, _point_to_cue_payload(item_ev.data))
                elif item_ev.type == "say":
                    em = normalize_emotion(item_ev.data.get("emotion"), default="neutral")
                    for _part in split_speech(item_ev.data.get("text", "")):
                        seg_counter += 1
                        chosen_cue = (
                            staged_cue
                            if staged_cue is not None
                            else _continuation_cue(
                                seg_counter,
                                em,
                                has_board=prepared_has_board,
                                last_gesture=prepared_last_gesture,
                            )
                        )
                        prepared_seg_meta[seg_counter] = (em, chosen_cue)
                        prepared_last_gesture = chosen_cue.get("gesture") or prepared_last_gesture
                        staged_cue = None

        async def observe_stream_event(ev: LspEvent) -> None:
            nonlocal latest_emotion, pending_cue, saw_board_visual
            if not self.audio:
                return
            if ev.type in {"board", "mark", "board_param"}:
                saw_board_visual = True
            if ev.type == "cue":
                normalized = normalize_cue_data(ev.data)
                if normalized is not None:
                    pending_cue = _merge_pending_cue(pending_cue, normalized)
                    await self._send("cue.preview", dict(pending_cue), gen=preview_gen)
            elif ev.type == "point":
                saw_board_visual = True
                point_cue = _point_to_cue_payload(ev.data)
                pending_cue = _merge_pending_cue(pending_cue, point_cue)
                await self._send("cue.preview", dict(pending_cue), gen=preview_gen)
            elif ev.type == "say":
                latest_emotion = normalize_emotion(ev.data.get("emotion"), default="neutral")

        async def prefetch(
            seg: int, text: str, *, row: dict | None = None, send_preview: bool = True,
        ) -> None:
            nonlocal queue, voice, speaker, pending_cue, last_emitted_gesture
            if queue is None:
                service, voice = await resolve_tts(self.container, self.lesson["character_id"])
                pace = self.lesson["state"].get("pace")
                multiplier = {"slow": 0.85, "fast": 1.15}.get(pace, 1)
                voice = replace(voice, rate=max(0.5, min(2.0, voice.rate * multiplier)))
                queue = SpeechQueue(service)
                speaker = asyncio.create_task(self._speak(sayings, queue, voice))

            seg_emotion = latest_emotion
            seg_cue = pending_cue
            pending_cue = None
            if seg in prepared_seg_meta:
                seg_emotion, prepared_cue = prepared_seg_meta[seg]
                if seg_cue is None and prepared_cue is not None:
                    seg_cue = prepared_cue
                    if send_preview:
                        await self._send("cue.preview", dict(prepared_cue), gen=preview_gen)
            if seg_cue is None:
                seg_cue = _continuation_cue(
                    seg,
                    seg_emotion,
                    has_board=saw_board_visual,
                    last_gesture=last_emitted_gesture,
                )
            last_emitted_gesture = seg_cue.get("gesture") or last_emitted_gesture

            preview_payload: dict = {"seg": seg, "text": text, "emotion": seg_emotion, "cue": dict(seg_cue)}

            preview_payload["turn_to_text_ms"] = round((monotonic() - turn_started_at) * 1000)
            sayings[seg] = dict(row or {"gen": preview_gen, "seq": 0, "data": preview_payload})
            sayings[seg]["speech_queued_at"] = monotonic()
            if send_preview:
                await self._send("say.preview", preview_payload, gen=preview_gen)
            seg_voice = voice
            cue_gesture = (seg_cue or {}).get("gesture", "")
            mood_hint = (
                "comfort" if cue_gesture in {"comfort", "encourage"}
                else "hint" if cue_gesture == "hint"
                else "praise" if cue_gesture in {"praise", "cheer"}
                else "greeting" if cue_gesture == "wave"
                else seg_emotion if seg_emotion != "neutral"
                else ""
            )
            if mood_hint and "emotion" not in voice.options:
                seg_voice = replace(voice, options={**voice.options, "mood": mood_hint, "emotion": seg_emotion})
            await queue.enqueue(seg, text, seg_voice)

        async def preview_visual(event: LspEvent) -> None:
            await self._send("board.preview", {"type": event.type, "event": event.data}, gen=preview_gen)
            if event.type == "point":
                await observe_stream_event(event)

        sent_instant_ack = False

        async def emit_instant_ack(text: str, emotion: str, cue: dict[str, str]) -> None:
            nonlocal sent_instant_ack, latest_emotion, pending_cue
            if not self.audio or sent_instant_ack or not text or 0 in sayings:
                return
            sent_instant_ack = True
            latest_emotion = emotion
            pending_cue = dict(cue) if cue else None
            await prefetch(0, text, send_preview=True)

        async def preview_judge(verdict: str) -> None:
            await self._send("judge.preview", {"verdict": verdict}, gen=preview_gen)
            ack = _instant_ack_for_verdict(verdict)
            if ack is not None:
                await emit_instant_ack(*ack)

        realizer = self.runtime.realizer
        has_observer_hook = isinstance(realizer, Realizer)
        if has_observer_hook and self.audio:
            realizer.set_stream_observer(observe_stream_event)
        try:
            if self.audio and self.lesson["status"] == "active":
                ev_type = event.get("type")
                active_ask = self.lesson["state"].get("active_ask")
                valid_open_reply = (
                    ev_type == "ask_reply"
                    and isinstance(active_ask, dict)
                    and active_ask.get("kind") != "item"
                    and active_ask.get("purpose") == event.get("purpose")
                    and str(event.get("value", "")).strip()
                )
                valid_student_text = (
                    ev_type == "student_utterance"
                    and str(event.get("text", "")).strip()
                )
                if valid_open_reply or valid_student_text:
                    ack_text = _i18n_messages().get("instant_ack_reply", "").strip()
                    ack_cue = normalize_cue_data({"gesture": "nod", "look": "student", "emotion": "warm"}) or {}
                    if ack_text:
                        await emit_instant_ack(ack_text, "warm", ack_cue)

            rows = await self.runtime.step(
                event, elapsed_ms=elapsed, split_speech=split_speech, on_say=prefetch if self.audio else None,
                on_visual=preview_visual if self.audio else None,
                on_judge=preview_judge,
                prepared=prepared,
            )
            if rows and rows[0]["type"] == "prefill":
                await self._send("prefill", rows[0]["data"])
                await self._waiting_for_student()
                return
            await self._reload()
            sanitized_rows = [
                clean_row
                for raw_row in rows
                if (clean_row := _sanitize_outbound_row(raw_row)) is not None
            ]
            if any(row["type"] in {"beat.start", "ask"} for row in sanitized_rows):
                self.beat = sanitized_rows
                if not preserve_silence_timer:
                    self.waiting = monotonic()
            if any(row["type"] == "ask" for row in sanitized_rows):
                self.focus_tracker.mark_check_happened(monotonic())
            for row in sanitized_rows:
                await self.socket.send_json({"v": 1, **row})
            if (
                not preserve_silence_timer
                and self.lesson["status"] == "active"
                and "playback_after_seq" in self.lesson["state"]
                and not any(row["type"] == "ask" for row in sanitized_rows)
            ):
                self.prepared = asyncio.create_task(self.runtime.prepare_next())
            if self.audio and self.lesson["status"] != "paused":
                for row in sanitized_rows:
                    if row["type"] == "say" and row["data"]["seg"] not in sayings:
                        await prefetch(
                            row["data"]["seg"], row["data"]["text"], row=row, send_preview=False,
                        )
                if queue is not None and voice is not None:
                    sayings.update({row["data"]["seg"]: row for row in sanitized_rows if row["type"] == "say"})
                    await queue.close()
                    if speaker is not None:
                        await speaker
            if (
                not preserve_silence_timer
                and any(row["type"] == "ask" for row in sanitized_rows)
                and not any(row["type"] == "say" for row in sanitized_rows)
            ):
                await self._waiting_for_student()
            if self.lesson["status"] == "done":
                await self._send("recap", self.lesson["recap"] or {})
            self._refresh_focus_timer()
        except ProviderError as exc:
            await self._send("error", {"code": provider_error_code(exc), "recoverable": True})
        except InvalidAnswer:
            logger.warning("Lesson %s rejected invalid answer for event %s", self.id, event.get("type"))
            await self._send("error", {"code": "invalid_answer", "recoverable": True})
        except CodedValueError as exc:
            await self._send("error", {"code": exc.code, "recoverable": True})
        except ValueError:
            logger.warning("Lesson %s action failed for event %s", self.id, event.get("type"), exc_info=True)
            await self._send("error", {"code": "lesson_action_failed", "recoverable": True})
        finally:
            if has_observer_hook:
                realizer.set_stream_observer(None)
            if queue is not None:
                await queue.cancel()
            if speaker is not None and not speaker.done():
                speaker.cancel()
                await asyncio.gather(speaker, return_exceptions=True)

    async def _speak(self, sayings: dict[int, dict], queue: SpeechQueue, voice: VoiceSpec) -> None:
        formats: dict[int, str] = {}
        sample_rates: dict[int, int] = {}
        word_timings: dict[int, list[dict[str, object]]] = {}
        sent_timings: set[int] = set()

        async def audio_event(
            seg: int,
            *,
            last: bool,
            payload: bytes | None = None,
            timings: list[dict[str, object]] | None = None,
        ) -> None:
            row = sayings[seg]
            gen, seq = row["gen"], row["seq"]
            format_ = formats.get(seg, "text")
            data: dict[str, object] = {
                "seg": seg,
                "format": format_,
                "sample_rate": sample_rates.get(seg, 24000),
                "last": last,
            }
            if payload and (queued_at := row.pop("speech_queued_at", None)) is not None:
                data["queue_to_audio_ms"] = round((monotonic() - queued_at) * 1000)
            if format_ == "browser":
                data["browser_voice"] = {
                    "lang": "zh-CN", "rate": voice.rate, "pitch": max(0.1, 1 + voice.pitch / 100),
                    "voiceId": voice.voice_id if voice.engine == "browser" else "",
                }
            resolved_timings = timings if timings else (
                word_timings.get(seg) if last and seg not in sent_timings else None
            )
            if resolved_timings:
                data["word_timings"] = resolved_timings
                sent_timings.add(seg)
            await self._send("audio", data, gen=gen, seq=seq)
            if payload:
                await self.socket.send_bytes(struct.pack(">4sIIHH", b"CSA1", gen, seg, 0, 0) + payload)

        last_seg = None
        try:
            async for result in queue.stream():
                seg, chunk = result.seg, result.chunk
                row = sayings[seg]
                gen, seq = row["gen"], row["seq"]
                last_seg = seg
                if chunk is None:
                    await audio_event(seg, last=True)
                elif chunk.kind == "fallback":
                    if chunk.engine == "browser":
                        formats[seg] = "browser"
                    if voice.engine != "browser":
                        fallback_payload: dict[str, object] = {
                            "seg": seg,
                            "engine": chunk.engine,
                            "reason": chunk.reason,
                        }
                        degraded_from = getattr(chunk, "degraded_from", None)
                        if isinstance(degraded_from, str) and degraded_from:
                            fallback_payload["degraded_from"] = degraded_from
                        await self._send("voice.fallback", fallback_payload, gen=gen, seq=seq)
                elif chunk.kind == "audio":
                    formats[seg] = chunk.format
                    if chunk.sample_rate_hz:
                        sample_rates[seg] = chunk.sample_rate_hz
                    chunk_timings = _normalize_word_timings(getattr(chunk, "word_timings", None))
                    if chunk_timings:
                        word_timings.setdefault(seg, []).extend(chunk_timings)
                    if chunk.data:
                        await audio_event(
                            seg,
                            last=False,
                            payload=chunk.data,
                            timings=chunk_timings if chunk_timings else None,
                        )
                    elif chunk_timings:
                        await audio_event(seg, last=False, timings=chunk_timings)
        except SpeechSynthesisError as exc:
            await self._send("voice.fallback", {"engine": "text", "reason": exc.public_detail})
            for seg in sayings:
                if last_seg is None or seg >= last_seg:
                    await audio_event(seg, last=True)

    async def _interrupt(self, data: dict) -> None:
        if (selected := _normalize_selected_target(data.get("selected_target"))) is not None:
            self.selected_target = selected
        if self.prepared is not None:
            self.prepared.cancel()
            await asyncio.gather(self.prepared, return_exceptions=True)
            self.prepared = None
        await self._reload()
        gen, heard = data.get("gen"), data.get("heard_seq")
        if type(heard) is not int or not 0 <= heard <= self.lesson["seq"]:
            return
        if gen == self.lesson["gen"] + 1:
            self.beat = []
            await self._send(
                "beat.cancelled", {"gen": gen, "reason": "student", "heard_seq": heard}, gen=gen,
            )
            if self.pcm is None:
                self._arm("lesson_resume", 8)
            return
        if gen != self.lesson["gen"]:
            return
        say = [row for row in self.beat if row["type"] == "say" and row["gen"] == gen]
        total = sum(len(row["data"]["text"]) for row in say)
        spoken = sum(len(row["data"]["text"]) for row in say if row["seq"] <= heard)
        await self._step({"type": "interrupt", "gen": gen, "heard_seq": heard,
                          "heard_fraction": spoken / total if total else 0})
        if self.pcm is None:
            self._arm("lesson_resume", 8)

    async def _transcribe(self, pcm: bytes) -> None:
        recent = " ".join(row["data"]["text"] for row in self.beat if row["type"] == "say") if self.recording_interrupted else None
        try:
            result = await VoiceTranscriber(
                self.container.gateway, local=self.container.local_stt, repository=self.repository,
            ).transcribe_pcm16(pcm, echo_reference=recent)
        except ProviderError as exc:
            await self._send("error", {"code": provider_error_code(exc), "recoverable": True})
            self._arm("lesson_resume", 0)
            return
        if not result.text:
            if self.recording_interrupted:
                self.interruptions += 1
            await self._send("voice.discarded", {"reason": result.discard_reason, "protect": self.interruptions >= 2})
            self._arm("lesson_resume", 0)
            return
        self.interruptions = 0
        await self._send("voice.transcript", {"text": result.text})
        selected, self.selected_target = self.selected_target, None
        ask = self.lesson["state"].get("active_ask") or {}
        if ask.get("kind") in {"open", "summary"}:
            payload: dict[str, object] = {"type": "ask_reply", "purpose": ask["purpose"], "value": result.text}
            if selected is not None:
                payload["selected_target"] = selected
            await self._step(payload)
        else:
            payload = {"type": "student_utterance", "text": result.text, "via": "voice", "prefill": True}
            if selected is not None:
                payload["selected_target"] = selected
            await self._step(payload)

    async def run(self) -> None:
        await self._reload()
        enrollment = await asyncio.to_thread(self.repository.get_course_enrollment, self.space_id) or {}
        item = await asyncio.to_thread(self.repository.get_plan_item, self.space_id, self.lesson["plan_item_id"])
        self.time_limit_ms = lesson_time_limit_ms(enrollment.get("session_minutes", 30), (item or {}).get("est_minutes", 25))
        exp = await asyncio.to_thread(resolve_course_experience, self.repository, self.space_id)
        parent_cfg = await asyncio.to_thread(get_parent_settings, self.repository)
        self.focus_tracker = FocusTimerTracker(
            intensity=parent_cfg["supervision_intensity"],
            micro_check_minutes=int(exp["micro_check_minutes"]),
            started_at=monotonic(),
        )
        self._refresh_focus_timer()
        receiver = asyncio.create_task(self.socket.receive())
        work: asyncio.Task | None = None
        end_event = {"type": "control", "action": "end"}
        end_queued = False
        end_in_progress = False
        try:
            while True:
                now = monotonic()
                silence_timeout = max(0.0, self.deadline - now) if work is None and self.deadline is not None else None
                focus_timeout = (
                    max(0.0, self.focus_deadline - now)
                    if work is None and self.focus_deadline is not None
                    else None
                )
                due_source: str | None = None
                if silence_timeout is not None and focus_timeout is not None:
                    if silence_timeout <= focus_timeout:
                        timeout, due_source = silence_timeout, "silence"
                    else:
                        timeout, due_source = focus_timeout, "focus"
                elif silence_timeout is not None:
                    timeout, due_source = silence_timeout, "silence"
                elif focus_timeout is not None:
                    timeout, due_source = focus_timeout, "focus"
                else:
                    timeout = None

                pending = {receiver, work} if work else {receiver}
                ready, _ = await asyncio.wait(pending, timeout=timeout, return_when=asyncio.FIRST_COMPLETED)
                if work in ready:
                    work.result()
                    work = None
                    end_in_progress = end_queued
                    if end_queued:
                        end_queued = False
                        self.pcm = None
                        work = asyncio.create_task(self._step(end_event))
                if not ready:
                    if due_source == "focus":
                        work = await self._handle_focus_timer()
                    else:
                        kind, self.deadline = self.next_event, None
                        work = asyncio.create_task(self._step({"type": kind}))
                    continue
                if receiver not in ready:
                    continue
                packet = receiver.result()
                if packet["type"] == "websocket.disconnect":
                    break
                receiver = asyncio.create_task(self.socket.receive())
                if packet.get("bytes") is not None:
                    chunk = packet["bytes"]
                    if self.pcm is not None and len(chunk) <= 3200 and len(chunk) % 2 == 0:
                        if len(self.pcm) + len(chunk) <= MAX_PCM_BYTES:
                            self.pcm.extend(chunk)
                    continue
                try:
                    raw = packet.get("text") or ""
                    value = json.loads(raw) if len(raw) <= 16384 else None
                    if not isinstance(value, dict) or not isinstance(value.get("type"), str):
                        raise ValueError("Invalid classroom message")
                    kind, data = value["type"], value.get("data", {})
                    if not isinstance(data, dict):
                        raise ValueError("Invalid classroom message")
                    if kind == "focus.state":
                        validated = _validate_focus_state(data)
                        focus_task = await self._handle_focus_state(validated, work_busy=work is not None)
                        if focus_task is not None and work is None:
                            work = focus_task
                        continue
                    if kind == "student.activity":
                        if self.next_event == "silence" and self.deadline is not None:
                            await self._waiting_for_student()
                        continue
                    if kind == "student.minigame_telemetry":
                        game_id = data.get("game_id")
                        if not isinstance(game_id, str) or not (0 < len(game_id) <= 128):
                            await self._send("error", {"code": "invalid_minigame_telemetry", "recoverable": True})
                            continue
                        try:
                            tel_payload = {k: v for k, v in data.items() if k != "game_id"}
                            tel_req = MinigameTelemetryRequest.model_validate(tel_payload)
                            mg_engine = MinigameEngine(self.repository, self.container.gateway)
                            tel_resp = await asyncio.to_thread(
                                mg_engine.record_telemetry,
                                game_id,
                                tel_req,
                                expected_space_id=self.space_id,
                                expected_lesson_id=self.id,
                            )
                        except CodedValueError as exc:
                            await self._send("error", {"code": exc.code, "recoverable": True})
                            continue
                        except ValueError:
                            await self._send("error", {"code": "invalid_minigame_telemetry", "recoverable": True})
                            continue
                        await self._send(
                            "minigame.telemetry",
                            {"game_id": game_id, **tel_resp.model_dump(mode="json")},
                        )
                        continue
                    if kind == "student.minigame_submit":
                        game_id = data.get("game_id")
                        submission = data.get("submission")
                        payload_obj = data.get("payload")
                        round_index = data.get("round_index")
                        has_sub = isinstance(submission, dict)
                        has_pay = isinstance(payload_obj, dict)
                        if (
                            not isinstance(game_id, str)
                            or not (0 < len(game_id) <= 128)
                            or (not has_sub and not has_pay)
                            or (round_index is not None and type(round_index) is not int)
                        ):
                            await self._send("error", {"code": "invalid_minigame_submission", "recoverable": True})
                            continue
                        try:
                            req = MinigameSubmitRequest(
                                submission=submission if has_sub else {},
                                payload=payload_obj if has_pay else None,
                                round_index=round_index,
                                hint_request=data.get("hint_request") is True,
                                dont_know=data.get("dont_know") is True,
                                gave_up=data.get("gave_up") is True,
                                finalize=data.get("finalize") is True,
                                duration_ms=data.get("duration_ms") if type(data.get("duration_ms")) is int else None,
                                hints_used=data.get("hints_used") if type(data.get("hints_used")) is int else None,
                            )
                            mg_engine = MinigameEngine(self.repository, self.container.gateway)
                            result = await asyncio.to_thread(
                                mg_engine.submit,
                                game_id,
                                req,
                                expected_space_id=self.space_id,
                                expected_lesson_id=self.id,
                            )
                        except CodedValueError as exc:
                            await self._send("error", {"code": exc.code, "recoverable": True})
                            continue
                        await self._send("minigame.result", result.model_dump(mode="json"))
                        await self._send(
                            "judge.preview",
                            {
                                "verdict": result.verdict,
                                "game_id": game_id,
                                "avatar_oneshot": result.avatar_oneshot,
                                "streak": result.streak,
                                "score": result.score,
                                "xp_awarded": result.xp_awarded,
                            },
                        )
                        if (
                            result.status == "completed"
                            and work is None
                            and ((self.lesson.get("state") or {}).get("active_ask") or {}).get("purpose") == "minigame"
                        ):
                            work = asyncio.create_task(
                                self._step({"type": "ask_reply", "purpose": "minigame", "value": result.verdict}),
                            )
                        continue
                    if kind == "student.plot_parameter":
                        if work is not None:
                            await self._send("error", {"code": "lesson_busy", "recoverable": True})
                            continue
                        saved = await self.runtime.save_plot_parameter(data)
                        if saved:
                            await self._reload()
                            for row in saved:
                                await self.socket.send_json({"v": 1, **row})
                        continue
                    if kind == "microphone.start":
                        self.pcm = bytearray()
                        self.deadline = None
                        self.recording_interrupted = data.get("interrupted") is True
                        if (selected := _normalize_selected_target(data.get("selected_target"))) is not None:
                            self.selected_target = selected
                        continue
                    if kind == "microphone.interrupted":
                        self.recording_interrupted = True
                        continue
                    if kind == "microphone.cancel":
                        if self.pcm is not None:
                            self.pcm = None
                            if self.recording_interrupted:
                                self._arm("lesson_resume", 0)
                            elif work is None:
                                await self._waiting_for_student()
                        continue
                    if kind == "microphone.end":
                        pcm, self.pcm = self.pcm, None
                        if pcm is not None and work is None:
                            work = asyncio.create_task(self._transcribe(bytes(pcm)))
                        continue
                    if kind == "playback.done":
                        if work is not None or data.get("gen") != self.lesson["gen"]:
                            continue
                        if self.lesson["state"].get("active_ask"):
                            await self._waiting_for_student()
                        elif "playback_after_seq" in self.lesson["state"] and self.lesson["status"] == "active":
                            self._arm("beat_done", 0.35)
                        continue
                    interrupt = kind == "student.interrupt"
                    event = None if interrupt else _student_event(kind, data)
                    preempts_work = (
                        interrupt
                        or event == {"type": "control", "action": "pause"}
                        or (event is not None and event.get("type") in {"student_answer", "ask_reply"})
                    )
                    if work is not None:
                        if event == end_event:
                            # The verdict can reach the student before the answer commits.
                            # Finish the current turn and keep receiving socket messages meanwhile.
                            if not end_in_progress:
                                end_queued = True
                            continue
                        if end_queued or end_in_progress or not preempts_work:
                            await self._send("error", {"code": "lesson_busy", "recoverable": True})
                            continue
                        work.cancel()
                        with suppress(asyncio.CancelledError):
                            await work
                    if interrupt:
                        work = None
                        await self._interrupt(data)
                    else:
                        self.deadline = None
                        end_in_progress = event == end_event
                        if event == {"type": "control", "action": "resume"}:
                            self.audio = data.get("audio") is True
                        elif end_in_progress or event == {"type": "control", "action": "pause"}:
                            self.pcm = None
                        elif event is not None and event.get("type") in {"student_utterance", "ask_reply", "quick_action"}:
                            if "selected_target" not in event and self.selected_target is not None:
                                event = {**event, "selected_target": self.selected_target}
                            self.selected_target = None
                        work = asyncio.create_task(self._step(event))
                except ValueError:
                    await self._send("error", {"code": "lesson_action_failed", "recoverable": True})
        except (WebSocketDisconnect, OSError):
            return
        except Exception:
            logger.exception("Classroom connection failed")
            with suppress(Exception):
                await self.socket.close(code=1011)
        finally:
            remaining_away = self.focus_tracker.flush_away_seconds(monotonic())
            if remaining_away > 0:
                with suppress(Exception):
                    await asyncio.to_thread(
                        record_focus_aggregate,
                        self.repository,
                        self.space_id,
                        self.id,
                        away_seconds_delta=remaining_away,
                        intensity=self.focus_tracker.thresholds.intensity,
                    )
            tasks = [task for task in (receiver, work) if task is not None]
            for task in tasks:
                task.cancel()
            for task in tasks:
                with suppress(asyncio.CancelledError, Exception):
                    await task
            if self.prepared is not None:
                self.prepared.cancel()
                with suppress(asyncio.CancelledError, Exception):
                    await self.prepared
                self.prepared = None
