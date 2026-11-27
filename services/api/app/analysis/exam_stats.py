from __future__ import annotations

import re
import unicodedata
from collections import Counter, defaultdict
from datetime import date
from math import exp
from statistics import mean
from typing import Any

from app.tracks.loader import get_track
from app.tracks.models import (
    BreakpointItem,
    BreakpointsModuleParams,
    RecencyBySubjectParams,
    RecencyRuleParams,
    RegionMatchModuleParams,
    TrackPack,
)

_PRIOR = {"core": 1.0, "important": 0.6, "peripheral": 0.3}
_PRIOR_SHARE = 0.3
_EXAM_SHARE = 0.7
_YEAR_RE = re.compile(r"(?<!\d)((?:19|20)\d{2})(?!\d)")
_SEASON_RE = re.compile(r"(?:(?P<year>(?:19|20)\d{2})\s*[-_/]?\s*)?[sS](?P<season>[1-9])(?!\d)")
_YM_RE = re.compile(r"(?P<year>(?:19|20)\d{2})\s*[-_/\.]\s*(?P<month>0?[1-9]|1[0-2])(?!\d)")
_MONTH_ONLY_RE = re.compile(r"(?<!\d)(?P<month>0?[1-9]|1[0-2])(?!\d)")
_REGION_SPLIT_RE = re.compile(r"[\s/\-_,|·]+")
_MONTH_NAMES = {
    "jan": 1, "january": 1,
    "feb": 2, "february": 2,
    "mar": 3, "march": 3,
    "apr": 4, "april": 4,
    "may": 5,
    "jun": 6, "june": 6,
    "jul": 7, "july": 7,
    "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10,
    "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}


def resolve_recency_rule(pack: TrackPack, subject_id: str | None = None) -> RecencyRuleParams:
    """Resolve the active recency rule for a track and optional subject."""
    recency = pack.modules.recency
    if isinstance(recency, RecencyBySubjectParams):
        if subject_id and subject_id in recency.by_subject:
            return recency.by_subject[subject_id]
        if "*" in recency.by_subject:
            return recency.by_subject["*"]
        return next(iter(recency.by_subject.values()))
    return recency


def _norm_token(value: str | None) -> str:
    if not value:
        return ""
    return unicodedata.normalize("NFKC", value).strip().casefold()


def _parse_year_and_month(
    year: int | None,
    sitting: str | None,
    term: str | None,
) -> tuple[int | None, int | None]:
    raw_meta = " ".join(part for part in (sitting, term) if part).strip()
    detected_year = year
    detected_month: int | None = None
    if raw_meta:
        ym = _YM_RE.search(raw_meta)
        if ym:
            if detected_year is None:
                detected_year = int(ym.group("year"))
            detected_month = int(ym.group("month"))
        else:
            if detected_year is None:
                yr = _YEAR_RE.search(raw_meta)
                if yr:
                    detected_year = int(yr.group(1))
            lowered = raw_meta.casefold()
            for name, month_num in _MONTH_NAMES.items():
                if re.search(rf"\b{name}\b", lowered):
                    detected_month = month_num
                    break
            if detected_month is None:
                stripped = _YEAR_RE.sub(" ", raw_meta)
                m_match = _MONTH_ONLY_RE.search(stripped)
                if m_match:
                    detected_month = int(m_match.group("month"))
    return detected_year, detected_month


def season_index_for_month(
    month: int,
    season_ranges: list[tuple[int, int]] | None,
) -> int:
    ranges = season_ranges or [(1, 4), (5, 8), (9, 12)]
    for idx, (start_m, end_m) in enumerate(ranges):
        if start_m <= month <= end_m:
            return idx
    return 0


def parse_paper_time(
    paper: dict[str, Any],
    rule: RecencyRuleParams,
) -> tuple[float | None, str | None, int | None, int]:
    """Parse a paper's numeric time value, label, calendar year, and month."""
    year = paper.get("year")
    if isinstance(year, str) and year.strip().isdigit():
        year = int(year.strip())
    elif not isinstance(year, int):
        year = None
    sitting = paper.get("sitting")
    term = paper.get("term")

    if rule.unit == "season":
        ranges = rule.season_ranges or [(1, 4), (5, 8), (9, 12)]
        n_seasons = max(1, len(ranges))
        raw_meta = " ".join(str(part) for part in (sitting, term) if part).strip()
        s_match = _SEASON_RE.search(raw_meta) if raw_meta else None
        if s_match:
            yr = int(s_match.group("year")) if s_match.group("year") else year
            s_num = int(s_match.group("season"))
            s_idx = min(max(0, s_num - 1), n_seasons - 1)
            if yr is not None:
                return float(yr * n_seasons + s_idx), f"{yr}-S{s_idx + 1}", yr, ranges[s_idx][0]
        yr, month = _parse_year_and_month(year, sitting, term)
        if yr is not None:
            s_idx = season_index_for_month(month, ranges) if month is not None else 0
            return float(yr * n_seasons + s_idx), f"{yr}-S{s_idx + 1}", yr, ranges[s_idx][0]
        return None, None, None, 1

    if rule.unit == "sitting":
        yr, month = _parse_year_and_month(year, sitting, term)
        if yr is None:
            return None, None, None, 1
        offsets = rule.sitting_month_offsets or {}
        if month is not None and str(month) in offsets:
            offset = float(offsets[str(month)])
        elif month is not None and offsets:
            closest_key = min(offsets, key=lambda key: abs(int(key) - month))
            offset = float(offsets[closest_key])
        elif month is not None:
            offset = (month - 1) / 12.0
        else:
            offset = 0.0
        if rule.half_life_in == "unit" and offsets:
            ordered_vals = sorted(set(float(v) for v in offsets.values()))
            slot_idx = min(range(len(ordered_vals)), key=lambda i: abs(ordered_vals[i] - offset))
            t_val = float(yr * len(ordered_vals) + slot_idx)
        else:
            t_val = float(yr) + offset
        label = f"{yr}-{month:02d}" if month is not None else str(yr)
        return t_val, label, yr, month or 1

    # Default unit == "year"
    yr, month = _parse_year_and_month(year, sitting, term)
    if yr is None:
        return None, None, None, 1
    return float(yr), str(yr), yr, month or 1


def _split_region_parts(value: str | None) -> list[str]:
    norm = _norm_token(value)
    if not norm:
        return []
    return [part for part in _REGION_SPLIT_RE.split(norm) if part]


def _resolve_variant_from_region(pack: TrackPack, region: str | None) -> str | None:
    if not region or not pack.variants:
        return None
    parts = set(_split_region_parts(region))
    norm_full = _norm_token(region)
    for variant in pack.variants:
        for reg in variant.regions or ():
            norm_reg = _norm_token(reg)
            if norm_reg and (norm_reg == norm_full or norm_reg in parts or norm_reg in norm_full):
                return variant.id
    return None


def _compute_region_factor(
    paper: dict[str, Any],
    *,
    pack: TrackPack,
    region_cfg: RegionMatchModuleParams | None,
    learner_region: str | None,
    learner_variant: str | None,
) -> tuple[float, str | None]:
    if region_cfg is None or region_cfg.mode == "none":
        return 1.0, None

    factors = region_cfg.factors
    paper_region = paper.get("region")
    paper_variant = paper.get("paper_variant")

    if region_cfg.mode == "paper_variant":
        eff_learner_var = _norm_token(learner_variant) or _norm_token(
            _resolve_variant_from_region(pack, learner_region),
        )
        eff_paper_var = _norm_token(paper_variant) or _norm_token(
            _resolve_variant_from_region(pack, paper_region),
        )
        if not eff_learner_var or not eff_paper_var:
            return 1.0, "variant_unspecified"
        if eff_paper_var == eff_learner_var:
            return float(factors.get("same_variant", 1.0)), "same_variant"
        multi_region_variants = {
            _norm_token(v.id)
            for v in (pack.variants or ())
            if len(v.regions or ()) > 1
        }
        if eff_paper_var in multi_region_variants:
            return float(factors.get("other_national_variant", 0.6)), "other_national_variant"
        return float(factors.get("autonomous_or_other_province", 0.3)), "autonomous_or_other_province"

    l_parts = _split_region_parts(learner_region)
    p_parts = _split_region_parts(paper_region)
    if not l_parts or not p_parts:
        return 1.0, "region_unspecified"

    if region_cfg.mode == "province":
        if l_parts[0] == p_parts[0]:
            return float(factors.get("same_province", 1.0)), "same_province"
        return float(factors.get("other_province", 0.3)), "other_province"

    # mode == "city"
    if l_parts == p_parts:
        return float(factors.get("same_city", 1.0)), "same_city"
    if len(l_parts) >= 2 and len(p_parts) >= 2:
        if l_parts[0] == p_parts[0] and l_parts[1] == p_parts[1]:
            return float(factors.get("same_city", 1.0)), "same_city"
        if l_parts[0] == p_parts[0]:
            return float(factors.get("same_province_other_city", 0.5)), "same_province_other_city"
        return float(factors.get("other_province", 0.0)), "other_province"
    if l_parts[0] == p_parts[0]:
        if len(l_parts) == 1 and len(p_parts) == 1:
            return float(factors.get("same_city", 1.0)), "same_city"
        return float(factors.get("same_province_other_city", 0.5)), "same_province_other_city"
    return float(factors.get("other_province", 0.0)), "other_province"


def _parse_cutoff_date(before: str) -> tuple[int, int, int]:
    parts = before.split("-")
    year = int(parts[0])
    month = int(parts[1]) if len(parts) > 1 else 1
    day = int(parts[2]) if len(parts) > 2 else 1
    return (year, month, day)


def _active_breakpoints(
    bp_cfg: BreakpointsModuleParams | None,
    local_reform_year: int | None,
) -> list[BreakpointItem]:
    if bp_cfg is None:
        return []
    if bp_cfg.allow_enrollment_override and local_reform_year is not None:
        retained = [
            item for item in bp_cfg.items
            if not (item.subjects == ["*"] and item.verified is False)
        ]
        retained.append(
            BreakpointItem(
                id="enrollment-local-reform",
                before=f"{int(local_reform_year):04d}-01-01",
                factor=bp_cfg.enrollment_override_factor,
                subjects=["*"],
                reason=None,
                verified=True,
            ),
        )
        return retained
    return list(bp_cfg.items)


def _compute_breakpoint_factor(
    paper_year: int | None,
    paper_month: int,
    *,
    paper_subject: str | None,
    course_subject: str | None,
    breakpoints: list[BreakpointItem],
) -> tuple[float, list[dict[str, Any]]]:
    if not breakpoints or paper_year is None:
        return 1.0, []
    factor = 1.0
    matched: list[dict[str, Any]] = []
    paper_date = (paper_year, paper_month, 1)
    eff_subjects = {s for s in (paper_subject, course_subject) if s}
    for bp in breakpoints:
        if "*" not in bp.subjects and not (eff_subjects & set(bp.subjects)):
            continue
        cutoff = _parse_cutoff_date(bp.before)
        if paper_date < cutoff:
            factor *= float(bp.factor)
            matched.append({
                "id": bp.id,
                "before": bp.before,
                "factor": float(bp.factor),
                "subjects": list(bp.subjects),
                "reason": bp.reason,
            })
    return factor, matched


def _compute_paper_shares(
    paper: dict[str, Any],
    questions: list[dict[str, Any]],
    active_ids: set[str],
) -> tuple[dict[str, float], Counter[str], dict[str, Counter[str]]]:
    """Return (kp_shares, kp_item_counts, kp_type_counts) for a single paper."""
    shares: dict[str, float] = {}
    item_counts: Counter[str] = Counter()
    type_counts: dict[str, Counter[str]] = defaultdict(Counter)
    if not questions:
        return shares, item_counts, type_counts
    has_scores = all(item.get("score") is not None for item in questions)
    denominator = (
        (paper.get("full_score") or sum(item["score"] for item in questions))
        if has_scores
        else 0
    )
    for item in questions:
        links = set(item.get("kp_ids") or ()) & active_ids
        if not links:
            continue
        fraction = item["score"] / denominator if denominator else 1 / len(questions)
        per_kp = fraction / len(links)
        for kp_id in links:
            shares[kp_id] = shares.get(kp_id, 0.0) + per_kp
            item_counts[kp_id] += 1
            type_counts[kp_id][item["type"]] += 1
    return shares, item_counts, type_counts


def _legacy_exam_analysis(
    points: list[dict[str, Any]],
    papers: list[dict[str, Any]],
    items: list[dict[str, Any]],
    *,
    current_year: int | None = None,
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    """Preserve exact pre-G legacy weighting: exp(-0.35 * delta_year) and 0.7/0.3 blend."""
    if not points:
        return {}, _empty_report("legacy", current_year=current_year)

    active = {point["id"]: point for point in points}
    by_paper: dict[str, list[dict[str, Any]]] = defaultdict(list)
    parent_ids = {item.get("parent_item_id") for item in items}
    superseded_excluded = 0
    for item in items:
        if item.get("rule_status") == "superseded":
            superseded_excluded += 1
            continue
        if item.get("paper_id") and item["id"] not in parent_ids:
            by_paper[item["paper_id"]].append(item)

    eligible_papers: list[dict[str, Any]] = []
    excluded_breakdowns: list[dict[str, Any]] = []
    non_past_excluded = 0
    for paper in papers:
        source_kind = paper.get("source_kind") or "past_paper"
        if source_kind != "past_paper":
            non_past_excluded += 1
            excluded_breakdowns.append({
                "paper_id": paper["id"],
                "name": paper.get("name") or "",
                "source_kind": source_kind,
                "year": paper.get("year"),
                "sitting": paper.get("sitting"),
                "set_no": paper.get("set_no"),
                "region": paper.get("region"),
                "paper_variant": paper.get("paper_variant"),
                "time_value": float(paper["year"]) if paper.get("year") is not None else None,
                "time_label": str(paper["year"]) if paper.get("year") is not None else None,
                "delta": None,
                "recency_factor": 0.0,
                "region_factor": 1.0,
                "breakpoint_factor": 1.0,
                "effective_weight": 0.0,
                "unit_key": None,
                "unit_size": 1,
                "item_count": len(by_paper[paper["id"]]),
                "included_in_weights": False,
                "exclusion_reason": "non_past_paper",
            })
            continue
        if by_paper[paper["id"]]:
            eligible_papers.append(paper)

    years = sorted({paper["year"] for paper in eligible_papers if paper.get("year") is not None})
    latest = years[-1] if years else 0
    shares: dict[str, dict[str, float]] = defaultdict(dict)
    recency: Counter[str] = Counter()
    kinds: dict[str, Counter[str]] = defaultdict(Counter)
    known_kinds: dict[str, dict[int, set[str]]] = defaultdict(lambda: defaultdict(set))
    paper_weights: dict[str, float] = {}
    paper_breakdowns: list[dict[str, Any]] = []

    for paper in eligible_papers:
        paper_id = paper["id"]
        year = paper.get("year")
        effective_year = latest - 3 if year is None and years else (year or latest)
        delta = latest - effective_year
        paper_weights[paper_id] = exp(-0.35 * delta)
        questions = by_paper[paper_id]
        has_scores = all(item.get("score") is not None for item in questions)
        denominator = (paper.get("full_score") or sum(item["score"] for item in questions)) if has_scores else 0
        for item in questions:
            links = set(item["kp_ids"]) & active.keys()
            if not links:
                continue
            fraction = item["score"] / denominator if denominator else 1 / len(questions)
            for kp_id in links:
                shares[kp_id][paper_id] = shares[kp_id].get(paper_id, 0) + fraction / len(links)
                recency[kp_id] += paper_weights[paper_id]
                kinds[kp_id][item["type"]] += 1
                if year is not None:
                    known_kinds[kp_id][year].add(item["type"])
        paper_breakdowns.append({
            "paper_id": paper_id,
            "name": paper.get("name") or "",
            "source_kind": paper.get("source_kind") or "past_paper",
            "year": year,
            "sitting": paper.get("sitting"),
            "set_no": paper.get("set_no"),
            "region": paper.get("region"),
            "paper_variant": paper.get("paper_variant"),
            "time_value": float(effective_year) if years else None,
            "time_label": str(year) if year is not None else "undated",
            "delta": float(delta) if years else 0.0,
            "recency_factor": paper_weights[paper_id],
            "region_factor": 1.0,
            "breakpoint_factor": 1.0,
            "effective_weight": paper_weights[paper_id],
            "unit_key": paper_id,
            "unit_size": 1,
            "item_count": len(questions),
            "included_in_weights": True,
            "exclusion_reason": None,
        })

    weighted = {
        kp_id: sum(share * paper_weights[paper_id] for paper_id, share in shares[kp_id].items())
        for kp_id in active
    }
    total_weighted = sum(weighted.values())
    priors = {kp_id: _PRIOR[point["importance"]] for kp_id, point in active.items()}
    total_prior = sum(priors.values())
    result: dict[str, dict[str, Any]] = {}
    for kp_id in active:
        prior = priors[kp_id] / total_prior
        weight = _EXAM_SHARE * weighted[kp_id] / total_weighted + _PRIOR_SHARE * prior if total_weighted else prior
        trend = "unknown"
        if len(years) >= 3:
            by_year = [
                mean(shares[kp_id].get(paper["id"], 0) for paper in eligible_papers if paper.get("year") == year)
                for year in years
            ]
            midpoint = mean(years)
            slope = sum((year - midpoint) * value for year, value in zip(years, by_year, strict=True))
            slope /= sum((year - midpoint) ** 2 for year in years)
            trend = "rising" if slope > 0.005 else "falling" if slope < -0.005 else "stable"
        earlier = set().union(*(known_kinds[kp_id][year] for year in years[:-1]))
        result[kp_id] = {
            "n_items": sum(kinds[kp_id].values()),
            "score_share": sum(shares[kp_id].values()) / len(eligible_papers) if eligible_papers else 0.0,
            "recency_weight": recency[kp_id],
            "trend": trend,
            "types": dict(kinds[kp_id]),
            "novel_flags": sorted(known_kinds[kp_id][latest] - earlier) if len(years) > 1 else [],
            "weight": weight,
        }

    now_year = current_year if current_year is not None else date.today().year
    stale = bool(years and latest < now_year - 2)
    report = {
        "weighting_mode": "legacy",
        "prior_share": _PRIOR_SHARE,
        "stale_papers": stale,
        "summary_metadata": {
            "past_paper_count": len(eligible_papers),
            "unit_count": len(eligible_papers),
            "active_kp_count": len(active),
            "stale_papers": stale,
            "latest_year": latest if years else None,
            "latest_time_label": str(latest) if years else None,
            "anchor_time": float(latest) if years else None,
            "unit": "year",
            "superseded_excluded_count": superseded_excluded,
            "unknown_excluded_from_scoring_count": 0,
            "non_past_paper_excluded_count": non_past_excluded,
        },
        "formula": {
            "expression": "w_p = exp(-0.35 * delta_year)",
            "unit": "year",
            "decay_rate": 0.35,
            "half_life": None,
            "half_life_in": "year",
            "missing_offset": 3,
            "anchor": float(latest) if years else None,
            "prior_share": _PRIOR_SHARE,
            "exam_share": _EXAM_SHARE,
            "trend_min_units": 3,
            "trend_slope": 0.005,
            "multi_set_merge": None,
            "region_mode": None,
            "breakpoint_count": 0,
        },
        "papers": [*paper_breakdowns, *excluded_breakdowns],
        "breakpoint_notes": [],
        "region_notes": [],
    }
    return result, report


def _empty_report(mode: str, *, current_year: int | None = None) -> dict[str, Any]:
    _ = current_year
    return {
        "weighting_mode": mode,
        "prior_share": _PRIOR_SHARE,
        "stale_papers": False,
        "summary_metadata": {
            "past_paper_count": 0,
            "unit_count": 0,
            "active_kp_count": 0,
            "stale_papers": False,
            "latest_year": None,
            "latest_time_label": None,
            "anchor_time": None,
            "unit": "year",
            "superseded_excluded_count": 0,
            "unknown_excluded_from_scoring_count": 0,
            "non_past_paper_excluded_count": 0,
        },
        "formula": {
            "expression": "w_p = exp(-0.35 * delta_year)" if mode == "legacy" else "w_p = 0.5^(delta / H) * r_p * b_p",
            "unit": "year",
            "prior_share": _PRIOR_SHARE,
            "exam_share": _EXAM_SHARE,
        },
        "papers": [],
        "breakpoint_notes": [],
        "region_notes": [],
    }


def compute_exam_analysis(
    points: list[dict[str, Any]],
    papers: list[dict[str, Any]],
    items: list[dict[str, Any]],
    *,
    track_id: str | None = None,
    subject_id: str | None = None,
    learner_region: str | None = None,
    learner_variant: str | None = None,
    local_reform_year: int | None = None,
    current_year: int | None = None,
    track_pack: TrackPack | None = None,
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    """Compute KP exam statistics plus structured weighting breakdown report."""
    pack = track_pack or (get_track(track_id) if track_id else None)
    if pack is None:
        return _legacy_exam_analysis(points, papers, items, current_year=current_year)
    if not points:
        return {}, _empty_report("track", current_year=current_year)

    active = {point["id"]: point for point in points}
    active_ids = set(active.keys())
    recency_rule = resolve_recency_rule(pack, subject_id)
    region_cfg = pack.modules.region_match
    bp_cfg = pack.modules.breakpoints
    multi_cfg = pack.modules.multi_set_sitting
    version_gate_cfg = pack.modules.version_gate
    active_bps = _active_breakpoints(bp_cfg, local_reform_year)

    by_paper: dict[str, list[dict[str, Any]]] = defaultdict(list)
    parent_ids = {item.get("parent_item_id") for item in items}
    superseded_excluded = 0
    unknown_count = 0
    for item in items:
        rule_status = item.get("rule_status") or "current"
        if rule_status == "superseded":
            superseded_excluded += 1
            continue
        if rule_status == "unknown" and version_gate_cfg is not None:
            unknown_count += 1
            if version_gate_cfg.unknown_policy == "exclude_all":
                continue
        if item.get("paper_id") and item["id"] not in parent_ids:
            by_paper[item["paper_id"]].append(item)

    excluded_breakdowns: list[dict[str, Any]] = []
    candidate_entries: list[dict[str, Any]] = []
    non_past_excluded = 0
    breakpoint_notes: list[dict[str, Any]] = []
    region_notes: list[dict[str, Any]] = []
    seen_bp_notes: set[tuple[str | None, str]] = set()
    seen_region_notes: set[str] = set()

    for paper in papers:
        source_kind = paper.get("source_kind") or "past_paper"
        questions = by_paper[paper["id"]]
        t_val, time_label, cal_year, cal_month = parse_paper_time(paper, recency_rule)
        if source_kind != "past_paper":
            non_past_excluded += 1
            excluded_breakdowns.append({
                "paper_id": paper["id"],
                "name": paper.get("name") or "",
                "source_kind": source_kind,
                "year": cal_year,
                "sitting": paper.get("sitting"),
                "set_no": paper.get("set_no"),
                "region": paper.get("region"),
                "paper_variant": paper.get("paper_variant"),
                "time_value": t_val,
                "time_label": time_label,
                "delta": None,
                "recency_factor": 0.0,
                "region_factor": 1.0,
                "breakpoint_factor": 1.0,
                "effective_weight": 0.0,
                "unit_key": None,
                "unit_size": 1,
                "item_count": len(questions),
                "included_in_weights": False,
                "exclusion_reason": "non_past_paper",
            })
            continue
        if not questions:
            continue

        r_p, region_reason = _compute_region_factor(
            paper,
            pack=pack,
            region_cfg=region_cfg,
            learner_region=learner_region,
            learner_variant=learner_variant,
        )
        if region_reason and region_reason not in seen_region_notes:
            seen_region_notes.add(region_reason)
            region_notes.append({
                "mode": region_cfg.mode if region_cfg else "none",
                "classification": region_reason,
                "factor": r_p,
                "zero_factor_behavior": region_cfg.zero_factor_behavior if region_cfg else None,
            })

        b_p, matched_bps = _compute_breakpoint_factor(
            cal_year,
            cal_month,
            paper_subject=paper.get("subject_id"),
            course_subject=subject_id,
            breakpoints=active_bps,
        )
        for bp_info in matched_bps:
            note_key = (bp_info.get("id"), bp_info["before"])
            if note_key not in seen_bp_notes:
                seen_bp_notes.add(note_key)
                breakpoint_notes.append(bp_info)

        if r_p <= 0.0:
            excluded_breakdowns.append({
                "paper_id": paper["id"],
                "name": paper.get("name") or "",
                "source_kind": source_kind,
                "year": cal_year,
                "sitting": paper.get("sitting"),
                "set_no": paper.get("set_no"),
                "region": paper.get("region"),
                "paper_variant": paper.get("paper_variant"),
                "time_value": t_val,
                "time_label": time_label,
                "delta": None,
                "recency_factor": 0.0,
                "region_factor": r_p,
                "breakpoint_factor": b_p,
                "effective_weight": 0.0,
                "unit_key": None,
                "unit_size": 1,
                "item_count": len(questions),
                "included_in_weights": False,
                "exclusion_reason": (
                    "region_zero_factor_summary_only"
                    if region_cfg and region_cfg.zero_factor_behavior == "summary_only"
                    else "region_excluded"
                ),
            })
            continue

        candidate_entries.append({
            "paper": paper,
            "questions": questions,
            "t_val": t_val,
            "time_label": time_label,
            "cal_year": cal_year,
            "r_p": r_p,
            "b_p": b_p,
        })

    dated_t = [entry["t_val"] for entry in candidate_entries if entry["t_val"] is not None]
    anchor = max(dated_t) if dated_t else None

    for entry in candidate_entries:
        if entry["t_val"] is not None:
            effective_t = entry["t_val"]
            dated = True
        elif anchor is not None:
            effective_t = anchor - float(recency_rule.missing_offset)
            dated = False
        else:
            effective_t = 0.0
            dated = False
        delta = max(0.0, anchor - effective_t) if anchor is not None else 0.0
        recency_factor = 0.5 ** (delta / float(recency_rule.half_life))
        effective_weight = recency_factor * entry["r_p"] * entry["b_p"]
        p_shares, p_counts, p_types = _compute_paper_shares(
            entry["paper"], entry["questions"], active_ids,
        )
        entry.update(
            effective_t=effective_t,
            dated=dated,
            delta=delta,
            recency_factor=recency_factor,
            effective_weight=effective_weight,
            kp_shares=p_shares,
            kp_counts=p_counts,
            kp_types=p_types,
        )

    # Group into sitting units when multi_set_sitting is enabled (G-I3).
    units_map: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for entry in candidate_entries:
        paper = entry["paper"]
        if multi_cfg is not None:
            if entry["time_label"]:
                unit_key = f"sitting:{entry['time_label']}"
            else:
                keys = multi_cfg.group_keys or ["year", "sitting"]
                raw_key = tuple(paper.get(k) for k in keys)
                if any(v is not None for v in raw_key):
                    unit_key = "sitting:" + "|".join("" if v is None else str(v) for v in raw_key)
                else:
                    unit_key = f"paper:{paper['id']}"
        else:
            unit_key = f"paper:{paper['id']}"
        entry["unit_key"] = unit_key
        units_map[unit_key].append(entry)

    units: list[dict[str, Any]] = []
    paper_breakdowns: list[dict[str, Any]] = []
    for unit_key, members in units_map.items():
        m = len(members)
        unit_weight = mean(member["effective_weight"] for member in members)
        dated_members = [member["effective_t"] for member in members if member["dated"]]
        unit_time = mean(dated_members) if len(dated_members) == m else None
        unit_shares: dict[str, float] = {}
        unit_recency: dict[str, float] = {}
        unit_types: dict[str, set[str]] = defaultdict(set)
        for kp_id in active_ids:
            avg_share = sum(member["kp_shares"].get(kp_id, 0.0) for member in members) / m
            if avg_share > 0:
                unit_shares[kp_id] = avg_share
            avg_recency = sum(member["kp_counts"][kp_id] * member["effective_weight"] for member in members) / m
            if avg_recency > 0:
                unit_recency[kp_id] = avg_recency
            for member in members:
                if kp_id in member["kp_types"]:
                    unit_types[kp_id].update(member["kp_types"][kp_id].keys())
        units.append({
            "unit_key": unit_key,
            "members": members,
            "weight": unit_weight,
            "time": unit_time,
            "shares": unit_shares,
            "recency": unit_recency,
            "types": unit_types,
        })
        for member in members:
            paper = member["paper"]
            paper_breakdowns.append({
                "paper_id": paper["id"],
                "name": paper.get("name") or "",
                "source_kind": paper.get("source_kind") or "past_paper",
                "year": member["cal_year"],
                "sitting": paper.get("sitting"),
                "set_no": paper.get("set_no"),
                "region": paper.get("region"),
                "paper_variant": paper.get("paper_variant"),
                "time_value": member["effective_t"] if anchor is not None else None,
                "time_label": member["time_label"] or "undated",
                "delta": member["delta"],
                "recency_factor": member["recency_factor"],
                "region_factor": member["r_p"],
                "breakpoint_factor": member["b_p"],
                "effective_weight": member["effective_weight"],
                "unit_key": unit_key,
                "unit_size": m,
                "item_count": len(member["questions"]),
                "included_in_weights": True,
                "exclusion_reason": None,
            })

    weighted: dict[str, float] = {kp_id: 0.0 for kp_id in active_ids}
    recency_total: dict[str, float] = {kp_id: 0.0 for kp_id in active_ids}
    unit_share_sum: dict[str, float] = {kp_id: 0.0 for kp_id in active_ids}
    kinds: dict[str, Counter[str]] = defaultdict(Counter)
    types_by_time: dict[str, dict[float, set[str]]] = defaultdict(lambda: defaultdict(set))

    for entry in candidate_entries:
        for kp_id, t_counts in entry["kp_types"].items():
            kinds[kp_id].update(t_counts)

    for unit in units:
        for kp_id, share in unit["shares"].items():
            weighted[kp_id] += share * unit["weight"]
            unit_share_sum[kp_id] += share
        for kp_id, rec in unit["recency"].items():
            recency_total[kp_id] += rec
        if unit["time"] is not None:
            for kp_id, type_set in unit["types"].items():
                types_by_time[kp_id][unit["time"]].update(type_set)

    total_weighted = sum(weighted.values())
    priors = {kp_id: _PRIOR[point["importance"]] for kp_id, point in active.items()}
    total_prior = sum(priors.values())
    distinct_times = sorted({unit["time"] for unit in units if unit["time"] is not None})
    latest_time = distinct_times[-1] if distinct_times else None
    n_units = len(units)

    result: dict[str, dict[str, Any]] = {}
    for kp_id in active:
        prior = priors[kp_id] / total_prior
        weight = _EXAM_SHARE * weighted[kp_id] / total_weighted + _PRIOR_SHARE * prior if total_weighted else prior
        trend = "unknown"
        if len(distinct_times) >= recency_rule.trend_min_units:
            by_time = [
                mean(unit["shares"].get(kp_id, 0.0) for unit in units if unit["time"] == t_point)
                for t_point in distinct_times
            ]
            midpoint = mean(distinct_times)
            denom = sum((t_point - midpoint) ** 2 for t_point in distinct_times)
            if denom > 0:
                slope = sum(
                    (t_point - midpoint) * value
                    for t_point, value in zip(distinct_times, by_time, strict=True)
                ) / denom
                if slope > recency_rule.trend_slope:
                    trend = "rising"
                elif slope < -recency_rule.trend_slope:
                    trend = "falling"
                else:
                    trend = "stable"
        if len(distinct_times) > 1 and latest_time is not None:
            earlier = set().union(*(types_by_time[kp_id][t_point] for t_point in distinct_times[:-1]))
            novel = sorted(types_by_time[kp_id][latest_time] - earlier)
        else:
            novel = []
        result[kp_id] = {
            "n_items": sum(kinds[kp_id].values()),
            "score_share": unit_share_sum[kp_id] / n_units if n_units else 0.0,
            "recency_weight": recency_total[kp_id],
            "trend": trend,
            "types": dict(kinds[kp_id]),
            "novel_flags": novel,
            "weight": weight,
        }

    dated_years = [entry["cal_year"] for entry in candidate_entries if entry["cal_year"] is not None]
    latest_year = max(dated_years) if dated_years else None
    latest_label = None
    if anchor is not None:
        latest_entry = next((e for e in candidate_entries if e["t_val"] == anchor), None)
        latest_label = latest_entry["time_label"] if latest_entry else None
    now_year = current_year if current_year is not None else date.today().year
    stale = bool(latest_year is not None and latest_year < now_year - recency_rule.stale_warning_years)

    report = {
        "weighting_mode": "track",
        "prior_share": _PRIOR_SHARE,
        "stale_papers": stale,
        "summary_metadata": {
            "past_paper_count": len(candidate_entries),
            "unit_count": n_units,
            "active_kp_count": len(active),
            "stale_papers": stale,
            "latest_year": latest_year,
            "latest_time_label": latest_label,
            "anchor_time": anchor,
            "unit": recency_rule.unit,
            "superseded_excluded_count": superseded_excluded,
            "unknown_excluded_from_scoring_count": unknown_count,
            "non_past_paper_excluded_count": non_past_excluded,
        },
        "formula": {
            "expression": "w_p = 0.5^(delta / H) * r_p * b_p",
            "unit": recency_rule.unit,
            "half_life": float(recency_rule.half_life),
            "half_life_in": recency_rule.half_life_in or recency_rule.unit,
            "missing_offset": float(recency_rule.missing_offset),
            "anchor": anchor,
            "prior_share": _PRIOR_SHARE,
            "exam_share": _EXAM_SHARE,
            "trend_min_units": recency_rule.trend_min_units,
            "trend_slope": float(recency_rule.trend_slope),
            "multi_set_merge": multi_cfg.merge if multi_cfg else None,
            "region_mode": region_cfg.mode if region_cfg else None,
            "breakpoint_count": len(active_bps),
        },
        "papers": [*paper_breakdowns, *excluded_breakdowns],
        "breakpoint_notes": breakpoint_notes,
        "region_notes": region_notes,
    }
    return result, report


def exam_statistics(
    points: list[dict[str, Any]],
    papers: list[dict[str, Any]],
    items: list[dict[str, Any]],
    *,
    track_id: str | None = None,
    subject_id: str | None = None,
    learner_region: str | None = None,
    learner_variant: str | None = None,
    local_reform_year: int | None = None,
    current_year: int | None = None,
    track_pack: TrackPack | None = None,
) -> dict[str, dict[str, Any]]:
    """Compute course-relative KP weights from mappings and exam papers."""
    stats, _ = compute_exam_analysis(
        points,
        papers,
        items,
        track_id=track_id,
        subject_id=subject_id,
        learner_region=learner_region,
        learner_variant=learner_variant,
        local_reform_year=local_reform_year,
        current_year=current_year,
        track_pack=track_pack,
    )
    return stats
