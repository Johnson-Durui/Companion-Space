"""Start Companion Space on this computer and open it in the browser.

Every way in (the Windows download, start.ps1, start.sh) ends here, so a busy port,
a second start and the phone mode behave the same everywhere.
"""

from __future__ import annotations

import argparse
import contextlib
import ctypes
import hashlib
import json
import locale
import os
import re
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import webbrowser
import zipfile
from collections.abc import Callable, Iterator, Sequence
from pathlib import Path, PurePosixPath
from urllib.error import URLError
from urllib.request import HTTPSHandler, ProxyHandler, build_opener

from app.version import APP_ID, VERSION

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_PORT = 8000
# 8001 belongs to the optional local voice service.
FALLBACK_PORTS = range(8010, 8040)
TTS_PORT = 8001
RUN_FILE = "running.json"
MOTION_NAME = re.compile(r"Companion-Space-[0-9A-Za-z.+-]+-motion")
MOTION_SUFFIXES = {".mp4", ".webm", ".webp", ".json"}
MOTION_LIMIT = 2 * 1024 * 1024 * 1024
_TRUE = {"1", "true", "yes", "on"}
_FALSE = {"0", "false", "no", "off"}

Say = Callable[..., None]


def is_portable(root: Path = ROOT) -> bool:
    return (root / "runtime" / "python.exe").is_file()


def home(root: Path = ROOT) -> Path:
    """The folder the student sees: the download keeps the program itself in a subfolder."""
    return root.parent if root.name == "app" and is_portable(root) else root


def _ui_language() -> str:
    if sys.platform == "win32":
        with contextlib.suppress(AttributeError, OSError):
            # Primary language 0x04 is Chinese.
            return "zh" if ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF == 0x04 else "en"
    name = os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES") or os.environ.get("LANG") or ""
    if not name:
        with contextlib.suppress(ValueError):
            name = locale.getlocale()[0] or ""
    return "zh" if name.lower().startswith(("zh", "chinese")) else "en"


def _speaker(language: str) -> Say:
    texts = json.loads((Path(__file__).parent / "i18n" / "launcher.json").read_text(encoding="utf-8"))[language]

    def say(key: str, **values: object) -> None:
        line = texts[key].format(**values)
        try:
            print(line, flush=True)
        except UnicodeEncodeError:
            encoding = sys.stdout.encoding or "ascii"
            print(line.encode(encoding, "replace").decode(encoding), flush=True)

    return say


def port_is_free(host: str, port: int) -> bool:
    with socket.socket() as listener:
        if sys.platform == "win32":
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            listener.bind((host, port))
            listener.listen(1)
        except OSError:
            return False
    return True


def health(url: str, timeout: float = 1.0) -> dict | None:
    handlers: list = [ProxyHandler({})]
    if url.startswith("https://"):
        # The certificate is the student's own and the address is this computer.
        handlers.append(HTTPSHandler(context=ssl._create_unverified_context()))
    try:
        with build_opener(*handlers).open(f"{url}/healthz", timeout=timeout) as response:
            payload = json.loads(response.read(4096).decode("utf-8"))
    except (URLError, OSError, ValueError):
        return None
    return payload if isinstance(payload, dict) and payload.get("ok") else None


def running_instance(data: Path) -> str | None:
    """Return the address of a copy that already serves this data folder."""
    try:
        saved = json.loads((data / RUN_FILE).read_text(encoding="utf-8"))
        url = str(saved["url"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if not re.fullmatch(r"https?://127\.0\.0\.1:\d{1,5}", url):
        return None
    answer = health(url)
    return url if answer and answer.get("app") == APP_ID else None


@contextlib.contextmanager
def run_file(data: Path, url: str) -> Iterator[None]:
    path = data / RUN_FILE
    path.write_text(json.dumps({"url": url, "pid": os.getpid()}), encoding="utf-8")
    try:
        yield
    finally:
        with contextlib.suppress(OSError, ValueError):
            if json.loads(path.read_text(encoding="utf-8")).get("pid") == os.getpid():
                path.unlink()


def older_data(folder: Path) -> Path | None:
    """Find the study data of an earlier download that was unpacked next to this one."""
    candidates = [
        other / "data"
        for other in folder.parent.glob("Companion-Space-*")
        if other != folder and (other / "data" / "companion.db").is_file()
    ]
    return max(candidates, key=lambda path: (path / "companion.db").stat().st_mtime, default=None)


def _motion_members(archive: zipfile.ZipFile) -> dict[str, zipfile.ZipInfo]:
    members: dict[str, zipfile.ZipInfo] = {}
    total = 0
    for info in archive.infolist():
        if info.is_dir():
            continue
        path = PurePosixPath(info.filename)
        if "avatar_packs" not in path.parts:
            continue
        inner = path.parts[path.parts.index("avatar_packs") + 1:]
        # avatar_packs/<tutor>/<file> or avatar_packs/<tutor>/<folder>/<file>
        if not 2 <= len(inner) <= 3 or any(not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", part) for part in inner):
            raise ValueError("unexpected path")
        if PurePosixPath(inner[-1]).suffix.lower() not in MOTION_SUFFIXES:
            raise ValueError("unexpected file type")
        total += info.file_size
        members["/".join(inner)] = info
    if not members or total > MOTION_LIMIT:
        raise ValueError("unexpected size")
    return members


def _motion_hashes(archive: zipfile.ZipFile) -> dict[str, str]:
    name = next((entry for entry in archive.namelist() if PurePosixPath(entry).name == "SHA256SUMS.txt"), None)
    if name is None:
        raise ValueError("no checksums")
    hashes = {}
    for line in archive.read(name).decode("utf-8").splitlines():
        digest, _, path = line.partition("  ")
        if re.fullmatch(r"[0-9a-f]{64}", digest) and path.startswith("avatar_packs/"):
            hashes[path.removeprefix("avatar_packs/")] = digest
    return hashes


def adopt_motion_packs(folder: Path, data: Path, say: Say) -> int:
    """Unpack a motion pack that lies next to the app into the data folder, once."""
    archives = sorted(
        {
            path.resolve()
            for place in (folder, folder.parent)
            for path in place.glob("Companion-Space-*-motion.zip")
            if path.is_file() and MOTION_NAME.fullmatch(path.stem)
        }
    )
    target = data / "avatar_packs"
    added = 0
    for source in archives:
        marker = target / f".{source.stem}.json"
        size = source.stat().st_size
        with contextlib.suppress(OSError, ValueError):
            if json.loads(marker.read_text(encoding="utf-8")).get("bytes") == size:
                continue
        say("motion_found", name=source.name)
        staging = None
        try:
            with zipfile.ZipFile(source) as archive:
                members = _motion_members(archive)
                hashes = _motion_hashes(archive)
                if members.keys() != hashes.keys():
                    raise ValueError("checksums do not match the files")
                target.mkdir(parents=True, exist_ok=True)
                needed = sum(info.file_size for info in members.values())
                if shutil.disk_usage(target).free < needed + 200 * 1024 * 1024:
                    say("motion_space", name=source.name)
                    continue
                staging = Path(tempfile.mkdtemp(prefix=".motion-", dir=target))
                for relative, info in members.items():
                    path = staging / relative
                    path.parent.mkdir(parents=True, exist_ok=True)
                    digest = hashlib.sha256()
                    with archive.open(info) as reader, path.open("wb") as writer:
                        while block := reader.read(1 << 20):
                            digest.update(block)
                            writer.write(block)
                    if digest.hexdigest() != hashes[relative]:
                        raise ValueError("a file is damaged")
            tutors = sorted(entry.name for entry in staging.iterdir() if entry.is_dir())
            for name in tutors:
                # A pack the student put there themselves always wins.
                if not (target / name).exists():
                    (staging / name).replace(target / name)
            marker.write_text(json.dumps({"bytes": size, "tutors": tutors}), encoding="utf-8")
        except (OSError, ValueError, zipfile.BadZipFile, KeyError):
            say("motion_bad", name=source.name)
            continue
        finally:
            if staging is not None:
                shutil.rmtree(staging, ignore_errors=True)
        added += len(tutors)
        say("motion_done", count=len(tutors))
    return added


@contextlib.contextmanager
def local_voice(root: Path, say: Say) -> Iterator[None]:
    """Run the optional GPU voice next to the app when it has been set up on this PC."""
    process = None
    setting = os.environ.get("COMPANION_BUILTIN_NEURAL_TTS", "").lower()
    address = os.environ.get("COMPANION_LOCAL_NEURAL_TTS_URL", "").rstrip("/")
    folder = Path(os.environ.get("COMPANION_TTS_VENV") or root / ".venv-tts")
    python = os.environ.get("COMPANION_TTS_PYTHON") or str(folder / "Scripts" / "python.exe")
    script = root / "START-LOCAL-TTS.ps1"
    if (
        sys.platform == "win32" and setting not in _FALSE and address in {"", f"http://127.0.0.1:{TTS_PORT}"}
        and Path(python).is_file() and script.is_file()
    ):
        if not port_is_free("127.0.0.1", TTS_PORT):
            say("tts_listening")
        elif _has_cuda():
            try:
                process = subprocess.Popen(
                    ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script),
                     "-PythonExe", python, "-CachedOnly"],
                    cwd=root, creationflags=subprocess.CREATE_NO_WINDOW,
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                )
                say("tts_starting")
            except OSError:
                say("tts_failed")
    try:
        yield
    finally:
        if process is not None and process.poll() is None:
            subprocess.run(
                ["taskkill.exe", "/PID", str(process.pid), "/T", "/F"],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False,
            )


def _has_cuda() -> bool:
    tool = shutil.which("nvidia-smi")
    if not tool:
        return False
    try:
        listed = subprocess.run([tool, "-L"], capture_output=True, text=True, timeout=10, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return listed.returncode == 0 and re.search(r"^GPU \d+:", listed.stdout, re.MULTILINE) is not None


def _open_when_ready(url: str, browser: bool, say: Say) -> None:
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        if health(url):
            say("ready", url=url)
            say("keep_open")
            if browser:
                webbrowser.open(url)
            return
        time.sleep(0.25)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="companion-space", description=__doc__.splitlines()[0])
    parser.add_argument("--port", type=int, help=f"use exactly this port (default: {DEFAULT_PORT} or the next free one)")
    parser.add_argument("--no-browser", action="store_true", help="do not open the browser")
    parser.add_argument("--data", type=Path, help="folder for study data")
    parser.add_argument("--mobile", "--lan", action="store_true", help="also listen on the local network for a paired phone")
    parser.add_argument("--lan-host", default="", help="address the phone should use")
    parser.add_argument("--tls-cert", default="")
    parser.add_argument("--tls-key", default="")
    parser.add_argument("--no-local-tts", action="store_true", help="do not start the optional GPU voice")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--offline", action="store_true", help="never contact a cloud service")
    mode.add_argument("--online", action="store_true")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if args.port is not None and not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    say = _speaker(_ui_language())
    portable = is_portable()

    certificate, key = args.tls_cert.strip(), args.tls_key.strip()
    if bool(certificate) != bool(key):
        say("tls_pair")
        return 2
    for path in filter(None, (certificate, key)):
        if not Path(path).is_file():
            say("tls_missing", path=path)
            return 2

    environment = os.environ
    if args.offline or args.online:
        environment["COMPANION_OFFLINE"] = "1" if args.offline else "0"
    if environment.get("COMPANION_OFFLINE", "").lower() in _TRUE:
        environment.update({"HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1", "OLLAMA_NO_CLOUD": "1"})
    if args.no_local_tts:
        environment["COMPANION_BUILTIN_NEURAL_TTS"] = "0"
    if args.data:
        environment["COMPANION_DATA_DIR"] = str(args.data.resolve())
    elif portable and not environment.get("COMPANION_DATA_DIR"):
        environment["COMPANION_DATA_DIR"] = str(home() / "data")
    mobile = args.mobile or environment.get("COMPANION_LAN_ACCESS", "").lower() in _TRUE
    host = "0.0.0.0" if mobile else "127.0.0.1"
    scheme = "https" if certificate else "http"

    # Check the port before anything touches the study data.
    if args.port is not None:
        if not port_is_free(host, args.port):
            say("port_busy", port=args.port)
            return 1
        port = args.port
    else:
        port = 0

    from app.core.config import Settings

    data = Settings().storage_root
    if port == 0:
        already = running_instance(data)
        if already:
            say("already_running", url=already)
            if not args.no_browser:
                webbrowser.open(already)
            return 0
        port = next((entry for entry in (DEFAULT_PORT, *FALLBACK_PORTS) if port_is_free(host, entry)), 0)
        if not port:
            say("no_port")
            return 1
        if port != DEFAULT_PORT:
            say("port_moved", wanted=DEFAULT_PORT, port=port)

    try:
        first_start = not (data / "companion.db").is_file()
        data.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryFile(dir=data):
            pass
    except OSError:
        say("data_locked", path=data)
        return 1

    url = f"{scheme}://127.0.0.1:{port}"
    environment.update({"COMPANION_PORT": str(port), "APP_BASE_URL": url, "API_BASE_URL": url})
    if portable:
        environment["APP_ENV"] = "production"
    if mobile:
        environment["COMPANION_LAN_ACCESS"] = "1"
    if args.lan_host.strip():
        environment["COMPANION_LAN_HOST"] = args.lan_host.strip()
    if certificate:
        environment["COMPANION_TLS_ENABLED"] = "1"

    say("starting", version=VERSION)
    if portable and first_start and (previous := older_data(home())):
        say("old_data", path=previous)
        say("old_data_hint", root=home())
    adopt_motion_packs(home(), data, say)
    if mobile:
        say("mobile", port=port)
    threading.Thread(target=_open_when_ready, args=(url, not args.no_browser, say), daemon=True).start()

    import uvicorn

    with local_voice(ROOT, say), run_file(data, url):
        uvicorn.run(
            "app.main:app", host=host, port=port, proxy_headers=False,
            ssl_certfile=certificate or None, ssl_keyfile=key or None,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
