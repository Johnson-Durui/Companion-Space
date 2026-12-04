#!/usr/bin/env python3
"""Reusable 2.5D layered anime avatar cutting, occlusion-inpainting, PSD export,
and runtime `rig25d/puppet.json` pack builder for Companion Space.

Designed first for `tutor-xuechuan` (雪川) and parameterized so the remaining
built-in tutors can reuse the exact same Apache-2.0 pipeline (zero MiniMax-derived
frames; strictly clean OpenAI Images 2.6 anchor/stills/turnaround artwork).

Usage:
  python tools/puppet/rig25d_pipeline.py --character tutor-xuechuan \\
      --repo-root E:/Codex/Projects/虚拟形象/Companion-Space-v2 \\
      --work-dir  E:/Codex/Companion-Space-七赛道升级/work/xuechuan-art \\
      --export-pack
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

TOOLS_PUPPET_DIR = Path(__file__).resolve().parent
if str(TOOLS_PUPPET_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_PUPPET_DIR))

from psd_builder import PsdLayerInput, write_psd  # noqa: E402

CANVAS_W = 1080
CANVAS_H = 1920


# ---------------------------------------------------------------------------
# Generic geometric, matting, and inpainting helpers
# ---------------------------------------------------------------------------


def _ensure_rgb(path: Path, size: tuple[int, int] | None = None) -> np.ndarray:
    im = Image.open(path).convert("RGB")
    if size is not None and im.size != size:
        im = im.resize(size, Image.Resampling.LANCZOS)
    return np.asarray(im, dtype=np.uint8)


def _poly_mask(shape: tuple[int, int], pts: list[tuple[float, float]]) -> np.ndarray:
    mask = np.zeros(shape, dtype=np.uint8)
    arr = np.array([[int(round(x)), int(round(y))] for x, y in pts], dtype=np.int32)
    cv2.fillPoly(mask, [arr], 255)
    return mask


def _ellipse_mask(
    shape: tuple[int, int],
    cx: float,
    cy: float,
    rx: float,
    ry: float,
    angle_deg: float = 0.0,
) -> np.ndarray:
    mask = np.zeros(shape, dtype=np.uint8)
    cv2.ellipse(
        mask,
        (int(round(cx)), int(round(cy))),
        (max(1, int(round(rx))), max(1, int(round(ry)))),
        angle_deg,
        0,
        360,
        255,
        -1,
    )
    return mask


def _feather_mask(mask_u8: np.ndarray, radius_px: float) -> np.ndarray:
    """Return float32 mask in [0, 1] with smooth Gaussian edge feathering."""
    if radius_px <= 0.1:
        return mask_u8.astype(np.float32) / 255.0
    k = max(3, int(round(radius_px * 4)) | 1)
    blurred = cv2.GaussianBlur(mask_u8.astype(np.float32) / 255.0, (k, k), radius_px)
    return np.clip(blurred, 0.0, 1.0)


def _soft_interior_mask(mask_u8: np.ndarray, feather_px: float) -> np.ndarray:
    """Keep interior strictly 1.0 and feather inward along the boundary by `feather_px`."""
    if feather_px <= 0.1:
        return (mask_u8 > 127).astype(np.float32)
    dist = cv2.distanceTransform((mask_u8 > 127).astype(np.uint8) * 255, cv2.DIST_L2, 3)
    return np.clip(dist / float(feather_px), 0.0, 1.0)


def _quad_bezier(
    p0: tuple[float, float],
    p1: tuple[float, float],
    p2: tuple[float, float],
    steps: int = 24,
) -> list[tuple[float, float]]:
    pts: list[tuple[float, float]] = []
    for i in range(steps + 1):
        t = i / steps
        mt = 1.0 - t
        pts.append(
            (
                mt * mt * p0[0] + 2.0 * mt * t * p1[0] + t * t * p2[0],
                mt * mt * p0[1] + 2.0 * mt * t * p1[1] + t * t * p2[1],
            )
        )
    return pts


def _almond_polygon(
    cx: float,
    cy: float,
    rx: float,
    ry: float,
    angle_deg: float = 0.0,
    upper_arch: float = 1.05,
    lower_arch: float = 0.85,
    inner_point: float = 0.0,
) -> list[tuple[float, float]]:
    """Build a crisp anime almond eye-aperture polygon tucked tightly inside lash corners."""
    rad = math.radians(angle_deg)
    c, s = math.cos(rad), math.sin(rad)

    def rot(lx: float, ly: float) -> tuple[float, float]:
        return (cx + lx * c - ly * s, cy + lx * s + ly * c)

    left_corner = rot(-rx, ry * 0.12)
    right_corner = rot(rx, -ry * 0.04)
    top_ctrl = rot(inner_point * rx * 0.14, -ry * 1.88 * upper_arch)
    bot_ctrl = rot(-inner_point * rx * 0.08, ry * 1.72 * lower_arch)
    upper = _quad_bezier(left_corner, top_ctrl, right_corner, steps=20)
    lower = _quad_bezier(right_corner, bot_ctrl, left_corner, steps=20)
    return upper + lower[1:-1]


def _tight_crop_rgba_array(
    rgba: np.ndarray, pad: int = 4, alpha_thresh: int = 3
) -> tuple[np.ndarray, list[int]]:
    """Tightly crop an RGBA canvas array to its visible bounding box `[x, y, w, h]`."""
    h, w = rgba.shape[:2]
    ys, xs = np.where(rgba[..., 3] >= alpha_thresh)
    if xs.size == 0:
        return np.zeros((16, 16, 4), dtype=np.uint8), [0, 0, 16, 16]
    x0 = max(0, int(xs.min()) - pad)
    y0 = max(0, int(ys.min()) - pad)
    x1 = min(w, int(xs.max()) + 1 + pad)
    y1 = min(h, int(ys.max()) + 1 + pad)
    cropped = rgba[y0:y1, x0:x1].copy()
    return cropped, [x0, y0, x1 - x0, y1 - y0]


def _inpaint_rgb(rgb: np.ndarray, mask_u8: np.ndarray, radius: int = 7) -> np.ndarray:
    """Inpaint masked region in RGB image using OpenCV Telea."""
    if not np.any(mask_u8 > 0):
        return rgb.copy()
    bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
    inp = cv2.inpaint(bgr, (mask_u8 > 0).astype(np.uint8) * 255, radius, cv2.INPAINT_TELEA)
    return cv2.cvtColor(inp, cv2.COLOR_BGR2RGB)


def _alpha_over(dst_rgba: np.ndarray, src_rgba: np.ndarray) -> np.ndarray:
    """Porter-Duff source-over compositing on two same-size uint8 RGBA arrays."""
    sa = src_rgba[..., 3:4].astype(np.float32) / 255.0
    da = dst_rgba[..., 3:4].astype(np.float32) / 255.0
    out_a = sa + da * (1.0 - sa)
    safe = np.where(out_a > 1e-5, out_a, 1.0)
    out_rgb = (
        src_rgba[..., :3].astype(np.float32) * sa
        + dst_rgba[..., :3].astype(np.float32) * da * (1.0 - sa)
    ) / safe
    out_rgb = np.where(out_a > 1e-5, out_rgb, 0.0)
    return np.dstack(
        [
            np.clip(out_rgb, 0, 255).astype(np.uint8),
            np.clip(out_a * 255.0, 0, 255).astype(np.uint8),
        ]
    )


def _match_lab_color(
    src_rgb: np.ndarray,
    src_mask: np.ndarray,
    ref_rgb: np.ndarray,
    ref_mask: np.ndarray,
    strength: float = 0.80,
) -> np.ndarray:
    """Transfer Lab mean/std from reference region onto source RGB."""
    s_lab = cv2.cvtColor(src_rgb, cv2.COLOR_RGB2LAB).astype(np.float32)
    r_lab = cv2.cvtColor(ref_rgb, cv2.COLOR_RGB2LAB).astype(np.float32)
    sm = src_mask > 127
    rm = ref_mask > 127
    if not np.any(sm) or not np.any(rm):
        return src_rgb.copy()
    out = s_lab.copy()
    for c in range(3):
        s_mean, s_std = float(s_lab[..., c][sm].mean()), float(s_lab[..., c][sm].std()) + 1e-5
        r_mean, r_std = float(r_lab[..., c][rm].mean()), float(r_lab[..., c][rm].std()) + 1e-5
        matched = (s_lab[..., c] - s_mean) * (r_std / s_std) + r_mean
        out[..., c] = s_lab[..., c] * (1.0 - strength) + matched * strength
    return cv2.cvtColor(np.clip(out, 0, 255).astype(np.uint8), cv2.COLOR_LAB2RGB)


def _extract_white_bg_panel(panel_rgb: np.ndarray, bg_col: np.ndarray) -> np.ndarray:
    """Cleanly extract a bust panel on uniform light background with zero white halo."""
    ph, pw = panel_rgb.shape[:2]
    dist = np.linalg.norm(panel_rgb.astype(np.float32) - bg_col[None, None, :], axis=2)
    py, px = np.mgrid[0:ph, 0:pw]
    thresh = np.where(py < 480, 9.0, 5.2)
    bg_seed = (dist < thresh).astype(np.uint8)
    _, lbl = cv2.connectedComponents(bg_seed)
    ext_labels = (
        set(np.unique(lbl[0, :]))
        | set(np.unique(lbl[:680, 0]))
        | set(np.unique(lbl[:680, -1]))
        | set(np.unique(np.concatenate([lbl[-1, :40], lbl[-1, -40:]])))
    ) - {0}
    ext_bg = np.isin(lbl, list(ext_labels))

    _, lblb = cv2.connectedComponents((dist < 4.5).astype(np.uint8))
    ext_bg |= np.isin(lblb, list(set(np.unique(lblb[-1, :])) - {0}))

    fg = (~ext_bg).astype(np.uint8) * 255
    outer_crown = py < 245
    hair_core = (((px - pw * 0.5) / (pw * 0.34)) ** 2 + ((py - 210) / 145.0) ** 2) < 1.0
    pocket = (dist < 4.8) & outer_crown & (~hair_core)
    fg[pocket] = 0
    ext_bg = fg == 0

    inv = 255 - fg
    _, li = cv2.connectedComponents(inv)
    b_all = set(np.unique(np.concatenate([li[0, :], li[-1, :], li[:, 0], li[:, -1]]))) - {0}
    fg[(~np.isin(li, list(b_all))) & (inv > 0) & (py > 290)] = 255
    ext_bg = fg == 0

    rim = cv2.dilate(ext_bg.astype(np.uint8), np.ones((3, 3), np.uint8)) & (fg > 0)
    alpha = fg.astype(np.float32)
    alpha[rim > 0] = np.clip((dist[rim > 0] - 3.0) / 13.0, 0.0, 1.0) * 255.0

    rgb_c = panel_rgb.astype(np.float32).copy()
    ed = (alpha > 8) & (alpha < 250)
    ae = np.clip(alpha[ed] / 255.0, 0.22, 1.0)[..., None]
    rgb_c[ed] = np.clip((rgb_c[ed] - bg_col[None, :] * (1.0 - ae)) / ae, 0, 255)
    return np.dstack([rgb_c.astype(np.uint8), alpha.clip(0, 255).astype(np.uint8)])


def _place_panel_on_canvas(
    panel_rgba: np.ndarray,
    src_xy: tuple[float, float],
    dst_xy: tuple[float, float],
    scale: float,
    sharpen: float = 0.24,
) -> np.ndarray:
    ph, pw = panel_rgba.shape[:2]
    nw, nh = int(round(pw * scale)), int(round(ph * scale))
    up = cv2.resize(panel_rgba, (nw, nh), interpolation=cv2.INTER_LANCZOS4)
    if sharpen > 0:
        blur = cv2.GaussianBlur(up[..., :3], (0, 0), 1.0)
        up[..., :3] = cv2.addWeighted(up[..., :3], 1.0 + sharpen, blur, -sharpen, 0)
    canvas = np.zeros((CANVAS_H, CANVAS_W, 4), dtype=np.uint8)
    ox = int(round(dst_xy[0] - src_xy[0] * scale))
    oy = int(round(dst_xy[1] - src_xy[1] * scale))
    x0, y0 = max(0, ox), max(0, oy)
    x1, y1 = min(CANVAS_W, ox + nw), min(CANVAS_H, oy + nh)
    if x1 > x0 and y1 > y0:
        canvas[y0:y1, x0:x1] = up[(y0 - oy) : (y1 - oy), (x0 - ox) : (x1 - ox)]
    return canvas


# ---------------------------------------------------------------------------
# Viewpoint geometry & character spec
# ---------------------------------------------------------------------------


@dataclass
class EyeGeom:
    cx: float
    cy: float
    rx: float  # exact tight half-width of sclera eye opening (inside lash corners)
    ry: float  # exact tight half-height of sclera eye opening (inside upper/lower lash)
    angle_deg: float
    iris_rx: float
    iris_ry: float
    brow_poly: list[tuple[float, float]]
    brow_pivot: tuple[float, float]


@dataclass
class ViewGeometrySpec:
    view_key: str  # "front" | "left" | "right"
    yaw_deg: float
    landmarks: dict[str, list[float]]
    eye_l: EyeGeom
    eye_r: EyeGeom
    face_poly: list[tuple[float, float]]
    neck_poly: list[tuple[float, float]]
    ear_l_poly: list[tuple[float, float]] | None
    ear_r_poly: list[tuple[float, float]] | None
    nose_box: tuple[int, int, int, int]
    mouth_angle_deg: float
    mouth_scale_x: float
    mouth_skew_x: float
    bangs_part_x: tuple[float, float]
    bangs_bottom_y: float
    head_clip_y: float
    ear_l_tucked: bool = False
    ear_r_tucked: bool = False


def build_xuechuan_view_geometries() -> dict[str, ViewGeometrySpec]:
    """Pixel-verified 1080x1920 geometry for Xuechuan front (0°), left (-30°), right (+30°)."""
    front = ViewGeometrySpec(
        view_key="front",
        yaw_deg=0.0,
        landmarks={
            "head_pivot": [565, 965],
            "neck_base": [565, 1110],
            "shoulder_l": [225, 1140],
            "shoulder_r": [890, 1165],
            "eye_l": [441, 748],
            "eye_r": [648, 725],
            "eye_box_l": [116, 46],
            "eye_box_r": [120, 48],
            "nose": [560, 848],
            "mouth": [568, 912],
            "chin": [577, 1020],
            "ear_l": [350, 835],
            "ear_r": [752, 795],
        },
        eye_l=EyeGeom(
            cx=441,
            cy=748,
            rx=46,
            ry=15.5,
            angle_deg=-5.0,
            iris_rx=30,
            iris_ry=24,
            brow_poly=[(378, 684), (442, 675), (506, 682), (506, 706), (440, 701), (376, 706)],
            brow_pivot=(442, 690),
        ),
        eye_r=EyeGeom(
            cx=648,
            cy=725,
            rx=48,
            ry=16.0,
            angle_deg=-6.0,
            iris_rx=31,
            iris_ry=25,
            brow_poly=[(576, 665), (642, 648), (706, 658), (706, 684), (642, 676), (576, 688)],
            brow_pivot=(642, 668),
        ),
        # Forehead extends high up to y=475 behind bangs so ZERO hairline gap ever appears!
        face_poly=[
            (368, 560),
            (448, 478),
            (555, 466),
            (658, 480),
            (728, 560),
            (742, 725),
            (734, 815),
            (710, 892),
            (660, 962),
            (598, 1018),
            (577, 1026),
            (552, 1018),
            (468, 968),
            (408, 898),
            (374, 822),
            (358, 735),
        ],
        # Solid anatomical neck column extending generously behind chin (y=885) & collar (y=1295)
        neck_poly=[
            (442, 885),
            (694, 885),
            (726, 1145),
            (698, 1295),
            (452, 1295),
            (422, 1145),
        ],
        ear_l_poly=[
            (300, 772),
            (342, 765),
            (388, 785),
            (404, 858),
            (374, 888),
            (332, 876),
            (304, 835),
        ],
        ear_r_poly=[
            (710, 742),
            (762, 725),
            (796, 742),
            (798, 795),
            (772, 845),
            (730, 858),
            (704, 820),
        ],
        nose_box=(538, 795, 586, 864),
        mouth_angle_deg=-5.5,
        mouth_scale_x=1.0,
        mouth_skew_x=0.0,
        bangs_part_x=(472, 616),
        bangs_bottom_y=792,
        head_clip_y=1025,
    )

    left = ViewGeometrySpec(
        view_key="left",
        yaw_deg=-30.0,
        landmarks={
            "head_pivot": [555, 962],
            "neck_base": [565, 1110],
            "shoulder_l": [220, 1140],
            "shoulder_r": [885, 1165],
            "eye_l": [375, 742],
            "eye_r": [558, 716],
            "eye_box_l": [82, 44],
            "eye_box_r": [124, 48],
            "nose": [450, 830],
            "mouth": [488, 905],
            "chin": [504, 1010],
            "ear_l": [315, 795],
            "ear_r": [752, 765],
        },
        eye_l=EyeGeom(
            cx=375,
            cy=742,
            rx=32,
            ry=14.5,
            angle_deg=-4.5,
            iris_rx=23,
            iris_ry=23,
            brow_poly=[(330, 686), (376, 678), (416, 682), (416, 704), (376, 702), (330, 706)],
            brow_pivot=(374, 692),
        ),
        eye_r=EyeGeom(
            cx=558,
            cy=716,
            rx=49,
            ry=16.5,
            angle_deg=-6.0,
            iris_rx=32,
            iris_ry=25,
            brow_poly=[(482, 668), (552, 646), (620, 644), (620, 670), (554, 674), (482, 692)],
            brow_pivot=(552, 664),
        ),
        face_poly=[
            (330, 565),
            (406, 480),
            (518, 466),
            (638, 492),
            (712, 610),
            (724, 760),
            (700, 868),
            (638, 938),
            (555, 993),
            (504, 1011),
            (474, 1001),
            (416, 944),
            (372, 875),
            (342, 798),
            (324, 725),
        ],
        # Generous width so neck tucks behind BOTH sides of the blue inner collar with ZERO gap!
        neck_poly=[
            (448, 885),
            (708, 872),
            (732, 1140),
            (704, 1295),
            (442, 1295),
            (432, 1140),
        ],
        ear_l_poly=[
            (296, 755),
            (334, 750),
            (346, 825),
            (318, 845),
            (292, 810),
        ],
        ear_r_poly=[
            (704, 700),
            (766, 682),
            (802, 708),
            (796, 782),
            (762, 832),
            (710, 842),
            (694, 792),
        ],
        nose_box=(426, 784, 480, 858),
        mouth_angle_deg=-6.5,
        mouth_scale_x=0.80,
        mouth_skew_x=-0.16,
        bangs_part_x=(392, 520),
        bangs_bottom_y=785,
        head_clip_y=1025,
        ear_l_tucked=True,
    )

    right = ViewGeometrySpec(
        view_key="right",
        yaw_deg=30.0,
        landmarks={
            "head_pivot": [565, 962],
            "neck_base": [565, 1110],
            "shoulder_l": [230, 1140],
            "shoulder_r": [895, 1165],
            "eye_l": [530, 736],
            "eye_r": [712, 720],
            "eye_box_l": [124, 48],
            "eye_box_r": [84, 44],
            "nose": [668, 835],
            "mouth": [642, 902],
            "chin": [638, 1008],
            "ear_l": [348, 800],
            "ear_r": [765, 775],
        },
        eye_l=EyeGeom(
            cx=530,
            cy=736,
            rx=49,
            ry=16.5,
            angle_deg=-4.5,
            iris_rx=32,
            iris_ry=25,
            brow_poly=[(464, 678), (532, 668), (596, 672), (596, 696), (532, 694), (464, 702)],
            brow_pivot=(532, 684),
        ),
        eye_r=EyeGeom(
            cx=712,
            cy=720,
            rx=33,
            ry=14.5,
            angle_deg=-5.0,
            iris_rx=23,
            iris_ry=23,
            brow_poly=[(674, 666), (714, 656), (756, 664), (756, 686), (714, 680), (674, 688)],
            brow_pivot=(714, 672),
        ),
        face_poly=[
            (395, 610),
            (468, 492),
            (580, 466),
            (694, 480),
            (766, 565),
            (772, 725),
            (754, 805),
            (726, 882),
            (684, 956),
            (652, 1002),
            (634, 1010),
            (585, 996),
            (496, 948),
            (422, 886),
            (394, 795),
        ],
        # Generous width so neck tucks behind BOTH sides of the blue inner collar with ZERO gap!
        neck_poly=[
            (416, 872),
            (668, 885),
            (718, 1140),
            (704, 1295),
            (442, 1295),
            (412, 1140),
        ],
        ear_l_poly=[
            (300, 738),
            (346, 720),
            (398, 745),
            (414, 825),
            (382, 868),
            (334, 858),
            (302, 805),
        ],
        ear_r_poly=[
            (745, 740),
            (780, 744),
            (784, 805),
            (758, 825),
            (742, 790),
        ],
        nose_box=(640, 784, 694, 860),
        mouth_angle_deg=-5.0,
        mouth_scale_x=0.80,
        mouth_skew_x=0.16,
        bangs_part_x=(562, 682),
        bangs_bottom_y=785,
        head_clip_y=1025,
        ear_r_tucked=True,
    )

    return {"front": front, "left": left, "right": right}


# ---------------------------------------------------------------------------
# 1. Foreground matte & observatory study background inpainting
# ---------------------------------------------------------------------------


def extract_front_fg_and_background(
    front_rgb: np.ndarray,
    u2_mask: np.ndarray | None,
) -> tuple[np.ndarray, np.ndarray]:
    """Extract Xuechuan's crisp foreground RGBA and clean inpainted study background."""
    h, w = front_rgb.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w]

    gc_mask = np.full((h, w), cv2.GC_PR_BGD, dtype=np.uint8)
    if u2_mask is not None:
        bg_sure = cv2.erode((u2_mask < 10).astype(np.uint8), np.ones((13, 13), np.uint8)) > 0
        gc_mask[bg_sure] = cv2.GC_BGD
        gc_mask[u2_mask > 70] = cv2.GC_PR_FGD
        fg_core = cv2.erode((u2_mask > 220).astype(np.uint8), np.ones((21, 21), np.uint8)) > 0
        gc_mask[fg_core] = cv2.GC_FGD
    else:
        head_prior = (((xx - 540) / 340.0) ** 2 + ((yy - 640) / 360.0) ** 2) < 1.0
        gc_mask[head_prior] = cv2.GC_PR_FGD
        gc_mask[yy < 260] = cv2.GC_BGD

    gc_mask[1240:, :] = cv2.GC_FGD
    face_core = (((xx - 545) / 165.0) ** 2 + ((yy - 780) / 185.0) ** 2) < 1.0
    neck_core = (xx >= 460) & (xx <= 665) & (yy >= 960) & (yy <= 1250)
    gc_mask[face_core | neck_core] = cv2.GC_FGD

    gc_mask[:980, :150] = cv2.GC_BGD
    gc_mask[:980, 905:] = cv2.GC_BGD
    gc_mask[:268, :] = cv2.GC_BGD
    gc_mask[880:1035, :245] = cv2.GC_BGD
    gc_mask[860:1060, 845:] = cv2.GC_BGD
    gc_mask[1040:1085, 985:] = cv2.GC_BGD

    r_f = front_rgb[..., 0].astype(np.int16)
    g_f = front_rgb[..., 1].astype(np.int16)
    b_f = front_rgb[..., 2].astype(np.int16)
    sky_blob = (b_f - r_f > 22) & (g_f - r_f > 8) & (b_f > 205) & (yy < 480)
    inner_hair = (((xx - 535) / 285.0) ** 2 + ((yy - 560) / 250.0) ** 2) < 1.0
    gc_mask[sky_blob & (~inner_hair)] = cv2.GC_BGD

    bgr = cv2.cvtColor(front_rgb, cv2.COLOR_RGB2BGR)
    cv2.grabCut(
        bgr,
        gc_mask,
        None,
        np.zeros((1, 65), np.float64),
        np.zeros((1, 65), np.float64),
        6,
        cv2.GC_INIT_WITH_MASK,
    )
    fg_bin = np.where((gc_mask == cv2.GC_FGD) | (gc_mask == cv2.GC_PR_FGD), 255, 0).astype(np.uint8)
    fg_bin[sky_blob & (~inner_hair)] = 0

    _, lbl, stats, _ = cv2.connectedComponentsWithStats(fg_bin)
    largest = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    fg_bin = (lbl == largest).astype(np.uint8) * 255
    inv = 255 - fg_bin
    _, lbl_i = cv2.connectedComponents(inv)
    border_bg = set(np.unique(np.concatenate([lbl_i[0, :], lbl_i[:, 0], lbl_i[:, -1]]))) - {0}
    fg_solid = (~np.isin(lbl_i, list(border_bg))).astype(np.uint8) * 255

    dist_in = cv2.distanceTransform(fg_solid, cv2.DIST_L2, 3)
    alpha_u8 = (np.clip(dist_in / 2.0, 0.0, 1.0) * 255.0).astype(np.uint8)

    head_mask = ((fg_solid > 0) & (yy < 1180)).astype(np.uint8)
    body_mask = ((fg_solid > 0) & (yy >= 1180)).astype(np.uint8)
    dil_head = cv2.dilate(head_mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (67, 67)))
    dil_body = cv2.dilate(body_mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (33, 33)))
    bg_inpaint_mask = np.clip((dil_head | dil_body) * 255, 0, 255).astype(np.uint8)

    small_bgr = cv2.resize(bgr, (540, 960), interpolation=cv2.INTER_AREA)
    small_mask = cv2.resize(bg_inpaint_mask, (540, 960), interpolation=cv2.INTER_NEAREST)
    inp_small = cv2.inpaint(small_bgr, small_mask, 24, cv2.INPAINT_TELEA)
    inp_blur = cv2.GaussianBlur(inp_small, (23, 23), 7.0)
    inp_full = cv2.resize(inp_blur, (w, h), interpolation=cv2.INTER_CUBIC)
    soft_m = cv2.GaussianBlur(bg_inpaint_mask.astype(np.float32) / 255.0, (29, 29), 9.0)[..., None]
    bg_clean_rgb = cv2.cvtColor(
        (bgr.astype(np.float32) * (1.0 - soft_m) + inp_full.astype(np.float32) * soft_m)
        .clip(0, 255)
        .astype(np.uint8),
        cv2.COLOR_BGR2RGB,
    )

    rgb_dec = front_rgb.astype(np.float32).copy()
    edge = (alpha_u8 > 5) & (alpha_u8 < 252)
    ae = np.clip(alpha_u8[edge] / 255.0, 0.25, 1.0)[..., None]
    rgb_dec[edge] = np.clip(
        (rgb_dec[edge] - bg_clean_rgb[edge].astype(np.float32) * (1.0 - ae)) / ae, 0, 255
    )
    front_rgba = np.dstack([rgb_dec.astype(np.uint8), alpha_u8])
    return front_rgba, bg_clean_rgb


# ---------------------------------------------------------------------------
# 2. Torso, Sailor Collar, Brooch, Arms & Hands extraction
# ---------------------------------------------------------------------------


def extract_torso_collar_brooch_and_arms(
    front_rgba: np.ndarray,
    key_board_v2_rgb: np.ndarray,
    key_board_v1_rgb: np.ndarray,
    thinking_rgb: np.ndarray,
) -> dict[str, Any]:
    """Separate body, sailor collar (brooch-inpainted), brooch, seamless sleeves, and teaching hands."""
    h, w = front_rgba.shape[:2]
    rgb = front_rgba[..., :3]
    alpha = front_rgba[..., 3]
    yy, xx = np.mgrid[0:h, 0:w]

    # --- A. Silver 4-Pointed Star Brooch (viewer's right collar stripe, pivot [834, 1266]) ---
    brooch_poly = [
        (835, 1200),
        (845, 1252),
        (886, 1260),
        (886, 1272),
        (846, 1280),
        (838, 1344),
        (830, 1344),
        (823, 1281),
        (775, 1271),
        (775, 1261),
        (824, 1253),
    ]
    brooch_mask = _poly_mask((h, w), brooch_poly)
    r_c = rgb[..., 0].astype(np.int16)
    g_c = rgb[..., 1].astype(np.int16)
    b_c = rgb[..., 2].astype(np.int16)
    lum = (r_c + g_c + b_c) / 3.0
    brooch_alpha = (_feather_mask(brooch_mask, 1.4) * (alpha.astype(np.float32) / 255.0) * 255.0).clip(
        0, 255
    ).astype(np.uint8)
    brooch_rgba = np.dstack([rgb, brooch_alpha])

    # --- B. Sailor Collar + Pale-Blue Buttoned Inner Shirt (brooch cleanly inpainted out!) ---
    collar_outer_poly = [
        (0, 1085),
        (85, 1052),
        (210, 1022),
        (335, 976),
        (430, 976),
        (432, 1065),
        (465, 1175),
        (535, 1255),
        (585, 1272),
        (652, 1225),
        (705, 1115),
        (715, 995),
        (780, 995),
        (890, 1035),
        (1005, 1085),
        (1080, 1135),
        (1080, 1215),
        (985, 1280),
        (870, 1348),
        (715, 1412),
        (586, 1474),
        (560, 1468),
        (442, 1412),
        (305, 1335),
        (165, 1235),
        (58, 1168),
        (0, 1152),
    ]
    collar_mask = _poly_mask((h, w), collar_outer_poly)
    inner_shirt_poly = [
        (398, 1005),
        (438, 1018),
        (468, 1135),
        (522, 1215),
        (585, 1246),
        (648, 1212),
        (692, 1118),
        (710, 1018),
        (752, 1035),
        (742, 1165),
        (675, 1320),
        (594, 1408),
        (518, 1335),
        (422, 1190),
    ]
    collar_full_mask = cv2.bitwise_or(collar_mask, _poly_mask((h, w), inner_shirt_poly))
    collar_full_mask = cv2.bitwise_and(collar_full_mask, (alpha > 20).astype(np.uint8) * 255)
    # Subtract the upper neck triangle cleanly so `neck` (z=28) sits cleanly inside V-neck
    neck_open_poly = [
        (434, 960),
        (704, 960),
        (694, 1088),
        (648, 1196),
        (582, 1238),
        (514, 1200),
        (456, 1102),
    ]
    collar_full_mask = cv2.bitwise_and(collar_full_mask, 255 - _poly_mask((h, w), neck_open_poly))

    brooch_dil = cv2.dilate(brooch_mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9)))
    collar_rgb_clean = _inpaint_rgb(rgb, brooch_dil, radius=8)
    collar_alpha = (
        _soft_interior_mask(collar_full_mask, 2.0) * (alpha.astype(np.float32) / 255.0) * 255.0
    ).clip(0, 255).astype(np.uint8)
    collar_rgba = np.dstack([collar_rgb_clean, collar_alpha])

    # --- C. Full Cream Cable-Knit Torso (`body`) ---
    body_poly = [
        (0, 1105),
        (160, 1075),
        (360, 1080),
        (560, 1140),
        (760, 1095),
        (940, 1095),
        (1080, 1140),
        (1080, 1920),
        (0, 1920),
    ]
    body_mask = cv2.bitwise_and(_poly_mask((h, w), body_poly), (alpha > 15).astype(np.uint8) * 255)
    body_rgb = rgb.copy()
    under_collar_zone = (yy < 1465) & ((b_c - r_c > 12) & (lum < 215))
    body_inp_mask = cv2.dilate((under_collar_zone & (body_mask > 0)).astype(np.uint8) * 255, np.ones((7, 7), np.uint8))
    body_rgb = _inpaint_rgb(body_rgb, body_inp_mask, radius=12)
    body_alpha = (
        _soft_interior_mask(body_mask, 2.2) * (alpha.astype(np.float32) / 255.0) * 255.0
    ).clip(0, 255).astype(np.uint8)
    body_rgba = np.dstack([body_rgb, body_alpha])

    # --- D. Seamless Sleeves & Authentic Watercolor Teaching Hands ---
    # Pivots calibrated mathematically to rig-25d-engine.ts IK angles:
    # - Idle (`0 deg`, `relaxed`): sleeves match anchor.webp 100% (ZERO floating chest cuffs/hands!)
    # - Explaining (`-10/-14 deg`, `open`): cuff + open watercolor palm glide across lower chest!
    # - Board Point (`-34/-20 deg`, `point`): cuff + pointing index finger aim cleanly at right whiteboard inside frame!
    arm_upper_l_pivot = (330, 1360)
    arm_forearm_l_pivot = (370, 1600)
    hand_l_pivot = (350, 1625)

    arm_upper_r_pivot = (710, 1360)
    arm_forearm_r_pivot = (670, 1600)
    hand_r_pivot = (690, 1625)

    # Strictly exclude collar & brooch from arm sleeves!
    below_collar = (collar_full_mask == 0).astype(np.uint8) * 255

    def cut_crisp_sleeve(poly: list[tuple[float, float]]) -> np.ndarray:
        mask = cv2.bitwise_and(_poly_mask((h, w), poly), below_collar)
        # Crisp 2.5px anti-aliased edge on outer sleeve, soft blend only at shoulder tuck
        m_soft = _soft_interior_mask(mask, 3.0) * (alpha.astype(np.float32) / 255.0)
        return np.dstack([body_rgb, (m_soft * 255.0).clip(0, 255).astype(np.uint8)])

    # Crisp cable-knit sleeves hugging Xuechuan's real left/right arms (NO blurry fog ovals!)
    arm_upper_l = cut_crisp_sleeve([(0, 1280), (225, 1345), (255, 1665), (150, 1715), (0, 1680)])
    arm_forearm_l = cut_crisp_sleeve([(0, 1620), (235, 1635), (305, 1920), (0, 1920)])
    arm_upper_r = cut_crisp_sleeve([(855, 1350), (1080, 1285), (1080, 1685), (920, 1720), (825, 1660)])
    arm_forearm_r = cut_crisp_sleeve([(840, 1640), (1080, 1625), (1080, 1920), (775, 1920)])

    # Color-match gesture reference stills to front_6k
    kb2_matched = _match_lab_color(
        key_board_v2_rgb,
        (yy > 1200).astype(np.uint8) * 255,
        rgb,
        (yy > 1200).astype(np.uint8) * 255,
        strength=0.65,
    )
    th_matched = _match_lab_color(
        thinking_rgb,
        (yy > 1100).astype(np.uint8) * 255,
        rgb,
        (yy > 1100).astype(np.uint8) * 255,
        strength=0.65,
    )

    # `hand_open`: crisp ink-outlined full raised cable-knit forearm + ribbed cuff + open teaching palm!
    hand_r_open = _extract_cuffed_open_hand(kb2_matched, wrist_dst=hand_r_pivot, mirror=False)
    hand_l_open = _extract_cuffed_open_hand(kb2_matched, wrist_dst=hand_l_pivot, mirror=True)

    # `hand_point`: crisp ink-outlined full raised cable-knit forearm + ribbed cuff + pointing index hand!
    hand_r_point = _extract_cuffed_point_hand(th_matched, kb2_matched, wrist_dst=hand_r_pivot, mirror=False)
    hand_l_point = _extract_cuffed_point_hand(th_matched, kb2_matched, wrist_dst=hand_l_pivot, mirror=True)

    # `hand_relaxed`: subtly tucked cable-knit hem accent at bottom edge (matches anchor.webp 100% at idle!)
    hand_r_relaxed = _build_tucked_relaxed_hand(body_rgb, alpha, side="r")
    hand_l_relaxed = _build_tucked_relaxed_hand(body_rgb, alpha, side="l")

    return {
        "body": (body_rgba, [560, 1520]),
        "collar": (collar_rgba, [565, 1185]),
        "brooch": (brooch_rgba, [834, 1266]),
        "arm_upper_l": (arm_upper_l, list(arm_upper_l_pivot)),
        "arm_forearm_l": (arm_forearm_l, list(arm_forearm_l_pivot)),
        "hand_l_relaxed": (hand_l_relaxed, list(hand_l_pivot)),
        "hand_l_open": (hand_l_open, list(hand_l_pivot)),
        "hand_l_point": (hand_l_point, list(hand_l_pivot)),
        "arm_upper_r": (arm_upper_r, list(arm_upper_r_pivot)),
        "arm_forearm_r": (arm_forearm_r, list(arm_forearm_r_pivot)),
        "hand_r_relaxed": (hand_r_relaxed, list(hand_r_pivot)),
        "hand_r_open": (hand_r_open, list(hand_r_pivot)),
        "hand_r_point": (hand_r_point, list(hand_r_pivot)),
    }


def _build_tucked_relaxed_hand(body_rgb: np.ndarray, alpha: np.ndarray, side: str) -> np.ndarray:
    """Resting lower-lap sleeve tuck near bottom frame edge so idle matches `anchor.webp` cleanly."""
    h, w = body_rgb.shape[:2]
    cx = 230 if side == "l" else 845
    mask = _ellipse_mask((h, w), cx, 1900, 68, 22, 0.0)
    m_soft = _feather_mask(mask, 8.0) * (alpha.astype(np.float32) / 255.0) * 0.65
    return np.dstack([body_rgb, (m_soft * 255.0).clip(0, 255).astype(np.uint8)])


def _segment_warm_hand_from_cream_sweater(
    crop_rgb: np.ndarray,
    poly_pts: list[tuple[float, float]],
    skin_diff_thresh: float = 11.0,
) -> np.ndarray:
    """Separate Xuechuan's warm-peach watercolor hand from cream-ivory cable-knit sweater."""
    ch, cw = crop_rgb.shape[:2]
    roi = _poly_mask((ch, cw), poly_pts)
    r = crop_rgb[..., 0].astype(np.float32)
    g = crop_rgb[..., 1].astype(np.float32)
    b = crop_rgb[..., 2].astype(np.float32)
    warmth = (r - b) + 0.5 * (r - g)
    dark_ink = (r + g + b) / 3.0 < 188.0
    hand_seed = ((warmth > skin_diff_thresh) | (dark_ink & (r - b > 3.0))) & (roi > 0)

    gc = np.full((ch, cw), cv2.GC_BGD, dtype=np.uint8)
    gc[roi > 0] = cv2.GC_PR_BGD
    gc[hand_seed] = cv2.GC_PR_FGD
    sure_fg = cv2.erode(hand_seed.astype(np.uint8) * 255, np.ones((7, 7), np.uint8)) > 0
    gc[sure_fg] = cv2.GC_FGD

    bgr = cv2.cvtColor(crop_rgb, cv2.COLOR_RGB2BGR)
    if np.any(gc == cv2.GC_FGD) and np.any(gc == cv2.GC_BGD):
        cv2.grabCut(
            bgr,
            gc,
            None,
            np.zeros((1, 65), np.float64),
            np.zeros((1, 65), np.float64),
            5,
            cv2.GC_INIT_WITH_MASK,
        )
        fg = np.where((gc == cv2.GC_FGD) | (gc == cv2.GC_PR_FGD), 255, 0).astype(np.uint8)
    else:
        fg = hand_seed.astype(np.uint8) * 255

    fg = cv2.bitwise_and(fg, roi)
    num, lbl, stats, _ = cv2.connectedComponentsWithStats(fg)
    if num > 1:
        largest = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
        fg = (lbl == largest).astype(np.uint8) * 255
    fg = cv2.morphologyEx(fg, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7)))
    alpha = (_soft_interior_mask(fg, 1.8) * 255.0).clip(0, 255).astype(np.uint8)
    return np.dstack([crop_rgb, alpha])


def _place_hand_sprite(
    hand_crop_rgba: np.ndarray,
    src_wrist: tuple[float, float],
    src_tip: tuple[float, float],
    dst_wrist: tuple[int, int],
    dst_angle_deg: float,
    target_len: float,
    mirror: bool,
) -> np.ndarray:
    """Place a segmented hand+cuff sprite onto the 1080x1920 canvas anchored at `dst_wrist`."""
    crop = hand_crop_rgba
    sw = np.array(src_wrist, dtype=np.float32)
    st = np.array(src_tip, dtype=np.float32)
    if mirror:
        crop = np.ascontiguousarray(crop[:, ::-1, :])
        cw = crop.shape[1]
        sw[0] = cw - 1 - sw[0]
        st[0] = cw - 1 - st[0]

    sv = st - sw
    slen = float(np.linalg.norm(sv)) + 1e-5
    scale = target_len / slen
    src_angle = math.degrees(math.atan2(sv[1], sv[0]))
    rot_deg = dst_angle_deg - src_angle

    rad = math.radians(rot_deg)
    ca, sa = math.cos(rad) * scale, math.sin(rad) * scale
    dw = np.array([float(dst_wrist[0]), float(dst_wrist[1])], dtype=np.float32)
    mat = np.array(
        [
            [ca, -sa, dw[0] - (ca * sw[0] - sa * sw[1])],
            [sa, ca, dw[1] - (sa * sw[0] + ca * sw[1])],
        ],
        dtype=np.float32,
    )
    return cv2.warpAffine(
        crop,
        mat,
        (CANVAS_W, CANVAS_H),
        flags=cv2.INTER_LANCZOS4,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=(0, 0, 0, 0),
    )


def _extract_cuffed_open_hand(
    kb2_rgb: np.ndarray, wrist_dst: tuple[int, int], mirror: bool
) -> np.ndarray:
    """Extract Xuechuan's crisp ink-outlined raised cable-knit forearm + ribbed cuff + open teaching palm
    directly from `key_board__v2.png` so the hand connects naturally to the sweater with ZERO floating gap."""
    # Crop full lower forearm + ribbed cuff + open palm (x=360..1080, y=1330..1920)
    crop = kb2_rgb[1330:1920, 360:1080]
    ch, cw = crop.shape[:2]
    # 1. Crisp watercolor hand mask
    hand_poly = [
        (315, 335),
        (362, 235),
        (450, 120),
        (528, 28),
        (558, 34),
        (538, 126),
        (658, 60),
        (714, 78),
        (716, 138),
        (658, 224),
        (548, 282),
        (420, 326),
        (345, 368),
    ]
    hand_rgba = _segment_warm_hand_from_cream_sweater(crop, hand_poly, skin_diff_thresh=10.5)
    # 2. Full crisp raised forearm + ribbed sweater cuff following exact ink contours down to lower frame
    sleeve_poly = [
        (35, 588),
        (95, 480),
        (185, 365),
        (268, 278),
        (322, 266),
        (398, 342),
        (382, 396),
        (305, 488),
        (235, 588),
    ]
    sl_m = _poly_mask((ch, cw), sleeve_poly)
    py, px = np.mgrid[0:ch, 0:cw]
    # Keep sleeve & ribbed cuff 100% crisp opaque along lateral edges; softly taper only the bottom elbow base
    base_fade = np.clip((586 - py) / 48.0, 0.0, 1.0)
    sl_a = (_soft_interior_mask(sl_m, 2.2) * base_fade * 255.0).clip(0, 255).astype(np.uint8)
    # Subtle soft drop shadow along the sleeve/cuff contour so it reads crisply over the cream cable-knit torso
    sleeve_rgba = np.dstack([crop, sl_a])
    combined = _alpha_over(sleeve_rgba, hand_rgba)

    # Add delicate 1.5px lavender-grey anime contour rim around sleeve/cuff for clear readability over cream sweater
    edges = cv2.Canny((combined[..., 3] > 120).astype(np.uint8) * 255, 80, 160)
    edges = cv2.dilate(edges, np.ones((2, 2), np.uint8))
    # Only darken contour along the sweater sleeve/cuff (not fingertips, which already have crisp ink!)
    cuff_edge = (edges > 0) & (sl_a > 60) & (hand_rgba[..., 3] < 40) & (py < 545)
    combined_rgb = combined[..., :3].astype(np.float32)
    combined_rgb[cuff_edge] = combined_rgb[cuff_edge] * 0.78 + np.array([150, 148, 172], np.float32) * 0.22
    combined[..., :3] = np.clip(combined_rgb, 0, 255).astype(np.uint8)

    dst_angle = 160.0 if mirror else 22.0
    return _place_hand_sprite(
        combined,
        src_wrist=(335, 335),
        src_tip=(685, 102),
        dst_wrist=wrist_dst,
        dst_angle_deg=dst_angle,
        target_len=275.0,
        mirror=mirror,
    )


def _extract_cuffed_point_hand(
    thinking_rgb: np.ndarray,
    kb2_rgb: np.ndarray,
    wrist_dst: tuple[int, int],
    mirror: bool,
) -> np.ndarray:
    """Extract Xuechuan's crisp ink-outlined full raised cable-knit forearm + ribbed cuff + pointing index hand
    from `expr_thinking__v2.png` so board-pointing reads clearly and solidly connected."""
    crop = thinking_rgb[940:1820, 160:580]
    ch, cw = crop.shape[:2]
    hand_poly = [
        (187, 410),
        (151, 265),
        (161, 152),
        (210, 76),
        (303, 14),
        (329, 24),
        (307, 68),
        (267, 108),
        (321, 128),
        (351, 178),
        (361, 232),
        (325, 278),
        (283, 355),
        (260, 415),
    ]
    hand_rgba = _segment_warm_hand_from_cream_sweater(crop, hand_poly, skin_diff_thresh=10.0)
    # Full raised cable-knit forearm + ribbed cuff from thinking_rgb hugging exact cuff ink lines (NO underside triangle!)
    sleeve_poly = [
        (28, 868),
        (54, 650),
        (114, 472),
        (148, 378),
        (264, 394),
        (278, 468),
        (246, 535),
        (225, 650),
        (172, 868),
    ]
    sl_m = _poly_mask((ch, cw), sleeve_poly)
    py, _ = np.mgrid[0:ch, 0:cw]
    base_fade = np.clip((866 - py) / 72.0, 0.0, 1.0)
    sl_a = (_soft_interior_mask(sl_m, 2.2) * base_fade * 255.0).clip(0, 255).astype(np.uint8)
    sleeve_rgba = np.dstack([crop, sl_a])
    combined = _alpha_over(sleeve_rgba, hand_rgba)

    edges = cv2.Canny((combined[..., 3] > 120).astype(np.uint8) * 255, 80, 160)
    edges = cv2.dilate(edges, np.ones((2, 2), np.uint8))
    cuff_edge = (edges > 0) & (sl_a > 60) & (hand_rgba[..., 3] < 40) & (py < 810)
    combined_rgb = combined[..., :3].astype(np.float32)
    combined_rgb[cuff_edge] = combined_rgb[cuff_edge] * 0.78 + np.array([150, 148, 172], np.float32) * 0.22
    combined[..., :3] = np.clip(combined_rgb, 0, 255).astype(np.uint8)

    dst_angle = 158.0 if mirror else 22.0
    return _place_hand_sprite(
        combined,
        src_wrist=(220, 392),
        src_tip=(316, 24),
        dst_wrist=wrist_dst,
        dst_angle_deg=dst_angle,
        target_len=268.0,
        mirror=mirror,
    )


# ---------------------------------------------------------------------------
# 3. Per-viewpoint Head, Face, Hair, Eyes, Eyelids, Brows, Nose & Mouths
# ---------------------------------------------------------------------------


def _sample_skin_color(rgb: np.ndarray, cx: float, cy: float, radius: int = 24) -> np.ndarray:
    h, w = rgb.shape[:2]
    x0, x1 = max(0, int(cx - radius)), min(w, int(cx + radius))
    y0, y1 = max(0, int(cy - radius)), min(h, int(cy + radius))
    patch = rgb[y0:y1, x0:x1].reshape(-1, 3).astype(np.float32)
    warm = (patch[:, 0] - patch[:, 2] > 6) & (patch.mean(axis=1) > 180)
    if np.any(warm):
        return np.median(patch[warm], axis=0)
    return np.array([247.0, 234.0, 232.0], dtype=np.float32)


def _render_clean_closed_eyelid(
    w: int,
    h: int,
    eye: EyeGeom,
    skin_col: np.ndarray,
    side: str,
) -> np.ndarray:
    """Render Xuechuan's crisp graceful closed lash curve (matched to `expr_playful__v1.png`)
    4x supersampled directly onto this eye's exact socket & perspective — ZERO misalignment!"""
    SS = 4
    box_w, box_h = 220, 150
    hi = Image.new("RGBA", (box_w * SS, box_h * SS), (0, 0, 0, 0))
    ocx, ocy = (box_w * SS) * 0.5, (box_h * SS) * 0.5
    rad = math.radians(eye.angle_deg)
    ce, se = math.cos(rad), math.sin(rad)

    def pt(lx: float, ly_v: float) -> tuple[float, float]:
        rx_v = lx * ce - ly_v * se
        ry_v = lx * se + ly_v * ce
        return (ocx + rx_v * SS, ocy + ry_v * SS)

    # 1. Generous opaque porcelain skin eyelid cushion completely blanketing eye socket (ZERO iris bleed!)
    sr, sg, sb = int(round(skin_col[0])), int(round(skin_col[1])), int(round(skin_col[2]))
    skin_patch = Image.new("RGBA", hi.size, (sr, sg, sb, 0))
    sd = ImageDraw.Draw(skin_patch)
    oval_pts = [
        pt(math.cos(a) * eye.rx * 1.42, eye.ry * 0.12 + math.sin(a) * eye.ry * 2.15)
        for a in [i * 2 * math.pi / 36 for i in range(36)]
    ]
    sd.polygon(oval_pts, fill=(sr, sg, sb, 255))
    skin_patch = skin_patch.filter(ImageFilter.GaussianBlur(radius=6.0 * SS))
    hi = Image.alpha_composite(hi, skin_patch)

    # 2. Delicate rosy-peach lower lid blush right under closed lash line
    blush = Image.new("RGBA", hi.size, (238, 186, 184, 0))
    bd = ImageDraw.Draw(blush)
    blush_pts = [
        pt(math.cos(a) * eye.rx * 0.92, eye.ry * 0.45 + math.sin(a) * eye.ry * 0.45)
        for a in [i * 2 * math.pi / 24 for i in range(24)]
    ]
    bd.polygon(blush_pts, fill=(238, 186, 184, 72))
    blush = blush.filter(ImageFilter.GaussianBlur(radius=4.5 * SS))
    hi = Image.alpha_composite(hi, blush)

    # 3. Graceful downward-soft arched dark-slate lash line (exact Xuechuan playful wink curve!)
    outer_tail = -1.0 if side == "l" else 1.0
    p_l = pt(-eye.rx * 1.06, eye.ry * 0.16)
    p_m = pt(0.0, eye.ry * 0.48)
    p_r = pt(eye.rx * 1.06, eye.ry * 0.10)
    lash_curve = _quad_bezier(p_l, p_m, p_r, 32)
    lash_sh = Image.new("RGBA", hi.size, (138, 114, 128, 0))
    ImageDraw.Draw(lash_sh).line(lash_curve, fill=(138, 114, 128, 110), width=int(round(5.5 * SS)), joint="curve")
    lash_sh = lash_sh.filter(ImageFilter.GaussianBlur(radius=2.0 * SS))
    hi = Image.alpha_composite(hi, lash_sh)

    # Crisp main closed lash stroke + delicate outer flick + faint double-eyelid crease above
    d = ImageDraw.Draw(hi)
    d.line(lash_curve, fill=(78, 66, 84, 245), width=max(2, int(round(3.6 * SS))), joint="curve")
    # Tapered outer corner wing
    wing_p0 = p_l if side == "l" else p_r
    wing_p1 = pt(outer_tail * eye.rx * 1.18, eye.ry * 0.02)
    d.line([wing_p0, wing_p1], fill=(88, 76, 94, 210), width=max(1, int(round(2.0 * SS))))
    # Soft upper eyelid fold crease
    crease = _quad_bezier(
        pt(-eye.rx * 0.80, -eye.ry * 0.35),
        pt(0.0, -eye.ry * 0.12),
        pt(eye.rx * 0.80, -eye.ry * 0.38),
        24,
    )
    d.line(crease, fill=(176, 146, 152, 145), width=max(1, int(round(1.5 * SS))), joint="curve")

    down = hi.resize((box_w, box_h), Image.Resampling.LANCZOS)
    canvas = np.zeros((h, w, 4), dtype=np.uint8)
    x0 = int(round(eye.cx - box_w * 0.5))
    y0 = int(round(eye.cy - box_h * 0.5))
    cx0, cy0 = max(0, x0), max(0, y0)
    cx1, cy1 = min(w, x0 + box_w), min(h, y0 + box_h)
    canvas[cy0:cy1, cx0:cx1] = np.asarray(down, dtype=np.uint8)[
        (cy0 - y0) : (cy1 - y0), (cx0 - x0) : (cx1 - x0)
    ]
    return canvas


def _build_eye_parts_for_view(
    view_rgb: np.ndarray,
    face_skin_rgb: np.ndarray,
    eye: EyeGeom,
    side: str,
    cheerful_eye_rgba: np.ndarray,
    caring_rgb: np.ndarray,
    ref_front_eye: EyeGeom,
) -> dict[str, np.ndarray]:
    """Extract sclera, crystalline iris/pupil, and 5 clean eyelid variants (`open/half/closed/happy/caring`)."""
    h, w = view_rgb.shape[:2]
    inner_dir = 1.0 if side == "l" else -1.0
    yy, xx = np.mgrid[0:h, 0:w]
    rad = math.radians(-eye.angle_deg)
    ly = (xx - eye.cx) * math.sin(rad) + (yy - eye.cy) * math.cos(rad)

    # 1. Tight almond sclera aperture tucked cleanly INSIDE Xuechuan's real lashes!
    almond_pts = _almond_polygon(
        eye.cx, eye.cy + 1.0, eye.rx, eye.ry, eye.angle_deg, upper_arch=1.02, lower_arch=0.86, inner_point=inner_dir
    )
    almond_mask = _poly_mask((h, w), almond_pts)

    # 2. `eye_sclera`: soft warm-ivory sclera + delicate upper-lid cast shadow gradient (ZERO harsh white blowout!)
    sclera_alpha = (_soft_interior_mask(almond_mask, 2.2) * 255.0).clip(0, 255).astype(np.uint8)
    shadow_t = np.clip((-ly - eye.ry * 0.08) / max(1.0, eye.ry * 1.05), 0.0, 1.0)
    shadow_col = np.array([196.0, 198.0, 224.0], dtype=np.float32)
    base_col = np.array([247.0, 245.0, 251.0], dtype=np.float32)
    sclera_f = base_col[None, None, :] * (1.0 - shadow_t[..., None] * 0.65) + shadow_col[None, None, :] * (
        shadow_t[..., None] * 0.65
    )
    sclera_rgba = np.dstack([np.clip(sclera_f, 0, 255).astype(np.uint8), sclera_alpha])

    # 3. `pupil`: Xuechuan's actual luminous icy-blue iris extracted cleanly (Telea top-rim polish, ZERO streaks!)
    iris_mask = _ellipse_mask((h, w), eye.cx, eye.cy + 1.5, eye.iris_rx, eye.iris_ry, eye.angle_deg)
    pupil_rgb = view_rgb.copy()
    # Clean any dark upper-lash pixels right at the top rim of the iris with Telea inpainting
    lum_v = view_rgb.mean(axis=2)
    top_lash_intrusion = (ly < -eye.ry * 0.65) & (iris_mask > 0) & (lum_v < 110)
    if np.any(top_lash_intrusion):
        pupil_rgb = _inpaint_rgb(pupil_rgb, cv2.dilate(top_lash_intrusion.astype(np.uint8) * 255, np.ones((3, 3), np.uint8)), radius=4)
    pupil_alpha = (_soft_interior_mask(iris_mask, 2.4) * 255.0).clip(0, 255).astype(np.uint8)
    pupil_rgba = np.dstack([pupil_rgb, pupil_alpha])

    # 4. `eyelid_open`: smooth elliptical feather preserving 100% of original artist lashes & crease,
    #    with ZERO baked blue iris pixels along the lower rim!
    outer_ell = _ellipse_mask(
        (h, w), eye.cx, eye.cy - 1.0, eye.rx * 1.48, eye.ry * 2.55, eye.angle_deg
    )
    outer_soft = _soft_interior_mask(outer_ell, 14.0)
    # Punch full sclera/iris opening cleanly (dilate slightly downward on lower rim so NO iris blue stays baked!)
    lower_iris_clear = _poly_mask(
        (h, w),
        _almond_polygon(
            eye.cx, eye.cy + 2.5, eye.rx * 1.04, eye.ry * 1.16, eye.angle_deg, upper_arch=0.98, lower_arch=1.18, inner_point=inner_dir
        ),
    )
    hole_soft = 1.0 - _soft_interior_mask(lower_iris_clear, 2.0)
    eyelid_open_a = np.clip(outer_soft * hole_soft, 0.0, 1.0)
    # Also strip any residual icy-blue iris pixels just outside the lower rim (replace with clean lower-lid skin!)
    rv_e = view_rgb[..., 0].astype(np.int16)
    bv_e = view_rgb[..., 2].astype(np.int16)
    near_eye_rim = cv2.dilate(lower_iris_clear, np.ones((11, 11), np.uint8)) > 0
    baked_blue = near_eye_rim & (bv_e - rv_e > 7) & (ly > -eye.ry * 0.35)
    eyelid_open_rgb = view_rgb.copy()
    if np.any(baked_blue):
        eyelid_open_rgb[baked_blue] = face_skin_rgb[baked_blue]
        eyelid_open_a[baked_blue] *= 0.25
    eyelid_open_rgba = np.dstack([eyelid_open_rgb, (eyelid_open_a * 255.0).clip(0, 255).astype(np.uint8)])

    def warp_eye_variant(src_rgba: np.ndarray, src_eye: EyeGeom, dst_eye: EyeGeom) -> np.ndarray:
        def eye_tri(eg: EyeGeom) -> np.ndarray:
            rad_e = math.radians(eg.angle_deg)
            c, s = math.cos(rad_e), math.sin(rad_e)
            return np.array(
                [
                    [eg.cx, eg.cy],
                    [eg.cx + eg.rx * c, eg.cy + eg.rx * s],
                    [eg.cx - eg.ry * s, eg.cy + eg.ry * c],
                ],
                dtype=np.float32,
            )

        mat = cv2.getAffineTransform(eye_tri(src_eye), eye_tri(dst_eye))
        return cv2.warpAffine(
            src_rgba,
            mat,
            (w, h),
            flags=cv2.INTER_LANCZOS4,
            borderMode=cv2.BORDER_CONSTANT,
            borderValue=(0, 0, 0, 0),
        )

    skin_col = _sample_skin_color(face_skin_rgb, eye.cx, eye.cy - eye.ry * 2.0, radius=18)

    # 5. `eyelid_closed`: crisp 4x supersampled closed eyelid matched to Xuechuan's exact playful wink curve!
    eyelid_closed_rgba = _render_clean_closed_eyelid(w, h, eye, skin_col, side)

    # 6. `eyelid_happy`: actual artist-drawn happy crescent eye (with luminous icy-blue iris!) from cheerful_v1!
    eyelid_happy_rgba = warp_eye_variant(cheerful_eye_rgba, ref_front_eye, eye)

    # 7. `eyelid_caring`: actual artist-drawn caring eye lashes from expr_caring_v2, transparent over sclera & zero baked iris!
    ref_almond = _poly_mask(
        (h, w),
        _almond_polygon(
            ref_front_eye.cx,
            ref_front_eye.cy + 2.5,
            ref_front_eye.rx * 1.04,
            ref_front_eye.ry * 1.16,
            ref_front_eye.angle_deg,
            upper_arch=0.98,
            lower_arch=1.18,
            inner_point=inner_dir,
        ),
    )
    ref_outer = _ellipse_mask(
        (h, w),
        ref_front_eye.cx,
        ref_front_eye.cy - 1.0,
        ref_front_eye.rx * 1.48,
        ref_front_eye.ry * 2.55,
        ref_front_eye.angle_deg,
    )
    ref_caring_a = _soft_interior_mask(ref_outer, 14.0) * (1.0 - _soft_interior_mask(ref_almond, 2.0))
    caring_clean = caring_rgb.copy()
    rc_e = caring_clean[..., 0].astype(np.int16)
    bc_e = caring_clean[..., 2].astype(np.int16)
    ref_rim = cv2.dilate(ref_almond, np.ones((11, 11), np.uint8)) > 0
    ref_blue = ref_rim & (bc_e - rc_e > 7) & (yy > ref_front_eye.cy - ref_front_eye.ry * 0.35)
    if np.any(ref_blue):
        caring_clean[ref_blue] = face_skin_rgb[ref_blue]
        ref_caring_a[ref_blue] *= 0.25
    caring_ref_rgba = np.dstack([caring_clean, (ref_caring_a * 255.0).clip(0, 255).astype(np.uint8)])
    eyelid_caring_rgba = warp_eye_variant(caring_ref_rgba, ref_front_eye, eye)

    # 8. `eyelid_half`: bright clean porcelain skin upper lid covering old upper lashes + top 46% of sclera,
    #    with a slender crisp lowered lash arch!
    half_rgba = eyelid_open_rgba.copy()
    # Cover upper region cleanly with pure porcelain skin (bright, zero muddy grey!)
    upper_cover = (ly <= eye.ry * 0.05) & (outer_ell > 0)
    uc_soft = _feather_mask(upper_cover.astype(np.uint8) * 255, 2.4) * outer_soft
    lid_rgb = np.zeros((h, w, 3), dtype=np.uint8)
    lid_rgb[:] = np.clip(skin_col, 0, 255).astype(np.uint8)
    half_rgba = _alpha_over(half_rgba, np.dstack([lid_rgb, (uc_soft * 255.0).clip(0, 255).astype(np.uint8)]))

    lash_im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ld = ImageDraw.Draw(lash_im)
    rad_e = math.radians(eye.angle_deg)
    ce, se = math.cos(rad_e), math.sin(rad_e)

    def erot(lx: float, ly_v: float) -> tuple[float, float]:
        return (eye.cx + lx * ce - ly_v * se, eye.cy + lx * se + ly_v * ce)

    lash_pts = _quad_bezier(
        erot(-eye.rx * 1.08, eye.ry * 0.14),
        erot(0.0, -eye.ry * 0.16),
        erot(eye.rx * 1.08, eye.ry * 0.04),
        24,
    )
    ld.line(lash_pts, fill=(76, 64, 82, 240), width=3, joint="curve")
    crease_pts = _quad_bezier(
        erot(-eye.rx * 0.82, -eye.ry * 0.42),
        erot(0.0, -eye.ry * 0.68),
        erot(eye.rx * 0.82, -eye.ry * 0.48),
        18,
    )
    ld.line(crease_pts, fill=(182, 152, 158, 145), width=2, joint="curve")
    lash_im = lash_im.filter(ImageFilter.GaussianBlur(radius=0.5))
    half_rgba = _alpha_over(half_rgba, np.asarray(lash_im, dtype=np.uint8))

    return {
        "sclera": sclera_rgba,
        "pupil": pupil_rgba,
        "open": eyelid_open_rgba,
        "half": half_rgba,
        "closed": eyelid_closed_rgba,
        "happy": eyelid_happy_rgba,
        "caring": eyelid_caring_rgba,
    }


def _prepare_happy_eye_sprites(
    cheerful_rgb: np.ndarray,
    front_geom: ViewGeometrySpec,
) -> dict[str, np.ndarray]:
    """Extract Xuechuan's authentic happy crescent eyes (with glowing icy-blue iris) from `expr_cheerful__v1.png`."""
    h, w = cheerful_rgb.shape[:2]

    def extract_patch(eye: EyeGeom) -> np.ndarray:
        ell = _ellipse_mask((h, w), eye.cx, eye.cy + 2, eye.rx * 1.62, eye.ry * 2.75, eye.angle_deg)
        soft = _soft_interior_mask(ell, 16.0)
        return np.dstack([cheerful_rgb, (soft * 255.0).clip(0, 255).astype(np.uint8)])

    return {"l": extract_patch(front_geom.eye_l), "r": extract_patch(front_geom.eye_r)}


def _build_mouth_visemes_for_view(
    view_rgb: np.ndarray,
    face_skin_rgb: np.ndarray,
    geom: ViewGeometrySpec,
) -> dict[str, np.ndarray]:
    """Generate 6 crisp anime watercolor mouth visemes (`closed`, `aa`, `ii`, `uu`, `ee`, `oo`)
    locked precisely to this viewpoint's mouth plane and perspective."""
    h, w = view_rgb.shape[:2]
    mx, my = float(geom.landmarks["mouth"][0]), float(geom.landmarks["mouth"][1])
    sx = geom.mouth_scale_x
    ang = geom.mouth_angle_deg

    # 1. `closed`: directly extracted from this viewpoint's actual closed smile with smooth skin feather!
    mouth_roi = _ellipse_mask((h, w), mx, my + 2, 72 * sx, 26, ang)
    closed_a = _soft_interior_mask(mouth_roi, 12.0)
    closed_rgba = np.dstack([view_rgb, (closed_a * 255.0).clip(0, 255).astype(np.uint8)])

    # 2. Five open vowels (`aa`, `ii`, `uu`, `ee`, `oo`) 4x supersampled in Xuechuan's exact watercolor palette
    lip_ink = (122, 84, 92, 240)
    cavity_dark = (154, 76, 82, 255)
    cavity_mid = (192, 104, 108, 255)
    tongue_col = (234, 146, 142, 255)
    tongue_hi = (248, 178, 172, 235)
    teeth_col = (253, 250, 252, 252)
    teeth_sh = (236, 228, 236, 230)
    lower_lip_tint = (246, 200, 198, 95)
    lower_lip_gloss = (255, 248, 246, 175)

    vowel_specs: dict[str, tuple[float, float, float, float, float, float, float]] = {
        "aa": (44.0, 9.0, 31.0, -4.5, 0.34, 0.58, 0.52),
        "ii": (52.0, 6.5, 14.5, -6.5, 0.52, 0.38, 0.24),
        "uu": (22.0, 10.0, 16.5, 0.8, 0.14, 0.42, 0.90),
        "ee": (47.0, 7.5, 21.0, -4.5, 0.40, 0.48, 0.38),
        "oo": (30.0, 11.5, 25.0, 0.0, 0.22, 0.50, 0.84),
    }

    SS = 4
    box_w, box_h = 200, 140
    rad_m = math.radians(ang)
    cm, sm = math.cos(rad_m), math.sin(rad_m)

    def render_vowel(name: str) -> np.ndarray:
        hw, uh, lh, lift, teeth_f, tongue_f, roundness = vowel_specs[name]
        hw *= sx
        hi = Image.new("RGBA", (box_w * SS, box_h * SS), (0, 0, 0, 0))
        ocx, ocy = (box_w * SS) * 0.5, (box_h * SS) * 0.46

        def pt(lx: float, ly_v: float) -> tuple[float, float]:
            lx_p = lx + ly_v * geom.mouth_skew_x * 0.25
            rx_v = lx_p * cm - ly_v * sm
            ry_v = lx_p * sm + ly_v * cm
            return (ocx + rx_v * SS, ocy + ry_v * SS)

        l_corner = pt(-hw, lift)
        r_corner = pt(hw, lift)
        u_ctrl = pt(0.0, -uh * (1.2 + roundness * 0.4))
        b_ctrl = pt(0.0, lh * (1.52 + roundness * 0.16))
        upper_curve = _quad_bezier(l_corner, u_ctrl, r_corner, 28)
        lower_curve = _quad_bezier(r_corner, b_ctrl, l_corner, 28)
        aperture_poly = upper_curve + lower_curve[1:-1]

        # Warm peachy lower-lip cushion (matching RGB at alpha=0 so blur has ZERO grey fringe!)
        cushion = Image.new("RGBA", hi.size, (246, 200, 198, 0))
        cd = ImageDraw.Draw(cushion)
        c_pts = _quad_bezier(pt(-hw * 0.72, lh * 0.72), pt(0.0, lh * 1.38), pt(hw * 0.72, lh * 0.72), 20)
        c_pts += _quad_bezier(pt(hw * 0.72, lh * 0.72), pt(0.0, lh * 0.85), pt(-hw * 0.72, lh * 0.72), 20)[1:-1]
        cd.polygon(c_pts, fill=lower_lip_tint)
        cushion = cushion.filter(ImageFilter.GaussianBlur(radius=4.5 * SS))
        hi = Image.alpha_composite(hi, cushion)

        interior = Image.new("RGBA", hi.size, (0, 0, 0, 0))
        idraw = ImageDraw.Draw(interior)
        idraw.polygon(aperture_poly, fill=cavity_dark)

        mid_poly = _quad_bezier(pt(-hw * 0.88, lift + 2), pt(0, -uh * 0.3), pt(hw * 0.88, lift + 2), 20) + _quad_bezier(
            pt(hw * 0.88, lift + 2), pt(0, lh * 1.32), pt(-hw * 0.88, lift + 2), 20
        )[1:-1]
        idraw.polygon(mid_poly, fill=cavity_mid)

        ty_top = lh * (1.0 - tongue_f) * 0.55
        t_poly = _quad_bezier(pt(-hw * 0.76, lh * 0.95), pt(0.0, ty_top - lh * 0.22), pt(hw * 0.76, lh * 0.95), 20) + [
            pt(hw * 0.85, lh * 1.5),
            pt(-hw * 0.85, lh * 1.5),
        ]
        idraw.polygon(t_poly, fill=tongue_col)
        th_poly = _quad_bezier(pt(-hw * 0.45, lh * 0.82), pt(0.0, ty_top + lh * 0.08), pt(hw * 0.45, lh * 0.82), 14) + [
            pt(hw * 0.35, lh * 1.15),
            pt(-hw * 0.35, lh * 1.15),
        ]
        idraw.polygon(th_poly, fill=tongue_hi)

        if teeth_f > 0.12:
            teeth_y = -uh * 0.4 + (uh + lh) * teeth_f * 0.48
            teeth_poly = [
                pt(-hw * 0.95, -uh * 1.6),
                pt(hw * 0.95, -uh * 1.6),
                pt(hw * 0.86, teeth_y),
                pt(0.0, teeth_y + 1.6),
                pt(-hw * 0.86, teeth_y),
            ]
            idraw.polygon(teeth_poly, fill=teeth_col)
            idraw.line([pt(-hw * 0.80, teeth_y), pt(0.0, teeth_y + 1.5), pt(hw * 0.80, teeth_y)], fill=teeth_sh, width=SS)

        ap_mask = Image.new("L", hi.size, 0)
        ImageDraw.Draw(ap_mask).polygon(aperture_poly, fill=255)
        interior_arr = np.asarray(interior, dtype=np.uint8).copy()
        interior_arr[..., 3] = np.minimum(interior_arr[..., 3], np.asarray(ap_mask, dtype=np.uint8))
        hi = Image.alpha_composite(hi, Image.fromarray(interior_arr, "RGBA"))

        d = ImageDraw.Draw(hi)
        d.line(upper_curve, fill=lip_ink, width=max(2, int(round(2.2 * SS))), joint="curve")
        d.line(lower_curve, fill=(166, 118, 124, 185), width=max(1, int(round(1.3 * SS))), joint="curve")

        gloss = Image.new("RGBA", hi.size, (255, 248, 246, 0))
        gd = ImageDraw.Draw(gloss)
        gx0, gy0 = pt(-hw * 0.22, lh * 0.92)
        gx1, gy1 = pt(hw * 0.22, lh * 1.12)
        gd.ellipse((min(gx0, gx1), min(gy0, gy1), max(gx0, gx1), max(gy0, gy1)), fill=lower_lip_gloss)
        gloss = gloss.filter(ImageFilter.GaussianBlur(radius=2.0 * SS))
        hi = Image.alpha_composite(hi, gloss)

        down = hi.resize((box_w, box_h), Image.Resampling.LANCZOS)
        canvas = np.zeros((h, w, 4), dtype=np.uint8)
        x0 = int(round(mx - box_w * 0.5))
        y0 = int(round(my - box_h * 0.46))
        cx0, cy0 = max(0, x0), max(0, y0)
        cx1, cy1 = min(w, x0 + box_w), min(h, y0 + box_h)
        canvas[cy0:cy1, cx0:cx1] = np.asarray(down, dtype=np.uint8)[
            (cy0 - y0) : (cy1 - y0), (cx0 - x0) : (cx1 - x0)
        ]
        return canvas

    return {
        "closed": closed_rgba,
        "aa": render_vowel("aa"),
        "ii": render_vowel("ii"),
        "uu": render_vowel("uu"),
        "ee": render_vowel("ee"),
        "oo": render_vowel("oo"),
    }


def separate_head_for_viewpoint(
    view_rgba: np.ndarray,
    geom: ViewGeometrySpec,
    ref_happy_eyes: dict[str, np.ndarray],
    caring_rgb: np.ndarray,
    ref_front_geom: ViewGeometrySpec,
    ref_front_neck_rgb: np.ndarray | None = None,
) -> dict[str, np.ndarray]:
    """Separate a single viewpoint (`front`, `left`, or `right`) into clean, zero-artifact RGBA layers."""
    h, w = view_rgba.shape[:2]
    rgb = view_rgba[..., :3]
    alpha = view_rgba[..., 3]
    yy, xx = np.mgrid[0:h, 0:w]
    r_v = rgb[..., 0].astype(np.int16)
    g_v = rgb[..., 1].astype(np.int16)
    b_v = rgb[..., 2].astype(np.int16)
    lum = (r_v.astype(np.float32) + g_v.astype(np.float32) + b_v.astype(np.float32)) / 3.0

    face_mask_raw = _poly_mask((h, w), geom.face_poly)
    face_mask = cv2.bitwise_and(face_mask_raw, (alpha > 20).astype(np.uint8) * 255)
    # Clean any tiny 2px dark artifact right beneath the chin apex by gently smoothing the lower chin mask
    face_mask = cv2.morphologyEx(face_mask, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)))
    chin_y = float(geom.landmarks["chin"][1])
    # Trim cleanly past chin apex to eliminate stray sub-chin dark pixel ticks on +/-30 deg views!
    face_mask[yy > int(round(chin_y + 1))] = 0

    # --- 1. `neck`: single continuous solid anatomical neck column color-matched cleanly to front collar ---
    neck_poly_mask = _poly_mask((h, w), geom.neck_poly)
    is_skin_neck = (r_v - b_v >= 2) & (r_v > 175) & (alpha > 25)
    neck_visible_skin = ((neck_poly_mask > 0) & (face_mask_raw == 0) & is_skin_neck).astype(np.uint8) * 255
    num_n, lbl_n, stats_n, _ = cv2.connectedComponentsWithStats(neck_visible_skin)
    if num_n > 1:
        neck_visible_skin = (lbl_n == (1 + int(np.argmax(stats_n[1:, cv2.CC_STAT_AREA])))).astype(np.uint8) * 255
    neck_visible_skin = cv2.morphologyEx(
        neck_visible_skin, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (15, 15))
    )

    neck_fill_mask = cv2.bitwise_and(neck_poly_mask, 255 - neck_visible_skin)
    neck_pre = rgb.copy()
    neck_med = _sample_skin_color(rgb, geom.landmarks["neck_base"][0], geom.landmarks["neck_base"][1] - 35, 34)
    # Fill EVERYTHING outside `neck_visible_skin` with warm skin before Telea so ZERO blue collar/hair bleeds into neck!
    neck_pre[neck_visible_skin == 0] = np.clip(neck_med * 0.97, 0, 255).astype(np.uint8)
    neck_rgb = _inpaint_rgb(neck_pre, cv2.dilate(neck_fill_mask, np.ones((9, 9), np.uint8)), radius=14)
    neck_rgb_smooth = cv2.GaussianBlur(neck_rgb, (9, 9), 2.5)
    nf_soft = _feather_mask(neck_fill_mask, 4.0)[..., None]
    neck_rgb = np.clip(
        neck_rgb.astype(np.float32) * (1.0 - nf_soft * 0.65) + neck_rgb_smooth.astype(np.float32) * (nf_soft * 0.65),
        0,
        255,
    ).astype(np.uint8)
    # Match side-view neck Lab warmth/luminance cleanly to front's neck so neck-collar seam is 100% seamless!
    if ref_front_neck_rgb is not None and geom.view_key != "front":
        ref_neck_m = _poly_mask((h, w), ref_front_geom.neck_poly)
        neck_rgb = _match_lab_color(neck_rgb, neck_poly_mask, ref_front_neck_rgb, ref_neck_m, strength=0.65)
    # Subtle soft collar-tuck shadow near lower neck base (y=1140..1295) for natural depth behind inner shirt
    collar_sh = np.clip((yy - 1145.0) / 150.0, 0.0, 1.0)[..., None]
    neck_rgb = np.clip(neck_rgb.astype(np.float32) * (1.0 - collar_sh * 0.06), 0, 255).astype(np.uint8)
    # Feather lower neck edge smoothly into pale-blue inner collar
    neck_alpha_f = _soft_interior_mask(neck_poly_mask, 3.0)
    lower_fade = np.clip((1295.0 - yy) / 28.0, 0.0, 1.0)
    neck_alpha = (neck_alpha_f * lower_fade * 255.0).clip(0, 255).astype(np.uint8)
    neck_rgba = np.dstack([neck_rgb, neck_alpha])

    # --- 2. `ear_l` & `ear_r`: solid watercolor ears (hole-filled, clean hairline edge!) ---
    def cut_ear(poly: list[tuple[float, float]] | None) -> np.ndarray:
        if poly is None:
            return np.zeros((h, w, 4), dtype=np.uint8)
        em = cv2.bitwise_and(_poly_mask((h, w), poly), (alpha > 20).astype(np.uint8) * 255)
        # Keep ear solid by filling any internal holes after excluding bright outer hair tips
        is_bright_hair = (b_v - r_v >= 6) & (lum > 205)
        em[is_bright_hair] = 0
        em = cv2.morphologyEx(em, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (11, 11)))
        # Fill internal holes so ear has zero pinholes
        inv_e = 255 - em
        _, li_e = cv2.connectedComponents(inv_e)
        ext_e = set(np.unique(np.concatenate([li_e[0, :], li_e[-1, :], li_e[:, 0], li_e[:, -1]]))) - {0}
        em[~np.isin(li_e, list(ext_e))] = 255
        ea = (_soft_interior_mask(em, 2.2) * (alpha.astype(np.float32) / 255.0) * 255.0).clip(0, 255).astype(np.uint8)
        return np.dstack([rgb, ea])

    ear_l_rgba = cut_ear(geom.ear_l_poly)
    ear_r_rgba = cut_ear(geom.ear_r_poly)

    # --- 3. Chromatic Silver-Hair vs Warm-Skin Separation over Face/Forehead ---
    eye_l_excl = _ellipse_mask((h, w), geom.eye_l.cx, geom.eye_l.cy + 2, geom.eye_l.rx * 1.48, geom.eye_l.ry * 2.25, geom.eye_l.angle_deg)
    eye_r_excl = _ellipse_mask((h, w), geom.eye_r.cx, geom.eye_r.cy + 2, geom.eye_r.rx * 1.48, geom.eye_r.ry * 2.25, geom.eye_r.angle_deg)
    brow_l_mask = _poly_mask((h, w), geom.eye_l.brow_poly)
    brow_r_mask = _poly_mask((h, w), geom.eye_r.brow_poly)
    eyes_excl = cv2.bitwise_or(eye_l_excl, eye_r_excl)
    features_excl = cv2.bitwise_or(eyes_excl, cv2.bitwise_or(brow_l_mask, brow_r_mask))

    coolness = (b_v - r_v).astype(np.float32)
    in_bangs_zone = (yy < geom.bangs_bottom_y) & (alpha > 25)
    # Warm pinkish forehead skin has R - B >= 4 (coolness <= -4); silver-lavender hair is cooler & neutral-lavender (R >= G - 2)
    is_cyan_iris = (g_v - r_v > 2) & (b_v - g_v > 8)
    hair_over_face_raw = (
        (
            ((yy < 585) & (coolness > -5.5) & (lum > 140))
            | ((yy >= 585) & (yy < 655) & (coolness > -3.2) & (lum > 145))
            | ((yy >= 655) & in_bangs_zone & (coolness > 0.5) & (lum > 175))
            | ((yy < 735) & (coolness > 4.0) & (lum > 125))
        )
        & (face_mask > 0)
        & (~is_cyan_iris)
    )
    # Inside eye sockets, reject ALL dark lashes AND all icy-blue iris reflections so ZERO blue sticks onto front_hair!
    eye_feature_reject = (
        ((features_excl > 0) & (lum < 198))
        | ((eyes_excl > 0) & ((lum < 216) | (b_v - r_v > 13) | (g_v - r_v > 1)))
    )
    hair_over_face = (hair_over_face_raw & (~eye_feature_reject)).astype(np.uint8) * 255
    hair_over_face = cv2.morphologyEx(hair_over_face, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))

    # --- 4. `face_base`: silky-clean skin face extending high under bangs (ZERO forehead gap!) ---
    mx, my = float(geom.landmarks["mouth"][0]), float(geom.landmarks["mouth"][1])
    mouth_inp = _ellipse_mask((h, w), mx, my + 3, 84 * geom.mouth_scale_x, 30, geom.mouth_angle_deg)
    nx0, ny0, nx1, ny1 = geom.nose_box
    nose_inp = np.zeros((h, w), dtype=np.uint8)
    cv2.ellipse(
        nose_inp,
        ((nx0 + nx1) // 2, (ny0 + ny1) // 2 + 2),
        ((nx1 - nx0) // 2, (ny1 - ny0) // 2),
        0,
        0,
        360,
        255,
        -1,
    )
    eye_l_inp = _ellipse_mask((h, w), geom.eye_l.cx, geom.eye_l.cy, geom.eye_l.rx * 1.52, geom.eye_l.ry * 2.40, geom.eye_l.angle_deg)
    eye_r_inp = _ellipse_mask((h, w), geom.eye_r.cx, geom.eye_r.cy, geom.eye_r.rx * 1.52, geom.eye_r.ry * 2.40, geom.eye_r.angle_deg)
    bangs_inp = cv2.dilate(hair_over_face, np.ones((5, 5), np.uint8))

    brows_both = cv2.dilate(cv2.bitwise_or(brow_l_mask, brow_r_mask), np.ones((7, 7), np.uint8))
    total_face_inp = cv2.bitwise_or(
        cv2.bitwise_or(cv2.bitwise_or(eye_l_inp, eye_r_inp), brows_both),
        cv2.bitwise_or(cv2.bitwise_or(mouth_inp, nose_inp), bangs_inp),
    )
    total_face_inp = cv2.bitwise_and(total_face_inp, face_mask)

    cheek_skin = _sample_skin_color(rgb, geom.landmarks["mouth"][0] - 50, geom.landmarks["mouth"][1] - 35, 26)
    forehead_skin = np.clip(cheek_skin * np.array([1.00, 0.99, 0.98]), 0, 255).astype(np.uint8)
    face_pre = rgb.copy()
    face_pre[(bangs_inp > 0) & (yy < 650)] = forehead_skin
    # Pre-fill eye sockets, brows, and mouth with pure porcelain skin BEFORE Telea (ZERO blue/grey bleed!)
    eye_sockets_both = cv2.bitwise_or(eye_l_inp, eye_r_inp)
    face_pre[cv2.bitwise_or(eye_sockets_both, brows_both) > 0] = forehead_skin
    face_pre[mouth_inp > 0] = np.clip(cheek_skin, 0, 255).astype(np.uint8)
    face_skin_rgb = _inpaint_rgb(face_pre, total_face_inp, radius=12)
    face_smooth = cv2.bilateralFilter(face_skin_rgb, 11, 38, 38)
    inp_soft = _feather_mask(total_face_inp, 4.0)[..., None]
    face_skin_rgb = np.clip(
        face_skin_rgb.astype(np.float32) * (1.0 - inp_soft * 0.85) + face_smooth.astype(np.float32) * (inp_soft * 0.85),
        0,
        255,
    ).astype(np.uint8)

    face_alpha = _soft_interior_mask(face_mask, 1.8)
    top_fade = np.clip((yy - 468.0) / 36.0, 0.0, 1.0)
    face_alpha = np.where(yy < 515, face_alpha * top_fade, face_alpha)
    face_base_rgba = np.dstack([face_skin_rgb, (face_alpha * 255.0).clip(0, 255).astype(np.uint8)])

    # --- 5. `front_hair_l`, `front_hair_c`, `front_hair_r` & `back_hair` ---
    head_fg = (alpha > 10) & (yy < geom.head_clip_y)
    jaw_bound = (yy < 995) & head_fg
    non_skin_head = jaw_bound & (face_mask == 0) & (neck_visible_skin == 0)
    if geom.ear_l_poly is not None:
        non_skin_head &= _poly_mask((h, w), geom.ear_l_poly) == 0
    if geom.ear_r_poly is not None:
        non_skin_head &= _poly_mask((h, w), geom.ear_r_poly) == 0

    # Smooth curved bangs dome + solid hole-filled locks (ZERO stray specks & ZERO straight vertical seams!)
    bang_cx = (geom.bangs_part_x[0] + geom.bangs_part_x[1]) * 0.5
    bangs_dome = (
        (((xx - bang_cx) / 288.0) ** 2 + ((yy - 565.0) / 248.0) ** 2 < 1.0)
        & (yy <= geom.bangs_bottom_y + 24)
        & (alpha > 15)
    )
    front_hair_mask = ((hair_over_face > 0) | (non_skin_head & bangs_dome)).astype(np.uint8) * 255
    # Close tiny gaps inside center hair locks
    front_hair_mask = cv2.morphologyEx(
        front_hair_mask, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    )
    # Fill tiny enclosed non-skin alpha pinholes (< 160 px) inside hair locks without filling the forehead parting gap!
    inv_fh = 255 - front_hair_mask
    n_ih, l_ih, st_ih, _ = cv2.connectedComponentsWithStats(inv_fh)
    for cid in range(1, n_ih):
        if st_ih[cid, cv2.CC_STAT_AREA] < 160:
            hole_px = l_ih == cid
            # Only fill pinhole if its median color isn't warm pink forehead skin
            if float(np.median(r_v[hole_px] - b_v[hole_px])) < 4.5:
                front_hair_mask[hole_px] = 255
    # Keep ONLY components connected upward to the hair crown (top_y < 605) & area >= 70 -> ZERO floating eye specks!
    n_fg, l_fg, st_fg, _ = cv2.connectedComponentsWithStats(front_hair_mask)
    for cid in range(1, n_fg):
        if st_fg[cid, cv2.CC_STAT_AREA] < 70 or st_fg[cid, cv2.CC_STAT_TOP] > 605:
            front_hair_mask[l_fg == cid] = 0

    fh_alpha_f = _soft_interior_mask(front_hair_mask, 2.2) * (alpha.astype(np.float32) / 255.0)

    # Curved natural strand-following partition lines fanning outward from crown part (ZERO straight vertical cut!)
    px_l, px_r = geom.bangs_part_x
    t_y = np.clip((yy.astype(np.float32) - 360.0) / 420.0, 0.0, 1.0)
    # Fan outward gently along hair sweep (narrower at crown part, sweeping gracefully over temples)
    curve_l = (px_l + 32.0) - 54.0 * (t_y ** 1.35) + 12.0 * np.sin(t_y * math.pi)
    curve_r = (px_r - 32.0) + 54.0 * (t_y ** 1.35) - 12.0 * np.sin(t_y * math.pi)
    # Cosine-eased 48px overlap along curved parting lines so bangs glide cleanly with ZERO seam
    def _smooth_step_arr(x: np.ndarray) -> np.ndarray:
        c = np.clip(x, 0.0, 1.0)
        return c * c * (3.0 - 2.0 * c)

    w_l_ov = _smooth_step_arr((curve_l + 24.0 - xx) / 48.0)
    w_r_ov = _smooth_step_arr((xx - (curve_r - 24.0)) / 48.0)
    w_c_ov = np.minimum(
        _smooth_step_arr((xx - (curve_l - 22.0)) / 46.0),
        _smooth_step_arr(((curve_r + 22.0) - xx) / 46.0),
    )

    front_hair_l = np.dstack([rgb, (fh_alpha_f * w_l_ov * 255.0).clip(0, 255).astype(np.uint8)])
    front_hair_c = np.dstack([rgb, (fh_alpha_f * w_c_ov * 255.0).clip(0, 255).astype(np.uint8)])
    front_hair_r = np.dstack([rgb, (fh_alpha_f * w_r_ov * 255.0).clip(0, 255).astype(np.uint8)])

    # `back_hair`: occlusion-filled STRICTLY inside eroded face_mask + hair silhouette (ZERO protruding cheek box!)
    hair_silhouette = ((non_skin_head | (hair_over_face > 0)) & (yy < geom.head_clip_y)).astype(np.uint8) * 255
    face_inner_safe = cv2.erode(face_mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (21, 21)))
    face_inner_safe[yy > geom.landmarks["chin"][1] - 42] = 0
    back_hair_solid = cv2.bitwise_or(hair_silhouette, face_inner_safe)
    back_hair_inp_zone = cv2.bitwise_and(back_hair_solid, 255 - non_skin_head.astype(np.uint8) * 255)
    back_hair_rgb = rgb.copy()
    back_hair_rgb[back_hair_inp_zone > 0] = (228, 226, 242)
    back_hair_rgb = _inpaint_rgb(back_hair_rgb, cv2.dilate(back_hair_inp_zone, np.ones((5, 5), np.uint8)), radius=14)
    back_hair_alpha = np.where(
        non_skin_head,
        alpha.astype(np.float32),
        _soft_interior_mask(back_hair_solid, 3.0) * 255.0,
    ).clip(0, 255).astype(np.uint8)
    back_hair_rgba = np.dstack([back_hair_rgb, back_hair_alpha])

    # --- 6. `eye_sclera_l/r`, `pupil_l/r`, `eyelid_l/r` (5 variants each!) ---
    eyes_l = _build_eye_parts_for_view(
        rgb, face_skin_rgb, geom.eye_l, "l", ref_happy_eyes["l"], caring_rgb, ref_front_geom.eye_l
    )
    eyes_r = _build_eye_parts_for_view(
        rgb, face_skin_rgb, geom.eye_r, "r", ref_happy_eyes["r"], caring_rgb, ref_front_geom.eye_r
    )

    # --- 7. `brow_l` & `brow_r`: silky soft feathered eyebrows (ZERO speckled alpha!) ---
    def cut_brow(b_mask: np.ndarray) -> np.ndarray:
        # Smooth feathered mask over actual eyebrow region (avoid bright white bang lock pixels over brow)
        soft_b = _soft_interior_mask(b_mask, 7.5)
        is_white_bang = (coolness > 2.0) & (lum > 218.0)
        soft_b = np.where(is_white_bang, 0.0, soft_b)
        soft_b = cv2.GaussianBlur(soft_b, (5, 5), 1.0)
        return np.dstack([rgb, (soft_b * 255.0).clip(0, 255).astype(np.uint8)])

    brow_l_rgba = cut_brow(brow_l_mask)
    brow_r_rgba = cut_brow(brow_r_mask)

    # --- 8. `nose`: smooth soft-feathered watercolor nose patch (ZERO black speckling!) ---
    nose_soft = _soft_interior_mask(nose_inp, 14.0)
    nose_rgba = np.dstack([rgb, (nose_soft * 255.0).clip(0, 255).astype(np.uint8)])

    # --- 9. `mouth`: 6 visemes (`closed`, `aa`, `ii`, `uu`, `ee`, `oo`) ---
    mouths = _build_mouth_visemes_for_view(rgb, face_skin_rgb, geom)

    return {
        "back_hair": back_hair_rgba,
        "neck": neck_rgba,
        "ear_l": ear_l_rgba,
        "ear_r": ear_r_rgba,
        "face_base": face_base_rgba,
        "eye_sclera_l": eyes_l["sclera"],
        "pupil_l": eyes_l["pupil"],
        "eyelid_l_open": eyes_l["open"],
        "eyelid_l_half": eyes_l["half"],
        "eyelid_l_closed": eyes_l["closed"],
        "eyelid_l_happy": eyes_l["happy"],
        "eyelid_l_caring": eyes_l["caring"],
        "eye_sclera_r": eyes_r["sclera"],
        "pupil_r": eyes_r["pupil"],
        "eyelid_r_open": eyes_r["open"],
        "eyelid_r_half": eyes_r["half"],
        "eyelid_r_closed": eyes_r["closed"],
        "eyelid_r_happy": eyes_r["happy"],
        "eyelid_r_caring": eyes_r["caring"],
        "nose": nose_rgba,
        "mouth_closed": mouths["closed"],
        "mouth_aa": mouths["aa"],
        "mouth_ii": mouths["ii"],
        "mouth_uu": mouths["uu"],
        "mouth_ee": mouths["ee"],
        "mouth_oo": mouths["oo"],
        "brow_l": brow_l_rgba,
        "brow_r": brow_r_rgba,
        "front_hair_l": front_hair_l,
        "front_hair_c": front_hair_c,
        "front_hair_r": front_hair_r,
    }


# ---------------------------------------------------------------------------
# 4. Full Character Build: Export `rig25d/` pack + editable `.psd` master
# ---------------------------------------------------------------------------


def _save_cropped_webp(
    rgba: np.ndarray,
    out_path: Path,
    *,
    quality: int = 86,
    pad: int = 4,
) -> list[int]:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cropped, bounds = _tight_crop_rgba_array(rgba, pad=pad)
    Image.fromarray(cropped, mode="RGBA").save(out_path, format="WEBP", quality=quality, method=6)
    return bounds


def build_xuechuan_rig25d(
    repo_root: Path,
    work_dir: Path,
    *,
    export_pack: bool = True,
    webp_quality: int = 86,
) -> dict[str, Any]:
    """Run the complete Xuechuan 2.5D art pipeline & export editable PSD + `rig25d/` pack."""
    work_dir.mkdir(parents=True, exist_ok=True)

    master_6k = repo_root / "outputs" / "数字人角色锚图-20261119" / "6K母版" / "01-雪川-白发少年.png"
    anchor_webp = repo_root / "assets" / "avatars" / "packs" / "tutor-xuechuan" / "anchor.webp"
    src_front_path = master_6k if master_6k.is_file() else anchor_webp

    ext_dir = repo_root / "outputs" / "老师素材扩展-20261122" / "01-图片提示词" / "回传" / "01-xuechuan"
    sheet_views_path = ext_dir / "01-xuechuan__sheet_views__v2.png"
    kb2_path = ext_dir / "01-xuechuan__key_board__v2.png"
    kb1_path = ext_dir / "01-xuechuan__key_board__v1.png"
    cheerful_path = ext_dir / "01-xuechuan__expr_cheerful__v1.png"
    caring_path = ext_dir / "01-xuechuan__expr_caring__v2.png"
    thinking_path = ext_dir / "01-xuechuan__expr_thinking__v2.png"

    front_rgb = _ensure_rgb(src_front_path, (CANVAS_W, CANVAS_H))
    u2_path = work_dir / "sources" / "front_u2net_mask.png"
    u2_mask = np.asarray(Image.open(u2_path).convert("L"), dtype=np.uint8) if u2_path.is_file() else None

    print("[1/5] Extracting clean front foreground & inpainting observatory background...")
    front_rgba, bg_clean_rgb = extract_front_fg_and_background(front_rgb, u2_mask)

    print("[2/5] Extracting & registering Left (-30°) and Right (+30°) 3/4 turnaround masters...")
    sv_rgb = _ensure_rgb(sheet_views_path)
    bg_col = np.median(sv_rgb[:20, :20].reshape(-1, 3), axis=0).astype(np.float32)
    p_left = _extract_white_bg_panel(sv_rgb[80:920, 524:1024], bg_col)
    p_right = _extract_white_bg_panel(sv_rgb[80:920, 1024:1536], bg_col)

    front_m = (front_rgba[..., 3] > 200).astype(np.uint8) * 255
    front_m[:280, :] = 0
    front_m[1420:, :] = 0

    p_left_rgb = _match_lab_color(p_left[..., :3], (p_left[..., 3] > 200).astype(np.uint8) * 255, front_rgb, front_m, 0.80)
    p_right_rgb = _match_lab_color(p_right[..., :3], (p_right[..., 3] > 200).astype(np.uint8) * 255, front_rgb, front_m, 0.80)
    p_left_m = np.dstack([p_left_rgb, p_left[..., 3]])
    p_right_m = np.dstack([p_right_rgb, p_right[..., 3]])

    SCALE = 1.69
    left_rgba = _place_panel_on_canvas(p_left_m, (246, 422), (558, 962), SCALE)
    right_rgba = _place_panel_on_canvas(p_right_m, (285, 420), (558, 962), SCALE)

    kb2_rgb = _ensure_rgb(kb2_path, (CANVAS_W, CANVAS_H))
    kb1_rgb = _ensure_rgb(kb1_path, (CANVAS_W, CANVAS_H))
    cheerful_rgb = _ensure_rgb(cheerful_path, (CANVAS_W, CANVAS_H))
    caring_rgb = _ensure_rgb(caring_path, (CANVAS_W, CANVAS_H))
    thinking_rgb = _ensure_rgb(thinking_path, (CANVAS_W, CANVAS_H))

    geoms = build_xuechuan_view_geometries()

    print("[3/5] Separating torso, sailor collar, star brooch, arms & hands...")
    torso_parts = extract_torso_collar_brooch_and_arms(front_rgba, kb2_rgb, kb1_rgb, thinking_rgb)

    print("[4/5] Separating head, face, eyes, eyelids, visemes, brows & hair across all 3 viewpoints...")
    ref_happy_eyes = _prepare_happy_eye_sprites(cheerful_rgb, geoms["front"])
    view_sources = {"front": front_rgba, "left": left_rgba, "right": right_rgba}
    view_parts: dict[str, dict[str, np.ndarray]] = {}
    view_parts["front"] = separate_head_for_viewpoint(
        view_sources["front"],
        geoms["front"],
        ref_happy_eyes,
        caring_rgb,
        geoms["front"],
        ref_front_neck_rgb=None,
    )
    front_neck_ref = view_parts["front"]["neck"][..., :3]
    for vk in ("left", "right"):
        view_parts[vk] = separate_head_for_viewpoint(
            view_sources[vk],
            geoms[vk],
            ref_happy_eyes,
            caring_rgb,
            geoms["front"],
            ref_front_neck_rgb=front_neck_ref,
        )

    pack_dir = repo_root / "assets" / "avatars" / "packs" / "tutor-xuechuan"
    rig_dir = (pack_dir / "rig25d") if export_pack else (work_dir / "rig25d_preview")
    rig_dir.mkdir(parents=True, exist_ok=True)

    bg_out = rig_dir / "front" / "background.webp"
    bg_out.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(bg_clean_rgb, mode="RGB").save(bg_out, format="WEBP", quality=82, method=6)

    def write_view_layers(vk: str) -> dict[str, Any]:
        vp = view_parts[vk]
        g = geoms[vk]
        vdir = rig_dir / vk
        vdir.mkdir(parents=True, exist_ok=True)
        out_layers: dict[str, Any] = {}

        def save_l(name: str, rgba_arr: np.ndarray, q: int = webp_quality) -> tuple[str, list[int]]:
            rel = f"{vk}/{name}.webp"
            b = _save_cropped_webp(rgba_arr, rig_dir / rel, quality=q)
            return rel, b

        if vk == "front":
            out_layers["background"] = {
                "src": "front/background.webp",
                "z": -10,
                "optional": True,
            }

        rel, b = save_l("back_hair", vp["back_hair"])
        out_layers["back_hair"] = {
            "src": rel,
            "bounds": b,
            "pivot": [g.landmarks["head_pivot"][0], 740],
            "parent": "head",
            "z": 10,
            "depth": -0.38,
            "mesh": [4, 4],
        }

        if vk == "front":
            body_rel, body_b = save_l("body", torso_parts["body"][0])
            out_layers["body"] = {
                "src": body_rel,
                "bounds": body_b,
                "pivot": torso_parts["body"][1],
                "parent": "root",
                "z": 20,
                "depth": -0.10,
                "mesh": [4, 4],
            }
            for side in ("l", "r"):
                u_rel, u_b = save_l(f"arm_upper_{side}", torso_parts[f"arm_upper_{side}"][0])
                out_layers[f"arm_upper_{side}"] = {
                    "src": u_rel,
                    "bounds": u_b,
                    "pivot": torso_parts[f"arm_upper_{side}"][1],
                    "parent": "body",
                    "z": 22,
                    "depth": -0.05,
                }
                f_rel, f_b = save_l(f"arm_forearm_{side}", torso_parts[f"arm_forearm_{side}"][0])
                out_layers[f"arm_forearm_{side}"] = {
                    "src": f_rel,
                    "bounds": f_b,
                    "pivot": torso_parts[f"arm_forearm_{side}"][1],
                    "parent": f"arm_upper_{side}",
                    "z": 24,
                    "depth": 0.05,
                }
                h_variants_arr = {
                    v: torso_parts[f"hand_{side}_{v}"][0] for v in ("relaxed", "open", "point")
                }
                union_a = np.maximum.reduce([arr[..., 3] for arr in h_variants_arr.values()])
                union_dummy = np.dstack([np.zeros((CANVAS_H, CANVAS_W, 3), dtype=np.uint8), union_a])
                _, hb = _tight_crop_rgba_array(union_dummy, pad=4)
                hx, hy, hw_b, hh_b = hb
                h_var_paths: dict[str, str] = {}
                for vname, harr in h_variants_arr.items():
                    hrel = f"front/hand_{side}_{vname}.webp"
                    Image.fromarray(harr[hy : hy + hh_b, hx : hx + hw_b], mode="RGBA").save(
                        rig_dir / hrel, format="WEBP", quality=88, method=6
                    )
                    h_var_paths[vname] = hrel
                out_layers[f"hand_{side}"] = {
                    "src": h_var_paths["relaxed"],
                    "variants": h_var_paths,
                    "bounds": hb,
                    "pivot": torso_parts[f"hand_{side}_relaxed"][1],
                    "parent": f"arm_forearm_{side}",
                    "z": 26,
                    "depth": 0.12,
                }

        neck_rel, neck_b = save_l("neck", vp["neck"])
        out_layers["neck"] = {
            "src": neck_rel,
            "bounds": neck_b,
            "pivot": list(g.landmarks["neck_base"]),
            "parent": "body",
            "z": 28,
            "depth": -0.08,
            "mesh": [3, 4],
        }

        if vk == "front":
            col_rel, col_b = save_l("collar", torso_parts["collar"][0])
            out_layers["collar"] = {
                "src": col_rel,
                "bounds": col_b,
                "pivot": torso_parts["collar"][1],
                "parent": "body",
                "z": 32,
                "depth": 0.06,
                "mesh": [4, 3],
            }
            br_rel, br_b = save_l("brooch", torso_parts["brooch"][0], q=90)
            out_layers["brooch"] = {
                "src": br_rel,
                "bounds": br_b,
                "pivot": torso_parts["brooch"][1],
                "parent": "collar",
                "z": 35,
                "depth": 0.10,
                "optional": True,
            }

        for side in ("l", "r"):
            erel, eb = save_l(f"ear_{side}", vp[f"ear_{side}"])
            out_layers[f"ear_{side}"] = {
                "src": erel,
                "bounds": eb,
                "pivot": list(g.landmarks[f"ear_{side}"]),
                "parent": "head",
                "z": 38,
                "depth": -0.18,
            }

        fb_rel, fb_b = save_l("face_base", vp["face_base"])
        out_layers["face_base"] = {
            "src": fb_rel,
            "bounds": fb_b,
            "pivot": [g.landmarks["head_pivot"][0], 845],
            "parent": "head",
            "z": 40,
            "depth": 0.0,
            "mesh": [6, 6],
        }

        for side in ("l", "r"):
            epiv = list(g.landmarks[f"eye_{side}"])
            sc_rel, sc_b = save_l(f"eye_sclera_{side}", vp[f"eye_sclera_{side}"], q=90)
            out_layers[f"eye_sclera_{side}"] = {
                "src": sc_rel,
                "bounds": sc_b,
                "pivot": epiv,
                "parent": "face_base",
                "z": 44,
                "depth": 0.12,
            }
            pu_rel, pu_b = save_l(f"pupil_{side}", vp[f"pupil_{side}"], q=92)
            out_layers[f"pupil_{side}"] = {
                "src": pu_rel,
                "bounds": pu_b,
                "pivot": epiv,
                "parent": f"eye_sclera_{side}",
                "z": 45,
                "depth": 0.14,
                "clipTo": f"eye_sclera_{side}",
            }
            lid_vars = {v: vp[f"eyelid_{side}_{v}"] for v in ("open", "half", "closed", "happy", "caring")}
            lid_union = np.maximum.reduce([arr[..., 3] for arr in lid_vars.values()])
            _, lb = _tight_crop_rgba_array(
                np.dstack([np.zeros((CANVAS_H, CANVAS_W, 3), dtype=np.uint8), lid_union]), pad=4
            )
            lx, ly_b, lw_b, lh_b = lb
            lid_paths: dict[str, str] = {}
            for vname, larr in lid_vars.items():
                lrel = f"{vk}/eyelid_{side}_{vname}.webp"
                Image.fromarray(larr[ly_b : ly_b + lh_b, lx : lx + lw_b], mode="RGBA").save(
                    rig_dir / lrel, format="WEBP", quality=90, method=6
                )
                lid_paths[vname] = lrel
            out_layers[f"eyelid_{side}"] = {
                "src": lid_paths["open"],
                "variants": lid_paths,
                "bounds": lb,
                "pivot": epiv,
                "parent": "face_base",
                "z": 46,
                "depth": 0.16,
            }

        n_rel, n_b = save_l("nose", vp["nose"], q=90)
        out_layers["nose"] = {
            "src": n_rel,
            "bounds": n_b,
            "pivot": list(g.landmarks["nose"]),
            "parent": "face_base",
            "z": 48,
            "depth": 0.24,
        }

        m_vars = {v: vp[f"mouth_{v}"] for v in ("closed", "aa", "ii", "uu", "ee", "oo")}
        m_union = np.maximum.reduce([arr[..., 3] for arr in m_vars.values()])
        _, mb = _tight_crop_rgba_array(
            np.dstack([np.zeros((CANVAS_H, CANVAS_W, 3), dtype=np.uint8), m_union]), pad=4
        )
        mx0, my0, mw_b, mh_b = mb
        m_paths: dict[str, str] = {}
        for vname, marr in m_vars.items():
            mrel = f"{vk}/mouth_{vname}.webp"
            Image.fromarray(marr[my0 : my0 + mh_b, mx0 : mx0 + mw_b], mode="RGBA").save(
                rig_dir / mrel, format="WEBP", quality=90, method=6
            )
            m_paths[vname] = mrel
        out_layers["mouth"] = {
            "src": m_paths["closed"],
            "variants": m_paths,
            "bounds": mb,
            "pivot": list(g.landmarks["mouth"]),
            "parent": "face_base",
            "z": 50,
            "depth": 0.20,
        }

        for side in ("l", "r"):
            b_rel, b_b = save_l(f"brow_{side}", vp[f"brow_{side}"], q=90)
            eg = g.eye_l if side == "l" else g.eye_r
            out_layers[f"brow_{side}"] = {
                "src": b_rel,
                "bounds": b_b,
                "pivot": [int(round(eg.brow_pivot[0])), int(round(eg.brow_pivot[1]))],
                "parent": "face_base",
                "z": 52,
                "depth": 0.18,
            }

        for part, depth_v, z_v, mesh_v, piv_x in (
            ("front_hair_l", 0.28, 60, [3, 4], int(g.bangs_part_x[0] - 80)),
            ("front_hair_r", 0.28, 60, [3, 4], int(g.bangs_part_x[1] + 80)),
            ("front_hair_c", 0.34, 64, [4, 4], int((g.bangs_part_x[0] + g.bangs_part_x[1]) * 0.5)),
        ):
            fh_rel, fh_b = save_l(part, vp[part])
            out_layers[part] = {
                "src": fh_rel,
                "bounds": fh_b,
                "pivot": [piv_x, 480],
                "parent": "head",
                "z": z_v,
                "depth": depth_v,
                "mesh": mesh_v,
            }

        return out_layers

    viewpoints_manifest = {
        vk: {
            "yaw_deg": geoms[vk].yaw_deg,
            "landmarks": geoms[vk].landmarks,
            "layers": write_view_layers(vk),
        }
        for vk in ("front", "left", "right")
    }

    puppet_manifest: dict[str, Any] = {
        "schema_version": 2,
        "character_id": "tutor-xuechuan",
        "name": "雪川",
        "archetype": "anime_25d",
        "canvas": {"width": CANVAS_W, "height": CANVAS_H},
        "rig_25d": {
            "viewpoints": viewpoints_manifest,
            "physics": {
                "gaze_lead_ms": 115,
                "head_follow_hz": 5.5,
                "shoulder_yaw_ratio": 0.28,
                "max_yaw_deg": 32,
                "max_pitch_deg": 15,
                "max_roll_deg": 10,
                "far_eye_foreshorten": 0.72,
                "parallax_px_per_30deg": 36,
                "view_blend_range_deg": [14, 20],
                "pupil_max_offset_px": [13, 8],
                "arm_reach_x": [0.15, 1.0],
                "arm_reach_y": [-0.55, 0.55],
            },
        },
        "layers": [],
        "motion": {
            "breathe_hz": 0.24,
            "breathe_amp": 0.010,
            "blink_interval_s": [2.8, 5.8],
            "squash_max": 0.025,
            "bounce_px": 6,
        },
        "actions": {},
        "stills": {
            "caring": "../stills/caring.webp",
            "cheerful": "../stills/cheerful.webp",
            "curious": "../stills/curious.webp",
            "focused": "../stills/focused.webp",
            "playful": "../stills/playful.webp",
            "praise": "../stills/praise.webp",
            "thinking": "../stills/thinking.webp",
        },
        "media": {
            "generator": "OpenAI Images 2.6 + Companion Space 2.5D Rig Pipeline (Apache-2.0)",
            "ai_generated": True,
            "license": "Apache-2.0 (allow_redistribution: true; zero MiniMax-derived assets)",
        },
    }

    puppet_json_path = rig_dir / "puppet.json"
    puppet_json_path.write_text(
        json.dumps(puppet_manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    print("[5/5] Exporting editable multi-layer PSD master & layer manifest...")
    psd_layers: list[PsdLayerInput] = []
    psd_layer_manifest: list[dict[str, Any]] = []

    def add_raster(group: str, name: str, arr: np.ndarray, visible: bool = True) -> None:
        cropped, b = _tight_crop_rgba_array(arr, pad=2)
        im = Image.fromarray(cropped, mode="RGBA")
        psd_layers.append(PsdLayerInput(name=name, image=im, offset=(b[0], b[1]), visible=visible))
        psd_layer_manifest.append({"group": group, "name": name, "bounds": b, "visible": visible})

    bg_rgba = np.dstack([bg_clean_rgb, np.full((CANVAS_H, CANVAS_W), 255, dtype=np.uint8)])
    psd_layers.append(PsdLayerInput("background", Image.fromarray(bg_rgba, "RGBA"), (0, 0), visible=True))
    psd_layer_manifest.append({"group": "root", "name": "background", "bounds": [0, 0, CANVAS_W, CANVAS_H], "visible": True})

    psd_layers.append(PsdLayerInput("</Layer group>", folder_kind="divider"))
    add_raster("torso_and_arms", "body", torso_parts["body"][0], True)
    add_raster("torso_and_arms", "arm_upper_l", torso_parts["arm_upper_l"][0], True)
    add_raster("torso_and_arms", "arm_forearm_l", torso_parts["arm_forearm_l"][0], True)
    add_raster("torso_and_arms", "hand_l_relaxed", torso_parts["hand_l_relaxed"][0], True)
    add_raster("torso_and_arms", "hand_l_open", torso_parts["hand_l_open"][0], False)
    add_raster("torso_and_arms", "hand_l_point", torso_parts["hand_l_point"][0], False)
    add_raster("torso_and_arms", "arm_upper_r", torso_parts["arm_upper_r"][0], True)
    add_raster("torso_and_arms", "arm_forearm_r", torso_parts["arm_forearm_r"][0], True)
    add_raster("torso_and_arms", "hand_r_relaxed", torso_parts["hand_r_relaxed"][0], True)
    add_raster("torso_and_arms", "hand_r_open", torso_parts["hand_r_open"][0], False)
    add_raster("torso_and_arms", "hand_r_point", torso_parts["hand_r_point"][0], False)
    add_raster("torso_and_arms", "collar", torso_parts["collar"][0], True)
    add_raster("torso_and_arms", "brooch", torso_parts["brooch"][0], True)
    psd_layers.append(PsdLayerInput("torso_and_arms", folder_kind="open_folder", visible=True))

    for vk, folder_name, folder_vis in (
        ("right", "right_plus30deg", False),
        ("left", "left_minus30deg", False),
        ("front", "front_0deg", True),
    ):
        vp = view_parts[vk]
        psd_layers.append(PsdLayerInput("</Layer group>", folder_kind="divider"))
        add_raster(folder_name, f"{vk}_back_hair", vp["back_hair"], folder_vis)
        add_raster(folder_name, f"{vk}_neck", vp["neck"], folder_vis)
        add_raster(folder_name, f"{vk}_ear_l", vp["ear_l"], folder_vis)
        add_raster(folder_name, f"{vk}_ear_r", vp["ear_r"], folder_vis)
        add_raster(folder_name, f"{vk}_face_base", vp["face_base"], folder_vis)
        for side in ("l", "r"):
            add_raster(folder_name, f"{vk}_eye_sclera_{side}", vp[f"eye_sclera_{side}"], folder_vis)
            add_raster(folder_name, f"{vk}_pupil_{side}", vp[f"pupil_{side}"], folder_vis)
            for vname in ("open", "half", "closed", "happy", "caring"):
                add_raster(
                    folder_name,
                    f"{vk}_eyelid_{side}_{vname}",
                    vp[f"eyelid_{side}_{vname}"],
                    folder_vis and (vname == "open"),
                )
        add_raster(folder_name, f"{vk}_nose", vp["nose"], folder_vis)
        for vname in ("closed", "aa", "ii", "uu", "ee", "oo"):
            add_raster(
                folder_name,
                f"{vk}_mouth_{vname}",
                vp[f"mouth_{vname}"],
                folder_vis and (vname == "closed"),
            )
        add_raster(folder_name, f"{vk}_brow_l", vp["brow_l"], folder_vis)
        add_raster(folder_name, f"{vk}_brow_r", vp["brow_r"], folder_vis)
        add_raster(folder_name, f"{vk}_front_hair_l", vp["front_hair_l"], folder_vis)
        add_raster(folder_name, f"{vk}_front_hair_r", vp["front_hair_r"], folder_vis)
        add_raster(folder_name, f"{vk}_front_hair_c", vp["front_hair_c"], folder_vis)
        psd_layers.append(
            PsdLayerInput(folder_name, folder_kind="open_folder" if folder_vis else "closed_folder", visible=folder_vis)
        )

    psd_path = work_dir / "xuechuan-25d-master.psd"
    write_psd(psd_path, CANVAS_W, CANVAS_H, psd_layers)

    master_manifest = {
        "character_id": "tutor-xuechuan",
        "name": "雪川",
        "psd_file": str(psd_path),
        "canvas": {"width": CANVAS_W, "height": CANVAS_H},
        "sources": {
            "front_master": str(src_front_path),
            "turnaround_sheet": str(sheet_views_path),
            "board_gesture_v1": str(kb1_path),
            "board_gesture_v2": str(kb2_path),
            "expr_cheerful": str(cheerful_path),
            "expr_caring": str(caring_path),
            "expr_thinking": str(thinking_path),
        },
        "license": "Apache-2.0 (OpenAI Images 2.6 + Companion Space 2.5D pipeline; ZERO MiniMax assets)",
        "layer_count": len(psd_layer_manifest),
        "layers": psd_layer_manifest,
        "viewpoints": {vk: geoms[vk].landmarks for vk in ("front", "left", "right")},
    }
    (work_dir / "xuechuan-25d-master-manifest.json").write_text(
        json.dumps(master_manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    total_rig_bytes = sum(f.stat().st_size for f in rig_dir.rglob("*") if f.is_file())
    file_count = sum(1 for f in rig_dir.rglob("*") if f.is_file())
    summary = {
        "rig_dir": str(rig_dir),
        "puppet_json": str(puppet_json_path),
        "psd_path": str(psd_path),
        "psd_bytes": psd_path.stat().st_size,
        "psd_layer_count": len(psd_layer_manifest),
        "rig_file_count": file_count,
        "rig_total_bytes": total_rig_bytes,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build 2.5D layered anime avatar rig & editable PSD master.")
    parser.add_argument("--character", default="tutor-xuechuan", choices=["tutor-xuechuan"])
    parser.add_argument("--repo-root", default=str(Path(__file__).resolve().parents[2]))
    parser.add_argument("--work-dir", required=True)
    parser.add_argument("--export-pack", action="store_true")
    parser.add_argument("--webp-quality", type=int, default=86)
    args = parser.parse_args(argv)

    build_xuechuan_rig25d(
        Path(args.repo_root),
        Path(args.work_dir),
        export_pack=args.export_pack,
        webp_quality=args.webp_quality,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
