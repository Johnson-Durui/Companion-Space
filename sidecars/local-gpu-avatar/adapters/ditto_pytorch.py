from __future__ import annotations

import copy
import io
import math
import os
import random
import sys
import threading
from collections import deque
from pathlib import Path
from time import monotonic
from typing import Any

import cv2
import numpy as np
from PIL import Image, ImageOps
from scipy.signal import resample_poly

from adapter_base import BaseAvatarRenderer
from protocol import CODEC_JPEG

DEFAULT_DITTO_REPO_DIR = r"F:\Gemini\tools\ditto-talkinghead"
DEFAULT_DITTO_CKPT_DIR = r"F:\Gemini\models\ditto-talkinghead\checkpoints"

# Companion Space emotion -> Ditto 8-class ECS emotion indices:
# 0:Angry, 1:Disgust, 2:Fear, 3:Happy, 4:Neutral, 5:Sad, 6:Surprise, 7:Contempt
EMOTION_TO_DITTO_EMO: dict[str, int | list[int]] = {
    "cheerful": 3,
    "playful": 3,
    "warm": [3, 4],
    "curious": [4, 6],
    "focused": 4,
    "neutral": 4,
    "concerned": [4, 5],
}

# Smooth target 3D head pose offsets (degrees) per classroom pose
POSE_OFFSETS_DEG: dict[str, tuple[float, float, float]] = {
    # (delta_yaw, delta_pitch, delta_roll)
    "idle_companion": (0.0, 0.0, 0.0),
    "lecturing": (0.0, -1.0, 0.0),
    "board_guiding": (11.5, 2.0, -2.0),
    "listening_empathy": (-3.0, 3.0, 5.2),
    "thinking": (-6.5, -4.5, -4.0),
}


def _resolve_ditto_paths() -> tuple[Path, Path, Path, Path]:
    repo_dir = Path(os.environ.get("DITTO_REPO_DIR") or DEFAULT_DITTO_REPO_DIR)
    ckpt_dir = Path(os.environ.get("DITTO_CKPT_DIR") or DEFAULT_DITTO_CKPT_DIR)
    data_root = ckpt_dir / "ditto_pytorch"
    cfg_pkl = ckpt_dir / "ditto_cfg" / "v0.4_hubert_cfg_pytorch.pkl"
    return repo_dir, ckpt_dir, data_root, cfg_pkl


def _strip_spectral_norm(module: Any) -> None:
    import torch.nn as nn

    for sub in module.modules():
        if hasattr(sub, "weight_orig"):
            try:
                nn.utils.remove_spectral_norm(sub)
            except Exception:
                pass


def _install_graph_safe_patches() -> None:
    """Patch Ditto's 2 CPU-alloc helpers in-memory so WarpingNetwork captures cleanly in CUDA Graph."""
    import torch

    import core.models.modules.dense_motion as dm_mod
    import core.models.modules.util as util_mod

    if getattr(util_mod, "_ditto_sidecar_patched", False):
        return

    coord_cache: dict[tuple[tuple[int, ...], Any, Any], Any] = {}

    def cached_make_coordinate_grid(spatial_size: tuple[int, ...], ref: Any, **_kwargs: Any) -> Any:
        key = (tuple(spatial_size), ref.dtype, ref.device)
        cached = coord_cache.get(key)
        if cached is not None:
            return cached
        if len(spatial_size) == 3:
            d, h, w = spatial_size
            x = 2.0 * (torch.arange(w, device=ref.device, dtype=ref.dtype) / (w - 1)) - 1.0
            y = 2.0 * (torch.arange(h, device=ref.device, dtype=ref.dtype) / (h - 1)) - 1.0
            z = 2.0 * (torch.arange(d, device=ref.device, dtype=ref.dtype) / (d - 1)) - 1.0
            yy = y.view(1, -1, 1).repeat(d, 1, w)
            xx = x.view(1, 1, -1).repeat(d, h, 1)
            zz = z.view(-1, 1, 1).repeat(1, h, w)
            meshed = torch.cat([xx.unsqueeze_(3), yy.unsqueeze_(3), zz.unsqueeze_(3)], 3)
        else:
            h, w = spatial_size
            x = 2.0 * (torch.arange(w, device=ref.device, dtype=ref.dtype) / (w - 1)) - 1.0
            y = 2.0 * (torch.arange(h, device=ref.device, dtype=ref.dtype) / (h - 1)) - 1.0
            yy = y.view(-1, 1).repeat(1, w)
            xx = x.view(1, -1).repeat(h, 1)
            meshed = torch.cat([xx.unsqueeze_(2), yy.unsqueeze_(2)], 2)
        coord_cache[key] = meshed
        return meshed

    def graph_safe_heatmap(self: Any, feature: Any, kp_driving: Any, kp_source: Any) -> Any:
        spatial_size = feature.shape[3:]
        gd = dm_mod.kp2gaussian(kp_driving, spatial_size=spatial_size, kp_variance=0.01)
        gs = dm_mod.kp2gaussian(kp_source, spatial_size=spatial_size, kp_variance=0.01)
        heatmap = gd - gs
        zeros = torch.zeros(
            heatmap.shape[0],
            1,
            spatial_size[0],
            spatial_size[1],
            spatial_size[2],
            dtype=heatmap.dtype,
            device=heatmap.device,
        )
        return torch.cat([zeros, heatmap], dim=1).unsqueeze(2)

    util_mod.make_coordinate_grid = cached_make_coordinate_grid
    dm_mod.make_coordinate_grid = cached_make_coordinate_grid
    dm_mod.DenseMotionNetwork.create_heatmap_representations = graph_safe_heatmap
    util_mod._ditto_sidecar_patched = True


def _lerp_kp_info(a: dict[str, np.ndarray], b: dict[str, np.ndarray], alpha: float) -> dict[str, np.ndarray]:
    if alpha <= 0.0:
        return {k: v.copy() for k, v in a.items()}
    if alpha >= 1.0:
        return {k: v.copy() for k, v in b.items()}
    inv = 1.0 - alpha
    return {k: (a[k] * inv + b[k] * alpha).astype(np.float32) for k in a}


class DittoEngineBundle:
    """Process-wide singleton holding Ditto PyTorch CUDA + ONNX CPU models."""

    _instance: DittoEngineBundle | None = None
    _init_lock = threading.Lock()

    def __init__(self) -> None:
        repo_dir, ckpt_dir, data_root, cfg_pkl = _resolve_ditto_paths()
        if not repo_dir.is_dir():
            raise RuntimeError(f"Ditto repository not found at {repo_dir} (set DITTO_REPO_DIR)")
        if not cfg_pkl.is_file():
            raise RuntimeError(f"Ditto config not found at {cfg_pkl} (set DITTO_CKPT_DIR)")
        hubert_path = data_root / "aux_models" / "hubert_streaming_fix_kv.onnx"
        if not hubert_path.is_file():
            raise RuntimeError(f"HuBERT streaming ONNX not found at {hubert_path}")

        repo_str = str(repo_dir)
        if repo_str not in sys.path:
            sys.path.insert(0, repo_str)

        import onnxruntime
        import torch

        onnxruntime.set_default_logger_severity(3)
        torch.set_float32_matmul_precision("high")
        torch.backends.cuda.matmul.allow_tf32 = True
        torch.backends.cudnn.allow_tf32 = True
        torch.backends.cudnn.benchmark = False

        if not torch.cuda.is_available():
            raise RuntimeError("CUDA GPU is required for ditto_pytorch adapter.")

        _install_graph_safe_patches()

        from core.atomic_components.cfg import parse_cfg
        from core.atomic_components.wav2feat import Wav2Feat
        from core.aux_models.insightface_det import InsightFaceDet
        from core.aux_models.insightface_landmark106 import Landmark106
        from core.aux_models.landmark203 import Landmark203
        from core.aux_models.mediapipe_landmark478 import Landmark478
        from core.models.appearance_extractor import AppearanceExtractor
        from core.models.decoder import Decoder
        from core.models.lmdm import LMDM
        from core.models.motion_extractor import MotionExtractor
        from core.models.stitch_network import StitchNetwork
        from core.models.warp_network import WarpNetwork

        (
            avatar_registrar_cfg,
            condition_handler_cfg,
            lmdm_cfg,
            stitch_network_cfg,
            warp_network_cfg,
            decoder_cfg,
            wav2feat_cfg,
            default_kwargs,
        ) = parse_cfg(str(cfg_pkl), str(data_root))

        # Keep ONNX auxiliary models on CPU so 0 extra GPU VRAM is consumed by ORT.
        for key in ("insightface_det_cfg", "landmark106_cfg", "landmark203_cfg", "landmark478_cfg"):
            avatar_registrar_cfg[key]["device"] = "cpu"
        wav2feat_cfg["w2f_cfg"]["device"] = "cpu"

        self.condition_handler_cfg = condition_handler_cfg
        self.default_kwargs = default_kwargs
        self.sampling_timesteps = int(os.environ.get("DITTO_SAMPLING_STEPS") or "10")
        self.overlap_v2 = int(os.environ.get("DITTO_OVERLAP_V2") or "75")
        self.overlap_v2 = max(60, min(75, self.overlap_v2))

        self.det = InsightFaceDet(**avatar_registrar_cfg["insightface_det_cfg"])
        self.lmk106 = Landmark106(**avatar_registrar_cfg["landmark106_cfg"])
        self.lmk203 = Landmark203(**avatar_registrar_cfg["landmark203_cfg"])
        self.lmk478 = Landmark478(**avatar_registrar_cfg["landmark478_cfg"])
        self.wav2feat = Wav2Feat(**wav2feat_cfg)

        self.app_ext = AppearanceExtractor(**avatar_registrar_cfg["appearance_extractor_cfg"])
        self.mot_ext = MotionExtractor(**avatar_registrar_cfg["motion_extractor_cfg"])
        self.stitch_net = StitchNetwork(**stitch_network_cfg)
        self.lmdm = LMDM(**lmdm_cfg)
        self.warp_net = WarpNetwork(**warp_network_cfg)
        self.decoder = Decoder(**decoder_cfg)

        # Optimize WarpNetwork & SPADEDecoder into pure FP16 without spectral_norm hooks.
        _strip_spectral_norm(self.decoder.model)
        self.warp_fp16 = self.warp_net.model.half().eval()
        self.dec_fp16 = self.decoder.model.half().eval()

        # Optimize LMDM into CUDA Graph FP16 Batched-CFG + Cached-Conditioning (~20.5 ms per step!).
        self.lmdm.model.setup(self.sampling_timesteps)
        self._lmdm_md = self.lmdm.model.model.half().eval()
        self._lmdm_t_bases: list[Any] = []
        self._lmdm_t_toks: list[Any] = []
        with torch.no_grad():
            for j in range(len(self.lmdm.model.time_pairs)):
                tc = self.lmdm.model.time_cond_list[j]
                te = self._lmdm_md.time_mlp[0](tc).half()
                th = self._lmdm_md.time_mlp[2](self._lmdm_md.time_mlp[1](te))
                self._lmdm_t_bases.append(self._lmdm_md.to_time_cond(th).expand(2, -1).contiguous())
                self._lmdm_t_toks.append(self._lmdm_md.to_time_tokens(th).expand(2, -1, -1).contiguous())

        seq_frames = self.lmdm.seq_frames
        motion_dim = self.lmdm.motion_feat_dim
        aud_dim = self.lmdm.audio_feat_dim
        self._lmdm_static_kp = torch.zeros((1, motion_dim), device="cuda", dtype=torch.float16)
        self._lmdm_static_aud = torch.zeros((1, seq_frames, aud_dim), device="cuda", dtype=torch.float16)
        self._lmdm_static_x0 = torch.randn((1, seq_frames, motion_dim), device="cuda", dtype=torch.float32)

        def _lmdm_body(kp: Any, aud: Any, x0: Any) -> Any:
            md = self._lmdm_md
            ct = md.cond_encoder(md.abs_pos_encoding(md.cond_projection(aud)))
            ch = md.non_attn_cond_projection(ct.mean(dim=-2))
            ct2 = torch.cat([md.null_cond_embed, ct], dim=0)
            ch2 = torch.cat([md.null_cond_hidden, ch], dim=0)
            kp2 = kp.unsqueeze(1).expand(2, seq_frames, -1)
            x = x0
            weight = self.lmdm.model.guidance_weight
            for j, (_, tn) in enumerate(self.lmdm.model.time_pairs):
                t2 = self._lmdm_t_bases[j] + ch2
                c2 = md.norm_cond(torch.cat([ct2, self._lmdm_t_toks[j]], dim=-2))
                inp = md.abs_pos_encoding(
                    md.input_projection(torch.cat([x.half().expand(2, -1, -1), kp2], dim=-1))
                )
                o2 = md.final_layer(md.seqTransDecoder(inp, c2, t2)).float()
                xs = o2[0:1] + (o2[1:2] - o2[0:1]) * weight
                if tn < 0:
                    x = xs
                    continue
                tc = self.lmdm.model.time_cond_list[j]
                pn = self.lmdm.model.predict_noise_from_start(x, tc, xs)
                x = (
                    xs * self.lmdm.model.alpha_next_sqrt_list[j]
                    + self.lmdm.model.c_list[j] * pn
                    + self.lmdm.model.sigma_list[j] * self.lmdm.model.noise_list[j]
                )
            return x

        warm_stream = torch.cuda.Stream()
        warm_stream.wait_stream(torch.cuda.current_stream())
        with torch.cuda.stream(warm_stream):
            for _ in range(3):
                with torch.no_grad():
                    _ = _lmdm_body(self._lmdm_static_kp, self._lmdm_static_aud, self._lmdm_static_x0)
        torch.cuda.current_stream().wait_stream(warm_stream)

        self._lmdm_graph = torch.cuda.CUDAGraph()
        with torch.cuda.graph(self._lmdm_graph):
            with torch.no_grad():
                self._lmdm_static_out = _lmdm_body(
                    self._lmdm_static_kp, self._lmdm_static_aud, self._lmdm_static_x0
                )

        # Pre-warm MotionExtractor & AppearanceExtractor so first create_session takes < 1s.
        dummy_256 = np.zeros((1, 3, 256, 256), dtype=np.float32)
        _ = self.mot_ext(dummy_256)
        _ = self.app_ext(dummy_256)
        torch.cuda.synchronize()

        # Precompute 80 frames of silence HuBERT features ONCE (reused by all sessions).
        self.silence_feat_seq = self.wav2feat.wav2feat(
            np.zeros((seq_frames * 640,), dtype=np.float32), sr=16000
        ).astype(np.float32)

        # Precompute shared 512x512 crop grids & lip keypoint indices on GPU for mouth grading.
        yy_crop, xx_crop = np.mgrid[0:512, 0:512].astype(np.float32)
        self.crop_xx_gpu = torch.from_numpy(xx_crop).to(device="cuda", dtype=torch.float32).contiguous()
        self.crop_yy_gpu = torch.from_numpy(yy_crop).to(device="cuda", dtype=torch.float32).contiguous()
        self.lip_kp_idx_gpu = torch.tensor([6, 12, 14, 17, 19, 20], device="cuda", dtype=torch.long)

        self.gpu_lock = threading.Lock()
        self.reg_lock = threading.Lock()
        self.hubert_lock = threading.Lock()

        props = torch.cuda.get_device_properties(0)
        vram_gb = props.total_memory / (1024**3)
        self.gpu_info = (
            f"{props.name} ({vram_gb:.1f} GB VRAM, PyTorch {torch.__version__}, "
            f"Ditto-TalkingHead FP16 CUDA-Graph)"
        )

    @classmethod
    def get_or_load(cls) -> DittoEngineBundle:
        if cls._instance is not None:
            return cls._instance
        with cls._init_lock:
            if cls._instance is None:
                cls._instance = cls()
        return cls._instance

    def run_lmdm_fast(self, kp_cond_np: np.ndarray, aud_cond_np: np.ndarray) -> np.ndarray:
        """Execute 10-step DDIM sampling via captured FP16 Batched-CFG CUDA Graph (~20.5ms)."""
        import torch

        with self.gpu_lock:
            self._lmdm_static_kp.copy_(torch.from_numpy(kp_cond_np.astype(np.float16, copy=False)), non_blocking=True)
            self._lmdm_static_aud.copy_(
                torch.from_numpy(aud_cond_np.astype(np.float16, copy=False)), non_blocking=True
            )
            self._lmdm_static_x0.normal_()
            self._lmdm_graph.replay()
            return self._lmdm_static_out.cpu().numpy()


class DittoPyTorchRenderer(BaseAvatarRenderer):
    """Real-time single-image anime talking-head renderer powered by Ditto-TalkingHead (PyTorch CUDA).

    Implements Companion Space TutorVideo Sidecar Protocol v1:
    - Streams 24 kHz mono PCM16 (`TSVA`) -> 16 kHz HuBERT streaming ONNX (CPU) -> LMDM online
      diffusion (GPU FP16 CUDA Graph, ~20ms/chunk) -> LivePortrait WarpingNetwork + SPADEDecoder
      + GPU PutBack (GPU FP16 CUDA Graph) -> JPEG (`TSVF`).
    - Maintains continuous organic breathing, natural blinking, smooth gaze, classroom poses
      (`board_guiding`, `listening_empathy`, `lecturing`, `idle_companion`, `thinking`), mood ECS
      conditioning, immediate micro-actions, and atomic <=150ms interrupt recovery.
    - Gracefully falls back to smooth 2D portrait breathing on non-human mascot anchors.
    """

    driver_name = "ditto-talkinghead-pytorch-cuda"
    license_name = "Apache-2.0"
    gpu_info: str | None = None

    def __init__(self, *, eager_load: bool = False) -> None:
        self._bundle: DittoEngineBundle | None = None
        if eager_load:
            self._bundle = DittoEngineBundle.get_or_load()
            self.gpu_info = self._bundle.gpu_info

        self._width = 512
        self._height = 896
        self._jpeg_quality = int(os.environ.get("DITTO_JPEG_QUALITY") or "86")
        self._lip_corner_scale = float(os.environ.get("DITTO_LIP_CORNER_SCALE") or "0.72")
        self._lip_open_scale = float(os.environ.get("DITTO_LIP_OPEN_SCALE") or "0.84")
        self._mouth_grade_enabled = (os.environ.get("DITTO_ANIME_MOUTH_GRADE") or "1").strip().lower() not in {
            "0",
            "false",
            "no",
            "off",
        }
        self._neural_mode = False
        self._fallback_bgr: np.ndarray | None = None

        # Per-session Ditto components (sharing singleton weights)
        self._cond_handler: Any = None
        self._audio2motion: Any = None
        self._motion_stitch: Any = None
        self._x_s_info: dict[str, np.ndarray] | None = None
        self._d0: dict[str, np.ndarray] | None = None
        self._cur_x_d_info: dict[str, np.ndarray] | None = None

        # Per-session CUDA Graph tensors for Warp + Decode + Anime Mouth Grade + GPU PutBack
        self._render_graph: Any = None
        self._static_fs: Any = None
        self._static_xs: Any = None
        self._static_xd: Any = None
        self._static_grid: Any = None
        self._static_mask: Any = None
        self._static_bg: Any = None
        self._static_bgr_u8: Any = None
        self._static_mouth_gate: Any = None
        self._mouth_oral_rgb: Any = None
        self._mouth_skin_rgb: Any = None

        # Audio / motion streaming state
        self._state_lock = threading.Lock()
        self._audio_event = threading.Event()
        self._stop_event = threading.Event()
        self._worker_thread: threading.Thread | None = None

        self._active_gen = 0
        self._pcm_queue: deque[tuple[int, int, bytes]] = deque()
        self._last_audio_rx = 0.0
        self._speech_energy = 0.0

        # Time-locked 25 FPS motion buffer (prevents A/V drift at any render FPS)
        self._motion_frames: deque[dict[str, np.ndarray]] = deque(maxlen=250)
        self._motion_cursor = 0.0
        self._last_render_t: float | None = None
        self._vad_alpha = 0.0

        # Classroom choreography state
        self._pose = "idle_companion"
        self._emotion = "warm"
        self._emotion_intensity = 1.0
        self._action: str | None = None
        self._action_started = 0.0
        self._action_duration = 1.4

        # Smoothed head offsets (yaw, pitch, roll in deg)
        self._cur_yaw = 0.0
        self._cur_pitch = 0.0
        self._cur_roll = 0.0

        # Natural blink state machine (real-time wall clock -> 15-frame Ditto blink curve)
        self._blink_len = 15
        self._blink_start_t = -10.0
        self._next_blink_t = monotonic() + random.uniform(1.6, 3.2)
        self._double_blink_pending = False

    def _ensure_bundle(self) -> DittoEngineBundle:
        if self._bundle is None:
            self._bundle = DittoEngineBundle.get_or_load()
            self.gpu_info = self._bundle.gpu_info
        return self._bundle

    def load_anchor(self, image_bytes: bytes, *, width: int, height: int) -> None:
        import torch
        import torch.nn.functional as F

        bundle = self._ensure_bundle()
        self._width = max(256, min(720, width))
        self._height = max(256, min(1280, height))

        with Image.open(io.BytesIO(image_bytes)) as img:
            normalized = ImageOps.exif_transpose(img).convert("RGB")
            rgb_fit = np.array(
                ImageOps.fit(
                    normalized,
                    (self._width, self._height),
                    method=Image.Resampling.LANCZOS,
                    centering=(0.5, 0.18),
                )
            )

        # Keep padded fallback canvas for non-human mascot anchors
        pad_w = int(self._width * 1.06)
        pad_h = int(self._height * 1.06)
        self._fallback_bgr = cv2.resize(rgb_fit[:, :, ::-1], (pad_w, pad_h), interpolation=cv2.INTER_LINEAR)

        # Register face with anime-safe threshold cascade
        from core.atomic_components.audio2motion import Audio2Motion
        from core.atomic_components.condition_handler import ConditionHandler
        from core.atomic_components.motion_stitch import MotionStitch, transform_keypoint
        from core.utils.crop import crop_image
        from core.utils.eye_info import EyeAttrUtilsByMP
        from core.utils.get_mask import get_mask

        with bundle.reg_lock:
            box = None
            for th in (0.5, 0.25, 0.1, 0.05):
                boxes, _ = bundle.det(rgb_fit, det_thresh=th)
                if len(boxes) > 0:
                    order = np.argsort(-(boxes[:, 2] - boxes[:, 0]) * (boxes[:, 3] - boxes[:, 1]))
                    box = boxes[order[0]]
                    break

            if box is None:
                # Non-human mascot (panda/rabbit/robot/hero) -> clean 2D breathing fallback
                self._neural_mode = False
                return

            pts106 = bundle.lmk106(rgb_fit, box)
            crop1 = crop_image(
                rgb_fit,
                pts106,
                dsize=bundle.lmk203.dsize,
                scale=1.5,
                vy_ratio=-0.1,
                pt_crop_flag=False,
            )
            pts203 = bundle.lmk203(crop1["img_crop"], crop1["M_c2o"])
            ret = crop_image(
                rgb_fit,
                pts203,
                dsize=512,
                scale=float(bundle.default_kwargs.get("crop_scale", 2.3)),
                vx_ratio=float(bundle.default_kwargs.get("crop_vx_ratio", 0.0)),
                vy_ratio=float(bundle.default_kwargs.get("crop_vy_ratio", -0.125)),
                flag_do_rot=bool(bundle.default_kwargs.get("crop_flag_do_rot", True)),
                pt_crop_flag=False,
            )
            img_crop = ret["img_crop"]
            M_c2o = ret["M_c2o"]

            mp_lmk = bundle.lmk478(img_crop)
            if mp_lmk.size > 0 and mp_lmk.ndim == 3 and mp_lmk.shape[1] >= 468:
                attr = EyeAttrUtilsByMP(mp_lmk)
                eye_open = attr.LR_open().reshape(-1, 2)
                eye_ball = attr.LR_ball_move().reshape(-1, 6)
            else:
                eye_open = np.array([[1.0, 1.0]], dtype=np.float32)
                eye_ball = np.zeros((1, 6), dtype=np.float32)

        rgb256 = cv2.resize(img_crop, (256, 256), interpolation=cv2.INTER_AREA)
        bchw = (rgb256.astype(np.float32) / 255.0)[None].transpose(0, 3, 1, 2)
        with bundle.gpu_lock:
            x_s_info = bundle.mot_ext(bchw)
            f_s_np = bundle.app_ext(bchw)

        source_info = {
            "x_s_info_lst": [x_s_info],
            "f_s_lst": [f_s_np],
            "M_c2o_lst": [M_c2o],
            "eye_open_lst": [eye_open],
            "eye_ball_lst": [eye_ball],
            "sc": x_s_info["kp"].flatten(),
            "is_image_flag": True,
            "img_rgb_lst": [rgb_fit],
        }

        dkw = bundle.default_kwargs
        ch_info = dkw.get("ch_info", None)
        delta_eye_arr = dkw.get("delta_eye_arr", None)

        cond_handler = ConditionHandler(**bundle.condition_handler_cfg)
        cond_handler.setup(source_info, emo=4, eye_f0_mode=False, ch_info=ch_info)

        # Lightweight per-session Audio2Motion & MotionStitch sharing singleton weights!
        a2m = Audio2Motion.__new__(Audio2Motion)
        a2m.lmdm = bundle.lmdm
        a2m.setup(
            cond_handler.x_s_info_0,
            overlap_v2=bundle.overlap_v2,
            fix_kp_cond=int(dkw.get("fix_kp_cond", 1)),
            fix_kp_cond_dim=dkw.get("fix_kp_cond_dim", [0, 202]),
            sampling_timesteps=bundle.sampling_timesteps,
            online_mode=True,
            v_min_max_for_clip=dkw.get("v_min_max_for_clip", None),
            smo_k_d=int(dkw.get("smo_k_d", 3)),
        )

        ms = MotionStitch.__new__(MotionStitch)
        ms.stitch_net = bundle.stitch_net
        ms.setup(
            N_d=-1,
            use_d_keys=None,
            relative_d=True,
            drive_eye=True,
            delta_eye_arr=delta_eye_arr,
            delta_eye_open_n=0,
            fade_out_keys=("exp",),
            fade_type="d0",
            flag_stitching=True,
            is_image_flag=True,
            x_s_info=x_s_info,
            d0=None,
            ch_info=ch_info,
            overall_ctrl_info={"delta_pitch": 0.0},
        )
        # Allow exact frame-indexed blink control via ms.idx (0=open, 1..14=blink arc)
        if delta_eye_arr is not None:
            self._blink_len = len(delta_eye_arr)
            ms.delta_eye_idx_list = list(range(self._blink_len))

        # Pre-prime LMDM with silence so d0 is immediately ready before first utterance!
        prime_cond = cond_handler(bundle.silence_feat_seq, -bundle.overlap_v2, emo=4)[None]
        prime_seq = bundle.run_lmdm_fast(a2m.kp_cond, prime_cond)
        d0 = a2m.cvt_fmt(prime_seq[:, 0:1])[0]
        ms.d0 = copy.deepcopy(d0)

        self._cond_handler = cond_handler
        self._audio2motion = a2m
        self._motion_stitch = ms
        self._x_s_info = x_s_info
        self._d0 = copy.deepcopy(d0)
        self._cur_x_d_info = copy.deepcopy(d0)

        # Precompute exact GPU PutBack grid, feathered mask, and background term (matches cv2.warpAffine!)
        H, W = self._height, self._width
        M2 = M_c2o[:2, :].astype(np.float64)
        M3 = np.vstack([M2, [0.0, 0.0, 1.0]])
        M_inv = np.linalg.inv(M3)[:2, :]

        xs_grid = np.arange(W, dtype=np.float64)
        ys_grid = np.arange(H, dtype=np.float64)
        gx, gy = np.meshgrid(xs_grid, ys_grid)
        sx = M_inv[0, 0] * gx + M_inv[0, 1] * gy + M_inv[0, 2]
        sy = M_inv[1, 0] * gx + M_inv[1, 1] * gy + M_inv[1, 2]
        u = (2.0 * sx) / 511.0 - 1.0
        v = (2.0 * sy) / 511.0 - 1.0
        grid_np = np.stack([u, v], axis=-1).astype(np.float16)[None]  # (1, H, W, 2)

        mask_512 = get_mask(512, 512, 0.9, 0.9)
        mask3 = np.concatenate([mask_512] * 3, axis=2)
        mask_w = np.clip(
            cv2.warpAffine(mask3, M2.astype(np.float32), dsize=(W, H), flags=cv2.INTER_LINEAR),
            0.0,
            1.0,
        ).astype(np.float32)
        bg_f = (rgb_fit.astype(np.float32) / 255.0) * (1.0 - mask_w)

        x_s_np = transform_keypoint(x_s_info)

        # Calibrate character-specific anime mouth ellipse & pastel rose oral tone from anchor crop.
        # InsightFace 2d106det landmarks 52..71 trace the mouth; we bind to LP lip keypoints [6,12,14,17,19,20]
        # so the soft mouth mask dynamically tracks head yaw/pitch/roll inside the CUDA Graph.
        pts_h = np.concatenate([pts106, np.ones((len(pts106), 1), dtype=np.float32)], axis=1)
        pts_512 = (pts_h @ M_inv.T).astype(np.float32)
        mouth_pts = pts_512[52:72]
        cx_lmk = float(mouth_pts[:, 0].mean())
        cy_lmk = float(mouth_pts[:, 1].mean())
        mw = float(mouth_pts[:, 0].max() - mouth_pts[:, 0].min())
        mh = float(mouth_pts[:, 1].max() - mouth_pts[:, 1].min())
        rx = max(26.0, mw * 0.88)
        ry = max(24.0, max(mh * 1.85, mw * 0.66))

        kp_xy_512 = (x_s_np[0, [6, 12, 14, 17, 19, 20], :2] + 1.0) * (511.0 * 0.5)
        mouth_off_x = cx_lmk - float(kp_xy_512[:, 0].mean())
        mouth_off_y = cy_lmk - float(kp_xy_512[:, 1].mean()) + ry * 0.14
        inv_rx = 1.0 / rx
        inv_ry = 1.0 / ry

        yy_m, xx_m = np.mgrid[0:512, 0:512].astype(np.float32)
        dist_m = np.sqrt(((xx_m - cx_lmk) * inv_rx) ** 2 + ((yy_m - (cy_lmk + ry * 0.12)) * inv_ry) ** 2)
        crop_f = img_crop.astype(np.float32) / 255.0
        luma_m = 0.299 * crop_f[:, :, 0] + 0.587 * crop_f[:, :, 1] + 0.114 * crop_f[:, :, 2]
        skin_ring = (dist_m >= 1.0) & (dist_m <= 1.55) & (yy_m < cy_lmk + ry * 1.15)
        if np.any(skin_ring):
            skin_vals = crop_f[skin_ring]
            skin_lumas = luma_m[skin_ring]
            bright_mask = skin_lumas >= np.percentile(skin_lumas, 55)
            skin_rgb = np.median(skin_vals[bright_mask], axis=0).astype(np.float32)
        else:
            skin_rgb = np.array([0.88, 0.82, 0.80], dtype=np.float32)
        skin_luma = float(0.299 * skin_rgb[0] + 0.587 * skin_rgb[1] + 0.114 * skin_rgb[2])

        # Natural Rose anime oral palette harmonized to the character's own skin brightness
        oral_rgb_np = np.array(
            [
                min(0.96, float(skin_rgb[0]) * 0.88 + 0.05),
                min(0.86, float(skin_rgb[1]) * 0.56 + 0.03),
                min(0.88, float(skin_rgb[2]) * 0.60 + 0.04),
            ],
            dtype=np.float32,
        )
        y_hi = skin_luma * 0.82
        y_lo = skin_luma * 0.36
        inv_y_span = 1.0 / max(y_hi - y_lo, 0.08)
        inv_y_hi = 1.0 / max(y_hi, 0.1)
        y_rim_hi = skin_luma * 0.94
        inv_y_rim_span = 1.0 / max(skin_luma * 0.25, 0.08)
        floor_b = 0.72
        max_lift = 0.90
        rim_warmth = 0.28

        def _render_graph_body() -> Any:
            f3d = bundle.warp_fp16(self._static_fs, self._static_xs, self._static_xd)
            dec_out = bundle.dec_fp16(f3d)
            if self._mouth_grade_enabled:
                rgb_f = dec_out.float()
                lip_xy = self._static_xd[0].index_select(0, bundle.lip_kp_idx_gpu)[:, :2].float()
                kp_center = (lip_xy.mean(dim=0) + 1.0) * (511.0 * 0.5)
                cx = kp_center[0] + mouth_off_x
                cy = kp_center[1] + mouth_off_y
                dx = (bundle.crop_xx_gpu - cx) * inv_rx
                dy = (bundle.crop_yy_gpu - cy) * inv_ry
                dist = torch.sqrt(dx * dx + dy * dy + 1e-6)
                roi = torch.clamp((1.18 - dist) * (1.0 / 0.56), 0.0, 1.0)
                roi = (roi * roi * (3.0 - 2.0 * roi)).unsqueeze(0).unsqueeze(0)

                y = 0.299 * rgb_f[:, 0:1] + 0.587 * rgb_f[:, 1:2] + 0.114 * rgb_f[:, 2:3]
                t = torch.clamp((y_hi - y) * inv_y_span, 0.0, 1.0)
                dark_w = t * t * (3.0 - 2.0 * t)
                depth = floor_b + (1.0 - floor_b) * torch.clamp(y * inv_y_hi, 0.0, 1.0)
                target = self._mouth_oral_rgb * depth
                lift_w = dark_w * roi * (max_lift * self._static_mouth_gate)
                graded = rgb_f * (1.0 - lift_w) + target * lift_w

                r_minus_g = rgb_f[:, 0:1] - rgb_f[:, 1:2]
                not_pink = torch.clamp((0.10 - r_minus_g) * 10.0, 0.0, 1.0)
                mid_dark = torch.clamp((y_rim_hi - y) * inv_y_rim_span, 0.0, 1.0) * (1.0 - dark_w)
                rim_w = mid_dark * not_pink * roi * (rim_warmth * self._static_mouth_gate)
                graded = (graded * (1.0 - rim_w) + self._mouth_skin_rgb * rim_w).clamp(0.0, 1.0)
                dec_out = graded.half()

            warped = F.grid_sample(
                dec_out, self._static_grid, mode="bilinear", padding_mode="border", align_corners=True
            )
            comp = (warped * self._static_mask + self._static_bg).clamp(0.0, 1.0).mul(255.0)
            return comp[0].flip(0).permute(1, 2, 0).contiguous().to(torch.uint8)

        # Capture per-session CUDA Graph for Warp + SPADEDecoder + Anime Mouth Grade + GPU PutBack
        with bundle.gpu_lock:
            self._static_fs = torch.from_numpy(f_s_np).to(device="cuda", dtype=torch.float16).contiguous()
            self._static_xs = torch.from_numpy(x_s_np).to(device="cuda", dtype=torch.float16).contiguous()
            self._static_xd = self._static_xs.clone()
            self._static_grid = torch.from_numpy(grid_np).to(device="cuda", dtype=torch.float16).contiguous()
            self._static_mask = (
                torch.from_numpy(mask_w.transpose(2, 0, 1)[None]).to(device="cuda", dtype=torch.float16).contiguous()
            )
            self._static_bg = (
                torch.from_numpy(bg_f.transpose(2, 0, 1)[None]).to(device="cuda", dtype=torch.float16).contiguous()
            )
            self._static_mouth_gate = torch.zeros((1, 1, 1, 1), device="cuda", dtype=torch.float32)
            self._mouth_oral_rgb = (
                torch.from_numpy(oral_rgb_np.reshape(1, 3, 1, 1)).to(device="cuda", dtype=torch.float32).contiguous()
            )
            self._mouth_skin_rgb = (
                torch.from_numpy(skin_rgb.reshape(1, 3, 1, 1)).to(device="cuda", dtype=torch.float32).contiguous()
            )

            s = torch.cuda.Stream()
            s.wait_stream(torch.cuda.current_stream())
            with torch.cuda.stream(s):
                for _ in range(3):
                    with torch.no_grad():
                        _ = _render_graph_body()
            torch.cuda.current_stream().wait_stream(s)

            graph = torch.cuda.CUDAGraph()
            with torch.cuda.graph(graph):
                with torch.no_grad():
                    self._static_bgr_u8 = _render_graph_body()
            torch.cuda.synchronize()
            self._render_graph = graph

        self._neural_mode = True
        self._blink_start_t = -10.0
        self._next_blink_t = monotonic() + random.uniform(1.8, 3.8)
        self._stop_event.clear()
        self._worker_thread = threading.Thread(
            target=self._audio_motion_worker,
            name=f"ditto-a2m-{id(self):x}",
            daemon=True,
        )
        self._worker_thread.start()

    def on_audio_pcm(self, *, gen: int, seg: int, sample_rate: int, pcm16: bytes) -> None:
        if len(pcm16) < 2:
            return
        with self._state_lock:
            if gen < self._active_gen:
                return
            self._active_gen = max(self._active_gen, gen)
            sr = sample_rate or 24000
            self._pcm_queue.append((gen, sr, pcm16))
            self._last_audio_rx = monotonic()
        self._audio_event.set()

    def on_pose(self, *, pose: str, gen: int) -> None:
        with self._state_lock:
            if gen > 0 and gen < self._active_gen:
                return
            self._active_gen = max(self._active_gen, gen)
            self._pose = pose

    def on_mood(self, *, emotion: str, intensity: float, gen: int) -> None:
        with self._state_lock:
            if gen > 0 and gen < self._active_gen:
                return
            self._active_gen = max(self._active_gen, gen)
            self._emotion = emotion
            self._emotion_intensity = max(0.0, min(1.5, float(intensity)))

    def on_instant_action(self, *, action: str, gen: int) -> None:
        with self._state_lock:
            if gen > 0 and gen < self._active_gen:
                return
            self._active_gen = max(self._active_gen, gen)
            self._action = action
            self._action_started = monotonic()
            self._action_duration = 1.5 if action in {"empathy_nod", "praise_thumbs_up", "praise_clap"} else 1.25

    def on_interrupt(self, *, gen: int) -> None:
        with self._state_lock:
            self._active_gen = max(self._active_gen, gen)
            self._pcm_queue.clear()
            self._motion_frames.clear()
            self._motion_cursor = 0.0
            self._speech_energy = 0.0
            self._vad_alpha = min(self._vad_alpha, 0.15)
            self._action = None
            self._pose = "listening_empathy"
        self._audio_event.set()

    def _audio_motion_worker(self) -> None:
        """Background pipeline: 24kHz PCM16 -> 16kHz -> HuBERT (CPU) -> LMDM CUDA Graph -> motion queue."""
        bundle = self._bundle
        a2m = self._audio2motion
        cond_handler = self._cond_handler
        if bundle is None or a2m is None or cond_handler is None:
            return

        chunksize = (3, 5, 2)
        split_len = int(sum(chunksize) * 0.04 * 16000) + 80  # 6480 samples (405ms)
        left_pad = split_len - int(sum(chunksize[1:]) * 0.04 * 16000)  # 2000 samples (125ms)
        hop_samples = int(chunksize[1] * 0.04 * 16000)  # 3200 samples (200ms)
        seq_frames = a2m.seq_frames  # 80
        valid_clip_len = a2m.valid_clip_len  # 10 (when overlap_v2=70) or 5 (when overlap_v2=75)
        overlap_v2 = a2m.overlap_v2

        stream_16k = np.zeros(left_pad, dtype=np.float32)
        audio_feat = bundle.silence_feat_seq[:overlap_v2].copy()
        feat_buf = np.zeros((0, 1024), dtype=np.float32)
        res_kp_seq: np.ndarray | None = None
        res_kp_seq_valid_start: int | None = None
        local_idx = 0
        global_idx = 0
        cond_idx_start = -overlap_v2
        worker_gen = 0

        def _reset_stream() -> None:
            nonlocal stream_16k, audio_feat, feat_buf, res_kp_seq, res_kp_seq_valid_start
            nonlocal local_idx, global_idx
            stream_16k = np.zeros(left_pad, dtype=np.float32)
            audio_feat = bundle.silence_feat_seq[:overlap_v2].copy()
            feat_buf = np.zeros((0, 1024), dtype=np.float32)
            res_kp_seq = None
            res_kp_seq_valid_start = None
            local_idx = 0
            global_idx = 0
            a2m.kp_cond = a2m.s_kp_cond.copy()
            a2m.clip_idx = 0

        def _run_lmdm_step(aud_seg: np.ndarray, emit_count: int, cur_gen: int, emo_val: int | list[int]) -> None:
            nonlocal res_kp_seq, res_kp_seq_valid_start, local_idx, global_idx
            aud_cond = cond_handler(aud_seg, global_idx + cond_idx_start, emo=emo_val)[None]
            pred_kp_seq = bundle.run_lmdm_fast(a2m.kp_cond, aud_cond)

            if res_kp_seq is None:
                res_kp_seq = pred_kp_seq
                res_kp_seq = a2m._smo(res_kp_seq, 0, res_kp_seq.shape[1])
                res_kp_seq_valid_start = res_kp_seq.shape[1] - a2m.fuse_length
                a2m.clip_idx += 1
                a2m._update_kp_cond(res_kp_seq, res_kp_seq.shape[1] - overlap_v2)
                local_idx += valid_clip_len
                global_idx += valid_clip_len
                return

            res_kp_seq = a2m._fuse(res_kp_seq, pred_kp_seq)
            res_kp_seq = a2m._smo(
                res_kp_seq,
                res_kp_seq.shape[1] - valid_clip_len - a2m.fuse_length,
                res_kp_seq.shape[1] - valid_clip_len + 1,
            )

            a2m.clip_idx += 1
            a2m._update_kp_cond(res_kp_seq, res_kp_seq.shape[1] - overlap_v2)

            assert res_kp_seq_valid_start is not None
            valid_slice = res_kp_seq[:, res_kp_seq_valid_start : res_kp_seq_valid_start + emit_count]
            x_d_list = a2m.cvt_fmt(valid_slice)
            res_kp_seq_valid_start += emit_count
            local_idx += emit_count
            global_idx += emit_count

            if res_kp_seq.shape[1] > seq_frames * 2:
                cut = res_kp_seq.shape[1] - seq_frames * 2
                res_kp_seq = res_kp_seq[:, cut:]
                res_kp_seq_valid_start -= cut

            with self._state_lock:
                if cur_gen < self._active_gen:
                    return
                for item in x_d_list:
                    self._motion_frames.append(item)

        while not self._stop_event.is_set():
            self._audio_event.wait(timeout=0.05)
            self._audio_event.clear()
            if self._stop_event.is_set():
                break

            with self._state_lock:
                cur_gen = self._active_gen
                if cur_gen != worker_gen:
                    worker_gen = cur_gen
                    _reset_stream()

                drained: list[tuple[int, int, bytes]] = []
                while self._pcm_queue:
                    g, sr, raw = self._pcm_queue.popleft()
                    if g >= cur_gen:
                        drained.append((g, sr, raw))
                last_rx = self._last_audio_rx
                emo_val = EMOTION_TO_DITTO_EMO.get(self._emotion, 4)

            if drained:
                # Batch contiguous same-SR chunks before resampling to avoid 40ms edge clicks
                chunks_16k: list[np.ndarray] = []
                batch_sr = drained[0][1]
                batch_bytes = bytearray()
                for _g, sr, raw in drained:
                    even_len = len(raw) - (len(raw) % 2)
                    if sr != batch_sr and batch_bytes:
                        arr = np.frombuffer(batch_bytes, dtype="<i2").astype(np.float32) / 32768.0
                        chunks_16k.append(self._resample_to_16k(arr, batch_sr))
                        batch_bytes = bytearray()
                        batch_sr = sr
                    batch_bytes.extend(raw[:even_len])
                if batch_bytes:
                    arr = np.frombuffer(batch_bytes, dtype="<i2").astype(np.float32) / 32768.0
                    rms = float(np.sqrt(np.mean(arr * arr))) if arr.size else 0.0
                    with self._state_lock:
                        self._speech_energy = min(1.0, max(self._speech_energy * 0.5, rms * 5.0))
                    chunks_16k.append(self._resample_to_16k(arr, batch_sr))
                if chunks_16k:
                    stream_16k = np.concatenate([stream_16k, *chunks_16k], axis=0)

            # Extract HuBERT features for every complete 405ms window (hop 200ms -> 5 frames)
            while len(stream_16k) >= split_len:
                if self._active_gen != worker_gen or self._stop_event.is_set():
                    break
                window = stream_16k[:split_len]
                stream_16k = stream_16k[hop_samples:]
                with bundle.hubert_lock:
                    feat = bundle.wav2feat(window, chunksize=chunksize)
                feat_buf = np.concatenate([feat_buf, feat], axis=0)

            # Flush trailing speech tail after 150ms silence gap so final syllables fuse & close cleanly
            now = monotonic()
            has_pending = (
                len(stream_16k) > left_pad
                or feat_buf.shape[0] > 0
                or res_kp_seq is not None
            )
            if has_pending and last_rx > 0.0 and (now - last_rx >= 0.15) and self._active_gen == worker_gen:
                if len(stream_16k) > left_pad:
                    valid_tail_samples = len(stream_16k) - left_pad
                    tail_frames = max(1, min(chunksize[1], int(math.ceil(valid_tail_samples / 640.0))))
                    padded = np.zeros(split_len, dtype=np.float32)
                    padded[: len(stream_16k)] = stream_16k[:split_len]
                    with bundle.hubert_lock:
                        feat = bundle.wav2feat(padded, chunksize=chunksize)
                    feat_buf = np.concatenate([feat_buf, feat[:tail_frames]], axis=0)
                    stream_16k = np.zeros(left_pad, dtype=np.float32)

                # Append trailing silence frames so the last pending speech chunk completes _fuse
                trail_pad = valid_clip_len + max(0, valid_clip_len - (feat_buf.shape[0] % valid_clip_len))
                if feat_buf.shape[0] > 0:
                    audio_feat = np.concatenate([audio_feat, feat_buf, bundle.silence_feat_seq[:trail_pad]], axis=0)
                    feat_buf = np.zeros((0, 1024), dtype=np.float32)
                elif res_kp_seq is not None:
                    audio_feat = np.concatenate([audio_feat, bundle.silence_feat_seq[:valid_clip_len]], axis=0)

                while local_idx + seq_frames <= len(audio_feat):
                    if self._active_gen != worker_gen or self._stop_event.is_set():
                        break
                    aud_seg = audio_feat[local_idx : local_idx + seq_frames]
                    _run_lmdm_step(aud_seg, valid_clip_len, worker_gen, emo_val)
                _reset_stream()
                continue

            # Normal streaming LMDM trigger when >= valid_clip_len frames accumulated
            if feat_buf.shape[0] >= valid_clip_len and self._active_gen == worker_gen:
                audio_feat = np.concatenate([audio_feat, feat_buf], axis=0)
                feat_buf = np.zeros((0, 1024), dtype=np.float32)

                while local_idx + seq_frames <= len(audio_feat):
                    if self._active_gen != worker_gen or self._stop_event.is_set():
                        break
                    aud_seg = audio_feat[local_idx : local_idx + seq_frames]
                    _run_lmdm_step(aud_seg, valid_clip_len, worker_gen, emo_val)

                if len(audio_feat) > seq_frames * 2:
                    cut = len(audio_feat) - seq_frames * 2
                    audio_feat = audio_feat[cut:]
                    local_idx -= cut

    @staticmethod
    def _resample_to_16k(samples: np.ndarray, sr: int) -> np.ndarray:
        if sr == 16000 or samples.size == 0:
            return samples.astype(np.float32, copy=False)
        g = math.gcd(sr, 16000)
        return resample_poly(samples, 16000 // g, sr // g).astype(np.float32)

    def _compute_blink_idx(self, now: float) -> int:
        blink_dur = 0.34  # 340ms full blink arc (natural anime blink)
        if now >= self._next_blink_t:
            self._blink_start_t = now
            if self._double_blink_pending:
                self._double_blink_pending = False
                self._next_blink_t = now + random.uniform(3.0, 5.4)
            elif random.random() < 0.16:
                self._double_blink_pending = True
                self._next_blink_t = now + 0.44
            else:
                self._next_blink_t = now + random.uniform(2.6, 5.2)

        elapsed = now - self._blink_start_t
        if 0.0 <= elapsed < blink_dur:
            phase = elapsed / blink_dur
            return min(self._blink_len - 1, max(1, int(phase * (self._blink_len - 1)) + 1))
        return 0

    def _compute_pose_and_action_offsets(self, elapsed_sec: float, now: float) -> tuple[float, float, float]:
        with self._state_lock:
            pose = self._pose
            action = self._action
            action_started = self._action_started
            action_dur = self._action_duration
            energy = self._speech_energy
            self._speech_energy *= 0.88

        base_yaw, base_pitch, base_roll = POSE_OFFSETS_DEG.get(pose, (0.0, 0.0, 0.0))

        # Organic multi-harmonic idle breathing & living micro-motion
        breath_pitch = math.sin(elapsed_sec * 1.15) * 1.1 + math.sin(elapsed_sec * 0.43) * 0.6
        sway_yaw = math.sin(elapsed_sec * 0.67) * 1.5 + math.cos(elapsed_sec * 0.31) * 0.8
        sway_roll = math.sin(elapsed_sec * 0.52 + 0.7) * 1.1

        if pose == "listening_empathy":
            # Periodic warm listening micro-nods
            nod_cycle = (elapsed_sec % 2.8) / 2.8
            if nod_cycle < 0.25:
                breath_pitch += math.sin(nod_cycle / 0.25 * math.pi) * 3.8
        elif pose == "lecturing":
            # Expressive emphasis coupled gently to speech energy
            breath_pitch += math.sin(elapsed_sec * 2.6) * (0.6 + energy * 1.8)
            sway_yaw += math.sin(elapsed_sec * 1.1) * (1.2 + energy * 1.5)

        act_yaw = act_pitch = act_roll = 0.0
        if action is not None:
            dt_act = now - action_started
            if dt_act >= action_dur:
                with self._state_lock:
                    if self._action == action and self._action_started == action_started:
                        self._action = None
            else:
                u = dt_act / action_dur
                env = math.sin(u * math.pi)
                if action == "empathy_nod":
                    act_pitch = (math.sin(u * 2.0 * math.pi) * 0.5 + 0.5) * env * 8.0
                    act_roll = env * 4.0
                elif action in {"greet", "farewell"}:
                    act_pitch = env * 7.0
                    act_roll = env * 2.5
                elif action in {"praise_thumbs_up", "praise_clap"}:
                    act_pitch = math.sin(u * 2.0 * math.pi) * 4.5 + env * 2.5
                    act_roll = math.sin(u * math.pi) * 4.0
                elif action == "think_chin":
                    act_yaw = -env * 7.5
                    act_pitch = -env * 5.0
                    act_roll = -env * 6.5
                elif action == "gentle_encourage":
                    act_pitch = env * 4.5
                    act_roll = env * 5.5
                elif action == "board_point":
                    act_yaw = env * 13.0
                    act_pitch = env * 2.0
                    act_roll = -env * 2.0

        target_yaw = base_yaw + sway_yaw + act_yaw
        target_pitch = base_pitch + breath_pitch + act_pitch
        target_roll = base_roll + sway_roll + act_roll

        # Smooth exponential damping (zero snaps between poses/actions)
        smooth = 0.22
        self._cur_yaw += (target_yaw - self._cur_yaw) * smooth
        self._cur_pitch += (target_pitch - self._cur_pitch) * smooth
        self._cur_roll += (target_roll - self._cur_roll) * smooth
        return self._cur_yaw, self._cur_pitch, self._cur_roll

    def _sample_speech_motion(self, dt: float) -> tuple[dict[str, np.ndarray], bool]:
        """Consume 25 FPS motion buffer locked to wall-clock dt (zero A/V drift at any render FPS)."""
        assert self._d0 is not None
        with self._state_lock:
            n = len(self._motion_frames)
            if n == 0:
                self._motion_cursor = 0.0
                return self._d0, False

            # Advance cursor in Ditto 25 FPS frame units
            step = max(0.2, min(4.0, dt * 25.0))
            self._motion_cursor += step
            drop = int(self._motion_cursor)
            frac = self._motion_cursor - drop

            while drop > 0 and len(self._motion_frames) > 1:
                self._motion_frames.popleft()
                drop -= 1
                self._motion_cursor -= 1.0

            if drop > 0 and len(self._motion_frames) == 1:
                last = self._motion_frames.popleft()
                self._motion_cursor = 0.0
                return last, True

            f0 = self._motion_frames[0]
            if len(self._motion_frames) > 1 and frac > 0.01:
                return _lerp_kp_info(f0, self._motion_frames[1], frac), True
            return f0, True

    def _render_fallback_2d(self, elapsed_sec: float) -> tuple[bytes, int]:
        if self._fallback_bgr is None:
            blank = np.full((self._height, self._width, 3), (42, 38, 14), dtype=np.uint8)
            ok, buf = cv2.imencode(".jpg", blank, [cv2.IMWRITE_JPEG_QUALITY, self._jpeg_quality])
            return (buf.tobytes() if ok else b""), CODEC_JPEG

        bh, bw = self._fallback_bgr.shape[:2]
        max_dx = max(0, (bw - self._width) // 2)
        max_dy = max(0, (bh - self._height) // 2)
        dx = math.sin(elapsed_sec * 0.8) * (max_dx * 0.35)
        dy = math.sin(elapsed_sec * 1.8) * (max_dy * 0.35)
        with self._state_lock:
            pose = self._pose
            energy = self._speech_energy
            self._speech_energy *= 0.88
        if pose == "board_guiding":
            dx -= max_dx * 0.55
        elif pose == "lecturing":
            dy -= energy * max_dy * 0.45
        left = int(max(0, min(bw - self._width, max_dx + dx)))
        top = int(max(0, min(bh - self._height, max_dy + dy)))
        crop = self._fallback_bgr[top : top + self._height, left : left + self._width]
        ok, buf = cv2.imencode(".jpg", crop, [cv2.IMWRITE_JPEG_QUALITY, self._jpeg_quality])
        return (buf.tobytes() if ok else b""), CODEC_JPEG

    def render_frame(self, elapsed_sec: float) -> tuple[bytes, int]:
        if not self._neural_mode or self._render_graph is None or self._bundle is None:
            return self._render_fallback_2d(elapsed_sec)

        import torch

        now = monotonic()
        dt = 0.04 if self._last_render_t is None else max(0.01, min(0.25, now - self._last_render_t))
        self._last_render_t = now

        target_kp, has_speech = self._sample_speech_motion(dt)
        if has_speech:
            self._vad_alpha = min(1.0, self._vad_alpha + 0.45)
            self._cur_x_d_info = {k: v.copy() for k, v in target_kp.items()}
        else:
            self._vad_alpha = max(0.0, self._vad_alpha - 0.32)
            if self._cur_x_d_info is None:
                self._cur_x_d_info = {k: v.copy() for k, v in target_kp.items()}
            else:
                self._cur_x_d_info = _lerp_kp_info(self._cur_x_d_info, target_kp, 0.22)

        delta_yaw, delta_pitch, delta_roll = self._compute_pose_and_action_offsets(elapsed_sec, now)
        blink_idx = self._compute_blink_idx(now)

        bundle = self._bundle
        ms = self._motion_stitch
        x_s_info = self._x_s_info
        assert ms is not None and x_s_info is not None and self._cur_x_d_info is not None and self._d0 is not None

        # Refine real-human lip deformation amplitude for delicate anime proportions
        x_d_work = {k: v.copy() for k, v in self._cur_x_d_info.items()}
        if self._lip_corner_scale != 1.0 or self._lip_open_scale != 1.0:
            exp_delta = (x_d_work["exp"] - self._d0["exp"]).reshape(1, 21, 3)
            for kp_idx in (6, 12):
                exp_delta[:, kp_idx, :] *= self._lip_corner_scale
            for kp_idx in (14, 17, 19, 20):
                exp_delta[:, kp_idx, :] *= self._lip_open_scale
            x_d_work["exp"] = self._d0["exp"] + exp_delta.reshape(1, 63)

        with bundle.gpu_lock:
            ms.idx = blink_idx
            _, x_d_np = ms(
                x_s_info,
                x_d_work,
                vad_alpha=self._vad_alpha,
                delta_yaw=delta_yaw,
                delta_pitch=delta_pitch,
                delta_roll=delta_roll,
            )
            self._static_xd.copy_(torch.from_numpy(x_d_np.astype(np.float16, copy=False)), non_blocking=True)
            if self._static_mouth_gate is not None:
                self._static_mouth_gate.fill_(float(self._vad_alpha))
            self._render_graph.replay()
            frame_bgr = self._static_bgr_u8.cpu().numpy()

        ok, buf = cv2.imencode(".jpg", frame_bgr, [cv2.IMWRITE_JPEG_QUALITY, self._jpeg_quality])
        return (buf.tobytes() if ok else b""), CODEC_JPEG

    def close(self) -> None:
        self._stop_event.set()
        self._audio_event.set()
        if self._worker_thread is not None and self._worker_thread.is_alive():
            self._worker_thread.join(timeout=2.0)
        self._worker_thread = None

        self._neural_mode = False
        self._render_graph = None
        self._static_fs = None
        self._static_xs = None
        self._static_xd = None
        self._static_grid = None
        self._static_mask = None
        self._static_bg = None
        self._static_bgr_u8 = None
        self._static_mouth_gate = None
        self._mouth_oral_rgb = None
        self._mouth_skin_rgb = None
        self._fallback_bgr = None
        self._cond_handler = None
        self._audio2motion = None
        self._motion_stitch = None
        self._x_s_info = None
        self._d0 = None
        self._cur_x_d_info = None

        try:
            import torch

            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except Exception:
            pass
