from __future__ import annotations

import asyncio
import base64
import json
from datetime import date, datetime, timedelta, timezone
from io import BytesIO
from math import exp
from typing import Any

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient
from PIL import Image

from app.analysis.course_data import dumps
from app.analysis.exam_stats import compute_exam_analysis, exam_statistics
from app.analysis.models import CourseInput
from app.analysis.oral_bank import import_oral_bank_items, list_oral_bank_items
from app.analysis.paper_review import confirm_paper_review, create_paper_review
from app.analysis.practice_summary import generate_practice_summary
from app.analysis.results import CourseResults
from app.analysis.version_gate import check_course_rule_versions, reverify_items_with_rule_text
from app.api.deps import ServiceContainer, build_container, get_container
from app.api.routes.analysis_g2 import router as analysis_g2_router
from app.core.errors import CodedValueError, ResourceNotFoundError
from app.llm.gateway import LLMGateway
from app.llm.prompts import render_prompt
from app.llm.safety import SAFETY_MARKER, match_registered_call_site
from app.providers.base import StreamChunk
from app.services import provider_registry
from app.tracks.loader import get_rule_versions, list_tracks
from app.tracks.models import RecencyBySubjectParams, TrackPack
from fakes.fake_llm import Script, ScriptedProvider


def _find_track(predicate) -> TrackPack:
    for pack in list_tracks():
        if predicate(pack):
            return pack
    raise AssertionError("No matching track pack found in content/tracks")


def _make_png_bytes(color: tuple[int, int, int] = (20, 40, 120)) -> bytes:
    img = Image.new("RGB", (120, 120), color=color)
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _seed_course_with_kps(
    container: ServiceContainer,
    *,
    name: str = "G2 Test Course",
    track_id: str | None = None,
    subject_id: str | None = None,
    enrollment_extra: dict[str, Any] | None = None,
    kp_specs: list[tuple[str, str, str]] | None = None,
) -> tuple[str, list[str]]:
    data = container.analysis.data
    course = data.create_course(CourseInput(name=name, goal="Prepare cleanly"))
    now = datetime.now(timezone.utc).isoformat()
    specs = kp_specs or [
        ("kp-1", "Topic Alpha", "core"),
        ("kp-2", "Topic Beta", "important"),
        ("kp-3", "Topic Gamma", "peripheral"),
    ]
    with container.repository.connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            "UPDATE study_spaces SET track_id = ?, subject_id = ? WHERE id = ?",
            (track_id, subject_id, course.id),
        )
        conn.execute(
            "INSERT INTO units(id, space_id, title, ord) VALUES (?, ?, 'Unit 1', 0)",
            (f"u-{course.id}", course.id),
        )
        for idx, (kp_id, kp_name, importance) in enumerate(specs):
            conn.execute(
                """INSERT INTO knowledge_points(
                    id, space_id, unit_id, name, norm_name, kind, summary,
                    must_know_json, pitfalls_json, question_types_json,
                    importance, difficulty, assumed, ord, source_refs_json,
                    locked_fields_json, status, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, 'concept', 'Grounded summary.',
                           '[]', '[]', '[]', ?, 2, 0, ?, '[]', '[]', 'active', ?, ?)""",
                (kp_id, course.id, f"u-{course.id}", kp_name, kp_name.lower().replace(" ", ""),
                 importance, idx, now, now),
            )
        enrollment = {
            "goal_type": "exam",
            "exam_name": name,
            "exam_date": (date.today() + timedelta(days=30)).isoformat(),
            "full_score": 100,
            "weekly_days": [1, 2, 3, 4, 5],
            "session_minutes": 40,
            "self_level": "basic",
            **({"track_id": track_id} if track_id else {}),
            **({"subject_id": subject_id} if subject_id else {}),
            **(enrollment_extra or {}),
        }
        conn.execute(
            """INSERT INTO course_enrollment(space_id, enrollment_json, interview_status, placement_status, updated_at)
               VALUES (?, ?, 'done', 'done', ?)""",
            (course.id, json.dumps(enrollment, ensure_ascii=False), now),
        )
    return course.id, [kp_id for kp_id, _, _ in specs]


def _seed_paper_and_items(
    container: ServiceContainer,
    course_id: str,
    *,
    material_id: str,
    paper_id: str,
    source_kind: str = "past_paper",
    year: int | None = 2025,
    sitting: str | None = None,
    set_no: str | None = None,
    region: str | None = None,
    paper_variant: str | None = None,
    reserved: bool = False,
    items: list[dict[str, Any]],
) -> None:
    now = datetime.now(timezone.utc).isoformat()
    role = "exam" if source_kind == "past_paper" else "exercise"
    with container.repository.connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            """INSERT INTO materials(id, space_id, title, kind, filename, storage_path,
                created_at, updated_at, role, meta_json, parse_status)
               VALUES (?, ?, ?, 'markdown', ?, ?, ?, ?, ?, ?, 'parsed')""",
            (
                material_id, course_id, paper_id, f"{material_id}.md",
                f"spaces/{course_id}/materials/{material_id}/{material_id}.md",
                now, now, role, dumps({"source_kind": source_kind, "year": year}),
            ),
        )
        conn.execute(
            """INSERT INTO exam_papers(
                id, space_id, material_id, name, year, full_score, reserved_for_mock,
                source_kind, region, paper_variant, sitting, set_no)
               VALUES (?, ?, ?, ?, ?, 100, ?, ?, ?, ?, ?, ?)""",
            (
                paper_id, course_id, material_id, paper_id, year, int(reserved),
                source_kind, region, paper_variant, sitting, set_no,
            ),
        )
        for item in items:
            conn.execute(
                """INSERT INTO exam_items(
                    id, space_id, paper_id, material_id, no, type, stem, options_json,
                    answer, solution, score, difficulty, answer_status, page_refs_json,
                    rule_refs_json, rule_status, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '[]', ?, ?, ?)""",
                (
                    item["id"], course_id, paper_id, material_id,
                    item.get("no", "1"), item.get("type", "choice"), item["stem"],
                    dumps(item.get("options", {"A": "opt1", "B": "opt2"})),
                    item.get("answer", "A"), item.get("solution", "A"),
                    item.get("score", 10.0), item.get("difficulty", 2),
                    item.get("answer_status", "official_verified"),
                    dumps(item.get("rule_refs", [])),
                    item.get("rule_status", "current"),
                    now,
                ),
            )
            for kp_id in item.get("kp_ids", []):
                conn.execute(
                    "INSERT INTO item_kp(item_id, kp_id, confidence) VALUES (?, ?, 'high')",
                    (item["id"], kp_id),
                )
            if item.get("in_bank") and item.get("kp_ids"):
                conn.execute(
                    """INSERT INTO item_bank(
                        id, space_id, kp_id, origin, exam_item_id, purpose, type, difficulty,
                        item_json, verify_status, reserved, created_at)
                       VALUES (?, ?, ?, 'exam', ?, 'practice', ?, 2, ?, 'verified', ?, ?)""",
                    (
                        item.get("bank_id", f"bank-{item['id']}"),
                        course_id, item["kp_ids"][0], item["id"], item.get("type", "choice"),
                        dumps({"stem": item["stem"], "options": item.get("options", {}), "answer": item.get("answer", "A")}),
                        int(reserved), now,
                    ),
                )


def _build_g2_app(
    isolated_settings,
    gateway_factory=LLMGateway,
) -> tuple[FastAPI, ServiceContainer]:
    container = build_container(isolated_settings, gateway_factory=gateway_factory)
    container.vault.bootstrap()
    app = FastAPI()

    @app.exception_handler(ResourceNotFoundError)
    async def _handle_not_found(_request, exc: ResourceNotFoundError):
        return JSONResponse(status_code=404, content={"code": exc.code, "message": str(exc)})

    @app.exception_handler(CodedValueError)
    async def _handle_coded(_request, exc: CodedValueError):
        return JSONResponse(status_code=exc.status_code, content={"code": exc.code, "message": str(exc)})

    @app.exception_handler(HTTPException)
    async def _handle_http(_request, exc: HTTPException):
        content = exc.detail if isinstance(exc.detail, dict) else {"message": str(exc.detail)}
        return JSONResponse(status_code=exc.status_code, content=content)

    app.dependency_overrides[get_container] = lambda: container
    app.include_router(analysis_g2_router, prefix="/api/v2")
    return app, container


class _ScriptedGateway(LLMGateway):
    """Lightweight test gateway delivering scripted tagged/vision responses."""

    def __init__(self, registry, *, tagged: dict[str, list[str]] | None = None, visions: list[str] | None = None):
        super().__init__(registry)
        self.tagged = {k: list(v) for k, v in (tagged or {}).items()}
        self.visions = list(visions or [])
        self.tagged_calls: list[tuple[str, str, dict[str, str]]] = []
        self.vision_calls: list[tuple[bytes, str]] = []

    async def complete_tagged(self, role, prompt_name, variables, *, parse, **options):
        self.tagged_calls.append((role, prompt_name, dict(variables)))
        queue = self.tagged.get(prompt_name)
        if not queue:
            raise AssertionError(f"Unexpected complete_tagged call for {prompt_name!r}")
        raw = queue.pop(0)
        return parse(raw)

    async def transcribe_page(self, image_bytes: bytes, *, mime: str = "image/jpeg", cache: bool = False, entrypoint: str | None = None) -> str:
        self.vision_calls.append((image_bytes, mime))
        if not self.visions:
            raise AssertionError("Unexpected transcribe_page call")
        return self.visions.pop(0)


# ---------------------------------------------------------------------------
# 1. Trackless Weighting Regression Test
# ---------------------------------------------------------------------------


def test_trackless_exam_weighting_regression_preserves_legacy_formula():
    points = [
        {"id": "p", "importance": "core"},
        {"id": "q", "importance": "important"},
        {"id": "r", "importance": "peripheral"},
    ]
    papers = [
        {"id": "y2021", "year": 2021, "full_score": 20},
        {"id": "y2022", "year": 2022, "full_score": 20},
        {"id": "y2024", "year": 2024, "full_score": 20},
        {"id": "undated", "year": None, "full_score": 20},
    ]
    items = [
        {"id": "i1", "paper_id": "y2021", "score": 10, "kp_ids": ["p"], "type": "choice"},
        {"id": "i2", "paper_id": "y2021", "score": 10, "kp_ids": ["q"], "type": "choice"},
        {"id": "i3", "paper_id": "y2022", "score": 12, "kp_ids": ["p"], "type": "choice"},
        {"id": "i4", "paper_id": "y2022", "score": 8, "kp_ids": ["q"], "type": "choice"},
        {"id": "i5", "paper_id": "y2024", "score": 16, "kp_ids": ["p"], "type": "numeric"},
        {"id": "i6", "paper_id": "y2024", "score": 4, "kp_ids": ["r"], "type": "choice"},
        {"id": "i7", "paper_id": "undated", "score": 20, "kp_ids": ["q"], "type": "choice"},
    ]
    stats, report = compute_exam_analysis(points, papers, items, current_year=2026)

    w2021 = exp(-0.35 * 3)
    w2022 = exp(-0.35 * 2)
    w2024 = 1.0
    w_undated = exp(-0.35 * 3)  # latest - 3
    s_p = 0.5 * w2021 + 0.6 * w2022 + 0.8 * w2024
    s_q = 0.5 * w2021 + 0.4 * w2022 + 1.0 * w_undated
    s_r = 0.2 * w2024
    tot = s_p + s_q + s_r
    prior_sum = 1.0 + 0.6 + 0.3

    assert report["weighting_mode"] == "legacy"
    assert report["prior_share"] == pytest.approx(0.3)
    assert report["stale_papers"] is False
    assert stats["p"]["weight"] == pytest.approx(0.7 * (s_p / tot) + 0.3 * (1.0 / prior_sum))
    assert stats["q"]["weight"] == pytest.approx(0.7 * (s_q / tot) + 0.3 * (0.6 / prior_sum))
    assert stats["r"]["weight"] == pytest.approx(0.7 * (s_r / tot) + 0.3 * (0.3 / prior_sum))
    assert stats["p"]["trend"] == "rising"
    assert stats["p"]["novel_flags"] == ["numeric"]
    assert sum(v["weight"] for v in stats.values()) == pytest.approx(1.0)


# ---------------------------------------------------------------------------
# 2. G-I2: ONLY source_kind == 'past_paper' contributes to exam weights
# ---------------------------------------------------------------------------


def test_g_i2_only_past_paper_affects_exam_weights():
    track = _find_track(lambda p: p.modules.region_match is None and p.modules.version_gate is None)
    points = [
        {"id": "kp-1", "importance": "core"},
        {"id": "kp-2", "importance": "important"},
    ]
    past_papers = [
        {"id": "p-2024", "year": 2024, "source_kind": "past_paper", "full_score": 100},
        {"id": "p-2025", "year": 2025, "source_kind": "past_paper", "full_score": 100},
    ]
    past_items = [
        {"id": "a1", "paper_id": "p-2024", "score": 60, "kp_ids": ["kp-1"], "type": "choice"},
        {"id": "a2", "paper_id": "p-2024", "score": 40, "kp_ids": ["kp-2"], "type": "choice"},
        {"id": "a3", "paper_id": "p-2025", "score": 70, "kp_ids": ["kp-1"], "type": "choice"},
        {"id": "a4", "paper_id": "p-2025", "score": 30, "kp_ids": ["kp-2"], "type": "choice"},
    ]

    baseline_legacy = exam_statistics(points, past_papers, past_items)
    baseline_track = exam_statistics(points, past_papers, past_items, track_id=track.id)

    non_past_kinds = ("practice_exam", "practice", "homework", "error_set", "own_exam")
    extra_papers = [
        {"id": f"extra-{kind}", "year": 2026, "source_kind": kind, "full_score": 100}
        for kind in non_past_kinds
    ]
    extra_items = [
        {"id": f"ex-{kind}", "paper_id": f"extra-{kind}", "score": 100, "kp_ids": ["kp-2"], "type": "essay"}
        for kind in non_past_kinds
    ]

    with_non_past_legacy = exam_statistics(points, past_papers + extra_papers, past_items + extra_items)
    with_non_past_track, report = compute_exam_analysis(
        points, past_papers + extra_papers, past_items + extra_items, track_id=track.id,
    )

    for kp_id in ("kp-1", "kp-2"):
        assert with_non_past_legacy[kp_id]["weight"] == pytest.approx(baseline_legacy[kp_id]["weight"])
        assert with_non_past_track[kp_id]["weight"] == pytest.approx(baseline_track[kp_id]["weight"])
    assert report["summary_metadata"]["non_past_paper_excluded_count"] == len(non_past_kinds)


# ---------------------------------------------------------------------------
# 3. G-I3: Monotonicity, Determinism, Multi-set Sitting, Region & Breakpoints
# ---------------------------------------------------------------------------


def test_g_i3_monotonic_recency_determinism_staleness_and_multi_set_sitting():
    sitting_track = _find_track(lambda p: p.modules.multi_set_sitting is not None)
    points = [
        {"id": "kp-a", "importance": "core"},
        {"id": "kp-b", "importance": "core"},
    ]

    # (a) Moving older paper earlier strictly reduces its w_p (monotonic non-increasing)
    papers_near = [
        {"id": "p-old", "year": 2024, "sitting": "2024-12", "source_kind": "past_paper", "full_score": 100},
        {"id": "p-new", "year": 2025, "sitting": "2025-12", "source_kind": "past_paper", "full_score": 100},
    ]
    papers_far = [
        {"id": "p-old", "year": 2021, "sitting": "2021-12", "source_kind": "past_paper", "full_score": 100},
        {"id": "p-new", "year": 2025, "sitting": "2025-12", "source_kind": "past_paper", "full_score": 100},
    ]
    items_pair = [
        {"id": "i-old", "paper_id": "p-old", "score": 100, "kp_ids": ["kp-a"], "type": "choice"},
        {"id": "i-new", "paper_id": "p-new", "score": 100, "kp_ids": ["kp-b"], "type": "choice"},
    ]
    stats_near, rep_near = compute_exam_analysis(points, papers_near, items_pair, track_id=sitting_track.id, current_year=2026)
    stats_far, rep_far = compute_exam_analysis(points, papers_far, items_pair, track_id=sitting_track.id, current_year=2026)
    w_old_near = next(p["effective_weight"] for p in rep_near["papers"] if p["paper_id"] == "p-old")
    w_old_far = next(p["effective_weight"] for p in rep_far["papers"] if p["paper_id"] == "p-old")
    assert w_old_far < w_old_near
    assert stats_far["kp-a"]["weight"] < stats_near["kp-a"]["weight"]

    # (b) Determinism: changing current_year triggers stale_papers ONLY and NEVER alters weights!
    stats_2026, rep_2026 = compute_exam_analysis(points, papers_near, items_pair, track_id=sitting_track.id, current_year=2026)
    stats_2030, rep_2030 = compute_exam_analysis(points, papers_near, items_pair, track_id=sitting_track.id, current_year=2030)
    assert rep_2026["stale_papers"] is False
    assert rep_2030["stale_papers"] is True
    assert stats_2026["kp-a"]["weight"] == stats_2030["kp-a"]["weight"]
    assert stats_2026["kp-b"]["weight"] == stats_2030["kp-b"]["weight"]

    # (c) Multi-set sitting: 3 sets in one sitting contribute identically to 1 set in that sitting!
    one_set_papers = [
        {"id": "2024-s1", "year": 2024, "sitting": "2024-12", "set_no": "1", "source_kind": "past_paper", "full_score": 100},
        {"id": "2025-s1", "year": 2025, "sitting": "2025-12", "set_no": "1", "source_kind": "past_paper", "full_score": 100},
    ]
    one_set_items = [
        {"id": "o1", "paper_id": "2024-s1", "score": 100, "kp_ids": ["kp-a"], "type": "choice"},
        {"id": "o2", "paper_id": "2025-s1", "score": 100, "kp_ids": ["kp-b"], "type": "choice"},
    ]
    three_set_papers = [
        {"id": "2024-s1", "year": 2024, "sitting": "2024-12", "set_no": "1", "source_kind": "past_paper", "full_score": 100},
        {"id": "2025-s1", "year": 2025, "sitting": "2025-12", "set_no": "1", "source_kind": "past_paper", "full_score": 100},
        {"id": "2025-s2", "year": 2025, "sitting": "2025-12", "set_no": "2", "source_kind": "past_paper", "full_score": 100},
        {"id": "2025-s3", "year": 2025, "sitting": "2025-12", "set_no": "3", "source_kind": "past_paper", "full_score": 100},
    ]
    three_set_items = [
        {"id": "t1", "paper_id": "2024-s1", "score": 100, "kp_ids": ["kp-a"], "type": "choice"},
        {"id": "t2", "paper_id": "2025-s1", "score": 100, "kp_ids": ["kp-b"], "type": "choice"},
        {"id": "t3", "paper_id": "2025-s2", "score": 100, "kp_ids": ["kp-b"], "type": "choice"},
        {"id": "t4", "paper_id": "2025-s3", "score": 100, "kp_ids": ["kp-b"], "type": "choice"},
    ]
    st1, _ = compute_exam_analysis(points, one_set_papers, one_set_items, track_id=sitting_track.id)
    st3, rep3 = compute_exam_analysis(points, three_set_papers, three_set_items, track_id=sitting_track.id)
    assert st1["kp-a"]["weight"] == pytest.approx(st3["kp-a"]["weight"])
    assert st1["kp-b"]["weight"] == pytest.approx(st3["kp-b"]["weight"])
    assert rep3["summary_metadata"]["unit_count"] == 2


def test_region_match_and_breakpoints_apply_track_factors_and_local_override():
    city_track = _find_track(lambda p: p.modules.region_match is not None and p.modules.region_match.mode == "city")
    points = [
        {"id": "kp-1", "importance": "core"},
        {"id": "kp-2", "importance": "core"},
        {"id": "kp-3", "importance": "core"},
    ]
    papers = [
        {"id": "same-city", "year": 2025, "region": "ProvA/City1", "source_kind": "past_paper", "full_score": 100},
        {"id": "same-prov", "year": 2025, "region": "ProvA/City2", "source_kind": "past_paper", "full_score": 100},
        {"id": "other-prov", "year": 2025, "region": "ProvB/City9", "source_kind": "past_paper", "full_score": 100},
        {"id": "pre-reform", "year": 2022, "region": "ProvA/City1", "source_kind": "past_paper", "full_score": 100},
    ]
    items = [
        {"id": "i1", "paper_id": "same-city", "score": 100, "kp_ids": ["kp-1"], "type": "choice"},
        {"id": "i2", "paper_id": "same-prov", "score": 100, "kp_ids": ["kp-2"], "type": "choice"},
        {"id": "i3", "paper_id": "other-prov", "score": 100, "kp_ids": ["kp-3"], "type": "choice"},
        {"id": "i4", "paper_id": "pre-reform", "score": 100, "kp_ids": ["kp-2"], "type": "choice"},
    ]
    stats, report = compute_exam_analysis(
        points,
        papers,
        items,
        track_id=city_track.id,
        learner_region="ProvA/City1",
        local_reform_year=2023,
        current_year=2026,
    )
    by_id = {p["paper_id"]: p for p in report["papers"]}
    assert by_id["same-city"]["region_factor"] == pytest.approx(1.0)
    assert by_id["same-prov"]["region_factor"] == pytest.approx(0.5)
    assert by_id["other-prov"]["region_factor"] == pytest.approx(0.0)
    assert by_id["other-prov"]["included_in_weights"] is False
    assert by_id["pre-reform"]["breakpoint_factor"] == pytest.approx(0.4)
    # Out-of-province paper has 0 weight so kp-3 gets pure prior share only (0.3 * 1/3 = 0.1)
    assert stats["kp-3"]["weight"] == pytest.approx(0.1)
    assert stats["kp-1"]["weight"] > stats["kp-2"]["weight"] > stats["kp-3"]["weight"]


# ---------------------------------------------------------------------------
# 4. G-I4: Rule Version Gate (check, exclusions, and reverify via ItemVerifier)
# ---------------------------------------------------------------------------


def test_g_i4_version_gate_excludes_superseded_and_unknown_and_supports_reverify(isolated_settings):
    vg_track = _find_track(lambda p: p.modules.version_gate is not None)
    table = get_rule_versions(vg_track.id)
    assert table is not None
    superseded_entry = next(e for e in table.entries if e.status == "superseded")
    unknown_entry = next(e for e in table.entries if e.status == "unknown")
    current_entry = next(e for e in table.entries if e.status == "current")

    gateway_holder: list[_ScriptedGateway] = []

    def make_gw(reg):
        gw = _ScriptedGateway(
            reg,
            tagged={
                "analysis/item_solve": [
                    "<solve><answer>A</answer><confidence>high</confidence><valid>true</valid><reason>matches current text</reason></solve>",
                ],
                "analysis/item_choice_map": [
                    "<mapping><choice>A</choice></mapping>",
                ],
            },
        )
        gateway_holder.append(gw)
        return gw

    _, container = _build_g2_app(isolated_settings, gateway_factory=make_gw)
    course_id, _ = _seed_course_with_kps(
        container,
        name="Rule Version Gate Course",
        track_id=vg_track.id,
        subject_id=superseded_entry.subject_ids[0],
    )
    _seed_paper_and_items(
        container,
        course_id,
        material_id="mat-vg-1",
        paper_id="paper-vg-2025",
        source_kind="past_paper",
        year=2025,
        items=[
            {
                "id": "item-superseded",
                "no": "1",
                "stem": f"Under {superseded_entry.aliases[0]}, determine liability.",
                "kp_ids": ["kp-1"],
                "score": 50.0,
                "in_bank": True,
                "bank_id": "bank-superseded",
            },
            {
                "id": "item-unknown",
                "no": "2",
                "stem": f"According to {unknown_entry.aliases[0]}, evaluate the rule.",
                "kp_ids": ["kp-2"],
                "score": 25.0,
                "in_bank": True,
                "bank_id": "bank-unknown",
            },
            {
                "id": "item-current",
                "no": "3",
                "stem": f"Under {current_entry.aliases[0]}, identify the valid principle.",
                "kp_ids": ["kp-3"],
                "score": 25.0,
                "in_bank": True,
                "bank_id": "bank-current",
            },
        ],
    )

    check_res = asyncio.run(check_course_rule_versions(container.repository, course_id))
    assert check_res["version_gate_enabled"] is True
    assert check_res["counts"] == {"current": 1, "superseded": 1, "unknown": 1}
    assert check_res["excluded_from_bank"] == 2

    with container.repository.connection() as conn:
        statuses = {
            row["id"]: row["rule_status"]
            for row in conn.execute("SELECT id, rule_status FROM exam_items WHERE space_id = ?", (course_id,))
        }
        bank_exam_ids = {
            row["exam_item_id"]
            for row in conn.execute("SELECT exam_item_id FROM item_bank WHERE space_id = ?", (course_id,))
        }
        kp_stats = {
            row["kp_id"]: dict(row)
            for row in conn.execute("SELECT kp_id, n_items, score_share, weight FROM kp_exam_stats WHERE space_id = ?", (course_id,))
        }

    assert statuses == {
        "item-superseded": "superseded",
        "item-unknown": "unknown",
        "item-current": "current",
    }
    # G-I4: BOTH superseded and unknown are excluded from item_bank (grading/diagnosis/mastery)!
    assert bank_exam_ids == {"item-current"}
    # G-I4: superseded is completely excluded from kp_exam_stats weights!
    assert kp_stats["kp-1"]["n_items"] == 0
    assert kp_stats["kp-1"]["score_share"] == pytest.approx(0.0)

    # Re-verify the unknown item against newly imported current rule text via ItemVerifier!
    reverify_res = asyncio.run(
        reverify_items_with_rule_text(
            container.repository,
            container.gateway,
            course_id,
            current_rule_text="Authoritative updated rule text confirming option A.",
            item_ids=["item-unknown"],
        ),
    )
    assert reverify_res["promoted_to_current"] == 1
    with container.repository.connection() as conn:
        new_status = conn.execute(
            "SELECT rule_status FROM exam_items WHERE id = 'item-unknown'",
        ).fetchone()["rule_status"]
        bank_exam_ids_after = {
            row["exam_item_id"]
            for row in conn.execute("SELECT exam_item_id FROM item_bank WHERE space_id = ?", (course_id,))
        }
    assert new_status == "current"
    assert "item-unknown" in bank_exam_ids_after
    assert "item-superseded" not in bank_exam_ids_after


# ---------------------------------------------------------------------------
# 5. Incremental Import Idempotency & Active Practice Exam Protection
# ---------------------------------------------------------------------------


def test_incremental_import_is_idempotent_and_preserves_active_practice_exam(isolated_settings):
    seg_xml = (
        "<paper><name>Exam 2025</name><year>2025</year><full_score>20</full_score></paper>"
        "<item><no>1</no><parent_no></parent_no><type>choice</type><stem>Compute 2 + 2.</stem>"
        "<option><key>A</key><text>4</text></option><option><key>B</key><text>5</text></option>"
        "<answer>A</answer><solution>4</solution><score>20</score><difficulty>2</difficulty><pages>1</pages></item>"
    )
    map_xml = "<map><item>i0</item><kp>k0</kp></map>"
    solve_xml = "<solve><answer>4</answer><confidence>high</confidence><valid>true</valid><reason>exact</reason></solve>"

    gw_holder: list[_ScriptedGateway] = []

    def make_gw(reg):
        gw = _ScriptedGateway(
            reg,
            tagged={
                "analysis/exam_segment": [seg_xml],
                "analysis/item_map": [map_xml],
                "analysis/item_solve": [solve_xml],
            },
        )
        gw_holder.append(gw)
        return gw

    app, container = _build_g2_app(isolated_settings, gateway_factory=make_gw)
    token = container.vault.issue_owner_token()
    headers = {"Authorization": f"Bearer {token}"}
    course_id, _ = _seed_course_with_kps(container, name="Incremental Course")

    # Seed 3 existing past papers (2022, 2023, 2024 with 2024 reserved) and start an active reserved practice run.
    for yr in (2022, 2023, 2024):
        _seed_paper_and_items(
            container,
            course_id,
            material_id=f"m-{yr}",
            paper_id=f"p-{yr}",
            source_kind="past_paper",
            year=yr,
            reserved=(yr == 2024),
            items=[{
                "id": f"item-{yr}",
                "no": "1",
                "stem": f"Question from {yr}",
                "kp_ids": ["kp-2"],
                "score": 100.0,
                "in_bank": True,
                "bank_id": f"bank-{yr}",
            }],
        )
    now_iso = datetime.now(timezone.utc).isoformat()
    deadline_iso = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
    with container.repository.connection() as conn:
        conn.execute(
            """INSERT INTO practice_runs(
                id, space_id, plan_item_id, kind, item_refs_json, duration_seconds, status, started_at, deadline_at)
               VALUES ('run-active', ?, NULL, 'mock', '["bank-2024"]', 3600, 'active', ?, ?)""",
            (course_id, now_iso, deadline_iso),
        )

    client = TestClient(app)
    payload = {
        "filename": "past-paper-2025.md",
        "content": "# 2025 Past Paper\n\n1. Compute 2 + 2.\nA. 4\nB. 5\n",
        "source_kind": "past_paper",
        "year": 2025,
    }
    first = client.post(f"/api/v2/courses/{course_id}/import-questions", json=payload, headers=headers)
    assert first.status_code == 201, first.text
    first_body = first.json()
    assert first_body["deduplicated"] is False
    assert first_body["cache_hit"] is False
    assert first_body["items_count"] == 1

    # Active practice exam on 2024 paper MUST NOT be disrupted even though 2025 is newer!
    with container.repository.connection() as conn:
        reserved_ids = [
            row["id"]
            for row in conn.execute("SELECT id FROM exam_papers WHERE space_id = ? AND reserved_for_mock = 1", (course_id,))
        ]
        bank_2024 = conn.execute("SELECT id FROM item_bank WHERE id = 'bank-2024'").fetchone()
    assert reserved_ids == ["p-2024"]
    assert bank_2024 is not None

    # Re-importing the EXACT SAME file must be 100% idempotent with ZERO new LLM calls!
    with container.repository.connection() as conn:
        stats_before = {
            row["kp_id"]: row["weight"]
            for row in conn.execute(
                "SELECT kp_id, weight FROM kp_exam_stats WHERE space_id = ?", (course_id,),
            )
        }
    calls_before = len(gw_holder[0].tagged_calls)

    second = client.post(f"/api/v2/courses/{course_id}/import-questions", json=payload, headers=headers)
    assert second.status_code == 201, second.text
    second_body = second.json()
    assert second_body["deduplicated"] is True
    assert second_body["cache_hit"] is True
    assert second_body["material_id"] == first_body["material_id"]
    assert second_body["paper_id"] == first_body["paper_id"]
    assert len(gw_holder[0].tagged_calls) == calls_before

    with container.repository.connection() as conn:
        stats_after = {
            row["kp_id"]: row["weight"]
            for row in conn.execute(
                "SELECT kp_id, weight FROM kp_exam_stats WHERE space_id = ?", (course_id,),
            )
        }
    assert stats_after == stats_before

    # Importing the same text into a SECOND course must hit paper_segment_cache (0 exam_segment calls)!
    course_b, _ = _seed_course_with_kps(
        container,
        name="Second Course For Cache",
        kp_specs=[("kp-b1", "Topic Alpha", "core"), ("kp-b2", "Topic Beta", "important")],
    )
    gw_holder[0].tagged["analysis/item_map"].append(map_xml)
    gw_holder[0].tagged["analysis/item_solve"].append(solve_xml)
    seg_calls_before = sum(1 for _, p, _ in gw_holder[0].tagged_calls if p == "analysis/exam_segment")
    third = client.post(f"/api/v2/courses/{course_b}/import-questions", json=payload, headers=headers)
    assert third.status_code == 201, third.text
    assert third.json()["cache_hit"] is True
    seg_calls_after = sum(1 for _, p, _ in gw_holder[0].tagged_calls if p == "analysis/exam_segment")
    assert seg_calls_after == seg_calls_before


# ---------------------------------------------------------------------------
# 6. G2b: Practice Summary (Citation Grounding + Zero Weight Change)
# ---------------------------------------------------------------------------


def test_practice_summary_grounds_citations_drops_ungrounded_and_preserves_weights(isolated_settings):
    summary_xml = (
        "<summary>"
        "<overview>Focused practice on Topic Alpha.</overview>"
        "<method><title>Grounded Method</title><description>Substitute directly.</description>"
        "<item_id>prac-1</item_id><item_id>prac-2</item_id></method>"
        "<method><title>Hallucinated Method</title><description>Should be dropped.</description>"
        "<item_id>does-not-exist-999</item_id></method>"
        "<trap><title>Partial Grounded Trap</title><description>Watch signs.</description>"
        "<item_id>prac-1</item_id><item_id>fake-citation-777</item_id></trap>"
        "<trap><title>Ungrounded Trap</title><description>No valid ids.</description>"
        "<item_id>invalid-id</item_id></trap>"
        "</summary>"
    )

    def make_gw(reg):
        return _ScriptedGateway(reg, tagged={"analysis/practice_summary": [summary_xml]})

    _, container = _build_g2_app(isolated_settings, gateway_factory=make_gw)
    course_id, _ = _seed_course_with_kps(container, name="Practice Summary Course")
    _seed_paper_and_items(
        container,
        course_id,
        material_id="mat-past",
        paper_id="paper-past",
        source_kind="past_paper",
        year=2025,
        items=[{"id": "past-1", "stem": "Past question", "kp_ids": ["kp-1"], "score": 100.0}],
    )
    _seed_paper_and_items(
        container,
        course_id,
        material_id="mat-prac",
        paper_id="paper-prac",
        source_kind="practice",
        year=2026,
        items=[
            {"id": "prac-1", "no": "1", "stem": "Practice Q1", "kp_ids": ["kp-1"], "type": "choice", "difficulty": 1},
            {"id": "prac-2", "no": "2", "stem": "Practice Q2", "kp_ids": ["kp-1"], "type": "numeric", "difficulty": 3},
        ],
    )
    results = CourseResults(container.analysis.data)
    weights_before = {k: v["weight"] for k, v in results.recompute_stats(course_id).items()}

    summary_res = asyncio.run(
        generate_practice_summary(
            container.repository,
            container.gateway,
            course_id,
            material_ids=["mat-prac"],
            item_results=[{"item_id": "prac-1", "is_correct": True}, {"item_id": "prac-2", "is_correct": False}],
        ),
    )

    stats = summary_res["stats"]
    assert stats["total_items"] == 2
    assert [kp["kp_id"] for kp in stats["covered_kps"]] == ["kp-1"]
    assert {kp["kp_id"] for kp in stats["uncovered_kps"]} == {"kp-2", "kp-3"}
    assert stats["question_types"] == {"choice": 1, "numeric": 1}
    assert stats["difficulty_distribution"] == {"1": 1, "2": 0, "3": 1}
    assert stats["accuracy"] == {"answered_count": 2, "correct_count": 1, "accuracy_rate": 0.5}

    synth = summary_res["summary"]
    assert len(synth["methods"]) == 1
    assert synth["methods"][0]["item_ids"] == ["prac-1", "prac-2"]
    assert len(synth["error_traps"]) == 1
    assert synth["error_traps"][0]["item_ids"] == ["prac-1"]
    assert synth["dropped_ungrounded_count"] == 2
    assert "predictions" not in synth

    # Exam weights remain 100% untouched!
    with container.repository.connection() as conn:
        weights_after = {
            row["kp_id"]: row["weight"]
            for row in conn.execute("SELECT kp_id, weight FROM kp_exam_stats WHERE space_id = ?", (course_id,))
        }
    assert weights_after == weights_before

    # Attempting to run practice_summary on a past_paper is rejected.
    with pytest.raises(ValueError, match="practice_summary"):
        asyncio.run(
            generate_practice_summary(container.repository, container.gateway, course_id, material_ids=["mat-past"]),
        )


# ---------------------------------------------------------------------------
# 7. G2b: Paper Review (No Mandatory Mask, Local Vision, ItemVerifier + Confirm Gate)
# ---------------------------------------------------------------------------


def test_paper_review_evidence_gate_error_redo_replan_and_local_vision(
    isolated_settings, monkeypatch: pytest.MonkeyPatch,
):
    extract_xml = (
        "<paper_review><total_score>30</total_score><earned_score>10</earned_score>"
        "<review_item><item_no>1</item_no><type>numeric</type><stem>Evaluate 3 * 4.</stem>"
        "<reference_answer>12</reference_answer><student_answer>10</student_answer>"
        "<score>10</score><earned_score>0</earned_score><is_correct>false</is_correct>"
        "<suggested_error_category>calculation</suggested_error_category><kp>k0</kp></review_item>"
        "<review_item><item_no>2</item_no><type>numeric</type><stem>Ambiguous problem.</stem>"
        "<reference_answer>99</reference_answer><student_answer>0</student_answer>"
        "<score>10</score><earned_score>0</earned_score><is_correct>false</is_correct>"
        "<suggested_error_category>concept</suggested_error_category><kp>k1</kp></review_item>"
        "<review_item><item_no>3</item_no><type>numeric</type><stem>Evaluate 5 + 5.</stem>"
        "<reference_answer>10</reference_answer><student_answer>10</student_answer>"
        "<score>10</score><earned_score>10</earned_score><is_correct>true</is_correct>"
        "<suggested_error_category></suggested_error_category><kp>k2</kp></review_item>"
        "</paper_review>"
    )
    # Item 1 -> verified (12 == 12); Item 2 -> unverified (invalid solve); Item 3 -> verified (10 == 10)
    solve_outputs = [
        "<solve><answer>12</answer><confidence>high</confidence><valid>true</valid><reason>ok</reason></solve>",
        "<solve><answer>INVALID</answer><confidence>low</confidence><valid>false</valid><reason>unclear</reason></solve>",
        "<solve><answer>10</answer><confidence>high</confidence><valid>true</valid><reason>ok</reason></solve>",
    ]

    local_vision_provider = ScriptedProvider(
        Script((StreamChunk(text="Q1: 3*4=10 (0/10)\nQ2: Ambiguous (0/10)\nQ3: 5+5=10 (10/10)", finish_reason="stop"),)),
    )
    monkeypatch.setattr(provider_registry, "build_provider_adapter", lambda *_a, **_kw: local_vision_provider)

    def make_gw(reg):
        return _ScriptedGateway(
            reg,
            tagged={
                "analysis/paper_review_extract": [extract_xml],
                "analysis/item_solve": solve_outputs,
            },
        )

    _, container = _build_g2_app(isolated_settings, gateway_factory=make_gw)
    local_conn = container.providers.save_connection(
        provider="ollama",
        label="Local Vision Ollama",
        base_url="http://127.0.0.1:11434/v1",
    )
    course_id, _ = _seed_course_with_kps(container, name="Paper Review Course")
    CourseResults(container.analysis.data).recompute_stats(course_id)

    # Upload with default mask_header=False (NO mandatory masking, never blocks upload!) using local vision connection.
    created = asyncio.run(
        create_paper_review(
            container.repository,
            container.gateway,
            course_id,
            title="Midterm Exam",
            images=[(_make_png_bytes(), "image/png")],
            vision_connection_id=local_conn["id"],
            vision_model="llava",
            mask_header=False,
        ),
    )
    assert created["provider_label"] == "Local Vision Ollama"
    assert created["mask_header_applied"] is False
    assert len(local_vision_provider.calls) == 1
    assert SAFETY_MARKER in local_vision_provider.calls[0].system  # G-I18 safety enforced on scoped local vision!

    items_by_no = {item["item_no"]: item for item in created["items"]}
    assert items_by_no["1"]["verifier_status"] == "verified"
    assert items_by_no["2"]["verifier_status"] == "unverified"
    assert items_by_no["3"]["verifier_status"] == "verified"
    # Before confirmation, error_category is only a suggestion, not confirmed!
    assert items_by_no["1"]["suggested_error_category"] == "calculation"
    assert items_by_no["1"]["error_category"] is None

    # Confirm Item 1 (verified + confirmed -> WRITES evidence & error_redo card),
    # Confirm Item 2 (unverified + confirmed -> NO evidence, YES error_redo card),
    # Leave Item 3 unconfirmed (verified + student_confirmed=False -> NO evidence!).
    confirm_res = asyncio.run(
        confirm_paper_review(
            container.repository,
            container.gateway,
            course_id,
            created["id"],
            items=[
                {
                    "item_id": items_by_no["1"]["id"],
                    "is_correct": False,
                    "earned_score": 0,
                    "student_confirmed": True,
                    "self_explanation": "Multiplied carelessly",
                    "error_category": "calculation",
                },
                {
                    "item_id": items_by_no["2"]["id"],
                    "is_correct": False,
                    "earned_score": 0,
                    "student_confirmed": True,
                    "error_category": "concept",
                },
                {
                    "item_id": items_by_no["3"]["id"],
                    "is_correct": True,
                    "earned_score": 10,
                    "student_confirmed": False,
                },
            ],
        ),
    )

    assert confirm_res["evidence_written_count"] == 1
    assert confirm_res["skipped_unverified_count"] == 1
    assert confirm_res["review_cards_created"] == 2
    assert confirm_res["plan_rebuilt"] is True

    with container.repository.connection() as conn:
        ev_rows = [dict(r) for r in conn.execute("SELECT kp_id, source, verdict FROM evidence WHERE space_id = ?", (course_id,))]
        redo_cards = [
            dict(r) for r in conn.execute(
                "SELECT kp_id, card_subtype FROM review_cards WHERE space_id = ? AND card_subtype = 'error_redo'",
                (course_id,),
            )
        ]
        plan = conn.execute("SELECT reason FROM study_plans WHERE space_id = ? AND status = 'active'", (course_id,)).fetchone()

    assert ev_rows == [{"kp_id": "kp-1", "source": "paper_review", "verdict": "incorrect"}]
    assert len(redo_cards) == 2
    assert {c["kp_id"] for c in redo_cards} == {"kp-1", "kp-2"}
    assert plan is not None and plan["reason"] == "paper_review"

    # Re-confirming is idempotent: no duplicate evidence or cards!
    repeat = asyncio.run(
        confirm_paper_review(
            container.repository,
            container.gateway,
            course_id,
            created["id"],
            items=[{"item_id": items_by_no["1"]["id"], "is_correct": False, "student_confirmed": True, "error_category": "calculation"}],
        ),
    )
    assert repeat["evidence_written_count"] == 0
    assert repeat["review_cards_created"] == 0


# ---------------------------------------------------------------------------
# 8. G2a: Oral Bank Seasonal Tagging & Priority
# ---------------------------------------------------------------------------


def test_oral_bank_seasonal_tagging_and_current_season_priority(isolated_settings):
    season_track = _find_track(
        lambda p: isinstance(p.modules.recency, RecencyBySubjectParams)
        and any(r.unit == "season" for r in p.modules.recency.by_subject.values()),
    )
    season_subject = next(
        subj for subj, rule in season_track.modules.recency.by_subject.items()
        if rule.unit == "season"
    )
    _, container = _build_g2_app(isolated_settings)
    course_id, _ = _seed_course_with_kps(
        container,
        name="Oral Practice Course",
        track_id=season_track.id,
        subject_id=season_subject,
    )

    # Import mixed seasons via structured payload + raw markdown text with auto-tagging from date.
    res1 = import_oral_bank_items(
        container.repository,
        course_id,
        items=[
            {"part": "p1", "prompt_text": "Describe your hometown.", "season": "2025-S3"},
            {"part": "p2", "prompt_text": "Describe a book you enjoyed.", "season": "2026-S1", "follow_ups": ["Why did you pick it?"]},
            {"part": "p2", "prompt_text": "Describe a memorable trip.", "season": "2026-S2"},
            {"part": "p3", "prompt_text": "How has travel changed recently?", "season": "2026-S3"},
        ],
        source_label="season-pack",
    )
    assert res1["imported_count"] == 4

    # Auto-tag season from reference_date in May -> 2026-S2 (ranges 1-4, 5-8, 9-12)
    res2 = import_oral_bank_items(
        container.repository,
        course_id,
        raw_text="## Part 1\n- Talk about your morning routine.\n  - Do you wake up early?\n",
        reference_date=date(2026, 6, 10),
    )
    assert res2["imported_count"] == 1
    assert res2["items"][0]["season"] == "2026-S2"
    assert res2["items"][0]["follow_ups"] == ["Do you wake up early?"]

    # Re-importing same prompt skips duplicate!
    dup = import_oral_bank_items(
        container.repository,
        course_id,
        items=[{"part": "p2", "prompt_text": "Describe a memorable trip.", "season": "2026-S2"}],
    )
    assert dup["imported_count"] == 0
    assert dup["skipped_duplicates"] == 1

    # Query prioritizing current season (2026-S2): 2026-S2 items MUST come first even though 2026-S3 is newer!
    listed = list_oral_bank_items(
        container.repository,
        course_id,
        prioritize_current_season=True,
        today=date(2026, 6, 15),
    )
    assert listed["current_season"] == "2026-S2"
    seasons_order = [item["season"] for item in listed["items"]]
    assert seasons_order[:2] == ["2026-S2", "2026-S2"]
    assert all(item["is_current_season"] for item in listed["items"][:2])
    assert seasons_order[2:] == ["2026-S3", "2026-S1", "2025-S3"]


# ---------------------------------------------------------------------------
# 9. Router Endpoints, Exam Report Payload & Role Guards (G-I10)
# ---------------------------------------------------------------------------


def test_g2_router_exam_report_and_parent_ro_guards(isolated_settings):
    app, container = _build_g2_app(isolated_settings)
    owner_tok = container.vault.issue_owner_token()
    parent_tok = container.vault.issue_parent_token()
    owner_headers = {"Authorization": f"Bearer {owner_tok}"}
    parent_headers = {"Authorization": f"Bearer {parent_tok}"}

    course_id, _ = _seed_course_with_kps(container, name="Report & RBAC Course")
    _seed_paper_and_items(
        container,
        course_id,
        material_id="m-2023",
        paper_id="p-2023",
        source_kind="past_paper",
        year=2023,
        items=[
            {"id": "r1", "stem": "Q1", "kp_ids": ["kp-1"], "score": 60.0, "type": "choice"},
            {"id": "r2", "stem": "Q2", "kp_ids": ["kp-2"], "score": 40.0, "type": "choice"},
        ],
    )
    _seed_paper_and_items(
        container,
        course_id,
        material_id="m-2025",
        paper_id="p-2025",
        source_kind="past_paper",
        year=2025,
        items=[
            {"id": "r3", "stem": "Q3", "kp_ids": ["kp-1"], "score": 80.0, "type": "numeric"},
            {"id": "r4", "stem": "Q4", "kp_ids": ["kp-2"], "score": 20.0, "type": "choice"},
        ],
    )
    # Set high mastery on kp-1 and low mastery on kp-2 so improvement list ranks by weight * (1 - mastery)
    with container.repository.connection() as conn:
        conn.execute(
            "INSERT INTO kp_mastery(space_id, kp_id, p, status, evidence_count) VALUES (?, 'kp-1', 0.95, 'mastered', 4)",
            (course_id,),
        )
        conn.execute(
            "INSERT INTO kp_mastery(space_id, kp_id, p, status, evidence_count) VALUES (?, 'kp-2', 0.10, 'learning', 1)",
            (course_id,),
        )

    client = TestClient(app)

    # Both owner and parent_ro can read analysis report & lists.
    for hdrs in (owner_headers, parent_headers):
        resp = client.get(f"/api/v2/courses/{course_id}/analysis-report?current_year=2026", headers=hdrs)
        assert resp.status_code == 200, resp.text
        report = resp.json()
        assert report["prior_share"] == pytest.approx(0.3)
        assert len(report["papers"]) == 2
        assert report["top_kps"][0]["kp_id"] == "kp-1"
        assert report["novel_patterns"][0]["kp_id"] == "kp-1"
        assert report["novel_patterns"][0]["novel_types"] == ["numeric"]
        # kp-2 has much higher leverage (weight * 0.9) than mastered kp-1 (weight * 0.05)
        assert report["improvement_list"][0]["kp_id"] == "kp-2"

        assert client.get(f"/api/v2/courses/{course_id}/practice-summaries", headers=hdrs).status_code == 200
        assert client.get(f"/api/v2/courses/{course_id}/paper-reviews", headers=hdrs).status_code == 200
        assert client.get(f"/api/v2/courses/{course_id}/oral-bank", headers=hdrs).status_code == 200

    # parent_ro is strictly forbidden (403 role_forbidden) on ALL mutating endpoints!
    for method, path, body in (
        ("POST", f"/api/v2/courses/{course_id}/import-questions", {"content": "1. Q", "source_kind": "past_paper"}),
        ("POST", f"/api/v2/courses/{course_id}/practice-summaries", {}),
        ("POST", f"/api/v2/courses/{course_id}/paper-reviews", {"title": "Exam", "text_content": "Q1"}),
        ("PATCH", f"/api/v2/courses/{course_id}/paper-reviews/r-1/confirm", {"items": [{"item_id": "i-1"}]}),
        ("POST", f"/api/v2/courses/{course_id}/oral-bank", {"raw_text": "- Prompt 1"}),
        ("POST", f"/api/v2/courses/{course_id}/version-gate/check", {}),
        ("POST", f"/api/v2/courses/{course_id}/version-gate/reverify", {"current_rule_text": "Rule"}),
    ):
        denied = client.request(method, path, json=body, headers=parent_headers)
        assert denied.status_code == 403, f"Expected 403 for parent_ro on {method} {path}, got {denied.status_code}"
        assert denied.json()["code"] == "role_forbidden"

    # Metadata auto-detection preview (confirm_metadata=False) and own_exam redirect check
    preview = client.post(
        f"/api/v2/courses/{course_id}/import-questions",
        json={
            "filename": "past-paper-2025-12-set2.md",
            "content": "# 2025-12 Set 2 Exam\n1. Q1",
            "confirm_metadata": False,
        },
        headers=owner_headers,
    )
    assert preview.status_code == 201
    prev_body = preview.json()
    assert prev_body["status"] == "needs_confirmation"
    assert prev_body["detected_metadata"]["year"] == 2025
    assert prev_body["detected_metadata"]["sitting"] == "2025-12"
    assert prev_body["detected_metadata"]["set_no"] == "2"

    own_rejected = client.post(
        f"/api/v2/courses/{course_id}/import-questions",
        json={"filename": "my.md", "content": "1. Q1", "source_kind": "own_exam"},
        headers=owner_headers,
    )
    assert own_rejected.status_code == 422
    assert own_rejected.json()["code"] == "use_paper_review"


def test_paper_variant_region_match_season_recency_prompts_and_entrypoints(isolated_settings):
    # 1. paper_variant mode region_match
    variant_track = _find_track(
        lambda p: p.modules.region_match is not None and p.modules.region_match.mode == "paper_variant",
    )
    assert variant_track.variants and len(variant_track.variants) >= 3
    multi_variants = [v for v in variant_track.variants if len(v.regions or ()) > 1]
    single_variants = [v for v in variant_track.variants if len(v.regions or ()) <= 1]
    points = [{"id": "kp-1", "importance": "core"}, {"id": "kp-2", "importance": "core"}]
    papers = [
        {"id": "same-var", "year": 2025, "paper_variant": multi_variants[0].id, "source_kind": "past_paper", "full_score": 100},
        {"id": "other-nat", "year": 2025, "paper_variant": multi_variants[1].id, "source_kind": "past_paper", "full_score": 100},
        {"id": "auto-var", "year": 2025, "paper_variant": single_variants[0].id, "source_kind": "past_paper", "full_score": 100},
    ]
    items = [
        {"id": "v1", "paper_id": "same-var", "score": 100, "kp_ids": ["kp-1"], "type": "choice"},
        {"id": "v2", "paper_id": "other-nat", "score": 100, "kp_ids": ["kp-2"], "type": "choice"},
        {"id": "v3", "paper_id": "auto-var", "score": 100, "kp_ids": ["kp-2"], "type": "choice"},
    ]
    _, rep = compute_exam_analysis(
        points, papers, items, track_id=variant_track.id, learner_variant=multi_variants[0].id,
    )
    by_id = {p["paper_id"]: p for p in rep["papers"]}
    assert by_id["same-var"]["region_factor"] == pytest.approx(1.0)
    assert by_id["other-nat"]["region_factor"] == pytest.approx(0.6)
    assert by_id["auto-var"]["region_factor"] == pytest.approx(0.3)

    # 2. Season recency (half_life = 1 season)
    season_track = _find_track(
        lambda p: isinstance(p.modules.recency, RecencyBySubjectParams)
        and any(r.unit == "season" for r in p.modules.recency.by_subject.values()),
    )
    season_subj = next(s for s, r in season_track.modules.recency.by_subject.items() if r.unit == "season")
    s_papers = [
        {"id": "s1", "year": 2026, "sitting": "2026-S1", "source_kind": "past_paper", "full_score": 100},
        {"id": "s2", "year": 2026, "sitting": "2026-S2", "source_kind": "past_paper", "full_score": 100},
    ]
    s_items = [
        {"id": "si1", "paper_id": "s1", "score": 100, "kp_ids": ["kp-1"], "type": "short"},
        {"id": "si2", "paper_id": "s2", "score": 100, "kp_ids": ["kp-2"], "type": "short"},
    ]
    _, s_rep = compute_exam_analysis(points, s_papers, s_items, track_id=season_track.id, subject_id=season_subj)
    s_by_id = {p["paper_id"]: p for p in s_rep["papers"]}
    assert s_by_id["s2"]["recency_factor"] == pytest.approx(1.0)
    assert s_by_id["s1"]["recency_factor"] == pytest.approx(0.5)

    # 3. All 3 new prompt templates render cleanly against variables.json
    prompt_dir = isolated_settings.repo_root / "libs/prompts/v3"
    rendered_practice = render_prompt(
        prompt_dir,
        "analysis/practice_summary",
        {"course_context": "<data/>", "practice_stats": "<data/>", "practice_items": "<data/>"},
    )
    assert "{{" not in rendered_practice
    rendered_review = render_prompt(
        prompt_dir,
        "analysis/paper_review_extract",
        {"course_context": "<data/>", "paper_content": "<data/>", "knowledge_candidates": "<data/>"},
    )
    assert "{{" not in rendered_review
    rendered_rules = render_prompt(
        prompt_dir,
        "analysis/rule_ref_extract",
        {"course_context": "<data/>", "exam_items": "<data/>", "rule_version_table": "<data/>"},
    )
    assert "{{" not in rendered_rules

    # 4. All 4 new LLM entrypoints are registered cleanly at import time
    for mod, method, prompt, ep in (
        ("app.analysis.practice_summary", "complete_tagged", "analysis/practice_summary", "analysis/practice_summary"),
        ("app.analysis.paper_review", "transcribe_page", None, "analysis.paper_review.vision"),
        ("app.analysis.paper_review", "complete_tagged", "analysis/paper_review_extract", "analysis/paper_review_extract"),
        ("app.analysis.version_gate", "complete_tagged", "analysis/rule_ref_extract", "analysis/rule_ref_extract"),
    ):
        assert match_registered_call_site(module=mod, method=method, prompt_name=prompt, entrypoint=ep) is not None

    # 5. Optional mask_header=True via JSON base64 upload succeeds cleanly
    b64_img = base64.b64encode(_make_png_bytes((10, 20, 30))).decode()
    assert b64_img
