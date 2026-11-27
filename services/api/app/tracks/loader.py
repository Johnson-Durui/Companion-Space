from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.core.config import APP_ROOT
from app.core.errors import CodedValueError, ResourceNotFoundError
from app.tracks.models import (
    AchievementsCatalog,
    FestivalsCatalog,
    FocusGrowthCatalog,
    LevelsCatalog,
    RewardsCatalog,
    RubricSummary,
    RuleVersionTable,
    StickersCatalog,
    TrackDetailResponse,
    TrackLearnerLevel,
    TrackModuleRegistry,
    TrackPack,
    TrackRubric,
    TrackSummary,
    assert_no_forbidden_reward_keys,
)


def _resolve_root(root: Path | None) -> Path:
    return (root or APP_ROOT).resolve()


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _safe_child_path(base_dir: Path, relpath: str) -> Path:
    candidate = (base_dir / relpath).resolve()
    base_resolved = base_dir.resolve()
    if not candidate.is_relative_to(base_resolved):
        raise ValueError(f"Path traversal outside {base_resolved}: {relpath!r}")
    return candidate


@lru_cache(maxsize=8)
def _load_module_registry_cached(root: Path) -> TrackModuleRegistry:
    registry_path = root / "libs" / "schemas" / "track-modules.json"
    if not registry_path.is_file():
        raise FileNotFoundError(f"Missing track module registry: {registry_path}")
    return TrackModuleRegistry.model_validate(_read_json(registry_path))


def get_module_registry(root: Path | None = None) -> TrackModuleRegistry:
    return _load_module_registry_cached(_resolve_root(root))


def _validate_track_bundle(track_dir: Path, registry: TrackModuleRegistry) -> TrackPack:
    track_file = track_dir / "track.json"
    raw = _read_json(track_file)
    raw_modules = raw.get("modules")
    if isinstance(raw_modules, dict):
        unknown = sorted(set(raw_modules.keys()) - set(registry.modules.keys()))
        if unknown:
            raise ValueError(f"{track_file}: unregistered capability modules: {unknown}")

    pack = TrackPack.model_validate(raw)
    if pack.id != track_dir.name:
        raise ValueError(f"{track_file}: track id {pack.id!r} must match directory name {track_dir.name!r}")

    for enabled in pack.modules.enabled_module_ids():
        if enabled not in registry.modules:
            raise ValueError(f"{track_file}: module {enabled!r} not in registry")

    for relpath in pack.referenced_rubric_paths():
        rubric_file = _safe_child_path(track_dir, relpath)
        if not rubric_file.is_file():
            raise ValueError(f"{track_file}: referenced rubric file missing: {relpath}")
        rubric = TrackRubric.model_validate(_read_json(rubric_file))
        if rubric.track_id != pack.id:
            raise ValueError(f"{rubric_file}: rubric track_id {rubric.track_id!r} != {pack.id!r}")

    if pack.modules.version_gate is not None:
        versions_file = _safe_child_path(track_dir, pack.modules.version_gate.data)
        if not versions_file.is_file():
            raise ValueError(f"{track_file}: version_gate data file missing: {pack.modules.version_gate.data}")
        table = RuleVersionTable.model_validate(_read_json(versions_file))
        if table.track_id != pack.id:
            raise ValueError(f"{versions_file}: rule version track_id {table.track_id!r} != {pack.id!r}")

    return pack


@lru_cache(maxsize=8)
def _load_tracks_cached(root: Path) -> dict[str, TrackPack]:
    tracks_root = root / "content" / "tracks"
    if not tracks_root.is_dir():
        return {}
    registry = _load_module_registry_cached(root)
    loaded: dict[str, TrackPack] = {}
    for entry in sorted(tracks_root.iterdir()):
        if not entry.is_dir():
            continue
        if not (entry / "track.json").is_file():
            continue
        pack = _validate_track_bundle(entry, registry)
        loaded[pack.id] = pack
    return loaded


def list_tracks(root: Path | None = None) -> list[TrackPack]:
    return list(_load_tracks_cached(_resolve_root(root)).values())


def get_track(track_id: str, root: Path | None = None) -> TrackPack | None:
    return _load_tracks_cached(_resolve_root(root)).get(track_id)


@lru_cache(maxsize=64)
def _load_rubric_cached(root: Path, track_id: str, rubric_relpath: str) -> TrackRubric | None:
    tracks = _load_tracks_cached(root)
    pack = tracks.get(track_id)
    if pack is None:
        return None
    track_dir = root / "content" / "tracks" / pack.id
    rubric_file = _safe_child_path(track_dir, rubric_relpath)
    if not rubric_file.is_file():
        return None
    return TrackRubric.model_validate(_read_json(rubric_file))


def get_track_rubric(track_id: str, rubric_relpath: str, root: Path | None = None) -> TrackRubric | None:
    return _load_rubric_cached(_resolve_root(root), track_id, rubric_relpath)


def list_track_rubrics(track_id: str, root: Path | None = None) -> dict[str, TrackRubric]:
    resolved = _resolve_root(root)
    pack = get_track(track_id, resolved)
    if pack is None:
        return {}
    result: dict[str, TrackRubric] = {}
    for relpath in pack.referenced_rubric_paths():
        rubric = _load_rubric_cached(resolved, track_id, relpath)
        if rubric is not None:
            result[relpath] = rubric
    return result


@lru_cache(maxsize=16)
def _load_rule_versions_cached(root: Path, track_id: str) -> RuleVersionTable | None:
    pack = _load_tracks_cached(root).get(track_id)
    if pack is None or pack.modules.version_gate is None:
        return None
    track_dir = root / "content" / "tracks" / pack.id
    versions_file = _safe_child_path(track_dir, pack.modules.version_gate.data)
    if not versions_file.is_file():
        return None
    return RuleVersionTable.model_validate(_read_json(versions_file))


def get_rule_versions(track_id: str, root: Path | None = None) -> RuleVersionTable | None:
    return _load_rule_versions_cached(_resolve_root(root), track_id)


@lru_cache(maxsize=8)
def _load_rewards_cached(root: Path) -> RewardsCatalog:
    rewards_dir = root / "content" / "rewards"
    raw_levels = _read_json(rewards_dir / "levels.json")
    raw_achievements = _read_json(rewards_dir / "achievements.json")
    raw_stickers = _read_json(rewards_dir / "stickers.json")
    raw_focus_growth = _read_json(rewards_dir / "focus-growth.json")
    raw_festivals = _read_json(rewards_dir / "festivals.json")
    for label, payload in (
        ("levels.json", raw_levels),
        ("achievements.json", raw_achievements),
        ("stickers.json", raw_stickers),
        ("focus-growth.json", raw_focus_growth),
        ("festivals.json", raw_festivals),
    ):
        assert_no_forbidden_reward_keys(payload, label)
    return RewardsCatalog(
        levels=LevelsCatalog.model_validate(raw_levels),
        achievements=AchievementsCatalog.model_validate(raw_achievements),
        stickers=StickersCatalog.model_validate(raw_stickers),
        focus_growth=FocusGrowthCatalog.model_validate(raw_focus_growth),
        festivals=FestivalsCatalog.model_validate(raw_festivals),
    )


def get_rewards_catalog(root: Path | None = None) -> RewardsCatalog:
    return _load_rewards_cached(_resolve_root(root))


def derive_learner_level(
    track_id: str,
    grade: int | None = None,
    root: Path | None = None,
) -> TrackLearnerLevel:
    """Derive learner level strictly from track pack data without hardcoded track branches."""
    pack = get_track(track_id, root)
    if pack is None:
        raise ResourceNotFoundError("Track is unavailable.", code="track_not_found")
    if grade is not None and pack.grades is not None and grade not in pack.grades:
        raise CodedValueError(
            "invalid_grade_for_track",
            f"Grade {grade} is outside the configured grades for track {track_id!r}.",
        )
    return pack.learner_level


def to_track_summary(pack: TrackPack) -> TrackSummary:
    return TrackSummary(
        id=pack.id,
        name=pack.name,
        subtitle=pack.subtitle,
        description=pack.description,
        theme_band=pack.theme_band,
        learner_level=pack.learner_level,
        grades=pack.grades,
        variants=pack.variants,
        subjects=pack.subjects,
        calendar=pack.calendar,
        modules=pack.modules.enabled_module_ids(),
        interview_slots=pack.interview_slots,
        session_minutes_default=pack.session_minutes_default,
        micro_check_minutes=pack.micro_check_minutes,
        suggested_tutors=pack.suggested_tutors,
        ui_experience=pack.ui_experience,
        copy=pack.copy_entries,
    )


def to_track_detail(pack: TrackPack, root: Path | None = None) -> TrackDetailResponse:
    rubrics_map = list_track_rubrics(pack.id, root)
    rubric_summaries = [
        RubricSummary(
            id=rubric.id,
            path=relpath,
            subject_id=rubric.subject_id,
            title=rubric.title,
            is_estimate=rubric.is_estimate,
            max_rewrite=rubric.max_rewrite,
            scale=rubric.scale,
            dimension_names=[dim.name for dim in rubric.dimensions],
        )
        for relpath, rubric in rubrics_map.items()
    ]
    return TrackDetailResponse(
        track=pack,
        enabled_modules=pack.modules.enabled_module_ids(),
        rubrics=rubric_summaries,
        has_rule_versions=pack.modules.version_gate is not None,
    )


def clear_track_caches() -> None:
    _load_module_registry_cached.cache_clear()
    _load_tracks_cached.cache_clear()
    _load_rubric_cached.cache_clear()
    _load_rule_versions_cached.cache_clear()
    _load_rewards_cached.cache_clear()
