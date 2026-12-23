from __future__ import annotations

import asyncio
import json
import logging
from collections import defaultdict
from datetime import timedelta

from app.learning.memory import record_trace
from app.llm.gateway import LLMGateway
from app.llm.prompts import data_block
from app.llm.tagged import parse_blocks
from app.llm.tagged_grammar import LESSON_RECAP_GRAMMAR, LocalTaggedVariant
from app.providers.errors import ProviderError
from app.repositories.mixins.common import utcnow
from app.services.repository import SQLiteRepository
from app.supervision.focus import get_lesson_focus
from app.supervision.reports import generate_lesson_feedback_card, sync_homework_on_lesson_finish
from app.supervision.rewards import award_lesson_rewards


LOG = logging.getLogger(__name__)


def _parse_recap(raw: str) -> str:
    records = parse_blocks(raw)
    if len(records) != 1 or records[0].tag != "recap" or not records[0].text.strip() or records[0].children:
        raise ValueError("Expected one nonempty classroom recap")
    return records[0].text.strip()


def _read_record(repository: SQLiteRepository, space_id: str, lesson_id: str) -> tuple[list, list[dict], str | None]:
    events = repository.list_lesson_events(space_id, lesson_id)
    with repository.connection() as conn:
        answers = conn.execute(
            """SELECT item_ref, kp_id, verdict, hint_level, retry, p_before, p_after, detail_json, created_at
               FROM evidence WHERE space_id = ? AND lesson_id = ? ORDER BY rowid""",
            (space_id, lesson_id),
        ).fetchall()
        lesson_row = conn.execute(
            "SELECT character_id FROM lessons WHERE space_id = ? AND id = ?",
            (space_id, lesson_id),
        ).fetchone()
    character_id = lesson_row["character_id"] if lesson_row is not None else None
    return events, [dict(answer) for answer in answers], character_id


_REVIEW_OBJECTIVE_TYPES = frozenset({"choice", "multi", "numeric", "short"})


def _norm_stem(value: object) -> str:
    return " ".join(str(value or "").split()).casefold()


def _load_review_context(
    repository: SQLiteRepository, space_id: str, kp_ids: set[str],
) -> tuple[dict[str, list[dict]], dict[str, list[dict]]]:
    """Load grounded textbook citations and verified objective bank items for each knowledge point."""
    if not kp_ids:
        return {}, {}
    ordered = sorted(kp_ids)
    placeholders = ",".join("?" for _ in ordered)
    citations: dict[str, list[dict]] = {kp_id: [] for kp_id in ordered}
    bank_by_kp: dict[str, list[dict]] = {kp_id: [] for kp_id in ordered}
    with repository.connection() as conn:
        kp_rows = conn.execute(
            f"SELECT id, source_refs_json FROM knowledge_points WHERE space_id = ? AND id IN ({placeholders})",
            (space_id, *ordered),
        ).fetchall()
        mat_cache: dict[str, dict] = {}
        for row in kp_rows:
            kp_id = row["id"]
            refs = json.loads(row["source_refs_json"] or "[]")
            seen_pages: set[tuple[str, int | None]] = set()
            for ref in refs:
                if not isinstance(ref, dict) or not ref.get("material_id"):
                    continue
                mat_id = str(ref["material_id"])
                page_no = ref.get("page_no")
                page_key = (mat_id, int(page_no) if isinstance(page_no, int) else None)
                if page_key in seen_pages:
                    continue
                seen_pages.add(page_key)
                if mat_id not in mat_cache:
                    mat = conn.execute(
                        "SELECT id, title, filename FROM materials WHERE space_id = ? AND id = ?",
                        (space_id, mat_id),
                    ).fetchone()
                    mat_cache[mat_id] = dict(mat) if mat else {"id": mat_id, "title": "", "filename": ""}
                excerpt = ""
                if isinstance(page_no, int):
                    chunk = conn.execute(
                        """SELECT content FROM chunks
                           WHERE space_id = ? AND material_id = ? AND page_no = ?
                           ORDER BY rowid LIMIT 1""",
                        (space_id, mat_id, page_no),
                    ).fetchone()
                    if chunk and chunk["content"]:
                        excerpt = " ".join(str(chunk["content"]).split())[:220]
                citations[kp_id].append({
                    "material_id": mat_id,
                    "title": mat_cache[mat_id].get("title") or "",
                    "filename": mat_cache[mat_id].get("filename") or "",
                    "page_no": page_no,
                    "excerpt": excerpt,
                })
                if len(citations[kp_id]) >= 3:
                    break

        bank_rows = conn.execute(
            f"""SELECT id, kp_id, type, variant_of, item_json FROM item_bank
                WHERE space_id = ? AND kp_id IN ({placeholders})
                  AND verify_status = 'verified' AND reserved = 0
                  AND type IN ('choice', 'multi', 'numeric', 'short')
                ORDER BY created_at, id""",
            (space_id, *ordered),
        ).fetchall()
        for row in bank_rows:
            raw = json.loads(row["item_json"] or "{}")
            if not isinstance(raw, dict) or not raw.get("stem"):
                continue
            bank_by_kp[row["kp_id"]].append({
                **raw,
                "bank_id": row["id"],
                "kp_id": row["kp_id"],
                "type": row["type"],
                "variant_of": row["variant_of"],
            })
    return citations, bank_by_kp


def _select_variant_for_review(
    *,
    kp_id: str,
    original_item: dict,
    plan_items: dict[str, dict],
    bank_items: list[dict],
    used_lesson_refs: set[str],
    assigned_review_refs: set[str],
) -> tuple[dict, bool]:
    """Select a different-surface-form verified objective variant for spaced re-verification."""
    orig_ref = str(original_item.get("bank_id") or "")
    orig_stem = _norm_stem(original_item.get("stem"))
    orig_local_id = next(
        (lid for lid, entry in plan_items.items() if str(entry.get("bank_id") or "") == orig_ref),
        None,
    )
    orig_base = original_item.get("variant_of")
    orig_base_bank = (
        str(plan_items[orig_base].get("bank_id") or "")
        if isinstance(orig_base, str) and orig_base in plan_items
        else (str(orig_base) if isinstance(orig_base, str) else None)
    )

    candidates: list[tuple[tuple[int, int, int], dict]] = []
    seen_bank_ids: set[str] = set()

    def consider(candidate: dict, *, from_plan: bool) -> None:
        cand_ref = str(candidate.get("bank_id") or "")
        if not cand_ref or cand_ref == orig_ref or cand_ref in seen_bank_ids:
            return
        if candidate.get("kp_id") != kp_id:
            return
        if str(candidate.get("type") or "") not in _REVIEW_OBJECTIVE_TYPES:
            return
        if candidate.get("verify", {}).get("status", "verified") != "verified":
            return
        cand_stem = _norm_stem(candidate.get("stem"))
        if not cand_stem or cand_stem == orig_stem:
            return
        seen_bank_ids.add(cand_ref)
        cand_var = candidate.get("variant_of")
        is_direct_variant = cand_var in {orig_ref, orig_local_id} or (
            orig_base_bank is not None and cand_var in {orig_base, orig_base_bank}
        ) or (orig_base_bank is not None and cand_ref == orig_base_bank)
        already_assigned = cand_ref in assigned_review_refs
        already_used = cand_ref in used_lesson_refs
        priority = (
            1 if already_assigned else 0,
            0 if is_direct_variant else 1,
            (1 if already_used else 0) * 2 + (0 if from_plan else 1),
        )
        candidates.append((priority, candidate))

    for entry in plan_items.values():
        if isinstance(entry, dict):
            consider(entry, from_plan=True)
    for entry in bank_items:
        consider(entry, from_plan=False)

    if not candidates:
        return original_item, False
    candidates.sort(key=lambda pair: pair[0])
    return candidates[0][1], True


def _compute_beats_ratio(plan: dict, state: dict) -> float:
    segments = plan.get("segments") or []
    practice = plan.get("practice") or []
    total_kp_beats = sum(len(seg.get("keypoints") or []) for seg in segments if isinstance(seg, dict))
    total_beats = total_kp_beats + len(practice)
    if total_beats <= 0:
        return 1.0

    seg_idx = int(state.get("seg_idx", 0) or 0)
    kp_cursor = int(state.get("kp_cursor", 0) or 0)
    completed_kp = 0
    for idx, seg in enumerate(segments):
        if not isinstance(seg, dict):
            continue
        seg_len = len(seg.get("keypoints") or [])
        if idx < seg_idx:
            completed_kp += seg_len
        elif idx == seg_idx:
            completed_kp += min(kp_cursor, seg_len)

    items_done = state.get("items_done") if isinstance(state.get("items_done"), dict) else {}
    completed_practice = sum(1 for pid in practice if pid in items_done)
    return min(1.0, (completed_kp + completed_practice) / total_beats)


def _finalize_supervision(
    repository: SQLiteRepository,
    *,
    space_id: str,
    lesson_id: str,
    character_id: str | None,
    plan: dict,
    state: dict,
    answers: list[dict],
    cards_count: int,
    recap_summary: str,
) -> dict:
    active_ms = int(state.get("active_ms", 0) or 0)
    beats_ratio = _compute_beats_ratio(plan, state)
    feedback_card = generate_lesson_feedback_card(
        repository,
        space_id,
        lesson_id,
        answers=answers,
        cards_count=cards_count,
        recap_summary=recap_summary,
        active_ms=active_ms,
        plan_title=str(plan.get("title") or ""),
    )
    rewards = award_lesson_rewards(
        repository,
        space_id=space_id,
        lesson_id=lesson_id,
        tutor_id=character_id,
        answers=answers,
        plan=plan,
        beats_ratio=beats_ratio,
        active_ms=active_ms,
    )
    checked_hw = state.get("checked_homework_ids")
    checked_ids = [str(x) for x in checked_hw] if isinstance(checked_hw, list) else []
    homework_updated = sync_homework_on_lesson_finish(
        repository,
        space_id,
        lesson_id,
        checked_homework_ids=checked_ids,
        items_done=state.get("items_done") if isinstance(state.get("items_done"), dict) else {},
    )
    focus = get_lesson_focus(repository, space_id, lesson_id)
    return {
        "feedback_card_id": feedback_card["id"],
        "focus": {
            "away_count": int(focus["away_count"]),
            "away_seconds": int(focus["away_seconds"]),
            "drift_count": int(focus["drift_count"]),
            "micro_checks_count": int(focus["micro_checks_count"]),
            "l1_count": int(focus["l1_count"]),
            "l2_count": int(focus["l2_count"]),
            "l3_count": int(focus["l3_count"]),
            "l4_count": int(focus["l4_count"]),
            "intensity": str(focus["intensity"]),
        },
        "rewards": {
            "xp_awarded": int(rewards.get("xp_awarded", 0)),
            "beats_ratio": round(beats_ratio, 3),
            "streak": rewards.get("streak"),
            "newly_unlocked": rewards.get("newly_unlocked"),
        },
        "homework_updated": [item["id"] for item in homework_updated],
    }


async def finish_lesson(
    repository: SQLiteRepository, gateway: LLMGateway, space_id: str, lesson_id: str,
    plan: dict, state: dict,
) -> tuple[dict, list[dict]]:
    events, answers, character_id = await asyncio.to_thread(_read_record, repository, space_id, lesson_id)
    recap = {"items_done": state.get("items_done", {}), "backfilled": state.get("backfilled", [])}
    speech = [event["data"]["text"] for event in events if event["type"] == "say"]
    grading_summary = [
        {k: answer[k] for k in ("item_ref", "kp_id", "verdict", "hint_level", "retry", "p_before", "p_after")}
        for answer in answers
    ]
    facts = {"title": plan["title"], "spoken_lines": speech, "grading": grading_summary, **recap}
    recap_variables = {"course_context": data_block("class_record", json.dumps(facts, ensure_ascii=False))}
    try:
        recap["summary"] = await gateway.complete_tagged(
            "analysis", "analysis/lesson_recap",
            recap_variables,
            parse=_parse_recap, cache=True, max_tokens=800,
            local_variant=LocalTaggedVariant(
                "analysis/lesson_recap", recap_variables, LESSON_RECAP_GRAMMAR, _parse_recap, max_tokens=800,
            ),
        )
    except ProviderError as exc:
        # The lesson is over either way: its answers and cards must not be lost for want of a summary.
        LOG.warning("A lesson ends without a summary (%s)", type(exc).__name__)
        recap["summary"] = ""
    reached = {segment["kp_id"] for segment in plan["segments"][:state.get("seg_idx", 0)]}
    plan_kp_ids = {
        str(item["kp_id"]) for item in plan.get("items", {}).values() if isinstance(item, dict) and item.get("kp_id")
    } | {str(kp) for kp in reached if kp}
    citations_by_kp, bank_by_kp = await asyncio.to_thread(_load_review_context, repository, space_id, plan_kp_ids)

    cards = [
        {**card, "kind": "flashcard", "source_ref": {"sources": citations_by_kp.get(str(card.get("kp_id") or ""), [])}}
        for card in (plan.get("wrap") or {}).get("cards", [])
        if isinstance(card, dict) and card.get("kp_id") in reached
        and all(isinstance(card.get(key), str) and card[key].strip() for key in ("front", "back"))
    ]
    bad_evidence: dict[str, dict] = {}
    for answer in answers:
        if answer["verdict"] in {"incorrect", "dont_know", "revealed"} and answer["item_ref"] not in bad_evidence:
            bad_evidence[answer["item_ref"]] = answer
    bad_cards = set(bad_evidence)
    used = {answer["item_ref"] for answer in answers}
    unseen = {
        item_id for item_id in plan["items"]
        if item_id not in recap["items_done"]
    }
    clean: dict[str, set[str]] = defaultdict(set)
    for answer in answers:
        if answer["verdict"] == "correct" and answer["hint_level"] == 0 and not answer["retry"]:
            clean[answer["kp_id"]].add(answer["item_ref"])

    due = (utcnow() + timedelta(days=2)).isoformat()
    assigned_review_refs: set[str] = set()
    for item_id, item in plan["items"].items():
        point, item_ref = item["kp_id"], item["bank_id"]
        is_bad = item_ref in bad_cards
        needs_confirmation = len(clean[point]) >= 2 and item_id in unseen and item_ref not in used
        if not is_bad and not needs_confirmation:
            continue
        kp_sources = citations_by_kp.get(point, [])
        if is_bad:
            review_item, is_variant = _select_variant_for_review(
                kp_id=point,
                original_item=item,
                plan_items=plan["items"],
                bank_items=bank_by_kp.get(point, []),
                used_lesson_refs=used,
                assigned_review_refs=assigned_review_refs,
            )
            ev = bad_evidence[item_ref]
            detail = json.loads(ev.get("detail_json") or "{}") if isinstance(ev.get("detail_json"), str) else {}
            if not isinstance(detail, dict):
                detail = {}
            orig_answer = detail.get("value") if "value" in detail else detail.get("answer")
            target_ref = str(review_item["bank_id"])
            assigned_review_refs.add(target_ref)
            cards.append({
                "kind": "item",
                "kp_id": point,
                "item_ref": target_ref,
                "due_at": due,
                "front": review_item["stem"],
                "back": review_item.get("solution") or review_item["answer"],
                "source_ref": {
                    "original_item_ref": item_ref,
                    "original_stem": item["stem"],
                    "original_verdict": ev["verdict"],
                    "original_answer": orig_answer,
                    "original_detail": detail,
                    "original_created_at": ev.get("created_at"),
                    "is_variant": is_variant,
                    "sources": kp_sources,
                },
            })
            bad_cards.discard(item_ref)
        else:
            assigned_review_refs.add(item_ref)
            cards.append({
                "kind": "item",
                "kp_id": point,
                "item_ref": item_ref,
                "due_at": due,
                "front": item["stem"],
                "back": item.get("solution") or item["answer"],
                "source_ref": {
                    "is_variant": False,
                    "sources": kp_sources,
                },
            })
            clean[point].clear()
    recap["review_cards_created"] = len(cards)
    primary_kp = plan["segments"][0]["kp_id"] if plan.get("segments") else None
    await asyncio.to_thread(
        record_trace,
        repository,
        space_id=space_id,
        surface="lesson",
        event_type="lesson_recap",
        summary=recap["summary"][:280],
        source_ref={"kind": "lesson", "id": lesson_id},
        kp_id=primary_kp,
    )
    supervision_summary = await asyncio.to_thread(
        _finalize_supervision,
        repository,
        space_id=space_id,
        lesson_id=lesson_id,
        character_id=character_id,
        plan=plan,
        state=state,
        answers=answers,
        cards_count=len(cards),
        recap_summary=recap["summary"],
    )
    recap.update(supervision_summary)
    return recap, cards
