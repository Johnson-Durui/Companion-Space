import json
import re
import subprocess
from pathlib import Path

import pytest

_ASSET_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".webm", ".mp4", ".wav"}
_REGION_RESTRICTED_GENERATORS = ("minimax h3",)


def _parse_license_rows(text: str) -> dict[str, tuple[str, str, str]]:
    rows: dict[str, tuple[str, str, str]] = {}
    for line in text.splitlines():
        m = re.match(r"^\|\s+`([^`]+)`\s+\|\s*(.*?)\s*\|\s*(.*?)\s*\|\s*(.*?)\s*\|$", line)
        if m:
            rows[m.group(1)] = (m.group(2), m.group(3), m.group(4))
    return rows


def test_active_avatar_assets_exclude_retired_vrm_and_have_license_entries() -> None:
    assets = Path(__file__).resolve().parents[3] / "assets" / "avatars"
    notices = (assets / "LICENSES.md").read_text(encoding="utf-8")
    vrm_models = sorted(path for path in assets.rglob("*") if path.suffix.lower() == ".vrm")
    assert vrm_models == [], f"Retired VRM models must not live in active assets/avatars: {vrm_models}"

    rows = _parse_license_rows(notices)
    active_files = {
        path.relative_to(assets).as_posix()
        for path in assets.rglob("*")
        if path.is_file() and path.suffix.lower() in _ASSET_SUFFIXES
    }
    assert active_files, "Expected built-in avatar assets under assets/avatars"
    assert active_files <= rows.keys(), f"Unregistered avatar assets: {sorted(active_files - rows.keys())}"

    for rel in sorted(active_files):
        generator, _source, redist_col = rows[rel]
        assert generator.strip(), f"Missing generator registration for {rel}"
        lowered_gen = generator.lower()
        if any(token in lowered_gen for token in _REGION_RESTRICTED_GENERATORS):
            assert "allow_redistribution: false" in redist_col.lower(), (
                f"Region-restricted generator asset {rel} must not set allow_redistribution to true"
            )

    # Built-in pack manifests using regionally restricted video generators must have allow_redistribution = False.
    for manifest_file in sorted((assets / "packs").glob("tutor-*/manifest.json")):
        manifest = json.loads(manifest_file.read_text(encoding="utf-8-sig"))
        media = manifest.get("media") or {}
        gen_text = " ".join(
            str(media.get(k) or "") for k in ("generator", "video_generator", "image_generator")
        ).lower()
        assert gen_text.strip(), f"{manifest_file} must record media generator info"
        if any(token in gen_text for token in _REGION_RESTRICTED_GENERATORS):
            lic = manifest.get("license") or {}
            assert lic.get("allow_redistribution") is False, (
                f"{manifest_file}: MiniMax H3 pack must have allow_redistribution=false"
            )

    # G-I15: Every built-in puppet pack must be covered in tools/puppet/originality-checklists.md
    # and stay strictly under the 2 MB per-puppet asset budget.
    puppet_packs = sorted((assets / "packs").glob("tutor-*/puppet.json"))
    if puppet_packs:
        checklist_path = Path(__file__).resolve().parents[3] / "tools" / "puppet" / "originality-checklists.md"
        assert checklist_path.is_file(), "Missing tools/puppet/originality-checklists.md for G-I15"
        checklist_text = checklist_path.read_text(encoding="utf-8")
        for puppet_file in puppet_packs:
            pack_dir = puppet_file.parent
            assert pack_dir.name in checklist_text, (
                f"Puppet pack {pack_dir.name} is missing from originality-checklists.md"
            )
            total_bytes = sum(f.stat().st_size for f in pack_dir.rglob("*") if f.is_file())
            assert total_bytes < 2 * 1024 * 1024, (
                f"Puppet pack {pack_dir.name} exceeds 2 MB budget ({total_bytes:,} bytes)"
            )


def test_nothing_made_with_a_generator_that_excludes_countries_is_tracked() -> None:
    """The MiniMax H3 license excludes the EU, the UK, South Korea and the USA, so its results stay out of the repository."""
    root = Path(__file__).resolve().parents[3]
    if not (root / ".git").exists():
        pytest.skip("not a git checkout")
    tracked = subprocess.run(["git", "ls-files", "assets/avatars"], cwd=root, capture_output=True, text=True, check=True).stdout
    without = {"tutor-guqingyan", "tutor-lumian", "tutor-sufeiyu", "tutor-tangling"}
    for path in tracked.splitlines():
        pack = path.split("/")[3] if path.startswith("assets/avatars/packs/") else ""
        assert not (pack in without and ("/clips/" in path or path.endswith("mouth_atlas.webp"))), path
        if path.endswith("-ref-24k.wav"):
            assert Path(path).name.removesuffix("-ref-24k.wav") in {"jimingge", "luzhixing", "yuwanci"}, path
    rows = _parse_license_rows((root / "assets/avatars/LICENSES.md").read_text(encoding="utf-8"))
    assert not [name for name, (generator, *_) in rows.items() if "minimax" in generator.lower()]
