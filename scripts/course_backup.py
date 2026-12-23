"""Create or restore a portable course snapshot. Only restores to a new data directory."""
from __future__ import annotations

import argparse
from contextlib import closing
import hashlib
import json
import ntpath
import os
from pathlib import Path, PureWindowsPath
import shutil
import sqlite3
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile


DATA_FOLDERS = {"spaces", "courses", "characters", "avatar_packs", "scene_packs"}
DATABASE = "companion.db"
INDEX = "course-backup.json"


def _check_db(db: sqlite3.Connection) -> None:
    if db.execute("PRAGMA integrity_check").fetchone() != ("ok",):
        raise ValueError("The course database did not pass its integrity check.")
    db.execute("SELECT id, name FROM study_spaces LIMIT 0")


def _permitted(name: str) -> bool:
    parts = name.split("/")
    return name == DATABASE or (
        len(parts) > 1 and parts[0] in DATA_FOLDERS and
        all(part not in {"", ".", ".."} and not part.endswith((".", " "))
            and not any(ch in part for ch in '\\:<>"|?*')
            and not (ntpath.isreserved(part) if hasattr(ntpath, "isreserved")
                     else PureWindowsPath(part).is_reserved()) for part in parts)
    )


def _copy_entry(source, destination) -> str:
    digest = hashlib.sha256()
    while chunk := source.read(1024 * 1024):
        destination.write(chunk)
        digest.update(chunk)
    return digest.hexdigest()


def backup(data: Path, archive: Path) -> None:
    data, archive = data.resolve(), archive.resolve()
    if archive.is_relative_to(data) or archive.exists():
        raise ValueError("Choose a new archive outside the course data directory.")
    database = data / DATABASE
    if not database.is_file():
        raise ValueError(f"Missing course database: {database}")
    archive.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=archive.parent) as tmp:
        scratch = Path(tmp)
        snapshot = scratch / DATABASE
        packed = scratch / "snapshot.zip"
        hashes = {}
        # Hold writers while snapshotting both SQLite (including WAL) and original materials.
        with closing(sqlite3.connect(database.as_uri() + "?mode=rw", uri=True, timeout=5)) as lock:
            lock.execute("BEGIN IMMEDIATE")
            with (closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as source,
                  closing(sqlite3.connect(snapshot)) as dest):
                source.backup(dest)
                _check_db(dest)
                for table in ("owner_sessions", "pairing_challenges", "trusted_devices"):
                    if dest.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone():
                        dest.execute(f"DELETE FROM {table}")
                dest.commit()
                dest.execute("PRAGMA journal_mode=DELETE")
                dest.execute("VACUUM")
            entries = [(DATABASE, snapshot)]
            for folder in sorted(DATA_FOLDERS):
                base = data / folder
                if base.is_symlink() or base.is_junction():
                    raise ValueError(f"Linked data directory: {folder}")
                for path in base.rglob("*"):
                    if path.is_symlink() or path.is_junction() or not path.resolve().is_relative_to(base):
                        raise ValueError(f"Linked asset in {folder}")
                    if path.is_file():
                        entries.append((path.relative_to(data).as_posix(), path))
            with ZipFile(packed, "w", compression=ZIP_DEFLATED, compresslevel=3) as out:
                for name, path in entries:
                    if not _permitted(name):
                        raise ValueError(f"Unsupported asset path: {name}")
                    with path.open("rb") as src, out.open(name, "w", force_zip64=True) as dst:
                        hashes[name] = _copy_entry(src, dst)
                out.writestr(INDEX, json.dumps({"version": 1, "sha256": hashes}, ensure_ascii=False))
        os.link(packed, archive)


def restore(archive: Path, target: Path) -> None:
    target = target.resolve()
    if target.exists():
        raise ValueError("Restore needs a new directory. Existing course data was kept.")
    target.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(archive) as source, TemporaryDirectory(dir=target.parent) as tmp:
        stage = Path(tmp) / "data"
        stage.mkdir()
        if source.getinfo(INDEX).file_size > 32 * 1024 * 1024:
            raise ValueError("Unexpected backup index size.")
        index = json.loads(source.read(INDEX))
        files = index["sha256"]
        names = source.namelist()
        if (index.get("version") != 1 or DATABASE not in files or set(names) != {*files, INDEX}
                or len({str(PureWindowsPath(name)).casefold() for name in names}) != len(names)):
            raise ValueError("Invalid backup index.")
        if sum(entry.file_size for entry in source.infolist()) > shutil.disk_usage(stage).free:
            raise ValueError("Insufficient disk space for this backup.")
        for name, expected in files.items():
            if not _permitted(name):
                raise ValueError("Invalid course asset path.")
            path = stage / name
            path.parent.mkdir(exist_ok=True, parents=True)
            with source.open(name) as src, path.open("xb") as dst:
                actual = _copy_entry(src, dst)
            if actual != expected:
                raise ValueError(f"Checksum mismatch: {name}")
        with closing(sqlite3.connect((stage / DATABASE).as_uri() + "?mode=ro", uri=True)) as db:
            _check_db(db)
        stage.rename(target)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    save = actions.add_parser("backup")
    save.add_argument("data", type=Path)
    save.add_argument("archive", type=Path)
    load = actions.add_parser("restore")
    load.add_argument("archive", type=Path)
    load.add_argument("target", type=Path)
    args = parser.parse_args()
    if args.action == "backup":
        backup(args.data, args.archive)
        print(f"Saved: {args.archive}")
    else:
        restore(args.archive, args.target)
        print(f"Restored: {args.target}")
