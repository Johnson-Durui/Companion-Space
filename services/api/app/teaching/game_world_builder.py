from __future__ import annotations

from functools import lru_cache
import copy
import hashlib
import json
import math
import re
import unicodedata
from typing import Any

from app.core.config import APP_ROOT
from app.llm.errors import LLMOutputError
from app.llm.gateway import LLMGateway
from app.llm.prompts import data_block
from app.llm.tagged import parse_blocks
from app.providers.errors import ProviderError
from app.teaching.game_world_kernel import (
    STYLE_PACK_IDS,
    WORLD_ARCHETYPES,
    StylePackId,
    WorldArchetype,
    evaluate_trajectory,
    round4,
    trajectory_samples,
)
from app.teaching.game_world_verifier import GameAnythingVerifier, compute_word_count

_ARCHETYPE_KEYWORDS: tuple[tuple[WorldArchetype, tuple[str, ...]], ...] = (
    ("flow_router", ("circuit", "network", "flow", "pipe", "route", "signal", "protocol", "pathway", "graph", "logic", "gate", "流路", "通路", "电路", "路由", "信号")),
    ("conveyor_triage", ("sort", "classify", "triage", "filter", "category", "taxonom", "species", "organelle", "case", "audit", "分拣", "分类", "归类", "甄别")),
    ("spatial_forge", ("ratio", "mix", "blend", "react", "stoich", "synthes", "compound", "recipe", "matrix", "vector", "forge", "molecule", "合成", "配比", "化学", "方程")),
    ("trajectory_lab", ("wave", "orbit", "curve", "decay", "parabola", "launch", "force", "velocity", "angle", "freq", "graph", "physics", "motion", "轨迹", "曲线", "抛体", "波动", "衰减")),
    ("system_balancer", ("balance", "equilib", "homeosta", "policy", "rate", "ecosys", "market", "supply", "demand", "pressure", "feedback", "平衡", "稳态", "反馈", "调控", "热力")),
)
_STYLE_KEYWORDS: tuple[tuple[StylePackId, tuple[str, ...]], ...] = (
    ("neon-instrument", ("neon", "cyber", "circuit", "laser", "oscilloscope", "instrument", "synth", "霓虹", "赛博", "仪表")),
    ("ink-and-paper", ("ink", "paper", "sketch", "blueprint", "notebook", "archive", "manuscript", "纸墨", "手绘", "墨水")),
    ("cozy-pixel", ("pixel", "retro", "cozy", "arcade", "8-bit", "16-bit", "farm", "像素", "复古", "暖意")),
    ("paper-cut-theatre", ("theatre", "theater", "stage", "craft", "origami", "cutout", "diorama", "剪纸", "剧场")),
    ("flat-vector", ("clean", "modern", "flat", "vector", "minimal", "lab", "矢量", "明快")),
)
_TERM_SPLIT = re.compile(r"[,;:\n/|，；：、]+")


@lru_cache(maxsize=1)
def _i18n_map() -> dict[str, str]:
    path = APP_ROOT / "services/api/app/i18n/zh-CN.json"
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _t(key: str, **kwargs: object) -> str:
    template = _i18n_map().get(key, key)
    return template.format(**kwargs) if kwargs else template


def _norm(value: object) -> str:
    return " ".join(unicodedata.normalize("NFKC", "" if value is None else str(value)).split()).strip()


def _clip(text: str, limit: int) -> str:
    cleaned = _norm(text)
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: max(1, limit - 1)].rstrip(" ,;:-") + "."


def _short_label(text: str, limit: int = 24) -> str:
    cleaned = _norm(text)
    if len(cleaned) <= limit:
        return cleaned
    words = cleaned.split()
    out = ""
    for w in words:
        cand = f"{out} {w}".strip()
        if len(cand) > limit:
            break
        out = cand
    return out or cleaned[:limit].strip()


def _short_symbol(text: str, fallback: str) -> str:
    tokens = re.findall(r"[A-Za-z0-9]+", _norm(text))
    if tokens:
        head = tokens[0][:3].upper()
        if head:
            return head
    cleaned = _norm(text)
    if cleaned:
        return cleaned[:2]
    return fallback


def _stable_seed(*parts: object) -> int:
    material = "|".join(_norm(p) for p in parts if p is not None)
    digest = hashlib.sha256(material.encode("utf-8")).digest()
    val = int.from_bytes(digest[:4], "big") & 0x7FFFFFFF
    return val if val > 0 else 104729


def _json_block(name: str, value: object) -> str:
    return data_block(name, json.dumps(value, ensure_ascii=False, separators=(",", ":")))


def _parse_game_world(raw: str) -> dict[str, Any]:
    nodes = parse_blocks(raw)
    node = next((n for n in nodes if n.tag == "game_world"), None)
    text = (node.text if node is not None else raw or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```[A-Za-z0-9_-]*\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    parsed = json.loads(text)
    if not isinstance(parsed, dict):
        raise ValueError("Generated game world must be a JSON object.")
    return parsed


def infer_archetype(
    *,
    requested: str | None,
    kp_info: dict[str, Any],
    inspiration: str | None = None,
    slide_ctx: dict[str, Any] | None = None,
    seed: int = 104729,
) -> WorldArchetype:
    if isinstance(requested, str) and requested in WORLD_ARCHETYPES:
        return requested  # type: ignore[return-value]
    corpus = " ".join([
        _norm(inspiration or ""),
        _norm(kp_info.get("name") or ""),
        _norm(kp_info.get("summary") or ""),
        _norm(kp_info.get("formula") or ""),
        _norm((slide_ctx or {}).get("title") or ""),
    ]).casefold()
    for arch, keywords in _ARCHETYPE_KEYWORDS:
        if any(kw in corpus for kw in keywords):
            return arch
    return WORLD_ARCHETYPES[seed % len(WORLD_ARCHETYPES)]


def infer_style_pack(
    *,
    requested: str | None,
    archetype: WorldArchetype,
    inspiration: str | None = None,
    instruction: str | None = None,
) -> StylePackId:
    if isinstance(requested, str) and requested in STYLE_PACK_IDS:
        return requested  # type: ignore[return-value]
    cue = f"{_norm(inspiration or '')} {_norm(instruction or '')}".casefold()
    for pack, keywords in _STYLE_KEYWORDS:
        if any(kw in cue for kw in keywords):
            return pack
    defaults: dict[WorldArchetype, StylePackId] = {
        "system_balancer": "flat-vector",
        "flow_router": "neon-instrument",
        "conveyor_triage": "cozy-pixel",
        "spatial_forge": "paper-cut-theatre",
        "trajectory_lab": "ink-and-paper",
    }
    return defaults[archetype]


def _extract_domain_materials(
    kp_info: dict[str, Any],
    *,
    slide_ctx: dict[str, Any] | None = None,
    excerpts: list[dict[str, Any]] | None = None,
    inspiration: str | None = None,
) -> dict[str, Any]:
    kp_id = str(kp_info.get("id") or "") or None
    kp_name = _short_label(str(kp_info.get("name") or _t("gw_default_kp")), 36)
    summary = _norm(kp_info.get("summary") or "")
    formula = _norm(kp_info.get("formula") or "")

    raw_concepts: list[str] = []
    for entry in kp_info.get("must_know") or []:
        t = _norm(entry)
        if t and t not in raw_concepts:
            raw_concepts.append(t)
    if slide_ctx:
        s_spec = slide_ctx.get("slide_block_spec") or slide_ctx.get("slide_spec") or {}
        for entry in s_spec.get("bullets") or []:
            t = _norm(entry.get("text") if isinstance(entry, dict) else entry)
            if t and t not in raw_concepts:
                raw_concepts.append(t)
    if summary:
        for seg in _TERM_SPLIT.split(summary):
            t = _norm(seg)
            if len(t) >= 3 and t not in raw_concepts:
                raw_concepts.append(t)
    if excerpts:
        for ex in excerpts[:2]:
            content = _norm(ex.get("content") or "")
            for seg in content.split("."):
                t = _norm(seg)
                if 6 <= len(t) <= 80 and t not in raw_concepts:
                    raw_concepts.append(t)
                    if len(raw_concepts) >= 6:
                        break

    raw_pitfalls: list[str] = []
    for entry in kp_info.get("pitfalls") or []:
        t = _norm(entry)
        if t and t not in raw_pitfalls:
            raw_pitfalls.append(t)

    c1 = _short_label(raw_concepts[0], 22) if len(raw_concepts) >= 1 else _short_label(kp_name, 22)
    c2 = _short_label(raw_concepts[1], 22) if len(raw_concepts) >= 2 else _t("gw_default_c2")
    c3 = _short_label(raw_concepts[2], 22) if len(raw_concepts) >= 3 else (
        _short_label(formula, 22) if formula else _t("gw_default_c3")
    )

    p1 = _clip(raw_pitfalls[0], 78) if len(raw_pitfalls) >= 1 else _t("gw_p1", c1=c1)
    p2 = _clip(raw_pitfalls[1], 78) if len(raw_pitfalls) >= 2 else _t("gw_p2", c1=c1, c2=c2)
    p3 = _clip(raw_pitfalls[2], 78) if len(raw_pitfalls) >= 3 else _t("gw_p3", c3=c3)

    s1 = _clip(raw_concepts[0], 92) if len(raw_concepts) >= 1 else _t("gw_s1", c1=kp_name)
    s2 = _clip(raw_concepts[1], 92) if len(raw_concepts) >= 2 else _t("gw_s2", c1=c1, c2=c2)
    s3 = _clip(raw_concepts[2], 92) if len(raw_concepts) >= 3 else _t("gw_s3", c3=c3)

    rules = [
        {
            "id": "K1",
            "kind": "skill",
            "statement": s1,
            "misconception": p1,
            "boundary": "exact",
            "visible_consequence": _t("gw_vc1", c1=c1),
            "kp_id": kp_id,
        },
        {
            "id": "K2",
            "kind": "skill",
            "statement": s2,
            "misconception": p2,
            "boundary": "exact",
            "visible_consequence": _t("gw_vc2", c2=c2),
            "kp_id": kp_id,
        },
        {
            "id": "K3",
            "kind": "fact",
            "statement": s3,
            "misconception": p3,
            "boundary": "simplified",
            "visible_consequence": _t("gw_vc3", c3=c3),
            "kp_id": kp_id,
        },
    ]

    return {
        "kp_id": kp_id,
        "kp_name": kp_name,
        "c1": c1,
        "c2": c2,
        "c3": c3,
        "rules": rules,
        "inspiration": _clip(inspiration, 80) if inspiration and _norm(inspiration) else None,
    }


def _reprioritize_rules(
    rules: list[dict[str, Any]],
    focus_rule_ids: list[str] | None,
) -> list[dict[str, Any]]:
    if not focus_rule_ids:
        return rules
    by_id = {str(r["id"]): r for r in rules}
    ordered: list[dict[str, Any]] = []
    for rid in focus_rule_ids:
        if rid in by_id and by_id[rid] not in ordered:
            ordered.append(by_id[rid])
    for r in rules:
        if r not in ordered:
            ordered.append(r)
    return ordered


def _build_system_balancer_spec(
    dom: dict[str, Any],
    *,
    style_pack: StylePackId,
    difficulty_tier: int,
    seed: int,
    parent_game_id: str | None,
) -> dict[str, Any]:
    rules = dom["rules"]
    r1, r2, r3 = rules[0]["id"], rules[1]["id"], rules[2]["id"]
    c1, c2, c3 = dom["c1"], dom["c2"], dom["c3"]
    hold_p = 1 if difficulty_tier == 0 else 2
    step_bonus = max(0, 2 - difficulty_tier)
    beat2_kind = "twist" if difficulty_tier >= 2 else "test"

    beats = [
        {
            "index": 0,
            "kind": "teach",
            "title": _t("gw_sb_b0_title"),
            "goal_hint": _t("gw_sb_b0_goal", c1=c1),
            "rules": [r1],
            "new_concepts": [c1],
            "max_steps": 8 + step_bonus,
            "config": {
                "hold_turns": 1,
                "meters": [
                    {
                        "id": "m1",
                        "label": c1,
                        "unit": "%",
                        "min": 0,
                        "max": 100,
                        "start": 30,
                        "target_min": 50,
                        "target_max": 70,
                        "danger_low": 15,
                        "danger_high": 85,
                        "drift": -4,
                    },
                    {
                        "id": "m2",
                        "label": c2,
                        "unit": "%",
                        "min": 0,
                        "max": 100,
                        "start": 60,
                        "target_min": 45,
                        "target_max": 70,
                        "danger_low": 15,
                        "danger_high": 85,
                        "drift": 2,
                    },
                ],
                "levers": [
                    {
                        "id": "lv_trim",
                        "label": _t("gw_sb_lv_trim", c1=c1),
                        "verb": "adjust",
                        "effects": {"m1": 18, "m2": -4},
                        "rule_id": r1,
                        "is_misconception": False,
                        "cooldown": 0,
                        "cause_on_fail": _t("gw_sb_fail_out", c=c1),
                    },
                    {
                        "id": "lv_damp",
                        "label": _t("gw_sb_lv_damp", c2=c2),
                        "verb": "dampen",
                        "effects": {"m1": 6, "m2": -14},
                        "rule_id": r1,
                        "is_misconception": False,
                        "cooldown": 0,
                        "cause_on_fail": _t("gw_sb_fail_low", c=c2),
                    },
                    {
                        "id": "lv_surge",
                        "label": _t("gw_sb_lv_surge", c1=c1),
                        "verb": "overdrive",
                        "effects": {"m1": 60, "m2": -50},
                        "rule_id": r1,
                        "is_misconception": True,
                        "cooldown": 0,
                        "cause_on_fail": rules[0]["visible_consequence"],
                    },
                ],
            },
        },
        {
            "index": 1,
            "kind": "practice",
            "title": _t("gw_sb_b1_title"),
            "goal_hint": _t("gw_sb_b1_goal", c1=c1, c2=c2),
            "rules": [r2],
            "new_concepts": [c2],
            "max_steps": 9 + step_bonus,
            "config": {
                "hold_turns": hold_p,
                "meters": [
                    {
                        "id": "m1",
                        "label": c1,
                        "unit": "%",
                        "min": 0,
                        "max": 100,
                        "start": 76,
                        "target_min": 45,
                        "target_max": 65,
                        "danger_low": 15,
                        "danger_high": 85,
                        "drift": 4,
                    },
                    {
                        "id": "m2",
                        "label": c2,
                        "unit": "%",
                        "min": 0,
                        "max": 100,
                        "start": 30,
                        "target_min": 45,
                        "target_max": 65,
                        "danger_low": 15,
                        "danger_high": 85,
                        "drift": -3,
                    },
                ],
                "levers": [
                    {
                        "id": "lv_vent",
                        "label": _t("gw_sb_lv_vent", c1=c1),
                        "verb": "vent",
                        "effects": {"m1": -18, "m2": 16},
                        "rule_id": r2,
                        "is_misconception": False,
                        "cooldown": 1,
                        "cause_on_fail": _t("gw_sb_fail_shift", c=c1),
                    },
                    {
                        "id": "lv_hold",
                        "label": _t("gw_sb_lv_hold", c2=c2),
                        "verb": "trim",
                        "effects": {"m1": -8, "m2": 12},
                        "rule_id": r2,
                        "is_misconception": False,
                        "cooldown": 0,
                        "cause_on_fail": _t("gw_sb_fail_over", c=c2),
                    },
                    {
                        "id": "lv_push",
                        "label": _t("gw_sb_lv_push"),
                        "verb": "push",
                        "effects": {"m1": 25, "m2": -25},
                        "rule_id": r2,
                        "is_misconception": True,
                        "cooldown": 0,
                        "cause_on_fail": rules[1]["visible_consequence"],
                    },
                ],
            },
        },
        {
            "index": 2,
            "kind": beat2_kind,
            "title": _t("gw_sb_b2_title"),
            "goal_hint": _t("gw_sb_b2_goal", hold=hold_p),
            "rules": [r1, r2, r3],
            "new_concepts": [c3],
            "max_steps": 10 + step_bonus,
            "config": {
                "hold_turns": hold_p,
                "meters": [
                    {
                        "id": "m1",
                        "label": c1,
                        "unit": "%",
                        "min": 0,
                        "max": 100,
                        "start": 28,
                        "target_min": 45,
                        "target_max": 68,
                        "danger_low": 15,
                        "danger_high": 85,
                        "drift": -4,
                    },
                    {
                        "id": "m2",
                        "label": c2,
                        "unit": "%",
                        "min": 0,
                        "max": 100,
                        "start": 74,
                        "target_min": 42,
                        "target_max": 65,
                        "danger_low": 15,
                        "danger_high": 85,
                        "drift": 3,
                    },
                    {
                        "id": "m3",
                        "label": c3,
                        "unit": "%",
                        "min": 0,
                        "max": 100,
                        "start": 55,
                        "target_min": 40,
                        "target_max": 70,
                        "danger_low": 20,
                        "danger_high": 82,
                        "drift": -5,
                    },
                ],
                "levers": [
                    {
                        "id": "lv_core",
                        "label": _t("gw_sb_lv_core", c1=c1),
                        "verb": "lift",
                        "effects": {"m1": 22, "m2": -4, "m3": 6},
                        "rule_id": r1,
                        "is_misconception": False,
                        "cooldown": 1,
                        "cause_on_fail": _t("gw_sb_fail_low", c=c1),
                    },
                    {
                        "id": "lv_couple",
                        "label": _t("gw_sb_lv_couple", c2=c2),
                        "verb": "ease",
                        "effects": {"m1": 2, "m2": -18, "m3": 8},
                        "rule_id": r2,
                        "is_misconception": False,
                        "cooldown": 1,
                        "cause_on_fail": _t("gw_sb_fail_over", c=c2),
                    },
                    {
                        "id": "lv_lock",
                        "label": _t("gw_sb_lv_lock", c3=c3),
                        "verb": "stabilize",
                        "effects": {"m1": 6, "m2": -4, "m3": 4},
                        "rule_id": r3,
                        "is_misconception": False,
                        "cooldown": 0,
                        "cause_on_fail": _t("gw_sb_fail_eq", c=c3),
                    },
                    {
                        "id": "lv_bypass",
                        "label": _t("gw_sb_lv_bypass", c3=c3),
                        "verb": "bypass",
                        "effects": {"m1": -20, "m2": 24, "m3": -38},
                        "rule_id": r3,
                        "is_misconception": True,
                        "cooldown": 0,
                        "cause_on_fail": rules[2]["visible_consequence"],
                    },
                ],
            },
        },
    ]

    return {
        "mechanic": "playable_world",
        "schema_version": 1,
        "title": _clip(_t("gw_sb_title", kp=dom["kp_name"]), 60),
        "prompt": _clip(_t("gw_sb_prompt", c1=c1, c2=c2, c3=c3), 120),
        "tagline": _clip(_t("gw_sb_tagline", kp=dom["kp_name"]), 80),
        "practitioner": _t("gw_sb_role"),
        "core_verb": _t("gw_sb_verb"),
        "archetype": "system_balancer",
        "style_pack": style_pack,
        "difficulty_tier": difficulty_tier,
        "seed": seed,
        "inspiration": dom["inspiration"],
        "parent_game_id": parent_game_id,
        "knowledge_rules": rules,
        "beats": beats,
        "onboarding": {
            "goal": _t("gw_sb_ob_goal", c1=c1),
            "first_action_id": "lv_trim",
            "prompt": _t("gw_sb_ob_prompt", c1=c1),
            "confirm": _t("gw_sb_ob_confirm"),
        },
    }


def _build_flow_router_spec(
    dom: dict[str, Any],
    *,
    style_pack: StylePackId,
    difficulty_tier: int,
    seed: int,
    parent_game_id: str | None,
) -> dict[str, Any]:
    rules = dom["rules"]
    r1, r2, r3 = rules[0]["id"], rules[1]["id"], rules[2]["id"]
    c1, c2, c3 = dom["c1"], dom["c2"], dom["c3"]
    step_bonus = max(0, 2 - difficulty_tier)
    beat2_kind = "twist" if difficulty_tier >= 2 else "test"

    st_bypass, st_filter = _t("gw_fr_st_bypass"), _t("gw_fr_st_filter")
    st_direct, st_split = _t("gw_fr_st_direct"), _t("gw_fr_st_split")
    st_raw, st_refine = _t("gw_fr_st_raw"), _t("gw_fr_st_refine")
    st_loop, st_stage = _t("gw_fr_st_loop"), _t("gw_fr_st_stage")
    st_leak, st_guard = _t("gw_fr_st_leak"), _t("gw_fr_st_guard")
    st_vent, st_route = _t("gw_fr_st_vent"), _t("gw_fr_st_route")

    beats = [
        {
            "index": 0,
            "kind": "teach",
            "title": _t("gw_fr_b0_title"),
            "goal_hint": _t("gw_fr_b0_goal", c1=c1),
            "rules": [r1],
            "new_concepts": [c1],
            "max_steps": 6 + step_bonus,
            "config": {
                "nodes": [
                    {"id": "src", "label": _t("gw_fr_node_in"), "kind": "source", "x": 0.12, "y": 0.50},
                    {
                        "id": "sw1",
                        "label": c1,
                        "kind": "switch",
                        "x": 0.36,
                        "y": 0.50,
                        "state_options": [st_bypass, st_filter],
                        "initial_state": st_bypass,
                        "rule_id": r1,
                    },
                    {"id": "gate1", "label": _t("gw_fr_node_stage"), "kind": "gate", "x": 0.64, "y": 0.28},
                    {"id": "trap1", "label": _t("gw_fr_node_short"), "kind": "gate", "x": 0.64, "y": 0.72},
                    {"id": "out1", "label": _t("gw_fr_node_out"), "kind": "sink", "x": 0.88, "y": 0.50},
                ],
                "edges": [
                    {"id": "e1", "from": "src", "to": "sw1"},
                    {
                        "id": "e_trap1",
                        "from": "sw1",
                        "to": "trap1",
                        "active_when_state": st_bypass,
                        "signal_transform": "corrupt",
                        "is_trap": True,
                        "trap_rule_id": r1,
                        "trap_cause": rules[0]["visible_consequence"],
                    },
                    {"id": "e_t1o", "from": "trap1", "to": "out1"},
                    {
                        "id": "e_ok1",
                        "from": "sw1",
                        "to": "gate1",
                        "active_when_state": st_filter,
                        "signal_transform": "valid",
                    },
                    {"id": "e_g1o", "from": "gate1", "to": "out1"},
                ],
                "required_sinks": ["out1"],
                "target_signal": "valid",
            },
        },
        {
            "index": 1,
            "kind": "practice",
            "title": _t("gw_fr_b1_title"),
            "goal_hint": _t("gw_fr_b1_goal", c1=c1, c2=c2),
            "rules": [r2],
            "new_concepts": [c2],
            "max_steps": 8 + step_bonus,
            "config": {
                "nodes": [
                    {"id": "src", "label": _t("gw_fr_node_in"), "kind": "source", "x": 0.10, "y": 0.50},
                    {
                        "id": "sw1",
                        "label": c1,
                        "kind": "switch",
                        "x": 0.30,
                        "y": 0.50,
                        "state_options": [st_direct, st_split],
                        "initial_state": st_direct,
                        "rule_id": r2,
                    },
                    {
                        "id": "sw2",
                        "label": c2,
                        "kind": "switch",
                        "x": 0.52,
                        "y": 0.32,
                        "state_options": [st_raw, st_refine],
                        "initial_state": st_raw,
                        "rule_id": r2,
                    },
                    {"id": "gate1", "label": _t("gw_fr_node_bus"), "kind": "gate", "x": 0.72, "y": 0.48},
                    {"id": "out1", "label": _t("gw_fr_node_outa"), "kind": "sink", "x": 0.90, "y": 0.28},
                    {"id": "out2", "label": _t("gw_fr_node_outb"), "kind": "sink", "x": 0.90, "y": 0.72},
                ],
                "edges": [
                    {"id": "e1", "from": "src", "to": "sw1"},
                    {
                        "id": "e_t2a",
                        "from": "sw1",
                        "to": "out2",
                        "active_when_state": st_direct,
                        "signal_transform": "corrupt",
                        "is_trap": True,
                        "trap_rule_id": r2,
                        "trap_cause": rules[1]["visible_consequence"],
                    },
                    {"id": "e_s12", "from": "sw1", "to": "sw2", "active_when_state": st_split},
                    {
                        "id": "e_t2b",
                        "from": "sw2",
                        "to": "out1",
                        "active_when_state": st_raw,
                        "signal_transform": "corrupt",
                        "is_trap": True,
                        "trap_rule_id": r2,
                        "trap_cause": rules[1]["visible_consequence"],
                    },
                    {
                        "id": "e_s2g",
                        "from": "sw2",
                        "to": "gate1",
                        "active_when_state": st_refine,
                        "signal_transform": "valid",
                    },
                    {"id": "e_go1", "from": "gate1", "to": "out1"},
                    {"id": "e_go2", "from": "gate1", "to": "out2"},
                ],
                "required_sinks": ["out1", "out2"],
                "target_signal": "valid",
            },
        },
        {
            "index": 2,
            "kind": beat2_kind,
            "title": _t("gw_fr_b2_title"),
            "goal_hint": _t("gw_fr_b2_goal", c3=c3),
            "rules": [r1, r2, r3],
            "new_concepts": [c3],
            "max_steps": 10 + step_bonus,
            "config": {
                "nodes": [
                    {"id": "src", "label": _t("gw_fr_node_in"), "kind": "source", "x": 0.10, "y": 0.50},
                    {
                        "id": "sw1",
                        "label": c1,
                        "kind": "switch",
                        "x": 0.26,
                        "y": 0.50,
                        "state_options": [st_loop, st_stage],
                        "initial_state": st_loop,
                        "rule_id": r1,
                    },
                    {
                        "id": "sw2",
                        "label": c2,
                        "kind": "switch",
                        "x": 0.44,
                        "y": 0.36,
                        "state_options": [st_leak, st_guard],
                        "initial_state": st_leak,
                        "rule_id": r2,
                    },
                    {
                        "id": "sw3",
                        "label": c3,
                        "kind": "switch",
                        "x": 0.62,
                        "y": 0.36,
                        "state_options": [st_vent, st_route],
                        "initial_state": st_vent,
                        "rule_id": r3,
                    },
                    {"id": "gate1", "label": _t("gw_fr_node_core"), "kind": "gate", "x": 0.76, "y": 0.50},
                    {"id": "out1", "label": _t("gw_fr_node_outa"), "kind": "sink", "x": 0.90, "y": 0.28},
                    {"id": "out2", "label": _t("gw_fr_node_outb"), "kind": "sink", "x": 0.90, "y": 0.74},
                ],
                "edges": [
                    {"id": "e1", "from": "src", "to": "sw1"},
                    {
                        "id": "e_t1",
                        "from": "sw1",
                        "to": "out2",
                        "active_when_state": st_loop,
                        "signal_transform": "corrupt",
                        "is_trap": True,
                        "trap_rule_id": r1,
                        "trap_cause": rules[0]["visible_consequence"],
                    },
                    {"id": "e_12", "from": "sw1", "to": "sw2", "active_when_state": st_stage},
                    {
                        "id": "e_t2",
                        "from": "sw2",
                        "to": "out2",
                        "active_when_state": st_leak,
                        "signal_transform": "corrupt",
                        "is_trap": True,
                        "trap_rule_id": r2,
                        "trap_cause": rules[1]["visible_consequence"],
                    },
                    {"id": "e_23", "from": "sw2", "to": "sw3", "active_when_state": st_guard, "signal_transform": "staged"},
                    {
                        "id": "e_t3",
                        "from": "sw3",
                        "to": "out1",
                        "active_when_state": st_vent,
                        "signal_transform": "corrupt",
                        "is_trap": True,
                        "trap_rule_id": r3,
                        "trap_cause": rules[2]["visible_consequence"],
                    },
                    {"id": "e_3g", "from": "sw3", "to": "gate1", "active_when_state": st_route, "signal_transform": "valid"},
                    {"id": "e_go1", "from": "gate1", "to": "out1"},
                    {"id": "e_go2", "from": "gate1", "to": "out2"},
                ],
                "required_sinks": ["out1", "out2"],
                "target_signal": "valid",
            },
        },
    ]

    return {
        "mechanic": "playable_world",
        "schema_version": 1,
        "title": _clip(_t("gw_fr_title", kp=dom["kp_name"]), 60),
        "prompt": _clip(_t("gw_fr_prompt", c1=c1, c2=c2, c3=c3), 120),
        "tagline": _clip(_t("gw_fr_tagline", kp=dom["kp_name"]), 80),
        "practitioner": _t("gw_fr_role"),
        "core_verb": _t("gw_fr_verb"),
        "archetype": "flow_router",
        "style_pack": style_pack,
        "difficulty_tier": difficulty_tier,
        "seed": seed,
        "inspiration": dom["inspiration"],
        "parent_game_id": parent_game_id,
        "knowledge_rules": rules,
        "beats": beats,
        "onboarding": {
            "goal": _t("gw_fr_ob_goal"),
            "first_action_id": "toggle:sw1",
            "prompt": _t("gw_fr_ob_prompt", c1=c1),
            "confirm": _t("gw_fr_ob_confirm"),
        },
    }


def _build_conveyor_triage_spec(
    dom: dict[str, Any],
    *,
    style_pack: StylePackId,
    difficulty_tier: int,
    seed: int,
    parent_game_id: str | None,
) -> dict[str, Any]:
    rules = dom["rules"]
    r1, r2, r3 = rules[0]["id"], rules[1]["id"], rules[2]["id"]
    c1, c2, c3 = dom["c1"], dom["c2"], dom["c3"]
    max_err = 0 if difficulty_tier >= 3 else 1
    beat2_kind = "twist" if difficulty_tier >= 2 else "test"

    beats = [
        {
            "index": 0,
            "kind": "teach",
            "title": _t("gw_ct_b0_title"),
            "goal_hint": _t("gw_ct_b0_goal", c1=c1),
            "rules": [r1],
            "new_concepts": [c1],
            "max_steps": 6,
            "config": {
                "max_errors": max_err,
                "bins": [
                    {"id": "b1", "label": c1, "color_role": "success", "rule_id": r1},
                    {"id": "b2", "label": _t("gw_ct_bin_hold"), "color_role": "warning", "rule_id": r1},
                ],
                "items": [
                    {
                        "id": "it1",
                        "label": _t("gw_ct_it_alpha", c=c1),
                        "badges": [_t("gw_ct_bdg_verified"), _t("gw_ct_bdg_inspec")],
                        "correct_bin": "b1",
                        "trap_bin": "b2",
                        "rule_id": r1,
                        "trap_cause": rules[0]["visible_consequence"],
                    },
                    {
                        "id": "it2",
                        "label": _t("gw_ct_it_outlier"),
                        "badges": [_t("gw_ct_bdg_unverified"), _t("gw_ct_bdg_drift")],
                        "correct_bin": "b2",
                        "trap_bin": "b1",
                        "rule_id": r1,
                        "trap_cause": rules[0]["visible_consequence"],
                    },
                    {
                        "id": "it3",
                        "label": _t("gw_ct_it_beta", c=c1),
                        "badges": [_t("gw_ct_bdg_verified"), _t("gw_ct_bdg_stable")],
                        "correct_bin": "b1",
                        "trap_bin": "b2",
                        "rule_id": r1,
                        "trap_cause": rules[0]["visible_consequence"],
                    },
                    {
                        "id": "it4",
                        "label": _t("gw_ct_it_overload"),
                        "badges": [_t("gw_ct_bdg_exceeds"), _t("gw_ct_bdg_hold")],
                        "correct_bin": "b2",
                        "trap_bin": "b1",
                        "rule_id": r1,
                        "trap_cause": rules[0]["visible_consequence"],
                    },
                ],
            },
        },
        {
            "index": 1,
            "kind": "practice",
            "title": _t("gw_ct_b1_title"),
            "goal_hint": _t("gw_ct_b1_goal", c1=c1, c2=c2),
            "rules": [r2],
            "new_concepts": [c2],
            "max_steps": 8,
            "config": {
                "max_errors": max_err,
                "bins": [
                    {"id": "b1", "label": c1, "color_role": "accent", "rule_id": r1},
                    {"id": "b2", "label": c2, "color_role": "info", "rule_id": r2},
                    {"id": "b3", "label": _t("gw_ct_bin_reject"), "color_role": "warning", "rule_id": r2},
                ],
                "items": [
                    {"id": "p1", "label": _t("gw_ct_it_unit", c=c1), "badges": [_t("gw_ct_bdg_primary"), _t("gw_ct_bdg_valid")], "correct_bin": "b1", "trap_bin": "b2", "rule_id": r2, "trap_cause": rules[1]["visible_consequence"]},
                    {"id": "p2", "label": _t("gw_ct_it_unit", c=c2), "badges": [_t("gw_ct_bdg_coupled"), _t("gw_ct_bdg_valid")], "correct_bin": "b2", "trap_bin": "b1", "rule_id": r2, "trap_cause": rules[1]["visible_consequence"]},
                    {"id": "p3", "label": _t("gw_ct_it_fault"), "badges": [_t("gw_ct_bdg_corrupt"), _t("gw_ct_bdg_reject")], "correct_bin": "b3", "trap_bin": "b2", "rule_id": r2, "trap_cause": rules[1]["visible_consequence"]},
                    {"id": "p4", "label": _t("gw_ct_it_core", c=c1), "badges": [_t("gw_ct_bdg_primary"), _t("gw_ct_bdg_clean")], "correct_bin": "b1", "trap_bin": "b3", "rule_id": r2, "trap_cause": rules[1]["visible_consequence"]},
                    {"id": "p5", "label": _t("gw_ct_it_link", c=c2), "badges": [_t("gw_ct_bdg_coupled"), _t("gw_ct_bdg_clean")], "correct_bin": "b2", "trap_bin": "b3", "rule_id": r2, "trap_cause": rules[1]["visible_consequence"]},
                    {"id": "p6", "label": _t("gw_ct_it_broken"), "badges": [_t("gw_ct_bdg_unsafe"), _t("gw_ct_bdg_reject")], "correct_bin": "b3", "trap_bin": "b1", "rule_id": r2, "trap_cause": rules[1]["visible_consequence"]},
                ],
            },
        },
        {
            "index": 2,
            "kind": beat2_kind,
            "title": _t("gw_ct_b2_title"),
            "goal_hint": _t("gw_ct_b2_goal", c3=c3),
            "rules": [r1, r2, r3],
            "new_concepts": [c3],
            "max_steps": 8,
            "config": {
                "max_errors": max_err,
                "bins": [
                    {"id": "b1", "label": c1, "color_role": "accent", "rule_id": r1},
                    {"id": "b2", "label": c2, "color_role": "info", "rule_id": r2},
                    {"id": "b3", "label": c3, "color_role": "success", "rule_id": r3},
                ],
                "items": [
                    {"id": "t1", "label": f"{c1} A", "badges": [_t("gw_ct_bdg_r1"), _t("gw_ct_bdg_core")], "correct_bin": "b1", "trap_bin": "b2", "rule_id": r1, "trap_cause": rules[0]["visible_consequence"]},
                    {"id": "t2", "label": f"{c1} B", "badges": [_t("gw_ct_bdg_r1"), _t("gw_ct_bdg_stable")], "correct_bin": "b1", "trap_bin": "b3", "rule_id": r1, "trap_cause": rules[0]["visible_consequence"]},
                    {"id": "t3", "label": f"{c2} A", "badges": [_t("gw_ct_bdg_r2"), _t("gw_ct_bdg_pair")], "correct_bin": "b2", "trap_bin": "b1", "rule_id": r2, "trap_cause": rules[1]["visible_consequence"]},
                    {"id": "t4", "label": f"{c2} B", "badges": [_t("gw_ct_bdg_r2"), _t("gw_ct_bdg_coupled")], "correct_bin": "b2", "trap_bin": "b3", "rule_id": r2, "trap_cause": rules[1]["visible_consequence"]},
                    {"id": "t5", "label": f"{c3} A", "badges": [_t("gw_ct_bdg_r3"), _t("gw_ct_bdg_limit")], "correct_bin": "b3", "trap_bin": "b1", "rule_id": r3, "trap_cause": rules[2]["visible_consequence"]},
                    {"id": "t6", "label": f"{c3} B", "badges": [_t("gw_ct_bdg_r3"), _t("gw_ct_bdg_guard")], "correct_bin": "b3", "trap_bin": "b2", "rule_id": r3, "trap_cause": rules[2]["visible_consequence"]},
                ],
            },
        },
    ]

    return {
        "mechanic": "playable_world",
        "schema_version": 1,
        "title": _clip(_t("gw_ct_title", kp=dom["kp_name"]), 60),
        "prompt": _clip(_t("gw_ct_prompt", kp=dom["kp_name"]), 120),
        "tagline": _clip(_t("gw_ct_tagline", kp=dom["kp_name"]), 80),
        "practitioner": _t("gw_ct_role"),
        "core_verb": _t("gw_ct_verb"),
        "archetype": "conveyor_triage",
        "style_pack": style_pack,
        "difficulty_tier": difficulty_tier,
        "seed": seed,
        "inspiration": dom["inspiration"],
        "parent_game_id": parent_game_id,
        "knowledge_rules": rules,
        "beats": beats,
        "onboarding": {
            "goal": _t("gw_ct_ob_goal"),
            "first_action_id": "route:b1",
            "prompt": _t("gw_ct_ob_prompt", c1=c1),
            "confirm": _t("gw_ct_ob_confirm"),
        },
    }


def _build_spatial_forge_spec(
    dom: dict[str, Any],
    *,
    style_pack: StylePackId,
    difficulty_tier: int,
    seed: int,
    parent_game_id: str | None,
) -> dict[str, Any]:
    rules = dom["rules"]
    r1, r2, r3 = rules[0]["id"], rules[1]["id"], rules[2]["id"]
    c1, c2, c3 = dom["c1"], dom["c2"], dom["c3"]
    step_bonus = max(0, 2 - difficulty_tier)
    beat2_kind = "twist" if difficulty_tier >= 2 else "test"

    sym1 = _short_symbol(c1, "A1")
    sym2 = _short_symbol(c2, "B2")
    sym3 = _short_symbol(c3, "C3")

    beats = [
        {
            "index": 0,
            "kind": "teach",
            "title": _t("gw_sf_b0_title"),
            "goal_hint": _t("gw_sf_b0_goal", c1=c1, c2=c2),
            "rules": [r1],
            "new_concepts": [c1],
            "max_steps": 8 + step_bonus,
            "config": {
                "axes": [
                    {"id": "ax1", "label": c1},
                    {"id": "ax2", "label": c2},
                ],
                "target_profile": {"ax1": 3, "ax2": 3},
                "tolerance": 0,
                "max_slots": 4,
                "ingredients": [
                    {"id": "ing1", "label": c1, "symbol": sym1, "vector": {"ax1": 2, "ax2": 1}, "max_qty": 3, "rule_id": r1, "is_trap": False},
                    {"id": "ing2", "label": c2, "symbol": sym2, "vector": {"ax1": 1, "ax2": 2}, "max_qty": 3, "rule_id": r1, "is_trap": False},
                    {
                        "id": "ing_t1",
                        "label": _t("gw_sf_ing_t1"),
                        "symbol": "X1",
                        "vector": {"ax1": 2, "ax2": 2},
                        "max_qty": 2,
                        "rule_id": r1,
                        "is_trap": True,
                        "trap_cause": rules[0]["visible_consequence"],
                    },
                ],
            },
        },
        {
            "index": 1,
            "kind": "practice",
            "title": _t("gw_sf_b1_title"),
            "goal_hint": _t("gw_sf_b1_goal"),
            "rules": [r2],
            "new_concepts": [c2],
            "max_steps": 10 + step_bonus,
            "config": {
                "axes": [
                    {"id": "ax1", "label": c1},
                    {"id": "ax2", "label": c2},
                ],
                "target_profile": {"ax1": 5, "ax2": 4},
                "tolerance": 0,
                "max_slots": 5,
                "ingredients": [
                    {"id": "ing1", "label": c1, "symbol": sym1, "vector": {"ax1": 2, "ax2": 1}, "max_qty": 3, "rule_id": r2, "is_trap": False},
                    {"id": "ing2", "label": c2, "symbol": sym2, "vector": {"ax1": 1, "ax2": 2}, "max_qty": 3, "rule_id": r2, "is_trap": False},
                    {"id": "ing3", "label": _t("gw_sf_ing_trim"), "symbol": "TR", "vector": {"ax1": 1, "ax2": 0}, "max_qty": 3, "rule_id": r2, "is_trap": False},
                    {
                        "id": "ing_t2",
                        "label": _t("gw_sf_ing_t2"),
                        "symbol": "X2",
                        "vector": {"ax1": 3, "ax2": 3},
                        "max_qty": 2,
                        "rule_id": r2,
                        "is_trap": True,
                        "trap_cause": rules[1]["visible_consequence"],
                    },
                ],
            },
        },
        {
            "index": 2,
            "kind": beat2_kind,
            "title": _t("gw_sf_b2_title"),
            "goal_hint": _t("gw_sf_b2_goal", c3=c3),
            "rules": [r1, r2, r3],
            "new_concepts": [c3],
            "max_steps": 11 + step_bonus,
            "config": {
                "axes": [
                    {"id": "ax1", "label": c1},
                    {"id": "ax2", "label": c2},
                    {"id": "ax3", "label": c3},
                ],
                "target_profile": {"ax1": 4, "ax2": 4, "ax3": 3},
                "tolerance": 0,
                "max_slots": 5,
                "ingredients": [
                    {"id": "ing1", "label": c1, "symbol": sym1, "vector": {"ax1": 2, "ax2": 1, "ax3": 0}, "max_qty": 3, "rule_id": r1, "is_trap": False},
                    {"id": "ing2", "label": c2, "symbol": sym2, "vector": {"ax1": 0, "ax2": 2, "ax3": 1}, "max_qty": 3, "rule_id": r2, "is_trap": False},
                    {"id": "ing3", "label": c3, "symbol": sym3, "vector": {"ax1": 2, "ax2": 1, "ax3": 2}, "max_qty": 2, "rule_id": r3, "is_trap": False},
                    {
                        "id": "ing_t3",
                        "label": _t("gw_sf_ing_t3"),
                        "symbol": "X3",
                        "vector": {"ax1": 2, "ax2": 2, "ax3": 2},
                        "max_qty": 2,
                        "rule_id": r3,
                        "is_trap": True,
                        "trap_cause": rules[2]["visible_consequence"],
                    },
                ],
            },
        },
    ]

    return {
        "mechanic": "playable_world",
        "schema_version": 1,
        "title": _clip(_t("gw_sf_title", kp=dom["kp_name"]), 60),
        "prompt": _clip(_t("gw_sf_prompt", c1=c1, c2=c2, c3=c3), 120),
        "tagline": _clip(_t("gw_sf_tagline", kp=dom["kp_name"]), 80),
        "practitioner": _t("gw_sf_role"),
        "core_verb": _t("gw_sf_verb"),
        "archetype": "spatial_forge",
        "style_pack": style_pack,
        "difficulty_tier": difficulty_tier,
        "seed": seed,
        "inspiration": dom["inspiration"],
        "parent_game_id": parent_game_id,
        "knowledge_rules": rules,
        "beats": beats,
        "onboarding": {
            "goal": _t("gw_sf_ob_goal"),
            "first_action_id": "add:ing1",
            "prompt": _t("gw_sf_ob_prompt", c1=c1),
            "confirm": _t("gw_sf_ob_confirm"),
        },
    }


def _place_trajectory_beat(
    *,
    mode: str,
    controls: list[dict[str, Any]],
    sol_vals: tuple[float, float],
    rule_id: str,
    hazard_cause: str,
    max_launches: int,
    target_radius: float,
    hazard_radius: float,
    target_idx: int = 18,
) -> dict[str, Any]:
    c0_id, c1_id = str(controls[0]["id"]), str(controls[1]["id"])
    start_params = {c0_id: float(controls[0]["start"]), c1_id: float(controls[1]["start"])}
    sol_params = {c0_id: sol_vals[0], c1_id: sol_vals[1]}

    base_cfg = {"controls": controls, "curve_mode": mode}
    pts_sol = trajectory_samples(base_cfg, sol_params)
    pts_start = trajectory_samples(base_cfg, start_params)

    # Pick an in-bounds target point along solution curve
    tx, ty = pts_sol[target_idx]
    if not (0.16 <= tx <= 0.90 and 0.14 <= ty <= 0.86):
        for px, py in reversed(pts_sol[6:]):
            if 0.16 <= px <= 0.90 and 0.14 <= py <= 0.86:
                tx, ty = px, py
                break

    # Pick a hazard point along the START trajectory that stays safely away from the SOLUTION curve!
    best_hz: tuple[float, float, float] | None = None
    for idx in range(5, 22):
        hx, hy = pts_start[idx]
        if not (0.14 <= hx <= 0.90 and 0.12 <= hy <= 0.88):
            continue
        min_sol_dist = min(math.hypot(hx - sx, hy - sy) for sx, sy in pts_sol)
        if best_hz is None or min_sol_dist > best_hz[2]:
            best_hz = (hx, hy, min_sol_dist)

    if best_hz is not None and best_hz[2] > hazard_radius + 0.03:
        hx, hy = best_hz[0], best_hz[1]
    else:
        hx, hy = round4(pts_start[12][0]), round4(pts_start[12][1])

    cfg = {
        "controls": controls,
        "curve_mode": mode,
        "target_zone": {"x": round4(tx), "y": round4(ty), "radius": round4(target_radius), "label": _t("gw_tl_target")},
        "hazards": [
            {
                "x": round4(hx),
                "y": round4(hy),
                "radius": round4(hazard_radius),
                "label": _t("gw_tl_hazard"),
                "rule_id": rule_id,
                "cause": hazard_cause,
            }
        ],
        "rule_id": rule_id,
        "max_launches": max_launches,
    }
    # Sanity check: ensure solution hits target cleanly
    outcome, _, _ = evaluate_trajectory(cfg, sol_params)
    if outcome != "hit":
        # Shrink hazard radius slightly if ever needed
        cfg["hazards"][0]["radius"] = round4(max(0.05, min(hazard_radius, (best_hz[2] - 0.02) if best_hz else 0.05)))
    return cfg


def _build_trajectory_lab_spec(
    dom: dict[str, Any],
    *,
    style_pack: StylePackId,
    difficulty_tier: int,
    seed: int,
    parent_game_id: str | None,
) -> dict[str, Any]:
    rules = dom["rules"]
    r1, r2, r3 = rules[0]["id"], rules[1]["id"], rules[2]["id"]
    c1, c2, c3 = dom["c1"], dom["c2"], dom["c3"]
    target_r = 0.085 if difficulty_tier <= 1 else 0.072
    max_launches = 4 if difficulty_tier <= 1 else 3
    step_bonus = max(0, 2 - difficulty_tier)
    beat2_kind = "twist" if difficulty_tier >= 2 else "test"

    # Beat 0 starts BOTH controls at min so opening actions = inc:p0, inc:p1, launch = 3 (<= 4)!
    b0_controls = [
        {"id": "p0", "label": c1, "unit": "", "min": 10, "max": 60, "step": 10, "start": 10},
        {"id": "p1", "label": c2, "unit": "", "min": 10, "max": 60, "step": 10, "start": 10},
    ]
    b0_cfg = _place_trajectory_beat(
        mode="parabola",
        controls=b0_controls,
        sol_vals=(50, 20),
        rule_id=r1,
        hazard_cause=rules[0]["visible_consequence"],
        max_launches=max_launches,
        target_radius=target_r,
        hazard_radius=0.065,
        target_idx=18,
    )

    b1_controls = [
        {"id": "p0", "label": c1, "unit": "", "min": 10, "max": 60, "step": 10, "start": 10},
        {"id": "p1", "label": c2, "unit": "", "min": 10, "max": 60, "step": 10, "start": 60},
    ]
    b1_cfg = _place_trajectory_beat(
        mode="decay",
        controls=b1_controls,
        sol_vals=(50, 20),
        rule_id=r2,
        hazard_cause=rules[1]["visible_consequence"],
        max_launches=max_launches,
        target_radius=target_r,
        hazard_radius=0.065,
        target_idx=16,
    )

    b2_controls = [
        {"id": "p0", "label": c1, "unit": "", "min": 10, "max": 60, "step": 10, "start": 10},
        {"id": "p1", "label": c3, "unit": "", "min": 10, "max": 60, "step": 10, "start": 10},
    ]
    b2_cfg = _place_trajectory_beat(
        mode="wave",
        controls=b2_controls,
        sol_vals=(50, 40),
        rule_id=r3,
        hazard_cause=rules[2]["visible_consequence"],
        max_launches=max_launches,
        target_radius=target_r,
        hazard_radius=0.065,
        target_idx=15,
    )

    beats = [
        {
            "index": 0,
            "kind": "teach",
            "title": _t("gw_tl_b0_title"),
            "goal_hint": _t("gw_tl_b0_goal", c1=c1, c2=c2),
            "rules": [r1],
            "new_concepts": [c1],
            "max_steps": 12 + step_bonus,
            "config": b0_cfg,
        },
        {
            "index": 1,
            "kind": "practice",
            "title": _t("gw_tl_b1_title"),
            "goal_hint": _t("gw_tl_b1_goal", c2=c2),
            "rules": [r2],
            "new_concepts": [c2],
            "max_steps": 13 + step_bonus,
            "config": b1_cfg,
        },
        {
            "index": 2,
            "kind": beat2_kind,
            "title": _t("gw_tl_b2_title"),
            "goal_hint": _t("gw_tl_b2_goal", c1=c1, c3=c3),
            "rules": [r3],
            "new_concepts": [c3],
            "max_steps": 13 + step_bonus,
            "config": b2_cfg,
        },
    ]

    return {
        "mechanic": "playable_world",
        "schema_version": 1,
        "title": _clip(_t("gw_tl_title", kp=dom["kp_name"]), 60),
        "prompt": _clip(_t("gw_tl_prompt", c1=c1, c2=c2, c3=c3), 120),
        "tagline": _clip(_t("gw_tl_tagline", kp=dom["kp_name"]), 80),
        "practitioner": _t("gw_tl_role"),
        "core_verb": _t("gw_tl_verb"),
        "archetype": "trajectory_lab",
        "style_pack": style_pack,
        "difficulty_tier": difficulty_tier,
        "seed": seed,
        "inspiration": dom["inspiration"],
        "parent_game_id": parent_game_id,
        "knowledge_rules": rules,
        "beats": beats,
        "onboarding": {
            "goal": _t("gw_tl_ob_goal"),
            "first_action_id": "inc:p0",
            "prompt": _t("gw_tl_ob_prompt", c1=c1),
            "confirm": _t("gw_tl_ob_confirm"),
        },
    }


def _finalize_spec_and_private_ref(
    raw_spec: dict[str, Any],
    *,
    verification: dict[str, Any],
    kp_id: str | None = None,
    kp_name: str | None = None,
    parent_game_id: str | None = None,
    inspiration: str | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    public_spec = copy.deepcopy(raw_spec)
    # Strip any disallowed private keys if LLM emitted them
    for forbidden in ("reference", "private_ref", "answers"):
        public_spec.pop(forbidden, None)

    public_spec["mechanic"] = "playable_world"
    public_spec["schema_version"] = 1
    public_spec["word_count"] = compute_word_count(public_spec)
    public_spec["verification"] = verification
    if parent_game_id is not None:
        public_spec["parent_game_id"] = parent_game_id
    elif "parent_game_id" not in public_spec:
        public_spec["parent_game_id"] = None
    if inspiration is not None and not public_spec.get("inspiration"):
        public_spec["inspiration"] = inspiration
    elif "inspiration" not in public_spec:
        public_spec["inspiration"] = None
    if kp_id:
        public_spec["kp_id"] = kp_id
    if kp_name:
        public_spec["kp_name"] = kp_name

    # Ensure beat indices are 0..N-1 sequential integers
    for idx, beat in enumerate(public_spec.get("beats") or []):
        if isinstance(beat, dict):
            beat["index"] = idx

    rules = public_spec.get("knowledge_rules") or []
    avoid_prefix = _t("gw_avoid_prefix")
    rule_lines = [
        f"{r['id']}: {r['statement']} ({avoid_prefix}: {r['misconception']})"
        for r in rules
        if isinstance(r, dict) and r.get("id") and r.get("statement")
    ]
    private_ref = {
        "archetype": public_spec["archetype"],
        "seed": int(public_spec["seed"]),
        "knowledge_rules": rules,
        "explanation": " | ".join(rule_lines)[:500],
    }
    return public_spec, private_ref


def synthesize_playable_world(
    kp_info: dict[str, Any],
    *,
    archetype: WorldArchetype | None = None,
    style_pack: StylePackId | None = None,
    difficulty_tier: int = 1,
    inspiration: str | None = None,
    slide_ctx: dict[str, Any] | None = None,
    excerpts: list[dict[str, Any]] | None = None,
    seed: int | None = None,
    parent_game_id: str | None = None,
    focus_rule_ids: list[str] | None = None,
    override_rules: list[dict[str, Any]] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Deterministic domain-grounded synthesizer guaranteed to pass GameAnythingVerifier."""
    tier = max(0, min(3, int(difficulty_tier)))
    resolved_seed = (
        int(seed) & 0x7FFFFFFF
        if seed is not None
        else _stable_seed(kp_info.get("id"), kp_info.get("name"), archetype, style_pack, tier, inspiration, parent_game_id)
    )
    resolved_arch = infer_archetype(
        requested=archetype,
        kp_info=kp_info,
        inspiration=inspiration,
        slide_ctx=slide_ctx,
        seed=resolved_seed,
    )
    resolved_pack = infer_style_pack(
        requested=style_pack,
        archetype=resolved_arch,
        inspiration=inspiration,
    )
    dom = _extract_domain_materials(
        kp_info,
        slide_ctx=slide_ctx,
        excerpts=excerpts,
        inspiration=inspiration,
    )
    if override_rules and len(override_rules) >= 2:
        rules_copy = copy.deepcopy(override_rules[:3])
        while len(rules_copy) < 3:
            rules_copy.append(copy.deepcopy(dom["rules"][len(rules_copy)]))
        dom["rules"] = _reprioritize_rules(rules_copy, focus_rule_ids)
    elif focus_rule_ids:
        dom["rules"] = _reprioritize_rules(dom["rules"], focus_rule_ids)

    builders = {
        "system_balancer": _build_system_balancer_spec,
        "flow_router": _build_flow_router_spec,
        "conveyor_triage": _build_conveyor_triage_spec,
        "spatial_forge": _build_spatial_forge_spec,
        "trajectory_lab": _build_trajectory_lab_spec,
    }
    raw_spec = builders[resolved_arch](
        dom,
        style_pack=resolved_pack,
        difficulty_tier=tier,
        seed=resolved_seed,
        parent_game_id=parent_game_id,
    )

    verifier = GameAnythingVerifier()
    summary, directives = verifier.verify(raw_spec, source="synthesized_verified")
    if not summary["passed"]:
        raise RuntimeError(f"Deterministic synthesizer failed self-verification for {resolved_arch}: {directives}")

    return _finalize_spec_and_private_ref(
        raw_spec,
        verification=summary,
        kp_id=dom["kp_id"],
        kp_name=dom["kp_name"],
        parent_game_id=parent_game_id,
        inspiration=dom["inspiration"],
    )


def _normalize_llm_candidate(
    candidate: dict[str, Any],
    *,
    requested_archetype: WorldArchetype | None,
    requested_style_pack: StylePackId | None,
    difficulty_tier: int,
    seed: int,
    inspiration: str | None,
    parent_game_id: str | None,
    kp_id: str | None,
) -> dict[str, Any]:
    spec = copy.deepcopy(candidate)
    spec["mechanic"] = "playable_world"
    spec["schema_version"] = 1
    if requested_archetype is not None:
        spec["archetype"] = requested_archetype
    if requested_style_pack is not None:
        spec["style_pack"] = requested_style_pack
    elif spec.get("style_pack") not in STYLE_PACK_IDS:
        arch = spec.get("archetype") if spec.get("archetype") in WORLD_ARCHETYPES else "system_balancer"
        spec["style_pack"] = infer_style_pack(requested=None, archetype=arch, inspiration=inspiration)
    spec["difficulty_tier"] = max(0, min(3, int(spec.get("difficulty_tier", difficulty_tier))))
    try:
        spec["seed"] = int(spec.get("seed", seed)) & 0x7FFFFFFF
    except (TypeError, ValueError):
        spec["seed"] = seed
    if spec["seed"] <= 0:
        spec["seed"] = seed
    spec["inspiration"] = inspiration if inspiration is not None else spec.get("inspiration")
    spec["parent_game_id"] = parent_game_id
    for r in spec.get("knowledge_rules") or []:
        if isinstance(r, dict) and kp_id and not r.get("kp_id"):
            r["kp_id"] = kp_id
    for idx, beat in enumerate(spec.get("beats") or []):
        if isinstance(beat, dict):
            beat["index"] = idx
    spec["word_count"] = compute_word_count(spec)
    return spec


async def build_playable_world(
    gateway: LLMGateway | None,
    *,
    kp_info: dict[str, Any],
    slide_ctx: dict[str, Any] | None = None,
    excerpts: list[dict[str, Any]] | None = None,
    inspiration: str | None = None,
    archetype: WorldArchetype | None = None,
    style_pack: StylePackId | None = None,
    difficulty_tier: int | None = None,
    seed: int | None = None,
    max_repair_turns: int = 2,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Build a verified playable_world via LLM + bounded 2-turn self-repair, falling back to deterministic synthesis."""
    tier = max(0, min(3, int(difficulty_tier if difficulty_tier is not None else 1)))
    resolved_seed = (
        int(seed) & 0x7FFFFFFF
        if seed is not None
        else _stable_seed(kp_info.get("id"), kp_info.get("name"), archetype, style_pack, tier, inspiration)
    )
    resolved_arch = infer_archetype(
        requested=archetype,
        kp_info=kp_info,
        inspiration=inspiration,
        slide_ctx=slide_ctx,
        seed=resolved_seed,
    )
    resolved_pack = infer_style_pack(
        requested=style_pack,
        archetype=resolved_arch,
        inspiration=inspiration,
    )

    verifier = GameAnythingVerifier()
    if gateway is not None:
        base_payload: dict[str, Any] = {
            "requested_archetype": resolved_arch,
            "requested_style_pack": resolved_pack,
            "difficulty_tier": tier,
            "seed": resolved_seed,
            "knowledge_point": kp_info,
            "sources": excerpts or [],
        }
        if inspiration and _norm(inspiration):
            base_payload["learner_inspiration"] = _clip(inspiration, 240)
        if slide_ctx is not None:
            base_payload["slide_card"] = {
                "slide_no": slide_ctx.get("slide_no"),
                "title": slide_ctx.get("title"),
                "speaker_notes": str(slide_ctx.get("speaker_notes") or "")[:600],
            }

        fix_directives: list[str] = []
        last_candidate: dict[str, Any] | None = None
        total_attempts = 1 + max(0, min(2, int(max_repair_turns)))

        for attempt in range(total_attempts):
            payload = dict(base_payload)
            if attempt > 0 and fix_directives:
                payload["previous_fix_directives"] = fix_directives
                if last_candidate is not None:
                    payload["previous_candidate"] = {
                        "title": last_candidate.get("title"),
                        "archetype": last_candidate.get("archetype"),
                        "word_count": last_candidate.get("word_count"),
                        "knowledge_rules": last_candidate.get("knowledge_rules"),
                        "onboarding": last_candidate.get("onboarding"),
                    }
            try:
                raw = await gateway.complete_tagged(
                    "analysis",
                    "analysis/game_world_generate",
                    {"game_world_context": _json_block("game_world_request", payload)},
                    parse=_parse_game_world,
                    cache=False,
                    max_tokens=3584,
                )
                candidate = _normalize_llm_candidate(
                    raw,
                    requested_archetype=archetype,
                    requested_style_pack=style_pack,
                    difficulty_tier=tier,
                    seed=resolved_seed,
                    inspiration=inspiration,
                    parent_game_id=None,
                    kp_id=str(kp_info.get("id") or "") or None,
                )
                last_candidate = candidate
                source_tag = "llm_verified" if attempt == 0 else "llm_repaired"
                summary, directives = verifier.verify(candidate, source=source_tag)
                if summary["passed"]:
                    return _finalize_spec_and_private_ref(
                        candidate,
                        verification=summary,
                        kp_id=str(kp_info.get("id") or "") or None,
                        kp_name=str(kp_info.get("name") or ""),
                        parent_game_id=None,
                        inspiration=inspiration,
                    )
                fix_directives = directives
            except (ProviderError, LLMOutputError, ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
                fix_directives = [f"Previous output failed parsing/schema: {str(exc)[:180]}"]
                if isinstance(exc, ProviderError):
                    break

    return synthesize_playable_world(
        kp_info,
        archetype=resolved_arch,
        style_pack=resolved_pack,
        difficulty_tier=tier,
        inspiration=inspiration,
        slide_ctx=slide_ctx,
        excerpts=excerpts,
        seed=resolved_seed,
        parent_game_id=None,
    )


async def remix_playable_world(
    gateway: LLMGateway | None,
    *,
    parent_game_id: str,
    parent_spec: dict[str, Any],
    kp_info: dict[str, Any],
    instruction: str | None = None,
    archetype: WorldArchetype | None = None,
    style_pack: StylePackId | None = None,
    difficulty_delta: int = 0,
    focus_violated_rules: bool = False,
    violated_rules: dict[str, int] | None = None,
    excerpts: list[dict[str, Any]] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Remix an existing playable_world into a newly verified child world linked via parent_game_id."""
    parent_tier = int(parent_spec.get("difficulty_tier", 1))
    target_tier = max(0, min(3, parent_tier + int(difficulty_delta)))
    parent_arch = parent_spec.get("archetype") if parent_spec.get("archetype") in WORLD_ARCHETYPES else "system_balancer"
    target_arch: WorldArchetype = (
        archetype
        if archetype in WORLD_ARCHETYPES
        else (
            infer_archetype(requested=None, kp_info=kp_info, inspiration=instruction, seed=int(parent_spec.get("seed", 104729)))
            if instruction and any(kw in instruction.casefold() for _, kws in _ARCHETYPE_KEYWORDS for kw in kws)
            else parent_arch  # type: ignore[assignment]
        )
    )
    parent_pack = parent_spec.get("style_pack") if parent_spec.get("style_pack") in STYLE_PACK_IDS else "flat-vector"
    target_pack: StylePackId = (
        style_pack
        if style_pack in STYLE_PACK_IDS
        else (
            infer_style_pack(requested=None, archetype=target_arch, instruction=instruction)
            if instruction and any(kw in instruction.casefold() for _, kws in _STYLE_KEYWORDS for kw in kws)
            else parent_pack  # type: ignore[assignment]
        )
    )
    remix_seed = _stable_seed(
        parent_game_id,
        parent_spec.get("seed"),
        instruction,
        target_arch,
        target_pack,
        target_tier,
        focus_violated_rules,
    )

    focused_ids: list[str] = []
    if focus_violated_rules and violated_rules:
        focused_ids = [
            rid
            for rid, count in sorted(violated_rules.items(), key=lambda kv: (-int(kv[1]), str(kv[0])))
            if int(count) > 0
        ]

    verifier = GameAnythingVerifier()
    if gateway is not None:
        remix_payload: dict[str, Any] = {
            "parent_game_id": parent_game_id,
            "instruction": _clip(instruction or "Adapt challenge and keep domain rules sharp.", 360),
            "target_archetype": target_arch,
            "target_style_pack": target_pack,
            "target_difficulty_tier": target_tier,
            "focus_violated_rules": bool(focus_violated_rules),
            "violated_rules": violated_rules or {},
            "focused_rule_ids": focused_ids,
            "seed": remix_seed,
            "parent_spec": {
                "title": parent_spec.get("title"),
                "archetype": parent_spec.get("archetype"),
                "style_pack": parent_spec.get("style_pack"),
                "difficulty_tier": parent_tier,
                "knowledge_rules": parent_spec.get("knowledge_rules"),
                "beats": parent_spec.get("beats"),
            },
            "knowledge_point": kp_info,
        }
        fix_directives: list[str] = []
        for attempt in range(2):
            payload = dict(remix_payload)
            if attempt > 0 and fix_directives:
                payload["previous_fix_directives"] = fix_directives
            try:
                raw = await gateway.complete_tagged(
                    "analysis",
                    "analysis/game_world_remix",
                    {"game_world_remix_context": _json_block("game_world_remix_request", payload)},
                    parse=_parse_game_world,
                    cache=False,
                    max_tokens=3584,
                )
                candidate = _normalize_llm_candidate(
                    raw,
                    requested_archetype=target_arch,
                    requested_style_pack=target_pack,
                    difficulty_tier=target_tier,
                    seed=remix_seed,
                    inspiration=instruction or parent_spec.get("inspiration"),
                    parent_game_id=parent_game_id,
                    kp_id=str(kp_info.get("id") or "") or None,
                )
                source_tag = "llm_verified" if attempt == 0 else "llm_repaired"
                summary, directives = verifier.verify(candidate, source=source_tag)
                if summary["passed"]:
                    return _finalize_spec_and_private_ref(
                        candidate,
                        verification=summary,
                        kp_id=str(kp_info.get("id") or "") or None,
                        kp_name=str(kp_info.get("name") or ""),
                        parent_game_id=parent_game_id,
                        inspiration=instruction or parent_spec.get("inspiration"),
                    )
                fix_directives = directives
            except (ProviderError, LLMOutputError, ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
                fix_directives = [f"Previous remix output failed parsing/schema: {str(exc)[:180]}"]
                if isinstance(exc, ProviderError):
                    break

    parent_rules = parent_spec.get("knowledge_rules") if isinstance(parent_spec.get("knowledge_rules"), list) else None
    return synthesize_playable_world(
        kp_info,
        archetype=target_arch,
        style_pack=target_pack,
        difficulty_tier=target_tier,
        inspiration=instruction or parent_spec.get("inspiration"),
        excerpts=excerpts,
        seed=remix_seed,
        parent_game_id=parent_game_id,
        focus_rule_ids=focused_ids or None,
        override_rules=parent_rules,
    )
