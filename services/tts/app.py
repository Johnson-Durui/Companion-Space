from __future__ import annotations

import asyncio
import json
import logging
import multiprocessing
import os
import queue
from collections import OrderedDict
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable, Literal
from uuid import uuid4

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator

MODEL_ID = "qwen3-tts-0.6b-customvoice"
SOURCE_MODEL_ID = "Qwen/Qwen3-TTS-12Hz-0.6B-CustomVoice"
MODEL_REVISION = "85e237c12c027371202489a0ec509ded67b5e4b5"
SAMPLE_RATE = 24_000
SPEAKERS = ("Vivian", "Serena", "Uncle_Fu", "Dylan", "Eric")
VOICE_ALIASES = {
    "default": "Vivian",
    "auto": "Vivian",
    "nova": "Vivian",
    "Chelsie": "Vivian",
    "chelsie": "Vivian",
    "Cherry": "Serena",
    "cherry": "Serena",
    "Ethan": "Dylan",
    "ethan": "Dylan",
    "mika-soft-cn": "Vivian",
    "mio-stage-cn": "Serena",
    "rei-midnight": "Dylan",
    "aki-genki-cn": "Eric",
}
_REF_FALLBACK_SPEAKERS = {
    "xuechuan": "Dylan",
    "shenyan": "Uncle_Fu",
    "qingheng": "Eric",
    "lingyao": "Dylan",
    "xiaxingye": "Eric",
    "guqingyan": "Uncle_Fu",
    "lanyue": "Serena",
    "chutang": "Vivian",
    "lanyin": "Serena",
    "tangling": "Vivian",
    "lumian": "Vivian",
    "sufeiyu": "Serena",
}
_BASE_PRESET_REF_SLUGS = {
    "Vivian": "lumian",
    "Serena": "chutang",
    "Dylan": "xuechuan",
    "Eric": "xiaxingye",
    "Uncle_Fu": "shenyan",
}
_PROMPT_CACHE_MAXSIZE = 32
_SPEED_STRETCH_DEADZONE = 0.18
_REPO_ROOT = Path(__file__).resolve().parents[2]
_VOICES_ROOT = (_REPO_ROOT / "assets" / "avatars" / "voices").resolve()


def active_source_model_id() -> str:
    return os.getenv("TTS_SOURCE_MODEL_ID", "").strip() or SOURCE_MODEL_ID


def active_model_revision() -> str | None:
    explicit = os.getenv("TTS_MODEL_REVISION", "").strip()
    if explicit:
        return explicit
    if active_source_model_id() == SOURCE_MODEL_ID:
        return MODEL_REVISION
    return None


def _safe_ref_audio_path(raw_path: str | None) -> str | None:
    if not raw_path or not raw_path.strip():
        return None
    try:
        candidate = Path(raw_path.strip()).resolve()
        if not candidate.is_relative_to(_VOICES_ROOT) or not candidate.is_file():
            return None
        return str(candidate)
    except (OSError, ValueError):
        return None


@lru_cache(maxsize=1)
def _studio_voice_refs() -> dict[str, tuple[str, str, str]]:
    """Map ref tokens (ref_<slug>, tutor-<slug>) -> (abs_wav_path, prompt_text, fallback_speaker)."""
    manifest = _REPO_ROOT / "assets" / "avatars" / "voices" / "voices_manifest.json"
    if not manifest.is_file():
        return {}
    try:
        entries = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(entries, list):
        return {}
    mapping: dict[str, tuple[str, str, str]] = {}
    for item in entries:
        if not isinstance(item, dict):
            continue
        slug = str(item.get("slug") or "").strip().lower()
        char_id = str(item.get("id") or "").strip().lower()
        rel_wav = str(item.get("ref_audio_24k") or "").strip()
        prompt = str(item.get("prompt_text") or "").strip()
        if not (slug and rel_wav):
            continue
        wav_path = (_REPO_ROOT / rel_wav).resolve()
        if not wav_path.is_file():
            continue
        fallback = _REF_FALLBACK_SPEAKERS.get(slug, "Vivian")
        record = (str(wav_path), prompt, fallback)
        for key in (f"ref_{slug}", f"ref:{slug}", char_id, slug):
            if key:
                mapping[key] = record
    return mapping


def resolve_studio_ref(voice: str) -> tuple[str, str, str] | None:
    return _studio_voice_refs().get(voice.strip().lower())

Emotion = Literal[
    "neutral", "warm", "cheerful", "curious", "focused", "playful", "concerned"
]


@dataclass(frozen=True)
class EmotionProfile:
    speed_multiplier: float
    instruct: str


EMOTION_PROFILES: dict[Emotion, EmotionProfile] = {
    "neutral": EmotionProfile(1.00, "自然平稳，语气克制。"),
    "warm": EmotionProfile(1.00, "温柔亲切，节奏舒缓。"),
    "cheerful": EmotionProfile(1.06, "明快愉悦，带轻微笑意。"),
    "curious": EmotionProfile(1.03, "好奇轻快，句尾略微上扬。"),
    "focused": EmotionProfile(0.98, "清晰专注，节奏稳定。"),
    "playful": EmotionProfile(1.10, "俏皮活泼，带轻微笑意，避免夸张。"),
    "concerned": EmotionProfile(0.90, "关切温和，语速稍慢，避免沉重。"),
}

logger = logging.getLogger(__name__)
_WORKER_RESPONSE_TIMEOUT_SECONDS = 180.0
_WORKER_STARTUP_TIMEOUT_SECONDS = 1_800.0


class InferenceCancelledError(RuntimeError):
    """The active worker generation was retired before producing a response."""


class SpeechRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model: str
    input: str = Field(min_length=1, max_length=320)
    voice: str
    speed: float = Field(default=1.0, ge=0.5, le=2.0)
    emotion: Emotion = "warm"
    response_format: str = "pcm"
    ref_audio_path: str | None = None
    prompt_text: str | None = None

    @field_validator("input")
    @classmethod
    def reject_blank_input(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("input must contain non-whitespace characters")
        return value

    @field_validator("model")
    @classmethod
    def require_model(cls, value: str) -> str:
        if value != MODEL_ID:
            raise ValueError(f"model must be {MODEL_ID}")
        return value

    @field_validator("voice")
    @classmethod
    def require_known_voice(cls, value: str) -> str:
        if value not in SPEAKERS and value not in VOICE_ALIASES and resolve_studio_ref(value) is None:
            raise ValueError("voice must be an official preset speaker, supported alias, or studio reference")
        return value

    @field_validator("response_format")
    @classmethod
    def require_pcm(cls, value: str) -> str:
        if value != "pcm":
            raise ValueError("response_format must be pcm")
        return value


def _install_fast_code_predictor(tts_model: Any) -> None:
    """Replace HF GenerationMixin overhead in 15-step code_predictor with a bit-exact CUDA Graph loop."""
    try:
        import torch
        from transformers.cache_utils import Cache

        cp = tts_model.model.talker.code_predictor
        cfg = cp.config
        num_steps = int(cfg.num_code_groups) - 1
        if num_steps <= 0:
            return
        embed_layers = cp.model.get_input_embeddings()
        lm_heads = cp.lm_head
        proj = cp.small_to_mtp_projection
        core = cp.model
        first_param = next(cp.parameters())
        device = first_param.device
        dtype = first_param.dtype
        if device.type != "cuda":
            return
    except Exception:
        return

    max_cache_len = num_steps + 2

    class _FixedSlotKVCache(Cache):
        def __init__(self) -> None:
            super().__init__(layers=[])
            self._keys = [
                torch.zeros(
                    (1, cfg.num_key_value_heads, max_cache_len, cfg.head_dim),
                    device=device,
                    dtype=dtype,
                )
                for _ in range(cfg.num_hidden_layers)
            ]
            self._vals = [
                torch.zeros(
                    (1, cfg.num_key_value_heads, max_cache_len, cfg.head_dim),
                    device=device,
                    dtype=dtype,
                )
                for _ in range(cfg.num_hidden_layers)
            ]
            self._cursor = 0
            self._next_len = 0

        def begin_step(self, start_pos: int, seq_len: int) -> None:
            self._cursor = start_pos
            self._next_len = start_pos + seq_len

        def update(self, key_states: Any, value_states: Any, layer_idx: int, cache_kwargs: Any = None):
            start = self._cursor
            end = self._next_len
            self._keys[layer_idx][:, :, start:end, :].copy_(key_states)
            self._vals[layer_idx][:, :, start:end, :].copy_(value_states)
            return self._keys[layer_idx][:, :, :end, :], self._vals[layer_idx][:, :, :end, :]

        def get_seq_length(self, layer_idx: int = 0) -> int:
            return self._cursor

        def __len__(self) -> int:
            return len(self._keys)

    def _sample_next_token(
        logits: Any,
        *,
        do_sample: bool,
        temperature: float,
        top_k: int,
        top_p: float,
    ) -> Any:
        if not do_sample:
            return torch.argmax(logits, dim=-1, keepdim=True)
        if temperature and temperature != 1.0:
            logits = logits / temperature
        if top_k and 0 < top_k < logits.shape[-1]:
            top_vals, _ = torch.topk(logits, top_k, dim=-1)
            cutoff = top_vals[..., -1:]
            logits = logits.masked_fill(logits < cutoff, float("-inf"))
        if 0.0 < top_p < 1.0:
            sorted_logits, sorted_indices = torch.sort(logits, descending=True, dim=-1)
            probs = torch.softmax(sorted_logits, dim=-1)
            cumprobs = torch.cumsum(probs, dim=-1)
            remove = cumprobs > top_p
            remove[..., 1:] = remove[..., :-1].clone()
            remove[..., 0] = False
            sorted_logits = sorted_logits.masked_fill(remove, float("-inf"))
            logits = torch.full_like(logits, float("-inf")).scatter(-1, sorted_indices, sorted_logits)
        probs = torch.softmax(logits, dim=-1)
        return torch.multinomial(probs, num_samples=1)

    prefill_pos = torch.tensor([0, 1], device=device, dtype=torch.long)
    prefill_pos_2d = prefill_pos.unsqueeze(0)
    decode_pos = [torch.tensor([i + 2], device=device, dtype=torch.long) for i in range(num_steps - 1)]
    decode_pos_2d = [p.unsqueeze(0) for p in decode_pos]
    none_mask_dict = {"full_attention": None, "sliding_attention": None}

    def _run_steps(
        inputs_embeds: Any,
        kv_cache: _FixedSlotKVCache,
        *,
        do_sample: bool,
        temperature: float,
        top_k: int,
        top_p: float,
    ) -> Any:
        out_tokens = []
        kv_cache.begin_step(0, 2)
        emb = proj(inputs_embeds)
        out = core(
            inputs_embeds=emb,
            attention_mask=none_mask_dict,
            position_ids=prefill_pos_2d,
            past_key_values=kv_cache,
            use_cache=True,
            cache_position=prefill_pos,
            output_attentions=False,
            output_hidden_states=False,
        )
        logits = lm_heads[0](out.last_hidden_state[:, -1, :])
        tok = _sample_next_token(
            logits, do_sample=do_sample, temperature=temperature, top_k=top_k, top_p=top_p
        )
        out_tokens.append(tok)

        for step in range(1, num_steps):
            kv_cache.begin_step(step + 1, 1)
            emb = proj(embed_layers[step - 1](tok))
            out = core(
                inputs_embeds=emb,
                attention_mask=none_mask_dict,
                position_ids=decode_pos_2d[step - 1],
                past_key_values=kv_cache,
                use_cache=True,
                cache_position=decode_pos[step - 1],
                output_attentions=False,
                output_hidden_states=False,
            )
            logits = lm_heads[step](out.last_hidden_state[:, -1, :])
            tok = _sample_next_token(
                logits, do_sample=do_sample, temperature=temperature, top_k=top_k, top_p=top_p
            )
            out_tokens.append(tok)
        return torch.cat(out_tokens, dim=-1)

    graph_state: dict[tuple[bool, float, int, float], tuple[Any, Any, Any, _FixedSlotKVCache]] = {}
    orig_generate = cp.generate

    def fast_generate(
        *,
        inputs_embeds: Any,
        max_new_tokens: int | None = None,
        do_sample: bool = True,
        top_p: float = 1.0,
        top_k: int = 50,
        temperature: float = 0.9,
        **kwargs: Any,
    ) -> Any:
        if (
            not inputs_embeds.is_cuda
            or inputs_embeds.shape[0] != 1
            or inputs_embeds.shape[1] != 2
            or (max_new_tokens is not None and max_new_tokens != num_steps)
        ):
            return orig_generate(
                inputs_embeds=inputs_embeds,
                max_new_tokens=max_new_tokens,
                do_sample=do_sample,
                top_p=top_p,
                top_k=top_k,
                temperature=temperature,
                **kwargs,
            )
        key = (bool(do_sample), float(temperature or 1.0), int(top_k or 0), float(top_p or 1.0))
        entry = graph_state.get(key)
        if entry is None:
            static_in = inputs_embeds.clone()
            kv_cache = _FixedSlotKVCache()
            side_stream = torch.cuda.Stream()
            side_stream.wait_stream(torch.cuda.current_stream())
            with torch.cuda.stream(side_stream):
                for _ in range(2):
                    _ = _run_steps(
                        static_in,
                        kv_cache,
                        do_sample=key[0],
                        temperature=key[1],
                        top_k=key[2],
                        top_p=key[3],
                    )
            torch.cuda.current_stream().wait_stream(side_stream)
            graph = torch.cuda.CUDAGraph()
            with torch.cuda.graph(graph):
                static_out = _run_steps(
                    static_in,
                    kv_cache,
                    do_sample=key[0],
                    temperature=key[1],
                    top_k=key[2],
                    top_p=key[3],
                )
            entry = (graph, static_in, static_out, kv_cache)
            graph_state[key] = entry
        graph, static_in, static_out, _ = entry
        static_in.copy_(inputs_embeds)
        graph.replay()
        return SimpleNamespace(sequences=static_out.clone())

    cp.generate = fast_generate
    logger.info("Enabled CUDA Graph acceleration for Qwen3-TTS code_predictor")


def load_qwen_model() -> Any:
    import torch
    from huggingface_hub import snapshot_download
    from qwen_tts import Qwen3TTSModel

    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    requested = os.getenv("TTS_DEVICE", "auto").lower()
    use_cuda = requested != "cpu" and torch.cuda.is_available()
    if requested == "cuda" and not use_cuda:
        raise RuntimeError("TTS_DEVICE=cuda but CUDA is unavailable")

    source_model = active_source_model_id()
    revision = active_model_revision()
    download_kwargs: dict[str, Any] = {
        "repo_id": source_model,
        "cache_dir": os.getenv("TTS_MODEL_CACHE", "/models"),
    }
    if revision is not None:
        download_kwargs["revision"] = revision

    try:
        snapshot_path = snapshot_download(**download_kwargs)
    except OSError as exc:
        if getattr(exc, "winerror", None) != 1314:
            raise
        snapshot_path = snapshot_download(**download_kwargs)

    model = Qwen3TTSModel.from_pretrained(
        snapshot_path,
        local_files_only=True,
        device_map="cuda:0" if use_cuda else "cpu",
        dtype=torch.bfloat16 if use_cuda else torch.float32,
        attn_implementation="sdpa",
        use_safetensors=True,
    )
    if use_cuda and os.getenv("TTS_DISABLE_CUDA_GRAPH", "").strip().lower() not in {"1", "true", "yes"}:
        _install_fast_code_predictor(model)
    return model


def _get_or_create_clone_prompt(
    model: Any,
    prompt_cache: OrderedDict[tuple[str, str], Any],
    safe_ref: str,
    prompt_text: str,
) -> Any:
    cache_key = (safe_ref, prompt_text)
    cached = prompt_cache.get(cache_key)
    if cached is not None:
        prompt_cache.move_to_end(cache_key)
        return cached
    prompt_items = model.create_voice_clone_prompt(
        ref_audio=safe_ref,
        ref_text=prompt_text or None,
        x_vector_only_mode=not bool(prompt_text),
    )
    prompt_cache[cache_key] = prompt_items
    while len(prompt_cache) > _PROMPT_CACHE_MAXSIZE:
        prompt_cache.popitem(last=False)
    return prompt_items


def _generate_with_model(
    model: Any,
    *,
    text: str,
    speaker: str,
    instruct: str,
    ref_audio_path: str | None = None,
    prompt_text: str | None = None,
    prompt_cache: OrderedDict[tuple[str, str], Any] | None = None,
) -> tuple[Any, int]:
    safe_ref = _safe_ref_audio_path(ref_audio_path)
    clean_prompt = (prompt_text or "").strip()
    model_type = getattr(getattr(model, "model", model), "tts_model_type", None)
    is_base_model = str(model_type or "").lower() == "base"
    if safe_ref is None and is_base_model:
        fallback_slug = _BASE_PRESET_REF_SLUGS.get(speaker, "chutang")
        fallback_ref = resolve_studio_ref(fallback_slug)
        if fallback_ref is not None:
            safe_ref = _safe_ref_audio_path(fallback_ref[0])
            clean_prompt = fallback_ref[1].strip()
    can_clone = (
        safe_ref is not None
        and hasattr(model, "generate_voice_clone")
        and (model_type is None or is_base_model)
    )
    if can_clone:
        try:
            if prompt_cache is not None and hasattr(model, "create_voice_clone_prompt"):
                cached_prompt = _get_or_create_clone_prompt(
                    model, prompt_cache, safe_ref, clean_prompt
                )
                return model.generate_voice_clone(
                    text=text,
                    language="Chinese",
                    voice_clone_prompt=cached_prompt,
                )
            return model.generate_voice_clone(
                text=text,
                language="Chinese",
                ref_audio=safe_ref,
                ref_text=clean_prompt,
            )
        except (ValueError, NotImplementedError):
            logger.debug("Model does not support voice cloning; falling back to custom voice speaker %s", speaker)
    return model.generate_custom_voice(
        text=text,
        language="Chinese",
        speaker=speaker,
        instruct=instruct,
    )


def _model_worker(request_queue: Any, response_queue: Any) -> None:
    try:
        model = load_qwen_model()
    except Exception as exc:
        logger.exception("Qwen3-TTS worker failed during startup")
        response_queue.put(("startup", False, type(exc).__name__))
        return
    prompt_cache: OrderedDict[tuple[str, str], Any] = OrderedDict()
    # Warm up CUDA Graph and default studio voice prompt once before reporting ready
    try:
        model_type = getattr(getattr(model, "model", model), "tts_model_type", None)
        if str(model_type or "").lower() == "base":
            warmup_ref = resolve_studio_ref("tangling")
            if warmup_ref is not None:
                _generate_with_model(
                    model,
                    text="你好。",
                    speaker=warmup_ref[2],
                    instruct=EMOTION_PROFILES["warm"].instruct,
                    ref_audio_path=warmup_ref[0],
                    prompt_text=warmup_ref[1],
                    prompt_cache=prompt_cache,
                )
    except Exception:
        logger.debug("Optional startup warmup skipped", exc_info=True)
    response_queue.put(("startup", True, None))
    while True:
        job = request_queue.get()
        if job is None:
            return
        if len(job) == 7:
            job_id, text, speaker, speed, instruct, ref_audio_path, prompt_text = job
        else:
            job_id, text, speaker, speed, instruct = job
            ref_audio_path, prompt_text = None, None
        try:
            wavs, sample_rate = _generate_with_model(
                model,
                text=text,
                speaker=speaker,
                instruct=instruct,
                ref_audio_path=ref_audio_path,
                prompt_text=prompt_text,
                prompt_cache=prompt_cache,
            )
            response_queue.put(
                (job_id, True, to_pcm16(wavs[0], sample_rate, speed))
            )
        except Exception as exc:
            logger.exception("Qwen3-TTS worker synthesis failed")
            response_queue.put((job_id, False, type(exc).__name__))


@dataclass
class Runtime:
    loader: Callable[[], Any] | None = None

    def __post_init__(self) -> None:
        self.model: Any | None = None
        self.status = "loading"
        self.error: str | None = None
        self._load_lock = asyncio.Lock()
        # ponytail: one inference lock is intentional for the 8 GB target GPU.
        self._inference_lock = asyncio.Lock()
        self._worker: Any | None = None
        self._request_queue: Any | None = None
        self._response_queue: Any | None = None
        self._active_job_id: str | None = None
        self._active_job_worker: Any | None = None
        self._reset_lock = asyncio.Lock()
        self._stop_lock = asyncio.Lock()
        self._rewarm_task: asyncio.Task[None] | None = None
        self._cleanup_tasks: set[asyncio.Task[None]] = set()
        self._worker_stop_failed = False
        self._closing = False
        self._prompt_cache: OrderedDict[tuple[str, str], Any] = OrderedDict()

    async def load(self) -> None:
        async with self._load_lock:
            if self._closing or self.model is not None or self._worker_stop_failed:
                return
            self.status = "loading"
            self.error = None
            try:
                if self.loader is not None:
                    loaded_model = await asyncio.to_thread(self.loader)
                    if self._closing:
                        return
                    self.model = loaded_model
                else:
                    await self._start_worker()
                    if self._closing:
                        return
                    self.model = True
            except Exception as exc:
                logger.exception("Qwen3-TTS model loading failed")
                self.status = "error"
                self.error = type(exc).__name__
                return
            self.status = "ready"

    async def synthesize(
        self,
        request: SpeechRequest,
        *,
        inference_id: str | None = None,
    ) -> bytes:
        if self.model is None:
            await self.load()
        if self.model is None:
            raise RuntimeError(self.error or "model unavailable")

        studio_ref = resolve_studio_ref(request.voice)
        ref_audio_path = _safe_ref_audio_path(request.ref_audio_path) or (studio_ref[0] if studio_ref else None)
        prompt_text = request.prompt_text or (studio_ref[1] if studio_ref else None)
        if studio_ref is not None:
            speaker = studio_ref[2]
        else:
            speaker = VOICE_ALIASES.get(request.voice, request.voice)
        profile = EMOTION_PROFILES[request.emotion]
        speed = min(2.0, max(0.5, request.speed * profile.speed_multiplier))
        async with self._inference_lock:
            if self.loader is None:
                return await self._synthesize_in_worker(
                    text=request.input,
                    speaker=speaker,
                    speed=speed,
                    instruct=profile.instruct,
                    inference_id=inference_id,
                    ref_audio_path=ref_audio_path,
                    prompt_text=prompt_text,
                )
            wavs, sample_rate = await asyncio.to_thread(
                _generate_with_model,
                self.model,
                text=request.input,
                speaker=speaker,
                instruct=profile.instruct,
                ref_audio_path=ref_audio_path,
                prompt_text=prompt_text,
                prompt_cache=self._prompt_cache,
            )
            return await asyncio.to_thread(to_pcm16, wavs[0], sample_rate, speed)

    async def _start_worker(self) -> None:
        if self._worker_stop_failed:
            raise RuntimeError("Qwen worker stop failure requires process restart")
        await self._stop_worker()
        current_task = asyncio.current_task()
        pending_cleanups = tuple(
            task
            for task in self._cleanup_tasks
            if task is not current_task and not task.done()
        )
        if pending_cleanups:
            await asyncio.gather(*pending_cleanups, return_exceptions=True)
        if self._worker_stop_failed:
            raise RuntimeError("Qwen worker stop failure requires process restart")
        if self._closing:
            raise asyncio.CancelledError
        context = multiprocessing.get_context("spawn")
        request_queue = context.Queue(maxsize=1)
        response_queue = context.Queue(maxsize=1)
        worker = context.Process(
            target=_model_worker,
            args=(request_queue, response_queue),
            daemon=True,
        )
        self._request_queue = request_queue
        self._response_queue = response_queue
        self._worker = worker
        worker.start()
        try:
            _, ok, detail = await self._read_worker_response(
                worker=worker,
                response_queue=response_queue,
                timeout=_WORKER_STARTUP_TIMEOUT_SECONDS
            )
        except asyncio.CancelledError:
            await self._stop_worker(expected_worker=worker)
            raise
        except Exception:
            await self._stop_worker(expected_worker=worker)
            raise
        if not ok:
            await self._stop_worker(expected_worker=worker)
            raise RuntimeError(f"Qwen worker failed to start: {detail}")

    async def _synthesize_in_worker(
        self,
        *,
        text: str,
        speaker: str,
        speed: float,
        instruct: str,
        inference_id: str | None,
        ref_audio_path: str | None = None,
        prompt_text: str | None = None,
    ) -> bytes:
        if self._worker is None or not self._worker.is_alive():
            self.model = None
            await self.load()
        worker = self._worker
        request_queue = self._request_queue
        response_queue = self._response_queue
        if worker is None or request_queue is None or response_queue is None:
            raise RuntimeError("Qwen worker request queue is unavailable")
        job_id = inference_id or str(uuid4())
        self._active_job_id = job_id
        self._active_job_worker = worker
        if ref_audio_path:
            request_queue.put((job_id, text, speaker, speed, instruct, ref_audio_path, prompt_text))
        else:
            request_queue.put((job_id, text, speaker, speed, instruct))
        try:
            response_id, ok, payload = await self._read_worker_response(
                worker=worker,
                response_queue=response_queue,
                timeout=_WORKER_RESPONSE_TIMEOUT_SECONDS,
                job_id=job_id,
            )
        except asyncio.CancelledError:
            if self._active_job_id == job_id:
                await self._reset_worker_after_cancel(job_id, worker)
            raise
        except InferenceCancelledError:
            raise
        except Exception as exc:
            await self._recover_failed_worker(job_id, worker, type(exc).__name__)
            raise
        async with self._reset_lock:
            if (
                self._active_job_id != job_id
                or self._active_job_worker is not worker
            ):
                raise InferenceCancelledError("TTS inference was cancelled")
            self._active_job_id = None
            self._active_job_worker = None
        if response_id != job_id:
            raise RuntimeError("Qwen worker response ID mismatch")
        if not ok or not isinstance(payload, bytes):
            raise RuntimeError(f"Qwen worker synthesis failed: {payload}")
        return payload

    async def cancel(self, inference_id: str) -> bool:
        return await self._reset_worker_after_cancel(
            inference_id,
            self._active_job_worker,
        )

    async def _reset_worker_after_cancel(
        self,
        inference_id: str,
        worker: Any | None,
    ) -> bool:
        async with self._reset_lock:
            if (
                self._closing
                or not inference_id
                or self._active_job_id != inference_id
                or worker is None
                or self._active_job_worker is not worker
                or self._worker is not worker
            ):
                return False
            request_queue = self._request_queue
            response_queue = self._response_queue
            self._active_job_id = None
            self._active_job_worker = None
            self._worker = None
            self._request_queue = None
            self._response_queue = None
            self.model = None
            self.status = "loading"
            self.error = None
            cleanup_task = asyncio.create_task(
                self._cleanup_retired_generation(
                    worker,
                    request_queue,
                    response_queue,
                )
            )
            self._cleanup_tasks.add(cleanup_task)
            cleanup_task.add_done_callback(self._cleanup_task_done)
            return True

    def _cleanup_task_done(self, task: asyncio.Task[None]) -> None:
        self._cleanup_tasks.discard(task)
        if task.cancelled():
            return
        exception = task.exception()
        if exception is not None:
            logger.error(
                "Retired Qwen worker cleanup failed",
                exc_info=(type(exception), exception, exception.__traceback__),
            )

    async def _cleanup_retired_generation(
        self,
        worker: Any,
        request_queue: Any | None,
        response_queue: Any | None,
    ) -> None:
        try:
            await self._stop_generation(worker, request_queue, response_queue)
        except Exception as exc:
            self._mark_worker_stop_failed(exc)
            raise
        if not self._closing:
            self._schedule_rewarm()

    async def _recover_failed_worker(
        self,
        job_id: str,
        worker: Any,
        reason: str,
    ) -> None:
        async with self._reset_lock:
            if (
                self._active_job_id != job_id
                or self._active_job_worker is not worker
            ):
                return
            self._active_job_id = None
            self._active_job_worker = None
            await self._stop_worker(expected_worker=worker)
            self.model = None
            self.status = "error"
            self.error = reason
            self._schedule_rewarm()

    def _mark_worker_stop_failed(self, exception: Exception) -> None:
        self._worker_stop_failed = True
        self.model = None
        self.status = "error"
        self.error = type(exception).__name__

    def _schedule_rewarm(self) -> None:
        if self._closing or self._worker_stop_failed or (
            self._rewarm_task is not None and not self._rewarm_task.done()
        ):
            return

        async def rewarm() -> None:
            retry_delay = 1.0
            try:
                while (
                    not self._closing
                    and not self._worker_stop_failed
                    and self.model is None
                ):
                    await self.load()
                    if self.model is not None or self._closing:
                        return
                    await asyncio.sleep(retry_delay)
                    retry_delay = min(retry_delay * 2.0, 30.0)
            finally:
                if self._rewarm_task is asyncio.current_task():
                    self._rewarm_task = None

        self._rewarm_task = asyncio.create_task(rewarm())

    async def _read_worker_response(
        self,
        *,
        worker: Any,
        response_queue: Any,
        timeout: float,
        job_id: str | None = None,
    ) -> tuple[Any, bool, Any]:
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        while True:
            remaining = deadline - loop.time()
            if remaining <= 0:
                if job_id is not None and (
                    self._worker is not worker
                    or self._active_job_id != job_id
                    or self._active_job_worker is not worker
                ):
                    raise InferenceCancelledError("TTS inference was cancelled")
                raise RuntimeError("Qwen worker timed out")
            try:
                return response_queue.get_nowait()
            except queue.Empty:
                if not worker.is_alive():
                    if job_id is not None and (
                        self._worker is not worker
                        or self._active_job_id != job_id
                        or self._active_job_worker is not worker
                    ):
                        raise InferenceCancelledError("TTS inference was cancelled")
                    raise RuntimeError("Qwen worker exited unexpectedly")
                await asyncio.sleep(min(0.05, remaining))
            except (EOFError, OSError, ValueError) as exc:
                if job_id is not None and (
                    self._worker is not worker
                    or self._active_job_id != job_id
                    or self._active_job_worker is not worker
                ):
                    raise InferenceCancelledError(
                        "TTS inference was cancelled"
                    ) from exc
                raise RuntimeError("Qwen worker response queue failed") from exc

    async def _stop_worker(self, *, expected_worker: Any | None = None) -> None:
        if expected_worker is not None and self._worker is not expected_worker:
            return
        worker = self._worker
        request_queue = self._request_queue
        response_queue = self._response_queue
        self._worker = None
        self._request_queue = None
        self._response_queue = None
        self._active_job_id = None
        self._active_job_worker = None
        try:
            await self._stop_generation(worker, request_queue, response_queue)
        except Exception as exc:
            self._mark_worker_stop_failed(exc)
            raise

    async def _stop_generation(
        self,
        worker: Any | None,
        request_queue: Any | None,
        response_queue: Any | None,
    ) -> None:
        async with self._stop_lock:
            stop_task = asyncio.create_task(
                asyncio.to_thread(
                    self._stop_generation_sync,
                    worker,
                    request_queue,
                    response_queue,
                )
            )
            try:
                await asyncio.shield(stop_task)
            except asyncio.CancelledError:
                await stop_task
                raise

    @staticmethod
    def _stop_generation_sync(
        worker: Any | None,
        request_queue: Any | None,
        response_queue: Any | None,
    ) -> None:
        try:
            if worker is not None:
                if worker.is_alive():
                    worker.terminate()
                    worker.join(timeout=5)
                if worker.is_alive():
                    worker.kill()
                    worker.join(timeout=5)
                if worker.is_alive():
                    raise RuntimeError("Qwen worker remained alive after kill")
                with suppress(Exception):
                    worker.close()
        finally:
            for active_queue in (request_queue, response_queue):
                if active_queue is not None:
                    with suppress(Exception):
                        active_queue.close()
                    with suppress(Exception):
                        active_queue.cancel_join_thread()

    async def aclose(self) -> None:
        async with self._reset_lock:
            self._closing = True
            rewarm_task = self._rewarm_task
            self._rewarm_task = None
            cleanup_tasks = tuple(self._cleanup_tasks)
        if rewarm_task is not None:
            rewarm_task.cancel()
            with suppress(asyncio.CancelledError):
                await rewarm_task
        cleanup_cancelled = False
        if cleanup_tasks:
            cleanup_wait = asyncio.gather(*cleanup_tasks, return_exceptions=True)
            try:
                await asyncio.shield(cleanup_wait)
            except asyncio.CancelledError:
                await cleanup_wait
                cleanup_cancelled = True
        async with self._reset_lock:
            await self._stop_worker()
            self.model = None
        if cleanup_cancelled:
            raise asyncio.CancelledError

    def start(self) -> None:
        self._schedule_rewarm()

    def is_ready(self) -> bool:
        if self.status != "ready" or self.model is None:
            return False
        if self.loader is not None:
            return True
        return self._worker is not None and self._worker.is_alive()


def to_pcm16(wav: Any, sample_rate: int, speed: float) -> bytes:
    import numpy as np

    audio = np.asarray(wav, dtype=np.float32).squeeze()
    if audio.ndim != 1 or audio.size == 0:
        raise ValueError("model returned empty or non-mono audio")
    if not np.isfinite(audio).all():
        raise ValueError("model returned non-finite audio")
    needs_stretch = abs(speed - 1.0) > _SPEED_STRETCH_DEADZONE
    if sample_rate != SAMPLE_RATE or needs_stretch:
        import librosa

        if sample_rate != SAMPLE_RATE:
            audio = librosa.resample(audio, orig_sr=sample_rate, target_sr=SAMPLE_RATE)
        if needs_stretch:
            audio = librosa.effects.time_stretch(y=audio, rate=speed, n_fft=512, hop_length=128)
    if audio.size == 0 or not np.isfinite(audio).all():
        raise ValueError("audio processing returned invalid audio")
    if audio.size >= 480:
        audio = audio.copy()
        fade_len = min(int(SAMPLE_RATE * 0.005), audio.size // 8)
        if fade_len > 1:
            ramp = np.linspace(0.0, 1.0, fade_len, dtype=np.float32)
            audio[:fade_len] *= ramp
            audio[-fade_len:] *= ramp[::-1]
    audio = np.clip(audio, -1.0, 1.0)
    return (audio * 32767.0).round().astype("<i2").tobytes()


def create_app(runtime: Runtime | None = None) -> FastAPI:
    active_runtime = runtime or Runtime()

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        active_runtime.start()
        try:
            yield
        finally:
            await active_runtime.aclose()

    app = FastAPI(title="Companion Space Qwen3-TTS", lifespan=lifespan)

    @app.get("/healthz")
    async def healthz() -> Response:
        if active_runtime.status == "ready" and not active_runtime.is_ready():
            active_runtime.model = None
            active_runtime.status = "error"
            active_runtime.error = "WorkerExited"
            active_runtime._schedule_rewarm()
        body = {"status": active_runtime.status, "model": MODEL_ID}
        if active_runtime.error:
            body["error"] = active_runtime.error
        return JSONResponse(body, status_code=200 if active_runtime.status == "ready" else 503)

    @app.get("/v1/models")
    async def models() -> dict[str, Any]:
        return {
            "object": "list",
            "data": [{
                "id": MODEL_ID,
                "object": "model",
                "owned_by": "Qwen",
                "source_model": active_source_model_id(),
                "revision": active_model_revision(),
                "speakers": list(SPEAKERS),
            }],
        }

    @app.post("/v1/audio/speech")
    async def speech(
        request: SpeechRequest,
        client_request: Request,
        inference_id: str | None = Header(default=None, alias="X-Inference-ID"),
    ) -> Response:
        synthesis_task = asyncio.create_task(
            active_runtime.synthesize(request, inference_id=inference_id)
        )
        try:
            while not synthesis_task.done():
                if await client_request.is_disconnected():
                    synthesis_task.cancel()
                    with suppress(asyncio.CancelledError):
                        await synthesis_task
                    raise HTTPException(status_code=499, detail="TTS request was cancelled")
                await asyncio.sleep(0.05)
            pcm = await synthesis_task
        except InferenceCancelledError as exc:
            raise HTTPException(status_code=499, detail="TTS request was cancelled") from exc
        except RuntimeError as exc:
            raise HTTPException(status_code=503, detail="TTS model is unavailable") from exc
        except (IndexError, TypeError, ValueError) as exc:
            raise HTTPException(status_code=500, detail="TTS produced invalid audio") from exc
        return Response(
            pcm,
            media_type="application/octet-stream",
            headers={
                "X-Audio-Format": "pcm_s16le",
                "X-Audio-Channels": "1",
                "X-Audio-Sample-Rate": str(SAMPLE_RATE),
            },
        )

    @app.delete("/v1/audio/speech/{inference_id}", status_code=204)
    async def cancel_speech(inference_id: str) -> Response:
        if not await active_runtime.cancel(inference_id):
            raise HTTPException(status_code=404, detail="TTS inference is not active")
        return Response(status_code=204)

    return app


app = create_app()
