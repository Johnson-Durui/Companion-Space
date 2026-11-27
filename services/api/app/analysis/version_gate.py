from __future__ import annotations

import asyncio
import json
import re
import unicodedata
from copy import deepcopy
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from app.analysis.course_data import CourseData, dumps
from app.analysis.item_verifier import ItemVerifier
from app.analysis.models import RuleStatus
from app.analysis.results import CourseResults, _item_rows
from app.core.errors import ResourceNotFoundError
from app.llm.gateway import LLMGateway
from app.llm.prompts import data_block
from app.llm.safety import LLMEntrypoint, register_llm_entrypoint
from app.llm.tagged import Node, parse_blocks
from app.repositories.mixins.common import _to_db, utcnow
from app.services.repository import SQLiteRepository
from app.tracks.loader import get_rule_versions, get_track
from app.tracks.models import RuleVersionEntry, RuleVersionTable

register_llm_entrypoint(
    LLMEntrypoint(
        id="analysis/rule_ref_extract",
        module="app.analysis.version_gate",
        method="complete_tagged",
        prompt_name="analysis/rule_ref_extract",
        purpose="Extract rule and norm references from exam items for version-gate validation",
        safety_policy="analysis",
    ),
)

_BOOK_TITLE_RE = re.compile("\u300a([^\u300b]{2,60})\u300b")
_BANK_TYPES = {"blank": "short", "proof": "steps", "essay": "explain"}


def _norm(text: str) -> str:
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text)).casefold()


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


def _parse_rule_refs(raw: str, valid_item_ids: set[str]) -> dict[str, list[dict[str, str]]]:
    result: dict[str, list[dict[str, str]]] = {item_id: [] for item_id in valid_item_ids}
    for node in parse_blocks(raw):
        if node.tag != "item_refs":
            continue
        item_id = _text(node, "item_id")
        if item_id not in valid_item_ids:
            continue
        refs: list[dict[str, str]] = []
        for ref in node.many("ref"):
            rule_id = _text(ref, "rule_id", required=False)
            citation = _text(ref, "citation", required=False)
            matched_name = _text(ref, "matched_name", required=False)
            if rule_id or citation or matched_name:
                refs.append({
                    "rule_id": rule_id,
                    "citation": citation,
                    "matched_name": matched_name,
                })
        result[item_id] = refs
    return result


def _build_entry_index(
    table: RuleVersionTable,
) -> tuple[dict[str, RuleVersionEntry], list[tuple[str, str, RuleVersionEntry]]]:
    by_id = {entry.id: entry for entry in table.entries}
    phrases: list[tuple[str, str, RuleVersionEntry]] = []
    seen: set[tuple[str, str]] = set()
    for entry in table.entries:
        for raw_label in (entry.name, *entry.aliases):
            normalized = _norm(raw_label)
            if len(normalized) < 2:
                continue
            key = (entry.id, normalized)
            if key not in seen:
                seen.add(key)
                phrases.append((normalized, raw_label, entry))
    phrases.sort(key=lambda pair: (-len(pair[0]), pair[0]))
    return by_id, phrases


def _match_deterministic(
    item: dict[str, Any],
    phrases: list[tuple[str, str, RuleVersionEntry]],
) -> list[dict[str, Any]]:
    options = item.get("options") or {}
    opt_text = " ".join(str(v) for v in options.values()) if isinstance(options, dict) else ""
    combined = "\n".join(
        str(part)
        for part in (item.get("stem") or "", opt_text, item.get("answer") or "", item.get("solution") or "")
        if part
    )
    norm_text = _norm(combined)
    matched: list[dict[str, Any]] = []
    matched_entry_ids: set[str] = set()
    matched_spans: list[str] = []

    for norm_phrase, raw_label, entry in phrases:
        if entry.id in matched_entry_ids:
            continue
        if norm_phrase in norm_text:
            # Avoid matching a shorter alias that is strictly a substring of an already matched longer name.
            if any(norm_phrase in longer and norm_phrase != longer for longer in matched_spans):
                continue
            matched_entry_ids.add(entry.id)
            matched_spans.append(norm_phrase)
            matched.append({
                "rule_id": entry.id,
                "name": entry.name,
                "matched_label": raw_label,
                "status": entry.status,
                "replaced_by": entry.replaced_by,
                "verified": entry.verified,
                "source": "deterministic",
            })

    # Detect explicit quoted citations that did not match any known entry -> unknown.
    for match in _BOOK_TITLE_RE.finditer(combined):
        title = match.group(1).strip()
        norm_title = _norm(title)
        if not norm_title:
            continue
        known = any(
            norm_title == norm_phrase or norm_phrase in norm_title or norm_title in norm_phrase
            for norm_phrase, _, _ in phrases
        )
        if not known:
            matched.append({
                "rule_id": None,
                "name": title,
                "matched_label": title,
                "status": "unknown",
                "replaced_by": None,
                "verified": False,
                "source": "unlisted_citation",
            })
    return matched


def _resolve_llm_refs(
    raw_refs: list[dict[str, str]],
    *,
    by_id: dict[str, RuleVersionEntry],
    phrases: list[tuple[str, str, RuleVersionEntry]],
) -> list[dict[str, Any]]:
    resolved: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for ref in raw_refs:
        entry: RuleVersionEntry | None = None
        rule_id = ref.get("rule_id") or ""
        if rule_id and rule_id in by_id:
            entry = by_id[rule_id]
        else:
            probe = _norm(ref.get("matched_name") or ref.get("citation") or "")
            if probe:
                for norm_phrase, _, candidate in phrases:
                    if norm_phrase == probe or norm_phrase in probe or probe in norm_phrase:
                        entry = candidate
                        break
        if entry is not None:
            if entry.id in seen_ids:
                continue
            seen_ids.add(entry.id)
            resolved.append({
                "rule_id": entry.id,
                "name": entry.name,
                "matched_label": ref.get("citation") or ref.get("matched_name") or entry.name,
                "status": entry.status,
                "replaced_by": entry.replaced_by,
                "verified": entry.verified,
                "source": "llm",
            })
        else:
            label = ref.get("matched_name") or ref.get("citation") or rule_id
            if label:
                resolved.append({
                    "rule_id": None,
                    "name": label,
                    "matched_label": label,
                    "status": "unknown",
                    "replaced_by": None,
                    "verified": False,
                    "source": "llm_unlisted",
                })
    return resolved


def resolve_rule_status(refs: list[dict[str, Any]]) -> RuleStatus:
    """Resolve an item's overall rule_status strictly from matched table entries."""
    statuses = {ref.get("status") for ref in refs}
    if "superseded" in statuses:
        return "superseded"
    if "unknown" in statuses:
        return "unknown"
    return "current"


async def evaluate_items_rule_versions(
    items: list[dict[str, Any]],
    *,
    track_id: str | None,
    gateway: LLMGateway | None = None,
    course_id: str = "",
    subject_id: str | None = None,
    use_llm: bool = False,
) -> dict[str, Any]:
    """Classify exam items against the track's dynamically loaded rule-version table."""
    if not track_id or not items:
        return {"enabled": False, "counts": {"current": len(items), "superseded": 0, "unknown": 0}}
    table = get_rule_versions(track_id)
    if table is None:
        return {"enabled": False, "counts": {"current": len(items), "superseded": 0, "unknown": 0}}

    by_id, phrases = _build_entry_index(table)
    llm_refs_by_item: dict[str, list[dict[str, str]]] = {}

    if use_llm and gateway is not None:
        compact_table = [
            {
                "id": entry.id,
                "name": entry.name,
                "aliases": entry.aliases,
                "subject_ids": entry.subject_ids,
                "status": entry.status,
                "effective_from": entry.effective_from,
                "effective_until": entry.effective_until,
            }
            for entry in table.entries
        ]
        compact_items = [
            {
                "id": item["id"],
                "stem": item.get("stem", ""),
                "solution": item.get("solution") or "",
            }
            for item in items
        ]
        valid_ids = {item["id"] for item in items}
        llm_refs_by_item = await gateway.complete_tagged(
            "analysis",
            "analysis/rule_ref_extract",
            {
                "course_context": _json_block("course", {"id": course_id, "subject_id": subject_id}),
                "exam_items": _json_block("items", compact_items),
                "rule_version_table": _json_block("rule_versions", compact_table),
            },
            parse=lambda raw: _parse_rule_refs(raw, valid_ids),
            cache=True,
            max_tokens=4096,
            entrypoint="analysis/rule_ref_extract",
        )

    counts = {"current": 0, "superseded": 0, "unknown": 0}
    for item in items:
        det_refs = _match_deterministic(item, phrases)
        llm_resolved = _resolve_llm_refs(
            llm_refs_by_item.get(item["id"], []), by_id=by_id, phrases=phrases,
        )
        merged: list[dict[str, Any]] = []
        seen_keys: set[tuple[str | None, str]] = set()
        for ref in (*det_refs, *llm_resolved):
            key = (ref.get("rule_id"), _norm(str(ref.get("name") or "")))
            if key not in seen_keys:
                seen_keys.add(key)
                merged.append(ref)
        status = resolve_rule_status(merged)
        item["rule_refs"] = merged
        item["rule_status"] = status
        counts[status] += 1

    return {"enabled": True, "counts": counts}


async def check_course_rule_versions(
    repository: SQLiteRepository,
    course_id: str,
    *,
    gateway: LLMGateway | None = None,
    item_ids: list[str] | None = None,
    use_llm: bool = False,
) -> dict[str, Any]:
    """Run version_gate checks across a course's items and enforce G-I4 exclusions."""
    data = CourseData(repository)
    results = CourseResults(data)
    ctx = await asyncio.to_thread(data.course_weighting_context, course_id)
    track_id = ctx.get("track_id")
    pack = get_track(track_id) if track_id else None
    version_gate_enabled = bool(pack and pack.modules.version_gate is not None)
    table = get_rule_versions(track_id) if track_id else None

    with repository.connection() as conn:
        all_items = _item_rows(conn, course_id)

    target_set = set(item_ids) if item_ids else None
    targets = [item for item in all_items if target_set is None or item["id"] in target_set]

    if not version_gate_enabled or table is None:
        return {
            "course_id": course_id,
            "track_id": track_id,
            "version_gate_enabled": False,
            "checked_count": 0,
            "counts": {"current": len(targets), "superseded": 0, "unknown": 0},
            "excluded_from_bank": 0,
            "items": [],
        }

    eval_result = await evaluate_items_rule_versions(
        targets,
        track_id=track_id,
        gateway=gateway,
        course_id=course_id,
        subject_id=ctx.get("subject_id"),
        use_llm=use_llm,
    )

    excluded_from_bank = 0
    with repository.connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        for item in targets:
            status = item.get("rule_status") or "current"
            conn.execute(
                "UPDATE exam_items SET rule_refs_json = ?, rule_status = ? WHERE space_id = ? AND id = ?",
                (dumps(item.get("rule_refs", [])), status, course_id, item["id"]),
            )
            if status in {"superseded", "unknown"}:
                cursor = conn.execute(
                    "DELETE FROM item_bank WHERE space_id = ? AND exam_item_id = ?",
                    (course_id, item["id"]),
                )
                excluded_from_bank += cursor.rowcount

    await asyncio.to_thread(results.recompute_stats, course_id)
    return {
        "course_id": course_id,
        "track_id": track_id,
        "version_gate_enabled": True,
        "checked_count": len(targets),
        "counts": eval_result["counts"],
        "excluded_from_bank": excluded_from_bank,
        "items": [
            {
                "id": item["id"],
                "no": item["no"],
                "rule_status": item["rule_status"],
                "rule_refs": item["rule_refs"],
            }
            for item in targets
        ],
    }


async def reverify_items_with_rule_text(
    repository: SQLiteRepository,
    gateway: LLMGateway,
    course_id: str,
    *,
    current_rule_text: str | None = None,
    material_id: str | None = None,
    item_ids: list[str] | None = None,
) -> dict[str, Any]:
    """Re-verify superseded/unknown items against newly imported current rule text via ItemVerifier."""
    data = CourseData(repository)
    results = CourseResults(data)
    await asyncio.to_thread(data.course, course_id)

    rule_text = (current_rule_text or "").strip()
    if not rule_text and material_id:
        pages = await asyncio.to_thread(data.pages, course_id, material_id)
        rule_text = "\n\n".join(
            str(page["markdown"]).strip()
            for page in pages
            if page.get("quality", 0) > 0 and str(page.get("markdown", "")).strip()
        )
    if not rule_text:
        raise ValueError("Provide current_rule_text or a parsed material_id containing current rule text.")

    with repository.connection() as conn:
        all_items = _item_rows(conn, course_id)

    if item_ids is not None:
        requested = set(item_ids)
        targets = [item for item in all_items if item["id"] in requested]
        if len(targets) != len(requested):
            raise ResourceNotFoundError("One or more requested exam items were not found.")
    else:
        targets = [item for item in all_items if item.get("rule_status") in {"superseded", "unknown"}]

    verifier = ItemVerifier(gateway)
    promoted = 0
    disputed = 0
    still_excluded = 0
    outcomes: list[dict[str, Any]] = []
    now = _to_db(utcnow())

    for item in targets:
        candidate = deepcopy(item)
        candidate["stem"] = (
            f"{item['stem']}\n\n"
            f"[Authoritative Current Rule Context]\n{rule_text[:4000]}"
        )
        decision = await verifier.verify(candidate)
        verify_status = decision["status"]
        existing_refs = list(item.get("rule_refs") or [])
        reverify_record = {
            "rule_id": "reverified-current-rule",
            "name": "current_rule_reverification",
            "status": "current" if verify_status == "verified" else item.get("rule_status", "unknown"),
            "verify_status": verify_status,
            "material_id": material_id,
            "reason": decision.get("reason"),
            "source": "reverify_with_current_text",
        }
        updated_refs = [*existing_refs, reverify_record]

        with repository.connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if verify_status == "verified":
                promoted += 1
                answer_status = "official_verified" if item.get("answer") else "solved_verified"
                conn.execute(
                    """UPDATE exam_items SET rule_status = 'current', rule_refs_json = ?, answer_status = ?
                       WHERE space_id = ? AND id = ?""",
                    (dumps(updated_refs), answer_status, course_id, item["id"]),
                )
                if item["kp_ids"]:
                    bank_id = str(uuid5(NAMESPACE_URL, f"{course_id}:{item['id']}"))
                    bank_type = _BANK_TYPES.get(item["type"], item["type"])
                    payload = {
                        "stem": item["stem"],
                        "options": item.get("options", {}),
                        "answer": item.get("answer") or decision.get("solved_answer"),
                        "solution": item.get("solution"),
                        "rubric": decision.get("rewritten_rubric") or decision.get("rubric"),
                    }
                    conn.execute(
                        """INSERT INTO item_bank(
                            id, space_id, kp_id, origin, exam_item_id, purpose, type, difficulty,
                            item_json, verify_status, reserved, created_at)
                           VALUES (?, ?, ?, 'exam', ?, 'practice', ?, ?, ?, 'verified', 0, ?)
                           ON CONFLICT(id) DO UPDATE SET
                             item_json = excluded.item_json,
                             verify_status = excluded.verify_status""",
                        (
                            bank_id, course_id, item["kp_ids"][0], item["id"],
                            bank_type, item.get("difficulty"), dumps(payload), now,
                        ),
                    )
            else:
                if verify_status == "disputed":
                    disputed += 1
                    answer_status = "official_disputed" if item.get("answer") else item.get("answer_status", "unverified")
                else:
                    still_excluded += 1
                    answer_status = item.get("answer_status", "unverified")
                conn.execute(
                    """UPDATE exam_items SET rule_refs_json = ?, answer_status = ?
                       WHERE space_id = ? AND id = ?""",
                    (dumps(updated_refs), answer_status, course_id, item["id"]),
                )
                conn.execute(
                    "DELETE FROM item_bank WHERE space_id = ? AND exam_item_id = ?",
                    (course_id, item["id"]),
                )

        outcomes.append({
            "item_id": item["id"],
            "previous_rule_status": item.get("rule_status"),
            "new_rule_status": "current" if verify_status == "verified" else item.get("rule_status"),
            "verifier_status": verify_status,
            "reason": decision.get("reason"),
        })

    await asyncio.to_thread(results.recompute_stats, course_id)
    return {
        "course_id": course_id,
        "checked": len(targets),
        "promoted_to_current": promoted,
        "disputed": disputed,
        "still_excluded": still_excluded,
        "items": outcomes,
    }
