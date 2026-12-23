import sqlite3
from contextlib import closing
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from zipfile import ZipFile

import pytest


def test_course_backup_restores_original_files_and_progress(client, owner_token, isolated_settings, tmp_path):
    spec = spec_from_file_location("course_backup", Path(__file__).resolve().parents[3] / "scripts/course_backup.py")
    utility = module_from_spec(spec)
    spec.loader.exec_module(utility)
    client.headers.update({"Authorization": f"Bearer {owner_token}"})
    course = client.post("/api/v2/courses", json={"name": "Independent study"}).json()["id"]
    original = b"# Lesson\n\nAn original test passage."
    uploaded = client.post(f"/api/v2/courses/{course}/materials", files=[("files", ("notes.md", original, "text/markdown"))])
    assert uploaded.is_success
    with closing(sqlite3.connect(isolated_settings.metadata_db_path)) as database:
        database.execute("""INSERT INTO review_cards(id, space_id, kind, front, back, state, created_at, updated_at)
                          VALUES ('card', ?, 'flashcard', 'Front', 'Back', 'new', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)""", (course,))
        database.commit()
    picture = isolated_settings.storage_root / "courses" / course / "page-1.webp"
    picture.parent.mkdir(parents=True, exist_ok=True)
    picture.write_bytes(b"the page as it was printed")
    archive, restored = tmp_path / "courses.zip", tmp_path / "restored"
    utility.backup(isolated_settings.storage_root, archive)
    utility.restore(archive, restored)
    with ZipFile(archive) as packed:
        assert not {"vault.json", "key.bin"}.intersection(packed.namelist())
    assert any(file.read_bytes() == original for file in (restored / "spaces").rglob("*") if file.is_file())
    assert (restored / "courses" / course / "page-1.webp").read_bytes() == b"the page as it was printed"
    with closing(sqlite3.connect(restored / "companion.db")) as database:
        assert database.execute("SELECT name FROM study_spaces WHERE id=?", (course,)).fetchone() == ("Independent study",)
        assert database.execute("SELECT front, back FROM review_cards WHERE space_id=?", (course,)).fetchone() == ("Front", "Back")
        assert database.execute("SELECT COUNT(*) FROM owner_sessions").fetchone() == (0,)
    with pytest.raises(ValueError):
        utility.restore(archive, restored)
