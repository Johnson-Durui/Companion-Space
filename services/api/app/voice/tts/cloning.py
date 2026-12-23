from __future__ import annotations

import base64
import json
from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path, PurePosixPath

from app.core.config import APP_ROOT

_AUTO_TOKENS = frozenset({"auto", "character", "default", "ref:auto", "ref_auto", "ref:character", "ref_character"})
_REF_PREFIXES = ("ref:", "ref_")


@dataclass(frozen=True)
class StudioVoiceReference:
    id: str
    slug: str
    name: str
    ref_audio_24k: str
    prompt_text: str
    prompt_lang: str = "zh"
    duration_sec: float = 0.0
    rms_dbfs: float = -15.0

    @property
    def clone_voice_id(self) -> str:
        return f"ref_{self.slug}"

    def audio_path(self, repo_root: Path = APP_ROOT) -> Path:
        candidate = Path(self.ref_audio_24k)
        if candidate.is_absolute():
            return candidate.resolve()
        rel = PurePosixPath(self.ref_audio_24k.lstrip("/"))
        return (repo_root / Path(*rel.parts)).resolve()

    def audio_bytes(self, repo_root: Path = APP_ROOT) -> bytes:
        target = self.audio_path(repo_root)
        stat = target.stat()
        return _read_cached_bytes(str(target), stat.st_mtime_ns)

    def audio_data_uri(self, repo_root: Path = APP_ROOT) -> str:
        encoded = base64.b64encode(self.audio_bytes(repo_root)).decode("ascii")
        return f"data:audio/wav;base64,{encoded}"


@dataclass(frozen=True)
class ShortDramaTtsPreset:
    id: str
    label: str
    engine: str
    provider: str
    base_url: str
    model: str
    supports_zero_shot_reference: bool
    qualify_model_voice: bool
    sample_rate_hz: int
    default_voice_id: str
    system_voices: tuple[str, ...] = ()


@lru_cache(maxsize=32)
def _read_cached_bytes(resolved_path: str, mtime_ns: int) -> bytes:
    _ = mtime_ns
    return Path(resolved_path).read_bytes()


@lru_cache(maxsize=8)
def _load_manifest(manifest_path: str, mtime_ns: int) -> tuple[StudioVoiceReference, ...]:
    _ = mtime_ns
    path = Path(manifest_path)
    if not path.is_file():
        return ()
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        return ()
    entries: list[StudioVoiceReference] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        char_id = str(item.get("id") or "").strip()
        slug = str(item.get("slug") or "").strip()
        ref_audio = str(item.get("ref_audio_24k") or "").strip()
        prompt_text = str(item.get("prompt_text") or "").strip()
        if not (char_id and slug and ref_audio and prompt_text):
            continue
        entries.append(
            StudioVoiceReference(
                id=char_id,
                slug=slug,
                name=str(item.get("name") or slug).strip(),
                ref_audio_24k=ref_audio,
                prompt_text=prompt_text,
                prompt_lang=str(item.get("prompt_lang") or "zh").strip() or "zh",
                duration_sec=float(item.get("duration_sec") or 0.0),
                rms_dbfs=float(item.get("rms_dbfs") or -15.0),
            ),
        )
    return tuple(entries)


def list_studio_voice_references(repo_root: Path = APP_ROOT) -> list[StudioVoiceReference]:
    voices_dir = (repo_root / "assets" / "avatars" / "voices").resolve()
    manifest = voices_dir / "voices_manifest.json"
    mtime = manifest.stat().st_mtime_ns if manifest.is_file() else 0
    # Only what is there: most samples may not be passed on and lie only on the PC of whoever made them.
    entries = [entry for entry in _load_manifest(str(manifest), mtime) if (repo_root / entry.ref_audio_24k).is_file()]
    known_slugs = {entry.slug.lower() for entry in entries}

    # Samples that somebody has put beside them, as `<slug>-ref-24k.wav`
    if voices_dir.is_dir():
        for wav_file in sorted(voices_dir.glob("*-ref-24k.wav")):
            slug = wav_file.name.removesuffix("-ref-24k.wav").strip()
            if not slug or slug.lower() in known_slugs:
                continue
            txt_sidecar = wav_file.with_suffix(".txt")
            prompt_text = (
                txt_sidecar.read_text(encoding="utf-8").strip()
                if txt_sidecar.is_file()
                else ""
            )
            entries.append(
                StudioVoiceReference(
                    id=f"tutor-{slug}",
                    slug=slug,
                    name=slug,
                    ref_audio_24k=f"assets/avatars/voices/{wav_file.name}",
                    prompt_text=prompt_text,
                    prompt_lang="zh",
                ),
            )
    return entries


def is_reference_voice_token(voice_id: str, options: Mapping[str, object] | None = None) -> bool:
    opts = options or {}
    if opts.get("bind_reference") is True or bool(opts.get("reference_id")) or bool(opts.get("ref_voice_id")):
        return True
    token = voice_id.strip().lower()
    return token.startswith(_REF_PREFIXES)


def resolve_studio_voice_reference(
    voice_id: str | None = None,
    *,
    character_id: str | None = None,
    options: Mapping[str, object] | None = None,
    allow_plain_match: bool = False,
    repo_root: Path = APP_ROOT,
) -> StudioVoiceReference | None:
    refs = list_studio_voice_references(repo_root)
    if not refs:
        return None

    by_key: dict[str, StudioVoiceReference] = {}
    for ref in refs:
        rel_norm = ref.ref_audio_24k.replace("\\", "/").lstrip("/").lower()
        filename = PurePosixPath(rel_norm).name
        static_path = f"static/avatars/voices/{filename}"
        for key in (
            ref.id.lower(),
            ref.slug.lower(),
            f"ref:{ref.slug.lower()}",
            f"ref_{ref.slug.lower()}",
            f"ref:{ref.id.lower()}",
            f"ref_{ref.id.lower()}",
            rel_norm,
            static_path,
            filename,
        ):
            by_key[key] = ref

    opts = options or {}
    for opt_key in ("reference_id", "ref_voice_id", "ref_audio_path"):
        opt_val = opts.get(opt_key)
        if isinstance(opt_val, str) and opt_val.strip():
            norm = opt_val.strip().replace("\\", "/").lstrip("/").lower()
            if norm in by_key:
                return by_key[norm]

    raw = (voice_id or "").strip()
    lowered = raw.lower()
    if lowered in _AUTO_TOKENS:
        if character_id and character_id.strip().lower() in by_key:
            return by_key[character_id.strip().lower()]
        return refs[0]

    if lowered.startswith(_REF_PREFIXES):
        if lowered in by_key:
            return by_key[lowered]
        stripped = lowered[4:]
        if stripped in by_key:
            return by_key[stripped]

    if allow_plain_match or opts.get("bind_reference") is True:
        norm = raw.replace("\\", "/").lstrip("/").lower()
        if norm in by_key:
            return by_key[norm]
        if opts.get("bind_reference") is True and character_id:
            char_norm = character_id.strip().lower()
            if char_norm in by_key:
                return by_key[char_norm]
    return None


@lru_cache(maxsize=1)
def _presets() -> tuple[ShortDramaTtsPreset, ...]:
    path = Path(__file__).with_name("presets.json")
    raw = json.loads(path.read_text(encoding="utf-8"))
    records = raw.get("presets", []) if isinstance(raw, dict) else raw
    if not isinstance(records, list):
        return ()
    items: list[ShortDramaTtsPreset] = []
    for entry in records:
        if not isinstance(entry, dict):
            continue
        items.append(
            ShortDramaTtsPreset(
                id=str(entry["id"]),
                label=str(entry["label"]),
                engine=str(entry["engine"]),
                provider=str(entry["provider"]),
                base_url=str(entry["base_url"]),
                model=str(entry.get("model", "")),
                supports_zero_shot_reference=bool(entry.get("supports_zero_shot_reference", False)),
                qualify_model_voice=bool(entry.get("qualify_model_voice", False)),
                sample_rate_hz=int(entry.get("sample_rate_hz", 24000)),
                default_voice_id=str(entry.get("default_voice_id", "")),
                system_voices=tuple(str(v) for v in entry.get("system_voices", []) if isinstance(v, str)),
            ),
        )
    return tuple(items)


def list_short_drama_tts_presets() -> list[ShortDramaTtsPreset]:
    return list(_presets())


def get_short_drama_tts_preset(preset_id: str) -> ShortDramaTtsPreset | None:
    target = preset_id.strip().lower()
    return next((item for item in _presets() if item.id.lower() == target), None)


def format_openai_compat_voice(
    model: str,
    voice_id: str,
    *,
    base_url: str | None = None,
    options: Mapping[str, object] | None = None,
) -> str:
    clean_voice = voice_id.strip()
    clean_model = model.strip()
    if not clean_voice or not clean_model or ":" in clean_voice:
        return clean_voice
    opts = options or {}
    if opts.get("qualify_model_voice") is True:
        return f"{clean_model}:{clean_voice}"
    if opts.get("qualify_model_voice") is False:
        return clean_voice
    host = (base_url or "").lower()
    if "siliconflow." in host and "/" in clean_model:
        return f"{clean_model}:{clean_voice}"
    matched = next(
        (preset for preset in _presets() if preset.qualify_model_voice and preset.model.lower() == clean_model.lower()),
        None,
    )
    if matched is not None and clean_voice in matched.system_voices:
        return f"{clean_model}:{clean_voice}"
    return clean_voice
