from __future__ import annotations

import hashlib
import json
import re
import shutil
import unicodedata
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from app.analysis.exam_stats import resolve_recency_rule, season_index_for_month
from app.analysis.models import (
    Course,
    CourseInput,
    CourseMaterial,
    MaterialMetadata,
    map_source_kind_to_role,
)
from app.core.errors import ResourceNotFoundError
from app.models.domain import MaterialKind, StudySpace
from app.repositories.mixins.common import _to_db, utcnow
from app.repositories.question_bank import QuestionBank
from app.services.material_storage import build_material_storage_key
from app.services.repository import SQLiteRepository
from app.tracks.loader import get_track
from app.tracks.models import TrackPack

_KIND = {".pdf": "pdf", ".docx": "docx", ".pptx": "pptx", ".md": "markdown", ".txt": "text"}
_YEAR = re.compile(r"(?<!\d)(?:19|20)\d{2}(?!\d)")
_YM_RE = re.compile(r"(?P<year>(?:19|20)\d{2})\s*[-_/.\u5e74]\s*(?P<month>0?[1-9]|1[0-2])(?!\d)")
_SEASON_RE = re.compile(r"(?:(?P<year>(?:19|20)\d{2})\s*[-_/]?\s*)?[sS](?P<season>[1-9])(?!\d)")
_HAN_ORD = "\u7b2c"
_HAN_SET = "\u5957"
_HAN_PAPER = "\u5377"
_SET_NUM_RE = re.compile(
    r"(?:set|paper|form|booklet)\s*[-_#]?\s*([1-9]\d?(?!\d)|(?<![A-Za-z0-9])[A-C](?![A-Za-z0-9]))|"
    + f"(?:{_HAN_ORD}\\s*([1-9]\\d?(?!\\d))\\s*{_HAN_SET}|{_HAN_SET}\\s*([1-9]\\d?(?!\\d))|{_HAN_PAPER}\\s*([1-9]\\d?(?!\\d)))",
    re.IGNORECASE,
)
_SET_HAN_MAP = {"\u4e00": "1", "\u4e8c": "2", "\u4e09": "3", "\u56db": "4"}
_SET_HAN_RE = re.compile(
    f"(?:{_HAN_ORD}|{_HAN_PAPER}|{_HAN_SET})\\s*([" + "".join(_SET_HAN_MAP) + "])",
)
_PAST_TOKENS = ("past paper", "past_paper", "real exam", "\u771f\u9898")
_PRACTICE_EXAM_TOKENS = ("practice_exam", "simulated", "simulation", "\u6a21\u8003", "\u6a21\u62df")
_HOMEWORK_TOKENS = ("homework", "assignment", "\u4f5c\u4e1a")
_ERROR_SET_TOKENS = ("error_set", "wrong", "mistake", "\u9519\u9898")
_PRACTICE_TOKENS = ("practice", "exercise", "workbook", "drill", "\u7ec3\u4e60", "\u4e60\u9898")


def dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def suggest_role(filename: str, sample: str) -> str:
    title = Path(filename).stem.lower()
    if re.search(r"exam|past.paper|\u771f\u9898|\u8bd5\u5377|\u6a21\u8003|\u8003\u9898", title + " " + sample[:300].lower()):
        return "exam"
    if re.search(r"syllabus|\u8003\u7eb2|\u6559\u5b66\u5927\u7eb2", title):
        return "syllabus"
    if re.search(r"exercise|homework|\u4e60\u9898|\u4f5c\u4e1a|\u7ec3\u4e60", title):
        return "exercise"
    if re.search(r"notes?|\u7b14\u8bb0", title):
        return "notes"
    if Path(filename).suffix.lower() == ".pptx" or re.search(r"slides?|\u8bfe\u4ef6", title):
        return "slides"
    return "textbook"


def suggest_source_kind(filename: str, sample: str) -> str:
    """Heuristically classify a question file into a canonical source_kind."""
    haystack = (Path(filename).stem + " " + sample[:400]).casefold()
    if any(token in haystack for token in _ERROR_SET_TOKENS):
        return "error_set"
    if any(token in haystack for token in _HOMEWORK_TOKENS):
        return "homework"
    if any(token in haystack for token in _PRACTICE_EXAM_TOKENS):
        return "practice_exam"
    if any(token in haystack for token in _PAST_TOKENS):
        return "past_paper"
    if any(token in haystack for token in _PRACTICE_TOKENS):
        return "practice"
    if _YEAR.search(Path(filename).stem):
        return "past_paper"
    return "practice"


def detect_question_metadata(
    filename: str,
    sample: str,
    *,
    track_pack: TrackPack | None = None,
    subject_id: str | None = None,
) -> dict[str, Any]:
    """Auto-detect year, sitting/season, set_no, region, paper_variant, and source_kind."""
    stem = Path(filename).stem
    combined = f"{stem}\n{sample[:600]}"
    year: int | None = None
    sitting: str | None = None
    set_no: str | None = None
    region: str | None = None
    paper_variant: str | None = None

    season_match = _SEASON_RE.search(combined)
    ym_match = _YM_RE.search(combined)
    year_match = _YEAR.search(stem) or _YEAR.search(sample[:600])
    if year_match:
        year = int(year_match.group())

    recency_rule = resolve_recency_rule(track_pack, subject_id) if track_pack is not None else None
    if season_match:
        s_year = int(season_match.group("year")) if season_match.group("year") else year
        if s_year is not None:
            year = s_year
            sitting = f"{s_year}-S{season_match.group('season')}"
    elif ym_match:
        ym_year = int(ym_match.group("year"))
        ym_month = int(ym_match.group("month"))
        year = ym_year
        if recency_rule is not None and recency_rule.unit == "season":
            s_idx = season_index_for_month(ym_month, recency_rule.season_ranges)
            sitting = f"{ym_year}-S{s_idx + 1}"
        else:
            sitting = f"{ym_year}-{ym_month:02d}"

    set_match = _SET_NUM_RE.search(combined)
    if set_match:
        set_no = next((group for group in set_match.groups() if group), None)
    else:
        han_match = _SET_HAN_RE.search(combined)
        if han_match:
            set_no = _SET_HAN_MAP.get(han_match.group(1))

    if track_pack is not None and track_pack.variants:
        norm_combined = unicodedata.normalize("NFKC", combined).casefold()
        for variant in track_pack.variants:
            if (
                variant.id.casefold() in norm_combined
                or unicodedata.normalize("NFKC", variant.name).casefold() in norm_combined
            ):
                paper_variant = variant.id
                break
        for variant in track_pack.variants:
            for candidate_region in variant.regions or ():
                norm_region = unicodedata.normalize("NFKC", candidate_region).casefold()
                if norm_region and norm_region in norm_combined:
                    region = candidate_region
                    if paper_variant is None:
                        paper_variant = variant.id
                    break
            if region is not None:
                break

    return {
        "source_kind": suggest_source_kind(filename, sample),
        "year": year,
        "sitting": sitting,
        "set_no": set_no,
        "region": region,
        "paper_variant": paper_variant,
        "exam_name": stem[:120],
    }


def normalize_pages_text(pages: list[dict[str, Any]]) -> str:
    """Canonicalize document page text for deterministic content hashing."""
    normalized_pages: list[str] = []
    for page in sorted(pages, key=lambda entry: int(entry.get("page_no", 0))):
        raw = unicodedata.normalize("NFKC", str(page.get("markdown") or ""))
        raw = raw.replace("\r\n", "\n").replace("\r", "\n")
        lines = [re.sub(r"[ \t]+", " ", line).strip() for line in raw.split("\n")]
        cleaned = "\n".join(line for line in lines if line)
        normalized_pages.append(f"p{int(page.get('page_no', 0))}:{cleaned}")
    return "\n\f\n".join(normalized_pages)


def compute_content_hash(pages: list[dict[str, Any]]) -> str:
    return hashlib.sha256(normalize_pages_text(pages).encode("utf-8")).hexdigest()


def compute_text_hash(text: str) -> str:
    return compute_content_hash([{"page_no": 1, "markdown": text}])


# Single pages live in a course of their own, the same one on every start and after a restore.
PAGE_DESK_ID = str(uuid5(NAMESPACE_URL, "companion:page-desk"))


class CourseData:
    def __init__(self, repository: SQLiteRepository) -> None:
        self.repository = repository
        self.root = repository.settings.storage_root

    def courses(self) -> list[Course]:
        """List the planned courses. The page desk has no plan, goal or placement, so it is not one of them."""
        with self.repository.connection() as conn:
            rows = conn.execute(
                """SELECT id, name, goal, brief_json, track_id, subject_id FROM study_spaces
                   WHERE id != ? ORDER BY updated_at DESC, id""",
                (PAGE_DESK_ID,),
            ).fetchall()
        return [self._course(row) for row in rows]

    def open_page_desk(self, name: str) -> Course:
        """Return the course that keeps single pages, and create it with the first page."""
        now = utcnow().isoformat()
        with self.repository.connection() as conn:
            conn.execute(
                """INSERT INTO study_spaces(id, name, topic, goal, created_at, updated_at)
                   VALUES (?, ?, '', '', ?, ?) ON CONFLICT(id) DO NOTHING""",
                (PAGE_DESK_ID, name, now, now),
            )
        return self.course(PAGE_DESK_ID)

    def create_course(self, payload: CourseInput, *, draft_id: UUID | None = None) -> Course:
        now = utcnow()
        if draft_id is not None:
            course_id = str(uuid5(NAMESPACE_URL, f"companion:first-course:{draft_id}"))
            with self.repository.connection() as conn:
                conn.execute(
                    """INSERT INTO study_spaces(id, name, topic, goal, created_at, updated_at)
                       VALUES (?, ?, '', ?, ?, ?) ON CONFLICT(id) DO NOTHING""",
                    (course_id, payload.name, payload.goal, now.isoformat(), now.isoformat()),
                )
            return self.course(course_id)
        space = StudySpace(
            id=str(uuid4()), name=payload.name, goal=payload.goal, created_at=now, updated_at=now,
        )
        self.repository.upsert_space(space)
        return Course(id=space.id, name=space.name, goal=space.goal)

    def course(self, space_id: str) -> Course:
        with self.repository.connection() as conn:
            row = conn.execute(
                "SELECT id, name, goal, brief_json, track_id, subject_id FROM study_spaces WHERE id = ?",
                (space_id,),
            ).fetchone()
        if row is None:
            raise ResourceNotFoundError("Course not found")
        return self._course(row)

    def course_weighting_context(self, space_id: str) -> dict[str, Any]:
        """Load track, subject, region, variant, and reform year for a course."""
        with self.repository.connection() as conn:
            space = conn.execute(
                "SELECT track_id, subject_id FROM study_spaces WHERE id = ?", (space_id,),
            ).fetchone()
            if space is None:
                raise ResourceNotFoundError("Course not found")
            enrollment_row = conn.execute(
                "SELECT enrollment_json FROM course_enrollment WHERE space_id = ?", (space_id,),
            ).fetchone()
            profile_row = conn.execute(
                "SELECT profile_json FROM learner_profile WHERE id = 1",
            ).fetchone()
        enrollment = json.loads(enrollment_row["enrollment_json"] or "{}") if enrollment_row else {}
        profile = json.loads(profile_row["profile_json"] or "{}") if profile_row else {}
        track_id = enrollment.get("track_id") or space["track_id"]
        subject_id = enrollment.get("subject_id") or space["subject_id"]
        return {
            "track_id": track_id,
            "subject_id": subject_id,
            "learner_region": enrollment.get("region") or profile.get("region"),
            "learner_variant": enrollment.get("exam_variant") or profile.get("exam_variant"),
            "local_reform_year": enrollment.get("local_reform_year"),
            "track_pack": get_track(track_id) if track_id else None,
        }

    def update_course(self, space_id: str, payload: CourseInput) -> Course:
        existing = self.repository.get_space(space_id)
        if existing is None:
            raise ResourceNotFoundError("Course not found")
        self.repository.update_space_metadata(
            space_id=space_id, name=payload.name, topic=existing.topic, goal=payload.goal, updated_at=utcnow(),
        )
        return self.course(space_id)

    def delete_course(self, space_id: str) -> bool:
        self.course(space_id)
        for material in self.material_rows(space_id):
            self.original(material)
        paths = [self.safe_path(f"{folder}/{space_id}") for folder in ("spaces", "courses")]
        with self._stage_deletion(paths):
            if not self.repository.delete_space(space_id):
                raise ResourceNotFoundError("Course not found")
        return True

    def delete_material(self, space_id: str, material_id: str) -> bool:
        """Remove a file. What the student did with its questions stays, and so does everything other files hold."""
        from app.analysis.results import refresh_stats

        material = next((row for row in self.material_rows(space_id) if row["id"] == material_id), None)
        if material is None:
            raise ResourceNotFoundError("Material not found")
        paths = [self.original(material), self.images_dir(space_id, material_id)]
        with self._stage_deletion(paths):
            with self.repository.connection() as conn:
                conn.execute("BEGIN IMMEDIATE")
                questions = QuestionBank(conn, space_id)
                places = questions.unlink("i.material_id = ?", material_id)
                in_use = conn.execute("SELECT 1 FROM exam_items WHERE material_id = ?", (material_id,)).fetchone() is not None
                changed = conn.execute(
                    "DELETE FROM materials WHERE id = ? AND space_id = ?", (material_id, space_id),
                )
                if changed.rowcount != 1:
                    raise ResourceNotFoundError("Material not found")
                for point in conn.execute(
                    "SELECT id, source_refs_json FROM knowledge_points WHERE space_id = ?", (space_id,),
                ).fetchall():
                    refs = json.loads(point["source_refs_json"] or "[]")
                    kept = [ref for ref in refs if ref["material_id"] != material_id]
                    if len(kept) != len(refs):
                        in_use = True
                        conn.execute(
                            """UPDATE knowledge_points SET source_refs_json = ?,
                               status = CASE WHEN status = 'active' AND ? = 0 THEN 'archived' ELSE status END
                               WHERE space_id = ? AND id = ?""",
                            (dumps(kept), len(kept), space_id, point["id"]),
                        )
                if in_use:
                    questions.retire_unplaced(places, "file_deleted")
                    questions.follow_points()
                    refresh_stats(conn, space_id)
                    self._outdate_brief(conn, space_id)
        return True

    @staticmethod
    def _outdate_brief(conn, space_id: str) -> None:
        """The summary of the course stays, with counts that are right and a word that it is time to read again."""
        row = conn.execute("SELECT brief_json FROM study_spaces WHERE id = ?", (space_id,)).fetchone()
        brief = json.loads(row["brief_json"] or "null")
        if brief is None:
            return
        points, items = (conn.execute(f"SELECT COUNT(*) FROM {table} WHERE space_id = ?", (space_id,)).fetchone()[0] for table in (
            "(SELECT space_id FROM knowledge_points WHERE status = 'active')", "exam_items",
        ))
        brief.update(
            knowledge_point_count=points, item_count=items,
            warnings=[*(key for key in brief.get("warnings", []) if key != "materials_changed"), "materials_changed"],
        )
        conn.execute("UPDATE study_spaces SET brief_json = ? WHERE id = ?", (dumps(brief), space_id))

    def discard_unlinked_material(self, space_id: str, material_id: str) -> bool:
        """Remove a freshly staged duplicate material without touching course item_bank or stats."""
        material = next((row for row in self.material_rows(space_id) if row["id"] == material_id), None)
        if material is None:
            return False
        paths = [self.original(material), self.images_dir(space_id, material_id)]
        with self._stage_deletion(paths):
            with self.repository.connection() as conn:
                conn.execute("BEGIN IMMEDIATE")
                conn.execute(
                    "DELETE FROM materials WHERE id = ? AND space_id = ?",
                    (material_id, space_id),
                )
        return True

    @contextmanager
    def _stage_deletion(self, paths: list[Path]):
        staged = []
        try:
            for path in paths:
                if path.exists():
                    target = path.with_name(f".d-{uuid4().hex}{path.suffix}")
                    path.rename(target)
                    staged.append((path, target))
            yield
        except BaseException:
            for original, target in reversed(staged):
                target.rename(original)
            raise
        for _, target in staged:
            if target.is_dir():
                shutil.rmtree(target)
            else:
                target.unlink()

    @staticmethod
    def _course(row) -> Course:
        keys = row.keys()
        return Course(
            id=row["id"],
            name=row["name"],
            goal=row["goal"],
            kind="pages" if row["id"] == PAGE_DESK_ID else "course",
            brief=json.loads(row["brief_json"] or "null"),
            track_id=row["track_id"] if "track_id" in keys else None,
            subject_id=row["subject_id"] if "subject_id" in keys else None,
        )

    def materials(self, space_id: str) -> list[CourseMaterial]:
        self.course(space_id)
        return [self._material(row) for row in self.material_rows(space_id)]

    def material_rows(self, space_id: str) -> list[dict]:
        with self.repository.connection() as conn:
            rows = conn.execute(
                "SELECT * FROM materials WHERE space_id = ? ORDER BY created_at, id", (space_id,),
            ).fetchall()
        records = []
        for row in rows:
            record = dict(row)
            record.update(json.loads(record.pop("meta_json") or "{}"))
            records.append(record)
        return records

    def find_material_by_content_hash(self, space_id: str, content_hash: str) -> dict | None:
        for row in self.material_rows(space_id):
            if row.get("content_hash") == content_hash or row.get("raw_content_hash") == content_hash:
                return row
        return None

    def get_cached_segments(self, content_hash: str) -> dict[str, Any] | None:
        with self.repository.connection() as conn:
            row = conn.execute(
                "SELECT segments_json FROM paper_segment_cache WHERE content_hash = ?",
                (content_hash,),
            ).fetchone()
        return json.loads(row["segments_json"]) if row else None

    def put_cached_segments(self, content_hash: str, segments: dict[str, Any]) -> None:
        now = _to_db(utcnow())
        with self.repository.connection() as conn:
            conn.execute(
                """INSERT INTO paper_segment_cache(content_hash, segments_json, created_at)
                   VALUES (?, ?, ?)
                   ON CONFLICT(content_hash) DO UPDATE SET
                     segments_json = excluded.segments_json,
                     created_at = excluded.created_at""",
                (content_hash, dumps(segments), now),
            )

    @staticmethod
    def _material(row: dict) -> CourseMaterial:
        return CourseMaterial.model_validate(row)

    def store_uploads(
        self, space_id: str, uploads: list[tuple[str, bytes, MaterialMetadata, str, int]],
        *, note_title: str | None = None,
    ) -> list[CourseMaterial]:
        self.course(space_id)
        records = []
        files = []
        now = _to_db(utcnow())
        try:
            with self.repository.connection() as conn:
                conn.execute("BEGIN IMMEDIATE")
                for filename, data, metadata, sample, estimated_pages in uploads:
                    material_id = str(uuid4())
                    key = build_material_storage_key(space_id=space_id, material_id=material_id, filename=filename)
                    path = self.safe_path(key)
                    path.parent.mkdir(parents=True, exist_ok=True)
                    mapped_role = map_source_kind_to_role(metadata.source_kind)
                    if metadata.source_kind == "own_exam":
                        raise ValueError("own_exam must be submitted through the paper review workflow.")
                    role = metadata.role or mapped_role or suggest_role(filename, sample)
                    exam_year = _YEAR.search(filename)
                    meta = metadata.model_dump(exclude_none=True, exclude={"role"})
                    if role == "exam" and "year" not in meta and exam_year:
                        meta["year"] = int(exam_year.group())
                    meta["estimated_pages"] = estimated_pages
                    meta["raw_content_hash"] = hashlib.sha256(data).hexdigest()
                    title = note_title or Path(filename).stem[:120]
                    kind = MaterialKind.note.value if note_title else _KIND.get(path.suffix, "image")
                    with path.open("xb") as stream:
                        files.append(path)
                        stream.write(data)
                    conn.execute(
                        """INSERT INTO materials(id, space_id, title, kind, filename, storage_path,
                            created_at, updated_at, role, meta_json)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (material_id, space_id, title, kind, filename, key, now, now, role, dumps(meta)),
                    )
                    records.append(CourseMaterial.model_validate({
                        "id": material_id,
                        "filename": filename,
                        "title": title,
                        "role": role,
                        "parse_status": "pending",
                        **meta,
                    }))
                conn.execute("UPDATE study_spaces SET updated_at = ? WHERE id = ?", (now, space_id))
        except BaseException:
            for path in files:
                path.unlink(missing_ok=True)
            raise
        return records

    def update_material(self, space_id: str, material_id: str, payload: MaterialMetadata) -> CourseMaterial:
        with self.repository.connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT * FROM materials WHERE space_id = ? AND id = ?", (space_id, material_id),
            ).fetchone()
            if row is None:
                raise ResourceNotFoundError("Material not found")
            meta = json.loads(row["meta_json"] or "{}")
            updates = payload.model_dump(exclude_unset=True, exclude={"role"})
            if updates.get("source_kind") == "own_exam":
                raise ValueError("own_exam must be submitted through the paper review workflow.")
            meta.update(updates)
            mapped_role = map_source_kind_to_role(payload.source_kind) if payload.source_kind else None
            role = payload.role or mapped_role or row["role"]
            conn.execute(
                "UPDATE materials SET role = ?, meta_json = ?, updated_at = ? WHERE space_id = ? AND id = ?",
                (role, dumps(meta), _to_db(utcnow()), space_id, material_id),
            )
        return self._material({**dict(row), **meta, "role": role})

    def safe_path(self, key: str) -> Path:
        relative = Path(key)
        if relative.drive or relative.anchor or ".." in relative.parts:
            raise ValueError("Material storage path is invalid")
        path = self.root
        for part in relative.parts:
            path /= part
            if path.is_symlink() or path.is_junction():
                raise ValueError("Material storage path contains a link")
        if not path.resolve().is_relative_to(self.root):
            raise ValueError("Material storage path is invalid")
        return path

    def original(self, material: dict) -> Path:
        expected = build_material_storage_key(
            space_id=material["space_id"], material_id=material["id"], filename=material["filename"],
        )
        if material["storage_path"] != expected:
            raise ValueError("Material storage path is invalid")
        return self.safe_path(expected)

    def images_dir(self, space_id: str, material_id: str) -> Path:
        return self.safe_path(f"courses/{space_id}/pages/{material_id}")

    def get_page(self, material_id: str, number: int) -> dict:
        with self.repository.connection() as conn:
            row = conn.execute(
                """SELECT p.* FROM material_pages p JOIN materials m
                   ON p.material_id = m.id AND p.space_id = m.space_id
                   WHERE m.id = ? AND p.page_no = ?""",
                (material_id, number),
            ).fetchone()
        if row is None:
            raise ResourceNotFoundError("Page not found")
        return dict(row)

    def pages(self, space_id: str, material_id: str) -> list[dict]:
        with self.repository.connection() as conn:
            rows = conn.execute(
                """SELECT page_no, markdown, source, quality, image_path FROM material_pages
                   WHERE space_id = ? AND material_id = ? ORDER BY page_no""",
                (space_id, material_id),
            ).fetchall()
        return [dict(row) for row in rows]

    def slides_meta(self, space_id: str, material_id: str) -> list[dict[str, Any]] | None:
        slides_file = self.images_dir(space_id, material_id) / "slides.json"
        if not slides_file.is_file():
            return None
        try:
            loaded = json.loads(slides_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return loaded if isinstance(loaded, list) else None

    def sections(self, space_id: str, material_id: str) -> list[dict]:
        with self.repository.connection() as conn:
            rows = conn.execute(
                """SELECT id, parent_id, level, title, page_start, page_end, ord
                   FROM material_sections WHERE space_id = ? AND material_id = ? ORDER BY ord""",
                (space_id, material_id),
            ).fetchall()
        return [dict(row) for row in rows]

    def set_parse_state(self, material: dict, status: str, **changes) -> None:
        with self.repository.connection() as conn:
            self._save_parse_state(conn, material, status, changes)

    @staticmethod
    def _save_parse_state(conn, material: dict, status: str, changes: dict) -> None:
        row = conn.execute(
            "SELECT meta_json FROM materials WHERE id = ? AND space_id = ?",
            (material["id"], material["space_id"]),
        ).fetchone()
        if row is None:
            raise ResourceNotFoundError("Material not found")
        meta = json.loads(row["meta_json"] or "{}")
        meta.update(changes)
        conn.execute(
            "UPDATE materials SET parse_status = ?, meta_json = ? WHERE id = ? AND space_id = ?",
            (status, dumps(meta), material["id"], material["space_id"]),
        )

    def save_pages(
        self,
        material: dict,
        pages: list[dict],
        bookmarks: list,
        *,
        error: str | None = None,
        slides_meta: list[dict[str, Any]] | None = None,
    ) -> None:
        material_id, space_id = material["id"], material["space_id"]
        scanned = sum(page["quality"] == 0 for page in pages)
        readable_pages = [page for page in pages if page["quality"] > 0 and str(page.get("markdown", "")).strip()]
        changes: dict[str, Any] = {
            "page_count": len(pages),
            "scanned_pages": scanned,
            "bookmarks": bookmarks,
            "error": error,
            "indexed": False,
        }
        if slides_meta is not None:
            img_dir = self.images_dir(space_id, material_id)
            img_dir.mkdir(parents=True, exist_ok=True)
            (img_dir / "slides.json").write_text(dumps(slides_meta), encoding="utf-8")
            changes["has_structured_slides"] = True
        if readable_pages:
            changes["content_hash"] = compute_content_hash(readable_pages)
        with self.repository.connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("DELETE FROM material_pages WHERE space_id = ? AND material_id = ?", (space_id, material_id))
            conn.executemany(
                """INSERT INTO material_pages(material_id, space_id, page_no, markdown, source, quality, image_path)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                [(material_id, space_id, page["page_no"], page["markdown"], page["source"], page["quality"],
                  page["image_path"]) for page in pages],
            )
            self._save_parse_state(conn, material, "needs_vision" if scanned else "parsed", changes)

    def save_page(self, material: dict, page: dict, passages: list[str]) -> None:
        """Keep one page of a document whose other pages have not been read."""
        material_id, space_id, page_no = material["id"], material["space_id"], page["page_no"]
        now = _to_db(utcnow())
        with self.repository.connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                """INSERT INTO material_pages(material_id, space_id, page_no, markdown, source, quality, image_path)
                   VALUES (?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(material_id, page_no) DO UPDATE SET
                       markdown = excluded.markdown, source = excluded.source,
                       quality = excluded.quality, image_path = excluded.image_path""",
                (material_id, space_id, page_no, page["markdown"], page["source"], page["quality"], page["image_path"]),
            )
            conn.execute(
                "DELETE FROM chunks WHERE space_id = ? AND material_id = ? AND page_no = ?",
                (space_id, material_id, page_no),
            )
            conn.executemany(
                """INSERT INTO chunks(id, space_id, material_id, title, locator, content, sparse_terms, dense_vector,
                   metadata_json, created_at, page_no) VALUES (?, ?, ?, ?, ?, ?, '[]', '{}', '{}', ?, ?)""",
                [(str(uuid4()), space_id, material_id, material["title"], str(page_no), text, now, page_no)
                 for text in passages],
            )
            conn.execute(
                """UPDATE materials SET chunk_count =
                       (SELECT COUNT(*) FROM chunks WHERE space_id = ? AND material_id = ?)
                   WHERE id = ? AND space_id = ?""",
                (space_id, material_id, material_id, space_id),
            )

    def save_sections(self, material: dict, sections: list[dict]) -> None:
        material_id, space_id = material["id"], material["space_id"]
        with self.repository.connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("DELETE FROM material_sections WHERE space_id = ? AND material_id = ?", (space_id, material_id))
            conn.executemany(
                """INSERT INTO material_sections(id, material_id, space_id, parent_id, level, title,
                    page_start, page_end, ord) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                [(s["id"], material_id, space_id, s["parent_id"], s["level"], s["title"],
                  s["page_start"], s["page_end"], s["ord"]) for s in sections],
            )

    def save_chunks(
        self, material: dict, chunks: list[dict], embeddings: list[bytes | None], model: str | None,
        *, index_layout_version: int,
    ) -> None:
        material_id, space_id = material["id"], material["space_id"]
        now = _to_db(utcnow())
        with self.repository.connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("DELETE FROM chunks WHERE space_id = ? AND material_id = ?", (space_id, material_id))
            conn.executemany(
                """INSERT INTO chunks(id, space_id, material_id, title, locator, content, sparse_terms, dense_vector,
                   metadata_json, created_at, section_id, page_no, embedding, embedding_model)
                   VALUES (?, ?, ?, ?, ?, ?, '[]', '{}', '{}', ?, ?, ?, ?, ?)""",
                [(str(uuid4()), space_id, material_id, material["title"], str(c["page_no"]), c["content"],
                  now, c["section_id"], c["page_no"], vector, model)
                 for c, vector in zip(chunks, embeddings, strict=True)],
            )
            conn.execute(
                "UPDATE materials SET chunk_count = ? WHERE id = ? AND space_id = ?", (len(chunks), material_id, space_id),
            )
            row = conn.execute(
                "SELECT parse_status FROM materials WHERE id = ? AND space_id = ?", (material_id, space_id),
            ).fetchone()
            self._save_parse_state(conn, material, row["parse_status"], {
                "indexed": True, "embedding_model": model, "index_layout_version": index_layout_version,
            })
