from __future__ import annotations

import base64
import hashlib
import json
import os
import shutil
from pathlib import Path

import pytest

from app.core.config import Settings
from app.providers.errors import MissingKeyError, provider_error_code
from app.services.provider_registry import ProviderRegistryService
from app.services.repository import SQLiteRepository
from app.services.vault import InvalidVaultPasswordError, VaultDependencyError, VaultLockedError, VaultPayloadError, VaultService

SECRET = "test-credential-never-persisted-in-plain-text"
PASSWORD = "test-password-only"


class IsolatedCredentialStore:
    def __init__(self) -> None:
        self.values: dict[tuple[str, str], str] = {}

    def set_password(self, service: str, account: str, value: str) -> None:
        self.values[service, account] = value

    def get_password(self, service: str, account: str) -> str | None:
        return self.values.get((service, account))

    def delete_password(self, service: str, account: str) -> None:
        del self.values[service, account]


@pytest.fixture
def temp_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Settings:
    monkeypatch.setenv("COMPANION_DATA_DIR", str(tmp_path / "isolated-storage"))
    return Settings()


@pytest.fixture
def credential_store(monkeypatch: pytest.MonkeyPatch) -> IsolatedCredentialStore:
    store = IsolatedCredentialStore()
    monkeypatch.setattr("app.services.vault_keys._keyring_backend", lambda: store)
    return store


def _no_credential_store(monkeypatch: pytest.MonkeyPatch) -> None:
    def unavailable():
        raise RuntimeError("No system credential backend in this test")

    monkeypatch.setattr("app.services.vault_keys._keyring_backend", unavailable)


def _reopen(settings: Settings) -> VaultService:
    return VaultService(settings, SQLiteRepository(settings))


def test_keyring_mode_preserves_credentials_and_browser_token_on_restart(
    temp_config: Settings, credential_store: IsolatedCredentialStore,
) -> None:
    vault = _reopen(temp_config)
    boot = vault.bootstrap()
    assert boot.unlocked and not boot.password_enabled and boot.key_storage == "credential_store"
    vault.put_provider_secret("connection", SECRET)
    owner_token = vault.issue_owner_token()
    cookie = vault.protect_browser_token(owner_token)
    assert owner_token not in cookie
    assert len(credential_store.values) == 1
    assert not (temp_config.storage_root / "key.bin").exists()

    restarted = _reopen(temp_config)
    assert restarted.bootstrap().unlocked
    assert restarted.get_provider_secret("connection") == SECRET
    assert restarted.unprotect_browser_token(cookie) == owner_token
    assert restarted.validate_owner_token(owner_token)
    assert SECRET.encode() not in temp_config.vault_path.read_bytes()


def test_credential_store_unavailable_falls_back_to_an_owner_only_file(
    temp_config: Settings, monkeypatch: pytest.MonkeyPatch,
) -> None:
    _no_credential_store(monkeypatch)
    config = _reopen(temp_config)
    status = config.bootstrap()
    assert status.unlocked and status.key_storage == "key_file" and status.warning == "key_file_fallback"
    key_file = temp_config.storage_root / "key.bin"
    assert len(key_file.read_bytes()) == 32
    if os.name != "nt":
        assert key_file.stat().st_mode & 0o777 == 0o600
    config.put_provider_secret("connection", SECRET)
    assert _reopen(temp_config).bootstrap().unlocked
    for path in temp_config.storage_root.glob("*"):
        if path.is_file():
            assert SECRET.encode() not in path.read_bytes()


@pytest.mark.parametrize("mode", ["unreadable", "mismatched"])
def test_unverified_credential_write_never_creates_a_duplicate_key_file(
    temp_config: Settings, monkeypatch: pytest.MonkeyPatch, mode: str,
) -> None:
    class UnverifiableStore(IsolatedCredentialStore):
        def get_password(self, service: str, account: str) -> str | None:
            real = super().get_password(service, account)
            if real is not None:
                if mode == "unreadable":
                    raise OSError("Cannot read credentials after writing")
                return "an unexpected response"
            return None

    store = UnverifiableStore()
    monkeypatch.setattr("app.services.vault_keys._keyring_backend", lambda: store)
    vault = _reopen(temp_config)
    with pytest.raises(VaultDependencyError, match="Cannot verify|Could not confirm"):
        vault.bootstrap()
    assert len(store.values) == 1
    assert not (temp_config.storage_root / "key.bin").exists()
    assert not temp_config.vault_path.exists()


@pytest.mark.parametrize("storage", ["credential_store", "key_file"])
def test_enabling_password_retires_external_key_and_disabling_restores_zero_password(
    temp_config: Settings, credential_store: IsolatedCredentialStore,
    monkeypatch: pytest.MonkeyPatch, storage: str,
) -> None:
    if storage == "key_file":
        _no_credential_store(monkeypatch)
    vault = _reopen(temp_config)
    assert vault.bootstrap().key_storage == storage
    vault.put_provider_secret("connection", SECRET)
    owner_token = vault.issue_owner_token()
    vault.set_password(PASSWORD)
    assert not vault.validate_owner_token(owner_token)
    assert credential_store.values == {}
    assert not (temp_config.storage_root / "key.bin").exists()
    assert SECRET.encode() not in temp_config.vault_path.read_bytes()

    restarted = _reopen(temp_config)
    boot = restarted.bootstrap()
    assert boot.password_enabled and not boot.unlocked
    with pytest.raises(VaultLockedError):
        restarted.get_provider_secret("connection")
    with pytest.raises(InvalidVaultPasswordError):
        restarted.unlock("wrong-password")
    restarted.unlock(PASSWORD)
    assert restarted.get_provider_secret("connection") == SECRET
    with pytest.raises(InvalidVaultPasswordError):
        restarted.set_password(None, "wrong-password")
    restarted.set_password(None, PASSWORD)
    assert restarted.status().key_storage == storage

    reopened = _reopen(temp_config)
    assert reopened.bootstrap().unlocked
    assert reopened.get_provider_secret("connection") == SECRET


def _settings_in(folder: Path, monkeypatch: pytest.MonkeyPatch) -> Settings:
    monkeypatch.setenv("COMPANION_DATA_DIR", str(folder))
    return Settings()


def test_a_moved_app_folder_keeps_its_saved_keys(
    tmp_path: Path, credential_store: IsolatedCredentialStore, monkeypatch: pytest.MonkeyPatch,
) -> None:
    old, new = tmp_path / "Companion-Space-2.0.0" / "data", tmp_path / "elsewhere" / "renamed" / "data"
    vault = _reopen(_settings_in(old, monkeypatch))
    vault.bootstrap()
    vault.put_provider_secret("connection", SECRET)
    new.parent.mkdir(parents=True)
    shutil.copytree(old, new)

    moved = _reopen(_settings_in(new, monkeypatch))
    assert moved.bootstrap().unlocked
    assert moved.get_provider_secret("connection") == SECRET


def _as_version_1_0(settings: Settings, store: IsolatedCredentialStore) -> None:
    """Up to 1.0 the credential was named after the full path of the key file."""
    document = json.loads(settings.vault_path.read_text(encoding="utf-8"))
    path = os.path.normcase(str(settings.storage_root / "key.bin"))
    store.values = {
        (service, hashlib.sha256(path.encode("utf-8")).hexdigest()): value
        for (service, _), value in store.values.items()
    }
    del document["key_id"]
    settings.vault_path.write_text(json.dumps(document), encoding="utf-8")


@pytest.mark.parametrize("place", ["same", "neighbour"])
def test_keys_saved_by_version_1_0_are_found_and_get_a_name_of_their_own(
    tmp_path: Path, credential_store: IsolatedCredentialStore, monkeypatch: pytest.MonkeyPatch, place: str,
) -> None:
    first = _settings_in(tmp_path / "Companion-Space-1.0.0-windows-x64" / "data", monkeypatch)
    vault = _reopen(first)
    vault.bootstrap()
    vault.put_provider_secret("connection", SECRET)
    _as_version_1_0(first, credential_store)
    settings = first
    if place == "neighbour":
        folder = tmp_path / "Companion-Space-2.0.0" / "data"
        folder.parent.mkdir()
        shutil.copytree(first.storage_root, folder)
        settings = _settings_in(folder, monkeypatch)

    upgraded = _reopen(settings)
    assert upgraded.bootstrap().unlocked
    assert upgraded.get_provider_secret("connection") == SECRET
    assert json.loads(settings.vault_path.read_text(encoding="utf-8"))["key_id"]
    if place == "neighbour":
        # The old copy of the app can still open its own data.
        assert len(credential_store.values) == 2
    else:
        upgraded.set_password(PASSWORD)
        assert credential_store.values == {}


@pytest.mark.parametrize("damage", ["key gone", "file damaged", "only the backup left"])
def test_a_vault_that_cannot_be_opened_never_locks_the_courses_away(
    temp_config: Settings, credential_store: IsolatedCredentialStore, damage: str,
) -> None:
    vault = _reopen(temp_config)
    vault.bootstrap()
    vault.put_provider_secret("connection", SECRET)
    vault.put_provider_secret("other", SECRET)
    if damage == "key gone":
        credential_store.values.clear()
    elif damage == "file damaged":
        temp_config.vault_path.write_bytes(b"{not json")
    else:
        temp_config.vault_path.unlink()

    reopened = _reopen(temp_config)
    status = reopened.bootstrap()
    assert status.unlocked
    reopened.issue_owner_token()
    kept = list(temp_config.storage_root.glob("vault.unreadable-*"))
    if damage == "only the backup left":
        assert reopened.get_provider_secret("connection") == SECRET and not kept
        return
    assert len(kept) == 2 and reopened.provider_secret_ids() == set()
    reopened.put_provider_secret("connection", "entered again")
    assert _reopen(temp_config).bootstrap().unlocked
    assert reopened.provider_secret_ids() == {"connection"}


def test_a_credential_store_that_does_not_answer_is_not_taken_for_a_lost_key(
    temp_config: Settings, credential_store: IsolatedCredentialStore, monkeypatch: pytest.MonkeyPatch,
) -> None:
    vault = _reopen(temp_config)
    vault.bootstrap()
    vault.put_provider_secret("connection", SECRET)
    _no_credential_store(monkeypatch)
    with pytest.raises(VaultDependencyError):
        _reopen(temp_config).bootstrap()
    monkeypatch.setattr("app.services.vault_keys._keyring_backend", lambda: credential_store)
    back = _reopen(temp_config)
    assert back.bootstrap().unlocked and back.get_provider_secret("connection") == SECRET


def test_a_connection_says_that_its_key_has_to_be_entered_again(
    temp_config: Settings, credential_store: IsolatedCredentialStore,
) -> None:
    repository = SQLiteRepository(temp_config)
    vault = VaultService(temp_config, repository)
    vault.bootstrap()
    created = ProviderRegistryService(repository, vault).save_connection(preset_id="deepseek", api_key=SECRET)
    credential_store.values.clear()

    vault = _reopen(temp_config)
    vault.bootstrap()
    providers = ProviderRegistryService(repository, vault)
    assert [row["key_missing"] for row in providers.list_connections()] == [True]
    with pytest.raises(MissingKeyError) as raised:
        providers.resolve_role("live")
    assert provider_error_code(raised.value) == "provider_key_missing"

    providers.update_connection(created["id"], api_key="entered again")
    assert [row["key_missing"] for row in providers.list_connections()] == [False]
    assert providers.resolve_role("live").connection.id == created["id"]


def _write_legacy(settings: Settings, vault: VaultService) -> bytes:
    old_key, salt = vault._derive_key(PASSWORD)
    document = vault._encrypt_payload(
        old_key, {"sentinel": "companion-space", "provider_secrets": {"connection": SECRET}},
    )
    document["salt"] = vault._b64(salt)
    contents = json.dumps(document).encode()
    settings.vault_path.write_bytes(contents)
    return contents


@pytest.mark.parametrize("skip", [False, True])
def test_legacy_migration_keeps_a_backup_and_can_be_skipped_explicitly(
    temp_config: Settings, credential_store: IsolatedCredentialStore, skip: bool,
) -> None:
    vault = _reopen(temp_config)
    legacy = _write_legacy(temp_config, vault)
    status = vault.bootstrap()
    assert status.key_storage == "legacy" and not status.unlocked
    with pytest.raises(InvalidVaultPasswordError):
        vault.unlock("wrong-password")
    assert temp_config.vault_path.read_bytes() == legacy
    if skip:
        vault.skip_migration()
    else:
        vault.unlock(PASSWORD)
    assert temp_config.vault_path.with_suffix(".json.bak").read_bytes() == legacy
    restarted = _reopen(temp_config)
    assert restarted.bootstrap().unlocked
    assert restarted.get_provider_secret("connection") == (None if skip else SECRET)


def test_interrupted_atomic_replace_cannot_destroy_credentials(
    temp_config: Settings, credential_store: IsolatedCredentialStore, monkeypatch: pytest.MonkeyPatch,
) -> None:
    vault = _reopen(temp_config)
    vault.bootstrap()
    vault.put_provider_secret("connection", SECRET)
    original = temp_config.vault_path.read_bytes()
    real_replace = os.replace

    def interrupted_replace(source, target, *args, **kwargs):
        if Path(target) == temp_config.vault_path:
            raise OSError("interrupted")
        return real_replace(source, target, *args, **kwargs)

    monkeypatch.setattr("app.services.vault_keys.os.replace", interrupted_replace)
    with pytest.raises(VaultPayloadError, match="existing data was preserved"):
        vault.put_provider_secret("connection", "replacement")
    assert temp_config.vault_path.read_bytes() == original
    assert temp_config.vault_path.with_suffix(".json.bak").read_bytes() == original
    with pytest.raises(VaultPayloadError):
        vault.set_password(PASSWORD)
    assert len(credential_store.values) == 1
    restarted = _reopen(temp_config)
    assert restarted.bootstrap().unlocked
    assert restarted.get_provider_secret("connection") == SECRET


@pytest.mark.skipif(os.name != "nt", reason="only Windows locks a file that another program reads")
def test_a_file_held_by_another_program_for_a_moment_is_waited_for(
    temp_config: Settings, credential_store: IsolatedCredentialStore, monkeypatch: pytest.MonkeyPatch,
) -> None:
    vault = _reopen(temp_config)
    vault.bootstrap()
    held = {"replace": 3, "read": 3}
    real_replace, real_read = os.replace, Path.read_text

    def busy(kind: str) -> None:
        if held[kind]:
            held[kind] -= 1
            raise PermissionError(13, "The process cannot access the file because it is being used")

    def replace(source, target, *args, **kwargs):
        busy("replace")
        return real_replace(source, target, *args, **kwargs)

    def read_text(path: Path, *args, **kwargs):
        if path == temp_config.vault_path:
            busy("read")
        return real_read(path, *args, **kwargs)

    monkeypatch.setattr("app.services.vault_keys.os.replace", replace)
    monkeypatch.setattr(Path, "read_text", read_text)
    vault.put_provider_secret("connection", SECRET)
    assert held == {"replace": 0, "read": 0}
    assert _reopen(temp_config).bootstrap().unlocked


def test_failed_password_disable_never_persists_the_wrapped_document_key(
    temp_config: Settings, credential_store: IsolatedCredentialStore, monkeypatch: pytest.MonkeyPatch,
) -> None:
    vault = _reopen(temp_config)
    vault.initialize(PASSWORD)
    vault.put_provider_secret("connection", SECRET)
    original = temp_config.vault_path.read_bytes()
    real_replace = os.replace

    def interrupted(source, target, *args, **kwargs):
        if Path(target) == temp_config.vault_path:
            raise OSError("interrupted")
        return real_replace(source, target, *args, **kwargs)

    monkeypatch.setattr("app.services.vault_keys.os.replace", interrupted)
    with pytest.raises(VaultPayloadError):
        vault.set_password(None, PASSWORD)

    assert temp_config.vault_path.read_bytes() == original
    external_key = base64.b64decode(next(iter(credential_store.values.values())))
    with pytest.raises(VaultPayloadError):
        vault._decrypt_payload(external_key, json.loads(original))
    restarted = _reopen(temp_config)
    assert not restarted.bootstrap().unlocked
    restarted.unlock(PASSWORD)
    assert restarted.get_provider_secret("connection") == SECRET


def test_bootstrap_requires_real_loopback_and_session_cookie_is_bound_to_csrf(
    temp_config: Settings, credential_store: IsolatedCredentialStore,
) -> None:
    from fastapi.testclient import TestClient

    from app.main import create_app

    app = create_app(settings=temp_config)
    loopback = "http://127.0.0.1:8765"
    remote = TestClient(app, client=("192.0.2.30", 49999), base_url=loopback)
    assert remote.post("/api/v2/session/bootstrap", headers={"X-Forwarded-For": "127.0.0.1"}).status_code == 403
    with TestClient(app, client=("127.0.0.1", 49999), base_url=loopback) as local:
        assert local.post("/api/v2/session/bootstrap", headers={"Host": "rebound.example"}).status_code == 403
        assert local.post("/api/v2/session/bootstrap", headers={"Origin": "https://external.example"}).status_code == 403
        assert not temp_config.vault_path.exists()
        boot = local.post("/api/v2/session/bootstrap", headers={"Origin": loopback})
        assert boot.status_code == 200, boot.text
        assert boot.json() == {
            "state": "ready", "password_enabled": False, "key_storage": "credential_store", "warning": None,
        }
        owner_cookie = next(h for h in boot.headers.get_list("set-cookie") if h.startswith("companion_owner_session="))
        assert "httponly" in owner_cookie.lower() and "samesite=strict" in owner_cookie.lower()
        assert local.get("/api/v2/settings/security").status_code == 200
        assert local.put("/api/v2/settings/security/password", json={"password": PASSWORD}).status_code == 403
        headers = {"Origin": "https://external.example", "X-CSRF-Token": local.cookies["companion_csrf"]}
        assert local.put("/api/v2/settings/security/password", json={"password": PASSWORD}, headers=headers).status_code == 403
        headers["Origin"] = loopback
        locked = local.put("/api/v2/settings/security/password", json={"password": PASSWORD}, headers=headers)
        assert locked.status_code == 200 and locked.json()["password_enabled"] is True
