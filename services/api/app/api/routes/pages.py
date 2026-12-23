"""One page the learner does not understand: put it down, look at it, open a lesson on it."""

from __future__ import annotations

import asyncio
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

from app.analysis.course_data import PAGE_DESK_ID
from app.analysis.models import Course
from app.api.deps import ServiceContainer, get_container, require_owner

router = APIRouter(dependencies=[Depends(require_owner)])
Container = Annotated[ServiceContainer, Depends(get_container)]
PageNumber = Annotated[int, Path(ge=1, le=100_000)]
Share = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]


class StrictRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class PageText(StrictRequest):
    text: str = Field(min_length=1, max_length=60_000)


class PageLessonRequest(StrictRequest):
    question: str = Field(default="", max_length=600)
    passages: list[Annotated[int, Field(ge=1, le=40)]] = Field(default_factory=list, max_length=12)
    region: tuple[Share, Share, Share, Share] | None = None
    character_id: str | None = Field(default=None, max_length=128)

    @field_validator("region")
    @classmethod
    def _has_an_area(cls, region: tuple[float, float, float, float] | None):
        if region is not None and (region[2] - region[0] < 0.01 or region[3] - region[1] < 0.005):
            raise ValueError("Frame an area of the page.")
        return region


class PageSourceView(BaseModel):
    """A file on the desk."""

    material_id: str
    kind: Literal["pdf", "slides", "document", "image", "text"]
    title: str
    filename: str
    page_count: int


class SamplePageView(BaseModel):
    """A page that comes with the app."""

    name: str
    subject: str
    title: str


class PassageView(BaseModel):
    number: int
    text: str
    bbox: tuple[float, float, float, float] | None = None
    figure: bool = False


class PageView(BaseModel):
    source: PageSourceView
    page_no: int
    title: str
    passages: list[PassageView]
    has_picture: bool
    readable: bool = Field(description="False when only a model that can see pictures can read this page.")


class PageLessonView(BaseModel):
    id: str
    status: Literal["reading", "ready", "failed"]
    error: str | None = None
    title: str
    question: str
    marked: str
    material_id: str | None
    page_no: int
    source: PageSourceView | None
    lesson_id: str | None
    lesson_status: Literal["active", "paused", "done", "abandoned"] | None
    started: bool
    tutor_id: str | None
    recap: str | None
    # What the learner believed wrongly, in one sentence, when their own words showed it.
    believed: str | None
    created_at: str


class PageDeskView(BaseModel):
    course_id: str
    due_review_count: int
    lessons: list[PageLessonView]


async def _uploaded_file(request: Request, container: ServiceContainer) -> tuple[str, bytes]:
    if not request.headers.get("content-type", "").lower().startswith("multipart/form-data"):
        raise HTTPException(
            415, detail={"code": "multipart_required", "message": "Use multipart/form-data to send a page."},
        )
    limit = container.settings.max_document_size_bytes
    too_large = False

    async def bounded_stream():
        nonlocal too_large
        size = 0
        async for chunk in request.stream():
            size += len(chunk)
            if size > limit + 64 * 1024:
                too_large = True
                raise MultiPartException("The page exceeds the size limit.")
            yield chunk

    try:
        form = await MultiPartParser(
            request.headers, bounded_stream(), max_files=1, max_fields=1, max_part_size=8 * 1024,
        ).parse()
    except (MultiPartException, ValueError) as exc:
        raise HTTPException(
            413 if too_large else 400,
            detail={
                "code": "material_too_large" if too_large else "upload_invalid",
                "message": "The file is too large or arrived incomplete.",
            },
        ) from exc
    try:
        file = form.get("file")
        if not isinstance(file, UploadFile):
            raise HTTPException(400, detail={"code": "material_required", "message": "Choose a file."})
        return file.filename or "", await file.read(limit + 1)
    finally:
        await form.close()


@router.post(
    "/pages",
    status_code=201,
    openapi_extra={"requestBody": {"required": True, "content": {"multipart/form-data": {"schema": {
        "type": "object", "required": ["file"], "properties": {"file": {"type": "string", "format": "binary"}},
    }}}}},
)
async def put_page_down(request: Request, container: Container) -> PageSourceView:
    filename, data = await _uploaded_file(request, container)
    return PageSourceView(**await container.pages.take_in(filename, data))


@router.post("/pages/text", status_code=201)
async def paste_page(payload: PageText, container: Container) -> PageSourceView:
    return PageSourceView(**await container.pages.take_text(payload.text))


@router.get("/pages/samples")
def list_sample_pages(container: Container) -> list[SamplePageView]:
    """The pages that come with the app, for whoever has none at hand."""
    return [SamplePageView(**page) for page in container.pages.samples()]


@router.post("/pages/samples/{name}", status_code=201)
async def take_sample_page(name: str, container: Container) -> PageSourceView:
    return PageSourceView(**await container.pages.take_sample(name))


@router.get("/pages/{material_id}/{page_no}")
async def look_at_page(material_id: str, page_no: PageNumber, container: Container) -> PageView:
    source = await asyncio.to_thread(container.pages.source, material_id)
    page = await asyncio.to_thread(container.pages.page, material_id, page_no)
    return PageView(
        source=PageSourceView(**source),
        page_no=page.page_no,
        title=page.title,
        passages=[
            PassageView(number=number, text=passage.text, bbox=passage.bbox, figure=passage.figure)
            for number, passage in enumerate(page.passages, 1)
        ],
        has_picture=page.has_picture or not page.readable,
        readable=page.readable,
    )


@router.get("/pages/{material_id}/{page_no}/picture", response_class=FileResponse)
async def page_picture(
    material_id: str, page_no: PageNumber, container: Container,
    size: Annotated[Literal["small", "full"], Query()] = "full",
) -> FileResponse:
    path = await asyncio.to_thread(container.pages.picture, material_id, page_no, small=size == "small")
    return FileResponse(
        path, media_type="image/jpeg",
        headers={"Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff"},
    )


@router.post("/pages/{material_id}/{page_no}/lesson", status_code=201)
async def open_page_lesson(
    material_id: str, page_no: PageNumber, payload: PageLessonRequest, container: Container,
) -> PageLessonView:
    lesson = await container.pages.open_lesson(
        material_id, page_no, question=payload.question, passages=payload.passages, region=payload.region,
        character_id=payload.character_id,
    )
    return _view(lesson)


@router.get("/page-lessons")
async def list_page_lessons(container: Container) -> PageDeskView:
    lessons = await asyncio.to_thread(container.pages.lessons)
    return PageDeskView(
        course_id=PAGE_DESK_ID,
        due_review_count=await asyncio.to_thread(container.pages.due_reviews),
        lessons=[_view(lesson) for lesson in lessons],
    )


@router.get("/page-lessons/{page_lesson_id}")
async def get_page_lesson(page_lesson_id: str, container: Container) -> PageLessonView:
    return _view(await asyncio.to_thread(container.pages.lesson, page_lesson_id))


@router.delete("/page-lessons/{page_lesson_id}", status_code=204)
async def discard_page_lesson(page_lesson_id: str, container: Container) -> Response:
    lesson = await asyncio.to_thread(container.pages.lesson, page_lesson_id)
    if lesson["lesson_id"] in container.live_lessons:
        raise HTTPException(
            409, detail={"code": "lesson_in_progress", "message": "Leave the classroom before removing this page."},
        )
    await asyncio.to_thread(container.pages.discard, page_lesson_id)
    return Response(status_code=204)


@router.post("/page-lessons/{page_lesson_id}/course", status_code=201)
async def course_from_page(page_lesson_id: str, container: Container) -> Course:
    return await container.pages.as_course(page_lesson_id)


def _view(lesson: dict) -> PageLessonView:
    return PageLessonView(**{key: value for key, value in lesson.items() if key in PageLessonView.model_fields})
