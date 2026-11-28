"""Offline neural TTS via sherpa-onnx: zero-shot ZipVoice cloning + Kokoro v1.1 (Apache-2.0)."""

from __future__ import annotations

import asyncio
import importlib.util
import json
import os
import re
import threading
import wave
from collections.abc import AsyncIterator
from contextlib import suppress
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np

from app.core.config import APP_ROOT, Settings
from app.teaching.speech_text import speech_terms
from app.voice.tts.cloning import StudioVoiceReference, resolve_studio_voice_reference
from app.voice.tts.pipeline import EngineAudioChunk, SpeechEngine, SpeechSynthesisError, VoiceSpec

SHERPA_KOKORO_MODEL_ID = "kokoro-int8-multi-lang-v1_1"
SHERPA_ZIPVOICE_MODEL_ID = "sherpa-onnx-zipvoice-distill-int8-zh-en-emilia"
DEFAULT_SAMPLE_RATE_HZ = 24000
_PCM_CHUNK_BYTES = 1920 * 4  # ~160ms PCM16 chunks for low-latency streaming
_TARGET_RMS = 0.12
_MAX_GAIN = 3.0
_PEAK_CEILING = 0.90
_END_SENTINEL = object()

_TOKEN_RE = re.compile(r"[\u3400-\u9fff]|[A-Za-z0-9']+|[，、；,;。.！？!?…]")
_CLAUSE_SPLIT_RE = re.compile(r".*?[。.！？!?\n，；：,;]+|.+$", re.DOTALL)
_STRONG_PUNCT = frozenset("。.！？!?…")
_SOFT_PUNCT = frozenset("，、；：,;")
_WORD_CHAR_RE = re.compile(r"[\u3400-\u9fffA-Za-z0-9]")
_FUNC_CALL_RE = re.compile(r"\b([A-Za-z])\s*\(\s*([A-Za-z0-9,\s]+?)\s*\)")
_PAREN_TOKEN_RE = re.compile(r"\(\s*([A-Za-z0-9]+)\s*\)")
_NUM_VAR_RE = re.compile(r"(?<![A-Za-z])(\d+(?:\.\d+)?)\s*([A-Za-z])(?![A-Za-z])")
_POWER_2_RE = re.compile(r"\b([A-Za-z0-9]+)\s*\^\s*2\b")
_POWER_3_RE = re.compile(r"\b([A-Za-z0-9]+)\s*\^\s*3\b")
_DUNHAO_LATIN_RE = re.compile(r"(?<=[A-Za-z])\s*、\s*(?=[A-Za-z])")
_SIMPLE_FRAC_RE = re.compile(r"(?<![A-Za-z0-9.])(\d+)\s*/\s*(\d+)(?![A-Za-z0-9.])")
_UNARY_MINUS_RE = re.compile(r"(?:^|(?<=[=(<+\-×÷,，、\s]))-\s*(?=\d|[A-Za-z])")
_BINARY_MINUS_RE = re.compile(r"(?<=[A-Za-z0-9\u3400-\u9fff])\s*-\s*(?=[A-Za-z0-9\u3400-\u9fff])")
_BARE_STAR_RE = re.compile(r"(?<=[A-Za-z0-9\u3400-\u9fff])\s*\*\s*(?=[A-Za-z0-9\u3400-\u9fff])")
_BARE_OP_RE = re.compile(r"\s*([+=<>×÷≠≈≤≥])\s*")
_DECIMAL_RE = re.compile(r"(?<![0-9A-Za-z])(\d+)\.(\d+)(?![0-9A-Za-z])")
_INT_RE = re.compile(r"(?<![0-9A-Za-z])(\d+)(?![0-9A-Za-z])")
_MULTI_SPACE_RE = re.compile(r"\s{2,}")

_ENGINE_CACHE_LOCK = threading.Lock()
_ENGINE_CACHE: dict[tuple[str, str, int], tuple[Any, threading.Lock]] = {}


@lru_cache(maxsize=1)
def _presets_raw() -> dict[str, Any]:
    path = Path(__file__).with_name("presets.json")
    raw = json.loads(path.read_text(encoding="utf-8"))
    return raw if isinstance(raw, dict) else {}


def _sherpa_config() -> dict[str, Any]:
    cfg = _presets_raw().get("sherpa_kokoro", {})
    return cfg if isinstance(cfg, dict) else {}


def _verbalizer_config() -> dict[str, Any]:
    cfg = _presets_raw().get("sherpa_verbalizer", {})
    return cfg if isinstance(cfg, dict) else {}


def sherpa_runtime_available() -> bool:
    return importlib.util.find_spec("sherpa_onnx") is not None


def _is_valid_kokoro_dir(path: Path) -> bool:
    if not path.is_dir():
        return False
    has_model = (path / "model.int8.onnx").is_file() or (path / "model.onnx").is_file()
    return has_model and (path / "voices.bin").is_file() and (path / "tokens.txt").is_file()


def _is_valid_zipvoice_dir(path: Path) -> bool:
    if not path.is_dir():
        return False
    has_enc = (path / "encoder.int8.onnx").is_file() or (path / "encoder.onnx").is_file()
    has_dec = (path / "decoder.int8.onnx").is_file() or (path / "decoder.onnx").is_file()
    has_lex = (path / "lexicon-zh-en.txt").is_file() or (path / "lexicon.txt").is_file()
    return (
        has_enc
        and has_dec
        and has_lex
        and (path / "tokens.txt").is_file()
        and (path / "vocos_24khz.onnx").is_file()
    )


def resolve_sherpa_tts_dir(settings: Settings | None = None) -> Path | None:
    """Locate an extracted sherpa-onnx Kokoro model directory without writing to disk."""
    candidates: list[Path] = []
    if settings is not None:
        if settings.sherpa_tts_dir.strip():
            configured = Path(settings.sherpa_tts_dir.strip())
            candidates.append(configured)
            candidates.append(configured / SHERPA_KOKORO_MODEL_ID)
        candidates.append(settings.model_cache_dir / "sherpa-tts" / SHERPA_KOKORO_MODEL_ID)
        candidates.append(settings.model_cache_dir / "sherpa-tts")
        if settings.builtin_neural_tts_enabled:
            env_cache = os.getenv("SHERPA_TTS_CACHE_DIR", "").strip()
            if env_cache:
                cache_root = Path(env_cache)
                candidates.append(cache_root / SHERPA_KOKORO_MODEL_ID)
                candidates.append(cache_root)
            candidates.append(Path("F:/Gemini/caches/sherpa-tts") / SHERPA_KOKORO_MODEL_ID)
            candidates.append(Path("F:/Gemini/caches/sherpa-tts"))

    for candidate in candidates:
        try:
            if _is_valid_kokoro_dir(candidate):
                return candidate.resolve()
        except OSError:
            continue
    return None


def resolve_zipvoice_tts_dir(settings: Settings | None = None) -> Path | None:
    """Locate an extracted sherpa-onnx ZipVoice zero-shot cloning model directory."""
    candidates: list[Path] = []
    if settings is not None:
        if settings.sherpa_zipvoice_dir.strip():
            configured = Path(settings.sherpa_zipvoice_dir.strip())
            candidates.append(configured)
            candidates.append(configured / SHERPA_ZIPVOICE_MODEL_ID)
        if settings.sherpa_tts_dir.strip():
            parent = Path(settings.sherpa_tts_dir.strip())
            candidates.append(parent / SHERPA_ZIPVOICE_MODEL_ID)
            candidates.append(parent.parent / SHERPA_ZIPVOICE_MODEL_ID)
        candidates.append(settings.model_cache_dir / "sherpa-tts" / SHERPA_ZIPVOICE_MODEL_ID)
        if settings.builtin_neural_tts_enabled:
            env_cache = os.getenv("SHERPA_TTS_CACHE_DIR", "").strip()
            if env_cache:
                candidates.append(Path(env_cache) / SHERPA_ZIPVOICE_MODEL_ID)
            candidates.append(Path("F:/Gemini/caches/sherpa-tts") / SHERPA_ZIPVOICE_MODEL_ID)

    for candidate in candidates:
        try:
            if _is_valid_zipvoice_dir(candidate):
                return candidate.resolve()
        except OSError:
            continue
    return None


def sherpa_speaker_catalog() -> dict[str, int]:
    speakers = _sherpa_config().get("speakers", {})
    if not isinstance(speakers, dict):
        return {}
    return {
        str(name): int(sid)
        for name, sid in speakers.items()
        if isinstance(name, str) and isinstance(sid, int) and not isinstance(sid, bool)
    }


def _is_explicit_kokoro_speaker(voice_id: str | None) -> bool:
    lowered = (voice_id or "").strip().lower()
    if not lowered or lowered in {"auto", "default", "character"}:
        return False
    if lowered.isdigit():
        return True
    if lowered.startswith(("kokoro:", "kokoro_", "sherpa:", "sherpa_")):
        return True
    return lowered in {name.lower() for name in sherpa_speaker_catalog()}


def resolve_sherpa_voice_name(
    voice_id: str | None = None,
    *,
    character_id: str | None = None,
) -> str:
    speakers = sherpa_speaker_catalog()
    by_lower = {name.lower(): name for name in speakers}
    raw = (voice_id or "").strip()
    lowered = raw.lower()

    if lowered in {"", "auto", "default", "character"}:
        char_defaults = _sherpa_config().get("character_defaults", {})
        if isinstance(char_defaults, dict) and character_id:
            mapped = char_defaults.get(character_id.strip())
            if isinstance(mapped, str) and mapped in speakers:
                return mapped
        return next(iter(speakers), "zf_001")

    for prefix in ("kokoro:", "kokoro_", "sherpa:", "sherpa_"):
        if lowered.startswith(prefix):
            stripped = lowered[len(prefix):]
            if stripped in by_lower:
                return by_lower[stripped]

    if lowered in by_lower:
        return by_lower[lowered]

    if raw.isdigit():
        target_sid = int(raw)
        for name, sid in speakers.items():
            if sid == target_sid:
                return name

    char_defaults = _sherpa_config().get("character_defaults", {})
    if isinstance(char_defaults, dict) and character_id:
        mapped = char_defaults.get(character_id.strip())
        if isinstance(mapped, str) and mapped in speakers:
            return mapped
    return next(iter(speakers), "zf_001")


def resolve_sherpa_speaker_id(
    voice_id: str | None = None,
    *,
    character_id: str | None = None,
) -> int:
    speakers = sherpa_speaker_catalog()
    if voice_id and voice_id.strip().isdigit():
        return max(0, int(voice_id.strip()))
    resolved_name = resolve_sherpa_voice_name(voice_id, character_id=character_id)
    return speakers.get(resolved_name, 3)


def _load_offline_tts(model_dir: Path, num_threads: int) -> tuple[Any, threading.Lock]:
    cache_key = ("kokoro", str(model_dir.resolve()), max(1, num_threads))
    with _ENGINE_CACHE_LOCK:
        cached = _ENGINE_CACHE.get(cache_key)
        if cached is not None:
            return cached

    if not sherpa_runtime_available():
        raise SpeechSynthesisError("local_sherpa_tts", "Local sherpa-onnx runtime is not installed.")
    if not _is_valid_kokoro_dir(model_dir):
        raise SpeechSynthesisError("local_sherpa_tts", "Local Kokoro TTS model files are missing.")

    try:
        import sherpa_onnx

        model_file = model_dir / "model.int8.onnx"
        if not model_file.is_file():
            model_file = model_dir / "model.onnx"
        lexicons = ",".join(
            str(model_dir / fname)
            for fname in ("lexicon-us-en.txt", "lexicon-zh.txt")
            if (model_dir / fname).is_file()
        )
        fsts = ",".join(
            str(model_dir / fname)
            for fname in ("date-zh.fst", "number-zh.fst", "phone-zh.fst")
            if (model_dir / fname).is_file()
        )
        cfg = sherpa_onnx.OfflineTtsConfig(
            model=sherpa_onnx.OfflineTtsModelConfig(
                kokoro=sherpa_onnx.OfflineTtsKokoroModelConfig(
                    model=str(model_file),
                    voices=str(model_dir / "voices.bin"),
                    tokens=str(model_dir / "tokens.txt"),
                    lexicon=lexicons,
                ),
                provider="cpu",
                num_threads=max(1, num_threads),
                debug=False,
            ),
            rule_fsts=fsts,
            max_num_sentences=1,
            silence_scale=0.2,
        )
        if not cfg.validate():
            raise SpeechSynthesisError("local_sherpa_tts", "Invalid local Kokoro TTS model configuration.")
        tts = sherpa_onnx.OfflineTts(cfg)
    except SpeechSynthesisError:
        raise
    except Exception as exc:
        raise SpeechSynthesisError("local_sherpa_tts", "Failed to initialize local Kokoro TTS.") from exc

    entry = (tts, threading.Lock())
    with _ENGINE_CACHE_LOCK:
        existing = _ENGINE_CACHE.get(cache_key)
        if existing is not None:
            return existing
        _ENGINE_CACHE[cache_key] = entry
    return entry


def _load_zipvoice_tts(model_dir: Path, num_threads: int) -> tuple[Any, threading.Lock]:
    cache_key = ("zipvoice", str(model_dir.resolve()), max(1, num_threads))
    with _ENGINE_CACHE_LOCK:
        cached = _ENGINE_CACHE.get(cache_key)
        if cached is not None:
            return cached

    if not sherpa_runtime_available():
        raise SpeechSynthesisError("local_sherpa_tts", "Local sherpa-onnx runtime is not installed.")
    if not _is_valid_zipvoice_dir(model_dir):
        raise SpeechSynthesisError("local_sherpa_tts", "Local ZipVoice TTS model files are missing.")

    try:
        import sherpa_onnx

        encoder_file = model_dir / "encoder.int8.onnx"
        if not encoder_file.is_file():
            encoder_file = model_dir / "encoder.onnx"
        decoder_file = model_dir / "decoder.int8.onnx"
        if not decoder_file.is_file():
            decoder_file = model_dir / "decoder.onnx"
        lexicon_file = model_dir / "lexicon-zh-en.txt"
        if not lexicon_file.is_file():
            lexicon_file = model_dir / "lexicon.txt"

        cfg = sherpa_onnx.OfflineTtsConfig(
            model=sherpa_onnx.OfflineTtsModelConfig(
                zipvoice=sherpa_onnx.OfflineTtsZipvoiceModelConfig(
                    tokens=str(model_dir / "tokens.txt"),
                    encoder=str(encoder_file),
                    decoder=str(decoder_file),
                    vocoder=str(model_dir / "vocos_24khz.onnx"),
                    lexicon=str(lexicon_file),
                ),
                provider="cpu",
                num_threads=max(1, num_threads),
                debug=False,
            ),
            max_num_sentences=1,
        )
        if not cfg.validate():
            raise SpeechSynthesisError("local_sherpa_tts", "Invalid local ZipVoice TTS model configuration.")
        tts = sherpa_onnx.OfflineTts(cfg)
    except SpeechSynthesisError:
        raise
    except Exception as exc:
        raise SpeechSynthesisError("local_sherpa_tts", "Failed to initialize local ZipVoice TTS.") from exc

    entry = (tts, threading.Lock())
    with _ENGINE_CACHE_LOCK:
        existing = _ENGINE_CACHE.get(cache_key)
        if existing is not None:
            return existing
        _ENGINE_CACHE[cache_key] = entry
    return entry


@lru_cache(maxsize=24)
def _load_ref_wav_cached(resolved_path: str, mtime_ns: int) -> tuple[tuple[float, ...], int]:
    _ = mtime_ns
    with wave.open(resolved_path, "rb") as wf:
        sr = wf.getframerate()
        raw = wf.readframes(wf.getnframes())
    arr = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    return tuple(float(v) for v in arr), sr


def _load_ref_wav(ref: StudioVoiceReference, repo_root: Path) -> tuple[list[float], int]:
    path = ref.audio_path(repo_root)
    stat = path.stat()
    samples, sr = _load_ref_wav_cached(str(path), stat.st_mtime_ns)
    return list(samples), sr


def _int_to_zh(num: int, cfg: dict[str, Any]) -> str:
    digits = cfg.get("digits", [])
    if not isinstance(digits, list) or len(digits) != 10:
        return str(num)
    ten = str(cfg.get("ten", ""))
    hundred = str(cfg.get("hundred", ""))
    thousand = str(cfg.get("thousand", ""))
    minus = str(cfg.get("minus", ""))
    zero = str(digits[0])

    if num < 0:
        return minus + _int_to_zh(-num, cfg)
    if num < 10:
        return str(digits[num])
    if num < 20:
        return ten + ("" if num == 10 else str(digits[num % 10]))
    if num < 100:
        return str(digits[num // 10]) + ten + ("" if num % 10 == 0 else str(digits[num % 10]))
    if num < 1000:
        rem = num % 100
        if rem == 0:
            return str(digits[num // 100]) + hundred
        if rem < 10:
            return str(digits[num // 100]) + hundred + zero + str(digits[rem])
        if rem < 20:
            return str(digits[num // 100]) + hundred + str(digits[1]) + _int_to_zh(rem, cfg)
        return str(digits[num // 100]) + hundred + _int_to_zh(rem, cfg)
    if num < 10000:
        rem = num % 1000
        if rem == 0:
            return str(digits[num // 1000]) + thousand
        if rem < 100:
            return str(digits[num // 1000]) + thousand + zero + _int_to_zh(rem, cfg)
        return str(digits[num // 1000]) + thousand + _int_to_zh(rem, cfg)
    return "".join(str(digits[int(ch)]) for ch in str(num))


def _verbalize_zh_numbers(text: str) -> str:
    cfg = _verbalizer_config()
    digits = cfg.get("digits", [])
    if not isinstance(digits, list) or len(digits) != 10:
        return text
    point = str(cfg.get("point", "."))

    def _rep_dec(m: re.Match[str]) -> str:
        whole = _int_to_zh(int(m.group(1)), cfg)
        frac = "".join(str(digits[int(ch)]) for ch in m.group(2))
        return f"{whole}{point}{frac}"

    out = _DECIMAL_RE.sub(_rep_dec, text)
    out = _INT_RE.sub(lambda m: _int_to_zh(int(m.group(1)), cfg), out)

    eq_cues = cfg.get("eq_cues", [])
    time_char = str(cfg.get("time_char", ""))
    time_when = str(cfg.get("time_when", ""))
    if isinstance(eq_cues, list) and eq_cues and time_char and time_when:
        num_chars = "".join(str(d) for d in digits) + str(cfg.get("ten", "")) + str(cfg.get("hundred", ""))
        cue_pat = "|".join(re.escape(str(c)) for c in eq_cues if c)
        pattern = re.compile(rf"({cue_pat})\s*([{re.escape(num_chars)}]+)\s*{re.escape(time_char)}")
        out = pattern.sub(rf"\1\2{time_when}", out)
        tight_cue = re.compile(rf"({cue_pat})\s+([{re.escape(num_chars)}]+)")
        out = tight_cue.sub(r"\1\2", out)
    return out


def normalize_to_pcm16(
    samples: Any,
    *,
    apply_edge_fade: bool = True,
    sample_rate: int = DEFAULT_SAMPLE_RATE_HZ,
) -> bytes:
    """Apply gentle studio loudness leveling, edge fade-in/out, and encode as PCM16 LE."""
    arr = np.asarray(samples, dtype=np.float32).reshape(-1).copy()
    if arr.size == 0:
        return b""
    if not np.isfinite(arr).all():
        arr = np.nan_to_num(arr, nan=0.0, posinf=0.0, neginf=0.0)
    rms = float(np.sqrt(np.mean(arr * arr)))
    if rms > 1e-4:
        gain = min(_MAX_GAIN, _TARGET_RMS / rms)
        peak = float(np.max(np.abs(arr)))
        if peak * gain > _PEAK_CEILING and peak > 1e-6:
            gain = _PEAK_CEILING / peak
        if gain > 1.02 or gain < 0.98:
            arr = arr * min(gain, _PEAK_CEILING / max(peak, 1e-6))
    if apply_edge_fade and arr.size >= 64:
        fade_len = min(int(sample_rate * 0.008), arr.size // 4)
        if fade_len > 1:
            ramp = np.linspace(0.0, 1.0, fade_len, dtype=np.float32)
            arr[:fade_len] *= ramp
            arr[-fade_len:] *= ramp[::-1]
    arr = np.clip(arr, -_PEAK_CEILING, _PEAK_CEILING)
    return (arr * 32767.0).round().astype("<i2").tobytes()


def split_kokoro_clauses(
    text: str,
    *,
    first_target: int = 10,
    clause_target: int = 16,
) -> list[str]:
    """Split text into short natural clauses for low TTFA streaming."""
    stripped = text.strip()
    if not stripped:
        return []
    parts = [m.group().strip() for m in _CLAUSE_SPLIT_RE.finditer(stripped) if m.group().strip()]
    if len(parts) <= 1:
        return parts

    clauses: list[str] = []
    current = ""
    for part in parts:
        current = f"{current}{part}" if current else part
        target = first_target if not clauses else clause_target
        word_len = len(_WORD_CHAR_RE.findall(current))
        ends_strong = current[-1] in _STRONG_PUNCT
        ends_soft = current[-1] in _SOFT_PUNCT
        if (ends_strong and word_len >= 4) or (ends_soft and word_len >= target):
            clauses.append(current)
            current = ""

    if current:
        if clauses and len(_WORD_CHAR_RE.findall(current)) < 4:
            clauses[-1] = f"{clauses[-1]}{current}"
        else:
            clauses.append(current)
    return clauses


def estimate_word_timings(
    text: str,
    total_duration_ms: float,
    *,
    start_offset_ms: float = 0.0,
) -> list[dict[str, object]]:
    """Build smooth per-character/word timing cues aligned to total audio duration."""
    if not text.strip() or total_duration_ms <= 0:
        return []
    tokens = _TOKEN_RE.findall(text)
    if not tokens:
        return []
    weights: list[tuple[str, float, bool]] = []
    for tok in tokens:
        if tok in _STRONG_PUNCT:
            weights.append((tok, 2.2, False))
        elif tok in _SOFT_PUNCT:
            weights.append((tok, 1.4, False))
        elif len(tok) > 1:
            weights.append((tok, min(2.6, 0.85 + 0.25 * len(tok)), True))
        else:
            weights.append((tok, 1.0, True))
    total_weight = sum(w for _, w, _ in weights)
    if total_weight <= 0:
        return []

    cursor = start_offset_ms
    timings: list[dict[str, object]] = []
    for tok, weight, is_word in weights:
        span_ms = (weight / total_weight) * total_duration_ms
        if is_word:
            timings.append(
                {
                    "offsetMs": max(0, int(round(cursor))),
                    "durationMs": max(20, int(round(span_ms))),
                    "text": tok,
                }
            )
        cursor += span_ms
    return timings


def prepare_kokoro_text(text: str, *, verbalize_numbers: bool = True) -> str:
    """Normalize math symbols, function calls, Latin lists, and numbers for zero-OOV local TTS."""
    out = text.strip()
    if not out:
        return ""
    terms = speech_terms()
    templates = terms.get("formula_templates", {})
    sq_tpl = str(templates.get("square", "{base}")) if isinstance(templates, dict) else "{base}"
    cb_tpl = str(templates.get("cube", "{base}")) if isinstance(templates, dict) else "{base}"
    frac_tpl = str(templates.get("fraction", "{den}/{num}")) if isinstance(templates, dict) else "{den}/{num}"
    unary_minus = str(terms.get("unary_minus", ""))
    minus_word = str(terms.get("-", " "))
    times_word = str(terms.get("×", " "))

    out = _POWER_2_RE.sub(lambda m: sq_tpl.format(base=m.group(1)), out)
    out = _POWER_3_RE.sub(lambda m: cb_tpl.format(base=m.group(1)), out)
    out = _SIMPLE_FRAC_RE.sub(lambda m: frac_tpl.format(num=m.group(1), den=m.group(2)), out)
    out = _FUNC_CALL_RE.sub(lambda m: f" {m.group(1)} {m.group(2).replace(',', ' ')} ", out)
    out = _PAREN_TOKEN_RE.sub(r" \1 ", out)
    out = _BINARY_MINUS_RE.sub(f" {minus_word} ", out)
    if unary_minus:
        out = _UNARY_MINUS_RE.sub(unary_minus, out)
    out = _BARE_STAR_RE.sub(f" {times_word} ", out)
    out = _BARE_OP_RE.sub(lambda m: f" {terms.get(m.group(1), ' ')} ", out)
    out = _NUM_VAR_RE.sub(r"\1 \2", out)
    out = _DUNHAO_LATIN_RE.sub("，", out)
    if verbalize_numbers:
        out = _verbalize_zh_numbers(out)
    return _MULTI_SPACE_RE.sub(" ", out).strip()


def local_sherpa_tts_engine(
    model_dir: Path | None,
    *,
    zipvoice_dir: Path | None = None,
    num_threads: int = 8,
    repo_root: Path = APP_ROOT,
    loader: Any | None = None,
    zipvoice_loader: Any | None = None,
) -> SpeechEngine:
    """Create a streaming SpeechEngine: zero-shot ZipVoice for studio-ref tutors, Kokoro fallback."""

    async def synthesize(text: str, voice: VoiceSpec) -> AsyncIterator[EngineAudioChunk]:
        cleaned = prepare_kokoro_text(text, verbalize_numbers=True)
        if not cleaned:
            raise SpeechSynthesisError("local_sherpa_tts", "Text is required for speech synthesis.")

        char_id = voice.options.get("_character_id")
        character_id = char_id if isinstance(char_id, str) else None
        speed = max(0.6, min(1.8, float(voice.rate)))

        studio_ref: StudioVoiceReference | None = None
        use_zipvoice = (
            (zipvoice_loader is not None or zipvoice_dir is not None)
            and not _is_explicit_kokoro_speaker(voice.voice_id)
        )
        if use_zipvoice:
            studio_ref = resolve_studio_voice_reference(
                voice.voice_id if voice.voice_id and voice.voice_id.lower() not in {"auto", "default"} else character_id,
                character_id=character_id,
                options=voice.options,
                allow_plain_match=True,
                repo_root=repo_root,
            )
            if studio_ref is not None and not studio_ref.audio_path(repo_root).is_file():
                studio_ref = None

        if studio_ref is not None and (zipvoice_loader is not None or zipvoice_dir is not None):
            if zipvoice_loader is not None:
                tts, lock = await asyncio.to_thread(zipvoice_loader)
            else:
                assert zipvoice_dir is not None
                tts, lock = await asyncio.to_thread(_load_zipvoice_tts, zipvoice_dir, num_threads)
            ref_samples, ref_sr = await asyncio.to_thread(_load_ref_wav, studio_ref, repo_root)
            prompt_text = studio_ref.prompt_text
            sid = None
        else:
            if loader is not None:
                tts, lock = await asyncio.to_thread(loader)
            elif model_dir is not None:
                tts, lock = await asyncio.to_thread(_load_offline_tts, model_dir, num_threads)
            else:
                raise SpeechSynthesisError("local_sherpa_tts", "Local Kokoro TTS model files are missing.")
            sid = resolve_sherpa_speaker_id(voice.voice_id, character_id=character_id)
            max_speakers = int(getattr(tts, "num_speakers", 0) or 0)
            if max_speakers > 0 and sid >= max_speakers:
                sid = min(3, max_speakers - 1)
            ref_samples, ref_sr, prompt_text = None, DEFAULT_SAMPLE_RATE_HZ, ""

        sample_rate = int(getattr(tts, "sample_rate", DEFAULT_SAMPLE_RATE_HZ) or DEFAULT_SAMPLE_RATE_HZ)
        clauses = split_kokoro_clauses(cleaned)
        loop = asyncio.get_running_loop()
        out_queue: asyncio.Queue[tuple[bytes, list[dict[str, object]] | None] | BaseException | object] = asyncio.Queue()
        cancel_flag = threading.Event()

        def _enqueue(item: tuple[bytes, list[dict[str, object]] | None] | BaseException | object) -> None:
            if not loop.is_closed():
                with suppress(RuntimeError):
                    loop.call_soon_threadsafe(out_queue.put_nowait, item)

        def _produce() -> None:
            cumulative_ms = 0.0
            try:
                with lock:
                    for clause_idx, clause in enumerate(clauses):
                        if cancel_flag.is_set():
                            return
                        clause_chunks: list[bytes] = []
                        clause_samples = 0

                        def _callback(chunk_samples: Any, _progress: float) -> int:
                            nonlocal clause_samples
                            if cancel_flag.is_set():
                                return 0
                            pcm = normalize_to_pcm16(chunk_samples, sample_rate=sample_rate)
                            if pcm:
                                clause_samples += len(pcm) // 2
                                clause_chunks.append(pcm)
                            return 1

                        if ref_samples is not None:
                            generated = tts.generate(
                                clause,
                                prompt_text=prompt_text,
                                prompt_samples=ref_samples,
                                sample_rate=ref_sr,
                                speed=speed,
                                num_steps=4,
                                callback=_callback,
                            )
                        else:
                            generated = tts.generate(clause, sid=sid or 0, speed=speed, callback=_callback)

                        if clause_samples == 0 and getattr(generated, "samples", None) is not None:
                            pcm = normalize_to_pcm16(generated.samples, sample_rate=sample_rate)
                            if pcm:
                                clause_samples += len(pcm) // 2
                                clause_chunks.append(pcm)

                        if clause_samples == 0:
                            continue

                        clause_duration_ms = (clause_samples / max(1, sample_rate)) * 1000.0
                        timings = estimate_word_timings(
                            clause,
                            clause_duration_ms,
                            start_offset_ms=cumulative_ms,
                        )
                        clause_pcm = b"".join(clause_chunks)
                        pause_ms = 0.0
                        if clause_idx < len(clauses) - 1:
                            pause_ms = 110.0 if clause[-1] in _STRONG_PUNCT else 65.0
                            pause_samples = int(round(sample_rate * (pause_ms / 1000.0)))
                            if pause_samples > 0:
                                clause_pcm += b"\x00\x00" * pause_samples
                        cumulative_ms += clause_duration_ms + pause_ms
                        _enqueue((clause_pcm, timings or None))
            except BaseException as exc:
                _enqueue(exc)
            finally:
                _enqueue(_END_SENTINEL)

        worker = asyncio.create_task(asyncio.to_thread(_produce))
        yielded = False
        try:
            while True:
                item = await out_queue.get()
                if item is _END_SENTINEL:
                    break
                if isinstance(item, BaseException):
                    raise SpeechSynthesisError(
                        "local_sherpa_tts",
                        "Local neural TTS synthesis failed.",
                    ) from item
                if isinstance(item, tuple):
                    pcm_blob, clause_timings = item
                    if pcm_blob:
                        first_piece = True
                        for offset in range(0, len(pcm_blob), _PCM_CHUNK_BYTES):
                            piece = pcm_blob[offset:offset + _PCM_CHUNK_BYTES]
                            if piece:
                                yielded = True
                                yield EngineAudioChunk(
                                    piece,
                                    sample_rate,
                                    word_timings=clause_timings if first_piece else None,
                                )
                                first_piece = False
            await worker
        except asyncio.CancelledError:
            cancel_flag.set()
            raise
        finally:
            cancel_flag.set()
            if not worker.done():
                worker.cancel()

        if not yielded:
            raise SpeechSynthesisError("local_sherpa_tts", "Local neural TTS returned no audio.")

    return SpeechEngine(
        name="local_sherpa_tts",
        format="pcm_s16le",
        synthesize=synthesize,
        sample_rate_hz=DEFAULT_SAMPLE_RATE_HZ,
    )
