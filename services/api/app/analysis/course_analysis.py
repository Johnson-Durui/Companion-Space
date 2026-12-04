from __future__ import annotations

import asyncio
import random
import uuid
from copy import deepcopy
from typing import TYPE_CHECKING, Any

from app.analysis.course_data import (
    CourseData,
    compute_content_hash,
    detect_question_metadata,
)
from app.analysis.documents import ParsedPage
from app.analysis.exam_stats import exam_statistics
from app.analysis.item_verifier import ItemVerifier
from app.analysis.model_analysis import (
    check_summary_support,
    extract_knowledge_points,
    generate_course_brief,
    generate_diagnostic_items,
    map_exam_items,
    normalize_name,
    reduce_knowledge_points,
    segment_exam,
    source_exam_packet,
)
from app.analysis.models import MaterialMetadata, map_source_kind_to_role
from app.analysis.results import CourseResults
from app.analysis.structure import MaterialSection, has_section_body, section_pages
from app.llm.errors import LLMOutputError
from app.providers.errors import MissingRoleError
from app.services.jobs import Job, JobFailure, JobProgress, ReportProgress

if TYPE_CHECKING:
    from app.analysis.pipeline import AnalysisPipeline

_SOURCE_ROLES = {"textbook", "slides", "notes"}
_EXAM_ROLES = {"exam", "exercise"}
_OBJECTIVE = {"choice", "multi", "numeric"}
_BANK_TYPES = {"blank": "short", "proof": "steps", "essay": "explain"}
_NAMESPACE = uuid.NAMESPACE_URL


def _stable_id(*parts: object) -> str:
    return uuid.uuid5(_NAMESPACE, "/".join(str(part) for part in parts)).hex


def _windows(pages: list[dict], capacity: int = 6000):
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


def _material_context(material: dict) -> dict:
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
    """Segment an exam/exercise document using content-hash cache to avoid redundant LLM calls."""
    context = _material_context(material)
    sourced = source_exam_packet(gateway, course_id=course_id, material=context, pages=pages)
    if sourced is not None:
        return sourced, False
    content_hash = compute_content_hash(pages)
    cached = await asyncio.to_thread(data.get_cached_segments, content_hash)
    if cached is not None:
        return _rebind_cached_packet(cached, course_id=course_id, material=material), True
    packet = await segment_exam(
        gateway,
        course_id=course_id,
        material=context,
        pages=pages,
    )
    await asyncio.to_thread(data.put_cached_segments, content_hash, packet)
    return packet, False


def _bank_entry(item: dict, verification: dict, *, purpose: str, reserved: bool) -> dict:
    source = "exam" if item.get("paper_id") else "textbook" if item.get("material_id") else "generated"
    return {
        "id": item["id"],
        "kp_id": item["kp_ids"][0],
        "origin": source,
        "exam_item_id": item["id"] if item.get("material_id") else None,
        "purpose": purpose,
        "type": _BANK_TYPES.get(item["type"], item["type"]),
        "difficulty": item.get("difficulty"),
        "item": {
            "stem": item["stem"], "options": item["options"],
            "answer": item.get("answer") or verification["solved_answer"],
            "solution": item.get("solution"),
            "rubric": verification.get("rewritten_rubric") or verification.get("rubric") or item.get("rubric"),
        },
        "verify_status": verification["status"],
        "reserved": reserved,
    }


def _build_paper_record(material: dict[str, Any], raw_paper: dict[str, Any]) -> dict[str, Any]:
    source_kind = material.get("source_kind") or ("past_paper" if material["role"] == "exam" else "practice")
    return {
        **raw_paper,
        "complete": not material.get("scanned_pages"),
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


async def analyze_course(
    pipeline: AnalysisPipeline, job: Job, report: ReportProgress, materials: list[dict],
) -> None:
    space_id = job.space_id
    assert space_id is not None
    data, gateway = pipeline.data, pipeline.gateway
    results = CourseResults(data)
    course = await asyncio.to_thread(data.course, space_id)
    weighting_ctx = await asyncio.to_thread(data.course_weighting_context, space_id)
    track_pack = weighting_ctx.get("track_pack")
    version_gate_enabled = bool(track_pack and track_pack.modules.version_gate is not None)

    contents = {}
    structures = {}
    for material in materials:
        key = material["id"]
        pages, sections = await asyncio.gather(
            asyncio.to_thread(data.pages, space_id, key),
            asyncio.to_thread(data.sections, space_id, key),
        )
        contents[key] = [p for p in pages if p["quality"] > 0 and p["markdown"].strip()]
        structures[key] = sections
    units, candidates, papers, exam_items, bank = [], [], [], [], []

    async def checkpoint(key: str, value) -> None:
        job.payload[key] = value
        await asyncio.to_thread(pipeline.jobs.checkpoint, job)

    await report(JobProgress(stage="kp_extract", progress=0.28))
    if not any(contents.values()):
        raise JobFailure("No readable pages are available. Connect a vision model for scanned documents.")
    section_count = sum(map(len, structures.values()))
    extracts = job.payload.get("extracts", {})
    for material in materials:
        if material["role"] not in _SOURCE_ROLES:
            continue
        key = material["id"]
        sources = structures[key]
        by_id = {s["id"]: s for s in sources}
        roots = [s for s in sources if s["parent_id"] is None]
        units.extend({"id": s["id"], "title": s["title"], "ord": i} for i, s in enumerate(roots, start=len(units)))
        sections = tuple(MaterialSection(material_id=key, **section) for section in sources)
        source_pages = tuple(ParsedPage(**page) for page in contents[key])
        for section, page_parts in section_pages(
            source_pages, sections, use_markdown_headings=not material.get("bookmarks"),
        ):
            root = by_id[section.id]
            while root["parent_id"] in by_id:
                root = by_id[root["parent_id"]]
            pages = [{"page_no": page.page_no, "markdown": page.markdown} for page in page_parts]
            for offset, window in enumerate(_windows(pages)):
                cache_key = f"{section.id}:{offset}"
                if cache_key not in extracts:
                    response = await extract_knowledge_points(
                        gateway, course_id=space_id, material=_material_context(material),
                        section={**by_id[section.id], "unit_id": root["id"]}, pages=window,
                    )
                    extracts[cache_key] = response["knowledge_points"]
                    await checkpoint("extracts", extracts)
                candidates.extend(extracts[cache_key])
                await report(JobProgress(
                    stage="kp_extract", progress=0.32, detail=str(len(candidates)),
                ))

    await report(JobProgress(stage="kp_reduce", progress=0.40, detail=str(len(candidates))))
    reduced = job.payload.get("reduced")
    if reduced is None:
        existing = await asyncio.to_thread(results.points, space_id)
        reduced = await reduce_knowledge_points(
            gateway, course_id=space_id, units=units, candidates=candidates, existing_points=existing,
            use_embeddings="embedding" in await asyncio.to_thread(gateway.registry.get_roles),
        )
        await checkpoint("reduced", reduced)
    points = await asyncio.to_thread(results.prepare_points, space_id, reduced["knowledge_points"])
    active = [point for point in points if point["status"] == "active"]
    if not active:
        raise JobFailure("No knowledge points were found. Import a readable textbook, slides, or notes.")

    await report(JobProgress(stage="exam_extract", progress=0.49))
    segmented = job.payload.get("segmented", {})
    mapped = job.payload.get("mapped")
    for material in materials:
        if material["role"] not in _EXAM_ROLES or not contents[material["id"]]:
            continue
        key = material["id"]
        if key not in segmented:
            packet, _ = await segment_with_cache(
                data, gateway, course_id=space_id, material=material, pages=contents[key],
            )
            segmented[key] = packet
            await checkpoint("segmented", segmented)
        packet = segmented[key]
        source_kind = material.get("source_kind") or ("past_paper" if material["role"] == "exam" else "practice")
        if material["role"] == "exam" or source_kind != "practice":
            paper = _build_paper_record(material, packet["paper"])
            papers.append(paper)
            exam_items.extend({**item, "paper_id": paper["id"]} for item in packet["items"])
        else:
            paper = _build_paper_record(material, packet["paper"])
            papers.append(paper)
            exam_items.extend({**item, "paper_id": paper["id"]} for item in packet["items"])

    locked_reserved_id = await asyncio.to_thread(results.locked_reserved_paper_id, space_id)
    reserved = reserve_latest_paper(papers, locked_reserved_paper_id=locked_reserved_id)

    if mapped is None:
        existing_by_id, existing_by_sig = await asyncio.to_thread(results.existing_item_mappings, space_id)
        active_ids = {point["id"] for point in active}
        reused_items, unmapped_items = _reuse_existing_mappings(
            exam_items, active_kp_ids=active_ids, by_id=existing_by_id, by_signature=existing_by_sig,
        )
        newly_mapped = (
            (await map_exam_items(gateway, course_id=space_id, items=unmapped_items, knowledge_points=active))["items"]
            if unmapped_items
            else []
        )
        by_item_id = {item["id"]: item for item in [*reused_items, *newly_mapped]}
        mapped = [by_item_id[item["id"]] for item in exam_items]
        await checkpoint("mapped", mapped)

    if version_gate_enabled and mapped:
        from app.analysis.version_gate import evaluate_items_rule_versions

        await evaluate_items_rule_versions(
            mapped,
            track_id=weighting_ctx["track_id"],
            gateway=None,
            subject_id=weighting_ctx.get("subject_id"),
        )

    await report(JobProgress(stage="item_verify", progress=0.60, detail=str(len(mapped))))
    verifier = ItemVerifier(gateway)
    decisions = job.payload.get("verified", {})
    parent_ids = {item["parent_item_id"] for item in mapped if item.get("parent_item_id")}
    verified = []
    for offset, item in enumerate(mapped):
        item_id = item["id"]
        if item_id in parent_ids:
            continue
        rule_status = item.get("rule_status") or "current"
        if rule_status == "superseded" or (version_gate_enabled and rule_status == "unknown"):
            continue
        if item_id not in decisions:
            decisions[item_id] = await verifier.verify(item)
            await checkpoint("verified", decisions)
        decision = decisions[item_id]
        status = decision["status"]
        if status == "verified":
            verified.append((item, decision))
            item["answer_status"] = "official_verified" if item.get("answer") else "solved_verified"
        elif status == "disputed" and item.get("answer"):
            item["answer_status"] = "official_disputed"
        await report(JobProgress(
            stage="item_verify", progress=0.60 + 0.19 * (offset + 1) / max(1, len(mapped)),
            detail=f"{offset + 1}/{len(mapped)}",
        ))

    await report(JobProgress(stage="exam_stats", progress=0.80))
    stats = exam_statistics(
        active,
        papers,
        mapped,
        track_id=weighting_ctx.get("track_id"),
        subject_id=weighting_ctx.get("subject_id"),
        learner_region=weighting_ctx.get("learner_region"),
        learner_variant=weighting_ctx.get("learner_variant"),
        local_reform_year=weighting_ctx.get("local_reform_year"),
    )
    priority = sorted(active, key=lambda p: (-stats[p["id"]]["weight"], p["id"]))
    priority = [{**point, "stats": stats[point["id"]]} for point in priority]
    await report(JobProgress(stage="diag_pool", progress=0.85))
    diagnostic = {point["id"]: [] for point in priority[:30] if not point.get("assumed")}
    assign = {}
    for item, decision in sorted(
        verified, key=lambda entry: (entry[0].get("difficulty") != 2, str(entry[0]["id"])),
    ):
        if item.get("paper_id") not in reserved and item["type"] in _OBJECTIVE:
            for kp in item["kp_ids"]:
                if kp in diagnostic and len(diagnostic[kp]) < 2:
                    diagnostic[kp].append(item)
                    assign[item["id"]] = kp
                    break
        if item["kp_ids"]:
            selected = assign.get(item["id"])
            bank.append(_bank_entry(
                {**item, "kp_ids": [selected] if selected else item["kp_ids"]}, decision,
                purpose="diagnostic" if selected else "practice", reserved=item.get("paper_id") in reserved,
            ))
    needed = [point for point in priority if point["id"] in diagnostic and not diagnostic[point["id"]]]
    generated = job.payload.get("diagnostic_generated")
    diagnostic_format_failed = bool(job.payload.get("diagnostic_format_failed"))
    if generated is None:
        generated = []
        for index in range(0, len(needed), 5):
            try:
                pack = await generate_diagnostic_items(
                    gateway, course_id=space_id, knowledge_points=needed[index:index + 5],
                    existing_items=[item for item, _ in verified if item.get("paper_id") not in reserved],
                )
            except LLMOutputError:
                diagnostic_format_failed = True
                await checkpoint("diagnostic_format_failed", True)
                continue
            generated.extend(pack["items"])
        await checkpoint("diagnostic_generated", generated)
    gaps = {point["id"] for point in needed}
    for item in generated:
        if not item["kp_ids"] or item["type"] not in _OBJECTIVE or item["kp_ids"][0] not in gaps:
            continue
        item_id = item["id"]
        if item_id not in decisions:
            try:
                decisions[item_id] = await verifier.verify(item)
            except LLMOutputError:
                diagnostic_format_failed = True
                await checkpoint("diagnostic_format_failed", True)
                continue
            await checkpoint("verified", decisions)
        if decisions[item_id]["status"] == "verified":
            bank.append(_bank_entry(item, decisions[item_id], purpose="diagnostic", reserved=False))
            gaps.discard(item["kp_ids"][0])

    await report(JobProgress(stage="brief", progress=0.95))
    supports = job.payload.get("summary_support", {})
    eligible = sorted(
        (point for point in active if point.get("source_refs") and not point.get("assumed")),
        key=lambda point: point["id"],
    )
    sampled = random.Random(space_id).sample(eligible, min(5, len(eligible)))
    source_pages = {(material, page["page_no"]): page for material, pages in contents.items() for page in pages}
    for point in sampled:
        if point["id"] in supports:
            continue
        refs = [(ref["material_id"], ref["page_no"]) for ref in point["source_refs"]]
        cited = [
            {"material_id": material, "page_no": page_no, "markdown": source_pages[material, page_no]["markdown"]}
            for material, page_no in refs if (material, page_no) in source_pages
        ]
        supports[point["id"]] = await check_summary_support(gateway, point, cited)
        await checkpoint("summary_support", supports)
    brief = job.payload.get("brief")
    if brief is None:
        minutes = {"concept": 10, "theorem": 12, "formula": 8, "method": 15, "skill": 15, "fact": 5}
        brief = await generate_course_brief(
            gateway, course_id=space_id, course_name=course.name,
            page_count=sum(material.get("page_count", 0) for material in materials), section_count=section_count,
            knowledge_points=priority, exam_items=mapped,
            estimated_hours=round(sum(minutes.get(p["kind"], 10) for p in active) / 60, 1),
        )
        await checkpoint("brief", brief)
    warnings = list(reduced["warnings"])
    verification_warnings = {
        warning
        for decision in decisions.values()
        for warning in decision.get("warnings", [])
    }
    if verification_warnings:
        warnings.append("item_verification_incomplete")
    if any(decision.get("status") == "disputed" for decision in decisions.values()):
        warnings.append("official_answers_disputed")
    verification_summary = {
        status: sum(decision.get("status") == status for decision in decisions.values())
        for status in ("verified", "disputed", "unverified")
    }
    if diagnostic_format_failed:
        warnings.append("diagnostic_format_failed")
    supported = sum(bool(supports[point["id"]]) for point in sampled)
    if sampled and supported / len(sampled) < 0.8:
        warnings.append("summary_support_low")
    if gaps:
        warnings.append("diagnostic_questions_missing")
    if any(material.get("scanned_pages") for material in materials):
        warnings.append("vision_model_required")
    past_papers = [p for p in papers if (p.get("source_kind") or "past_paper") == "past_paper"]
    if not past_papers:
        warnings.append("exam_weight_estimated")
    elif not reserved:
        warnings.append("exam_papers_needed")
    pages = sum(material.get("page_count", 0) for material in materials if material["role"] in _SOURCE_ROLES)
    if pages >= 20 and len(active) < 0.1 * pages:
        warnings.append("too_few_knowledge_points")
    if pages >= 20 and len(active) > 2 * pages:
        warnings.append("too_many_knowledge_points")
    hints = normalize_name(" ".join(
        page["markdown"] for material in materials if material["role"] == "syllabus"
        for page in contents[material["id"]]
    ))
    syllabus_kp_ids = [point["id"] for point in active if point["norm_name"] and point["norm_name"] in hints]
    await asyncio.to_thread(
        results.save_analysis, space_id, reduced["units"], points, papers, mapped, bank,
        {**brief, "warnings": warnings, "syllabus_kp_ids": syllabus_kp_ids,
         "summary_support": {"supported": supported, "checked": len(sampled)},
         "item_verification": verification_summary},
    )
    job.payload.clear()
    await asyncio.to_thread(pipeline.jobs.checkpoint, job)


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
    paper = _build_paper_record(material, packet["paper"])
    raw_items = [{**item, "paper_id": paper["id"]} for item in packet["items"]]

    active_points = [p for p in await asyncio.to_thread(results.points, space_id) if p["status"] == "active"]
    active_ids = {p["id"] for p in active_points}
    existing_by_id, existing_by_sig = await asyncio.to_thread(results.existing_item_mappings, space_id)
    reused_items, unmapped_items = _reuse_existing_mappings(
        raw_items, active_kp_ids=active_ids, by_id=existing_by_id, by_signature=existing_by_sig,
    )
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
                    bank_entries.append(_bank_entry(item, decision, purpose="practice", reserved=False))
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
