from __future__ import annotations

import asyncio
import io
import json
import shutil
import sys
import zipfile

from PIL import Image

from app.api.deps import get_container
from app.core.config import APP_ROOT
from app.services.repository import SQLiteRepository
from app.services.settings_store import put_setting
from app.services.tutor_catalog import TutorCatalog
from app.teaching.lsp_parser import LspEvent
from app.teaching.runtime import LessonRuntime

_MINIMAL_WEBM = b"\x1a\x45\xdf\xa3" + b"\x9f\x42\x86\x81\x01" + b"\x00" * 64
_MINIMAL_MP4 = b"\x00\x00\x00\x18ftypisom\x00\x00\x02\x00isomiso2" + b"\x00" * 32


def _make_png_bytes(width: int = 320, height: int = 480) -> bytes:
    buf = io.BytesIO()
    img = Image.new("RGB", (width, height), color=(110, 175, 195))
    img.save(buf, format="PNG")
    return buf.getvalue()


def _make_tutorpack(entries: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
    return buf.getvalue()


def test_single_image_import_persona_update_and_delete(client, owner_token):
    png = _make_png_bytes()
    headers = {"Authorization": f"Bearer {owner_token}", "X-Filename": "anime-tutor.png"}
    imported = client.post("/api/v2/characters/import", headers=headers, content=png)
    assert imported.status_code == 201, imported.json()
    character = imported.json()
    assert character["schema_version"] == 3
    assert character["appearance"]["kind"] == "portrait"
    assert character["video_avatar"]["preferred_tier"] == "static"
    assert character["pack_metadata"]["source_kind"] == "imported_image"

    source = character["video_avatar"]["anchor_image"]
    assert client.get(source).status_code == 401
    asset = client.get(source, headers={"Authorization": f"Bearer {owner_token}"})
    assert asset.status_code == 200
    assert asset.headers["content-type"] == "image/webp"

    edit = {
        "name": "Anime Sensei",
        "relationship": "Patient 1-on-1 tutor",
        "traits": ["Warm", "Clear"],
        "catchphrases": [],
        "address_user_as": "Learner",
        "default_style_id": "rigorous",
        "preferred_tier": "static",
    }
    updated = client.put(
        f"/api/v2/characters/{character['id']}",
        headers={"Authorization": f"Bearer {owner_token}"},
        json=edit,
    )
    assert updated.status_code == 200, updated.json()
    assert updated.json()["name"] == "Anime Sensei"
    assert updated.json()["default_style_id"] == "rigorous"

    # Set as default then delete: default should gracefully fall back to a built-in teacher.
    set_default = client.put(
        "/api/v2/settings/default-character",
        headers={"Authorization": f"Bearer {owner_token}"},
        json={"character_id": character["id"]},
    )
    assert set_default.status_code == 200
    deleted = client.delete(
        f"/api/v2/characters/{character['id']}",
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert deleted.status_code == 204
    settings = client.get("/api/v2/settings", headers={"Authorization": f"Bearer {owner_token}"}).json()
    assert settings["default_character_id"] in {"tutor-chutang", "tutor-xuechuan"}

    # Built-in teachers cannot be deleted.
    builtin_delete = client.delete(
        "/api/v2/characters/tutor-chutang",
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert builtin_delete.status_code == 400


def test_tutorpack_import_range_streaming_and_partial_fallback(client, owner_token):
    manifest = {
        "schema_version": 1,
        "name": "Echo Loop",
        "aspect_ratio": "9:16",
        "crossfade_ms": 180,
        "anchor": "anchor.png",
        "clips": {
            "idle_breathe": "clips/idle_breathe.webm",
            "speak_explain_a": "clips/speak_explain_a.mp4",
            "react_praise": "clips/react_praise.webm",
        },
        "license": {
            "author": "Companion Space",
            "terms": "Apache-2.0",
            "allow_redistribution": True,
        },
    }
    archive = _make_tutorpack({
        "manifest.json": json.dumps(manifest).encode("utf-8"),
        "anchor.png": _make_png_bytes(),
        "clips/idle_breathe.webm": _MINIMAL_WEBM,
        "clips/speak_explain_a.mp4": _MINIMAL_MP4,
        "clips/react_praise.webm": _MINIMAL_WEBM,
    })
    headers = {"Authorization": f"Bearer {owner_token}", "X-Filename": "echo-loop.tutorpack"}
    imported = client.post("/api/v2/characters/import", headers=headers, content=archive)
    assert imported.status_code == 201, imported.json()
    character = imported.json()
    assert character["appearance"]["kind"] == "video_pack"
    assert character["video_avatar"]["preferred_tier"] == "loop_pack"
    clip_url = character["video_avatar"]["loop_pack"]["clips"]["idle_breathe"]
    ranged = client.get(
        clip_url,
        headers={"Authorization": f"Bearer {owner_token}", "Range": "bytes=0-15"},
    )
    assert ranged.status_code == 206
    assert len(ranged.content) == 16
    assert ranged.headers["content-type"] == "video/webm"


def test_import_rejects_vrm_zip_slip_executables_and_spoofed_media(client, owner_token):
    auth = {"Authorization": f"Bearer {owner_token}"}

    # Retired .vrm upload is rejected.
    res_vrm = client.post("/api/v2/characters/import", headers={**auth, "X-Filename": "old.vrm"}, content=b"glTF")
    assert res_vrm.status_code == 400

    # Zip-slip traversal is rejected.
    traversal = _make_tutorpack({"../escape.txt": b"bad", "manifest.json": b"{}"})
    res_slip = client.post("/api/v2/characters/import", headers={**auth, "X-Filename": "bad.tutorpack"}, content=traversal)
    assert res_slip.status_code == 400

    # Executable entry is rejected.
    exe_pack = _make_tutorpack({"manifest.json": b"{}", "clips/run.ps1": b"Write-Host hi"})
    res_exe = client.post("/api/v2/characters/import", headers={**auth, "X-Filename": "exe.tutorpack"}, content=exe_pack)
    assert res_exe.status_code == 400

    # Windows reserved name is rejected.
    reserved = _make_tutorpack({"manifest.json": b"{}", "clips/CON.webm": _MINIMAL_WEBM})
    res_reserved = client.post("/api/v2/characters/import", headers={**auth, "X-Filename": "res.tutorpack"}, content=reserved)
    assert res_reserved.status_code == 400

    # Spoofed WebM without EBML header is rejected.
    manifest = {
        "schema_version": 1,
        "name": "Spoofed",
        "anchor": "anchor.png",
        "clips": {"idle_breathe": "clips/idle_breathe.webm"},
    }
    spoofed = _make_tutorpack({
        "manifest.json": json.dumps(manifest).encode("utf-8"),
        "anchor.png": _make_png_bytes(),
        "clips/idle_breathe.webm": b"not a real webm video",
    })
    res_spoof = client.post("/api/v2/characters/import", headers={**auth, "X-Filename": "spoof.tutorpack"}, content=spoofed)
    assert res_spoof.status_code == 400


def test_legacy_v2_portrait_upgrade_and_retired_vrm_fallback(client, owner_token):
    container = get_container()
    auth = {"Authorization": f"Bearer {owner_token}"}
    v2_portrait = {
        "id": "legacy-portrait-tutor",
        "name": "Legacy Portrait",
        "schema_version": 2,
        "appearance": {"kind": "portrait", "src": "/static/avatars/portraits/chutang.webp"},
        "voice": {"engine": "edge", "voice_id": "zh-CN-XiaoxiaoNeural", "rate": 1, "pitch": 0},
        "persona": {"relationship": "Tutor", "traits": ["Calm"], "catchphrases": [], "address_user_as": "你"},
        "default_style_id": "guided",
        "license": "Apache-2.0",
    }
    v2_vrm = {
        **v2_portrait,
        "id": "legacy-retired-vrm",
        "name": "Old 3D Tutor",
        "appearance": {"kind": "vrm", "src": "/static/avatars/models/old.vrm"},
    }
    with container.repository.connection() as conn:
        for row in (v2_portrait, v2_vrm):
            conn.execute(
                """INSERT INTO character_packs
                   (id, name, description, recipe_json, asset_manifest_json, created_at, updated_at)
                   VALUES (?, ?, '', ?, '{}', '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')""",
                (row["id"], row["name"], json.dumps(row)),
            )
    put_setting(container.repository, "default_character_id", "legacy-retired-vrm")

    roster = client.get("/api/v2/characters", headers=auth).json()
    ids = {entry["id"] for entry in roster}
    assert "legacy-portrait-tutor" in ids
    assert "legacy-retired-vrm" not in ids

    # Retired row remains untouched in SQLite (non-destructive).
    with container.repository.connection() as conn:
        kept = conn.execute("SELECT id FROM character_packs WHERE id = 'legacy-retired-vrm'").fetchone()
    assert kept is not None

    # Default character setting and resolver gracefully fall back to an active anime teacher.
    settings = client.get("/api/v2/settings", headers=auth).json()
    assert settings["default_character_id"] in {"tutor-chutang", "tutor-xuechuan"}
    fallback = container.tutors.resolve_active_character("legacy-retired-vrm")
    assert fallback is not None and fallback.id in {"tutor-chutang", "tutor-xuechuan"}
    legacy_echo = container.tutors.resolve_active_character("tutor-echo")
    assert legacy_echo is not None and legacy_echo.id == "tutor-chutang"


def test_retired_builtin_tutors_with_missing_portraits_are_hidden_and_fallback(client, owner_token):
    container = get_container()
    auth = {"Authorization": f"Bearer {owner_token}"}

    # Import a user custom tutor to confirm non-builtin user imports stay visible.
    imported = client.post(
        "/api/v2/characters/import",
        headers={**auth, "X-Filename": "custom-buddy.png"},
        content=_make_png_bytes(),
    )
    assert imported.status_code == 201, imported.json()
    custom_id = imported.json()["id"]

    # Seed retired legacy built-in rows (v2 without pack_metadata + v3 with source_kind='builtin')
    # whose archived /static/avatars/portraits/{echo,nova}.png no longer exist on disk.
    retired_v2_echo = {
        "id": "tutor-echo",
        "name": "沐音",
        "schema_version": 2,
        "appearance": {"kind": "portrait", "src": "/static/avatars/portraits/echo.png", "framing": {}},
        "voice": {"engine": "edge", "voice_id": "zh-CN-XiaoxiaoNeural", "rate": 1, "pitch": 0},
        "persona": {"relationship": "Tutor", "traits": ["Calm"], "catchphrases": [], "address_user_as": "你"},
        "default_style_id": "guided",
        "license": "Apache-2.0",
    }
    retired_v3_nova = {
        **retired_v2_echo,
        "id": "tutor-nova",
        "name": "星澜",
        "schema_version": 3,
        "appearance": {"kind": "portrait", "src": "/static/avatars/portraits/nova.png", "framing": {}},
        "video_avatar": {
            "aspect_ratio": "9:16",
            "preferred_tier": "static",
            "anchor_image": "/static/avatars/portraits/nova.png",
        },
        "pack_metadata": {
            "author": "Companion Space",
            "terms": "Apache-2.0",
            "allow_redistribution": True,
            "source_kind": "builtin",
        },
    }
    with container.repository.connection() as conn:
        for row in (retired_v2_echo, retired_v3_nova):
            conn.execute(
                """INSERT INTO character_packs
                   (id, name, description, recipe_json, asset_manifest_json, created_at, updated_at)
                   VALUES (?, ?, '', ?, '{}', '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')""",
                (row["id"], row["name"], json.dumps(row)),
            )

    put_setting(container.repository, "default_character_id", "tutor-echo")

    roster = client.get("/api/v2/characters", headers=auth).json()
    ids = {entry["id"] for entry in roster}
    # Retired built-ins are filtered out while all 6 active built-ins and custom imports remain.
    assert "tutor-echo" not in ids
    assert "tutor-nova" not in ids
    assert custom_id in ids
    assert {
        "tutor-xuechuan",
        "tutor-shenyan",
        "tutor-lanyue",
        "tutor-chutang",
        "tutor-qingheng",
        "tutor-lanyin",
    } <= ids

    assert container.tutors.get_character("tutor-echo") is None
    assert container.tutors.get_character("tutor-nova") is None

    # Historical SQLite rows are preserved non-destructively.
    with container.repository.connection() as conn:
        kept_ids = {
            r["id"]
            for r in conn.execute(
                "SELECT id FROM character_packs WHERE id IN ('tutor-echo', 'tutor-nova')"
            ).fetchall()
        }
    assert kept_ids == {"tutor-echo", "tutor-nova"}

    # Default character setting and resolver deterministically fall back to _FALLBACK_ORDER ('tutor-chutang').
    settings = client.get("/api/v2/settings", headers=auth).json()
    assert settings["default_character_id"] == "tutor-chutang"
    resolved = container.tutors.resolve_active_character("tutor-echo")
    assert resolved is not None and resolved.id == "tutor-chutang"


def test_tutorpack_cli_roundtrip_into_backend_import(tmp_path, client, owner_token):
    tools_dir = str(APP_ROOT / "tools" / "tutorpack")
    if tools_dir not in sys.path:
        sys.path.insert(0, tools_dir)
    import cli as tutorpack_cli

    anchor = tmp_path / "source.png"
    anchor.write_bytes(_make_png_bytes())
    pack_dir = tmp_path / "echo-pack"
    assert tutorpack_cli.main([
        "scaffold", "CLI Echo", "--anchor", str(anchor), "-o", str(pack_dir),
        "--author", "UnitTest", "--terms", "Apache-2.0",
    ]) == 0
    (pack_dir / "clips" / "idle_breathe.webm").write_bytes(_MINIMAL_WEBM)
    (pack_dir / "clips" / "speak_explain_a.webm").write_bytes(_MINIMAL_WEBM)

    out_archive = tmp_path / "echo-cli.tutorpack"
    assert tutorpack_cli.main(["pack", str(pack_dir), "-o", str(out_archive)]) == 0
    assert tutorpack_cli.main(["validate", str(out_archive)]) == 0

    imported = client.post(
        "/api/v2/characters/import",
        headers={"Authorization": f"Bearer {owner_token}", "X-Filename": out_archive.name},
        content=out_archive.read_bytes(),
    )
    assert imported.status_code == 201, imported.json()
    assert imported.json()["video_avatar"]["preferred_tier"] == "loop_pack"


def test_objective_answer_triggers_on_judge_before_realizer_runs(isolated_settings):
    from test_teaching_storage import _seed_plan

    container = get_container()
    repository = container.repository
    course_id, item_id, kp_id, bank_id = "judge-course", "judge-plan-item", "judge-kp", "judge-bank"
    with repository.connection() as conn:
        _seed_plan(conn, course_id, item_id)
        conn.execute(
            """INSERT INTO knowledge_points(id, space_id, name, norm_name, kind, summary, importance,
                                            difficulty, ord, created_at, updated_at)
               VALUES (?, ?, 'Limit', 'limit', 'concept', 'Limit', 'core', 1, 1, '2026-01-01', '2026-01-01')""",
            (kp_id, course_id),
        )
        conn.execute(
            """INSERT INTO item_bank(id, space_id, kp_id, origin, purpose, type, item_json, verify_status, created_at)
               VALUES (?, ?, ?, 'generated', 'check', 'choice', '{}', 'verified', '2026-01-01')""",
            (bank_id, course_id, kp_id),
        )

    plan = {
        "title": "Limit",
        "est_minutes": 10,
        "segments": [{"id": "seg1", "kp_id": kp_id, "keypoints": ["k1"], "checks": ["q1"], "approaches": [{"kind": "direct", "keypoint": "all", "outline": "o"}]}],
        "items": {
            "q1": {
                "type": "choice", "kp_id": kp_id, "bank_id": bank_id, "keypoints": [0],
                "stem": "Pick A", "answer": "A", "verify": {"status": "verified"},
                "options": [{"key": "A", "text": "Yes"}, {"key": "B", "text": "No"}],
            }
        },
    }
    saved = repository.save_lesson_plan(course_id, item_id, plan=plan)
    lesson = repository.create_or_resume_lesson(
        course_id, item_id, lesson_plan_id=saved["id"], character_id="tutor-chutang",
        state={"stage": "teaching", "seg_idx": 0, "active_ask": {"kind": "item", "purpose": "check", "item_id": "q1"}},
    )

    order: list[str] = []
    captured_context: dict = {}

    class RecordingRealizer:
        async def run(self, decision, *, context, board, item=None, cancel=None):
            order.append("realizer")
            captured_context.update(context)
            yield LspEvent("say", {"text": "Great job!", "emotion": "cheerful"})

    runtime = LessonRuntime(repository, container.gateway, course_id, lesson["id"])
    runtime.realizer = RecordingRealizer()  # type: ignore[assignment]

    async def on_judge(verdict: str) -> None:
        order.append(f"judge:{verdict}")

    rows = asyncio.run(
        runtime.step(
            {"type": "student_answer", "item_id": "q1", "value": "A", "via": "control", "dont_know": False},
            on_judge=on_judge,
        )
    )
    assert order == ["judge:correct", "realizer"]
    assert captured_context.get("recent_avatar_action") == "praise_thumbs_up"
    assert any(row["type"] == "judge" and row["data"]["verdict"] == "correct" for row in rows)


def test_builtin_six_teachers_auto_discover_full_loop_packs(client, owner_token):
    auth = {"Authorization": f"Bearer {owner_token}"}
    roster = client.get("/api/v2/characters", headers=auth).json()
    builtin_ids = {
        "tutor-xuechuan",
        "tutor-shenyan",
        "tutor-lanyue",
        "tutor-chutang",
        "tutor-qingheng",
        "tutor-lanyin",
    }
    by_id = {entry["id"]: entry for entry in roster}
    assert builtin_ids <= by_id.keys()
    for char_id in builtin_ids:
        teacher = by_id[char_id]
        assert teacher["appearance"]["kind"] == "video_pack"
        assert teacher["video_avatar"]["preferred_tier"] == "loop_pack"
        clips = teacher["video_avatar"]["loop_pack"]["clips"]
        assert len(clips) >= 8
    sample_url = by_id["tutor-chutang"]["video_avatar"]["loop_pack"]["clips"]["idle_breathe"]
    resp = client.get(sample_url)
    assert resp.status_code == 200
    if sample_url.endswith(".mp4"):
        assert resp.headers["content-type"].startswith("video/mp4")
        assert resp.content[4:8] == b"ftyp"
    else:
        assert resp.headers["content-type"].startswith("video/webm")
        assert resp.content[:4] == b"\x1a\x45\xdf\xa3"


def test_builtin_themes_default_merge_and_preserve_user_edits(client, owner_token):
    container = get_container()
    auth = {"Authorization": f"Bearer {owner_token}"}
    expected = {
        "tutor-xuechuan": "xuechuan",
        "tutor-shenyan": "shenyan",
        "tutor-lanyue": "lanyue",
        "tutor-chutang": "chutang",
        "tutor-qingheng": "qingheng",
        "tutor-lanyin": "lanyin",
        "tutor-lingyao": "lingyao",
        "tutor-xiaxingye": "xiaxingye",
        "tutor-guqingyan": "guqingyan",
        "tutor-tangling": "tangling",
        "tutor-lumian": "lumian",
        "tutor-sufeiyu": "sufeiyu",
        "tutor-panda": "panda",
        "tutor-rabbit": "rabbit",
        "tutor-hero": "hero",
        "tutor-robot": "robot",
        "tutor-luzhixing": "luzhixing",
        "tutor-yuwanci": "yuwanci",
        "tutor-jimingge": "jimingge",
    }

    # Simulate an existing installation where stored built-in recipe JSON lacks "theme"
    # and user has already customized the teacher's name.
    with container.repository.connection() as conn:
        row = conn.execute("SELECT recipe_json FROM character_packs WHERE id = 'tutor-xuechuan'").fetchone()
        legacy_recipe = json.loads(row["recipe_json"])
        legacy_recipe.pop("theme", None)
        legacy_recipe["name"] = "雪川学长"
        conn.execute(
            "UPDATE character_packs SET name = ?, recipe_json = ? WHERE id = 'tutor-xuechuan'",
            (legacy_recipe["name"], json.dumps(legacy_recipe)),
        )

    roster = client.get("/api/v2/characters", headers=auth).json()
    by_id = {entry["id"]: entry for entry in roster}
    for char_id, theme_id in expected.items():
        assert by_id[char_id]["theme"] == theme_id
    # User's edited name was preserved while missing theme was merged from defaults.
    assert by_id["tutor-xuechuan"]["name"] == "雪川学长"

    # Explicit theme edit persists and is not overwritten by subsequent unrelated edits.
    updated = client.put(
        "/api/v2/characters/tutor-xuechuan",
        headers=auth,
        json={
            "name": "雪川学长",
            "relationship": by_id["tutor-xuechuan"]["persona"]["relationship"],
            "traits": by_id["tutor-xuechuan"]["persona"]["traits"],
            "catchphrases": by_id["tutor-xuechuan"]["persona"]["catchphrases"],
            "address_user_as": by_id["tutor-xuechuan"]["persona"]["address_user_as"],
            "default_style_id": "guided",
            "theme": "neutral",
        },
    )
    assert updated.status_code == 200
    assert updated.json()["theme"] == "neutral"

    # Subsequent edit without theme keeps user's chosen theme.
    updated2 = client.put(
        "/api/v2/characters/tutor-xuechuan",
        headers=auth,
        json={
            "name": "雪川",
            "relationship": by_id["tutor-xuechuan"]["persona"]["relationship"],
            "traits": by_id["tutor-xuechuan"]["persona"]["traits"],
            "catchphrases": by_id["tutor-xuechuan"]["persona"]["catchphrases"],
            "address_user_as": by_id["tutor-xuechuan"]["persona"]["address_user_as"],
            "default_style_id": "guided",
        },
    )
    assert updated2.status_code == 200
    assert updated2.json()["theme"] == "neutral"


def test_extended_catalog_manifest_import_stills_and_rejects_unknown_slots(client, owner_token):
    auth = {"Authorization": f"Bearer {owner_token}"}
    catalog = json.loads((APP_ROOT / "libs" / "schemas" / "tutor_media_catalog.json").read_text(encoding="utf-8"))
    all_clips = [entry["id"] for entry in catalog["clips"]]
    all_stills = list(catalog["stills"])
    assert len(all_clips) >= 27
    assert len(all_stills) == 7

    # Archive with all catalog clips (>32 files), all 7 stills, canvas, clip_meta, and media metadata.
    entries: dict[str, bytes] = {"anchor.png": _make_png_bytes()}
    clips_map: dict[str, str] = {}
    for slot in all_clips:
        rel = f"clips/{slot}.webm"
        clips_map[slot] = rel
        entries[rel] = _MINIMAL_WEBM
    stills_map: dict[str, str] = {}
    for still in all_stills:
        rel = f"stills/{still}.png"
        stills_map[still] = rel
        entries[rel] = _make_png_bytes()

    manifest = {
        "schema_version": 1,
        "name": "Full Catalog Tutor",
        "aspect_ratio": "9:16",
        "crossfade_ms": 180,
        "canvas": {"width": 576, "height": 1024, "fps": 24},
        "anchor": "anchor.png",
        "clips": clips_map,
        "clip_meta": {"greet_wave": {"settle_ms": 3200}, "react_praise": {"settle_ms": 2100}},
        "stills": stills_map,
        "media": {"generator": "MiniMax H3 + OpenAI Images 2.6", "ai_generated": True},
        "license": {"author": "Tester", "terms": "Local personal use", "allow_redistribution": False},
    }
    entries["manifest.json"] = json.dumps(manifest).encode("utf-8")
    archive = _make_tutorpack(entries)

    imported = client.post(
        "/api/v2/characters/import",
        headers={**auth, "X-Filename": "full-catalog.tutorpack"},
        content=archive,
    )
    assert imported.status_code == 201, imported.json()
    char = imported.json()
    lp = char["video_avatar"]["loop_pack"]
    assert set(lp["clips"].keys()) == set(all_clips)
    assert set(lp["stills"].keys()) == set(all_stills)
    assert lp["canvas"] == {"width": 576, "height": 1024, "fps": 24}
    assert lp["clip_meta"]["greet_wave"]["settle_ms"] == 3200
    assert lp["media"]["ai_generated"] is True

    still_res = client.get(lp["stills"]["cheerful"], headers=auth)
    assert still_res.status_code == 200
    assert still_res.headers["content-type"] == "image/webp"

    # Unknown clip slot outside catalog is rejected (I17).
    bad_clip_manifest = {
        "schema_version": 1,
        "name": "Bad Clip",
        "anchor": "anchor.png",
        "clips": {"not_in_catalog": "clips/not_in_catalog.webm"},
    }
    bad_clip_archive = _make_tutorpack({
        "manifest.json": json.dumps(bad_clip_manifest).encode("utf-8"),
        "anchor.png": _make_png_bytes(),
        "clips/not_in_catalog.webm": _MINIMAL_WEBM,
    })
    assert client.post(
        "/api/v2/characters/import",
        headers={**auth, "X-Filename": "bad-clip.tutorpack"},
        content=bad_clip_archive,
    ).status_code == 400

    # Unknown still slot outside catalog is rejected.
    bad_still_manifest = {
        "schema_version": 1,
        "name": "Bad Still",
        "anchor": "anchor.png",
        "stills": {"angry_rage": "stills/angry_rage.png"},
    }
    bad_still_archive = _make_tutorpack({
        "manifest.json": json.dumps(bad_still_manifest).encode("utf-8"),
        "anchor.png": _make_png_bytes(),
        "stills/angry_rage.png": _make_png_bytes(),
    })
    assert client.post(
        "/api/v2/characters/import",
        headers={**auth, "X-Filename": "bad-still.tutorpack"},
        content=bad_still_archive,
    ).status_code == 400


def test_builtin_pack_discovery_from_data_dir(client, owner_token):
    container = get_container()
    auth = {"Authorization": f"Bearer {owner_token}"}

    # Verify data-dir built-in pack discovery (split-pack support §7.3).
    override_dir = container.settings.storage_root / "avatar_packs" / "tutor-chutang"
    (override_dir / "clips").mkdir(parents=True, exist_ok=True)
    (override_dir / "stills").mkdir(parents=True, exist_ok=True)
    (override_dir / "clips" / "idle_breathe.webm").write_bytes(_MINIMAL_WEBM)
    (override_dir / "clips" / "speak_calm.webm").write_bytes(_MINIMAL_WEBM)
    (override_dir / "clips" / "greet_wave.webm").write_bytes(_MINIMAL_WEBM)
    (override_dir / "stills" / "cheerful.webp").write_bytes(_make_png_bytes())
    (override_dir / "manifest.json").write_text(
        json.dumps({
            "schema_version": 1,
            "name": "初棠",
            "anchor": "anchor.webp",
            "clips": {
                "idle_breathe": "clips/idle_breathe.webm",
                "speak_calm": "clips/speak_calm.webm",
                "greet_wave": "clips/greet_wave.webm",
            },
            "clip_meta": {"greet_wave": {"settle_ms": 2400}},
            "stills": {"cheerful": "stills/cheerful.webp"},
        }),
        encoding="utf-8",
    )

    roster = client.get("/api/v2/characters", headers=auth).json()
    chutang = next(c for c in roster if c["id"] == "tutor-chutang")
    lp = chutang["video_avatar"]["loop_pack"]
    assert "greet_wave" in lp["clips"]
    assert lp["clips"]["greet_wave"].startswith("/api/v2/characters/tutor-chutang/assets/")
    assert lp["clip_meta"]["greet_wave"]["settle_ms"] == 2400
    assert "cheerful" in lp["stills"]
    asset_resp = client.get(lp["clips"]["greet_wave"], headers=auth)
    assert asset_resp.status_code == 200
    assert asset_resp.content == _MINIMAL_WEBM


def test_living_portrait_stands_in_until_the_clips_are_installed(isolated_settings, monkeypatch, tmp_path):
    """The download leaves the clips out; a tutor must still move, and clips win once they are there."""
    root = tmp_path / "download"
    shutil.copytree(APP_ROOT / "content" / "characters", root / "content" / "characters")
    source = APP_ROOT / "assets" / "avatars" / "packs" / "tutor-xuechuan"
    pack = root / "assets" / "avatars" / "packs" / "tutor-xuechuan"
    shutil.copytree(source, pack, ignore=shutil.ignore_patterns("clips", "mouth_atlas.webp"))
    monkeypatch.setattr(type(isolated_settings), "repo_root", property(lambda _: root))

    catalog = TutorCatalog(SQLiteRepository(isolated_settings))
    catalog.seed()

    def tutor():
        return next(character for character in catalog.list_characters() if character.id == "tutor-xuechuan")

    video = tutor().video_avatar
    assert video.preferred_tier == "puppet"
    assert video.puppet.manifest_url == "/static/avatars/packs/tutor-xuechuan/portrait.json"
    assert not video.loop_pack.clips

    (pack / "portrait.json").unlink()
    assert tutor().video_avatar.puppet.manifest_url == "/static/avatars/packs/tutor-xuechuan/rig25d/puppet.json"

    shutil.copytree(source / "clips", pack / "clips")
    assert tutor().video_avatar.preferred_tier == "loop_pack"


def test_every_illustrated_tutor_can_move_without_clips(isolated_settings):
    """Clips are not part of the download, so no built-in tutor may be left with a picture that never moves."""
    catalog = TutorCatalog(SQLiteRepository(isolated_settings))
    catalog.seed()
    packs = APP_ROOT / "assets" / "avatars" / "packs"
    for tutor in catalog.list_characters():
        manifest = tutor.video_avatar.puppet.manifest_url if tutor.video_avatar.puppet else None
        expected = "puppet.json" if (packs / tutor.id / "layers").is_dir() else "portrait.json"
        assert manifest == f"/static/avatars/packs/{tutor.id}/{expected}", tutor.id


def test_builtin_packs_i22a_invariants():
    catalog = json.loads((APP_ROOT / "libs" / "schemas" / "tutor_media_catalog.json").read_text(encoding="utf-8"))
    valid_clips = {entry["id"] for entry in catalog["clips"]}
    valid_stills = set(catalog["stills"])
    limits = catalog["limits"]
    sd_max_clip_bytes = limits["builtin_max_clip_bytes"]
    sd_max_total_bytes = limits["builtin_max_pack_clips_bytes"]
    hd_max_clip_bytes = limits.get("builtin_hd_max_clip_bytes", 4_000_000)
    hd_max_total_bytes = limits.get("builtin_hd_max_pack_clips_bytes", 50_000_000)

    packs_root = APP_ROOT / "assets" / "avatars" / "packs"
    pack_dirs = sorted(packs_root.glob("tutor-*"))
    assert len(pack_dirs) in {6, 12, 16, 17, 18, 19}
    for pack_dir in pack_dirs:
        manifest = json.loads((pack_dir / "manifest.json").read_text(encoding="utf-8-sig"))
        anchor = pack_dir / manifest.get("anchor", "anchor.webp")
        assert anchor.is_file(), f"Missing anchor in {pack_dir.name}"
        canvas = manifest.get("canvas") or {}
        is_hd = isinstance(canvas.get("width"), int) and canvas["width"] >= 720
        max_clip_bytes = hd_max_clip_bytes if is_hd else sd_max_clip_bytes
        max_total_bytes = hd_max_total_bytes if is_hd else sd_max_total_bytes
        total_clip_bytes = 0
        # Clips made with MiniMax H3 may not be passed on. They are named, but they do not come with the app.
        carried = "minimax" not in json.dumps(manifest.get("media") or {}).lower()
        for slot, rel in (manifest.get("clips") or {}).items():
            assert slot in valid_clips, f"Unknown clip slot {slot} in {pack_dir.name}"
            clip_path = pack_dir / rel
            if not carried and not clip_path.is_file():
                continue
            assert clip_path.is_file(), f"Missing clip {rel} in {pack_dir.name}"
            size = clip_path.stat().st_size
            assert size <= max_clip_bytes, f"{pack_dir.name}/{rel} exceeds {max_clip_bytes} bytes ({size})"
            total_clip_bytes += size
        assert total_clip_bytes <= max_total_bytes, f"{pack_dir.name} total clips {total_clip_bytes} > {max_total_bytes}"
        for still_key, rel in (manifest.get("stills") or {}).items():
            assert still_key in valid_stills, f"Unknown still key {still_key} in {pack_dir.name}"
            assert (pack_dir / rel).is_file(), f"Missing still {rel} in {pack_dir.name}"


def test_tutorpack_cli_i17_catalog_validation_and_still_registration(tmp_path):
    tools_dir = str(APP_ROOT / "tools" / "tutorpack")
    if tools_dir not in sys.path:
        sys.path.insert(0, tools_dir)
    import cli as tutorpack_cli
    import media_ops
    import numpy as np

    catalog = json.loads((APP_ROOT / "libs" / "schemas" / "tutor_media_catalog.json").read_text(encoding="utf-8"))
    all_clips = [entry["id"] for entry in catalog["clips"]]
    all_stills = list(catalog["stills"])

    pack_dir = tmp_path / "full-cli-pack"
    (pack_dir / "clips").mkdir(parents=True)
    (pack_dir / "stills").mkdir(parents=True)
    (pack_dir / "anchor.webp").write_bytes(_make_png_bytes(1080, 1920))
    clips_map = {}
    for slot in all_clips:
        rel = f"clips/{slot}.webm"
        (pack_dir / rel).write_bytes(_MINIMAL_WEBM)
        clips_map[slot] = rel
    stills_map = {}
    for still in all_stills:
        rel = f"stills/{still}.webp"
        (pack_dir / rel).write_bytes(_make_png_bytes(1080, 1920))
        stills_map[still] = rel
    (pack_dir / "manifest.json").write_text(
        json.dumps({
            "schema_version": 1,
            "name": "CLI Full",
            "anchor": "anchor.webp",
            "clips": clips_map,
            "stills": stills_map,
        }),
        encoding="utf-8",
    )

    report = tutorpack_cli.validate_directory(pack_dir, check_media=False)
    assert set(report["present_slots"]) == set(all_clips)
    assert set(report["present_stills"]) == set(all_stills)

    # Pack archive with >32 files (up to 96) succeeds.
    archive_out = tmp_path / "full.tutorpack"
    tutorpack_cli.pack_directory(pack_dir, archive_out)
    arc_report = tutorpack_cli.validate_archive(archive_out)
    assert set(arc_report["present_slots"]) == set(all_clips)
    assert set(arc_report["present_stills"]) == set(all_stills)

    # Unknown clip slot outside catalog is rejected by CLI validate (I17).
    (pack_dir / "manifest.json").write_text(
        json.dumps({
            "schema_version": 1,
            "name": "CLI Bad",
            "anchor": "anchor.webp",
            "clips": {"unknown_extra_slot": "clips/idle_breathe.webm"},
        }),
        encoding="utf-8",
    )
    assert tutorpack_cli.main(["validate", str(pack_dir), "--no-media"]) == 1

    # Synthetic phase-correlation registration test: detect a known (+5, -4) px head shift.
    rng = np.random.default_rng(42)
    base = np.zeros((480, 270, 3), dtype=np.float32)
    # Draw structured synthetic features inside head box
    base[100:220, 70:200] = rng.integers(40, 220, size=(120, 130, 3), dtype=np.int32).astype(np.float32)
    shifted = np.roll(np.roll(base, shift=-4, axis=0), shift=5, axis=1)
    dx, dy = media_ops.estimate_head_shift(base, shifted, [0.15, 0.15, 0.85, 0.55])
    assert abs(dx - 5.0) <= 1.0
    assert abs(dy - (-4.0)) <= 1.0


def test_builtin_four_puppet_tutors_discover_puppet_tier_and_layers(client, owner_token):
    auth = {"Authorization": f"Bearer {owner_token}"}
    roster = client.get("/api/v2/characters", headers=auth).json()
    by_id = {entry["id"]: entry for entry in roster}
    puppet_ids = ("tutor-panda", "tutor-rabbit", "tutor-hero", "tutor-robot")
    for char_id in puppet_ids:
        assert char_id in by_id, f"Missing built-in puppet tutor {char_id}"
        teacher = by_id[char_id]
        assert teacher["appearance"]["kind"] == "puppet"
        assert teacher["video_avatar"]["preferred_tier"] == "puppet"
        manifest_url = teacher["video_avatar"]["puppet"]["manifest_url"]
        assert manifest_url == f"/static/avatars/packs/{char_id}/puppet.json"
        res = client.get(manifest_url)
        assert res.status_code == 200
        payload = res.json()
        assert payload["schema_version"] == 1
        assert len(payload["layers"]) >= 10
        assert len(teacher["video_avatar"]["loop_pack"]["stills"]) == 7
        assert teacher["pack_metadata"]["allow_redistribution"] is True


def test_builtin_anime_tutors_expose_and_serve_lipsync_rig_and_atlas(client, owner_token):
    auth = {"Authorization": f"Bearer {owner_token}"}
    roster = client.get("/api/v2/characters", headers=auth).json()
    by_id = {entry["id"]: entry for entry in roster}
    anime_ids = (
        "tutor-chutang",
        "tutor-guqingyan",
        "tutor-jimingge",
        "tutor-lanyin",
        "tutor-lanyue",
        "tutor-lingyao",
        "tutor-lumian",
        "tutor-luzhixing",
        "tutor-qingheng",
        "tutor-shenyan",
        "tutor-sufeiyu",
        "tutor-tangling",
        "tutor-xiaxingye",
        "tutor-xuechuan",
        "tutor-yuwanci",
    )
    for char_id in anime_ids:
        assert char_id in by_id, f"Missing anime tutor {char_id}"
        lp = by_id[char_id]["video_avatar"]["loop_pack"]
        lipsync_url = lp.get("lipsync_url")
        assert lipsync_url == f"/static/avatars/packs/{char_id}/lipsync.json", (char_id, lipsync_url)
        rig_res = client.get(lipsync_url)
        assert rig_res.status_code == 200, char_id
        rig = rig_res.json()
        assert rig["schema_version"] == 1
        assert rig["visemes"] == ["sil", "ih", "aa", "oh", "ou", "ee"]
        assert len(rig["clips"]) == 27
        assert rig["mouth"]["width"] >= 80 and rig["mouth"]["height"] >= 56
        atlas_url = f"/static/avatars/packs/{char_id}/{rig['atlasUrl']}"
        if not (APP_ROOT / "assets/avatars/packs" / char_id / rig["atlasUrl"]).is_file():
            assert char_id in {"tutor-guqingyan", "tutor-lumian", "tutor-sufeiyu", "tutor-tangling"}
            assert by_id[char_id]["video_avatar"]["preferred_tier"] == "puppet"
            continue
        atlas_res = client.get(atlas_url)
        assert atlas_res.status_code == 200, atlas_url
        assert atlas_res.headers["content-type"].startswith("image/webp")
        assert atlas_res.content[:4] == b"RIFF"


def test_data_dir_puppet_and_rig25d_json_assets_served_and_traversal_blocked(client, owner_token):
    container = get_container()
    auth = {"Authorization": f"Bearer {owner_token}"}

    # 1. Mirror a layered puppet pack into storage/avatar_packs -> puppet.json must serve cleanly
    panda_dir = container.settings.storage_root / "avatar_packs" / "tutor-panda"
    (panda_dir / "layers").mkdir(parents=True, exist_ok=True)
    (panda_dir / "anchor.webp").write_bytes(_make_png_bytes())
    (panda_dir / "layers" / "body.webp").write_bytes(_make_png_bytes())
    puppet_doc = {"schema_version": 1, "id": "tutor-panda", "layers": [{"id": "body", "src": "layers/body.webp"}]}
    (panda_dir / "puppet.json").write_text(json.dumps(puppet_doc), encoding="utf-8")
    (panda_dir / "manifest.json").write_text(
        json.dumps({"schema_version": 1, "name": "团团", "anchor": "anchor.webp", "puppet": "puppet.json"}),
        encoding="utf-8",
    )

    # 2. Mirror a 2.5D rig pack into storage/avatar_packs -> rig25d/puppet.json must serve cleanly
    rig_dir = container.settings.storage_root / "avatar_packs" / "tutor-luzhixing" / "rig25d"
    rig_dir.mkdir(parents=True, exist_ok=True)
    rig_doc = {"schema_version": 1, "id": "tutor-luzhixing-rig25d", "layers": []}
    (rig_dir / "puppet.json").write_text(json.dumps(rig_doc), encoding="utf-8")
    (rig_dir.parent / "secret.json").write_text('{"secret": true}', encoding="utf-8")
    (rig_dir.parent / "manifest.json").write_text(
        json.dumps({"schema_version": 1, "name": "陆知行", "anchor": "anchor.webp", "rig25d": "rig25d/puppet.json"}),
        encoding="utf-8",
    )

    puppet_res = client.get("/api/v2/characters/tutor-panda/assets/puppet.json", headers=auth)
    assert puppet_res.status_code == 200
    assert puppet_res.headers["content-type"].startswith("application/json")
    assert puppet_res.json()["id"] == "tutor-panda"

    rig_res = client.get("/api/v2/characters/tutor-luzhixing/assets/rig25d/puppet.json", headers=auth)
    assert rig_res.status_code == 200
    assert rig_res.headers["content-type"].startswith("application/json")
    assert rig_res.json()["id"] == "tutor-luzhixing-rig25d"

    # Non-allowlisted JSON files and traversal attempts MUST remain blocked (404)
    assert client.get("/api/v2/characters/tutor-luzhixing/assets/manifest.json", headers=auth).status_code == 404
    assert client.get("/api/v2/characters/tutor-luzhixing/assets/secret.json", headers=auth).status_code == 404
    assert container.tutors.asset_file("tutor-luzhixing", "../tutor-panda/puppet.json") is None
    assert container.tutors.asset_file("tutor-luzhixing", "rig25d/../manifest.json") is None
    assert container.tutors.asset_file("tutor-luzhixing", "evil/puppet.json") is None






