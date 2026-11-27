"""G8 opt-in local camera presence consent storage (G-I6, no age/PIN gates)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.core.errors import CodedValueError

DEFAULT_CAMERA_CONSENT_VERSION = "g8-local-v1"


class CameraConsentState(BaseModel):
    enabled: bool = False
    consented_at: str | None = None
    consent_version: str | None = None
    updated_at: str | None = None
    stores_frames: Literal[False] = False
    uploads_frames: Literal[False] = False
    affects_features_when_off: Literal[False] = False


class CameraConsentUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool
    consented: bool = False
    consent_version: str | None = Field(default=None, min_length=1, max_length=64)
    revoke_consent: bool = False


def get_camera_consent(repository) -> CameraConsentState:
    with repository.connection() as conn:
        row = conn.execute(
            "SELECT enabled, consented_at, consent_version, updated_at FROM camera_consent WHERE id = 1"
        ).fetchone()
    if row is None:
        return CameraConsentState()
    return CameraConsentState(
        enabled=bool(row["enabled"]),
        consented_at=row["consented_at"],
        consent_version=row["consent_version"],
        updated_at=row["updated_at"],
    )


def update_camera_consent(repository, payload: CameraConsentUpdate) -> CameraConsentState:
    now = datetime.now(timezone.utc).isoformat()
    with repository.connection() as conn:
        existing = conn.execute(
            "SELECT enabled, consented_at, consent_version, updated_at FROM camera_consent WHERE id = 1"
        ).fetchone()

        if payload.enabled:
            version = (payload.consent_version or "").strip()
            if not payload.consented or not version:
                raise CodedValueError(
                    "camera_consent_required",
                    "Enabling local camera presence requires explicit opt-in consent and consent_version.",
                    status_code=400,
                )
            consented_at = now
            consent_version: str | None = version
            enabled_int = 1
        else:
            enabled_int = 0
            if payload.revoke_consent:
                consented_at = None
                consent_version = None
            elif existing is not None:
                consented_at = existing["consented_at"]
                consent_version = existing["consent_version"]
            else:
                consented_at = None
                consent_version = None

        conn.execute(
            """INSERT INTO camera_consent (id, enabled, consented_at, consent_version, updated_at)
               VALUES (1, ?, ?, ?, ?)
               ON CONFLICT(id) DO UPDATE SET
                   enabled = excluded.enabled,
                   consented_at = excluded.consented_at,
                   consent_version = excluded.consent_version,
                   updated_at = excluded.updated_at""",
            (enabled_int, consented_at, consent_version, now),
        )
        saved = conn.execute(
            "SELECT enabled, consented_at, consent_version, updated_at FROM camera_consent WHERE id = 1"
        ).fetchone()

    return CameraConsentState(
        enabled=bool(saved["enabled"]),
        consented_at=saved["consented_at"],
        consent_version=saved["consent_version"],
        updated_at=saved["updated_at"],
    )
