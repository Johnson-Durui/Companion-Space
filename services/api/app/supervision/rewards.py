"""G3c deterministic rewards, XP ledger, streaks, freeze cards, Fresh Start, and Time Capsules.

Strictly enforces G-I8: ZERO randomness, ZERO drop probabilities, ZERO purchase/currency mechanics.
All XP/level/milestone definitions are loaded from content/rewards/*.json via app.tracks.loader.
"""

from __future__ import annotations

import json
import math
import sqlite3
from collections import defaultdict
from contextlib import nullcontext
from datetime import date, datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

from app.core.days import day_span, day_start, local_day
from app.core.days import today as local_today
from app.core.errors import CodedValueError, ResourceNotFoundError
from app.repositories.mixins.common import utcnow
from app.services.repository import SQLiteRepository
from app.services.settings_store import get_setting, put_setting
from app.supervision.focus import resolve_course_experience
from app.tracks.loader import get_rewards_catalog
from app.tracks.models import RewardsCatalog

_REWARDS_META_KEY = "rewards_engine_meta"
_STORY_CHAPTER_THRESHOLDS: tuple[tuple[int, int], ...] = (
    (1, 1),
    (2, 3),
    (3, 6),
    (4, 10),
    (5, 15),
    (6, 25),
)

_XP_SOURCE_ALIASES: dict[str, str] = {
    "variant_correct": "post_solution_transfer_correct",
    "error_revision": "error_correction",
    "pomodoro": "pomodoro_timer",
    "time": "study_duration",
    "idle": "idle_time",
    "clicks": "ui_clicks",
}

_ITEM_DIMINISH_SOURCES: frozenset[str] = frozenset({
    "clean_correct",
    "hinted_correct",
    "post_solution_transfer_correct",
    "review_card",
    "error_correction",
})


def _ensure_utc(value: datetime | None) -> datetime:
    dt = value or utcnow()
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _iso_week_key(day: date) -> str:
    iso = day.isocalendar()
    return f"{iso.year}-W{iso.week:02d}"


def _prev_iso_week_key(day: date) -> str:
    return _iso_week_key(day - timedelta(days=7))


def _load_meta(repository: SQLiteRepository) -> dict[str, Any]:
    raw = get_setting(repository, _REWARDS_META_KEY, {})
    return dict(raw) if isinstance(raw, dict) else {}


def _save_meta(repository: SQLiteRepository, meta: dict[str, Any]) -> None:
    put_setting(repository, _REWARDS_META_KEY, meta)


def _ensure_rewards_row(
    conn: Any,
    *,
    default_weekly_goal: int,
    now_iso: str,
) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM rewards_state WHERE id = 1").fetchone()
    if row is None:
        conn.execute(
            """INSERT OR IGNORE INTO rewards_state (
                   id, total_xp, level, daily_streak, weekly_streak, freeze_cards,
                   last_study_date, streak_broken_at, recovery_sessions,
                   weekly_goal_days, gamification_enabled, updated_at
               ) VALUES (1, 0, 1, 0, 0, 0, NULL, NULL, 0, ?, NULL, ?)""",
            (default_weekly_goal, now_iso),
        )
        row = conn.execute("SELECT * FROM rewards_state WHERE id = 1").fetchone()
    return dict(row)


def compute_level(total_xp: int, catalog: RewardsCatalog | None = None) -> dict[str, Any]:
    """Compute authoritative level strictly from levels.json (cumulative = 100 * level)."""
    cat = catalog or get_rewards_catalog()
    step_xp = cat.levels.formula.step_xp
    safe_xp = max(0, int(total_xp))
    level = max(1, safe_xp // step_xp)
    entries = cat.levels.levels
    by_level = {entry.level: entry for entry in entries}
    display_entry = by_level.get(level) or entries[-1]
    next_level = level + 1
    next_level_xp = next_level * step_xp
    current_floor_xp = level * step_xp if safe_xp >= step_xp else 0
    unlocked_rewards = [
        entry.milestone_unlock
        for entry in entries
        if entry.milestone_unlock and safe_xp >= entry.cumulative_xp
    ]
    return {
        "level": level,
        "title": display_entry.title,
        "badge_icon": display_entry.badge_icon,
        "total_xp": safe_xp,
        "step_xp": step_xp,
        "current_level_xp": current_floor_xp,
        "next_level": next_level,
        "next_level_xp": next_level_xp,
        "xp_to_next_level": max(0, next_level_xp - safe_xp),
        "milestone_unlocks": unlocked_rewards,
    }


def award_xp(
    repository: SQLiteRepository,
    *,
    source: str,
    space_id: str | None = None,
    kp_id: str | None = None,
    beats_ratio: float | None = None,
    metadata: dict[str, Any] | None = None,
    now: datetime | None = None,
    transaction: sqlite3.Connection | None = None,
) -> dict[str, Any]:
    """Award deterministic XP, using the caller's write transaction when supplied."""
    catalog = get_rewards_catalog()
    xp_rules = catalog.levels.xp_rules
    zero_activities = set(xp_rules.get("zero_xp_activities") or [])
    canonical = _XP_SOURCE_ALIASES.get(source, source)
    now_dt = _ensure_utc(now)
    now_iso = now_dt.isoformat()
    today_begins, today_ends = day_span(local_day(now_dt))

    exp = resolve_course_experience(repository, space_id)
    default_goal = int(exp["weekly_goal_days_default"])

    if canonical in zero_activities:
        with (repository.connection() if transaction is None else nullcontext(transaction)) as conn:
            state = _ensure_rewards_row(conn, default_weekly_goal=default_goal, now_iso=now_iso)
        level_info = compute_level(state["total_xp"], catalog)
        return {
            "source": canonical,
            "awarded_xp": 0,
            "total_xp": state["total_xp"],
            "level": level_info["level"],
            "diminished": False,
            "cap_reached": False,
            "reason": "zero_xp_activity",
        }

    rule = xp_rules.get(canonical)
    if not isinstance(rule, dict) or "xp" not in rule:
        raise CodedValueError("unsupported_xp_source", f"Unsupported XP source: {source!r}")

    if canonical == "lesson_complete":
        min_ratio = float(rule.get("min_plan_beats_ratio", 0.6))
        if beats_ratio is not None and float(beats_ratio) < min_ratio:
            with (repository.connection() if transaction is None else nullcontext(transaction)) as conn:
                state = _ensure_rewards_row(conn, default_weekly_goal=default_goal, now_iso=now_iso)
            level_info = compute_level(state["total_xp"], catalog)
            return {
                "source": canonical,
                "awarded_xp": 0,
                "total_xp": state["total_xp"],
                "level": level_info["level"],
                "diminished": False,
                "cap_reached": False,
                "reason": "below_min_beats_ratio",
            }

    base_xp = int(rule["xp"])
    diminish_cfg = xp_rules.get("same_kp_daily_diminish") or {}
    after_count = int(diminish_cfg.get("after_count", 5))
    diminish_mult = float(diminish_cfg.get("multiplier", 0.5))
    daily_cap = int(rule["daily_cap"]) if "daily_cap" in rule else None

    diminished = False
    cap_reached = False
    event_id: str | None = None

    with (repository.connection() if transaction is None else nullcontext(transaction)) as conn:
        if transaction is None:
            conn.execute("BEGIN IMMEDIATE")
        state = _ensure_rewards_row(conn, default_weekly_goal=default_goal, now_iso=now_iso)
        delta = base_xp

        if canonical in _ITEM_DIMINISH_SOURCES and kp_id:
            placeholders = ",".join("?" for _ in _ITEM_DIMINISH_SOURCES)
            prior_count = int(
                conn.execute(
                    f"""SELECT COUNT(*) FROM xp_events
                        WHERE kp_id = ?
                          AND created_at >= ? AND created_at < ?
                          AND source IN ({placeholders})
                          AND delta > 0""",
                    (kp_id, today_begins, today_ends, *sorted(_ITEM_DIMINISH_SOURCES)),
                ).fetchone()[0]
            )
            if prior_count >= after_count:
                delta = math.floor(base_xp * diminish_mult)
                diminished = True

        if daily_cap is not None and delta > 0:
            today_sum = int(
                conn.execute(
                    """SELECT COALESCE(SUM(delta), 0) FROM xp_events
                       WHERE source = ? AND created_at >= ? AND created_at < ? AND delta > 0""",
                    (canonical, today_begins, today_ends),
                ).fetchone()[0]
            )
            remaining = max(0, daily_cap - today_sum)
            if remaining < delta:
                delta = remaining
                cap_reached = True

        new_total = int(state["total_xp"]) + delta
        new_level = compute_level(new_total, catalog)["level"]

        if delta > 0:
            event_id = str(uuid4())
            event_meta = {
                **(metadata or {}),
                "base_xp": base_xp,
                "diminished": diminished,
            }
            conn.execute(
                """INSERT INTO xp_events (id, space_id, source, kp_id, delta, metadata_json, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    event_id,
                    space_id,
                    canonical,
                    kp_id,
                    delta,
                    json.dumps(event_meta, ensure_ascii=False),
                    now_iso,
                ),
            )
            conn.execute(
                """UPDATE rewards_state
                   SET total_xp = ?, level = ?, updated_at = ?
                   WHERE id = 1""",
                (new_total, new_level, now_iso),
            )

    return {
        "event_id": event_id,
        "source": canonical,
        "awarded_xp": delta,
        "total_xp": new_total,
        "level": new_level,
        "diminished": diminished,
        "cap_reached": cap_reached,
    }


def _sync_streak_state(
    repository: SQLiteRepository,
    *,
    now: datetime | None = None,
    space_id: str | None = None,
) -> dict[str, Any]:
    """Evaluate missed days, freeze card auto-consumption, and 48h recovery expiration."""
    catalog = get_rewards_catalog()
    streak_rules = catalog.levels.streak_rules
    recovery_hours = int(streak_rules.get("recovery_window_hours", 48))
    auto_apply = bool(streak_rules.get("auto_apply_on_missed_day", True))

    now_dt = _ensure_utc(now)
    now_iso = now_dt.isoformat()
    today = local_day(now_dt)
    exp = resolve_course_experience(repository, space_id)
    default_goal = int(exp["weekly_goal_days_default"])
    meta = _load_meta(repository)
    meta_changed = False

    with repository.connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        state = _ensure_rewards_row(conn, default_weekly_goal=default_goal, now_iso=now_iso)
        daily_streak = int(state["daily_streak"])
        freeze_cards = int(state["freeze_cards"])
        last_raw = state["last_study_date"]
        broken_raw = state["streak_broken_at"]
        recovery_sessions = int(state["recovery_sessions"])
        updated = False

        # Expire stale recovery window past 48h
        if broken_raw:
            broken_dt = datetime.fromisoformat(broken_raw)
            if broken_dt.tzinfo is None:
                broken_dt = broken_dt.replace(tzinfo=timezone.utc)
            if now_dt - broken_dt > timedelta(hours=recovery_hours):
                broken_raw = None
                recovery_sessions = 0
                if meta.pop("pre_break_streak", None) is not None:
                    meta_changed = True
                updated = True

        if last_raw:
            last_day = date.fromisoformat(last_raw)
            gap = (today - last_day).days
            if gap >= 2 and daily_streak > 0 and broken_raw is None:
                missed = gap - 1
                if auto_apply and freeze_cards >= missed:
                    # Auto-consume freeze card(s) for each missed day
                    freeze_cards -= missed
                    covered_until = today - timedelta(days=1)
                    last_raw = covered_until.isoformat()
                    applied = list(meta.get("freeze_applied_dates") or [])
                    for offset in range(1, missed + 1):
                        d_str = (last_day + timedelta(days=offset)).isoformat()
                        if d_str not in applied:
                            applied.append(d_str)
                    meta["freeze_applied_dates"] = applied[-30:]
                    meta_changed = True
                    updated = True
                else:
                    # Streak breaks at end of the first missed day
                    first_missed = last_day + timedelta(days=1)
                    break_dt = datetime.fromisoformat(day_start(first_missed + timedelta(days=1)))
                    if now_dt - break_dt <= timedelta(hours=recovery_hours):
                        meta["pre_break_streak"] = daily_streak
                        meta_changed = True
                        broken_raw = break_dt.isoformat()
                        recovery_sessions = 0
                    else:
                        meta.pop("pre_break_streak", None)
                        meta_changed = True
                        broken_raw = None
                        recovery_sessions = 0
                    daily_streak = 0
                    updated = True

        if updated:
            conn.execute(
                """UPDATE rewards_state
                   SET daily_streak = ?, freeze_cards = ?, last_study_date = ?,
                       streak_broken_at = ?, recovery_sessions = ?, updated_at = ?
                   WHERE id = 1""",
                (daily_streak, freeze_cards, last_raw, broken_raw, recovery_sessions, now_iso),
            )
            state["daily_streak"] = daily_streak
            state["freeze_cards"] = freeze_cards
            state["last_study_date"] = last_raw
            state["streak_broken_at"] = broken_raw
            state["recovery_sessions"] = recovery_sessions
            state["updated_at"] = now_iso

    if meta_changed:
        _save_meta(repository, meta)
    return state


def record_valid_study_session(
    repository: SQLiteRepository,
    *,
    space_id: str | None = None,
    study_minutes: float = 0,
    completed_lesson: bool = False,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Record a valid study session (>=10 min or >=1 lesson) to advance streak, weekly goal & freeze cards."""
    catalog = get_rewards_catalog()
    valid_rule = catalog.levels.weekly_goal.get("valid_day_rule") or {}
    min_minutes = float(valid_rule.get("min_study_minutes", 10))
    streak_rules = catalog.levels.streak_rules
    max_freeze = int(streak_rules.get("max_freeze_cards", 2))
    freeze_per_goal = int(streak_rules.get("freeze_card_per_weekly_goal", 1))
    recovery_hours = int(streak_rules.get("recovery_window_hours", 48))
    recovery_required = int(streak_rules.get("recovery_required_valid_sessions", 2))

    now_dt = _ensure_utc(now)
    now_iso = now_dt.isoformat()
    today = local_day(now_dt)
    today_iso = today.isoformat()

    is_valid_session = bool(completed_lesson) or float(study_minutes) >= min_minutes
    state = _sync_streak_state(repository, now=now_dt, space_id=space_id)
    if not is_valid_session:
        return {
            "valid_session": False,
            "daily_streak": int(state["daily_streak"]),
            "weekly_streak": int(state["weekly_streak"]),
            "freeze_cards": int(state["freeze_cards"]),
            "streak_recovered": False,
            "freeze_card_earned": False,
        }

    meta = _load_meta(repository)
    streak_recovered = False
    freeze_card_earned = False

    with repository.connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT * FROM rewards_state WHERE id = 1").fetchone()
        daily_streak = int(row["daily_streak"])
        weekly_streak = int(row["weekly_streak"])
        freeze_cards = int(row["freeze_cards"])
        last_raw = row["last_study_date"]
        broken_raw = row["streak_broken_at"]
        recovery_sessions = int(row["recovery_sessions"])
        weekly_goal_days = int(row["weekly_goal_days"])

        # Check active 48h recovery window
        in_recovery = False
        if broken_raw:
            broken_dt = datetime.fromisoformat(broken_raw)
            if broken_dt.tzinfo is None:
                broken_dt = broken_dt.replace(tzinfo=timezone.utc)
            if now_dt - broken_dt <= timedelta(hours=recovery_hours):
                in_recovery = True
            else:
                broken_raw = None
                recovery_sessions = 0
                meta.pop("pre_break_streak", None)

        if in_recovery:
            recovery_sessions += 1
            if recovery_sessions >= recovery_required:
                restored_base = int(meta.pop("pre_break_streak", 0) or 0)
                daily_streak = max(restored_base + 1, daily_streak + 1)
                broken_raw = None
                recovery_sessions = 0
                streak_recovered = True
            else:
                daily_streak = max(1, daily_streak)
            last_raw = today_iso
        else:
            if last_raw is None:
                daily_streak = 1
                last_raw = today_iso
            else:
                last_day = date.fromisoformat(last_raw)
                if today == last_day:
                    daily_streak = max(1, daily_streak)
                elif today == last_day + timedelta(days=1):
                    daily_streak += 1
                    last_raw = today_iso
                elif today > last_day:
                    daily_streak = 1
                    last_raw = today_iso

        # Track valid study days per ISO week
        week_key = _iso_week_key(today)
        valid_days_by_week: dict[str, list[str]] = dict(meta.get("valid_days_by_week") or {})
        week_days = list(valid_days_by_week.get(week_key) or [])
        if today_iso not in week_days:
            week_days.append(today_iso)
            week_days.sort()
            valid_days_by_week[week_key] = week_days
        # Retain last 12 ISO weeks in metadata
        for stale_key in sorted(valid_days_by_week.keys())[:-12]:
            valid_days_by_week.pop(stale_key, None)
        meta["valid_days_by_week"] = valid_days_by_week

        # Check weekly goal completion
        last_goal_week = meta.get("last_weekly_goal_week")
        if len(week_days) >= weekly_goal_days and last_goal_week != week_key:
            prev_week = _prev_iso_week_key(today)
            weekly_streak = (weekly_streak + 1) if last_goal_week == prev_week else 1
            meta["last_weekly_goal_week"] = week_key
            meta["weekly_goals_completed"] = int(meta.get("weekly_goals_completed", 0)) + 1
            if freeze_cards < max_freeze:
                freeze_cards = min(max_freeze, freeze_cards + freeze_per_goal)
                freeze_card_earned = True

        conn.execute(
            """UPDATE rewards_state
               SET daily_streak = ?, weekly_streak = ?, freeze_cards = ?,
                   last_study_date = ?, streak_broken_at = ?, recovery_sessions = ?,
                   updated_at = ?
               WHERE id = 1""",
            (
                daily_streak,
                weekly_streak,
                freeze_cards,
                last_raw,
                broken_raw,
                recovery_sessions,
                now_iso,
            ),
        )

    _save_meta(repository, meta)
    return {
        "valid_session": True,
        "daily_streak": daily_streak,
        "weekly_streak": weekly_streak,
        "freeze_cards": freeze_cards,
        "recovery_sessions": recovery_sessions,
        "streak_broken_at": broken_raw,
        "streak_recovered": streak_recovered,
        "freeze_card_earned": freeze_card_earned,
        "weekly_days_completed": len(valid_days_by_week.get(week_key, [])),
        "weekly_goal_days": weekly_goal_days,
    }


def _collect_metrics(
    repository: SQLiteRepository,
    *,
    current_lesson_id: str | None = None,
    current_tutor_id: str | None = None,
) -> tuple[dict[str, int], dict[str, dict[str, int]]]:
    """Compute all deterministic milestone metrics directly from SQLite evidence & tables."""
    meta = _load_meta(repository)
    global_metrics: dict[str, int] = defaultdict(int)
    per_tutor: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))

    with repository.connection() as conn:
        # Completed lessons (including current_lesson_id if finishing before commit)
        lesson_rows = conn.execute(
            "SELECT id, space_id, character_id, status FROM lessons WHERE status = 'done' OR id = ?",
            (current_lesson_id or "",),
        ).fetchall()
        done_lessons = {row["id"]: dict(row) for row in lesson_rows}
        global_metrics["lessons_completed"] = len(done_lessons)
        tutor_spaces: dict[str, set[str]] = defaultdict(set)
        for row in done_lessons.values():
            tid = row.get("character_id") or (current_tutor_id if row["id"] == current_lesson_id else None)
            if tid:
                per_tutor[tid]["lessons_with_tutor"] += 1
                tutor_spaces[tid].add(row["space_id"])

        # Mastered KPs
        mastered_rows = conn.execute(
            "SELECT space_id, kp_id FROM kp_mastery WHERE status = 'mastered'",
        ).fetchall()
        global_metrics["mastered_kps"] = len(mastered_rows)
        for tid, spaces in tutor_spaces.items():
            per_tutor[tid]["mastered_kps_with_tutor"] = sum(
                1 for row in mastered_rows if row["space_id"] in spaces
            )

        # Evidence-based clean streaks, clean counts per tutor, and error graduations
        ev_rows = conn.execute(
            """SELECT e.space_id, e.lesson_id, e.item_ref, e.source, e.verdict,
                      e.hint_level, e.retry, l.character_id
               FROM evidence e
               LEFT JOIN lessons l ON l.id = e.lesson_id
               ORDER BY e.rowid""",
        ).fetchall()
        max_clean_streak = 0
        streak_by_lesson: dict[str, int] = defaultdict(int)
        item_history: dict[tuple[str, str], list[tuple[str, str | None]]] = defaultdict(list)

        for row in ev_rows:
            is_clean = row["verdict"] == "correct" and int(row["hint_level"] or 0) == 0 and not int(row["retry"] or 0)
            lid = row["lesson_id"]
            if lid:
                if is_clean:
                    streak_by_lesson[lid] += 1
                    max_clean_streak = max(max_clean_streak, streak_by_lesson[lid])
                else:
                    streak_by_lesson[lid] = 0
            tid = row["character_id"]
            if tid and is_clean:
                per_tutor[tid]["clean_correct_with_tutor"] += 1
            item_history[(row["space_id"], row["item_ref"])].append((row["verdict"], tid))

        global_metrics["max_session_clean_streak"] = max_clean_streak

        graduated_total = 0
        for (sid, _iref), history in item_history.items():
            saw_error = False
            correct_after = 0
            last_tid: str | None = None
            for verdict, tid in history:
                if tid:
                    last_tid = tid
                if verdict in {"incorrect", "dont_know", "revealed"}:
                    saw_error = True
                    correct_after = 0
                elif saw_error and verdict == "correct":
                    correct_after += 1
            if saw_error and correct_after >= 3:
                graduated_total += 1
                if last_tid:
                    per_tutor[last_tid]["errors_graduated_with_tutor"] += 1
                else:
                    for tid, spaces in tutor_spaces.items():
                        if sid in spaces:
                            per_tutor[tid]["errors_graduated_with_tutor"] += 1
        global_metrics["errors_graduated"] = graduated_total

        # Transfer correct & review cards from xp_events / review_cards
        transfer_count = int(
            conn.execute(
                "SELECT COUNT(*) FROM xp_events WHERE source = 'post_solution_transfer_correct'",
            ).fetchone()[0]
        )
        global_metrics["transfer_correct_total"] = transfer_count

        review_xp_rows = conn.execute(
            "SELECT space_id FROM xp_events WHERE source = 'review_card'",
        ).fetchall()
        review_ev_count = int(
            conn.execute("SELECT COUNT(*) FROM evidence WHERE source = 'review'").fetchone()[0]
        )
        global_metrics["review_cards_completed"] = max(len(review_xp_rows), review_ev_count)
        for tid, spaces in tutor_spaces.items():
            per_tutor[tid]["review_cards_with_tutor"] = sum(
                1 for row in review_xp_rows if row["space_id"] in spaces
            )

        # Weekly goals completed
        rewards_row = conn.execute("SELECT weekly_streak FROM rewards_state WHERE id = 1").fetchone()
        weekly_streak = int(rewards_row["weekly_streak"]) if rewards_row else 0
        global_metrics["weekly_goals_completed"] = max(
            int(meta.get("weekly_goals_completed", 0)),
            weekly_streak,
        )

        # Focus blocks (Study Room Pomodoro completions — 0 XP, deterministic focus badges)
        focus_rows = conn.execute(
            "SELECT tutor_id FROM study_room_sessions WHERE status = 'completed'",
        ).fetchall()
        global_metrics["focus_blocks_completed"] = len(focus_rows)
        for row in focus_rows:
            if row["tutor_id"]:
                per_tutor[row["tutor_id"]]["focus_blocks_with_tutor"] += 1

        # Stage assessments (4-week stage reports)
        stage_count = int(
            conn.execute(
                "SELECT COUNT(*) FROM weekly_reports WHERE period_kind = 'stage_4w'",
            ).fetchone()[0]
        )
        global_metrics["stage_assessments_completed"] = stage_count
        global_metrics["stage_assessments_passed"] = stage_count

        # Ghost personal bests
        ghost_pbs = int(
            conn.execute("SELECT COUNT(*) FROM ghost_runs WHERE is_personal_best = 1").fetchone()[0]
        )
        global_metrics["ghost_personal_bests"] = ghost_pbs

    return dict(global_metrics), {k: dict(v) for k, v in per_tutor.items()}


def evaluate_milestones(
    repository: SQLiteRepository,
    *,
    tutor_id: str | None = None,
    current_lesson_id: str | None = None,
    now: datetime | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """Deterministically unlock achievements, stickers, and story chapters strictly by rules (G-I8)."""
    catalog = get_rewards_catalog()
    now_iso = _ensure_utc(now).isoformat()
    global_metrics, per_tutor = _collect_metrics(
        repository,
        current_lesson_id=current_lesson_id,
        current_tutor_id=tutor_id,
    )

    new_achievements: list[dict[str, Any]] = []
    new_stickers: list[dict[str, Any]] = []
    new_chapters: list[dict[str, Any]] = []

    with repository.connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        existing_ach = {
            row["achievement_id"]
            for row in conn.execute("SELECT achievement_id FROM achievements_unlocked").fetchall()
        }
        existing_stickers = {
            row["sticker_id"]
            for row in conn.execute("SELECT sticker_id FROM stickers_owned").fetchall()
        }
        existing_chapters = {
            (row["tutor_id"], int(row["chapter_no"]))
            for row in conn.execute("SELECT tutor_id, chapter_no FROM story_chapters_unlocked").fetchall()
        }

        for ach in catalog.achievements.achievements:
            if ach.id in existing_ach:
                continue
            actual = global_metrics.get(ach.condition.metric, 0)
            if actual >= ach.condition.threshold:
                conn.execute(
                    "INSERT OR IGNORE INTO achievements_unlocked (achievement_id, unlocked_at) VALUES (?, ?)",
                    (ach.id, now_iso),
                )
                new_achievements.append({"id": ach.id, "title": ach.title, "category": ach.category})

        for tid, stickers in catalog.stickers.tutors.items():
            tutor_stats = per_tutor.get(tid, {})
            for sticker in stickers:
                if sticker.id in existing_stickers:
                    continue
                if sticker.unlock.tutor_scoped:
                    actual = tutor_stats.get(sticker.unlock.metric, 0)
                else:
                    actual = global_metrics.get(sticker.unlock.metric, 0)
                    # Non-tutor-scoped stickers still require at least 1 interaction with that tutor
                    if tutor_stats.get("lessons_with_tutor", 0) == 0 and tutor_stats.get("focus_blocks_with_tutor", 0) == 0:
                        continue
                if actual >= sticker.unlock.threshold:
                    milestone_key = f"{sticker.unlock.metric}:{sticker.unlock.threshold}"
                    conn.execute(
                        """INSERT OR IGNORE INTO stickers_owned
                           (sticker_id, tutor_id, milestone_key, unlocked_at)
                           VALUES (?, ?, ?, ?)""",
                        (sticker.id, tid, milestone_key, now_iso),
                    )
                    new_stickers.append({
                        "id": sticker.id,
                        "tutor_id": tid,
                        "slot": sticker.slot,
                        "title": sticker.title,
                    })

        # Study-gated story chapters (unlock strictly by completed lessons with tutor)
        for tid, stats in per_tutor.items():
            completed_with_tutor = stats.get("lessons_with_tutor", 0)
            for chapter_no, required_lessons in _STORY_CHAPTER_THRESHOLDS:
                if completed_with_tutor >= required_lessons and (tid, chapter_no) not in existing_chapters:
                    conn.execute(
                        """INSERT OR IGNORE INTO story_chapters_unlocked
                           (id, tutor_id, chapter_no, unlocked_at)
                           VALUES (?, ?, ?, ?)""",
                        (str(uuid4()), tid, chapter_no, now_iso),
                    )
                    new_chapters.append({"tutor_id": tid, "chapter_no": chapter_no})

    return {
        "achievements": new_achievements,
        "stickers": new_stickers,
        "story_chapters": new_chapters,
    }


def _focus_growth_progress(
    repository: SQLiteRepository,
    *,
    tutor_id: str | None = None,
) -> list[dict[str, Any]]:
    catalog = get_rewards_catalog()
    with repository.connection() as conn:
        rows = conn.execute(
            "SELECT tutor_id, COUNT(*) AS n FROM study_room_sessions WHERE status = 'completed' GROUP BY tutor_id",
        ).fetchall()
    counts = {row["tutor_id"]: int(row["n"]) for row in rows if row["tutor_id"]}
    total_blocks = sum(counts.values())

    items: list[dict[str, Any]] = []
    for entry in catalog.focus_growth.tutors:
        if tutor_id and entry.tutor_id != tutor_id:
            continue
        blocks = counts.get(entry.tutor_id, 0)
        current_stage = entry.stages[0]
        next_stage = None
        for idx, stage in enumerate(entry.stages):
            if blocks >= stage.min_focus_blocks:
                current_stage = stage
                next_stage = entry.stages[idx + 1] if idx + 1 < len(entry.stages) else None
        items.append({
            "tutor_id": entry.tutor_id,
            "tutor_name": entry.tutor_name,
            "object_id": entry.object_id,
            "title": entry.title,
            "visual_kind": entry.visual_kind,
            "focus_blocks": blocks,
            "total_focus_blocks": total_blocks,
            "stage": current_stage.stage,
            "stage_label": current_stage.label,
            "visual_state": current_stage.visual_state,
            "caption": current_stage.caption,
            "next_stage_blocks": next_stage.min_focus_blocks if next_stage else None,
            "grants_xp": False,
        })
    return items


def record_study_room_completion(
    repository: SQLiteRepository,
    *,
    space_id: str | None = None,
    tutor_id: str | None = None,
    completed_minutes: int = 0,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Handle Pomodoro completion: 0 XP strictly, valid day if >=10m, deterministic focus growth/badges."""
    now_dt = _ensure_utc(now)
    streak_result = record_valid_study_session(
        repository,
        space_id=space_id,
        study_minutes=completed_minutes,
        completed_lesson=False,
        now=now_dt,
    )
    unlocked = evaluate_milestones(repository, tutor_id=tutor_id, now=now_dt)
    growth = _focus_growth_progress(repository, tutor_id=tutor_id)
    return {
        "xp_awarded": 0,
        "streak": streak_result,
        "focus_growth": growth[0] if growth else None,
        "newly_unlocked": unlocked,
    }


def award_lesson_rewards(
    repository: SQLiteRepository,
    *,
    space_id: str,
    lesson_id: str,
    tutor_id: str | None = None,
    answers: list[dict[str, Any]] | tuple[dict[str, Any], ...] = (),
    plan: dict[str, Any] | None = None,
    beats_ratio: float = 1.0,
    active_ms: int = 0,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Award deterministic XP, streak update, and milestone unlocks when a lesson completes."""
    now_dt = _ensure_utc(now)
    with repository.connection() as conn:
        already_awarded = conn.execute(
            """SELECT 1 FROM xp_events
               WHERE space_id = ? AND json_extract(metadata_json, '$.lesson_id') = ?
               LIMIT 1""",
            (space_id, lesson_id),
        ).fetchone()
    if already_awarded is not None:
        return {"already_awarded": True, "xp_awarded": 0, "breakdown": []}

    breakdown: list[dict[str, Any]] = []
    total_awarded = 0

    # 1. Lesson completion bonus (+20 if >=60% beats completed)
    lesson_res = award_xp(
        repository,
        source="lesson_complete",
        space_id=space_id,
        beats_ratio=beats_ratio,
        metadata={"lesson_id": lesson_id, "beats_ratio": round(beats_ratio, 3)},
        now=now_dt,
    )
    total_awarded += int(lesson_res["awarded_xp"])
    breakdown.append(lesson_res)

    # 2. Evidence-backed answer XP
    plan_items = (plan or {}).get("items") or {}
    variant_parents: dict[str, str] = {}
    bank_to_plan_id: dict[str, str] = {}
    for pid, pitem in plan_items.items():
        if isinstance(pitem, dict):
            bank_id = str(pitem.get("bank_id") or pid)
            bank_to_plan_id[bank_id] = pid
            if pitem.get("variant_of"):
                variant_parents[pid] = str(pitem["variant_of"])

    revealed_plan_ids: set[str] = set()
    for ans in answers:
        item_ref = str(ans.get("item_ref") or "")
        verdict = str(ans.get("verdict") or "")
        kp_id = str(ans.get("kp_id") or "") or None
        hint_level = int(ans.get("hint_level") or 0)
        retry = bool(ans.get("retry"))
        plan_id = bank_to_plan_id.get(item_ref, item_ref)

        if verdict == "revealed":
            revealed_plan_ids.add(plan_id)
            continue
        if verdict != "correct":
            continue

        parent_id = variant_parents.get(plan_id)
        if parent_id and parent_id in revealed_plan_ids:
            src = "post_solution_transfer_correct"
        elif hint_level == 0 and not retry:
            src = "clean_correct"
        else:
            src = "hinted_correct"

        res = award_xp(
            repository,
            source=src,
            space_id=space_id,
            kp_id=kp_id,
            metadata={"lesson_id": lesson_id, "item_ref": item_ref},
            now=now_dt,
        )
        total_awarded += int(res["awarded_xp"])
        breakdown.append(res)

    # 3. Record valid study session & update streaks/freeze cards
    streak_info = record_valid_study_session(
        repository,
        space_id=space_id,
        study_minutes=round(max(0, active_ms) / 60_000, 1),
        completed_lesson=True,
        now=now_dt,
    )

    # 4. Unlock deterministic achievements, stickers, and story chapters
    unlocked = evaluate_milestones(
        repository,
        tutor_id=tutor_id,
        current_lesson_id=lesson_id,
        now=now_dt,
    )

    return {
        "already_awarded": False,
        "xp_awarded": total_awarded,
        "breakdown": breakdown,
        "streak": streak_info,
        "newly_unlocked": unlocked,
    }


def get_rewards_state(
    repository: SQLiteRepository,
    *,
    course_id: str | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Return authoritative backend rewards state, respecting theme band & sprint mode."""
    now_dt = _ensure_utc(now)
    catalog = get_rewards_catalog()
    exp = resolve_course_experience(repository, course_id)
    state = _sync_streak_state(repository, now=now_dt, space_id=course_id)
    meta = _load_meta(repository)

    raw_toggle = state["gamification_enabled"]
    gamification_enabled = bool(exp["gamification_default"]) if raw_toggle is None else bool(raw_toggle)
    sprint_hidden = bool(exp["sprint_mode"])
    gamification_visible = gamification_enabled and not sprint_hidden

    week_key = _iso_week_key(local_day(now_dt))
    valid_days_by_week = meta.get("valid_days_by_week") or {}
    weekly_valid_days = list(valid_days_by_week.get(week_key) or [])

    level_info = compute_level(int(state["total_xp"]), catalog)
    streak_rules = catalog.levels.streak_rules
    recovery_hours = int(streak_rules.get("recovery_window_hours", 48))
    recovery_required = int(streak_rules.get("recovery_required_valid_sessions", 2))

    can_recover = False
    recovery_deadline: str | None = None
    if state["streak_broken_at"]:
        broken_dt = datetime.fromisoformat(state["streak_broken_at"])
        if broken_dt.tzinfo is None:
            broken_dt = broken_dt.replace(tzinfo=timezone.utc)
        deadline_dt = broken_dt + timedelta(hours=recovery_hours)
        if now_dt <= deadline_dt:
            can_recover = True
            recovery_deadline = deadline_dt.isoformat()

    show_streak_breaks = bool(exp["show_streak_breaks"]) and gamification_visible
    weekly_goal_only = exp["theme_band"] == "primary"

    return {
        "total_xp": int(state["total_xp"]),
        "level": level_info["level"],
        "level_info": level_info,
        "daily_streak": int(state["daily_streak"]),
        "weekly_streak": int(state["weekly_streak"]),
        "freeze_cards": int(state["freeze_cards"]),
        "max_freeze_cards": int(streak_rules.get("max_freeze_cards", 2)),
        "last_study_date": state["last_study_date"],
        "streak_broken_at": state["streak_broken_at"] if show_streak_breaks else None,
        "can_recover_streak": can_recover,
        "recovery_sessions": int(state["recovery_sessions"]),
        "recovery_required_sessions": recovery_required,
        "recovery_deadline": recovery_deadline,
        "weekly_goal_days": int(state["weekly_goal_days"]),
        "weekly_days_completed": len(weekly_valid_days),
        "weekly_valid_dates": weekly_valid_days,
        "weekly_goal_reached": len(weekly_valid_days) >= int(state["weekly_goal_days"]),
        "theme_band": exp["theme_band"],
        "weekly_goal_only": weekly_goal_only,
        "show_streak_breaks": show_streak_breaks,
        "gamification_enabled": gamification_enabled,
        "sprint_mode_hidden": sprint_hidden,
        "gamification_visible": gamification_visible,
        "deterministic_only": True,
        "updated_at": state["updated_at"],
    }


def update_rewards_settings(
    repository: SQLiteRepository,
    *,
    weekly_goal_days: int | None = None,
    gamification_enabled: bool | None = None,
    actor_role: str = "owner",
    course_id: str | None = None,
) -> dict[str, Any]:
    """Update weekly goal target or gamification toggle with transparent change logging."""
    if weekly_goal_days is not None and not (1 <= int(weekly_goal_days) <= 7):
        raise CodedValueError("invalid_weekly_goal", "Weekly goal days must be between 1 and 7.")

    now_iso = utcnow().isoformat()
    exp = resolve_course_experience(repository, course_id)

    with repository.connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        state = _ensure_rewards_row(conn, default_weekly_goal=int(exp["weekly_goal_days_default"]), now_iso=now_iso)
        new_goal = int(weekly_goal_days) if weekly_goal_days is not None else int(state["weekly_goal_days"])
        new_toggle = (
            int(bool(gamification_enabled))
            if gamification_enabled is not None
            else state["gamification_enabled"]
        )

        changes: list[tuple[str, Any, Any]] = []
        if weekly_goal_days is not None and new_goal != int(state["weekly_goal_days"]):
            changes.append(("weekly_goal_days", int(state["weekly_goal_days"]), new_goal))
        if gamification_enabled is not None and new_toggle != state["gamification_enabled"]:
            old_bool = None if state["gamification_enabled"] is None else bool(state["gamification_enabled"])
            changes.append(("gamification_enabled", old_bool, bool(gamification_enabled)))

        conn.execute(
            """UPDATE rewards_state
               SET weekly_goal_days = ?, gamification_enabled = ?, updated_at = ?
               WHERE id = 1""",
            (new_goal, new_toggle, now_iso),
        )
        for key, old_val, new_val in changes:
            conn.execute(
                """INSERT INTO settings_change_log
                   (id, actor_role, setting_key, old_value_json, new_value_json, created_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (
                    str(uuid4()),
                    actor_role,
                    key,
                    json.dumps(old_val, ensure_ascii=False),
                    json.dumps(new_val, ensure_ascii=False),
                    now_iso,
                ),
            )

    return get_rewards_state(repository, course_id=course_id)


def get_rewards_collection(
    repository: SQLiteRepository,
    *,
    tutor_id: str | None = None,
    course_id: str | None = None,
) -> dict[str, Any]:
    """Return full deterministic sticker book, achievements, story chapters, and focus growth."""
    catalog = get_rewards_catalog()
    evaluate_milestones(repository, tutor_id=tutor_id)
    global_metrics, per_tutor = _collect_metrics(repository)
    state = get_rewards_state(repository, course_id=course_id)

    with repository.connection() as conn:
        owned_stickers = {
            row["sticker_id"]: dict(row)
            for row in conn.execute("SELECT * FROM stickers_owned").fetchall()
        }
        unlocked_ach = {
            row["achievement_id"]: row["unlocked_at"]
            for row in conn.execute("SELECT * FROM achievements_unlocked").fetchall()
        }
        chapters_rows = conn.execute(
            "SELECT tutor_id, chapter_no, unlocked_at FROM story_chapters_unlocked ORDER BY tutor_id, chapter_no",
        ).fetchall()

    achievements_view = [
        {
            "id": ach.id,
            "category": ach.category,
            "title": ach.title,
            "description": ach.description,
            "icon": ach.icon,
            "unlocked": ach.id in unlocked_ach,
            "unlocked_at": unlocked_ach.get(ach.id),
            "metric": ach.condition.metric,
            "current": global_metrics.get(ach.condition.metric, 0),
            "threshold": ach.condition.threshold,
        }
        for ach in catalog.achievements.achievements
    ]

    stickers_by_tutor: dict[str, list[dict[str, Any]]] = {}
    for tid, entries in catalog.stickers.tutors.items():
        if tutor_id and tid != tutor_id:
            continue
        t_stats = per_tutor.get(tid, {})
        stickers_by_tutor[tid] = [
            {
                "id": s.id,
                "tutor_id": tid,
                "slot": s.slot,
                "title": s.title,
                "caption": s.caption,
                "motif": s.motif,
                "unlocked": s.id in owned_stickers,
                "unlocked_at": owned_stickers[s.id]["unlocked_at"] if s.id in owned_stickers else None,
                "metric": s.unlock.metric,
                "current": t_stats.get(s.unlock.metric, 0) if s.unlock.tutor_scoped else global_metrics.get(s.unlock.metric, 0),
                "threshold": s.unlock.threshold,
            }
            for s in entries
        ]

    story_chapters: list[dict[str, Any]] = [
        {
            "tutor_id": row["tutor_id"],
            "chapter_no": int(row["chapter_no"]),
            "unlocked_at": row["unlocked_at"],
        }
        for row in chapters_rows
        if not tutor_id or row["tutor_id"] == tutor_id
    ]

    return {
        "deterministic_only": True,
        "gamification_visible": state["gamification_visible"],
        "sprint_mode_hidden": state["sprint_mode_hidden"],
        "level_info": state["level_info"],
        "achievements": achievements_view,
        "stickers": stickers_by_tutor,
        "story_chapters": story_chapters,
        "focus_growth": _focus_growth_progress(repository, tutor_id=tutor_id),
    }


def detect_fresh_start(
    repository: SQLiteRepository,
    *,
    on_date: date | None = None,
    course_id: str | None = None,
) -> dict[str, Any]:
    """Detect Fresh Start cards (Monday, 1st of month, Sep 1 / Mar 1) and non-collectible seasonal badges."""
    target = on_date or local_today()
    catalog = get_rewards_catalog()
    profile = repository.get_learner_profile() or {}
    birthday_md = str(profile.get("birthday_md") or "").strip()

    exam_dates: set[str] = set()
    with repository.connection() as conn:
        if course_id:
            rows = conn.execute(
                "SELECT enrollment_json FROM course_enrollment WHERE space_id = ?",
                (course_id,),
            ).fetchall()
        else:
            rows = conn.execute("SELECT enrollment_json FROM course_enrollment").fetchall()
    for row in rows:
        enr = json.loads(row["enrollment_json"] or "{}")
        if isinstance(enr.get("exam_date"), str) and enr["exam_date"]:
            exam_dates.add(enr["exam_date"][:10])

    fresh_start_cards: list[dict[str, Any]] = []
    seasonal_cards: list[dict[str, Any]] = []

    for event in catalog.festivals.calendar_events:
        trig = event.trigger
        cal = trig.get("calendar")
        matched = False

        if cal == "weekday":
            matched = target.isoweekday() == int(trig.get("weekday", 1))
        elif cal == "month_day":
            matched = target.day == int(trig.get("day", 1))
        elif cal == "gregorian":
            base = date(target.year, int(trig["month"]), int(trig["day"]))
            window = int(trig.get("window_days", 0))
            matched = 0 <= (target - base).days <= window
        elif cal == "gregorian_multi":
            window = int(trig.get("window_days", 0))
            dates_list = list(trig.get("dates") or [])
            # Always include Mar 1 & Sep 1 semester milestones alongside configured dates
            if "03-01" not in dates_list:
                dates_list.append("03-01")
            if "09-01" not in dates_list:
                dates_list.append("09-01")
            for md in dates_list:
                m_str, d_str = str(md).split("-")
                base = date(target.year, int(m_str), int(d_str))
                if 0 <= (target - base).days <= window:
                    matched = True
                    break
        elif cal == "profile_birthday_md":
            matched = bool(birthday_md) and birthday_md == target.strftime("%m-%d")
        elif cal == "course_exam_date":
            matched = target.isoformat() in exam_dates

        if not matched:
            continue

        card = {
            "id": event.id,
            "kind": event.kind,
            "name": event.name,
            "ui_badge": event.ui_badge,
            "ambient_effect": event.ambient_effect,
            "prompt_context_hint": event.prompt_context_hint,
            "collectible": False,
            "grants_xp": False,
        }
        if event.kind == "fresh_start":
            fresh_start_cards.append(card)
        else:
            seasonal_cards.append(card)

    return {
        "date": target.isoformat(),
        "is_fresh_start": bool(fresh_start_cards),
        "cards": fresh_start_cards,
        "festivals": seasonal_cards,
        "collectible": False,
        "grants_xp": False,
    }


def create_time_capsule(
    repository: SQLiteRepository,
    *,
    message: str,
    unlock_date: str,
    space_id: str | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Create a letter to future self stored in time_capsules."""
    clean_message = message.strip()
    if not clean_message or len(clean_message) > 2000:
        raise CodedValueError("invalid_time_capsule", "Time capsule message must be 1 to 2000 characters.")
    try:
        parsed_unlock = date.fromisoformat(unlock_date.strip())
    except ValueError as exc:
        raise CodedValueError("invalid_unlock_date", "Unlock date must be YYYY-MM-DD.") from exc

    if space_id is not None:
        with repository.connection() as conn:
            if conn.execute("SELECT 1 FROM study_spaces WHERE id = ?", (space_id,)).fetchone() is None:
                raise ResourceNotFoundError("Course not found", code="course_not_found")

    capsule_id = str(uuid4())
    now_dt = _ensure_utc(now)
    created_at = now_dt.isoformat()
    with repository.connection() as conn:
        conn.execute(
            """INSERT INTO time_capsules (id, space_id, message, unlock_date, opened_at, created_at)
               VALUES (?, ?, ?, ?, NULL, ?)""",
            (capsule_id, space_id, clean_message, parsed_unlock.isoformat(), created_at),
        )
    is_unlocked = parsed_unlock <= local_day(now_dt)
    return {
        "id": capsule_id,
        "space_id": space_id,
        "unlock_date": parsed_unlock.isoformat(),
        "is_unlocked": is_unlocked,
        "message": clean_message if is_unlocked else None,
        "opened_at": None,
        "created_at": created_at,
    }


def list_time_capsules(
    repository: SQLiteRepository,
    *,
    space_id: str | None = None,
    today: date | None = None,
    open_unlocked: bool = False,
) -> list[dict[str, Any]]:
    """List time capsules; hides sealed message text until unlock_date is reached."""
    today_date = today or local_today()
    today_iso = today_date.isoformat()
    now_iso = utcnow().isoformat()

    with repository.connection() as conn:
        if space_id is not None:
            rows = conn.execute(
                "SELECT * FROM time_capsules WHERE space_id = ? ORDER BY unlock_date ASC, created_at DESC",
                (space_id,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM time_capsules ORDER BY unlock_date ASC, created_at DESC",
            ).fetchall()
        results: list[dict[str, Any]] = []
        for row in rows:
            is_unlocked = str(row["unlock_date"]) <= today_iso
            opened_at = row["opened_at"]
            if is_unlocked and open_unlocked and opened_at is None:
                opened_at = now_iso
                conn.execute(
                    "UPDATE time_capsules SET opened_at = ? WHERE id = ?",
                    (opened_at, row["id"]),
                )
            results.append({
                "id": row["id"],
                "space_id": row["space_id"],
                "unlock_date": row["unlock_date"],
                "is_unlocked": is_unlocked,
                "message": row["message"] if is_unlocked else None,
                "opened_at": opened_at,
                "created_at": row["created_at"],
            })
    return results
