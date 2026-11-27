from __future__ import annotations

import asyncio
import json
from collections import Counter, defaultdict
from typing import Any
from uuid import uuid4

from app.analysis.course_data import CourseData, dumps
from app.analysis.results import _item_rows, _point_rows
from app.llm.gateway import LLMGateway
from app.llm.prompts import data_block
from app.llm.safety import LLMEntrypoint, register_llm_entrypoint
from app.llm.tagged import Node, parse_blocks
from app.repositories.mixins.common import _to_db, utcnow
from app.services.repository import SQLiteRepository

register_llm_entrypoint(
    LLMEntrypoint(
        id="analysis/practice_summary",
        module="app.analysis.practice_summary",
        method="complete_tagged",
        prompt_name="analysis/practice_summary",
        purpose="Synthesize cross-item solution methods and error traps from practice materials",
        safety_policy="analysis",
    ),
)

PRACTICE_SOURCE_KINDS = frozenset({"practice_exam", "practice", "homework", "error_set"})


def _json_block(name: str, value: object) -> str:
    return data_block(name, json.dumps(value, ensure_ascii=False, separators=(",", ":")))


def _text(node: Node, tag: str, *, required: bool = True) -> str:
    children = node.many(tag)
    if not children:
        if required:
            raise ValueError(f"Expected <{tag}> in <{node.tag}>.")
        return ""
    if len(children) != 1:
        raise ValueError(f"Expected one <{tag}> in <{node.tag}>.")
    return children[0].text.strip()


def compute_practice_stats(
    active_points: list[dict[str, Any]],
    practice_items: list[dict[str, Any]],
    *,
    accuracy_records: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Deterministically compute KP coverage, question types, difficulty distribution, and accuracy."""
    parent_ids = {item.get("parent_item_id") for item in practice_items if item.get("parent_item_id")}
    leaf_items = [
        item for item in practice_items
        if item["id"] not in parent_ids and (item.get("rule_status") or "current") != "superseded"
    ]
    active_by_id = {point["id"]: point for point in active_points}
    kp_to_items: dict[str, list[str]] = defaultdict(list)
    type_counts: Counter[str] = Counter()
    difficulty_counts: Counter[str] = Counter({"1": 0, "2": 0, "3": 0})

    for item in leaf_items:
        type_counts[str(item.get("type") or "unknown")] += 1
        diff = str(item.get("difficulty") or 2)
        difficulty_counts[diff] += 1
        for kp_id in item.get("kp_ids") or ():
            if kp_id in active_by_id and item["id"] not in kp_to_items[kp_id]:
                kp_to_items[kp_id].append(item["id"])

    covered_kps = [
        {
            "kp_id": kp_id,
            "kp_name": active_by_id[kp_id]["name"],
            "importance": active_by_id[kp_id]["importance"],
            "item_count": len(item_ids),
            "item_ids": item_ids,
        }
        for kp_id, item_ids in sorted(kp_to_items.items(), key=lambda pair: (-len(pair[1]), pair[0]))
    ]
    uncovered_kps = [
        {
            "kp_id": point["id"],
            "kp_name": point["name"],
            "importance": point["importance"],
        }
        for point in active_points
        if point["id"] not in kp_to_items and not point.get("assumed")
    ]
    eligible_total = len(covered_kps) + len(uncovered_kps)
    coverage_ratio = round(len(covered_kps) / eligible_total, 4) if eligible_total else 0.0

    answered_count = 0
    correct_count = 0
    for rec in accuracy_records or ():
        verdict = rec.get("verdict")
        if verdict is None and rec.get("is_correct") is not None:
            verdict = "correct" if rec["is_correct"] else "incorrect"
        if verdict in {"correct", "incorrect", "partial", "dont_know"}:
            answered_count += 1
            if verdict == "correct":
                correct_count += 1
    accuracy_rate = round(correct_count / answered_count, 4) if answered_count else None

    return {
        "total_items": len(leaf_items),
        "covered_kp_count": len(covered_kps),
        "uncovered_kp_count": len(uncovered_kps),
        "coverage_ratio": coverage_ratio,
        "covered_kps": covered_kps,
        "uncovered_kps": uncovered_kps,
        "question_types": dict(type_counts),
        "difficulty_distribution": {k: int(v) for k, v in sorted(difficulty_counts.items())},
        "accuracy": {
            "answered_count": answered_count,
            "correct_count": correct_count,
            "accuracy_rate": accuracy_rate,
        },
    }


def _parse_practice_summary(raw: str, valid_item_ids: set[str]) -> dict[str, Any]:
    """Parse LLM practice summary and drop every insight lacking valid item ID citations."""
    roots = parse_blocks(raw)
    summary_nodes = [node for node in roots if node.tag == "summary"]
    container = summary_nodes[0] if summary_nodes else None
    overview = _text(container, "overview", required=False) if container is not None else ""
    method_nodes = container.many("method") if container is not None else [n for n in roots if n.tag == "method"]
    trap_nodes = container.many("trap") if container is not None else [n for n in roots if n.tag == "trap"]

    methods: list[dict[str, Any]] = []
    error_traps: list[dict[str, Any]] = []
    dropped_ungrounded = 0
    grounded_ids: set[str] = set()

    for node in method_nodes:
        title = _text(node, "title", required=False)
        description = _text(node, "description", required=False)
        cited = list(dict.fromkeys(
            child.text.strip()
            for child in node.many("item_id")
            if child.text.strip() in valid_item_ids
        ))
        if not cited or not (title or description):
            dropped_ungrounded += 1
            continue
        grounded_ids.update(cited)
        methods.append({
            "title": title,
            "description": description,
            "item_ids": cited,
        })

    for node in trap_nodes:
        title = _text(node, "title", required=False)
        description = _text(node, "description", required=False)
        cited = list(dict.fromkeys(
            child.text.strip()
            for child in node.many("item_id")
            if child.text.strip() in valid_item_ids
        ))
        if not cited or not (title or description):
            dropped_ungrounded += 1
            continue
        grounded_ids.update(cited)
        error_traps.append({
            "title": title,
            "description": description,
            "item_ids": cited,
        })

    return {
        "overview": overview,
        "methods": methods,
        "error_traps": error_traps,
        "dropped_ungrounded_count": dropped_ungrounded,
        "grounded_item_ids": sorted(grounded_ids),
    }


def _select_practice_materials(
    materials: list[dict[str, Any]],
    material_ids: list[str] | None,
) -> list[dict[str, Any]]:
    by_id = {m["id"]: m for m in materials}
    if material_ids is not None:
        selected: list[dict[str, Any]] = []
        for mat_id in material_ids:
            mat = by_id.get(mat_id)
            if mat is None:
                continue
            source_kind = mat.get("source_kind")
            if source_kind == "past_paper" or (source_kind is None and mat.get("role") == "exam"):
                raise ValueError(
                    "practice_summary only supports practice_exam, practice, homework, and error_set materials.",
                )
            if source_kind in PRACTICE_SOURCE_KINDS or mat.get("role") == "exercise":
                selected.append(mat)
        return selected

    return [
        mat for mat in materials
        if (mat.get("source_kind") in PRACTICE_SOURCE_KINDS)
        or (mat.get("source_kind") is None and mat.get("role") == "exercise")
    ]


async def generate_practice_summary(
    repository: SQLiteRepository,
    gateway: LLMGateway,
    course_id: str,
    *,
    material_ids: list[str] | None = None,
    item_results: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Create a grounded practice_summary without emitting predictions or altering exam weights."""
    data = CourseData(repository)
    course = await asyncio.to_thread(data.course, course_id)
    materials = await asyncio.to_thread(data.material_rows, course_id)
    selected_materials = _select_practice_materials(materials, material_ids)
    selected_ids = [mat["id"] for mat in selected_materials]
    if not selected_ids:
        raise ValueError("No practice materials are available for practice_summary.")

    with repository.connection() as conn:
        active_points = [p for p in _point_rows(conn, course_id) if p["status"] == "active"]
        all_items = _item_rows(conn, course_id)
        practice_items = [
            item for item in all_items
            if item["material_id"] in set(selected_ids)
            and (item.get("source_kind") or "practice") != "past_paper"
            and (item.get("rule_status") or "current") != "superseded"
        ]
        bank_ids = [
            row["id"]
            for row in conn.execute(
                "SELECT id, exam_item_id FROM item_bank WHERE space_id = ?",
                (course_id,),
            )
            if row["exam_item_id"] in {item["id"] for item in practice_items}
        ]
        evidence_rows: list[dict[str, Any]] = []
        if bank_ids:
            placeholders = ",".join("?" for _ in bank_ids)
            evidence_rows = [
                dict(row)
                for row in conn.execute(
                    f"SELECT item_ref, verdict FROM evidence WHERE space_id = ? AND item_ref IN ({placeholders})",
                    (course_id, *bank_ids),
                )
            ]

    accuracy_records = list(item_results or []) + evidence_rows
    stats = compute_practice_stats(active_points, practice_items, accuracy_records=accuracy_records)

    valid_item_ids = {item["id"] for item in practice_items}
    if practice_items:
        compact_items = [
            {
                "id": item["id"],
                "no": item["no"],
                "type": item["type"],
                "stem": item["stem"][:600],
                "kp_ids": item["kp_ids"],
                "difficulty": item.get("difficulty"),
            }
            for item in practice_items
        ]
        synthesis = await gateway.complete_tagged(
            "analysis",
            "analysis/practice_summary",
            {
                "course_context": _json_block("course", {"id": course_id, "name": course.name}),
                "practice_stats": _json_block("stats", stats),
                "practice_items": _json_block("items", compact_items),
            },
            parse=lambda raw: _parse_practice_summary(raw, valid_item_ids),
            cache=True,
            max_tokens=4096,
            entrypoint="analysis/practice_summary",
        )
    else:
        synthesis = {
            "overview": "",
            "methods": [],
            "error_traps": [],
            "dropped_ungrounded_count": 0,
            "grounded_item_ids": [],
        }

    summary_id = str(uuid4())
    now = _to_db(utcnow())
    with repository.connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            """INSERT INTO practice_summaries(id, space_id, material_ids_json, stats_json, summary_json, created_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (summary_id, course_id, dumps(selected_ids), dumps(stats), dumps(synthesis), now),
        )

    return {
        "id": summary_id,
        "course_id": course_id,
        "material_ids": selected_ids,
        "stats": stats,
        "summary": synthesis,
        "created_at": now,
    }


def list_practice_summaries(repository: SQLiteRepository, course_id: str) -> list[dict[str, Any]]:
    CourseData(repository).course(course_id)
    with repository.connection() as conn:
        rows = conn.execute(
            """SELECT id, space_id, material_ids_json, stats_json, summary_json, created_at
               FROM practice_summaries WHERE space_id = ? ORDER BY created_at DESC, id DESC""",
            (course_id,),
        ).fetchall()
    return [
        {
            "id": row["id"],
            "course_id": row["space_id"],
            "material_ids": json.loads(row["material_ids_json"] or "[]"),
            "stats": json.loads(row["stats_json"] or "{}"),
            "summary": json.loads(row["summary_json"] or "{}"),
            "created_at": row["created_at"],
        }
        for row in rows
    ]
