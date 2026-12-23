from __future__ import annotations

import json

from app.learning.dictation_cue import dictation_cue
from app.repositories.question_bank import CARD_IS_ASKED


def _card(row) -> dict:
    result = dict(row)
    value = result.pop("fsrs_json")
    result["fsrs"] = json.loads(value) if value else None
    raw_ref = result.get("source_ref_json")
    try:
        parsed_ref = json.loads(raw_ref) if isinstance(raw_ref, str) and raw_ref.strip() else {}
    except ValueError:
        parsed_ref = {}
    result["source_ref"] = parsed_ref if isinstance(parsed_ref, dict) else {}
    if result.get("card_subtype") == "dictation":
        result["front"] = dictation_cue(result["front"] or "", result["back"] or "")
    return result


def resolve_source_citations(conn, space_id: str, kp_id: str | None, source_ref: dict | None = None) -> list[dict]:
    """Return textbook source citations from card metadata or dynamically from knowledge_points + materials."""
    if isinstance(source_ref, dict):
        stored = source_ref.get("sources")
        if isinstance(stored, list) and stored:
            return [entry for entry in stored if isinstance(entry, dict)]
    if not kp_id:
        return []
    kp_row = conn.execute(
        "SELECT source_refs_json FROM knowledge_points WHERE space_id = ? AND id = ?",
        (space_id, kp_id),
    ).fetchone()
    if kp_row is None:
        return []
    try:
        refs = json.loads(kp_row["source_refs_json"] or "[]")
    except ValueError:
        return []
    citations: list[dict] = []
    seen: set[tuple[str, int | None]] = set()
    for ref in refs:
        if not isinstance(ref, dict) or not ref.get("material_id"):
            continue
        mat_id = str(ref["material_id"])
        page_no = ref.get("page_no")
        key = (mat_id, int(page_no) if isinstance(page_no, int) else None)
        if key in seen:
            continue
        seen.add(key)
        mat = conn.execute(
            "SELECT id, title, filename FROM materials WHERE space_id = ? AND id = ?",
            (space_id, mat_id),
        ).fetchone()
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
        citations.append({
            "material_id": mat_id,
            "title": mat["title"] if mat else "",
            "filename": mat["filename"] if mat else "",
            "page_no": page_no,
            "excerpt": excerpt,
        })
        if len(citations) >= 3:
            break
    return citations


def resolve_question(conn, space_id: str, card: dict) -> dict:
    """What a card can show of its question, and a word when it cannot be asked the usual way.

    `question_state` is `withdrawn` (with `question_reason`) or `lost`. An older version could lose the question of
    a card; the card still holds the text and the solution, so the student recalls and compares, as with a flashcard.
    """
    row = conn.execute(
        "SELECT type, item_json, verify_status, retired_reason FROM item_bank WHERE id = ? AND space_id = ?",
        (card["item_ref"], space_id),
    ).fetchone()
    if row is None:
        return {"kind": "flashcard", "is_variant": False, "question_state": "lost"}
    item = {**json.loads(row["item_json"] or "{}"), "type": row["type"]}
    source_ref = card.get("source_ref") or {}
    original = source_ref.get("original_item_ref")
    result = {
        "item": {key: item.get(key) for key in ("type", "stem", "options")},
        "is_variant": bool(source_ref.get("is_variant") or (
            isinstance(original, str) and original and original != card["item_ref"] and not source_ref.get("same_question")
        )),
    }
    if row["verify_status"] == "withdrawn":
        result.update(question_state="withdrawn", question_reason=row["retired_reason"])
    return result


def resolve_original_mistake(conn, space_id: str, card: dict) -> dict | None:
    """Resolve the student's original missed attempt for a review/mistake card (including variant cards)."""
    source_ref = card.get("source_ref") if isinstance(card.get("source_ref"), dict) else {}
    orig_ref = source_ref.get("original_item_ref")
    lookup_refs = [ref for ref in (orig_ref, card.get("item_ref")) if isinstance(ref, str) and ref]
    evidence = None
    for ref in lookup_refs:
        evidence = conn.execute(
            """SELECT verdict, detail_json, created_at FROM evidence
               WHERE space_id = ? AND item_ref = ? AND verdict IN ('incorrect', 'dont_know', 'revealed')
                 AND json_extract(detail_json, '$.unjudged') IS NULL
               ORDER BY created_at LIMIT 1""",
            (space_id, ref),
        ).fetchone()
        if evidence is not None:
            break
    if evidence is not None:
        detail = json.loads(evidence["detail_json"] or "{}")
        if not isinstance(detail, dict):
            detail = {}
        answer = detail.get("value") if "value" in detail else detail.get("answer")
        if answer is None and "original_answer" in source_ref:
            answer = source_ref.get("original_answer")
        result = {
            "verdict": evidence["verdict"],
            "answer": answer,
            "detail": detail,
            "created_at": evidence["created_at"],
        }
        if isinstance(source_ref.get("original_stem"), str) and source_ref["original_stem"]:
            result["original_stem"] = source_ref["original_stem"]
        if isinstance(orig_ref, str) and orig_ref:
            result["original_item_ref"] = orig_ref
        return result
    if isinstance(source_ref.get("original_verdict"), str):
        detail = source_ref.get("original_detail") if isinstance(source_ref.get("original_detail"), dict) else {}
        return {
            "verdict": source_ref["original_verdict"],
            "answer": source_ref.get("original_answer"),
            "detail": detail,
            "original_stem": source_ref.get("original_stem"),
            "original_item_ref": orig_ref,
            "created_at": source_ref.get("original_created_at"),
        }
    return None


class ReviewMixin:
    """Small persistence surface for due review cards and the mistake book."""

    def review_card(self, card_id: str) -> dict | None:
        with self.connection() as conn:
            row = conn.execute("SELECT * FROM review_cards WHERE id = ?", (card_id,)).fetchone()
        return _card(row) if row else None

    def due_review_cards(
        self, space_id: str, *, due_at: str, limit: int = 20, plan_item_id: str | None = None,
    ) -> list[dict]:
        priority: set[str] = set()
        with self.connection() as conn:
            if plan_item_id:
                item = conn.execute(
                    "SELECT kp_ids_json FROM plan_items WHERE id = ? AND space_id = ?",
                    (plan_item_id, space_id),
                ).fetchone()
                if item:
                    targets = set(json.loads(item["kp_ids_json"]))
                    priority = targets | {
                        row["from_kp"] for row in conn.execute(
                            "SELECT from_kp FROM kp_edges WHERE space_id = ? AND to_kp IN (%s)"
                            % ",".join("?" for _ in targets),
                            (space_id, *targets),
                        )
                    } if targets else set()
            rows = conn.execute(
                f"""SELECT * FROM review_cards
                   WHERE space_id = ? AND COALESCE(due_at, '') <= ? AND {CARD_IS_ASKED}
                   ORDER BY due_at, created_at LIMIT 200""",
                (space_id, due_at),
            ).fetchall()
        cards = [_card(row) for row in rows]
        if priority:
            cards.sort(key=lambda card: (card["kp_id"] not in priority, card["due_at"] or ""))
        return cards[:limit]

    def mistake_cards(
        self, space_id: str, *, kp_id: str | None = None, since: str | None = None,
        archived: bool = False,
    ) -> list[dict]:
        clauses = ["c.space_id = ?", "c.kind = 'item'", (
            "EXISTS (SELECT 1 FROM evidence e WHERE e.space_id = c.space_id "
            "AND (e.item_ref = c.item_ref OR e.item_ref = json_extract(c.source_ref_json, '$.original_item_ref')) "
            "AND e.verdict IN ('incorrect', 'dont_know', 'revealed') AND json_extract(e.detail_json, '$.unjudged') IS NULL)"
        )]
        params: list[object] = [space_id]
        if archived:
            clauses.append("c.state = ?")
            params.append("archived")
        else:
            clauses.append("c.state != 'archived'")
        if kp_id:
            clauses.append("c.kp_id = ?")
            params.append(kp_id)
        if since:
            clauses.append("c.updated_at >= ?")
            params.append(since)
        with self.connection() as conn:
            rows = conn.execute(
                f"""SELECT c.*, k.name AS kp_name, k.status AS kp_status FROM review_cards c
                    LEFT JOIN knowledge_points k ON k.id = c.kp_id AND k.space_id = c.space_id
                    WHERE {' AND '.join(clauses)} ORDER BY c.updated_at DESC""",
                params,
            ).fetchall()
            result = []
            for row in rows:
                card = _card(row)
                card["kp_active"] = card.pop("kp_status") == "active"
                card.update(resolve_question(conn, space_id, card))
                card["original_mistake"] = resolve_original_mistake(conn, space_id, card)
                card["source_citations"] = resolve_source_citations(
                    conn, space_id, card.get("kp_id"), card.get("source_ref"),
                )
                result.append(card)
        return result
