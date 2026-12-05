from __future__ import annotations

import asyncio
from typing import Annotated, Any, Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

from app.analysis.documents import extract_slides_from_pages
from app.api.deps import ServiceContainer, get_container, require_owner
from app.api.routes.lessons import LessonView, _lesson, _view
from app.core.errors import ResourceNotFoundError
from app.teaching.slide_decks import (
    SlideDeckError,
    analyze_slide_deck,
    build_slide_block_spec,
    export_deck_pptx,
    generate_teaching_deck,
    ingest_uploaded_deck,
    prepare_deck_lesson,
    sync_material_slide_deck,
)

router = APIRouter(dependencies=[Depends(require_owner)])
Container = Annotated[ServiceContainer, Depends(get_container)]


class StrictRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class GenerateDeckRequest(StrictRequest):
    title: str | None = Field(default=None, max_length=160)
    kp_ids: list[str] | None = Field(default=None, max_length=12)
    plan_item_id: str | None = Field(default=None, max_length=128)
    target_slides: int = Field(default=8, ge=5, le=12)


class AnalyzeDeckRequest(StrictRequest):
    background: bool = False


class OpenDeckLessonRequest(StrictRequest):
    auto_analyze: bool = True


class AttachLessonDeckRequest(StrictRequest):
    deck_id: str | None = Field(default=None, max_length=128)
    slide_no: int = Field(default=1, ge=1, le=500)


class SlidePageView(BaseModel):
    slide_no: int
    title: str
    layout_kind: str
    slide_spec: dict[str, Any]
    slide_block_spec: dict[str, Any]
    speaker_notes: str = ""
    ai_script: dict[str, Any] = Field(default_factory=dict)
    kp_ids: list[str] = Field(default_factory=list)
    check_item_ids: list[str] = Field(default_factory=list)
    source_ref: dict[str, Any] = Field(default_factory=dict)
    image_url: str | None = None


class SlideDeckSummaryView(BaseModel):
    id: str
    course_id: str
    material_id: str | None = None
    origin: Literal["uploaded", "generated"]
    title: str
    status: Literal["pending", "analyzing", "ready", "failed"]
    slide_count: int
    kp_ids: list[str] = Field(default_factory=list)
    summary: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None
    created_at: str
    updated_at: str


class SlideDeckDetailView(SlideDeckSummaryView):
    slides: list[SlidePageView] = Field(default_factory=list)


class OpenDeckLessonResponse(BaseModel):
    plan_item_id: str
    lesson: LessonView


def _summary_view(row: dict[str, Any]) -> SlideDeckSummaryView:
    return SlideDeckSummaryView(
        id=str(row["id"]),
        course_id=str(row["space_id"]),
        material_id=row.get("material_id"),
        origin=row["origin"],
        title=str(row["title"]),
        status=row["status"],
        slide_count=int(row.get("slide_count") or 0),
        kp_ids=list(row.get("kp_ids") or ()),
        summary=dict(row.get("summary") or {}),
        error=row.get("error"),
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
    )


def _detail_view(deck: dict[str, Any]) -> SlideDeckDetailView:
    summary = _summary_view(deck)
    slide_views: list[SlidePageView] = []
    for slide in deck.get("slides") or ():
        block_spec = build_slide_block_spec(deck, slide)
        mat_id = block_spec.get("material_id")
        page_no = block_spec.get("page_no")
        image_url = (
            f"/api/v2/materials/{mat_id}/pages/{page_no}/image"
            if mat_id and page_no and block_spec.get("has_image")
            else None
        )
        slide_views.append(
            SlidePageView(
                slide_no=int(slide["slide_no"]),
                title=str(slide["title"]),
                layout_kind=str(slide["layout_kind"]),
                slide_spec=dict(slide.get("slide_spec") or {}),
                slide_block_spec=block_spec,
                speaker_notes=str(slide.get("speaker_notes") or ""),
                ai_script=dict(slide.get("ai_script") or {}),
                kp_ids=list(slide.get("kp_ids") or ()),
                check_item_ids=list(slide.get("check_item_ids") or ()),
                source_ref=dict(slide.get("source_ref") or {}),
                image_url=image_url,
            )
        )
    return SlideDeckDetailView(**summary.model_dump(), slides=slide_views)


def _sync_unregistered_slide_materials(container: ServiceContainer, course_id: str) -> None:
    course_data = container.analysis.data
    course_data.course(course_id)
    materials = course_data.material_rows(course_id)
    existing_mat_ids = {
        row.get("material_id")
        for row in container.repository.list_slide_decks(course_id)
        if row.get("material_id")
    }
    for mat in materials:
        mat_id = str(mat["id"])
        if mat_id in existing_mat_ids:
            continue
        is_slide_mat = mat.get("role") == "slides" or str(mat.get("filename") or "").lower().endswith(".pptx")
        if not is_slide_mat:
            continue
        saved_meta = course_data.slides_meta(course_id, mat_id)
        if saved_meta:
            sync_material_slide_deck(course_data, mat, saved_meta)
            continue
        pages = course_data.pages(course_id, mat_id)
        if pages:
            derived = extract_slides_from_pages(pages)
            sync_material_slide_deck(course_data, mat, derived)


async def _read_deck_upload(request: Request, container: ServiceContainer) -> tuple[str, bytes, str | None, bool]:
    if not request.headers.get("content-type", "").lower().startswith("multipart/form-data"):
        raise HTTPException(
            415,
            detail={"code": "multipart_required", "message": "Use multipart/form-data to upload a slide deck."},
        )
    file_limit = container.settings.max_document_size_bytes
    total_limit = file_limit + 128 * 1024
    too_large = False

    async def bounded_stream():
        size = 0
        nonlocal too_large
        async for chunk in request.stream():
            size += len(chunk)
            if size > total_limit:
                too_large = True
                raise MultiPartException("Slide deck upload exceeds size limit.")
            yield chunk

    try:
        form = await MultiPartParser(
            request.headers, bounded_stream(), max_files=1, max_fields=3, max_part_size=32 * 1024,
        ).parse()
    except (MultiPartException, ValueError) as exc:
        raise HTTPException(
            413 if too_large else 400,
            detail={
                "code": "upload_too_large" if too_large else "upload_invalid",
                "message": "Slide upload exceeds limits or is malformed.",
            },
        ) from exc

    try:
        file_obj = form.get("file")
        if not isinstance(file_obj, UploadFile):
            files_list = form.getlist("files")
            file_obj = files_list[0] if files_list and isinstance(files_list[0], UploadFile) else None
        if not isinstance(file_obj, UploadFile):
            raise HTTPException(
                400,
                detail={"code": "deck_file_required", "message": "Select a .pptx or .pdf file to upload."},
            )
        filename = file_obj.filename or ""
        data = await file_obj.read(file_limit + 1)
        if len(data) > file_limit:
            raise HTTPException(
                413,
                detail={"code": "material_too_large", "message": "Slide deck exceeds the configured size limit."},
            )
        raw_title = form.get("title")
        title = raw_title.strip()[:160] if isinstance(raw_title, str) and raw_title.strip() else None
        raw_auto = form.get("auto_analyze")
        auto_analyze = str(raw_auto).lower() in {"1", "true", "yes"} if isinstance(raw_auto, str) else False
        return filename, data, title, auto_analyze
    finally:
        await form.close()


@router.get("/courses/{course_id}/decks")
async def list_course_decks(course_id: str, container: Container) -> list[SlideDeckSummaryView]:
    await asyncio.to_thread(_sync_unregistered_slide_materials, container, course_id)
    rows = await asyncio.to_thread(container.repository.list_slide_decks, course_id)
    return [_summary_view(row) for row in rows]


@router.post(
    "/courses/{course_id}/decks/upload",
    status_code=201,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "multipart/form-data": {
                    "schema": {
                        "type": "object",
                        "required": ["file"],
                        "properties": {
                            "file": {"type": "string", "format": "binary"},
                            "title": {"type": "string"},
                            "auto_analyze": {"type": "string"},
                        },
                    }
                }
            },
        }
    },
)
async def upload_course_deck(course_id: str, request: Request, container: Container) -> SlideDeckDetailView:
    filename, data, title, auto_analyze = await _read_deck_upload(request, container)
    try:
        deck = await ingest_uploaded_deck(
            container,
            course_id,
            filename=filename,
            data=data,
            title=title,
        )
        if auto_analyze:
            deck = await analyze_slide_deck(
                container.repository,
                container.gateway,
                container.analysis.data,
                course_id,
                str(deck["id"]),
            )
    except SlideDeckError as exc:
        status_code = 404 if exc.code == "deck_not_found" else 400
        raise HTTPException(status_code, detail={"code": exc.code, "message": exc.message}) from exc
    return _detail_view(deck)


@router.post("/courses/{course_id}/decks/generate", status_code=201)
async def generate_course_deck(
    course_id: str,
    payload: GenerateDeckRequest,
    container: Container,
) -> SlideDeckDetailView:
    try:
        deck = await generate_teaching_deck(
            container.repository,
            container.gateway,
            container.analysis.data,
            course_id,
            title=payload.title,
            kp_ids=payload.kp_ids,
            plan_item_id=payload.plan_item_id,
            target_slides=payload.target_slides,
        )
    except SlideDeckError as exc:
        status_code = 404 if exc.code in {"course_not_found", "plan_item_not_found"} else 400
        raise HTTPException(status_code, detail={"code": exc.code, "message": exc.message}) from exc
    return _detail_view(deck)


@router.get("/courses/{course_id}/decks/{deck_id}")
async def get_course_deck(course_id: str, deck_id: str, container: Container) -> SlideDeckDetailView:
    await asyncio.to_thread(container.analysis.data.course, course_id)
    deck = await asyncio.to_thread(container.repository.get_slide_deck, course_id, deck_id)
    if deck is None:
        raise ResourceNotFoundError("Slide deck not found", code="deck_not_found")
    return _detail_view(deck)


@router.post("/courses/{course_id}/decks/{deck_id}/analyze")
async def analyze_course_deck(
    course_id: str,
    deck_id: str,
    payload: AnalyzeDeckRequest,
    container: Container,
) -> SlideDeckDetailView:
    await asyncio.to_thread(container.analysis.data.course, course_id)
    existing = await asyncio.to_thread(container.repository.get_slide_deck, course_id, deck_id)
    if existing is None:
        raise ResourceNotFoundError("Slide deck not found", code="deck_not_found")
    if payload.background:
        await asyncio.to_thread(
            container.repository.update_slide_deck_status,
            course_id,
            deck_id,
            status="analyzing",
            error=None,
        )
        await container.jobs.submit("deck_analyze", space_id=course_id, payload={"deck_id": deck_id})
        queued = await asyncio.to_thread(container.repository.get_slide_deck, course_id, deck_id)
        return _detail_view(queued or existing)
    try:
        analyzed = await analyze_slide_deck(
            container.repository,
            container.gateway,
            container.analysis.data,
            course_id,
            deck_id,
        )
    except SlideDeckError as exc:
        raise HTTPException(400, detail={"code": exc.code, "message": exc.message}) from exc
    return _detail_view(analyzed)


@router.delete("/courses/{course_id}/decks/{deck_id}", status_code=204)
async def delete_course_deck(course_id: str, deck_id: str, container: Container) -> Response:
    await asyncio.to_thread(container.analysis.data.course, course_id)
    removed = await asyncio.to_thread(container.repository.delete_slide_deck, course_id, deck_id)
    if not removed:
        raise ResourceNotFoundError("Slide deck not found", code="deck_not_found")
    return Response(status_code=204)


@router.get(
    "/courses/{course_id}/decks/{deck_id}/export.pptx",
    responses={
        200: {
            "content": {
                "application/vnd.openxmlformats-officedocument.presentationml.presentation": {
                    "schema": {"type": "string", "format": "binary"}
                }
            }
        }
    },
)
async def export_course_deck_pptx(course_id: str, deck_id: str, container: Container) -> Response:
    await asyncio.to_thread(container.analysis.data.course, course_id)
    deck = await asyncio.to_thread(container.repository.get_slide_deck, course_id, deck_id)
    if deck is None:
        raise ResourceNotFoundError("Slide deck not found", code="deck_not_found")
    binary = await asyncio.to_thread(export_deck_pptx, deck)
    safe_name = quote(f"{deck['title'][:60] or 'slides'}.pptx")
    return Response(
        content=binary,
        media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{safe_name}",
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post("/courses/{course_id}/decks/{deck_id}/lesson")
async def open_course_deck_lesson(
    course_id: str,
    deck_id: str,
    payload: OpenDeckLessonRequest,
    container: Container,
) -> OpenDeckLessonResponse:
    await asyncio.to_thread(container.analysis.data.course, course_id)
    try:
        plan_item_id, lesson = await prepare_deck_lesson(
            container,
            course_id,
            deck_id,
            auto_analyze=payload.auto_analyze,
        )
    except SlideDeckError as exc:
        status_code = 404 if exc.code == "deck_not_found" else 400
        raise HTTPException(status_code, detail={"code": exc.code, "message": exc.message}) from exc
    view = await asyncio.to_thread(_view, container, course_id, lesson)
    return OpenDeckLessonResponse(plan_item_id=plan_item_id, lesson=view)


@router.post("/lessons/{lesson_id}/deck")
async def attach_deck_to_live_lesson(
    lesson_id: str,
    payload: AttachLessonDeckRequest,
    container: Container,
) -> LessonView:
    space_id, _ = await asyncio.to_thread(_lesson, container, lesson_id)
    try:
        updated = await asyncio.to_thread(
            container.repository.attach_deck_to_lesson,
            space_id,
            lesson_id,
            payload.deck_id,
            slide_no=payload.slide_no,
        )
    except RuntimeError as exc:
        raise HTTPException(
            409,
            detail={"code": "lesson_ended", "message": "Classroom has already ended."},
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            404,
            detail={"code": "deck_not_found", "message": str(exc)},
        ) from exc
    if updated is None:
        raise ResourceNotFoundError("Classroom not found", code="lesson_not_found")
    return await asyncio.to_thread(_view, container, space_id, updated)
