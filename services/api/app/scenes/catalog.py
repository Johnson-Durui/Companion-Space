"""G9 offline scene pack scanner, validator, media resolver, and usage logger (G-I9)."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from app.core.errors import CodedValueError, ResourceNotFoundError

SceneSource = Literal["genie-4", "video-model", "local-h3", "hy-world-2", "images-2.6"]
SceneAudioPolicy = Literal["keep", "mute", "replace"]
ThemeBand = Literal["primary", "teen", "adult"]
SceneUse = Literal[
    "unit_hook",
    "picture_writing",
    "situational_english",
    "room_background",
    "background",
    "break_roam",
    "reward",
    "case_context",
    "spot_the_glitch",
    "before_after",
]

_SCENE_ID_RE = re.compile(r"^scene-[a-z0-9]+(?:-[a-z0-9]+)*$")
_SAFE_MEDIA_RE = re.compile(r"^(?!/)(?!.*\.\.).+\.(?:mp4|webm|webp|glb|spz|ply)$")
_SAFE_POSTER_RE = re.compile(r"^(?!/)(?!.*\.\.).+\.(?:webp|png|jpg|jpeg)$")
_SAFE_NOTICE_RE = re.compile(r"^(?!/)(?!.*\.\.).+$")
_RESOLUTION_RE = re.compile(r"^\d{3,4}x\d{3,4}$")
_TRACK_ID_RE = re.compile(r"^(?:\*|[a-z0-9]+(?:-[a-z0-9]+)*)$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_HTTP_URL_RE = re.compile(r"^https?://.+")

_MEDIA_MIME_TYPES: dict[str, str] = {
    ".mp4": "video/mp4",
    ".webm": "video/webm",
    ".webp": "image/webp",
    ".glb": "model/gltf-binary",
    ".spz": "application/octet-stream",
    ".ply": "application/octet-stream",
}


class SceneTags(BaseModel):
    model_config = ConfigDict(extra="forbid")

    subject_hint: str | None = Field(default=None, min_length=1, max_length=40)
    unit_hint: str | None = Field(default=None, min_length=1, max_length=60)
    topic_hint: str | None = Field(default=None, min_length=1, max_length=60)
    mood: str | None = Field(default=None, min_length=1, max_length=32)


class SceneLicense(BaseModel):
    model_config = ConfigDict(extra="forbid")

    terms: str = Field(min_length=1, max_length=160)
    redistribution: bool
    source_url: str | None = None
    notice_file: str | None = Field(default=None, max_length=120)
    checked_at: str | None

    @field_validator("source_url")
    @classmethod
    def _valid_source_url(cls, value: str | None) -> str | None:
        if value is not None and not _HTTP_URL_RE.match(value):
            raise ValueError("source_url must start with http:// or https://")
        return value

    @field_validator("notice_file")
    @classmethod
    def _valid_notice_file(cls, value: str | None) -> str | None:
        if value is not None and (not _SAFE_NOTICE_RE.match(value) or "\\" in value):
            raise ValueError("notice_file must be a safe relative path")
        return value

    @field_validator("checked_at")
    @classmethod
    def _valid_checked_at(cls, value: str | None) -> str | None:
        if value is not None and not _DATE_RE.match(value):
            raise ValueError("checked_at must match YYYY-MM-DD")
        return value


class SceneRecordingEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    t: float = Field(ge=0, le=40)
    text: str = Field(min_length=1, max_length=240)


class SceneRecording(BaseModel):
    model_config = ConfigDict(extra="forbid")

    prompt: str = Field(min_length=1, max_length=2000)
    seed_image: str | None = Field(default=None, min_length=1, max_length=240)
    camera_path: str = Field(min_length=1, max_length=400)
    events: list[SceneRecordingEvent] = Field(default_factory=list)


class SceneManifest(BaseModel):
    """Strict Pydantic validation model matching libs/schemas/scene.schema.json."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(max_length=64)
    schema_version: Literal[1]
    title: str = Field(min_length=1, max_length=60)
    source: SceneSource
    ai_generated: Literal[True]
    ai_disclosure_label: str = Field(default="AI-generated preview", min_length=1, max_length=30)
    file: str = Field(min_length=3, max_length=160)
    poster_file: str | None = Field(default=None, min_length=3, max_length=160)
    duration_s: float = Field(gt=0, le=40)
    resolution: str
    audio: SceneAudioPolicy
    theme_bands: list[ThemeBand] = Field(min_length=1)
    track_ids: list[str] | None = Field(default=None, min_length=1)
    tags: SceneTags
    use: list[SceneUse] = Field(min_length=1)
    learning_point_count: Literal[1] = 1
    contains_readable_text: Literal[False] = False
    open_question: str | None = Field(default=None, min_length=1, max_length=120)
    license: SceneLicense
    recording: SceneRecording

    @field_validator("id")
    @classmethod
    def _valid_id(cls, value: str) -> str:
        if not _SCENE_ID_RE.match(value):
            raise ValueError("Scene id must match ^scene-[a-z0-9]+(?:-[a-z0-9]+)*$")
        return value

    @field_validator("file")
    @classmethod
    def _valid_file(cls, value: str) -> str:
        if "\\" in value or not _SAFE_MEDIA_RE.match(value):
            raise ValueError("Scene file must be a safe relative media path.")
        return value

    @field_validator("poster_file")
    @classmethod
    def _valid_poster(cls, value: str | None) -> str | None:
        if value is not None and ("\\" in value or not _SAFE_POSTER_RE.match(value)):
            raise ValueError("Scene poster_file must be a safe relative image path.")
        return value

    @field_validator("resolution")
    @classmethod
    def _valid_resolution(cls, value: str) -> str:
        if not _RESOLUTION_RE.match(value):
            raise ValueError("Scene resolution must match WxH format.")
        return value

    @field_validator("theme_bands")
    @classmethod
    def _unique_theme_bands(cls, values: list[ThemeBand]) -> list[ThemeBand]:
        if len(set(values)) != len(values):
            raise ValueError("theme_bands must contain unique items.")
        return values

    @field_validator("use")
    @classmethod
    def _unique_uses(cls, values: list[SceneUse]) -> list[SceneUse]:
        if len(set(values)) != len(values):
            raise ValueError("use must contain unique items.")
        return values

    @field_validator("track_ids")
    @classmethod
    def _valid_track_ids(cls, values: list[str] | None) -> list[str] | None:
        if values is None:
            return None
        if len(set(values)) != len(values):
            raise ValueError("track_ids must contain unique items.")
        for entry in values:
            if not _TRACK_ID_RE.match(entry):
                raise ValueError(f"Invalid track_id pattern: {entry!r}")
        return values


class RejectedScenePack(BaseModel):
    pack_dir: str
    reason: str


class ScenePackSummary(BaseModel):
    id: str
    title: str
    source: SceneSource
    ai_generated: Literal[True] = True
    ai_disclosure_label: str
    duration_s: float
    resolution: str
    audio: SceneAudioPolicy
    theme_bands: list[ThemeBand]
    use: list[SceneUse]
    tags: SceneTags
    open_question: str | None
    media_url: str
    redistribution_allowed: bool


class ScenePackDetail(BaseModel):
    manifest: SceneManifest
    media_url: str
    media_mime: str


class SceneCatalogListResponse(BaseModel):
    scenes: list[ScenePackSummary]
    rejected: list[RejectedScenePack]


class SceneUsageRecord(BaseModel):
    id: str
    space_id: str | None
    scene_id: str
    placement: SceneUse
    created_at: str


@dataclass(frozen=True)
class _LoadedScene:
    manifest: SceneManifest
    pack_dir: Path
    media_path: Path
    media_mime: str


def _safe_pack_file(pack_dir: Path, relative_path: str) -> Path:
    root = pack_dir.resolve()
    candidate = (root / relative_path).resolve()
    if not candidate.is_relative_to(root):
        raise ValueError("Path escapes scene pack directory.")
    if not candidate.is_file():
        raise ValueError(f"Referenced file not found: {relative_path}")
    return candidate


class SceneCatalog:
    """Scans and caches validated user-imported scene packs under <storage_root>/scene_packs."""

    def __init__(self, scene_packs_root: Path) -> None:
        self.root = scene_packs_root
        self._mutex = RLock()
        self._loaded = False
        self._scenes: dict[str, _LoadedScene] = {}
        self._rejected: list[RejectedScenePack] = []

    def rescan(self) -> tuple[list[ScenePackSummary], list[RejectedScenePack]]:
        discovered: dict[str, _LoadedScene] = {}
        rejected: list[RejectedScenePack] = []

        if self.root.is_dir():
            for manifest_file in sorted(self.root.glob("*/scene.json")):
                pack_dir = manifest_file.parent.resolve()
                pack_name = pack_dir.name
                try:
                    raw = json.loads(manifest_file.read_text(encoding="utf-8-sig"))
                except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
                    rejected.append(RejectedScenePack(pack_dir=pack_name, reason=f"Invalid JSON: {exc}"))
                    continue
                try:
                    manifest = SceneManifest.model_validate(raw)
                except ValidationError as exc:
                    first = exc.errors()[0]
                    loc = ".".join(str(part) for part in first.get("loc", ()))
                    rejected.append(
                        RejectedScenePack(pack_dir=pack_name, reason=f"Schema error at {loc}: {first.get('msg')}")
                    )
                    continue
                try:
                    media_path = _safe_pack_file(pack_dir, manifest.file)
                    if manifest.poster_file:
                        _safe_pack_file(pack_dir, manifest.poster_file)
                    if manifest.license.notice_file:
                        _safe_pack_file(pack_dir, manifest.license.notice_file)
                except ValueError as exc:
                    rejected.append(RejectedScenePack(pack_dir=pack_name, reason=str(exc)))
                    continue

                if manifest.id in discovered:
                    rejected.append(
                        RejectedScenePack(pack_dir=pack_name, reason=f"Duplicate scene id: {manifest.id}")
                    )
                    continue
                media_mime = _MEDIA_MIME_TYPES.get(media_path.suffix.lower(), "application/octet-stream")
                discovered[manifest.id] = _LoadedScene(
                    manifest=manifest,
                    pack_dir=pack_dir,
                    media_path=media_path,
                    media_mime=media_mime,
                )

        with self._mutex:
            self._scenes = discovered
            self._rejected = rejected
            self._loaded = True
            return self._summaries_locked(), list(self._rejected)

    def _ensure_loaded_locked(self) -> None:
        if not self._loaded:
            self.rescan()

    @staticmethod
    def _summary(entry: _LoadedScene) -> ScenePackSummary:
        m = entry.manifest
        return ScenePackSummary(
            id=m.id,
            title=m.title,
            source=m.source,
            ai_generated=True,
            ai_disclosure_label=m.ai_disclosure_label,
            duration_s=m.duration_s,
            resolution=m.resolution,
            audio=m.audio,
            theme_bands=list(m.theme_bands),
            use=list(m.use),
            tags=m.tags,
            open_question=m.open_question,
            media_url=f"/api/v2/scenes/{m.id}/media",
            redistribution_allowed=m.license.redistribution,
        )

    def _summaries_locked(
        self,
        *,
        use: SceneUse | None = None,
        theme_band: ThemeBand | None = None,
    ) -> list[ScenePackSummary]:
        out: list[ScenePackSummary] = []
        for entry in self._scenes.values():
            if use is not None and use not in entry.manifest.use:
                continue
            if theme_band is not None and theme_band not in entry.manifest.theme_bands:
                continue
            out.append(self._summary(entry))
        return out

    def list_scenes(
        self,
        *,
        use: SceneUse | None = None,
        theme_band: ThemeBand | None = None,
    ) -> SceneCatalogListResponse:
        with self._mutex:
            self._ensure_loaded_locked()
            return SceneCatalogListResponse(
                scenes=self._summaries_locked(use=use, theme_band=theme_band),
                rejected=list(self._rejected),
            )

    def get_scene(self, scene_id: str) -> ScenePackDetail:
        with self._mutex:
            self._ensure_loaded_locked()
            entry = self._scenes.get(scene_id)
        if entry is None:
            raise ResourceNotFoundError("Scene pack not found.", code="scene_not_found")
        return ScenePackDetail(
            manifest=entry.manifest,
            media_url=f"/api/v2/scenes/{entry.manifest.id}/media",
            media_mime=entry.media_mime,
        )

    def resolve_media(self, scene_id: str) -> tuple[Path, str]:
        with self._mutex:
            self._ensure_loaded_locked()
            entry = self._scenes.get(scene_id)
        if entry is None:
            raise ResourceNotFoundError("Scene pack not found.", code="scene_not_found")
        try:
            resolved = _safe_pack_file(entry.pack_dir, entry.manifest.file)
        except ValueError:
            raise ResourceNotFoundError("Scene media file not found.", code="scene_media_not_found") from None
        return resolved, entry.media_mime


_CATALOGS: dict[Path, SceneCatalog] = {}
_CATALOGS_LOCK = RLock()


def get_scene_catalog(storage_root: Path) -> SceneCatalog:
    key = (storage_root / "scene_packs").resolve()
    with _CATALOGS_LOCK:
        catalog = _CATALOGS.get(key)
        if catalog is None:
            catalog = SceneCatalog(key)
            _CATALOGS[key] = catalog
        return catalog


def record_scene_usage(
    repository,
    *,
    scene_id: str,
    placement: SceneUse,
    space_id: str | None = None,
) -> SceneUsageRecord:
    if not _SCENE_ID_RE.match(scene_id):
        raise CodedValueError("invalid_scene_id", "Invalid scene identifier.")
    usage_id = str(uuid4())
    now = datetime.now(timezone.utc).isoformat()
    with repository.connection() as conn:
        if space_id is not None:
            space = conn.execute("SELECT id FROM study_spaces WHERE id = ?", (space_id,)).fetchone()
            if space is None:
                raise ResourceNotFoundError("Course not found.", code="course_not_found")
        conn.execute(
            """INSERT INTO scene_usage (id, space_id, scene_id, placement, created_at)
               VALUES (?, ?, ?, ?, ?)""",
            (usage_id, space_id, scene_id, placement, now),
        )
    return SceneUsageRecord(
        id=usage_id,
        space_id=space_id,
        scene_id=scene_id,
        placement=placement,
        created_at=now,
    )


def list_scene_usage(
    repository,
    *,
    space_id: str | None = None,
    scene_id: str | None = None,
    limit: int = 50,
) -> list[SceneUsageRecord]:
    capped = max(1, min(200, int(limit)))
    clauses: list[str] = []
    params: list[object] = []
    if space_id is not None:
        clauses.append("space_id = ?")
        params.append(space_id)
    if scene_id is not None:
        clauses.append("scene_id = ?")
        params.append(scene_id)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    params.append(capped)
    with repository.connection() as conn:
        rows = conn.execute(
            f"SELECT * FROM scene_usage {where} ORDER BY created_at DESC LIMIT ?",
            tuple(params),
        ).fetchall()
    return [
        SceneUsageRecord(
            id=row["id"],
            space_id=row["space_id"],
            scene_id=row["scene_id"],
            placement=row["placement"],
            created_at=row["created_at"],
        )
        for row in rows
    ]
