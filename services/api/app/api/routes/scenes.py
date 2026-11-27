"""G8 camera opt-in consent and G9 offline scene pack API routes."""

from __future__ import annotations

import asyncio
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import ServiceContainer, SessionPrincipal, get_container, require_owner, require_roles
from app.scenes.camera import (
    CameraConsentState,
    CameraConsentUpdate,
    get_camera_consent,
    update_camera_consent,
)
from app.scenes.catalog import (
    SceneCatalogListResponse,
    ScenePackDetail,
    SceneUsageRecord,
    SceneUse,
    ThemeBand,
    get_scene_catalog,
    record_scene_usage,
)

router = APIRouter(tags=["scenes"])
Container = Annotated[ServiceContainer, Depends(get_container)]
Owner = Annotated[str, Depends(require_owner)]
Viewer = Annotated[SessionPrincipal, Depends(require_roles("owner", "parent_ro"))]


class SceneUsageCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    placement: SceneUse
    space_id: str | None = Field(default=None, max_length=128)


@router.get("/focus/camera-consent", response_model=CameraConsentState)
async def read_camera_consent(
    response: Response,
    container: Container,
    _: Viewer,
) -> CameraConsentState:
    response.headers["Cache-Control"] = "no-store"
    return await asyncio.to_thread(get_camera_consent, container.repository)


@router.put("/focus/camera-consent", response_model=CameraConsentState)
async def write_camera_consent(
    payload: CameraConsentUpdate,
    response: Response,
    container: Container,
    _: Owner,
) -> CameraConsentState:
    response.headers["Cache-Control"] = "no-store"
    return await asyncio.to_thread(update_camera_consent, container.repository, payload)


@router.get("/scenes", response_model=SceneCatalogListResponse)
async def list_scene_packs(
    container: Container,
    _: Viewer,
    use: SceneUse | None = Query(default=None),
    theme_band: ThemeBand | None = Query(default=None),
) -> SceneCatalogListResponse:
    catalog = get_scene_catalog(container.settings.storage_root)
    return await asyncio.to_thread(catalog.list_scenes, use=use, theme_band=theme_band)


@router.post("/scenes/rescan", response_model=SceneCatalogListResponse)
async def rescan_scene_packs(
    container: Container,
    _: Owner,
) -> SceneCatalogListResponse:
    catalog = get_scene_catalog(container.settings.storage_root)
    scenes, rejected = await asyncio.to_thread(catalog.rescan)
    return SceneCatalogListResponse(scenes=scenes, rejected=rejected)


@router.get("/scenes/{scene_id}", response_model=ScenePackDetail)
async def get_scene_pack(
    scene_id: str,
    container: Container,
    _: Viewer,
) -> ScenePackDetail:
    catalog = get_scene_catalog(container.settings.storage_root)
    return await asyncio.to_thread(catalog.get_scene, scene_id)


@router.get("/scenes/{scene_id}/media")
async def stream_scene_media(
    scene_id: str,
    container: Container,
    _: Viewer,
) -> FileResponse:
    catalog = get_scene_catalog(container.settings.storage_root)
    media_path, media_mime = await asyncio.to_thread(catalog.resolve_media, scene_id)
    return FileResponse(media_path, media_type=media_mime, headers={"Cache-Control": "private, max-age=3600"})


@router.post("/scenes/{scene_id}/usage", response_model=SceneUsageRecord, status_code=201)
async def log_scene_usage(
    scene_id: str,
    payload: SceneUsageCreateRequest,
    container: Container,
    _: Owner,
) -> SceneUsageRecord:
    catalog = get_scene_catalog(container.settings.storage_root)
    await asyncio.to_thread(catalog.get_scene, scene_id)
    return await asyncio.to_thread(
        record_scene_usage,
        container.repository,
        scene_id=scene_id,
        placement=payload.placement,
        space_id=payload.space_id,
    )
