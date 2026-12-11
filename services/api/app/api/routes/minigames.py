from __future__ import annotations

import asyncio
import json
from time import time_ns
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from app.api.deps import ServiceContainer, get_container, require_owner
from app.core.errors import ResourceNotFoundError
from app.teaching.minigames import (
    LessonMinigameLaunchRequest,
    MinigameEngine,
    MinigameGradeResult,
    MinigameLaunchRequest,
    MinigameRemixRequest,
    MinigameSessionView,
    MinigameSubmitRequest,
    MinigameTelemetryRequest,
    MinigameTelemetryResponse,
    list_lesson_minigame_views,
)

router = APIRouter()
Container = Annotated[ServiceContainer, Depends(get_container)]
Owner = Annotated[str, Depends(require_owner)]


def _append_minigame_board_block(
    container: ServiceContainer,
    space_id: str,
    lesson_id: str,
    view: MinigameSessionView,
) -> int | None:
    lesson = container.repository.get_lesson(space_id, lesson_id)
    if lesson is None or lesson.get("status") in {"done", "abandoned"}:
        return None
    board = dict(lesson.get("board") or {})
    block_id = f"mg_{view.id[-8:]}"
    if block_id in board:
        return int(lesson.get("seq", 0) or 0)
    content = json.dumps(view.public_spec, ensure_ascii=False)
    event_data = {
        "op": "add",
        "id": block_id,
        "type": "minigame",
        "title": view.public_spec.get("title") or view.kp_name,
        "content": content,
    }
    board[block_id] = dict(event_data)
    recorded = container.repository.append_lesson_events(
        space_id,
        lesson_id,
        gen=int(lesson.get("gen", 0) or 0),
        expected_seq=int(lesson.get("seq", 0) or 0),
        state=lesson.get("state") or {},
        board=board,
        status=lesson["status"],
        events=[{"type": "board", "data": event_data, "t_ms": time_ns() // 1_000_000}],
    )
    if not recorded:
        return None
    return int(recorded[-1]["seq"])


@router.post("/courses/{course_id}/minigames/launch")
async def launch_course_minigame(
    course_id: str,
    payload: MinigameLaunchRequest,
    container: Container,
    _: Owner,
) -> MinigameSessionView:
    engine = MinigameEngine(container.repository, container.gateway)
    view = await engine.launch(
        course_id,
        kp_id=payload.kp_id,
        mechanic=payload.mechanic,
        lesson_id=payload.lesson_id,
        deck_id=payload.deck_id,
        slide_no=payload.slide_no,
        slide_index=payload.slide_index,
        inspiration=payload.inspiration,
        archetype=payload.archetype,
        style_pack=payload.style_pack,
        difficulty_tier=payload.difficulty_tier,
    )
    if payload.lesson_id and payload.emit_to_board:
        seq = await asyncio.to_thread(
            _append_minigame_board_block, container, course_id, payload.lesson_id, view,
        )
        if seq is not None:
            view = view.model_copy(update={"board_event_seq": seq})
    return view


@router.post("/lessons/{lesson_id}/minigames/launch")
async def launch_lesson_minigame(
    lesson_id: str,
    payload: LessonMinigameLaunchRequest,
    container: Container,
    _: Owner,
) -> MinigameSessionView:
    space_id = await asyncio.to_thread(container.repository.lesson_course, lesson_id)
    if space_id is None:
        raise HTTPException(
            404,
            detail={"code": "lesson_not_found", "message": "Classroom not found."},
        )
    lesson = await asyncio.to_thread(container.repository.get_lesson, space_id, lesson_id)
    if lesson is None:
        raise HTTPException(
            404,
            detail={"code": "lesson_not_found", "message": "Classroom not found."},
        )
    if lesson.get("status") in {"done", "abandoned"}:
        raise HTTPException(
            409,
            detail={"code": "lesson_ended", "message": "Cannot launch a mini-game in an ended classroom."},
        )
    state = lesson.get("state") or {}
    deck_id = payload.deck_id or (state.get("deck_id") if isinstance(state.get("deck_id"), str) else None)
    slide_no = (
        payload.slide_no
        if payload.slide_no is not None
        else (
            payload.slide_index + 1
            if payload.slide_index is not None
            else (state.get("slide_no") if isinstance(state.get("slide_no"), int) else None)
        )
    )

    engine = MinigameEngine(container.repository, container.gateway)
    view = await engine.launch(
        space_id,
        kp_id=payload.kp_id,
        mechanic=payload.mechanic,
        lesson_id=lesson_id,
        deck_id=deck_id,
        slide_no=slide_no,
        inspiration=payload.inspiration,
        archetype=payload.archetype,
        style_pack=payload.style_pack,
        difficulty_tier=payload.difficulty_tier,
    )
    if payload.emit_to_board:
        seq = await asyncio.to_thread(
            _append_minigame_board_block, container, space_id, lesson_id, view,
        )
        if seq is not None:
            view = view.model_copy(update={"board_event_seq": seq})
    return view


@router.get("/lessons/{lesson_id}/minigames")
async def list_lesson_minigames_route(
    lesson_id: str,
    container: Container,
    _: Owner,
) -> list[MinigameSessionView]:
    space_id = await asyncio.to_thread(container.repository.lesson_course, lesson_id)
    if space_id is None:
        raise ResourceNotFoundError("Classroom not found", code="lesson_not_found")
    return await asyncio.to_thread(list_lesson_minigame_views, container.repository, space_id, lesson_id)


@router.get("/minigames/{game_id}")
async def get_minigame(
    game_id: str,
    container: Container,
    _: Owner,
) -> MinigameSessionView:
    engine = MinigameEngine(container.repository, container.gateway)
    return await asyncio.to_thread(engine.get_view, game_id)


@router.post("/minigames/{game_id}/submit")
async def submit_minigame(
    game_id: str,
    payload: MinigameSubmitRequest,
    container: Container,
    _: Owner,
) -> MinigameGradeResult:
    engine = MinigameEngine(container.repository, container.gateway)
    return await asyncio.to_thread(engine.submit, game_id, payload)


@router.post("/minigames/{game_id}/remix")
async def remix_minigame(
    game_id: str,
    payload: MinigameRemixRequest,
    container: Container,
    _: Owner,
) -> MinigameSessionView:
    engine = MinigameEngine(container.repository, container.gateway)
    view = await engine.remix(game_id, payload)
    if view.lesson_id and payload.emit_to_board:
        seq = await asyncio.to_thread(
            _append_minigame_board_block, container, view.course_id, view.lesson_id, view,
        )
        if seq is not None:
            view = view.model_copy(update={"board_event_seq": seq})
    return view


@router.post("/minigames/{game_id}/telemetry")
async def record_minigame_telemetry(
    game_id: str,
    payload: MinigameTelemetryRequest,
    container: Container,
    _: Owner,
) -> MinigameTelemetryResponse:
    engine = MinigameEngine(container.repository, container.gateway)
    return await asyncio.to_thread(engine.record_telemetry, game_id, payload)
