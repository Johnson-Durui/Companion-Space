from __future__ import annotations

import asyncio
import uuid
from copy import deepcopy
from typing import TYPE_CHECKING, Any

from app.analysis.course_data import (
    CourseData,
    compute_content_hash,
    detect_question_metadata,
)
from app.analysis.item_verifier import ItemVerifier
from app.analysis.model_analysis import (
    map_exam_items,
    normalize_name,
    segment_exam,
    source_exam_packet,
)
from app.analysis.models import MaterialMetadata, map_source_kind_to_role
from app.analysis.results import CourseResults
from app.analysis.structure import has_section_body
from app.llm.errors import LLMOutputError
from app.providers.errors import MissingRoleError
from app.repositories.question_bank import bank_entry

if TYPE_CHECKING:
    from app.analysis.pipeline import AnalysisPipeline

_NAMESPACE = uuid.NAMESPACE_URL


def _stable_id(*parts: object) -> str:
    return uuid.uuid5(_NAMESPACE, "/".join(str(part) for part in parts)).hex


def page_windows(pages: list[dict], capacity: int = 6000):
    current = []
    length = 0
    for page in pages:
        text = page["markdown"]
        offset = 0
        while offset < len(text):
            budget = capacity - length
            stop = min(len(text), offset + budget)
            if stop < len(text):
                split = text.rfind("\n\n", offset + budget // 2, stop)
                if split != -1:
                    stop = split + 2
            piece = text[offset:stop]
            current.append({"page_no": page["page_no"], "markdown": piece})
            length += len(piece)
            offset = stop
            if length >= capacity or offset < len(text):
                if any(has_section_body(piece["markdown"]) for piece in current):
                    yield current
                current, length = [], 0
    if any(has_section_body(piece["markdown"]) for piece in current):
        yield current


def material_context(material: dict) -> dict:
    keys = (
        "id", "title", "role", "source_kind", "year", "exam_name",
        "has_answers", "region", "paper_variant", "sitting", "set_no",
    )
    return {key: material.get(key) for key in keys}


def reserve_latest_paper(
    papers: list[dict],
    *,
    locked_reserved_paper_id: str | None = None,
) -> set[str]:
    """Reserve the latest complete past paper while never disrupting an active practice exam."""
    if locked_reserved_paper_id:
        locked = next((p for p in papers if p["id"] == locked_reserved_paper_id), None)
        if locked is not None:
            for paper in papers:
                paper["reserved_for_mock"] = paper is locked
            return {locked["id"]}
    eligible = [
        p for p in papers
        if (p.get("source_kind") or "past_paper") == "past_paper"
        and p.get("year") is not None
        and p.get("complete", True)
    ]
    latest = max(eligible, key=lambda p: (p["year"], p["id"])) if len(eligible) >= 3 else None
    for paper in papers:
        paper["reserved_for_mock"] = paper is latest
    return {latest["id"]} if latest else set()


def _rebind_cached_packet(
    cached: dict[str, Any],
    *,
    course_id: str,
    material: dict[str, Any],
) -> dict[str, Any]:
    """Rebind cached segmented paper & items deterministically onto a target material."""
    packet = deepcopy(cached)
    material_id = str(material["id"])
    paper = packet["paper"]
    paper_name = str(material.get("exam_name") or paper.get("name") or material.get("title") or "Exam")
    year = material.get("year") if material.get("year") is not None else paper.get("year")
    year_text = str(year) if year is not None else ""
    paper_id = _stable_id("paper", course_id, material_id, paper_name, year_text)
    paper.update(
        id=paper_id,
        material_id=material_id,
        name=paper_name,
        year=year,
        reserved_for_mock=False,
    )
    id_remap: dict[str, str] = {}
    for item in packet["items"]:
        old_id = item["id"]
        new_id = _stable_id("item", course_id, material_id, item["no"], normalize_name(item["stem"]))
        id_remap[old_id] = new_id
    for item in packet["items"]:
        item["id"] = id_remap[item["id"]]
        item["material_id"] = material_id
        item["paper_id"] = paper_id
        if item.get("parent_item_id") in id_remap:
            item["parent_item_id"] = id_remap[item["parent_item_id"]]
        item["page_refs"] = [
            {"material_id": material_id, "page_no": int(ref["page_no"])}
            for ref in item.get("page_refs", [])
        ]
        item.setdefault("kp_ids", [])
    return packet


async def segment_with_cache(
    data: CourseData,
    gateway,
    *,
    course_id: str,
    material: dict[str, Any],
    pages: list[dict[str, Any]],
) -> tuple[dict[str, Any], bool]:
    """Segment an exam/exercise document using content-hash cache to avoid redundant LLM calls.

    A paper that was read only in part is read again; the better of the two results counts.
    """
    context = material_context(material)
    sourced = source_exam_packet(gateway, course_id=course_id, material=context, pages=pages)
    if sourced is not None:
        return sourced, False
    content_hash = compute_content_hash(pages)
    cached = await asyncio.to_thread(data.get_cached_segments, content_hash)
    known = _rebind_cached_packet(cached, course_id=course_id, material=material) if cached is not None else None
    if known is not None and known.get("complete", True):
        return known, True
    try:
        packet = await segment_exam(
            gateway,
            course_id=course_id,
            material=context,
            pages=pages,
        )
    except LLMOutputError:
        if known is None:
            raise
        return known, True
    if known is not None and len(known["items"]) > len(packet["items"]):
        return known, True
    await asyncio.to_thread(data.put_cached_segments, content_hash, packet)
    return packet, False


def build_paper_record(material: dict[str, Any], packet: dict[str, Any]) -> dict[str, Any]:
    source_kind = material.get("source_kind") or ("past_paper" if material["role"] == "exam" else "practice")
    raw_paper, read_completely = packet["paper"], packet.get("complete", True)
    return {
        **raw_paper,
        "read_completely": read_completely,
        "complete": read_completely and not material.get("scanned_pages"),
        "name": material.get("exam_name") or raw_paper.get("name") or material.get("title") or "Exam",
        "year": material.get("year") if material.get("year") is not None else raw_paper.get("year"),
        "source_kind": source_kind,
        "region": material.get("region"),
        "paper_variant": material.get("paper_variant"),
        "sitting": material.get("sitting"),
        "set_no": material.get("set_no"),
    }


def _reuse_existing_mappings(
    items: list[dict[str, Any]],
    *,
    active_kp_ids: set[str],
    by_id: dict[str, list[str]],
    by_signature: dict[tuple[str, str], list[str]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Partition items into (already_mapped, needs_mapping) while keeping existing mappings intact."""
    kept: list[dict[str, Any]] = []
    needs_mapping: list[dict[str, Any]] = []
    for item in items:
        existing_kps = by_id.get(item["id"])
        if existing_kps is None:
            existing_kps = by_signature.get((normalize_name(item["stem"]), item["type"]))
        valid_existing = [kp for kp in (existing_kps or ()) if kp in active_kp_ids]
        if valid_existing:
            kept.append({**item, "kp_ids": valid_existing})
        else:
            needs_mapping.append(item)
    return kept, needs_mapping


async def known_places(
    results: CourseResults, space_id: str, items: list[dict[str, Any]], active: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Split questions into those that have their knowledge points already and those that still need them."""
    by_id, by_signature = await asyncio.to_thread(results.existing_item_mappings, space_id)
    return _reuse_existing_mappings(
        items, active_kp_ids={point["id"] for point in active}, by_id=by_id, by_signature=by_signature,
    )


def checkable(items: list[dict[str, Any]], *, version_gate: bool) -> list[dict[str, Any]]:
    """Questions that ask something themselves and whose rule is in force."""
    outdated = {"superseded", "unknown"} if version_gate else {"superseded"}
    parents = {item["parent_item_id"] for item in items if item.get("parent_item_id")}
    return [
        item for item in items
        if item["id"] not in parents and (item.get("rule_status") or "current") not in outdated
    ]


def use_decisions(
    items: list[dict[str, Any]], decisions: dict[str, dict[str, Any]], *, version_gate: bool,
) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """Note on every question what the check of its answer said, and return those with a verified answer."""
    verified = []
    for item in checkable(items, version_gate=version_gate):
        decision = decisions.get(item["id"], {})
        if decision.get("status") == "verified":
            verified.append((item, decision))
            item["answer_status"] = "official_verified" if item.get("answer") else "solved_verified"
        elif decision.get("status") == "disputed" and item.get("answer"):
            item["answer_status"] = "official_disputed"
    return verified


async def import_questions_incremental(
    pipeline: AnalysisPipeline,
    space_id: str,
    *,
    filename: str,
    raw_bytes: bytes,
    sample: str,
    estimated_pages: int,
    metadata: MaterialMetadata,
    confirm_metadata: bool = True,
    verify_items: bool = True,
) -> dict[str, Any]:
    """Incrementally import a question file with content-hash caching and idempotent deduplication."""
    data, gateway = pipeline.data, pipeline.gateway
    results = CourseResults(data)
    weighting_ctx = await asyncio.to_thread(data.course_weighting_context, space_id)
    track_pack = weighting_ctx.get("track_pack")
    detected = detect_question_metadata(
        filename,
        sample,
        track_pack=track_pack,
        subject_id=weighting_ctx.get("subject_id"),
    )

    resolved_source_kind = metadata.source_kind or detected["source_kind"]
    if resolved_source_kind == "own_exam":
        raise ValueError("own_exam must be submitted through the paper review workflow.")
    resolved_role = metadata.role or map_source_kind_to_role(resolved_source_kind) or "exercise"
    merged_meta = MaterialMetadata(
        role=resolved_role,
        source_kind=resolved_source_kind,
        year=metadata.year if metadata.year is not None else detected["year"],
        exam_name=metadata.exam_name or detected["exam_name"],
        has_answers=metadata.has_answers,
        region=metadata.region or detected["region"],
        paper_variant=metadata.paper_variant or detected["paper_variant"],
        sitting=metadata.sitting or detected["sitting"],
        set_no=metadata.set_no or detected["set_no"],
    )

    if not confirm_metadata:
        return {
            "status": "needs_confirmation",
            "detected_metadata": merged_meta.model_dump(),
            "deduplicated": False,
            "cache_hit": False,
            "material_id": None,
            "paper_id": None,
            "items_count": 0,
            "reused_mappings_count": 0,
            "newly_mapped_count": 0,
        }

    # Check if an identical file (by raw bytes or normalized text hash) was already imported in this course.
    import hashlib

    raw_hash = hashlib.sha256(raw_bytes).hexdigest()
    existing_mat = await asyncio.to_thread(data.find_material_by_content_hash, space_id, raw_hash)
    if existing_mat is not None:
        await asyncio.to_thread(data.update_material, space_id, existing_mat["id"], merged_meta)
        with data.repository.connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            paper_row = conn.execute(
                "SELECT id FROM exam_papers WHERE space_id = ? AND material_id = ?",
                (space_id, existing_mat["id"]),
            ).fetchone()
            if paper_row is not None:
                conn.execute(
                    """UPDATE exam_papers SET name = ?, year = ?, source_kind = ?,
                       region = ?, paper_variant = ?, sitting = ?, set_no = ?
                       WHERE space_id = ? AND id = ?""",
                    (
                        merged_meta.exam_name, merged_meta.year, merged_meta.source_kind,
                        merged_meta.region, merged_meta.paper_variant, merged_meta.sitting,
                        merged_meta.set_no, space_id, paper_row["id"],
                    ),
                )
        await asyncio.to_thread(results.recompute_stats, space_id)
        existing_items = [
            item for item in await asyncio.to_thread(results.exam_items, space_id, kp_id=None, unmapped=False)
            if any(ref.material_id == existing_mat["id"] for ref in item.page_refs)
        ]
        paper_id = paper_row["id"] if paper_row is not None else None
        report = await asyncio.to_thread(results.exam_report, space_id)
        return {
            "status": "imported",
            "detected_metadata": merged_meta.model_dump(),
            "deduplicated": True,
            "cache_hit": True,
            "material_id": existing_mat["id"],
            "paper_id": paper_id,
            "items_count": len(existing_items),
            "reused_mappings_count": sum(1 for item in existing_items if item.kp_ids),
            "newly_mapped_count": 0,
            "report": report.model_dump(),
        }

    stored_list = await asyncio.to_thread(
        data.store_uploads,
        space_id,
        [(filename, raw_bytes, merged_meta, sample, estimated_pages)],
    )
    material_id = stored_list[0].id
    material_rows = await asyncio.to_thread(data.material_rows, space_id)
    material = next(row for row in material_rows if row["id"] == material_id)
    await pipeline._parse(material)
    material_rows = await asyncio.to_thread(data.material_rows, space_id)
    material = next(row for row in material_rows if row["id"] == material_id)
    pages = await asyncio.to_thread(data.pages, space_id, material_id)
    readable_pages = [p for p in pages if p["quality"] > 0 and p["markdown"].strip()]
    if not readable_pages:
        return {
            "status": "needs_vision",
            "detected_metadata": merged_meta.model_dump(),
            "deduplicated": False,
            "cache_hit": False,
            "material_id": material_id,
            "paper_id": None,
            "items_count": 0,
            "reused_mappings_count": 0,
            "newly_mapped_count": 0,
        }

    # Check normalized content hash deduplication across existing course materials (excluding self).
    content_hash = compute_content_hash(readable_pages)
    duplicate = next(
        (row for row in material_rows if row["id"] != material_id and row.get("content_hash") == content_hash),
        None,
    )
    if duplicate is not None:
        await asyncio.to_thread(data.discard_unlinked_material, space_id, material_id)
        await asyncio.to_thread(data.update_material, space_id, duplicate["id"], merged_meta)
        await asyncio.to_thread(results.recompute_stats, space_id)
        with data.repository.connection() as conn:
            paper_row = conn.execute(
                "SELECT id FROM exam_papers WHERE space_id = ? AND material_id = ?",
                (space_id, duplicate["id"]),
            ).fetchone()
        existing_items = [
            item for item in await asyncio.to_thread(results.exam_items, space_id, kp_id=None, unmapped=False)
            if any(ref.material_id == duplicate["id"] for ref in item.page_refs)
        ]
        report = await asyncio.to_thread(results.exam_report, space_id)
        return {
            "status": "imported",
            "detected_metadata": merged_meta.model_dump(),
            "deduplicated": True,
            "cache_hit": True,
            "material_id": duplicate["id"],
            "paper_id": paper_row["id"] if paper_row else None,
            "items_count": len(existing_items),
            "reused_mappings_count": sum(1 for item in existing_items if item.kp_ids),
            "newly_mapped_count": 0,
            "report": report.model_dump(),
        }

    packet, cache_hit = await segment_with_cache(
        data, gateway, course_id=space_id, material=material, pages=readable_pages,
    )
    paper = build_paper_record(material, packet)
    raw_items = [{**item, "paper_id": paper["id"]} for item in packet["items"]]

    active_points = [p for p in await asyncio.to_thread(results.points, space_id) if p["status"] == "active"]
    reused_items, unmapped_items = await known_places(results, space_id, raw_items, active_points)
    newly_mapped = (
        (await map_exam_items(gateway, course_id=space_id, items=unmapped_items, knowledge_points=active_points))["items"]
        if unmapped_items and active_points
        else unmapped_items
    )
    by_item_id = {item["id"]: item for item in [*reused_items, *newly_mapped]}
    mapped_items = [by_item_id[item["id"]] for item in raw_items]

    version_gate_enabled = bool(track_pack and track_pack.modules.version_gate is not None)
    if version_gate_enabled and mapped_items:
        from app.analysis.version_gate import evaluate_items_rule_versions

        await evaluate_items_rule_versions(
            mapped_items,
            track_id=weighting_ctx["track_id"],
            gateway=None,
            subject_id=weighting_ctx.get("subject_id"),
        )

    bank_entries: list[dict[str, Any]] = []
    if verify_items:
        verifier = ItemVerifier(gateway)
        parent_ids = {item.get("parent_item_id") for item in mapped_items if item.get("parent_item_id")}
        for item in mapped_items:
            if item["id"] in parent_ids:
                continue
            rule_status = item.get("rule_status") or "current"
            if rule_status == "superseded" or (version_gate_enabled and rule_status == "unknown"):
                continue
            try:
                decision = await verifier.verify(item)
            except MissingRoleError:
                break
            if decision["status"] == "verified":
                item["answer_status"] = "official_verified" if item.get("answer") else "solved_verified"
                if item["kp_ids"]:
                    bank_entries.append(bank_entry(item, decision, purpose="practice"))
            elif decision["status"] == "disputed" and item.get("answer"):
                item["answer_status"] = "official_disputed"

    await asyncio.to_thread(
        results.save_incremental_paper,
        space_id,
        paper=paper,
        items=mapped_items,
        bank=bank_entries,
        reserve_fn=reserve_latest_paper,
    )
    report = await asyncio.to_thread(results.exam_report, space_id)
    return {
        "status": "imported",
        "detected_metadata": merged_meta.model_dump(),
        "deduplicated": False,
        "cache_hit": cache_hit,
        "material_id": material_id,
        "paper_id": paper["id"],
        "items_count": len(mapped_items),
        "reused_mappings_count": len(reused_items),
        "newly_mapped_count": len(newly_mapped) if active_points else 0,
        "report": report.model_dump(),
    }
