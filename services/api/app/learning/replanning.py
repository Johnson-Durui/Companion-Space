from __future__ import annotations

import asyncio
import json
import threading
from datetime import date

from app.core.days import day_span
from app.learning.mastery import initial_mastery_probability
from app.learning.planner import PlanningPoint, build_plan, persist_plan, stabilize_plan
from app.learning.profiles import EnrollmentSettings, SchoolExam, effective_target_date
from app.learning.sprint_plan import SPRINT_DAYS


_REFRESH = threading.Lock()


def _state_of_course(repository, course_id: str, today: date) -> dict:
    """What a plan needs to know about the course besides its topics."""
    day = (course_id, *day_span(today))
    with repository.connection() as conn:
        practice = {row["kp_id"] for row in conn.execute(
            """SELECT DISTINCT kp_id FROM item_bank WHERE space_id = ? AND purpose IN ('practice', 'check')
               AND verify_status = 'verified' AND reserved = 0""", (course_id,),
        )}
        reserved_paper = conn.execute(
            "SELECT 1 FROM exam_papers WHERE space_id = ? AND reserved_for_mock = 1 LIMIT 1", (course_id,),
        ).fetchone()
        mistakes = {row["kp_id"]: row["n"] for row in conn.execute(
            """SELECT c.kp_id, COUNT(*) AS n FROM review_cards c
               WHERE c.space_id = ? AND c.kind = 'item' AND c.state != 'archived' AND c.kp_id IS NOT NULL AND (
                   SELECT e.verdict FROM evidence e WHERE e.space_id = c.space_id AND e.item_ref = c.item_ref
                     AND json_extract(e.detail_json, '$.unjudged') IS NULL ORDER BY e.created_at DESC LIMIT 1
               ) IN ('incorrect', 'dont_know', 'revealed') GROUP BY c.kp_id""", (course_id,),
        )}
        done_today = conn.execute(
            """SELECT (SELECT COUNT(*) FROM lessons
                       WHERE space_id = ? AND status = 'done' AND ended_at >= ? AND ended_at < ?)
                    + (SELECT COUNT(DISTINCT r.id) FROM practice_runs r JOIN practice_answers a ON a.run_id = r.id
                       WHERE r.space_id = ? AND r.submitted_at >= ? AND r.submitted_at < ? AND a.verdict != 'skipped')""",
            (*day, *day),
        ).fetchone()[0]
    return {"has_practice": practice, "has_mock": reserved_paper is not None, "mistakes": mistakes, "done_today": done_today}


def make_plan(
    repository, course_id: str, settings: EnrollmentSettings, points: list[dict], *, today: date,
    highlighted: set[str], hints_mapping: str, previous: dict | None, single_lesson: bool = False,
) -> dict:
    """Compute a plan, with everything the page needs to explain it, without saving it."""
    target_date, target_name, is_school_target = effective_target_date(settings, today)
    result = build_plan(
        [PlanningPoint(
            id=point["id"], name=point["name"], kind=point["kind"], difficulty=point["difficulty"],
            order=point["ord"], prerequisites=tuple(point["prerequisite_ids"]), weight=point["weight"],
            probability=point["p"], assumed=bool(point["assumed"]), status=point["status"],
            highlighted=point["id"] in highlighted,
        ) for point in points],
        today=today, exam_date=target_date, weekly_days=settings.weekly_days, session_minutes=settings.session_minutes,
        single_lesson=single_lesson, previous=previous, **_state_of_course(repository, course_id, today),
    )
    result["params"] = {
        "today": today.isoformat(),
        "exam_date": settings.exam_date.isoformat() if settings.exam_date else None,
        "effective_target_date": target_date.isoformat() if target_date else None,
        "effective_target_name": target_name,
        "is_school_exam_target": is_school_target,
        "final_review_only": bool(result.get("final_review_only", False)),
        "single_lesson": bool(result.get("single_lesson", False)),
        "hints_mapping": hints_mapping,
        "highlighted_kp_ids": sorted(highlighted),
        "deferred_weight": result.get("deferred_weight"),
        "over_capacity": result.get("over_capacity"),
        "capacity_minutes": result.get("capacity_minutes"),
        **({"sprint": result["sprint"]} if "sprint" in result else {}),
    }
    return result if "sprint" in result or result.get("single_lesson") else stabilize_plan(result, previous)


def _rebuild(repository, course_id: str, *, today: date, reason: str) -> dict | None:
    enrollment = repository.get_course_enrollment(course_id)
    if enrollment is None:
        return None
    settings = EnrollmentSettings.model_validate({
        key: value for key, value in enrollment.items() if key in EnrollmentSettings.model_fields
    })
    points = repository.learning_points(course_id)
    for point in points:
        if point["p"] is None:
            probability = initial_mastery_probability(
                settings.self_level, hard_unit=point["unit_id"] in settings.hard_units,
            )
            repository.save_mastery(course_id, point["id"], probability=probability, inferred=False)
            point.update(p=probability, status="unseen", inferred=0, evidence_count=0)
    previous = repository.current_plan(course_id)
    previous_params = previous.get("params", {}) if previous else {}
    result = make_plan(
        repository, course_id, settings, points, today=today, previous=previous,
        highlighted=set(previous_params.get("highlighted_kp_ids", ())) & {point["id"] for point in points},
        hints_mapping=previous_params.get("hints_mapping", "unused" if not settings.teacher_hints.strip() else "unavailable"),
    )
    return persist_plan(repository, course_id, result, reason=reason)


async def rebuild_course_plan(repository, gateway, course_id: str, *, today: date, reason: str) -> dict | None:
    """Rebuild a course plan from durable mastery after a lesson or schedule update."""
    return await asyncio.to_thread(_rebuild, repository, course_id, today=today, reason=reason)


def refresh_plan(repository, course_id: str, *, today: date) -> bool:
    """In the last days before an exam, plan every day anew with what has really been done."""
    enrollment = repository.get_course_enrollment(course_id)
    if enrollment is None:
        return False
    settings = EnrollmentSettings.model_validate({
        key: value for key, value in enrollment.items() if key in EnrollmentSettings.model_fields
    })
    target_date, *_ = effective_target_date(settings, today)
    if target_date is None or not 0 <= (target_date - today).days <= SPRINT_DAYS:
        return False
    with _REFRESH:  # the pages ask at the same time
        with repository.connection() as conn:
            row = conn.execute(
                "SELECT params_json FROM study_plans WHERE space_id = ? AND status = 'active' ORDER BY version DESC LIMIT 1",
                (course_id,),
            ).fetchone()
        params = json.loads(row["params_json"] or "{}") if row else None
        if params is None or params.get("single_lesson") or str(params.get("today") or "") >= today.isoformat():
            return False
        return _rebuild(repository, course_id, today=today, reason="last_days") is not None


async def reschedule_course_plan(
    repository,
    gateway,
    course_id: str,
    *,
    today: date,
    exam_date: date | None = None,
    update_exam_date: bool = False,
    school_exams: list[SchoolExam] | None = None,
) -> tuple[dict, dict] | None:
    """Update exam/school-exam dates on enrollment and immediately rebuild the course plan."""
    current = repository.get_course_enrollment(course_id)
    if current is None:
        return None
    cleaned = {key: value for key, value in current.items() if key in EnrollmentSettings.model_fields}
    if update_exam_date:
        cleaned["exam_date"] = exam_date
    if school_exams is not None:
        cleaned["school_exams"] = [exam.model_dump(mode="json") for exam in school_exams]
    validated = EnrollmentSettings.model_validate(cleaned)
    updated_enrollment = repository.upsert_course_enrollment(course_id, validated.model_dump(mode="json"))
    if updated_enrollment is None:
        return None
    plan = await rebuild_course_plan(repository, gateway, course_id, today=today, reason="schedule_changed")
    return updated_enrollment, plan or {"items": [], "deferred": [], "version": 0}
