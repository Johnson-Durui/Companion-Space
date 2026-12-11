from __future__ import annotations

import copy
import json
import math
from collections import deque
from typing import Any, Literal

WorldArchetype = Literal[
    "system_balancer",
    "flow_router",
    "conveyor_triage",
    "spatial_forge",
    "trajectory_lab",
]
StylePackId = Literal[
    "flat-vector",
    "ink-and-paper",
    "neon-instrument",
    "cozy-pixel",
    "paper-cut-theatre",
]

WORLD_ARCHETYPES: tuple[WorldArchetype, ...] = (
    "system_balancer",
    "flow_router",
    "conveyor_triage",
    "spatial_forge",
    "trajectory_lab",
)
STYLE_PACK_IDS: tuple[StylePackId, ...] = (
    "flat-vector",
    "ink-and-paper",
    "neon-instrument",
    "cozy-pixel",
    "paper-cut-theatre",
)


def imul32(x: int, y: int) -> int:
    """Unsigned 32-bit multiplication matching JS Math.imul(...) >>> 0."""
    return ((x & 0xFFFFFFFF) * (y & 0xFFFFFFFF)) & 0xFFFFFFFF


def mulberry32_step(a: int) -> tuple[int, float]:
    """Deterministic Mulberry32 step matching JS reference bit-for-bit."""
    a = (a + 0x6D2B79F5) & 0xFFFFFFFF
    t = imul32(a ^ (a >> 15), 1 | a)
    t = (((t + imul32(t ^ (t >> 7), 61 | t)) & 0xFFFFFFFF) ^ t) & 0xFFFFFFFF
    out = ((t ^ (t >> 14)) & 0xFFFFFFFF) / 4294967296.0
    return a, out


def round4(value: float | int) -> float:
    """Round to 4 decimal places matching JS Math.round(v * 10000) / 10000 with -0 normalized."""
    num = float(value)
    if not math.isfinite(num):
        return 0.0
    rounded = math.floor(num * 10000.0 + 0.5) / 10000.0
    return 0.0 if rounded == 0.0 else rounded


def _clamp(value: float, low: float, high: float) -> float:
    if value < low:
        return low
    if value > high:
        return high
    return value


def _normalize_for_hash(obj: Any) -> Any:
    if isinstance(obj, bool):
        return obj
    if isinstance(obj, int):
        return obj
    if isinstance(obj, float):
        r = round4(obj)
        if r == 0.0:
            return 0
        if r.is_integer():
            return int(r)
        return r
    if isinstance(obj, dict):
        return {
            str(k): _normalize_for_hash(v)
            for k, v in sorted(obj.items(), key=lambda kv: str(kv[0]))
        }
    if isinstance(obj, (list, tuple)):
        return [_normalize_for_hash(item) for item in obj]
    return obj


def canonical_json(obj: Any) -> str:
    """Compact deterministic JSON matching recursively key-sorted JS JSON.stringify."""
    return json.dumps(
        _normalize_for_hash(obj),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )


def fnv1a32(text: str) -> str:
    """FNV-1a 32-bit lowercase hex hash over UTF-8 bytes."""
    h = 0x811C9DC5
    for byte in text.encode("utf-8"):
        h = imul32(h ^ byte, 0x01000193)
    return f"{h:08x}"


def _beat_at(spec: dict[str, Any], beat_index: int) -> dict[str, Any]:
    beats = spec.get("beats") or []
    if not beats:
        raise ValueError("Playable world spec has no beats.")
    idx = max(0, min(len(beats) - 1, int(beat_index)))
    return beats[idx]


def _default_rule_id(spec: dict[str, Any], beat: dict[str, Any]) -> str:
    rules = beat.get("rules") or []
    if rules:
        return str(rules[0])
    k_rules = spec.get("knowledge_rules") or []
    if k_rules:
        return str(k_rules[0].get("id") or "K1")
    return "K1"


def _range_distance(value: float, low: float, high: float) -> float:
    if value < low:
        return low - value
    if value > high:
        return value - high
    return 0.0


def _flow_propagate(
    config: dict[str, Any],
    node_states: dict[str, str],
) -> tuple[list[str], dict[str, str], list[dict[str, Any]]]:
    nodes = config.get("nodes") or []
    edges = config.get("edges") or []
    nodes_by_id = {str(node["id"]): node for node in nodes}

    queue: deque[tuple[str, str]] = deque()
    for node in nodes:
        if node.get("kind") == "source":
            queue.append((str(node["id"]), "raw"))

    visited: set[tuple[str, str]] = set()
    energized: set[str] = set()
    sink_signals: dict[str, str] = {}
    hit_traps: list[dict[str, Any]] = []
    seen_traps: set[str] = set()

    while queue:
        nid, sig = queue.popleft()
        key = (nid, sig)
        if key in visited:
            continue
        visited.add(key)
        energized.add(nid)
        node = nodes_by_id.get(nid)
        if node is not None and node.get("kind") == "sink":
            sink_signals[nid] = sig
        for edge in edges:
            if str(edge.get("from")) != nid:
                continue
            active_when = edge.get("active_when_state")
            if active_when and node_states.get(nid) != active_when:
                continue
            eid = str(edge.get("id") or f"{nid}->{edge.get('to')}")
            if edge.get("is_trap") and eid not in seen_traps:
                seen_traps.add(eid)
                hit_traps.append(edge)
            next_sig = str(edge.get("signal_transform") or sig)
            target_id = str(edge.get("to"))
            if (target_id, next_sig) not in visited:
                queue.append((target_id, next_sig))

    return sorted(energized), sink_signals, hit_traps


def _forge_profile(config: dict[str, Any], counts: dict[str, int]) -> dict[str, float]:
    axes = config.get("axes") or []
    ingredients = config.get("ingredients") or []
    profile: dict[str, float] = {}
    for axis in axes:
        ax_id = str(axis["id"])
        total = 0.0
        for ing in ingredients:
            qty = int(counts.get(str(ing["id"]), 0))
            vec = ing.get("vector") or {}
            total += qty * float(vec.get(ax_id, 0.0))
        profile[ax_id] = round4(total)
    return profile


def _forge_l1_distance(config: dict[str, Any], counts: dict[str, int]) -> float:
    profile = _forge_profile(config, counts)
    target = config.get("target_profile") or {}
    return sum(abs(profile[str(ax["id"])] - float(target.get(str(ax["id"]), 0.0))) for ax in config.get("axes") or [])


def trajectory_samples(config: dict[str, Any], params: dict[str, float]) -> list[tuple[float, float]]:
    """Compute the exact 25 deterministic (round4(x), round4(y)) sample points."""
    controls = config.get("controls") or []
    if len(controls) != 2:
        return []
    c0, c1 = controls[0], controls[1]
    span0 = max(1e-9, float(c0["max"]) - float(c0["min"]))
    span1 = max(1e-9, float(c1["max"]) - float(c1["min"]))
    u0 = (float(params[str(c0["id"])]) - float(c0["min"])) / span0
    u1 = (float(params[str(c1["id"])]) - float(c1["min"])) / span1
    mode = str(config.get("curve_mode") or "parabola")

    points: list[tuple[float, float]] = []
    for i in range(25):
        t = i / 24.0
        if mode == "parabola":
            x = 0.08 + 0.84 * t
            y = 0.85 - (1.25 * (0.3 + 0.7 * u0) * t - 1.15 * (0.35 + 0.85 * u1) * t * t)
        elif mode == "wave":
            x = 0.08 + 0.84 * t
            amp = 0.08 + 0.28 * u0
            freq = 1.0 + 3.0 * u1
            y = 0.50 - amp * math.sin(2.0 * math.pi * freq * t)
        elif mode == "decay":
            x = 0.08 + 0.84 * t
            start_h = 0.18 + 0.62 * u0
            rate = 0.5 + 4.5 * u1
            y = 0.88 - start_h * math.exp(-rate * t)
        else:  # orbit
            angle = -math.pi / 2.0 + 2.0 * math.pi * t * (0.55 + 0.45 * u1)
            rx = 0.16 + 0.26 * u0
            ry = 0.14 + 0.24 * (1.0 - 0.5 * u1)
            x = 0.50 + rx * math.cos(angle)
            y = 0.50 + ry * math.sin(angle)
        points.append((round4(x), round4(y)))
    return points


def evaluate_trajectory(
    config: dict[str, Any],
    params: dict[str, float],
) -> tuple[Literal["hit", "hazard", "miss"], dict[str, Any] | None, float]:
    """Evaluate 25 sample points sequentially; returns (outcome, hit_hazard, min_dist_to_target)."""
    points = trajectory_samples(config, params)
    tz = config["target_zone"]
    tx, ty, tr = float(tz["x"]), float(tz["y"]), float(tz["radius"])
    hazards = config.get("hazards") or []

    min_target_dist = 999.0
    for x, y in points:
        d_target = math.hypot(x - tx, y - ty)
        if d_target < min_target_dist:
            min_target_dist = d_target

    for x, y in points:
        for hazard in hazards:
            if math.hypot(x - float(hazard["x"]), y - float(hazard["y"])) <= float(hazard["radius"]):
                return "hazard", hazard, min_target_dist
        if math.hypot(x - tx, y - ty) <= tr:
            return "hit", None, min_target_dist

    return "miss", None, min_target_dist


def _init_beat_core(
    archetype: str,
    beat: dict[str, Any],
    rng: int,
) -> tuple[dict[str, Any], int]:
    config = beat["config"]
    if archetype == "system_balancer":
        meter_values = {str(m["id"]): round4(m["start"]) for m in config["meters"]}
        cooldowns = {str(lv["id"]): 0 for lv in config["levers"]}
        return (
            {
                "meter_values": meter_values,
                "hold_streak": 0,
                "cooldowns": cooldowns,
                "stability": 3,
            },
            rng,
        )
    if archetype == "flow_router":
        node_states: dict[str, str] = {}
        for node in config["nodes"]:
            options = node.get("state_options") or []
            if options:
                initial = node.get("initial_state")
                node_states[str(node["id"])] = str(initial) if initial in options else str(options[0])
        energized, sink_signals, _ = _flow_propagate(config, node_states)
        return (
            {
                "node_states": node_states,
                "energized_nodes": energized,
                "sink_signals": sink_signals,
                "integrity": 3,
                "pulse_count": 0,
            },
            rng,
        )
    if archetype == "conveyor_triage":
        n = len(config["items"])
        order = list(range(n))
        if beat.get("kind") != "teach":
            for i in range(n - 1, 0, -1):
                rng, u = mulberry32_step(rng)
                j = int(u * (i + 1))
                order[i], order[j] = order[j], order[i]
        return (
            {
                "order": order,
                "cursor": 0,
                "sorted_count": 0,
                "errors": 0,
                "streak": 0,
            },
            rng,
        )
    if archetype == "spatial_forge":
        counts = {str(ing["id"]): 0 for ing in config["ingredients"]}
        return (
            {
                "counts": counts,
                "attempts_left": 3,
            },
            rng,
        )
    if archetype == "trajectory_lab":
        params = {str(ctrl["id"]): round4(ctrl["start"]) for ctrl in config["controls"]}
        return (
            {
                "params": params,
                "launches_left": int(config.get("max_launches", 4)),
                "last_outcome": "none",
            },
            rng,
        )
    raise ValueError(f"Unsupported archetype: {archetype!r}")


def init_world(spec: dict[str, Any], seed: int) -> dict[str, Any]:
    """Initialize a deterministic simulation state for beat 0."""
    archetype = str(spec["archetype"])
    beat0 = _beat_at(spec, 0)
    rng = int(seed) & 0xFFFFFFFF
    core, rng = _init_beat_core(archetype, beat0, rng)
    return {
        "archetype": archetype,
        "beat_index": 0,
        "status": "playing",
        "steps": 0,
        "rng": rng,
        "core": core,
        "last_cause": None,
        "cause_rule_id": None,
        "last_action_id": None,
        "last_action_tags": [],
        "beat_won_count": 0,
        "violated_rules": {},
        "followed_rules": {},
    }


def legal_actions(spec: dict[str, Any], state: dict[str, Any]) -> list[dict[str, Any]]:
    """Return ordered legal actions in the current state."""
    if state.get("status") != "playing":
        return []
    archetype = str(spec["archetype"])
    beat = _beat_at(spec, int(state["beat_index"]))
    config = beat["config"]
    core = state["core"]
    actions: list[dict[str, Any]] = []

    if archetype == "system_balancer":
        cooldowns = core.get("cooldowns") or {}
        for lever in config["levers"]:
            lid = str(lever["id"])
            if int(cooldowns.get(lid, 0)) == 0:
                actions.append({
                    "id": lid,
                    "type": f"lever_{lid}",
                    "label": str(lever["label"]),
                    "target_id": lid,
                })
        return actions

    if archetype == "flow_router":
        source_id = "source"
        for node in config["nodes"]:
            if node.get("kind") == "source" and source_id == "source":
                source_id = str(node["id"])
            options = node.get("state_options") or []
            if len(options) >= 2:
                nid = str(node["id"])
                actions.append({
                    "id": f"toggle:{nid}",
                    "type": f"toggle_{nid}",
                    "label": str(node["label"]),
                    "target_id": nid,
                })
        actions.append({
            "id": "pulse",
            "type": "pulse",
            "label": "Pulse",
            "target_id": source_id,
        })
        return actions

    if archetype == "conveyor_triage":
        order = core.get("order") or []
        if int(core.get("cursor", 0)) >= len(order):
            return []
        for b in config["bins"]:
            bid = str(b["id"])
            actions.append({
                "id": f"route:{bid}",
                "type": f"route_{bid}",
                "label": str(b["label"]),
                "target_id": bid,
            })
        return actions

    if archetype == "spatial_forge":
        counts = core.get("counts") or {}
        total_slots = sum(int(v) for v in counts.values())
        max_slots = int(config["max_slots"])
        for ing in config["ingredients"]:
            iid = str(ing["id"])
            if int(counts.get(iid, 0)) < int(ing["max_qty"]) and total_slots < max_slots:
                actions.append({
                    "id": f"add:{iid}",
                    "type": f"add_{iid}",
                    "label": f"+ {ing['label']}",
                    "target_id": iid,
                })
        for ing in config["ingredients"]:
            iid = str(ing["id"])
            if int(counts.get(iid, 0)) > 0:
                actions.append({
                    "id": f"sub:{iid}",
                    "type": f"sub_{iid}",
                    "label": f"- {ing['label']}",
                    "target_id": iid,
                })
        if total_slots > 0:
            actions.append({
                "id": "forge",
                "type": "forge",
                "label": "Forge",
                "target_id": "forge",
            })
        return actions

    if archetype == "trajectory_lab":
        params = core.get("params") or {}
        for ctrl in config["controls"]:
            cid = str(ctrl["id"])
            val = float(params[cid])
            step = float(ctrl["step"])
            if val + step <= float(ctrl["max"]) + 1e-6:
                actions.append({
                    "id": f"inc:{cid}",
                    "type": f"inc_{cid}",
                    "label": f"+ {ctrl['label']}",
                    "target_id": cid,
                })
            if val - step >= float(ctrl["min"]) - 1e-6:
                actions.append({
                    "id": f"dec:{cid}",
                    "type": f"dec_{cid}",
                    "label": f"- {ctrl['label']}",
                    "target_id": cid,
                })
        actions.append({
            "id": "launch",
            "type": "launch",
            "label": "Launch",
            "target_id": "launcher",
        })
        return actions

    raise ValueError(f"Unsupported archetype: {archetype!r}")


def action_tags(spec: dict[str, Any], state: dict[str, Any], action_id: str) -> list[str]:
    """Label an action with domain rule tags (e.g. 'K1:follow', 'K2:violate')."""
    if state.get("status") != "playing":
        return []
    archetype = str(spec["archetype"])
    beat = _beat_at(spec, int(state["beat_index"]))
    config = beat["config"]
    core = state["core"]
    default_rule = _default_rule_id(spec, beat)

    if archetype == "system_balancer":
        lever = next((lv for lv in config["levers"] if str(lv["id"]) == action_id), None)
        if lever is None:
            return []
        meters = config["meters"]
        cur_vals = core["meter_values"]
        dist_before = sum(
            _range_distance(float(cur_vals[str(m["id"])]), float(m["target_min"]), float(m["target_max"]))
            for m in meters
        )
        effects = lever.get("effects") or {}
        dist_after = 0.0
        breach = False
        for m in meters:
            mid = str(m["id"])
            nv = round4(
                _clamp(
                    round4(float(cur_vals[mid]) + float(effects.get(mid, 0.0)) + float(m["drift"])),
                    float(m["min"]),
                    float(m["max"]),
                )
            )
            dist_after += _range_distance(nv, float(m["target_min"]), float(m["target_max"]))
            if nv < float(m["danger_low"]) or nv > float(m["danger_high"]):
                breach = True
        rule_id = str(lever.get("rule_id") or default_rule)
        if lever.get("is_misconception") or breach or dist_after > dist_before + 4.0:
            return [f"{rule_id}:violate"]
        return [f"{rule_id}:follow"]

    if archetype == "flow_router":
        node_states = dict(core["node_states"])
        required_sinks = [str(s) for s in config.get("required_sinks") or []]
        target_signal = str(config["target_signal"])
        if action_id == "pulse":
            _, sink_signals, hit_traps = _flow_propagate(config, node_states)
            if hit_traps:
                rule_id = str(hit_traps[0].get("trap_rule_id") or default_rule)
                return [f"{rule_id}:violate"]
            if required_sinks and all(sink_signals.get(s) == target_signal for s in required_sinks):
                return [f"{default_rule}:follow"]
            return [f"{default_rule}:violate"]
        if action_id.startswith("toggle:"):
            nid = action_id.split(":", 1)[1]
            node = next((n for n in config["nodes"] if str(n["id"]) == nid), None)
            if node is None:
                return []
            options = node.get("state_options") or []
            if len(options) < 2:
                return []
            _, sinks_before, traps_before = _flow_propagate(config, node_states)
            cur_opt = node_states.get(nid, str(options[0]))
            next_idx = (options.index(cur_opt) + 1) % len(options) if cur_opt in options else 0
            next_states = dict(node_states)
            next_states[nid] = str(options[next_idx])
            _, sinks_after, traps_after = _flow_propagate(config, next_states)

            before_ids = {str(e.get("id")) for e in traps_before}
            new_traps = [e for e in traps_after if str(e.get("id")) not in before_ids]
            if new_traps:
                rule_id = str(new_traps[0].get("trap_rule_id") or node.get("rule_id") or default_rule)
                return [f"{rule_id}:violate"]
            valid_before = sum(1 for s in required_sinks if sinks_before.get(s) == target_signal)
            valid_after = sum(1 for s in required_sinks if sinks_after.get(s) == target_signal)
            if len(traps_after) < len(traps_before) or valid_after > valid_before:
                rule_id = str(node.get("rule_id") or default_rule)
                return [f"{rule_id}:follow"]
            return []
        return []

    if archetype == "conveyor_triage":
        if not action_id.startswith("route:"):
            return []
        order = core["order"]
        cursor = int(core["cursor"])
        if cursor >= len(order):
            return []
        item = config["items"][order[cursor]]
        bin_id = action_id.split(":", 1)[1]
        rule_id = str(item.get("rule_id") or default_rule)
        if bin_id == str(item["correct_bin"]):
            return [f"{rule_id}:follow"]
        return [f"{rule_id}:violate"]

    if archetype == "spatial_forge":
        counts = dict(core["counts"])
        ing_by_id = {str(i["id"]): i for i in config["ingredients"]}
        if action_id.startswith("add:"):
            iid = action_id.split(":", 1)[1]
            ing = ing_by_id.get(iid)
            if ing is None:
                return []
            rule_id = str(ing.get("rule_id") or default_rule)
            if ing.get("is_trap"):
                return [f"{rule_id}:violate"]
            dist_before = _forge_l1_distance(config, counts)
            next_counts = dict(counts)
            next_counts[iid] = int(next_counts.get(iid, 0)) + 1
            dist_after = _forge_l1_distance(config, next_counts)
            if dist_after < dist_before:
                return [f"{rule_id}:follow"]
            return [f"{rule_id}:violate"]
        if action_id.startswith("sub:"):
            iid = action_id.split(":", 1)[1]
            ing = ing_by_id.get(iid)
            if ing is None or int(counts.get(iid, 0)) <= 0:
                return []
            rule_id = str(ing.get("rule_id") or default_rule)
            if ing.get("is_trap"):
                return [f"{rule_id}:follow"]
            dist_before = _forge_l1_distance(config, counts)
            next_counts = dict(counts)
            next_counts[iid] = int(next_counts.get(iid, 0)) - 1
            dist_after = _forge_l1_distance(config, next_counts)
            if dist_after < dist_before:
                return [f"{rule_id}:follow"]
            return []
        if action_id == "forge":
            for ing in config["ingredients"]:
                if ing.get("is_trap") and int(counts.get(str(ing["id"]), 0)) > 0:
                    return [f"{ing.get('rule_id') or default_rule}:violate"]
            profile = _forge_profile(config, counts)
            target = config["target_profile"]
            tol = float(config.get("tolerance", 0))
            if all(
                abs(profile[str(ax["id"])] - float(target.get(str(ax["id"]), 0.0))) <= tol + 1e-9
                for ax in config["axes"]
            ):
                return [f"{default_rule}:follow"]
            return [f"{default_rule}:violate"]
        return []

    if archetype == "trajectory_lab":
        params = dict(core["params"])
        rule_id = str(config.get("rule_id") or default_rule)
        if action_id == "launch":
            outcome, hazard, _ = evaluate_trajectory(config, params)
            if outcome == "hit":
                return [f"{rule_id}:follow"]
            if outcome == "hazard" and hazard is not None:
                return [f"{hazard.get('rule_id') or rule_id}:violate"]
            return [f"{rule_id}:violate"]
        if action_id.startswith("inc:") or action_id.startswith("dec:"):
            op, cid = action_id.split(":", 1)
            ctrl = next((c for c in config["controls"] if str(c["id"]) == cid), None)
            if ctrl is None:
                return []
            _, _, d_before = evaluate_trajectory(config, params)
            delta = float(ctrl["step"]) if op == "inc" else -float(ctrl["step"])
            next_params = dict(params)
            next_params[cid] = round4(_clamp(float(params[cid]) + delta, float(ctrl["min"]), float(ctrl["max"])))
            outcome_after, hazard_after, d_after = evaluate_trajectory(config, next_params)
            if outcome_after == "hazard" and hazard_after is not None:
                return [f"{hazard_after.get('rule_id') or rule_id}:violate"]
            if d_after < d_before - 0.005:
                return [f"{rule_id}:follow"]
            return []
        return []

    return []


def _record_tags(state: dict[str, Any], tags: list[str]) -> None:
    state["last_action_tags"] = list(tags)
    violated = state["violated_rules"]
    followed = state["followed_rules"]
    for tag in tags:
        if ":" not in tag:
            continue
        rid, kind = tag.split(":", 1)
        if kind == "violate":
            violated[rid] = int(violated.get(rid, 0)) + 1
        elif kind == "follow":
            followed[rid] = int(followed.get(rid, 0)) + 1


def _handle_beat_win(spec: dict[str, Any], next_state: dict[str, Any]) -> None:
    next_state["beat_won_count"] = int(next_state.get("beat_won_count", 0)) + 1
    beats = spec["beats"]
    cur_idx = int(next_state["beat_index"])
    if cur_idx + 1 < len(beats):
        next_idx = cur_idx + 1
        next_beat = beats[next_idx]
        new_core, new_rng = _init_beat_core(str(spec["archetype"]), next_beat, int(next_state["rng"]))
        next_state["beat_index"] = next_idx
        next_state["steps"] = 0
        next_state["rng"] = new_rng
        next_state["core"] = new_core
        next_state["status"] = "playing"
    else:
        next_state["status"] = "won"


def apply_action(spec: dict[str, Any], state: dict[str, Any], action_id: str) -> dict[str, Any]:
    """Deterministically apply one legal action and return a new state dict."""
    next_state = copy.deepcopy(state)
    if next_state.get("status") != "playing":
        return next_state

    legal_ids = {a["id"] for a in legal_actions(spec, next_state)}
    if action_id not in legal_ids:
        raise ValueError(f"Illegal action {action_id!r} for state beat={next_state['beat_index']}.")

    tags = action_tags(spec, next_state, action_id)
    _record_tags(next_state, tags)
    next_state["last_action_id"] = action_id

    archetype = str(spec["archetype"])
    beat = _beat_at(spec, int(next_state["beat_index"]))
    config = beat["config"]
    max_steps = int(beat["max_steps"])
    core = next_state["core"]
    default_rule = _default_rule_id(spec, beat)

    next_state["steps"] = int(next_state["steps"]) + 1
    beat_won = False
    beat_lost = False

    if archetype == "system_balancer":
        lever = next(lv for lv in config["levers"] if str(lv["id"]) == action_id)
        cooldowns = core["cooldowns"]
        for lid in list(cooldowns.keys()):
            if int(cooldowns[lid]) > 0:
                cooldowns[lid] = int(cooldowns[lid]) - 1
        lv_cd = int(lever.get("cooldown") or 0)
        if lv_cd > 0:
            cooldowns[str(lever["id"])] = lv_cd

        effects = lever.get("effects") or {}
        breach = False
        meter_values = core["meter_values"]
        for m in config["meters"]:
            mid = str(m["id"])
            nv = round4(
                _clamp(
                    round4(float(meter_values[mid]) + float(effects.get(mid, 0.0)) + float(m["drift"])),
                    float(m["min"]),
                    float(m["max"]),
                )
            )
            meter_values[mid] = nv
            if nv < float(m["danger_low"]) or nv > float(m["danger_high"]):
                breach = True

        if breach:
            core["stability"] = int(core["stability"]) - 1
            next_state["last_cause"] = str(lever.get("cause_on_fail") or "System breached safety band")
            next_state["cause_rule_id"] = str(lever.get("rule_id") or default_rule)

        in_target = all(
            float(m["target_min"]) <= float(meter_values[str(m["id"])]) <= float(m["target_max"])
            for m in config["meters"]
        )
        core["hold_streak"] = int(core["hold_streak"]) + 1 if in_target else 0

        if int(core["stability"]) <= 0:
            beat_lost = True
        elif int(core["hold_streak"]) >= int(config["hold_turns"]):
            beat_won = True
        elif int(next_state["steps"]) >= max_steps:
            beat_lost = True

    elif archetype == "flow_router":
        if action_id.startswith("toggle:"):
            nid = action_id.split(":", 1)[1]
            node = next(n for n in config["nodes"] if str(n["id"]) == nid)
            options = node["state_options"]
            cur_opt = core["node_states"].get(nid, str(options[0]))
            next_idx = (options.index(cur_opt) + 1) % len(options) if cur_opt in options else 0
            core["node_states"][nid] = str(options[next_idx])
            energized, sink_signals, _ = _flow_propagate(config, core["node_states"])
            core["energized_nodes"] = energized
            core["sink_signals"] = sink_signals
            if int(next_state["steps"]) >= max_steps:
                beat_lost = True
        else:  # pulse
            core["pulse_count"] = int(core["pulse_count"]) + 1
            energized, sink_signals, hit_traps = _flow_propagate(config, core["node_states"])
            core["energized_nodes"] = energized
            core["sink_signals"] = sink_signals
            required_sinks = [str(s) for s in config.get("required_sinks") or []]
            target_signal = str(config["target_signal"])
            if hit_traps:
                core["integrity"] = int(core["integrity"]) - 1
                next_state["last_cause"] = str(hit_traps[0].get("trap_cause") or "Signal hit an unsafe branch")
                next_state["cause_rule_id"] = str(hit_traps[0].get("trap_rule_id") or default_rule)
            elif required_sinks and all(sink_signals.get(s) == target_signal for s in required_sinks):
                beat_won = True
            else:
                core["integrity"] = int(core["integrity"]) - 1
                next_state["last_cause"] = "Signal did not reach all required outputs cleanly"
                next_state["cause_rule_id"] = default_rule
            if not beat_won and (int(core["integrity"]) <= 0 or int(next_state["steps"]) >= max_steps):
                beat_lost = True

    elif archetype == "conveyor_triage":
        bin_id = action_id.split(":", 1)[1]
        order = core["order"]
        cursor = int(core["cursor"])
        item = config["items"][order[cursor]]
        if bin_id == str(item["correct_bin"]):
            core["sorted_count"] = int(core["sorted_count"]) + 1
            core["streak"] = int(core["streak"]) + 1
        else:
            core["errors"] = int(core["errors"]) + 1
            core["streak"] = 0
            next_state["last_cause"] = str(item.get("trap_cause") or "Item routed to wrong bin")
            next_state["cause_rule_id"] = str(item.get("rule_id") or default_rule)
        core["cursor"] = cursor + 1
        max_errors = int(config.get("max_errors", 1))
        if int(core["errors"]) > max_errors:
            beat_lost = True
        elif int(core["cursor"]) >= len(order):
            beat_won = True
        elif int(next_state["steps"]) >= max_steps:
            beat_lost = True

    elif archetype == "spatial_forge":
        if action_id.startswith("add:"):
            iid = action_id.split(":", 1)[1]
            core["counts"][iid] = int(core["counts"].get(iid, 0)) + 1
            if int(next_state["steps"]) >= max_steps:
                beat_lost = True
        elif action_id.startswith("sub:"):
            iid = action_id.split(":", 1)[1]
            core["counts"][iid] = max(0, int(core["counts"].get(iid, 0)) - 1)
            if int(next_state["steps"]) >= max_steps:
                beat_lost = True
        else:  # forge
            trap_ing = next(
                (ing for ing in config["ingredients"] if ing.get("is_trap") and int(core["counts"].get(str(ing["id"]), 0)) > 0),
                None,
            )
            if trap_ing is not None:
                core["attempts_left"] = int(core["attempts_left"]) - 1
                next_state["last_cause"] = str(trap_ing.get("trap_cause") or "Incompatible component destabilized synthesis")
                next_state["cause_rule_id"] = str(trap_ing.get("rule_id") or default_rule)
            else:
                profile = _forge_profile(config, core["counts"])
                target = config["target_profile"]
                tol = float(config.get("tolerance", 0))
                if all(
                    abs(profile[str(ax["id"])] - float(target.get(str(ax["id"]), 0.0))) <= tol + 1e-9
                    for ax in config["axes"]
                ):
                    beat_won = True
                else:
                    core["attempts_left"] = int(core["attempts_left"]) - 1
                    next_state["last_cause"] = "Synthesis ratio out of balance"
                    next_state["cause_rule_id"] = default_rule
            if not beat_won and (int(core["attempts_left"]) <= 0 or int(next_state["steps"]) >= max_steps):
                beat_lost = True

    elif archetype == "trajectory_lab":
        if action_id.startswith("inc:") or action_id.startswith("dec:"):
            op, cid = action_id.split(":", 1)
            ctrl = next(c for c in config["controls"] if str(c["id"]) == cid)
            delta = float(ctrl["step"]) if op == "inc" else -float(ctrl["step"])
            core["params"][cid] = round4(
                _clamp(float(core["params"][cid]) + delta, float(ctrl["min"]), float(ctrl["max"]))
            )
            if int(next_state["steps"]) >= max_steps:
                beat_lost = True
        else:  # launch
            outcome, hazard, _ = evaluate_trajectory(config, core["params"])
            core["last_outcome"] = outcome
            rule_id = str(config.get("rule_id") or default_rule)
            if outcome == "hit":
                beat_won = True
            elif outcome == "hazard":
                core["launches_left"] = int(core["launches_left"]) - 1
                next_state["last_cause"] = str((hazard or {}).get("cause") or "Trajectory intersected hazard zone")
                next_state["cause_rule_id"] = str((hazard or {}).get("rule_id") or rule_id)
            else:
                core["launches_left"] = int(core["launches_left"]) - 1
                next_state["last_cause"] = "Trajectory missed target zone"
                next_state["cause_rule_id"] = rule_id
            if not beat_won and (int(core["launches_left"]) <= 0 or int(next_state["steps"]) >= max_steps):
                beat_lost = True

    if beat_won:
        _handle_beat_win(spec, next_state)
    elif beat_lost:
        next_state["status"] = "lost"

    return next_state


def preview_action(spec: dict[str, Any], state: dict[str, Any], action_id: str) -> dict[str, Any]:
    """Speculative consequence preview via snapshot copy without mutating state."""
    legal_ids = {a["id"] for a in legal_actions(spec, state)}
    if action_id not in legal_ids:
        return {
            "action_id": action_id,
            "legal": False,
            "tags": [],
            "next_status": str(state.get("status", "playing")),
            "beat_advanced": False,
            "progress_before": progress(spec, state),
            "progress_after": progress(spec, state),
            "last_cause": state.get("last_cause"),
            "cause_rule_id": state.get("cause_rule_id"),
            "deltas": {},
        }
    tags = action_tags(spec, state, action_id)
    prog_before = progress(spec, state)
    next_state = apply_action(spec, state, action_id)
    prog_after = progress(spec, next_state)

    deltas: dict[str, Any] = {}
    archetype = str(spec["archetype"])
    same_beat = int(next_state["beat_index"]) == int(state["beat_index"])
    if same_beat:
        if archetype == "system_balancer":
            before_m = state["core"]["meter_values"]
            after_m = next_state["core"]["meter_values"]
            deltas["meters"] = {k: round4(float(after_m[k]) - float(before_m[k])) for k in before_m}
            deltas["stability"] = int(next_state["core"]["stability"]) - int(state["core"]["stability"])
        elif archetype == "flow_router":
            deltas["energized_nodes"] = list(next_state["core"]["energized_nodes"])
            deltas["sink_signals"] = dict(next_state["core"]["sink_signals"])
            deltas["integrity"] = int(next_state["core"]["integrity"]) - int(state["core"]["integrity"])
        elif archetype == "conveyor_triage":
            deltas["sorted_delta"] = int(next_state["core"]["sorted_count"]) - int(state["core"]["sorted_count"])
            deltas["errors_delta"] = int(next_state["core"]["errors"]) - int(state["core"]["errors"])
        elif archetype == "spatial_forge":
            beat = _beat_at(spec, int(state["beat_index"]))
            deltas["profile"] = _forge_profile(beat["config"], next_state["core"]["counts"])
            deltas["attempts_delta"] = int(next_state["core"]["attempts_left"]) - int(state["core"]["attempts_left"])
        elif archetype == "trajectory_lab":
            beat = _beat_at(spec, int(state["beat_index"]))
            outcome, _, dist = evaluate_trajectory(beat["config"], next_state["core"]["params"])
            deltas["projected_outcome"] = outcome
            deltas["target_distance"] = round4(dist)

    return {
        "action_id": action_id,
        "legal": True,
        "tags": tags,
        "next_status": str(next_state["status"]),
        "beat_advanced": int(next_state["beat_index"]) > int(state["beat_index"]),
        "progress_before": prog_before,
        "progress_after": prog_after,
        "last_cause": next_state.get("last_cause"),
        "cause_rule_id": next_state.get("cause_rule_id"),
        "deltas": deltas,
    }


def progress(spec: dict[str, Any], state: dict[str, Any]) -> float:
    """Return normalized world progress in [0.0, 1.0]."""
    if state.get("status") == "won":
        return 1.0
    beats = spec.get("beats") or []
    total_beats = max(1, len(beats))
    beat_idx = int(state.get("beat_index", 0))
    beat = _beat_at(spec, beat_idx)
    config = beat["config"]
    core = state["core"]
    archetype = str(spec["archetype"])

    beat_prog = 0.0
    if archetype == "system_balancer":
        hold_turns = max(1, int(config.get("hold_turns", 1)))
        meters = config.get("meters") or []
        in_target = sum(
            1
            for m in meters
            if float(m["target_min"]) <= float(core["meter_values"][str(m["id"])]) <= float(m["target_max"])
        )
        beat_prog = min(0.95, (int(core["hold_streak"]) / hold_turns) * 0.6 + (in_target / max(1, len(meters))) * 0.4)
    elif archetype == "flow_router":
        req = config.get("required_sinks") or []
        target_sig = str(config["target_signal"])
        _, sink_signals, traps = _flow_propagate(config, core["node_states"])
        if not traps and req:
            matched = sum(1 for s in req if sink_signals.get(str(s)) == target_sig)
            beat_prog = min(0.95, matched / len(req))
    elif archetype == "conveyor_triage":
        total = max(1, len(core.get("order") or []))
        beat_prog = min(0.95, int(core.get("sorted_count", 0)) / total)
    elif archetype == "spatial_forge":
        has_trap = any(
            ing.get("is_trap") and int(core["counts"].get(str(ing["id"]), 0)) > 0
            for ing in config["ingredients"]
        )
        if not has_trap:
            target = config.get("target_profile") or {}
            target_l1 = max(1.0, sum(abs(float(v)) for v in target.values()))
            dist = _forge_l1_distance(config, core["counts"])
            beat_prog = min(0.95, max(0.0, 1.0 - dist / target_l1))
    elif archetype == "trajectory_lab":
        outcome, _, dist = evaluate_trajectory(config, core["params"])
        if outcome == "hit":
            beat_prog = 0.95
        else:
            beat_prog = min(0.9, max(0.0, 1.0 - dist / 0.8))

    return round4(_clamp((beat_idx + beat_prog) / total_beats, 0.0, 1.0))


def phase(spec: dict[str, Any], state: dict[str, Any]) -> str:
    """Return canonical phase string ('won', 'lost', or 'beat_<idx>_<kind>')."""
    status = str(state.get("status", "playing"))
    if status in {"won", "lost"}:
        return status
    beat_idx = int(state.get("beat_index", 0))
    beat = _beat_at(spec, beat_idx)
    return f"beat_{beat_idx}_{beat.get('kind', 'practice')}"


def state_hash(spec: dict[str, Any], state: dict[str, Any]) -> str:
    """Compute FNV-1a 32-bit hash over canonical {archetype, beat_index, status, steps, rng, core}."""
    payload = {
        "archetype": str(spec["archetype"]),
        "beat_index": int(state["beat_index"]),
        "status": str(state["status"]),
        "steps": int(state["steps"]),
        "rng": int(state["rng"]) & 0xFFFFFFFF,
        "core": state["core"],
    }
    return fnv1a32(canonical_json(payload))


def observe_text(spec: dict[str, Any], state: dict[str, Any]) -> str:
    """Return compact answer-free state description for tutor telemetry."""
    beats = spec.get("beats") or []
    beat_idx = int(state.get("beat_index", 0))
    beat = _beat_at(spec, beat_idx)
    config = beat["config"]
    core = state["core"]
    archetype = str(spec["archetype"])
    header = (
        f"Beat {beat_idx + 1}/{max(1, len(beats))} ({beat.get('kind', 'practice')}) "
        f"{state.get('status')} step={state.get('steps')}/{beat.get('max_steps')}"
    )

    if archetype == "system_balancer":
        meters_str = ", ".join(
            f"{m['label']}={core['meter_values'][str(m['id'])]}{m.get('unit', '')}"
            for m in config["meters"]
        )
        detail = f"{meters_str}; hold={core['hold_streak']}/{config['hold_turns']}; stability={core['stability']}/3"
    elif archetype == "flow_router":
        sinks = core.get("sink_signals") or {}
        sinks_str = ", ".join(f"{k}:{v}" for k, v in sorted(sinks.items())) or "none"
        detail = f"energized={len(core.get('energized_nodes') or [])}; sinks={sinks_str}; integrity={core['integrity']}/3"
    elif archetype == "conveyor_triage":
        order = core.get("order") or []
        cursor = int(core.get("cursor", 0))
        cur_item = config["items"][order[cursor]]["label"] if cursor < len(order) else "done"
        detail = (
            f"item={cur_item}; sorted={core['sorted_count']}/{len(order)}; "
            f"errors={core['errors']}/{config.get('max_errors', 1)}"
        )
    elif archetype == "spatial_forge":
        profile = _forge_profile(config, core["counts"])
        prof_str = ", ".join(f"{ax['label']}={profile[str(ax['id'])]}" for ax in config["axes"])
        detail = f"mix=({prof_str}); attempts={core['attempts_left']}/3"
    else:  # trajectory_lab
        p_str = ", ".join(
            f"{c['label']}={core['params'][str(c['id'])]}{c.get('unit', '')}"
            for c in config["controls"]
        )
        detail = f"{p_str}; launches={core['launches_left']}; last={core['last_outcome']}"

    cause = state.get("last_cause")
    if cause:
        return f"{header}; {detail}; cause={cause}"
    return f"{header}; {detail}"


def replay_actions(
    spec: dict[str, Any],
    seed: int,
    actions: list[dict[str, Any] | str],
) -> dict[str, Any]:
    """Authoritatively replay an action sequence from seed for anti-tamper server grading."""
    state = init_world(spec, seed)
    valid_actions = 0
    invalid_actions = 0
    total_beats = max(1, len(spec.get("beats") or []))

    for entry in actions:
        if state["status"] != "playing":
            break
        if isinstance(entry, dict):
            action_id = entry.get("action_id")
            beat_hint = entry.get("beat")
            if beat_hint is not None and int(beat_hint) != int(state["beat_index"]):
                invalid_actions += 1
                continue
        else:
            action_id = entry
        if not isinstance(action_id, str) or not action_id:
            invalid_actions += 1
            continue
        legal_ids = {a["id"] for a in legal_actions(spec, state)}
        if action_id not in legal_ids:
            invalid_actions += 1
            continue
        state = apply_action(spec, state, action_id)
        valid_actions += 1

    beats_completed = int(state.get("beat_won_count", 0))
    beat_outcomes: dict[str, Literal["correct", "incorrect"]] = {
        f"beat_{i}": ("correct" if i < beats_completed else "incorrect")
        for i in range(total_beats)
    }

    return {
        "status": str(state["status"]),
        "beats_completed": beats_completed,
        "total_beats": total_beats,
        "beat_outcomes": beat_outcomes,
        "progress": progress(spec, state),
        "phase": phase(spec, state),
        "final_hash": state_hash(spec, state),
        "valid_actions": valid_actions,
        "invalid_actions": invalid_actions,
        "violated_rules": dict(state.get("violated_rules") or {}),
        "followed_rules": dict(state.get("followed_rules") or {}),
        "last_cause": state.get("last_cause"),
        "cause_rule_id": state.get("cause_rule_id"),
        "observe_text": observe_text(spec, state),
        "final_state": state,
    }
