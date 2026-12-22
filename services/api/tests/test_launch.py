"""The launcher behind the Windows download, start.ps1 and start.sh."""

import hashlib
import json
import socket
import string
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from app import launch
from app.version import APP_ID, VERSION

CLIP = b"\x00\x00\x00\x18ftypmp42" + b"clip" * 64


@pytest.fixture()
def started(monkeypatch, tmp_path):
    """Run the launcher without serving; return what it would have served and opened."""
    calls = {"runs": [], "opened": []}
    for name in ("COMPANION_DATA_DIR", "COMPANION_LAN_ACCESS", "COMPANION_LAN_HOST", "COMPANION_PORT", "APP_ENV",
                 "APP_BASE_URL", "API_BASE_URL", "COMPANION_OFFLINE", "COMPANION_TLS_ENABLED",
                 "COMPANION_BUILTIN_NEURAL_TTS", "HF_HUB_OFFLINE", "TRANSFORMERS_OFFLINE", "OLLAMA_NO_CLOUD"):
        # setenv first, so that monkeypatch also removes what the launcher sets.
        monkeypatch.setenv(name, "")
        monkeypatch.delenv(name)
    monkeypatch.setenv("COMPANION_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("COMPANION_BUILTIN_NEURAL_TTS", "0")
    monkeypatch.setattr("uvicorn.run", lambda app, **options: calls["runs"].append(options))
    monkeypatch.setattr(launch.webbrowser, "open", calls["opened"].append)
    monkeypatch.setattr(launch, "_open_when_ready", lambda *_: None)
    monkeypatch.setattr(launch, "_ui_language", lambda: "en")
    return calls


@pytest.fixture()
def busy_port():
    with socket.create_server(("127.0.0.1", 0)) as listener:
        yield listener.getsockname()[1]


@pytest.fixture()
def answering():
    """A local program that answers /healthz with the given app id."""
    servers = []

    def serve(app_id: str) -> str:
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                body = json.dumps({"ok": True, "app": app_id}).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_):
                pass

        server = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)
        return f"http://127.0.0.1:{server.server_port}"

    yield serve
    for server in servers:
        server.shutdown()
        server.server_close()


def test_a_busy_port_that_was_asked_for_stops_before_any_data_is_touched(started, busy_port, tmp_path, capsys):
    assert launch.main(["--port", str(busy_port), "--no-browser"]) == 1
    assert str(busy_port) in capsys.readouterr().out
    assert not started["runs"]
    assert not (tmp_path / "data").exists()


def test_a_busy_standard_port_moves_to_the_next_free_one(started, busy_port, monkeypatch, capsys):
    monkeypatch.setattr(launch, "DEFAULT_PORT", busy_port)
    assert launch.main(["--no-browser"]) == 0
    [run] = started["runs"]
    assert run["port"] in launch.FALLBACK_PORTS
    assert run["host"] == "127.0.0.1"
    assert str(run["port"]) in capsys.readouterr().out


def test_only_the_phone_mode_listens_beyond_this_computer(started):
    launch.main(["--no-browser"])
    launch.main(["--no-browser", "--mobile"])
    assert [run["host"] for run in started["runs"]] == ["127.0.0.1", "0.0.0.0"]


def test_a_second_start_opens_the_running_copy(started, answering, tmp_path):
    url = answering(APP_ID)
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / launch.RUN_FILE).write_text(json.dumps({"url": url, "pid": 1}))
    assert launch.main([]) == 0
    assert started["opened"] == [url]
    assert not started["runs"]


@pytest.mark.parametrize("saved", ["other-program", "https://example.com", "not json"])
def test_a_stale_note_of_a_running_copy_is_not_trusted(started, answering, tmp_path, saved):
    (tmp_path / "data").mkdir()
    url = answering("another-app") if saved == "other-program" else saved
    text = saved if saved == "not json" else json.dumps({"url": url})
    (tmp_path / "data" / launch.RUN_FILE).write_text(text)
    assert launch.main([]) == 0
    assert not started["opened"]
    assert len(started["runs"]) == 1
    assert not (tmp_path / "data" / launch.RUN_FILE).exists(), "the note must be gone after stopping"


def test_a_folder_that_cannot_be_written_is_explained(started, monkeypatch, tmp_path, capsys):
    (tmp_path / "file").write_text("in the way")
    monkeypatch.setenv("COMPANION_DATA_DIR", str(tmp_path / "file" / "data"))
    assert launch.main(["--no-browser"]) == 1
    assert "study data" in capsys.readouterr().out
    assert not started["runs"]


def test_the_download_keeps_study_data_next_to_the_program_folder(started, monkeypatch, tmp_path, capsys):
    folder = tmp_path / f"Companion-Space-{VERSION}"
    root = folder / "app"
    (root / "runtime").mkdir(parents=True)
    (root / "runtime" / "python.exe").write_bytes(b"")
    older = tmp_path / "Companion-Space-1.0.0" / "data"
    older.mkdir(parents=True)
    (older / "companion.db").write_bytes(b"")
    monkeypatch.setattr(launch, "is_portable", lambda _root=root: True)
    monkeypatch.setattr(launch, "home", lambda _root=root: folder)
    monkeypatch.delenv("COMPANION_DATA_DIR")

    assert launch.home() == folder
    assert launch.main(["--no-browser"]) == 0
    assert launch.os.environ["COMPANION_DATA_DIR"] == str(folder / "data")
    assert launch.os.environ["APP_ENV"] == "production"
    assert (folder / "data").is_dir()
    assert str(older) in capsys.readouterr().out, "study data of the earlier download must be pointed out"


def test_home_is_the_folder_the_student_sees(tmp_path):
    download, source = tmp_path / "Companion-Space-2.0.0" / "app", tmp_path / "checkout"
    (download / "runtime").mkdir(parents=True)
    (download / "runtime" / "python.exe").write_bytes(b"")
    source.mkdir()
    assert launch.home(download) == download.parent
    assert launch.home(source) == source


def _pack(path: Path, files: dict[str, bytes], *, damaged: str = "") -> Path:
    with zipfile.ZipFile(path, "w") as archive:
        sums = []
        for name, content in files.items():
            archive.writestr(f"{path.stem}/{name}", content + (b"x" if name == damaged else b""))
            sums.append(f"{hashlib.sha256(content).hexdigest()}  {name}")
        archive.writestr(f"{path.stem}/SHA256SUMS.txt", "\n".join(sums))
    return path


@pytest.fixture()
def said():
    lines = []

    def say(key, **values):
        lines.append(key)

    return lines, say


def test_a_motion_pack_next_to_the_app_is_adopted_once(tmp_path, said):
    lines, say = said
    folder, data = tmp_path / "Companion-Space-2.0.0", tmp_path / "data"
    folder.mkdir()
    own = data / "avatar_packs" / "tutor-own"
    own.mkdir(parents=True)
    (own / "manifest.json").write_text("mine")
    _pack(tmp_path / "Companion-Space-2.0.0-motion.zip", {
        "avatar_packs/tutor-a/idle.mp4": CLIP,
        "avatar_packs/tutor-a/manifest.json": b"{}",
        "avatar_packs/tutor-own/manifest.json": b"{}",
    })
    assert launch.adopt_motion_packs(folder, data, say) == 2
    assert (data / "avatar_packs" / "tutor-a" / "idle.mp4").read_bytes() == CLIP
    assert (own / "manifest.json").read_text() == "mine", "a pack of the student's own must win"
    assert lines == ["motion_found", "motion_done"]

    assert launch.adopt_motion_packs(folder, data, say) == 0
    assert lines == ["motion_found", "motion_done"], "the second start must not unpack again"
    assert not list((data / "avatar_packs").glob(".motion-*"))


@pytest.mark.parametrize(("files", "damaged"), [
    ({"avatar_packs/tutor-a/idle.mp4": CLIP}, "avatar_packs/tutor-a/idle.mp4"),
    ({"avatar_packs/tutor-a/../../../evil.mp4": CLIP}, ""),
    ({"avatar_packs/tutor-a/run.exe": CLIP}, ""),
    ({"somewhere/idle.mp4": CLIP}, ""),
])
def test_a_damaged_or_foreign_motion_pack_changes_nothing(tmp_path, said, files, damaged):
    lines, say = said
    folder, data = tmp_path / "app", tmp_path / "data"
    folder.mkdir()
    _pack(folder / "Companion-Space-2.0.0-motion.zip", files, damaged=damaged)
    before = {path for path in tmp_path.rglob("*") if path.is_file()}
    assert launch.adopt_motion_packs(folder, data, say) == 0
    assert {path for path in tmp_path.rglob("*") if path.is_file()} == before
    assert lines[-1] == "motion_bad"


def test_launcher_texts_exist_in_both_languages_with_the_same_blanks():
    texts = json.loads((Path(launch.__file__).parent / "i18n" / "launcher.json").read_text(encoding="utf-8"))

    def blanks(line: str) -> set[str]:
        return {name for _, name, _, _ in string.Formatter().parse(line) if name}

    assert texts["zh"].keys() == texts["en"].keys()
    for key in texts["zh"]:
        assert blanks(texts["zh"][key]) == blanks(texts["en"][key]), key
