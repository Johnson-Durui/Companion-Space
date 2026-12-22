"""Decide which tutor media may be handed on in a download.

The table in assets/avatars/LICENSES.md is the only authority: a file goes into a public
package when its row says `allow_redistribution: true`. A media file without a row stops
the build, so nothing can slip in unnoticed.
"""

from __future__ import annotations

import argparse
import re
import subprocess
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AVATARS = "assets/avatars/"
TABLE = f"{AVATARS}LICENSES.md"
MEDIA = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".mp4", ".webm", ".wav", ".mp3", ".ogg", ".vrm"}
CLIPS = {".mp4", ".webm"}
# The narration of the sample lesson was spoken by a voice that may not be passed on.
RESTRICTED_FOLDERS = ("content/sample-course/probability-basics/narration/",)
_ROW = re.compile(r"^\|\s+`([^`]+)`\s+\|\s*(.*?)\s*\|\s*(.*?)\s*\|\s*(.*?)\s*\|\s*$")


@dataclass(frozen=True)
class LicenceRow:
    generator: str
    terms: str
    redistribute: bool


@dataclass
class Selection:
    kept: list[str] = field(default_factory=list)
    left_out: dict[str, str] = field(default_factory=dict)


def licence_table(root: Path = ROOT) -> dict[str, LicenceRow]:
    rows = {}
    for line in (root / TABLE).read_text(encoding="utf-8").splitlines():
        match = _ROW.match(line)
        if not match or "allow_redistribution" not in match[4]:
            continue
        terms = re.split(r"\s*[(;]", match[4], maxsplit=1)[0].strip()
        rows[AVATARS + match[1]] = LicenceRow(
            generator=match[2], terms=terms, redistribute="allow_redistribution: true" in match[4],
        )
    return rows


def _git_files(root: Path, options: list[str], folders: tuple[str, ...]) -> list[str]:
    listed = subprocess.run(
        ["git", "-C", str(root), "ls-files", "-z", *options, "--", *folders], capture_output=True, check=True,
    ).stdout.decode("utf-8")
    return sorted(path for path in listed.split("\0") if path and (root / path).is_file())


def tracked_files(root: Path = ROOT, *folders: str) -> list[str]:
    """List files known to git only, so private files lying in the folder never get packed."""
    return _git_files(root, [], folders)


def uncommitted_files(root: Path = ROOT, *folders: str) -> list[str]:
    return _git_files(root, ["--others", "--exclude-standard"], folders)


def select(paths: Iterable[str], table: dict[str, LicenceRow]) -> Selection:
    chosen = Selection()
    for path in paths:
        if path.startswith(RESTRICTED_FOLDERS):
            chosen.left_out[path] = "derived from a voice reference that may not be passed on"
            continue
        if not path.startswith(AVATARS) or Path(path).suffix.lower() not in MEDIA:
            chosen.kept.append(path)
            continue
        row = table.get(path)
        if row is None:
            raise ValueError(f"{path} has no row in {TABLE}")
        if row.redistribute:
            chosen.kept.append(path)
        else:
            chosen.left_out[path] = f"{row.terms}: {row.generator}"
    return chosen


def motion_files(paths: Iterable[str]) -> list[str]:
    """Pick what the optional motion pack adds: clips, mouth shapes and their manifests."""
    files = list(paths)
    packs = {path.split("/")[3] for path in files if path.startswith(f"{AVATARS}packs/") and Path(path).suffix in CLIPS}
    return [
        path for path in files
        if path.startswith(f"{AVATARS}packs/") and path.split("/")[3] in packs
        and (Path(path).suffix in CLIPS or Path(path).name in {"mouth_atlas.webp", "lipsync.json", "manifest.json"})
    ]


def describe(left_out: dict[str, str], root: Path = ROOT) -> str:
    """Group what was left out by reason, for the note inside the package."""
    count: Counter[str] = Counter()
    size: Counter[str] = Counter()
    for path, reason in left_out.items():
        group = re.sub(r"\s*\(.*", "", reason)
        count[group] += 1
        size[group] += (root / path).stat().st_size
    return "\n".join(
        f"- {number} files, {size[group] / 1e6:.1f} MB: {group}" for group, number in sorted(count.items())
    )


def main() -> int:
    argparse.ArgumentParser(description=__doc__.splitlines()[0]).parse_args()
    chosen = select(tracked_files(ROOT, "assets/avatars", "content"), licence_table())
    print(f"May be passed on: {len(chosen.kept)} files")
    print(f"Left out: {len(chosen.left_out)} files\n{describe(chosen.left_out)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
