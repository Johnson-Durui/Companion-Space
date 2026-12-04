"""G7a/G7b/G7c specialty module tests (G-I1, G-I9, G-I10, G-I14, and all 11 capability modules)."""

from __future__ import annotations

import base64
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, FastAPI
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
import keyring
from keyring.backends.fail import Keyring
import pytest

from app.api.deps import get_container
from app.api.routes.specialties import router as specialties_router
from app.core.config import Settings, get_settings
from app.llm.gateway import LLMGateway
from app.main import create_app
from app.providers.base import StreamChunk
from app.services import provider_registry
from app.specialties.followups import list_due_followups
from app.teaching.lsp_parser import LspEvent
from app.teaching.validators import validate_board
from fakes.fake_llm import Script, ScriptedProvider

_AUDIO_EXTENSIONS = frozenset({".wav", ".pcm", ".mp3", ".ogg", ".webm", ".m4a", ".flac", ".aac", ".opus"})
_MUTATING_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def _list_audio_files(root: Path) -> set[Path]:
    if not root.exists():
        return set()
    return {p for p in root.rglob("*") if p.is_file() and p.suffix.lower() in _AUDIO_EXTENSIONS}


def _build_test_app(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    scripts: list[Script] | None = None,
) -> tuple[FastAPI, TestClient, ScriptedProvider]:
    settings = Settings(
        COMPANION_DATA_DIR=str(tmp_path / "storage"),
        builtin_neural_tts_enabled=False,
        _env_file=None,
    )
    monkeypatch.setattr(keyring, "get_keyring", Keyring)
    get_settings.cache_clear()
    get_container.cache_clear()
    monkeypatch.setattr("app.api.deps.get_settings", lambda: settings)

    provider = ScriptedProvider(*(scripts or []))
    monkeypatch.setattr(provider_registry, "build_provider_adapter", lambda *_a, **_kw: provider)

    app = create_app(gateway_factory=LLMGateway, settings=settings)
    # Mount specialties_router on the isolated test app (v2.py mounting belongs to integration pass).
    mount_router = APIRouter(prefix="/api/v2")
    mount_router.include_router(specialties_router)
    app.include_router(mount_router)

    client = TestClient(app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 51000))
    return app, client, provider


def _setup_owner_and_provider(app: FastAPI) -> tuple[Any, str, str]:
    container = app.dependency_overrides[get_container]()
    container.vault.bootstrap()
    owner_token = container.vault.issue_owner_token()
    parent_token = container.vault.issue_parent_token()
    container.providers.save_connection(preset_id="bigmodel", api_key="isolated-g7-test-key")
    return container, owner_token, parent_token


def _create_course(
    container: Any,
    *,
    name: str = "Test Course",
    track_id: str | None = None,
    subject_id: str | None = None,
) -> str:
    course_id = f"course-{uuid4().hex[:8]}"
    now = datetime.now(timezone.utc).isoformat()
    with container.repository.connection() as conn:
        conn.execute(
            """INSERT INTO study_spaces (
                   id, name, topic, goal, default_character_pack_id,
                   track_id, subject_id, created_at, updated_at
               ) VALUES (?, ?, 'topic', 'goal', NULL, ?, ?, ?, ?)""",
            (course_id, name, track_id, subject_id, now, now),
        )
    return course_id


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


# ==================== G-I1 & G-I10 Structural Invariants ====================


def test_g_i1_specialties_contain_zero_track_ids_reserved_terms_or_han_literals() -> None:
    import sys

    repo_root = Path(__file__).resolve().parents[3]
    scripts_dir = str(repo_root / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    import check_no_fakes  # noqa: PLC0415

    problems = check_no_fakes.check_repository(repo_root)
    specialty_problems = [
        p for p in problems if "specialties" in p
    ]
    assert specialty_problems == [], f"Specialty files failed check_no_fakes / G-I1: {specialty_problems}"


def test_g_i10_specialties_routes_enforce_owner_writes_and_parent_ro_reads(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 1. Inspect every route declared on specialties_router for explicit role guards.
    route_count = 0
    for route in specialties_router.routes:
        assert isinstance(route, APIRoute)
        methods = sorted(m for m in (route.methods or set()) if m != "OPTIONS")
        guards = [
            dep.dependency
            for dep in (route.dependencies or [])
            if getattr(dep, "dependency", None) is not None
            and getattr(dep.dependency, "is_role_guard", False)
        ]
        assert guards, f"Route {methods} {route.path} missing explicit role guard"
        all_roles = {role for fn in guards for role in getattr(fn, "allowed_roles", ())}
        for method in methods:
            route_count += 1
            if method in _MUTATING_METHODS:
                assert all_roles == {"owner"}, f"Mutating route {method} {route.path} must be owner-only"
            elif "specialty-followups" in route.path:
                assert all_roles == {"owner"}, f"{method} {route.path} contains private practice evidence"
            else:
                assert "owner" in all_roles and "parent_ro" in all_roles
    assert route_count >= 22

    # 2. Runtime enforcement: parent_ro can GET read-only routes but gets 403 on writes.
    app, client, _ = _build_test_app(tmp_path, monkeypatch)
    with client:
        container, owner_token, parent_token = _setup_owner_and_provider(app)
        course_id = _create_course(container, track_id="k12-primary", subject_id="chinese")

        for path in (
            f"/api/v2/courses/{course_id}/specialties/dictation",
            f"/api/v2/courses/{course_id}/specialties/recitation",
            f"/api/v2/courses/{course_id}/specialties/recitation/model-status",
            f"/api/v2/courses/{course_id}/specialties/rubric-grade",
            f"/api/v2/courses/{course_id}/specialties/oral-exam",
            f"/api/v2/courses/{course_id}/specialties/listening",
            f"/api/v2/courses/{course_id}/specialties/syllabus-diff",
            f"/api/v2/courses/{course_id}/specialties/error-book-print",
        ):
            assert client.get(path, headers=_auth(parent_token)).status_code == 200
            assert client.get(path, headers=_auth(owner_token)).status_code == 200
            assert client.get(path).status_code == 401

        for path, body in (
            (f"/api/v2/courses/{course_id}/specialties/dictation", {"words": ["apple"]}),
            (
                f"/api/v2/courses/{course_id}/specialties/recitation/evaluate",
                {"title": "Poem", "source_text": "hello world", "transcript_text": "hello world"},
            ),
            (
                f"/api/v2/courses/{course_id}/specialties/retake-advisor",
                {"current_scores": {"reading": 6.0}, "target_overall": 7.0},
            ),
            (
                f"/api/v2/courses/{course_id}/specialties/source-cloze",
                {"source_text": "Article 1. Parties must act in good faith."},
            ),
        ):
            denied = client.post(path, json=body, headers=_auth(parent_token))
            assert denied.status_code == 403
            assert denied.json()["code"] == "role_forbidden"


# ==================== G7a: Dictation ====================


def test_dictation_uncertain_char_confirmation_and_missed_word_review_card(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    app, client, _ = _build_test_app(tmp_path, monkeypatch)
    with client:
        container, owner_token, _ = _setup_owner_and_provider(app)
        course_id = _create_course(container, track_id="k12-primary", subject_id="chinese")

        created = client.post(
            f"/api/v2/courses/{course_id}/specialties/dictation",
            json={"words": ["清晨", "森林", "溪流"]},
            headers=_auth(owner_token),
        )
        assert created.status_code == 201
        session = created.json()
        # Dynamically pulled from k12-primary track pack dictation module: pause_ms=4500, repeat=2
        assert session["config"]["pause_ms"] == 4500
        assert session["config"]["repeat"] == 2
        assert len(session["words"]) == 3
        sid = session["id"]

        # First grading pass: word 0 correct, word 1 has an uncertain char (<0.75), word 2 missed
        graded1 = client.post(
            f"/api/v2/courses/{course_id}/specialties/dictation/{sid}/grade",
            json={
                "answers": [
                    {"index": 0, "written": "清晨", "confidence": 0.98},
                    {
                        "index": 1,
                        "written": "森木",
                        "confidence": 0.85,
                        "char_confidences": [
                            {"position": 0, "char": "森", "confidence": 0.96},
                            {"position": 1, "char": "木", "confidence": 0.42},
                        ],
                    },
                    {"index": 2, "written": "西流", "confidence": 0.95},
                ],
            },
            headers=_auth(owner_token),
        )
        assert graded1.status_code == 200
        g1 = graded1.json()
        assert g1["status"] == "needs_confirm"
        assert g1["correct_count"] == 1
        assert g1["missed_count"] == 1
        assert g1["needs_confirm_count"] == 1
        assert g1["results"][1]["needs_confirm"] is True
        assert g1["results"][1]["status"] == "needs_confirm"
        assert g1["results"][1]["is_correct"] is None
        assert len(g1["results"][1]["uncertain_chars"]) == 1
        assert len(g1["created_review_card_ids"]) == 1

        # Verify missed word ("溪流") was auto-inserted into review_cards with card_subtype='dictation'
        with container.repository.connection() as conn:
            cards = [
                dict(r)
                for r in conn.execute(
                    "SELECT id, back, card_subtype, source_ref_json FROM review_cards WHERE space_id = ?",
                    (course_id,),
                ).fetchall()
            ]
        assert len(cards) == 1
        assert cards[0]["card_subtype"] == "dictation"
        assert cards[0]["back"] == "溪流"

        # Learner confirms uncertain word 1 was actually written correctly as "森林"
        graded2 = client.post(
            f"/api/v2/courses/{course_id}/specialties/dictation/{sid}/grade",
            json={"confirmations": {1: "森林"}},
            headers=_auth(owner_token),
        )
        assert graded2.status_code == 200
        g2 = graded2.json()
        assert g2["status"] == "graded"
        assert g2["needs_confirm_count"] == 0
        assert g2["correct_count"] == 2
        assert g2["missed_count"] == 1
        # No duplicate card created for word 2 on re-grade
        assert g2["created_review_card_ids"] == []

        listed = client.get(
            f"/api/v2/courses/{course_id}/specialties/dictation",
            headers=_auth(owner_token),
        )
        assert listed.status_code == 200
        assert len(listed.json()["sessions"]) == 1


# ==================== G7a: Recitation + G-I14 ====================


def test_recitation_low_confidence_unclear_not_penalized_and_zero_audio_persisted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    app, client, _ = _build_test_app(tmp_path, monkeypatch)
    with client:
        container, owner_token, _ = _setup_owner_and_provider(app)
        course_id = _create_course(container, track_id="k12-primary", subject_id="chinese")
        storage_root = container.settings.storage_root

        # Model status reports size (~250 MB) and Apache-2.0 license guide
        status_resp = client.get(
            f"/api/v2/courses/{course_id}/specialties/recitation/model-status",
            headers=_auth(owner_token),
        )
        assert status_resp.status_code == 200
        status_body = status_resp.json()
        assert status_body["approximate_size_mb"] == 250
        assert status_body["license"] == "Apache-2.0"
        assert status_body["audio_persistence"] == "never"

        audio_before = _list_audio_files(storage_root)

        # Low-confidence garbled segment (< k12-primary min_confidence 0.72) must be marked unclear and NOT penalized!
        eval_resp = client.post(
            f"/api/v2/courses/{course_id}/specialties/recitation/evaluate",
            json={
                "title": "Spring Morning",
                "source_text": "春眠不觉晓，处处闻啼鸟。",
                "segments": [
                    {"text": "春眠不觉晓", "confidence": 0.95},
                    {"text": "模糊杂音", "confidence": 0.30},
                ],
            },
            headers=_auth(owner_token),
        )
        assert eval_resp.status_code == 201
        res = eval_resp.json()
        assert res["min_confidence"] == pytest.approx(0.72)
        assert res["matched_count"] == 5
        assert res["unclear_count"] == 5
        assert res["wrong_count"] == 0
        assert res["missing_count"] == 0
        assert res["evaluated_count"] == 5
        assert res["stars"] == 5
        assert res["audio_persisted"] is False
        assert res["needs_manual_confirm"] is True

        # High-confidence mismatch IS counted wrong and reduces stars
        wrong_resp = client.post(
            f"/api/v2/courses/{course_id}/specialties/recitation/evaluate",
            json={
                "title": "Spring Morning Wrong",
                "source_text": "春眠不觉晓，处处闻啼鸟。",
                "segments": [
                    {"text": "春眠不觉晓", "confidence": 0.95},
                    {"text": "夜来风雨声", "confidence": 0.96},
                ],
            },
            headers=_auth(owner_token),
        )
        assert wrong_resp.status_code == 201
        wrong_body = wrong_resp.json()
        assert wrong_body["wrong_count"] == 5
        assert wrong_body["unclear_count"] == 0
        assert wrong_body["stars"] == 2

        # G-I14: Even with raw PCM16 audio passed in memory via local_stt, ZERO audio files hit disk!
        monkeypatch.setattr(container.local_stt, "recognize", lambda pcm, sr: "春眠不觉晓处处闻啼鸟")
        pcm_b64 = base64.b64encode(b"\x01\x02" * 8000).decode("ascii")
        pcm_resp = client.post(
            f"/api/v2/courses/{course_id}/specialties/recitation/evaluate",
            json={
                "title": "In-Memory Audio Recitation",
                "source_text": "春眠不觉晓，处处闻啼鸟。",
                "pcm16_b64": pcm_b64,
                "sample_rate_hz": 16000,
            },
            headers=_auth(owner_token),
        )
        assert pcm_resp.status_code == 201
        assert pcm_resp.json()["stars"] == 5
        assert _list_audio_files(storage_root) == audio_before

        # Manual confirmation override on the unclear result
        confirm_resp = client.patch(
            f"/api/v2/courses/{course_id}/specialties/recitation/{res['id']}/confirm",
            json={
                "confirmed": True,
                "resolved_statuses": {5: "matched", 6: "matched", 7: "matched", 8: "matched", 9: "matched"},
            },
            headers=_auth(owner_token),
        )
        assert confirm_resp.status_code == 200
        confirmed = confirm_resp.json()
        assert confirmed["manual_confirmed"] is True
        assert confirmed["unclear_count"] == 0
        assert confirmed["matched_count"] == 10
        assert confirmed["stars"] == 5


# ==================== G7a: Homework Check + Hint Ladder + Teach-the-Tutor ====================


def test_homework_check_no_spoiler_hint_ladder_uncertain_and_teach_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    scripts = [
        # Item 1 (correct): 2 independent solves agree -> verified = 12
        Script((StreamChunk(text="<solve><answer>12</answer><confidence>high</confidence><valid>true</valid><reason>3*4</reason></solve>", finish_reason="stop"),)),
        Script((StreamChunk(text="<solve><answer>12</answer><confidence>high</confidence><valid>true</valid><reason>3*4</reason></solve>", finish_reason="stop"),)),
        # Item 2 (incorrect, student wrote 15, verified = 42): 2 independent solves agree -> verified = 42
        Script((StreamChunk(text="<solve><answer>42</answer><confidence>high</confidence><valid>true</valid><reason>6*7</reason></solve>", finish_reason="stop"),)),
        Script((StreamChunk(text="<solve><answer>42</answer><confidence>high</confidence><valid>true</valid><reason>6*7</reason></solve>", finish_reason="stop"),)),
        # Item 3 (unverified): low confidence -> unverified -> status="uncertain"
        Script((StreamChunk(text="<solve><answer>INVALID</answer><confidence>low</confidence><valid>false</valid><reason>ambiguous</reason></solve>", finish_reason="stop"),)),
        # Revise attempt 1 hint: model tries to leak 42 -> scrubbed to non-leaking directional hint!
        Script((StreamChunk(text="The final value equals 42 because 6 times 7 is 42.", finish_reason="stop"),)),
        # Revise attempt 2 hint: clean directional hint
        Script((StreamChunk(text="Break 7 into 5 plus 2 and multiply each part by 6.", finish_reason="stop"),)),
        # Revise attempt 3 worked demonstration
        Script((StreamChunk(text="Step 1: 6 * 5 = 30. Step 2: 6 * 2 = 12. Step 3: 30 + 12 = 42.", finish_reason="stop"),)),
        # Teach-back rubric_cover: partial coverage (pt_1 only)
        Script((StreamChunk(text="<coverage><covered>pt_1</covered></coverage>", finish_reason="stop"),)),
        # Teach-back rubric_cover: full coverage (pt_1 & pt_2)
        Script((StreamChunk(text="<coverage><covered>pt_1</covered><covered>pt_2</covered></coverage>", finish_reason="stop"),)),
    ]
    app, client, _ = _build_test_app(tmp_path, monkeypatch, scripts=scripts)
    with client:
        container, owner_token, _ = _setup_owner_and_provider(app)
        course_id = _create_course(container, track_id="k12-primary", subject_id="math")

        check_resp = client.post(
            f"/api/v2/courses/{course_id}/specialties/homework-check/check",
            json={
                "title": "Math Sheet 1",
                "items": [
                    {"item_no": "1", "stem": "Compute 3 * 4", "type": "numeric", "student_answer": "12"},
                    {"item_no": "2", "stem": "Compute 6 * 7", "type": "numeric", "student_answer": "15"},
                    {"item_no": "3", "stem": "Unclear handwritten blotch", "type": "short", "student_answer": "x"},
                ],
            },
            headers=_auth(owner_token),
        )
        assert check_resp.status_code == 201
        checked = check_resp.json()
        check_id = checked["check_id"]
        assert checked["summary"] == {"total": 3, "correct": 1, "incorrect": 1, "uncertain": 1}

        by_no = {item["item_no"]: item for item in checked["items"]}
        assert by_no["1"]["status"] == "correct"
        assert by_no["2"]["status"] == "incorrect"
        assert by_no["2"]["answer_revealed"] is False
        assert by_no["2"]["self_explanation_prompt"] is True
        # Zero spoilers: verified answer "42" must NOT appear anywhere in item 2 response!
        assert "42" not in json.dumps(by_no["2"])
        assert by_no["3"]["status"] == "uncertain"
        assert by_no["3"]["is_correct"] is None

        # Attempt 1 with self_explanation: model leaked "42", so scrubber replaced it -> no spoiler!
        r1 = client.post(
            f"/api/v2/courses/{course_id}/specialties/homework-check/revise",
            json={
                "check_id": check_id,
                "item_no": "2",
                "self_explanation": "I added instead of multiplying",
                "revised_answer": "36",
            },
            headers=_auth(owner_token),
        )
        assert r1.status_code == 200
        b1 = r1.json()
        assert b1["attempt_count"] == 1
        assert b1["hint_stage"] == "direction_hint_1"
        assert b1["answer_revealed"] is False
        assert b1["demonstration"] is None
        assert "42" not in (b1["hint"] or "")

        # Attempt 2: level-2 direction hint, still no spoiler
        r2 = client.post(
            f"/api/v2/courses/{course_id}/specialties/homework-check/revise",
            json={"check_id": check_id, "item_no": "2", "revised_answer": "40"},
            headers=_auth(owner_token),
        )
        assert r2.status_code == 200
        b2 = r2.json()
        assert b2["attempt_count"] == 2
        assert b2["hint_stage"] == "direction_hint_2"
        assert b2["answer_revealed"] is False
        assert b2["demonstration"] is None
        assert "Break 7" in b2["hint"]

        # Attempt 3: worked demonstration revealed
        r3 = client.post(
            f"/api/v2/courses/{course_id}/specialties/homework-check/revise",
            json={"check_id": check_id, "item_no": "2", "revised_answer": "41"},
            headers=_auth(owner_token),
        )
        assert r3.status_code == 200
        b3 = r3.json()
        assert b3["attempt_count"] == 3
        assert b3["hint_stage"] == "worked_demonstration"
        assert b3["answer_revealed"] is True
        assert b3["demonstration"]["verified_answer"] == "42"

        # Teach-the-Tutor (rubric_cover)
        tb1 = client.post(
            f"/api/v2/courses/{course_id}/specialties/homework-check/teach-back",
            json={
                "topic": "Multiplication distribution",
                "key_points": [
                    {"id": "pt_1", "text": "Split one factor into tens and ones"},
                    {"id": "pt_2", "text": "Add the partial products together"},
                ],
                "student_explanation": "First split one factor into smaller parts.",
            },
            headers=_auth(owner_token),
        )
        assert tb1.status_code == 200
        assert tb1.json()["passed"] is False
        assert tb1.json()["covered_ids"] == ["pt_1"]
        assert tb1.json()["missing_ids"] == ["pt_2"]
        assert tb1.json()["coverage_ratio"] == pytest.approx(0.5)

        tb2 = client.post(
            f"/api/v2/courses/{course_id}/specialties/homework-check/teach-back",
            json={
                "topic": "Multiplication distribution",
                "key_points": [
                    {"id": "pt_1", "text": "Split one factor into tens and ones"},
                    {"id": "pt_2", "text": "Add the partial products together"},
                ],
                "student_explanation": "Split the factor into parts, multiply each, and add the partial products.",
            },
            headers=_auth(owner_token),
        )
        assert tb2.status_code == 200
        assert tb2.json()["passed"] is True
        assert tb2.json()["coverage_ratio"] == pytest.approx(1.0)


# ==================== G7a/G7b/G7c: Rubric Grading + Revision Diff + G-I9 ====================


def test_rubric_grading_max_rewrite_enforcement_and_second_submission_diff(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    primary_model_json = json.dumps({
        "dimensions": [
            {
                "id": "observation_focus",
                "score": 21,
                "band": "Good",
                "evidence_quotes": ["Morning sunshine warmed the quiet park."],
                "feedback": "Clear scene setup.",
            },
            {
                "id": "sentence_fluency",
                "score": 20,
                "band": "Good",
                "evidence_quotes": ["Nonexistent hallucinated quote"],
                "feedback": "Mostly smooth.",
            },
            {"id": "vivid_details", "score": 18, "band": "Developing", "evidence_quotes": [], "feedback": "Add sensory verbs."},
            {"id": "mechanics", "score": 22, "band": "Good", "evidence_quotes": [], "feedback": "Clean punctuation."},
        ],
        "strengths": ["Clear opening setting"],
        "priority_improvements": ["Add sensory action details"],
        "sentence_rewrites": [
            {
                "original": "A small dog ran fast.",
                "suggested": "A fluffy puppy dashed across the damp grass. Second sentence should be truncated.",
                "reason": "Stronger verb and sensory detail.",
            }
        ],
        # Model illegally attempts a full rewrite despite track max_rewrite="sentence"
        "full_rewrite": "This entire rewritten essay must be stripped by code!",
    })
    writing_v1_json = json.dumps({
        "dimensions": [
            {"id": "task_response", "score": 5.5, "band": "5.5", "evidence_quotes": ["Cities grow quickly today."], "feedback": "Needs clearer thesis."},
            {"id": "coherence_cohesion", "score": 6.0, "band": "6.0", "evidence_quotes": ["Cities grow quickly today."], "feedback": "Basic linking."},
            {"id": "lexical_resource", "score": 5.5, "band": "5.5", "evidence_quotes": ["Cities grow quickly today."], "feedback": "Repetitive terms."},
            {"id": "grammatical_range", "score": 6.0, "band": "6.0", "evidence_quotes": ["Cities grow quickly today."], "feedback": "Simple clauses."},
        ],
        "strengths": ["Direct opening"],
        "priority_improvements": ["Expand supporting evidence"],
        "sentence_rewrites": [],
        "full_rewrite": "Rapid urbanization reshapes public transit demand across major metropolitan regions.",
    })
    writing_v2_json = json.dumps({
        "dimensions": [
            {"id": "task_response", "score": 7.0, "band": "7.0", "evidence_quotes": ["Rapid urban expansion demands sustainable rail networks."], "feedback": "Clear thesis and justification."},
            {"id": "coherence_cohesion", "score": 7.0, "band": "7.0", "evidence_quotes": ["Consequently, commuters rely less on private vehicles."], "feedback": "Smooth logical progression."},
            {"id": "lexical_resource", "score": 6.5, "band": "6.5", "evidence_quotes": ["sustainable rail networks"], "feedback": "Precise topic collocations."},
            {"id": "grammatical_range", "score": 7.0, "band": "7.0", "evidence_quotes": ["Consequently, commuters rely less on private vehicles."], "feedback": "Varied structures."},
        ],
        "strengths": ["Strong thesis and linking"],
        "priority_improvements": ["Add one concrete counterargument"],
        "sentence_rewrites": [],
        "full_rewrite": "Polished sample version.",
    })

    app, client, _ = _build_test_app(
        tmp_path,
        monkeypatch,
        scripts=[
            Script((StreamChunk(text=primary_model_json, finish_reason="stop"),)),
            Script((StreamChunk(text=writing_v1_json, finish_reason="stop"),)),
            Script((StreamChunk(text=writing_v2_json, finish_reason="stop"),)),
        ],
    )
    with client:
        container, owner_token, _ = _setup_owner_and_provider(app)
        primary_course = _create_course(container, track_id="k12-primary", subject_id="chinese")
        adult_course = _create_course(container, track_id="ielts", subject_id="writing")

        # 1. Primary track enforces max_rewrite="sentence" -> full_rewrite MUST be stripped to None!
        p_resp = client.post(
            f"/api/v2/courses/{primary_course}/specialties/rubric-grade",
            json={
                "mode": "essay",
                "prompt_text": "Describe a park morning.",
                "submission_text": "Morning sunshine warmed the quiet park. A small dog ran fast.",
            },
            headers=_auth(owner_token),
        )
        assert p_resp.status_code == 201
        p_body = p_resp.json()
        assert p_body["is_estimate"] is True
        assert p_body["scores"]["is_estimate"] is True
        assert p_body["basis"]["rubric_id"] == "k12-primary-composition"
        assert p_body["feedback"]["max_rewrite"] == "sentence"
        assert p_body["feedback"]["full_rewrite"] is None
        assert len(p_body["feedback"]["sentence_rewrites"]) == 1
        assert "Second sentence" not in p_body["feedback"]["sentence_rewrites"][0]["suggested"]
        # Hallucinated quote was replaced with a verbatim excerpt from submission_text
        for dim in p_body["scores"]["dimensions"]:
            assert dim["is_estimate"] is True
            assert dim["evidence_quotes"]
            for q in dim["evidence_quotes"]:
                assert q in p_body["submission_text"]

        # 2. Adult track allows full_rewrite + computes second-submission improvement diff
        v1_resp = client.post(
            f"/api/v2/courses/{adult_course}/specialties/rubric-grade",
            json={
                "mode": "writing",
                "prompt_text": "Discuss urban transit investment.",
                "submission_text": "Cities grow quickly today. Buses are crowded.",
            },
            headers=_auth(owner_token),
        )
        assert v1_resp.status_code == 201
        v1 = v1_resp.json()
        assert v1["feedback"]["max_rewrite"] == "full"
        assert v1["feedback"]["full_rewrite"] is not None
        assert v1["revision_diff"] is None

        v2_resp = client.post(
            f"/api/v2/courses/{adult_course}/specialties/rubric-grade",
            json={
                "mode": "writing",
                "prompt_text": "Discuss urban transit investment.",
                "submission_text": (
                    "Rapid urban expansion demands sustainable rail networks. "
                    "Consequently, commuters rely less on private vehicles."
                ),
                "revision_of_id": v1["id"],
            },
            headers=_auth(owner_token),
        )
        assert v2_resp.status_code == 201
        v2 = v2_resp.json()
        assert v2["revision_of_id"] == v1["id"]
        diff = v2["revision_diff"]
        assert diff is not None
        assert diff["previous_review_id"] == v1["id"]
        assert diff["improved"] is True
        assert diff["overall_delta"] > 0
        assert len(diff["dimension_deltas"]) == 4
        assert diff["text_diff"]["changed_ratio"] > 0
        collection = f"/api/v2/courses/{adult_course}/specialty-followups"
        focus = v1["scores"]["dimensions"][0]["id"]
        schedule = {"kind": "rubric_grading", "source_id": v1["id"], "focus_key": focus}
        first = client.post(collection, json=schedule, headers=_auth(owner_token))
        assert first.status_code == 200
        task = first.json()
        assert task["due_on"] == (date.today() + timedelta(days=1)).isoformat()
        assert task["second"] is None
        assert client.get(collection, headers=_auth(owner_token)).json()["tasks"] == []
        assert client.post(collection, json=schedule, headers=_auth(owner_token)).json()["id"] == task["id"]
        assert client.get("/api/v2/specialty-followups/due", headers=_auth(owner_token)).json()["tasks"] == []
        assert list_due_followups(container.repository, today=date.today() + timedelta(days=1))[0]["id"] == task["id"]
        path = f"{collection}/{task['id']}"
        unrelated = client.patch(path, json={"attempt_id": v1["id"]}, headers=_auth(owner_token))
        assert unrelated.status_code == 400
        assert client.get(
            f"/api/v2/courses/{primary_course}/specialty-followups/{task['id']}", headers=_auth(owner_token),
        ).status_code == 404
        reviewed = client.patch(path, json={"attempt_id": v2["id"]}, headers=_auth(owner_token))
        assert reviewed.status_code == 200
        assert reviewed.json()["first"]["answer"] != reviewed.json()["second"]["answer"]
        assert not list_due_followups(container.repository, today=date.today() + timedelta(days=1))
        history = client.get(collection, headers=_auth(owner_token)).json()["tasks"]
        assert [entry["id"] for entry in history] == [task["id"]]
        assert history[0]["title"] == task["first"]["title"]
        assert "first" not in history[0] and "second" not in history[0]
        assert client.get(
            f"/api/v2/courses/{primary_course}/specialty-followups", headers=_auth(owner_token),
        ).json()["tasks"] == []
        reopened = client.get(f"{collection}/{history[0]['id']}", headers=_auth(owner_token)).json()
        assert reopened["second"]["answer"] == v2["submission_text"]


# ==================== G7b: Oral Exam + G-I9 + G-I14 ====================


def test_oral_exam_multi_part_season_priority_estimate_and_zero_audio_persisted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    oral_score_json = json.dumps({
        "dimensions": [
            {"id": "fluency_coherence", "score": 6.5, "band": "6.5", "evidence_quotes": ["I enjoy cycling along the river every weekend."], "feedback": "Smooth delivery."},
            {"id": "lexical_range", "score": 6.0, "band": "6.0", "evidence_quotes": ["cycling along the river"], "feedback": "Good topic words."},
            {"id": "grammar_variety", "score": 6.5, "band": "6.5", "evidence_quotes": ["Although mornings are chilly, the ride clears my head."], "feedback": "Good complex clause."},
            {"id": "pronunciation_rough", "score": 6.0, "band": "Rough", "evidence_quotes": ["cycling along the river"], "feedback": "Watch word stress."},
        ],
        "rewrite_demos": [
            {
                "original": "the ride clears my head",
                "improved": "cycling along the embankment helps me unwind after a demanding week",
                "why": "Higher lexical precision.",
            }
        ],
        "summary_advice": "Extend Part 3 abstract comparisons with concrete examples.",
    })
    app, client, _ = _build_test_app(
        tmp_path,
        monkeypatch,
        scripts=[Script((StreamChunk(text=oral_score_json, finish_reason="stop"),))] * 2,
    )
    with client:
        container, owner_token, _ = _setup_owner_and_provider(app)
        course_id = _create_course(container, track_id="ielts", subject_id="speaking")
        storage_root = container.settings.storage_root

        # Seed oral_bank_items with an older season and a current season prompt
        now = datetime.now(timezone.utc).isoformat()
        with container.repository.connection() as conn:
            conn.execute(
                """INSERT INTO oral_bank_items (id, space_id, season, part, prompt_text, follow_ups_json, source_label, created_at)
                   VALUES ('b-old', ?, '2025-S1', 'p1', 'Old season topic', '[]', 'bank', ?),
                          ('b-cur', ?, '2026-S3', 'p1', 'Current season weekend routine', '["Why do you like it?"]', 'bank', ?)""",
                (course_id, now, course_id, now),
            )

        audio_before = _list_audio_files(storage_root)

        started = client.post(
            f"/api/v2/courses/{course_id}/specialties/oral-exam/start",
            json={"season": "2026-S3", "custom_prompts": {"p2": "Describe a memorable journey."}},
            headers=_auth(owner_token),
        )
        assert started.status_code == 201
        sess = started.json()
        sid = sess["id"]
        assert [p["id"] for p in sess["parts"]] == ["p1", "p2", "p3"]
        assert sess["parts"][0]["prompt_text"] == "Current season weekend routine"
        assert sess["parts"][0]["is_current_season"] is True
        assert sess["parts"][1]["prep_s"] == 60
        assert sess["parts"][1]["talk_s"] == 120
        assert sess["parts"][1]["prompt_text"] == "Describe a memorable journey."
        assert sess["pronunciation_note"] == "not_assessed"
        assert sess["audio_persisted"] is False

        # Submit turn 1 via text and turn 2 via in-memory PCM16 (G-I14: never written to disk!)
        monkeypatch.setattr(
            container.local_stt,
            "recognize",
            lambda pcm, sr: "Although mornings are chilly, the ride clears my head.",
        )
        pcm = base64.b64encode(b"\x00\x01" * 4000).decode("ascii")
        transcribed = client.post(
            f"/api/v2/courses/{course_id}/specialties/oral-exam/transcribe",
            json={"pcm16_b64": pcm},
            headers=_auth(owner_token),
        )
        assert transcribed.status_code == 200
        assert "mornings are chilly" in transcribed.json()["transcript_text"]
        unconfirmed = client.get(
            f"/api/v2/courses/{course_id}/specialties/oral-exam", headers=_auth(owner_token),
        )
        assert unconfirmed.json()["sessions"][0]["transcripts"] == []
        t1 = client.post(
            f"/api/v2/courses/{course_id}/specialties/oral-exam/{sid}/turn",
            json={"part_id": "p1", "transcript_text": "I enjoy cycling along the river every weekend.", "duration_s": 45},
            headers=_auth(owner_token),
        )
        assert t1.status_code == 200
        t2 = client.post(
            f"/api/v2/courses/{course_id}/specialties/oral-exam/{sid}/turn",
            json={
                "part_id": "p2",
                "pcm16_b64": base64.b64encode(b"\x00\x01" * 4000).decode("ascii"),
                "duration_s": 125,
                "timed_out": True,
            },
            headers=_auth(owner_token),
        )
        assert t2.status_code == 200
        assert t2.json()["transcripts"][1]["capped_by_timer"] is True
        assert t2.json()["transcripts"][1]["duration_s"] == 120

        finished = client.post(
            f"/api/v2/courses/{course_id}/specialties/oral-exam/{sid}/finish",
            headers=_auth(owner_token),
        )
        assert finished.status_code == 200
        done = finished.json()
        assert done["status"] == "completed"
        est = done["band_estimate"]
        assert est["is_estimate"] is True
        assert est["basis"]["rubric_id"] == "ielts-speaking"
        assert est["pronunciation_note"] == "not_assessed"
        assert est["audio_persisted"] is False
        assert est["overall"]["is_estimate"] is True
        assert {d["id"] for d in est["dimensions"]} == {"fluency_coherence", "lexical_range", "grammar_variety"}
        assert all(not d["is_rough_estimate"] for d in est["dimensions"])
        assert len(est["rewrite_demos"]) == 1

        collection = f"/api/v2/courses/{course_id}/specialty-followups"
        task = client.post(collection, json={"kind": "oral_exam", "source_id": sid, "focus_key": "p1"},
                           headers=_auth(owner_token)).json()
        repeated = client.post(
            f"/api/v2/courses/{course_id}/specialties/oral-exam/start",
            json={"repeat_of_session_id": sid, "repeat_part_id": "p1"}, headers=_auth(owner_token),
        )
        assert repeated.status_code == 201
        retry_id = repeated.json()["id"]
        assert [part["prompt_text"] for part in repeated.json()["parts"]] == [sess["parts"][0]["prompt_text"]]
        assert client.post(
            f"/api/v2/courses/{course_id}/specialties/oral-exam/{retry_id}/turn",
            json={"part_id": "p1", "transcript_text": "I sometimes take a longer route.", "duration_s": 12},
            headers=_auth(owner_token),
        ).status_code == 200
        assert client.post(
            f"/api/v2/courses/{course_id}/specialties/oral-exam/{retry_id}/finish", headers=_auth(owner_token),
        ).status_code == 200
        progress = client.patch(
            f"{collection}/{task['id']}", json={"attempt_id": retry_id}, headers=_auth(owner_token),
        )
        assert progress.status_code == 200
        assert progress.json()["second"]["answer"] == "I sometimes take a longer route."

        # G-I14: zero audio files written to storage_root
        assert _list_audio_files(storage_root) == audio_before


# ==================== G7b: Listening Drill + G-I14 ====================


def test_listening_drill_material_source_speeds_dictation_and_text_only_shadowing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    app, client, _ = _build_test_app(tmp_path, monkeypatch)
    with client:
        container, owner_token, _ = _setup_owner_and_provider(app)
        course_id = _create_course(container, track_id="ielts", subject_id="listening")
        storage_root = container.settings.storage_root

        # Seed a course material record representing an imported listening audio file
        mat_id = f"mat-{uuid4().hex[:8]}"
        now = datetime.now(timezone.utc).isoformat()
        with container.repository.connection() as conn:
            conn.execute(
                """INSERT INTO materials (
                       id, space_id, title, kind, filename, storage_path, chunk_count, created_at, updated_at
                   ) VALUES (?, ?, 'Lecture Track 1', 'audio', 'lecture1.mp3', 'materials/lecture1.mp3', 0, ?, ?)""",
                (mat_id, course_id, now, now),
            )

        audio_before = _list_audio_files(storage_root)

        created = client.post(
            f"/api/v2/courses/{course_id}/specialties/listening",
            json={
                "title": "Campus Library Briefing",
                "audio_material_id": mat_id,
                "transcript_text": "The library opens at eight. Please bring your student card.",
            },
            headers=_auth(owner_token),
        )
        assert created.status_code == 201
        drill = created.json()
        did = drill["id"]
        assert drill["source"] == "material"
        assert drill["audio_material_id"] == mat_id
        assert drill["speeds"] == [0.75, 1.0, 1.25]
        assert drill["shadowing_audio_persistence"] == "never"
        assert len(drill["sentences"]) == 2
        original = client.patch(
            f"/api/v2/courses/{course_id}/specialties/listening/{did}/progress",
            json={"sentence_index": 0, "dictation_text": "The library opens."},
            headers=_auth(owner_token),
        )
        assert original.status_code == 200
        collection = f"/api/v2/courses/{course_id}/specialty-followups"
        task = client.post(
            collection, json={"kind": "listening_drill", "source_id": did, "focus_key": "0"},
            headers=_auth(owner_token),
        ).json()
        path = f"{collection}/{task['id']}"
        assert client.patch(path, json={"attempt_id": did}, headers=_auth(owner_token)).status_code == 400

        # Sentence dictation check + speed switch to 0.75x + text-only shadowing via in-memory PCM16
        monkeypatch.setattr(container.local_stt, "recognize", lambda pcm, sr: "The library opens at eight")
        prog = client.patch(
            f"/api/v2/courses/{course_id}/specialties/listening/{did}/progress",
            json={
                "sentence_index": 0,
                "playback_speed": 0.75,
                "dictation_text": "The library opens at eight.",
                "pcm16_b64": base64.b64encode(b"\x03\x04" * 2000).decode("ascii"),
            },
            headers=_auth(owner_token),
        )
        assert prog.status_code == 200
        updated = prog.json()
        assert updated["current_speed"] == pytest.approx(0.75)
        assert updated["latest_dictation"]["is_exact"] is True
        assert updated["latest_dictation"]["accuracy"] == pytest.approx(1.0)
        assert updated["latest_shadowing"]["score"] == pytest.approx(1.0)
        assert updated["latest_shadowing"]["is_estimate"] is True
        assert updated["latest_shadowing"]["audio_persisted"] is False
        assert updated["completed_count"] == 1
        compared = client.patch(path, json={"attempt_id": did}, headers=_auth(owner_token))
        assert compared.status_code == 200
        assert compared.json()["first"]["answer"] == "The library opens."
        assert compared.json()["second"]["answer"] == "The library opens at eight."
        # G-I14: ZERO microphone audio files created on disk
        assert _list_audio_files(storage_root) == audio_before


# ==================== G7b: Retake Advisor + G-I9 ====================


def test_retake_advisor_deterministic_roi_ranking_and_window_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    app, client, _ = _build_test_app(tmp_path, monkeypatch)
    with client:
        container, owner_token, _ = _setup_owner_and_provider(app)
        course_id = _create_course(container, track_id="ielts")

        resp = client.post(
            f"/api/v2/courses/{course_id}/specialties/retake-advisor",
            json={
                "current_scores": {"listening": 7.0, "reading": 7.5, "writing": 5.5, "speaking": 6.0},
                "target_overall": 7.0,
                "exam_date": "2026-10-15",
                "today": "2026-11-27",
                "full_computer_test_completed": True,
            },
            headers=_auth(owner_token),
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["is_estimate"] is True
        assert body["basis"]["window_days"] == 60
        assert body["basis"]["score_step"] == pytest.approx(0.5)
        assert body["current_overall"] == pytest.approx(6.5)
        assert body["within_window"] is True
        assert body["days_remaining"] == 17
        # Lowest score (writing 5.5 -> 6.5) has largest headroom and lowest marginal difficulty -> ranked #1!
        assert body["recommended_section"] == "writing"
        assert [c["section_id"] for c in body["candidates"]] == ["writing", "speaking", "listening", "reading"]
        assert body["candidates"][0]["delta_needed"] == pytest.approx(1.0)

        # Past 60-day window -> eligible becomes False
        expired = client.post(
            f"/api/v2/courses/{course_id}/specialties/retake-advisor",
            json={
                "current_scores": {"listening": 7.0, "reading": 7.5, "writing": 5.5, "speaking": 6.0},
                "target_overall": 7.0,
                "exam_date": "2026-08-01",
                "today": "2026-11-27",
            },
            headers=_auth(owner_token),
        )
        assert expired.status_code == 200
        assert expired.json()["within_window"] is False
        assert expired.json()["eligible"] is False


# ==================== G7c: Source Cloze Verbatim Validator ====================


def test_source_cloze_saves_verbatim_and_rejects_non_verbatim_answers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    app, client, _ = _build_test_app(tmp_path, monkeypatch)
    with client:
        container, owner_token, _ = _setup_owner_and_provider(app)
        course_id = _create_course(container, track_id="lawmaster", subject_id="civil-law")

        clause_1 = "Article 1. Parties shall perform their contractual obligations in good faith."
        clause_2 = "Article 2. A void agreement produces no binding legal effect from the outset."

        resp = client.post(
            f"/api/v2/courses/{course_id}/specialties/source-cloze",
            json={
                "source_label": "Sample Provisions",
                "source_text": f"{clause_1}\n{clause_2}",
                "candidates": [
                    {"clause_index": 0, "clause_text": clause_1, "answer": "in good faith"},
                    # Non-verbatim paraphrase -> MUST BE REJECTED!
                    {"clause_index": 1, "clause_text": clause_2, "answer": "has zero effect from day one"},
                ],
            },
            headers=_auth(owner_token),
        )
        assert resp.status_code == 201
        body = resp.json()
        assert body["verbatim_check"] is True
        assert body["saved_count"] == 1
        assert body["rejected_count"] == 1
        assert body["cards"][0]["back"] == "in good faith"
        assert "____" in body["cards"][0]["front"]
        assert body["rejected"][0]["candidate_answer"] == "has zero effect from day one"
        assert body["rejected"][0]["reason"] == "not_verbatim_in_clause"

        # Verify DB contains ONLY the verbatim card with card_subtype='source_cloze'
        with container.repository.connection() as conn:
            rows = [
                dict(r)
                for r in conn.execute(
                    "SELECT front, back, card_subtype, source_ref_json FROM review_cards WHERE space_id = ?",
                    (course_id,),
                ).fetchall()
            ]
        assert len(rows) == 1
        assert rows[0]["card_subtype"] == "source_cloze"
        assert rows[0]["back"] == "in good faith"
        assert json.loads(rows[0]["source_ref_json"])["verbatim_verified"] is True

        # Auto-split mode also generates 100% verbatim clause cards
        auto_resp = client.post(
            f"/api/v2/courses/{course_id}/specialties/source-cloze",
            json={
                "source_label": "Auto Split Provisions",
                "source_text": f"{clause_1}\n{clause_2}",
                "save_cards": False,
            },
            headers=_auth(owner_token),
        )
        assert auto_resp.status_code == 201
        auto_body = auto_resp.json()
        assert auto_body["accepted_count"] == 2
        assert auto_body["rejected_count"] == 0
        for card in auto_body["cards"]:
            assert card["back"] in card["source_ref"]["clause_text"]


# ==================== G7c: Syllabus Diff & KP Weight Adjustment ====================


def test_syllabus_diff_code_first_and_kp_weight_boost_and_zeroing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    app, client, _ = _build_test_app(tmp_path, monkeypatch)
    with client:
        container, owner_token, _ = _setup_owner_and_provider(app)
        course_id = _create_course(container, track_id="lawmaster", subject_id="criminal-law")

        now = datetime.now(timezone.utc).isoformat()
        with container.repository.connection() as conn:
            conn.execute(
                """INSERT INTO knowledge_points (
                       id, space_id, name, norm_name, kind, summary, importance, difficulty,
                       assumed, ord, status, created_at, updated_at
                   ) VALUES
                   ('kp-new', ?, 'Digital Asset Theft', 'digital asset theft', 'concept', 's', 'core', 2, 0, 1, 'active', ?, ?),
                   ('kp-old', ?, 'Legacy Telegraph Offenses', 'legacy telegraph offenses', 'concept', 's', 'core', 2, 0, 2, 'active', ?, ?)""",
                (course_id, now, now, course_id, now, now),
            )
            conn.execute(
                """INSERT INTO kp_exam_stats (
                       kp_id, space_id, n_items, score_share, recency_weight, trend, weight, updated_at
                   ) VALUES
                   ('kp-new', ?, 2, 0.2, 0.2, 'flat', 0.20, ?),
                   ('kp-old', ?, 3, 0.3, 0.3, 'flat', 0.30, ?)""",
                (course_id, now, course_id, now),
            )

        diff_resp = client.post(
            f"/api/v2/courses/{course_id}/specialties/syllabus-diff",
            json={
                "old_label": "2026 Syllabus",
                "new_label": "2027 Syllabus",
                "old_text": "1. General Principles\n2. Legacy Telegraph Offenses\n3. Sentencing Rules",
                "new_text": "1. General Principles\n2. Digital Asset Theft\n3. Sentencing Rules and Probation",
            },
            headers=_auth(owner_token),
        )
        assert diff_resp.status_code == 201
        diff_body = diff_resp.json()
        did = diff_body["id"]
        assert diff_body["diff"]["diff_first_in_code"] is True
        assert any("Digital Asset Theft" in line for line in diff_body["diff"]["added"])
        assert any("Legacy Telegraph Offenses" in line for line in diff_body["diff"]["removed"])
        assert len(diff_body["diff"]["modified"]) == 1
        assert diff_body["synthesis"]["recommended_weights"]["new_boost"] == pytest.approx(1.35)
        assert diff_body["synthesis"]["recommended_weights"]["removed_weight"] == pytest.approx(0.0)

        apply_resp = client.post(
            f"/api/v2/courses/{course_id}/specialties/syllabus-diff/{did}/apply-weights",
            json={},
            headers=_auth(owner_token),
        )
        assert apply_resp.status_code == 200
        applied = apply_resp.json()
        assert applied["applied_weights"] is True

        with container.repository.connection() as conn:
            weights = {
                row["kp_id"]: float(row["weight"])
                for row in conn.execute(
                    "SELECT kp_id, weight FROM kp_exam_stats WHERE space_id = ?",
                    (course_id,),
                ).fetchall()
            }
        # Track lawmaster new_boost=1.35 -> 0.20 * 1.35 = 0.27; removed_weight=0.0 -> 0.0
        assert weights["kp-new"] == pytest.approx(0.27)
        assert weights["kp-old"] == pytest.approx(0.0)


# ==================== G7c: Case Template Whiteboard Blocks ====================


def test_case_template_builds_valid_whiteboard_blocks_from_track_steps(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    app, client, _ = _build_test_app(tmp_path, monkeypatch)
    with client:
        container, owner_token, _ = _setup_owner_and_provider(app)
        law_course = _create_course(container, track_id="lawmaster", subject_id="criminal-law")
        primary_course = _create_course(container, track_id="k12-primary", subject_id="math")

        resp = client.post(
            f"/api/v2/courses/{law_course}/specialties/case-template",
            json={
                "title": "Property Dispute Walkthrough",
                "case_text": "Party A transferred goods to Party B without written authorization.",
                "step_inputs": {"facts": "Transfer occurred on May 1 without consent."},
            },
            headers=_auth(owner_token),
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["step_count"] == 4
        assert [s["id"] for s in body["steps"]] == ["facts", "norms", "subsumption", "conclusion"]
        assert body["completed_steps"] == 1

        # Verify every generated board_action passes classroom validate_board
        board_state: dict[str, dict[str, Any]] = {}
        for action in body["board_actions"]:
            assert validate_board(LspEvent(type="board", data=action), board_state) is True

        # Track without case_template module returns 400 module_not_enabled
        denied = client.post(
            f"/api/v2/courses/{primary_course}/specialties/case-template",
            json={"title": "Not Enabled"},
            headers=_auth(owner_token),
        )
        assert denied.status_code == 400
        assert denied.json()["code"] == "module_not_enabled"


# ==================== G7a: Printable Error Book + QR SVG ====================


def test_printable_error_book_includes_blank_space_and_valid_qr_svgs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    app, client, _ = _build_test_app(tmp_path, monkeypatch)
    with client:
        container, owner_token, _ = _setup_owner_and_provider(app)
        course_id = _create_course(container, name="Algebra I", track_id="k12-junior", subject_id="math")

        now = datetime.now(timezone.utc).isoformat()
        with container.repository.connection() as conn:
            conn.execute(
                """INSERT INTO knowledge_points (
                       id, space_id, name, norm_name, kind, summary, importance, difficulty,
                       assumed, ord, status, created_at, updated_at
                   ) VALUES ('kp-eq', ?, 'Linear Equations', 'linear equations', 'skill', 's', 'core', 2, 0, 1, 'active', ?, ?)""",
                (course_id, now, now),
            )
            conn.execute(
                """INSERT INTO item_bank (
                       id, space_id, kp_id, origin, purpose, type, difficulty, item_json, verify_status, reserved, created_at
                   ) VALUES ('item-1', ?, 'kp-eq', 'generated', 'practice', 'steps', 2, ?, 'verified', 0, ?)""",
                (
                    course_id,
                    json.dumps({"stem": "Solve 2x + 5 = 17 step by step.", "answer": "6", "solution": "2x = 12 -> x = 6"}),
                    now,
                ),
            )
            conn.execute(
                """INSERT INTO evidence (
                       id, space_id, kp_id, item_ref, source, verdict, hint_level,
                       p_before, p_after, detail_json, created_at
                   ) VALUES ('ev-1', ?, 'kp-eq', 'item-1', 'practice', 'incorrect', 0, 0.5, 0.35, '{}', ?)""",
                (course_id, now),
            )
            conn.execute(
                """INSERT INTO review_cards (
                       id, space_id, kp_id, kind, front, back, item_ref, fsrs_json,
                       due_at, state, card_subtype, source_ref_json, created_at, updated_at
                   ) VALUES ('card-1', ?, 'kp-eq', 'item', 'Solve 2x + 5 = 17', '2x = 12 -> x = 6', 'item-1', '{}', ?, 'active', 'standard', '{}', ?, ?)""",
                (course_id, now, now, now),
            )

        resp = client.get(
            f"/api/v2/courses/{course_id}/specialties/error-book-print",
            headers=_auth(owner_token),
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["print_mode"] == "html_print_stylesheet"
        assert body["item_count"] == 1
        item = body["items"][0]
        assert item["item_id"] == "item-1"
        assert item["blank_space"]["lines"] == 10
        assert item["blank_space"]["min_height_mm"] == 80
        assert f"/courses/{course_id}/mistakes?" in item["deep_link"]
        assert item["qr_svg"].startswith('<svg xmlns="http://www.w3.org/2000/svg"')
        assert item["qr_svg"].endswith("</svg>")
        assert len(item["qr_modules"]) >= 21
        assert body["answer_key"][0]["solution"] == "2x = 12 -> x = 6"


# ==================== Seven-Track End-to-End Specialty Workflows ====================


def test_cet4_dictation_missing_word_segment_replay_and_48h_new_audio_retest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.specialties.followups import schedule_followup

    app, client, _ = _build_test_app(tmp_path, monkeypatch)
    with client:
        container, owner_token, _ = _setup_owner_and_provider(app)
        course_id = _create_course(container, track_id="cet4", subject_id="listening")
        now = datetime.now(timezone.utc).isoformat()
        with container.repository.connection() as conn:
            conn.executemany(
                """INSERT INTO materials (id, space_id, title, kind, filename, storage_path, chunk_count, created_at, updated_at)
                   VALUES (?, ?, ?, 'audio', ?, ?, 0, ?, ?)""",
                [
                    ("audio-1", course_id, "Notice A", "notice1.wav", "materials/notice1.wav", now, now),
                    ("audio-2", course_id, "Notice B", "notice2.wav", "materials/notice2.wav", now, now),
                ],
            )

        drill1 = client.post(
            f"/api/v2/courses/{course_id}/specialties/listening",
            json={
                "title": "Campus Notice 1",
                "audio_material_id": "audio-1",
                "sentences": [
                    {"text": "Please meet outside the student center at two.", "start_ms": 1200, "end_ms": 5400},
                ],
            },
            headers=_auth(owner_token),
        ).json()
        did1 = drill1["id"]
        assert drill1["sentences"][0]["start_ms"] == 1200
        assert drill1["sentences"][0]["end_ms"] == 5400

        # 1. Miss key word -> locate missing_tokens -> replay original segment at 0.75x -> correct
        missed = client.patch(
            f"/api/v2/courses/{course_id}/specialties/listening/{did1}/progress",
            json={"sentence_index": 0, "dictation_text": "Please meet outside the center at two."},
            headers=_auth(owner_token),
        ).json()
        assert "student" in missed["latest_dictation"]["missing_tokens"]
        assert missed["latest_dictation"]["is_exact"] is False

        # Schedule 48h followup before new-audio retest
        task = schedule_followup(
            container.repository, course_id, "listening_drill", did1, "0",
            today=date(2026, 11, 20), delay_days=2,
        )
        assert task["due_on"] == "2026-11-22"
        assert task["first"]["start_ms"] == 1200
        assert task["first"]["audio_material_id"] == "audio-1"
        assert not list_due_followups(container.repository, today=date(2026, 11, 21))
        assert [t["id"] for t in list_due_followups(container.repository, today=date(2026, 11, 22))] == [task["id"]]

        # Correct after segment replay on original audio
        corrected = client.patch(
            f"/api/v2/courses/{course_id}/specialties/listening/{did1}/progress",
            json={"sentence_index": 0, "playback_speed": 0.75, "dictation_text": "Please meet outside the student center at two."},
            headers=_auth(owner_token),
        ).json()
        assert corrected["latest_dictation"]["is_exact"] is True

        # 48h later: retest with a DIFFERENT audio material (new audio!)
        drill2 = client.post(
            f"/api/v2/courses/{course_id}/specialties/listening",
            json={
                "title": "Campus Notice 2 (New Audio)",
                "audio_material_id": "audio-2",
                "sentences": [
                    {"text": "Meet near the north library doors at three.", "start_ms": 0, "end_ms": 4200},
                ],
            },
            headers=_auth(owner_token),
        ).json()
        did2 = drill2["id"]
        client.patch(
            f"/api/v2/courses/{course_id}/specialties/listening/{did2}/progress",
            json={"sentence_index": 0, "dictation_text": "Meet near the north library doors at three."},
            headers=_auth(owner_token),
        )
        completed = client.patch(
            f"/api/v2/courses/{course_id}/specialty-followups/{task['id']}",
            json={"attempt_id": did2},
            headers=_auth(owner_token),
        )
        assert completed.status_code == 200
        body = completed.json()
        assert body["second"]["is_new_audio"] is True
        assert body["second"]["audio_material_id"] == "audio-2"
        assert body["second"]["audio_material_id"] != body["first"]["audio_material_id"]
        assert body["second"]["score"] == pytest.approx(1.0)


def test_cet6_translation_compare_one_concrete_diff_then_translate_new_sentence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    v1_json = json.dumps({
        "dimensions": [
            {"id": "semantic_precision", "score": 10.0, "band": "中高档", "evidence_quotes": ["The library gives books."], "feedback": "Missing purpose clause."},
            {"id": "english_restructuring", "score": 10.0, "band": "中高档", "evidence_quotes": ["The library gives books."], "feedback": "Basic phrasing."},
            {"id": "accuracy_register", "score": 9.0, "band": "中档", "evidence_quotes": ["gives books"], "feedback": "Use lends instead of gives."},
        ],
        "strengths": ["Basic subject-verb order"],
        "priority_improvements": ["Replace gives with lends and state the purpose clause"],
        "sentence_rewrites": [],
        "full_rewrite": "The library lends books to support independent study.",
    })
    v2_json = json.dumps({
        "dimensions": [
            {"id": "semantic_precision", "score": 13.0, "band": "高档", "evidence_quotes": ["The library lends books to support independent study."], "feedback": "Full meaning preserved."},
            {"id": "english_restructuring", "score": 13.0, "band": "高档", "evidence_quotes": ["The library lends books to support independent study."], "feedback": "Natural English syntax."},
            {"id": "accuracy_register", "score": 14.0, "band": "高档", "evidence_quotes": ["lends books"], "feedback": "Accurate verb choice."},
        ],
        "strengths": ["Precise verb choice and complete clause"],
        "priority_improvements": [],
        "sentence_rewrites": [],
        "full_rewrite": "The library lends books to support independent study.",
    })
    new_sentence_json = json.dumps({
        "dimensions": [
            {"id": "semantic_precision", "score": 14.0, "band": "高档", "evidence_quotes": ["The museum opens early to welcome visiting students."], "feedback": "Accurate transfer."},
            {"id": "english_restructuring", "score": 13.0, "band": "高档", "evidence_quotes": ["The museum opens early to welcome visiting students."], "feedback": "Smooth."},
            {"id": "accuracy_register", "score": 13.0, "band": "高档", "evidence_quotes": ["welcome visiting students"], "feedback": "Idiomatic."},
        ],
        "strengths": ["Transfers purpose structure to a new sentence"],
        "priority_improvements": [],
        "sentence_rewrites": [],
        "full_rewrite": "The museum opens early to welcome visiting students.",
    })
    app, client, _ = _build_test_app(
        tmp_path,
        monkeypatch,
        scripts=[
            Script((StreamChunk(text=v1_json, finish_reason="stop"),)),
            Script((StreamChunk(text=v2_json, finish_reason="stop"),)),
            Script((StreamChunk(text=new_sentence_json, finish_reason="stop"),)),
        ],
    )
    with client:
        container, owner_token, _ = _setup_owner_and_provider(app)
        course_id = _create_course(container, track_id="cet6", subject_id="translation")
        v1 = client.post(
            f"/api/v2/courses/{course_id}/specialties/rubric-grade",
            json={"mode": "translation", "prompt_text": "图书馆借出图书以支持自主学习。", "submission_text": "The library gives books."},
            headers=_auth(owner_token),
        ).json()
        v2 = client.post(
            f"/api/v2/courses/{course_id}/specialties/rubric-grade",
            json={
                "mode": "translation",
                "prompt_text": "图书馆借出图书以支持自主学习。",
                "submission_text": "The library lends books to support independent study.",
                "revision_of_id": v1["id"],
            },
            headers=_auth(owner_token),
        ).json()
        assert v2["revision_diff"]["improved"] is True
        assert v2["revision_diff"]["overall_delta"] > 0
        assert v2["revision_diff"]["text_diff"]["changed_ratio"] > 0
        # Transfer to a genuinely new sentence
        new_sent = client.post(
            f"/api/v2/courses/{course_id}/specialties/rubric-grade",
            json={
                "mode": "translation",
                "prompt_text": "博物馆提前开放以迎接来访学生。",
                "submission_text": "The museum opens early to welcome visiting students.",
            },
            headers=_auth(owner_token),
        )
        assert new_sent.status_code == 201
        assert new_sent.json()["revision_diff"] is None


def test_lawmaster_variant_case_separately_scores_reasoning_correctness_and_completeness(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    variant_grade_json = json.dumps({
        "dimensions": [
            {"id": "norm_accuracy", "score": 13.5, "band": "高档", "evidence_quotes": ["Apply the 2026 revised rule allowing 10 days."], "feedback": "Correct active rule version."},
            {"id": "key_points_coverage", "score": 9.0, "band": "中档", "evidence_quotes": ["Apply the 2026 revised rule allowing 10 days."], "feedback": "Missing explicit conclusion step."},
            {"id": "subsumption_reasoning", "score": 13.0, "band": "高档", "evidence_quotes": ["The request was filed after the effective date."], "feedback": "Sound fact-to-rule mapping."},
            {"id": "terminology_structure", "score": 11.0, "band": "中档", "evidence_quotes": ["Apply the 2026 revised rule allowing 10 days."], "feedback": "Clear structure."},
        ],
        "strengths": ["Sound rule selection and subsumption"],
        "priority_improvements": ["Complete the final conclusion step"],
        "sentence_rewrites": [],
        "full_rewrite": "Full four-step analysis.",
    })
    app, client, _ = _build_test_app(
        tmp_path, monkeypatch, scripts=[Script((StreamChunk(text=variant_grade_json, finish_reason="stop"),))],
    )
    with client:
        container, owner_token, _ = _setup_owner_and_provider(app)
        course_id = _create_course(container, track_id="lawmaster", subject_id="civil-law")

        # Partial completeness (3/4 steps filled) vs full completeness (4/4 steps filled) on variant case
        partial_tpl = client.post(
            f"/api/v2/courses/{course_id}/specialties/case-template",
            json={
                "title": "Variant Rule Case",
                "case_text": "Request filed after the 2026 effective date with no prior overdue record.",
                "step_inputs": {
                    "facts": "The request was filed after the effective date.",
                    "norms": "Apply the 2026 revised rule allowing 10 days.",
                    "subsumption": "Because the date is after revision, the 10-day rule governs.",
                },
            },
            headers=_auth(owner_token),
        ).json()
        assert (partial_tpl["completed_steps"], partial_tpl["step_count"]) == (3, 4)

        graded = client.post(
            f"/api/v2/courses/{course_id}/specialties/rubric-grade",
            json={
                "mode": "subjective",
                "prompt_text": "Variant case: analyze applicable rule version and loan period.",
                "submission_text": "The request was filed after the effective date. Apply the 2026 revised rule allowing 10 days.",
            },
            headers=_auth(owner_token),
        ).json()
        dims = {d["id"]: d["score"] for d in graded["scores"]["dimensions"]}
        # Reasoning correctness (norm_accuracy & subsumption_reasoning) scored separately from completeness (key_points_coverage)!
        assert dims["norm_accuracy"] == pytest.approx(13.5)
        assert dims["subsumption_reasoning"] == pytest.approx(13.0)
        assert dims["key_points_coverage"] == pytest.approx(9.0)
        assert dims["norm_accuracy"] != dims["key_points_coverage"]

        complete_tpl = client.post(
            f"/api/v2/courses/{course_id}/specialties/case-template",
            json={
                "title": "Variant Rule Case",
                "case_text": "Request filed after the 2026 effective date with no prior overdue record.",
                "step_inputs": {
                    "facts": "Filed after effective date.",
                    "norms": "2026 revised 10-day rule.",
                    "subsumption": "Facts fall within revised rule.",
                    "conclusion": "Borrowing period is 10 days.",
                },
            },
            headers=_auth(owner_token),
        ).json()
        assert (complete_tpl["completed_steps"], complete_tpl["step_count"]) == (4, 4)
