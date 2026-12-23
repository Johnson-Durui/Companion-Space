from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import AliasChoices, Field

APP_ROOT = Path(__file__).resolve().parents[4]

DEV_BROWSER_ORIGINS = (
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:3000",
    "http://127.0.0.1:3000",
)

try:
    from pydantic_settings import BaseSettings, SettingsConfigDict
except ImportError:  # pragma: no cover
    from pydantic import BaseModel

    class BaseSettings(BaseModel):
        pass

    def SettingsConfigDict(**kwargs):
        return kwargs


class Settings(BaseSettings):
    offline_mode: bool = Field(
        default=False,
        validation_alias=AliasChoices("COMPANION_OFFLINE", "offline_mode"),
    )
    sherpa_stt_dir: str = Field(
        default="",
        validation_alias=AliasChoices("COMPANION_SHERPA_STT_DIR", "sherpa_stt_dir"),
    )
    app_env: str = "development"
    app_base_url: str = "http://127.0.0.1:8000"
    api_base_url: str = "http://127.0.0.1:8000"
    allowed_origins: str = ""
    lan_access_enabled: bool = Field(
        default=False,
        validation_alias=AliasChoices("COMPANION_LAN_ACCESS", "lan_access_enabled"),
    )
    lan_host_override: str | None = Field(
        default=None,
        validation_alias=AliasChoices("COMPANION_LAN_HOST", "lan_host_override"),
    )
    local_peers: str = Field(
        default="",
        validation_alias=AliasChoices("COMPANION_LOCAL_PEERS", "local_peers"),
        description="Only for a container whose port is published on this PC alone. See app/core/local_peers.py.",
    )
    server_port: int = Field(
        default=8000,
        ge=1,
        le=65535,
        validation_alias=AliasChoices("COMPANION_PORT", "server_port"),
    )
    tls_enabled: bool = Field(
        default=False,
        validation_alias=AliasChoices("COMPANION_TLS_ENABLED", "tls_enabled"),
    )

    object_storage_path: str = Field(
        default="./storage",
        validation_alias=AliasChoices("COMPANION_DATA_DIR", "OBJECT_STORAGE_PATH", "object_storage_path"),
    )
    sqlite_db_filename: str = "companion.db"
    sqlite_busy_timeout_ms: int = Field(default=5_000, ge=0, le=60_000)
    vault_filename: str = "vault.json"
    embedding_provider: str = "local_hybrid"
    reranker_provider: str = "local"
    retrieval_top_k: int = 4
    embedding_model_name: str | None = None
    reranker_model_name: str | None = None
    allow_ml_fallback: bool = True

    audio_persist_enabled: bool = False
    builtin_neural_tts_enabled: bool = Field(
        default=True,
        validation_alias=AliasChoices("COMPANION_BUILTIN_NEURAL_TTS", "builtin_neural_tts_enabled"),
    )
    local_neural_tts_base_url: str = Field(
        default="http://127.0.0.1:8001",
        validation_alias=AliasChoices("COMPANION_LOCAL_NEURAL_TTS_URL", "local_neural_tts_base_url"),
    )
    sherpa_tts_dir: str = Field(
        default="",
        validation_alias=AliasChoices("COMPANION_SHERPA_TTS_DIR", "sherpa_tts_dir"),
    )
    sherpa_zipvoice_dir: str = Field(
        default="",
        validation_alias=AliasChoices("COMPANION_SHERPA_ZIPVOICE_DIR", "sherpa_zipvoice_dir"),
    )
    sherpa_tts_threads: int = Field(
        default=8,
        ge=1,
        le=16,
        validation_alias=AliasChoices("COMPANION_SHERPA_TTS_THREADS", "sherpa_tts_threads"),
    )
    owner_session_ttl_hours: int = 12
    realtime_ticket_ttl_seconds: int = 90
    max_document_size_bytes: int = 50 * 1024 * 1024
    max_pdf_pages: int = 500
    max_extracted_text_chars: int = 2_000_000
    max_character_pack_size_bytes: int = 200 * 1024 * 1024

    model_config = SettingsConfigDict(
        env_file=APP_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def repo_root(self) -> Path:
        return APP_ROOT

    @property
    def prompt_dir(self) -> Path:
        return self.repo_root / "libs" / "prompts"

    @property
    def schema_dir(self) -> Path:
        return self.repo_root / "libs" / "schemas"

    @property
    def storage_root(self) -> Path:
        return (self.repo_root / self.object_storage_path).resolve()

    @property
    def metadata_db_path(self) -> Path:
        return self.storage_root / self.sqlite_db_filename

    @property
    def vault_path(self) -> Path:
        return self.storage_root / self.vault_filename

    @property
    def spaces_root(self) -> Path:
        return self.storage_root / "spaces"

    @property
    def characters_root(self) -> Path:
        return self.storage_root / "characters"

    @property
    def voice_settings_key(self) -> str:
        return "offline_voice_settings" if self.offline_mode else "voice_settings"

    @property
    def model_cache_dir(self) -> Path:
        return self.storage_root / "model_cache"

    @property
    def cors_origins(self) -> list[str]:
        configured = [
            origin.strip()
            for origin in self.allowed_origins.split(",")
            if origin.strip()
        ]
        origins = configured
        if self.app_env == "development":
            origins.extend(DEV_BROWSER_ORIGINS)
        return list(dict.fromkeys(origin for origin in origins if origin))

    @property
    def websocket_allowed_origins(self) -> set[str]:
        origins = {origin for origin in self.cors_origins if origin}
        for candidate in (self.app_base_url, self.api_base_url):
            parsed = urlsplit(candidate)
            if parsed.scheme and parsed.netloc:
                origins.add(f"{parsed.scheme}://{parsed.netloc}".lower())
        return {origin.lower() for origin in origins}

    @property
    def browser_allowed_origins(self) -> set[str]:
        return {
            origin.lower()
            for origin in self.websocket_allowed_origins
            if urlsplit(origin).scheme in {"http", "https"}
        }

@lru_cache
def get_settings() -> Settings:
    return Settings()
