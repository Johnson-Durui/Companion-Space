from __future__ import annotations

import importlib.util
import json
import shutil
import sys
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

from app.api.deps import SessionPrincipal
from app.api.routes.tracks import require_track_viewer
from app.api.routes.tracks import router as tracks_router
from app.core.config import APP_ROOT
from app.core.errors import CodedValueError, ResourceNotFoundError
from app.tracks import (
    clear_track_caches,
    derive_learner_level,
    get_module_registry,
    get_rewards_catalog,
    get_rule_versions,
    get_track,
    list_track_rubrics,
    list_tracks,
)


def _load_check_no_fakes():
    script_path = APP_ROOT / "scripts" / "check_no_fakes.py"
    spec = importlib.util.spec_from_file_location("check_no_fakes_mod", script_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["check_no_fakes_mod"] = module
    spec.loader.exec_module(module)
    return module


def _build_tracks_test_client() -> TestClient:
    app = FastAPI()

    @app.exception_handler(CodedValueError)
    async def _handle_coded_error(_request, exc: CodedValueError):
        return JSONResponse(status_code=exc.status_code, content={"code": exc.code, "message": str(exc)})

    app.dependency_overrides[require_track_viewer] = lambda: SessionPrincipal(role="owner", token="owner-token")
    app.include_router(tracks_router, prefix="/api/v2")
    return TestClient(app)


def test_all_seven_tracks_and_fifteen_modules_load_and_validate() -> None:
    clear_track_caches()
    registry = get_module_registry()
    assert len(registry.modules) == 15

    packs = list_tracks()
    assert len(packs) == 7

    used_modules: set[str] = set()
    for pack in packs:
        assert get_track(pack.id) == pack
        assert pack.schema_version == 1
        assert pack.theme_band in {"primary", "teen", "adult"}
        assert pack.suggested_tutors
        assert pack.copy_entries
        assert all(len(val) <= 60 for val in pack.copy_entries.values())
        for mod_id in pack.modules.enabled_module_ids():
            assert mod_id in registry.modules
            used_modules.add(mod_id)
        rubrics = list_track_rubrics(pack.id)
        assert set(rubrics.keys()) == set(pack.referenced_rubric_paths())
        for rubric in rubrics.values():
            assert rubric.is_estimate is True
            assert rubric.original_paraphrase is True

    assert used_modules == set(registry.modules.keys())


def test_rule_versions_load_for_version_gated_tracks() -> None:
    packs = list_tracks()
    gated = [pack for pack in packs if pack.modules.version_gate is not None]
    assert len(gated) >= 1
    for pack in gated:
        table = get_rule_versions(pack.id)
        assert table is not None
        statuses = {entry.status for entry in table.entries}
        assert {"current", "superseded", "unknown"} <= statuses
        assert any(entry.verified is False and entry.status == "unknown" for entry in table.entries)


def test_derive_learner_level_consistency_across_all_tracks() -> None:
    packs = list_tracks()
    levels_seen: set[str] = set()
    for pack in packs:
        sample_grade = pack.grades[0] if pack.grades else None
        derived = derive_learner_level(pack.id, sample_grade)
        assert derived == pack.learner_level
        levels_seen.add(derived)
        if pack.grades:
            with pytest.raises(CodedValueError) as exc_info:
                derive_learner_level(pack.id, 99)
            assert exc_info.value.code == "invalid_grade_for_track"
    assert "primary" in levels_seen

    with pytest.raises(ResourceNotFoundError) as exc_info:
        derive_learner_level("unknown-track-id")
    assert exc_info.value.code == "track_not_found"


def test_tracks_routes_list_detail_and_structured_404() -> None:
    client = _build_tracks_test_client()
    resp = client.get("/api/v2/tracks")
    assert resp.status_code == 200
    items = resp.json()["tracks"]
    assert len(items) == 7
    first = items[0]
    assert "theme_band" in first
    assert "copy" in first
    assert "modules" in first and isinstance(first["modules"], list)

    detail = client.get(f"/api/v2/tracks/{first['id']}")
    assert detail.status_code == 200
    body = detail.json()
    assert body["track"]["id"] == first["id"]
    assert "copy" in body["track"]
    assert isinstance(body["rubrics"], list)

    missing = client.get("/api/v2/tracks/does-not-exist")
    assert missing.status_code == 404
    assert missing.json()["code"] == "track_not_found"


def test_mounted_tracks_routes_allow_owner_and_parent_ro(client: TestClient, owner_token: str) -> None:
    from app.api.deps import get_container

    parent_token = get_container().vault.issue_parent_token()
    for token in (owner_token, parent_token):
        resp = client.get("/api/v2/tracks", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200
        assert len(resp.json()["tracks"]) == 7


def test_rewards_catalog_is_deterministic_and_rejects_probability_fields(tmp_path: Path) -> None:
    clear_track_caches()
    catalog = get_rewards_catalog()
    assert len(catalog.levels.levels) >= 20
    assert all(lv.cumulative_xp == 100 * lv.level for lv in catalog.levels.levels)
    assert len(catalog.achievements.achievements) >= 15
    assert len(catalog.stickers.tutors) == 19
    assert all(len(items) == 12 for items in catalog.stickers.tutors.values())
    assert len(catalog.focus_growth.tutors) == 19
    assert catalog.focus_growth.grants_xp is False
    assert catalog.festivals.collectible is False
    assert catalog.festivals.grants_xp is False

    # Negative G-I8 test: probability/drop_rate key inside stickers.json must fail validation.
    sandbox_root = tmp_path / "repo"
    shutil.copytree(APP_ROOT / "content" / "rewards", sandbox_root / "content" / "rewards")
    stickers_path = sandbox_root / "content" / "rewards" / "stickers.json"
    bad_data = json.loads(stickers_path.read_text(encoding="utf-8"))
    bad_data["drop_rate"] = 0.05
    stickers_path.write_text(json.dumps(bad_data, ensure_ascii=False), encoding="utf-8")

    with pytest.raises(ValueError, match="Forbidden"):
        get_rewards_catalog(root=sandbox_root)


def test_g_i1_and_expanded_no_fakes_checks(tmp_path: Path) -> None:
    checker = _load_check_no_fakes()

    # Positive check against real repository
    assert checker.check_repository(APP_ROOT) == []

    # Build minimal isolated repository for negative tests
    repo = tmp_path / "mini_repo"
    (repo / "services/api/app/teaching").mkdir(parents=True)
    (repo / "services/api/app/tracks").mkdir(parents=True)
    (repo / "apps/web/src/features/plan").mkdir(parents=True)
    (repo / "libs/prompts/v3").mkdir(parents=True)
    (repo / "libs/prompts/v3/variables.json").write_text("{}", encoding="utf-8")
    shutil.copytree(APP_ROOT / "content/tracks", repo / "content/tracks")

    # 1. Track id in product code fails G-I1
    sample_track = list_tracks()[0]
    (repo / "services/api/app/teaching/branch.py").write_text(
        f'def check(tid: str) -> bool:\n    return tid == "{sample_track.id}"\n',
        encoding="utf-8",
    )
    problems = checker.check_repository(repo)
    assert any(sample_track.id in p and "G-I1" in p for p in problems), problems

    # 2. Track reserved term in product code fails G-I1
    reserved = sample_track.reserved_terms[0]
    (repo / "services/api/app/teaching/branch.py").write_text(
        f'LABEL = "{reserved}"\n',
        encoding="utf-8",
    )
    problems = checker.check_repository(repo)
    assert any(reserved in p and "G-I1" in p for p in problems), problems

    # 3. 4+ Han chars inside expanded PYTHON_FEATURES ("tracks") fails
    (repo / "services/api/app/teaching/branch.py").unlink()
    (repo / "services/api/app/tracks/bad_literal.py").write_text(
        'MSG = "不允许硬编码中文"\n',
        encoding="utf-8",
    )
    problems = checker.check_repository(repo)
    assert any("bad_literal.py" in p and "Han characters" in p for p in problems), problems
