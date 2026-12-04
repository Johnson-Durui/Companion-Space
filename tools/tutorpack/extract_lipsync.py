#!/usr/bin/env python3
"""Offline lip-sync rig & art-matched viseme atlas extractor for Companion Space tutor packs.

Uses each tutor's own anchor portrait and speaking clips (PyAV + NumPy + SciPy + Pillow) to:
1. Locate left/right eyes on anchor.webp and track exact 2D similarity head motion
   (dx, dy, scale, rotDeg) via tight eye-pair & dual-eye Normalized Cross-Correlation (NCC).
2. Detect the sub-pixel mouth center on anchor.webp from similarity-aligned speaking variance.
3. Extract 6 authentic, upright, art-matched mouth visemes (sil, ih, aa, oh, ou, ee) from
   the tutor's own anchor & speaking video frames with soft elliptical feathering and
   skin-ring color lock into mouth_atlas.webp.
4. Track 12 Hz mouth trajectories [tMs, dx, dy, scale, rotDeg, occluded] (incorporating the
   exact rotated eye-to-mouth lever arm) and active motion windows (activeStartMs, activeEndMs)
   across all clips in the pack into lipsync.json.

Run with an environment that has `av`, `numpy`, `scipy`, and `PIL` (e.g. ComfyUI embedded Python).
License: Apache-2.0.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any

try:
    import av  # type: ignore[import-not-found]
except ImportError:
    av = None
try:
    import cv2  # type: ignore[import-not-found]
except ImportError:
    cv2 = None
import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage, signal

REPO_ROOT = Path(__file__).resolve().parents[2]
PACKS_ROOT = REPO_ROOT / "assets" / "avatars" / "packs"
TUTORS_DATA_PATH = Path(__file__).resolve().parent / "tutors-data.json"

VISEME_ORDER = ("sil", "ih", "aa", "oh", "ou", "ee")
SPEAK_SOURCE_SLOTS = ("speak_calm", "speak_explain_a", "speak_explain_b", "speak_board", "intro_voice")
NATIVE_OPEN_MOUTH_SLOTS = frozenset(SPEAK_SOURCE_SLOTS)


def _even(value: int) -> int:
    return value if value % 2 == 0 else value + 1


def _load_tutors_by_id() -> dict[str, dict[str, Any]]:
    data = json.loads(TUTORS_DATA_PATH.read_text(encoding="utf-8-sig"))
    return {entry["id"]: entry for entry in data}


def _load_anchor_rgb(pack_dir: Path, width: int, height: int) -> np.ndarray:
    manifest = json.loads((pack_dir / "manifest.json").read_text(encoding="utf-8-sig"))
    anchor_rel = manifest.get("anchor", "anchor.webp")
    with Image.open(pack_dir / anchor_rel) as im:
        rgb = im.convert("RGB")
        if rgb.size != (width, height):
            rgb = rgb.resize((width, height), Image.Resampling.LANCZOS)
        return np.asarray(rgb, dtype=np.float32)


def _decode_clip_frames(clip_path: Path, step: int = 1) -> tuple[list[np.ndarray], list[int], float, int]:
    """Decode video frames with optional stride (always including first and last frame)."""
    raw_frames: list[np.ndarray] = []
    fps = 24.0
    if av is not None:
        container = av.open(str(clip_path))
        stream = container.streams.video[0]
        fps = float(stream.average_rate) if stream.average_rate else 24.0
        for frame in container.decode(video=0):
            raw_frames.append(frame.to_ndarray(format="rgb24"))
        container.close()
    elif cv2 is not None:
        cap = cv2.VideoCapture(str(clip_path))
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 24.0)
        if not math.isfinite(fps) or fps <= 1.0:
            fps = 24.0
        while True:
            ok, bgr = cap.read()
            if not ok:
                break
            raw_frames.append(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
        cap.release()
    else:
        raise RuntimeError("Neither PyAV (av) nor OpenCV (cv2) is installed to decode video frames.")
    total = len(raw_frames)
    if total == 0:
        return [], [], fps, 0
    if step <= 1:
        indices = list(range(total))
    else:
        indices = list(range(0, total, step))
        if indices[-1] != total - 1:
            indices.append(total - 1)
    sampled = [raw_frames[i] for i in indices]
    return sampled, indices, fps, total


def _luma(rgb: np.ndarray) -> np.ndarray:
    return 0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]


def _edge_mag(gray: np.ndarray) -> np.ndarray:
    gx = ndimage.sobel(gray, axis=1)
    gy = ndimage.sobel(gray, axis=0)
    return np.hypot(gx, gy)


def _ncc_match_subpixel(
    template: np.ndarray,
    search: np.ndarray,
) -> tuple[float, float, float]:
    """Exact FFT Normalized Cross-Correlation of `template` (th, tw) inside `search` (sh, sw).

    Returns (best_x, best_y, ncc_peak) where (best_x, best_y) is the top-left offset of template
    inside search with parabolic sub-pixel refinement.
    """
    th, tw = template.shape
    sh, sw = search.shape
    if sh < th or sw < tw:
        return 0.0, 0.0, 0.0

    if cv2 is not None:
        ncc = cv2.matchTemplate(
            search.astype(np.float32),
            template.astype(np.float32),
            cv2.TM_CCOEFF_NORMED,
        ).astype(np.float64)
        ncc = np.nan_to_num(ncc, nan=-1.0, posinf=1.0, neginf=-1.0)
    else:
        t = template.astype(np.float64)
        t_zm = t - t.mean()
        t_norm = math.sqrt(float(np.sum(t_zm * t_zm)))
        if t_norm < 1e-6:
            return (sw - tw) * 0.5, (sh - th) * 0.5, 0.0

        s = search.astype(np.float64)
        # Cross-correlation via fftconvolve with flipped zero-mean template
        num = signal.fftconvolve(s, t_zm[::-1, ::-1], mode="valid")

        # Local sum & local sum-of-squares over (th, tw) via 2D integral images
        ones = np.ones((th, tw), dtype=np.float64)
        s_sum = signal.fftconvolve(s, ones, mode="valid")
        s_sq = signal.fftconvolve(s * s, ones, mode="valid")
        area = float(th * tw)
        var = np.maximum(s_sq - (s_sum * s_sum) / area, 1e-6)
        ncc = num / (np.sqrt(var) * t_norm)

    oh, ow = ncc.shape
    peak_flat = int(np.argmax(ncc))
    py, px = divmod(peak_flat, ow)
    peak_val = float(ncc[py, px])

    sub_dy = 0.0
    sub_dx = 0.0
    if 0 < py < oh - 1:
        y0, y1, y2 = float(ncc[py - 1, px]), peak_val, float(ncc[py + 1, px])
        d = y0 - 2.0 * y1 + y2
        if abs(d) > 1e-8:
            sub_dy = max(-0.5, min(0.5, 0.5 * (y0 - y2) / d))
    if 0 < px < ow - 1:
        x0, x1, x2 = float(ncc[py, px - 1]), peak_val, float(ncc[py, px + 1])
        d = x0 - 2.0 * x1 + x2
        if abs(d) > 1e-8:
            sub_dx = max(-0.5, min(0.5, 0.5 * (x0 - x2) / d))

    return float(px) + sub_dx, float(py) + sub_dy, peak_val


def _feature_map(rgb: np.ndarray) -> np.ndarray:
    """Blended grayscale + gentle edge map for robust lighting-tolerant NCC tracking."""
    gray = _luma(rgb.astype(np.float32))
    edge = _edge_mag(gray)
    return gray * 0.72 + np.minimum(edge, 180.0) * 0.28


def _detect_anchor_eyes(
    anchor_rgb: np.ndarray,
    head_box: list[float],
    landmarks: dict[str, float],
) -> tuple[tuple[float, float], tuple[float, float]]:
    """Locate left & right eye centers on anchor.webp via global pairwise peak search (works off-center!)."""
    h, w, _ = anchor_rgb.shape
    eye_y = float(landmarks.get("eyeY", 0.35)) * h
    chin_y = float(landmarks.get("chinY", 0.50)) * h
    ec = max(60.0, chin_y - eye_y)
    cx_box = 0.5 * (head_box[0] + head_box[2]) * w

    gray = _luma(anchor_rgb)
    edge = _edge_mag(gray)
    # Eyes have strong horizontal eyelashes, dark pupils & rich iris saturation (background sky has near-zero edge)
    sat = anchor_rgb.max(axis=2) - anchor_rgb.min(axis=2)
    dark = np.maximum(0.0, 210.0 - gray)
    eye_score = ndimage.gaussian_filter(edge * 0.55 + sat * 0.45 + dark * 0.35, sigma=max(3.0, ec * 0.055))

    y0 = max(0, int(round(eye_y - 0.24 * ec)))
    y1 = min(h, int(round(eye_y + 0.24 * ec)))
    x0 = max(0, int(round(max(w * 0.16, head_box[0] * w + 0.04 * w))))
    x1 = min(w, int(round(min(w * 0.84, head_box[2] * w - 0.04 * w))))

    band = eye_score[y0:y1, x0:x1]
    if band.size == 0:
        return (cx_box - 0.38 * ec, eye_y), (cx_box + 0.38 * ec, eye_y)

    # Best score & best y at each horizontal column inside the eye band
    yy = np.arange(y0, y1, dtype=np.float32)[:, None]
    y_prior = np.exp(-0.5 * ((yy - eye_y) / max(10.0, ec * 0.18)) ** 2)
    weighted_band = band * y_prior
    col_best_row = np.argmax(weighted_band, axis=0)
    col_best_val = weighted_band[col_best_row, np.arange(band.shape[1])]

    # Smooth skin-bridge prior below eye midpoint: real eye pairs sit symmetrically above nose/cheeks,
    # never over dark hair/ear/background edges!
    ny0 = max(0, int(round(eye_y + 0.22 * ec)))
    ny1 = min(h, int(round(eye_y + 0.50 * ec)))
    nose_strip_rgb = anchor_rgb[ny0:ny1, :]
    nose_luma = _luma(nose_strip_rgb).mean(axis=0)
    nose_warm = (nose_strip_rgb[..., 0] - nose_strip_rgb[..., 2]).mean(axis=0)
    nose_edge = edge[ny0:ny1, :].mean(axis=0)
    col_skin_bridge = (
        np.clip((nose_luma - 90.0) / 70.0, 0.05, 1.0)
        * np.clip((nose_warm + 4.0) / 18.0, 0.15, 1.0)
        * np.exp(-0.5 * (nose_edge / 42.0) ** 2)
    )

    # Global pairwise search over all plausible inter-eye distances [0.54*ec, 1.05*ec]
    min_d = max(24, int(round(0.54 * ec)))
    max_d = min(band.shape[1] - 1, int(round(1.05 * ec)))
    pref_d = 0.78 * ec
    best_pair_score = -1e18
    best_pair: tuple[int, int] | None = None

    for d in range(min_d, max_d + 1, 2):
        lx_idx = np.arange(0, band.shape[1] - d)
        rx_idx = lx_idx + d
        mids = x0 + 0.5 * (lx_idx + rx_idx)
        mid_cols = np.clip(np.round(mids).astype(np.int32), 0, w - 1)
        mid_prior = np.exp(-0.5 * ((mids - cx_box) / max(72.0, ec * 0.95)) ** 2)
        bridge_prior = 0.25 + 0.75 * col_skin_bridge[mid_cols]
        d_prior = math.exp(-0.5 * ((d - pref_d) / max(14.0, ec * 0.25)) ** 2)
        dy_eyes = np.abs(col_best_row[rx_idx] - col_best_row[lx_idx]).astype(np.float32)
        tilt_prior = np.exp(-0.5 * (dy_eyes / max(10.0, ec * 0.18)) ** 2)
        lv = col_best_val[lx_idx]
        rv = col_best_val[rx_idx]
        pair_scores = (
            (lv + rv + 1.4 * np.sqrt(np.maximum(0.0, lv * rv)))
            * mid_prior
            * bridge_prior
            * d_prior
            * tilt_prior
        )
        j = int(np.argmax(pair_scores))
        sc = float(pair_scores[j])
        if sc > best_pair_score:
            best_pair_score = sc
            best_pair = (int(lx_idx[j]), int(rx_idx[j]))

    if best_pair is None:
        return (cx_box - 0.38 * ec, eye_y), (cx_box + 0.38 * ec, eye_y)

    li, ri = best_pair
    lex = float(x0 + li)
    ley = float(y0 + col_best_row[li])
    rex = float(x0 + ri)
    rey = float(y0 + col_best_row[ri])
    return (lex, ley), (rex, rey)


class _DualEyeTracker:
    """Tracks exact 2D face similarity transform (eye_mid_cur, scale, rot_rad, conf) per frame."""

    def __init__(
        self,
        anchor_rgb: np.ndarray,
        left_eye: tuple[float, float],
        right_eye: tuple[float, float],
        ec: float,
    ) -> None:
        self.h, self.w, _ = anchor_rgb.shape
        self.feat_ref = _feature_map(anchor_rgb)
        self.lex, self.ley = left_eye
        self.rex, self.rey = right_eye
        self.eye_mid_x = 0.5 * (self.lex + self.rex)
        self.eye_mid_y = 0.5 * (self.ley + self.rey)
        self.eye_dist = max(24.0, math.hypot(self.rex - self.lex, self.rey - self.ley))
        self.ref_angle = math.atan2(self.rey - self.ley, self.rex - self.lex)
        self.ec = ec

        # 1. Tight eye-pair + nose-bridge template + +-9 deg rotated bank for large head tilts (e.g. tutor-lingyao)
        px0 = max(0, int(round(self.lex - 0.26 * self.eye_dist)))
        px1 = min(self.w, int(round(self.rex + 0.26 * self.eye_dist)))
        py0 = max(0, int(round(self.eye_mid_y - 0.26 * self.eye_dist)))
        py1 = min(self.h, int(round(self.eye_mid_y + 0.38 * self.eye_dist)))
        self.pair_box = (px0, py0, px1, py1)
        self.pair_tpl = self.feat_ref[py0:py1, px0:px1].copy()
        # Rotate the full anchor feature map around pair_box center so rotated templates have zero black borders
        pcx = 0.5 * (px0 + px1 - 1)
        pcy = 0.5 * (py0 + py1 - 1)
        pw_t = px1 - px0
        ph_t = py1 - py0
        self.pair_tpl_bank: list[tuple[float, np.ndarray]] = [(0.0, self.pair_tpl)]
        for ang_deg in (-9.0, 9.0):
            # Sample anchor rotated by +ang_deg (clockwise in image coords -> matches head tilted by +ang_deg)
            rad = math.radians(-ang_deg)
            ux = np.linspace(-(pw_t - 1) * 0.5, (pw_t - 1) * 0.5, pw_t, dtype=np.float32)
            uy = np.linspace(-(ph_t - 1) * 0.5, (ph_t - 1) * 0.5, ph_t, dtype=np.float32)
            gy, gx = np.meshgrid(uy, ux, indexing="ij")
            cos_r, sin_r = math.cos(rad), math.sin(rad)
            sx = np.clip(pcx + gx * cos_r - gy * sin_r, 0.0, self.w - 1.001)
            sy = np.clip(pcy + gx * sin_r + gy * cos_r, 0.0, self.h - 1.001)
            x0i = np.floor(sx).astype(np.int32)
            y0i = np.floor(sy).astype(np.int32)
            x1i = np.minimum(x0i + 1, self.w - 1)
            y1i = np.minimum(y0i + 1, self.h - 1)
            fx = sx - x0i
            fy = sy - y0i
            top = self.feat_ref[y0i, x0i] * (1.0 - fx) + self.feat_ref[y0i, x1i] * fx
            bot = self.feat_ref[y1i, x0i] * (1.0 - fx) + self.feat_ref[y1i, x1i] * fx
            self.pair_tpl_bank.append((ang_deg, (top * (1.0 - fy) + bot * fy).astype(np.float32)))

        # 2. Individual left & right eye templates for exact roll & scale measurement
        ew = max(26, min(68, int(round(self.eye_dist * 0.48))))
        eh = max(22, min(56, int(round(self.eye_dist * 0.40))))
        self.left_box = self._clamped_box(self.lex, self.ley, ew, eh)
        self.right_box = self._clamped_box(self.rex, self.rey, ew, eh)
        self.left_tpl = self.feat_ref[self.left_box[1] : self.left_box[3], self.left_box[0] : self.left_box[2]].copy()
        self.right_tpl = self.feat_ref[
            self.right_box[1] : self.right_box[3], self.right_box[0] : self.right_box[2]
        ].copy()

    def _clamped_box(self, cx: float, cy: float, bw: int, bh: int) -> tuple[int, int, int, int]:
        x0 = max(0, min(self.w - bw, int(round(cx - bw * 0.5))))
        y0 = max(0, min(self.h - bh, int(round(cy - bh * 0.5))))
        return (x0, y0, x0 + bw, y0 + bh)

    def _match_box(
        self,
        feat: np.ndarray,
        tpl: np.ndarray,
        ref_box: tuple[int, int, int, int],
        pred_dx: float,
        pred_dy: float,
        radius: int,
    ) -> tuple[float, float, float]:
        x0, y0, x1, y1 = ref_box
        tw = x1 - x0
        th = y1 - y0
        sx0 = max(0, int(round(x0 + pred_dx)) - radius)
        sy0 = max(0, int(round(y0 + pred_dy)) - radius)
        sx1 = min(self.w, int(round(x1 + pred_dx)) + radius)
        sy1 = min(self.h, int(round(y1 + pred_dy)) + radius)
        if sx1 - sx0 < tw + 2 or sy1 - sy0 < th + 2:
            return pred_dx, pred_dy, 0.0
        bx, by, peak = _ncc_match_subpixel(tpl, feat[sy0:sy1, sx0:sx1])
        dx = (sx0 + bx) - x0
        dy = (sy0 + by) - y0
        return dx, dy, peak

    def track_sequence(self, frames: list[np.ndarray]) -> list[tuple[float, float, float, float, float]]:
        """Track a sequence of frames, returning (eye_dx, eye_dy, scale, rot_rad, conf) per frame."""
        results: list[tuple[float, float, float, float, float]] = []
        prev_dx = 0.0
        prev_dy = 0.0
        prev_scale = 1.0
        prev_rot = 0.0
        for i, frm in enumerate(frames):
            feat = _feature_map(frm)
            # Velocity-gated coarse eye-pair search around previous position; uses +-9 deg rotated bank
            # whenever head roll drops 0-deg NCC so 10-14 deg head tilts + 30px pans stay tightly locked!
            search_r = 26 if i > 0 else 20
            cdx, cdy, cconf = self._match_box(feat, self.pair_tpl, self.pair_box, prev_dx, prev_dy, search_r)
            coarse_ang_deg = 0.0
            if cconf < 0.52:
                for ang_deg, rtpl in self.pair_tpl_bank[1:]:
                    adx, ady, aconf = self._match_box(feat, rtpl, self.pair_box, prev_dx, prev_dy, search_r)
                    if aconf > cconf + 0.03:
                        cdx, cdy, cconf = adx, ady, aconf
                        coarse_ang_deg = ang_deg
            if cconf < 0.48:
                # Wider fallback search over all 3 roll templates around prev position & origin
                for ang_deg, rtpl in self.pair_tpl_bank:
                    wdx, wdy, wconf = self._match_box(feat, rtpl, self.pair_box, prev_dx, prev_dy, 48)
                    jump_dist = math.hypot(wdx - prev_dx, wdy - prev_dy)
                    penalized = wconf - 0.003 * jump_dist
                    if penalized > cconf and (jump_dist <= 24.0 or wconf >= 0.62):
                        cdx, cdy, cconf = wdx, wdy, wconf
                        coarse_ang_deg = ang_deg

            # Clamp unconfident single-frame teleports
            step_dist = math.hypot(cdx - prev_dx, cdy - prev_dy)
            if i > 0 and step_dist > 22.0 and cconf < 0.64:
                blend = 18.0 / step_dist
                cdx = prev_dx + (cdx - prev_dx) * blend
                cdy = prev_dy + (cdy - prev_dy) * blend

            # Predict rotated left/right eye centers from coarse_ang_deg so refinement starts right on the eyes!
            coarse_rad = math.radians(coarse_ang_deg)
            c_cos, c_sin = math.cos(coarse_rad), math.sin(coarse_rad)
            lvx, lvy = self.lex - self.eye_mid_x, self.ley - self.eye_mid_y
            rvx, rvy = self.rex - self.eye_mid_x, self.rey - self.eye_mid_y
            pred_ldx = cdx + (lvx * c_cos - lvy * c_sin - lvx)
            pred_ldy = cdy + (lvx * c_sin + lvy * c_cos - lvy)
            pred_rdx = cdx + (rvx * c_cos - rvy * c_sin - rvx)
            pred_rdy = cdy + (rvx * c_sin + rvy * c_cos - rvy)

            ldx, ldy, lconf = self._match_box(feat, self.left_tpl, self.left_box, pred_ldx, pred_ldy, 12)
            rdx, rdy, rconf = self._match_box(feat, self.right_tpl, self.right_box, pred_rdx, pred_rdy, 12)

            lx_cur = self.lex + ldx
            ly_cur = self.ley + ldy
            rx_cur = self.rex + rdx
            ry_cur = self.rey + rdy

            cur_dist = math.hypot(rx_cur - lx_cur, ry_cur - ly_cur)
            raw_scale = cur_dist / self.eye_dist
            raw_rot = math.atan2(ry_cur - ly_cur, rx_cur - lx_cur) - self.ref_angle
            mid_err = math.hypot(0.5 * (ldx + rdx) - cdx, 0.5 * (ldy + rdy) - cdy)

            # Allow up to 14 deg real head roll while keeping horizontal glasses drift & scale tightly bounded!
            if (
                min(lconf, rconf) >= 0.34
                and mid_err <= 8.0
                and abs(ldx - pred_ldx) <= 10.0
                and abs(rdx - pred_rdx) <= 10.0
                and abs(ldy - pred_ldy) <= 12.0
                and abs(rdy - pred_rdy) <= 12.0
                and 0.90 <= raw_scale <= 1.10
                and abs(math.degrees(raw_rot)) <= 15.0
            ):
                eye_dx = 0.5 * (ldx + rdx)
                eye_dy = 0.5 * (ldy + rdy)
                scale = max(0.96, min(1.04, 1.0 + 0.45 * (raw_scale - 1.0)))
                rot_rad = max(math.radians(-14.0), min(math.radians(14.0), raw_rot))
                if i > 0 and abs(math.degrees(rot_rad - prev_rot)) > 6.5:
                    rot_rad = prev_rot + math.copysign(math.radians(6.5), rot_rad - prev_rot)
                conf = float(0.45 * cconf + 0.275 * lconf + 0.275 * rconf)
            else:
                eye_dx = cdx
                eye_dy = cdy
                scale = 1.0 + 0.88 * (prev_scale - 1.0)
                rot_rad = coarse_rad if abs(coarse_ang_deg) > 0.1 else 0.90 * prev_rot
                conf = float(cconf)

            if conf >= 0.30:
                prev_dx = eye_dx
                prev_dy = eye_dy
                prev_scale = scale
                prev_rot = rot_rad
            results.append((eye_dx, eye_dy, scale, rot_rad, conf))
        return results

    def mouth_pose_from_eyes(
        self,
        mx: float,
        my: float,
        eye_dx: float,
        eye_dy: float,
        scale: float,
        rot_rad: float,
    ) -> tuple[float, float, float, float]:
        """Project anchor mouth center (mx, my) through exact eye similarity transform.

        Returns (mouth_dx, mouth_dy, scale, rot_deg).
        """
        vx = mx - self.eye_mid_x
        vy = my - self.eye_mid_y
        cos_r = math.cos(rot_rad)
        sin_r = math.sin(rot_rad)
        cur_mx = (self.eye_mid_x + eye_dx) + scale * (vx * cos_r - vy * sin_r)
        cur_my = (self.eye_mid_y + eye_dy) + scale * (vx * sin_r + vy * cos_r)
        return cur_mx - mx, cur_my - my, scale, math.degrees(rot_rad)


def _refine_mouth_with_jaw_contour(
    frame_rgb: np.ndarray,
    ref_contour_edge: np.ndarray,
    contour_mask: np.ndarray,
    pred_mx: float,
    pred_my: float,
    scale: float,
    rot_deg: float,
    max_radius: int = 12,
) -> tuple[float, float, float]:
    """Refine eye-predicted mouth center using a mouth-masked nose-tip + jawline edge template.

    Compensates for 3D head yaw and small eye-roll lever-arm errors (e.g. glasses characters)
    without ever being fooled by mouth opening/closing because the inner mouth hole is masked out.
    """
    ch, cw = ref_contour_edge.shape
    sh = ch + 2 * max_radius
    sw = cw + 2 * max_radius
    # Sample a de-rotated search patch centered at (pred_mx, pred_my)
    search_rgb = _crop_aligned_patch(frame_rgb, pred_mx, pred_my, sw, sh, scale=scale, rot_deg=rot_deg)
    search_edge = _edge_mag(_luma(search_rgb))

    # Weighted zero-mean NCC strictly on nose-tip + chin/jawline contour pixels (mask=0 inside mouth!)
    w_sum = float(contour_mask.sum())
    if w_sum < 10.0:
        return 0.0, 0.0, 0.0
    t_mean = float((ref_contour_edge * contour_mask).sum()) / w_sum
    t_zm = (ref_contour_edge - t_mean) * contour_mask
    t_norm = math.sqrt(float(np.sum(t_zm * t_zm)))
    if t_norm < 1e-5:
        return 0.0, 0.0, 0.0

    # FFT masked correlation over valid shifts [-max_radius, +max_radius]
    num = signal.fftconvolve(search_edge, t_zm[::-1, ::-1], mode="valid")
    s_sum = signal.fftconvolve(search_edge, contour_mask[::-1, ::-1], mode="valid")
    s_sq = signal.fftconvolve(search_edge * search_edge, contour_mask[::-1, ::-1], mode="valid")
    var = np.maximum(s_sq - (s_sum * s_sum) / w_sum, 1e-5)
    ncc = num / (np.sqrt(var) * t_norm)

    # Mild Gaussian prior favoring small refinements near eye prediction
    oh, ow = ncc.shape
    yy, xx = np.mgrid[0:oh, 0:ow].astype(np.float64)
    cy, cx = (oh - 1) * 0.5, (ow - 1) * 0.5
    prior = np.exp(-0.5 * (((xx - cx) ** 2 + (yy - cy) ** 2) / (11.0**2)))
    scored = ncc * (0.75 + 0.25 * prior)

    peak_flat = int(np.argmax(scored))
    py, px = divmod(peak_flat, ow)
    peak_ncc = float(ncc[py, px])
    if peak_ncc < 0.42:
        return 0.0, 0.0, peak_ncc

    # Sub-pixel parabolic refinement in local de-rotated coordinates
    sub_dy = 0.0
    sub_dx = 0.0
    if 0 < py < oh - 1:
        y0, y1, y2 = float(scored[py - 1, px]), float(scored[py, px]), float(scored[py + 1, px])
        d = y0 - 2.0 * y1 + y2
        if abs(d) > 1e-8:
            sub_dy = max(-0.5, min(0.5, 0.5 * (y0 - y2) / d))
    if 0 < px < ow - 1:
        x0, x1, x2 = float(scored[py, px - 1]), float(scored[py, px]), float(scored[py, px + 1])
        d = x0 - 2.0 * x1 + x2
        if abs(d) > 1e-8:
            sub_dx = max(-0.5, min(0.5, 0.5 * (x0 - x2) / d))

    loc_dx = float(px) + sub_dx - cx
    loc_dy = float(py) + sub_dy - cy
    # Convert local de-rotated refinement offset back into image coordinates
    rad = math.radians(rot_deg)
    cos_r = math.cos(rad)
    sin_r = math.sin(rad)
    img_dx = scale * (loc_dx * cos_r - loc_dy * sin_r)
    img_dy = scale * (loc_dx * sin_r + loc_dy * cos_r)
    # Confidence-weighted damping avoids jitter while cleanly snapping yaw/tilt offsets
    weight = max(0.0, min(1.0, (peak_ncc - 0.42) / 0.28))
    return img_dx * weight, img_dy * weight, peak_ncc


def _resample_scaled_patch(
    frame_rgb: np.ndarray,
    cx: float,
    cy: float,
    pw: int,
    ph: int,
    scale_x: float = 1.0,
    scale_y: float = 1.0,
    rot_deg: float = 0.0,
) -> np.ndarray:
    """Sample a (ph, pw, 3) patch with independent horizontal/vertical scale (for yaw-foreshortened templates)."""
    h, w, _ = frame_rgb.shape
    ux = np.linspace(-(pw - 1) * 0.5, (pw - 1) * 0.5, pw, dtype=np.float32) / max(0.35, scale_x)
    uy = np.linspace(-(ph - 1) * 0.5, (ph - 1) * 0.5, ph, dtype=np.float32) / max(0.35, scale_y)
    gy, gx = np.meshgrid(uy, ux, indexing="ij")

    rad = math.radians(rot_deg)
    cos_r = math.cos(rad)
    sin_r = math.sin(rad)
    sx = np.clip(cx + (gx * cos_r - gy * sin_r), 0.0, w - 1.001)
    sy = np.clip(cy + (gx * sin_r + gy * cos_r), 0.0, h - 1.001)
    x0 = np.floor(sx).astype(np.int32)
    y0 = np.floor(sy).astype(np.int32)
    x1 = np.minimum(x0 + 1, w - 1)
    y1 = np.minimum(y0 + 1, h - 1)
    fx = (sx - x0)[..., None]
    fy = (sy - y0)[..., None]

    f = frame_rgb.astype(np.float32)
    top = f[y0, x0] * (1.0 - fx) + f[y0, x1] * fx
    bot = f[y1, x0] * (1.0 - fx) + f[y1, x1] * fx
    return top * (1.0 - fy) + bot * fy


def _mouth_rgb_feature(rgb: np.ndarray) -> np.ndarray:
    """3-channel float32 feature emphasizing coral lips + skin brightness (rejects grey/pink blush false peaks)."""
    f = rgb.astype(np.float32)
    luma = 0.299 * f[..., 0] + 0.587 * f[..., 1] + 0.114 * f[..., 2]
    lip_red = (f[..., 0] - 0.5 * (f[..., 1] + f[..., 2])) * 2.2
    rg_diff = (f[..., 0] - f[..., 1]) * 1.8
    return np.stack((luma, lip_red, rg_diff), axis=-1)


def _match_multichannel_ncc(tpl: np.ndarray, search: np.ndarray) -> tuple[float, float, float]:
    """Sub-pixel multi-channel normalized cross-correlation (uses SIMD cv2 when available)."""
    th, tw = tpl.shape[:2]
    sh, sw = search.shape[:2]
    if sh < th or sw < tw:
        return (sw - tw) * 0.5, (sh - th) * 0.5, 0.0
    if cv2 is not None:
        ncc = cv2.matchTemplate(
            search.astype(np.float32),
            tpl.astype(np.float32),
            cv2.TM_CCOEFF_NORMED,
        ).astype(np.float64)
        ncc = np.nan_to_num(ncc, nan=-1.0, posinf=1.0, neginf=-1.0)
        oh, ow = ncc.shape
        peak_flat = int(np.argmax(ncc))
        py, px = divmod(peak_flat, ow)
        peak_val = float(ncc[py, px])
        sub_dy = 0.0
        sub_dx = 0.0
        if 0 < py < oh - 1:
            y0, y1, y2 = float(ncc[py - 1, px]), peak_val, float(ncc[py + 1, px])
            d = y0 - 2.0 * y1 + y2
            if abs(d) > 1e-8:
                sub_dy = max(-0.5, min(0.5, 0.5 * (y0 - y2) / d))
        if 0 < px < ow - 1:
            x0, x1, x2 = float(ncc[py, px - 1]), peak_val, float(ncc[py, px + 1])
            d = x0 - 2.0 * x1 + x2
            if abs(d) > 1e-8:
                sub_dx = max(-0.5, min(0.5, 0.5 * (x0 - x2) / d))
        return float(px) + sub_dx, float(py) + sub_dy, peak_val
    # Fallback without cv2: match on luma channel
    return _ncc_match_subpixel(tpl[..., 0], search[..., 0])


def _track_closed_mouth_sequence(
    frames: list[np.ndarray],
    anchor_rgb: np.ndarray,
    mx: float,
    my: float,
    pw: int,
    ph: int,
    eye_mouth_poses: list[tuple[float, float, float, float, float]],
    ref_contour_edge: np.ndarray,
    contour_mask: np.ndarray,
) -> list[tuple[float, float, float, float, float]]:
    """Directly track closed-mouth lip template anchored on eye-predicted pose.

    - Uses a tight lip+philtrum RGB+lip-redness template (~64% of patch size) so it locks
      exclusively onto the closed mouth line rather than cheek blush, eyes, or jawline.
    - Searches around the eye-predicted mouth pose with generous vertical slack (+-30px)
      to immediately eliminate +10..20px eye-blink downward spikes, while staying tightly
      anchored to the head during large 3/4 yaw turns (e.g. speak_board / board_point).
    Returns list of (mdx, mdy, scale, rot_deg, mouth_ncc) per frame.
    """
    h, w, _ = anchor_rgb.shape
    tw = _even(max(44, int(round(pw * 0.64))))
    th = _even(max(32, int(round(ph * 0.64))))
    # Build frontal + gently yaw-foreshortened (0.82x) lip templates centered cleanly at (mx, my)
    tpl_bank: list[tuple[float, np.ndarray]] = [
        (1.0, _mouth_rgb_feature(_resample_scaled_patch(anchor_rgb, mx, my, tw, th, scale_x=1.0))),
        (0.82, _mouth_rgb_feature(_resample_scaled_patch(anchor_rgb, mx, my, _even(max(34, int(round(tw * 0.82)))), th, scale_x=0.82))),
    ]

    def _match_at(
        frm_rgb: np.ndarray,
        tpl: np.ndarray,
        center_dx: float,
        center_dy: float,
        radius_x: int,
        radius_y: int,
    ) -> tuple[float, float, float]:
        t_h, t_w = tpl.shape[:2]
        cx_pred = mx + center_dx
        cy_pred = my + center_dy
        sx0 = max(0, int(round(cx_pred - t_w * 0.5)) - radius_x)
        sy0 = max(0, int(round(cy_pred - t_h * 0.5)) - radius_y)
        sx1 = min(w, int(round(cx_pred + t_w * 0.5)) + radius_x)
        sy1 = min(h, int(round(cy_pred + t_h * 0.5)) + radius_y)
        if sx1 - sx0 < t_w + 2 or sy1 - sy0 < t_h + 2:
            return center_dx, center_dy, 0.0
        search_feat = _mouth_rgb_feature(frm_rgb[sy0:sy1, sx0:sx1])
        bx, by, peak = _match_multichannel_ncc(tpl, search_feat)
        cur_cx = sx0 + bx + (t_w - 1) * 0.5
        cur_cy = sy0 + by + (t_h - 1) * 0.5
        return cur_cx - mx, cur_cy - my, peak

    results: list[tuple[float, float, float, float, float]] = []
    prev_dx = 0.0
    prev_dy = 0.0
    prev_rot = 0.0
    prev_sc = 1.0
    for idx_f, frm in enumerate(frames):
        eye_mdx, eye_mdy, sc_v, rdeg, eye_conf = eye_mouth_poses[idx_f]
        if idx_f > 0 and abs(rdeg - prev_rot) > 4.5 and eye_conf < 0.72:
            rdeg = prev_rot + math.copysign(4.5, rdeg - prev_rot)

        # Search around eye-predicted pose (generous vertical slack undoes blink drops;
        # horizontal slack corrects 3/4 yaw lever-arm error while never drifting onto cheeks!)
        rx_eye = 26 if abs(eye_mdx) > 25.0 else 18
        ry_eye = 32
        candidates: list[tuple[float, float, float]] = []
        candidates.append(_match_at(frm, tpl_bank[0][1], eye_mdx, eye_mdy, rx_eye, ry_eye))
        if abs(eye_mdx) > 28.0 or candidates[0][2] < 0.80:
            cdx, cdy, cncc = _match_at(frm, tpl_bank[1][1], eye_mdx, eye_mdy, rx_eye + 6, ry_eye)
            # Slight preference for frontal template unless foreshortened clearly fits 3/4 turn better
            candidates.append((cdx, cdy, cncc - 0.015))
        # Also search tightly around prev_dx/prev_dy ONLY when close to eye prediction
        if idx_f > 0 and math.hypot(prev_dx - eye_mdx, prev_dy - eye_mdy) <= 28.0:
            candidates.append(_match_at(frm, tpl_bank[0][1], prev_dx, prev_dy, 14, 14))

        # Score candidates by NCC minus gentle distance prior toward temporal continuity
        best_dx, best_dy, best_ncc = max(
            candidates,
            key=lambda c: c[2] - 0.0012 * math.hypot(c[0] - prev_dx, c[1] - prev_dy),
        )

        # Reject matches that jump implausibly far above the eyes or off-face relative to eye prediction
        eye_delta_x = abs(best_dx - eye_mdx)
        eye_delta_y = best_dy - eye_mdy
        plausible = eye_delta_x <= 32.0 and -34.0 <= eye_delta_y <= 18.0

        if best_ncc >= 0.70 and plausible:
            final_dx, final_dy = best_dx, best_dy
            # When mouth didn't move vertically while eye tracker dropped (blink), hold calm scale/rot
            if abs(final_dy - prev_dy) < 2.5 and (eye_mdy - final_dy) > 5.0:
                sc_v = prev_sc
                rdeg = prev_rot * 0.9
        elif best_ncc >= 0.55 and plausible:
            jdx, jdy, _jconf = _refine_mouth_with_jaw_contour(
                frm, ref_contour_edge, contour_mask, mx + eye_mdx, my + eye_mdy, sc_v, rdeg, max_radius=14
            )
            w_m = (best_ncc - 0.55) / 0.15
            final_dx = w_m * best_dx + (1.0 - w_m) * (eye_mdx + jdx)
            final_dy = w_m * best_dy + (1.0 - w_m) * (eye_mdy + jdy)
        else:
            jdx, jdy, _jconf = _refine_mouth_with_jaw_contour(
                frm, ref_contour_edge, contour_mask, mx + eye_mdx, my + eye_mdy, sc_v, rdeg, max_radius=12
            )
            final_dx, final_dy = eye_mdx + jdx, eye_mdy + jdy

        prev_dx = final_dx
        prev_dy = final_dy
        prev_sc = sc_v
        prev_rot = rdeg
        results.append((final_dx, final_dy, sc_v, rdeg, best_ncc))
    return results


def _crop_aligned_patch(
    frame_rgb: np.ndarray,
    cx: float,
    cy: float,
    pw: int,
    ph: int,
    scale: float = 1.0,
    rot_deg: float = 0.0,
) -> np.ndarray:
    """Bilinearly sample an upright (ph, pw, 3) patch centered at (cx, cy) undoing (scale, rot_deg)."""
    h, w, _ = frame_rgb.shape
    ux = np.linspace(-(pw - 1) * 0.5, (pw - 1) * 0.5, pw, dtype=np.float32)
    uy = np.linspace(-(ph - 1) * 0.5, (ph - 1) * 0.5, ph, dtype=np.float32)
    gy, gx = np.meshgrid(uy, ux, indexing="ij")

    rad = math.radians(rot_deg)
    cos_r = math.cos(rad)
    sin_r = math.sin(rad)
    sx = cx + scale * (gx * cos_r - gy * sin_r)
    sy = cy + scale * (gx * sin_r + gy * cos_r)

    sx = np.clip(sx, 0.0, w - 1.001)
    sy = np.clip(sy, 0.0, h - 1.001)
    x0 = np.floor(sx).astype(np.int32)
    y0 = np.floor(sy).astype(np.int32)
    x1 = np.minimum(x0 + 1, w - 1)
    y1 = np.minimum(y0 + 1, h - 1)
    fx = (sx - x0)[..., None]
    fy = (sy - y0)[..., None]

    f = frame_rgb.astype(np.float32)
    top = f[y0, x0] * (1.0 - fx) + f[y0, x1] * fx
    bot = f[y1, x0] * (1.0 - fx) + f[y1, x1] * fx
    return top * (1.0 - fy) + bot * fy


def _make_elliptical_alpha(pw: int, ph: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return (feather_alpha, inner_mouth_mask, outer_skin_ring_mask) of shape (ph, pw).

    Uses an asymmetric vertical radius (tighter upper radius below philtrum/nostrils,
    fuller lower radius covering lower lip & chin curve) to prevent nostril-shadow ghosting.
    """
    yy, xx = np.mgrid[0:ph, 0:pw].astype(np.float32)
    cy = (ph - 1) * 0.46
    nx = (xx - (pw - 1) * 0.5) / max(1.0, pw * 0.49)
    dy = yy - cy
    ry_top = max(1.0, ph * 0.38)
    ry_bot = max(1.0, ph * 0.51)
    ny = np.where(dy < 0.0, dy / ry_top, dy / ry_bot)
    r = np.hypot(nx, ny)
    # Generous solid interior (r <= 0.60) completely covers anime smiles; smooth cosine feather to 0.98
    alpha = np.where(
        r <= 0.60,
        1.0,
        np.where(r >= 0.98, 0.0, 0.5 * (1.0 + np.cos(math.pi * (r - 0.60) / (0.98 - 0.60)))),
    ).astype(np.float32)
    inner = r <= 0.62
    ring = (r >= 0.68) & (r <= 0.96)
    return alpha, inner, ring


def _color_match_patch(patch: np.ndarray, ref_patch: np.ndarray, ring_mask: np.ndarray) -> np.ndarray:
    """Match patch skin tone/exposure to anchor ref_patch using only the outer skin ring."""
    ref_ring = ref_patch[ring_mask]
    cur_ring = patch[ring_mask]
    ref_mean = ref_ring.mean(axis=0)
    cur_mean = cur_ring.mean(axis=0)
    ref_std = np.maximum(ref_ring.std(axis=0), 4.0)
    cur_std = np.maximum(cur_ring.std(axis=0), 4.0)
    gain = np.clip(ref_std / cur_std, 0.88, 1.12)
    bias = np.clip(ref_mean - gain * cur_mean, -24.0, 24.0)
    return np.clip(patch * gain[None, None, :] + bias[None, None, :], 0.0, 255.0)


def _detect_mouth_center(
    anchor_rgb: np.ndarray,
    tracker: _DualEyeTracker,
    speak_frames_and_poses: list[tuple[np.ndarray, tuple[float, float, float, float, float]]],
    landmarks: dict[str, float],
) -> tuple[float, float, int, int]:
    """Locate sub-pixel mouth center (mx, my) and patch size (pw, ph) on anchor canvas."""
    h, w, _ = anchor_rgb.shape
    eye_y = tracker.eye_mid_y
    chin_y = float(landmarks.get("chinY", 0.50)) * h
    ec = max(60.0, chin_y - eye_y)
    cx_est = tracker.eye_mid_x

    # Search window strictly below nose and above chin border
    sy0 = max(0, int(round(eye_y + 0.48 * ec)))
    sy1 = min(h, int(round(eye_y + 0.88 * ec)))
    sx0 = max(0, int(round(cx_est - 0.52 * ec)))
    sx1 = min(w, int(round(cx_est + 0.52 * ec)))
    sw = sx1 - sx0
    sh = sy1 - sy0

    anchor_sub = anchor_rgb[sy0:sy1, sx0:sx1]
    anchor_luma = _luma(anchor_sub)
    anchor_red = anchor_sub[..., 0] - 0.5 * (anchor_sub[..., 1] + anchor_sub[..., 2])

    # Sample each speaking frame into anchor's mouth search box via exact inverse eye similarity transform
    score_map = np.zeros((sh, sw), dtype=np.float32)
    count = 0
    box_cx = 0.5 * (sx0 + sx1 - 1)
    box_cy = 0.5 * (sy0 + sy1 - 1)
    for frm, (eye_dx, eye_dy, scale, rot_rad, conf) in speak_frames_and_poses:
        if conf < 0.58:
            continue
        mdx, mdy, sc, rdeg = tracker.mouth_pose_from_eyes(box_cx, box_cy, eye_dx, eye_dy, scale, rot_rad)
        aligned_sub = _crop_aligned_patch(frm, box_cx + mdx, box_cy + mdy, sw, sh, scale=sc, rot_deg=rdeg)
        luma_drop = np.maximum(0.0, anchor_luma - _luma(aligned_sub) - 6.0)
        red_shift = np.maximum(
            0.0, (aligned_sub[..., 0] - 0.5 * (aligned_sub[..., 1] + aligned_sub[..., 2])) - anchor_red - 4.0
        )
        abs_diff = np.abs(aligned_sub - anchor_sub).mean(axis=2)
        score_map += luma_drop * 1.35 + red_shift * 1.1 + np.maximum(0.0, abs_diff - 10.0) * 0.45
        count += 1

    if count > 0:
        score_map /= float(count)

    smooth = ndimage.gaussian_filter(score_map, sigma=max(2.0, ec * 0.032))
    yy, xx = np.mgrid[0:sh, 0:sw].astype(np.float32)
    x_prior = np.exp(-0.5 * ((xx + sx0 - cx_est) / max(10.0, ec * 0.20)) ** 2)
    y_prior = np.exp(-0.5 * ((yy + sy0 - (eye_y + 0.68 * ec)) / max(10.0, ec * 0.16)) ** 2)
    weighted = smooth * x_prior * y_prior

    if float(weighted.max()) > 1.0:
        thresh = float(weighted.max()) * 0.72
        mask = weighted >= thresh
        w_vals = weighted[mask]
        my = sy0 + float((yy[mask] * w_vals).sum() / w_vals.sum())
        mx = sx0 + float((xx[mask] * w_vals).sum() / w_vals.sum())
    else:
        lip_edge = np.abs(ndimage.sobel(anchor_luma, axis=0)) * x_prior * y_prior
        py, px = np.unravel_index(int(np.argmax(lip_edge)), lip_edge.shape)
        mx = sx0 + float(px)
        my = sy0 + float(py)

    # Nudge gently toward resting lip line on anchor so closed-mouth smile sits squarely inside patch
    lip_band_r = max(6, int(round(ec * 0.09)))
    ly0 = max(sy0, int(round(my)) - lip_band_r)
    ly1 = min(sy1, int(round(my)) + lip_band_r + 1)
    lx0 = max(sx0, int(round(mx)) - max(10, int(round(ec * 0.14))))
    lx1 = min(sx1, int(round(mx)) + max(10, int(round(ec * 0.14))) + 1)
    if ly1 > ly0 + 4 and lx1 > lx0 + 6:
        patch_luma = _luma(anchor_rgb[ly0:ly1, lx0:lx1])
        row_dark = patch_luma.max(axis=1) - patch_luma.min(axis=1)
        row_grad = np.abs(np.diff(patch_luma, axis=0)).mean(axis=1)
        row_score = row_dark[:-1] * 0.4 + row_grad * 1.4
        lip_y = ly0 + float(np.argmax(row_score)) + 0.5
        my = 0.62 * my + 0.38 * (lip_y + ec * 0.02)

    # Scale-adaptive patch size for 576p / 720p / 1080p canvases, keeping top edge strictly below nostrils
    res_scale = max(1.0, h / 1024.0)
    pw = _even(max(int(round(98 * res_scale)), min(int(round(136 * res_scale)), int(round(ec * 0.84)))))
    ph = _even(max(int(round(62 * res_scale)), min(int(round(88 * res_scale)), int(round(ec * 0.52)))))
    my = my + 0.04 * ph
    return round(mx, 2), round(my, 2), pw, ph


def _measure_mouth_shape(
    patch: np.ndarray,
    anchor_patch: np.ndarray,
    inner_mask: np.ndarray,
    ring_mask: np.ndarray,
) -> dict[str, float]:
    """Measure open-mouth geometry (area, width, height, aspect) and outer-ring seam error."""
    matched = _color_match_patch(patch, anchor_patch, ring_mask)
    seam_err = float(np.abs(matched[ring_mask] - anchor_patch[ring_mask]).mean())

    a_luma = _luma(anchor_patch)
    c_luma = _luma(matched)
    a_red = anchor_patch[..., 0] - 0.5 * (anchor_patch[..., 1] + anchor_patch[..., 2])
    c_red = matched[..., 0] - 0.5 * (matched[..., 1] + matched[..., 2])

    luma_drop = a_luma - c_luma
    red_gain = c_red - a_red
    rgb_diff = np.abs(matched - anchor_patch).mean(axis=2)

    # Mouth interior pixels: distinctly darker OR clearly pinker/warmer than resting closed skin
    open_mask = inner_mask & ((luma_drop > 15.0) | ((luma_drop > 7.5) & (red_gain > 7.0)) | (rgb_diff > 24.0))
    open_mask = ndimage.binary_opening(open_mask, iterations=1)
    area = int(open_mask.sum())
    if area < 8:
        return {
            "area": 0.0,
            "width": 0.0,
            "height": 0.0,
            "aspect": 1.0,
            "seam_err": seam_err,
            "mean_drop": 0.0,
            "center_err": 99.0,
        }

    ys, xs = np.where(open_mask)
    w_span = float(np.percentile(xs, 95) - np.percentile(xs, 5)) + 1.0
    h_span = float(np.percentile(ys, 95) - np.percentile(ys, 5)) + 1.0
    aspect = w_span / max(1.0, h_span)
    mean_drop = float(luma_drop[open_mask].mean())
    ph, pw = inner_mask.shape
    cx_err = abs(float(xs.mean()) - (pw - 1) * 0.5) / max(1.0, pw * 0.5)
    cy_err = abs(float(ys.mean()) - (ph - 1) * 0.5) / max(1.0, ph * 0.5)
    center_err = math.hypot(cx_err, cy_err)
    return {
        "area": float(area),
        "width": w_span,
        "height": h_span,
        "aspect": aspect,
        "seam_err": seam_err,
        "mean_drop": mean_drop,
        "center_err": center_err,
    }


def _select_viseme_patches(
    anchor_patch: np.ndarray,
    candidates: list[dict[str, Any]],
    inner_mask: np.ndarray,
    ring_mask: np.ndarray,
) -> tuple[dict[str, np.ndarray], dict[str, dict[str, Any]]]:
    """Pick 5 visually distinct, well-centered, frontal open-mouth visemes (ih, aa, oh, ou, ee)."""
    # Strict quality filter: clean frontal skin ring (seam_err <= 6.2 rejects yawed/nose-shifted frames!)
    valid = [
        c
        for c in candidates
        if c["area"] >= 35.0 and c["seam_err"] <= 6.2 and c["mean_drop"] >= 11.0 and c["center_err"] <= 0.36
    ]
    if len(valid) < 10:
        valid = [
            c
            for c in candidates
            if c["area"] >= 25.0 and c["seam_err"] <= 9.0 and c["mean_drop"] >= 8.0 and c["center_err"] <= 0.44
        ]
    if len(valid) < 6:
        valid = [
            c
            for c in candidates
            if c["area"] >= 18.0 and c["seam_err"] <= 14.0 and c["mean_drop"] >= 5.0
        ]
    if not valid:
        valid = sorted(candidates, key=lambda c: (-c["area"], c["seam_err"]))[:12]

    max_area = max((c["area"] for c in valid), default=1.0)
    max_h = max((c["height"] for c in valid), default=1.0)
    max_w = max((c["width"] for c in valid), default=1.0)

    for c in valid:
        c["matched"] = _color_match_patch(c["patch"], anchor_patch, ring_mask)

    chosen_patches: list[np.ndarray] = [anchor_patch]
    used: set[str] = set()

    def _min_dist_from_chosen(cand: dict[str, Any]) -> float:
        mp = cand["matched"][inner_mask]
        return min(float(np.abs(mp - p[inner_mask]).mean()) for p in chosen_patches)

    def _pick_best(score_fn, min_visual_diff: float = 3.0) -> dict[str, Any]:
        pool = [c for c in valid if c["key"] not in used] or valid
        distinct = [c for c in pool if _min_dist_from_chosen(c) >= min_visual_diff]
        active_pool = distinct if distinct else pool
        best = max(active_pool, key=score_fn)
        used.add(best["key"])
        chosen_patches.append(best["matched"])
        return best

    # 1. aa: largest clean frontal jaw opening (strong seam & centering penalty keeps nose out of patch!)
    c_aa = _pick_best(
        lambda c: (
            2.2 * (c["area"] / max_area)
            + 1.8 * (c["height"] / max_h)
            + 0.4 * (c["width"] / max_w)
            - 0.34 * c["seam_err"]
            - 2.2 * c["center_err"]
        ),
        min_visual_diff=4.0,
    )

    # 2. ou: compact rounded puckered 'o'/'u' (strictly rounded aspect <= 1.45, genuine dark cavity)
    c_ou = _pick_best(
        lambda c: (
            -2.4 * c["aspect"]
            - 3.8 * max(0.0, c["aspect"] - 1.38)
            + 1.4 * math.exp(-((c["area"] / max_area - 0.34) / 0.22) ** 2)
            + 0.65 * (c["height"] / max_h)
            + 0.022 * min(60.0, c["mean_drop"])
            - 0.34 * c["seam_err"]
            - 2.2 * c["center_err"]
        ),
        min_visual_diff=2.8,
    )

    # 3. ee: wide horizontal open smile (high aspect >= 2.2, clearly open with real interior)
    c_ee = _pick_best(
        lambda c: (
            2.0 * min(3.6, c["aspect"])
            - 2.8 * max(0.0, 2.0 - c["aspect"])
            + 1.5 * (c["width"] / max_w)
            + 1.1 * math.exp(-((c["area"] / max_area - 0.48) / 0.24) ** 2)
            + 0.016 * min(60.0, c["mean_drop"])
            - 0.34 * c["seam_err"]
            - 2.2 * c["center_err"]
        ),
        min_visual_diff=2.8,
    )

    # 4. oh: medium-large rounded oval opening (penalize wide closed-teeth grins with aspect > 1.55!)
    c_oh = _pick_best(
        lambda c: (
            1.7 * math.exp(-((c["area"] / max_area - 0.62) / 0.20) ** 2)
            + 1.5 * math.exp(-((c["aspect"] - 1.32) / 0.34) ** 2)
            - 3.2 * max(0.0, c["aspect"] - 1.55)
            + 0.75 * (c["height"] / max_h)
            + 0.020 * min(60.0, c["mean_drop"])
            - 0.34 * c["seam_err"]
            - 2.2 * c["center_err"]
        ),
        min_visual_diff=2.5,
    )

    # 5. ih: small clearly-parted horizontal opening (penalize narrow O-shapes with aspect < 1.85!)
    c_ih = _pick_best(
        lambda c: (
            2.0 * math.exp(-((c["area"] / max_area - 0.28) / 0.16) ** 2)
            + 1.2 * min(3.0, c["aspect"])
            - 3.4 * max(0.0, 1.85 - c["aspect"])
            + 0.014 * min(60.0, c["mean_drop"])
            - 0.34 * c["seam_err"]
            - 2.2 * c["center_err"]
        ),
        min_visual_diff=2.2,
    )

    selected = {
        "sil": anchor_patch.copy(),
        "ih": c_ih["matched"],
        "aa": c_aa["matched"],
        "oh": c_oh["matched"],
        "ou": c_ou["matched"],
        "ee": c_ee["matched"],
    }
    meta = {
        "sil": {"source": "anchor", "frame": 0, "area": 0.0, "aspect": 1.0, "seam_err": 0.0},
        "ih": {k: round(v, 2) if isinstance(v, float) else v for k, v in c_ih.items() if k not in ("patch", "matched")},
        "aa": {k: round(v, 2) if isinstance(v, float) else v for k, v in c_aa.items() if k not in ("patch", "matched")},
        "oh": {k: round(v, 2) if isinstance(v, float) else v for k, v in c_oh.items() if k not in ("patch", "matched")},
        "ou": {k: round(v, 2) if isinstance(v, float) else v for k, v in c_ou.items() if k not in ("patch", "matched")},
        "ee": {k: round(v, 2) if isinstance(v, float) else v for k, v in c_ee.items() if k not in ("patch", "matched")},
    }
    return selected, meta


def _compute_active_window(
    frames_rgb: list[np.ndarray],
    indices: list[int],
    fps: float,
    total_frames: int,
    is_speak_clip: bool,
    mouth_box: tuple[int, int, int, int],
) -> tuple[int, int]:
    """Find active motion start/end timestamps (ms) so speaking loops crossfade before dead tails."""
    dur_ms = int(round((total_frames / max(1.0, fps)) * 1000.0))
    if len(frames_rgb) < 4 or dur_ms <= 1600:
        return 0, dur_ms

    f0 = frames_rgb[0].astype(np.float32)
    h, w, _ = f0.shape
    mask = np.ones((h, w), dtype=np.float32)
    if is_speak_clip:
        mx0, my0, mx1, my1 = mouth_box
        mask[max(0, my0) : min(h, my1), max(0, mx0) : min(w, mx1)] = 0.0
    denom = max(1.0, float(mask.sum()) * 3.0)

    diffs = [float((np.abs(frm.astype(np.float32) - f0) * mask[..., None]).sum()) / denom for frm in frames_rgb]
    arr = np.asarray(diffs, dtype=np.float32)
    peak = float(arr.max())
    baseline = float(min(arr[0], arr[-1]))
    if peak - baseline < 1.2:
        return int(round(dur_ms * 0.06)), int(round(dur_ms * 0.88))

    thresh = baseline + (peak - baseline) * (0.24 if is_speak_clip else 0.18)
    active_idx = np.where(arr >= thresh)[0]
    if len(active_idx) == 0:
        return int(round(dur_ms * 0.08)), int(round(dur_ms * 0.86))

    start_frame = max(0, indices[int(active_idx[0])] - 2)
    end_frame = min(total_frames - 1, indices[int(active_idx[-1])] + 3)
    start_ms = int(round((start_frame / max(1.0, fps)) * 1000.0))
    end_ms = int(round((end_frame / max(1.0, fps)) * 1000.0))

    start_ms = max(0, min(start_ms, 900))
    if end_ms - start_ms < 1800:
        end_ms = min(dur_ms, max(end_ms, start_ms + 2200))
    if is_speak_clip:
        end_ms = min(end_ms, max(start_ms + 2000, dur_ms - 420))
    return start_ms, min(dur_ms, end_ms)


def _process_single_tutor(
    pack_name: str,
    tutor_entry: dict[str, Any],
    preview_dir: str | None = None,
    packs_root: Path | None = None,
    viseme_source: Path | None = None,
    tracks_only: bool = False,
) -> dict[str, Any]:
    pack_dir = (packs_root if packs_root is not None else PACKS_ROOT) / pack_name
    manifest = json.loads((pack_dir / "manifest.json").read_text(encoding="utf-8-sig"))
    canvas = manifest.get("canvas") or {"width": 576, "height": 1024, "fps": 24}
    w = int(canvas["width"])
    h = int(canvas["height"])
    clips_map: dict[str, str] = manifest.get("clips") or {}
    clip_meta_map: dict[str, Any] = manifest.get("clip_meta") or {}
    if not clips_map:
        return {"pack": pack_name, "skipped": True}

    anchor_rgb = _load_anchor_rgb(pack_dir, w, h)
    head_box = tutor_entry.get("headBox") or [0.16, 0.10, 0.84, 0.50]
    landmarks = tutor_entry.get("landmarks") or {"crownY": 0.12, "eyeY": 0.34, "chinY": 0.48}
    eye_y = float(landmarks["eyeY"]) * h
    chin_y = float(landmarks["chinY"]) * h
    ec = max(60.0, chin_y - eye_y)

    left_eye, right_eye = _detect_anchor_eyes(anchor_rgb, head_box, landmarks)
    tracker = _DualEyeTracker(anchor_rgb, left_eye, right_eye, ec)

    existing_rig_path = pack_dir / "lipsync.json"
    atlas_path = pack_dir / "mouth_atlas.webp"
    reuse_existing_atlas = (
        tracks_only and existing_rig_path.is_file() and atlas_path.is_file()
    )

    # Pass 1: Decode & track speaking clips (12 Hz) plus optional external viseme calibration source
    speak_cache: dict[str, tuple[list[np.ndarray], list[int], float, int, list[tuple[float, float, float, float, float]]]] = {}
    viseme_cache: dict[str, tuple[list[np.ndarray], list[int], float, int, list[tuple[float, float, float, float, float]]]] = {}
    detect_samples: list[tuple[np.ndarray, tuple[float, float, float, float, float]]] = []

    if not reuse_existing_atlas:
        if viseme_source is not None and viseme_source.is_file():
            v_frames, v_indices, v_fps, v_total = _decode_clip_frames(viseme_source, step=1)
            v_poses = tracker.track_sequence(v_frames)
            viseme_cache["viseme_source"] = (v_frames, v_indices, v_fps, v_total, v_poses)
            for i in range(0, len(v_frames), 2):
                detect_samples.append((v_frames[i], v_poses[i]))

        for slot in SPEAK_SOURCE_SLOTS:
            rel = clips_map.get(slot)
            if not rel:
                continue
            clip_path = pack_dir / rel
            if not clip_path.is_file():
                continue
            frames, indices, fps, total = _decode_clip_frames(clip_path, step=2)
            poses = tracker.track_sequence(frames)
            speak_cache[slot] = (frames, indices, fps, total, poses)
            if not viseme_cache and slot in ("speak_calm", "speak_explain_a", "speak_explain_b"):
                for i in range(0, len(frames), 2):
                    detect_samples.append((frames[i], poses[i]))

    if reuse_existing_atlas:
        prev_rig = json.loads(existing_rig_path.read_text(encoding="utf-8-sig"))
        mouth_cfg = prev_rig["mouth"]
        mx = float(mouth_cfg["cx"])
        my = float(mouth_cfg["cy"])
        pw = int(mouth_cfg["width"])
        ph = int(mouth_cfg["height"])
        alpha_mask, inner_mask, ring_mask = _make_elliptical_alpha(pw, ph)
        anchor_patch = _crop_aligned_patch(anchor_rgb, mx, my, pw, ph)
        ring_rgb = list(mouth_cfg.get("ringRgb") or [round(float(v), 1) for v in anchor_patch[ring_mask].mean(axis=0)])
        viseme_meta = prev_rig.get("visemeMeta") or {}
        with Image.open(atlas_path) as aim:
            atlas_rgba = np.asarray(aim.convert("RGBA"), dtype=np.uint8)
    else:
        mx, my, pw, ph = _detect_mouth_center(anchor_rgb, tracker, detect_samples, landmarks)
        alpha_mask, inner_mask, ring_mask = _make_elliptical_alpha(pw, ph)
        anchor_patch = _crop_aligned_patch(anchor_rgb, mx, my, pw, ph)
        ring_rgb = [round(float(v), 1) for v in anchor_patch[ring_mask].mean(axis=0)]

    # Build mouth-masked nose-tip + jawline contour template on anchor for Stage-2 sub-pixel refinement
    cw = _even(max(pw + 44, int(round(ec * 1.24))))
    ch = _even(max(ph + 40, int(round(ec * 0.94))))
    ref_contour_rgb = _crop_aligned_patch(anchor_rgb, mx, my, cw, ch)
    ref_contour_edge = _edge_mag(_luma(ref_contour_rgb))
    cy_grid, cx_grid = np.mgrid[0:ch, 0:cw].astype(np.float32)
    nx_c = (cx_grid - (cw - 1) * 0.5) / max(1.0, pw * 0.44)
    ny_c = (cy_grid - (ch - 1) * 0.5) / max(1.0, ph * 0.44)
    r_mouth_hole = np.hypot(nx_c, ny_c)
    # Keep nose tip, cheek edges & sharp V-jawline; zero out mouth interior & outer corners
    nx_out = (cx_grid - (cw - 1) * 0.5) / max(1.0, cw * 0.48)
    ny_out = (cy_grid - (ch - 1) * 0.5) / max(1.0, ch * 0.48)
    r_outer = np.hypot(nx_out, ny_out)
    contour_mask = ((r_mouth_hole >= 0.86) & (r_outer <= 0.98)).astype(np.float64)

    if not reuse_existing_atlas:
        # Pass 2: Extract jaw-refined, de-rotated, near-frontal candidate visemes from calibration clip (or speaking clips)
        candidates: list[dict[str, Any]] = []
        candidate_source_cache = viseme_cache if viseme_cache else speak_cache
        for slot, (frames, indices, _fps, _total, poses) in candidate_source_cache.items():
            for i, frm in enumerate(frames):
                eye_dx, eye_dy, scale, rot_rad, conf = poses[i]
                if conf < 0.58 or abs(math.degrees(rot_rad)) > 5.5 or abs(eye_dx) > 18.0 or abs(eye_dy) > 18.0:
                    continue
                mdx, mdy, sc, rdeg = tracker.mouth_pose_from_eyes(mx, my, eye_dx, eye_dy, scale, rot_rad)
                rdx, rdy, _jconf = _refine_mouth_with_jaw_contour(
                    frm, ref_contour_edge, contour_mask, mx + mdx, my + mdy, sc, rdeg, max_radius=12
                )
                mdx += rdx
                mdy += rdy
                patch = _crop_aligned_patch(frm, mx + mdx, my + mdy, pw, ph, scale=sc, rot_deg=rdeg)
                metrics = _measure_mouth_shape(patch, anchor_patch, inner_mask, ring_mask)
                if metrics["area"] >= 14.0:
                    candidates.append({
                        "key": f"{slot}:{indices[i]}",
                        "source": slot,
                        "frame": int(indices[i]),
                        "patch": patch,
                        **metrics,
                    })

        viseme_patches, viseme_meta = _select_viseme_patches(anchor_patch, candidates, inner_mask, ring_mask)

        # Assemble horizontal RGBA WebP atlas (sil, ih, aa, oh, ou, ee)
        atlas_rgba = np.zeros((ph, pw * len(VISEME_ORDER), 4), dtype=np.uint8)
        for v_idx, vis in enumerate(VISEME_ORDER):
            rgb = viseme_patches[vis]
            # Feather outer border RGB smoothly toward anchor skin so alpha blend has zero halo
            border_w = np.clip((alpha_mask - 0.12) / 0.58, 0.0, 1.0)[..., None]
            clean_rgb = rgb * border_w + anchor_patch * (1.0 - border_w)
            tile = np.zeros((ph, pw, 4), dtype=np.uint8)
            tile[..., :3] = np.clip(np.round(clean_rgb), 0, 255).astype(np.uint8)
            tile[..., 3] = np.clip(np.round(alpha_mask * 255.0), 0, 255).astype(np.uint8)
            atlas_rgba[:, v_idx * pw : (v_idx + 1) * pw, :] = tile

        Image.fromarray(atlas_rgba, mode="RGBA").save(atlas_path, format="WEBP", quality=92, method=5)

    # Pass 3: Track exact mouth trajectory + occlusion + active window across ALL clips in the pack
    mouth_bbox = (
        int(round(mx - pw * 0.5)),
        int(round(my - ph * 0.5)),
        int(round(mx + pw * 0.5)),
        int(round(my + ph * 0.5)),
    )
    clips_out: dict[str, Any] = {}

    for slot, rel in sorted(clips_map.items()):
        clip_path = pack_dir / rel
        if not clip_path.is_file():
            continue
        if slot in speak_cache:
            frames, indices, fps, total, poses = speak_cache[slot]
        else:
            frames, indices, fps, total = _decode_clip_frames(clip_path, step=2)
            poses = tracker.track_sequence(frames)
            if slot == "speak_explain_a" and preview_dir:
                speak_cache[slot] = (frames, indices, fps, total, poses)

        if not frames:
            continue

        meta_entry = clip_meta_map.get(slot)
        mouth_mode = meta_entry.get("mouth_mode") if isinstance(meta_entry, dict) else None
        if mouth_mode == "closed_base":
            is_speak_native_open = False
        elif mouth_mode == "native_open":
            is_speak_native_open = True
        else:
            is_speak_native_open = slot in NATIVE_OPEN_MOUTH_SLOTS

        # Convert eye similarity poses to mouth-center poses; on closed-base & gesture clips,
        # use direct closed-mouth template tracking to eliminate eye-blink downward spikes & 3/4 drift!
        eye_mouth_poses: list[tuple[float, float, float, float, float]] = []
        for eye_dx, eye_dy, sc, rot_rad, conf_e in poses:
            mdx, mdy, sc_v, rdeg = tracker.mouth_pose_from_eyes(mx, my, eye_dx, eye_dy, sc, rot_rad)
            eye_mouth_poses.append((mdx, mdy, sc_v, rdeg, conf_e))

        mouth_nccs: np.ndarray | None = None
        if not is_speak_native_open:
            tracked = _track_closed_mouth_sequence(
                frames,
                anchor_rgb,
                mx,
                my,
                pw,
                ph,
                eye_mouth_poses,
                ref_contour_edge,
                contour_mask,
            )
            raw_mouth = [(t[0], t[1], t[2], t[3]) for t in tracked]
            mouth_nccs = np.array([t[4] for t in tracked], dtype=np.float32)
        else:
            raw_mouth = []
            for idx_f, (mdx, mdy, sc_v, rdeg, _conf_e) in enumerate(eye_mouth_poses):
                rdx, rdy, _jconf = _refine_mouth_with_jaw_contour(
                    frames[idx_f], ref_contour_edge, contour_mask, mx + mdx, my + mdy, sc_v, rdeg, max_radius=12
                )
                raw_mouth.append((mdx + rdx, mdy + rdy, sc_v, rdeg))
        dxs = np.array([m[0] for m in raw_mouth], dtype=np.float32)
        dys = np.array([m[1] for m in raw_mouth], dtype=np.float32)
        scales = np.array([m[2] for m in raw_mouth], dtype=np.float32)
        rots = np.array([m[3] for m in raw_mouth], dtype=np.float32)
        confs = np.array([p[4] for p in poses], dtype=np.float32)

        if len(dxs) >= 5:
            # Median despike + outlier-jump interpolation + gentle 5-tap smoothing eliminates single-frame jumps
            dxs = ndimage.median_filter(dxs, size=3, mode="nearest")
            dys = ndimage.median_filter(dys, size=3, mode="nearest")
            scales = ndimage.median_filter(scales, size=3, mode="nearest")
            rots = ndimage.median_filter(rots, size=3, mode="nearest")
            for _pass in range(2):
                for k in range(1, len(dxs) - 1):
                    mid_x = 0.5 * (dxs[k - 1] + dxs[k + 1])
                    mid_y = 0.5 * (dys[k - 1] + dys[k + 1])
                    if math.hypot(float(dxs[k] - mid_x), float(dys[k] - mid_y)) > 9.5:
                        dxs[k] = mid_x
                        dys[k] = mid_y
                    mid_r = 0.5 * (rots[k - 1] + rots[k + 1])
                    if abs(float(rots[k] - mid_r)) > 4.0:
                        rots[k] = mid_r
            kernel = np.array([0.1, 0.2, 0.4, 0.2, 0.1], dtype=np.float32)
            dxs = ndimage.convolve1d(dxs, kernel, mode="nearest")
            dys = ndimage.convolve1d(dys, kernel, mode="nearest")
            scales = ndimage.convolve1d(scales, kernel, mode="nearest")
            rots = ndimage.convolve1d(rots, kernel, mode="nearest")
            dxs[0] = 0.0
            dys[0] = 0.0
            scales[0] = 1.0
            rots[0] = 0.0
            if indices[-1] == total - 1:
                dxs[-1] = 0.0
                dys[-1] = 0.0
                scales[-1] = 1.0
                rots[-1] = 0.0
        elif len(dxs) >= 3:
            dxs = ndimage.median_filter(dxs, size=3, mode="nearest")
            dys = ndimage.median_filter(dys, size=3, mode="nearest")
            scales = ndimage.median_filter(scales, size=3, mode="nearest")
            rots = ndimage.median_filter(rots, size=3, mode="nearest")
            dxs[0] = 0.0
            dys[0] = 0.0
            scales[0] = 1.0
            rots[0] = 0.0

        tracks: list[list[float]] = []
        for i, frm in enumerate(frames):
            t_ms = int(round((indices[i] / max(1.0, fps)) * 1000.0))
            dx_v = float(dxs[i])
            dy_v = float(dys[i])
            sc_v = float(scales[i])
            rot_v = float(rots[i])
            conf_v = float(confs[i])

            # Gate occlusion primarily on outer skin-ring structural mismatch (real hand/chin occlusion)
            # and closed-mouth template drop (hand covering mouth), never dropping lip-sync on benign blinks!
            patch = _crop_aligned_patch(frm, mx + dx_v, my + dy_v, pw, ph, scale=sc_v, rot_deg=rot_v)
            matched = _color_match_patch(patch, anchor_patch, ring_mask)
            ring_diff = float(np.abs(matched[ring_mask] - anchor_patch[ring_mask]).mean())
            m_ncc = float(mouth_nccs[i]) if mouth_nccs is not None else 1.0
            if ring_diff > 32.0 or (conf_v < 0.18 and ring_diff > 18.0) or (m_ncc < 0.42 and ring_diff > 16.0):
                occluded = 1.0
            elif ring_diff > 22.0:
                occluded = round((ring_diff - 22.0) / 10.0, 2)
            elif m_ncc < 0.52 and ring_diff > 12.0:
                occluded = round(max(0.0, min(1.0, (0.52 - m_ncc) / 0.12)), 2)
            elif conf_v < 0.22 and ring_diff > 14.0:
                occluded = round((ring_diff - 14.0) / 10.0, 2)
            else:
                occluded = 0.0

            tracks.append([
                t_ms,
                round(dx_v, 2),
                round(dy_v, 2),
                round(sc_v, 3),
                round(rot_v, 2),
                occluded,
            ])

        active_start_ms, active_end_ms = _compute_active_window(
            frames, indices, fps, total, slot in NATIVE_OPEN_MOUTH_SLOTS, mouth_bbox
        )
        clips_out[slot] = {
            "durationMs": int(round((total / max(1.0, fps)) * 1000.0)),
            "activeStartMs": active_start_ms,
            "activeEndMs": active_end_ms,
            "nativeMouthOpen": is_speak_native_open,
            "tracks": tracks,
        }

    rig_payload = {
        "schema_version": 1,
        "characterId": pack_name,
        "canvas": {"width": w, "height": h},
        "atlasUrl": "mouth_atlas.webp",
        "visemes": list(VISEME_ORDER),
        "mouth": {
            "cx": mx,
            "cy": my,
            "width": pw,
            "height": ph,
            "ringRgb": ring_rgb,
        },
        "visemeMeta": viseme_meta,
        "clips": clips_out,
    }
    rig_path = pack_dir / "lipsync.json"
    rig_path.write_text(json.dumps(rig_payload, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")

    if preview_dir:
        out_dir = Path(preview_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        _save_visual_preview(out_dir, pack_name, anchor_rgb, mx, my, pw, ph, atlas_rgba, speak_cache, clips_out)

    # Compute mean occluded ratio across speaking clips as a tracking sanity metric
    speak_occs = [
        tr[5]
        for s in ("speak_calm", "speak_explain_a", "speak_explain_b", "speak_board")
        if s in clips_out
        for tr in clips_out[s]["tracks"]
    ]
    mean_speak_occ = round(float(np.mean(speak_occs)), 3) if speak_occs else 0.0

    return {
        "pack": pack_name,
        "mouth": rig_payload["mouth"],
        "atlasBytes": atlas_path.stat().st_size,
        "rigBytes": rig_path.stat().st_size,
        "clipsTracked": len(clips_out),
        "meanSpeakOcc": mean_speak_occ,
        "visemeMeta": {k: {"area": v["area"], "aspect": v["aspect"], "seam": v["seam_err"]} for k, v in viseme_meta.items()},
    }


def _save_visual_preview(
    out_dir: Path,
    pack_name: str,
    anchor_rgb: np.ndarray,
    mx: float,
    my: float,
    pw: int,
    ph: int,
    atlas_rgba: np.ndarray,
    speak_cache: dict[str, Any],
    clips_out: dict[str, Any],
) -> None:
    """Save a zoomed face diagnostic sheet comparing original vs rotated/scaled composited visemes."""
    h, w, _ = anchor_rgb.shape
    crop_r = int(max(pw, ph) * 1.38)
    cx0 = max(0, int(round(mx - crop_r)))
    cy0 = max(0, int(round(my - crop_r * 1.15)))
    cx1 = min(w, int(round(mx + crop_r)))
    cy1 = min(h, int(round(my + crop_r * 0.85)))

    base_frame = anchor_rgb.copy()
    dx, dy, sc, rot_deg = 0.0, 0.0, 1.0, 0.0
    if "speak_explain_a" in speak_cache and "speak_explain_a" in clips_out:
        frames, _indices, _fps, _total, _poses = speak_cache["speak_explain_a"]
        tracks = clips_out["speak_explain_a"]["tracks"]
        mid = len(frames) // 3
        if 0 <= mid < len(frames) and mid < len(tracks):
            base_frame = frames[mid].astype(np.float32)
            dx, dy, sc, rot_deg = tracks[mid][1], tracks[mid][2], tracks[mid][3], tracks[mid][4]

    tile_w = cx1 - cx0
    tile_h = cy1 - cy0
    cols = len(VISEME_ORDER) + 1
    sheet = Image.new("RGB", (tile_w * cols, tile_h + 24), (20, 22, 26))
    draw = ImageDraw.Draw(sheet)

    # Column 0: raw live video frame with tracked mouth box
    raw_im = Image.fromarray(np.clip(base_frame, 0, 255).astype(np.uint8), mode="RGB").crop((cx0, cy0, cx1, cy1))
    rdraw = ImageDraw.Draw(raw_im)
    bx = mx + dx - cx0
    by = my + dy - cy0
    rdraw.rectangle(
        [bx - pw * 0.5 * sc, by - ph * 0.5 * sc, bx + pw * 0.5 * sc, by + ph * 0.5 * sc],
        outline=(60, 255, 160),
        width=2,
    )
    sheet.paste(raw_im, (0, 24))
    draw.text((6, 5), f"{pack_name} raw (r={rot_deg:.1f})", fill=(230, 235, 240))

    # Columns 1..6: exact similarity-transformed composited visemes onto the live video frame
    base_pil = Image.fromarray(np.clip(base_frame, 0, 255).astype(np.uint8), mode="RGB").convert("RGBA")
    for idx, vis in enumerate(VISEME_ORDER):
        tile_rgba = Image.fromarray(atlas_rgba[:, idx * pw : (idx + 1) * pw, :], mode="RGBA")
        if abs(sc - 1.0) > 0.005:
            tw = max(4, int(round(pw * sc)))
            th = max(4, int(round(ph * sc)))
            tile_rgba = tile_rgba.resize((tw, th), Image.Resampling.BICUBIC)
        if abs(rot_deg) > 0.05:
            # PIL rotates counter-clockwise for positive angle; canvas rotates clockwise for positive rot_deg
            tile_rgba = tile_rgba.rotate(-rot_deg, resample=Image.Resampling.BICUBIC, expand=True)
        comp = base_pil.copy()
        paste_x = int(round(mx + dx - tile_rgba.width * 0.5))
        paste_y = int(round(my + dy - tile_rgba.height * 0.5))
        comp.alpha_composite(tile_rgba, (paste_x, paste_y))
        crop_im = comp.convert("RGB").crop((cx0, cy0, cx1, cy1))
        col_x = (idx + 1) * tile_w
        sheet.paste(crop_im, (col_x, 24))
        draw.text((col_x + 6, 5), f"vis={vis}", fill=(230, 235, 240))

    sheet.save(out_dir / f"{pack_name}_lipsync_check.png")


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract offline lip-sync rigs and viseme atlases for tutor packs.")
    parser.add_argument(
        "--tutors",
        nargs="*",
        default=None,
        help="Specific tutor pack IDs to process (default: all 12 anime tutors in tutors-data.json).",
    )
    parser.add_argument("--workers", type=int, default=min(4, os.cpu_count() or 2), help="Parallel worker count.")
    parser.add_argument(
        "--preview-dir",
        type=str,
        default=None,
        help="Optional directory OUTSIDE repo to save visual QA sheets (e.g. F:\\Gemini\\scratch\\lipsync-preview).",
    )
    parser.add_argument(
        "--packs-root",
        type=Path,
        default=None,
        help="Override tutor packs root directory (e.g. storage/avatar_packs).",
    )
    parser.add_argument(
        "--viseme-source",
        type=Path,
        default=None,
        help="Optional standalone clean articulation calibration clip to extract mouth_atlas.webp visemes from.",
    )
    parser.add_argument(
        "--tracks-only",
        action="store_true",
        help="Preserve existing mouth_atlas.webp and mouth config from lipsync.json; only recompute clip tracks.",
    )
    args = parser.parse_args()

    effective_packs_root = args.packs_root if args.packs_root is not None else PACKS_ROOT
    tutors_by_id = _load_tutors_by_id()
    target_ids = args.tutors if args.tutors else sorted(tutors_by_id.keys())

    missing = [tid for tid in target_ids if not (effective_packs_root / tid / "manifest.json").is_file()]
    if missing:
        print(f"ERROR: missing pack manifests for: {missing}", file=sys.stderr)
        return 1

    results: list[dict[str, Any]] = []
    if args.workers <= 1 or len(target_ids) <= 1:
        for tid in target_ids:
            res = _process_single_tutor(
                tid,
                tutors_by_id.get(tid, {}),
                args.preview_dir,
                packs_root=effective_packs_root,
                viseme_source=args.viseme_source,
                tracks_only=args.tracks_only,
            )
            results.append(res)
            print(json.dumps(res, ensure_ascii=False), flush=True)
    else:
        with ProcessPoolExecutor(max_workers=args.workers) as pool:
            futs = {
                pool.submit(
                    _process_single_tutor,
                    tid,
                    tutors_by_id.get(tid, {}),
                    args.preview_dir,
                    effective_packs_root,
                    args.viseme_source,
                    args.tracks_only,
                ): tid
                for tid in target_ids
            }
            for fut in as_completed(futs):
                res = fut.result()
                results.append(res)
                print(json.dumps(res, ensure_ascii=False), flush=True)

    print(f"\nCompleted {len(results)} tutor packs.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
