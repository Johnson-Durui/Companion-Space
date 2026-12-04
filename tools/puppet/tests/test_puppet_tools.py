from __future__ import annotations

import json
import sys
from pathlib import Path

from PIL import Image

TOOLS_PUPPET_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = TOOLS_PUPPET_DIR.parents[1]
if str(TOOLS_PUPPET_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_PUPPET_DIR))

import generate_prompts  # noqa: E402
import validate_puppet  # noqa: E402

PUPPET_IDS = ("tutor-panda", "tutor-rabbit", "tutor-hero", "tutor-robot")
FORBIDDEN_HERO_PREFIX = "\u5965\u7279"


def _resolve_puppet_pack_dir(char_id: str) -> Path:
    installed = REPO_ROOT / "assets" / "avatars" / "packs" / char_id
    if (installed / "puppet.json").is_file():
        return installed
    return TOOLS_PUPPET_DIR / "staged" / "packs" / char_id


def test_all_four_original_puppets_pass_strict_validation_and_size_budget() -> None:
    for char_id in PUPPET_IDS:
        pack_dir = _resolve_puppet_pack_dir(char_id)
        assert pack_dir.is_dir(), f"Missing generated puppet pack for {char_id}: {pack_dir}"
        report = validate_puppet.validate_puppet_dir(pack_dir, strict=True)
        assert report.ok, f"{char_id} failed validation: {report.errors}"
        assert report.total_bytes < validate_puppet.DEFAULT_MAX_PACK_BYTES, (
            f"{char_id} exceeds 2 MB budget: {report.total_bytes:,} bytes"
        )
        assert report.layer_count >= 10
        assert report.still_count == 7


def test_validator_rejects_broken_puppets(tmp_path: Path) -> None:
    def make_rgba(path: Path, size: tuple[int, int] = (512, 896), transparent: bool = True) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        img = Image.new("RGBA", size, (0, 0, 0, 0) if transparent else (120, 140, 160, 255))
        if transparent:
            for x in range(180, 320):
                for y in range(200, 420):
                    img.putpixel((x, y), (90, 170, 150, 255))
        img.save(path, format="WEBP")

    def base_manifest() -> dict:
        return {
            "schema_version": 1,
            "canvas": {"width": 512, "height": 896},
            "layers": [
                {"id": "body", "src": "layers/body.webp", "pivot": [256, 700], "z": 0},
                {"id": "head", "src": "layers/head.webp", "pivot": [256, 450], "parent": "body", "z": 1},
                {"id": "eyes_open", "src": "layers/eyes_open.webp", "pivot": [256, 380], "parent": "head", "z": 2},
                {"id": "eyes_closed", "src": "layers/eyes_closed.webp", "pivot": [256, 380], "parent": "head", "z": 2, "visible": False},
            ],
            "motion": {
                "breathe_hz": 0.25,
                "breathe_amp": 0.012,
                "blink_interval_s": [2.5, 6.0],
                "squash_max": 0.06,
                "bounce_px": 18,
            },
            "actions": {"celebrate": []},
        }

    # 1. Valid minimal pack passes
    valid_dir = tmp_path / "valid"
    for name in ("body", "head", "eyes_open", "eyes_closed"):
        make_rgba(valid_dir / "layers" / f"{name}.webp", transparent=True)
    (valid_dir / "puppet.json").write_text(json.dumps(base_manifest()), encoding="utf-8")
    assert validate_puppet.validate_puppet_dir(valid_dir).ok

    # 2. Opaque non-transparent layer fails
    opaque_dir = tmp_path / "opaque"
    for name in ("body", "head", "eyes_open", "eyes_closed"):
        make_rgba(opaque_dir / "layers" / f"{name}.webp", transparent=(name != "head"))
    (opaque_dir / "puppet.json").write_text(json.dumps(base_manifest()), encoding="utf-8")
    opaque_rep = validate_puppet.validate_puppet_dir(opaque_dir)
    assert not opaque_rep.ok
    assert any("transparency" in e or "alpha channel" in e for e in opaque_rep.errors)

    # 3. Parent hierarchy cycle fails
    cycle_dir = tmp_path / "cycle"
    for name in ("body", "head", "eyes_open", "eyes_closed"):
        make_rgba(cycle_dir / "layers" / f"{name}.webp", transparent=True)
    cyclic = base_manifest()
    cyclic["layers"][0]["parent"] = "head"
    (cycle_dir / "puppet.json").write_text(json.dumps(cyclic), encoding="utf-8")
    cycle_rep = validate_puppet.validate_puppet_dir(cycle_dir)
    assert not cycle_rep.ok
    assert any("Cycle" in e for e in cycle_rep.errors)

    # 4. Out-of-bounds pivot fails
    pivot_dir = tmp_path / "bad_pivot"
    for name in ("body", "head", "eyes_open", "eyes_closed"):
        make_rgba(pivot_dir / "layers" / f"{name}.webp", transparent=True)
    bad_pivot = base_manifest()
    bad_pivot["layers"][1]["pivot"] = [9999, 100]
    (pivot_dir / "puppet.json").write_text(json.dumps(bad_pivot), encoding="utf-8")
    pivot_rep = validate_puppet.validate_puppet_dir(pivot_dir)
    assert not pivot_rep.ok
    assert any("pivot" in e for e in pivot_rep.errors)

    # 5. Size budget violation fails
    budget_rep = validate_puppet.validate_puppet_dir(valid_dir, max_bytes=128)
    assert not budget_rep.ok
    assert any("exceeds budget" in e for e in budget_rep.errors)

    # 6. Forbidden franchise name fails originality check
    bad_name_dir = tmp_path / "bad_name"
    for name in ("body", "head", "eyes_open", "eyes_closed"):
        make_rgba(bad_name_dir / "layers" / f"{name}.webp", transparent=True)
    bad_meta = base_manifest()
    bad_meta["name"] = f"{FORBIDDEN_HERO_PREFIX}Hero"
    (bad_name_dir / "puppet.json").write_text(json.dumps(bad_meta, ensure_ascii=False), encoding="utf-8")
    bad_name_rep = validate_puppet.validate_puppet_dir(bad_name_dir)
    assert not bad_name_rep.ok
    assert any("forbidden franchise token" in e for e in bad_name_rep.errors)


def test_prompt_generator_and_originality_checklists_cover_all_archetypes() -> None:
    bundle = generate_prompts.generate_prompt_bundle("all")
    chars = bundle["characters"]
    assert len(chars) == 4
    archetypes = {entry["spec"]["archetype"] for entry in chars}
    assert archetypes == {"plush", "hero", "robot"}

    md = generate_prompts.render_markdown(bundle)
    assert FORBIDDEN_HERO_PREFIX not in md
    assert "ultraman" not in md.lower()

    checklist = (TOOLS_PUPPET_DIR / "originality-checklists.md").read_text(encoding="utf-8")
    for char_id in PUPPET_IDS:
        assert char_id in checklist
    for trait in ("头部中线鳍", "蛋形眼", "胸口圆形指示灯", "U 形条纹护胸甲", "银底红线配色"):
        assert trait in checklist
    assert FORBIDDEN_HERO_PREFIX not in checklist


def test_psd_builder_writes_valid_multilayer_psd_header_and_layers(tmp_path: Path) -> None:
    import psd_builder  # noqa: E402

    bg = Image.new("RGBA", (64, 64), (210, 225, 245, 255))
    fg = Image.new("RGBA", (32, 32), (0, 0, 0, 0))
    for x in range(8, 24):
        for y in range(8, 24):
            fg.putpixel((x, y), (90, 140, 220, 255))

    psd_file = psd_builder.write_psd(
        tmp_path / "sample.psd",
        64,
        64,
        [
            psd_builder.PsdLayerInput("background", bg, (0, 0)),
            psd_builder.PsdLayerInput("</Layer group>", folder_kind="divider"),
            psd_builder.PsdLayerInput("雪川_face", fg, (16, 16)),
            psd_builder.PsdLayerInput("front_0deg", folder_kind="open_folder"),
        ],
    )
    raw = psd_file.read_bytes()
    assert raw[:4] == b"8BPS"
    assert b"8BIMluni" in raw
    assert b"8BIMlsct" in raw
    assert "雪川_face".encode("utf-16-be") in raw


def test_xuechuan_rig25d_pack_passes_strict_v2_validation() -> None:
    rig_dir = REPO_ROOT / "assets" / "avatars" / "packs" / "tutor-xuechuan" / "rig25d"
    assert (rig_dir / "puppet.json").is_file(), f"Missing Xuechuan 2.5D rig manifest: {rig_dir}"
    report = validate_puppet.validate_puppet_dir(rig_dir, strict=True)
    assert report.ok, f"tutor-xuechuan rig25d failed v2 validation: {report.errors}"
    assert report.total_bytes < validate_puppet.DEFAULT_MAX_PACK_BYTES, (
        f"tutor-xuechuan rig25d exceeds 2 MB budget: {report.total_bytes:,} bytes"
    )
    assert report.layer_count >= 50
    assert report.still_count == 7
