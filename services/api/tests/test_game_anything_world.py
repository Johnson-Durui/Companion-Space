from __future__ import annotations

import asyncio
import copy
import json
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_container
from app.core.config import Settings
from app.llm.gateway import LLMGateway
from app.main import create_app
from app.providers.base import StreamChunk
from app.repositories.mixins.common import utcnow
from app.repositories.mixins.minigames import ensure_minigame_table
from app.services import provider_registry
from app.services.provider_registry import ProviderRegistryService
from app.services.repository import SQLiteRepository
from app.services.vault import VaultService
from app.teaching.director import Director
from app.teaching.game_world_builder import (
    build_playable_world,
    remix_playable_world,
    synthesize_playable_world,
)
from app.teaching.game_world_kernel import (
    STYLE_PACK_IDS,
    WORLD_ARCHETYPES,
    apply_action,
    canonical_json,
    fnv1a32,
    imul32,
    init_world,
    legal_actions,
    mulberry32_step,
    observe_text,
    phase,
    preview_action,
    progress,
    replay_actions,
    state_hash,
)
from app.teaching.game_world_verifier import (
    GameAnythingVerifier,
    compute_word_count,
    informed_policy,
)
from app.teaching.lsp_parser import LspEvent
from app.teaching.runtime import LessonRuntime
from app.teaching.validators import validate_board
from fakes.fake_llm import Script, ScriptedProvider


SAMPLE_KP: dict = {
    "id": "kp_cell_resp",
    "name": "Cellular Respiration",
    "kind": "concept",
    "summary": "ATP synthesis via glycolysis, Krebs cycle, and electron transport chain.",
    "formula": "C6H12O6 + 6O2 -> 6CO2 + 6H2O + ATP",
    "must_know": ["Glycolysis Flux", "Proton Gradient", "Oxygen Acceptor"],
    "pitfalls": [
        "Confusing anaerobic fermentation yield with aerobic respiration",
        "Ignoring proton gradient coupling across inner membrane",
        "Omitting oxygen as final electron acceptor",
    ],
}


def _seed_course(repository: SQLiteRepository) -> tuple[str, str]:
    space_id = f"sp_{uuid4().hex[:10]}"
    kp_id = f"kp_{uuid4().hex[:10]}"
    mat_id = f"mat_{uuid4().hex[:10]}"
    now = utcnow().isoformat()

    with repository.connection() as conn:
        ensure_minigame_table(conn)
        conn.execute(
            """INSERT INTO study_spaces (id, name, topic, goal, created_at, updated_at)
               VALUES (?, 'Bioenergetics 101', 'Cellular Respiration', 'Master ATP pathways', ?, ?)""",
            (space_id, now, now),
        )
        conn.execute(
            """INSERT INTO materials (
                   id, space_id, title, kind, filename, storage_path,
                   role, parse_status, created_at, updated_at
               ) VALUES (?, ?, 'Bioenergetics Notes', 'document', 'bio.md', 'bio.md', 'textbook', 'ready', ?, ?)""",
            (mat_id, space_id, now, now),
        )
        conn.execute(
            """INSERT INTO chunks (
                   id, space_id, material_id, page_no, title, locator,
                   sparse_terms, dense_vector, metadata_json, content, created_at
               ) VALUES (?, ?, ?, 1, 'ATP Pathways', 'p.1',
                         'glycolysis proton gradient oxygen atp', '[]', '{}',
                         'Glycolysis breaks glucose into pyruvate. The electron transport chain builds a proton gradient across the inner mitochondrial membrane. Oxygen serves as the final electron acceptor.',
                         ?)""",
            (f"chk_{uuid4().hex[:10]}", space_id, mat_id, now),
        )
        conn.execute(
            """INSERT INTO knowledge_points (
                   id, space_id, name, norm_name, kind, summary, formula,
                   must_know_json, pitfalls_json, importance, difficulty,
                   ord, source_refs_json, status, created_at, updated_at
               ) VALUES (?, ?, 'Cellular Respiration', 'cellular respiration', 'concept',
                         'ATP synthesis via glycolysis and oxidative phosphorylation.',
                         'C6H12O6 + 6O2 -> 6CO2 + 6H2O + ATP',
                         ?, ?, 'core', 2, 1, ?, 'active', ?, ?)""",
            (
                kp_id,
                space_id,
                json.dumps(SAMPLE_KP["must_know"]),
                json.dumps(SAMPLE_KP["pitfalls"]),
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
    registry.save_connection(preset_id="bigmodel", api_key="isolated-game-world-test-key")
    return LLMGateway(registry)


def _solve_full_world(spec: dict) -> tuple[list[dict], dict]:
    state = init_world(spec, int(spec["seed"]))
    actions: list[dict] = []
    cache: dict = {}
    for _ in range(80):
        if state["status"] != "playing":
            break
        b_idx = int(state["beat_index"])
        act = informed_policy(spec, state, cache)
        assert act is not None
        actions.append({"beat": b_idx, "action_id": act})
        state = apply_action(spec, state, act)
    return actions, state


def test_deterministic_math_mulberry32_and_fnv1a32_parity() -> None:
    # Exact bit-for-bit vectors matching JS Math.imul / mulberry32Step / fnv1a32
    assert imul32(0xFFFFFFFF, 0x01000193) == 0xFEFFFE6D
    rng1, u1 = mulberry32_step(42)
    rng2, u2 = mulberry32_step(rng1)
    assert rng1 == 0x6D2B7A1F
    assert 0.0 <= u1 < 1.0 and 0.0 <= u2 < 1.0
    assert rng2 != rng1
    # Canonical JSON normalizes whole-number floats & -0.0 cleanly to match JS JSON.stringify
    assert canonical_json({"b": 50.0, "a": -0.0, "c": 1.23456}) == '{"a":0,"b":50,"c":1.2346}'
    assert fnv1a32("") == "811c9dc5"
    assert fnv1a32("hello") == "4f9f2cab"


def test_all_five_archetypes_kernel_synthesis_verification_and_golden_replay() -> None:
    verifier = GameAnythingVerifier()
    for idx, arch in enumerate(WORLD_ARCHETYPES):
        spec, priv = synthesize_playable_world(
            SAMPLE_KP,
            archetype=arch,
            style_pack=STYLE_PACK_IDS[idx],
            difficulty_tier=1,
            seed=202601 + idx,
        )
        expected_roles = {
            "system_balancer": "系统调控师",
            "flow_router": "流路工程师",
            "conveyor_triage": "分拣专家",
            "spatial_forge": "合成架构师",
            "trajectory_lab": "轨迹实验员",
        }
        expected_suffixes = {
            "system_balancer": "动态平衡台",
            "flow_router": "流路节点网",
            "conveyor_triage": "传送分拣线",
            "spatial_forge": "配比合成炉",
            "trajectory_lab": "轨迹实验室",
        }
        assert spec["practitioner"] == expected_roles[arch]
        assert expected_suffixes[arch] in spec["title"]
        assert spec["mechanic"] == "playable_world"
        assert spec["archetype"] == arch
        assert spec["style_pack"] == STYLE_PACK_IDS[idx]
        assert spec["verification"]["passed"] is True
        assert spec["verification"]["score"] == 100
        assert spec["word_count"] <= 140
        assert priv["archetype"] == arch

        # Preview does not mutate input state
        s0 = init_world(spec, int(spec["seed"]))
        h0 = state_hash(spec, s0)
        acts0 = legal_actions(spec, s0)
        assert 1 <= len(acts0) <= 4
        assert phase(spec, s0) == "beat_0_teach"
        assert observe_text(spec, s0)
        pv = preview_action(spec, s0, acts0[0]["id"])
        assert pv["legal"] is True
        assert state_hash(spec, s0) == h0

        # Informed rollout wins & replay_actions produces exact matching hash
        actions, final_state = _solve_full_world(spec)
        assert final_state["status"] == "won"
        assert progress(spec, final_state) == 1.0
        assert phase(spec, final_state) == "won"

        replayed = replay_actions(spec, int(spec["seed"]), actions)
        assert replayed["status"] == "won"
        assert replayed["beats_completed"] == len(spec["beats"])
        assert replayed["invalid_actions"] == 0
        assert replayed["final_hash"] == state_hash(spec, final_state)

        # Re-verify directly
        summary, directives = verifier.verify(spec, source="synthesized_verified")
        assert summary["passed"] is True
        assert directives == []
        assert summary["metrics"]["min_misconception_gap"] >= 0.25


def test_verifier_rejects_veto_violations_mono_spam_and_zero_misconception_gap() -> None:
    verifier = GameAnythingVerifier()
    base_spec, _ = synthesize_playable_world(SAMPLE_KP, archetype="system_balancer", difficulty_tier=1, seed=777)

    # 1. Word-count bloat (> 140 words) rejected
    bloated = copy.deepcopy(base_spec)
    bloated["prompt"] = " ".join(["verbose"] * 150)
    summary_bloat, dirs_bloat = verifier.verify(bloated, source="llm_verified")
    assert summary_bloat["passed"] is False
    assert any(c["id"] == "newcomer_ready" and not c["passed"] for c in summary_bloat["checks"])
    assert any("word_count" in d for d in dirs_bloat)

    # 2. Beat 0 not 'teach' + > 2 new_concepts rejected
    bad_onboard = copy.deepcopy(base_spec)
    bad_onboard["beats"][0]["kind"] = "test"
    bad_onboard["beats"][0]["new_concepts"] = ["A", "B", "C"]
    summary_ob, dirs_ob = verifier.verify(bad_onboard, source="llm_verified")
    assert summary_ob["passed"] is False
    assert any("teach" in d for d in dirs_ob)
    assert any("new_concepts" in d for d in dirs_ob)

    # 3. Trivial mono-beatable game rejected (fun_and_fair fails)
    trivial = copy.deepcopy(base_spec)
    trivial["beats"] = trivial["beats"][:2]
    for b in trivial["beats"]:
        b["config"]["hold_turns"] = 1
        b["config"]["meters"] = [
            {
                "id": "m1", "label": "A", "unit": "%", "min": 0, "max": 100,
                "start": 50, "target_min": 40, "target_max": 70, "danger_low": 10, "danger_high": 90, "drift": 0,
            },
            {
                "id": "m2", "label": "B", "unit": "%", "min": 0, "max": 100,
                "start": 50, "target_min": 40, "target_max": 70, "danger_low": 10, "danger_high": 90, "drift": 0,
            },
        ]
        b["config"]["levers"] = [
            {"id": "lv_trim", "label": "Win", "verb": "go", "effects": {"m1": 1, "m2": 1}, "rule_id": "K1", "cause_on_fail": "x"},
            {"id": "lv_b", "label": "Also Win", "verb": "go", "effects": {"m1": 1, "m2": 1}, "rule_id": "K1", "cause_on_fail": "x"},
            {"id": "lv_c", "label": "Still Win", "verb": "go", "effects": {"m1": 1, "m2": 1}, "rule_id": "K1", "cause_on_fail": "x"},
        ]
        b["rules"] = ["K1"]
    summary_triv, dirs_triv = verifier.verify(trivial, source="llm_verified")
    assert summary_triv["passed"] is False
    assert any(c["id"] == "fun_and_fair" and not c["passed"] for c in summary_triv["checks"])
    assert any("spam" in d.lower() or "gap" in d.lower() for d in dirs_triv)

    # 4. Zero misconception gap rejected (rules_decide_outcome fails)
    triage_spec, _ = synthesize_playable_world(SAMPLE_KP, archetype="conveyor_triage", difficulty_tier=1, seed=888)
    no_gap = copy.deepcopy(triage_spec)
    # Give huge max_errors so violating K1/K2/K3 still wins!
    for b in no_gap["beats"]:
        b["config"]["max_errors"] = 10
    summary_gap, dirs_gap = verifier.verify(no_gap, source="llm_verified")
    assert summary_gap["passed"] is False
    assert any(c["id"] == "rules_decide_outcome" and not c["passed"] for c in summary_gap["checks"])
    assert any("misconception gap" in d.lower() for d in dirs_gap)


def test_llm_builder_repair_loop_and_offline_fallback(
    isolated_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repository = SQLiteRepository(isolated_settings)
    _seed_course(repository)

    valid_spec, _ = synthesize_playable_world(SAMPLE_KP, archetype="flow_router", difficulty_tier=1, seed=5555)
    valid_spec_clean = copy.deepcopy(valid_spec)
    valid_spec_clean.pop("verification", None)

    broken_spec = copy.deepcopy(valid_spec_clean)
    broken_spec["prompt"] = " ".join(["essay"] * 160)

    # Attempt 0 fails word_count -> repair turn 1 fixes it -> llm_repaired!
    gw_repair = _build_gateway(
        isolated_settings,
        repository,
        monkeypatch,
        Script((StreamChunk(text=f"<game_world>{json.dumps(broken_spec)}</game_world>", finish_reason="stop"),)),
        Script((StreamChunk(text=f"<game_world>{json.dumps(valid_spec_clean)}</game_world>", finish_reason="stop"),)),
    )
    repaired_pub, _ = asyncio.run(
        build_playable_world(
            gw_repair,
            kp_info=SAMPLE_KP,
            archetype="flow_router",
            style_pack="neon-instrument",
            difficulty_tier=1,
            seed=5555,
        )
    )
    assert repaired_pub["verification"]["passed"] is True
    assert repaired_pub["verification"]["source"] == "llm_repaired"
    assert compute_word_count(repaired_pub) <= 140

    # Offline fallback when LLM emits unparseable garbage on all turns -> synthesized_verified!
    gw_fail = _build_gateway(
        isolated_settings,
        repository,
        monkeypatch,
        Script((StreamChunk(text="not valid json at all", finish_reason="stop"),)),
        Script((StreamChunk(text="still invalid", finish_reason="stop"),)),
        Script((StreamChunk(text="nope", finish_reason="stop"),)),
    )
    fallback_pub, _ = asyncio.run(
        build_playable_world(
            gw_fail,
            kp_info=SAMPLE_KP,
            archetype="spatial_forge",
            style_pack="paper-cut-theatre",
            difficulty_tier=2,
            inspiration="alchemy lab",
        )
    )
    assert fallback_pub["verification"]["passed"] is True
    assert fallback_pub["verification"]["source"] == "synthesized_verified"
    assert fallback_pub["archetype"] == "spatial_forge"
    assert fallback_pub["style_pack"] == "paper-cut-theatre"
    assert fallback_pub["difficulty_tier"] == 2

    # Deterministic remix focuses violated rules & links parent_game_id
    remixed_pub, _ = asyncio.run(
        remix_playable_world(
            None,
            parent_game_id="mg_parent_001",
            parent_spec=fallback_pub,
            kp_info=SAMPLE_KP,
            instruction="Focus on K2 and make it neon",
            difficulty_delta=1,
            focus_violated_rules=True,
            violated_rules={"K2": 3, "K1": 1},
        )
    )
    assert remixed_pub["verification"]["passed"] is True
    assert remixed_pub["parent_game_id"] == "mg_parent_001"
    assert remixed_pub["difficulty_tier"] == 3
    assert remixed_pub["style_pack"] == "neon-instrument"
    assert remixed_pub["knowledge_rules"][0]["id"] == "K2"


def test_engine_anti_tamper_replay_grading_bkt_fsrs_xp_and_http_routes(
    isolated_settings: Settings,
) -> None:
    app = create_app()
    client = TestClient(app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 51000))
    container = get_container()
    container.vault.bootstrap()
    token = container.vault.issue_owner_token()
    headers = {"Authorization": f"Bearer {token}"}

    space_id, kp_id = _seed_course(container.repository)

    # 1. Launch playable_world via HTTP route (works offline with deterministic synthesizer!)
    launch_resp = client.post(
        f"/api/v2/courses/{space_id}/minigames/launch",
        json={
            "kp_id": kp_id,
            "mechanic": "playable_world",
            "inspiration": "reactor control console",
            "archetype": "system_balancer",
            "style_pack": "flat-vector",
            "difficulty_tier": 1,
        },
        headers=headers,
    )
    assert launch_resp.status_code == 200
    session = launch_resp.json()
    game_id = session["id"]
    spec = session["public_spec"]
    assert session["mechanic"] == "playable_world"
    assert spec["archetype"] == "system_balancer"
    assert spec["verification"]["passed"] is True

    # 2. Telemetry endpoint auth + coaching_nudge on K1:violate
    unauth_tel = client.post(f"/api/v2/minigames/{game_id}/telemetry", json={"beat_index": 0})
    assert unauth_tel.status_code in {401, 403}

    tel_resp = client.post(
        f"/api/v2/minigames/{game_id}/telemetry",
        json={
            "beat_index": 0,
            "step": 1,
            "status": "playing",
            "progress": 0.1,
            "action_tags": ["K1:violate"],
            "last_cause": "Surge destabilized core",
            "cause_rule_id": "K1",
            "violated_rules": {"K1": 1},
            "followed_rules": {},
            "observe_text": "Beat 1/3 playing; stability=2/3",
        },
        headers=headers,
    )
    assert tel_resp.status_code == 200
    tel_body = tel_resp.json()
    assert tel_body["ok"] is True
    assert tel_body["coaching_nudge"] is not None
    assert tel_body["coaching_nudge"]["rule_id"] == "K1"
    assert tel_body["coaching_nudge"]["misconception"]

    # Missing game telemetry returns structured 404
    missing_tel = client.post(
        "/api/v2/minigames/mg_nonexistent/telemetry",
        json={"beat_index": 0},
        headers=headers,
    )
    assert missing_tel.status_code == 404
    assert missing_tel.json()["code"] == "minigame_not_found"

    # 3. Anti-tamper submit: forged telemetry claiming completed=True with bad actions MUST NOT win!
    tamper_resp = client.post(
        f"/api/v2/minigames/{game_id}/submit",
        json={
            "payload": {
                "seed": spec["seed"],
                "actions": [
                    {"beat": 0, "action_id": "lv_surge"},
                    {"beat": 0, "action_id": "lv_surge"},
                    {"beat": 0, "action_id": "lv_surge"},
                ],
                "telemetry": {"completed": True, "violated_rules": {}},
            },
            "duration_ms": 5000,
            "hints_used": 0,
            "gave_up": False,
        },
        headers=headers,
    )
    assert tamper_resp.status_code == 200
    tamper_body = tamper_resp.json()
    assert tamper_body["verdict"] == "incorrect"
    assert tamper_body["status"] == "completed"
    assert tamper_body["xp_awarded"] == 0
    assert tamper_body["mastery_delta"] is not None
    assert tamper_body["mastery_delta"]["p_after"] < tamper_body["mastery_delta"]["p_before"]

    # Violated rule K1 scheduled an FSRS review card!
    with container.repository.connection() as conn:
        card = conn.execute(
            "SELECT front, back FROM review_cards WHERE space_id = ? AND kp_id = ? ORDER BY created_at DESC LIMIT 1",
            (space_id, kp_id),
        ).fetchone()
    assert card is not None
    assert "K1" in card["front"]

    # 4. Remix route auth + creates verified child world linked via parent_game_id
    unauth_remix = client.post(f"/api/v2/minigames/{game_id}/remix", json={"difficulty_delta": 1})
    assert unauth_remix.status_code in {401, 403}

    remix_resp = client.post(
        f"/api/v2/minigames/{game_id}/remix",
        json={
            "instruction": "Make it harder and focus on K1",
            "style_pack": "neon-instrument",
            "difficulty_delta": 1,
            "focus_violated_rules": True,
            "emit_to_board": False,
        },
        headers=headers,
    )
    assert remix_resp.status_code == 200
    child = remix_resp.json()
    child_id = child["id"]
    child_spec = child["public_spec"]
    assert child_id != game_id
    assert child_spec["parent_game_id"] == game_id
    assert child_spec["style_pack"] == "neon-instrument"
    assert child_spec["difficulty_tier"] == 2
    assert child_spec["verification"]["passed"] is True

    # Mismatched seed rejected cleanly
    bad_seed = client.post(
        f"/api/v2/minigames/{child_id}/submit",
        json={"payload": {"seed": 99999999, "actions": []}},
        headers=headers,
    )
    assert bad_seed.status_code == 400
    assert bad_seed.json()["code"] == "invalid_minigame_submission"

    # Authoritative winning replay on child world awards XP and raises BKT mastery!
    win_actions, _ = _solve_full_world(child_spec)
    win_resp = client.post(
        f"/api/v2/minigames/{child_id}/submit",
        json={"payload": {"seed": child_spec["seed"], "actions": win_actions}, "duration_ms": 14200},
        headers=headers,
    )
    assert win_resp.status_code == 200
    win_body = win_resp.json()
    assert win_body["verdict"] == "correct"
    assert win_body["status"] == "completed"
    assert win_body["score"] == 100
    assert win_body["xp_awarded"] > 0
    assert win_body["mastery_delta"]["p_after"] > win_body["mastery_delta"]["p_before"]

    settled = container.repository.get_minigame_session(space_id, child_id)
    assert settled is not None
    assert settled["state"]["telemetry"]["status"] == "won"
    late_tel = client.post(
        f"/api/v2/minigames/{child_id}/telemetry",
        json={"status": "playing", "action_tags": ["K1:violate"], "violated_rules": {"K1": 1}},
        headers=headers,
    )
    assert late_tel.status_code == 200
    assert late_tel.json()["ok"] is True
    assert late_tel.json()["coaching_nudge"] is None
    assert container.repository.get_minigame_session(space_id, child_id) == settled


def test_classroom_director_runtime_and_ws_playable_world_telemetry_loop(
    isolated_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 1. Director accepts minigame:playable_world quick action
    plan = {
        "title": "Respiration Lab",
        "objectives": ["Balance ATP pathways"],
        "segments": [{"kp_id": "kp_1", "goal": "ATP", "keypoints": ["Glycolysis"]}],
        "items": {},
    }
    decision = Director.decide(
        {"stage": "teaching", "seg_idx": 0, "kp_cursor": 0},
        {"type": "quick_action", "kind": "minigame:playable_world"},
        {},
        plan,
    )
    assert decision.move == "MINIGAME"
    assert decision.args == {"mechanic": "playable_world"}
    assert decision.ask == {"kind": "minigame", "purpose": "minigame"}

    # 2. Board validator accepts playable_world and rejects answer-leaking fields
    pw_spec, _ = synthesize_playable_world(SAMPLE_KP, archetype="trajectory_lab", seed=4242)
    blocks: dict[str, dict] = {}
    assert validate_board(
        LspEvent("board", {"op": "add", "id": "mg_pw1", "type": "minigame", "title": pw_spec["title"], "content": json.dumps(pw_spec)}),
        blocks,
    ) is True
    leaked = {**pw_spec, "reference": {"secret": 1}}
    assert validate_board(
        LspEvent("board", {"op": "add", "id": "mg_pw2", "type": "minigame", "title": "Leak", "content": json.dumps(leaked)}),
        blocks,
    ) is False

    # 3. Full LessonRuntime + WebSocket student.minigame_telemetry -> runtime._context() -> student.minigame_submit
    app = create_app()
    client = TestClient(app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 51000))
    container = get_container()
    container.vault.bootstrap()
    token = container.vault.issue_owner_token()
    headers = {"Authorization": f"Bearer {token}"}

    space_id, kp_id = _seed_course(container.repository)
    now = utcnow().isoformat()
    plan_id = f"pl_{uuid4().hex[:8]}"
    plan_item_id = f"pi_{uuid4().hex[:8]}"
    lesson_plan_id = f"lp_{uuid4().hex[:8]}"
    lesson_id = f"les_{uuid4().hex[:8]}"

    lesson_plan_obj = {
        "title": "Bioenergetics World",
        "objectives": ["Master ATP pathways"],
        "segments": [{"kp_id": kp_id, "goal": "ATP pathways", "keypoints": ["Glycolysis"], "sources": []}],
        "items": {},
    }
    with container.repository.connection() as conn:
        conn.execute(
            "INSERT INTO study_plans (id, space_id, version, status, created_at) VALUES (?, ?, 1, 'active', ?)",
            (plan_id, space_id, now),
        )
        conn.execute(
            """INSERT INTO plan_items (id, plan_id, space_id, ord, kind, title, kp_ids_json, est_minutes, status, lesson_id)
               VALUES (?, ?, ?, 1, 'lesson', 'Bioenergetics World', ?, 20, 'active', ?)""",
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
            text='<cue gesture="encourage" look="board" emotion="playful"/><say emotion="playful">Try calibrating the simulation on the board!</say>',
            finish_reason="stop",
        ),
    ))
    resume_script = Script((
        StreamChunk(
            text='<say emotion="warm">Awesome work stabilizing the world! Let us move forward.</say>',
            finish_reason="stop",
        ),
    ))
    # First 3 analysis calls fail -> deterministic synthesizer kicks in; then invite + resume live beats run cleanly
    live_gateway = _build_gateway(
        isolated_settings,
        container.repository,
        monkeypatch,
        Script((StreamChunk(text="invalid", finish_reason="stop"),)),
        Script((StreamChunk(text="invalid", finish_reason="stop"),)),
        Script((StreamChunk(text="invalid", finish_reason="stop"),)),
        invite_script,
        resume_script,
    )
    container.gateway = live_gateway
    runtime = LessonRuntime(container.repository, live_gateway, space_id, lesson_id)

    committed = asyncio.run(runtime.step({"type": "quick_action", "kind": "minigame:playable_world"}))
    board_events = [row for row in committed if row["type"] == "board" and row["data"].get("type") == "minigame"]
    assert len(board_events) == 1
    mounted_spec = json.loads(board_events[0]["data"]["content"])
    assert mounted_spec["mechanic"] == "playable_world"
    assert mounted_spec["verification"]["passed"] is True
    mounted_game_id = mounted_spec["game_id"]

    ticket_resp = client.post(f"/api/v2/lessons/{lesson_id}/ticket", headers=headers)
    assert ticket_resp.status_code == 200
    ticket = ticket_resp.json()["ticket"]

    win_actions, _ = _solve_full_world(mounted_spec)
    with client.websocket_connect(
        f"/api/v2/lessons/{lesson_id}/live",
        subprotocols=["companion-v1", f"ticket.{ticket}"],
        headers={"Origin": "http://127.0.0.1:8000"},
    ) as ws:
        # 1. Stream mid-game misconception telemetry over WS
        ws.send_json({
            "type": "student.minigame_telemetry",
            "data": {
                "game_id": mounted_game_id,
                "beat_index": 0,
                "step": 1,
                "status": "playing",
                "progress": 0.15,
                "action_tags": ["K1:violate"],
                "last_cause": "Overdrive triggered fault",
                "cause_rule_id": "K1",
                "violated_rules": {"K1": 1},
                "followed_rules": {},
                "observe_text": "Beat 1/3 playing; stability=2/3",
            },
        })
        tel_msg = ws.receive_json()
        assert tel_msg["type"] == "minigame.telemetry"
        assert tel_msg["data"]["game_id"] == mounted_game_id
        assert tel_msg["data"]["ok"] is True
        assert tel_msg["data"]["coaching_nudge"]["rule_id"] == "K1"

        # Verify LessonRuntime._context() now exposes live active_minigame telemetry to the AI tutor!
        lesson_now = container.repository.get_lesson(space_id, lesson_id)
        assert lesson_now is not None
        ctx = runtime._context(lesson_now, lesson_plan_obj, lesson_now["state"], {})
        assert "active_minigame" in ctx
        assert ctx["active_minigame"]["archetype"] == mounted_spec["archetype"]
        assert ctx["active_minigame"]["violated_rules"] == {"K1": 1}
        assert ctx["active_minigame"]["last_cause"] == "Overdrive triggered fault"
        assert ctx["active_minigame"]["observe_text"] == "Beat 1/3 playing; stability=2/3"
        assert ctx["active_minigame"]["verification_passed"] is True

        # 2. Submit winning replay over WS -> minigame.result + judge.preview + lesson resume beat
        ws.send_json({
            "type": "student.minigame_submit",
            "data": {
                "game_id": mounted_game_id,
                "payload": {"seed": mounted_spec["seed"], "actions": win_actions},
            },
        })
        msg_res = ws.receive_json()
        msg_prev = ws.receive_json()
        assert msg_res["type"] == "minigame.result"
        assert msg_res["data"]["verdict"] == "correct"
        assert msg_res["data"]["status"] == "completed"
        assert msg_prev["type"] == "judge.preview"
        resumed = ws.receive_json()
        assert resumed["type"] == "beat.start"
