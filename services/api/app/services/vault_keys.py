from __future__ import annotations

import base64
import hashlib
import logging
import os
import re
import subprocess
import time
from collections.abc import Callable, Iterator
from itertools import islice
from pathlib import Path
from tempfile import mkstemp
from typing import Literal

ExternalKeyStorage = Literal["credential_store", "key_file"]
_SERVICE = "Companion Space"
logger = logging.getLogger(__name__)


class KeyStorageError(RuntimeError):
    pass


class KeyMissingError(KeyStorageError):
    """The place where the key belongs was readable, and the key is not there."""


def _keyring_backend():
    import keyring

    return keyring.get_keyring()


def _restrict_key_file(path: Path) -> None:
    if os.name != "nt":
        path.chmod(0o600)
        return
    windows_tools = Path(os.environ["SystemRoot"]) / "System32"
    options = {
        "capture_output": True,
        "timeout": 10,
        "check": True,
        "creationflags": subprocess.CREATE_NO_WINDOW,
    }
    result = subprocess.run([windows_tools / "whoami.exe", "/user", "/fo", "csv", "/nh"], **options)
    sid = re.search(rb'"(S-1-(?:\d+-)*\d+)"', result.stdout)
    if sid is None:
        raise KeyStorageError("Cannot identify the current Windows user")
    subprocess.run(
        [
            windows_tools / "icacls.exe", path,
            "/inheritance:r", "/grant:r", f"*{sid[1].decode('ascii')}:F", "/q",
        ],
        **options,
    )


def patiently[T](action: Callable[[], T], *, tries: int = 8) -> T:
    """Do something with a file that a virus scanner or a backup may be holding for a moment.

    Windows refuses to read or to replace a file while another program has it open. That passes by itself.
    """
    for attempt in range(1, tries):
        try:
            return action()
        except PermissionError:
            if os.name != "nt":
                raise
            time.sleep(0.02 * attempt)
    return action()


def atomic_write(path: Path, contents: bytes, *, private: bool = False) -> None:
    descriptor, name = mkstemp(dir=path.parent, prefix=".companion-", suffix=".tmp")
    temporary = Path(name)
    try:
        with os.fdopen(descriptor, "wb") as file:
            if private:
                _restrict_key_file(temporary)
            file.write(contents)
            file.flush()
            os.fsync(file.fileno())
        patiently(lambda: os.replace(temporary, path))
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


def _account_of(path: Path) -> str:
    """The credential name used before 2.0. It was made from the folder of the app and got lost when that moved."""
    return hashlib.sha256(os.path.normcase(str(path)).encode("utf-8")).hexdigest()


def _former_places(path: Path) -> Iterator[Path]:
    """Where the same vault may have been: here, or in another copy of the app next to this one."""
    yield path
    app = path.parent.parent
    try:
        neighbours = list(islice((other for other in app.parent.iterdir() if other != app), 300))
    except OSError:
        return
    for other in neighbours:
        for data in dict.fromkeys((path.parent.name, "data", "storage")):
            yield other / data / path.name


class VaultKeyStore:
    """Keep the key of a vault outside its file, under a name that is written in the file."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def save(self, key: bytes, key_id: str) -> ExternalKeyStorage:
        encoded = base64.b64encode(key).decode("ascii")
        if self._store_in_credentials(encoded, key_id):
            return "credential_store"
        try:
            atomic_write(self.path, key, private=True)
        except (OSError, subprocess.SubprocessError, KeyError) as exc:
            raise KeyStorageError("Cannot write a protected key file") from exc
        return "key_file"

    def _store_in_credentials(self, encoded: str, account: str) -> bool:
        try:
            backend = _keyring_backend()
            if getattr(backend, "priority", 1) <= 0:
                return False
            previous = backend.get_password(_SERVICE, account)
        except Exception as exc:
            logger.info("System credential store unavailable", extra={"error_type": type(exc).__name__})
            return False

        write_error = None
        try:
            backend.set_password(_SERVICE, account, encoded)
        except Exception as exc:
            write_error = exc

        try:
            stored = backend.get_password(_SERVICE, account)
        except Exception as exc:
            raise KeyStorageError("Cannot verify the system credential write") from exc
        if stored == encoded:
            return True
        if write_error is not None and stored == previous:
            logger.info("System credential store rejected the write", extra={"error_type": type(write_error).__name__})
            return False
        # Creating a file here could leave the same key in two locations;
        # only fallback when the existing credential was proven unchanged.
        raise KeyStorageError("Could not confirm where the encryption key is stored")

    def load(self, storage: ExternalKeyStorage, key_id: str) -> bytes:
        try:
            if storage == "credential_store":
                key = self._from_credentials(key_id)
            else:
                if self.path.is_symlink():
                    raise KeyStorageError("The key file must not be a symbolic link")
                key = self.path.read_bytes()
        except FileNotFoundError as exc:
            raise KeyMissingError("The key file is missing") from exc
        except Exception as exc:
            raise KeyStorageError("The saved encryption key is unavailable") from exc
        if len(key) != 32:
            raise KeyMissingError("The saved encryption key is missing or invalid")
        return key

    def former_keys(self) -> Iterator[bytes]:
        """Yield the keys that were saved under the name of a folder, this one first."""
        try:
            for place in _former_places(self.path):
                key = self._from_credentials(_account_of(place))
                if len(key) == 32:
                    yield key
        except Exception as exc:
            raise KeyStorageError("The saved encryption key is unavailable") from exc

    @staticmethod
    def _from_credentials(account: str) -> bytes:
        encoded = _keyring_backend().get_password(_SERVICE, account)
        return base64.b64decode(encoded, validate=True) if encoded else b""

    def delete(self, storage: ExternalKeyStorage, key_id: str) -> None:
        try:
            if storage == "credential_store":
                backend = _keyring_backend()
                for account in filter(None, (key_id, _account_of(self.path))):
                    if backend.get_password(_SERVICE, account) is not None:
                        backend.delete_password(_SERVICE, account)
            else:
                self.path.unlink(missing_ok=True)
        except Exception as exc:
            raise KeyStorageError("Cannot remove the previous encryption key") from exc
