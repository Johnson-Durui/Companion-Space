"""G3a & G3c supervision, Study Room, Rewards, Homework, Feedback Cards, Reports, and Parent Dashboard routes.

Role enforcement (G-I10):
- Every route explicitly declares either `require_owner` or `require_roles("owner", "parent_ro")`.
- All write endpoints require `owner`; read-only reporting endpoints allow `owner` and `parent_ro`.
- Zero PIN gates, zero age locks, zero G-I8 purchase/random endpoints.
"""

from __future__ import annotations

import asyncio
from datetime import date
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import ServiceContainer, SessionPrincipal, get_container, require_owner, require_roles
from app.supervision.focus import (
    create_study_room_session,
    default_pomodoro_config,
    generate_tutor_call_ics,
    list_study_room_sessions,
    update_study_room_session,
)
from app.supervision.reports import (
    add_parent_praise,
    assign_homework,
    generate_report,
    get_lesson_feedback_card,
    get_parent_overview,
    list_course_feedback_cards,
    list_homework,
    list_reports,
    list_settings_change_log,
    update_homework,
    update_parent_settings,
)
from app.supervision.rewards import (
    create_time_capsule,
    detect_fresh_start,
    get_rewards_collection,
    get_rewards_state,
    list_time_capsules,
    update_rewards_settings,
)

router = APIRouter()
Container = Annotated[ServiceContainer, Depends(get_container)]
Owner = Annotated[str, Depends(require_owner)]
OwnerOrParentRead = Annotated[SessionPrincipal, Depends(require_roles("owner", "parent_ro"))]


# ---------------------------------------------------------------------------
# Request Schemas
# ---------------------------------------------------------------------------


class StudyRoomTaskInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str | None = Field(default=None, max_length=64)
    title: str = Field(min_length=1, max_length=200)
    done: bool = False


class CreateStudyRoomRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    space_id: str | None = Field(default=None, max_length=128)
    tutor_id: str | None = Field(default=None, max_length=128)
    mode: Literal["pomodoro", "free_focus"] = "pomodoro"
    planned_minutes: int | None = Field(default=None, ge=1, le=180)
    tasks: list[StudyRoomTaskInput] = Field(default_factory=list, max_length=30)
    goal_text: str | None = Field(default=None, max_length=500)


class PatchStudyRoomRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["active", "paused", "completed", "abandoned"] | None = None
    completed_minutes: int | None = Field(default=None, ge=0, le=600)
    tasks: list[StudyRoomTaskInput] | None = Field(default=None, max_length=30)
    goal_text: str | None = Field(default=None, max_length=500)
    report_text: str | None = Field(default=None, max_length=1000)
    stretch_break_done: bool | None = None


class RewardsSettingsPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    weekly_goal_days: int | None = Field(default=None, ge=1, le=7)
    gamification_enabled: bool | None = None
    course_id: str | None = Field(default=None, max_length=128)


class TimeCapsuleCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    space_id: str | None = Field(default=None, max_length=128)
    message: str = Field(min_length=1, max_length=2000)
    unlock_date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")


class HomeworkCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=200)
    kind: Literal["items", "review_cards", "offline"] = "items"
    payload: dict[str, Any] = Field(default_factory=dict)
    due_at: str | None = Field(default=None, max_length=64)
    lesson_id: str | None = Field(default=None, max_length=128)


class HomeworkPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=200)
    status: Literal["assigned", "in_progress", "completed", "checked", "skipped"] | None = None
    payload: dict[str, Any] | None = None
    due_at: str | None = Field(default=None, max_length=64)


class ReportCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    period_kind: Literal["weekly", "stage_4w"] = "weekly"
    period_end: date | None = None


class ParentSettingsPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    supervision_intensity: Literal["quiet", "standard", "strict"] | None = None
    reward_pledge: str | None = Field(default=None, max_length=500)
    rest_22_enabled: bool | None = None
    eye_40_enabled: bool | None = None


class ParentPraiseCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(min_length=1, max_length=200)
    from_label: str = Field(default="parent", min_length=1, max_length=40)


# ---------------------------------------------------------------------------
# Companion Study Room (Pomodoro — strictly 0 XP)
# ---------------------------------------------------------------------------


@router.get("/study-room/sessions")
async def get_study_room_sessions(
    container: Container,
    _: Owner,
    space_id: str | None = None,
    status: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
) -> dict[str, Any]:
    sessions = await asyncio.to_thread(
        list_study_room_sessions, container.repository, space_id=space_id, status=status, limit=limit,
    )
    defaults = await asyncio.to_thread(default_pomodoro_config, container.repository, space_id)
    return {"sessions": sessions, "defaults": defaults}


@router.post("/study-room/sessions", status_code=201)
async def post_study_room_session(
    payload: CreateStudyRoomRequest,
    container: Container,
    _: Owner,
) -> dict[str, Any]:
    return await asyncio.to_thread(
        create_study_room_session,
        container.repository,
        space_id=payload.space_id,
        tutor_id=payload.tutor_id,
        mode=payload.mode,
        planned_minutes=payload.planned_minutes,
        tasks=[task.model_dump() for task in payload.tasks],
        goal_text=payload.goal_text,
    )


@router.patch("/study-room/sessions/{session_id}")
async def patch_study_room_session(
    session_id: str,
    payload: PatchStudyRoomRequest,
    container: Container,
    _: Owner,
) -> dict[str, Any]:
    return await asyncio.to_thread(
        update_study_room_session,
        container.repository,
        session_id,
        status=payload.status,
        completed_minutes=payload.completed_minutes,
        tasks=[task.model_dump() for task in payload.tasks] if payload.tasks is not None else None,
        goal_text=payload.goal_text,
        report_text=payload.report_text,
        stretch_break_done=payload.stretch_break_done,
    )


# ---------------------------------------------------------------------------
# Tutor Call Schedule (.ics RFC 5545 export)
# ---------------------------------------------------------------------------


@router.get("/courses/{course_id}/calendar.ics")
async def export_course_calendar_ics(
    course_id: str,
    container: Container,
    _: OwnerOrParentRead,
    preferred_time: str | None = Query(default=None),
) -> Response:
    ics_content = await asyncio.to_thread(
        generate_tutor_call_ics,
        container.repository,
        course_id,
        preferred_time=preferred_time,
    )
    return Response(
        content=ics_content,
        media_type="text/calendar; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="tutor-schedule-{course_id}.ics"',
            "Cache-Control": "private, no-store",
        },
    )


# ---------------------------------------------------------------------------
# Rewards, Collection, Fresh Start, and Time Capsules (G-I8 deterministic)
# ---------------------------------------------------------------------------


@router.get("/rewards/state")
async def read_rewards_state(
    container: Container,
    _: OwnerOrParentRead,
    course_id: str | None = None,
) -> dict[str, Any]:
    return await asyncio.to_thread(get_rewards_state, container.repository, course_id=course_id)


@router.patch("/rewards/settings")
async def patch_rewards_settings(
    payload: RewardsSettingsPatch,
    container: Container,
    _: Owner,
) -> dict[str, Any]:
    return await asyncio.to_thread(
        update_rewards_settings,
        container.repository,
        weekly_goal_days=payload.weekly_goal_days,
        gamification_enabled=payload.gamification_enabled,
        actor_role="owner",
        course_id=payload.course_id,
    )


@router.get("/rewards/collection")
async def read_rewards_collection(
    container: Container,
    _: OwnerOrParentRead,
    tutor_id: str | None = None,
    course_id: str | None = None,
) -> dict[str, Any]:
    return await asyncio.to_thread(
        get_rewards_collection,
        container.repository,
        tutor_id=tutor_id,
        course_id=course_id,
    )


@router.post("/rewards/time-capsules", status_code=201)
async def post_time_capsule(
    payload: TimeCapsuleCreate,
    container: Container,
    _: Owner,
) -> dict[str, Any]:
    return await asyncio.to_thread(
        create_time_capsule,
        container.repository,
        message=payload.message,
        unlock_date=payload.unlock_date,
        space_id=payload.space_id,
    )


@router.get("/rewards/time-capsules")
async def get_time_capsules(
    container: Container,
    _: Owner,
    space_id: str | None = None,
    open_unlocked: bool = False,
) -> dict[str, Any]:
    capsules = await asyncio.to_thread(
        list_time_capsules,
        container.repository,
        space_id=space_id,
        open_unlocked=open_unlocked,
    )
    return {"capsules": capsules}


@router.get("/rewards/fresh-start")
async def get_fresh_start_cards(
    container: Container,
    _: OwnerOrParentRead,
    on_date: date | None = None,
    course_id: str | None = None,
) -> dict[str, Any]:
    return await asyncio.to_thread(
        detect_fresh_start,
        container.repository,
        on_date=on_date,
        course_id=course_id,
    )


# ---------------------------------------------------------------------------
# Homework Assignments Loop
# ---------------------------------------------------------------------------


@router.get("/courses/{course_id}/homework")
async def get_course_homework(
    course_id: str,
    container: Container,
    _: OwnerOrParentRead,
    status: str | None = None,
) -> dict[str, Any]:
    items = await asyncio.to_thread(list_homework, container.repository, course_id, status=status)
    return {"homework": items}


@router.post("/courses/{course_id}/homework", status_code=201)
async def post_course_homework(
    course_id: str,
    payload: HomeworkCreate,
    container: Container,
    _: Owner,
) -> dict[str, Any]:
    return await asyncio.to_thread(
        assign_homework,
        container.repository,
        course_id,
        title=payload.title,
        kind=payload.kind,
        payload=payload.payload,
        due_at=payload.due_at,
        lesson_id=payload.lesson_id,
    )


@router.patch("/courses/{course_id}/homework/{homework_id}")
async def patch_course_homework(
    course_id: str,
    homework_id: str,
    payload: HomeworkPatch,
    container: Container,
    _: Owner,
) -> dict[str, Any]:
    return await asyncio.to_thread(
        update_homework,
        container.repository,
        course_id,
        homework_id,
        status=payload.status,
        payload=payload.payload,
        due_at=payload.due_at,
        title=payload.title,
    )


# ---------------------------------------------------------------------------
# Evening Lesson Feedback Cards & Weekly / 4-Week Stage Reports
# ---------------------------------------------------------------------------


@router.get("/courses/{course_id}/feedback-cards")
async def get_course_feedback_cards(
    course_id: str,
    container: Container,
    _: OwnerOrParentRead,
    limit: int = Query(default=30, ge=1, le=100),
) -> dict[str, Any]:
    cards = await asyncio.to_thread(list_course_feedback_cards, container.repository, course_id, limit=limit)
    return {"cards": cards}


@router.get("/lessons/{lesson_id}/feedback-card")
async def read_lesson_feedback_card(
    lesson_id: str,
    container: Container,
    _: OwnerOrParentRead,
) -> dict[str, Any]:
    return await asyncio.to_thread(get_lesson_feedback_card, container.repository, lesson_id)


@router.get("/courses/{course_id}/reports")
async def get_course_reports(
    course_id: str,
    container: Container,
    _: OwnerOrParentRead,
    period_kind: Literal["weekly", "stage_4w"] | None = None,
    limit: int = Query(default=20, ge=1, le=100),
) -> dict[str, Any]:
    reports = await asyncio.to_thread(
        list_reports, container.repository, course_id, period_kind=period_kind, limit=limit,
    )
    return {"reports": reports}


@router.post("/courses/{course_id}/reports", status_code=201)
async def post_course_report(
    course_id: str,
    payload: ReportCreate,
    container: Container,
    _: Owner,
) -> dict[str, Any]:
    return await asyncio.to_thread(
        generate_report,
        container.repository,
        course_id,
        period_kind=payload.period_kind,
        period_end=payload.period_end,
    )


# ---------------------------------------------------------------------------
# Parent Dashboard (Read-only for parent_ro; owner-only writes; NO PIN/age locks)
# ---------------------------------------------------------------------------


@router.get("/parent/overview")
async def read_parent_overview(
    container: Container,
    _: OwnerOrParentRead,
) -> dict[str, Any]:
    return await asyncio.to_thread(get_parent_overview, container.repository)


@router.patch("/parent/settings")
async def patch_parent_settings_route(
    payload: ParentSettingsPatch,
    container: Container,
    _: Owner,
) -> dict[str, Any]:
    return await asyncio.to_thread(
        update_parent_settings,
        container.repository,
        actor_role="owner",
        supervision_intensity=payload.supervision_intensity,
        reward_pledge=payload.reward_pledge,
        rest_22_enabled=payload.rest_22_enabled,
        eye_40_enabled=payload.eye_40_enabled,
    )


@router.post("/parent/praise", status_code=201)
async def post_parent_praise(
    payload: ParentPraiseCreate,
    container: Container,
    _: Owner,
) -> dict[str, Any]:
    return await asyncio.to_thread(
        add_parent_praise,
        container.repository,
        message=payload.message,
        from_label=payload.from_label,
        actor_role="owner",
    )


@router.get("/parent/change-log")
async def read_parent_change_log(
    container: Container,
    _: OwnerOrParentRead,
    limit: int = Query(default=50, ge=1, le=200),
) -> dict[str, Any]:
    entries = await asyncio.to_thread(list_settings_change_log, container.repository, limit=limit)
    return {"entries": entries}
