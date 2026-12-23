"""Prove that a Windows download works on a PC that has nothing installed.

    python scripts/smoke_portable.py outputs/Companion-Space-2.0.0-windows-x64.zip

The package is unpacked into a folder with Chinese characters and spaces, started with a PATH
that knows neither Python nor Node.js nor Git, checked, stopped, started again without a
network, started on a busy port, and started with the study data of an older version.
Everything happens inside a new temporary folder; only processes started here are stopped.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import http.cookiejar
import json
import locale
import os
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import HTTPCookieProcessor, ProxyHandler, Request, build_opener

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services" / "api"))

from app.repositories.migrations import MIGRATIONS  # noqa: E402
from app.repositories.schema_base import BASE_SCHEMA_SQL  # noqa: E402
from app.repositories.schema_compat import ensure_legacy_schema  # noqa: E402
from app.version import VERSION  # noqa: E402

# Every connection that would leave this PC is written down; with SMOKE_NO_NETWORK it also fails.
NETWORK_GUARD = '''
import os, socket
_log = os.environ.get("SMOKE_NETWORK_LOG")
_local = {"127.0.0.1", "::1", "localhost", "0.0.0.0", "", None}
if _log:
    _connect, _connect_ex, _lookup = socket.socket.connect, socket.socket.connect_ex, socket.getaddrinfo
    def _note(host):
        name = host.decode() if isinstance(host, bytes) else host
        if name in _local or name == socket.gethostname():
            return
        with open(_log, "a", encoding="utf-8") as file:
            file.write(f"{name}\\n")
        if os.environ.get("SMOKE_NO_NETWORK"):
            raise OSError(10051, "network is unreachable")
    def connect(self, address):
        if isinstance(address, tuple): _note(address[0])
        return _connect(self, address)
    def connect_ex(self, address):
        if isinstance(address, tuple): _note(address[0])
        return _connect_ex(self, address)
    def getaddrinfo(host, *args, **kwargs):
        _note(host)
        return _lookup(host, *args, **kwargs)
    socket.socket.connect, socket.socket.connect_ex, socket.getaddrinfo = connect, connect_ex, getaddrinfo
'''


class Failure(Exception):
    pass


def check(condition: object, message: str) -> None:
    if not condition:
        raise Failure(message)
    print(f"  ok  {message}", flush=True)


def decode(raw: bytes) -> str:
    """Read redirected console output: the app and cmd.exe write in the PC's own code page."""
    return raw.decode(locale.getencoding(), "replace")


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


class Browser:
    """Just enough of a browser: cookies and same-origin requests."""

    def __init__(self, base: str) -> None:
        self.base = base
        self.open = build_opener(ProxyHandler({}), HTTPCookieProcessor(http.cookiejar.CookieJar())).open

    def get(self, path: str, *, method: str = "GET") -> bytes:
        request = Request(self.base + path, headers={"Origin": self.base}, method=method)
        try:
            with self.open(request, timeout=30) as response:
                return response.read()
        except HTTPError as error:
            raise Failure(f"{path} answered {error.code}") from None

    def sign_in(self) -> None:
        self.get("/api/v2/session/bootstrap", method="POST")

    def json(self, path: str) -> object:
        return json.loads(self.get(path))


class App:
    def __init__(self, folder: Path, environment: dict[str, str], log: Path) -> None:
        self.folder, self.environment, self.log = folder, environment, log

    def command(self, *arguments: str) -> list[str]:
        starter = next(self.folder.glob("*Start*.bat"))
        return [os.environ["COMSPEC"], "/d", "/c", str(starter), *arguments]

    @contextlib.contextmanager
    def running(self, *arguments: str, **extra: str):
        self.log.write_bytes(b"")
        with self.log.open("ab") as output:
            process = subprocess.Popen(
                self.command("--no-browser", *arguments), cwd=self.folder, stdin=subprocess.DEVNULL,
                stdout=output, stderr=output, env={**self.environment, **extra},
                creationflags=subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW,
            )
            try:
                started = time.monotonic()
                url = self._wait(process, started)
                print(f"  ready after {time.monotonic() - started:.1f} s at {url}", flush=True)
                yield Browser(url)
            finally:
                subprocess.run(
                    ["taskkill.exe", "/PID", str(process.pid), "/T", "/F"],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False,
                )
                process.wait(timeout=30)

    def _wait(self, process: subprocess.Popen, started: float) -> str:
        while time.monotonic() - started < 180:
            text = self.text()
            match = re.search(r"https?://127\.0\.0\.1:\d+", text)
            if process.poll() is not None:
                raise Failure(f"The app stopped with code {process.returncode}:\n{text[-3000:]}")
            if match:
                with contextlib.suppress(URLError, OSError, ValueError, Failure):
                    if Browser(match[0]).json("/healthz")["ok"]:
                        return match[0]
            time.sleep(0.25)
        raise Failure(f"The app was not ready after 180 s:\n{self.text()[-3000:]}")

    def text(self) -> str:
        return decode(self.log.read_bytes())

    def expect_exit(self, code: int, *arguments: str) -> str:
        done = subprocess.run(
            self.command("--no-browser", *arguments), cwd=self.folder, stdin=subprocess.DEVNULL,
            capture_output=True, env=self.environment, timeout=120, check=False,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        text = decode(done.stdout + done.stderr)
        check(done.returncode == code, f"exits with {code} for {' '.join(arguments) or 'a second start'}")
        return text


def visit(browser: Browser, version: str) -> None:
    check(browser.json("/healthz")["version"] == version, f"answers as version {version}")
    for page in ("/", "/welcome", "/page", "/sample-lesson"):
        check(b'<div id="root">' in browser.get(page), f"serves {page}")
    lesson = browser.json("/api/v2/sample-lesson")
    check(len(lesson["events"]) > 20, "opens the sample lesson")
    for slide in {entry["slide_no"] for entry in (lesson.get("slide_deck") or {}).get("slides", [])}:
        check(browser.get(f"/api/v2/sample-lesson/slides/{slide}")[:4] == b"RIFF", f"shows slide {slide}")
    browser.sign_in()
    rewards = browser.json("/api/v2/rewards/state")
    check(isinstance(rewards, dict) and "total_xp" in rewards, "reads /api/v2/rewards/state")
    samples = browser.json("/api/v2/pages/samples")
    check(isinstance(samples, list) and len(samples) >= 3, "lists built-in sample pages for /page")
    tutors = browser.json("/api/v2/characters")
    check(len(tutors) == 19, "lists 19 tutors")
    images = sorted(set(re.findall(r"/static/avatars/[^\"\\]+", json.dumps(tutors))))
    for image in images:
        check_quiet(browser, image)
    check(len(images) >= 19 * 2, f"has all {len(images)} pictures the tutors refer to")


def make_v1_data(folder: Path) -> Path:
    """Create a schema-13 (version 1.0.0) study data folder to prove upgrades when --old-data is omitted."""
    folder.mkdir(parents=True, exist_ok=True)
    db_path = folder / "companion.db"
    stamp = "2026-11-01T08:00:00+00:00"
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        conn.row_factory = sqlite3.Row
        conn.executescript(BASE_SCHEMA_SQL)
        ensure_legacy_schema(conn)
        conn.execute("PRAGMA user_version = 1")
        for migration in MIGRATIONS:
            if migration.target_version <= 13:
                migration.apply(conn)
        conn.execute(
            "INSERT INTO study_spaces(id, name, topic, goal, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
            ("space-v1", "Physics 1.0", "Optics", "Master refraction", stamp, stamp),
        )
        conn.execute(
            """INSERT INTO knowledge_points(
                   id, space_id, name, norm_name, kind, summary, importance, difficulty, ord, created_at, updated_at
               ) VALUES (?, ?, ?, ?, 'concept', ?, 'core', 1, 1, ?, ?)""",
            ("kp-v1", "space-v1", "Refraction", "refraction", "Light bends at a boundary.", stamp, stamp),
        )
        item_json = json.dumps({
            "stem": "What causes refraction?",
            "options": {"A": "change in wave speed", "B": "change in mass"},
            "answer": "A",
            "solution": "Light changes speed across media.",
            "verify": {"status": "verified"},
        })
        conn.execute(
            """INSERT INTO item_bank(
                   id, space_id, kp_id, origin, purpose, type, item_json, verify_status, created_at
               ) VALUES (?, ?, ?, 'generated', 'check', 'choice', ?, 'verified', ?)""",
            ("item-v1", "space-v1", "kp-v1", item_json, stamp),
        )
        conn.execute(
            """INSERT INTO review_cards(
                   id, space_id, kp_id, kind, front, back, item_ref, due_at, state, created_at, updated_at
               ) VALUES (?, ?, ?, 'item', ?, ?, ?, ?, 'active', ?, ?)""",
            (
                "card-v1", "space-v1", "kp-v1", "What causes refraction?",
                "Light changes speed across media.", "item-v1", stamp, stamp, stamp,
            ),
        )
        conn.commit()
    return folder


def check_quiet(browser: Browser, path: str) -> None:
    if not browser.get(path):
        raise Failure(f"{path} is empty")


def smoke(package: Path, work: Path, *, old_data: Path | None, motion: Path | None) -> None:
    print("Package")
    sums = package.with_name(package.name + ".sha256")
    if sums.is_file():
        with package.open("rb") as file:
            digest = hashlib.file_digest(file, "sha256").hexdigest()
        check(sums.read_text(encoding="ascii").split()[0] == digest, "matches its SHA-256 file")
    place = work / "深夜 学习"
    with zipfile.ZipFile(package) as archive:
        check(archive.testzip() is None, "is a sound zip file")
        archive.extractall(place)
    folder = next(place.iterdir())
    check(folder.name == "Companion-Space", "unpacks into Companion-Space without a version")
    check(not (folder / "data").exists() and not (folder / "app" / "data").exists(), "never packs a data folder")
    version = VERSION
    names = sorted(entry.name for entry in folder.iterdir())
    check(len(names) == 4, f"shows four things to the student: {', '.join(names)}")
    (folder / "app/runtime/Lib/site-packages/sitecustomize.py").write_text(NETWORK_GUARD, encoding="utf-8")

    windows = os.environ["SystemRoot"]
    network = work / "network.log"
    profile = work / "profile"
    profile.mkdir()
    environment = {
        "SystemRoot": windows, "windir": windows, "SystemDrive": os.environ["SystemDrive"],
        "COMSPEC": os.environ["COMSPEC"], "PATHEXT": ".COM;.EXE;.BAT;.CMD",
        "PATH": f"{windows}\\System32;{windows}", "TEMP": str(profile), "TMP": str(profile),
        "USERPROFILE": str(profile), "LOCALAPPDATA": str(profile), "APPDATA": str(profile),
        "ProgramFiles": str(profile), "ProgramFiles(x86)": str(profile), "ProgramData": str(profile),
        "SMOKE_NETWORK_LOG": str(network),
    }
    for tool in ("python", "node", "git"):
        check(not shutil.which(tool, path=environment["PATH"]), f"PATH does not know {tool}")
    app = App(folder, environment, work / "server.log")

    print("First start")
    port = free_port()
    with app.running("--port", str(port)) as browser:
        visit(browser, version)
        running = app.expect_exit(1, "--port", str(port))
        check(str(port) in running, "says that the port is taken")
        app.expect_exit(0)
    data = folder / "data"
    check((data / "companion.db").is_file(), "keeps the study data in the data folder")
    check(not network.exists(), "contacts nobody on its own")
    with socket.socket() as probe:
        check(probe.connect_ex(("127.0.0.1", port)) != 0, "is gone after stopping")

    print("Second start, no network, port 8000 taken")
    with contextlib.suppress(OSError), socket.create_server(("127.0.0.1", 8000)):
        with app.running(SMOKE_NO_NETWORK="1") as browser:
            check(not browser.base.endswith(":8000"), "moves to a free port")
            visit(browser, version)

    v1_source = old_data or make_v1_data(work / "v1-data")
    print("Study data of an earlier version")
    shutil.rmtree(data)
    shutil.copytree(v1_source, data)
    with contextlib.closing(sqlite3.connect(data / "companion.db")) as db:
        before = sorted(row[0] for row in db.execute("SELECT name FROM study_spaces"))
        schema = db.execute("PRAGMA user_version").fetchone()[0]
    with app.running("--port", str(free_port())) as browser:
        visit(browser, version)
        courses = browser.json("/api/v2/courses")
        course_names = sorted(course["name"] for course in courses)
        check(set(before) <= set(course_names), f"keeps {len(before)} courses from schema {schema}")
        if schema < 18:
            check((data / f"companion.db.v{schema}.bak").is_file(), f"leaves a safety copy companion.db.v{schema}.bak")
    with app.running("--port", str(free_port())) as browser:
        browser.sign_in()
        check(browser.json("/api/v2/courses"), "starts again with the upgraded data")
        check("total_xp" in browser.json("/api/v2/rewards/state"), "reads rewards state on upgraded data")

    if motion:
        print("Motion pack next to the app")
        os.link(motion, place / motion.name)
        with app.running("--port", str(free_port())) as browser:
            browser.sign_in()
            text = json.dumps(browser.json("/api/v2/characters"))
            clips = set(re.findall(r"/api/v2/characters/[^\"\\]+\.(?:mp4|webm)", text))
            check(clips, f"offers {len(clips)} clips")
            check(browser.get(sorted(clips)[0]), "plays a clip")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("package", type=Path)
    parser.add_argument("--old-data", type=Path, help="data folder of an earlier version (it is copied)")
    parser.add_argument("--motion", type=Path, help="motion pack to put next to the app")
    parser.add_argument("--work", type=Path, help="parent of the temporary folder")
    parser.add_argument("--keep", action="store_true", help="keep the temporary folder")
    args = parser.parse_args()
    if sys.platform != "win32":
        parser.error("the Windows download can only be tried on Windows")
    sys.stdout.reconfigure(errors="replace")
    work = Path(tempfile.mkdtemp(prefix="cs-smoke-", dir=args.work)).resolve()
    try:
        smoke(args.package.resolve(), work, old_data=args.old_data, motion=args.motion)
    except Failure as error:
        print(f"FAILED  {error}")
        return 1
    finally:
        if args.keep:
            print(f"Kept: {work}")
        else:
            shutil.rmtree(work, ignore_errors=True)
    print("The download works.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
