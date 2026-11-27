from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

TimerEvent = Literal["silence", "time_up"]
FocusIntensity = Literal["quiet", "standard", "strict"]
FocusTimerEvent = Literal["micro_check_due", "focus_l2", "focus_l3", "focus_l4"]

_ITEM_SILENCE_MS = {
    "choice": 30_000,
    "multi": 30_000,
    "numeric": 60_000,
    "short": 60_000,
    "steps": 90_000,
    "explain": 90_000,
    "proof": 90_000,
    "essay": 90_000,
}
_OPEN_ASK_KINDS = frozenset({"open", "summary", "ack"})
_ACTIVE_STAGES = frozenset({"opening", "teaching", "practice"})
MAX_L3_PLUS_PER_LESSON = 3


@dataclass(frozen=True, slots=True)
class FocusThresholds:
    intensity: FocusIntensity
    enabled: bool
    micro_check_ms: int
    l1_away_ms: int
    l2_away_ms: int
    l3_followup_ms: int
    l4_away_ms: int
    l1_cooldown_ms: int
    l2_cooldown_ms: int
    l3_cooldown_ms: int
    max_l3_plus: int = MAX_L3_PLUS_PER_LESSON


def focus_thresholds(
    *,
    intensity: str = "standard",
    micro_check_minutes: int = 4,
) -> FocusThresholds:
    """Return L0-L4 focus intervention thresholds for quiet / standard / strict intensity."""
    resolved: FocusIntensity = intensity if intensity in {"quiet", "standard", "strict"} else "standard"
    base_micro_ms = max(1, int(micro_check_minutes)) * 60_000
    factor = 0.5 if resolved == "strict" else 1.0
    return FocusThresholds(
        intensity=resolved,
        enabled=resolved != "quiet",
        micro_check_ms=round(base_micro_ms * factor),
        l1_away_ms=round(10_000 * factor),
        l2_away_ms=round(30_000 * factor),
        l3_followup_ms=round(60_000 * factor),
        l4_away_ms=round(120_000 * factor),
        l1_cooldown_ms=60_000,
        l2_cooldown_ms=180_000,
        l3_cooldown_ms=180_000,
        max_l3_plus=MAX_L3_PLUS_PER_LESSON,
    )


class FocusTimerTracker:
    """Independent in-memory focus timer & aggregate tracker (completely separate from silence timer).

    Hard G-I5 / G-I6 properties:
    - Never touches silence timer deadlines or active_ask state.
    - Never retains a raw event stream; only tracks current state and integer aggregate deltas.
    """

    def __init__(
        self,
        *,
        intensity: str = "standard",
        micro_check_minutes: int = 4,
        started_at: float = 0.0,
    ) -> None:
        self.thresholds = focus_thresholds(intensity=intensity, micro_check_minutes=micro_check_minutes)
        self.state: str = "present"
        self.away_started_at: float | None = None
        self.away_flushed_seconds: int = 0
        self.away_source: str | None = None
        self.last_micro_check_at: float = started_at
        self.l2_fired_in_episode: bool = False
        self.l2_pending_since: float | None = None
        self.l3_fired_in_episode: bool = False
        self.l4_fired_in_episode: bool = False
        self.last_l1_at: float | None = None
        self.last_l2_at: float | None = None
        self.last_l3_at: float | None = None
        self.l1_count: int = 0
        self.l2_count: int = 0
        self.l3_count: int = 0
        self.l4_count: int = 0
        self.micro_checks_count: int = 0

    def set_intensity(self, intensity: str, *, micro_check_minutes: int | None = None) -> None:
        mins = micro_check_minutes if micro_check_minutes is not None else max(
            1, round(self.thresholds.micro_check_ms / (30_000 if self.thresholds.intensity == "strict" else 60_000)),
        )
        self.thresholds = focus_thresholds(intensity=intensity, micro_check_minutes=mins)

    def mark_check_happened(self, now: float) -> None:
        self.last_micro_check_at = now

    def mark_intervention(self, level: str, now: float) -> None:
        if level == "L0":
            self.micro_checks_count += 1
            self.last_micro_check_at = now
        elif level == "L1":
            self.l1_count += 1
            self.last_l1_at = now
        elif level == "L2":
            self.l2_count += 1
            self.last_l2_at = now
            self.l2_fired_in_episode = True
            self.l2_pending_since = now
        elif level == "L3":
            self.l3_count += 1
            self.last_l3_at = now
            self.l3_fired_in_episode = True
            self.l2_pending_since = None
        elif level == "L4":
            self.l4_count += 1
            self.l4_fired_in_episode = True
            self.l2_pending_since = None

    def observe_state(
        self,
        now: float,
        new_state: str,
        *,
        away_ms: int | None = None,
        source: str | None = None,
    ) -> dict[str, int | bool | str | None]:
        """Update focus state and return integer aggregate deltas + transition metadata."""
        prev_state = self.state
        away_count_delta = 0
        away_seconds_delta = 0
        drift_count_delta = 0
        effective_away_ms = int(away_ms) if away_ms is not None else 0
        returned = False

        if new_state == "away":
            if prev_state != "away":
                away_count_delta = 1
                offset_s = (effective_away_ms / 1000.0) if away_ms is not None else 0.0
                self.away_started_at = now - offset_s
                self.away_flushed_seconds = 0
                self.l2_fired_in_episode = False
                self.l3_fired_in_episode = False
                self.l4_fired_in_episode = False
            elif self.away_started_at is not None:
                elapsed_ms = max(0, round((now - self.away_started_at) * 1000))
                effective_away_ms = max(effective_away_ms, elapsed_ms)
            self.away_source = source or self.away_source
        elif new_state == "drifting":
            if prev_state != "drifting":
                drift_count_delta = 1
            if prev_state == "away":
                away_seconds_delta = self._flush_away_elapsed(now, explicit_away_ms=away_ms)
                self.away_started_at = None
                self.away_flushed_seconds = 0
            self.away_source = source or self.away_source
        else:  # present
            if prev_state == "away":
                returned = True
                elapsed_ms = (
                    max(0, round((now - self.away_started_at) * 1000))
                    if self.away_started_at is not None
                    else 0
                )
                effective_away_ms = max(effective_away_ms, elapsed_ms)
                away_seconds_delta = self._flush_away_elapsed(now, explicit_away_ms=effective_away_ms)
                self.away_started_at = None
                self.away_flushed_seconds = 0
            elif effective_away_ms > 0:
                returned = True
                away_seconds_delta = max(0, round(effective_away_ms / 1000))
                away_count_delta = 1
            self.away_source = None
            self.l2_fired_in_episode = False
            self.l2_pending_since = None
            self.l3_fired_in_episode = False
            self.l4_fired_in_episode = False

        self.state = new_state
        return {
            "state": new_state,
            "source": source,
            "returned": returned,
            "effective_away_ms": effective_away_ms,
            "away_count_delta": away_count_delta,
            "away_seconds_delta": away_seconds_delta,
            "drift_count_delta": drift_count_delta,
        }

    def flush_away_seconds(self, now: float) -> int:
        if self.state != "away" or self.away_started_at is None:
            return 0
        return self._flush_away_elapsed(now, explicit_away_ms=None)

    def _flush_away_elapsed(self, now: float, *, explicit_away_ms: int | None) -> int:
        tracked_s = (
            max(0, round(now - self.away_started_at))
            if self.away_started_at is not None
            else 0
        )
        explicit_s = max(0, round(explicit_away_ms / 1000)) if explicit_away_ms is not None else 0
        total_s = max(tracked_s, explicit_s)
        delta = max(0, total_s - self.away_flushed_seconds)
        self.away_flushed_seconds = total_s
        return delta

    def current_away_ms(self, now: float) -> int:
        if self.state != "away" or self.away_started_at is None:
            return 0
        return max(0, round((now - self.away_started_at) * 1000))

    def next_due(
        self,
        now: float,
        *,
        stage: str,
        has_active_ask: bool,
        paused: bool,
    ) -> tuple[FocusTimerEvent, float] | None:
        """Compute next independent focus timer event and monotonic deadline.

        Returns None in quiet mode, while paused, or during awaiting (G-I5).
        """
        t = self.thresholds
        if not t.enabled or paused or stage != "teaching" or has_active_ask:
            return None

        candidates: list[tuple[float, FocusTimerEvent]] = []
        # L0 continuous explanation micro-check
        candidates.append((self.last_micro_check_at + t.micro_check_ms / 1000.0, "micro_check_due"))

        l3_plus = self.l3_count + self.l4_count
        if self.state == "away" and self.away_started_at is not None:
            # L2 away nudge
            if not self.l2_fired_in_episode:
                l2_at = self.away_started_at + t.l2_away_ms / 1000.0
                if self.last_l2_at is not None:
                    l2_at = max(l2_at, self.last_l2_at + t.l2_cooldown_ms / 1000.0)
                candidates.append((l2_at, "focus_l2"))

            # L3 follow-up after L2 without response (capped with L4 at max_l3_plus)
            if l3_plus < t.max_l3_plus and not self.l3_fired_in_episode and self.l2_pending_since is not None:
                l3_at = self.l2_pending_since + t.l3_followup_ms / 1000.0
                if self.last_l3_at is not None:
                    l3_at = max(l3_at, self.last_l3_at + t.l3_cooldown_ms / 1000.0)
                candidates.append((l3_at, "focus_l3"))

            # L4 suggest break after >=2m away/idle
            if l3_plus < t.max_l3_plus and not self.l4_fired_in_episode:
                l4_at = self.away_started_at + t.l4_away_ms / 1000.0
                candidates.append((l4_at, "focus_l4"))

        if not candidates:
            return None
        deadline, event_kind = min(candidates, key=lambda pair: pair[0])
        return event_kind, max(now, deadline)


def silence_delay_ms(
    ask: Mapping[str, object] | None,
    item_type: str | None = None,
) -> int | None:
    if ask is None:
        return None
    kind = ask.get("kind")
    if kind in _OPEN_ASK_KINDS:
        return 30_000
    if kind != "item":
        return None
    resolved_type = item_type or _ask_item_type(ask)
    try:
        return _ITEM_SILENCE_MS[str(resolved_type)]
    except KeyError as exc:
        raise ValueError(f"unsupported classroom item type: {resolved_type}") from exc


def lesson_time_limit_ms(session_minutes: float, plan_est_minutes: float) -> int:
    if session_minutes <= 0 or plan_est_minutes <= 0:
        raise ValueError("lesson durations must be positive")
    return round(max(session_minutes, plan_est_minutes) * 1.25 * 60_000)


def due_timer_event(
    *,
    stage: str,
    active_ask: Mapping[str, object] | None,
    waiting_ms: int,
    active_ms: int,
    time_limit_ms: int,
    item_type: str | None = None,
    time_up_sent: bool = False,
    paused: bool = False,
) -> TimerEvent | None:
    if min(waiting_ms, active_ms, time_limit_ms) < 0:
        raise ValueError("elapsed times and limits cannot be negative")
    if paused or stage not in _ACTIVE_STAGES:
        return None
    if not time_up_sent and active_ms >= time_limit_ms:
        return "time_up"
    delay = silence_delay_ms(active_ask, item_type)
    if delay is not None and waiting_ms >= delay:
        return "silence"
    return None


def _ask_item_type(ask: Mapping[str, object]) -> str | None:
    direct = ask.get("item_type")
    if direct is not None:
        return str(direct)
    widget = ask.get("widget")
    return str(widget.get("type")) if isinstance(widget, Mapping) and widget.get("type") else None
