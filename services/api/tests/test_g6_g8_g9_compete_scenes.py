"""Wave 2A tests: G6 competition, G8 camera opt-in consent, and G9 scene packs."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import keyring
import pytest
from fastapi import FastAPI
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from keyring.backends.fail import Keyring

from app.api.deps import get_container
from app.api.routes.compete import router as compete_router
from app.api.routes.scenes import router as scenes_router
from app.compete.ai_sparring import compute_sparring_accuracy
from app.compete.ghost import GhostTimelineEntry, record_ghost_run
from app.compete.lan_room import get_room_manager
from app.core.config import Settings, get_settings
from app.main import create_app


def _make_mounted_app(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    lan: bool = True,
) -> tuple[FastAPI, Settings]:
    settings = Settings(
        COMPANION_DATA_DIR=str(tmp_path / "storage"),
        COMPANION_LAN_ACCESS=lan,
        COMPANION_LAN_HOST="192.168.1.10",
        COMPANION_PORT=8000,
        builtin_neural_tts_enabled=False,
        _env_file=None,
    )
    monkeypatch.setattr(keyring, "get_keyring", Keyring)
    get_settings.cache_clear()
    get_container.cache_clear()
    monkeypatch.setattr("app.api.deps.get_settings", lambda: settings)
    app = create_app(settings=settings)
    return app, settings


def _desktop(app: FastAPI) -> TestClient:
    return TestClient(app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 51000))


def _lan_client(app: FastAPI, *, peer: str = "192.168.1.55") -> TestClient:
    return TestClient(app, base_url="http://192.168.1.10:8000", client=(peer, 52000))


def _csrf(client: TestClient) -> dict[str, str]:
    return {
        "Origin": str(client.base_url).rstrip("/"),
        "X-CSRF-Token": client.cookies["companion_csrf"],
    }


def _seed_course_with_items(repository, *, space_id: str = "space-g6") -> dict[str, str]:
    now = datetime.now(timezone.utc).isoformat()
    with repository.connection() as conn:
        conn.execute(
            """INSERT INTO study_spaces(id, name, topic, goal, created_at, updated_at)
               VALUES (?, 'Compete Course', 'Algebra', 'Master basics', ?, ?)""",
            (space_id, now, now),
        )
        conn.execute(
            """INSERT INTO knowledge_points
               (id, space_id, name, norm_name, kind, summary, importance, difficulty, ord, created_at, updated_at)
               VALUES ('kp-1', ?, 'Linear Equations', 'linear equations', 'method', 'Solve ax+b=c', 'core', 1, 1, ?, ?)""",
            (space_id, now, now),
        )
        items = [
            (
                "item-choice-1",
                "choice",
                "verified",
                {
                    "stem": "What is 2 + 3?",
                    "options": [{"key": "A", "text": "4"}, {"key": "B", "text": "5"}, {"key": "C", "text": "6"}],
                    "answer": "B",
                },
            ),
            (
                "item-num-2",
                "numeric",
                "verified",
                {
                    "stem": "Solve 3x = 12 for x.",
                    "answer": "4",
                    "tolerance": 0,
                },
            ),
            (
                "item-unverified-3",
                "choice",
                "unverified",
                {
                    "stem": "Unverified question",
                    "options": [{"key": "A", "text": "1"}, {"key": "B", "text": "2"}],
                    "answer": "A",
                },
            ),
            (
                "item-essay-4",
                "essay",
                "verified",
                {
                    "stem": "Write a short essay.",
                    "answer": "Open response",
                },
            ),
        ]
        for item_id, item_type, verify_status, payload in items:
            conn.execute(
                """INSERT INTO item_bank
                   (id, space_id, kp_id, origin, purpose, type, difficulty, item_json, verify_status, reserved, created_at)
                   VALUES (?, ?, 'kp-1', 'generated', 'practice', ?, 1, ?, ?, 0, ?)""",
                (item_id, space_id, item_type, json.dumps(payload), verify_status, now),
            )
    return {
        "space_id": space_id,
        "choice_id": "item-choice-1",
        "numeric_id": "item-num-2",
        "unverified_id": "item-unverified-3",
        "essay_id": "item-essay-4",
    }


def _write_scene_pack(root: Path, folder: str, manifest: dict[str, Any], *, create_media: bool = True) -> Path:
    pack_dir = root / "scene_packs" / folder
    pack_dir.mkdir(parents=True, exist_ok=True)
    (pack_dir / "scene.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    if create_media and isinstance(manifest.get("file"), str) and ".." not in manifest["file"]:
        media_path = pack_dir / manifest["file"]
        media_path.parent.mkdir(parents=True, exist_ok=True)
        media_path.write_bytes(b"\x00\x00\x00\x18ftypmp42sample-video-payload")
    return pack_dir


def _valid_scene_manifest(scene_id: str = "scene-karst-cave-01", **overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "id": scene_id,
        "schema_version": 1,
        "title": "Karst Cave Walkthrough",
        "source": "genie-4",
        "ai_generated": True,
        "ai_disclosure_label": "AI-generated preview",
        "file": "clip.mp4",
        "duration_s": 28.5,
        "resolution": "1280x720",
        "audio": "replace",
        "theme_bands": ["primary", "teen", "adult"],
        "tags": {"subject_hint": "geography", "unit_hint": "landforms"},
        "use": ["unit_hook", "reward"],
        "learning_point_count": 1,
        "contains_readable_text": False,
        "open_question": "What geological process shaped these formations?",
        "license": {
            "terms": "Personal offline study pack",
            "redistribution": False,
            "checked_at": "2026-11-27",
        },
        "recording": {
            "prompt": "Slow dolly forward through sunlit limestone cave arches",
            "seed_image": None,
            "camera_path": "steady forward glide",
            "events": [{"t": 12.0, "text": "Reveal stalactite chamber"}],
        },
    }
    base.update(overrides)
    return base


def test_g8_camera_consent_defaults_off_requires_explicit_opt_in_and_stores_zero_frames(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    app, settings = _make_mounted_app(tmp_path, monkeypatch, lan=False)
    with _desktop(app) as desktop:
        assert desktop.post("/api/v2/session/bootstrap").status_code == 200
        container = app.dependency_overrides[get_container]()
        parent_token = container.vault.issue_parent_token()

        # Default state is OFF with no frame storage.
        initial = desktop.get("/api/v2/focus/camera-consent")
        assert initial.status_code == 200
        body = initial.json()
        assert body["enabled"] is False
        assert body["consented_at"] is None
        assert body["stores_frames"] is False
        assert body["uploads_frames"] is False
        assert body["affects_features_when_off"] is False

        # Enabling without explicit consent + version fails with structured error.
        no_consent = desktop.put(
            "/api/v2/focus/camera-consent",
            json={"enabled": True},
            headers=_csrf(desktop),
        )
        assert no_consent.status_code == 400
        assert no_consent.json()["code"] == "camera_consent_required"

        # Extra frame/image fields are rejected by extra="forbid".
        reject_frame = desktop.put(
            "/api/v2/focus/camera-consent",
            json={
                "enabled": True,
                "consented": True,
                "consent_version": "g8-local-v1",
                "image_bytes": "base64-not-allowed",
            },
            headers=_csrf(desktop),
        )
        assert reject_frame.status_code == 422

        # Direct opt-in succeeds with NO age check and NO parent PIN gate!
        enabled = desktop.put(
            "/api/v2/focus/camera-consent",
            json={"enabled": True, "consented": True, "consent_version": "g8-local-v1"},
            headers=_csrf(desktop),
        )
        assert enabled.status_code == 200
        assert enabled.json()["enabled"] is True
        assert enabled.json()["consent_version"] == "g8-local-v1"
        assert enabled.json()["consented_at"] is not None

        # parent_ro can read consent state but CANNOT mutate it (403 role_forbidden).
        parent_read = desktop.get(
            "/api/v2/focus/camera-consent",
            headers={"Authorization": f"Bearer {parent_token}"},
        )
        assert parent_read.status_code == 200
        assert parent_read.json()["enabled"] is True

        parent_write = desktop.put(
            "/api/v2/focus/camera-consent",
            json={"enabled": False},
            headers={"Authorization": f"Bearer {parent_token}"},
        )
        assert parent_write.status_code == 403
        assert parent_write.json()["code"] == "role_forbidden"

        # Disabling works cleanly and never blocks other features.
        disabled = desktop.put(
            "/api/v2/focus/camera-consent",
            json={"enabled": False},
            headers=_csrf(desktop),
        )
        assert disabled.status_code == 200
        assert disabled.json()["enabled"] is False
        assert desktop.get("/api/v2/scenes").status_code == 200

        # Verify SQLite camera_consent table has zero BLOB or image columns (G-I6).
        with sqlite3.connect(settings.metadata_db_path) as conn:
            cols = conn.execute("PRAGMA table_info(camera_consent)").fetchall()
            assert all(str(col[2]).upper() != "BLOB" for col in cols)
            assert all("frame" not in str(col[1]).lower() and "image" not in str(col[1]).lower() for col in cols)


def test_g9_scene_packs_validate_g_i9_open_across_all_theme_bands_stream_media_and_log_usage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    app, settings = _make_mounted_app(tmp_path, monkeypatch, lan=False)
    with _desktop(app) as desktop:
        assert desktop.post("/api/v2/session/bootstrap").status_code == 200
        container = app.dependency_overrides[get_container]()
        seeded = _seed_course_with_items(container.repository)
        parent_token = container.vault.issue_parent_token()

        # Write 2 valid packs (including one tagged only primary and one tagged adult — NO adult-only access lock!)
        # plus 4 non-compliant packs that MUST be rejected.
        _write_scene_pack(settings.storage_root, "karst", _valid_scene_manifest("scene-karst-01"))
        _write_scene_pack(
            settings.storage_root,
            "desk",
            _valid_scene_manifest("scene-desk-02", theme_bands=["adult"], use=["room_background"]),
        )
        _write_scene_pack(
            settings.storage_root,
            "bad-not-ai",
            _valid_scene_manifest("scene-not-ai-03", ai_generated=False),
        )
        _write_scene_pack(
            settings.storage_root,
            "bad-too-long",
            _valid_scene_manifest("scene-too-long-04", duration_s=45.0),
        )
        _write_scene_pack(
            settings.storage_root,
            "bad-readable-text",
            _valid_scene_manifest("scene-text-05", contains_readable_text=True),
        )
        _write_scene_pack(
            settings.storage_root,
            "bad-traversal",
            _valid_scene_manifest("scene-escape-06", file="../outside.mp4"),
            create_media=False,
        )

        rescanned = desktop.post("/api/v2/scenes/rescan", headers=_csrf(desktop))
        assert rescanned.status_code == 200
        data = rescanned.json()
        loaded_ids = {s["id"] for s in data["scenes"]}
        assert loaded_ids == {"scene-karst-01", "scene-desk-02"}
        assert all(s["ai_generated"] is True for s in data["scenes"])
        rejected_dirs = {r["pack_dir"] for r in data["rejected"]}
        assert rejected_dirs == {"bad-not-ai", "bad-too-long", "bad-readable-text", "bad-traversal"}

        # Non-compliant scenes are never accessible by ID.
        assert desktop.get("/api/v2/scenes/scene-not-ai-03").status_code == 404

        # Filter by use & theme_band.
        by_use = desktop.get("/api/v2/scenes", params={"use": "room_background"}).json()
        assert [s["id"] for s in by_use["scenes"]] == ["scene-desk-02"]

        by_band = desktop.get("/api/v2/scenes", params={"theme_band": "primary"}).json()
        assert [s["id"] for s in by_band["scenes"]] == ["scene-karst-01"]

        # Detail & media stream work cleanly.
        detail = desktop.get("/api/v2/scenes/scene-karst-01")
        assert detail.status_code == 200
        assert detail.json()["manifest"]["ai_generated"] is True

        media = desktop.get("/api/v2/scenes/scene-karst-01/media")
        assert media.status_code == 200
        assert media.headers["content-type"].startswith("video/mp4")
        assert b"sample-video-payload" in media.content

        # Usage logging writes to scene_usage table.
        usage = desktop.post(
            "/api/v2/scenes/scene-karst-01/usage",
            json={"placement": "unit_hook", "space_id": seeded["space_id"]},
            headers=_csrf(desktop),
        )
        assert usage.status_code == 201
        assert usage.json()["scene_id"] == "scene-karst-01"
        assert usage.json()["placement"] == "unit_hook"

        # parent_ro can read scenes/media but CANNOT rescan or log usage.
        assert desktop.get("/api/v2/scenes", headers={"Authorization": f"Bearer {parent_token}"}).status_code == 200
        assert desktop.post(
            "/api/v2/scenes/rescan",
            headers={"Authorization": f"Bearer {parent_token}"},
        ).status_code == 403
        assert desktop.post(
            "/api/v2/scenes/scene-karst-01/usage",
            json={"placement": "unit_hook"},
            headers={"Authorization": f"Bearer {parent_token}"},
        ).status_code == 403


def test_g6_ghost_race_exact_timeline_replay_and_personal_best(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    app, _ = _make_mounted_app(tmp_path, monkeypatch, lan=False)
    with _desktop(app) as desktop:
        assert desktop.post("/api/v2/session/bootstrap").status_code == 200
        container = app.dependency_overrides[get_container]()
        seeded = _seed_course_with_items(container.repository)
        space_id = seeded["space_id"]

        # Insert a run from 10 days ago ("last week's you").
        old_timeline = [
            GhostTimelineEntry(item_id="item-choice-1", elapsed_ms=4200, answer="B", is_correct=True),
            GhostTimelineEntry(item_id="item-num-2", elapsed_ms=7800, answer="5", is_correct=False),
        ]
        old_run = record_ghost_run(
            container.repository,
            space_id=space_id,
            item_set_key="set-linear-1",
            timeline=old_timeline,
            created_at=datetime.now(timezone.utc) - timedelta(days=10),
        )
        assert old_run.is_personal_best is True

        # Submit a stronger run today via HTTP API -> becomes the new personal best.
        today_resp = desktop.post(
            "/api/v2/compete/ghost-runs",
            json={
                "space_id": space_id,
                "item_set_key": "set-linear-1",
                "timeline": [
                    {"item_id": "item-choice-1", "elapsed_ms": 3100, "answer": "B", "is_correct": True},
                    {"item_id": "item-num-2", "elapsed_ms": 5400, "answer": "4", "is_correct": True},
                ],
            },
            headers=_csrf(desktop),
        )
        assert today_resp.status_code == 201
        today_run = today_resp.json()
        assert today_run["is_personal_best"] is True
        assert today_run["correct_count"] == 2
        assert today_run["total_ms"] == 8500

        # Last-week replay returns the exact timeline of the 10-day-old run!
        last_week = desktop.get(
            "/api/v2/compete/ghost-runs/replay",
            params={"space_id": space_id, "item_set_key": "set-linear-1", "mode": "last_week"},
        )
        assert last_week.status_code == 200
        replay = last_week.json()
        assert replay["source_run_id"] == old_run.id
        assert replay["total_ms"] == 12000
        assert [(e["item_id"], e["elapsed_ms"], e["offset_ms"], e["is_correct"], e["cumulative_correct"]) for e in replay["events"]] == [
            ("item-choice-1", 4200, 4200, True, 1),
            ("item-num-2", 7800, 12000, False, 1),
        ]

        # Personal-best replay returns today's run.
        pb = desktop.get(
            "/api/v2/compete/ghost-runs/replay",
            params={"space_id": space_id, "item_set_key": "set-linear-1", "mode": "personal_best"},
        ).json()
        assert pb["source_run_id"] == today_run["id"]


def test_g6_ai_sparring_and_weekly_league_enforce_g_i7_and_mastery_improvement_ranking(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Verify accuracy bounds across low/mid/high mastery and both personas.
    assert 0.15 <= compute_sparring_accuracy(0.02, "steady", seed=7) <= 0.15
    mid_acc = compute_sparring_accuracy(0.60, "daring", seed=11)
    assert 0.65 <= mid_acc <= 0.70
    assert compute_sparring_accuracy(0.96, "daring", seed=13) == 0.98

    app, _ = _make_mounted_app(tmp_path, monkeypatch, lan=False)
    with _desktop(app) as desktop:
        assert desktop.post("/api/v2/session/bootstrap").status_code == 200
        container = app.dependency_overrides[get_container]()
        seeded = _seed_course_with_items(container.repository)
        space_id = seeded["space_id"]

        now = datetime.now(timezone.utc).isoformat()
        with container.repository.connection() as conn:
            conn.execute(
                "INSERT INTO kp_mastery(space_id, kp_id, p, status) VALUES (?, 'kp-1', 0.68, 'learning')",
                (space_id,),
            )
            conn.execute(
                """INSERT INTO evidence
                   (id, space_id, kp_id, source, verdict, p_before, p_after, created_at)
                   VALUES ('ev-1', ?, 'kp-1', 'practice', 'correct', 0.45, 0.68, ?)""",
                (space_id, now),
            )

        # Deterministic AI sparring match with explicit is_ai=True (G-I7).
        m1 = desktop.post(
            "/api/v2/compete/ai-sparring/match",
            json={
                "space_id": space_id,
                "item_ids": ["item-choice-1", "item-num-2"],
                "persona": "steady",
                "seed": 42,
            },
            headers=_csrf(desktop),
        )
        m2 = desktop.post(
            "/api/v2/compete/ai-sparring/match",
            json={
                "space_id": space_id,
                "item_ids": ["item-choice-1", "item-num-2"],
                "persona": "steady",
                "seed": 42,
            },
            headers=_csrf(desktop),
        )
        assert m1.status_code == 200 and m2.status_code == 200
        body1, body2 = m1.json(), m2.json()
        assert body1["is_ai"] is True
        assert body1["ai_badge"] == "AI"
        assert 0.73 <= body1["target_accuracy"] <= 0.78
        assert body1["turns"] == body2["turns"]

        # AI Weekly League ranks strictly by mastery_improvement (NEVER study time!) and tags all peers AI.
        league = desktop.get("/api/v2/compete/ai-league", params={"space_id": space_id}).json()
        assert league["ranking_basis"] == "mastery_improvement"
        assert league["ranks_by_study_time"] is False
        entries = league["entries"]
        assert len(entries) >= 4
        improvements = [e["mastery_improvement"] for e in entries]
        assert improvements == sorted(improvements, reverse=True)
        for entry in entries:
            if not entry["is_self"]:
                assert entry["is_ai"] is True
                assert entry["ai_badge"] == "AI"
            else:
                assert entry["mastery_improvement"] == pytest.approx(0.23, abs=1e-4)


def test_g6_challenge_code_export_contains_zero_pii_and_imports_cleanly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    app, _ = _make_mounted_app(tmp_path, monkeypatch, lan=False)
    with _desktop(app) as desktop:
        assert desktop.post("/api/v2/session/bootstrap").status_code == 200
        container = app.dependency_overrides[get_container]()
        seeded = _seed_course_with_items(container.repository)
        space_id = seeded["space_id"]

        # Unverified or subjective items are rejected.
        for bad_item in (seeded["unverified_id"], seeded["essay_id"]):
            bad = desktop.post(
                "/api/v2/compete/challenges/export",
                json={
                    "space_id": space_id,
                    "item_ids": [bad_item],
                    "timeline": [{"item_id": bad_item, "elapsed_ms": 2000, "is_correct": True}],
                },
                headers=_csrf(desktop),
            )
            assert bad.status_code == 400
            assert bad.json()["code"] == "challenge_items_unverified"

        # PII in custom nickname is rejected.
        pii_nick = desktop.post(
            "/api/v2/compete/challenges/export",
            json={
                "space_id": space_id,
                "item_ids": [seeded["choice_id"]],
                "timeline": [{"item_id": seeded["choice_id"], "elapsed_ms": 2000, "is_correct": True}],
                "nickname": "alice@example.com",
            },
            headers=_csrf(desktop),
        )
        assert pii_nick.status_code == 400
        assert pii_nick.json()["code"] == "challenge_pii_rejected"

        # Export verified objective items with random neutral nickname -> zero PII, valid QR SVG!
        exported = desktop.post(
            "/api/v2/compete/challenges/export",
            json={
                "space_id": space_id,
                "item_ids": [seeded["choice_id"], seeded["numeric_id"]],
                "timeline": [
                    {"item_id": seeded["choice_id"], "elapsed_ms": 3500, "is_correct": True},
                    {"item_id": seeded["numeric_id"], "elapsed_ms": 6200, "is_correct": True},
                ],
            },
            headers=_csrf(desktop),
        )
        assert exported.status_code == 201
        exp_body = exported.json()
        assert exp_body["code"].startswith("CH-")
        assert exp_body["qr_svg"].startswith("<svg ") and "</svg>" in exp_body["qr_svg"]
        assert len(exp_body["qr_modules"]) >= 21

        bundle = exp_body["bundle"]
        serialized = json.dumps(bundle).lower()
        for forbidden_pii_key in ("email", "phone", "ip_address", "device_id", "owner_token", "session_id", "real_name"):
            assert forbidden_pii_key not in serialized

        # Import rejects injected PII fields (extra="forbid").
        tampered = dict(bundle, email="leak@example.com")
        bad_import = desktop.post(
            "/api/v2/compete/challenges/import",
            json={"space_id": space_id, "payload": tampered},
            headers=_csrf(desktop),
        )
        assert bad_import.status_code == 400
        assert bad_import.json()["code"] == "challenge_invalid_payload"

        # Clean import returns imported record + ready ghost_replay matching exact exported timing!
        imported = desktop.post(
            "/api/v2/compete/challenges/import",
            json={"space_id": space_id, "payload": bundle},
            headers=_csrf(desktop),
        )
        assert imported.status_code == 201
        imp_body = imported.json()
        assert imp_body["direction"] == "imported"
        assert [e["elapsed_ms"] for e in imp_body["ghost_replay"]["events"]] == [3500, 6200]
        assert [e["offset_ms"] for e in imp_body["ghost_replay"]["events"]] == [3500, 9700]


def test_g6_lan_room_guest_flow_no_last_place_shaming_and_instant_wipe_on_close(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    app, _ = _make_mounted_app(tmp_path, monkeypatch, lan=True)
    with (
        _desktop(app) as desktop,
        _lan_client(app, peer="192.168.1.51") as guest_a,
        _lan_client(app, peer="192.168.1.52") as guest_b,
        _lan_client(app, peer="192.168.1.53") as guest_c,
    ):
        assert desktop.post("/api/v2/session/bootstrap").status_code == 200
        container = app.dependency_overrides[get_container]()
        seeded = _seed_course_with_items(container.repository)
        space_id = seeded["space_id"]
        parent_token = container.vault.issue_parent_token()
        sessions_before = container.repository.list_owner_session_hashes()

        # Host creates room from verified objective items (no SQLite/Vault session rows created).
        created = desktop.post(
            "/api/v2/compete/rooms",
            json={
                "space_id": space_id,
                "title": "Family Speed Quiz",
                "item_ids": [seeded["choice_id"], seeded["numeric_id"]],
            },
            headers=_csrf(desktop),
        )
        assert created.status_code == 201
        room = created.json()
        room_id = room["room_id"]
        room_token = room["room_token"]
        join_code = room["join_code"]
        assert room["qr_svg"].startswith("<svg ")
        assert container.repository.list_owner_session_hashes() == sessions_before

        # parent_ro is forbidden from joining or accessing LAN competition rooms.
        assert guest_a.post(
            f"/api/v2/compete/rooms/{room_id}/join",
            json={"join_code": join_code, "nickname": "Parent"},
            headers={"Authorization": f"Bearer {parent_token}"},
        ).status_code == 403

        # Guests A & B join via 6-digit join_code; Guest C joins via reusable room_token.
        ja = guest_a.post(
            f"/api/v2/compete/rooms/{room_id}/join",
            json={"join_code": join_code, "nickname": "PlayerA"},
        )
        jb = guest_b.post(
            f"/api/v2/compete/rooms/{room_id}/join",
            json={"join_code": join_code, "nickname": "PlayerB"},
        )
        jc = guest_c.post(
            f"/api/v2/compete/rooms/{room_id}/join",
            json={"nickname": "PlayerC"},
            headers={"X-Guest-Token": room_token},
        )
        assert ja.status_code == 200 and jb.status_code == 200 and jc.status_code == 200
        tok_a = ja.json()["guest_token"]
        tok_b = jb.json()["guest_token"]
        tok_c = jc.json()["guest_token"]
        assert tok_a and tok_b and tok_c
        # Guests NEVER receive owner cookies or create Vault sessions!
        assert "companion_owner_session" not in guest_a.cookies
        assert container.repository.list_owner_session_hashes() == sessions_before

        # Guest tokens CANNOT access owner APIs (403 role_forbidden).
        assert guest_a.get("/api/v2/courses", headers={"Authorization": f"Bearer {tok_a}"}).status_code == 403

        # Host starts room -> current item does NOT leak the answer.
        started = desktop.post(f"/api/v2/compete/rooms/{room_id}/start", headers=_csrf(desktop))
        assert started.status_code == 200
        state_a = guest_a.get(
            f"/api/v2/compete/rooms/{room_id}/state",
            headers={"X-Guest-Token": tok_a},
        ).json()
        assert state_a["status"] == "active"
        assert state_a["current_item"]["item_id"] == seeded["choice_id"]
        assert "answer" not in state_a["current_item"]

        # Question 1: A right (fast), B right (slower), C wrong.
        ra1 = guest_a.post(
            f"/api/v2/compete/rooms/{room_id}/answer",
            json={"item_id": seeded["choice_id"], "answer": "B", "elapsed_ms": 2000},
            headers={"X-Guest-Token": tok_a},
        )
        rb1 = guest_b.post(
            f"/api/v2/compete/rooms/{room_id}/answer",
            json={"item_id": seeded["choice_id"], "answer": "B", "elapsed_ms": 4000},
            headers={"X-Guest-Token": tok_b},
        )
        rc1 = guest_c.post(
            f"/api/v2/compete/rooms/{room_id}/answer",
            json={"item_id": seeded["choice_id"], "answer": "A", "elapsed_ms": 3000},
            headers={"X-Guest-Token": tok_c},
        )
        assert ra1.status_code == 200 and ra1.json()["verdict"] == "correct"
        assert rb1.status_code == 200 and rb1.json()["verdict"] == "correct"
        assert rc1.status_code == 200 and rc1.json()["verdict"] == "incorrect"

        # Duplicate answer for same item is rejected (409).
        dup = guest_a.post(
            f"/api/v2/compete/rooms/{room_id}/answer",
            json={"item_id": seeded["choice_id"], "answer": "B", "elapsed_ms": 1000},
            headers={"X-Guest-Token": tok_a},
        )
        assert dup.status_code == 409

        # Scoreboard hides bottom-ranked last place (PlayerC) while still showing PlayerC their own private progress!
        board_for_c = guest_c.get(
            f"/api/v2/compete/rooms/{room_id}/state",
            headers={"X-Guest-Token": tok_c},
        ).json()["scoreboard"]
        assert board_for_c["bottom_rank_hidden"] is True
        assert board_for_c["ranks_by_study_time"] is False
        shown_names = [entry["nickname"] for entry in board_for_c["entries"]]
        assert "PlayerC" not in shown_names
        assert shown_names == ["PlayerA", "PlayerB"]
        assert board_for_c["self_progress"]["nickname"] == "PlayerC"
        assert board_for_c["self_progress"]["answered_count"] == 1

        # Host closes room -> instant wipe of in-memory state + instant guest token invalidation!
        closed = desktop.post(f"/api/v2/compete/rooms/{room_id}/close", headers=_csrf(desktop))
        assert closed.status_code == 200
        assert closed.json()["closed"] is True
        assert closed.json()["purged_participants"] == 3
        assert closed.json()["revoked_tokens"] == 3
        assert get_room_manager(container.guest_tokens).has_room(room_id) is False

        for stale_tok in (tok_a, tok_b, tok_c, room_token):
            stale_state = guest_a.get(
                f"/api/v2/compete/rooms/{room_id}/state",
                headers={"X-Guest-Token": stale_tok},
            )
            assert stale_state.status_code == 401
            assert stale_state.json()["code"] == "guest_token_invalid"


def test_g6_coop_goals_and_prohibition_plus_g_i10_route_guard_audit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    app, _ = _make_mounted_app(tmp_path, monkeypatch, lan=False)
    with _desktop(app) as desktop:
        assert desktop.post("/api/v2/session/bootstrap").status_code == 200
        container = app.dependency_overrides[get_container]()
        seeded = _seed_course_with_items(container.repository)

        # Co-op goals lifecycle.
        created = desktop.post(
            "/api/v2/compete/coop-goals",
            json={"space_id": seeded["space_id"], "title": "Family 10 Questions", "target_count": 10},
            headers=_csrf(desktop),
        )
        assert created.status_code == 201
        goal_id = created.json()["id"]
        assert created.json()["status"] == "active"

        step1 = desktop.post(
            f"/api/v2/compete/coop-goals/{goal_id}/progress",
            json={"delta": 6},
            headers=_csrf(desktop),
        )
        assert step1.status_code == 200 and step1.json()["current_count"] == 6 and step1.json()["status"] == "active"

        step2 = desktop.post(
            f"/api/v2/compete/coop-goals/{goal_id}/progress",
            json={"delta": 4},
            headers=_csrf(desktop),
        )
        assert step2.status_code == 200 and step2.json()["status"] == "completed"

        assert desktop.delete(f"/api/v2/compete/coop-goals/{goal_id}", headers=_csrf(desktop)).status_code == 204
        assert desktop.get("/api/v2/compete/coop-goals").json() == []

    # Prohibition & G-I10 route audit across both new routers.
    prohibited_fragments = ("purchase", "buy", "checkout", "shop", "boost", "gacha", "loot", "study-time-rank")
    for router_obj in (compete_router, scenes_router):
        for route in router_obj.routes:
            assert isinstance(route, APIRoute)
            path_lower = route.path.lower()
            for banned in prohibited_fragments:
                assert banned not in path_lower, f"Prohibited route pattern {banned!r} in {route.path}"

            # Every route must declare an explicit role guard (G-I10).
            guards = []
            stack = list(route.dependant.dependencies)
            while stack:
                dep = stack.pop(0)
                if getattr(dep.call, "is_role_guard", False) and isinstance(getattr(dep.call, "allowed_roles", None), tuple):
                    guards.append(dep.call.allowed_roles)
                stack.extend(dep.dependencies)
            assert guards, f"Route {route.methods} {route.path} missing explicit role guard"
            all_roles = {role for g in guards for role in g}
            for method in route.methods or set():
                if method in {"POST", "PUT", "PATCH", "DELETE"}:
                    assert "parent_ro" not in all_roles, f"Mutating route {method} {route.path} must not allow parent_ro"
                if any(role.startswith("guest:") for role in all_roles):
                    assert "/rooms/" in route.path, f"Non-room route {method} {route.path} must not allow guest role"
