"""Code-first syllabus diff and KP exam weight rebalancing service (G7c `syllabus_diff` module)."""

from __future__ import annotations

import asyncio
from difflib import SequenceMatcher, unified_diff
import json
from typing import Any
from uuid import uuid4

from app.core.errors import CodedValueError, ResourceNotFoundError
from app.llm.gateway import LLMGateway
from app.providers.base import Message
from app.providers.errors import ProviderError
from app.services.repository import SQLiteRepository
from app.specialties._common import (
    json_block,
    normalize_token_text,
    now_iso,
    register_specialty_entrypoint,
    require_course,
    resolve_course_track,
    tokenize_mixed_text,
)

register_specialty_entrypoint(
    entrypoint_id="specialties.syllabus_diff_summary",
    module="app.specialties.syllabus_diff",
    method="complete_text",
    purpose="Summarize code-computed syllabus additions, removals, and revisions without inventing items",
    safety_policy="analysis",
)

DEFAULT_NEW_BOOST = 1.35
DEFAULT_REMOVED_WEIGHT = 0.0
DEFAULT_MODIFIED_BOOST = 1.15
DEFAULT_BASE_NEW_WEIGHT = 0.1


def _normalize_lines(text: str) -> list[str]:
    return [line.strip() for line in text.splitlines() if line.strip()]


def compute_syllabus_text_diff(
    old_text: str,
    new_text: str,
    *,
    old_label: str = "old",
    new_label: str = "new",
) -> dict[str, Any]:
    """Pure deterministic code-level textual diff between two syllabus versions."""
    old_lines = _normalize_lines(old_text)
    new_lines = _normalize_lines(new_text)
    if not old_lines and not new_lines:
        raise CodedValueError("syllabus_text_required", "Provide non-empty old and new syllabus text.")

    matcher = SequenceMatcher(None, old_lines, new_lines, autojunk=False)
    added: list[str] = []
    removed: list[str] = []
    modified: list[dict[str, Any]] = []
    unchanged_count = 0

    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            unchanged_count += i2 - i1
        elif tag == "insert":
            added.extend(new_lines[j1:j2])
        elif tag == "delete":
            removed.extend(old_lines[i1:i2])
        elif tag == "replace":
            old_slice = old_lines[i1:i2]
            new_slice = new_lines[j1:j2]
            used_new: set[int] = set()
            for o_line in old_slice:
                best_idx = -1
                best_sim = 0.0
                for idx, n_line in enumerate(new_slice):
                    if idx in used_new:
                        continue
                    sim = SequenceMatcher(None, o_line, n_line, autojunk=False).ratio()
                    if sim > best_sim:
                        best_sim = sim
                        best_idx = idx
                if best_idx != -1 and best_sim >= 0.35:
                    used_new.add(best_idx)
                    modified.append({
                        "old": o_line,
                        "new": new_slice[best_idx],
                        "similarity": round(best_sim, 4),
                    })
                else:
                    removed.append(o_line)
            for idx, n_line in enumerate(new_slice):
                if idx not in used_new:
                    added.append(n_line)

    unified = list(
        unified_diff(old_lines, new_lines, fromfile=old_label, tofile=new_label, lineterm="")
    )
    return {
        "diff_first_in_code": True,
        "old_line_count": len(old_lines),
        "new_line_count": len(new_lines),
        "unchanged_count": unchanged_count,
        "added": added,
        "removed": removed,
        "modified": modified,
        "unified_diff": unified,
    }


def _match_entries_to_kps(
    entries: list[str],
    kps: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    matched: list[dict[str, Any]] = []
    seen_kp: set[str] = set()
    for entry in entries:
        norm_entry = normalize_token_text(entry).casefold()
        entry_tokens = set(tokenize_mixed_text(entry))
        for kp in kps:
            kp_id = str(kp["id"])
            if kp_id in seen_kp:
                continue
            kp_name = normalize_token_text(str(kp["name"])).casefold()
            if not kp_name:
                continue
            kp_tokens = set(tokenize_mixed_text(kp_name))
            hit = (kp_name in norm_entry) or (
                len(kp_tokens) >= 2 and kp_tokens.issubset(entry_tokens)
            )
            if hit:
                seen_kp.add(kp_id)
                matched.append({
                    "kp_id": kp_id,
                    "kp_name": str(kp["name"]),
                    "matched_entry": entry,
                })
    return matched


def _hydrate_diff(row: Any) -> dict[str, Any]:
    diff_doc = json.loads(row["diff_json"] or "{}")
    synthesis = json.loads(row["synthesis_json"] or "{}")
    return {
        "id": str(row["id"]),
        "course_id": str(row["space_id"]),
        "old_label": str(row["old_label"]),
        "new_label": str(row["new_label"]),
        "diff": diff_doc,
        "synthesis": synthesis,
        "applied_weights": bool(row["applied_weights"]),
        "created_at": str(row["created_at"]),
    }


async def create_syllabus_diff(
    repository: SQLiteRepository,
    space_id: str,
    *,
    old_text: str,
    new_text: str,
    old_label: str = "Previous Syllabus",
    new_label: str = "Updated Syllabus",
    track_id: str | None = None,
    gateway: LLMGateway | None = None,
    use_llm_summary: bool = False,
) -> dict[str, Any]:
    """Compute code-first syllabus diff, match course KPs, optionally summarize, and persist."""
    diff_doc = compute_syllabus_text_diff(
        old_text,
        new_text,
        old_label=old_label.strip() or "Previous Syllabus",
        new_label=new_label.strip() or "Updated Syllabus",
    )

    def _load_context() -> tuple[str | None, float, float, float, list[dict[str, Any]]]:
        _, pack, resolved_track_id, _ = resolve_course_track(
            repository,
            space_id,
            track_id_override=track_id,
        )
        mod = pack.modules.syllabus_diff if pack is not None else None
        new_boost = mod.new_boost if mod is not None else DEFAULT_NEW_BOOST
        removed_weight = mod.removed_weight if mod is not None else DEFAULT_REMOVED_WEIGHT
        modified_boost = (
            mod.modified_boost
            if (mod is not None and mod.modified_boost is not None)
            else DEFAULT_MODIFIED_BOOST
        )
        with repository.connection() as conn:
            require_course(conn, space_id)
            kps = [
                dict(row)
                for row in conn.execute(
                    "SELECT id, name FROM knowledge_points WHERE space_id = ? AND status = 'active'",
                    (space_id,),
                ).fetchall()
            ]
        return resolved_track_id, new_boost, removed_weight, modified_boost, kps

    resolved_track_id, new_boost, removed_weight, modified_boost, kps = await asyncio.to_thread(_load_context)

    matched_added = _match_entries_to_kps(diff_doc["added"], kps)
    matched_removed = _match_entries_to_kps(diff_doc["removed"], kps)
    matched_modified = _match_entries_to_kps([m["new"] for m in diff_doc["modified"]], kps)

    narrative_summary: str | None = None
    summary_degraded = False
    summary_degrade_reason: str | None = None

    if use_llm_summary and gateway is not None:
        system = (
            "Summarize the exact syllabus changes provided in the <data> block. "
            "Do NOT invent any topic not present in the diff. Keep it concise and factual."
        )
        user_msg = (
            "Summarize the syllabus additions, removals, and modifications below.\n"
            f"{json_block('syllabus_diff', {'added': diff_doc['added'], 'removed': diff_doc['removed'], 'modified': diff_doc['modified']})}"
        )
        try:
            res = await gateway.complete_text(
                "analysis",
                system,
                [Message(role="user", content=user_msg)],
                max_tokens=768,
                entrypoint="specialties.syllabus_diff_summary",
            )
            narrative_summary = res.text.strip()
        except ProviderError as exc:
            summary_degraded = True
            summary_degrade_reason = exc.public_detail

    total_changes = len(diff_doc["added"]) + len(diff_doc["removed"]) + len(diff_doc["modified"])
    synthesis: dict[str, Any] = {
        "track_id": resolved_track_id,
        "added_count": len(diff_doc["added"]),
        "removed_count": len(diff_doc["removed"]),
        "modified_count": len(diff_doc["modified"]),
        "unchanged_count": diff_doc["unchanged_count"],
        "total_changes": total_changes,
        "recommended_weights": {
            "new_boost": new_boost,
            "removed_weight": removed_weight,
            "modified_boost": modified_boost,
        },
        "matched_kps": {
            "added": matched_added,
            "removed": matched_removed,
            "modified": matched_modified,
        },
        "narrative_summary": narrative_summary,
        "degraded": summary_degraded,
        "degrade_reason": summary_degrade_reason,
    }

    diff_id = str(uuid4())
    ts = now_iso()

    def _persist() -> dict[str, Any]:
        with repository.connection() as conn:
            require_course(conn, space_id)
            conn.execute(
                """INSERT INTO syllabus_diffs (
                       id, space_id, old_label, new_label, diff_json,
                       synthesis_json, applied_weights, created_at
                   ) VALUES (?, ?, ?, ?, ?, ?, 0, ?)""",
                (
                    diff_id,
                    space_id,
                    old_label.strip() or "Previous Syllabus",
                    new_label.strip() or "Updated Syllabus",
                    json.dumps(diff_doc, ensure_ascii=False),
                    json.dumps(synthesis, ensure_ascii=False),
                    ts,
                ),
            )
            row = conn.execute(
                "SELECT * FROM syllabus_diffs WHERE id = ? AND space_id = ?",
                (diff_id, space_id),
            ).fetchone()
        return _hydrate_diff(row)

    return await asyncio.to_thread(_persist)


def apply_syllabus_diff_weights(
    repository: SQLiteRepository,
    space_id: str,
    diff_id: str,
    *,
    kp_actions: list[dict[str, str]] | None = None,
    new_boost: float | None = None,
    removed_weight: float | None = None,
    modified_boost: float | None = None,
    track_id: str | None = None,
) -> dict[str, Any]:
    """Apply syllabus diff KP weight boosts/reductions into kp_exam_stats."""
    _, pack, _, _ = resolve_course_track(repository, space_id, track_id_override=track_id)
    mod = pack.modules.syllabus_diff if pack is not None else None

    eff_new_boost = new_boost if new_boost is not None else (mod.new_boost if mod is not None else DEFAULT_NEW_BOOST)
    eff_removed_weight = (
        removed_weight
        if removed_weight is not None
        else (mod.removed_weight if mod is not None else DEFAULT_REMOVED_WEIGHT)
    )
    eff_modified_boost = (
        modified_boost
        if modified_boost is not None
        else (
            mod.modified_boost
            if (mod is not None and mod.modified_boost is not None)
            else DEFAULT_MODIFIED_BOOST
        )
    )

    if eff_new_boost < 1.0 or eff_removed_weight < 0.0 or eff_modified_boost < 1.0:
        raise CodedValueError("invalid_weight_params", "Weight adjustment factors are out of valid bounds.")

    ts = now_iso()
    adjustments: list[dict[str, Any]] = []

    with repository.connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        require_course(conn, space_id)
        row = conn.execute(
            "SELECT * FROM syllabus_diffs WHERE id = ? AND space_id = ?",
            (diff_id, space_id),
        ).fetchone()
        if row is None:
            raise ResourceNotFoundError("Syllabus diff not found", code="syllabus_diff_not_found")

        synthesis = json.loads(row["synthesis_json"] or "{}")
        actions: list[tuple[str, str]] = []
        if kp_actions is not None:
            for entry in kp_actions:
                kp_id = str(entry.get("kp_id") or "").strip()
                change = str(entry.get("change") or "").strip().casefold()
                if kp_id and change in {"added", "removed", "modified"}:
                    actions.append((kp_id, change))
        else:
            matched = synthesis.get("matched_kps") or {}
            for change in ("added", "modified", "removed"):
                for item in matched.get(change) or []:
                    kp_id = str(item.get("kp_id") or "").strip()
                    if kp_id:
                        actions.append((kp_id, change))

        for kp_id, change in actions:
            kp_row = conn.execute(
                "SELECT id, name FROM knowledge_points WHERE id = ? AND space_id = ? AND status = 'active'",
                (kp_id, space_id),
            ).fetchone()
            if kp_row is None:
                continue

            stats_row = conn.execute(
                "SELECT weight FROM kp_exam_stats WHERE kp_id = ? AND space_id = ?",
                (kp_id, space_id),
            ).fetchone()
            before_weight = float(stats_row["weight"]) if stats_row is not None else 0.0

            if change == "added":
                factor = eff_new_boost
                base = before_weight if before_weight > 0 else DEFAULT_BASE_NEW_WEIGHT
                after_weight = round(base * factor, 6)
            elif change == "modified":
                factor = eff_modified_boost
                base = before_weight if before_weight > 0 else DEFAULT_BASE_NEW_WEIGHT
                after_weight = round(base * factor, 6)
            else:
                factor = eff_removed_weight
                after_weight = round(before_weight * factor, 6)

            if stats_row is None:
                conn.execute(
                    """INSERT INTO kp_exam_stats (
                           kp_id, space_id, n_items, score_share, recency_weight,
                           trend, types_json, novel_json, weight, updated_at
                       ) VALUES (?, ?, 0, 0.0, 0.0, 'flat', '{}', '[]', ?, ?)""",
                    (kp_id, space_id, after_weight, ts),
                )
            else:
                conn.execute(
                    """UPDATE kp_exam_stats SET weight = ?, updated_at = ?
                       WHERE kp_id = ? AND space_id = ?""",
                    (after_weight, ts, kp_id, space_id),
                )

            adjustments.append({
                "kp_id": kp_id,
                "kp_name": str(kp_row["name"]),
                "change": change,
                "factor": factor,
                "before_weight": before_weight,
                "after_weight": after_weight,
            })

        synthesis["applied_adjustments"] = adjustments
        synthesis["applied_at"] = ts
        conn.execute(
            """UPDATE syllabus_diffs
               SET applied_weights = 1, synthesis_json = ?
               WHERE id = ? AND space_id = ?""",
            (json.dumps(synthesis, ensure_ascii=False), diff_id, space_id),
        )
        updated = conn.execute(
            "SELECT * FROM syllabus_diffs WHERE id = ? AND space_id = ?",
            (diff_id, space_id),
        ).fetchone()

    result = _hydrate_diff(updated)
    result["adjustments"] = adjustments
    return result


def list_syllabus_diffs(
    repository: SQLiteRepository,
    space_id: str,
    *,
    limit: int = 30,
) -> list[dict[str, Any]]:
    with repository.connection() as conn:
        require_course(conn, space_id)
        rows = conn.execute(
            """SELECT * FROM syllabus_diffs
               WHERE space_id = ? ORDER BY created_at DESC, id DESC LIMIT ?""",
            (space_id, max(1, min(limit, 100))),
        ).fetchall()
    return [_hydrate_diff(row) for row in rows]
