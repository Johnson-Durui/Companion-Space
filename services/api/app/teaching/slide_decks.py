from __future__ import annotations

import asyncio
import json
import re
from collections.abc import Sequence
from dataclasses import asdict
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from typing import Any
from uuid import uuid4

from app.analysis.course_data import CourseData, dumps
from app.analysis.documents import (
    DocumentParser,
    ParsedPage,
    extract_slides_from_pages,
    parsed_slide_to_dict,
    validate_upload,
)
from app.analysis.indexing import INDEX_LAYOUT_VERSION, chunk_document
from app.analysis.item_verifier import ItemVerifier
from app.analysis.retrieval import retrieve_for_kp
from app.analysis.structure import build_sections
from app.core.config import APP_ROOT
from app.llm.errors import LLMOutputError
from app.llm.gateway import LLMGateway
from app.llm.prompts import data_block
from app.llm.tagged import parse_blocks
from app.providers.errors import MissingRoleError, ProviderError, provider_error_code
from app.repositories.mixins.common import utcnow
from app.services.jobs import Job, JobFailure, JobProgress, JobRunner, ReportProgress
from app.services.repository import SQLiteRepository
from app.teaching.planner import LessonPlanner, _valid_fallback_hints
from app.teaching.understanding import canonical_item_difficulty, canonical_item_type
from app.teaching.validators import answer_leaks, build_forbidden

_DECK_SUFFIXES = frozenset({".pptx", ".pdf"})
_IMAGE_MIMES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}
_VALID_LAYOUTS = frozenset({"cover", "section", "bullets", "two_column", "visual", "table", "summary"})
_VALID_GESTURES = frozenset({
    "wave", "explain", "point_list", "point_board", "glance_board",
    "write", "nod", "check_in", "think", "hint", "praise", "cheer",
    "comfort", "encourage", "shrug", "farewell",
})


class SlideDeckError(ValueError):
    """Structured error raised during slide deck ingestion, analysis, or lesson setup."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@lru_cache(maxsize=1)
def _i18n() -> dict[str, str]:
    path = APP_ROOT / "services/api/app/i18n/zh-CN.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _json_data(name: str, value: Any) -> str:
    return data_block(name, json.dumps(value, ensure_ascii=False, separators=(",", ":")))


def _parse_tagged_json(raw: str, tag_name: str) -> dict[str, Any]:
    roots = [node for node in parse_blocks(raw) if node.tag == tag_name]
    if len(roots) != 1:
        raise ValueError(f"Expected one <{tag_name}> block.")
    text = roots[0].text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.IGNORECASE).strip()
    parsed = json.loads(text)
    if not isinstance(parsed, dict):
        raise ValueError(f"<{tag_name}> payload must be a JSON object.")
    return parsed


def _normalize_slide_spec(raw: dict[str, Any], slide_no: int) -> dict[str, Any]:
    layout = str(raw.get("layout_kind") or "bullets").strip().lower()
    if layout not in _VALID_LAYOUTS:
        layout = "bullets"
    bullets: list[dict[str, Any]] = []
    for entry in raw.get("bullets") or ():
        if isinstance(entry, dict):
            text = str(entry.get("text") or "").strip()
            if not text:
                continue
            level = max(0, min(4, int(entry.get("level", 0) or 0)))
            bullet_item: dict[str, Any] = {"level": level, "text": text[:360]}
            bbox = entry.get("bbox")
            if (
                isinstance(bbox, (list, tuple))
                and len(bbox) == 4
                and all(isinstance(v, (int, float)) for v in bbox)
            ):
                bullet_item["bbox"] = [round(float(v), 4) for v in bbox]
            bullets.append(bullet_item)
        elif isinstance(entry, str) and entry.strip():
            bullets.append({"level": 0, "text": entry.strip()[:360]})

    tables = [
        str(tbl).strip()
        for tbl in (raw.get("tables") or ())
        if isinstance(tbl, str) and tbl.strip()
    ][:3]
    images = [
        img
        for img in (raw.get("images") or ())
        if isinstance(img, dict) and isinstance(img.get("rel_path"), str)
    ][:6]

    return {
        "slide_no": slide_no,
        "title": str(raw.get("title") or f"Slide {slide_no}").strip()[:200],
        "subtitle": str(raw.get("subtitle") or "").strip()[:240],
        "layout_kind": layout,
        "bullets": bullets[:12],
        "tables": tables,
        "images": images,
        "has_page_image": bool(raw.get("has_page_image")),
    }


def _normalize_ai_script(raw: Any, fallback_slide: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raw = {}
    spec = fallback_slide.get("slide_spec") if isinstance(fallback_slide.get("slide_spec"), dict) else fallback_slide
    bullets = spec.get("bullets") if isinstance(spec, dict) else []
    bullet_texts = [str(b.get("text") or "").strip() for b in (bullets or ()) if isinstance(b, dict) and b.get("text")]

    goal = str(raw.get("teaching_goal") or "").strip()[:280]
    if not goal:
        goal = str(spec.get("title") or fallback_slide.get("title") or "").strip()[:280]

    narration = [
        str(pt).strip()[:320]
        for pt in (raw.get("narration_points") or ())
        if isinstance(pt, str) and str(pt).strip()
    ][:6]
    if not narration and bullet_texts:
        narration = bullet_texts[:4]

    takeaways = [
        str(tk).strip()[:260]
        for tk in (raw.get("key_takeaways") or ())
        if isinstance(tk, str) and str(tk).strip()
    ][:4]
    if not takeaways and bullet_texts:
        takeaways = bullet_texts[:2]

    misconceptions = [
        str(mc).strip()[:260]
        for mc in (raw.get("misconception_callouts") or ())
        if isinstance(mc, str) and str(mc).strip()
    ][:3]

    cues: list[dict[str, Any]] = []
    for cue in raw.get("spotlight_cues") or ():
        if not isinstance(cue, dict):
            continue
        try:
            b_idx = int(cue.get("bullet_index") or 1)
        except (TypeError, ValueError):
            b_idx = 1
        gesture = str(cue.get("gesture") or "point_board").strip().lower()
        if gesture not in _VALID_GESTURES:
            gesture = "point_board"
        note = str(cue.get("note") or "").strip()[:160]
        cues.append({"bullet_index": max(1, min(12, b_idx)), "gesture": gesture, "note": note})
    if not cues and bullet_texts:
        cues = [
            {"bullet_index": idx, "gesture": "point_board" if idx == 1 else "point_list", "note": ""}
            for idx in range(1, min(4, len(bullet_texts)) + 1)
        ]

    return {
        "teaching_goal": goal,
        "narration_points": narration,
        "key_takeaways": takeaways,
        "misconception_callouts": misconceptions,
        "spotlight_cues": cues,
    }


def build_slide_block_spec(
    deck: dict[str, Any],
    slide_row: dict[str, Any],
    *,
    active_bullet: int | None = None,
    spotlight_bbox: Sequence[float] | None = None,
) -> dict[str, Any]:
    """Construct validated JSON spec for `<board type=\"slide\">` rendering."""
    spec = slide_row.get("slide_spec") if isinstance(slide_row.get("slide_spec"), dict) else {}
    ai_script = slide_row.get("ai_script") if isinstance(slide_row.get("ai_script"), dict) else {}
    source_ref = slide_row.get("source_ref") if isinstance(slide_row.get("source_ref"), dict) else {}
    slide_no = int(slide_row.get("slide_no") or 1)
    total_slides = max(1, int(deck.get("slide_count") or len(deck.get("slides") or ()) or 1))
    material_id = source_ref.get("material_id") or deck.get("material_id")
    page_no = int(source_ref.get("page_no") or slide_no) if material_id else None
    has_image = bool(material_id and spec.get("has_page_image"))

    payload: dict[str, Any] = {
        "deck_id": str(deck["id"]),
        "deck_title": str(deck.get("title") or ""),
        "slide_no": slide_no,
        "total_slides": total_slides,
        "title": str(spec.get("title") or slide_row.get("title") or f"Slide {slide_no}"),
        "subtitle": str(spec.get("subtitle") or ""),
        "layout_kind": str(slide_row.get("layout_kind") or spec.get("layout_kind") or "bullets"),
        "bullets": [
            {"level": int(b.get("level", 0) or 0), "text": str(b.get("text") or "")}
            for b in (spec.get("bullets") or ())
            if isinstance(b, dict) and str(b.get("text") or "").strip()
        ][:12],
        "tables": [str(tbl) for tbl in (spec.get("tables") or ()) if str(tbl).strip()][:2],
        "takeaways": [str(tk) for tk in (ai_script.get("key_takeaways") or ()) if str(tk).strip()][:3],
        "misconceptions": [str(mc) for mc in (ai_script.get("misconception_callouts") or ()) if str(mc).strip()][:2],
    }
    if material_id and page_no:
        payload["material_id"] = str(material_id)
        payload["page_no"] = page_no
        payload["has_image"] = has_image
    if active_bullet is not None and active_bullet >= 1:
        payload["active_bullet"] = int(active_bullet)
    if (
        spotlight_bbox is not None
        and len(spotlight_bbox) == 4
        and all(isinstance(v, (int, float)) for v in spotlight_bbox)
    ):
        payload["spotlight_bbox"] = [round(float(v), 4) for v in spotlight_bbox]
    return payload


def sync_material_slide_deck(
    course_data: CourseData,
    material: dict[str, Any],
    raw_slides: Sequence[dict[str, Any]],
) -> dict[str, Any]:
    """Create or update a slide_decks record from parsed PPTX or slide-role PDF pages."""
    space_id = str(material["space_id"])
    material_id = str(material["id"])
    title = str(material.get("title") or Path(str(material.get("filename") or "slides")).stem)[:160]
    slides_payload: list[dict[str, Any]] = []
    for idx, raw in enumerate(raw_slides, start=1):
        slide_no = int(raw.get("slide_no") or idx)
        spec = _normalize_slide_spec(raw, slide_no)
        slides_payload.append(
            {
                "slide_no": slide_no,
                "title": spec["title"],
                "layout_kind": spec["layout_kind"],
                "slide_spec": spec,
                "speaker_notes": str(raw.get("speaker_notes") or "").strip()[:4000],
                "source_ref": {"material_id": material_id, "page_no": slide_no},
            }
        )
    existing = course_data.repository.get_slide_deck_by_material(space_id, material_id)
    next_status = existing["status"] if existing and existing["status"] == "ready" else "pending"
    return course_data.repository.upsert_slide_deck(
        space_id,
        deck_id=existing["id"] if existing else None,
        material_id=material_id,
        origin="uploaded",
        title=title,
        status=next_status,
        slides=slides_payload,
    )


async def ingest_uploaded_deck(
    container: Any,
    space_id: str,
    *,
    filename: str,
    data: bytes,
    title: str | None = None,
) -> dict[str, Any]:
    """Validate, store, parse, index, and register an uploaded .pptx or slide .pdf immediately."""
    from app.analysis.models import MaterialMetadata

    course_data: CourseData = container.analysis.data
    repository: SQLiteRepository = container.repository
    gateway: LLMGateway = container.gateway

    await asyncio.to_thread(course_data.course, space_id)
    suffix = Path(filename or "").suffix.lower()
    if suffix not in _DECK_SUFFIXES:
        raise SlideDeckError("deck_unsupported_type", "Upload a .pptx or .pdf slide deck.")

    try:
        sample, page_count = await asyncio.to_thread(
            validate_upload,
            filename,
            data,
            container.settings.max_document_size_bytes,
            container.settings.max_pdf_pages,
        )
    except ValueError as exc:
        raise SlideDeckError("deck_invalid_file", str(exc)) from exc

    meta = MaterialMetadata(role="slides")
    async with container.analysis.mutation_lock:
        stored_list = await asyncio.to_thread(
            course_data.store_uploads,
            space_id,
            [(filename, data, meta, sample, page_count)],
        )
        stored = stored_list[0]
        if title and title.strip():
            with repository.connection() as conn:
                conn.execute(
                    "UPDATE materials SET title = ? WHERE space_id = ? AND id = ?",
                    (title.strip()[:120], space_id, stored.id),
                )
        material_rows = await asyncio.to_thread(course_data.material_rows, space_id)
        material = next((row for row in material_rows if row["id"] == stored.id), None)
        if material is None:
            raise SlideDeckError("deck_store_failed", "Uploaded slide material could not be located.")

    path = await asyncio.to_thread(course_data.original, material)
    image_dir = await asyncio.to_thread(course_data.images_dir, space_id, stored.id)
    parser = DocumentParser(max_pdf_pages=container.settings.max_pdf_pages)
    doc = await asyncio.to_thread(parser.parse, path, page_image_dir=image_dir, filename=filename)

    roles = await asyncio.to_thread(gateway.registry.get_roles)
    resolved_pages: list[ParsedPage] = []
    for page in doc.pages:
        if page.quality == 0 and page.image_path and "vision" in roles:
            img_path = Path(page.image_path)
            try:
                text = await gateway.transcribe_page(
                    await asyncio.to_thread(img_path.read_bytes),
                    mime=_IMAGE_MIMES.get(img_path.suffix.lower(), "image/jpeg"),
                    cache=True,
                )
            except (MissingRoleError, ProviderError):
                text = ""
            if text.strip():
                page = ParsedPage(
                    page_no=page.page_no,
                    markdown=text.strip(),
                    source="vision",
                    quality=1.0,
                    image_path=page.image_path,
                )
        resolved_pages.append(page)

    bookmarks = [asdict(b) for b in doc.bookmarks]
    serialized_pages = [
        {
            **asdict(page),
            "image_path": Path(page.image_path).relative_to(course_data.root).as_posix() if page.image_path else None,
        }
        for page in resolved_pages
    ]

    if doc.slides:
        raw_slides = [parsed_slide_to_dict(s) for s in doc.slides]
        by_no = {entry["page_no"]: entry for entry in serialized_pages}
        for slide_entry in raw_slides:
            matched_page = by_no.get(slide_entry["slide_no"])
            if matched_page and matched_page.get("source") == "vision" and not slide_entry.get("bullets"):
                derived = extract_slides_from_pages([matched_page])
                if derived:
                    slide_entry["title"] = derived[0]["title"]
                    slide_entry["bullets"] = derived[0]["bullets"]
            slide_entry.pop("preview_image_path", None)
            slide_entry["has_page_image"] = bool(matched_page and matched_page.get("image_path"))
    else:
        raw_slides = extract_slides_from_pages(serialized_pages)

    await asyncio.to_thread(
        course_data.save_pages,
        material,
        serialized_pages,
        bookmarks,
        slides_meta=raw_slides,
    )

    readable = tuple(page for page in resolved_pages if page.quality > 0)
    if readable:
        bm_tuple = tuple(doc.bookmarks)
        sections = await asyncio.to_thread(build_sections, stored.id, readable, bm_tuple)
        await asyncio.to_thread(course_data.save_sections, material, [asdict(s) for s in sections])
        chunks = await asyncio.to_thread(chunk_document, readable, sections, use_markdown_headings=not bm_tuple)
        vectors: list[bytes | None] = [None] * len(chunks)
        await asyncio.to_thread(
            course_data.save_chunks,
            material,
            [asdict(c) for c in chunks],
            vectors,
            None,
            index_layout_version=INDEX_LAYOUT_VERSION,
        )

    return await asyncio.to_thread(sync_material_slide_deck, course_data, material, raw_slides)


def _ensure_inferred_kps(
    repository: SQLiteRepository,
    space_id: str,
    deck: dict[str, Any],
    inferred_kps: list[dict[str, Any]],
    existing_kps: dict[str, dict[str, Any]],
) -> tuple[dict[str, str], list[str]]:
    """Map temp KP IDs (or create active KPs when course has none yet) and return (ref_map, active_kp_ids)."""
    ref_map: dict[str, str] = {kp_id: kp_id for kp_id in existing_kps}
    by_norm = {
        str(kp["name"]).strip().casefold(): kp_id
        for kp_id, kp in existing_kps.items()
    }
    created_ids: list[str] = []
    material_id = deck.get("material_id")
    now = utcnow().isoformat()
    unit_title = _i18n().get("deck_default_unit", "Unit 1")

    with repository.connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        unit_row = conn.execute(
            "SELECT id FROM units WHERE space_id = ? ORDER BY ord ASC LIMIT 1",
            (space_id,),
        ).fetchone()
        unit_id = str(unit_row["id"]) if unit_row is not None else None

        max_ord_row = conn.execute(
            "SELECT COALESCE(MAX(ord), 0) AS max_ord FROM knowledge_points WHERE space_id = ?",
            (space_id,),
        ).fetchone()
        next_ord = int(max_ord_row["max_ord"] or 0) + 1

        for raw_kp in inferred_kps[:6]:
            if not isinstance(raw_kp, dict):
                continue
            temp_id = str(raw_kp.get("temp_id") or "").strip()
            name = str(raw_kp.get("name") or "").strip()[:120]
            if not name:
                continue
            norm = name.casefold()
            if norm in by_norm:
                mapped = by_norm[norm]
                if temp_id:
                    ref_map[temp_id] = mapped
                continue

            if unit_id is None:
                unit_id = str(uuid4())
                conn.execute(
                    "INSERT INTO units(id, space_id, title, ord) VALUES (?, ?, ?, 1)",
                    (unit_id, space_id, str(deck.get("title") or unit_title)[:120]),
                )

            new_kp_id = str(uuid4())
            summary = str(raw_kp.get("summary") or name).strip()[:600]
            importance = str(raw_kp.get("importance") or "core").strip()
            if importance not in {"core", "important", "peripheral"}:
                importance = "core"
            difficulty = canonical_item_difficulty(raw_kp.get("difficulty"))
            pitfalls = [
                str(p).strip()[:200]
                for p in (raw_kp.get("pitfalls") or ())
                if isinstance(p, str) and str(p).strip()
            ][:5]
            slide_nos = [
                int(sn)
                for sn in (raw_kp.get("slide_nos") or ())
                if isinstance(sn, int) and sn >= 1
            ] or [1]
            source_refs = (
                [{"material_id": str(material_id), "page_no": sn} for sn in slide_nos[:4]]
                if material_id
                else []
            )

            conn.execute(
                """INSERT INTO knowledge_points(
                       id, space_id, unit_id, name, norm_name, kind, summary,
                       must_know_json, pitfalls_json, question_types_json,
                       importance, difficulty, assumed, ord, source_refs_json,
                       status, created_at, updated_at
                   ) VALUES (?, ?, ?, ?, ?, 'concept', ?, '[]', ?, '["choice"]', ?, ?, 0, ?, ?, 'active', ?, ?)""",
                (
                    new_kp_id,
                    space_id,
                    unit_id,
                    name,
                    norm,
                    summary,
                    dumps(pitfalls),
                    importance,
                    difficulty,
                    next_ord,
                    dumps(source_refs),
                    now,
                    now,
                ),
            )
            next_ord += 1
            by_norm[norm] = new_kp_id
            created_ids.append(new_kp_id)
            if temp_id:
                ref_map[temp_id] = new_kp_id

        # Ensure at least one KP exists for the deck even if model omitted inferred_kps
        if not existing_kps and not created_ids:
            if unit_id is None:
                unit_id = str(uuid4())
                conn.execute(
                    "INSERT INTO units(id, space_id, title, ord) VALUES (?, ?, ?, 1)",
                    (unit_id, space_id, str(deck.get("title") or unit_title)[:120]),
                )
            fallback_kp_id = str(uuid4())
            deck_title = str(deck.get("title") or "Slide Deck")[:120]
            source_refs = [{"material_id": str(material_id), "page_no": 1}] if material_id else []
            conn.execute(
                """INSERT INTO knowledge_points(
                       id, space_id, unit_id, name, norm_name, kind, summary,
                       must_know_json, pitfalls_json, question_types_json,
                       importance, difficulty, assumed, ord, source_refs_json,
                       status, created_at, updated_at
                   ) VALUES (?, ?, ?, ?, ?, 'concept', ?, '[]', '[]', '["choice"]', 'core', 2, 0, ?, ?, 'active', ?, ?)""",
                (
                    fallback_kp_id,
                    space_id,
                    unit_id,
                    deck_title,
                    deck_title.casefold(),
                    deck_title,
                    next_ord,
                    dumps(source_refs),
                    now,
                    now,
                ),
            )
            created_ids.append(fallback_kp_id)

    all_active = [*existing_kps.keys(), *created_ids]
    return ref_map, list(dict.fromkeys(all_active))


async def _verify_and_store_candidate_checks(
    repository: SQLiteRepository,
    gateway: LLMGateway,
    space_id: str,
    candidates: Sequence[dict[str, Any]],
    ref_map: dict[str, str],
    default_kp_id: str | None,
) -> dict[int, list[str]]:
    """Independently verify candidate check items via ItemVerifier and persist ONLY verified items."""
    if not candidates or not default_kp_id:
        return {}
    verifier = ItemVerifier(gateway)
    by_slide: dict[int, list[str]] = {}
    accepted_rows: list[tuple[str, str, str, int, dict[str, Any], int]] = []

    for raw in candidates[:6]:
        if not isinstance(raw, dict):
            continue
        raw_kp = str(raw.get("kp_id") or raw.get("kp_ref") or "").strip()
        kp_id = ref_map.get(raw_kp) or (raw_kp if raw_kp in ref_map.values() else default_kp_id)
        if not kp_id:
            continue
        item = dict(raw)
        if isinstance(item.get("options"), dict):
            item["options"] = [
                {"key": str(k).strip(), "text": str(v).strip()}
                for k, v in item["options"].items()
                if str(k).strip()
            ]
        item["kp_id"] = kp_id
        item["type"] = canonical_item_type(str(item.get("type") or "choice"))
        item["difficulty"] = canonical_item_difficulty(item.get("difficulty"))
        if not item.get("stem") or item.get("answer") is None or not item.get("solution"):
            continue
        if not LessonPlanner._canonicalize_objective(item):
            continue
        hints = _valid_fallback_hints(item.get("fallback_hints"))
        if hints is None:
            continue
        item["fallback_hints"] = hints
        item["forbidden"] = build_forbidden(item)
        if any(answer_leaks(hints[level], item["forbidden"]) for level in ("1", "2")):
            continue
        verify_payload = {
            key: item[key]
            for key in ("type", "stem", "options", "answer", "accepted")
            if key in item
        }
        try:
            verdict = await verifier.verify(verify_payload)
        except (LLMOutputError, ProviderError, ValueError):
            continue
        if verdict.get("status") != "verified":
            continue
        bank_id = str(uuid4())
        slide_no = max(1, int(raw.get("slide_no") or 1))
        stored_item = {
            key: item[key]
            for key in ("type", "difficulty", "stem", "options", "answer", "accepted", "solution", "fallback_hints")
            if key in item
        }
        stored_item["verify"] = verdict
        accepted_rows.append((bank_id, kp_id, item["type"], item["difficulty"], stored_item, slide_no))

    if accepted_rows:
        now = utcnow().isoformat()
        with repository.connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            for bank_id, kp_id, item_type, diff, stored_item, slide_no in accepted_rows:
                inserted = conn.execute(
                    """INSERT INTO item_bank(
                           id, space_id, kp_id, origin, purpose, type, difficulty,
                           item_json, verify_status, reserved, created_at
                       )
                       SELECT ?, space_id, id, 'generated', 'check', ?, ?, ?, 'verified', 0, ?
                       FROM knowledge_points WHERE space_id = ? AND id = ? AND status = 'active'""",
                    (bank_id, item_type, diff, dumps(stored_item), now, space_id, kp_id),
                )
                if inserted.rowcount == 1:
                    by_slide.setdefault(slide_no, []).append(bank_id)

    return by_slide


def _load_course_kps_and_bank(
    repository: SQLiteRepository,
    space_id: str,
    kp_filter: Sequence[str] | None = None,
) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    with repository.connection() as conn:
        kp_rows = conn.execute(
            """SELECT id, name, summary, importance, difficulty, pitfalls_json
               FROM knowledge_points WHERE space_id = ? AND status = 'active'
               ORDER BY ord ASC, id ASC""",
            (space_id,),
        ).fetchall()
        bank_rows = conn.execute(
            """SELECT id, kp_id, type, difficulty, item_json
               FROM item_bank
               WHERE space_id = ? AND verify_status = 'verified' AND reserved = 0
               ORDER BY created_at ASC LIMIT 40""",
            (space_id,),
        ).fetchall()

    filter_set = set(kp_filter) if kp_filter else None
    kps: dict[str, dict[str, Any]] = {}
    for row in kp_rows:
        if filter_set and row["id"] not in filter_set:
            continue
        kps[str(row["id"])] = {
            "id": str(row["id"]),
            "name": str(row["name"]),
            "summary": str(row["summary"]),
            "importance": str(row["importance"]),
            "difficulty": int(row["difficulty"]),
            "pitfalls": json.loads(row["pitfalls_json"] or "[]"),
        }

    bank_items: list[dict[str, Any]] = []
    for row in bank_rows:
        if kps and str(row["kp_id"]) not in kps:
            continue
        parsed = json.loads(row["item_json"] or "{}")
        bank_items.append(
            {
                "bank_id": str(row["id"]),
                "kp_id": str(row["kp_id"]),
                "type": str(row["type"]),
                "difficulty": row["difficulty"],
                "stem": str(parsed.get("stem") or "")[:300],
            }
        )
    return kps, bank_items


async def analyze_slide_deck(
    repository: SQLiteRepository,
    gateway: LLMGateway,
    course_data: CourseData,
    space_id: str,
    deck_id: str,
) -> dict[str, Any]:
    """Analyze an uploaded slide deck into per-slide scripts, takeaways, spotlight cues, and verified checks."""
    deck = await asyncio.to_thread(repository.get_slide_deck, space_id, deck_id)
    if deck is None:
        raise SlideDeckError("deck_not_found", "Slide deck was not found in this course.")
    slides = deck.get("slides") or []
    if not slides:
        raise SlideDeckError("deck_empty", "Slide deck has no extracted slides.")

    await asyncio.to_thread(
        repository.update_slide_deck_status,
        space_id,
        deck_id,
        status="analyzing",
        error=None,
    )

    course = await asyncio.to_thread(course_data.course, space_id)
    existing_kps, bank_items = await asyncio.to_thread(_load_course_kps_and_bank, repository, space_id)

    compact_slides = [
        {
            "slide_no": s["slide_no"],
            "title": s["title"],
            "layout_kind": s["layout_kind"],
            "bullets": [b.get("text") for b in (s["slide_spec"].get("bullets") or ()) if isinstance(b, dict)],
            "tables": s["slide_spec"].get("tables") or [],
            "speaker_notes": str(s.get("speaker_notes") or "")[:1200],
        }
        for s in slides[:40]
    ]
    variables = {
        "slide_deck_context": _json_data(
            "slide_deck",
            {
                "course_name": course.name,
                "course_goal": course.goal,
                "deck_title": deck["title"],
                "slide_count": len(slides),
                "existing_kps": list(existing_kps.values()),
                "slides": compact_slides,
            },
        ),
        "existing_items": _json_data("verified_items", bank_items[:20]),
    }

    try:
        parsed = await gateway.complete_tagged(
            "analysis",
            "analysis/slide_deck_analyze",
            variables,
            parse=lambda raw: _parse_tagged_json(raw, "deck_analysis"),
            cache=False,
            max_tokens=8192,
        )
    except ProviderError as exc:
        code = provider_error_code(exc)
        await asyncio.to_thread(repository.update_slide_deck_status, space_id, deck_id, status="failed", error=code)
        raise SlideDeckError(code, str(exc)) from exc
    except (LLMOutputError, ValueError, KeyError, TypeError) as exc:
        await asyncio.to_thread(
            repository.update_slide_deck_status,
            space_id,
            deck_id,
            status="failed",
            error="deck_analysis_invalid",
        )
        raise SlideDeckError("deck_analysis_invalid", f"Slide analysis output could not be parsed: {exc}") from exc

    inferred_kps = parsed.get("inferred_kps") if isinstance(parsed.get("inferred_kps"), list) else []
    ref_map, all_active_kps = await asyncio.to_thread(
        _ensure_inferred_kps,
        repository,
        space_id,
        deck,
        inferred_kps,
        existing_kps,
    )
    default_kp = all_active_kps[0] if all_active_kps else None

    candidate_checks = list(parsed.get("candidate_checks") or ()) if isinstance(parsed.get("candidate_checks"), list) else []
    for s_entry in parsed.get("slides") or ():
        if isinstance(s_entry, dict) and isinstance(s_entry.get("check_items"), list):
            for ci in s_entry["check_items"]:
                if isinstance(ci, dict):
                    candidate_checks.append({"slide_no": s_entry.get("slide_no", 1), **ci})
    verified_by_slide = await _verify_and_store_candidate_checks(
        repository,
        gateway,
        space_id,
        candidate_checks,
        ref_map,
        default_kp,
    )

    analyzed_by_no = {
        int(entry["slide_no"]): entry
        for entry in (parsed.get("slides") or ())
        if isinstance(entry, dict) and isinstance(entry.get("slide_no"), int)
    }

    existing_bank_by_kp: dict[str, list[str]] = {}
    for b_item in bank_items:
        existing_bank_by_kp.setdefault(b_item["kp_id"], []).append(b_item["bank_id"])

    deck_kp_order: list[str] = []
    page_updates: list[dict[str, Any]] = []
    for slide in slides:
        s_no = int(slide["slide_no"])
        raw_entry = analyzed_by_no.get(s_no, {})
        ai_script = _normalize_ai_script(raw_entry, slide)
        raw_refs = raw_entry.get("kp_refs") if isinstance(raw_entry.get("kp_refs"), list) else []
        mapped_kps = [
            ref_map[str(r)]
            for r in raw_refs
            if str(r) in ref_map
        ]
        if not mapped_kps and default_kp:
            mapped_kps = [default_kp]
        for kid in mapped_kps:
            if kid not in deck_kp_order:
                deck_kp_order.append(kid)

        check_ids = list(verified_by_slide.get(s_no, ()))
        if not check_ids and mapped_kps:
            reusable = existing_bank_by_kp.get(mapped_kps[0], [])
            if reusable:
                check_ids = [reusable[0]]

        page_updates.append(
            {
                "slide_no": s_no,
                "ai_script": ai_script,
                "kp_ids": mapped_kps,
                "check_item_ids": check_ids,
            }
        )

    await asyncio.to_thread(repository.update_slide_deck_pages_analysis, space_id, deck_id, page_updates)
    raw_summary = parsed.get("deck_summary") if isinstance(parsed.get("deck_summary"), dict) else {}
    summary = {
        "overview": str(raw_summary.get("overview") or "")[:600],
        "teaching_arc": str(raw_summary.get("teaching_arc") or "")[:400],
        "estimated_minutes": max(10, min(90, int(raw_summary.get("estimated_minutes") or 25))),
    }
    updated = await asyncio.to_thread(
        repository.update_slide_deck_status,
        space_id,
        deck_id,
        status="ready",
        error=None,
        summary=summary,
        kp_ids=deck_kp_order or all_active_kps[:4],
    )
    if updated is None:
        raise SlideDeckError("deck_not_found", "Slide deck disappeared during analysis.")
    return updated


async def generate_teaching_deck(
    repository: SQLiteRepository,
    gateway: LLMGateway,
    course_data: CourseData,
    space_id: str,
    *,
    title: str | None = None,
    kp_ids: Sequence[str] | None = None,
    plan_item_id: str | None = None,
    target_slides: int = 8,
) -> dict[str, Any]:
    """Synthesize a structured teaching PPT deck from course materials/KPs when the user has no PPT."""
    course = await asyncio.to_thread(course_data.course, space_id)
    requested_kps = list(kp_ids) if kp_ids else []
    item_title = title.strip() if isinstance(title, str) and title.strip() else ""

    if plan_item_id:
        item_row = await asyncio.to_thread(repository.get_plan_item, space_id, plan_item_id)
        if item_row is None:
            raise SlideDeckError("plan_item_not_found", "Study plan item was not found in this course.")
        if not requested_kps:
            requested_kps = list(item_row.get("kp_ids") or ())
        if not item_title:
            item_title = str(item_row.get("title") or "")

    kps_map, bank_items = await asyncio.to_thread(
        _load_course_kps_and_bank,
        repository,
        space_id,
        requested_kps or None,
    )
    if not kps_map and requested_kps:
        kps_map, bank_items = await asyncio.to_thread(_load_course_kps_and_bank, repository, space_id, None)

    excerpts: list[dict[str, Any]] = []
    if kps_map:
        for kid in list(kps_map.keys())[:5]:
            chunks = await asyncio.to_thread(retrieve_for_kp, repository, space_id=space_id, kp_id=kid, k=4)
            for chunk in chunks:
                excerpts.append(
                    {
                        "kp_id": kid,
                        "material_id": chunk.material_id,
                        "page_no": chunk.page_no,
                        "content": chunk.content[:1800],
                    }
                )
    else:
        materials = await asyncio.to_thread(course_data.material_rows, space_id)
        for mat in materials[:3]:
            pages = await asyncio.to_thread(course_data.pages, space_id, str(mat["id"]))
            for pg in pages[:6]:
                if str(pg.get("markdown") or "").strip():
                    excerpts.append(
                        {
                            "material_id": str(mat["id"]),
                            "page_no": int(pg["page_no"]),
                            "content": str(pg["markdown"])[:1800],
                        }
                    )

    if not excerpts and not kps_map:
        raise SlideDeckError(
            "deck_sources_missing",
            "Import course materials or notes first so the teacher has sources to build slides from.",
        )

    bounded_target = max(5, min(12, int(target_slides or 8)))
    variables = {
        "course_context": _json_data(
            "course",
            {
                "course_name": course.name,
                "course_goal": course.goal,
                "requested_title": item_title or course.name,
                "knowledge_points": list(kps_map.values())[:6],
            },
        ),
        "page_content": _json_data("sources", excerpts[:16]),
        "existing_items": _json_data("verified_items", bank_items[:16]),
        "slide_target_count": str(bounded_target),
    }

    try:
        generated = await gateway.complete_tagged(
            "analysis",
            "analysis/slide_deck_generate",
            variables,
            parse=lambda raw: _parse_tagged_json(raw, "generated_deck"),
            cache=False,
            max_tokens=8192,
        )
    except ProviderError as exc:
        raise SlideDeckError(provider_error_code(exc), str(exc)) from exc
    except (LLMOutputError, ValueError, KeyError, TypeError) as exc:
        raise SlideDeckError("deck_generate_invalid", f"Generated slide deck was invalid: {exc}") from exc

    raw_slides = generated.get("slides") if isinstance(generated.get("slides"), list) else []
    if not raw_slides:
        raise SlideDeckError("deck_generate_empty", "Generated slide deck contained no slides.")

    deck_title = str(item_title or generated.get("title") or course.name)[:160]
    ref_map, all_active_kps = await asyncio.to_thread(
        _ensure_inferred_kps,
        repository,
        space_id,
        {"title": deck_title, "material_id": excerpts[0].get("material_id") if excerpts else None},
        [],
        kps_map,
    )
    default_kp = all_active_kps[0] if all_active_kps else None

    candidate_checks = list(generated.get("candidate_checks") or ()) if isinstance(generated.get("candidate_checks"), list) else []
    for idx_s, s_entry in enumerate(raw_slides[:14], start=1):
        if isinstance(s_entry, dict) and isinstance(s_entry.get("check_items"), list):
            for ci in s_entry["check_items"]:
                if isinstance(ci, dict):
                    candidate_checks.append({"slide_no": s_entry.get("slide_no") or idx_s, **ci})
    verified_by_slide = await _verify_and_store_candidate_checks(
        repository,
        gateway,
        space_id,
        candidate_checks,
        ref_map,
        default_kp,
    )

    existing_bank_by_kp: dict[str, list[str]] = {}
    for b_item in bank_items:
        existing_bank_by_kp.setdefault(b_item["kp_id"], []).append(b_item["bank_id"])

    valid_kp_set = set(all_active_kps)
    slides_payload: list[dict[str, Any]] = []
    deck_kps: list[str] = []

    for idx, raw_s in enumerate(raw_slides[:14], start=1):
        if not isinstance(raw_s, dict):
            continue
        spec = _normalize_slide_spec(raw_s, idx)
        slide_kps = [
            str(k)
            for k in (raw_s.get("kp_ids") or ())
            if str(k) in valid_kp_set
        ]
        if not slide_kps and default_kp:
            slide_kps = [default_kp]
        for kid in slide_kps:
            if kid not in deck_kps:
                deck_kps.append(kid)

        raw_ai = raw_s.get("ai_script") if isinstance(raw_s.get("ai_script"), dict) else raw_s
        ai_script = _normalize_ai_script(raw_ai, {"slide_spec": spec, "title": spec["title"]})
        source_pages = raw_s.get("source_pages") if isinstance(raw_s.get("source_pages"), list) else []
        first_src = source_pages[0] if source_pages and isinstance(source_pages[0], dict) else {}
        source_ref = (
            {"material_id": str(first_src["material_id"]), "page_no": int(first_src.get("page_no") or 1)}
            if first_src.get("material_id")
            else {}
        )
        check_ids = list(verified_by_slide.get(idx, ()))
        if not check_ids and slide_kps:
            reusable = existing_bank_by_kp.get(slide_kps[0], [])
            if reusable:
                check_ids = [reusable[0]]

        slides_payload.append(
            {
                "slide_no": idx,
                "title": spec["title"],
                "layout_kind": spec["layout_kind"],
                "slide_spec": spec,
                "speaker_notes": str(raw_s.get("speaker_notes") or "")[:4000],
                "ai_script": ai_script,
                "kp_ids": slide_kps,
                "check_item_ids": check_ids,
                "source_ref": source_ref,
            }
        )

    summary = {
        "overview": str(generated.get("overview") or "")[:600],
        "estimated_minutes": max(10, min(90, int(generated.get("estimated_minutes") or 25))),
    }
    if plan_item_id:
        summary["plan_item_id"] = plan_item_id

    return await asyncio.to_thread(
        repository.upsert_slide_deck,
        space_id,
        origin="generated",
        title=deck_title,
        status="ready",
        kp_ids=deck_kps or all_active_kps[:4],
        summary=summary,
        slides=slides_payload,
    )


def export_deck_pptx(deck: dict[str, Any]) -> bytes:
    """Export any uploaded or AI-generated slide deck as a clean 16:9 .pptx binary."""
    from pptx import Presentation
    from pptx.util import Inches, Pt

    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank_layout = prs.slide_layouts[6]

    for slide_row in deck.get("slides") or ():
        spec = slide_row.get("slide_spec") if isinstance(slide_row.get("slide_spec"), dict) else {}
        ai_script = slide_row.get("ai_script") if isinstance(slide_row.get("ai_script"), dict) else {}
        slide = prs.slides.add_slide(blank_layout)

        title_box = slide.shapes.add_textbox(Inches(0.7), Inches(0.45), Inches(11.9), Inches(0.95))
        title_tf = title_box.text_frame
        title_tf.word_wrap = True
        p_title = title_tf.paragraphs[0]
        p_title.text = str(spec.get("title") or slide_row.get("title") or f"Slide {slide_row.get('slide_no', 1)}")
        p_title.font.size = Pt(28)
        p_title.font.bold = True

        top_in = 1.5
        subtitle = str(spec.get("subtitle") or "").strip()
        if subtitle:
            sub_box = slide.shapes.add_textbox(Inches(0.75), Inches(1.35), Inches(11.8), Inches(0.55))
            sub_tf = sub_box.text_frame
            sub_tf.word_wrap = True
            p_sub = sub_tf.paragraphs[0]
            p_sub.text = subtitle
            p_sub.font.size = Pt(16)
            top_in = 2.0

        bullets = spec.get("bullets") or []
        if bullets:
            body_box = slide.shapes.add_textbox(Inches(0.8), Inches(top_in), Inches(11.6), Inches(4.5))
            body_tf = body_box.text_frame
            body_tf.word_wrap = True
            for b_idx, bullet in enumerate(bullets):
                if not isinstance(bullet, dict) or not str(bullet.get("text") or "").strip():
                    continue
                para = body_tf.paragraphs[0] if b_idx == 0 else body_tf.add_paragraph()
                level = max(0, min(3, int(bullet.get("level", 0) or 0)))
                prefix = "  " * level + "• "
                para.text = prefix + str(bullet["text"]).strip()
                para.level = level
                para.font.size = Pt(20 if level == 0 else 17)

        notes_parts: list[str] = []
        raw_notes = str(slide_row.get("speaker_notes") or "").strip()
        if raw_notes:
            notes_parts.append(raw_notes)
        narration = ai_script.get("narration_points") or []
        if narration:
            notes_parts.append("\n".join(f"- {pt}" for pt in narration if isinstance(pt, str) and pt.strip()))
        takeaways = ai_script.get("key_takeaways") or []
        if takeaways:
            notes_parts.append("\n".join(f"* {tk}" for tk in takeaways if isinstance(tk, str) and tk.strip()))
        if notes_parts and slide.notes_slide and slide.notes_slide.notes_text_frame is not None:
            slide.notes_slide.notes_text_frame.text = "\n\n".join(notes_parts)

    buf = BytesIO()
    prs.save(buf)
    return buf.getvalue()


def _build_deck_aligned_lesson_plan(
    repository: SQLiteRepository,
    space_id: str,
    deck: dict[str, Any],
) -> dict[str, Any]:
    """Assemble a verified, source-grounded lesson_plan synchronized to deck slides and verified item_bank."""
    slides = deck.get("slides") or []
    if not slides:
        raise SlideDeckError("deck_empty", "Slide deck has no slides.")

    kp_ids = list(deck.get("kp_ids") or ())
    with repository.connection() as conn:
        if not kp_ids:
            rows = conn.execute(
                "SELECT id FROM knowledge_points WHERE space_id = ? AND status = 'active' ORDER BY ord ASC LIMIT 4",
                (space_id,),
            ).fetchall()
            kp_ids = [str(r["id"]) for r in rows]
        kp_meta: dict[str, dict[str, Any]] = {}
        if kp_ids:
            placeholders = ",".join("?" for _ in kp_ids)
            for row in conn.execute(
                f"SELECT id, name, summary, pitfalls_json FROM knowledge_points WHERE space_id = ? AND id IN ({placeholders})",
                (space_id, *kp_ids),
            ).fetchall():
                kp_meta[str(row["id"])] = {
                    "id": str(row["id"]),
                    "name": str(row["name"]),
                    "summary": str(row["summary"]),
                    "pitfalls": json.loads(row["pitfalls_json"] or "[]"),
                }
        bank_rows = conn.execute(
            """SELECT id, kp_id, origin, exam_item_id, purpose, type, difficulty, variant_of, item_json
               FROM item_bank
               WHERE space_id = ? AND verify_status = 'verified' AND reserved = 0
               ORDER BY created_at ASC""",
            (space_id,),
        ).fetchall()

    if not kp_meta:
        raise SlideDeckError("deck_kps_missing", "Analyze the slide deck first to extract knowledge points.")

    ordered_kps = [kid for kid in kp_ids if kid in kp_meta] or list(kp_meta.keys())
    slides_by_kp: dict[str, list[dict[str, Any]]] = {kid: [] for kid in ordered_kps}
    for s in slides:
        s_kps = [kid for kid in (s.get("kp_ids") or ()) if kid in kp_meta]
        target_kp = s_kps[0] if s_kps else ordered_kps[0]
        slides_by_kp[target_kp].append(s)

    # Ensure every segment KP has at least one slide; merge empty KPs if needed
    non_empty_kps = [kid for kid in ordered_kps if slides_by_kp.get(kid)]
    if not non_empty_kps:
        non_empty_kps = [ordered_kps[0]]
        slides_by_kp[ordered_kps[0]] = list(slides)

    hydrated_items: dict[str, dict[str, Any]] = {}
    checks_by_kp: dict[str, list[str]] = {kid: [] for kid in non_empty_kps}
    examples_by_kp: dict[str, list[dict[str, Any]]] = {kid: [] for kid in non_empty_kps}
    local_counter = 0

    for row in bank_rows:
        kid = str(row["kp_id"])
        if kid not in checks_by_kp:
            continue
        parsed_bank = LessonPlanner._bank_item(row)
        if parsed_bank is None:
            continue
        hints = _valid_fallback_hints(parsed_bank.get("fallback_hints"))
        if hints is None:
            parsed_bank["fallback_hints"] = {
                "1": "Review the key condition on the current slide.",
                "2": "Compare each step against the definition on the slide.",
            }
        parsed_bank["forbidden"] = build_forbidden(parsed_bank)
        if any(answer_leaks(parsed_bank["fallback_hints"][lvl], parsed_bank["forbidden"]) for lvl in ("1", "2")):
            continue

        if len(checks_by_kp[kid]) < 3:
            local_counter += 1
            local_id = f"c{local_counter}"
            parsed_bank["keypoints"] = [0]
            hydrated_items[local_id] = parsed_bank
            checks_by_kp[kid].append(local_id)
        elif parsed_bank.get("solution") and len(examples_by_kp[kid]) < 2:
            examples_by_kp[kid].append(parsed_bank)

    segments: list[dict[str, Any]] = []
    objectives: list[dict[str, str]] = []
    summary_points: list[str] = []
    est_minutes = max(10, int((deck.get("summary") or {}).get("estimated_minutes") or 25))
    seg_minutes = max(5, est_minutes // max(1, len(non_empty_kps)))

    for seg_idx, kid in enumerate(non_empty_kps, start=1):
        meta = kp_meta[kid]
        kp_slides = slides_by_kp[kid]
        slide_nos = [int(s["slide_no"]) for s in kp_slides]
        keypoints: list[str] = []
        misconceptions: list[str] = list(meta.get("pitfalls") or ())
        narration_outline: list[str] = []

        for s in kp_slides:
            spec = s.get("slide_spec") or {}
            ai_script = s.get("ai_script") or {}
            s_title = str(spec.get("title") or s.get("title") or f"Slide {s['slide_no']}")
            takeaways = [str(tk) for tk in (ai_script.get("key_takeaways") or ()) if str(tk).strip()]
            bullets = [str(b.get("text") or "") for b in (spec.get("bullets") or ()) if isinstance(b, dict) and b.get("text")]
            kp_line = f"[Slide {s['slide_no']}] {s_title}: " + (
                takeaways[0] if takeaways else (bullets[0] if bullets else meta["summary"])
            )
            keypoints.append(kp_line[:240])
            summary_points.extend(takeaways[:1] or bullets[:1])
            for mc in ai_script.get("misconception_callouts") or ():
                if isinstance(mc, str) and mc.strip() and mc.strip() not in misconceptions:
                    misconceptions.append(mc.strip())
            for np in ai_script.get("narration_points") or ():
                if isinstance(np, str) and np.strip():
                    narration_outline.append(f"(Slide {s['slide_no']}) {np.strip()}")

        if not keypoints:
            keypoints = [meta["summary"][:240] or meta["name"]]

        # Bind verified checks to taught keypoint indices cleanly
        seg_checks = checks_by_kp.get(kid, [])
        for c_offset, cid in enumerate(seg_checks):
            target_kp_idx = min(len(keypoints) - 1, c_offset)
            hydrated_items[cid]["keypoints"] = [target_kp_idx]

        outline_text = " ".join(narration_outline)[:800] or meta["summary"]
        approaches = [
            {"kind": "visual", "keypoint": "all", "outline": outline_text},
            {"kind": "intuition", "keypoint": "all", "outline": meta["summary"]},
            {"kind": "formal", "keypoint": "all", "outline": outline_text},
            {"kind": "contrast", "keypoint": "all", "outline": "; ".join(misconceptions[:3]) or meta["summary"]},
        ]

        material_id = deck.get("material_id")
        sources = (
            [{"material_id": str(material_id), "page_start": sn, "page_end": sn} for sn in slide_nos]
            if material_id
            else []
        )

        objectives.append({"kp_id": kid, "text": meta["summary"][:200] or meta["name"]})
        segments.append(
            {
                "id": f"s{seg_idx}",
                "kp_id": kid,
                "kind": "concept",
                "goal": meta["summary"][:240] or meta["name"],
                "est_minutes": seg_minutes,
                "keypoints": keypoints[:6],
                "slide_nos": slide_nos,
                "approaches": approaches,
                "examples": examples_by_kp.get(kid, []),
                "misconceptions": misconceptions[:5],
                "checks": seg_checks,
                "backfills": [],
                "sources": sources,
            }
        )

    deck_slides_index = {
        str(s["slide_no"]): {
            "slide_no": int(s["slide_no"]),
            "title": str(s.get("title") or ""),
            "layout_kind": str(s.get("layout_kind") or "bullets"),
            "slide_block_spec": build_slide_block_spec(deck, s),
            "speaker_notes": str(s.get("speaker_notes") or "")[:1500],
            "ai_script": s.get("ai_script") or {},
            "kp_ids": s.get("kp_ids") or [],
        }
        for s in slides
    }

    return {
        "title": str(deck.get("title") or "Slide Lecture"),
        "est_minutes": est_minutes,
        "deck_id": str(deck["id"]),
        "deck_slides": deck_slides_index,
        "objectives": objectives,
        "segments": segments,
        "practice": [],
        "wrap": {"summary_points": summary_points[:6], "cards": []},
        "items": hydrated_items,
    }


async def prepare_deck_lesson(
    container: Any,
    space_id: str,
    deck_id: str,
    *,
    auto_analyze: bool = True,
) -> tuple[str, dict[str, Any]]:
    """Prepare a verified PPT-driven lesson for a slide deck and return (plan_item_id, lesson_row)."""
    from app.learning.styles import STYLE_IDS, initial_lesson_style
    from app.services.settings_store import get_setting

    repository: SQLiteRepository = container.repository
    deck = await asyncio.to_thread(repository.get_slide_deck, space_id, deck_id)
    if deck is None:
        raise SlideDeckError("deck_not_found", "Slide deck not found in this course.")

    if deck["status"] != "ready" and auto_analyze:
        deck = await analyze_slide_deck(
            repository,
            container.gateway,
            container.analysis.data,
            space_id,
            deck_id,
        )

    est_minutes = max(10, int((deck.get("summary") or {}).get("estimated_minutes") or 25))
    plan_Data = await asyncio.to_thread(_build_deck_aligned_lesson_plan, repository, space_id, deck)
    kp_ids = [seg["kp_id"] for seg in plan_Data["segments"]]
    plan_item_id = await asyncio.to_thread(
        repository.ensure_deck_plan_item,
        space_id,
        deck_id,
        title=str(deck["title"]),
        kp_ids=kp_ids,
        est_minutes=est_minutes,
    )

    saved = await asyncio.to_thread(repository.get_lesson_plan, space_id, plan_item_id)
    if saved is None or (saved.get("plan") or {}).get("deck_id") != deck_id:
        saved = await asyncio.to_thread(
            repository.save_lesson_plan,
            space_id,
            plan_item_id,
            plan=plan_Data,
            verify_stats={
                "bank_items": len(plan_Data["items"]),
                "generated_items": 0,
                "verified_examples": sum(len(seg["examples"]) for seg in plan_Data["segments"]),
            },
        )
    if saved is None:
        raise SlideDeckError("deck_lesson_plan_failed", "Could not persist slide lesson plan.")

    profile = await asyncio.to_thread(repository.get_learner_profile)
    saved_character = await asyncio.to_thread(get_setting, repository, "default_character_id", None)
    tutor = await asyncio.to_thread(container.tutors.resolve_active_character, saved_character)
    character_id = tutor.id if tutor else None
    explicit_fields = await asyncio.to_thread(
        get_setting, repository, "learner_profile_explicit_fields", None,
    )
    raw_plan_style = saved["plan"].get("style_id")
    plan_style = raw_plan_style if isinstance(raw_plan_style, str) and raw_plan_style in STYLE_IDS else None

    lesson = await asyncio.to_thread(
        repository.create_or_resume_lesson,
        space_id,
        plan_item_id,
        lesson_plan_id=saved["id"],
        character_id=character_id,
        board=None,
        state={
            "stage": "opening",
            "deck_id": deck_id,
            "slide_no": 1,
            "pace": profile.get("pace", "normal") if profile else "normal",
            "style_id": initial_lesson_style(
                profile=profile,
                tutor=tutor,
                explicit_profile_fields=explicit_fields,
                plan_style=plan_style,
            ),
        },
    )
    if lesson is None:
        raise SlideDeckError("deck_lesson_open_failed", "Could not open slide classroom.")
    return plan_item_id, lesson


def register_deck_jobs(
    jobs: JobRunner,
    repository: SQLiteRepository,
    gateway: LLMGateway,
    course_data: CourseData,
) -> None:
    async def handle_deck_analyze(job: Job, report: ReportProgress) -> None:
        deck_id = job.payload.get("deck_id")
        if not job.space_id or not isinstance(deck_id, str):
            raise JobFailure("deck_not_found")
        await report(JobProgress(stage="deck_analyze", progress=0.1))
        try:
            await analyze_slide_deck(repository, gateway, course_data, job.space_id, deck_id)
            await report(JobProgress(stage="deck_analyze", progress=1.0))
        except SlideDeckError as exc:
            raise JobFailure(exc.code) from exc

    async def handle_deck_generate(job: Job, report: ReportProgress) -> None:
        if not job.space_id:
            raise JobFailure("course_not_found")
        await report(JobProgress(stage="deck_generate", progress=0.1))
        try:
            deck = await generate_teaching_deck(
                repository,
                gateway,
                course_data,
                job.space_id,
                title=job.payload.get("title"),
                kp_ids=job.payload.get("kp_ids"),
                plan_item_id=job.payload.get("plan_item_id"),
                target_slides=int(job.payload.get("target_slides") or 8),
            )
            job.payload["deck_id"] = deck["id"]
            await asyncio.to_thread(jobs.checkpoint, job)
            await report(JobProgress(stage="deck_generate", progress=1.0))
        except SlideDeckError as exc:
            raise JobFailure(exc.code) from exc

    jobs.register("deck_analyze", handle_deck_analyze)
    jobs.register("deck_generate", handle_deck_generate)
