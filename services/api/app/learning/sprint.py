from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict

from app.learning.profiles import EnrollmentSettings, effective_target_date

SPRINT_WINDOW_DAYS = 30
FINAL_REVIEW_ONLY_DAYS = 3
FULL_PAPER_MIN_DAYS = 4
FULL_PAPER_MAX_DAYS = 14
DEFAULT_RECITE_TARGET = 10


class SprintChecklistItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    order: int
    kind: Literal["due_review", "mistake_redo", "timed_practice", "short_lesson"]
    mode: str
    target_route: str
    count: int
    est_minutes: int
    available: bool
    requires_reserved_paper: bool = False
    has_reserved_paper: bool = False
    kp_id: str | None = None
    kp_name: str | None = None
    plan_item_id: str | None = None


class RecitationProgress(BaseModel):
    model_config = ConfigDict(extra="forbid")

    today_recited_count: int
    recite_target: int
    total_flashcards: int
    completed: bool


class SprintChecklistResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    course_id: str
    eligible: bool
    sprint_mode: bool
    exam_date: str | None
    effective_target_date: str | None
    effective_target_name: str | None
    is_school_exam_target: bool
    days_left: int | None
    final_review_only: bool
    exam_eve_checklist: bool
    hide_gamification: bool
    items: list[SprintChecklistItem]
    recitation: RecitationProgress


def is_sprint_eligible(exam_date: date | None, today: date | None = None) -> bool:
    """Return True when an exam date falls within the 30-day sprint window."""
    if exam_date is None:
        return False
    ref_day = today or date.today()
    days_left = (exam_date - ref_day).days
    return 0 <= days_left <= SPRINT_WINDOW_DAYS


def is_final_review_window(exam_date: date | None, today: date | None = None) -> bool:
    """Return True during the final 3 days before exam when new lessons stop."""
    if exam_date is None:
        return False
    ref_day = today or date.today()
    days_left = (exam_date - ref_day).days
    return 0 <= days_left <= FINAL_REVIEW_ONLY_DAYS


def _is_full_paper_day(days_left: int | None) -> bool:
    if days_left is None:
        return False
    return FULL_PAPER_MIN_DAYS <= days_left <= FULL_PAPER_MAX_DAYS and ((FULL_PAPER_MAX_DAYS - days_left) % 2 == 0)


def _normalize_enrollment(enrollment: EnrollmentSettings | dict) -> EnrollmentSettings:
    if isinstance(enrollment, EnrollmentSettings):
        return enrollment
    filtered = {key: value for key, value in enrollment.items() if key in EnrollmentSettings.model_fields}
    return EnrollmentSettings.model_validate(filtered)


def build_sprint_checklist(
    repository,
    space_id: str,
    enrollment: EnrollmentSettings | dict,
    today: date | None = None,
) -> SprintChecklistResponse:
    """Build the deterministic G0.5 4-step sprint checklist from durable course state."""
    ref_day = today or date.today()
    settings = _normalize_enrollment(enrollment)
    target_date, target_name, is_school_target = effective_target_date(settings, ref_day)
    days_left = (target_date - ref_day).days if target_date is not None else None
    eligible = is_sprint_eligible(target_date, ref_day)
    final_review_only = is_final_review_window(target_date, ref_day)
    exam_eve = days_left is not None and 0 <= days_left <= 1

    due_cutoff = datetime(ref_day.year, ref_day.month, ref_day.day, 23, 59, 59, tzinfo=timezone.utc).isoformat()
    day_prefix = ref_day.isoformat()

    due_cards = repository.due_review_cards(space_id, due_at=due_cutoff, limit=200)
    mistake_cards = repository.mistake_cards(space_id, archived=False)
    due_count = len(due_cards)
    mistake_count = len(mistake_cards)

    with repository.connection() as conn:
        has_reserved_paper = bool(
            conn.execute(
                "SELECT 1 FROM exam_papers WHERE space_id = ? AND reserved_for_mock = 1 LIMIT 1",
                (space_id,),
            ).fetchone()
        )
        practice_item_count = int(
            conn.execute(
                """SELECT COUNT(*) AS n FROM item_bank
                   WHERE space_id = ? AND purpose IN ('practice', 'check')
                     AND verify_status = 'verified' AND reserved = 0""",
                (space_id,),
            ).fetchone()["n"]
        )
        total_flashcards = int(
            conn.execute(
                """SELECT COUNT(*) AS n FROM review_cards
                   WHERE space_id = ? AND state != 'archived'""",
                (space_id,),
            ).fetchone()["n"]
        )
        today_recited_count = int(
            conn.execute(
                """SELECT COUNT(*) AS n FROM review_cards
                   WHERE space_id = ? AND state != 'archived'
                     AND substr(updated_at, 1, 10) = ?
                     AND updated_at > created_at""",
                (space_id, day_prefix),
            ).fetchone()["n"]
        )
        next_plan_lesson = conn.execute(
            """SELECT p.id FROM plan_items p
               JOIN study_plans s ON s.id = p.plan_id AND s.space_id = p.space_id
               WHERE s.status = 'active' AND p.space_id = ? AND p.kind = 'lesson'
                 AND p.status IN ('active', 'todo')
               ORDER BY CASE p.status WHEN 'active' THEN 0 ELSE 1 END, p.ord, p.id
               LIMIT 1""",
            (space_id,),
        ).fetchone()

    points = repository.learning_points(space_id)
    unmastered = [
        point for point in points
        if not point.get("assumed") and point.get("status") != "mastered" and (point.get("p") or 0.0) < 0.85
    ]
    top_kp = (
        max(
            unmastered,
            key=lambda point: (
                float(point.get("weight") or 0.0) * (1.0 - float(point.get("p") or 0.0)),
                float(point.get("weight") or 0.0),
                -int(point.get("ord") or 0),
            ),
        )
        if unmastered
        else None
    )

    full_paper_day = _is_full_paper_day(days_left)
    practice_mode = "full_paper_practice" if full_paper_day else "focused_practice"
    practice_available = has_reserved_paper if full_paper_day else (practice_item_count > 0 or bool(unmastered))
    short_lesson_minutes = max(15, min(20, settings.session_minutes))
    short_lesson_available = (not final_review_only) and (top_kp is not None)

    items = [
        SprintChecklistItem(
            order=1,
            kind="due_review",
            mode="fsrs_due",
            target_route=f"/courses/{space_id}/review",
            count=due_count,
            est_minutes=max(5, min(20, due_count * 2)) if due_count else 5,
            available=due_count > 0,
        ),
        SprintChecklistItem(
            order=2,
            kind="mistake_redo",
            mode="mistake_cards",
            target_route=f"/courses/{space_id}/mistakes",
            count=mistake_count,
            est_minutes=max(10, min(25, mistake_count * 3)) if mistake_count else 10,
            available=mistake_count > 0,
        ),
        SprintChecklistItem(
            order=3,
            kind="timed_practice",
            mode=practice_mode,
            target_route=f"/courses/{space_id}/practice",
            count=1 if practice_available else 0,
            est_minutes=settings.session_minutes if full_paper_day else min(30, settings.session_minutes),
            available=practice_available,
            requires_reserved_paper=full_paper_day,
            has_reserved_paper=has_reserved_paper,
        ),
        SprintChecklistItem(
            order=4,
            kind="short_lesson",
            mode="paused_final_window" if final_review_only else "short_lesson",
            target_route=(
                f"/courses/{space_id}/plan"
                if next_plan_lesson is None
                else f"/courses/{space_id}/plan?item={next_plan_lesson['id']}"
            ),
            count=1 if short_lesson_available else 0,
            est_minutes=short_lesson_minutes,
            available=short_lesson_available,
            kp_id=top_kp["id"] if top_kp is not None else None,
            kp_name=top_kp["name"] if top_kp is not None else None,
            plan_item_id=next_plan_lesson["id"] if next_plan_lesson is not None else None,
        ),
    ]

    recite_target = min(DEFAULT_RECITE_TARGET, total_flashcards) if total_flashcards > 0 else DEFAULT_RECITE_TARGET
    recitation = RecitationProgress(
        today_recited_count=today_recited_count,
        recite_target=recite_target,
        total_flashcards=total_flashcards,
        completed=total_flashcards > 0 and today_recited_count >= recite_target,
    )

    return SprintChecklistResponse(
        course_id=space_id,
        eligible=eligible,
        sprint_mode=settings.sprint_mode,
        exam_date=settings.exam_date.isoformat() if settings.exam_date else None,
        effective_target_date=target_date.isoformat() if target_date else None,
        effective_target_name=target_name,
        is_school_exam_target=is_school_target,
        days_left=days_left,
        final_review_only=final_review_only,
        exam_eve_checklist=exam_eve,
        hide_gamification=bool(settings.sprint_mode),
        items=items,
        recitation=recitation,
    )
