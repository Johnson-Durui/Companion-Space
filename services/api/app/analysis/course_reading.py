"""One reading of a course: from the pages of its files to the map, the questions and their checked answers."""

from __future__ import annotations

import asyncio
import logging
import random
from collections.abc import Iterator
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from app.analysis.course_analysis import (
    build_paper_record,
    checkable,
    known_places,
    material_context,
    page_windows,
    reserve_latest_paper,
    segment_with_cache,
    use_decisions,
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
)
from app.analysis.results import CourseResults
from app.analysis.structure import MaterialSection, section_pages
from app.llm.errors import LLMOutputError
from app.providers.errors import ProviderError
from app.repositories.question_bank import bank_entry
from app.services.jobs import Job, JobFailure, JobProgress, ReportProgress

if TYPE_CHECKING:
    from app.analysis.pipeline import AnalysisPipeline

logger = logging.getLogger(__name__)
_SOURCE_ROLES = {"textbook", "slides", "notes"}
_EXAM_ROLES = {"exam", "exercise"}
_OBJECTIVE = {"choice", "multi", "numeric"}
_MINUTES = {"concept": 10, "theorem": 12, "formula": 8, "method": 15, "skill": 15, "fact": 5}
_HOPELESS = 3


@dataclass(frozen=True)
class _Window:
    """A stretch of one section that the model reads in one go."""

    key: str
    material: dict[str, Any]
    section: dict[str, Any]
    pages: list[dict[str, Any]]


class CourseReading:
    """Reads all files of a course.

    What a step has found is kept in the job, so a reading that was interrupted goes on where it stopped. The map
    needs knowledge points. Everything else is left out if it goes wrong, and a warning on the page says so. If the
    service stops answering once the map is there, what was read by then is saved before the job fails.
    """

    def __init__(
        self, pipeline: AnalysisPipeline, job: Job, report: ReportProgress, materials: list[dict[str, Any]],
    ) -> None:
        assert job.space_id is not None
        self.space_id = job.space_id
        self.jobs, self.data, self.gateway = pipeline.jobs, pipeline.data, pipeline.gateway
        self.results = CourseResults(self.data)
        self.job, self.report, self.materials = job, report, materials
        self.found: dict[str, Any] = job.payload
        self.contents: dict[str, list[dict]] = {}
        self.structures: dict[str, list[dict]] = {}
        self.units: list[dict] = []
        self.points: list[dict] = []
        self.active: list[dict] = []
        self.papers: list[dict] = []
        self.items: list[dict] = []
        self.unread_papers: set[str] = set()
        self.priority: list[dict] = []
        self.decisions: dict[str, dict] = {}
        self.written: list[dict] = []
        self.uncovered: set[str] = set()

    async def run(self) -> None:
        await self._open()
        await self._build_map(await self._read_pages())
        try:
            await self._read_papers()
            await self._place_questions()
            await self._check_questions()
            await self._write_questions()
            await self._look_back()
        except (ProviderError, asyncio.CancelledError):
            await self._save(finished=False)
            raise
        await self._save(finished=True)
        self.found.clear()
        await asyncio.to_thread(self.jobs.checkpoint, self.job)

    async def _keep(self, key: str, value: Any) -> None:
        self.found[key] = value
        await asyncio.to_thread(self.jobs.checkpoint, self.job)

    async def _note(self, warning: str) -> None:
        """Tell the student on the page what this reading had to leave out."""
        await self._keep("notes", sorted({*self.found.get("notes", ()), warning}))

    async def _progress(self, stage: str, progress: float, detail: str | None = None) -> None:
        await self.report(JobProgress(stage=stage, progress=progress, detail=detail))

    async def _open(self) -> None:
        await self._progress("kp_extract", 0.28)
        self.course = await asyncio.to_thread(self.data.course, self.space_id)
        self.weighting = await asyncio.to_thread(self.data.course_weighting_context, self.space_id)
        pack = self.weighting.get("track_pack")
        self.version_gate = bool(pack and pack.modules.version_gate is not None)
        for material in self.materials:
            key = material["id"]
            pages, sections = await asyncio.gather(
                asyncio.to_thread(self.data.pages, self.space_id, key),
                asyncio.to_thread(self.data.sections, self.space_id, key),
            )
            self.contents[key] = [page for page in pages if page["quality"] > 0 and page["markdown"].strip()]
            self.structures[key] = sections
        if not any(self.contents.values()):
            raise JobFailure("no_readable_pages")

    # Knowledge points

    def _windows(self) -> Iterator[_Window]:
        for material in self.materials:
            if material["role"] not in _SOURCE_ROLES:
                continue
            key = material["id"]
            by_id = {section["id"]: section for section in self.structures[key]}
            chapters = [section for section in self.structures[key] if section["parent_id"] is None]
            self.units.extend(
                {"id": chapter["id"], "title": chapter["title"], "ord": order}
                for order, chapter in enumerate(chapters, start=len(self.units))
            )
            for section, parts in section_pages(
                tuple(ParsedPage(**page) for page in self.contents[key]),
                tuple(MaterialSection(material_id=key, **section) for section in self.structures[key]),
                use_markdown_headings=not material.get("bookmarks"),
            ):
                root = by_id[section.id]
                while root["parent_id"] in by_id:
                    root = by_id[root["parent_id"]]
                pages = [{"page_no": page.page_no, "markdown": page.markdown} for page in parts]
                for offset, window in enumerate(page_windows(pages)):
                    yield _Window(
                        f"{section.id}:{offset}", material, {**by_id[section.id], "unit_id": root["id"]}, window,
                    )

    async def _read_pages(self) -> list[dict]:
        parts = list(self._windows())
        extracts: dict[str, list[dict]] = self.found.get("extracts", {})
        lost: dict[str, dict] = self.found.get("lost", {})
        failures: list[LLMOutputError] = []
        for number, part in enumerate(parts, start=1):
            if part.key not in extracts:
                try:
                    reply = await extract_knowledge_points(
                        self.gateway, course_id=self.space_id, material=material_context(part.material),
                        section=part.section, pages=part.pages,
                    )
                except LLMOutputError as error:
                    logger.warning("A part of a file could not be read", extra={"error_type": error.public_code})
                    failures.append(error)
                    if len(failures) >= _HOPELESS and len(failures) > len(extracts):
                        raise
                    complete = False
                else:
                    extracts[part.key] = reply["knowledge_points"]
                    complete = reply["complete"]
                lost.pop(part.key, None)
                if not complete:
                    lost[part.key] = {
                        "material_id": part.material["id"], "pages": sorted({page["page_no"] for page in part.pages}),
                    }
                self.found["lost"] = lost
                await self._keep("extracts", extracts)
            await self._progress("kp_extract", 0.28 + 0.12 * number / len(parts), f"{number}/{len(parts)}")
        candidates = [point for part in parts for point in extracts.get(part.key, ())]
        if not candidates:
            raise failures[0] if failures else JobFailure("course_without_points")
        return candidates

    def _pages_lost(self) -> dict[str, set[int]]:
        """The pages whose knowledge points may be missing, by file."""
        pages: dict[str, set[int]] = {}
        for place in self.found.get("lost", {}).values():
            pages.setdefault(place["material_id"], set()).update(place["pages"])
        return pages

    async def _build_map(self, candidates: list[dict]) -> None:
        await self._progress("kp_reduce", 0.40, str(len(candidates)))
        reduced = self.found.get("reduced")
        if reduced is None:
            existing = await asyncio.to_thread(self.results.points, self.space_id)
            reduced = await reduce_knowledge_points(
                self.gateway, course_id=self.space_id, units=self.units, candidates=candidates,
                existing_points=existing,
                use_embeddings="embedding" in await asyncio.to_thread(self.gateway.registry.get_roles),
            )
            await self._keep("reduced", reduced)
        self.units = reduced["units"]
        self.points = await asyncio.to_thread(
            self.results.prepare_points, self.space_id, reduced["knowledge_points"], unread=self._pages_lost(),
        )
        self.active = [point for point in self.points if point["status"] == "active"]
        if not self.active:
            raise JobFailure("course_without_points")

    # Papers and exercises

    async def _read_papers(self) -> None:
        await self._progress("exam_extract", 0.49)
        segmented: dict[str, dict] = self.found.get("segmented", {})
        papers = [
            material for material in self.materials
            if material["role"] in _EXAM_ROLES and self.contents[material["id"]]
        ]
        self.unread_papers = {material["id"] for material in papers}
        for material in papers:
            key = material["id"]
            if key not in segmented:
                try:
                    segmented[key], _ = await segment_with_cache(
                        self.data, self.gateway, course_id=self.space_id, material=material, pages=self.contents[key],
                    )
                except LLMOutputError as error:
                    logger.warning("A paper could not be read", extra={"error_type": error.public_code})
                    continue
                await self._keep("segmented", segmented)
            self.unread_papers.discard(key)
            paper = build_paper_record(material, segmented[key])
            self.papers.append(paper)
            self.items.extend({**item, "paper_id": paper["id"]} for item in segmented[key]["items"])

    def _papers_lost(self) -> list[str]:
        partly = {paper["material_id"] for paper in self.papers if not paper["read_completely"]}
        return sorted(self.unread_papers | partly)

    async def _place_questions(self) -> None:
        """Connect every question with the knowledge points it asks about. The student's own changes stay."""
        if (items := self.found.get("mapped")) is None:
            placed, missing = await known_places(self.results, self.space_id, self.items, self.active)
            if missing:
                try:
                    missing = (await map_exam_items(
                        self.gateway, course_id=self.space_id, items=missing, knowledge_points=self.active,
                    ))["items"]
                except LLMOutputError as error:
                    logger.warning("Questions were not mapped", extra={"error_type": error.public_code})
                    await self._note("questions_not_mapped")
            items = self._in_order(placed, missing)
            await self._keep("mapped", items)
        await self._use_items(items)

    def _in_order(self, *groups: list[dict]) -> list[dict]:
        by_id = {item["id"]: item for group in groups for item in group}
        return [by_id[item["id"]] for item in self.items]

    async def _use_items(self, items: list[dict]) -> None:
        self.items = items
        if self.version_gate and self.items:
            from app.analysis.version_gate import evaluate_items_rule_versions

            await evaluate_items_rule_versions(
                self.items, track_id=self.weighting["track_id"], gateway=None,
                subject_id=self.weighting.get("subject_id"),
            )

    async def _check_questions(self) -> None:
        await self._progress("item_verify", 0.60, str(len(self.items)))
        self.decisions = self.found.get("verified") or await asyncio.to_thread(
            self.results.known_decisions, self.space_id, self.items,
        )
        verifier = ItemVerifier(self.gateway)
        questions = checkable(self.items, version_gate=self.version_gate)
        for number, item in enumerate(questions, start=1):
            if item["id"] not in self.decisions:
                self.decisions[item["id"]] = await verifier.verify(item)
                await self._keep("verified", self.decisions)
            await self._progress(
                "item_verify", 0.60 + 0.19 * number / len(questions), f"{number}/{len(questions)}",
            )

    # What the student is asked

    def _weigh(self) -> list[dict]:
        """The points of the course, the most important for the exam first."""
        stats = exam_statistics(
            self.active, self.papers, self.items,
            track_id=self.weighting.get("track_id"),
            subject_id=self.weighting.get("subject_id"),
            learner_region=self.weighting.get("learner_region"),
            learner_variant=self.weighting.get("learner_variant"),
            local_reform_year=self.weighting.get("local_reform_year"),
        )
        points = sorted(self.active, key=lambda point: (-stats[point["id"]]["weight"], point["id"]))
        return [{**point, "stats": stats[point["id"]]} for point in points]

    async def _reserved_papers(self) -> set[str]:
        locked = await asyncio.to_thread(self.results.locked_reserved_paper_id, self.space_id)
        return reserve_latest_paper(self.papers, locked_reserved_paper_id=locked)

    def _sort_questions(self, reserved: set[str]) -> tuple[list[dict], dict[str, list[dict]]]:
        """Put the checked questions into use and set up to two for each point aside, to find out where someone stands."""
        verified = use_decisions(self.items, self.decisions, version_gate=self.version_gate)
        aside = {point["id"]: [] for point in self.priority[:30] if not point.get("assumed")}
        chosen = {}
        for item, _ in sorted(verified, key=lambda pair: (pair[0].get("difficulty") != 2, str(pair[0]["id"]))):
            if item.get("paper_id") in reserved or item["type"] not in _OBJECTIVE:
                continue
            point = next((kp for kp in item["kp_ids"] if kp in aside and len(aside[kp]) < 2), None)
            if point:
                aside[point].append(item)
                chosen[item["id"]] = point
        bank = [
            bank_entry(
                {**item, "kp_ids": [chosen.get(item["id"]) or item["kp_ids"][0]]}, decision,
                purpose="diagnostic" if item["id"] in chosen else "practice",
            )
            for item, decision in verified if item["kp_ids"]
        ]
        return bank, aside

    async def _write_questions(self) -> None:
        """Have a question written for every important point that no paper asks about."""
        await self._progress("diag_pool", 0.85)
        self.priority = self._weigh()
        reserved = await self._reserved_papers()
        _, aside = self._sort_questions(reserved)
        written = await asyncio.to_thread(self.results.points_with_own_diagnostic, self.space_id)
        needed = [
            point for point in self.priority
            if point["id"] in aside and not aside[point["id"]] and point["id"] not in written
        ]
        generated = self.found.get("diagnostic_generated")
        if generated is None:
            generated = []
            known = [
                item for item, _ in use_decisions(self.items, self.decisions, version_gate=self.version_gate)
                if item.get("paper_id") not in reserved
            ]
            for index in range(0, len(needed), 5):
                try:
                    pack = await generate_diagnostic_items(
                        self.gateway, course_id=self.space_id, knowledge_points=needed[index:index + 5],
                        existing_items=known,
                    )
                except LLMOutputError as error:
                    logger.warning("Questions were not written", extra={"error_type": error.public_code})
                    await self._note("diagnostic_format_failed")
                    continue
                generated.extend(pack["items"])
            await self._keep("diagnostic_generated", generated)
        gaps = {point["id"] for point in needed}
        self.written = [
            item for item in generated if item["type"] in _OBJECTIVE and item["kp_ids"] and item["kp_ids"][0] in gaps
        ]
        verifier = ItemVerifier(self.gateway)
        for item in self.written:
            if item["id"] not in self.decisions:
                self.decisions[item["id"]] = await verifier.verify(item)
                await self._keep("verified", self.decisions)
        covered = {
            item["kp_ids"][0] for item in self.written if self.decisions[item["id"]]["status"] == "verified"
        }
        self.uncovered = gaps - covered

    # A look back at the whole. The map does not depend on it.

    async def _look_back(self) -> None:
        await self._progress("brief", 0.95)
        await self._check_summaries()
        if "brief" not in self.found:
            try:
                brief = await generate_course_brief(
                    self.gateway, course_id=self.space_id, course_name=self.course.name,
                    knowledge_points=self.priority, exam_items=self.items,
                )
            except ProviderError as error:
                logger.warning("The summary of the course was not written", extra={"error_type": type(error).__name__})
            else:
                await self._keep("brief", brief)

    async def _check_summaries(self) -> None:
        """Compare a few summaries with their source. A failure ends the sample, it says nothing about the course."""
        supports: dict[str, bool] = self.found.get("summary_support", {})
        eligible = sorted(
            (point for point in self.active if point.get("source_refs") and not point.get("assumed")),
            key=lambda point: point["id"],
        )
        source = {(key, page["page_no"]): page["markdown"] for key, pages in self.contents.items() for page in pages}
        for point in random.Random(self.space_id).sample(eligible, min(5, len(eligible))):
            if point["id"] in supports:
                continue
            cited = [
                {"material_id": ref["material_id"], "page_no": ref["page_no"], "markdown": text}
                for ref in point["source_refs"] if (text := source.get((ref["material_id"], ref["page_no"])))
            ]
            try:
                supports[point["id"]] = await check_summary_support(self.gateway, point, cited)
            except ProviderError as error:
                logger.warning("The summaries were not checked", extra={"error_type": type(error).__name__})
                break
            await self._keep("summary_support", supports)
        if eligible and not supports:
            await self._note("summary_not_checked")

    # The result

    def _warnings(self, *, finished: bool, reserved: set[str]) -> list[str]:
        warnings = [*self.found["reduced"]["warnings"], *self.found.get("notes", ())]
        supports = self.found.get("summary_support", {})
        verdicts = self.decisions.values()
        pages = sum(m.get("page_count", 0) for m in self.materials if m["role"] in _SOURCE_ROLES)
        past_papers = [paper for paper in self.papers if (paper.get("source_kind") or "past_paper") == "past_paper"]
        checks = {
            "reading_unfinished": not finished,
            "pages_not_read": bool(self.found.get("lost")),
            "papers_not_read": bool(self._papers_lost()),
            "item_verification_incomplete": any(verdict.get("warnings") for verdict in verdicts),
            "official_answers_disputed": any(verdict.get("status") == "disputed" for verdict in verdicts),
            "summary_support_low": bool(supports) and sum(supports.values()) / len(supports) < 0.8,
            "diagnostic_questions_missing": finished and bool(self.uncovered),
            "vision_model_required": any(material.get("scanned_pages") for material in self.materials),
            "exam_weight_estimated": not past_papers,
            "exam_papers_needed": bool(past_papers) and not reserved,
            "too_few_knowledge_points": pages >= 20 and len(self.active) < 0.1 * pages,
            "too_many_knowledge_points": pages >= 20 and len(self.active) > 2 * pages,
        }
        return [*warnings, *(warning for warning, applies in checks.items() if applies)]

    def _brief(self, *, finished: bool, reserved: set[str]) -> dict[str, Any]:
        supports = self.found.get("summary_support", {})
        titles = {material["id"]: material.get("title") for material in self.materials}
        syllabus = normalize_name(" ".join(
            page["markdown"] for material in self.materials if material["role"] == "syllabus"
            for page in self.contents[material["id"]]
        ))
        return {
            "page_count": sum(material.get("page_count", 0) for material in self.materials),
            "section_count": sum(map(len, self.structures.values())),
            "knowledge_point_count": len(self.active),
            "item_count": len(self.items),
            "estimated_hours": round(sum(_MINUTES.get(point["kind"], 10) for point in self.active) / 60, 1),
            **self.found.get("brief", {"summary": "", "top_points": [], "defer_points": []}),
            "warnings": self._warnings(finished=finished, reserved=reserved),
            "pages_not_read": [
                {"material_id": key, "title": titles.get(key), "pages": sorted(pages)}
                for key, pages in sorted(self._pages_lost().items())
            ],
            "papers_not_read": [{"material_id": key, "title": titles.get(key)} for key in self._papers_lost()],
            "syllabus_kp_ids": [
                point["id"] for point in self.active if point["norm_name"] and point["norm_name"] in syllabus
            ],
            "summary_support": {"supported": sum(supports.values()), "checked": len(supports)},
            "item_verification": {
                status: sum(verdict.get("status") == status for verdict in self.decisions.values())
                for status in ("verified", "disputed", "unverified")
            },
        }

    async def _save(self, *, finished: bool) -> None:
        if "mapped" not in self.found:
            await self._use_items(self._in_order(
                *await known_places(self.results, self.space_id, self.items, self.active),
            ))
        if not self.decisions:
            self.decisions = self.found.get("verified") or await asyncio.to_thread(
                self.results.known_decisions, self.space_id, self.items,
            )
        self.priority = self._weigh()
        reserved = await self._reserved_papers()
        bank, _ = self._sort_questions(reserved)
        bank += [
            bank_entry(item, self.decisions[item["id"]], purpose="diagnostic") for item in self.written
            if self.decisions.get(item["id"], {}).get("status") == "verified"
        ]
        await asyncio.to_thread(
            self.results.save_analysis, self.space_id, self.units, self.points, self.papers, self.items, bank,
            self._brief(finished=finished, reserved=reserved), unread_papers=self.unread_papers,
        )
