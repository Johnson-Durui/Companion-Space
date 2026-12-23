from __future__ import annotations

import asyncio
import hashlib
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
    "luzhixing": "Dylan",
    "yuwanci": "Serena",
    "jimingge": "Vivian",
}
_BASE_PRESET_REF_SLUGS = {
    "Vivian": "jimingge",
    "Serena": "yuwanci",
    "Dylan": "luzhixing",
    "Eric": "luzhixing",
    "Uncle_Fu": "luzhixing",
}
_PROMPT_CACHE_MAXSIZE = 32
_AUDIO_CACHE_BYTES = 24 * 1024 * 1024
_SPEED_STRETCH_DEADZONE = 0.18
_REPO_ROOT = Path(__file__).resolve().parents[2]
_VOICES_ROOT = (_REPO_ROOT / "assets" / "avatars" / "voices").resolve()


def active_source_model_id() -> str:
    return os.getenv("TTS_SOURCE_MODEL_ID", "").strip() or SOURCE_MODEL_ID


def local_files_only() -> bool:
    return any(
        os.getenv(name, "").strip().lower() in {"1", "true", "yes", "on"}
        for name in ("TTS_LOCAL_FILES_ONLY", "COMPANION_OFFLINE", "HF_HUB_OFFLINE")
    )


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
        logger.warning(
            "CUDA Graph code_predictor acceleration unavailable; falling back to eager mode",
            exc_info=True,
        )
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


def _install_fast_talker(tts_model: Any) -> None:
    """Fuse 15-step code_predictor + 28-layer talker decode into a single CUDA Graph with static KV cache."""
    try:
        import torch
        import torch.nn.functional as F

        talker = tts_model.model.talker
        cfg = talker.config
        cp = talker.code_predictor
        cp_cfg = cp.config
        first_param = next(talker.parameters())
        device = first_param.device
        dtype = first_param.dtype
        if device.type != "cuda":
            return
        num_layers = int(cfg.num_hidden_layers)
        num_heads = int(cfg.num_attention_heads)
        num_kv_heads = int(cfg.num_key_value_heads)
        head_dim = int(getattr(cfg, "head_dim", cfg.hidden_size // num_heads))
        hidden_size = int(cfg.hidden_size)
        vocab_size = int(cfg.vocab_size)
        eos_default = int(cfg.codec_eos_token_id)
        rms_eps = float(cfg.rms_norm_eps)

        cp_layers = int(cp_cfg.num_hidden_layers)
        cp_heads = int(cp_cfg.num_attention_heads)
        cp_kv_heads = int(cp_cfg.num_key_value_heads)
        cp_head_dim = int(getattr(cp_cfg, "head_dim", cp_cfg.hidden_size // cp_heads))
        cp_hidden_size = int(cp_cfg.hidden_size)
        cp_rms_eps = float(cp_cfg.rms_norm_eps)
        cp_num_steps = int(cp_cfg.num_code_groups) - 1
        if num_layers <= 0 or cp_num_steps <= 0 or getattr(cfg, "sliding_window", None) is not None:
            return
    except Exception:
        logger.warning(
            "CUDA Graph talker acceleration unavailable; falling back to eager mode",
            exc_info=True,
        )
        return

    max_seq = int(os.getenv("TTS_FAST_TALKER_MAX_SEQ", "512") or "512")
    q_dim = num_heads * head_dim
    kv_dim = num_kv_heads * head_dim
    gqa_rep = num_heads // num_kv_heads
    attn_scale = head_dim ** -0.5

    cp_q_dim = cp_heads * cp_head_dim
    cp_kv_dim = cp_kv_heads * cp_head_dim
    cp_gqa_rep = cp_heads // cp_kv_heads
    cp_attn_scale = cp_head_dim ** -0.5

    def _pack_layers(layers: Any) -> list[tuple[Any, ...]]:
        packed = []
        for layer in layers:
            attn = layer.self_attn
            mlp = layer.mlp
            qkv_w = torch.cat(
                [attn.q_proj.weight.data, attn.k_proj.weight.data, attn.v_proj.weight.data],
                dim=0,
            ).contiguous()
            qkv_b = (
                torch.cat(
                    [attn.q_proj.bias.data, attn.k_proj.bias.data, attn.v_proj.bias.data],
                    dim=0,
                ).contiguous()
                if attn.q_proj.bias is not None
                else None
            )
            gu_w = torch.cat([mlp.gate_proj.weight.data, mlp.up_proj.weight.data], dim=0).contiguous()
            packed.append(
                (
                    layer.input_layernorm.weight.data,
                    qkv_w,
                    qkv_b,
                    attn.q_norm.weight.data,
                    attn.k_norm.weight.data,
                    attn.o_proj.weight.data,
                    attn.o_proj.bias.data if attn.o_proj.bias is not None else None,
                    layer.post_attention_layernorm.weight.data,
                    gu_w,
                    mlp.down_proj.weight.data,
                    int(mlp.gate_proj.weight.shape[0]),
                )
            )
        return packed

    def _rms_norm_exact(x: Any, weight: Any, eps: float) -> Any:
        return F.rms_norm(x, (x.shape[-1],), weight, eps)

    def _rotate_half(x: Any) -> Any:
        half = x.shape[-1] // 2
        return torch.cat((-x[..., half:], x[..., :half]), dim=-1)

    with torch.inference_mode():
        talker_packed = _pack_layers(talker.model.layers)
        talker_norm_w = talker.model.norm.weight.data
        cp_packed = _pack_layers(cp.model.layers)
        cp_norm_w = cp.model.norm.weight.data

        pos_1d = torch.arange(max_seq, device=device, dtype=torch.long)
        pos_3d = pos_1d.view(1, 1, max_seq).expand(3, 1, max_seq)
        dummy_t = torch.empty((1, max_seq, hidden_size), device=device, dtype=dtype)
        cos3, sin3 = talker.model.rotary_emb(dummy_t, pos_3d)
        if not (torch.equal(cos3[0], cos3[1]) and torch.equal(cos3[0], cos3[2])):
            return
        talker_cos = cos3[0].unsqueeze(1).contiguous()
        talker_sin = sin3[0].unsqueeze(1).contiguous()

        cp_max = cp_num_steps + 3
        cp_pos = torch.arange(cp_max, device=device, dtype=torch.long).unsqueeze(0)
        dummy_cp = torch.empty((1, cp_max, cp_hidden_size), device=device, dtype=dtype)
        cp_cos, cp_sin = cp.model.rotary_emb(dummy_cp, cp_pos)
        cp_cos = cp_cos.unsqueeze(1).contiguous()
        cp_sin = cp_sin.unsqueeze(1).contiguous()

        k_cache = torch.zeros((num_layers, 1, num_kv_heads, max_seq, head_dim), device=device, dtype=dtype)
        v_cache = torch.zeros((num_layers, 1, num_kv_heads, max_seq, head_dim), device=device, dtype=dtype)
        attn_mask_buf = torch.full((1, 1, 1, max_seq), float("-inf"), device=device, dtype=dtype)
        slot_idx = torch.zeros((1,), device=device, dtype=torch.long)

        cp_k_cache = torch.zeros((cp_layers, 1, cp_kv_heads, cp_num_steps + 2, cp_head_dim), device=device, dtype=dtype)
        cp_v_cache = torch.zeros((cp_layers, 1, cp_kv_heads, cp_num_steps + 2, cp_head_dim), device=device, dtype=dtype)

        static_past_hidden = torch.zeros((1, 1, hidden_size), device=device, dtype=dtype)
        static_tok0 = torch.zeros((1, 1), device=device, dtype=torch.long)
        static_text_embed = torch.zeros((1, 1, hidden_size), device=device, dtype=dtype)
        static_seen_mask = torch.zeros((1, vocab_size), device=device, dtype=torch.bool)
        static_suppress_mask = torch.zeros((1, vocab_size), device=device, dtype=torch.bool)
        static_eos_bias = torch.zeros((1,), device=device, dtype=torch.float32)
        codes_buf = torch.empty((max_seq, cp_num_steps + 1), device=device, dtype=torch.long)
        tok_hist = torch.empty((max_seq,), device=device, dtype=torch.long)
        pos_range = torch.arange(max_seq, device=device, dtype=torch.long)
        zero_attn = torch.zeros((1, 1, 1, 1), device=device, dtype=dtype)
        zero_bias = torch.zeros((1,), device=device, dtype=torch.float32)
        neg_inf_bias = torch.tensor([float("-inf")], device=device, dtype=torch.float32)
        dummy_hidden_marker = torch.zeros((1, 1, 1), device=device, dtype=dtype)

        default_suppress_mask = torch.zeros((1, vocab_size), device=device, dtype=torch.bool)
        for idx_tok in range(max(0, vocab_size - 1024), vocab_size):
            if idx_tok != eos_default:
                default_suppress_mask[0, idx_tok] = True

    talker_embed = talker.get_input_embeddings()
    talker_codec_head = talker.codec_head
    cp_embed_layers = cp.model.get_input_embeddings()
    cp_lm_heads = cp.lm_head
    cp_proj = cp.small_to_mtp_projection

    def _sample_gumbel(
        logits: Any,
        *,
        do_sample: bool,
        temperature: float,
        top_k: int,
        top_p: float,
    ) -> Any:
        if not do_sample:
            return torch.argmax(logits, dim=-1, keepdim=True)
        scores = logits.float()
        if temperature and temperature != 1.0:
            scores = scores / temperature
        if top_k and 0 < top_k < scores.shape[-1]:
            top_vals, top_idx = torch.topk(scores, top_k, dim=-1)
            if 0.0 < top_p < 1.0:
                sorted_vals, order = torch.sort(top_vals, descending=True, dim=-1)
                probs = torch.softmax(sorted_vals, dim=-1)
                cumprobs = torch.cumsum(probs, dim=-1)
                remove = cumprobs > top_p
                remove[..., 1:] = remove[..., :-1].clone()
                remove[..., 0] = False
                sorted_vals = sorted_vals.masked_fill(remove, float("-inf"))
                uniform = torch.empty_like(sorted_vals).uniform_(1e-6, 1.0 - 1e-6)
                pick = torch.argmax(sorted_vals - torch.log(-torch.log(uniform)), dim=-1, keepdim=True)
                return top_idx.gather(-1, order.gather(-1, pick))
            uniform = torch.empty_like(top_vals).uniform_(1e-6, 1.0 - 1e-6)
            pick = torch.argmax(top_vals - torch.log(-torch.log(uniform)), dim=-1, keepdim=True)
            return top_idx.gather(-1, pick)
        if 0.0 < top_p < 1.0:
            sorted_logits, sorted_indices = torch.sort(scores, descending=True, dim=-1)
            probs = torch.softmax(sorted_logits, dim=-1)
            cumprobs = torch.cumsum(probs, dim=-1)
            remove = cumprobs > top_p
            remove[..., 1:] = remove[..., :-1].clone()
            remove[..., 0] = False
            sorted_logits = sorted_logits.masked_fill(remove, float("-inf"))
            uniform = torch.empty_like(sorted_logits).uniform_(1e-6, 1.0 - 1e-6)
            pick = torch.argmax(sorted_logits - torch.log(-torch.log(uniform)), dim=-1, keepdim=True)
            return sorted_indices.gather(-1, pick)
        uniform = torch.empty_like(scores).uniform_(1e-6, 1.0 - 1e-6)
        gumbel = -torch.log(-torch.log(uniform))
        return torch.argmax(scores + gumbel, dim=-1, keepdim=True)

    def _run_prefill(inputs_embeds: Any) -> tuple[Any, Any, int]:
        seq_len = int(inputs_embeds.shape[1])
        cos = talker_cos[:, :, :seq_len, :]
        sin = talker_sin[:, :, :seq_len, :]
        hidden = inputs_embeds
        for idx, (in_w, qkv_w, qkv_b, qn_w, kn_w, o_w, o_b, post_w, gu_w, down_w, inter_sz) in enumerate(
            talker_packed
        ):
            h = _rms_norm_exact(hidden, in_w, rms_eps)
            qkv = F.linear(h, qkv_w, qkv_b)
            q, k, v = qkv.split((q_dim, kv_dim, kv_dim), dim=-1)
            q = _rms_norm_exact(q.view(1, seq_len, num_heads, head_dim), qn_w, rms_eps).transpose(1, 2)
            k = _rms_norm_exact(k.view(1, seq_len, num_kv_heads, head_dim), kn_w, rms_eps).transpose(1, 2)
            v = v.view(1, seq_len, num_kv_heads, head_dim).transpose(1, 2)
            q = (q * cos) + (_rotate_half(q) * sin)
            k = (k * cos) + (_rotate_half(k) * sin)
            k_cache[idx, :, :, :seq_len, :].copy_(k)
            v_cache[idx, :, :, :seq_len, :].copy_(v)
            out = F.scaled_dot_product_attention(q, k, v, is_causal=True, enable_gqa=(gqa_rep > 1))
            hidden = hidden + F.linear(out.transpose(1, 2).reshape(1, seq_len, q_dim), o_w, o_b)
            h2 = _rms_norm_exact(hidden, post_w, rms_eps)
            gu = F.linear(h2, gu_w)
            g, u = gu.split((inter_sz, inter_sz), dim=-1)
            hidden = hidden + F.linear(F.silu(g) * u, down_w)
        hidden = _rms_norm_exact(hidden, talker_norm_w, rms_eps)
        last_hidden = hidden[:, -1:, :]
        logits = talker_codec_head(last_hidden[:, 0, :])
        return last_hidden, logits, seq_len

    def _run_fused_step(
        *,
        do_sample: bool,
        temperature: float,
        top_k: int,
        top_p: float,
        repetition_penalty: float,
        eos_id: int,
        sub_do_sample: bool,
        sub_temperature: float,
        sub_top_k: int,
        sub_top_p: float,
    ) -> tuple[Any, Any]:
        # Part 1: 15-step code_predictor with static KV cache and direct BMM GQA
        last_id_hidden = talker_embed(static_tok0)
        hidden = cp_proj(torch.cat((static_past_hidden, last_id_hidden), dim=1))
        cos2 = cp_cos[:, :, :2, :]
        sin2 = cp_sin[:, :, :2, :]
        for idx, (in_w, qkv_w, qkv_b, qn_w, kn_w, o_w, o_b, post_w, gu_w, down_w, inter_sz) in enumerate(cp_packed):
            h = _rms_norm_exact(hidden, in_w, cp_rms_eps)
            qkv = F.linear(h, qkv_w, qkv_b)
            q, k, v = qkv.split((cp_q_dim, cp_kv_dim, cp_kv_dim), dim=-1)
            q = _rms_norm_exact(q.view(1, 2, cp_heads, cp_head_dim), qn_w, cp_rms_eps).transpose(1, 2)
            k = _rms_norm_exact(k.view(1, 2, cp_kv_heads, cp_head_dim), kn_w, cp_rms_eps).transpose(1, 2)
            v = v.view(1, 2, cp_kv_heads, cp_head_dim).transpose(1, 2)
            q = (q * cos2) + (_rotate_half(q) * sin2)
            k = (k * cos2) + (_rotate_half(k) * sin2)
            cp_k_cache[idx, :, :, :2, :].copy_(k)
            cp_v_cache[idx, :, :, :2, :].copy_(v)
            out = F.scaled_dot_product_attention(q, k, v, is_causal=True, enable_gqa=(cp_gqa_rep > 1))
            hidden = hidden + F.linear(out.transpose(1, 2).reshape(1, 2, cp_q_dim), o_w, o_b)
            h2 = _rms_norm_exact(hidden, post_w, cp_rms_eps)
            gu = F.linear(h2, gu_w)
            g, u = gu.split((inter_sz, inter_sz), dim=-1)
            hidden = hidden + F.linear(F.silu(g) * u, down_w)
        hidden = _rms_norm_exact(hidden, cp_norm_w, cp_rms_eps)
        tok = _sample_gumbel(
            cp_lm_heads[0](hidden[:, -1, :]),
            do_sample=sub_do_sample,
            temperature=sub_temperature,
            top_k=sub_top_k,
            top_p=sub_top_p,
        )
        out_tokens = [tok]
        sum_embed = last_id_hidden

        for step in range(1, cp_num_steps):
            pos = step + 1
            tok_emb = cp_embed_layers[step - 1](tok)
            sum_embed = sum_embed + tok_emb
            hidden = cp_proj(tok_emb)
            cos1 = cp_cos[:, :, pos : pos + 1, :]
            sin1 = cp_sin[:, :, pos : pos + 1, :]
            for idx, (in_w, qkv_w, qkv_b, qn_w, kn_w, o_w, o_b, post_w, gu_w, down_w, inter_sz) in enumerate(cp_packed):
                h = _rms_norm_exact(hidden, in_w, cp_rms_eps)
                qkv = F.linear(h, qkv_w, qkv_b)
                q, k, v = qkv.split((cp_q_dim, cp_kv_dim, cp_kv_dim), dim=-1)
                q = _rms_norm_exact(q.view(1, 1, cp_heads, cp_head_dim), qn_w, cp_rms_eps).transpose(1, 2)
                k = _rms_norm_exact(k.view(1, 1, cp_kv_heads, cp_head_dim), kn_w, cp_rms_eps).transpose(1, 2)
                v = v.view(1, 1, cp_kv_heads, cp_head_dim).transpose(1, 2)
                q = (q * cos1) + (_rotate_half(q) * sin1)
                k = (k * cos1) + (_rotate_half(k) * sin1)
                cp_k_cache[idx, :, :, pos : pos + 1, :].copy_(k)
                cp_v_cache[idx, :, :, pos : pos + 1, :].copy_(v)
                qg = q.view(cp_kv_heads, cp_gqa_rep, cp_head_dim)
                kc = cp_k_cache[idx, 0, :, : pos + 1, :]
                vc = cp_v_cache[idx, 0, :, : pos + 1, :]
                attn = torch.softmax(
                    torch.bmm(qg, kc.transpose(1, 2)) * cp_attn_scale,
                    dim=-1,
                    dtype=torch.float32,
                ).to(dtype)
                out_lin = torch.bmm(attn, vc).reshape(1, 1, cp_q_dim)
                hidden = hidden + F.linear(out_lin, o_w, o_b)
                h2 = _rms_norm_exact(hidden, post_w, cp_rms_eps)
                gu = F.linear(h2, gu_w)
                g, u = gu.split((inter_sz, inter_sz), dim=-1)
                hidden = hidden + F.linear(F.silu(g) * u, down_w)
            hidden = _rms_norm_exact(hidden, cp_norm_w, cp_rms_eps)
            tok = _sample_gumbel(
                cp_lm_heads[step](hidden[:, 0, :]),
                do_sample=sub_do_sample,
                temperature=sub_temperature,
                top_k=sub_top_k,
                top_p=sub_top_p,
            )
            out_tokens.append(tok)

        sum_embed = sum_embed + cp_embed_layers[cp_num_steps - 1](tok)
        codec_16 = torch.cat([static_tok0, *out_tokens], dim=-1)

        # Part 2: 28-layer talker decode step with static KV cache and direct BMM GQA
        hidden = sum_embed + static_text_embed
        t_cos = talker_cos.index_select(2, slot_idx)
        t_sin = talker_sin.index_select(2, slot_idx)
        mask_slice = attn_mask_buf[0]
        for idx, (in_w, qkv_w, qkv_b, qn_w, kn_w, o_w, o_b, post_w, gu_w, down_w, inter_sz) in enumerate(
            talker_packed
        ):
            h = _rms_norm_exact(hidden, in_w, rms_eps)
            qkv = F.linear(h, qkv_w, qkv_b)
            q, k, v = qkv.split((q_dim, kv_dim, kv_dim), dim=-1)
            q = _rms_norm_exact(q.view(1, 1, num_heads, head_dim), qn_w, rms_eps).transpose(1, 2)
            k = _rms_norm_exact(k.view(1, 1, num_kv_heads, head_dim), kn_w, rms_eps).transpose(1, 2)
            v = v.view(1, 1, num_kv_heads, head_dim).transpose(1, 2)
            q = (q * t_cos) + (_rotate_half(q) * t_sin)
            k = (k * t_cos) + (_rotate_half(k) * t_sin)
            k_cache[idx].index_copy_(2, slot_idx, k)
            v_cache[idx].index_copy_(2, slot_idx, v)
            qg = q.view(num_kv_heads, gqa_rep, head_dim)
            kc = k_cache[idx, 0]
            vc = v_cache[idx, 0]
            attn_logits = torch.bmm(qg, kc.transpose(1, 2)) * attn_scale + mask_slice
            attn = torch.softmax(attn_logits, dim=-1, dtype=torch.float32).to(dtype)
            out_lin = torch.bmm(attn, vc).reshape(1, 1, q_dim)
            hidden = hidden + F.linear(out_lin, o_w, o_b)
            h2 = _rms_norm_exact(hidden, post_w, rms_eps)
            gu = F.linear(h2, gu_w)
            g, u = gu.split((inter_sz, inter_sz), dim=-1)
            hidden = hidden + F.linear(F.silu(g) * u, down_w)
        hidden = _rms_norm_exact(hidden, talker_norm_w, rms_eps)
        static_past_hidden.copy_(hidden)
        raw_logits = talker_codec_head(hidden[:, 0, :])

        # Part 3: In-graph repetition penalty + suppress + Gumbel-Max next-token sample
        scores = raw_logits.float()
        if repetition_penalty and repetition_penalty != 1.0:
            penalized = torch.where(
                scores < 0,
                scores * repetition_penalty,
                scores / repetition_penalty,
            )
            scores = torch.where(static_seen_mask, penalized, scores)
        scores = scores.masked_fill(static_suppress_mask, float("-inf"))
        scores[:, eos_id] = scores[:, eos_id] + static_eos_bias
        next_tok = _sample_gumbel(
            scores,
            do_sample=do_sample,
            temperature=temperature,
            top_k=top_k,
            top_p=top_p,
        )
        static_seen_mask.scatter_(1, next_tok, True)
        static_tok0.copy_(next_tok)
        return codec_16, next_tok

    fused_graphs: dict[tuple[Any, ...], tuple[Any, Any, Any]] = {}
    orig_talker_generate = talker.generate

    def _get_fused_graph(key: tuple[Any, ...]) -> tuple[Any, Any, Any]:
        entry = fused_graphs.get(key)
        if entry is not None:
            return entry
        attn_mask_buf.fill_(float("-inf"))
        attn_mask_buf[:, :, :, :10] = 0.0
        slot_idx.fill_(10)
        static_seen_mask.zero_()
        static_suppress_mask.copy_(default_suppress_mask)
        static_eos_bias.copy_(zero_bias)
        side_stream = torch.cuda.Stream()
        side_stream.wait_stream(torch.cuda.current_stream())
        with torch.cuda.stream(side_stream):
            for _ in range(2):
                _ = _run_fused_step(
                    do_sample=key[0],
                    temperature=key[1],
                    top_k=key[2],
                    top_p=key[3],
                    repetition_penalty=key[4],
                    eos_id=key[5],
                    sub_do_sample=key[6],
                    sub_temperature=key[7],
                    sub_top_k=key[8],
                    sub_top_p=key[9],
                )
        torch.cuda.current_stream().wait_stream(side_stream)
        graph = torch.cuda.CUDAGraph()
        with torch.cuda.graph(graph):
            out_codec16, out_next_tok = _run_fused_step(
                do_sample=key[0],
                temperature=key[1],
                top_k=key[2],
                top_p=key[3],
                repetition_penalty=key[4],
                eos_id=key[5],
                sub_do_sample=key[6],
                sub_temperature=key[7],
                sub_top_k=key[8],
                sub_top_p=key[9],
            )
        entry = (graph, out_codec16, out_next_tok)
        fused_graphs[key] = entry
        return entry

    def fast_talker_generate(
        *,
        inputs_embeds: Any = None,
        attention_mask: Any = None,
        trailing_text_hidden: Any = None,
        tts_pad_embed: Any = None,
        max_new_tokens: int = 2048,
        min_new_tokens: int = 2,
        do_sample: bool = True,
        top_k: int = 50,
        top_p: float = 1.0,
        temperature: float = 0.9,
        repetition_penalty: float = 1.05,
        subtalker_dosample: bool = True,
        subtalker_top_k: int = 50,
        subtalker_top_p: float = 1.0,
        subtalker_temperature: float = 0.9,
        eos_token_id: int | None = None,
        suppress_tokens: list[int] | None = None,
        **kwargs: Any,
    ) -> Any:
        prefill_len = int(inputs_embeds.shape[1]) if inputs_embeds is not None else 0
        can_use_fast = (
            inputs_embeds is not None
            and inputs_embeds.is_cuda
            and inputs_embeds.shape[0] == 1
            and prefill_len > 1
            and prefill_len + 32 < max_seq
            and trailing_text_hidden is not None
            and tts_pad_embed is not None
            and (attention_mask is None or bool(torch.all(attention_mask == 1).item()))
        )
        if not can_use_fast:
            return orig_talker_generate(
                inputs_embeds=inputs_embeds,
                attention_mask=attention_mask,
                trailing_text_hidden=trailing_text_hidden,
                tts_pad_embed=tts_pad_embed,
                max_new_tokens=max_new_tokens,
                min_new_tokens=min_new_tokens,
                do_sample=do_sample,
                top_k=top_k,
                top_p=top_p,
                temperature=temperature,
                repetition_penalty=repetition_penalty,
                subtalker_dosample=subtalker_dosample,
                subtalker_top_k=subtalker_top_k,
                subtalker_top_p=subtalker_top_p,
                subtalker_temperature=subtalker_temperature,
                eos_token_id=eos_token_id,
                suppress_tokens=suppress_tokens,
                **kwargs,
            )

        eos = eos_default if eos_token_id is None else int(eos_token_id)
        graph_key = (
            bool(do_sample),
            float(temperature or 1.0),
            int(top_k or 0),
            float(top_p or 1.0),
            float(repetition_penalty or 1.0),
            eos,
            bool(subtalker_dosample),
            float(subtalker_temperature or 1.0),
            int(subtalker_top_k or 0),
            float(subtalker_top_p or 1.0),
        )
        with torch.inference_mode():
            graph, out_codec16, out_next_tok = _get_fused_graph(graph_key)
            if suppress_tokens is None and eos == eos_default:
                static_suppress_mask.copy_(default_suppress_mask)
            else:
                static_suppress_mask.zero_()
                if suppress_tokens:
                    valid_ids = [int(t) for t in suppress_tokens if 0 <= int(t) < vocab_size]
                    if valid_ids:
                        static_suppress_mask[0, valid_ids] = True

            last_hidden, logits, seq_len = _run_prefill(inputs_embeds)
            attn_mask_buf.fill_(float("-inf"))
            attn_mask_buf[:, :, :, :seq_len] = 0.0
            static_seen_mask.zero_()

            # Pick first token from prefill logits
            first_scores = logits.float().masked_fill(static_suppress_mask, float("-inf"))
            if min_new_tokens > 0:
                first_scores[:, eos] = float("-inf")
            first_tok = _sample_gumbel(
                first_scores,
                do_sample=bool(do_sample),
                temperature=float(temperature or 1.0),
                top_k=int(top_k or 0),
                top_p=float(top_p or 1.0),
            )
            static_seen_mask.scatter_(1, first_tok, True)
            static_tok0.copy_(first_tok)
            static_past_hidden.copy_(last_hidden)

            trailing_len = int(trailing_text_hidden.shape[1])
            max_steps = min(int(max_new_tokens), max_seq - seq_len - 1)
            produced = 0

            if int(first_tok.item()) != eos:
                for step_i in range(max_steps):
                    cur_pos = seq_len + step_i
                    attn_mask_buf[:, :, :, cur_pos : cur_pos + 1].copy_(zero_attn)
                    slot_idx.copy_(pos_range[cur_pos : cur_pos + 1])
                    if step_i + 1 < min_new_tokens:
                        static_eos_bias.copy_(neg_inf_bias)
                    else:
                        static_eos_bias.copy_(zero_bias)
                    if step_i < trailing_len:
                        static_text_embed.copy_(trailing_text_hidden[:, step_i : step_i + 1, :])
                    else:
                        static_text_embed.copy_(tts_pad_embed)
                    graph.replay()
                    codes_buf[step_i].copy_(out_codec16[0])
                    tok_hist[step_i].copy_(out_next_tok[0, 0])
                    produced = step_i + 1
                    # Sync only every 4 steps (or at end) to minimize WDDM CPU<->GPU stalls
                    if (step_i & 3) == 3 or step_i + 1 == max_steps:
                        block_start = step_i - (step_i & 3)
                        recent = tok_hist[block_start:produced].tolist()
                        if eos in recent:
                            produced = block_start + recent.index(eos) + 1
                            break

            eos_row = torch.full((1, cp_num_steps + 1), eos, device=device, dtype=torch.long)
            valid_codes = codes_buf[:produced].clone()
            hidden_states = (
                [([dummy_hidden_marker], None)]
                + [([dummy_hidden_marker], valid_codes[i : i + 1]) for i in range(produced)]
                + [([dummy_hidden_marker], eos_row)]
            )
            return SimpleNamespace(hidden_states=hidden_states)

    talker.generate = fast_talker_generate
    logger.info("Enabled fused BMM CUDA Graph acceleration for Qwen3-TTS talker + code_predictor")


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
    if local_files_only():
        download_kwargs["local_files_only"] = True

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
        _install_fast_talker(model)
    return model


def _detect_tts_language(text: str) -> str:
    has_han = any("\u3400" <= ch <= "\u9fff" or "\uf900" <= ch <= "\ufaff" for ch in text)
    if has_han:
        return "Chinese"
    has_latin = any(("a" <= ch <= "z") or ("A" <= ch <= "Z") for ch in text)
    if has_latin:
        return "English"
    return "Chinese"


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
    language = _detect_tts_language(text)
    model_type = getattr(getattr(model, "model", model), "tts_model_type", None)
    is_base_model = str(model_type or "").lower() == "base"
    if safe_ref is None and is_base_model:
        fallback_slug = _BASE_PRESET_REF_SLUGS.get(speaker, "yuwanci")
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
                    language=language,
                    voice_clone_prompt=cached_prompt,
                )
            return model.generate_voice_clone(
                text=text,
                language=language,
                ref_audio=safe_ref,
                ref_text=clean_prompt,
            )
        except (ValueError, NotImplementedError):
            logger.debug("Model does not support voice cloning; falling back to custom voice speaker %s", speaker)
    return model.generate_custom_voice(
        text=text,
        language=language,
        speaker=speaker,
        instruct=instruct,
    )


def _model_device(model: Any) -> str | None:
    inner = getattr(model, "model", model)
    device = str(getattr(inner, "device", "")).split(":", 1)[0]
    return device if device in {"cpu", "cuda"} else None


def _select_warmup_refs() -> list[tuple[str, str, str]]:
    mode = os.getenv("TTS_WARMUP_VOICES", "all").strip()
    if mode.lower() in {"0", "false", "none", "off"}:
        return []
    seen: set[tuple[str, str]] = set()
    ordered: list[tuple[str, str, str]] = []

    def _add(ref: tuple[str, str, str] | None) -> None:
        if ref is None:
            return
        safe_ref = _safe_ref_audio_path(ref[0])
        if safe_ref is None:
            return
        key = (safe_ref, ref[1].strip())
        if key not in seen:
            seen.add(key)
            ordered.append((safe_ref, key[1], ref[2]))

    if mode.lower() == "all":
        _add(resolve_studio_ref("luzhixing"))
        _add(resolve_studio_ref("jimingge"))
        for record in _studio_voice_refs().values():
            _add(record)
    else:
        for token in mode.split(","):
            slug = token.strip()
            if slug:
                _add(resolve_studio_ref(slug))
    return ordered[:_PROMPT_CACHE_MAXSIZE]


def _warmup_worker_model(model: Any, prompt_cache: OrderedDict[tuple[str, str], Any]) -> None:
    """Pre-compute studio voice-clone prompt embeddings and warm CUDA graphs + decoder kernels."""
    model_type = str(getattr(getattr(model, "model", model), "tts_model_type", "") or "").lower()
    if model_type == "base":
        refs = _select_warmup_refs()
        if hasattr(model, "create_voice_clone_prompt"):
            for safe_ref, prompt_text, _ in refs:
                _get_or_create_clone_prompt(model, prompt_cache, safe_ref, prompt_text)
        primary = refs[0] if refs else resolve_studio_ref("luzhixing") or resolve_studio_ref("jimingge")
        if primary is not None:
            wavs, sr = _generate_with_model(
                model,
                text="你好。",
                speaker=primary[2],
                instruct=EMOTION_PROFILES["warm"].instruct,
                ref_audio_path=primary[0],
                prompt_text=primary[1],
                prompt_cache=prompt_cache,
            )
            to_pcm16(wavs[0], sr, 1.0)
        return
    if hasattr(model, "generate_custom_voice"):
        wavs, sr = _generate_with_model(
            model,
            text="你好。",
            speaker="Dylan",
            instruct=EMOTION_PROFILES["warm"].instruct,
            prompt_cache=prompt_cache,
        )
        to_pcm16(wavs[0], sr, 1.0)


def _model_worker(request_queue: Any, response_queue: Any) -> None:
    try:
        model = load_qwen_model()
    except Exception as exc:
        logger.exception("Qwen3-TTS worker failed during startup")
        response_queue.put(("startup", False, type(exc).__name__))
        return
    prompt_cache: OrderedDict[tuple[str, str], Any] = OrderedDict()
    # Warm up CUDA Graphs, decoder kernels, and studio voice-clone prompt caches before reporting ready
    try:
        _warmup_worker_model(model, prompt_cache)
    except Exception:
        logger.debug("Optional startup warmup skipped", exc_info=True)
    response_queue.put(("startup", True, _model_device(model)))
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
        self.device: str | None = None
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
        self._audio_cache: OrderedDict[bytes, bytes] = OrderedDict()
        self._audio_cache_size = 0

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
                    self.device = _model_device(loaded_model)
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
        # Keep only a digest and generated PCM in this process. Inference IDs identify
        # individual callers, so they are deliberately excluded from the cache key.
        key = hashlib.sha256(request.model_dump_json().encode("utf-8")).digest()
        async with self._inference_lock:
            if key in self._audio_cache:
                self._audio_cache.move_to_end(key)
                return self._audio_cache[key]
            if self.loader is None:
                pcm = await self._synthesize_in_worker(
                    text=request.input,
                    speaker=speaker,
                    speed=speed,
                    instruct=profile.instruct,
                    inference_id=inference_id,
                    ref_audio_path=ref_audio_path,
                    prompt_text=prompt_text,
                )
            else:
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
                pcm = await asyncio.to_thread(to_pcm16, wavs[0], sample_rate, speed)
            if 0 < len(pcm) <= _AUDIO_CACHE_BYTES:
                self._audio_cache[key] = pcm
                self._audio_cache_size += len(pcm)
                while self._audio_cache_size > _AUDIO_CACHE_BYTES or len(self._audio_cache) > 256:
                    _, evicted = self._audio_cache.popitem(last=False)
                    self._audio_cache_size -= len(evicted)
            return pcm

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
        self.device = detail if detail in ("cuda", "cpu") else None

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
                await asyncio.sleep(min(0.005, remaining))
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
        peak = float(np.max(np.abs(audio)))
        if peak > 0.96:
            audio *= 0.96 / peak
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
        body = {
            "status": active_runtime.status,
            "model": MODEL_ID,
            "source_model": active_source_model_id(),
            "device": active_runtime.device if active_runtime.status == "ready" else None,
            "local_files_only": local_files_only(),
        }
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
                await asyncio.sleep(0.005)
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
