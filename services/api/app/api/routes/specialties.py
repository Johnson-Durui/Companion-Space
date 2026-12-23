"""FastAPI routes for track-driven specialty learning modules (G7a, G7b, G7c)."""

from __future__ import annotations

import asyncio
import base64
from datetime import date
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import ServiceContainer, get_container, require_owner, require_roles
from app.core.days import day_start
from app.core.errors import CodedValueError
from app.specialties._common import require_course
from app.specialties.case_template import build_case_template
from app.specialties.dictation import (
    create_dictation_session,
    grade_dictation_session,
    list_dictation_sessions,
)
from app.specialties.error_print import build_printable_error_book
from app.specialties.followups import (
    complete_followup,
    get_followup,
    list_completed_followups,
    list_due_followups,
    schedule_followup,
)
from app.specialties.homework_check import (
    check_homework,
    evaluate_teach_back,
    revise_homework_item,
)
from app.specialties.listening_drill import (
    create_listening_drill,
    list_listening_drills,
    update_listening_progress,
)
from app.specialties.oral_exam import (
    finish_oral_exam,
    list_oral_exam_sessions,
    start_oral_exam,
    submit_oral_turn,
)
from app.specialties.recitation import (
    confirm_recitation_result,
    evaluate_recitation,
    get_recitation_model_status,
    list_recitation_results,
)
from app.specialties.retake_advisor import analyze_retake_roi
from app.specialties.rubric_grading import grade_with_rubric, list_essay_reviews
from app.specialties.source_cloze import generate_source_cloze_cards
from app.specialties.syllabus_diff import (
    apply_syllabus_diff_weights,
    create_syllabus_diff,
    list_syllabus_diffs,
)

router = APIRouter()
Container = Annotated[ServiceContainer, Depends(get_container)]
_READ_ROLES = require_roles("owner", "parent_ro")


def _decode_optional_b64(raw: str | None, *, code: str) -> bytes | None:
    if not raw:
        return None
    try:
        return base64.b64decode(raw, validate=True)
    except ValueError:
        raise CodedValueError(code, "Expected valid base64-encoded binary payload.") from None


# ---- Dictation schemas ----


class DictationWordInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    word: str = Field(min_length=1, max_length=120)
    prompt: str | None = Field(default=None, max_length=240)
    kp_id: str | None = Field(default=None, max_length=128)
    source_ref: dict[str, Any] | None = None


class DictationCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    words: list[str | DictationWordInput] | None = None
    limit: int = Field(default=10, ge=1, le=50)
    pause_ms: int | None = Field(default=None, ge=500, le=30000)
    repeat: int | None = Field(default=None, ge=1, le=5)
    track_id: str | None = Field(default=None, max_length=40)
    subject_id: str | None = Field(default=None, max_length=40)


class DictationCharConfidence(BaseModel):
    model_config = ConfigDict(extra="forbid")
    position: int = Field(ge=0)
    char: str = Field(min_length=1, max_length=16)
    confidence: float = Field(ge=0.0, le=1.0)


class DictationAnswerInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    index: int | None = Field(default=None, ge=0)
    written: str = Field(default="", max_length=240)
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    char_confidences: list[DictationCharConfidence] = Field(default_factory=list)
    confirmed: bool = False


class DictationGradeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    answers: list[str | DictationAnswerInput] | None = None
    confirmations: dict[int, str] | None = None
    image_b64: str | None = None
    image_mime: str | None = Field(default=None, max_length=64)
    uncertain_threshold: float = Field(default=0.75, gt=0.0, le=1.0)


# ---- Recitation schemas ----


class RecitationSegmentInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(default="", max_length=2000)
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)


class RecitationEvaluateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(default="Recitation", max_length=160)
    source_text: str = Field(min_length=1, max_length=10000)
    transcript_text: str = Field(default="", max_length=10000)
    segments: list[RecitationSegmentInput] | None = None
    min_confidence: float | None = Field(default=None, gt=0.0, le=1.0)
    track_id: str | None = Field(default=None, max_length=40)
    pcm16_b64: str | None = None
    sample_rate_hz: int = Field(default=16000, ge=8000, le=48000)


class RecitationConfirmRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirmed: bool = True
    stars_override: int | None = Field(default=None, ge=0, le=5)
    resolved_statuses: dict[int, Literal["matched", "wrong", "missing", "unclear"]] | None = None


# ---- Homework Check & Teach-the-Tutor schemas ----


class HomeworkItemInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    item_no: str | None = Field(default=None, max_length=32)
    stem: str = Field(min_length=1, max_length=4000)
    type: str = Field(default="short", max_length=32)
    student_answer: str = Field(default="", max_length=2000)
    options: list[dict[str, str]] | dict[str, str] | None = None
    answer: str | None = Field(default=None, max_length=2000)
    solution: str | None = Field(default=None, max_length=4000)
    rubric: list[Any] | None = None


class HomeworkCheckRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(default="Homework Check", max_length=160)
    items: list[HomeworkItemInput] | None = None
    page_text: str | None = Field(default=None, max_length=20000)
    image_b64: str | None = None
    image_mime: str | None = Field(default=None, max_length=64)


class HomeworkReviseRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    check_id: str = Field(min_length=1, max_length=128)
    item_no: str = Field(min_length=1, max_length=32)
    revised_answer: str | None = Field(default=None, max_length=2000)
    self_explanation: str | None = Field(default=None, max_length=2000)
    skip_self_explanation: bool = False
    request_hint: bool = False


class TeachBackPointInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str | None = Field(default=None, max_length=64)
    text: str = Field(min_length=1, max_length=500)
    required: bool = True


class TeachBackRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    topic: str = Field(min_length=1, max_length=200)
    key_points: list[str | TeachBackPointInput] = Field(min_length=1)
    student_explanation: str = Field(min_length=1, max_length=8000)


# ---- Rubric Grading schemas ----


class RubricGradeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    submission_text: str = Field(min_length=1, max_length=20000)
    prompt_text: str = Field(default="", max_length=4000)
    mode: Literal["essay", "writing", "translation", "subjective"] = "essay"
    track_id: str | None = Field(default=None, max_length=40)
    subject_id: str | None = Field(default=None, max_length=40)
    rubric_path: str | None = Field(default=None, max_length=120)
    revision_of_id: str | None = Field(default=None, max_length=128)


# ---- Oral Exam schemas ----


class OralExamStartRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    track_id: str | None = Field(default=None, max_length=40)
    season: str | None = Field(default=None, max_length=40)
    custom_prompts: dict[str, str] | None = None
    repeat_of_session_id: str | None = Field(default=None, max_length=128)
    repeat_part_id: str | None = Field(default=None, max_length=40)


class OralExamTurnRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    part_id: str = Field(min_length=1, max_length=40)
    transcript_text: str = Field(default="", max_length=10000)
    duration_s: int = Field(default=0, ge=0, le=3600)
    timed_out: bool = False
    pcm16_b64: str | None = None
    sample_rate_hz: int = Field(default=16000, ge=8000, le=48000)


class OralTranscribeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    pcm16_b64: str = Field(min_length=4, max_length=8_000_000)


class FollowupScheduleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["rubric_grading", "oral_exam", "listening_drill"]
    source_id: str = Field(min_length=1, max_length=128)
    focus_key: str = Field(min_length=1, max_length=80)


class FollowupCompleteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    attempt_id: str = Field(min_length=1, max_length=128)


# ---- Listening Drill schemas ----


class ListeningSentenceInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=2000)
    start_ms: int | None = Field(default=None, ge=0)
    end_ms: int | None = Field(default=None, ge=0)


class ListeningCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(default="Listening Drill", max_length=160)
    transcript_text: str = Field(default="", max_length=50000)
    sentences: list[str | ListeningSentenceInput] | None = None
    audio_material_id: str | None = Field(default=None, max_length=128)
    track_id: str | None = Field(default=None, max_length=40)


class ListeningProgressRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sentence_index: int | None = Field(default=None, ge=0)
    playback_speed: float | None = Field(default=None, ge=0.5, le=2.0)
    dictation_text: str | None = Field(default=None, max_length=2000)
    shadowing_transcript: str | None = Field(default=None, max_length=2000)
    mark_completed: bool | None = None
    pcm16_b64: str | None = None
    sample_rate_hz: int = Field(default=16000, ge=8000, le=48000)


# ---- Retake Advisor schemas ----


class RetakeAdvisorRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    current_scores: dict[str, float] = Field(min_length=1)
    target_overall: float = Field(gt=0)
    exam_date: date | None = None
    today: date | None = None
    section_efforts: dict[str, float] | None = None
    full_computer_test_completed: bool = True
    window_days: int | None = Field(default=None, ge=1, le=365)
    score_step: float | None = Field(default=None, gt=0)
    track_id: str | None = Field(default=None, max_length=40)


# ---- Source Cloze schemas ----


class SourceClozeCandidateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    clause_index: int | None = Field(default=None, ge=0)
    clause_text: str = Field(min_length=1, max_length=4000)
    answer: str = Field(min_length=1, max_length=500)
    cloze_prompt: str | None = Field(default=None, max_length=4000)
    kp_id: str | None = Field(default=None, max_length=128)
    label: str | None = Field(default=None, max_length=160)


class SourceClozeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_text: str = Field(default="", max_length=50000)
    candidates: list[SourceClozeCandidateInput] | None = None
    keywords: list[str] | None = None
    source_label: str = Field(default="", max_length=160)
    kp_id: str | None = Field(default=None, max_length=128)
    segment_unit: Literal["article", "paragraph", "sentence", "stanza"] | None = None
    track_id: str | None = Field(default=None, max_length=40)
    save_cards: bool = True


# ---- Syllabus Diff schemas ----


class SyllabusDiffRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    old_text: str = Field(min_length=1, max_length=100000)
    new_text: str = Field(min_length=1, max_length=100000)
    old_label: str = Field(default="Previous Syllabus", max_length=120)
    new_label: str = Field(default="Updated Syllabus", max_length=120)
    track_id: str | None = Field(default=None, max_length=40)
    use_llm_summary: bool = False


class SyllabusWeightAction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kp_id: str = Field(min_length=1, max_length=128)
    change: Literal["added", "removed", "modified"]


class SyllabusApplyWeightsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kp_actions: list[SyllabusWeightAction] | None = None
    new_boost: float | None = Field(default=None, ge=1.0, le=3.0)
    removed_weight: float | None = Field(default=None, ge=0.0, le=1.0)
    modified_boost: float | None = Field(default=None, ge=1.0, le=2.5)
    track_id: str | None = Field(default=None, max_length=40)


# ---- Case Template schemas ----


class CaseTemplateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(default="Case Analysis", max_length=160)
    case_text: str = Field(default="", max_length=10000)
    step_inputs: dict[str, str] | None = None
    track_id: str | None = Field(default=None, max_length=40)


# ==================== Dictation Routes ====================


@router.post(
    "/courses/{course_id}/specialties/dictation",
    status_code=201,
    dependencies=[Depends(require_owner)],
)
async def create_dictation(
    course_id: str,
    payload: DictationCreateRequest,
    container: Container,
) -> dict[str, Any]:
    raw_words = (
        [w.model_dump() if isinstance(w, DictationWordInput) else w for w in payload.words]
        if payload.words is not None
        else None
    )
    return await asyncio.to_thread(
        create_dictation_session,
        container.repository,
        course_id,
        words=raw_words,
        limit=payload.limit,
        pause_ms=payload.pause_ms,
        repeat=payload.repeat,
        track_id=payload.track_id,
        subject_id=payload.subject_id,
    )


@router.post(
    "/courses/{course_id}/specialties/dictation/{sid}/grade",
    dependencies=[Depends(require_owner)],
)
async def grade_dictation(
    course_id: str,
    sid: str,
    payload: DictationGradeRequest,
    container: Container,
) -> dict[str, Any]:
    raw_answers = (
        [a.model_dump() if isinstance(a, DictationAnswerInput) else a for a in payload.answers]
        if payload.answers is not None
        else None
    )
    image_bytes = _decode_optional_b64(payload.image_b64, code="dictation_image_invalid")
    return await grade_dictation_session(
        container.repository,
        course_id,
        sid,
        answers=raw_answers,
        confirmations=payload.confirmations,
        image_bytes=image_bytes,
        image_mime=payload.image_mime,
        gateway=container.gateway,
        uncertain_threshold=payload.uncertain_threshold,
    )


@router.get(
    "/courses/{course_id}/specialties/dictation",
    dependencies=[Depends(_READ_ROLES)],
)
async def get_dictation_sessions(
    course_id: str,
    container: Container,
    limit: int = Query(default=30, ge=1, le=100),
) -> dict[str, Any]:
    sessions = await asyncio.to_thread(list_dictation_sessions, container.repository, course_id, limit=limit)
    return {"sessions": sessions}


# ==================== Recitation Routes ====================


@router.get(
    "/courses/{course_id}/specialties/recitation/model-status",
    dependencies=[Depends(_READ_ROLES)],
)
async def recitation_model_status(course_id: str, container: Container) -> dict[str, Any]:
    def _load() -> dict[str, Any]:
        with container.repository.connection() as conn:
            require_course(conn, course_id)
        return get_recitation_model_status(container.local_stt)

    return await asyncio.to_thread(_load)


@router.post(
    "/courses/{course_id}/specialties/recitation/evaluate",
    status_code=201,
    dependencies=[Depends(require_owner)],
)
async def post_recitation_evaluate(
    course_id: str,
    payload: RecitationEvaluateRequest,
    container: Container,
) -> dict[str, Any]:
    pcm16_bytes = _decode_optional_b64(payload.pcm16_b64, code="recitation_audio_invalid")
    raw_segments = [s.model_dump() for s in payload.segments] if payload.segments is not None else None
    return await asyncio.to_thread(
        evaluate_recitation,
        container.repository,
        course_id,
        title=payload.title,
        source_text=payload.source_text,
        transcript_text=payload.transcript_text,
        segments=raw_segments,
        min_confidence=payload.min_confidence,
        track_id=payload.track_id,
        pcm16_bytes=pcm16_bytes,
        sample_rate_hz=payload.sample_rate_hz,
        local_stt=container.local_stt,
    )


@router.patch(
    "/courses/{course_id}/specialties/recitation/{rid}/confirm",
    dependencies=[Depends(require_owner)],
)
async def patch_recitation_confirm(
    course_id: str,
    rid: str,
    payload: RecitationConfirmRequest,
    container: Container,
) -> dict[str, Any]:
    return await asyncio.to_thread(
        confirm_recitation_result,
        container.repository,
        course_id,
        rid,
        confirmed=payload.confirmed,
        stars_override=payload.stars_override,
        resolved_statuses=payload.resolved_statuses,
    )


@router.get(
    "/courses/{course_id}/specialties/recitation",
    dependencies=[Depends(_READ_ROLES)],
)
async def get_recitation_results(
    course_id: str,
    container: Container,
    limit: int = Query(default=30, ge=1, le=100),
) -> dict[str, Any]:
    results = await asyncio.to_thread(list_recitation_results, container.repository, course_id, limit=limit)
    return {"results": results}


# ==================== Homework Check & Teach-Back Routes ====================


@router.post(
    "/courses/{course_id}/specialties/homework-check/check",
    status_code=201,
    dependencies=[Depends(require_owner)],
)
async def post_homework_check(
    course_id: str,
    payload: HomeworkCheckRequest,
    container: Container,
) -> dict[str, Any]:
    image_bytes = _decode_optional_b64(payload.image_b64, code="homework_image_invalid")
    raw_items = [item.model_dump() for item in payload.items] if payload.items is not None else None
    return await check_homework(
        container.repository,
        container.gateway,
        course_id,
        items=raw_items,
        page_text=payload.page_text,
        image_bytes=image_bytes,
        image_mime=payload.image_mime,
        title=payload.title,
    )


@router.post(
    "/courses/{course_id}/specialties/homework-check/revise",
    dependencies=[Depends(require_owner)],
)
async def post_homework_revise(
    course_id: str,
    payload: HomeworkReviseRequest,
    container: Container,
) -> dict[str, Any]:
    return await revise_homework_item(
        container.repository,
        container.gateway,
        course_id,
        check_id=payload.check_id,
        item_no=payload.item_no,
        revised_answer=payload.revised_answer,
        self_explanation=payload.self_explanation,
        skip_self_explanation=payload.skip_self_explanation,
        request_hint=payload.request_hint,
    )


@router.post(
    "/courses/{course_id}/specialties/homework-check/teach-back",
    dependencies=[Depends(require_owner)],
)
async def post_homework_teach_back(
    course_id: str,
    payload: TeachBackRequest,
    container: Container,
) -> dict[str, Any]:
    def _check_course() -> None:
        with container.repository.connection() as conn:
            require_course(conn, course_id)

    await asyncio.to_thread(_check_course)
    raw_points = [
        p.model_dump() if isinstance(p, TeachBackPointInput) else p for p in payload.key_points
    ]
    return await evaluate_teach_back(
        container.gateway,
        topic=payload.topic,
        key_points=raw_points,
        student_explanation=payload.student_explanation,
    )


# ==================== Rubric Grading Routes ====================


@router.post(
    "/courses/{course_id}/specialties/rubric-grade",
    status_code=201,
    dependencies=[Depends(require_owner)],
)
async def post_rubric_grade(
    course_id: str,
    payload: RubricGradeRequest,
    container: Container,
) -> dict[str, Any]:
    return await grade_with_rubric(
        container.repository,
        container.gateway,
        course_id,
        submission_text=payload.submission_text,
        prompt_text=payload.prompt_text,
        mode=payload.mode,
        track_id=payload.track_id,
        subject_id=payload.subject_id,
        rubric_path=payload.rubric_path,
        revision_of_id=payload.revision_of_id,
    )


@router.get(
    "/courses/{course_id}/specialties/rubric-grade",
    dependencies=[Depends(_READ_ROLES)],
)
async def get_rubric_grades(
    course_id: str,
    container: Container,
    mode: str | None = None,
    limit: int = Query(default=30, ge=1, le=100),
) -> dict[str, Any]:
    reviews = await asyncio.to_thread(
        list_essay_reviews, container.repository, course_id, mode=mode, limit=limit,
    )
    return {"reviews": reviews}


# ==================== Oral Exam Routes ====================


@router.post(
    "/courses/{course_id}/specialties/oral-exam/start",
    status_code=201,
    dependencies=[Depends(require_owner)],
)
async def post_oral_exam_start(
    course_id: str,
    payload: OralExamStartRequest,
    container: Container,
) -> dict[str, Any]:
    return await asyncio.to_thread(
        start_oral_exam,
        container.repository,
        course_id,
        track_id=payload.track_id,
        season=payload.season,
        custom_prompts=payload.custom_prompts,
        repeat_of_session_id=payload.repeat_of_session_id,
        repeat_part_id=payload.repeat_part_id,
    )


@router.post("/courses/{course_id}/specialties/oral-exam/transcribe", dependencies=[Depends(require_owner)])
async def post_oral_exam_transcribe(
    course_id: str,
    payload: OralTranscribeRequest,
    container: Container,
) -> dict[str, str]:
    pcm = _decode_optional_b64(payload.pcm16_b64, code="oral_audio_invalid")
    if not pcm or len(pcm) % 2:
        raise CodedValueError("oral_audio_invalid", "Expected 16 kHz PCM16 samples.")

    def recognize() -> str:
        with container.repository.connection() as conn:
            require_course(conn, course_id)
        return container.local_stt.recognize(pcm, 16000).strip()

    return {"transcript_text": await asyncio.to_thread(recognize)}


@router.post(
    "/courses/{course_id}/specialties/oral-exam/{sid}/turn",
    dependencies=[Depends(require_owner)],
)
async def post_oral_exam_turn(
    course_id: str,
    sid: str,
    payload: OralExamTurnRequest,
    container: Container,
) -> dict[str, Any]:
    pcm16_bytes = _decode_optional_b64(payload.pcm16_b64, code="oral_audio_invalid")
    return await asyncio.to_thread(
        submit_oral_turn,
        container.repository,
        course_id,
        sid,
        part_id=payload.part_id,
        transcript_text=payload.transcript_text,
        duration_s=payload.duration_s,
        timed_out=payload.timed_out,
        pcm16_bytes=pcm16_bytes,
        sample_rate_hz=payload.sample_rate_hz,
        local_stt=container.local_stt,
    )


@router.post(
    "/courses/{course_id}/specialties/oral-exam/{sid}/finish",
    dependencies=[Depends(require_owner)],
)
async def post_oral_exam_finish(
    course_id: str,
    sid: str,
    container: Container,
) -> dict[str, Any]:
    return await finish_oral_exam(container.repository, container.gateway, course_id, sid)


@router.get(
    "/courses/{course_id}/specialties/oral-exam",
    dependencies=[Depends(_READ_ROLES)],
)
async def get_oral_exam_sessions(
    course_id: str,
    container: Container,
    limit: int = Query(default=30, ge=1, le=100),
) -> dict[str, Any]:
    sessions = await asyncio.to_thread(
        list_oral_exam_sessions, container.repository, course_id, limit=limit,
    )
    return {"sessions": sessions}


@router.get("/specialty-followups/due", dependencies=[Depends(require_owner)])
async def due_specialty_followups(container: Container) -> dict[str, Any]:
    return {"tasks": await asyncio.to_thread(list_due_followups, container.repository)}


@router.get("/courses/{course_id}/specialty-followups", dependencies=[Depends(require_owner)])
async def completed_specialty_followups(course_id: str, container: Container) -> dict[str, Any]:
    return {"tasks": await asyncio.to_thread(list_completed_followups, container.repository, course_id)}


@router.post("/courses/{course_id}/specialty-followups", dependencies=[Depends(require_owner)])
async def post_specialty_followup(
    course_id: str, payload: FollowupScheduleRequest, container: Container,
) -> dict[str, Any]:
    return await asyncio.to_thread(
        schedule_followup, container.repository, course_id,
        payload.kind, payload.source_id, payload.focus_key,
    )


@router.get("/courses/{course_id}/specialty-followups/{task_id}", dependencies=[Depends(require_owner)])
async def read_specialty_followup(course_id: str, task_id: str, container: Container) -> dict[str, Any]:
    return await asyncio.to_thread(get_followup, container.repository, course_id, task_id)


@router.patch("/courses/{course_id}/specialty-followups/{task_id}", dependencies=[Depends(require_owner)])
async def patch_specialty_followup(
    course_id: str, task_id: str, payload: FollowupCompleteRequest, container: Container,
) -> dict[str, Any]:
    return await asyncio.to_thread(complete_followup, container.repository, course_id, task_id, payload.attempt_id)


# ==================== Listening Drill Routes ====================


@router.post(
    "/courses/{course_id}/specialties/listening",
    status_code=201,
    dependencies=[Depends(require_owner)],
)
async def post_listening_create(
    course_id: str,
    payload: ListeningCreateRequest,
    container: Container,
) -> dict[str, Any]:
    raw_sentences = (
        [s.model_dump() if isinstance(s, ListeningSentenceInput) else s for s in payload.sentences]
        if payload.sentences is not None
        else None
    )
    return await asyncio.to_thread(
        create_listening_drill,
        container.repository,
        course_id,
        title=payload.title,
        transcript_text=payload.transcript_text,
        sentences=raw_sentences,
        audio_material_id=payload.audio_material_id,
        track_id=payload.track_id,
    )


@router.get(
    "/courses/{course_id}/specialties/listening",
    dependencies=[Depends(_READ_ROLES)],
)
async def get_listening_drills(
    course_id: str,
    container: Container,
    limit: int = Query(default=30, ge=1, le=100),
    drill_id: str | None = Query(default=None, max_length=128),
) -> dict[str, Any]:
    drills = await asyncio.to_thread(
        list_listening_drills, container.repository, course_id, limit=limit, drill_id=drill_id,
    )
    return {"drills": drills}


@router.patch(
    "/courses/{course_id}/specialties/listening/{did}/progress",
    dependencies=[Depends(require_owner)],
)
async def patch_listening_progress(
    course_id: str,
    did: str,
    payload: ListeningProgressRequest,
    container: Container,
) -> dict[str, Any]:
    pcm16_bytes = _decode_optional_b64(payload.pcm16_b64, code="listening_audio_invalid")
    return await asyncio.to_thread(
        update_listening_progress,
        container.repository,
        course_id,
        did,
        sentence_index=payload.sentence_index,
        playback_speed=payload.playback_speed,
        dictation_text=payload.dictation_text,
        shadowing_transcript=payload.shadowing_transcript,
        mark_completed=payload.mark_completed,
        pcm16_bytes=pcm16_bytes,
        sample_rate_hz=payload.sample_rate_hz,
        local_stt=container.local_stt,
    )


# ==================== Retake Advisor Routes ====================


@router.post(
    "/courses/{course_id}/specialties/retake-advisor",
    dependencies=[Depends(require_owner)],
)
async def post_retake_advisor(
    course_id: str,
    payload: RetakeAdvisorRequest,
    container: Container,
) -> dict[str, Any]:
    return await asyncio.to_thread(
        analyze_retake_roi,
        container.repository,
        course_id,
        current_scores=payload.current_scores,
        target_overall=payload.target_overall,
        exam_date=payload.exam_date,
        today=payload.today,
        section_efforts=payload.section_efforts,
        full_computer_test_completed=payload.full_computer_test_completed,
        window_days=payload.window_days,
        score_step=payload.score_step,
        track_id=payload.track_id,
    )


# ==================== Source Cloze Routes ====================


@router.post(
    "/courses/{course_id}/specialties/source-cloze",
    status_code=201,
    dependencies=[Depends(require_owner)],
)
async def post_source_cloze(
    course_id: str,
    payload: SourceClozeRequest,
    container: Container,
) -> dict[str, Any]:
    raw_candidates = (
        [c.model_dump() for c in payload.candidates]
        if payload.candidates is not None
        else None
    )
    return await asyncio.to_thread(
        generate_source_cloze_cards,
        container.repository,
        course_id,
        source_text=payload.source_text,
        candidates=raw_candidates,
        keywords=payload.keywords,
        source_label=payload.source_label,
        kp_id=payload.kp_id,
        segment_unit=payload.segment_unit,
        track_id=payload.track_id,
        save_cards=payload.save_cards,
    )


# ==================== Syllabus Diff Routes ====================


@router.post(
    "/courses/{course_id}/specialties/syllabus-diff",
    status_code=201,
    dependencies=[Depends(require_owner)],
)
async def post_syllabus_diff(
    course_id: str,
    payload: SyllabusDiffRequest,
    container: Container,
) -> dict[str, Any]:
    return await create_syllabus_diff(
        container.repository,
        course_id,
        old_text=payload.old_text,
        new_text=payload.new_text,
        old_label=payload.old_label,
        new_label=payload.new_label,
        track_id=payload.track_id,
        gateway=container.gateway if payload.use_llm_summary else None,
        use_llm_summary=payload.use_llm_summary,
    )


@router.post(
    "/courses/{course_id}/specialties/syllabus-diff/{did}/apply-weights",
    dependencies=[Depends(require_owner)],
)
async def post_syllabus_apply_weights(
    course_id: str,
    did: str,
    payload: SyllabusApplyWeightsRequest,
    container: Container,
) -> dict[str, Any]:
    raw_actions = (
        [a.model_dump() for a in payload.kp_actions]
        if payload.kp_actions is not None
        else None
    )
    return await asyncio.to_thread(
        apply_syllabus_diff_weights,
        container.repository,
        course_id,
        did,
        kp_actions=raw_actions,
        new_boost=payload.new_boost,
        removed_weight=payload.removed_weight,
        modified_boost=payload.modified_boost,
        track_id=payload.track_id,
    )


@router.get(
    "/courses/{course_id}/specialties/syllabus-diff",
    dependencies=[Depends(_READ_ROLES)],
)
async def get_syllabus_diffs(
    course_id: str,
    container: Container,
    limit: int = Query(default=30, ge=1, le=100),
) -> dict[str, Any]:
    diffs = await asyncio.to_thread(
        list_syllabus_diffs, container.repository, course_id, limit=limit,
    )
    return {"diffs": diffs}


# ==================== Case Template Routes ====================


@router.post(
    "/courses/{course_id}/specialties/case-template",
    dependencies=[Depends(require_owner)],
)
async def post_case_template(
    course_id: str,
    payload: CaseTemplateRequest,
    container: Container,
) -> dict[str, Any]:
    return await asyncio.to_thread(
        build_case_template,
        container.repository,
        course_id,
        title=payload.title,
        case_text=payload.case_text,
        step_inputs=payload.step_inputs,
        track_id=payload.track_id,
    )


# ==================== Error Book Print Routes ====================


@router.get(
    "/courses/{course_id}/specialties/error-book-print",
    dependencies=[Depends(_READ_ROLES)],
)
async def get_error_book_print(
    course_id: str,
    container: Container,
    kp_id: str | None = None,
    since: date | None = None,
    include_archived: bool = False,
    include_dictation: bool = True,
    limit: int = Query(default=50, ge=1, le=100),
) -> dict[str, Any]:
    return await asyncio.to_thread(
        build_printable_error_book,
        container.repository,
        course_id,
        kp_id=kp_id,
        since=day_start(since) if since else None,
        include_archived=include_archived,
        include_dictation=include_dictation,
        limit=limit,
    )
