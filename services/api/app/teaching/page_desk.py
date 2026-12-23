"""The desk for single pages.

A learner brings one page they do not understand: a photo, a page of a PDF, a slide or some text.
The desk keeps the file, shows its pages and opens a lesson on one of them. That lesson is an
ordinary classroom lesson whose slide deck has a single slide, the page itself.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Literal
from uuid import UUID, uuid4, uuid5

from app.analysis.course_data import PAGE_DESK_ID, CourseData
from app.analysis.documents import DocumentParser, decode_text_bytes, parsed_slide_to_dict, validate_upload
from app.analysis.models import Course, CourseInput, MaterialMetadata
from app.analysis.pdf_pages import draw_pdf_page, pdf_region_text, read_pdf_page
from app.core.config import Settings
from app.core.errors import CodedValueError, ResourceNotFoundError
from app.learning.styles import initial_lesson_style
from app.llm.gateway import LLMGateway
from app.providers.errors import MissingRoleError, ProviderConfigurationError, ProviderError, provider_error_code
from app.repositories.mixins.common import utcnow
from app.repositories.question_bank import CARD_IS_ASKED
from app.services.jobs import Job, JobFailure, JobProgress, JobRunner, ReportProgress
from app.services.settings_store import get_setting
from app.services.tutor_catalog import TutorCatalog
from app.teaching import one_page
from app.teaching.misconceptions import believed_elsewhere, open_misconceptions
from app.teaching.slide_decks import _i18n

type SourceKind = Literal["pdf", "slides", "document", "image", "text"]

_KIND_OF = {".pdf": "pdf", ".pptx": "slides", ".docx": "document", ".md": "text", ".txt": "text"}
_PHONE_PHOTO = {".heic", ".heif"}
_THUMB_SIDE, _FULL_SIDE = 360, 1600
_LONGEST_PASSAGE, _MOST_PASSAGES = 320, 12
_PAGE_CHARACTERS, _PAGE_MINIMUM = 1400, 400
_READABLE = 12
_UNUSED_FOR = timedelta(days=1)
_SENTENCE = re.compile(r"[^\u3002\uff01\uff1f\uff1b.!?;\n]+[\u3002\uff01\uff1f\uff1b.!?;]*[\u201d\u2019\"')\uff09]*\s*|\S")
_HEADING = re.compile(r"^#{1,6}\s+")
_UNREADABLE = "[unreadable]"


@dataclass(frozen=True, slots=True)
class Passage:
    """A paragraph, a formula line, a table or a drawing, with its place on the page when that is known."""

    text: str
    bbox: tuple[float, float, float, float] | None = None
    figure: bool = False


@dataclass(frozen=True, slots=True)
class Page:
    page_no: int
    title: str
    text: str
    passages: tuple[Passage, ...] = ()
    has_picture: bool = False
    readable: bool = True
    notes: str = ""

    @property
    def pointable(self) -> list[int]:
        """The numbers of the passages the board can point at. A table hangs beside them as a whole."""
        return [number for number, passage in enumerate(self.passages, 1) if not _is_table(passage.text)]

    @property
    def figures(self) -> list[dict[str, Any]]:
        return [
            {"bullet": bullet, "bbox": list(passage.bbox), "labels": passage.text}
            for bullet, passage in enumerate((self.passages[number - 1] for number in self.pointable), 1)
            if passage.figure and passage.bbox
        ]


def _is_table(text: str) -> bool:
    return text.lstrip().startswith("|")


def _characters(text: str) -> int:
    return sum(character.isalnum() for character in text.replace(_UNREADABLE, ""))


def _short(text: str, longest: int) -> str:
    line = " ".join(text.split())
    return line if len(line) <= longest else line[: longest - 1].rstrip() + "\u2026"


def _plain(text: str) -> str:
    return _HEADING.sub("", text).strip().strip("*").strip()


def _pieces(paragraph: str) -> Iterable[str]:
    """Cut a long paragraph at sentence ends, so that a teacher can point at one part of it."""
    if len(paragraph) <= _LONGEST_PASSAGE or _is_table(paragraph):
        yield paragraph
        return
    piece = ""
    for sentence in _SENTENCE.findall(paragraph):
        while len(sentence) > _LONGEST_PASSAGE:
            if piece:
                yield piece.strip()
                piece = ""
            yield sentence[:_LONGEST_PASSAGE]
            sentence = sentence[_LONGEST_PASSAGE:]
        if len(piece) + len(sentence) > _LONGEST_PASSAGE:
            yield piece.strip()
            piece = ""
        piece += sentence
    if piece.strip():
        yield piece.strip()


def lay_out(text: str) -> list[list[str]]:
    """Lay a text out on pages that can be taught one at a time."""
    clean = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    blocks = [block.strip() for block in re.split(r"\n\s*\n", clean) if block.strip()]
    if len(blocks) == 1 and "\n" in clean and "|" not in clean:
        blocks = [line.strip() for line in clean.split("\n") if line.strip()]
    pages: list[list[str]] = [[]]
    for block in blocks:
        for piece in _pieces(block):
            size = sum(map(len, pages[-1]))
            full = len(pages[-1]) >= _MOST_PASSAGES or size + len(piece) > _PAGE_CHARACTERS
            chapter = _HEADING.match(piece) is not None and size >= _PAGE_CHARACTERS // 2
            if pages[-1] and (len(pages[-1]) >= _MOST_PASSAGES or (full and size >= _PAGE_MINIMUM) or chapter):
                pages.append([])
            pages[-1].append(piece)
    return [page for page in pages if page]


def _page_of_text(page_no: int, markdown: str, *, has_picture: bool, notes: str = "", title: str = "") -> Page:
    passages = [piece for block in re.split(r"\n\s*\n", markdown) if block.strip() for piece in _pieces(block.strip())]
    heading = title or (_plain(passages[0]) if passages else "")
    # A heading is no passage of its own; a short first sentence is one, and the learner may want to mark it.
    if len(passages) > 1 and _plain(passages[0]) == heading and len(heading) <= 40 and heading[-1] not in "。！？.!?…":
        passages = passages[1:]
    return Page(
        page_no=page_no,
        title=_short(heading, 40),
        text=markdown,
        passages=tuple(Passage(_plain(piece)) for piece in passages[:_MOST_PASSAGES]),
        has_picture=has_picture,
        readable=_characters(markdown) >= _READABLE,
        notes=notes,
    )


def point_id(material_id: str, page_no: int) -> str:
    """One knowledge point for each page, so that what was learned stays with it."""
    return str(uuid5(UUID(PAGE_DESK_ID), f"{material_id}:{page_no}"))


class PageDesk:
    def __init__(
        self, data: CourseData, gateway: LLMGateway, jobs: JobRunner, tutors: TutorCatalog, settings: Settings,
        uploads: asyncio.Lock,
    ) -> None:
        self.data = data
        self.repository = data.repository
        self.gateway = gateway
        self.jobs = jobs
        self.tutors = tutors
        self.settings = settings
        self._uploads = uploads
        self._opening = asyncio.Lock()
        jobs.register("page_lesson", self._prepare)

    # Taking a file in

    async def take_in(self, filename: str, data: bytes) -> dict[str, Any]:
        if Path(filename).suffix.lower() in _PHONE_PHOTO:
            raise CodedValueError("page_photo_heic", "HEIC photos cannot be read. Send a JPEG or PNG picture.")
        sample, estimated = await asyncio.to_thread(
            validate_upload, filename, data, self.settings.max_document_size_bytes, self.settings.max_pdf_pages,
        )
        role = "slides" if filename.lower().endswith(".pptx") else "textbook"
        return await self._keep(filename, data, MaterialMetadata(role=role), sample, estimated)

    async def take_text(self, text: str) -> dict[str, Any]:
        if _characters(text) < _READABLE:
            raise CodedValueError("page_text_too_short", "Paste at least a sentence of the page.")
        title = _short(_plain(lay_out(text)[0][0]), 40)
        return await self._keep("page.md", text.encode(), MaterialMetadata(role="notes"), text[:500], 1, title=title)

    def samples(self) -> list[dict[str, str]]:
        """The pages that come with the app, each with `name`, `subject` and `title`."""
        shelf = self.settings.repo_root / "content" / "pages"
        try:
            listed = json.loads((shelf / "pages.json").read_text(encoding="utf-8"))
        except FileNotFoundError:
            return []
        return [page for page in listed if (shelf / f"{page['name']}.pdf").is_file()]

    async def take_sample(self, name: str) -> dict[str, Any]:
        title = next((page["title"] for page in self.samples() if page["name"] == name), None)
        if title is None:
            raise ResourceNotFoundError("This page did not come with the app.", code="page_not_found")
        path = self.settings.repo_root / "content" / "pages" / f"{name}.pdf"
        return await self.take_in(f"{title}.pdf", await asyncio.to_thread(path.read_bytes))

    async def _keep(
        self, filename: str, data: bytes, metadata: MaterialMetadata, sample: str, estimated: int,
        *, title: str | None = None,
    ) -> dict[str, Any]:
        async with self._uploads:
            await asyncio.to_thread(self.data.open_page_desk, _i18n()["page_desk_name"])
            await asyncio.to_thread(self._clear_unused)
            digest = hashlib.sha256(data).hexdigest()
            known = await asyncio.to_thread(self.data.find_material_by_content_hash, PAGE_DESK_ID, digest)
            if known is not None:
                return self._source(known)
            stored = await asyncio.to_thread(
                self.data.store_uploads, PAGE_DESK_ID, [(filename, data, metadata, sample, estimated)],
                note_title=title,
            )
            material = await asyncio.to_thread(self._material, stored[0].id)
            try:
                await asyncio.to_thread(self._read_whole_file, material, data)
            except BaseException:
                await asyncio.to_thread(self.data.discard_unlinked_material, PAGE_DESK_ID, material["id"])
                raise
        return self._source(await asyncio.to_thread(self._material, material["id"]))

    def _read_whole_file(self, material: dict, data: bytes) -> None:
        """Read everything except a PDF, whose pages are read one by one when they are opened."""
        kind = self._kind(material)
        if kind == "pdf":
            return
        slides = None
        if kind == "text":
            pages = ["\n\n".join(page) for page in lay_out(decode_text_bytes(data))]
            rows = [self._row(number, text, picture=None) for number, text in enumerate(pages, 1)]
        else:
            parsed = DocumentParser(max_pdf_pages=self.settings.max_pdf_pages).parse(
                self.data.original(material), page_image_dir=self.data.images_dir(PAGE_DESK_ID, material["id"]),
                filename=material["filename"],
            )
            if kind == "document":
                whole = "".join(page.markdown for page in parsed.pages)
                pages = ["\n\n".join(page) for page in lay_out(whole)]
                rows = [self._row(number, text, picture=None) for number, text in enumerate(pages, 1)]
            else:
                slides = [parsed_slide_to_dict(slide) for slide in parsed.slides] or None
                rows = [
                    self._row(
                        page.page_no, _slide_text(slides[index]) if slides else page.markdown,
                        picture=Path(page.image_path) if page.image_path else None,
                    )
                    for index, page in enumerate(parsed.pages)
                ]
        if not rows:
            raise CodedValueError("material_empty", "The file has no page that can be read.")
        self.data.save_pages(material, rows, [], slides_meta=slides)

    def _row(self, page_no: int, markdown: str, *, picture: Path | None) -> dict[str, Any]:
        return {
            "page_no": page_no,
            "markdown": markdown,
            "source": "text",
            "quality": 1.0 if _characters(markdown) >= _READABLE else 0.0,
            "image_path": picture.relative_to(self.data.root).as_posix() if picture else None,
        }

    def _clear_unused(self) -> None:
        """Files that never led to a lesson leave the desk after a day."""
        before = (utcnow() - _UNUSED_FOR).isoformat()
        with self.repository.connection() as conn:
            unused = [row["id"] for row in conn.execute(
                """SELECT id FROM materials WHERE space_id = ? AND created_at < ?
                   AND id NOT IN (SELECT material_id FROM slide_decks WHERE space_id = ? AND material_id IS NOT NULL)""",
                (PAGE_DESK_ID, before, PAGE_DESK_ID),
            )]
        for material_id in unused:
            self.data.discard_unlinked_material(PAGE_DESK_ID, material_id)

    # Looking at a page

    def _material(self, material_id: str) -> dict[str, Any]:
        material = next((row for row in self.data.material_rows(PAGE_DESK_ID) if row["id"] == material_id), None)
        if material is None:
            raise ResourceNotFoundError("This page is no longer on the desk", code="page_not_found")
        return material

    @staticmethod
    def _kind(material: Mapping[str, Any]) -> SourceKind:
        return _KIND_OF.get(Path(material["filename"]).suffix.lower(), "image")  # type: ignore[return-value]

    def _source(self, material: Mapping[str, Any]) -> dict[str, Any]:
        kind = self._kind(material)
        return {
            "material_id": material["id"],
            "kind": kind,
            "title": _i18n()["page_photo"] if kind == "image" else str(material["title"]),
            "filename": material["filename"],
            "page_count": max(1, int(material.get("page_count") or material.get("estimated_pages") or 1)),
        }

    def source(self, material_id: str) -> dict[str, Any]:
        return self._source(self._material(material_id))

    def _stored(self, material_id: str, page_no: int) -> dict[str, Any] | None:
        with self.repository.connection() as conn:
            row = conn.execute(
                "SELECT * FROM material_pages WHERE space_id = ? AND material_id = ? AND page_no = ?",
                (PAGE_DESK_ID, material_id, page_no),
            ).fetchone()
        return dict(row) if row is not None else None

    def page(self, material_id: str, page_no: int) -> Page:
        material = self._material(material_id)
        if not 1 <= page_no <= self._source(material)["page_count"]:
            raise ResourceNotFoundError("The file has no such page", code="page_not_found")
        kind, stored = self._kind(material), self._stored(material_id, page_no)
        if kind == "pdf" and (stored is None or stored["source"] != "vision"):
            return _page_of_pdf(self.data.original(material), page_no)
        if stored is None:
            raise ResourceNotFoundError("The file has no such page", code="page_not_found")
        slide = next(
            (slide for slide in self.data.slides_meta(PAGE_DESK_ID, material_id) or () if slide["slide_no"] == page_no),
            None,
        )
        return _page_of_text(
            page_no, stored["markdown"],
            # A slide is redrawn from its text. The drawing only adds something when it holds pictures.
            has_picture=bool(slide.get("images")) if slide else bool(stored["image_path"]) or kind == "pdf",
            notes=str(slide.get("speaker_notes") or "") if slide else "",
            title=str(slide.get("title") or "") if slide else "",
        )

    def picture(self, material_id: str, page_no: int, *, small: bool = False) -> Path:
        """The page as a picture, drawn the first time somebody looks at it."""
        material = self._material(material_id)
        folder = self.data.images_dir(PAGE_DESK_ID, material_id)
        if self._kind(material) == "pdf":
            path = folder / (f"thumb-{page_no:04d}.jpg" if small else f"page-{page_no:04d}.jpg")
            if not path.is_file():
                if not 1 <= page_no <= self._source(material)["page_count"]:
                    raise ResourceNotFoundError("The file has no such page", code="page_not_found")
                draw_pdf_page(
                    self.data.original(material), page_no, path, longest_side=_THUMB_SIDE if small else _FULL_SIDE,
                )
            return path
        stored = self._stored(material_id, page_no)
        path = self.data.safe_path(stored["image_path"]) if stored and stored["image_path"] else None
        if path is None or not path.is_relative_to(folder) or not path.is_file():
            raise ResourceNotFoundError("This page has no picture", code="page_image_unavailable")
        return path

    # Opening a lesson

    async def open_lesson(
        self, material_id: str, page_no: int, *, question: str = "", passages: Sequence[int] = (),
        region: Sequence[float] | None = None, character_id: str | None = None,
    ) -> dict[str, Any]:
        page = await asyncio.to_thread(self.page, material_id, page_no)
        await asyncio.to_thread(self.gateway.registry.resolve_role, "live")
        if not page.readable:
            await self._require_vision()
        request = await asyncio.to_thread(self._request, material_id, page, question, passages, region)
        async with self._opening:
            key = _key(material_id, page_no, request, character_id)
            known = await asyncio.to_thread(self._open_already, key)
            if known is not None:
                return known
            deck_id = str(uuid4())
            summary = {
                "kind": one_page.PAGE_PLAN, "key": key, "request": request, "page_no": page_no,
                "character_id": character_id,
            }
            await asyncio.to_thread(self._put_down, deck_id, material_id, page, summary)
            if page.readable:
                await asyncio.to_thread(self._begin, deck_id)
        await self.jobs.submit(
            "page_lesson", space_id=PAGE_DESK_ID, material_id=material_id, payload={"deck_id": deck_id},
        )
        return await asyncio.to_thread(self.lesson, deck_id)

    async def _require_vision(self) -> None:
        try:
            await asyncio.to_thread(self.gateway.registry.resolve_role, "vision")
        except ProviderConfigurationError as exc:
            raise CodedValueError("vision_model_missing", exc.public_detail) from None

    def _request(
        self, material_id: str, page: Page, question: str, passages: Sequence[int], region: Sequence[float] | None,
    ) -> dict[str, Any]:
        chosen = [number for number in dict.fromkeys(passages) if 1 <= number <= len(page.passages)]
        marked = [page.passages[number - 1].text for number in chosen]
        material = self._material(material_id)
        if region is not None and page.readable and self._kind(material) == "pdf":
            marked.append(pdf_region_text(self.data.original(material), page.page_no, region))
        return {
            "question": question.strip(),
            "marked": "\n".join(text for text in marked if text)[:1500],
            "passages": chosen,
            "region": list(region) if region is not None else None,
        }

    def _open_already(self, key: str) -> dict[str, Any] | None:
        """The same request again, from a double click or a second evening, leads to the same lesson."""
        for lesson in self.lessons():
            if lesson["key"] != key:
                continue
            if lesson["status"] == "failed":
                self.discard(lesson["id"], keep_file=True)
            elif lesson["lesson_status"] in {None, "active", "paused"}:
                return lesson
        return None

    def _put_down(self, deck_id: str, material_id: str, page: Page, summary: dict[str, Any], *, status="analyzing") -> dict:
        return self.repository.upsert_slide_deck(
            PAGE_DESK_ID,
            deck_id=deck_id,
            material_id=material_id,
            origin="uploaded",
            title=page.title or _i18n()["page_photo"],
            status=status,
            kp_ids=[point_id(material_id, page.page_no)],
            summary=summary,
            slides=[{
                "slide_no": 1,
                "title": page.title,
                "layout_kind": "visual" if page.has_picture else "bullets",
                "slide_spec": {
                    "slide_no": 1,
                    "title": page.title,
                    "subtitle": "",
                    "layout_kind": "visual" if page.has_picture else "bullets",
                    "bullets": [
                        {
                            "level": 0,
                            "text": (_figure_text(passage.text) if passage.figure else passage.text)[:360],
                            **({"bbox": list(passage.bbox)} if passage.bbox else {}),
                        }
                        for passage in page.passages if not _is_table(passage.text)
                    ],
                    "tables": [passage.text for passage in page.passages if _is_table(passage.text)][:2],
                    "images": [],
                    "has_page_image": page.has_picture,
                },
                "speaker_notes": page.notes[:4000],
                "source_ref": {"material_id": material_id, "page_no": page.page_no},
            }],
        )

    def _begin(self, deck_id: str) -> None:
        """Put the page into the classroom: its knowledge point, a first plan, a lesson."""
        deck = self.repository.get_slide_deck(PAGE_DESK_ID, deck_id)
        assert deck is not None
        summary, material_id, page_no = deck["summary"], deck["material_id"], deck["summary"]["page_no"]
        page = self.page(material_id, page_no)
        self._keep_page(material_id, page)
        kp_id = self._point(material_id, page)
        title = deck["title"]
        item_id = self.repository.ensure_deck_plan_item(
            PAGE_DESK_ID, deck_id, title=title, kp_ids=[kp_id], est_minutes=one_page.MINUTES,
        )
        marked = next((number for number in summary["request"]["passages"] if number in page.pointable), None)
        with self.repository.connection() as conn:
            elsewhere = believed_elsewhere(conn, PAGE_DESK_ID, kp_id)
        saved = self.repository.get_lesson_plan(PAGE_DESK_ID, item_id) or self.repository.save_lesson_plan(
            PAGE_DESK_ID, item_id, plan=one_page.first_plan(
                title=title, kp_id=kp_id, deck=deck, request=summary["request"], figures=page.figures,
                look_at=page.pointable.index(marked) + 1 if marked else None, elsewhere=elsewhere,
            ),
        )
        assert saved is not None
        profile = self.repository.get_learner_profile()
        tutor = self.tutors.resolve_active_character(
            summary.get("character_id") or get_setting(self.repository, "default_character_id", None),
        )
        self.repository.create_or_resume_lesson(
            PAGE_DESK_ID, item_id, lesson_plan_id=saved["id"], character_id=tutor.id if tutor else None,
            state={
                "stage": "opening",
                "deck_id": deck_id,
                "slide_no": 1,
                "pace": profile.get("pace", "normal") if profile else "normal",
                "style_id": initial_lesson_style(
                    profile=profile, tutor=tutor,
                    explicit_profile_fields=get_setting(self.repository, "learner_profile_explicit_fields", None),
                ),
            },
        )
        self.repository.update_slide_deck_status(PAGE_DESK_ID, deck_id, status="ready", error=None)

    def _keep_page(self, material_id: str, page: Page) -> None:
        """Store the text the tutor may quote and the picture the classroom shows."""
        stored = self._stored(material_id, page.page_no)
        picture = None
        if page.has_picture:
            picture = self.picture(material_id, page.page_no).relative_to(self.data.root).as_posix()
        self.data.save_page(
            self._material(material_id),
            {
                "page_no": page.page_no, "markdown": page.text, "quality": 1.0,
                "source": stored["source"] if stored else "text",
                "image_path": picture or (stored["image_path"] if stored else None),
            },
            [page.text[start:start + 2800] for start in range(0, max(len(page.text), 1), 2800)],
        )

    def _point(self, material_id: str, page: Page) -> str:
        kp_id, now = point_id(material_id, page.page_no), utcnow().isoformat()
        name = page.title or _i18n()["page_photo"]
        with self.repository.connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                """INSERT INTO units(id, space_id, title, ord)
                   SELECT ?, ?, ?, COUNT(*) FROM units WHERE space_id = ? ON CONFLICT(id) DO NOTHING""",
                (material_id, PAGE_DESK_ID, self._source(self._material(material_id))["title"], PAGE_DESK_ID),
            )
            conn.execute(
                """INSERT INTO knowledge_points(id, space_id, unit_id, name, norm_name, kind, summary, importance,
                       difficulty, ord, source_refs_json, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, 'concept', ?, 'core', 2, ?, ?, ?, ?)
                   ON CONFLICT(id) DO UPDATE SET status = 'active', updated_at = excluded.updated_at""",
                (kp_id, PAGE_DESK_ID, material_id, name, name.casefold(), _short(page.text, 200), page.page_no,
                 json.dumps([{"material_id": material_id, "page_no": page.page_no}]), now, now),
            )
        return kp_id

    # Working the lesson out while it runs

    async def _prepare(self, job: Job, report: ReportProgress) -> None:
        deck_id = str(job.payload.get("deck_id") or "")
        deck = await asyncio.to_thread(self.repository.get_slide_deck, PAGE_DESK_ID, deck_id)
        if deck is None:
            return  # The learner has thrown the page away in the meantime.
        if deck["status"] != "ready":
            await report(JobProgress(stage="page_read", progress=0.1))
            try:
                await self._read_with_eyes(deck)
            except CodedValueError as exc:
                await asyncio.to_thread(
                    self.repository.update_slide_deck_status, PAGE_DESK_ID, deck_id, status="failed", error=exc.code,
                )
                raise JobFailure(exc.code) from exc
        await report(JobProgress(stage="page_plan", progress=0.4))
        await self._work_out(deck_id)
        await report(JobProgress(stage="page_plan", progress=1.0))

    async def _read_with_eyes(self, deck: dict[str, Any]) -> None:
        """Read a photo or a scan, then open the lesson that waited for it."""
        material_id, page_no = deck["material_id"], deck["summary"]["page_no"]
        page = await asyncio.to_thread(self.page, material_id, page_no)
        request = deck["summary"]["request"]
        if not page.readable:
            picture = await asyncio.to_thread(self.picture, material_id, page_no)
            parts = [one_page.read_picture(self.gateway, await asyncio.to_thread(picture.read_bytes))]
            if request.get("region"):
                cut = await asyncio.to_thread(one_page.cut_out, picture, request["region"], margin=0.01)
                parts.append(one_page.read_picture(self.gateway, cut))
            try:
                text, *framed = await asyncio.gather(*parts)
            except ProviderConfigurationError as exc:
                missing = isinstance(exc, MissingRoleError)
                raise CodedValueError(
                    "vision_model_missing" if missing else "page_read_failed", exc.public_detail,
                ) from exc
            except (ProviderError, TimeoutError) as exc:
                raise CodedValueError("page_read_failed", "The picture could not be read.") from exc
            text = _unfenced(text)
            if _characters(text) < _READABLE:
                raise CodedValueError("page_unreadable", "Hardly anything on this picture can be read.")
            await asyncio.to_thread(self.data.save_page, await asyncio.to_thread(self._material, material_id), {
                "page_no": page_no, "markdown": text, "source": "vision", "quality": 1.0,
                "image_path": picture.relative_to(self.data.root).as_posix(),
            }, [])
            page = await asyncio.to_thread(self.page, material_id, page_no)
            if framed and _characters(framed[0]):
                request = {**request, "marked": _unfenced(framed[0])[:1500]}
        summary = {**deck["summary"], "request": request}
        await asyncio.to_thread(self._put_down, deck["id"], material_id, page, summary)
        await asyncio.to_thread(self._begin, deck["id"])

    async def _work_out(self, deck_id: str) -> None:
        lesson = await asyncio.to_thread(self.lesson, deck_id)
        saved = await asyncio.to_thread(
            self.repository.get_lesson_plan, PAGE_DESK_ID, lesson["plan_item_id"],
        ) if lesson["plan_item_id"] else None
        if saved is None or not saved["plan"].get("preparing") or lesson["lesson_status"] in {"done", "abandoned"}:
            return
        plan_id, plan = saved["id"], saved["plan"]

        async def revise(change) -> dict[str, Any]:
            revised = await asyncio.to_thread(
                self.repository.revise_lesson_plan, PAGE_DESK_ID, plan_id, change,
            )
            if revised is None:
                raise ResourceNotFoundError("The lesson was removed while it was worked out")
            return revised

        problem: str | None = None
        try:
            page, before, learner = await asyncio.to_thread(self._what_is_known, lesson)
            if plan["figures"] and await self._can_see():
                picture = await asyncio.to_thread(self.picture, lesson["material_id"], lesson["page_no"])
                figures = await one_page.read_figures(self.gateway, picture, plan["figures"])
                plan = await revise(lambda current: {**current, "figures": figures})
            brief = await one_page.work_out(
                self.gateway, page=page.text, before=before, notes=page.notes, request=plan["request"],
                figures=[{key: figure[key] for key in ("labels", "seen") if figure.get(key)} for figure in plan["figures"]],
                learner=learner,
            )
            plan = await revise(lambda current: one_page.with_brief(current, brief))
            await asyncio.to_thread(self._name, lesson, plan, brief)
            await one_page.add_questions(
                self.repository, self.gateway, PAGE_DESK_ID, plan_id, plan, brief["checks"],
            )
        except ResourceNotFoundError:
            return
        except ProviderError as exc:
            problem = provider_error_code(exc)
        except ValueError:
            problem = "page_plan_failed"
        finally:
            def settle(current: dict[str, Any]) -> dict[str, Any]:
                return {**current, "preparing": False, **({"problem": problem} if problem else {})}

            await asyncio.to_thread(self.repository.revise_lesson_plan, PAGE_DESK_ID, plan_id, settle)
        if problem:
            raise JobFailure(problem)

    async def _can_see(self) -> bool:
        roles = await asyncio.to_thread(self.gateway.registry.get_roles)
        return "vision" in roles

    def _what_is_known(self, lesson: Mapping[str, Any]) -> tuple[Page, str, dict[str, Any]]:
        material_id, page_no = lesson["material_id"], lesson["page_no"]
        page = self.page(material_id, page_no)
        before = ""
        if page_no > 1:
            earlier = self.page(material_id, page_no - 1)
            before = earlier.text if earlier.readable else ""
        kp_id = point_id(material_id, page_no)
        profile = self.repository.get_learner_profile() or {}
        with self.repository.connection() as conn:
            seen = [
                str(json.loads(row["item_json"]).get("stem") or "")[:200] for row in conn.execute(
                    """SELECT item_json FROM item_bank WHERE space_id = ? AND kp_id = ?
                       ORDER BY created_at DESC LIMIT 8""",
                    (PAGE_DESK_ID, kp_id),
                )
            ]
            wrong = open_misconceptions(conn, PAGE_DESK_ID, kp_id)
            elsewhere = believed_elsewhere(conn, PAGE_DESK_ID, kp_id)
        return page, before, {
            **({"level": profile["level"]} if profile.get("level") else {}),
            **({"held_wrongly_before": wrong} if wrong else {}),
            **({"believed_on_other_pages": elsewhere} if elsewhere else {}),
            **({"questions_seen": seen} if seen else {}),
        }

    def _name(self, lesson: Mapping[str, Any], plan: Mapping[str, Any], brief: Mapping[str, Any]) -> None:
        """Give the page the name of its idea wherever the learner meets it again."""
        now = utcnow().isoformat()
        with self.repository.connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                """UPDATE knowledge_points SET name = ?, norm_name = ?, summary = ?, pitfalls_json = ?, updated_at = ?
                   WHERE space_id = ? AND id = ?""",
                (brief["name"], brief["name"].casefold(), brief["summary"],
                 json.dumps(brief["misconceptions"], ensure_ascii=False), now, PAGE_DESK_ID,
                 plan["segments"][0]["kp_id"]),
            )
            conn.execute(
                "UPDATE plan_items SET title = ? WHERE space_id = ? AND id = ?",
                (brief["title"], PAGE_DESK_ID, lesson["plan_item_id"]),
            )
            conn.execute(
                "UPDATE slide_decks SET title = ?, updated_at = ? WHERE space_id = ? AND id = ?",
                (brief["title"], now, PAGE_DESK_ID, lesson["id"]),
            )

    # What is on the desk

    def lessons(self) -> list[dict[str, Any]]:
        with self.repository.connection() as conn:
            rows = conn.execute(
                """SELECT d.*, l.id AS lesson_id, l.status AS lesson_status, l.character_id AS tutor_id,
                          l.recap_json, l.state_json, m.filename, m.title AS material_title, m.meta_json,
                          EXISTS(SELECT 1 FROM lesson_events e WHERE e.lesson_id = l.id) AS started
                   FROM slide_decks d
                   LEFT JOIN lessons l ON l.space_id = d.space_id
                        AND l.plan_item_id = json_extract(d.summary_json, '$.plan_item_id')
                   LEFT JOIN materials m ON m.id = d.material_id
                   WHERE d.space_id = ? AND json_extract(d.summary_json, '$.kind') = ?
                   ORDER BY d.created_at DESC, d.rowid DESC""",
                (PAGE_DESK_ID, one_page.PAGE_PLAN),
            ).fetchall()
        return [self._lesson_of(dict(row)) for row in rows]

    def _lesson_of(self, row: dict[str, Any]) -> dict[str, Any]:
        summary = json.loads(row["summary_json"] or "{}")
        request = summary.get("request") or {}
        recap = json.loads(row["recap_json"] or "null") or {}
        source = self._source({
            "id": row["material_id"], "filename": row["filename"], "title": row["material_title"],
            **json.loads(row["meta_json"] or "{}"),
        }) if row["material_id"] else None
        return {
            "id": row["id"],
            "key": summary.get("key", ""),
            "status": {"ready": "ready", "failed": "failed"}.get(row["status"], "reading"),
            "error": row["error"],
            "title": row["title"],
            "question": request.get("question") or "",
            "marked": request.get("marked") or "",
            "material_id": row["material_id"],
            "page_no": int(summary.get("page_no") or 1),
            "source": source,
            "plan_item_id": summary.get("plan_item_id"),
            "lesson_id": row["lesson_id"],
            "lesson_status": row["lesson_status"],
            "started": bool(row["started"]),
            "tutor_id": row["tutor_id"] or summary.get("character_id"),
            "recap": recap.get("summary"),
            "believed": recap.get("believed"),
            "created_at": row["created_at"],
        }

    def lesson(self, deck_id: str) -> dict[str, Any]:
        found = next((lesson for lesson in self.lessons() if lesson["id"] == deck_id), None)
        if found is None:
            raise ResourceNotFoundError("This page lesson no longer exists", code="page_lesson_not_found")
        return found

    def due_reviews(self, now: datetime | None = None) -> int:
        with self.repository.connection() as conn:
            row = conn.execute(
                f"""SELECT COUNT(*) AS due FROM review_cards
                    WHERE space_id = ? AND COALESCE(due_at, '') <= ? AND {CARD_IS_ASKED}""",
                (PAGE_DESK_ID, (now or datetime.now(timezone.utc)).isoformat()),
            ).fetchone()
        return int(row["due"])

    def discard(self, deck_id: str, *, keep_file: bool = False) -> None:
        """Throw a page lesson away with everything it left behind, the file too when no other lesson uses it."""
        lesson = self.lesson(deck_id)
        kp_id = point_id(lesson["material_id"], lesson["page_no"]) if lesson["material_id"] else None
        with self.repository.connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if lesson["lesson_id"]:
                for table in ("evidence", "lesson_focus", "lesson_feedback_cards"):
                    conn.execute(
                        f"DELETE FROM {table} WHERE space_id = ? AND lesson_id = ?", (PAGE_DESK_ID, lesson["lesson_id"]),
                    )
                conn.execute(
                    """DELETE FROM learning_traces
                       WHERE space_id = ? AND json_extract(source_ref_json, '$.id') = ?""",
                    (PAGE_DESK_ID, lesson["lesson_id"]),
                )
            conn.execute(
                "DELETE FROM plan_items WHERE space_id = ? AND id = ?", (PAGE_DESK_ID, lesson["plan_item_id"]),
            )
            conn.execute("DELETE FROM slide_decks WHERE space_id = ? AND id = ?", (PAGE_DESK_ID, deck_id))
            left = conn.execute(
                "SELECT kp_ids_json FROM slide_decks WHERE space_id = ? AND material_id = ?",
                (PAGE_DESK_ID, lesson["material_id"]),
            ).fetchall()
            if kp_id and not any(kp_id in json.loads(row["kp_ids_json"]) for row in left):
                for table in ("kp_mastery", "misconceptions", "memory_facts", "learning_traces", "evidence"):
                    conn.execute(f"DELETE FROM {table} WHERE space_id = ? AND kp_id = ?", (PAGE_DESK_ID, kp_id))
                conn.execute("DELETE FROM knowledge_points WHERE space_id = ? AND id = ?", (PAGE_DESK_ID, kp_id))
            if not left and lesson["material_id"]:
                conn.execute("DELETE FROM units WHERE space_id = ? AND id = ?", (PAGE_DESK_ID, lesson["material_id"]))
        if not left and lesson["material_id"] and not keep_file:
            self.data.discard_unlinked_material(PAGE_DESK_ID, lesson["material_id"])

    async def as_course(self, deck_id: str) -> Course:
        """Start a course of its own from the file a page came from."""
        lesson = await asyncio.to_thread(self.lesson, deck_id)
        if not lesson["material_id"]:
            raise ResourceNotFoundError("The file of this page is gone", code="page_not_found")
        material = await asyncio.to_thread(self._material, lesson["material_id"])
        data = await asyncio.to_thread(self.data.original(material).read_bytes)
        kind = self._kind(material)
        name = lesson["title"] if kind in {"image", "text"} else str(material["title"])
        async with self._uploads:
            course = await asyncio.to_thread(self.data.create_course, CourseInput(name=_short(name, 80)))
            metadata = MaterialMetadata(role=material["role"])
            sample = lesson["title"]
            await asyncio.to_thread(
                self.data.store_uploads, course.id,
                [(material["filename"], data, metadata, sample, lesson["source"]["page_count"])],
                note_title=material["title"] if kind == "text" else None,
            )
        return course


def _slide_text(slide: Mapping[str, Any]) -> str:
    """The words on a slide without the notes of its author, which the learner cannot see."""
    parts = [f"# {slide['title']}" if slide.get("title") else "", slide.get("subtitle") or ""]
    parts += [bullet["text"] for bullet in slide.get("bullets") or ()]
    parts += list(slide.get("tables") or ())
    return "\n\n".join(part for part in parts if part)


def _page_of_pdf(path: Path, page_no: int) -> Page:
    try:
        read = read_pdf_page(path, page_no, most_blocks=_MOST_PASSAGES)
    except ValueError as exc:
        raise CodedValueError("material_damaged", "This page of the PDF cannot be opened.") from exc
    passages = tuple(Passage(block.text, block.bbox, block.figure) for block in read.blocks)
    top = [block for block in read.blocks if block.text and not block.figure and block.bbox[1] < 0.5][:4]
    heading = max(top, key=lambda block: block.height, default=None)
    first_line = (heading.text if heading else read.text).split("\n")[0]
    return Page(
        page_no=page_no,
        title=_short(first_line, 40),
        text=read.text,
        passages=passages,
        has_picture=True,
        readable=_characters(read.text) >= _READABLE,
    )


def _figure_text(labels: str) -> str:
    name = _i18n()["page_figure"]
    return f"{name}\uff1a{' '.join(labels.split())}" if labels.strip() else name


def _unfenced(text: str) -> str:
    return re.sub(r"\A\s*```[a-z]*\s*\n|\n\s*```\s*\Z", "", text).strip()


def _key(material_id: str, page_no: int, request: Mapping[str, Any], character_id: str | None) -> str:
    asked = [material_id, page_no, request["question"], request["marked"], request["region"], character_id]
    return hashlib.sha256(json.dumps(asked, ensure_ascii=False).encode()).hexdigest()[:32]
