"""Build the Windows downloads: the app itself, and the optional motion pack.

    python scripts/build_portable.py            the app, about 150 MB
    python scripts/build_portable.py --motion   the tutors' video clips

The app download runs on a PC without Python, Node.js or Git. Which tutor media go in is
decided by scripts/portable_media.py from the licence table, never by hand.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "services" / "api")]

import portable_media  # noqa: E402
from app.version import VERSION  # noqa: E402

PYTHON_VERSION = "3.14.10"
PYTHON_ARCHIVE = f"python-{PYTHON_VERSION}-embed-amd64.zip"
PYTHON_URL = f"https://www.python.org/ftp/python/{PYTHON_VERSION}/{PYTHON_ARCHIVE}"
PYTHON_SHA256 = "90905e64a840557d8c1bc4f5b74db3d7ee85e3ffb217611cac1c7813acea4159"
NPM = "npm@11.21.2"
LOCKS = ("services/api/requirements.lock", "services/api/requirements-local-stt.lock")
FOLDERS = ("services/api/app", "libs/prompts", "libs/schemas", "content", "assets/avatars", "assets/fonts/LICENSES")
FILES = (
    "assets/THIRD_PARTY_NOTICES.md", "scripts/course_backup.py", "COURSE-DATA.ps1", "START-LOCAL-TTS.ps1",
    "services/tts/app.py", "services/tts/requirements.txt", "LICENSE", "NOTICE",
)
WEB_FILES = (
    "index.html", "manifest.webmanifest", "sw.js",
    "icons/icon-192.png", "icons/icon-512.png", "icons/icon-maskable-512.png",
)
STORED = {".mp4", ".webm", ".webp", ".png", ".jpg", ".woff2", ".wav", ".zip"}
APP_FOLDER = "Companion-Space"
APP_NAME = f"Companion-Space-{VERSION}"
APP_ZIP = f"{APP_NAME}-windows-x64.zip"
MOTION_ZIP = f"{APP_NAME}-motion.zip"
START_BAT = "启动 Start.bat"
BACKUP_BAT = "课程备份与恢复 Backup.bat"
README = "使用说明 Read me.txt"
# Keep room for a long user folder in front of the 260 characters Windows Explorer can unpack.
LONGEST_PATH = 150


def run(command: list[str], **options) -> None:
    print("+", " ".join(command[:6]), "..." if len(command) > 6 else "", flush=True)
    subprocess.run(command, check=True, **options)


def fetch_python(cache: Path) -> Path:
    archive = cache / PYTHON_ARCHIVE
    if not archive.is_file() or sha256(archive) != PYTHON_SHA256:
        cache.mkdir(parents=True, exist_ok=True)
        print(f"Downloading {PYTHON_URL}", flush=True)
        with urllib.request.urlopen(PYTHON_URL, timeout=120) as response, archive.open("wb") as file:
            shutil.copyfileobj(response, file)
    if sha256(archive) != PYTHON_SHA256:
        raise SystemExit(f"Checksum mismatch: {PYTHON_ARCHIVE}")
    return archive


def sha256(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def build_web() -> None:
    npx = shutil.which("npx.cmd") or shutil.which("npx")
    if not npx:
        raise SystemExit("Node.js 24 is needed to build the web app.")
    run([npx, "--yes", NPM, "ci"], cwd=ROOT)
    run([npx, "--yes", NPM, "run", "build", "--workspace", "web"], cwd=ROOT)


def install_runtime(app: Path, cache: Path, mirror: str) -> None:
    runtime = app / "runtime"
    with zipfile.ZipFile(fetch_python(cache)) as archive:
        archive.extractall(runtime)
    path_file = next(runtime.glob("python*._pth"))
    library = next(runtime.glob("python3*.zip")).name
    path_file.write_text(
        "\n".join([library, ".", "Lib\\site-packages", "..\\services\\api", "..", "import site", ""]),
        encoding="ascii",
    )
    packages = runtime / "Lib" / "site-packages"
    requirements = [part for lock in LOCKS for part in ("-r", str(ROOT / lock))]
    index = ["--index-url", "https://pypi.tuna.tsinghua.edu.cn/simple"] if mirror == "cn" else []
    series = ".".join(PYTHON_VERSION.split(".")[:2])
    uv = shutil.which("uv")
    if uv:
        run([uv, "pip", "install", "--target", str(packages), "--python-version", series, "--python-platform",
             "x86_64-pc-windows-msvc", "--only-binary", ":all:", "--require-hashes", "--link-mode", "copy",
             *index, *requirements])
    else:
        run([sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "--no-compile", "--target",
             str(packages), "--python-version", series, "--platform", "win_amd64", "--only-binary=:all:",
             "--require-hashes", *index, *requirements])
    trim_packages(packages)


def trim_packages(packages: Path) -> None:
    """Drop what a running app never opens: test suites, type stubs, headers, command line tools."""
    for name in ("bin", "Scripts", "numpy/_core/include", "numpy/_core/lib"):
        shutil.rmtree(packages / name, ignore_errors=True)
    # Libraries for C and C++ programs; the Python module does not load them.
    for file in (packages / "sherpa_onnx" / "lib").glob("sherpa-onnx-c*-api.dll"):
        file.unlink()
    for folder in [path for path in packages.rglob("*") if path.is_dir() and path.name in {"tests", "__pycache__"}]:
        shutil.rmtree(folder, ignore_errors=True)
    for file in packages.rglob("*"):
        if file.is_file() and file.suffix in {".pyi", ".pyx", ".pxd", ".lib", ".h", ".hpp", ".c"}:
            file.unlink()


def precompile(app: Path) -> None:
    """Ship bytecode for the modules a start loads; without it the first start takes three times as long."""
    python = app / "runtime" / "python.exe"
    listing = (
        "import sys, uvicorn.lifespan.on, uvicorn.loops.auto, uvicorn.protocols.http.auto, "
        "uvicorn.protocols.websockets.auto, app.launch, app.main\n"
        "for module in list(sys.modules.values()):\n"
        "    name = getattr(module, '__file__', None) or ''\n"
        "    if name.endswith('.py'): print(name)"
    )
    with tempfile.TemporaryDirectory() as empty:
        environment = {**os.environ, "COMPANION_DATA_DIR": empty, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUTF8": "1"}
        listed = subprocess.run(
            [str(python), "-c", listing], capture_output=True, encoding="utf-8", check=True, env=environment,
        ).stdout
        names = Path(empty) / "modules.txt"
        names.write_text(listed, encoding="utf-8")
        # Unpacking changes file times, so the bytecode must not be checked against them.
        run([str(python), "-m", "compileall", "-q", "--invalidation-mode", "unchecked-hash", "-i", str(names)],
            env={**os.environ, "PYTHONUTF8": "1"})


def copy_files(app: Path) -> portable_media.Selection:
    tracked_content = set(portable_media.tracked_files(ROOT, "content"))
    chosen = portable_media.select(
        portable_media.tracked_files(ROOT, *FOLDERS), portable_media.licence_table(ROOT),
    )
    packed_content = {path for path in chosen.kept if path.startswith("content/")}
    if packed_content != tracked_content:
        missing_content = sorted(tracked_content - packed_content)
        raise SystemExit(f"content/ must be packed in full; missing: {', '.join(missing_content[:10])}")
    waiting = portable_media.uncommitted_files(ROOT, *FOLDERS)
    if waiting:
        print(f"Not packed because git does not track them: {', '.join(waiting[:20])}", flush=True)
    for relative in (*chosen.kept, *FILES):
        target = app / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / relative, target)
    web = ROOT / "apps" / "web" / "dist"
    missing = [name for name in WEB_FILES if not (web / name).is_file()]
    if missing:
        raise SystemExit(f"apps/web/dist is incomplete ({', '.join(missing)}). Build the web app first.")
    shutil.copytree(web, app / "apps" / "web" / "dist")
    return chosen


def write_front_door(home: Path, app: Path, chosen: portable_media.Selection) -> None:
    def batch(name: str, *lines: str) -> None:
        (home / name).write_bytes("\r\n".join(["@echo off", "setlocal", *lines, ""]).encode("ascii"))

    batch(
        START_BAT, "title Companion Space", 'cd /d "%~dp0app"', "runtime\\python.exe -m app.launch %*",
        'set "result=%errorlevel%"', 'if not "%result%"=="0" pause', "exit /b %result%",
    )
    batch(
        BACKUP_BAT, 'cd /d "%~dp0app"',
        'powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0app\\COURSE-DATA.ps1"', "pause",
    )
    template = (ROOT / "scripts" / "portable-readme.txt").read_text(encoding="utf-8")
    # Notepad on older Windows needs the byte-order mark to read Chinese.
    (home / README).write_bytes(template.replace("{version}", VERSION).replace("\n", "\r\n").encode("utf-8-sig"))
    (app / "LEFT-OUT.md").write_text(
        "# Media that are not in this download\n\n"
        "Their terms in `assets/avatars/LICENSES.md` do not allow passing them on. The tutors move\n"
        "as living portraits and puppets instead.\n\n"
        f"{portable_media.describe(chosen.left_out, ROOT)}\n",
        encoding="utf-8",
    )


def write_zip(archive: Path, folder: Path) -> None:
    """Write a zip whose bytes depend only on the files: sorted names, fixed time."""
    if (folder / "data").exists() or (folder / "app" / "data").exists():
        raise SystemExit("data/ must never be packed into the download.")
    partial = archive.with_suffix(".part")
    with zipfile.ZipFile(partial, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as out:
        for path in sorted(folder.rglob("*"), key=lambda entry: entry.as_posix()):
            if path.is_dir():
                continue
            info = zipfile.ZipInfo(path.relative_to(folder.parent).as_posix(), (2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_STORED if path.suffix.lower() in STORED else zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            with path.open("rb") as source, out.open(info, "w", force_zip64=False) as target:
                shutil.copyfileobj(source, target, 1 << 20)
    partial.replace(archive)
    archive.with_name(archive.name + ".sha256").write_text(f"{sha256(archive)}  {archive.name}\n", encoding="ascii")


def report(archive: Path, folder: Path) -> None:
    sizes: dict[str, int] = {}
    longest = ""
    for path in folder.rglob("*"):
        if not path.is_file():
            continue
        relative = path.relative_to(folder)
        parts = relative.parts
        key = "/".join(parts[: 4 if parts[:2] == ("app", "runtime") else 3]) if len(parts) > 3 else "/".join(parts[:2])
        sizes[key] = sizes.get(key, 0) + path.stat().st_size
        longest = max(longest, relative.as_posix(), key=len)
    for name, size in sorted(sizes.items(), key=lambda entry: -entry[1])[:14]:
        print(f"{size / 1e6:8.1f} MB  {name}")
    print(f"{sum(sizes.values()) / 1e6:8.1f} MB  unpacked")
    print(f"{archive.stat().st_size / 1e6:8.1f} MB  {archive}")
    print(f"Longest path: {len(longest)}  {longest}")
    if len(longest) > LONGEST_PATH:
        raise SystemExit(f"A path is longer than {LONGEST_PATH} characters and may not unpack on every PC.")


def build_app(output: Path, *, skip_web: bool, keep: bool, mirror: str) -> Path:
    if sys.platform != "win32":
        raise SystemExit("Build the Windows download on Windows.")
    if not skip_web:
        build_web()
    work = output / ".portable-work"
    shutil.rmtree(work, ignore_errors=True)
    home = work / APP_FOLDER
    app = home / "app"
    app.mkdir(parents=True)
    install_runtime(app, output / ".portable-cache", mirror)
    chosen = copy_files(app)
    precompile(app)
    write_front_door(home, app, chosen)
    archive = output / APP_ZIP
    write_zip(archive, home)
    report(archive, home)
    print(f"Left out for licence reasons: {len(chosen.left_out)} files (list in LEFT-OUT.md)")
    if not keep:
        shutil.rmtree(work, ignore_errors=True)
    return archive


def build_motion(output: Path, *, personal: bool) -> Path | None:
    table = portable_media.licence_table(ROOT)
    wanted = portable_media.motion_files(portable_media.tracked_files(ROOT, "assets/avatars"))
    if not personal:
        chosen = portable_media.select(wanted, table)
        clips = [path for path in chosen.kept if Path(path).suffix in portable_media.CLIPS]
        if not clips:
            print("No motion pack: assets/avatars/LICENSES.md does not allow passing on any clip.")
            print(portable_media.describe(chosen.left_out, ROOT))
            return None
        wanted = portable_media.motion_files(chosen.kept)
    work = output / ".motion-work"
    shutil.rmtree(work, ignore_errors=True)
    folder = work / MOTION_ZIP.removesuffix(".zip")
    sums = []
    for relative in wanted:
        inner = Path("avatar_packs", *Path(relative).parts[3:])
        target = folder / inner
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.link(ROOT / relative, target)
        except OSError:
            shutil.copy2(ROOT / relative, target)
        sums.append(f"{sha256(target)}  {inner.as_posix()}")
    (folder / "SHA256SUMS.txt").write_text("\n".join(sums) + "\n", encoding="utf-8")
    if personal:
        (folder / "PERSONAL-USE-ONLY.txt").write_text(
            "These clips may not be passed on. See assets/avatars/LICENSES.md.\n", encoding="utf-8",
        )
    archive = output / MOTION_ZIP
    write_zip(archive, folder)
    shutil.rmtree(work, ignore_errors=True)
    print(f"{archive.stat().st_size / 1e6:8.1f} MB  {archive}")
    return archive


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--output", type=Path, default=ROOT / "outputs")
    parser.add_argument("--skip-web-build", action="store_true", help="use the existing apps/web/dist")
    parser.add_argument("--keep-staging", action="store_true")
    parser.add_argument("--mirror", choices=("default", "cn"), default="default")
    parser.add_argument("--motion", action="store_true", help="build the motion pack instead of the app")
    parser.add_argument(
        "--personal-use", action="store_true",
        help="put every clip into the motion pack for your own PC; never publish the result",
    )
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    if args.motion:
        archive = build_motion(output, personal=args.personal_use)
    else:
        archive = build_app(output, skip_web=args.skip_web_build, keep=args.keep_staging, mirror=args.mirror)
    if archive:
        print(json.dumps({"file": archive.name, "bytes": archive.stat().st_size, "sha256": sha256(archive)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
