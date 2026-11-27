from __future__ import annotations

import asyncio
import json
from datetime import date, datetime, timezone
from io import BytesIO
from typing import Any, cast
from uuid import uuid4

from PIL import Image, ImageDraw

from app.analysis.course_data import CourseData, dumps
from app.analysis.item_verifier import ItemVerifier
from app.analysis.results import _point_rows
from app.core.errors import ResourceNotFoundError
from app.learning.mastery import (
    Evidence,
    EvidenceSource,
    ItemType,
    classify_mastery,
    initial_mastery_probability,
    update_mastery_probability,
)
from app.learning.replanning import rebuild_course_plan
from app.llm.gateway import LLMGateway
from app.llm.presets import Role, RoleAssignment
from app.llm.prompts import data_block
from app.llm.safety import LLMEntrypoint, register_llm_entrypoint
from app.llm.tagged import Node, parse_blocks
from app.models.domain import ProviderCapability
from app.providers.errors import MissingRoleError
from app.providers.url_policy import is_local_endpoint
from app.repositories.mixins.common import _to_db, utcnow
from app.services.provider_registry import ProviderRegistryService, ResolvedRole
from app.services.repository import SQLiteRepository
from app.tracks.loader import get_track

register_llm_entrypoint(
    LLMEntrypoint(
        id="analysis.paper_review.vision",
        module="app.analysis.paper_review",
        method="transcribe_page",
        purpose="Transcribe uploaded student exam paper photos for paper review",
        safety_policy="vision",
    ),
)
register_llm_entrypoint(
    LLMEntrypoint(
        id="analysis/paper_review_extract",
        module="app.analysis.paper_review",
        method="complete_tagged",
        prompt_name="analysis/paper_review_extract",
        purpose="Extract per-item scores, correctness, and suggested error categories from a graded exam paper",
        safety_policy="analysis",
    ),
)

ERROR_CATEGORIES = frozenset({"concept", "calculation", "reading", "method", "careless", "time"})
_VALID_ITEM_TYPES = {"choice", "multi", "numeric", "short", "explain", "steps"}
_TYPE_NORMALIZE = {"blank": "short", "proof": "steps", "essay": "explain"}
_MIME_TO_EXT = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp", "image/gif": ".gif"}
_LOCAL_PROVIDERS = frozenset({"ollama", "lm-studio"})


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


def _opt_float(value: str) -> float | None:
    if not value:
        return None
    try:
        parsed = float(value)
    except ValueError:
        return None
    return parsed if parsed >= 0 else None


def _opt_bool(value: str) -> bool | None:
    norm = value.strip().casefold()
    if norm in {"true", "yes", "1", "correct"}:
        return True
    if norm in {"false", "no", "0", "incorrect", "wrong"}:
        return False
    return None


def _is_local_connection(conn_dict: dict[str, Any]) -> bool:
    if conn_dict.get("provider") in _LOCAL_PROVIDERS:
        return True
    base_url = conn_dict.get("base_url")
    if isinstance(base_url, str) and base_url.strip():
        try:
            return is_local_endpoint(base_url)
        except Exception:
            return False
    return False


def list_vision_options(registry: ProviderRegistryService) -> dict[str, Any]:
    """List the active vision provider and any saved local vision-capable connections."""
    roles = registry.get_roles()
    connections = registry.list_connections()
    by_id = {conn["id"]: conn for conn in connections}

    default_vision = None
    vision_role = roles.get("vision")
    if vision_role is not None and vision_role.connection_id in by_id:
        conn = by_id[vision_role.connection_id]
        default_vision = {
            "connection_id": conn["id"],
            "label": conn["label"],
            "provider": conn["provider"],
            "model": vision_role.model,
            "is_local": _is_local_connection(conn),
        }

    vision_capable: list[dict[str, Any]] = []
    for conn in connections:
        caps = set(conn.get("capabilities") or ())
        if ProviderCapability.chat_llm.value in caps or ProviderCapability.chat_llm in caps:
            vision_capable.append({
                "connection_id": conn["id"],
                "label": conn["label"],
                "provider": conn["provider"],
                "base_url": conn.get("base_url"),
                "is_local": _is_local_connection(conn),
            })

    return {
        "default_vision": default_vision,
        "local_connections": [c for c in vision_capable if c["is_local"]],
        "all_vision_capable": vision_capable,
    }


def _apply_optional_header_mask(image_bytes: bytes, mime: str) -> bytes:
    """Optionally mask the top 12% header band when user explicitly sets mask_header=True."""
    with Image.open(BytesIO(image_bytes)) as img:
        rgb = img.convert("RGB")
        draw = ImageDraw.Draw(rgb)
        band_height = max(1, int(rgb.height * 0.12))
        draw.rectangle([(0, 0), (rgb.width, band_height)], fill=(255, 255, 255))
        buf = BytesIO()
        fmt = "PNG" if mime == "image/png" else "WEBP" if mime == "image/webp" else "JPEG"
        rgb.save(buf, format=fmt)
        return buf.getvalue()


class _ScopedVisionRegistry:
    """Proxy registry routing only the 'vision' role to a user-selected saved connection."""

    def __init__(
        self,
        base: ProviderRegistryService,
        *,
        connection_id: str,
        model_name: str,
    ) -> None:
        self._base = base
        self.repository = base.repository
        self._connection_id = connection_id
        self._model_name = model_name

    def resolve_role(self, role: Role) -> ResolvedRole:
        if role != "vision":
            return self._base.resolve_role(role)
        conn = self._base._require_connection(self._connection_id)
        self._base._ensure_capability(conn, ProviderCapability.chat_llm)
        assignment = RoleAssignment(connection_id=conn.id, model=self._model_name, params={})
        return ResolvedRole(assignment, conn, self._base._build_adapter(conn), False)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._base, name)


def _resolve_vision_target(
    gateway: LLMGateway,
    *,
    vision_connection_id: str | None,
    vision_model: str | None,
    has_images: bool,
) -> tuple[LLMGateway, str]:
    registry = getattr(gateway, "registry", None)
    if registry is None:
        return gateway, "configured_gateway" if has_images else "direct_text"

    roles = registry.get_roles()
    default_role = roles.get("vision")

    if vision_connection_id:
        conn = registry.get_connection(vision_connection_id)
        if conn is None:
            raise ResourceNotFoundError("Selected vision connection was not found.")
        label = str(conn["label"])
        if default_role is not None and default_role.connection_id == vision_connection_id and not vision_model:
            return gateway, label
        chosen_model = (vision_model or "").strip()
        if not chosen_model:
            for assignment in roles.values():
                if assignment.connection_id == vision_connection_id:
                    chosen_model = assignment.model
                    break
        if not chosen_model:
            chosen_model = default_role.model if default_role is not None else "vision"
        scoped_registry = _ScopedVisionRegistry(
            registry, connection_id=vision_connection_id, model_name=chosen_model,
        )
        return LLMGateway(cast(ProviderRegistryService, scoped_registry)), label

    if default_role is not None:
        conn = registry.get_connection(default_role.connection_id)
        return gateway, str(conn["label"]) if conn else default_role.connection_id
    return gateway, "direct_text" if not has_images else "vision_unconfigured"


async def _transcribe_review_image(gateway: LLMGateway, image_bytes: bytes, mime: str) -> str:
    return await gateway.transcribe_page(
        image_bytes, mime=mime, cache=True, entrypoint="analysis.paper_review.vision",
    )


def _parse_paper_review(raw: str, kp_key_map: dict[str, str]) -> dict[str, Any]:
    roots = parse_blocks(raw)
    review_nodes = [n for n in roots if n.tag == "paper_review"]
    container = review_nodes[0] if review_nodes else None
    total_score = _opt_float(_text(container, "total_score", required=False)) if container else None
    earned_score = _opt_float(_text(container, "earned_score", required=False)) if container else None
    item_nodes = container.many("review_item") if container else [n for n in roots if n.tag == "review_item"]

    items: list[dict[str, Any]] = []
    for idx, node in enumerate(item_nodes, start=1):
        item_no = _text(node, "item_no", required=False) or str(idx)
        raw_type = (_text(node, "type", required=False) or "short").casefold()
        item_type = _TYPE_NORMALIZE.get(raw_type, raw_type)
        if item_type not in _VALID_ITEM_TYPES:
            item_type = "short"
        stem = _text(node, "stem", required=False)
        options = {}
        for opt in node.many("option"):
            k = _text(opt, "key", required=False)
            v = _text(opt, "text", required=False)
            if k:
                options[k] = v
        reference_answer = _text(node, "reference_answer", required=False) or None
        student_answer = _text(node, "student_answer", required=False) or None
        solution = _text(node, "solution", required=False) or None
        score = _opt_float(_text(node, "score", required=False))
        earned = _opt_float(_text(node, "earned_score", required=False))
        is_correct = _opt_bool(_text(node, "is_correct", required=False))
        if is_correct is None and score is not None and earned is not None and score > 0:
            is_correct = earned >= score
        raw_cat = _text(node, "suggested_error_category", required=False).casefold()
        suggested_category = raw_cat if raw_cat in ERROR_CATEGORIES and is_correct is not True else None
        kp_key = _text(node, "kp", required=False)
        kp_id = kp_key_map.get(kp_key) if kp_key else None
        items.append({
            "item_no": item_no,
            "type": item_type,
            "stem": stem,
            "options": options,
            "answer": reference_answer,
            "student_answer": student_answer,
            "solution": solution,
            "score": score,
            "earned_score": earned,
            "is_correct": is_correct,
            "suggested_error_category": suggested_category,
            "kp_id": kp_id,
        })

    if total_score is None and items and all(item["score"] is not None for item in items):
        total_score = sum(float(item["score"]) for item in items)
    if earned_score is None and items and all(item["earned_score"] is not None for item in items):
        earned_score = sum(float(item["earned_score"]) for item in items)

    return {
        "total_score": total_score,
        "earned_score": earned_score,
        "items": items,
    }


async def create_paper_review(
    repository: SQLiteRepository,
    gateway: LLMGateway,
    course_id: str,
    *,
    title: str,
    images: list[tuple[bytes, str]] | None = None,
    text_content: str | None = None,
    vision_connection_id: str | None = None,
    vision_model: str | None = None,
    mask_header: bool = False,
    verify_items: bool = True,
) -> dict[str, Any]:
    """Upload a student's graded exam paper, extract per-item scores, and verify via ItemVerifier.

    Note: mask_header is strictly optional (default False) and never blocks upload.
    """
    data = CourseData(repository)
    course = await asyncio.to_thread(data.course, course_id)
    ctx = await asyncio.to_thread(data.course_weighting_context, course_id)
    track_pack = get_track(ctx["track_id"]) if ctx.get("track_id") else None
    version_gate_enabled = bool(track_pack and track_pack.modules.version_gate is not None)

    image_list = list(images or [])
    if not image_list and not (text_content and text_content.strip()):
        raise ValueError("Provide at least one exam image or text_content.")

    review_id = str(uuid4())
    vision_gw, provider_label = await asyncio.to_thread(
        _resolve_vision_target,
        gateway,
        vision_connection_id=vision_connection_id,
        vision_model=vision_model,
        has_images=bool(image_list),
    )

    stored_paths: list[str] = []
    transcribed_pages: list[str] = []
    for idx, (img_bytes, mime) in enumerate(image_list, start=1):
        payload_bytes = _apply_optional_header_mask(img_bytes, mime) if mask_header else img_bytes
        ext = _MIME_TO_EXT.get(mime, ".jpg")
        rel_key = f"courses/{course_id}/paper_reviews/{review_id}/page-{idx:04d}{ext}"
        dest = data.safe_path(rel_key)
        dest.parent.mkdir(parents=True, exist_ok=True)
        await asyncio.to_thread(dest.write_bytes, payload_bytes)
        stored_paths.append(rel_key)
        page_text = await _transcribe_review_image(vision_gw, payload_bytes, mime)
        transcribed_pages.append(f"## Page {idx}\n{page_text}")

    combined_text = "\n\n".join(
        part for part in [*transcribed_pages, (text_content or "").strip()] if part
    )

    with repository.connection() as conn:
        active_points = [p for p in _point_rows(conn, course_id) if p["status"] == "active"]
    kp_candidates = [
        {"key": f"k{idx}", "name": point["name"], "summary": point.get("summary", "")[:200]}
        for idx, point in enumerate(active_points)
    ]
    kp_key_map = {f"k{idx}": point["id"] for idx, point in enumerate(active_points)}

    extracted = await gateway.complete_tagged(
        "analysis",
        "analysis/paper_review_extract",
        {
            "course_context": _json_block("course", {"id": course_id, "name": course.name, "title": title}),
            "paper_content": data_block("paper", combined_text[:24_000]),
            "knowledge_candidates": _json_block("knowledge_points", kp_candidates),
        },
        parse=lambda raw: _parse_paper_review(raw, kp_key_map),
        cache=True,
        max_tokens=6144,
        entrypoint="analysis/paper_review_extract",
    )

    extracted_items = extracted["items"]
    if version_gate_enabled and extracted_items:
        from app.analysis.version_gate import evaluate_items_rule_versions

        for idx, item in enumerate(extracted_items):
            item.setdefault("id", f"pr-tmp-{idx}")
        await evaluate_items_rule_versions(
            extracted_items,
            track_id=ctx["track_id"],
            gateway=None,
            subject_id=ctx.get("subject_id"),
        )

    verifier = ItemVerifier(gateway)
    verified_results: list[tuple[dict[str, Any], str, str | None]] = []
    for item in extracted_items:
        rule_status = item.get("rule_status") or "current"
        rule_blocked = rule_status == "superseded" or (version_gate_enabled and rule_status == "unknown")
        verifier_status = "unverified"
        solved_answer = None
        if verify_items and item["stem"].strip() and not rule_blocked:
            try:
                decision = await verifier.verify({
                    "type": item["type"],
                    "stem": item["stem"],
                    "options": item.get("options", {}),
                    "answer": item.get("answer"),
                    "solution": item.get("solution"),
                })
                verifier_status = decision["status"]
                solved_answer = decision.get("solved_answer")
            except MissingRoleError:
                verifier_status = "unverified"
        verified_results.append((item, verifier_status, solved_answer))

    now = _to_db(utcnow())
    persisted_items: list[dict[str, Any]] = []

    with repository.connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            """INSERT INTO paper_reviews(
                id, space_id, title, total_score, earned_score, status,
                image_paths_json, provider_label, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, 'pending_confirm', ?, ?, ?, ?)""",
            (
                review_id, course_id, title.strip() or "Exam Paper Review",
                extracted["total_score"], extracted["earned_score"],
                dumps(stored_paths), provider_label, now, now,
            ),
        )

        for item, verifier_status, solved_answer in verified_results:
            item_bank_id = None
            if verifier_status == "verified" and item.get("kp_id"):
                item_bank_id = str(uuid4())
                bank_payload = {
                    "stem": item["stem"],
                    "options": item.get("options", {}),
                    "answer": item.get("answer") or solved_answer,
                    "solution": item.get("solution"),
                }
                conn.execute(
                    """INSERT INTO item_bank(
                        id, space_id, kp_id, origin, exam_item_id, purpose, type, difficulty,
                        item_json, verify_status, reserved, created_at)
                       VALUES (?, ?, ?, 'paper_review', NULL, 'practice', ?, 2, ?, 'verified', 0, ?)""",
                    (item_bank_id, course_id, item["kp_id"], item["type"], dumps(bank_payload), now),
                )

            review_item_id = str(uuid4())
            is_correct_int = None if item["is_correct"] is None else int(bool(item["is_correct"]))
            suggested_cat = item.get("suggested_error_category")
            conn.execute(
                """INSERT INTO paper_review_items(
                    id, review_id, space_id, item_no, stem, score, earned_score, is_correct,
                    student_confirmed, verifier_status, self_explanation, error_category,
                    kp_id, item_bank_id, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?, NULL, ?, ?, ?, ?)""",
                (
                    review_item_id, review_id, course_id, item["item_no"], item["stem"],
                    item["score"], item["earned_score"], is_correct_int,
                    verifier_status, suggested_cat, item.get("kp_id"), item_bank_id, now,
                ),
            )
            persisted_items.append({
                "id": review_item_id,
                "review_id": review_id,
                "item_no": item["item_no"],
                "stem": item["stem"],
                "score": item["score"],
                "earned_score": item["earned_score"],
                "is_correct": item["is_correct"],
                "student_confirmed": False,
                "verifier_status": verifier_status,
                "self_explanation": None,
                "suggested_error_category": suggested_cat,
                "error_category": None,
                "kp_id": item.get("kp_id"),
                "item_bank_id": item_bank_id,
                "created_at": now,
            })

    return {
        "id": review_id,
        "course_id": course_id,
        "title": title.strip() or "Exam Paper Review",
        "total_score": extracted["total_score"],
        "earned_score": extracted["earned_score"],
        "status": "pending_confirm",
        "image_paths": stored_paths,
        "provider_label": provider_label,
        "mask_header_applied": bool(mask_header and image_list),
        "created_at": now,
        "updated_at": now,
        "items": persisted_items,
    }


def _hydrate_review_item(row) -> dict[str, Any]:
    confirmed = bool(row["student_confirmed"])
    raw_cat = row["error_category"]
    return {
        "id": row["id"],
        "review_id": row["review_id"],
        "item_no": row["item_no"],
        "stem": row["stem"],
        "score": row["score"],
        "earned_score": row["earned_score"],
        "is_correct": None if row["is_correct"] is None else bool(row["is_correct"]),
        "student_confirmed": confirmed,
        "verifier_status": row["verifier_status"],
        "self_explanation": row["self_explanation"],
        "suggested_error_category": raw_cat,
        "error_category": raw_cat if confirmed else None,
        "kp_id": row["kp_id"],
        "item_bank_id": row["item_bank_id"],
        "created_at": row["created_at"],
    }


def list_paper_reviews(repository: SQLiteRepository, course_id: str) -> list[dict[str, Any]]:
    CourseData(repository).course(course_id)
    with repository.connection() as conn:
        rows = conn.execute(
            """SELECT r.*, COUNT(i.id) AS item_count,
                      SUM(CASE WHEN i.student_confirmed = 1 THEN 1 ELSE 0 END) AS confirmed_count
               FROM paper_reviews r
               LEFT JOIN paper_review_items i ON i.review_id = r.id
               WHERE r.space_id = ?
               GROUP BY r.id
               ORDER BY r.created_at DESC, r.id DESC""",
            (course_id,),
        ).fetchall()
    return [
        {
            "id": row["id"],
            "course_id": row["space_id"],
            "title": row["title"],
            "total_score": row["total_score"],
            "earned_score": row["earned_score"],
            "status": row["status"],
            "image_paths": json.loads(row["image_paths_json"] or "[]"),
            "provider_label": row["provider_label"],
            "item_count": int(row["item_count"] or 0),
            "confirmed_count": int(row["confirmed_count"] or 0),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }
        for row in rows
    ]


def get_paper_review(repository: SQLiteRepository, course_id: str, review_id: str) -> dict[str, Any]:
    CourseData(repository).course(course_id)
    with repository.connection() as conn:
        row = conn.execute(
            "SELECT * FROM paper_reviews WHERE id = ? AND space_id = ?",
            (review_id, course_id),
        ).fetchone()
        if row is None:
            raise ResourceNotFoundError("Paper review not found.")
        item_rows = conn.execute(
            "SELECT * FROM paper_review_items WHERE review_id = ? AND space_id = ? ORDER BY rowid",
            (review_id, course_id),
        ).fetchall()
    return {
        "id": row["id"],
        "course_id": row["space_id"],
        "title": row["title"],
        "total_score": row["total_score"],
        "earned_score": row["earned_score"],
        "status": row["status"],
        "image_paths": json.loads(row["image_paths_json"] or "[]"),
        "provider_label": row["provider_label"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "items": [_hydrate_review_item(item) for item in item_rows],
    }


def _record_paper_review_evidence(
    conn,
    *,
    space_id: str,
    kp_id: str,
    review_id: str,
    review_item_id: str,
    item_bank_id: str | None,
    is_correct: bool,
    item_type: ItemType,
    n_options: int | None,
    error_category: str | None,
    self_explanation: str | None,
    now: datetime,
) -> bool:
    """Write evidence(source='paper_review') and update kp_mastery idempotently."""
    for existing in conn.execute(
        "SELECT detail_json FROM evidence WHERE space_id = ? AND source = 'paper_review'",
        (space_id,),
    ):
        try:
            detail = json.loads(existing["detail_json"] or "{}")
        except json.JSONDecodeError:
            detail = {}
        if detail.get("review_item_id") == review_item_id:
            return False

    current = conn.execute(
        "SELECT * FROM kp_mastery WHERE space_id = ? AND kp_id = ?",
        (space_id, kp_id),
    ).fetchone()
    enrollment = conn.execute(
        "SELECT enrollment_json FROM course_enrollment WHERE space_id = ?",
        (space_id,),
    ).fetchone()
    settings = json.loads(enrollment["enrollment_json"]) if enrollment else {}
    before = current["p"] if current else initial_mastery_probability(settings.get("self_level", "never"))
    verdict = "correct" if is_correct else "incorrect"
    ev = Evidence(
        source=cast(EvidenceSource, "paper_review"),
        verdict=verdict,
        hint_level=0,
        item_type=item_type,
        judged_by="exact",
        n_options=n_options,
    )
    after = update_mastery_probability(before, ev)
    day = now.date().isoformat()
    clean = is_correct
    item_ref = item_bank_id or f"paper_review:{review_item_id}"
    clean_item = clean and conn.execute(
        "SELECT 1 FROM evidence WHERE space_id = ? AND item_ref = ? AND verdict = 'correct' AND hint_level = 0",
        (space_id, item_ref),
    ).fetchone()
    clean_day = clean and current and current["last_clean_day"] == day
    count = (current["evidence_count"] if current else 0) + 1
    clean_count = (current["clean_correct_count"] if current else 0) + int(clean and not clean_item)
    clean_days = (current["clean_days"] if current else 0) + int(clean and not clean_day)
    objective_clean = bool(current and current["objective_clean"]) or (clean and item_type in {"choice", "multi", "numeric"})
    status = classify_mastery(
        after,
        evidence_count=count,
        taught=bool(current and current["taught_at"]),
        clean_correct_count=clean_count,
        clean_days=clean_days,
        objective_clean=objective_clean,
    )
    detail_payload = {
        "review_id": review_id,
        "review_item_id": review_item_id,
        "error_category": error_category,
        "self_explanation": self_explanation,
    }
    conn.execute(
        """INSERT INTO evidence(
            id, space_id, kp_id, item_ref, source, verdict, hint_level, item_type, n_options,
            judged_by, via, retry, p_before, p_after, detail_json, created_at)
           VALUES (?, ?, ?, ?, 'paper_review', ?, 0, ?, ?, 'exact', 'control', 0, ?, ?, ?, ?)""",
        (
            str(uuid4()), space_id, kp_id, item_ref, verdict, item_type, n_options,
            before, after, dumps(detail_payload), now.isoformat(),
        ),
    )
    conn.execute(
        """INSERT INTO kp_mastery(
            space_id, kp_id, p, status, evidence_count, clean_correct_count, clean_days,
            last_clean_day, objective_clean, inferred, last_evidence_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
           ON CONFLICT(space_id, kp_id) DO UPDATE SET
             p = excluded.p,
             status = excluded.status,
             evidence_count = excluded.evidence_count,
             clean_correct_count = excluded.clean_correct_count,
             clean_days = excluded.clean_days,
             last_clean_day = excluded.last_clean_day,
             objective_clean = excluded.objective_clean,
             inferred = 0,
             last_evidence_at = excluded.last_evidence_at""",
        (
            space_id, kp_id, after, status, count, clean_count, clean_days,
            day if clean else (current["last_clean_day"] if current else None),
            int(objective_clean), now.isoformat(),
        ),
    )
    return True


def _ensure_error_redo_card(
    conn,
    *,
    space_id: str,
    review_id: str,
    review_item_id: str,
    item_no: str,
    stem: str,
    kp_id: str | None,
    item_bank_id: str | None,
    error_category: str | None,
    self_explanation: str | None,
    back_text: str,
    now_iso: str,
) -> bool:
    for row in conn.execute(
        "SELECT source_ref_json FROM review_cards WHERE space_id = ? AND card_subtype = 'error_redo'",
        (space_id,),
    ):
        try:
            ref = json.loads(row["source_ref_json"] or "{}")
        except json.JSONDecodeError:
            ref = {}
        if ref.get("review_item_id") == review_item_id:
            return False

    source_ref = {
        "source": "paper_review",
        "review_id": review_id,
        "review_item_id": review_item_id,
        "item_no": item_no,
        "error_category": error_category,
        "self_explanation": self_explanation,
    }
    card_kind = "item" if item_bank_id else "flashcard"
    conn.execute(
        """INSERT INTO review_cards(
            id, space_id, kp_id, kind, front, back, item_ref, due_at, state,
            card_subtype, source_ref_json, created_at, updated_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending', 'error_redo', ?, ?, ?)""",
        (
            str(uuid4()), space_id, kp_id, card_kind, stem, back_text,
            item_bank_id, now_iso, dumps(source_ref), now_iso, now_iso,
        ),
    )
    return True


async def confirm_paper_review(
    repository: SQLiteRepository,
    gateway: LLMGateway,
    course_id: str,
    review_id: str,
    *,
    items: list[dict[str, Any]],
    today: date | None = None,
) -> dict[str, Any]:
    """Confirm student checklist, enqueue error_redo cards, gate evidence on verified+confirmed, and replan."""
    data = CourseData(repository)
    await asyncio.to_thread(data.course, course_id)
    ctx = await asyncio.to_thread(data.course_weighting_context, course_id)
    track_pack = get_track(ctx["track_id"]) if ctx.get("track_id") else None
    version_gate_enabled = bool(track_pack and track_pack.modules.version_gate is not None)

    now = datetime.now(timezone.utc)
    now_iso = _to_db(now)

    # Pre-check optional re-verification outside SQLite write lock.
    reverified_map: dict[str, dict[str, Any]] = {}
    verifier = ItemVerifier(gateway)
    for update in items:
        if update.get("reverify") and update.get("stem"):
            candidate = {
                "type": update.get("item_type") or "short",
                "stem": update["stem"],
                "options": update.get("options") or {},
                "answer": update.get("answer"),
                "solution": update.get("solution"),
            }
            if version_gate_enabled:
                from app.analysis.version_gate import evaluate_items_rule_versions

                await evaluate_items_rule_versions(
                    [candidate], track_id=ctx["track_id"], gateway=None, subject_id=ctx.get("subject_id"),
                )
            if candidate.get("rule_status", "current") == "current":
                reverified_map[update["item_id"]] = await verifier.verify(candidate)

    evidence_written = 0
    skipped_unverified = 0
    cards_created = 0

    with repository.connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        review = conn.execute(
            "SELECT * FROM paper_reviews WHERE id = ? AND space_id = ?",
            (review_id, course_id),
        ).fetchone()
        if review is None:
            raise ResourceNotFoundError("Paper review not found.")
        existing_items = {
            row["id"]: dict(row)
            for row in conn.execute(
                "SELECT * FROM paper_review_items WHERE review_id = ? AND space_id = ?",
                (review_id, course_id),
            )
        }
        active_kps = {
            row["id"]
            for row in conn.execute(
                "SELECT id FROM knowledge_points WHERE space_id = ? AND status = 'active'",
                (course_id,),
            )
        }

        for update in items:
            item_id = update["item_id"]
            existing = existing_items.get(item_id)
            if existing is None:
                raise ResourceNotFoundError(f"Paper review item not found: {item_id}")

            error_category = update.get("error_category")
            if error_category is not None and error_category not in ERROR_CATEGORIES:
                raise ValueError(f"Invalid error_category: {error_category!r}")

            is_correct = update.get("is_correct")
            if is_correct is None:
                is_correct = None if existing["is_correct"] is None else bool(existing["is_correct"])
            student_confirmed = bool(update.get("student_confirmed", True))
            score = update["score"] if "score" in update and update["score"] is not None else existing["score"]
            earned_score = (
                update["earned_score"]
                if "earned_score" in update and update["earned_score"] is not None
                else existing["earned_score"]
            )
            self_explanation = (
                update["self_explanation"]
                if "self_explanation" in update
                else existing["self_explanation"]
            )
            kp_id = update["kp_id"] if "kp_id" in update and update["kp_id"] is not None else existing["kp_id"]
            if kp_id is not None and kp_id not in active_kps:
                kp_id = None
            stem = update.get("stem") or existing["stem"]

            if is_correct is True:
                final_error_cat = None
            elif "error_category" in update:
                final_error_cat = error_category
            elif update.get("accept_suggested_error_category"):
                final_error_cat = existing["error_category"]
            else:
                final_error_cat = existing["error_category"] if student_confirmed else None

            verifier_status = existing["verifier_status"]
            item_bank_id = existing["item_bank_id"]
            if item_id in reverified_map:
                decision = reverified_map[item_id]
                verifier_status = decision["status"]
                if verifier_status == "verified" and kp_id and not item_bank_id:
                    item_bank_id = str(uuid4())
                    raw_t = _TYPE_NORMALIZE.get(str(update.get("item_type") or "short"), str(update.get("item_type") or "short"))
                    item_type_val = raw_t if raw_t in _VALID_ITEM_TYPES else "short"
                    bank_payload = {
                        "stem": stem,
                        "options": update.get("options") or {},
                        "answer": update.get("answer") or decision.get("solved_answer"),
                        "solution": update.get("solution"),
                    }
                    conn.execute(
                        """INSERT INTO item_bank(
                            id, space_id, kp_id, origin, exam_item_id, purpose, type, difficulty,
                            item_json, verify_status, reserved, created_at)
                           VALUES (?, ?, ?, 'paper_review', NULL, 'practice', ?, 2, ?, 'verified', 0, ?)""",
                        (item_bank_id, course_id, kp_id, item_type_val, dumps(bank_payload), now_iso),
                    )

            conn.execute(
                """UPDATE paper_review_items
                   SET stem = ?, score = ?, earned_score = ?, is_correct = ?,
                       student_confirmed = ?, verifier_status = ?, self_explanation = ?,
                       error_category = ?, kp_id = ?, item_bank_id = ?
                   WHERE id = ? AND review_id = ? AND space_id = ?""",
                (
                    stem, score, earned_score,
                    None if is_correct is None else int(bool(is_correct)),
                    int(student_confirmed), verifier_status, self_explanation,
                    final_error_cat, kp_id, item_bank_id,
                    item_id, review_id, course_id,
                ),
            )

            # Missed confirmed items enter review_cards with card_subtype='error_redo'.
            if student_confirmed and is_correct is False:
                back_text = ""
                if item_bank_id:
                    bank_row = conn.execute(
                        "SELECT item_json FROM item_bank WHERE id = ? AND space_id = ?",
                        (item_bank_id, course_id),
                    ).fetchone()
                    if bank_row:
                        parsed_bank = json.loads(bank_row["item_json"] or "{}")
                        back_text = str(parsed_bank.get("solution") or parsed_bank.get("answer") or "")
                if not back_text:
                    back_text = str(self_explanation or "")
                if _ensure_error_redo_card(
                    conn,
                    space_id=course_id,
                    review_id=review_id,
                    review_item_id=item_id,
                    item_no=existing["item_no"],
                    stem=stem,
                    kp_id=kp_id,
                    item_bank_id=item_bank_id,
                    error_category=final_error_cat,
                    self_explanation=self_explanation,
                    back_text=back_text,
                    now_iso=now_iso,
                ):
                    cards_created += 1

            # STRICT EVIDENCE GATE: ONLY verifier_status == 'verified' AND student_confirmed == 1!
            if student_confirmed and is_correct is not None and kp_id:
                if verifier_status == "verified":
                    item_type_for_ev: ItemType = "short"
                    n_options: int | None = None
                    if item_bank_id:
                        bank_row = conn.execute(
                            "SELECT type, item_json FROM item_bank WHERE id = ? AND space_id = ?",
                            (item_bank_id, course_id),
                        ).fetchone()
                        if bank_row:
                            if bank_row["type"] in _VALID_ITEM_TYPES:
                                item_type_for_ev = cast(ItemType, bank_row["type"])
                            opts = json.loads(bank_row["item_json"] or "{}").get("options") or {}
                            if item_type_for_ev == "choice" and opts:
                                n_options = len(opts)
                    wrote = _record_paper_review_evidence(
                        conn,
                        space_id=course_id,
                        kp_id=kp_id,
                        review_id=review_id,
                        review_item_id=item_id,
                        item_bank_id=item_bank_id,
                        is_correct=bool(is_correct),
                        item_type=item_type_for_ev,
                        n_options=n_options,
                        error_category=final_error_cat,
                        self_explanation=self_explanation,
                        now=now,
                    )
                    if wrote:
                        evidence_written += 1
                else:
                    skipped_unverified += 1

        refreshed = conn.execute(
            "SELECT score, earned_score, student_confirmed FROM paper_review_items WHERE review_id = ? AND space_id = ?",
            (review_id, course_id),
        ).fetchall()
        confirmed_total = sum(int(r["student_confirmed"]) for r in refreshed)
        new_status = (
            "confirmed"
            if refreshed and confirmed_total == len(refreshed)
            else ("partially_confirmed" if confirmed_total > 0 else "pending_confirm")
        )
        scored_rows = [r for r in refreshed if r["score"] is not None]
        earned_rows = [r for r in refreshed if r["earned_score"] is not None]
        new_total = sum(float(r["score"]) for r in scored_rows) if scored_rows else review["total_score"]
        new_earned = sum(float(r["earned_score"]) for r in earned_rows) if earned_rows else review["earned_score"]
        conn.execute(
            """UPDATE paper_reviews SET status = ?, total_score = ?, earned_score = ?, updated_at = ?
               WHERE id = ? AND space_id = ?""",
            (new_status, new_total, new_earned, now_iso, review_id, course_id),
        )

    plan_rebuilt = False
    if evidence_written > 0:
        rebuilt = await rebuild_course_plan(
            repository, gateway, course_id, today=today or date.today(), reason="paper_review",
        )
        plan_rebuilt = rebuilt is not None

    updated = await asyncio.to_thread(get_paper_review, repository, course_id, review_id)
    return {
        "review": updated,
        "evidence_written_count": evidence_written,
        "skipped_unverified_count": skipped_unverified,
        "review_cards_created": cards_created,
        "plan_rebuilt": plan_rebuilt,
    }
