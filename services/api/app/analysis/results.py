from __future__ import annotations

import json
from collections import defaultdict
from graphlib import CycleError, TopologicalSorter
from typing import Any

from app.analysis.course_data import CourseData, dumps
from app.analysis.exam_stats import compute_exam_analysis, exam_statistics
from app.analysis.model_analysis import normalize_name
from app.analysis.models import (
    CourseMap,
    CourseUnit,
    ExamItem,
    ExamReport,
    ExamReportKp,
    ImprovementItem,
    KnowledgePoint,
    NovelPatternEntry,
    PaperWeightBreakdown,
    PointUpdate,
)
from app.core.errors import ResourceNotFoundError
from app.repositories.mixins.common import _to_db, utcnow
from app.repositories.question_bank import QuestionBank
from app.tracks.loader import get_track


# Marks a rule reference that came from solving the question again with the text of the rule in force.
REVERIFIED = "reverified-current-rule"


def _point_rows(conn, space_id: str) -> list[dict]:
    records = []
    edges = defaultdict(list)
    for row in conn.execute(
        "SELECT from_kp, to_kp FROM kp_edges WHERE space_id = ? ORDER BY from_kp", (space_id,),
    ):
        edges[row["to_kp"]].append(row["from_kp"])
    for row in conn.execute(
        "SELECT * FROM knowledge_points WHERE space_id = ? ORDER BY ord, id", (space_id,),
    ):
        point = dict(row)
        for field in ("must_know", "pitfalls", "question_types", "source_refs", "locked_fields"):
            point[field] = json.loads(point.pop(f"{field}_json") or "[]")
        point["prerequisite_ids"] = edges[point["id"]]
        records.append(point)
    return records


def _item_rows(conn, space_id: str) -> list[dict]:
    links = defaultdict(list)
    for row in conn.execute(
        """SELECT l.item_id, l.kp_id FROM item_kp l JOIN exam_items i ON i.id = l.item_id
           JOIN knowledge_points k ON k.id = l.kp_id AND k.space_id = i.space_id
           WHERE i.space_id = ? AND k.status = 'active' ORDER BY l.kp_id""", (space_id,),
    ):
        links[row["item_id"]].append(row["kp_id"])
    records = []
    for row in conn.execute(
        """SELECT i.*, p.name AS exam_name, p.year, p.source_kind, p.region,
                  p.paper_variant, p.sitting, p.set_no
           FROM exam_items i
           LEFT JOIN exam_papers p ON p.id = i.paper_id AND p.space_id = i.space_id
           WHERE i.space_id = ? ORDER BY p.year DESC, i.rowid""", (space_id,),
    ):
        item = dict(row)
        item["options"] = json.loads(item.pop("options_json") or "{}")
        item["page_refs"] = json.loads(item.pop("page_refs_json") or "[]")
        item["rule_refs"] = json.loads(item.pop("rule_refs_json", None) or "[]")
        item["rule_status"] = item.get("rule_status") or "current"
        item["kp_ids"] = links[item["id"]]
        records.append(item)
    return records


def _course_context_from_conn(conn, space_id: str) -> dict[str, Any]:
    space = conn.execute(
        "SELECT track_id, subject_id FROM study_spaces WHERE id = ?", (space_id,),
    ).fetchone()
    enrollment_row = conn.execute(
        "SELECT enrollment_json FROM course_enrollment WHERE space_id = ?", (space_id,),
    ).fetchone()
    profile_row = conn.execute(
        "SELECT profile_json FROM learner_profile WHERE id = 1",
    ).fetchone()
    enrollment = json.loads(enrollment_row["enrollment_json"] or "{}") if enrollment_row else {}
    profile = json.loads(profile_row["profile_json"] or "{}") if profile_row else {}
    track_id = enrollment.get("track_id") or (space["track_id"] if space else None)
    subject_id = enrollment.get("subject_id") or (space["subject_id"] if space else None)
    return {
        "track_id": track_id,
        "subject_id": subject_id,
        "learner_region": enrollment.get("region") or profile.get("region"),
        "learner_variant": enrollment.get("exam_variant") or profile.get("exam_variant"),
        "local_reform_year": enrollment.get("local_reform_year"),
    }


def _stats(
    conn,
    space_id: str,
    points: list[dict],
    papers: list[dict],
    items: list[dict],
    *,
    context: dict[str, Any] | None = None,
) -> dict[str, dict[str, Any]]:
    ctx = context if context is not None else _course_context_from_conn(conn, space_id)
    results = exam_statistics(
        points,
        papers,
        items,
        track_id=ctx.get("track_id"),
        subject_id=ctx.get("subject_id"),
        learner_region=ctx.get("learner_region"),
        learner_variant=ctx.get("learner_variant"),
        local_reform_year=ctx.get("local_reform_year"),
    )
    conn.execute("DELETE FROM kp_exam_stats WHERE space_id = ?", (space_id,))
    now = _to_db(utcnow())
    conn.executemany(
        """INSERT INTO kp_exam_stats VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        [(key, space_id, item["n_items"], item["score_share"], item["recency_weight"], item["trend"],
          dumps(item["types"]), dumps(item["novel_flags"]), item["weight"], now) for key, item in results.items()],
    )
    return results


def refresh_stats(conn, space_id: str) -> dict[str, dict[str, Any]]:
    """Recompute how much each point counts in the exams, from the papers the course has now."""
    points = [point for point in _point_rows(conn, space_id) if point["status"] == "active"]
    papers = [dict(row) for row in conn.execute("SELECT * FROM exam_papers WHERE space_id = ?", (space_id,))]
    return _stats(conn, space_id, points, papers, _item_rows(conn, space_id))


def _active_reserved_paper_ids(conn, space_id: str) -> set[str]:
    """Identify papers locked by an in-progress reserved-paper practice exam run."""
    runs = conn.execute(
        """SELECT item_refs_json FROM practice_runs
           WHERE space_id = ? AND status = 'active' AND kind != 'practice'""",
        (space_id,),
    ).fetchall()
    if not runs:
        return set()
    locked: set[str] = {
        row["id"]
        for row in conn.execute(
            "SELECT id FROM exam_papers WHERE space_id = ? AND reserved_for_mock = 1",
            (space_id,),
        )
    }
    item_refs = [
        ref
        for run in runs
        for ref in json.loads(run["item_refs_json"] or "[]")
        if isinstance(ref, str)
    ]
    if item_refs:
        placeholders = ",".join("?" for _ in item_refs)
        for row in conn.execute(
            f"""SELECT DISTINCT i.paper_id FROM item_bank b
                JOIN exam_items i ON i.id = b.exam_item_id
                WHERE b.space_id = ? AND b.id IN ({placeholders}) AND i.paper_id IS NOT NULL""",
            (space_id, *item_refs),
        ):
            locked.add(row["paper_id"])
    return locked


def _is_bank_item_allowed(rule_status: str, *, version_gate_enabled: bool) -> bool:
    """Enforce G-I4 for item_bank / scoring / diagnosis / mastery eligibility."""
    if rule_status == "superseded":
        return False
    if version_gate_enabled and rule_status == "unknown":
        return False
    return True


def _use_questions(
    questions: QuestionBank, entries: list[dict], items: list[dict], points: dict[str, dict],
    *, version_gate_enabled: bool,
) -> None:
    """Put verified questions into use and decide what happens to those of the other exam items."""
    allowed = {
        item["id"] for item in items
        if _is_bank_item_allowed(item.get("rule_status") or "current", version_gate_enabled=version_gate_enabled)
    }
    in_use = set()
    for entry in entries:
        exam_item_id = entry.get("exam_item_id")
        kp_id = _redirect(entry["kp_id"], points)
        if kp_id and entry["verify_status"] == "verified" and (exam_item_id is None or exam_item_id in allowed):
            questions.store({**entry, "kp_id": kp_id})
            in_use.add(exam_item_id)
    for item in items:
        if item["id"] not in allowed:
            questions.withdraw(item["id"], "rule_outdated")
        elif item["id"] not in in_use and item.get("answer_status") == "official_disputed":
            questions.withdraw(item["id"], "answer_disputed")
        elif item["id"] not in in_use:
            questions.keep(item)
    questions.reserve_papers("exam_item_id IS NOT NULL")


def _redirect(point_id: str, records: dict[str, dict]) -> str | None:
    visited = set()
    while point_id and point_id not in visited and point_id in records:
        point = records[point_id]
        if point.get("status", "active") == "active":
            return point_id
        visited.add(point_id)
        point_id = point.get("merged_into")
    return None


def _union_refs(*groups: list[dict]) -> list[dict]:
    return list({
        (ref["material_id"], ref["page_no"]): ref for group in groups for ref in group
    }.values())


def _follows(graph: dict[str, set[str]], later: str, earlier: str) -> bool:
    pending, visited = [later], set()
    while pending:
        current = pending.pop()
        if current == earlier:
            return True
        if current not in visited:
            visited.add(current)
            pending.extend(graph.get(current, ()))
    return False


def _set_edges(conn, space_id: str, points: dict[str, dict], *, yielding: bool = False) -> None:
    """Store what comes before what. If `yielding`, an order from the model gives way to one the student has fixed."""
    active = {key: row for key, row in points.items() if row["status"] == "active"}
    graph: dict[str, set[str]] = {}
    for key, point in sorted(active.items(), key=lambda entry: "prerequisite_ids" not in entry[1]["locked_fields"]):
        fixed = "prerequisite_ids" in point["locked_fields"]
        graph[key] = {
            target for pred in point["prerequisite_ids"]
            if (target := _redirect(pred, points)) and target != key
        }
        if yielding and not fixed:
            graph[key] = {pred for pred in graph[key] if not _follows(graph, pred, key)}
    try:
        list(TopologicalSorter(graph).static_order())
    except CycleError:
        raise ValueError("The prerequisite relationships would form a cycle.") from None
    conn.execute("DELETE FROM kp_edges WHERE space_id = ?", (space_id,))
    conn.executemany(
        "INSERT INTO kp_edges VALUES (?, ?, ?, ?)",
        [(space_id, pred, key, "owner" if "prerequisite_ids" in active[key]["locked_fields"] else "analysis")
         for key, deps in graph.items() for pred in sorted(deps)],
    )


class CourseResults:
    def __init__(self, data: CourseData) -> None:
        self.data = data
        self.repository = data.repository

    def points(self, space_id: str) -> list[dict]:
        with self.repository.connection() as conn:
            return _point_rows(conn, space_id)

    def papers(self, space_id: str) -> list[dict]:
        with self.repository.connection() as conn:
            return [
                dict(row)
                for row in conn.execute(
                    "SELECT * FROM exam_papers WHERE space_id = ? ORDER BY year DESC, id",
                    (space_id,),
                )
            ]

    def locked_reserved_paper_id(self, space_id: str) -> str | None:
        with self.repository.connection() as conn:
            locked = sorted(_active_reserved_paper_ids(conn, space_id))
        return locked[0] if locked else None

    def existing_item_mappings(
        self, space_id: str,
    ) -> tuple[dict[str, list[str]], dict[tuple[str, str], list[str]]]:
        """Return existing item->KP mappings by item id and by (normalized_stem, type)."""
        with self.repository.connection() as conn:
            rows = _item_rows(conn, space_id)
        by_id: dict[str, list[str]] = {}
        by_signature: dict[tuple[str, str], list[str]] = {}
        for item in rows:
            if item["kp_ids"]:
                by_id[item["id"]] = list(item["kp_ids"])
                sig = (normalize_name(item["stem"]), item["type"])
                by_signature.setdefault(sig, list(item["kp_ids"]))
        return by_id, by_signature

    def course_map(self, space_id: str) -> CourseMap:
        course = self.data.course(space_id)
        with self.repository.connection() as conn:
            conn.execute("BEGIN")
            point_rows = _point_rows(conn, space_id)
            unit_rows = conn.execute(
                "SELECT id, title FROM units WHERE space_id = ? ORDER BY ord, id", (space_id,),
            ).fetchall()
            stats = {}
            for row in conn.execute("SELECT * FROM kp_exam_stats WHERE space_id = ?", (space_id,)):
                stats[row["kp_id"]] = {
                    **dict(row), "types": json.loads(row["types_json"]), "novel_flags": json.loads(row["novel_json"]),
                }
            has_exams = bool(conn.execute(
                "SELECT 1 FROM exam_papers WHERE space_id = ? AND source_kind = 'past_paper' LIMIT 1",
                (space_id,),
            ).fetchone())
        by_unit = defaultdict(list)
        for point in point_rows:
            if point["status"] == "active":
                by_unit[point["unit_id"]].append(KnowledgePoint(**point, stats=stats.get(point["id"])))
        units = [
            CourseUnit(id=row["id"], title=row["title"], knowledge_points=by_unit[row["id"]])
            for row in unit_rows if by_unit[row["id"]]
        ]
        if by_unit[None]:
            units.append(CourseUnit(id="external", title="", knowledge_points=by_unit[None]))
        warnings = (course.brief or {}).get("warnings", [])
        return CourseMap(units=units, brief=course.brief, warnings=warnings, has_exams=has_exams)

    def exam_items(self, space_id: str, *, kp_id: str | None, unmapped: bool) -> list[ExamItem]:
        self.data.course(space_id)
        with self.repository.connection() as conn:
            records = _item_rows(conn, space_id)
        return [
            ExamItem.model_validate(item) for item in records
            if (kp_id is None or kp_id in item["kp_ids"]) and (not unmapped or not item["kp_ids"])
        ]

    def exam_report(self, space_id: str, *, current_year: int | None = None) -> ExamReport:
        """Build the full structured Exam Report with breakdowns and high-leverage improvements."""
        self.data.course(space_id)
        with self.repository.connection() as conn:
            ctx = _course_context_from_conn(conn, space_id)
            point_rows = _point_rows(conn, space_id)
            active_points = [point for point in point_rows if point["status"] == "active"]
            papers = [
                dict(row)
                for row in conn.execute(
                    "SELECT * FROM exam_papers WHERE space_id = ? ORDER BY year DESC, id",
                    (space_id,),
                )
            ]
            items = _item_rows(conn, space_id)
            mastery_map = {
                row["kp_id"]: {"p": float(row["p"]), "status": row["status"]}
                for row in conn.execute(
                    "SELECT kp_id, p, status FROM kp_mastery WHERE space_id = ?",
                    (space_id,),
                )
            }
            materials = {
                row["id"]: dict(row)
                for row in conn.execute(
                    "SELECT id, title, filename, role FROM materials WHERE space_id = ?",
                    (space_id,),
                )
            }

        stats, raw_report = compute_exam_analysis(
            active_points,
            papers,
            items,
            track_id=ctx.get("track_id"),
            subject_id=ctx.get("subject_id"),
            learner_region=ctx.get("learner_region"),
            learner_variant=ctx.get("learner_variant"),
            local_reform_year=ctx.get("local_reform_year"),
            current_year=current_year,
        )

        kp_entries: list[ExamReportKp] = []
        novel_patterns: list[NovelPatternEntry] = []
        improvements: list[ImprovementItem] = []

        for point in active_points:
            kp_id = point["id"]
            st = stats.get(kp_id, {
                "n_items": 0, "score_share": 0.0, "recency_weight": 0.0,
                "trend": "unknown", "types": {}, "novel_flags": [], "weight": 0.0,
            })
            kp_entry = ExamReportKp(
                kp_id=kp_id,
                name=point["name"],
                importance=point["importance"],
                weight=float(st["weight"]),
                score_share=float(st["score_share"]),
                recency_weight=float(st["recency_weight"]),
                n_items=int(st["n_items"]),
                trend=str(st["trend"]),
                types=dict(st["types"]),
                novel_flags=list(st["novel_flags"]),
                source_refs=list(point.get("source_refs") or []),
            )
            kp_entries.append(kp_entry)
            if st["novel_flags"]:
                novel_patterns.append(
                    NovelPatternEntry(
                        kp_id=kp_id,
                        kp_name=point["name"],
                        novel_types=list(st["novel_flags"]),
                        weight=float(st["weight"]),
                    ),
                )
            if not point.get("assumed"):
                m_entry = mastery_map.get(kp_id, {"p": 0.0, "status": "unseen"})
                m_prob = float(m_entry["p"])
                leverage = float(st["weight"]) * (1.0 - m_prob)
                improvements.append(
                    ImprovementItem(
                        kp_id=kp_id,
                        kp_name=point["name"],
                        weight=float(st["weight"]),
                        mastery=m_prob,
                        leverage=round(leverage, 6),
                        status=str(m_entry["status"]),
                        trend=str(st["trend"]),
                    ),
                )

        kp_entries.sort(key=lambda entry: (-entry.weight, entry.kp_id))
        rising_kps = [entry for entry in kp_entries if entry.trend == "rising"]
        falling_kps = [entry for entry in kp_entries if entry.trend == "falling"]
        novel_patterns.sort(key=lambda entry: (-entry.weight, entry.kp_id))
        improvements.sort(key=lambda entry: (-entry.leverage, -entry.weight, entry.kp_id))

        provenance: list[dict[str, Any]] = []
        for paper in papers:
            mat = materials.get(paper["material_id"], {})
            provenance.append({
                "kind": "paper",
                "paper_id": paper["id"],
                "material_id": paper["material_id"],
                "title": paper.get("name") or mat.get("title") or "",
                "source_kind": paper.get("source_kind") or "past_paper",
                "year": paper.get("year"),
                "sitting": paper.get("sitting"),
                "set_no": paper.get("set_no"),
                "region": paper.get("region"),
                "paper_variant": paper.get("paper_variant"),
            })
        for point in active_points:
            if point.get("source_refs"):
                provenance.append({
                    "kind": "knowledge_point",
                    "kp_id": point["id"],
                    "kp_name": point["name"],
                    "page_refs": point["source_refs"],
                })

        return ExamReport(
            course_id=space_id,
            track_id=ctx.get("track_id"),
            subject_id=ctx.get("subject_id"),
            weighting_mode=raw_report["weighting_mode"],
            prior_share=float(raw_report["prior_share"]),
            stale_papers=bool(raw_report["stale_papers"]),
            summary_metadata=raw_report["summary_metadata"],
            formula=raw_report["formula"],
            papers=[PaperWeightBreakdown.model_validate(p) for p in raw_report["papers"]],
            top_kps=kp_entries[:15],
            rising_kps=rising_kps,
            falling_kps=falling_kps,
            novel_patterns=novel_patterns,
            breakpoint_notes=raw_report["breakpoint_notes"],
            region_notes=raw_report["region_notes"],
            improvement_list=improvements,
            source_provenance=provenance,
        )

    def known_decisions(self, space_id: str, items: list[dict]) -> dict[str, dict[str, Any]]:
        with self.repository.connection() as conn:
            return QuestionBank(conn, space_id).known_decisions(items)

    def points_with_own_diagnostic(self, space_id: str) -> set[str]:
        """Points that a model already wrote a diagnostic question for, which is in use or comes back with its point."""
        with self.repository.connection() as conn:
            return {row["kp_id"] for row in conn.execute(
                """SELECT kp_id FROM item_bank WHERE space_id = ? AND purpose = 'diagnostic' AND origin = 'generated'
                   AND (verify_status = 'verified' OR retired_reason = 'point_removed')""",
                (space_id,),
            )}

    def recompute_stats(self, space_id: str) -> dict[str, dict[str, Any]]:
        with self.repository.connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            return refresh_stats(conn, space_id)

    def revise_point(self, space_id: str, point_id: str, input: PointUpdate) -> KnowledgePoint:
        with self.repository.connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            points = {row["id"]: row for row in _point_rows(conn, space_id)}
            point = points.get(point_id)
            if not point or point["status"] != "active":
                raise ResourceNotFoundError("Knowledge point not found")
            changes = input.model_dump(exclude_unset=True, exclude_none=True, exclude={"merge_into", "deleted"})
            if input.merge_into and input.deleted:
                raise ValueError("Choose either merge or delete.")
            if input.prerequisite_ids is not None and any(
                pred == point_id or pred not in points or points[pred]["status"] != "active"
                for pred in input.prerequisite_ids
            ):
                raise ValueError("Select prerequisites from other active points in the same course.")
            point.update(changes)
            point["locked_fields"] = sorted(set(point["locked_fields"]) | changes.keys())
            if input.merge_into:
                target = points.get(input.merge_into)
                if not target or target["status"] != "active" or target["id"] == point_id:
                    raise ResourceNotFoundError("Merge target not found")
                target["source_refs"] = _union_refs(target["source_refs"], point["source_refs"])
                conn.execute(
                    "UPDATE knowledge_points SET source_refs_json = ? WHERE space_id = ? AND id = ?",
                    (dumps(target["source_refs"]), space_id, target["id"]),
                )
                conn.execute(
                    """INSERT OR IGNORE INTO item_kp SELECT l.item_id, ?, l.confidence FROM item_kp l
                       JOIN exam_items i ON i.id = l.item_id WHERE i.space_id = ? AND l.kp_id = ?""",
                    (target["id"], space_id, point_id),
                )
                for table in ("item_bank", "review_cards"):
                    conn.execute(
                        f"UPDATE {table} SET kp_id = ? WHERE space_id = ? AND kp_id = ?",
                        (target["id"], space_id, point_id),
                    )
                target["prerequisite_ids"] = sorted(set(target["prerequisite_ids"]) | set(point["prerequisite_ids"]))
                target["locked_fields"] = sorted(set(target["locked_fields"]) | {"prerequisite_ids"})
                conn.execute(
                    "UPDATE knowledge_points SET locked_fields_json = ? WHERE space_id = ? AND id = ?",
                    (dumps(target["locked_fields"]), space_id, target["id"]),
                )
                point.update(status="merged", merged_into=target["id"])
            elif input.deleted:
                point["status"] = "deleted"
            if point["status"] != "active":
                conn.execute(
                    """DELETE FROM item_kp WHERE kp_id = ? AND item_id IN
                       (SELECT id FROM exam_items WHERE space_id = ?)""", (point_id, space_id),
                )
            conn.execute(
                """UPDATE knowledge_points SET name = ?, importance = ?, locked_fields_json = ?,
                   status = ?, merged_into = ?, updated_at = ? WHERE space_id = ? AND id = ?""",
                (point["name"], point["importance"], dumps(point["locked_fields"]), point["status"],
                 point["merged_into"], _to_db(utcnow()), space_id, point_id),
            )
            QuestionBank(conn, space_id).follow_points()
            _set_edges(conn, space_id, points)
            papers = [dict(row) for row in conn.execute("SELECT * FROM exam_papers WHERE space_id = ?", (space_id,))]
            _stats(conn, space_id, [p for p in points.values() if p["status"] == "active"], papers, _item_rows(conn, space_id))
        return KnowledgePoint.model_validate(point)

    def prepare_points(
        self, space_id: str, candidates: list[dict], *, unread: dict[str, set[int]] | None = None,
    ) -> list[dict]:
        """Bring the points of a new reading together with those of the course.

        `unread` holds the pages of each file that could not be read this time. What was known from them stays.
        """
        existing = {p["id"]: p for p in self.points(space_id)}

        def stays(point: dict) -> bool:
            return bool(point["locked_fields"]) or any(
                ref["page_no"] in (unread or {}).get(ref["material_id"], ()) for ref in point["source_refs"]
            )

        reconciled = {}
        for new in candidates:
            point_id = new["id"]
            old = existing.get(point_id)
            if old and old["status"] in {"deleted", "merged"}:
                continue
            locked = old["locked_fields"] if old else []
            point = {**new, "locked_fields": locked, "status": "active", "merged_into": None}
            point.update({field: old[field] for field in locked})
            reconciled[point_id] = point
        for point_id, old in existing.items():
            if point_id not in reconciled:
                if old["status"] != "active":
                    reconciled[point_id] = old
                else:
                    reconciled[point_id] = {**old, "status": "active" if stays(old) else "archived"}
            if old["status"] == "merged" and old["merged_into"] in reconciled:
                target = reconciled[old["merged_into"]]
                target["source_refs"] = _union_refs(target["source_refs"], old["source_refs"])
        return list(reconciled.values())

    def save_analysis(
        self, space_id: str, units: list[dict], points: list[dict], papers: list[dict],
        items: list[dict], bank: list[dict], brief: dict, *, unread_papers: set[str] | frozenset[str] = frozenset(),
    ) -> None:
        """Store what a reading has found. Papers of the files in `unread_papers` stay as they were."""
        now = _to_db(utcnow())
        point_map = {point["id"]: point for point in points}
        active_points = [point for point in points if point["status"] == "active"]
        with self.repository.connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            ctx = _course_context_from_conn(conn, space_id)
            pack = get_track(ctx["track_id"]) if ctx.get("track_id") else None
            version_gate_enabled = bool(pack and pack.modules.version_gate is not None)
            locked_papers = _active_reserved_paper_ids(conn, space_id) | {
                row["id"] for row in conn.execute("SELECT id, material_id FROM exam_papers WHERE space_id = ?", (space_id,))
                if row["material_id"] in unread_papers
            }

            conn.executemany(
                """INSERT INTO units(id, space_id, title, ord) VALUES (?, ?, ?, ?)
                   ON CONFLICT(id) DO UPDATE SET title = excluded.title, ord = excluded.ord
                   WHERE units.space_id = excluded.space_id""",
                [(unit["id"], space_id, unit["title"], unit["ord"]) for unit in units],
            )
            for p in points:
                conn.execute(
                    """INSERT INTO knowledge_points(
                        id, space_id, unit_id, name, norm_name, kind, summary, must_know_json, formula,
                        pitfalls_json, question_types_json, importance, difficulty, assumed, ord,
                        source_refs_json, locked_fields_json, status, merged_into, created_at, updated_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                       ON CONFLICT(id) DO UPDATE SET unit_id = excluded.unit_id, name = excluded.name,
                         norm_name = excluded.norm_name, kind = excluded.kind, summary = excluded.summary,
                         must_know_json = excluded.must_know_json, formula = excluded.formula,
                         pitfalls_json = excluded.pitfalls_json, question_types_json = excluded.question_types_json,
                         importance = excluded.importance, difficulty = excluded.difficulty, assumed = excluded.assumed,
                         ord = excluded.ord, source_refs_json = excluded.source_refs_json,
                         locked_fields_json = excluded.locked_fields_json, status = excluded.status,
                         merged_into = excluded.merged_into, updated_at = excluded.updated_at
                       WHERE knowledge_points.space_id = excluded.space_id""",
                    (p["id"], space_id, p.get("unit_id"), p["name"], p["norm_name"], p["kind"], p["summary"],
                     dumps(p.get("must_know", [])), p.get("formula"), dumps(p.get("pitfalls", [])),
                     dumps(p.get("question_types", [])), p["importance"], p["difficulty"], bool(p.get("assumed")),
                     p.get("ord", 0), dumps(p["source_refs"]), dumps(p["locked_fields"]), p["status"],
                     p["merged_into"], p.get("created_at", now), now),
                )
            _set_edges(conn, space_id, point_map, yielding=True)

            # A question that the student had checked against the rule in force stays checked.
            for row in conn.execute(
                f"""SELECT id, rule_refs_json, answer_status FROM exam_items
                   WHERE space_id = ? AND rule_status = 'current' AND rule_refs_json LIKE '%{REVERIFIED}%'""",
                (space_id,),
            ):
                for item in items:
                    if item["id"] == row["id"]:
                        item.update(rule_status="current", rule_refs=json.loads(row["rule_refs_json"]),
                                    answer_status=row["answer_status"])

            questions = QuestionBank(conn, space_id)
            locked = ",".join("?" for _ in locked_papers)
            free = f"(i.paper_id IS NULL OR i.paper_id NOT IN ({locked}))"
            places = questions.unlink(free, *locked_papers)
            conn.execute(f"DELETE FROM exam_items AS i WHERE space_id = ? AND {free}", (space_id, *locked_papers))
            conn.execute(f"DELETE FROM exam_papers WHERE space_id = ? AND id NOT IN ({locked})", (space_id, *locked_papers))

            for p in papers:
                if p["id"] in locked_papers:
                    continue
                conn.execute(
                    """INSERT INTO exam_papers(
                        id, space_id, material_id, name, year, term, full_score, reserved_for_mock,
                        source_kind, region, paper_variant, sitting, set_no)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (p["id"], space_id, p["material_id"], p.get("name"), p.get("year"), p.get("term"),
                     p.get("full_score"), bool(p.get("reserved_for_mock")),
                     p.get("source_kind") or "past_paper", p.get("region"),
                     p.get("paper_variant"), p.get("sitting"), p.get("set_no")),
                )

            for item in items:
                if item.get("paper_id") in locked_papers:
                    continue
                conn.execute(
                    """INSERT INTO exam_items(
                        id, space_id, paper_id, material_id, no, type, stem,
                        options_json, answer, solution, score, difficulty, answer_status,
                        page_refs_json, rule_refs_json, rule_status, created_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (item["id"], space_id, item.get("paper_id"), item["material_id"], item["no"], item["type"],
                     item["stem"], dumps(item["options"]), item.get("answer"), item.get("solution"), item.get("score"),
                     item.get("difficulty"), item["answer_status"], dumps(item["page_refs"]),
                     dumps(item.get("rule_refs", [])), item.get("rule_status") or "current", now),
                )
                item["kp_ids"] = sorted({
                    target for kp in item["kp_ids"] if (target := _redirect(kp, point_map))
                })
                conn.executemany(
                    "INSERT INTO item_kp VALUES (?, ?, ?)",
                    [(item["id"], kp, item.get("kp_confidence", {}).get(kp, "medium")) for kp in item["kp_ids"]],
                )
            conn.executemany(
                "UPDATE exam_items SET parent_item_id = ? WHERE space_id = ? AND id = ?",
                [(i["parent_item_id"], space_id, i["id"]) for i in items
                 if i.get("parent_item_id") and i.get("paper_id") not in locked_papers],
            )
            questions.relink(places)
            _use_questions(
                questions, bank, [item for item in items if item.get("paper_id") not in locked_papers], point_map,
                version_gate_enabled=version_gate_enabled,
            )
            questions.retire_unplaced(places, "replaced")
            questions.follow_points()
            all_papers = [dict(row) for row in conn.execute("SELECT * FROM exam_papers WHERE space_id = ?", (space_id,))]
            _stats(conn, space_id, active_points, all_papers, _item_rows(conn, space_id), context=ctx)
            conn.execute(
                "UPDATE study_spaces SET brief_json = ?, updated_at = ? WHERE id = ?", (dumps(brief), now, space_id),
            )

    def save_incremental_paper(
        self,
        space_id: str,
        *,
        paper: dict[str, Any] | None,
        items: list[dict[str, Any]],
        bank: list[dict[str, Any]],
        reserve_fn,
    ) -> dict[str, Any]:
        """Upsert one newly imported paper & items without disrupting other papers or active practice exams."""
        now = _to_db(utcnow())
        with self.repository.connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            ctx = _course_context_from_conn(conn, space_id)
            pack = get_track(ctx["track_id"]) if ctx.get("track_id") else None
            version_gate_enabled = bool(pack and pack.modules.version_gate is not None)
            locked_papers = _active_reserved_paper_ids(conn, space_id)
            points = _point_rows(conn, space_id)
            point_map = {point["id"]: point for point in points}
            active_points = [point for point in points if point["status"] == "active"]

            questions = QuestionBank(conn, space_id)
            places = {}
            if paper is not None and paper["id"] not in locked_papers:
                former = conn.execute(
                    "SELECT id FROM exam_papers WHERE space_id = ? AND material_id = ? AND id != ?",
                    (space_id, paper["material_id"], paper["id"]),
                ).fetchone()
                if former is not None:
                    places = questions.unlink("i.paper_id = ?", former["id"])
                    conn.execute("DELETE FROM exam_papers WHERE space_id = ? AND id = ?", (space_id, former["id"]))
                conn.execute(
                    """INSERT INTO exam_papers(
                        id, space_id, material_id, name, year, term, full_score, reserved_for_mock,
                        source_kind, region, paper_variant, sitting, set_no)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                       ON CONFLICT(id) DO UPDATE SET
                         name = excluded.name,
                         year = excluded.year,
                         term = excluded.term,
                         full_score = excluded.full_score,
                         source_kind = excluded.source_kind,
                         region = excluded.region,
                         paper_variant = excluded.paper_variant,
                         sitting = excluded.sitting,
                         set_no = excluded.set_no""",
                    (
                        paper["id"], space_id, paper["material_id"], paper.get("name"),
                        paper.get("year"), paper.get("term"), paper.get("full_score"),
                        bool(paper.get("reserved_for_mock")),
                        paper.get("source_kind") or "past_paper",
                        paper.get("region"), paper.get("paper_variant"),
                        paper.get("sitting"), paper.get("set_no"),
                    ),
                )

            for item in items:
                if item.get("paper_id") in locked_papers:
                    continue
                conn.execute(
                    """INSERT INTO exam_items(
                        id, space_id, paper_id, material_id, no, type, stem,
                        options_json, answer, solution, score, difficulty, answer_status,
                        page_refs_json, rule_refs_json, rule_status, created_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                       ON CONFLICT(id) DO UPDATE SET
                         paper_id = excluded.paper_id,
                         no = excluded.no,
                         type = excluded.type,
                         stem = excluded.stem,
                         options_json = excluded.options_json,
                         answer = excluded.answer,
                         solution = excluded.solution,
                         score = excluded.score,
                         difficulty = excluded.difficulty,
                         answer_status = excluded.answer_status,
                         page_refs_json = excluded.page_refs_json,
                         rule_refs_json = excluded.rule_refs_json,
                         rule_status = excluded.rule_status""",
                    (
                        item["id"], space_id, item.get("paper_id"), item["material_id"],
                        item["no"], item["type"], item["stem"], dumps(item.get("options", {})),
                        item.get("answer"), item.get("solution"), item.get("score"),
                        item.get("difficulty"), item.get("answer_status", "unverified"),
                        dumps(item.get("page_refs", [])), dumps(item.get("rule_refs", [])),
                        item.get("rule_status") or "current", now,
                    ),
                )
                resolved_kps = sorted({
                    target for kp in item.get("kp_ids", []) if (target := _redirect(kp, point_map))
                })
                item["kp_ids"] = resolved_kps
                conn.execute("DELETE FROM item_kp WHERE item_id = ?", (item["id"],))
                conn.executemany(
                    "INSERT INTO item_kp VALUES (?, ?, ?)",
                    [(item["id"], kp, item.get("kp_confidence", {}).get(kp, "medium")) for kp in resolved_kps],
                )
            conn.executemany(
                "UPDATE exam_items SET parent_item_id = ? WHERE space_id = ? AND id = ?",
                [(i["parent_item_id"], space_id, i["id"]) for i in items
                 if i.get("parent_item_id") and i.get("paper_id") not in locked_papers],
            )
            questions.relink(places)

            all_papers = [dict(row) for row in conn.execute("SELECT * FROM exam_papers WHERE space_id = ?", (space_id,))]
            locked_id = sorted(locked_papers)[0] if locked_papers else None
            reserved_ids = reserve_fn(all_papers, locked_reserved_paper_id=locked_id)
            for row in all_papers:
                is_reserved = row["id"] in reserved_ids
                conn.execute(
                    "UPDATE exam_papers SET reserved_for_mock = ? WHERE space_id = ? AND id = ?",
                    (int(is_reserved), space_id, row["id"]),
                )
                row["reserved_for_mock"] = int(is_reserved)

            _use_questions(
                questions, bank, [item for item in items if item.get("paper_id") not in locked_papers], point_map,
                version_gate_enabled=version_gate_enabled,
            )
            questions.retire_unplaced(places, "replaced")
            stats = _stats(conn, space_id, active_points, all_papers, _item_rows(conn, space_id), context=ctx)
        return {"reserved_paper_ids": sorted(reserved_ids), "stats": stats}
