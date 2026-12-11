from __future__ import annotations

import math
import re
from collections import deque
from typing import Any

from app.teaching.game_world_kernel import (
    STYLE_PACK_IDS,
    WORLD_ARCHETYPES,
    action_tags,
    apply_action,
    init_world,
    legal_actions,
    mulberry32_step,
    progress,
    replay_actions,
    round4,
    state_hash,
)

_WORD_TOKEN = re.compile(r"[A-Za-z0-9]+")
_HAN_CHAR = re.compile(
    r"[\u3007\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]"
)
_VALID_BEAT_KINDS = frozenset({"teach", "practice", "twist", "test"})
_VALID_CURVE_MODES = frozenset({"parabola", "wave", "decay", "orbit"})
_VALID_RULE_KINDS = frozenset({"skill", "fact"})
_VALID_BOUNDARIES = frozenset({"exact", "simplified"})
_QUIZ_VETO_PATTERNS = (
    re.compile(r"\bmultiple\s+choice\b", re.IGNORECASE),
    re.compile(r"\bflashcard\b", re.IGNORECASE),
    re.compile(r"\btrivia\s+quiz\b", re.IGNORECASE),
)


def compute_word_count(spec: dict[str, Any]) -> int:
    """Count concise player-facing copy words across title, prompt, tagline, onboarding, and beat headers."""
    parts: list[str] = []
    for key in ("title", "prompt", "tagline"):
        val = spec.get(key)
        if isinstance(val, str):
            parts.append(val)
    onboarding = spec.get("onboarding")
    if isinstance(onboarding, dict):
        for key in ("goal", "prompt", "confirm"):
            val = onboarding.get(key)
            if isinstance(val, str):
                parts.append(val)
    for beat in spec.get("beats") or []:
        if isinstance(beat, dict):
            for key in ("title", "goal_hint"):
                val = beat.get(key)
                if isinstance(val, str):
                    parts.append(val)
    joined = " ".join(parts)
    latin_words = len(_WORD_TOKEN.findall(joined))
    han_chars = len(_HAN_CHAR.findall(joined))
    return latin_words + (han_chars + 1) // 2


def _beat_signature(spec: dict[str, Any], state: dict[str, Any]) -> tuple[Any, ...]:
    archetype = str(spec["archetype"])
    core = state["core"]
    if archetype == "system_balancer":
        mv = tuple(sorted((k, round4(v)) for k, v in core["meter_values"].items()))
        cd = tuple(sorted((k, int(v)) for k, v in core["cooldowns"].items()))
        return (mv, int(core["hold_streak"]), cd, int(core["stability"]))
    if archetype == "flow_router":
        ns = tuple(sorted((k, str(v)) for k, v in core["node_states"].items()))
        return (ns, int(core["integrity"]))
    if archetype == "conveyor_triage":
        return (int(core["cursor"]), int(core["errors"]))
    if archetype == "spatial_forge":
        ct = tuple(sorted((k, int(v)) for k, v in core["counts"].items()))
        return (ct, int(core["attempts_left"]))
    if archetype == "trajectory_lab":
        pm = tuple(sorted((k, round4(v)) for k, v in core["params"].items()))
        return (pm, int(core["launches_left"]))
    return (state_hash(spec, state),)


def _solve_beat_plan(spec: dict[str, Any], start_state: dict[str, Any], *, max_nodes: int = 450) -> list[str]:
    """Bounded deterministic BFS to find a valid winning action sequence for the current beat."""
    if start_state.get("status") != "playing":
        return []
    start_beat = int(start_state["beat_index"])
    archetype = str(spec["archetype"])
    beat = spec["beats"][start_beat]
    max_steps = int(beat.get("max_steps", 12))

    # Fast exact path for conveyor_triage (single-step follow rule per item)
    if archetype == "conveyor_triage":
        plan: list[str] = []
        sim = start_state
        while sim["status"] == "playing" and int(sim["beat_index"]) == start_beat and len(plan) < max_steps:
            actions = legal_actions(spec, sim)
            if not actions:
                break
            chosen = next(
                (a["id"] for a in actions if any(t.endswith(":follow") for t in action_tags(spec, sim, a["id"]))),
                actions[0]["id"],
            )
            plan.append(chosen)
            sim = apply_action(spec, sim, chosen)
        return plan

    queue: deque[tuple[dict[str, Any], list[str]]] = deque([(start_state, [])])
    visited: set[tuple[Any, ...]] = {_beat_signature(spec, start_state)}
    best_fallback: tuple[float, list[str]] = (-1.0, [])
    expanded = 0

    while queue and expanded < max_nodes:
        cur_state, path = queue.popleft()
        expanded += 1
        actions = legal_actions(spec, cur_state)
        if not actions:
            continue

        # Order actions so rule-following actions are explored first
        scored_actions: list[tuple[int, dict[str, Any]]] = []
        for idx, act in enumerate(actions):
            tags = action_tags(spec, cur_state, act["id"])
            priority = 0 if any(t.endswith(":follow") for t in tags) else (2 if any(t.endswith(":violate") for t in tags) else 1)
            # In spatial_forge / flow_router / trajectory_lab, prioritize commit action if it wins immediately
            if act["id"] in {"pulse", "forge", "launch"}:
                priority = -1 if priority == 0 else 3
            scored_actions.append((priority * 100 + idx, act))
        scored_actions.sort(key=lambda item: item[0])

        for _, act in scored_actions:
            nxt = apply_action(spec, cur_state, act["id"])
            nxt_path = [*path, act["id"]]
            if nxt["status"] == "won" or int(nxt["beat_index"]) > start_beat:
                return nxt_path
            if nxt["status"] == "lost":
                continue
            p = progress(spec, nxt)
            if p > best_fallback[0]:
                best_fallback = (p, nxt_path)
            if len(nxt_path) >= max_steps:
                continue
            sig = _beat_signature(spec, nxt)
            if sig not in visited:
                visited.add(sig)
                queue.append((nxt, nxt_path))

    return best_fallback[1]


def informed_policy(
    spec: dict[str, Any],
    state: dict[str, Any],
    plan_cache: dict[tuple[int, str], list[str]] | None = None,
) -> str | None:
    """Choose the next domain-informed action using bounded beat lookahead."""
    actions = legal_actions(spec, state)
    if not actions:
        return None
    beat_idx = int(state["beat_index"])
    h = state_hash(spec, state)
    cache_key = (beat_idx, h)
    if plan_cache is not None and cache_key in plan_cache and plan_cache[cache_key]:
        candidate = plan_cache[cache_key][0]
        if any(a["id"] == candidate for a in actions):
            return candidate
    plan = _solve_beat_plan(spec, state)
    if plan:
        if plan_cache is not None:
            sim = state
            for step_i, act_id in enumerate(plan):
                plan_cache[(int(sim["beat_index"]), state_hash(spec, sim))] = plan[step_i:]
                if sim["status"] == "playing" and any(a["id"] == act_id for a in legal_actions(spec, sim)):
                    sim = apply_action(spec, sim, act_id)
                else:
                    break
        return plan[0]
    follow = next((a["id"] for a in actions if any(t.endswith(":follow") for t in action_tags(spec, state, a["id"]))), None)
    return follow or actions[0]["id"]


def random_policy(spec: dict[str, Any], state: dict[str, Any], rng: int) -> tuple[str | None, int]:
    """Uniform random legal action driven by Mulberry32."""
    actions = legal_actions(spec, state)
    if not actions:
        return None, rng
    next_rng, u = mulberry32_step(rng)
    idx = int(u * len(actions)) % len(actions)
    return actions[idx]["id"], next_rng


def idle_policy(spec: dict[str, Any], state: dict[str, Any]) -> str | None:
    """Passive player who never configures controls (commits immediately if available, else stops)."""
    actions = legal_actions(spec, state)
    if not actions:
        return None
    for passive_id in ("pulse", "launch", "forge"):
        if any(a["id"] == passive_id for a in actions):
            return passive_id
    return None


def mono_policy(spec: dict[str, Any], state: dict[str, Any], action_type: str) -> str | None:
    """Spam only one action type throughout the run."""
    actions = legal_actions(spec, state)
    for act in actions:
        if act["type"] == action_type:
            return act["id"]
    return None


def misconception_policy(
    spec: dict[str, Any],
    state: dict[str, Any],
    rule_id: str,
    plan_cache: dict[tuple[int, str], list[str]] | None = None,
) -> tuple[str | None, bool]:
    """Play mis:<rule_id>: intentionally pick '<rule_id>:violate' whenever offered, informed otherwise.

    Returns (chosen_action_id, trap_was_offered_on_this_step).
    """
    actions = legal_actions(spec, state)
    if not actions:
        return None, False

    violate_tag = f"{rule_id}:violate"
    violating: list[dict[str, Any]] = []
    for act in actions:
        tags = action_tags(spec, state, act["id"])
        if violate_tag in tags:
            violating.append(act)

    if violating:
        # Prefer executing the visible failure action (pulse/forge/launch) if it directly violates rule_id,
        # otherwise take the first violating setup action (e.g. misconception lever, trap toggle/ingredient).
        for commit_id in ("pulse", "forge", "launch"):
            commit = next((a for a in violating if a["id"] == commit_id), None)
            if commit is not None:
                return commit["id"], True
        return violating[0]["id"], True

    return informed_policy(spec, state, plan_cache), False


def _run_episode(
    spec: dict[str, Any],
    seed: int,
    policy_kind: str,
    *,
    param: str = "",
    max_total_steps: int = 80,
) -> dict[str, Any]:
    state = init_world(spec, seed)
    plan_cache: dict[tuple[int, str], list[str]] = {}
    p_rng = (seed ^ 0x9E3779B9) & 0xFFFFFFFF
    actions_taken: list[dict[str, Any]] = []
    hashes: list[str] = [state_hash(spec, state)]
    trap_offered = False

    for _ in range(max_total_steps):
        if state["status"] != "playing":
            break
        beat_before = int(state["beat_index"])
        if policy_kind == "informed":
            act_id = informed_policy(spec, state, plan_cache)
        elif policy_kind == "random":
            act_id, p_rng = random_policy(spec, state, p_rng)
        elif policy_kind == "idle":
            act_id = idle_policy(spec, state)
        elif policy_kind == "mono":
            act_id = mono_policy(spec, state, param)
        elif policy_kind == "misconception":
            act_id, offered = misconception_policy(spec, state, param, plan_cache)
            if offered:
                trap_offered = True
        else:
            raise ValueError(f"Unknown policy: {policy_kind!r}")

        if act_id is None:
            break
        state = apply_action(spec, state, act_id)
        actions_taken.append({"beat": beat_before, "action_id": act_id})
        hashes.append(state_hash(spec, state))

    return {
        "status": state["status"],
        "won": state["status"] == "won",
        "lost": state["status"] == "lost",
        "actions": actions_taken,
        "hashes": hashes,
        "final_hash": hashes[-1],
        "trap_offered": trap_offered,
        "last_cause": state.get("last_cause"),
    }


def _collect_all_action_types(spec: dict[str, Any]) -> list[str]:
    archetype = str(spec["archetype"])
    types: list[str] = []
    seen: set[str] = set()

    def _add(t: str) -> None:
        if t not in seen:
            seen.add(t)
            types.append(t)

    for beat in spec.get("beats") or []:
        cfg = beat.get("config") or {}
        if archetype == "system_balancer":
            for lv in cfg.get("levers") or []:
                _add(f"lever_{lv['id']}")
        elif archetype == "flow_router":
            for n in cfg.get("nodes") or []:
                if len(n.get("state_options") or []) >= 2:
                    _add(f"toggle_{n['id']}")
            _add("pulse")
        elif archetype == "conveyor_triage":
            for b in cfg.get("bins") or []:
                _add(f"route_{b['id']}")
        elif archetype == "spatial_forge":
            for ing in cfg.get("ingredients") or []:
                _add(f"add_{ing['id']}")
                _add(f"sub_{ing['id']}")
            _add("forge")
        elif archetype == "trajectory_lab":
            for c in cfg.get("controls") or []:
                _add(f"inc_{c['id']}")
                _add(f"dec_{c['id']}")
            _add("launch")
    return types


def _validate_archetype_config(archetype: str, beat_idx: int, config: Any, rule_ids: set[str]) -> list[str]:
    errors: list[str] = []
    if not isinstance(config, dict):
        return [f"Beat {beat_idx}: config must be an object."]

    if archetype == "system_balancer":
        meters = config.get("meters")
        levers = config.get("levers")
        hold_turns = config.get("hold_turns")
        if not isinstance(meters, list) or not (2 <= len(meters) <= 4):
            errors.append(f"Beat {beat_idx}: system_balancer requires 2..4 meters.")
        else:
            m_ids: set[str] = set()
            for m in meters:
                if not isinstance(m, dict) or not str(m.get("id", "")).strip():
                    errors.append(f"Beat {beat_idx}: meter missing id.")
                    continue
                mid = str(m["id"])
                m_ids.add(mid)
                try:
                    mn, mx = float(m["min"]), float(m["max"])
                    dl, dh = float(m["danger_low"]), float(m["danger_high"])
                    tl, th = float(m["target_min"]), float(m["target_max"])
                    st = float(m["start"])
                    float(m["drift"])
                except (KeyError, TypeError, ValueError):
                    errors.append(f"Beat {beat_idx}: meter {mid} has invalid numeric bounds.")
                    continue
                if not (mn <= dl <= tl < th <= dh <= mx) or not (mn <= st <= mx):
                    errors.append(f"Beat {beat_idx}: meter {mid} bounds must satisfy min<=danger_low<=target_min<target_max<=danger_high<=max.")
            if len(m_ids) != len(meters):
                errors.append(f"Beat {beat_idx}: duplicate meter ids.")
        if not isinstance(levers, list) or not (3 <= len(levers) <= 4):
            errors.append(f"Beat {beat_idx}: system_balancer requires 3..4 levers.")
        else:
            for lv in levers:
                if not isinstance(lv, dict) or not str(lv.get("id", "")).strip():
                    errors.append(f"Beat {beat_idx}: lever missing id.")
                    continue
                if not isinstance(lv.get("effects"), dict) or not lv["effects"]:
                    errors.append(f"Beat {beat_idx}: lever {lv['id']} missing effects.")
                if str(lv.get("rule_id") or "") not in rule_ids:
                    errors.append(f"Beat {beat_idx}: lever {lv['id']} references unknown rule_id.")
                if not str(lv.get("cause_on_fail") or "").strip():
                    errors.append(f"Beat {beat_idx}: lever {lv['id']} missing cause_on_fail.")
        if type(hold_turns) is not int or not (1 <= hold_turns <= 3):
            errors.append(f"Beat {beat_idx}: hold_turns must be int in 1..3.")

    elif archetype == "flow_router":
        nodes = config.get("nodes")
        edges = config.get("edges")
        req_sinks = config.get("required_sinks")
        if not isinstance(nodes, list) or not (4 <= len(nodes) <= 7):
            errors.append(f"Beat {beat_idx}: flow_router requires 4..7 nodes.")
        else:
            node_ids: set[str] = set()
            has_source = False
            sink_ids: set[str] = set()
            for n in nodes:
                if not isinstance(n, dict) or not str(n.get("id", "")).strip():
                    errors.append(f"Beat {beat_idx}: flow node missing id.")
                    continue
                nid = str(n["id"])
                node_ids.add(nid)
                if n.get("kind") == "source":
                    has_source = True
                if n.get("kind") == "sink":
                    sink_ids.add(nid)
                try:
                    x, y = float(n["x"]), float(n["y"])
                except (KeyError, TypeError, ValueError):
                    errors.append(f"Beat {beat_idx}: flow node {nid} missing coordinates.")
                    continue
                if not (0.05 <= x <= 0.95 and 0.08 <= y <= 0.92):
                    errors.append(f"Beat {beat_idx}: flow node {nid} coords out of canvas bounds.")
            if not has_source or not sink_ids:
                errors.append(f"Beat {beat_idx}: flow_router requires at least one source and one sink.")
            if not isinstance(req_sinks, list) or not req_sinks or not set(str(s) for s in req_sinks) <= sink_ids:
                errors.append(f"Beat {beat_idx}: required_sinks must be a non-empty subset of sink node ids.")
            if not isinstance(edges, list) or len(edges) < 3:
                errors.append(f"Beat {beat_idx}: flow_router requires at least 3 edges.")
            else:
                for e in edges:
                    if not isinstance(e, dict) or str(e.get("from")) not in node_ids or str(e.get("to")) not in node_ids:
                        errors.append(f"Beat {beat_idx}: edge references unknown node.")
        if not str(config.get("target_signal") or "").strip():
            errors.append(f"Beat {beat_idx}: target_signal is required.")

    elif archetype == "conveyor_triage":
        bins = config.get("bins")
        items = config.get("items")
        if not isinstance(bins, list) or not (2 <= len(bins) <= 4):
            errors.append(f"Beat {beat_idx}: conveyor_triage requires 2..4 bins.")
        else:
            bin_ids = {str(b.get("id", "")) for b in bins if isinstance(b, dict) and str(b.get("id", "")).strip()}
            if len(bin_ids) != len(bins):
                errors.append(f"Beat {beat_idx}: duplicate or empty bin ids.")
            if not isinstance(items, list) or not (4 <= len(items) <= 8):
                errors.append(f"Beat {beat_idx}: conveyor_triage requires 4..8 items.")
            else:
                for it in items:
                    if not isinstance(it, dict):
                        errors.append(f"Beat {beat_idx}: invalid triage item.")
                        continue
                    if str(it.get("correct_bin") or "") not in bin_ids:
                        errors.append(f"Beat {beat_idx}: item {it.get('id')} has invalid correct_bin.")
                    if str(it.get("rule_id") or "") not in rule_ids:
                        errors.append(f"Beat {beat_idx}: item {it.get('id')} has unknown rule_id.")
                    badges = it.get("badges")
                    if not isinstance(badges, list) or not (2 <= len(badges) <= 3):
                        errors.append(f"Beat {beat_idx}: item {it.get('id')} requires 2..3 visible badges.")
                    if not str(it.get("trap_cause") or "").strip():
                        errors.append(f"Beat {beat_idx}: item {it.get('id')} missing trap_cause.")

    elif archetype == "spatial_forge":
        axes = config.get("axes")
        ingredients = config.get("ingredients")
        target = config.get("target_profile")
        if not isinstance(axes, list) or not (2 <= len(axes) <= 3):
            errors.append(f"Beat {beat_idx}: spatial_forge requires 2..3 axes.")
        else:
            ax_ids = {str(a.get("id", "")) for a in axes if isinstance(a, dict) and str(a.get("id", "")).strip()}
            if not isinstance(target, dict) or not ax_ids <= set(target.keys()):
                errors.append(f"Beat {beat_idx}: target_profile must define values for all axes.")
        if not isinstance(ingredients, list) or not (3 <= len(ingredients) <= 4):
            errors.append(f"Beat {beat_idx}: spatial_forge requires 3..4 ingredients.")
        else:
            for ing in ingredients:
                if not isinstance(ing, dict) or not str(ing.get("id", "")).strip():
                    errors.append(f"Beat {beat_idx}: ingredient missing id.")
                    continue
                if not (1 <= len(str(ing.get("symbol") or "").strip()) <= 6):
                    errors.append(f"Beat {beat_idx}: ingredient {ing['id']} needs short symbol token.")
                if str(ing.get("rule_id") or "") not in rule_ids:
                    errors.append(f"Beat {beat_idx}: ingredient {ing['id']} references unknown rule_id.")
        max_slots = config.get("max_slots")
        if type(max_slots) is not int or not (3 <= max_slots <= 6):
            errors.append(f"Beat {beat_idx}: max_slots must be int in 3..6.")

    elif archetype == "trajectory_lab":
        controls = config.get("controls")
        if not isinstance(controls, list) or len(controls) != 2:
            errors.append(f"Beat {beat_idx}: trajectory_lab requires exactly 2 controls.")
        else:
            for ctrl in controls:
                if not isinstance(ctrl, dict) or not str(ctrl.get("id", "")).strip():
                    errors.append(f"Beat {beat_idx}: control missing id.")
                    continue
                try:
                    mn, mx, step, st = float(ctrl["min"]), float(ctrl["max"]), float(ctrl["step"]), float(ctrl["start"])
                except (KeyError, TypeError, ValueError):
                    errors.append(f"Beat {beat_idx}: control {ctrl.get('id')} has invalid numeric fields.")
                    continue
                if not (mn < mx and step > 0 and mn <= st <= mx):
                    errors.append(f"Beat {beat_idx}: control {ctrl.get('id')} bounds invalid.")
        if str(config.get("curve_mode") or "") not in _VALID_CURVE_MODES:
            errors.append(f"Beat {beat_idx}: invalid curve_mode.")
        tz = config.get("target_zone")
        if not isinstance(tz, dict) or not (0.10 <= float(tz.get("x", -1)) <= 0.95 and 0.08 <= float(tz.get("y", -1)) <= 0.92):
            errors.append(f"Beat {beat_idx}: target_zone coordinates out of range.")
        hazards = config.get("hazards")
        if not isinstance(hazards, list) or not (1 <= len(hazards) <= 2):
            errors.append(f"Beat {beat_idx}: trajectory_lab requires 1..2 hazards.")
        else:
            for hz in hazards:
                if not isinstance(hz, dict) or not (0.05 <= float(hz.get("x", -1)) <= 0.95 and 0.05 <= float(hz.get("y", -1)) <= 0.95):
                    errors.append(f"Beat {beat_idx}: hazard coordinates out of range.")
        if str(config.get("rule_id") or "") not in rule_ids:
            errors.append(f"Beat {beat_idx}: trajectory_lab config.rule_id unknown.")
        ml = config.get("max_launches")
        if type(ml) is not int or not (2 <= ml <= 5):
            errors.append(f"Beat {beat_idx}: max_launches must be int in 2..5.")

    return errors


class GameAnythingVerifier:
    """Automated 6-suite Game-Anything verifier (rules, 5 vetoes, multi-seed playtest & misconception ablation)."""

    def __init__(self, *, num_seeds: int = 6) -> None:
        self.num_seeds = max(2, min(12, int(num_seeds)))

    def verify(
        self,
        spec: dict[str, Any],
        *,
        source: str = "synthesized_verified",
    ) -> tuple[dict[str, Any], list[str]]:
        """Verify spec and return (VerificationSummary dict, fix_directives list)."""
        directives: list[str] = []
        checks: list[dict[str, Any]] = []

        # --- Structural & schema check ---
        struct_errors: list[str] = []
        if not isinstance(spec, dict):
            struct_errors.append("Spec must be a JSON object.")
            spec = {}

        if spec.get("mechanic") != "playable_world":
            struct_errors.append("Spec mechanic must be 'playable_world'.")
        if spec.get("schema_version") != 1:
            struct_errors.append("Spec schema_version must be 1.")

        archetype = str(spec.get("archetype") or "")
        if archetype not in WORLD_ARCHETYPES:
            struct_errors.append(f"Unsupported archetype {archetype!r}.")
        style_pack = str(spec.get("style_pack") or "")
        if style_pack not in STYLE_PACK_IDS:
            struct_errors.append(f"Unsupported style_pack {style_pack!r}.")

        rules = spec.get("knowledge_rules")
        rule_ids: set[str] = set()
        rule_veto_errors: list[str] = []
        if not isinstance(rules, list) or not (1 <= len(rules) <= 4):
            struct_errors.append("knowledge_rules must contain 1..4 rules (K1..K4).")
        else:
            for r in rules:
                if not isinstance(r, dict):
                    struct_errors.append("Each knowledge rule must be an object.")
                    continue
                rid = str(r.get("id") or "").strip()
                if not rid:
                    struct_errors.append("Knowledge rule missing id.")
                    continue
                rule_ids.add(rid)
                if r.get("kind") not in _VALID_RULE_KINDS:
                    rule_veto_errors.append(f"Rule {rid} kind must be 'skill' or 'fact'.")
                if r.get("boundary") not in _VALID_BOUNDARIES:
                    rule_veto_errors.append(f"Rule {rid} boundary must be 'exact' or 'simplified'.")
                stmt = str(r.get("statement") or "").strip()
                if not stmt or len(stmt) > 120:
                    rule_veto_errors.append(f"Rule {rid} statement must be 1..120 chars.")
                if not str(r.get("misconception") or "").strip():
                    rule_veto_errors.append(f"Rule {rid} must define a concrete non-empty misconception.")
                if not str(r.get("visible_consequence") or "").strip():
                    rule_veto_errors.append(f"Rule {rid} must define a concrete visible_consequence.")

        beats = spec.get("beats")
        beat_veto_errors: list[str] = []
        referenced_rules: list[str] = []
        if not isinstance(beats, list) or not (2 <= len(beats) <= 4):
            struct_errors.append("beats must contain 2..4 sequential beats.")
        else:
            if not isinstance(beats[0], dict) or beats[0].get("kind") != "teach":
                beat_veto_errors.append("Beat 0 must have kind == 'teach' for newcomer onboarding.")
            for idx, b in enumerate(beats):
                if not isinstance(b, dict):
                    struct_errors.append(f"Beat {idx} must be an object.")
                    continue
                if b.get("kind") not in _VALID_BEAT_KINDS:
                    beat_veto_errors.append(f"Beat {idx} has invalid kind {b.get('kind')!r}.")
                if not str(b.get("title") or "").strip() or not str(b.get("goal_hint") or "").strip():
                    beat_veto_errors.append(f"Beat {idx} requires non-empty title and goal_hint.")
                new_concepts = b.get("new_concepts")
                if not isinstance(new_concepts, list) or len(new_concepts) > 2:
                    beat_veto_errors.append(f"Beat {idx} introduces > 2 new_concepts (max 2 per beat).")
                b_rules = b.get("rules")
                if not isinstance(b_rules, list) or not b_rules:
                    beat_veto_errors.append(f"Beat {idx} must reference at least one knowledge rule.")
                else:
                    for rid in b_rules:
                        s_rid = str(rid)
                        if s_rid not in rule_ids:
                            beat_veto_errors.append(f"Beat {idx} references undefined rule {s_rid!r}.")
                        elif s_rid not in referenced_rules:
                            referenced_rules.append(s_rid)
                ms = b.get("max_steps")
                if type(ms) is not int or not (2 <= ms <= 30):
                    struct_errors.append(f"Beat {idx} max_steps must be int in 2..30.")
                if archetype in WORLD_ARCHETYPES:
                    struct_errors.extend(_validate_archetype_config(archetype, idx, b.get("config"), rule_ids))

        # --- Check 1: opens_and_plays ---
        base_seed = int(spec.get("seed") or 104729) & 0xFFFFFFFF
        seeds = [((base_seed + i * 7919) & 0xFFFFFFFF) for i in range(self.num_seeds)]
        opening_actions: list[dict[str, Any]] = []
        informed_runs: list[dict[str, Any]] = []
        random_runs: list[dict[str, Any]] = []
        idle_runs: list[dict[str, Any]] = []
        opens_errors = list(struct_errors)

        if not struct_errors:
            try:
                init_state = init_world(spec, base_seed)
                opening_actions = legal_actions(spec, init_state)
                if not opening_actions:
                    opens_errors.append("Beat 0 has zero legal actions at start.")
                for sd in seeds:
                    informed_runs.append(_run_episode(spec, sd, "informed"))
                    random_runs.append(_run_episode(spec, sd, "random"))
                    idle_runs.append(_run_episode(spec, sd, "idle"))
            except Exception as exc:
                opens_errors.append(f"Simulation kernel raised error: {exc}")

        informed_win_rate = (
            sum(1 for r in informed_runs if r["won"]) / len(informed_runs)
            if informed_runs
            else 0.0
        )
        random_win_rate = (
            sum(1 for r in random_runs if r["won"]) / len(random_runs)
            if random_runs
            else 0.0
        )
        idle_win_rate = (
            sum(1 for r in idle_runs if r["won"]) / len(idle_runs)
            if idle_runs
            else 0.0
        )

        # Check loss is reachable (either via idle/random/misconception or non-trivial failure path)
        if not opens_errors and informed_win_rate <= 0.0:
            opens_errors.append("Informed solver could not win any seed; check beat reachability and max_steps.")

        opens_passed = not opens_errors
        if not opens_passed:
            directives.extend(opens_errors[:3])
        checks.append({
            "id": "opens_and_plays",
            "label": "Opens and plays cleanly",
            "passed": opens_passed,
            "detail": (
                f"Initialized with {len(opening_actions)} opening actions; informed win rate {informed_win_rate:.0%}."
                if opens_passed
                else "; ".join(opens_errors[:2])
            ),
        })

        # --- Check 2: newcomer_ready ---
        newcomer_errors = [*rule_veto_errors, *beat_veto_errors]
        word_count = compute_word_count(spec)
        if word_count > 140:
            newcomer_errors.append(f"Player-facing copy word_count is {word_count} (must be <= 140).")
        if opening_actions and len(opening_actions) > 4:
            newcomer_errors.append(f"Beat 0 exposes {len(opening_actions)} opening choices (must be <= 4).")
        onboarding = spec.get("onboarding")
        if not isinstance(onboarding, dict):
            newcomer_errors.append("onboarding object is required.")
        else:
            for field in ("goal", "first_action_id", "prompt", "confirm"):
                if not str(onboarding.get(field) or "").strip():
                    newcomer_errors.append(f"onboarding.{field} must be non-empty.")
            first_act = str(onboarding.get("first_action_id") or "")
            if opening_actions and first_act not in {a["id"] for a in opening_actions}:
                newcomer_errors.append(
                    f"onboarding.first_action_id {first_act!r} is not a legal opening action on beat 0."
                )

        newcomer_passed = not newcomer_errors
        if not newcomer_passed:
            directives.extend(newcomer_errors[:3])
        checks.append({
            "id": "newcomer_ready",
            "label": "Newcomer-ready onboarding",
            "passed": newcomer_passed,
            "detail": (
                f"Beat 0 is teach with {len(opening_actions)} opening actions and {word_count} words (<=140)."
                if newcomer_passed
                else "; ".join(newcomer_errors[:2])
            ),
        })

        # --- Check 3: visual_world ---
        visual_errors: list[str] = []
        if archetype not in WORLD_ARCHETYPES:
            visual_errors.append("Archetype must be one of the 5 Canvas simulation worlds.")
        if style_pack not in STYLE_PACK_IDS:
            visual_errors.append("style_pack must be one of the 5 declarative visual packs.")
        practitioner = str(spec.get("practitioner") or "").strip()
        core_verb = str(spec.get("core_verb") or "").strip()
        if not practitioner or not core_verb:
            visual_errors.append("Both practitioner role and physical core_verb must be non-empty.")
        title_prompt = f"{spec.get('title', '')} {spec.get('prompt', '')} {spec.get('tagline', '')}"
        for pat in _QUIZ_VETO_PATTERNS:
            if pat.search(title_prompt):
                visual_errors.append("World copy looks like a text quiz instead of an interactive simulation.")
                break
        visual_passed = not visual_errors and not struct_errors
        if not visual_passed:
            directives.extend((visual_errors or ["Fix world geometry/config errors."])[:2])
        checks.append({
            "id": "visual_world",
            "label": "Visual world & physical verb",
            "passed": visual_passed,
            "detail": (
                f"{practitioner} ({core_verb}) rendered in {archetype} / {style_pack}."
                if visual_passed
                else "; ".join(visual_errors[:2] or struct_errors[:1])
            ),
        })

        # --- Check 4: fun_and_fair ---
        mono_max_win_rate = 0.0
        worst_mono_type = ""
        fun_errors: list[str] = []
        if opens_passed:
            for action_type in _collect_all_action_types(spec):
                mono_runs = [_run_episode(spec, sd, "mono", param=action_type) for sd in seeds]
                rate = sum(1 for r in mono_runs if r["won"]) / len(mono_runs)
                if rate > mono_max_win_rate:
                    mono_max_win_rate = rate
                    worst_mono_type = action_type
            if informed_win_rate < 0.85:
                fun_errors.append(f"Informed win rate {informed_win_rate:.2f} is below 0.85; make beats reliably solvable.")
            if idle_win_rate > 0.10:
                fun_errors.append(f"Idle win rate {idle_win_rate:.2f} exceeds 0.10; game cannot be beaten by idling.")
            if mono_max_win_rate > 0.35:
                fun_errors.append(
                    f"Single-button spam ({worst_mono_type}) wins {mono_max_win_rate:.0%} (>35%); eliminate dominant mono-action."
                )
            if informed_win_rate - random_win_rate < 0.25:
                fun_errors.append(
                    f"Informed ({informed_win_rate:.0%}) vs Random ({random_win_rate:.0%}) gap < 25%; tighten error budgets or traps."
                )
        else:
            fun_errors.append("Skipped playtest because world did not open cleanly.")

        fun_passed = not fun_errors
        if not fun_passed:
            directives.extend(fun_errors[:3])
        checks.append({
            "id": "fun_and_fair",
            "label": "Fun, fair & anti-spam",
            "passed": fun_passed,
            "detail": (
                f"Informed {informed_win_rate:.0%}, random {random_win_rate:.0%}, idle {idle_win_rate:.0%}, mono-max {mono_max_win_rate:.0%}."
                if fun_passed
                else "; ".join(fun_errors[:2])
            ),
        })

        # --- Check 5: rules_decide_outcome ---
        rules_errors: list[str] = []
        min_misconception_gap = 0.0
        tested_gaps: list[float] = []
        if opens_passed and referenced_rules:
            for rid in referenced_rules:
                mis_runs = [_run_episode(spec, sd, "misconception", param=rid) for sd in seeds]
                offered_rate = sum(1 for r in mis_runs if r["trap_offered"]) / len(mis_runs)
                mis_win_rate = sum(1 for r in mis_runs if r["won"]) / len(mis_runs)
                gap = informed_win_rate - mis_win_rate
                tested_gaps.append(gap)
                if offered_rate < 0.50:
                    rules_errors.append(
                        f"Rule {rid} misconception trap offered in only {offered_rate:.0%} of runs (<50%); add a clear {rid}:violate option."
                    )
                elif gap < 0.25:
                    rules_errors.append(
                        f"Rule {rid} misconception gap is {gap:.2f} (<0.25; informed={informed_win_rate:.2f}, mis={mis_win_rate:.2f}); make violating {rid} cause loss."
                    )
            min_misconception_gap = min(tested_gaps) if tested_gaps else 0.0
        else:
            rules_errors.append("Cannot run misconception ablation without valid beats and knowledge rules.")

        rules_passed = not rules_errors and bool(tested_gaps) and min_misconception_gap >= 0.25
        if not rules_passed:
            directives.extend(rules_errors[:3])
        checks.append({
            "id": "rules_decide_outcome",
            "label": "Domain rules decide outcome",
            "passed": rules_passed,
            "detail": (
                f"Verified {len(tested_gaps)} rule(s); minimum informed-vs-misconception gap is {min_misconception_gap:.0%}."
                if rules_passed
                else "; ".join(rules_errors[:2])
            ),
        })

        # --- Check 6: reproducible ---
        repro_errors: list[str] = []
        determinism_hash = "00000000"
        if opens_passed and informed_runs:
            first_run = informed_runs[0]
            second_run = _run_episode(spec, base_seed, "informed")
            replayed = replay_actions(spec, base_seed, first_run["actions"])
            determinism_hash = str(replayed["final_hash"])
            if first_run["hashes"] != second_run["hashes"]:
                repro_errors.append("Two identical runs produced divergent state hashes.")
            if replayed["final_hash"] != first_run["final_hash"] or replayed["invalid_actions"] > 0:
                repro_errors.append("Authoritative replay_actions hash did not match rollout hash.")
            if not math.isfinite(float(replayed["progress"])):
                repro_errors.append("Non-finite progress value produced during replay.")
        else:
            repro_errors.append("Skipped determinism check because simulation failed to open.")

        repro_passed = not repro_errors
        if not repro_passed:
            directives.extend(repro_errors[:2])
        checks.append({
            "id": "reproducible",
            "label": "Deterministic & replayable",
            "passed": repro_passed,
            "detail": (
                f"Bit-for-bit replay parity confirmed (hash {determinism_hash})."
                if repro_passed
                else "; ".join(repro_errors[:2])
            ),
        })

        passed_count = sum(1 for c in checks if c["passed"])
        all_passed = passed_count == len(checks)
        score = round(100 * passed_count / len(checks))
        if not all_passed and score >= 100:
            score = 95

        summary = {
            "passed": all_passed,
            "score": int(score),
            "source": source,
            "checks": checks,
            "metrics": {
                "informed_win_rate": round4(informed_win_rate),
                "random_win_rate": round4(random_win_rate),
                "idle_win_rate": round4(idle_win_rate),
                "mono_max_win_rate": round4(mono_max_win_rate),
                "min_misconception_gap": round4(min_misconception_gap),
                "determinism_hash": determinism_hash,
            },
        }
        return summary, list(dict.fromkeys(directives))
