from __future__ import annotations

import json
import sqlite3
from collections.abc import Sequence
from typing import Any
from uuid import uuid4

from app.repositories.mixins.common import utcnow


def _encode_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


def _decode_deck_row(row: sqlite3.Row) -> dict[str, Any]:
    data = dict(row)
    data["kp_ids"] = json.loads(data.pop("kp_ids_json") or "[]")
    data["summary"] = json.loads(data.pop("summary_json") or "{}")
    return data


def _decode_slide_row(row: sqlite3.Row) -> dict[str, Any]:
    data = dict(row)
    data["slide_spec"] = json.loads(data.pop("slide_spec_json") or "{}")
    data["ai_script"] = json.loads(data.pop("ai_script_json") or "{}")
    data["kp_ids"] = json.loads(data.pop("kp_ids_json") or "[]")
    data["check_item_ids"] = json.loads(data.pop("check_item_ids_json") or "[]")
    data["source_ref"] = json.loads(data.pop("source_ref_json") or "{}")
    return data


class DecksMixin:
    """Persist course-scoped uploaded and AI-generated slide decks with strict space_id isolation."""

    def list_slide_decks(self, space_id: str) -> list[dict[str, Any]]:
        with self.connection() as conn:
            rows = conn.execute(
                """SELECT * FROM slide_decks
                   WHERE space_id = ?
                   ORDER BY updated_at DESC, created_at DESC, id DESC""",
                (space_id,),
            ).fetchall()
        return [_decode_deck_row(row) for row in rows]

    def get_slide_deck(self, space_id: str, deck_id: str) -> dict[str, Any] | None:
        with self.connection() as conn:
            deck_row = conn.execute(
                "SELECT * FROM slide_decks WHERE space_id = ? AND id = ?",
                (space_id, deck_id),
            ).fetchone()
            if deck_row is None:
                return None
            page_rows = conn.execute(
                """SELECT * FROM slide_deck_pages
                   WHERE space_id = ? AND deck_id = ?
                   ORDER BY slide_no ASC""",
                (space_id, deck_id),
            ).fetchall()
        deck = _decode_deck_row(deck_row)
        deck["slides"] = [_decode_slide_row(row) for row in page_rows]
        return deck

    def get_slide_deck_by_material(self, space_id: str, material_id: str) -> dict[str, Any] | None:
        with self.connection() as conn:
            row = conn.execute(
                """SELECT id FROM slide_decks
                   WHERE space_id = ? AND material_id = ?
                   ORDER BY updated_at DESC LIMIT 1""",
                (space_id, material_id),
            ).fetchone()
        if row is None:
            return None
        return self.get_slide_deck(space_id, str(row["id"]))

    def upsert_slide_deck(
        self,
        space_id: str,
        *,
        deck_id: str | None = None,
        material_id: str | None = None,
        origin: str,
        title: str,
        status: str = "pending",
        kp_ids: Sequence[str] = (),
        summary: dict[str, Any] | None = None,
        error: str | None = None,
        slides: Sequence[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        now = utcnow().isoformat()
        resolved_id = deck_id or str(uuid4())
        slide_count = len(slides) if slides is not None else 0

        with self.connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if deck_id is None and material_id is not None:
                existing = conn.execute(
                    "SELECT id FROM slide_decks WHERE space_id = ? AND material_id = ? LIMIT 1",
                    (space_id, material_id),
                ).fetchone()
                if existing is not None:
                    resolved_id = str(existing["id"])

            current = conn.execute(
                "SELECT id, slide_count, kp_ids_json, summary_json FROM slide_decks WHERE space_id = ? AND id = ?",
                (space_id, resolved_id),
            ).fetchone()

            if current is None:
                conn.execute(
                    """INSERT INTO slide_decks(
                           id, space_id, material_id, origin, title, status, slide_count,
                           kp_ids_json, summary_json, error, created_at, updated_at
                       ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        resolved_id,
                        space_id,
                        material_id,
                        origin,
                        title[:160],
                        status,
                        slide_count,
                        _encode_json(list(dict.fromkeys(kp_ids))),
                        _encode_json(summary or {}),
                        error,
                        now,
                        now,
                    ),
                )
            else:
                effective_count = slide_count if slides is not None else int(current["slide_count"])
                effective_kps = (
                    _encode_json(list(dict.fromkeys(kp_ids)))
                    if kp_ids
                    else str(current["kp_ids_json"] or "[]")
                )
                effective_summary = (
                    _encode_json(summary)
                    if summary is not None
                    else str(current["summary_json"] or "{}")
                )
                conn.execute(
                    """UPDATE slide_decks
                       SET material_id = COALESCE(?, material_id),
                           title = ?,
                           status = ?,
                           slide_count = ?,
                           kp_ids_json = ?,
                           summary_json = ?,
                           error = ?,
                           updated_at = ?
                       WHERE space_id = ? AND id = ?""",
                    (
                        material_id,
                        title[:160],
                        status,
                        effective_count,
                        effective_kps,
                        effective_summary,
                        error,
                        now,
                        space_id,
                        resolved_id,
                    ),
                )

            if slides is not None:
                preserved_scripts: dict[int, tuple[str, str, str]] = {}
                for row in conn.execute(
                    """SELECT slide_no, ai_script_json, kp_ids_json, check_item_ids_json
                       FROM slide_deck_pages WHERE space_id = ? AND deck_id = ?""",
                    (space_id, resolved_id),
                ).fetchall():
                    preserved_scripts[int(row["slide_no"])] = (
                        str(row["ai_script_json"] or "{}"),
                        str(row["kp_ids_json"] or "[]"),
                        str(row["check_item_ids_json"] or "[]"),
                    )

                conn.execute(
                    "DELETE FROM slide_deck_pages WHERE space_id = ? AND deck_id = ?",
                    (space_id, resolved_id),
                )
                page_tuples = []
                for idx, entry in enumerate(slides, start=1):
                    slide_no = int(entry.get("slide_no") or idx)
                    prev = preserved_scripts.get(slide_no)
                    ai_script = entry.get("ai_script")
                    page_kps = entry.get("kp_ids")
                    page_checks = entry.get("check_item_ids")
                    page_tuples.append(
                        (
                            resolved_id,
                            space_id,
                            slide_no,
                            str(entry.get("title") or "")[:200],
                            str(entry.get("layout_kind") or "bullets")[:40],
                            _encode_json(entry.get("slide_spec") or {}),
                            str(entry.get("speaker_notes") or ""),
                            _encode_json(ai_script) if ai_script is not None else (prev[0] if prev else "{}"),
                            _encode_json(list(page_kps)) if page_kps is not None else (prev[1] if prev else "[]"),
                            _encode_json(list(page_checks)) if page_checks is not None else (prev[2] if prev else "[]"),
                            _encode_json(entry.get("source_ref") or {}),
                        )
                    )
                conn.executemany(
                    """INSERT INTO slide_deck_pages(
                           deck_id, space_id, slide_no, title, layout_kind, slide_spec_json,
                           speaker_notes, ai_script_json, kp_ids_json, check_item_ids_json, source_ref_json
                       ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    page_tuples,
                )

        loaded = self.get_slide_deck(space_id, resolved_id)
        if loaded is None:
            raise RuntimeError("Slide deck disappeared after upsert")
        return loaded

    def update_slide_deck_status(
        self,
        space_id: str,
        deck_id: str,
        *,
        status: str,
        error: str | None = None,
        summary: dict[str, Any] | None = None,
        kp_ids: Sequence[str] | None = None,
    ) -> dict[str, Any] | None:
        now = utcnow().isoformat()
        with self.connection() as conn:
            row = conn.execute(
                "SELECT kp_ids_json, summary_json FROM slide_decks WHERE space_id = ? AND id = ?",
                (space_id, deck_id),
            ).fetchone()
            if row is None:
                return None
            next_kps = (
                _encode_json(list(dict.fromkeys(kp_ids)))
                if kp_ids is not None
                else str(row["kp_ids_json"] or "[]")
            )
            merged_summary = json.loads(row["summary_json"] or "{}")
            if summary is not None:
                merged_summary.update(summary)
            conn.execute(
                """UPDATE slide_decks
                   SET status = ?, error = ?, kp_ids_json = ?, summary_json = ?, updated_at = ?
                   WHERE space_id = ? AND id = ?""",
                (status, error, next_kps, _encode_json(merged_summary), now, space_id, deck_id),
            )
        return self.get_slide_deck(space_id, deck_id)

    def update_slide_deck_pages_analysis(
        self,
        space_id: str,
        deck_id: str,
        page_updates: Sequence[dict[str, Any]],
    ) -> None:
        with self.connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            for update in page_updates:
                slide_no = int(update["slide_no"])
                conn.execute(
                    """UPDATE slide_deck_pages
                       SET ai_script_json = ?,
                           kp_ids_json = ?,
                           check_item_ids_json = ?
                       WHERE space_id = ? AND deck_id = ? AND slide_no = ?""",
                    (
                        _encode_json(update.get("ai_script") or {}),
                        _encode_json(list(update.get("kp_ids") or ())),
                        _encode_json(list(update.get("check_item_ids") or ())),
                        space_id,
                        deck_id,
                        slide_no,
                    ),
                )

    def delete_slide_deck(self, space_id: str, deck_id: str) -> bool:
        with self.connection() as conn:
            deleted = conn.execute(
                "DELETE FROM slide_decks WHERE space_id = ? AND id = ?",
                (space_id, deck_id),
            )
        return deleted.rowcount == 1

    def ensure_deck_plan_item(
        self,
        space_id: str,
        deck_id: str,
        *,
        title: str,
        kp_ids: Sequence[str],
        est_minutes: int = 25,
    ) -> str:
        """Ensure an active/todo teachable plan_item bound to this deck in the course's on_demand plan."""
        now = utcnow().isoformat()
        why_payload = _encode_json([{"kp_id": kp_id, "deck_id": deck_id} for kp_id in kp_ids] or [{"deck_id": deck_id}])
        ids_json = _encode_json(list(dict.fromkeys(kp_ids)))

        with self.connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            deck_row = conn.execute(
                "SELECT summary_json FROM slide_decks WHERE space_id = ? AND id = ?",
                (space_id, deck_id),
            ).fetchone()
            if deck_row is None:
                raise ValueError("Slide deck not found in course")
            summary = json.loads(deck_row["summary_json"] or "{}")
            cached_item_id = summary.get("plan_item_id")
            if isinstance(cached_item_id, str) and cached_item_id:
                existing_item = conn.execute(
                    """SELECT p.id, p.status, l.status AS lesson_status
                       FROM plan_items p
                       LEFT JOIN lessons l ON l.space_id = p.space_id AND l.plan_item_id = p.id
                       WHERE p.space_id = ? AND p.id = ?""",
                    (space_id, cached_item_id),
                ).fetchone()
                if existing_item is not None and existing_item["status"] not in {"done", "abandoned", "skipped"} and (
                    existing_item["lesson_status"] not in {"done", "abandoned"}
                ):
                    conn.execute(
                        "UPDATE plan_items SET kp_ids_json = ?, title = ? WHERE space_id = ? AND id = ?",
                        (ids_json, title[:120], space_id, cached_item_id),
                    )
                    return cached_item_id

            plan = conn.execute(
                "SELECT id FROM study_plans WHERE space_id = ? AND status = 'on_demand'",
                (space_id,),
            ).fetchone()
            plan_id = str(plan["id"]) if plan is not None else str(uuid4())
            if plan is None:
                conn.execute(
                    "INSERT INTO study_plans(id, space_id, version, status, created_at) VALUES (?, ?, 1, 'on_demand', ?)",
                    (plan_id, space_id, now),
                )

            item_id = str(uuid4())
            conn.execute(
                """INSERT INTO plan_items(id, plan_id, space_id, ord, kind, title, kp_ids_json, est_minutes, why_text)
                   SELECT ?, ?, ?, COALESCE(MAX(ord), 0) + 1, 'lesson', ?, ?, ?, ?
                   FROM plan_items WHERE space_id = ? AND plan_id = ?""",
                (item_id, plan_id, space_id, title[:120], ids_json, max(5, est_minutes), why_payload, space_id, plan_id),
            )
            summary["plan_item_id"] = item_id
            conn.execute(
                "UPDATE slide_decks SET summary_json = ?, updated_at = ? WHERE space_id = ? AND id = ?",
                (_encode_json(summary), now, space_id, deck_id),
            )
        return item_id

    def attach_deck_to_lesson(
        self,
        space_id: str,
        lesson_id: str,
        deck_id: str | None,
        *,
        slide_no: int = 1,
    ) -> dict[str, Any] | None:
        with self.connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            lesson_row = conn.execute(
                "SELECT status, state_json FROM lessons WHERE space_id = ? AND id = ?",
                (space_id, lesson_id),
            ).fetchone()
            if lesson_row is None:
                return None
            if str(lesson_row["status"] or "") in {"done", "abandoned"}:
                raise RuntimeError("lesson_ended")
            if deck_id is not None:
                deck_exists = conn.execute(
                    "SELECT slide_count FROM slide_decks WHERE space_id = ? AND id = ?",
                    (space_id, deck_id),
                ).fetchone()
                if deck_exists is None:
                    raise ValueError("Slide deck not found in course")
                max_slide = max(1, int(deck_exists["slide_count"] or 1))
                clamped_slide = max(1, min(max_slide, int(slide_no)))
            else:
                clamped_slide = 1

            state = json.loads(lesson_row["state_json"] or "{}")
            if deck_id is None:
                state.pop("deck_id", None)
                state.pop("slide_no", None)
                state.pop("slide_bullet", None)
            else:
                state["deck_id"] = deck_id
                state["slide_no"] = clamped_slide
            conn.execute(
                "UPDATE lessons SET state_json = ? WHERE space_id = ? AND id = ?",
                (_encode_json(state), space_id, lesson_id),
            )
        return self.get_lesson(space_id, lesson_id)
