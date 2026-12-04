from __future__ import annotations

from hashlib import sha256
from pathlib import Path
from uuid import NAMESPACE_URL, UUID, uuid5

from pydantic import BaseModel, Field, TypeAdapter

from app.analysis.course_data import CourseData
from app.analysis.documents import validate_upload
from app.analysis.models import Course, CourseInput, MaterialMetadata
from app.analysis.oral_bank import import_oral_bank_items
from app.core.errors import ResourceNotFoundError
from app.learning.profiles import EnrollmentSettings
from app.specialties.listening_drill import create_listening_drill, list_listening_drills
from app.tracks.loader import get_track


class RepresentativeLessonSummary(BaseModel):
    track_id: str
    subject_id: str
    title: str


class OralPrompt(BaseModel):
    part: str
    prompt_text: str
    follow_ups: list[str] = Field(default_factory=list)


class LessonPack(BaseModel):
    subject_id: str
    title: str
    textbook: str
    exercise: str
    listening: str | None = None
    oral_prompts: list[OralPrompt] = Field(default_factory=list)


class ListeningSentence(BaseModel):
    text: str
    start_ms: int = Field(ge=0)
    end_ms: int = Field(gt=0)


class ListeningPack(BaseModel):
    sentences: list[ListeningSentence] = Field(min_length=1)


_PACKS = TypeAdapter(dict[str, LessonPack])


def pack_root(repo_root: Path) -> Path:
    return repo_root / "content" / "sample-course" / "representative"


def load_packs(repo_root: Path) -> dict[str, LessonPack]:
    manifest = pack_root(repo_root) / "lessons.json"
    return _PACKS.validate_json(manifest.read_bytes()) if manifest.is_file() else {}


def insert_representative_course(data: CourseData, track_id: str, draft_id: UUID) -> Course:
    repository = data.repository
    settings = repository.settings
    pack = load_packs(settings.repo_root).get(track_id)
    track = get_track(track_id)
    if pack is None or track is None:
        raise ResourceNotFoundError("Representative lesson not found.")
    subject = next(subject for subject in track.subjects if subject.id == pack.subject_id)
    course = data.create_course(
        CourseInput(name=pack.title),
        draft_id=uuid5(NAMESPACE_URL, f"companion:representative:{track_id}:{draft_id}"),
    )
    if not course.track_id:
        enrollment = EnrollmentSettings(
            track_id=track_id,
            subject_id=subject.id,
            full_score=subject.full_score,
            session_minutes=track.session_minutes_default,
        )
        repository.upsert_course_enrollment(course.id, enrollment.model_dump(mode="json"))
        with repository.connection() as conn:
            conn.execute(
                "UPDATE study_spaces SET track_id = ?, subject_id = ? WHERE id = ?",
                (track_id, subject.id, course.id),
            )

    directory = pack_root(settings.repo_root) / track_id
    existing = {row.get("raw_content_hash") for row in data.material_rows(course.id)}
    uploads = []
    for filename, metadata in (
        (pack.textbook, MaterialMetadata(role="textbook")),
        (pack.exercise, MaterialMetadata(role="exercise", source_kind="practice", has_answers=True)),
    ):
        raw = (directory / filename).read_bytes()
        if sha256(raw).hexdigest() not in existing:
            snippet, pages = validate_upload(filename, raw, settings.max_document_size_bytes, settings.max_pdf_pages)
            uploads.append((filename, raw, metadata, snippet, pages))
    if uploads:
        data.store_uploads(course.id, uploads)

    if pack.listening:
        source_audio_url = f"/api/v2/representative-lessons/{track_id}/listening.wav"
        drills = list_listening_drills(repository, course.id)
        if not any(drill["progress"].get("source_audio_url") == source_audio_url for drill in drills):
            listening = ListeningPack.model_validate_json((directory / pack.listening).read_bytes())
            create_listening_drill(
                repository, course.id, title=pack.title, track_id=track_id,
                sentences=[sentence.model_dump() for sentence in listening.sentences],
                source_audio_url=source_audio_url,
            )
    if pack.oral_prompts:
        import_oral_bank_items(
            repository, course.id, track_id=track_id, source_label=pack.title,
            items=[prompt.model_dump() for prompt in pack.oral_prompts],
        )
    return data.course(course.id)
