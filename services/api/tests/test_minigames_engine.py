from __future__ import annotations

import asyncio
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_container
from app.core.config import Settings
from app.core.errors import CodedValueError
from app.llm.gateway import LLMGateway
from app.main import create_app
from app.providers.base import StreamChunk
from app.repositories.mixins.common import utcnow
from app.repositories.mixins.minigames import ensure_minigame_table
from app.services import provider_registry
from app.services.provider_registry import ProviderRegistryService
from app.services.repository import SQLiteRepository
from app.services.vault import VaultService
from app.teaching.minigames import (
    MinigameEngine,
    MinigameSubmitRequest,
    grade_minigame,
    validate_minigame_spec,
)
from fakes.fake_llm import Script, ScriptedProvider


def _seed_course_with_kp(
    repository: SQLiteRepository,
    *,
    with_bank_items: bool = True,
) -> tuple[str, str]:
    space_id = f"sp_{uuid4().hex[:10]}"
    kp_id = f"kp_{uuid4().hex[:10]}"
    mat_id = f"mat_{uuid4().hex[:10]}"
    now = utcnow().isoformat()

    with repository.connection() as conn:
        ensure_minigame_table(conn)
        conn.execute(
            """INSERT INTO study_spaces (id, name, topic, goal, created_at, updated_at)
               VALUES (?, 'Cell Biology 101', 'Cell Structure', 'Master cellular structures', ?, ?)""",
            (space_id, now, now),
        )
        conn.execute(
            """INSERT INTO materials (
                   id, space_id, title, kind, filename, storage_path,
                   role, parse_status, created_at, updated_at
               ) VALUES (?, ?, 'Cell Notes', 'document', 'cells.md', 'cells.md', 'textbook', 'ready', ?, ?)""",
            (mat_id, space_id, now, now),
        )
        conn.execute(
            """INSERT INTO chunks (
                   id, space_id, material_id, page_no, title, locator,
                   sparse_terms, dense_vector, metadata_json, content, created_at
               ) VALUES (?, ?, ?, 1, 'Organelles', 'p.1',
                         'mitochondria ribosome lysosome chloroplast', '[]', '{}',
                         'Mitochondria synthesize ATP via cellular respiration. Ribosomes translate mRNA into polypeptide chains. Lysosomes digest macromolecules using hydrolytic enzymes. Chloroplasts capture light energy for photosynthesis.',
                         ?)""",
            (f"chk_{uuid4().hex[:10]}", space_id, mat_id, now),
        )
        conn.execute(
            """INSERT INTO knowledge_points (
                   id, space_id, name, norm_name, kind, summary, importance, difficulty,
                   ord, source_refs_json, status, created_at, updated_at
               ) VALUES (?, ?, 'Organelle Functions', 'organelle functions', 'concept',
                         'Core roles of mitochondria, ribosomes, lysosomes, and chloroplasts.',
                         'core', 2, 1, ?, 'active', ?, ?)""",
            (
                kp_id,
                space_id,
                json.dumps([{"material_id": mat_id, "page_no": 1}]),
                now,
                now,
            ),
        )
        conn.execute(
            """INSERT INTO course_enrollment (space_id, enrollment_json, interview_status, placement_status, updated_at)
               VALUES (?, ?, 'done', 'done', ?)""",
            (space_id, json.dumps({"self_level": "basic", "session_minutes": 25}), now),
        )

        if with_bank_items:
            bank_defs = [
                (
                    "Which organelle synthesizes ATP through cellular respiration?",
                    [{"key": "A", "text": "Mitochondria"}, {"key": "B", "text": "Ribosome"}, {"key": "C", "text": "Golgi apparatus"}],
                    "A",
                    "Mitochondria generate ATP via oxidative phosphorylation.",
                ),
                (
                    "Which structure translates mRNA into polypeptide chains?",
                    [{"key": "A", "text": "Lysosome"}, {"key": "B", "text": "Ribosome"}, {"key": "C", "text": "Vacuole"}],
                    "B",
                    "Ribosomes catalyze peptide bond formation from mRNA templates.",
                ),
                (
                    "Which organelle digests worn-out cellular components with hydrolytic enzymes?",
                    [{"key": "A", "text": "Chloroplast"}, {"key": "B", "text": "Nucleolus"}, {"key": "C", "text": "Lysosome"}],
                    "C",
                    "Lysosomes contain acid hydrolases for intracellular digestion.",
                ),
                (
                    "Which organelle captures light energy to drive photosynthesis?",
                    [{"key": "A", "text": "Chloroplast"}, {"key": "B", "text": "Peroxisome"}, {"key": "C", "text": "Centrosome"}],
                    "A",
                    "Chloroplasts house thylakoid membranes that convert light energy.",
                ),
            ]
            for stem, options, ans, sol in bank_defs:
                item_payload = {
                    "type": "choice",
                    "stem": stem,
                    "options": options,
                    "answer": ans,
                    "solution": sol,
                }
                conn.execute(
                    """INSERT INTO item_bank (
                           id, space_id, kp_id, origin, purpose, type, difficulty,
                           item_json, verify_status, reserved, created_at
                       ) VALUES (?, ?, ?, 'generated', 'check', 'choice', 1, ?, 'verified', 0, ?)""",
                    (f"ib_{uuid4().hex[:10]}", space_id, kp_id, json.dumps(item_payload), now),
                )

    return space_id, kp_id


def _build_gateway(
    settings: Settings,
    repository: SQLiteRepository,
    monkeypatch: pytest.MonkeyPatch,
    *scripts: Script,
) -> LLMGateway:
    vault = VaultService(settings, repository)
    vault.bootstrap()
    registry = ProviderRegistryService(repository, vault)
    provider = ScriptedProvider(*scripts)
    monkeypatch.setattr(provider_registry, "build_provider_adapter", lambda *_a, **_kw: provider)
    registry.save_connection(preset_id="bigmodel", api_key="isolated-minigame-test-key")
    return LLMGateway(registry)


def test_validate_minigame_spec_strips_private_answers_and_shuffles_all_five_mechanics() -> None:
    # 1. concept_match
    pub_m, priv_m = validate_minigame_spec({
        "mechanic": "concept_match",
        "title": "Organelle Pairing",
        "prompt": "Pair each organelle with its primary biochemical role.",
        "left_items": [
            {"id": "L1", "text": "Mitochondria"},
            {"id": "L2", "text": "Ribosome"},
            {"id": "L3", "text": "Lysosome"},
        ],
        "right_items": [
            {"id": "R1", "text": "ATP synthesis"},
            {"id": "R2", "text": "Polypeptide translation"},
            {"id": "R3", "text": "Hydrolytic digestion"},
            {"id": "R4", "text": "Spindle fiber anchoring"},
        ],
        "reference": {"pairs": {"L1": "R1", "L2": "R2", "L3": "R3"}},
        "explanation": "Each organelle maps to one biochemical pathway.",
    })
    assert "reference" not in pub_m and "pairs" not in pub_m
    assert priv_m["pairs"] == {"L1": "R1", "L2": "R2", "L3": "R3"}
    assert [x["id"] for x in pub_m["right_items"][:3]] != ["R1", "R2", "R3"]

    # 2. sequence_order (input already in target order MUST be deterministically deranged)
    pub_s, priv_s = validate_minigame_spec({
        "mechanic": "sequence_order",
        "title": "Mitosis Stages",
        "prompt": "Place the mitotic phases in chronological order.",
        "steps": [
            {"id": "S1", "text": "Prophase chromatin condensation"},
            {"id": "S2", "text": "Metaphase equatorial alignment"},
            {"id": "S3", "text": "Anaphase sister chromatid separation"},
            {"id": "S4", "text": "Telophase nuclear envelope reformation"},
        ],
        "reference": {"ordered_ids": ["S1", "S2", "S3", "S4"]},
    })
    assert "reference" not in pub_s and "ordered_ids" not in pub_s
    assert [s["id"] for s in pub_s["steps"]] != ["S1", "S2", "S3", "S4"]
    assert priv_s["ordered_ids"] == ["S1", "S2", "S3", "S4"]

    # 3. bucket_sort
    pub_b, priv_b = validate_minigame_spec({
        "mechanic": "bucket_sort",
        "title": "Membrane Transport",
        "prompt": "Classify each transport process by energy requirement.",
        "buckets": [
            {"id": "B1", "label": "Passive transport"},
            {"id": "B2", "label": "Active transport"},
        ],
        "cards": [
            {"id": "C1", "text": "Simple O2 diffusion"},
            {"id": "C2", "text": "Aquaporin osmosis"},
            {"id": "C3", "text": "Sodium-potassium ATPase pump"},
            {"id": "C4", "text": "Proton-pump H+ extrusion"},
        ],
        "reference": {"assignments": {"C1": "B1", "C2": "B1", "C3": "B2", "C4": "B2"}},
    })
    assert "assignments" not in pub_b
    assert priv_b["assignments"]["C3"] == "B2"

    # 4. spot_error + anti-leak rejection
    pub_e, priv_e = validate_minigame_spec({
        "mechanic": "spot_error",
        "title": "Transcription Check",
        "prompt": "Find the flawed statement and pick the accurate correction.",
        "lines": [
            {"id": "N1", "line_no": 1, "text": "RNA polymerase binds the promoter region."},
            {"id": "N2", "line_no": 2, "text": "RNA nucleotides incorporate thymine opposite adenine."},
            {"id": "N3", "line_no": 3, "text": "The nascent transcript elongates in the 5' to 3' direction."},
        ],
        "fixes": [
            {"key": "A", "text": "RNA incorporates uracil opposite adenine."},
            {"key": "B", "text": "Elongation runs strictly 3' to 5'."},
        ],
        "reference": {"error_line_id": "N2", "fix_key": "A"},
    })
    assert "error_line_id" not in pub_e
    assert priv_e == {"error_line_id": "N2", "fix_key": "A"}

    with pytest.raises(ValueError, match="leaks"):
        validate_minigame_spec({
            "mechanic": "spot_error",
            "title": "Leaky",
            "prompt": "Choose answer is A because RNA incorporates uracil opposite adenine.",
            "lines": [
                {"id": "N1", "text": "Line 1"},
                {"id": "N2", "text": "Line 2"},
                {"id": "N3", "text": "Line 3"},
            ],
            "fixes": [
                {"key": "A", "text": "RNA incorporates uracil opposite adenine."},
                {"key": "B", "text": "Other fix."},
            ],
            "reference": {"error_line_id": "N2", "fix_key": "A"},
        })

    # 5. speed_blitz
    pub_q, priv_q = validate_minigame_spec({
        "mechanic": "speed_blitz",
        "title": "Cell Blitz",
        "prompt": "Pick the right option.",
        "rounds": [
            {"id": "Q1", "stem": "ATP producer?", "options": [{"key": "A", "text": "Mitochondria"}, {"key": "B", "text": "Wall"}], "answer": "A"},
            {"id": "Q2", "stem": "Protein builder?", "options": [{"key": "A", "text": "Ribosome"}, {"key": "B", "text": "Pore"}], "answer": "A"},
            {"id": "Q3", "stem": "Digestive sac?", "options": [{"key": "A", "text": "Cilia"}, {"key": "B", "text": "Lysosome"}], "answer": "B"},
        ],
    })
    assert all("answer" not in r for r in pub_q["rounds"])
    assert priv_q["answers"] == {"Q1": "A", "Q2": "A", "Q3": "B"}


def test_instant_bank_assembly_and_blitz_grading_updates_bkt_fsrs_and_xp(
    isolated_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repository = SQLiteRepository(isolated_settings)
    space_id, kp_id = _seed_course_with_kp(repository, with_bank_items=True)
    gateway = _build_gateway(isolated_settings, repository, monkeypatch)
    engine = MinigameEngine(repository, gateway)

    # Launch speed_blitz purely from verified item_bank (0 LLM calls!)
    session = asyncio.run(engine.launch(space_id, kp_id=kp_id, mechanic="speed_blitz"))
    assert session.verify_status == "verified"
    assert session.mechanic == "speed_blitz"
    assert session.total_rounds == 4
    assert session.revealed_solution is None

    # Fetch private answers from DB to simulate 3 correct in a row + 1 wrong
    with repository.connection() as conn:
        raw_priv = json.loads(
            conn.execute("SELECT private_ref_json FROM minigame_sessions WHERE id = ?", (session.id,)).fetchone()[0],
        )
    answers = raw_priv["answers"]
    rounds = session.public_spec["rounds"]

    # Round 0, 1, 2 correct -> streak hits 3 -> avatar_oneshot == "surprise"
    for r_idx in range(3):
        rid = rounds[r_idx]["id"]
        res = engine.submit(
            session.id,
            MinigameSubmitRequest(submission={"choice": answers[rid]}, round_index=r_idx),
        )
        assert res.verdict == "correct"
        assert res.streak == r_idx + 1
        if r_idx == 2:
            assert res.avatar_oneshot == "surprise"

    # Final round 3: submit wrong option -> schedules FSRS review card for that missed item & records BKT evidence
    last_round = rounds[3]
    wrong_key = next(opt["key"] for opt in last_round["options"] if opt["key"] != answers[last_round["id"]])
    final_res = engine.submit(
        session.id,
        MinigameSubmitRequest(submission={"choice": wrong_key}, round_index=3),
    )
    assert final_res.status == "completed"
    assert final_res.hits == 3
    assert final_res.total == 4
    assert final_res.verdict == "partial"
    assert final_res.combo_max == 3
    assert final_res.mastery_delta is not None
    assert final_res.revealed_solution is not None

    with repository.connection() as conn:
        ev_count = conn.execute(
            "SELECT COUNT(*) FROM evidence WHERE space_id = ? AND kp_id = ?",
            (space_id, kp_id),
        ).fetchone()[0]
        review_count = conn.execute(
            "SELECT COUNT(*) FROM review_cards WHERE space_id = ? AND kp_id = ?",
            (space_id, kp_id),
        ).fetchone()[0]
    assert ev_count == 4
    assert review_count == 1

    # Next auto launch rotates to concept_match from verified bank!
    match_session = asyncio.run(engine.launch(space_id, kp_id=kp_id, mechanic="auto"))
    assert match_session.mechanic == "concept_match"
    with repository.connection() as conn:
        match_priv = json.loads(
            conn.execute("SELECT private_ref_json FROM minigame_sessions WHERE id = ?", (match_session.id,)).fetchone()[0],
        )

    clean_res = engine.submit(
        match_session.id,
        MinigameSubmitRequest(submission={"pairs": match_priv["pairs"]}),
    )
    assert clean_res.verdict == "correct"
    assert clean_res.status == "completed"
    assert clean_res.score == 100
    assert clean_res.avatar_oneshot == "celebrate"
    assert clean_res.xp_awarded > 0
    assert clean_res.mastery_delta is not None
    assert clean_res.mastery_delta.p_after > clean_res.mastery_delta.p_before


@pytest.mark.parametrize("correct", [True, False])
def test_minigame_grade_rolls_back_if_session_update_fails(
    isolated_settings: Settings,
    correct: bool,
) -> None:
    container = get_container()
    repository = container.repository
    space_id, kp_id = _seed_course_with_kp(repository, with_bank_items=False)
    engine = MinigameEngine(repository, container.gateway)
    game_id = str(uuid4())
    expected = {"l1": "r1", "l2": "r2"}
    repository.create_minigame_session(
        game_id=game_id,
        space_id=space_id,
        kp_id=kp_id,
        mechanic="concept_match",
        verify_status="verified",
        public_spec={
            "title": "Match each organelle with its role",
            "left_items": [{"id": "l1", "text": "Ribosome"}, {"id": "l2", "text": "Lysosome"}],
            "right_items": [{"id": "r1", "text": "Protein synthesis"}, {"id": "r2", "text": "Digestion"}],
        },
        private_ref={"pairs": expected},
    )
    submitted = expected if correct else {"l1": "r2", "l2": "r1"}
    request = MinigameSubmitRequest(submission={"pairs": submitted})

    with repository.connection() as conn:
        conn.execute(
            """CREATE TRIGGER reject_test_grade BEFORE UPDATE ON minigame_sessions
               BEGIN SELECT RAISE(ABORT, 'test session update failed'); END""",
        )

    def stored_effects() -> tuple[int, int, int, int]:
        with repository.connection() as conn:
            return (
                conn.execute("SELECT COUNT(*) FROM evidence WHERE space_id = ?", (space_id,)).fetchone()[0],
                conn.execute("SELECT COUNT(*) FROM kp_mastery WHERE space_id = ?", (space_id,)).fetchone()[0],
                conn.execute("SELECT COUNT(*) FROM review_cards WHERE space_id = ?", (space_id,)).fetchone()[0],
                conn.execute("SELECT COALESCE(SUM(delta), 0) FROM xp_events WHERE space_id = ?", (space_id,)).fetchone()[0],
            )

    with pytest.raises(sqlite3.IntegrityError, match="test session update failed"):
        engine.submit(game_id, request)
    assert stored_effects() == (0, 0, 0, 0)
    assert engine.get_view(game_id).status == "active"

    with repository.connection() as conn:
        conn.execute("DROP TRIGGER reject_test_grade")
    start = Barrier(2, timeout=10)

    def retry():
        start.wait()
        return engine.submit(game_id, request)

    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(retry)
        second = executor.submit(retry)
        results = [first.result(), second.result()]

    assert sum(result.mastery_delta is not None for result in results) == 1
    attempts = sorted(result.attempts for result in results)
    awarded = sum(result.xp_awarded for result in results)
    assert stored_effects() == (1, 1, int(not correct), awarded)
    if correct:
        assert attempts == [1, 1]
        assert awarded > 0
        assert all(result.status == "completed" for result in results)
    else:
        assert attempts == [1, 2]
        assert all(result.status == "active" for result in results)


def test_blind_verifier_accepts_consistent_game_and_rejects_unverified_game(
    isolated_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repository = SQLiteRepository(isolated_settings)
    space_id, kp_id = _seed_course_with_kp(repository, with_bank_items=False)

    generated_seq = json.dumps({
        "mechanic": "sequence_order",
        "title": "Gene Expression Flow",
        "prompt": "Order the central stages from DNA template to active protein.",
        "steps": [
            {"id": "S1", "text": "RNA polymerase initiates transcription on DNA"},
            {"id": "S2", "text": "Mature mRNA exits nuclear pore to cytoplasm"},
            {"id": "S3", "text": "Ribosome translates codons into polypeptide"},
        ],
        "reference": {"ordered_ids": ["S1", "S2", "S3"]},
        "explanation": "Transcription precedes nuclear export and translation.",
    })
    matching_verify = (
        '<verify><solution>{"ordered_ids":["S1","S2","S3"]}</solution>'
        "<confidence>high</confidence><valid>true</valid><reason>Exact causal chain</reason></verify>"
    )

    gateway_ok = _build_gateway(
        isolated_settings,
        repository,
        monkeypatch,
        Script((StreamChunk(text=f"<minigame>{generated_seq}</minigame>", finish_reason="stop"),)),
        Script((StreamChunk(text=matching_verify, finish_reason="stop"),)),
    )
    engine_ok = MinigameEngine(repository, gateway_ok)
    launched = asyncio.run(engine_ok.launch(space_id, kp_id=kp_id, mechanic="sequence_order"))
    assert launched.verify_status == "verified"
    assert launched.mechanic == "sequence_order"

    # Hint -> wrong first try -> retry clean solve preserves honest first-attempt mastery invariant
    hint_res = engine_ok.submit(launched.id, MinigameSubmitRequest(submission={"ordered_ids": []}, hint_request=True))
    assert hint_res.verdict == "hint"
    assert hint_res.hint_level == 1
    assert hint_res.hint_target_id == "slot-1"
    assert hint_res.avatar_oneshot == "hint"

    wrong_res = engine_ok.submit(
        launched.id,
        MinigameSubmitRequest(submission={"ordered_ids": ["S3", "S2", "S1"]}),
    )
    assert wrong_res.verdict == "incorrect"
    assert wrong_res.status == "active"  # Allows encouraging debug retry!
    assert wrong_res.mastery_delta is not None
    assert wrong_res.mastery_delta.p_after < wrong_res.mastery_delta.p_before

    retry_ok = engine_ok.submit(
        launched.id,
        MinigameSubmitRequest(submission={"ordered_ids": ["S1", "S2", "S3"]}),
    )
    assert retry_ok.verdict == "correct"
    assert retry_ok.status == "completed"
    assert retry_ok.xp_awarded > 0

    # Now verify that an ambiguous/contradicted candidate is REJECTED and NEVER saved!
    ambiguous_seq = json.dumps({
        "mechanic": "sequence_order",
        "title": "Ambiguous Steps",
        "prompt": "Order these overlapping cellular events.",
        "steps": [
            {"id": "S1", "text": "Cytoplasmic enzyme pool fluctuates"},
            {"id": "S2", "text": "Membrane lipid rafts diffuse laterally"},
            {"id": "S3", "text": "Cytoskeletal filaments remodel"},
        ],
        "reference": {"ordered_ids": ["S1", "S2", "S3"]},
    })
    disagreeing_verify = (
        '<verify><solution>{"ordered_ids":["S2","S1","S3"]}</solution>'
        "<confidence>high</confidence><valid>true</valid><reason>Disagrees</reason></verify>"
    )
    gateway_bad = _build_gateway(
        isolated_settings,
        repository,
        monkeypatch,
        # Generation attempt 1 + 2 blind verify failures + Generation attempt 2 + 2 blind verify failures
        Script((StreamChunk(text=f"<minigame>{ambiguous_seq}</minigame>", finish_reason="stop"),)),
        Script((StreamChunk(text=disagreeing_verify, finish_reason="stop"),)),
        Script((StreamChunk(text=disagreeing_verify, finish_reason="stop"),)),
        Script((StreamChunk(text=f"<minigame>{ambiguous_seq}</minigame>", finish_reason="stop"),)),
        Script((StreamChunk(text=disagreeing_verify, finish_reason="stop"),)),
        Script((StreamChunk(text=disagreeing_verify, finish_reason="stop"),)),
    )
    engine_bad = MinigameEngine(repository, gateway_bad)
    with repository.connection() as conn:
        before_sessions = conn.execute("SELECT COUNT(*) FROM minigame_sessions WHERE space_id = ?", (space_id,)).fetchone()[0]

    with pytest.raises(CodedValueError) as exc_info:
        asyncio.run(engine_bad.launch(space_id, kp_id=kp_id, mechanic="sequence_order"))
    assert exc_info.value.code == "minigame_verification_failed"

    with repository.connection() as conn:
        after_sessions = conn.execute("SELECT COUNT(*) FROM minigame_sessions WHERE space_id = ?", (space_id,)).fetchone()[0]
    assert after_sessions == before_sessions


def test_minigame_http_routes_enforce_owner_auth_and_structured_errors(
    isolated_settings: Settings,
) -> None:
    app = create_app()
    client = TestClient(app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 51000))

    container = get_container()
    container.vault.bootstrap()
    token = container.vault.issue_owner_token()
    headers = {"Authorization": f"Bearer {token}"}

    space_id, kp_id = _seed_course_with_kp(container.repository, with_bank_items=True)

    # Unauthenticated request denied (G-I10)
    unauth = client.post(f"/api/v2/courses/{space_id}/minigames/launch", json={"kp_id": kp_id})
    assert unauth.status_code in {401, 403}

    # Authenticated launch succeeds
    launched = client.post(
        f"/api/v2/courses/{space_id}/minigames/launch",
        json={"kp_id": kp_id, "mechanic": "concept_match"},
        headers=headers,
    )
    assert launched.status_code == 200
    body = launched.json()
    game_id = body["id"]
    assert body["mechanic"] == "concept_match"
    assert "pairs" not in body["public_spec"]

    # GET session view
    fetched = client.get(f"/api/v2/minigames/{game_id}", headers=headers)
    assert fetched.status_code == 200
    assert fetched.json()["id"] == game_id

    # Dont-know reveal completes cleanly
    revealed = client.post(
        f"/api/v2/minigames/{game_id}/submit",
        json={"submission": {}, "dont_know": True, "finalize": True},
        headers=headers,
    )
    assert revealed.status_code == 200
    rbody = revealed.json()
    assert rbody["verdict"] == "dont_know"
    assert rbody["status"] == "completed"
    assert rbody["avatar_oneshot"] == "comfort"
    assert "pairs" in rbody["revealed_solution"]

    # Missing lesson returns structured {code, message} (B10)
    missing_lesson = client.post(
        "/api/v2/lessons/missing_lesson_id/minigames/launch",
        json={"mechanic": "auto"},
        headers=headers,
    )
    assert missing_lesson.status_code == 404
    assert missing_lesson.json()["code"] == "lesson_not_found"


def test_grade_minigame_bucket_sort_and_spot_error_exactness() -> None:
    pub_b, priv_b = validate_minigame_spec({
        "mechanic": "bucket_sort",
        "title": "Sort",
        "prompt": "Classify items.",
        "buckets": [{"id": "B1", "label": "Group 1"}, {"id": "B2", "label": "Group 2"}],
        "cards": [
            {"id": "C1", "text": "Item 1"},
            {"id": "C2", "text": "Item 2"},
            {"id": "C3", "text": "Item 3"},
            {"id": "C4", "text": "Item 4"},
        ],
        "reference": {"assignments": {"C1": "B1", "C2": "B1", "C3": "B2", "C4": "B2"}},
    })
    partial = grade_minigame("bucket_sort", pub_b, priv_b, {"assignments": {"C1": "B1", "C2": "B1", "C3": "B1", "C4": "B1"}})
    assert partial["verdict"] == "partial"
    assert partial["hits"] == 2
    assert partial["avatar_oneshot"] == "encourage"

    exact = grade_minigame("bucket_sort", pub_b, priv_b, {"assignments": {"C1": "B1", "C2": "B1", "C3": "B2", "C4": "B2"}})
    assert exact["verdict"] == "correct"
    assert exact["score"] == 100
    assert exact["avatar_oneshot"] == "celebrate"

    pub_e, priv_e = validate_minigame_spec({
        "mechanic": "spot_error",
        "title": "Debug",
        "prompt": "Find the bug.",
        "lines": [
            {"id": "L1", "text": "x = 2"},
            {"id": "L2", "text": "y = x + 3  # claims y == 6"},
            {"id": "L3", "text": "print(y)"},
        ],
        "fixes": [{"key": "A", "text": "y equals 5, not 6"}, {"key": "B", "text": "x equals 0"}],
        "reference": {"error_line_id": "L2", "fix_key": "A"},
    })
    spot_ok = grade_minigame("spot_error", pub_e, priv_e, {"error_line_id": "L2", "fix_key": "a"})
    assert spot_ok["verdict"] == "correct"
    assert spot_ok["score"] == 100
    assert spot_ok["part_outcomes"] == {"line": "correct", "fix": "correct"}


def test_cross_course_isolation_sequential_blitz_and_structural_fsrs_flashcards(
    isolated_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repository = SQLiteRepository(isolated_settings)
    course_a, kp_a = _seed_course_with_kp(repository, with_bank_items=True)
    course_b, _kp_b = _seed_course_with_kp(repository, with_bank_items=True)
    now = utcnow().isoformat()

    foreign_lesson_id = f"les_{uuid4().hex[:10]}"
    ended_lesson_id = f"les_{uuid4().hex[:10]}"
    foreign_deck_id = f"deck_{uuid4().hex[:10]}"
    local_deck_id = f"deck_{uuid4().hex[:10]}"

    with repository.connection() as conn:
        conn.execute(
            """INSERT INTO lessons (id, space_id, status, state_json, board_json, started_at)
               VALUES (?, ?, 'active', '{}', '{}', ?)""",
            (foreign_lesson_id, course_b, now),
        )
        conn.execute(
            """INSERT INTO lessons (id, space_id, status, state_json, board_json, started_at, ended_at)
               VALUES (?, ?, 'done', '{}', '{}', ?, ?)""",
            (ended_lesson_id, course_a, now, now),
        )
        conn.execute(
            """INSERT INTO slide_decks (id, space_id, origin, title, status, slide_count, created_at, updated_at)
               VALUES (?, ?, 'generated', 'Foreign Deck', 'ready', 1, ?, ?)""",
            (foreign_deck_id, course_b, now, now),
        )
        conn.execute(
            """INSERT INTO slide_decks (id, space_id, origin, title, status, slide_count, created_at, updated_at)
               VALUES (?, ?, 'generated', 'Local Deck', 'ready', 1, ?, ?)""",
            (local_deck_id, course_a, now, now),
        )
        conn.execute(
            """INSERT INTO slide_deck_pages (deck_id, space_id, slide_no, title, layout_kind)
               VALUES (?, ?, 1, 'Slide 1', 'bullets')""",
            (local_deck_id, course_a),
        )

    gateway = _build_gateway(isolated_settings, repository, monkeypatch)
    engine = MinigameEngine(repository, gateway)

    # 1a. Cross-course lesson_id rejected with ResourceNotFoundError(lesson_not_found)
    with pytest.raises(CodedValueError) as exc_lesson:
        asyncio.run(engine.launch(course_a, kp_id=kp_a, lesson_id=foreign_lesson_id))
    assert exc_lesson.value.code == "lesson_not_found"
    assert exc_lesson.value.status_code == 404

    # 1b. Ended lesson rejected with CodedValueError(lesson_ended, 409)
    with pytest.raises(CodedValueError) as exc_ended:
        asyncio.run(engine.launch(course_a, kp_id=kp_a, lesson_id=ended_lesson_id))
    assert exc_ended.value.code == "lesson_ended"
    assert exc_ended.value.status_code == 409

    # 1c. Cross-course deck_id & missing slide_no rejected cleanly
    with pytest.raises(CodedValueError) as exc_deck:
        asyncio.run(engine.launch(course_a, kp_id=kp_a, deck_id=foreign_deck_id))
    assert exc_deck.value.code == "deck_not_found"
    assert exc_deck.value.status_code == 404

    with pytest.raises(CodedValueError) as exc_slide:
        asyncio.run(engine.launch(course_a, kp_id=kp_a, deck_id=local_deck_id, slide_no=99))
    assert exc_slide.value.code == "slide_not_found"
    assert exc_slide.value.status_code == 404

    # 2. Speed blitz enforces strict sequential single-round progression (no skipping or overwriting)
    blitz = asyncio.run(engine.launch(course_a, kp_id=kp_a, mechanic="speed_blitz"))
    total_r = len(blitz.public_spec["rounds"])
    assert total_r >= 3

    # Skipping ahead to final round on round 0 is rejected
    with pytest.raises(CodedValueError) as exc_skip:
        engine.submit(
            blitz.id,
            MinigameSubmitRequest(submission={"choice": "A"}, round_index=total_r - 1),
        )
    assert exc_skip.value.code == "invalid_round_index"

    # Miss round 0 intentionally, then attempt to overwrite round 0 or send batch answers
    with repository.connection() as conn:
        priv = json.loads(
            conn.execute("SELECT private_ref_json FROM minigame_sessions WHERE id = ?", (blitz.id,)).fetchone()[0],
        )
    r0 = blitz.public_spec["rounds"][0]
    wrong_key = next(opt["key"] for opt in r0["options"] if opt["key"] != priv["answers"][r0["id"]])
    r0_res = engine.submit(blitz.id, MinigameSubmitRequest(submission={"choice": wrong_key}, round_index=0))
    assert r0_res.verdict == "incorrect"
    assert r0_res.status == "active"

    with pytest.raises(CodedValueError) as exc_overwrite:
        engine.submit(
            blitz.id,
            MinigameSubmitRequest(submission={"choice": priv["answers"][r0["id"]]}, round_index=0),
        )
    assert exc_overwrite.value.code == "invalid_round_index"

    with pytest.raises(CodedValueError) as exc_batch_after:
        engine.submit(
            blitz.id,
            MinigameSubmitRequest(submission={"answers": {r["id"]: "A" for r in blitz.public_spec["rounds"]}}),
        )
    assert exc_batch_after.value.code == "invalid_round_index"

    # 3. Missed bank-assembled structural game (concept_match) schedules kind='flashcard' (item_ref IS NULL)
    match_game = asyncio.run(engine.launch(course_a, kp_id=kp_a, mechanic="concept_match"))
    miss_res = engine.submit(
        match_game.id,
        MinigameSubmitRequest(submission={}, dont_know=True, finalize=True),
    )
    assert miss_res.status == "completed"
    assert miss_res.verdict == "dont_know"

    with repository.connection() as conn:
        card_row = conn.execute(
            """SELECT kind, item_ref, front, back FROM review_cards
               WHERE space_id = ? AND kp_id = ? ORDER BY created_at DESC LIMIT 1""",
            (course_a, kp_a),
        ).fetchone()
    assert card_row is not None
    assert card_row["kind"] == "flashcard"
    assert card_row["item_ref"] is None
    assert "->" in card_row["back"]


def test_live_director_runtime_and_ws_minigame_integration(
    isolated_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.teaching.director import Director
    from app.teaching.lsp_parser import LspEvent
    from app.teaching.runtime import LessonRuntime
    from app.teaching.validators import validate_board

    # 1. Board validator accepts clean minigame block and blocks answer-leaking fields
    blocks: dict[str, dict] = {}
    ok_ev = LspEvent(
        "board",
        {
            "op": "add",
            "id": "mg_demo1",
            "type": "minigame",
            "title": "Match",
            "content": json.dumps({
                "mechanic": "concept_match",
                "title": "Match",
                "prompt": "Pair terms.",
                "left_items": [{"id": "L1", "text": "A"}, {"id": "L2", "text": "B"}, {"id": "L3", "text": "C"}],
                "right_items": [{"id": "R1", "text": "1"}, {"id": "R2", "text": "2"}, {"id": "R3", "text": "3"}],
            }),
        },
    )
    assert validate_board(ok_ev, blocks) is True
    assert "mg_demo1" in blocks

    leak_ev = LspEvent(
        "board",
        {
            "op": "add",
            "id": "mg_leak",
            "type": "minigame",
            "title": "Leak",
            "content": json.dumps({
                "mechanic": "concept_match",
                "title": "Leak",
                "prompt": "Pair terms.",
                "reference": {"pairs": {"L1": "R1"}},
            }),
        },
    )
    assert validate_board(leak_ev, blocks) is False

    # 2. Director triggers MINIGAME on student quick_action AND post-slide deck segment
    plan = {
        "title": "Cell Deck Lesson",
        "deck_id": "deck_demo",
        "objectives": ["Understand organelles"],
        "segments": [{"kp_id": "kp_1", "goal": "Organelles", "keypoints": ["ATP synthesis"]}],
        "items": {},
    }
    d_quick = Director.decide(
        {"stage": "teaching", "seg_idx": 0, "kp_cursor": 0},
        {"type": "quick_action", "kind": "minigame:concept_match", "slide_no": 2},
        {},
        plan,
    )
    assert d_quick.move == "MINIGAME"
    assert d_quick.args == {"mechanic": "concept_match", "slide_no": 2}
    assert d_quick.ask == {"kind": "minigame", "purpose": "minigame"}

    d_auto = Director.decide(
        {"stage": "teaching", "seg_idx": 0, "kp_cursor": 1, "deck_id": "deck_demo"},
        {"type": "beat_done"},
        {},
        plan,
    )
    assert d_auto.move == "MINIGAME"
    assert d_auto.ask == {"kind": "minigame", "purpose": "minigame"}
    assert d_auto.state_patch.get("minigame_segs") == [0]

    # Completing or skipping MINIGAME ask resumes the lesson cleanly without duplicate evidence
    after_auto_state = {
        "stage": "teaching",
        "seg_idx": 0,
        "kp_cursor": 1,
        "deck_id": "deck_demo",
        **d_auto.state_patch,
    }
    d_reply = Director.decide(
        after_auto_state,
        {"type": "ask_reply", "purpose": "minigame", "value": "correct"},
        {},
        plan,
    )
    assert d_reply.move == "TRANSITION"
    assert "evidence" not in d_reply.args
    assert d_reply.state_patch.get("active_ask") is None

    d_skip = Director.decide(
        after_auto_state,
        {"type": "quick_action", "kind": "skip"},
        {},
        plan,
    )
    assert d_skip.move == "TRANSITION"

    # 3. LessonRuntime.step mounts a verified minigame board block & LiveLesson WS grades <=150ms
    app = create_app()
    client = TestClient(app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 51000))
    container = get_container()
    container.vault.bootstrap()
    token = container.vault.issue_owner_token()
    headers = {"Authorization": f"Bearer {token}"}

    space_id, kp_id = _seed_course_with_kp(container.repository, with_bank_items=True)
    now = utcnow().isoformat()
    plan_id = f"pl_{uuid4().hex[:8]}"
    plan_item_id = f"pi_{uuid4().hex[:8]}"
    lesson_plan_id = f"lp_{uuid4().hex[:8]}"
    lesson_id = f"les_{uuid4().hex[:8]}"

    lesson_plan_obj = {
        "title": "Organelle Challenge Lesson",
        "objectives": ["Master organelle roles"],
        "segments": [{"kp_id": kp_id, "goal": "Organelles", "keypoints": ["Core functions"], "sources": []}],
        "items": {},
    }
    with container.repository.connection() as conn:
        conn.execute(
            """INSERT INTO study_plans (id, space_id, version, status, created_at)
               VALUES (?, ?, 1, 'active', ?)""",
            (plan_id, space_id, now),
        )
        conn.execute(
            """INSERT INTO plan_items (id, plan_id, space_id, ord, kind, title, kp_ids_json, est_minutes, status, lesson_id)
               VALUES (?, ?, ?, 1, 'lesson', 'Organelle Challenge', ?, 20, 'active', ?)""",
            (plan_item_id, plan_id, space_id, json.dumps([kp_id]), lesson_id),
        )
        conn.execute(
            """INSERT INTO lesson_plans (id, space_id, plan_item_id, status, plan_json, created_at)
               VALUES (?, ?, ?, 'ready', ?, ?)""",
            (lesson_plan_id, space_id, plan_item_id, json.dumps(lesson_plan_obj), now),
        )
        conn.execute(
            """INSERT INTO lessons (id, space_id, plan_item_id, lesson_plan_id, status, state_json, board_json, started_at)
               VALUES (?, ?, ?, ?, 'active', ?, '{}', ?)""",
            (lesson_id, space_id, plan_item_id, lesson_plan_id, json.dumps({"stage": "teaching", "seg_idx": 0, "kp_cursor": 0}), now),
        )

    invite_script = Script((
        StreamChunk(
            text='<cue gesture="encourage" look="board" emotion="playful"/><say emotion="playful">Try matching each organelle on the board!</say>',
            finish_reason="stop",
        ),
    ))
    resume_script = Script((
        StreamChunk(
            text='<say emotion="warm">Great job, now let us continue with the core mechanism.</say>',
            finish_reason="stop",
        ),
    ))
    live_gateway = _build_gateway(isolated_settings, container.repository, monkeypatch, invite_script, resume_script)
    container.gateway = live_gateway
    runtime = LessonRuntime(container.repository, live_gateway, space_id, lesson_id)
    committed = asyncio.run(runtime.step({"type": "quick_action", "kind": "minigame:concept_match"}))
    board_events = [row for row in committed if row["type"] == "board" and row["data"].get("type") == "minigame"]
    assert len(board_events) == 1
    ask_events = [row for row in committed if row["type"] == "ask"]
    assert len(ask_events) == 1
    assert ask_events[0]["data"] == {"kind": "minigame", "purpose": "minigame"}
    saved_lesson = container.repository.get_lesson(space_id, lesson_id)
    assert saved_lesson is not None
    assert "playback_after_seq" not in saved_lesson["state"]
    assert saved_lesson["state"]["active_ask"]["purpose"] == "minigame"
    mounted_spec = json.loads(board_events[0]["data"]["content"])
    mounted_game_id = mounted_spec["game_id"]
    assert "pairs" not in mounted_spec

    # Standalone course-level game (lesson_id=None) must be rejected over lesson WS
    standalone_resp = client.post(
        f"/api/v2/courses/{space_id}/minigames/launch",
        json={"kp_id": kp_id, "mechanic": "concept_match"},
        headers=headers,
    )
    assert standalone_resp.status_code == 200
    standalone_game_id = standalone_resp.json()["id"]

    # Submit over live classroom WebSocket and verify immediate minigame.result + judge.preview + ask_reply resume
    ticket_resp = client.post(f"/api/v2/lessons/{lesson_id}/ticket", headers=headers)
    assert ticket_resp.status_code == 200
    ticket = ticket_resp.json()["ticket"]

    with container.repository.connection() as conn:
        priv = json.loads(
            conn.execute("SELECT private_ref_json FROM minigame_sessions WHERE id = ?", (mounted_game_id,)).fetchone()[0],
        )

    with client.websocket_connect(
        f"/api/v2/lessons/{lesson_id}/live",
        subprotocols=["companion-v1", f"ticket.{ticket}"],
        headers={"Origin": "http://127.0.0.1:8000"},
    ) as ws:
        # Standalone lesson_id=None session rejected over WS
        ws.send_json({
            "type": "student.minigame_submit",
            "data": {"game_id": standalone_game_id, "submission": {"pairs": {}}},
        })
        err_msg = ws.receive_json()
        assert err_msg["type"] == "error"
        assert err_msg["data"]["code"] == "minigame_not_found"

        # Lesson-bound session succeeds and triggers ask_reply continuation beat
        ws.send_json({
            "type": "student.minigame_submit",
            "data": {
                "game_id": mounted_game_id,
                "submission": {"pairs": priv["pairs"]},
                "finalize": True,
            },
        })
        msg_result = ws.receive_json()
        msg_preview = ws.receive_json()
        assert msg_result["type"] == "minigame.result"
        assert msg_result["data"]["verdict"] == "correct"
        assert msg_result["data"]["status"] == "completed"
        assert msg_result["data"]["score"] == 100
        assert msg_preview["type"] == "judge.preview"
        assert msg_preview["data"]["verdict"] == "correct"
        assert msg_preview["data"]["game_id"] == mounted_game_id
        assert msg_preview["data"]["avatar_oneshot"] in {"praise", "celebrate", "surprise"}
        resumed_msg = ws.receive_json()
        assert resumed_msg["type"] == "beat.start"


