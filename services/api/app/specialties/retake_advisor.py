"""Deterministic single-section retake ROI analyzer (G7b `retake_advisor` module, G-I9)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from app.core.days import today as local_today
from app.core.errors import CodedValueError
from app.services.repository import SQLiteRepository
from app.specialties._common import resolve_course_track

DEFAULT_WINDOW_DAYS = 60
DEFAULT_SCORE_STEP = 0.5


def _round_to_step(value: Decimal, step: Decimal) -> Decimal:
    units = (value / step).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    return units * step


def _aggregate_overall(
    scores: dict[str, Decimal],
    *,
    aggregation_mode: str,
    weights: dict[str, Decimal],
    step: Decimal,
) -> Decimal:
    if aggregation_mode == "sum":
        total = sum(scores.values(), Decimal("0"))
        return _round_to_step(total, step)
    if weights and all(k in weights for k in scores):
        weight_sum = sum((weights[k] for k in scores), Decimal("0"))
        if weight_sum > 0:
            weighted = sum((scores[k] * weights[k] for k in scores), Decimal("0")) / weight_sum
            return _round_to_step(weighted, step)
    mean_val = sum(scores.values(), Decimal("0")) / Decimal(len(scores))
    return _round_to_step(mean_val, step)


def analyze_retake_roi(
    repository: SQLiteRepository,
    space_id: str,
    *,
    current_scores: dict[str, float],
    target_overall: float,
    exam_date: date | None = None,
    today: date | None = None,
    section_efforts: dict[str, float] | None = None,
    full_computer_test_completed: bool = True,
    window_days: int | None = None,
    score_step: float | None = None,
    track_id: str | None = None,
) -> dict[str, Any]:
    """Deterministically rank single-section retake ROI using track exam config & window_days."""
    if not current_scores:
        raise CodedValueError("section_scores_required", "Provide at least one current section score.")

    _, pack, resolved_track_id, _ = resolve_course_track(
        repository,
        space_id,
        track_id_override=track_id,
    )
    mod = pack.modules.retake_advisor if pack is not None else None
    eff_window_days = (
        window_days
        if window_days is not None
        else (mod.window_days if mod is not None else DEFAULT_WINDOW_DAYS)
    )
    requires_full_test = mod.requires_full_computer_test if mod is not None else True

    section_max_map: dict[str, Decimal] = {}
    section_weight_map: dict[str, Decimal] = {}
    section_names: dict[str, str] = {}
    detected_step: float | None = mod.score_step if mod is not None else None
    aggregation_mode = "mean"
    exam_full_score: float | None = None

    if pack is not None:
        exam_full_score = float(pack.exam.full_score)
        for sec in pack.exam.sections:
            section_names[sec.id] = sec.name
            section_max_map[sec.id] = Decimal(str(sec.full_score or pack.exam.full_score))
            if sec.weight_ratio is not None:
                section_weight_map[sec.id] = Decimal(str(sec.weight_ratio))
        for subj in pack.subjects:
            section_names.setdefault(subj.id, subj.name)
            section_max_map.setdefault(subj.id, Decimal(str(subj.full_score)))
            if detected_step is None and subj.score_step is not None:
                detected_step = float(subj.score_step)
        sec_full_sum = sum(
            (Decimal(str(s.full_score)) for s in pack.exam.sections if s.full_score is not None),
            Decimal("0"),
        )
        if sec_full_sum > 0 and abs(sec_full_sum - Decimal(str(pack.exam.full_score))) <= Decimal("0.01"):
            aggregation_mode = "sum"

    eff_step_float = score_step if score_step is not None else (detected_step or DEFAULT_SCORE_STEP)
    if eff_step_float <= 0:
        raise CodedValueError("invalid_score_step", "Score step must be positive.")
    d_step = Decimal(str(eff_step_float))

    d_scores: dict[str, Decimal] = {}
    for sec_id, raw_val in current_scores.items():
        if raw_val < 0:
            raise CodedValueError("invalid_section_score", f"Section score cannot be negative: {sec_id}")
        d_scores[sec_id] = Decimal(str(raw_val))

    default_max = (
        Decimal(str(exam_full_score))
        if exam_full_score is not None and aggregation_mode == "mean"
        else max(max(d_scores.values()), Decimal(str(target_overall)), Decimal("9"))
    )
    for sec_id in d_scores:
        section_max_map.setdefault(sec_id, default_max)

    d_target = Decimal(str(target_overall))
    current_overall = _aggregate_overall(
        d_scores,
        aggregation_mode=aggregation_mode,
        weights=section_weight_map,
        step=d_step,
    )
    gap = d_target - current_overall
    target_already_met = current_overall >= d_target

    eligible_set = set(mod.eligible_sections) if (mod is not None and mod.eligible_sections) else set(d_scores.keys())
    ref_day = today or local_today()
    days_elapsed: int | None = None
    days_remaining: int | None = None
    within_window = True
    if exam_date is not None:
        days_elapsed = (ref_day - exam_date).days
        days_remaining = eff_window_days - days_elapsed
        within_window = 0 <= days_elapsed <= eff_window_days
    eligible = within_window and (full_computer_test_completed or not requires_full_test)

    efforts = section_efforts or {}
    candidates: list[dict[str, Any]] = []

    for sec_id, curr_val in d_scores.items():
        sec_max = section_max_map[sec_id]
        sec_eligible = sec_id in eligible_set
        headroom = max(Decimal("0"), sec_max - curr_val)
        effort_factor = max(0.1, float(efforts.get(sec_id, 1.0)))

        # Compute max possible overall when raising this single section to sec_max
        max_scores = {**d_scores, sec_id: sec_max}
        max_possible_overall = _aggregate_overall(
            max_scores,
            aggregation_mode=aggregation_mode,
            weights=section_weight_map,
            step=d_step,
        )
        max_overall_gain = max_possible_overall - current_overall

        needed_score: Decimal | None = None
        if target_already_met:
            needed_score = curr_val
        elif sec_eligible and max_possible_overall >= d_target:
            probe = curr_val
            while probe <= sec_max:
                trial_scores = {**d_scores, sec_id: probe}
                trial_overall = _aggregate_overall(
                    trial_scores,
                    aggregation_mode=aggregation_mode,
                    weights=section_weight_map,
                    step=d_step,
                )
                if trial_overall >= d_target:
                    needed_score = probe
                    break
                probe += d_step

        achievable = sec_eligible and needed_score is not None
        delta_needed = (needed_score - curr_val) if needed_score is not None else None
        steps_needed = float(delta_needed / d_step) if delta_needed is not None else None

        if target_already_met:
            roi_score = 0.0
            marginal_difficulty = 1.0
        elif achievable and delta_needed is not None and needed_score is not None:
            mid_ratio = float(((curr_val + needed_score) / Decimal("2")) / sec_max) if sec_max > 0 else 0.5
            marginal_difficulty = round(1.0 + (mid_ratio ** 2) * 2.0, 4)
            effective_cost = max(0.25, float(steps_needed or 0.0)) * effort_factor * marginal_difficulty
            roi_score = round(float(max(gap, d_step)) / effective_cost, 4)
        else:
            mid_ratio = float(((curr_val + sec_max) / Decimal("2")) / sec_max) if sec_max > 0 else 0.9
            marginal_difficulty = round(1.0 + (mid_ratio ** 2) * 2.0, 4)
            max_steps = max(1.0, float(headroom / d_step)) if headroom > 0 else 1.0
            effective_cost = max_steps * effort_factor * marginal_difficulty
            roi_score = round((float(max_overall_gain) / effective_cost) * 0.1, 4) if max_overall_gain > 0 else 0.0

        candidates.append({
            "section_id": sec_id,
            "section_name": section_names.get(sec_id, sec_id),
            "eligible": sec_eligible,
            "current_score": float(curr_val),
            "max_score": float(sec_max),
            "headroom": float(headroom),
            "achievable_alone": achievable,
            "needed_section_score": float(needed_score) if needed_score is not None else None,
            "delta_needed": float(delta_needed) if delta_needed is not None else None,
            "steps_needed": steps_needed,
            "max_possible_overall": float(max_possible_overall),
            "max_overall_gain": float(max_overall_gain),
            "effort_factor": effort_factor,
            "marginal_difficulty": marginal_difficulty,
            "roi_score": roi_score,
        })

    # Rank: eligible & achievable first, then highest ROI, smallest delta, largest headroom
    candidates.sort(
        key=lambda item: (
            not item["eligible"],
            not item["achievable_alone"],
            -item["roi_score"],
            item["delta_needed"] if item["delta_needed"] is not None else 1e9,
            -item["headroom"],
            item["section_id"],
        )
    )
    for rank, item in enumerate(candidates, start=1):
        item["rank"] = rank

    recommended = (
        candidates[0]["section_id"]
        if (not target_already_met and candidates and candidates[0]["eligible"] and candidates[0]["achievable_alone"])
        else None
    )

    return {
        "course_id": space_id,
        "track_id": resolved_track_id,
        "is_estimate": True,
        "basis": {
            "kind": "deterministic_retake_roi",
            "aggregation_mode": aggregation_mode,
            "score_step": eff_step_float,
            "window_days": eff_window_days,
            "requires_full_computer_test": requires_full_test,
        },
        "current_overall": float(current_overall),
        "target_overall": float(d_target),
        "gap": float(max(Decimal("0"), gap)),
        "target_already_met": target_already_met,
        "eligible": eligible,
        "within_window": within_window,
        "window_days": eff_window_days,
        "days_elapsed": days_elapsed,
        "days_remaining": days_remaining,
        "requires_full_computer_test": requires_full_test,
        "full_computer_test_completed": full_computer_test_completed,
        "recommended_section": recommended,
        "candidates": candidates,
    }
