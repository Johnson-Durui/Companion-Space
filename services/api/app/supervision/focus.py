"""G3a focus aggregate persistence (G-I6), RFC 5545 calendar export, and Study Room Pomodoro CRUD."""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from typing import Any
from uuid import uuid4

from app.core.config import APP_ROOT
from app.core.errors import CodedValueError, ResourceNotFoundError
from app.repositories.mixins.common import utcnow
from app.services.repository import SQLiteRepository
from app.services.settings_store import get_setting
from app.services.tutor_catalog import TutorCatalog
from app.tracks.loader import get_track

VALID_FOCUS_STATES: frozenset[str] = frozenset({"present", "drifting", "away"})
VALID_FOCUS_SOURCES: frozenset[str] = frozenset({"visibility", "blur", "idle", "latency", "camera"})
VALID_INTENSITIES: frozenset[str] = frozenset({"quiet", "standard", "strict"})
VALID_STUDY_ROOM_MODES: frozenset[str] = frozenset({"pomodoro", "free_focus"})
VALID_STUDY_ROOM_STATUSES: frozenset[str] = frozenset({"active", "paused", "completed", "abandoned"})

_TIME_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")
_ICS_WEEKDAYS: dict[int, str] = {
    1: "MO",
    2: "TU",
    3: "WE",
    4: "TH",
    5: "FR",
    6: "SA",
    7: "SU",
}


@lru_cache(maxsize=4)
def _load_i18n() -> dict[str, str]:
    path = APP_ROOT / "services" / "api" / "app" / "i18n" / "zh-CN.json"
    return json.loads(path.read_text(encoding="utf-8-sig"))


def resolve_course_experience(
    repository: SQLiteRepository,
    space_id: str | None = None,
) -> dict[str, Any]:
    """Resolve generic UI/pacing parameters strictly from track data (zero hardcoded track IDs)."""
    track_id: str | None = None
    theme_band: str | None = None
    sprint_mode = False

    with repository.connection() as conn:
        if space_id:
            row = conn.execute(
                "SELECT track_id FROM study_spaces WHERE id = ?",
                (space_id,),
            ).fetchone()
            if row is not None and row["track_id"]:
                track_id = str(row["track_id"])
            enr = conn.execute(
                "SELECT enrollment_json FROM course_enrollment WHERE space_id = ?",
                (space_id,),
            ).fetchone()
            if enr is not None:
                data = json.loads(enr["enrollment_json"] or "{}")
                if not track_id and isinstance(data.get("track_id"), str) and data["track_id"]:
                    track_id = data["track_id"]
                sprint_mode = bool(data.get("sprint_mode"))
        else:
            for enr in conn.execute("SELECT enrollment_json FROM course_enrollment").fetchall():
                data = json.loads(enr["enrollment_json"] or "{}")
                if data.get("sprint_mode"):
                    sprint_mode = True
                    break

    profile = repository.get_learner_profile() or {}
    if not track_id and isinstance(profile.get("track_id"), str) and profile["track_id"]:
        track_id = profile["track_id"]
    if isinstance(profile.get("theme_band"), str) and profile["theme_band"] in {"primary", "teen", "adult"}:
        theme_band = profile["theme_band"]

    pack = get_track(track_id) if track_id else None
    if pack is not None:
        resolved_band = pack.theme_band
        ui = pack.ui_experience
        return {
            "track_id": pack.id,
            "theme_band": resolved_band,
            "micro_check_minutes": pack.micro_check_minutes,
            "pomodoro_work_minutes": ui.pomodoro_work_minutes if ui else (15 if resolved_band == "primary" else 25),
            "pomodoro_break_minutes": ui.pomodoro_break_minutes if ui else 5,
            "weekly_goal_days_default": ui.weekly_goal_days_default if ui else (5 if resolved_band == "primary" else 4),
            "gamification_default": ui.gamification_default if ui else (resolved_band != "adult"),
            "show_streak_breaks": ui.show_streak_breaks if ui else (resolved_band != "primary"),
            "sprint_mode": sprint_mode,
        }

    resolved_band = theme_band or ("primary" if profile.get("level") == "primary" else "teen")
    return {
        "track_id": track_id,
        "theme_band": resolved_band,
        "micro_check_minutes": 3 if resolved_band == "primary" else 4,
        "pomodoro_work_minutes": 15 if resolved_band == "primary" else 25,
        "pomodoro_break_minutes": 5,
        "weekly_goal_days_default": 5 if resolved_band == "primary" else 4,
        "gamification_default": resolved_band != "adult",
        "show_streak_breaks": resolved_band != "primary",
        "sprint_mode": sprint_mode,
    }


def _current_supervision_intensity(repository: SQLiteRepository) -> str:
    with repository.connection() as conn:
        row = conn.execute("SELECT supervision_intensity FROM parent_settings WHERE id = 1").fetchone()
    if row is not None and row["supervision_intensity"] in VALID_INTENSITIES:
        return str(row["supervision_intensity"])
    return "standard"


def get_lesson_focus(repository: SQLiteRepository, space_id: str, lesson_id: str) -> dict[str, Any]:
    """Read aggregated focus metrics for a lesson (G-I6: aggregates only, zero raw events)."""
    with repository.connection() as conn:
        row = conn.execute(
            """SELECT lesson_id, space_id, away_count, away_seconds, drift_count,
                      micro_checks_count, l1_count, l2_count, l3_count, l4_count,
                      intensity, updated_at
               FROM lesson_focus
               WHERE space_id = ? AND lesson_id = ?""",
            (space_id, lesson_id),
        ).fetchone()
    if row is not None:
        return dict(row)
    return {
        "lesson_id": lesson_id,
        "space_id": space_id,
        "away_count": 0,
        "away_seconds": 0,
        "drift_count": 0,
        "micro_checks_count": 0,
        "l1_count": 0,
        "l2_count": 0,
        "l3_count": 0,
        "l4_count": 0,
        "intensity": _current_supervision_intensity(repository),
        "updated_at": None,
    }


def record_focus_aggregate(
    repository: SQLiteRepository,
    space_id: str,
    lesson_id: str,
    *,
    away_count_delta: int = 0,
    away_seconds_delta: int = 0,
    drift_count_delta: int = 0,
    micro_checks_delta: int = 0,
    l1_delta: int = 0,
    l2_delta: int = 0,
    l3_delta: int = 0,
    l4_delta: int = 0,
    intensity: str | None = None,
) -> dict[str, Any]:
    """Atomically increment aggregated counters in lesson_focus (G-I6 compliant)."""
    deltas = (
        away_count_delta,
        away_seconds_delta,
        drift_count_delta,
        micro_checks_delta,
        l1_delta,
        l2_delta,
        l3_delta,
        l4_delta,
    )
    if any(not isinstance(v, int) or isinstance(v, bool) or v < 0 for v in deltas):
        raise CodedValueError("invalid_focus_delta", "Focus aggregate increments must be non-negative integers.")
    resolved_intensity = intensity if intensity in VALID_INTENSITIES else _current_supervision_intensity(repository)
    now_iso = utcnow().isoformat()

    with repository.connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            """INSERT INTO lesson_focus (
                   lesson_id, space_id, away_count, away_seconds, drift_count,
                   micro_checks_count, l1_count, l2_count, l3_count, l4_count,
                   intensity, updated_at
               ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(lesson_id) DO UPDATE SET
                   away_count = lesson_focus.away_count + excluded.away_count,
                   away_seconds = lesson_focus.away_seconds + excluded.away_seconds,
                   drift_count = lesson_focus.drift_count + excluded.drift_count,
                   micro_checks_count = lesson_focus.micro_checks_count + excluded.micro_checks_count,
                   l1_count = lesson_focus.l1_count + excluded.l1_count,
                   l2_count = lesson_focus.l2_count + excluded.l2_count,
                   l3_count = lesson_focus.l3_count + excluded.l3_count,
                   l4_count = lesson_focus.l4_count + excluded.l4_count,
                   intensity = excluded.intensity,
                   updated_at = excluded.updated_at""",
            (
                lesson_id,
                space_id,
                away_count_delta,
                away_seconds_delta,
                drift_count_delta,
                micro_checks_delta,
                l1_delta,
                l2_delta,
                l3_delta,
                l4_delta,
                resolved_intensity,
                now_iso,
            ),
        )
        row = conn.execute(
            """SELECT lesson_id, space_id, away_count, away_seconds, drift_count,
                      micro_checks_count, l1_count, l2_count, l3_count, l4_count,
                      intensity, updated_at
               FROM lesson_focus
               WHERE lesson_id = ?""",
            (lesson_id,),
        ).fetchone()
    return dict(row)


def _ics_escape(value: str) -> str:
    return (
        value.replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\r\n", "\\n")
        .replace("\n", "\\n")
        .replace("\r", "\\n")
    )


def _ics_fold(line: str) -> str:
    encoded = line.encode("utf-8")
    if len(encoded) <= 75:
        return line
    chunks: list[str] = []
    current = ""
    limit = 75
    for char in line:
        candidate = current + char
        if len(candidate.encode("utf-8")) > limit and current:
            chunks.append(current)
            current = " " + char
            limit = 75
        else:
            current = candidate
    if current:
        chunks.append(current)
    return "\r\n".join(chunks)


def generate_tutor_call_ics(
    repository: SQLiteRepository,
    course_id: str,
    *,
    preferred_time: str | None = None,
    now: datetime | None = None,
) -> str:
    """Generate an RFC 5545 .ics recurring tutor-call schedule for a course."""
    with repository.connection() as conn:
        space = conn.execute(
            "SELECT id, name, default_character_pack_id FROM study_spaces WHERE id = ?",
            (course_id,),
        ).fetchone()
        if space is None:
            raise ResourceNotFoundError("Course not found", code="course_not_found")
        enr = conn.execute(
            "SELECT enrollment_json FROM course_enrollment WHERE space_id = ?",
            (course_id,),
        ).fetchone()

    enrollment = json.loads(enr["enrollment_json"] or "{}") if enr is not None else {}
    raw_time = preferred_time or enrollment.get("preferred_time") or "19:30"
    if not isinstance(raw_time, str) or not _TIME_RE.match(raw_time.strip()):
        raise CodedValueError(
            "invalid_preferred_time",
            "Preferred time must use 24-hour HH:MM format.",
        )
    hour_str, minute_str = raw_time.strip().split(":")
    hour, minute = int(hour_str), int(minute_str)

    raw_days = enrollment.get("weekly_days")
    if isinstance(raw_days, list):
        weekly_days = sorted({int(d) for d in raw_days if isinstance(d, int) and 1 <= d <= 7})
    else:
        weekly_days = []
    if not weekly_days:
        weekly_days = [1, 2, 3, 4, 5, 6, 7]

    session_minutes = int(enrollment.get("session_minutes") or 30)
    session_minutes = max(5, min(240, session_minutes))

    tutor_id = space["default_character_pack_id"] or get_setting(repository, "default_character_id", None)
    tutor = TutorCatalog(repository).resolve_active_character(tutor_id)
    tutor_name = tutor.name if tutor is not None else "Companion Tutor"

    base_now = now or datetime.now(timezone.utc)
    if base_now.tzinfo is None:
        base_now = base_now.replace(tzinfo=timezone.utc)
    dtstamp = base_now.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

    # Find the next matching weekday on or after base_now's date
    start_dt = base_now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    for offset in range(8):
        candidate = start_dt + timedelta(days=offset)
        if candidate.isoweekday() in weekly_days and candidate >= base_now - timedelta(minutes=1):
            start_dt = candidate
            break
    dtstart = start_dt.strftime("%Y%m%dT%H%M%S")
    byday = ",".join(_ICS_WEEKDAYS[d] for d in weekly_days)

    messages = _load_i18n()
    summary = messages["ics_event_summary"].format(course=space["name"])
    description = messages["ics_event_description"].format(
        tutor=tutor_name,
        minutes=session_minutes,
    )

    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Companion Space//Tutor Schedule//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        "BEGIN:VEVENT",
        f"UID:tutor-call-{course_id}@companion-space.local",
        f"DTSTAMP:{dtstamp}",
        f"DTSTART:{dtstart}",
        f"DURATION:PT{session_minutes}M",
        f"RRULE:FREQ=WEEKLY;BYDAY={byday}",
        f"SUMMARY:{_ics_escape(summary)}",
        f"DESCRIPTION:{_ics_escape(description)}",
        "BEGIN:VALARM",
        "ACTION:DISPLAY",
        "TRIGGER:-PT5M",
        f"DESCRIPTION:{_ics_escape(summary)}",
        "END:VALARM",
        "END:VEVENT",
        "END:VCALENDAR",
    ]
    return "\r\n".join(_ics_fold(line) for line in lines) + "\r\n"


def default_pomodoro_config(
    repository: SQLiteRepository,
    space_id: str | None = None,
) -> dict[str, Any]:
    """Return Pomodoro work/break defaults (15/5 primary theme band, 25/5 otherwise)."""
    exp = resolve_course_experience(repository, space_id)
    return {
        "theme_band": exp["theme_band"],
        "work_minutes": int(exp["pomodoro_work_minutes"]),
        "break_minutes": int(exp["pomodoro_break_minutes"]),
        "grants_xp": False,
    }


def _normalize_tasks(raw_tasks: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    if not raw_tasks:
        return []
    normalized: list[dict[str, Any]] = []
    for idx, entry in enumerate(raw_tasks):
        if not isinstance(entry, dict):
            continue
        title = str(entry.get("title") or "").strip()
        if not title:
            continue
        normalized.append({
            "id": str(entry.get("id") or f"task-{idx + 1}"),
            "title": title[:200],
            "done": bool(entry.get("done", False)),
        })
    return normalized


def _decode_study_room_row(row: Any, *, break_minutes: int) -> dict[str, Any]:
    return {
        "id": row["id"],
        "space_id": row["space_id"],
        "tutor_id": row["tutor_id"],
        "mode": row["mode"],
        "planned_minutes": int(row["planned_minutes"]),
        "break_minutes": break_minutes,
        "completed_minutes": int(row["completed_minutes"]),
        "tasks": json.loads(row["tasks_json"] or "[]"),
        "goal_text": row["goal_text"],
        "report_text": row["report_text"],
        "status": row["status"],
        "started_at": row["started_at"],
        "ended_at": row["ended_at"],
        "xp_awarded": 0,
        "grants_xp": False,
    }


def create_study_room_session(
    repository: SQLiteRepository,
    *,
    space_id: str | None = None,
    tutor_id: str | None = None,
    mode: str = "pomodoro",
    planned_minutes: int | None = None,
    tasks: list[dict[str, Any]] | None = None,
    goal_text: str | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Start a Companion Study Room Pomodoro session (strictly 0 XP)."""
    if mode not in VALID_STUDY_ROOM_MODES:
        raise CodedValueError("invalid_study_room_mode", "Unsupported study room mode.")
    if space_id is not None:
        with repository.connection() as conn:
            exists = conn.execute("SELECT 1 FROM study_spaces WHERE id = ?", (space_id,)).fetchone()
        if exists is None:
            raise ResourceNotFoundError("Course not found", code="course_not_found")

    config = default_pomodoro_config(repository, space_id)
    minutes = int(planned_minutes) if planned_minutes is not None else config["work_minutes"]
    if minutes < 1 or minutes > 180:
        raise CodedValueError("invalid_planned_minutes", "Planned minutes must be between 1 and 180.")

    resolved_tutor = tutor_id or get_setting(repository, "default_character_id", None)
    session_id = str(uuid4())
    started_at = (now or utcnow()).isoformat()
    clean_tasks = _normalize_tasks(tasks)
    clean_goal = goal_text.strip()[:500] if isinstance(goal_text, str) and goal_text.strip() else None

    with repository.connection() as conn:
        conn.execute(
            """INSERT INTO study_room_sessions (
                   id, space_id, tutor_id, mode, planned_minutes, completed_minutes,
                   tasks_json, goal_text, report_text, status, started_at, ended_at
               ) VALUES (?, ?, ?, ?, ?, 0, ?, ?, NULL, 'active', ?, NULL)""",
            (
                session_id,
                space_id,
                resolved_tutor,
                mode,
                minutes,
                json.dumps(clean_tasks, ensure_ascii=False),
                clean_goal,
                started_at,
            ),
        )
        row = conn.execute("SELECT * FROM study_room_sessions WHERE id = ?", (session_id,)).fetchone()

    result = _decode_study_room_row(row, break_minutes=config["break_minutes"])
    result["stretch_break_recommended"] = False
    result["eye_break_recommended"] = False
    return result


def get_study_room_session(repository: SQLiteRepository, session_id: str) -> dict[str, Any] | None:
    with repository.connection() as conn:
        row = conn.execute("SELECT * FROM study_room_sessions WHERE id = ?", (session_id,)).fetchone()
    if row is None:
        return None
    config = default_pomodoro_config(repository, row["space_id"])
    return _decode_study_room_row(row, break_minutes=config["break_minutes"])


def list_study_room_sessions(
    repository: SQLiteRepository,
    *,
    space_id: str | None = None,
    status: str | None = None,
    limit: int = 50,
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if space_id is not None:
        clauses.append("space_id = ?")
        params.append(space_id)
    if status is not None:
        clauses.append("status = ?")
        params.append(status)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    params.append(max(1, min(200, int(limit))))
    with repository.connection() as conn:
        rows = conn.execute(
            f"SELECT * FROM study_room_sessions {where} ORDER BY started_at DESC LIMIT ?",
            params,
        ).fetchall()
    result: list[dict[str, Any]] = []
    for row in rows:
        config = default_pomodoro_config(repository, row["space_id"])
        result.append(_decode_study_room_row(row, break_minutes=config["break_minutes"]))
    return result


def update_study_room_session(
    repository: SQLiteRepository,
    session_id: str,
    *,
    status: str | None = None,
    completed_minutes: int | None = None,
    tasks: list[dict[str, Any]] | None = None,
    goal_text: str | None = None,
    report_text: str | None = None,
    stretch_break_done: bool | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Update or complete a Study Room Pomodoro session (strictly 0 XP on completion!)."""
    if status is not None and status not in VALID_STUDY_ROOM_STATUSES:
        raise CodedValueError("invalid_study_room_status", "Unsupported study room status.")
    if completed_minutes is not None and (completed_minutes < 0 or completed_minutes > 600):
        raise CodedValueError("invalid_completed_minutes", "Completed minutes out of range.")

    now_dt = now or utcnow()
    with repository.connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        existing = conn.execute(
            "SELECT * FROM study_room_sessions WHERE id = ?",
            (session_id,),
        ).fetchone()
        if existing is None:
            raise ResourceNotFoundError("Study room session not found", code="study_room_session_not_found")

        was_completed = existing["status"] == "completed"
        new_status = status or existing["status"]
        new_completed = (
            int(completed_minutes)
            if completed_minutes is not None
            else (int(existing["planned_minutes"]) if new_status == "completed" and existing["completed_minutes"] == 0 else int(existing["completed_minutes"]))
        )
        new_tasks_json = (
            json.dumps(_normalize_tasks(tasks), ensure_ascii=False)
            if tasks is not None
            else existing["tasks_json"]
        )
        new_goal = (
            goal_text.strip()[:500]
            if goal_text is not None
            else existing["goal_text"]
        )
        new_report = (
            report_text.strip()[:1000]
            if report_text is not None
            else existing["report_text"]
        )
        new_ended = existing["ended_at"]
        if new_status in {"completed", "abandoned"} and not new_ended:
            new_ended = now_dt.isoformat()

        conn.execute(
            """UPDATE study_room_sessions
               SET status = ?, completed_minutes = ?, tasks_json = ?,
                   goal_text = ?, report_text = ?, ended_at = ?
               WHERE id = ?""",
            (new_status, new_completed, new_tasks_json, new_goal, new_report, new_ended, session_id),
        )
        updated = conn.execute(
            "SELECT * FROM study_room_sessions WHERE id = ?",
            (session_id,),
        ).fetchone()
        parent_row = conn.execute(
            "SELECT rest_22_enabled, eye_40_enabled FROM parent_settings WHERE id = 1",
        ).fetchone()

    config = default_pomodoro_config(repository, updated["space_id"])
    result = _decode_study_room_row(updated, break_minutes=config["break_minutes"])
    eye_40_enabled = bool(parent_row["eye_40_enabled"]) if parent_row is not None else True
    rest_22_enabled = bool(parent_row["rest_22_enabled"]) if parent_row is not None else True

    is_newly_completed = new_status == "completed" and not was_completed
    result["stretch_break_recommended"] = new_status == "completed" and not bool(stretch_break_done)
    result["eye_break_recommended"] = new_status == "completed" and eye_40_enabled and not bool(stretch_break_done)
    result["stretch_break_done"] = bool(stretch_break_done)
    result["gentle_reminders"] = {
        "rest_22_enabled": rest_22_enabled,
        "eye_40_enabled": eye_40_enabled,
        "eye_rest_prompt": eye_40_enabled and new_completed >= 40,
        "sleep_prompt": rest_22_enabled and now_dt.hour >= 22,
    }

    if is_newly_completed:
        from app.supervision.rewards import record_study_room_completion

        completion_info = record_study_room_completion(
            repository,
            space_id=updated["space_id"],
            tutor_id=updated["tutor_id"],
            completed_minutes=new_completed,
            now=now_dt,
        )
        result["xp_awarded"] = 0
        result["focus_growth"] = completion_info["focus_growth"]
        result["newly_unlocked"] = completion_info["newly_unlocked"]
    return result
