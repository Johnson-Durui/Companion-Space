"""G6 competition API routes: ghost race, AI sparring, challenges, LAN rooms, co-op goals."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import (
    GUEST_TOKEN_HEADER,
    ROLE_FORBIDDEN,
    ServiceContainer,
    SessionPrincipal,
    _bearer_token,
    _owner_token,
    _require_lan_guest_network,
    get_container,
    require_guest_room,
    require_owner,
)
from app.compete.ai_sparring import (
    AiSparringMatch,
    AiSparringPersona,
    AiWeeklyLeague,
    build_ai_weekly_league,
    simulate_ai_sparring,
)
from app.compete.challenges import (
    ChallengeExportResponse,
    ChallengeImportResponse,
    ChallengeSummary,
    ChallengeTimingEntry,
    export_challenge,
    import_challenge,
    list_challenges,
)
from app.compete.coop import (
    CoopGoalRecord,
    CoopGoalStatus,
    create_coop_goal,
    delete_coop_goal,
    increment_coop_goal,
    list_coop_goals,
)
from app.compete.ghost import (
    GhostReplay,
    GhostRunRecord,
    GhostTimelineEntry,
    build_ghost_replay,
    list_ghost_runs,
    record_ghost_run,
)
from app.compete.lan_room import (
    LanAnswerResult,
    LanJoinResponse,
    LanRoomClosed,
    LanRoomCreated,
    LanRoomState,
    get_room_manager,
)
from app.services.browser_session import require_cookie_csrf
from app.services.guest_tokens import GuestTokenError
from app.services.vault import OwnerTokenState

router = APIRouter(prefix="/compete", tags=["compete"])
Container = Annotated[ServiceContainer, Depends(get_container)]
Owner = Annotated[str, Depends(require_owner)]


class GhostRunCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    space_id: str = Field(min_length=1, max_length=128)
    item_set_key: str = Field(min_length=1, max_length=128)
    timeline: list[GhostTimelineEntry] = Field(min_length=1, max_length=100)
    total_ms: int | None = Field(default=None, ge=0)


class AiSparringMatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    space_id: str = Field(min_length=1, max_length=128)
    item_ids: list[str] = Field(min_length=1, max_length=50)
    persona: AiSparringPersona = "steady"
    seed: int | None = None


class ChallengeExportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    space_id: str = Field(min_length=1, max_length=128)
    item_ids: list[str] = Field(min_length=1, max_length=50)
    timeline: list[ChallengeTimingEntry] = Field(min_length=1, max_length=50)
    nickname: str | None = Field(default=None, max_length=32)


class ChallengeImportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    space_id: str | None = Field(default=None, max_length=128)
    payload: dict[str, Any] | str


class LanRoomCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    space_id: str = Field(min_length=1, max_length=128)
    title: str = Field(default="LAN Quiz Room", min_length=1, max_length=60)
    item_ids: list[str] | None = Field(default=None, max_length=30)
    max_items: int = Field(default=10, ge=1, le=30)
    ttl_seconds: float = Field(default=3600.0, gt=0, le=14_400.0)


class LanRoomJoinRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    join_code: str | None = Field(default=None, min_length=6, max_length=12)
    nickname: str = Field(default="", max_length=32)


class LanRoomAnswerRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    item_id: str = Field(min_length=1, max_length=128)
    answer: Any = None
    elapsed_ms: int = Field(default=0, ge=0, le=3_600_000)
    dont_know: bool = False
    nickname: str = Field(default="", max_length=32)


class CoopGoalCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    space_id: str | None = Field(default=None, max_length=128)
    title: str = Field(min_length=1, max_length=100)
    target_count: int = Field(ge=1, le=10_000)


class CoopGoalProgressRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    delta: int = Field(default=1, ge=1, le=500)


def require_lan_room_join(room_id_param: str = "room_id") -> Callable[..., SessionPrincipal]:
    """LAN-only guard for joining an open competition room via room token or join_code."""
    allowed = ("owner", f"guest:{room_id_param}")

    def _enforce_join(
        request: Request,
        authorization: str | None = Header(default=None),
        x_guest_token: str | None = Header(default=None, alias=GUEST_TOKEN_HEADER),
        container: ServiceContainer = Depends(get_container),
    ) -> SessionPrincipal:
        target_room = str(request.path_params.get(room_id_param, room_id_param)).strip()
        client_id = _require_lan_guest_network(request, container)

        owner_tok, from_cookie = _owner_token(request, authorization, container)
        if owner_tok:
            owner_state, session = container.vault.resolve_session(owner_tok)
            if owner_state is OwnerTokenState.valid and session is not None:
                if session.role != "owner":
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail={"code": "role_forbidden", "message": ROLE_FORBIDDEN},
                    )
                if from_cookie:
                    require_cookie_csrf(request, container.settings)
                return SessionPrincipal(
                    role="owner",
                    token=owner_tok,
                    session_id=session.id,
                    scope=client_id,
                    room_id=target_room,
                )

        guest_tok = x_guest_token or _bearer_token(authorization)
        if guest_tok:
            try:
                guest = container.guest_tokens.validate_token(
                    guest_tok,
                    room_id=target_room,
                    client_id=client_id,
                )
            except GuestTokenError as exc:
                raise HTTPException(
                    status_code=exc.status_code,
                    detail={"code": exc.code, "message": str(exc)},
                ) from None
            return SessionPrincipal(
                role=guest.role,
                token=guest_tok,
                session_id=guest.guest_id,
                scope=client_id,
                room_id=guest.room_id,
            )

        # Defer to join_code verification in the handler (strictly LAN-only, rate-limited).
        return SessionPrincipal(
            role=f"guest:{target_room}",
            token="",
            session_id=None,
            scope=client_id,
            room_id=target_room,
        )

    _enforce_join.allowed_roles = allowed  # type: ignore[attr-defined]
    _enforce_join.is_role_guard = True  # type: ignore[attr-defined]
    return _enforce_join


@router.get("/ghost-runs", response_model=list[GhostRunRecord])
async def get_ghost_runs(
    container: Container,
    _: Owner,
    space_id: str = Query(min_length=1, max_length=128),
    item_set_key: str | None = Query(default=None, max_length=128),
    limit: int = Query(default=50, ge=1, le=200),
) -> list[GhostRunRecord]:
    return await asyncio.to_thread(
        list_ghost_runs, container.repository, space_id=space_id, item_set_key=item_set_key, limit=limit,
    )


@router.post("/ghost-runs", response_model=GhostRunRecord, status_code=201)
async def create_ghost_run(
    payload: GhostRunCreateRequest,
    container: Container,
    _: Owner,
) -> GhostRunRecord:
    return await asyncio.to_thread(
        record_ghost_run,
        container.repository,
        space_id=payload.space_id,
        item_set_key=payload.item_set_key,
        timeline=payload.timeline,
        total_ms=payload.total_ms,
    )


@router.get("/ghost-runs/replay", response_model=GhostReplay)
async def get_ghost_replay(
    container: Container,
    _: Owner,
    space_id: str = Query(min_length=1, max_length=128),
    item_set_key: str = Query(min_length=1, max_length=128),
    mode: Literal["last_week", "personal_best", "selected"] = Query(default="last_week"),
    run_id: str | None = Query(default=None, max_length=128),
) -> GhostReplay:
    return await asyncio.to_thread(
        build_ghost_replay,
        container.repository,
        space_id=space_id,
        item_set_key=item_set_key,
        mode=mode,
        run_id=run_id,
    )


@router.post("/ai-sparring/match", response_model=AiSparringMatch)
async def create_ai_sparring_match(
    payload: AiSparringMatchRequest,
    container: Container,
    _: Owner,
) -> AiSparringMatch:
    return await asyncio.to_thread(
        simulate_ai_sparring,
        container.repository,
        space_id=payload.space_id,
        item_ids=payload.item_ids,
        persona=payload.persona,
        seed=payload.seed,
    )


@router.get("/ai-league", response_model=AiWeeklyLeague)
async def get_ai_weekly_league(
    container: Container,
    _: Owner,
    space_id: str = Query(min_length=1, max_length=128),
    primary_theme: bool = Query(default=False),
) -> AiWeeklyLeague:
    return await asyncio.to_thread(
        build_ai_weekly_league,
        container.repository,
        space_id=space_id,
        primary_theme=primary_theme,
    )


@router.get("/challenges", response_model=list[ChallengeSummary])
async def get_challenges(
    container: Container,
    _: Owner,
    space_id: str | None = Query(default=None, max_length=128),
    direction: Literal["exported", "imported"] | None = Query(default=None),
) -> list[ChallengeSummary]:
    return await asyncio.to_thread(
        list_challenges, container.repository, space_id=space_id, direction=direction,
    )


@router.post("/challenges/export", response_model=ChallengeExportResponse, status_code=201)
async def post_export_challenge(
    payload: ChallengeExportRequest,
    container: Container,
    _: Owner,
) -> ChallengeExportResponse:
    return await asyncio.to_thread(
        export_challenge,
        container.repository,
        space_id=payload.space_id,
        item_ids=payload.item_ids,
        timeline=payload.timeline,
        nickname=payload.nickname,
    )


@router.post("/challenges/import", response_model=ChallengeImportResponse, status_code=201)
async def post_import_challenge(
    payload: ChallengeImportRequest,
    container: Container,
    _: Owner,
) -> ChallengeImportResponse:
    return await asyncio.to_thread(
        import_challenge,
        container.repository,
        space_id=payload.space_id,
        payload=payload.payload,
    )


@router.post("/rooms", response_model=LanRoomCreated, status_code=201)
async def create_lan_room(
    payload: LanRoomCreateRequest,
    response: Response,
    container: Container,
    _: Owner,
) -> LanRoomCreated:
    response.headers["Cache-Control"] = "no-store"
    if not container.mobile_access.enabled:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "lan_access_disabled", "message": "Enable LAN mode before hosting a competition room."},
        )
    manager = get_room_manager(container.guest_tokens)
    return await asyncio.to_thread(
        manager.create_room,
        container.repository,
        space_id=payload.space_id,
        title=payload.title,
        item_ids=payload.item_ids,
        max_items=payload.max_items,
        ttl_seconds=payload.ttl_seconds,
    )


@router.post("/rooms/{room_id}/start", response_model=LanRoomState)
def start_lan_room(room_id: str, container: Container, _: Owner) -> LanRoomState:
    return get_room_manager(container.guest_tokens).start_room(room_id)


@router.post("/rooms/{room_id}/next", response_model=LanRoomState)
def advance_lan_room(room_id: str, container: Container, _: Owner) -> LanRoomState:
    return get_room_manager(container.guest_tokens).advance_room(room_id)


@router.post("/rooms/{room_id}/close", response_model=LanRoomClosed)
def close_lan_room(room_id: str, container: Container, _: Owner) -> LanRoomClosed:
    return get_room_manager(container.guest_tokens).close_room(room_id)


@router.post("/rooms/{room_id}/join", response_model=LanJoinResponse)
def join_lan_room(
    room_id: str,
    payload: LanRoomJoinRequest,
    response: Response,
    container: Container,
    principal: SessionPrincipal = Depends(require_lan_room_join("room_id")),
) -> LanJoinResponse:
    response.headers["Cache-Control"] = "no-store"
    manager = get_room_manager(container.guest_tokens)
    if principal.token:
        participant_id = principal.session_id or "host"
        return manager.register_participant(
            room_id=room_id,
            participant_id=participant_id,
            nickname=payload.nickname,
            guest_token=principal.token if principal.role.startswith("guest:") else "",
        )

    if not payload.join_code or not payload.join_code.strip():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "guest_token_required", "message": "Provide a valid room join code or guest token."},
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        guest_token, guest = container.guest_tokens.join_with_code(
            room_id,
            payload.join_code,
            nickname=payload.nickname,
            client_id=principal.scope or "default",
        )
    except GuestTokenError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": str(exc)},
        ) from None
    return manager.register_participant(
        room_id=room_id,
        participant_id=guest.guest_id,
        nickname=guest.nickname or payload.nickname,
        guest_token=guest_token,
    )


@router.get("/rooms/{room_id}/state", response_model=LanRoomState)
def get_lan_room_state(
    room_id: str,
    response: Response,
    container: Container,
    principal: SessionPrincipal = Depends(require_guest_room("room_id", allow_owner=True)),
) -> LanRoomState:
    response.headers["Cache-Control"] = "no-store"
    return get_room_manager(container.guest_tokens).get_state(
        room_id,
        viewer_participant_id=principal.session_id,
    )


@router.post("/rooms/{room_id}/answer", response_model=LanAnswerResult)
def submit_lan_room_answer(
    room_id: str,
    payload: LanRoomAnswerRequest,
    container: Container,
    principal: SessionPrincipal = Depends(require_guest_room("room_id", allow_owner=True)),
) -> LanAnswerResult:
    participant_id = principal.session_id or "host"
    return get_room_manager(container.guest_tokens).submit_answer(
        room_id=room_id,
        participant_id=participant_id,
        item_id=payload.item_id,
        answer=payload.answer,
        elapsed_ms=payload.elapsed_ms,
        dont_know=payload.dont_know,
        nickname=payload.nickname,
    )


@router.get("/coop-goals", response_model=list[CoopGoalRecord])
async def get_coop_goals(
    container: Container,
    _: Owner,
    space_id: str | None = Query(default=None, max_length=128),
    status_filter: CoopGoalStatus | None = Query(default=None, alias="status"),
) -> list[CoopGoalRecord]:
    return await asyncio.to_thread(
        list_coop_goals, container.repository, space_id=space_id, status=status_filter,
    )


@router.post("/coop-goals", response_model=CoopGoalRecord, status_code=201)
async def post_coop_goal(
    payload: CoopGoalCreateRequest,
    container: Container,
    _: Owner,
) -> CoopGoalRecord:
    return await asyncio.to_thread(
        create_coop_goal,
        container.repository,
        title=payload.title,
        target_count=payload.target_count,
        space_id=payload.space_id,
    )


@router.post("/coop-goals/{goal_id}/progress", response_model=CoopGoalRecord)
async def post_coop_goal_progress(
    goal_id: str,
    payload: CoopGoalProgressRequest,
    container: Container,
    _: Owner,
) -> CoopGoalRecord:
    return await asyncio.to_thread(
        increment_coop_goal, container.repository, goal_id=goal_id, delta=payload.delta,
    )


@router.delete("/coop-goals/{goal_id}", status_code=204)
async def remove_coop_goal(goal_id: str, container: Container, _: Owner) -> Response:
    await asyncio.to_thread(delete_coop_goal, container.repository, goal_id=goal_id)
    return Response(status_code=204)
