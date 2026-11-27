"""Track-driven structured case-analysis whiteboard template builder (G7c `case_template` module)."""

from __future__ import annotations

import re
from typing import Any

from app.core.errors import CodedValueError
from app.services.repository import SQLiteRepository
from app.specialties._common import resolve_course_track
from app.tracks.models import CaseTemplateStep

_SAFE_ID_RE = re.compile(r"[^A-Za-z0-9_-]+")


def _slugify_step_id(raw: str, index: int) -> str:
    cleaned = _SAFE_ID_RE.sub("_", raw.strip()).strip("_").lower()
    return cleaned[:32] if cleaned else f"step_{index}"


def build_case_template(
    repository: SQLiteRepository,
    space_id: str,
    *,
    title: str = "Case Analysis",
    case_text: str = "",
    step_inputs: dict[str, str] | None = None,
    track_id: str | None = None,
) -> dict[str, Any]:
    """Build ordered step-by-step analysis whiteboard blocks strictly from track case_template.steps."""
    _, pack, resolved_track_id, _ = resolve_course_track(
        repository,
        space_id,
        track_id_override=track_id,
    )
    if pack is None or pack.modules.case_template is None:
        raise CodedValueError(
            "module_not_enabled",
            "The case_template capability module is not enabled for this course track.",
        )

    raw_steps = pack.modules.case_template.steps
    inputs = step_inputs or {}
    blocks: list[dict[str, Any]] = []
    board_actions: list[dict[str, Any]] = []

    title_content = title.strip() or "Case Analysis"
    blocks.append({
        "id": "case_title",
        "type": "title",
        "content": title_content,
    })
    board_actions.append({
        "op": "add",
        "id": "case_title",
        "type": "title",
        "content": title_content,
    })

    cleaned_case = case_text.strip()
    if cleaned_case:
        blocks.append({
            "id": "case_prompt",
            "type": "callout",
            "content": cleaned_case,
        })
        board_actions.append({
            "op": "add",
            "id": "case_prompt",
            "type": "callout",
            "content": cleaned_case,
        })

    steps_payload: list[dict[str, Any]] = []
    for order, entry in enumerate(raw_steps, start=1):
        if isinstance(entry, CaseTemplateStep):
            step_id = entry.id
            label = entry.label
            hint = entry.hint or ""
        else:
            step_id = _slugify_step_id(str(entry), order)
            label = str(entry)
            hint = ""

        draft = str(inputs.get(step_id) or "").strip()
        block_id = f"step_{_slugify_step_id(step_id, order)}"
        body_lines = [f"{order}. {label}"]
        if draft:
            body_lines.append(draft)
        elif hint:
            body_lines.append(hint)
        block_content = "\n".join(body_lines)

        step_obj = {
            "order": order,
            "id": step_id,
            "block_id": block_id,
            "label": label,
            "hint": hint,
            "draft": draft,
            "completed": bool(draft),
        }
        steps_payload.append(step_obj)

        blocks.append({
            "id": block_id,
            "type": "text",
            "step_id": step_id,
            "order": order,
            "label": label,
            "hint": hint,
            "content": block_content,
            "completed": bool(draft),
        })
        board_actions.append({
            "op": "add",
            "id": block_id,
            "type": "text",
            "content": block_content,
        })

    return {
        "course_id": space_id,
        "track_id": resolved_track_id,
        "title": title_content,
        "step_count": len(steps_payload),
        "completed_steps": sum(1 for s in steps_payload if s["completed"]),
        "steps": steps_payload,
        "blocks": blocks,
        "board_actions": board_actions,
    }
