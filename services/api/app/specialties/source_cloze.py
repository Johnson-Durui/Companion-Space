"""Verbatim source-text cloze card generator (G7c `source_cloze` module)."""

from __future__ import annotations

import re
from typing import Any

from app.core.errors import CodedValueError
from app.services.repository import SQLiteRepository
from app.specialties._common import (
    insert_specialty_review_card,
    is_cjk_char,
    now_iso,
    require_course,
    resolve_course_track,
    split_sentences,
)

CLOZE_BLANK = "____"
_ARTICLE_SPLIT_RE = re.compile(
    r"(?=(?:Article\s+\d+|Section\s+\d+|Clause\s+\d+|\u7b2c[^\s\n]{1,6}\u6761))",
    re.IGNORECASE,
)
_QUOTED_SPAN_RE = re.compile(r"[\"\u201c\u300c\u300a]([^\"\u201d\u300d\u300b]{2,40})[\"\u201d\u300d\u300b]")
_WORD_SPAN_RE = re.compile(r"[A-Za-z][A-Za-z0-9'-]{3,}")


def split_source_clauses(source_text: str, *, segment_unit: str = "article") -> list[str]:
    """Deterministically split authoritative source text into clauses by configured unit."""
    cleaned = source_text.strip()
    if not cleaned:
        return []
    if segment_unit == "article":
        raw_parts = [p.strip() for p in _ARTICLE_SPLIT_RE.split(cleaned) if p.strip()]
        if len(raw_parts) > 1:
            return raw_parts
        para_parts = [p.strip() for p in re.split(r"\n\s*\n+", cleaned) if p.strip()]
        if len(para_parts) > 1:
            return para_parts
        return [line.strip() for line in cleaned.splitlines() if line.strip()]
    if segment_unit in {"paragraph", "stanza"}:
        para_parts = [p.strip() for p in re.split(r"\n\s*\n+", cleaned) if p.strip()]
        return para_parts if len(para_parts) > 1 else [line.strip() for line in cleaned.splitlines() if line.strip()]
    return split_sentences(cleaned)


def validate_cloze_verbatim(
    clause_text: str,
    answer: str,
    *,
    source_text: str | None = None,
    cloze_prompt: str | None = None,
) -> tuple[bool, str | None]:
    """Strict deterministic verbatim check: answer MUST occur verbatim inside clause_text (and source_text)."""
    cleaned_clause = clause_text.strip()
    cleaned_answer = answer.strip()
    if not cleaned_clause:
        return False, "empty_clause"
    if not cleaned_answer:
        return False, "empty_answer"
    if not any(ch.isalnum() or is_cjk_char(ch) for ch in cleaned_answer):
        return False, "non_lexical_answer"
    if cleaned_answer not in cleaned_clause:
        return False, "not_verbatim_in_clause"
    if source_text is not None and cleaned_answer not in source_text:
        return False, "not_verbatim_in_source"
    if cloze_prompt is not None and CLOZE_BLANK in cloze_prompt:
        reconstructed = cloze_prompt.replace(CLOZE_BLANK, cleaned_answer, 1).strip()
        if reconstructed != cleaned_clause:
            return False, "cloze_reconstruction_mismatch"
    return True, None


def _auto_select_verbatim_span(clause: str, preferred_keywords: list[str] | None = None) -> str | None:
    if preferred_keywords:
        for kw in preferred_keywords:
            cleaned = kw.strip()
            if cleaned and cleaned in clause:
                return cleaned

    quoted = _QUOTED_SPAN_RE.search(clause)
    if quoted:
        span = quoted.group(1).strip()
        if span and span in clause:
            return span

    # Prefer longest CJK contiguous run (2..8 chars) verbatim from the middle of the clause
    cjk_runs: list[str] = []
    buf: list[str] = []
    for ch in clause:
        if is_cjk_char(ch):
            buf.append(ch)
        else:
            if len(buf) >= 2:
                cjk_runs.append("".join(buf))
            buf.clear()
    if len(buf) >= 2:
        cjk_runs.append("".join(buf))

    if cjk_runs:
        # Pick a substantive middle phrase (3..6 chars) verbatim from the longest segment
        best_run = max(cjk_runs, key=len)
        if len(best_run) <= 6:
            return best_run
        start = min(2, len(best_run) - 4)
        return best_run[start : start + 4]

    words = _WORD_SPAN_RE.findall(clause)
    if words:
        return max(words, key=len)
    return None


def generate_source_cloze_cards(
    repository: SQLiteRepository,
    space_id: str,
    *,
    source_text: str = "",
    candidates: list[dict[str, Any]] | None = None,
    keywords: list[str] | None = None,
    source_label: str = "",
    kp_id: str | None = None,
    segment_unit: str | None = None,
    track_id: str | None = None,
    save_cards: bool = True,
) -> dict[str, Any]:
    """Generate and validate verbatim source cloze cards; reject non-verbatim answers strictly."""
    _, pack, resolved_track_id, _ = resolve_course_track(
        repository,
        space_id,
        track_id_override=track_id,
    )
    mod = pack.modules.source_cloze if pack is not None else None
    eff_segment_unit = segment_unit or (mod.segment_unit if mod and mod.segment_unit else "article")
    # verbatim_check is always enforced strictly in code
    verbatim_check = True

    work_items: list[dict[str, Any]] = []
    if candidates is not None:
        for idx, entry in enumerate(candidates):
            work_items.append({
                "clause_index": int(entry.get("clause_index", idx)),
                "clause_text": str(entry.get("clause_text") or "").strip(),
                "answer": str(entry.get("answer") or "").strip(),
                "cloze_prompt": entry.get("cloze_prompt"),
                "kp_id": entry.get("kp_id") or kp_id,
                "label": str(entry.get("label") or source_label).strip(),
            })
    else:
        clauses = split_source_clauses(source_text, segment_unit=eff_segment_unit)
        if not clauses:
            raise CodedValueError(
                "source_text_required",
                "Provide authoritative source text or candidate cloze entries.",
            )
        for idx, clause in enumerate(clauses):
            span = _auto_select_verbatim_span(clause, preferred_keywords=keywords)
            if not span:
                continue
            work_items.append({
                "clause_index": idx,
                "clause_text": clause,
                "answer": span,
                "cloze_prompt": clause.replace(span, CLOZE_BLANK, 1),
                "kp_id": kp_id,
                "label": source_label.strip(),
            })

    if not work_items:
        raise CodedValueError(
            "no_cloze_candidates",
            "No cloze candidates could be extracted from the supplied source text.",
        )

    accepted: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    source_ref_text = source_text.strip() or None

    for item in work_items:
        clause = item["clause_text"]
        answer = item["answer"]
        prompt = item.get("cloze_prompt")
        if prompt is None and answer and answer in clause:
            prompt = clause.replace(answer, CLOZE_BLANK, 1)

        ok, reason = validate_cloze_verbatim(
            clause,
            answer,
            source_text=source_ref_text,
            cloze_prompt=prompt,
        )
        if not ok:
            rejected.append({
                "clause_index": item["clause_index"],
                "clause_text": clause,
                "candidate_answer": answer,
                "reason": reason or "not_verbatim_in_source",
                "verbatim_verified": False,
            })
            continue

        final_prompt = prompt if (prompt and CLOZE_BLANK in prompt) else clause.replace(answer, CLOZE_BLANK, 1)
        accepted.append({
            "clause_index": item["clause_index"],
            "clause_text": clause,
            "front": final_prompt,
            "back": answer,
            "kp_id": item.get("kp_id"),
            "source_label": item.get("label") or source_label.strip(),
            "verbatim_verified": True,
        })

    saved_cards: list[dict[str, Any]] = []
    ts = now_iso()

    with repository.connection() as conn:
        require_course(conn, space_id)
        if save_cards and accepted:
            conn.execute("BEGIN IMMEDIATE")
            for item in accepted:
                source_ref = {
                    "kind": "source_cloze",
                    "source_label": item["source_label"],
                    "clause_index": item["clause_index"],
                    "clause_text": item["clause_text"],
                    "segment_unit": eff_segment_unit,
                    "verbatim_verified": True,
                }
                card_id = insert_specialty_review_card(
                    conn,
                    space_id=space_id,
                    card_subtype="source_cloze",
                    front=item["front"],
                    back=item["back"],
                    source_ref=source_ref,
                    kp_id=item["kp_id"],
                )
                saved_cards.append({
                    "id": card_id,
                    "course_id": space_id,
                    "card_subtype": "source_cloze",
                    "front": item["front"],
                    "back": item["back"],
                    "kp_id": item["kp_id"],
                    "source_ref": source_ref,
                    "verbatim_verified": True,
                    "created_at": ts,
                })
        else:
            for item in accepted:
                saved_cards.append({
                    "id": None,
                    "course_id": space_id,
                    "card_subtype": "source_cloze",
                    "front": item["front"],
                    "back": item["back"],
                    "kp_id": item["kp_id"],
                    "source_ref": {
                        "kind": "source_cloze",
                        "source_label": item["source_label"],
                        "clause_index": item["clause_index"],
                        "clause_text": item["clause_text"],
                        "segment_unit": eff_segment_unit,
                        "verbatim_verified": True,
                    },
                    "verbatim_verified": True,
                    "created_at": ts,
                })

    return {
        "course_id": space_id,
        "track_id": resolved_track_id,
        "verbatim_check": verbatim_check,
        "segment_unit": eff_segment_unit,
        "saved_count": len(saved_cards) if save_cards else 0,
        "accepted_count": len(accepted),
        "rejected_count": len(rejected),
        "cards": saved_cards,
        "rejected": rejected,
    }
