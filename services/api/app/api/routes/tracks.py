from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends

from app.api.deps import require_roles
from app.core.errors import ResourceNotFoundError
from app.tracks import (
    TrackDetailResponse,
    TrackListResponse,
    get_track,
    list_tracks,
    to_track_detail,
    to_track_summary,
)

require_track_viewer = require_roles("owner", "parent_ro")
router = APIRouter(prefix="/tracks", dependencies=[Depends(require_track_viewer)])


@router.get("", response_model=TrackListResponse)
async def get_tracks() -> TrackListResponse:
    packs = await asyncio.to_thread(list_tracks)
    return TrackListResponse(tracks=[to_track_summary(pack) for pack in packs])


@router.get("/{track_id}", response_model=TrackDetailResponse)
async def get_track_detail(track_id: str) -> TrackDetailResponse:
    pack = await asyncio.to_thread(get_track, track_id)
    if pack is None:
        raise ResourceNotFoundError("Track is unavailable.", code="track_not_found")
    return await asyncio.to_thread(to_track_detail, pack)
