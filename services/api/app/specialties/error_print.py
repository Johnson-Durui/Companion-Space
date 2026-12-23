"""Printable error-book payload builder with pure-Python QR SVGs (G7a, zero PDF deps)."""

from __future__ import annotations

import json
from typing import Any
from urllib.parse import urlencode

from app.learning.dictation_cue import dictation_cue
from app.services.qr_svg import encode_qr_modules
from app.services.repository import SQLiteRepository
from app.specialties._common import now_iso, require_course

_BLANK_SPACE_BY_TYPE: dict[str, dict[str, Any]] = {
    "choice": {"lines": 3, "min_height_mm": 24, "layout": "lined"},
    "multi": {"lines": 4, "min_height_mm": 30, "layout": "lined"},
    "numeric": {"lines": 5, "min_height_mm": 40, "layout": "grid"},
    "short": {"lines": 5, "min_height_mm": 40, "layout": "lined"},
    "dictation": {"lines": 3, "min_height_mm": 24, "layout": "grid"},
    "steps": {"lines": 10, "min_height_mm": 80, "layout": "blank"},
    "proof": {"lines": 10, "min_height_mm": 80, "layout": "blank"},
    "explain": {"lines": 8, "min_height_mm": 64, "layout": "lined"},
    "essay": {"lines": 12, "min_height_mm": 96, "layout": "lined"},
}


def render_qr_svg(
    text: str,
    *,
    module_size: int = 4,
    quiet_zone: int = 4,
) -> tuple[str, list[str]]:
    """Encode text into a compact pure-Python SVG QR code using app.services.qr_svg."""
    modules = encode_qr_modules(text)
    size = len(modules)
    total = (size + quiet_zone * 2) * module_size
    path_parts: list[str] = []
    for r, row in enumerate(modules):
        y = (r + quiet_zone) * module_size
        for c, bit in enumerate(row):
            if bit == "1":
                x = (c + quiet_zone) * module_size
                path_parts.append(f"M{x},{y}h{module_size}v{module_size}h-{module_size}z")
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {total} {total}" '
        f'width="{total}" height="{total}" shape-rendering="crispEdges">'
        f'<rect width="100%" height="100%" fill="#ffffff"/>'
        f'<path d="{"".join(path_parts)}" fill="#000000"/>'
        f"</svg>"
    )
    return svg, modules


def _blank_space_for(item_type: str) -> dict[str, Any]:
    return dict(_BLANK_SPACE_BY_TYPE.get(item_type, {"lines": 6, "min_height_mm": 48, "layout": "lined"}))


def _item_deep_link(base_url: str, space_id: str, item_id: str, source_kind: str) -> str:
    clean_base = base_url.rstrip("/")
    query = urlencode({"item": item_id, "kind": source_kind})
    return f"{clean_base}/courses/{space_id}/mistakes?{query}"


def build_printable_error_book(
    repository: SQLiteRepository,
    space_id: str,
    *,
    kp_id: str | None = None,
    since: str | None = None,
    include_archived: bool = False,
    include_dictation: bool = True,
    limit: int = 50,
    base_url: str | None = None,
) -> dict[str, Any]:
    """Assemble printable missed-item worksheet payload with blank answer space and QR SVGs."""
    with repository.connection() as conn:
        course = require_course(conn, space_id)

    effective_base = (base_url or repository.settings.app_base_url or "http://127.0.0.1:8000").rstrip("/")
    mistakes = repository.mistake_cards(
        space_id,
        kp_id=kp_id,
        since=since,
        archived=include_archived,
    )

    printable_items: list[dict[str, Any]] = []
    answer_key: list[dict[str, Any]] = []

    for card in mistakes:
        if len(printable_items) >= limit:
            break
        item_info = card.get("item") or {}
        item_type = str(item_info.get("type") or "short")
        item_ref = str(card.get("item_ref") or card["id"])
        stem = str(item_info.get("stem") or card.get("front") or "").strip()
        deep_link = _item_deep_link(effective_base, space_id, item_ref, "mistake_card")
        qr_svg, qr_modules = render_qr_svg(deep_link)
        idx = len(printable_items) + 1
        printable_items.append({
            "number": idx,
            "card_id": str(card["id"]),
            "item_id": item_ref,
            "source_kind": "mistake_card",
            "item_type": item_type,
            "kp_id": card.get("kp_id"),
            "kp_name": card.get("kp_name"),
            "stem": stem,
            "options": item_info.get("options"),
            "blank_space": _blank_space_for(item_type),
            "deep_link": deep_link,
            "qr_svg": qr_svg,
            "qr_modules": qr_modules,
            "original_mistake": card.get("original_mistake"),
        })
        answer_key.append({
            "number": idx,
            "item_id": item_ref,
            "solution": card.get("back") or "",
        })

    if include_dictation and len(printable_items) < limit:
        remaining = limit - len(printable_items)
        clauses = ["c.space_id = ?", "c.card_subtype = 'dictation'"]
        params: list[Any] = [space_id]
        if not include_archived:
            clauses.append("c.state != 'archived'")
        if kp_id:
            clauses.append("c.kp_id = ?")
            params.append(kp_id)
        if since:
            clauses.append("c.updated_at >= ?")
            params.append(since)
        params.append(remaining)
        with repository.connection() as conn:
            dict_rows = conn.execute(
                f"""SELECT c.id, c.kp_id, c.front, c.back, c.source_ref_json, k.name AS kp_name
                    FROM review_cards c
                    LEFT JOIN knowledge_points k ON k.id = c.kp_id AND k.space_id = c.space_id
                    WHERE {' AND '.join(clauses)}
                    ORDER BY c.updated_at DESC LIMIT ?""",
                params,
            ).fetchall()
        for row in dict_rows:
            card_id = str(row["id"])
            deep_link = _item_deep_link(effective_base, space_id, card_id, "dictation")
            qr_svg, qr_modules = render_qr_svg(deep_link)
            idx = len(printable_items) + 1
            printable_items.append({
                "number": idx,
                "card_id": card_id,
                "item_id": card_id,
                "source_kind": "dictation",
                "item_type": "dictation",
                "kp_id": row["kp_id"],
                "kp_name": row["kp_name"],
                "stem": dictation_cue(str(row["front"] or ""), str(row["back"] or "")),
                "options": None,
                "blank_space": _blank_space_for("dictation"),
                "deep_link": deep_link,
                "qr_svg": qr_svg,
                "qr_modules": qr_modules,
                "source_ref": json.loads(row["source_ref_json"] or "{}"),
            })
            answer_key.append({
                "number": idx,
                "item_id": card_id,
                "solution": str(row["back"] or ""),
            })

    return {
        "course_id": space_id,
        "course_name": str(course["name"]),
        "generated_at": now_iso(),
        "print_mode": "html_print_stylesheet",
        "item_count": len(printable_items),
        "items": printable_items,
        "answer_key": answer_key,
    }
