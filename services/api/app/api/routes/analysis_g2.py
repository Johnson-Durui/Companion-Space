from __future__ import annotations

import asyncio
import base64
from datetime import date
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field, ValidationError
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

from app.analysis.course_analysis import import_questions_incremental
from app.analysis.documents import validate_upload
from app.analysis.models import (
    ErrorCategory,
    ExamReport,
    MaterialMetadata,
    RequestModel,
    SourceKind,
)
from app.analysis.oral_bank import import_oral_bank_items, list_oral_bank_items
from app.analysis.paper_review import (
    confirm_paper_review,
    create_paper_review,
    get_paper_review,
    list_paper_reviews,
    list_vision_options,
)
from app.analysis.practice_summary import generate_practice_summary, list_practice_summaries
from app.analysis.results import CourseResults
from app.analysis.version_gate import check_course_rule_versions, reverify_items_with_rule_text
from app.api.deps import ServiceContainer, get_container, require_owner, require_roles

router = APIRouter()
Container = Annotated[ServiceContainer, Depends(get_container)]
_IMAGE_MIMES = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".gif": "image/gif",
}


class ImportQuestionsJsonRequest(RequestModel):
    filename: str = Field(default="questions.md", min_length=1, max_length=255)
    content: str = Field(min_length=1)
    source_kind: SourceKind | None = None
    year: int | None = Field(default=None, ge=1, le=9999)
    exam_name: str | None = Field(default=None, max_length=120)
    has_answers: bool | None = None
    region: str | None = Field(default=None, max_length=64)
    paper_variant: str | None = Field(default=None, max_length=64)
    sitting: str | None = Field(default=None, max_length=32)
    set_no: str | None = Field(default=None, max_length=32)
    confirm_metadata: bool = True
    verify_items: bool = True


class PracticeSummaryRequest(RequestModel):
    material_ids: list[str] | None = None
    item_results: list[dict[str, Any]] | None = None


class PaperReviewImageInput(RequestModel):
    data_b64: str = Field(min_length=1)
    mime: str = Field(default="image/jpeg")


class PaperReviewCreateRequest(RequestModel):
    title: str = Field(default="Exam Paper Review", min_length=1, max_length=120)
    text_content: str | None = None
    images: list[PaperReviewImageInput] = Field(default_factory=list)
    vision_connection_id: str | None = None
    vision_model: str | None = None
    mask_header: bool = False
    verify_items: bool = True


class PaperReviewConfirmItemInput(RequestModel):
    item_id: str = Field(min_length=1)
    is_correct: bool | None = None
    earned_score: float | None = Field(default=None, ge=0)
    score: float | None = Field(default=None, ge=0)
    student_confirmed: bool = True
    self_explanation: str | None = Field(default=None, max_length=2000)
    error_category: ErrorCategory | None = None
    accept_suggested_error_category: bool = False
    kp_id: str | None = None
    stem: str | None = None
    item_type: str | None = None
    options: dict[str, str] | None = None
    answer: str | None = None
    solution: str | None = None
    reverify: bool = False


class PaperReviewConfirmRequest(RequestModel):
    items: list[PaperReviewConfirmItemInput] = Field(min_length=1)


class OralBankItemInput(RequestModel):
    part: str | None = Field(default=None, max_length=40)
    prompt_text: str = Field(min_length=1, max_length=2000)
    follow_ups: list[str] = Field(default_factory=list)
    season: str | None = Field(default=None, max_length=32)
    source_label: str | None = Field(default=None, max_length=120)


class OralBankImportRequest(RequestModel):
    items: list[OralBankItemInput] | None = None
    raw_text: str | None = None
    season: str | None = Field(default=None, max_length=32)
    default_part: str = Field(default="p1", max_length=40)
    source_label: str | None = Field(default=None, max_length=120)
    reference_date: date | None = None


class VersionGateCheckRequest(RequestModel):
    item_ids: list[str] | None = None
    use_llm: bool = False


class VersionGateReverifyRequest(RequestModel):
    item_ids: list[str] | None = None
    current_rule_text: str | None = None
    material_id: str | None = None


def _parse_bool_flag(raw: Any, *, default: bool) -> bool:
    if raw is None:
        return default
    if isinstance(raw, bool):
        return raw
    text = str(raw).strip().casefold()
    if text in {"1", "true", "yes", "on"}:
        return True
    if text in {"0", "false", "no", "off"}:
        return False
    return default


@router.post(
    "/courses/{course_id}/import-questions",
    status_code=201,
    dependencies=[Depends(require_owner)],
)
async def import_questions(
    course_id: str,
    request: Request,
    container: Container,
) -> dict[str, Any]:
    content_type = request.headers.get("content-type", "").lower()
    file_limit = container.settings.max_document_size_bytes

    if content_type.startswith("multipart/form-data"):
        total_limit = file_limit * 2 + 64 * 1024
        too_large = False

        async def bounded_stream():
            size = 0
            nonlocal too_large
            async for chunk in request.stream():
                size += len(chunk)
                if size > total_limit:
                    too_large = True
                    raise MultiPartException("Upload batch exceeds size limit.")
                yield chunk

        try:
            form = await MultiPartParser(
                request.headers, bounded_stream(), max_files=4, max_fields=12, max_part_size=64 * 1024,
            ).parse()
        except (MultiPartException, ValueError) as exc:
            raise HTTPException(
                413 if too_large else 400,
                detail={"code": "upload_invalid", "message": "Invalid multipart upload."},
            ) from exc
        try:
            upload = form.get("file") or (form.getlist("files")[0] if form.getlist("files") else None)
            if not isinstance(upload, UploadFile):
                raise HTTPException(
                    400,
                    detail={"code": "material_required", "message": "Provide a question file to import."},
                )
            filename = upload.filename or "questions.md"
            raw_bytes = await upload.read(file_limit + 1)
            if len(raw_bytes) > file_limit:
                raise HTTPException(
                    413,
                    detail={"code": "material_too_large", "message": "File exceeds size limit."},
                )
            sample, estimated_pages = await asyncio.to_thread(
                validate_upload, filename, raw_bytes, file_limit, container.settings.max_pdf_pages,
            )
            raw_meta = form.get("metadata")
            if isinstance(raw_meta, str) and raw_meta.strip():
                try:
                    metadata = MaterialMetadata.model_validate_json(raw_meta)
                except ValidationError as exc:
                    raise HTTPException(
                        422,
                        detail={"code": "material_metadata_invalid", "message": str(exc)},
                    ) from None
            else:
                meta_fields: dict[str, Any] = {}
                for field in ("source_kind", "exam_name", "region", "paper_variant", "sitting", "set_no"):
                    val = form.get(field)
                    if isinstance(val, str) and val.strip():
                        meta_fields[field] = val.strip()
                raw_year = form.get("year")
                if isinstance(raw_year, str) and raw_year.strip().isdigit():
                    meta_fields["year"] = int(raw_year.strip())
                if form.get("has_answers") is not None:
                    meta_fields["has_answers"] = _parse_bool_flag(form.get("has_answers"), default=False)
                try:
                    metadata = MaterialMetadata.model_validate(meta_fields)
                except ValidationError as exc:
                    raise HTTPException(
                        422,
                        detail={"code": "material_metadata_invalid", "message": str(exc)},
                    ) from None
            confirm_metadata = _parse_bool_flag(form.get("confirm_metadata"), default=True)
            verify_items = _parse_bool_flag(form.get("verify_items"), default=True)
        finally:
            await form.close()
    else:
        try:
            body = await request.json()
            payload = ImportQuestionsJsonRequest.model_validate(body)
        except (ValueError, ValidationError) as exc:
            raise HTTPException(
                422,
                detail={"code": "import_payload_invalid", "message": str(exc)},
            ) from None
        filename = payload.filename
        raw_bytes = payload.content.encode("utf-8")
        if len(raw_bytes) > file_limit:
            raise HTTPException(
                413,
                detail={"code": "material_too_large", "message": "Content exceeds size limit."},
            )
        sample = payload.content[:500]
        estimated_pages = max(1, (len(payload.content) + 1599) // 1600)
        metadata = MaterialMetadata(
            source_kind=payload.source_kind,
            year=payload.year,
            exam_name=payload.exam_name,
            has_answers=payload.has_answers,
            region=payload.region,
            paper_variant=payload.paper_variant,
            sitting=payload.sitting,
            set_no=payload.set_no,
        )
        confirm_metadata = payload.confirm_metadata
        verify_items = payload.verify_items

    if metadata.source_kind == "own_exam":
        raise HTTPException(
            422,
            detail={
                "code": "use_paper_review",
                "message": "own_exam must be uploaded through the paper review workflow.",
            },
        )

    async with container.analysis.mutation_lock:
        try:
            return await import_questions_incremental(
                container.analysis,
                course_id,
                filename=filename,
                raw_bytes=raw_bytes,
                sample=sample,
                estimated_pages=estimated_pages,
                metadata=metadata,
                confirm_metadata=confirm_metadata,
                verify_items=verify_items,
            )
        except ValueError as exc:
            raise HTTPException(
                422,
                detail={"code": "import_questions_invalid", "message": str(exc)},
            ) from None


@router.get(
    "/courses/{course_id}/analysis-report",
    dependencies=[Depends(require_roles("owner", "parent_ro"))],
)
async def get_analysis_report(
    course_id: str,
    container: Container,
    current_year: int | None = None,
) -> ExamReport:
    results = CourseResults(container.analysis.data)
    return await asyncio.to_thread(results.exam_report, course_id, current_year=current_year)


@router.post(
    "/courses/{course_id}/practice-summaries",
    status_code=201,
    dependencies=[Depends(require_owner)],
)
async def create_practice_summary(
    course_id: str,
    payload: PracticeSummaryRequest,
    container: Container,
) -> dict[str, Any]:
    try:
        return await generate_practice_summary(
            container.repository,
            container.gateway,
            course_id,
            material_ids=payload.material_ids,
            item_results=payload.item_results,
        )
    except ValueError as exc:
        raise HTTPException(
            422,
            detail={"code": "practice_summary_invalid", "message": str(exc)},
        ) from None


@router.get(
    "/courses/{course_id}/practice-summaries",
    dependencies=[Depends(require_roles("owner", "parent_ro"))],
)
async def get_practice_summaries(
    course_id: str,
    container: Container,
) -> list[dict[str, Any]]:
    return await asyncio.to_thread(list_practice_summaries, container.repository, course_id)


@router.post(
    "/courses/{course_id}/paper-reviews",
    status_code=201,
    dependencies=[Depends(require_owner)],
)
async def upload_paper_review(
    course_id: str,
    request: Request,
    container: Container,
) -> dict[str, Any]:
    content_type = request.headers.get("content-type", "").lower()
    images: list[tuple[bytes, str]] = []
    text_content: str | None = None
    title = "Exam Paper Review"
    vision_connection_id: str | None = None
    vision_model: str | None = None
    mask_header = False
    verify_items = True

    if content_type.startswith("multipart/form-data"):
        file_limit = container.settings.max_document_size_bytes
        try:
            form = await MultiPartParser(
                request.headers, request.stream(), max_files=12, max_fields=12, max_part_size=64 * 1024,
            ).parse()
        except (MultiPartException, ValueError) as exc:
            raise HTTPException(
                400,
                detail={"code": "upload_invalid", "message": "Invalid paper review upload."},
            ) from exc
        try:
            if isinstance(form.get("title"), str) and str(form.get("title")).strip():
                title = str(form.get("title")).strip()[:120]
            if isinstance(form.get("text_content"), str):
                text_content = str(form.get("text_content"))
            if isinstance(form.get("vision_connection_id"), str) and str(form.get("vision_connection_id")).strip():
                vision_connection_id = str(form.get("vision_connection_id")).strip()
            if isinstance(form.get("vision_model"), str) and str(form.get("vision_model")).strip():
                vision_model = str(form.get("vision_model")).strip()
            mask_header = _parse_bool_flag(form.get("mask_header"), default=False)
            verify_items = _parse_bool_flag(form.get("verify_items"), default=True)
            uploads = [f for f in form.getlist("files") if isinstance(f, UploadFile)]
            single = form.get("file")
            if isinstance(single, UploadFile) and single not in uploads:
                uploads.insert(0, single)
            for upload in uploads:
                raw_bytes = await upload.read(file_limit + 1)
                if len(raw_bytes) > file_limit:
                    raise HTTPException(413, detail={"code": "material_too_large", "message": "Image too large."})
                ext = Path(upload.filename or "page.jpg").suffix.lower()
                mime = upload.content_type if upload.content_type in _IMAGE_MIMES.values() else _IMAGE_MIMES.get(ext, "image/jpeg")
                images.append((raw_bytes, mime))
        finally:
            await form.close()
    else:
        try:
            body = await request.json()
            payload = PaperReviewCreateRequest.model_validate(body)
        except (ValueError, ValidationError) as exc:
            raise HTTPException(
                422,
                detail={"code": "paper_review_invalid", "message": str(exc)},
            ) from None
        title = payload.title
        text_content = payload.text_content
        vision_connection_id = payload.vision_connection_id
        vision_model = payload.vision_model
        mask_header = payload.mask_header
        verify_items = payload.verify_items
        for img in payload.images:
            try:
                decoded = base64.b64decode(img.data_b64, validate=True)
            except ValueError:
                raise HTTPException(
                    422,
                    detail={"code": "invalid_image_encoding", "message": "Invalid base64 image payload."},
                ) from None
            images.append((decoded, img.mime))

    try:
        return await create_paper_review(
            container.repository,
            container.gateway,
            course_id,
            title=title,
            images=images,
            text_content=text_content,
            vision_connection_id=vision_connection_id,
            vision_model=vision_model,
            mask_header=mask_header,
            verify_items=verify_items,
        )
    except ValueError as exc:
        raise HTTPException(
            422,
            detail={"code": "paper_review_invalid", "message": str(exc)},
        ) from None


@router.get(
    "/courses/{course_id}/paper-reviews",
    dependencies=[Depends(require_roles("owner", "parent_ro"))],
)
async def get_course_paper_reviews(
    course_id: str,
    container: Container,
) -> dict[str, Any]:
    reviews = await asyncio.to_thread(list_paper_reviews, container.repository, course_id)
    vision_options = await asyncio.to_thread(list_vision_options, container.providers)
    return {
        "course_id": course_id,
        "reviews": reviews,
        "vision_options": vision_options,
    }


@router.get(
    "/courses/{course_id}/paper-reviews/{review_id}",
    dependencies=[Depends(require_roles("owner", "parent_ro"))],
)
async def get_paper_review_detail(
    course_id: str,
    review_id: str,
    container: Container,
) -> dict[str, Any]:
    return await asyncio.to_thread(get_paper_review, container.repository, course_id, review_id)


@router.patch(
    "/courses/{course_id}/paper-reviews/{review_id}/confirm",
    dependencies=[Depends(require_owner)],
)
async def confirm_course_paper_review(
    course_id: str,
    review_id: str,
    payload: PaperReviewConfirmRequest,
    container: Container,
) -> dict[str, Any]:
    try:
        return await confirm_paper_review(
            container.repository,
            container.gateway,
            course_id,
            review_id,
            items=[item.model_dump(exclude_unset=True) for item in payload.items],
        )
    except ValueError as exc:
        raise HTTPException(
            422,
            detail={"code": "paper_review_confirm_invalid", "message": str(exc)},
        ) from None


@router.post(
    "/courses/{course_id}/oral-bank",
    status_code=201,
    dependencies=[Depends(require_owner)],
)
async def import_course_oral_bank(
    course_id: str,
    payload: OralBankImportRequest,
    container: Container,
) -> dict[str, Any]:
    try:
        return await asyncio.to_thread(
            import_oral_bank_items,
            container.repository,
            course_id,
            items=[item.model_dump() for item in payload.items] if payload.items else None,
            raw_text=payload.raw_text,
            season=payload.season,
            default_part=payload.default_part,
            source_label=payload.source_label,
            reference_date=payload.reference_date,
        )
    except ValueError as exc:
        raise HTTPException(
            422,
            detail={"code": "oral_bank_invalid", "message": str(exc)},
        ) from None


@router.get(
    "/courses/{course_id}/oral-bank",
    dependencies=[Depends(require_roles("owner", "parent_ro"))],
)
async def list_course_oral_bank(
    course_id: str,
    container: Container,
    season: str | None = None,
    part: str | None = None,
    prioritize_current_season: bool = True,
) -> dict[str, Any]:
    return await asyncio.to_thread(
        list_oral_bank_items,
        container.repository,
        course_id,
        season=season,
        part=part,
        prioritize_current_season=prioritize_current_season,
    )


@router.post(
    "/courses/{course_id}/version-gate/check",
    dependencies=[Depends(require_owner)],
)
async def run_version_gate_check(
    course_id: str,
    payload: VersionGateCheckRequest,
    container: Container,
) -> dict[str, Any]:
    return await check_course_rule_versions(
        container.repository,
        course_id,
        gateway=container.gateway if payload.use_llm else None,
        item_ids=payload.item_ids,
        use_llm=payload.use_llm,
    )


@router.post(
    "/courses/{course_id}/version-gate/reverify",
    dependencies=[Depends(require_owner)],
)
async def run_version_gate_reverify(
    course_id: str,
    payload: VersionGateReverifyRequest,
    container: Container,
) -> dict[str, Any]:
    try:
        return await reverify_items_with_rule_text(
            container.repository,
            container.gateway,
            course_id,
            current_rule_text=payload.current_rule_text,
            material_id=payload.material_id,
            item_ids=payload.item_ids,
        )
    except ValueError as exc:
        raise HTTPException(
            422,
            detail={"code": "version_gate_reverify_invalid", "message": str(exc)},
        ) from None
