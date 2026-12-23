"""What goes into the downloads, and that every version number agrees."""

import json
import re
import sys
from pathlib import Path

import pytest

from app.version import VERSION

ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture(scope="module")
def media():
    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        import portable_media
    finally:
        sys.path.pop(0)
    return portable_media


def test_the_licence_table_decides_and_a_file_without_a_row_stops_the_build(media):
    row = media.LicenceRow
    table = {
        "assets/avatars/packs/tutor-a/idle.webp": row("tool", "Apache-2.0", True),
        "assets/avatars/packs/tutor-a/idle.mp4": row("tool", "Terms", False),
    }
    chosen = media.select([*table, "assets/avatars/packs/tutor-a/manifest.json", "content/tracks/a.json"], table)
    assert chosen.kept == [
        "assets/avatars/packs/tutor-a/idle.webp", "assets/avatars/packs/tutor-a/manifest.json", "content/tracks/a.json",
    ]
    assert chosen.left_out == {"assets/avatars/packs/tutor-a/idle.mp4": "Terms: tool"}
    with pytest.raises(ValueError, match="no row"):
        media.select(["assets/avatars/packs/tutor-a/new.mp4"], table)


def test_no_clip_or_voice_with_restricted_terms_is_selected(media):
    table = media.licence_table()
    paths = [path.relative_to(ROOT).as_posix() for path in (ROOT / "assets" / "avatars").rglob("*") if path.is_file()]
    chosen = media.select(sorted(paths), table)
    for path in chosen.kept:
        row = table.get(path)
        assert row is None or row.redistribute, path
    generators = " ".join(table[path].generator for path in chosen.kept if path in table).lower()
    for restricted in ("minimax", "flow omni", "edge tts"):
        assert restricted not in generators
    # Every tutor must still have a face in the download.
    tutors = {path.split("/")[3] for path in paths if path.startswith("assets/avatars/packs/tutor-")}
    with_pictures = {path.split("/")[3] for path in chosen.kept if path.endswith(".webp") and "/packs/" in path}
    assert tutors <= with_pictures


def test_licence_table_agrees_with_the_puppet_manifests(media):
    table = media.licence_table()
    checked = 0
    for manifest in sorted((ROOT / "assets" / "avatars" / "packs").glob("tutor-*/puppet.json")):
        licence = json.loads((manifest.parent / "manifest.json").read_text(encoding="utf-8-sig"))["license"]
        for layer in manifest.parent.rglob("*.webp"):
            row = table[layer.relative_to(ROOT).as_posix()]
            assert row.redistribute is licence["allow_redistribution"], layer
            checked += 1
    assert checked


def test_every_version_number_agrees():
    lock = json.loads((ROOT / "package-lock.json").read_text(encoding="utf-8"))
    for name in ("apps/web", "packages/board", "packages/api-client"):
        assert json.loads((ROOT / name / "package.json").read_text(encoding="utf-8"))["version"] == VERSION
        assert lock["packages"][name]["version"] == VERSION
    released = re.search(r"^## \[(\d[^\]]*)\]", (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"), re.MULTILINE)
    assert released and released[1] == VERSION


def test_lock_files_pin_what_the_requirements_ask_for():
    for name in ("requirements", "requirements-local-stt"):
        wanted = _pins((ROOT / "services" / "api" / f"{name}.txt").read_text(encoding="utf-8"))
        locked = _pins((ROOT / "services" / "api" / f"{name}.lock").read_text(encoding="utf-8"))
        for package, version in wanted.items():
            assert package in locked, f"{package} is missing in {name}.lock"
            assert version in {"", locked[package]}, f"{package} differs in {name}.lock"


def _pins(text: str) -> dict[str, str]:
    pins = {}
    for line in text.splitlines():
        match = re.match(r"([A-Za-z0-9_.-]+)(?:\[[^\]]*\])?\s*(?:==\s*([^\s;\\]+))?", line)
        if match and not line.startswith(("#", "-", " ")):
            pins[re.sub(r"[-_.]+", "-", match[1]).lower()] = match[2] or ""
    return pins


def test_the_reason_for_the_audit_exception_still_holds():
    """CI ignores one Pillow entry because nothing here calls ImageMath."""
    assert "GHSA-rr9w-vmjp-9cg9" in (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    for source in (ROOT / "services" / "api" / "app").rglob("*.py"):
        assert "ImageMath" not in source.read_text(encoding="utf-8"), source


def test_readme_tables_links_and_release_notes_stay_true():
    sys.path.insert(0, str(ROOT / "evals"))
    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        import build_portable
        import page_lesson
    finally:
        sys.path.pop(0)
        sys.path.pop(0)

    assert build_portable.APP_FOLDER == "Companion-Space"
    assert (ROOT / ".github" / "release-notes.md").is_file()

    lesson_names = sorted(path.stem for path in (ROOT / "evals" / "students").glob("*.json"))
    rows = page_lesson.rows_of(ROOT / "docs" / "lessons", lesson_names)
    assert page_lesson.table(rows, "zh") in (ROOT / "README.md").read_text(encoding="utf-8")
    assert page_lesson.table(rows, "en") in (ROOT / "README.en.md").read_text(encoding="utf-8")

    docs = ("README.md", "README.en.md", "docs/features.md", "docs/features.en.md", "docs/privacy-and-data.md")
    for rel in docs:
        doc_path = ROOT / rel
        text = doc_path.read_text(encoding="utf-8")
        targets = re.findall(r"!?\[[^\]]*\]\(([^)#\s]+)", text) + re.findall(r'src="([^"#\s]+)"', text)
        for target in targets:
            if target.startswith(("http://", "https://", "mailto:")):
                continue
            assert (doc_path.parent / target).exists(), f"{rel} links to missing {target}"
