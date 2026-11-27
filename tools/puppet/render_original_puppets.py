#!/usr/bin/env python3
"""Render 4 original Apache-2.0 layered RGBA WebP puppet characters into tools/puppet/staged/.

Characters rendered at crisp supersampled 1080x1920 resolution (< 2 MB per puppet pack):
  1. tutor-panda  (团团 — 毛绒熊猫, stitched smile, fluffy ears, cozy bamboo knit scarf)
  2. tutor-rabbit (绒绒 — 毛绒兔子, long expressive floppy ears, pastel apricot sweater)
  3. tutor-hero   (星盾侠 — 原创面罩英雄, angular cobalt-gold visor & hexagonal energy shield;
                   strictly zero Ultraman court-listed traits)
  4. tutor-robot  (滴答 — LED 表情脸小机器人, glossy ceramic teal/amber chassis & pixel-LED face)

Usage:
  python tools/puppet/render_original_puppets.py [--out tools/puppet/staged]
"""

from __future__ import annotations

import argparse
import json
import math
import shutil
from pathlib import Path
from typing import Callable

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter

W, H = 1080, 1920
SS = 2  # 2x supersampling for silky anti-aliased illustration curves
SW, SH = W * SS, H * SS


def _s(v: float) -> int:
    return int(round(v * SS))


def _pt(x: float, y: float) -> tuple[int, int]:
    return (_s(x), _s(y))


def _box(x0: float, y0: float, x1: float, y1: float) -> tuple[int, int, int, int]:
    return (_s(x0), _s(y0), _s(x1), _s(y1))


def new_layer() -> Image.Image:
    return Image.new("RGBA", (SW, SH), (0, 0, 0, 0))


def finalize_layer(hi: Image.Image) -> Image.Image:
    return hi.resize((W, H), Image.Resampling.LANCZOS)


def apply_3d_shading(
    layer: Image.Image,
    *,
    light_color: tuple[int, int, int] = (255, 250, 240),
    shadow_color: tuple[int, int, int] = (32, 26, 44),
    light_strength: float = 0.24,
    shadow_strength: float = 0.24,
    plush_grain: float = 0.0,
    seed: int = 1,
) -> Image.Image:
    """Applies soft directional studio volume shading + optional plush wool grain strictly inside alpha."""
    arr = np.asarray(layer, dtype=np.float32)
    alpha = arr[..., 3]
    mask = alpha > 4
    if not np.any(mask):
        return layer

    ys, xs = np.where(mask)
    y0, y1 = int(ys.min()), int(ys.max()) + 1
    x0, x1 = int(xs.min()), int(xs.max()) + 1
    sub = arr[y0:y1, x0:x1].copy()
    sub_a = sub[..., 3:4] / 255.0

    yy, xx = np.mgrid[0 : (y1 - y0), 0 : (x1 - x0)].astype(np.float32)
    nx = (xx / max(1.0, float(x1 - x0 - 1))) * 2.0 - 1.0
    ny = (yy / max(1.0, float(y1 - y0 - 1))) * 2.0 - 1.0

    # Key light from upper-left (-0.42, -0.52), ambient falloff toward lower-right
    dist_light = np.sqrt((nx + 0.36) ** 2 + (ny + 0.48) ** 2)
    hl = np.clip(1.0 - dist_light * 0.72, 0.0, 1.0) ** 1.85
    sh = np.clip((nx * 0.45 + ny * 0.72 + 0.32) * 0.82, 0.0, 1.0) ** 1.45
    # Subtle soft rim highlight along edges
    rad = np.sqrt(nx * nx + ny * ny)
    rim = np.clip((rad - 0.78) * 2.2, 0.0, 1.0) * np.clip(-ny * 0.5 + 0.5, 0.0, 1.0) * 0.14

    rgb = sub[..., :3]
    lc = np.array(light_color, dtype=np.float32)
    sc = np.array(shadow_color, dtype=np.float32)
    rgb = rgb * (1.0 - sh[..., None] * shadow_strength) + sc * (sh[..., None] * shadow_strength)
    rgb = rgb + (lc - rgb) * np.clip(hl[..., None] * light_strength + rim[..., None], 0.0, 0.48)

    if plush_grain > 0.0:
        rng = np.random.default_rng(seed)
        coarse_h = max(4, (y1 - y0) // 4)
        coarse_w = max(4, (x1 - x0) // 4)
        noise = rng.normal(0.0, plush_grain, size=(coarse_h, coarse_w, 1)).astype(np.float32)
        noise_img = Image.fromarray(np.clip(noise[..., 0] + 128.0, 0, 255).astype(np.uint8))
        noise_up = np.asarray(
            noise_img.resize((x1 - x0, y1 - y0), Image.Resampling.BILINEAR), dtype=np.float32
        ) - 128.0
        rgb = rgb + noise_up[..., None] * sub_a

    sub[..., :3] = np.clip(rgb, 0.0, 255.0)
    arr[y0:y1, x0:x1] = sub
    return Image.fromarray(arr.astype(np.uint8), mode="RGBA")


def add_soft_glow(layer: Image.Image, radius: int = 18, strength: float = 0.65) -> Image.Image:
    glow = layer.filter(ImageFilter.GaussianBlur(radius=_s(radius)))
    arr = np.asarray(glow, dtype=np.float32)
    arr[..., 3] = np.clip(arr[..., 3] * strength, 0, 255)
    soft = Image.fromarray(arr.astype(np.uint8), mode="RGBA")
    return Image.alpha_composite(soft, layer)


def draw_dashed_arc(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    rx: float,
    ry: float,
    start_deg: float,
    end_deg: float,
    *,
    dash_count: int,
    color: tuple[int, int, int, int],
    width: float = 3.0,
) -> None:
    span = end_deg - start_deg
    step = span / max(1, dash_count)
    for i in range(dash_count):
        a0 = math.radians(start_deg + i * step + step * 0.18)
        a1 = math.radians(start_deg + i * step + step * 0.72)
        p0 = _pt(cx + math.cos(a0) * rx, cy + math.sin(a0) * ry)
        p1 = _pt(cx + math.cos(a1) * rx, cy + math.sin(a1) * ry)
        draw.line([p0, p1], fill=color, width=_s(width))


def draw_soft_blush(layer: Image.Image, cx: float, cy: float, rx: float, ry: float, color: tuple[int, int, int, int]) -> None:
    temp = new_layer()
    d = ImageDraw.Draw(temp)
    d.ellipse(_box(cx - rx, cy - ry, cx + rx, cy + ry), fill=color)
    temp = temp.filter(ImageFilter.GaussianBlur(radius=_s(20)))
    layer.alpha_composite(temp)


def draw_thick_curve(
    draw: ImageDraw.ImageDraw,
    points: list[tuple[float, float]],
    color: tuple[int, int, int, int],
    width: float,
) -> None:
    pts = [_pt(x, y) for x, y in points]
    r = _s(width * 0.5)
    draw.line(pts, fill=color, width=_s(width), joint="curve")
    for px, py in (pts[0], pts[-1]):
        draw.ellipse((px - r, py - r, px + r, py + r), fill=color)


def quad_bezier(
    p0: tuple[float, float], p1: tuple[float, float], p2: tuple[float, float], steps: int = 24
) -> list[tuple[float, float]]:
    out = []
    for i in range(steps + 1):
        t = i / steps
        mt = 1.0 - t
        x = mt * mt * p0[0] + 2 * mt * t * p1[0] + t * t * p2[0]
        y = mt * mt * p0[1] + 2 * mt * t * p1[1] + t * t * p2[1]
        out.append((x, y))
    return out


def make_studio_backdrop(
    top_rgb: tuple[int, int, int],
    mid_rgb: tuple[int, int, int],
    bot_rgb: tuple[int, int, int],
    glow_rgb: tuple[int, int, int],
    bokeh_rgb: tuple[int, int, int],
    seed: int,
) -> Image.Image:
    """Renders a soft 1080x1920 warm-lit studio portrait backdrop with gentle bokeh."""
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    ty = yy / float(H - 1)
    top = np.array(top_rgb, dtype=np.float32)
    mid = np.array(mid_rgb, dtype=np.float32)
    bot = np.array(bot_rgb, dtype=np.float32)
    bg = np.where(
        ty[..., None] < 0.52,
        top + (mid - top) * (ty[..., None] / 0.52),
        mid + (bot - mid) * ((ty[..., None] - 0.52) / 0.48),
    )

    # Radial halo behind character head/shoulders
    dx = (xx - W * 0.5) / (W * 0.55)
    dy = (yy - H * 0.42) / (H * 0.36)
    halo = np.clip(1.0 - np.sqrt(dx * dx + dy * dy), 0.0, 1.0) ** 1.8
    bg = bg + (np.array(glow_rgb, dtype=np.float32) - bg) * (halo[..., None] * 0.55)

    # Subtle vignette
    vx = (xx - W * 0.5) / (W * 0.72)
    vy = (yy - H * 0.5) / (H * 0.72)
    vig = np.clip(np.sqrt(vx * vx + vy * vy) - 0.65, 0.0, 1.0)
    bg = bg * (1.0 - vig[..., None] * 0.22)

    img = Image.fromarray(np.clip(bg, 0, 255).astype(np.uint8), mode="RGB").convert("RGBA")
    bokeh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    bd = ImageDraw.Draw(bokeh)
    rng = np.random.default_rng(seed)
    for _ in range(16):
        bx = float(rng.uniform(60, W - 60))
        by = float(rng.uniform(100, H - 220))
        br = float(rng.uniform(28, 95))
        ba = int(rng.integers(18, 46))
        bd.ellipse((bx - br, by - br, bx + br, by + br), fill=(*bokeh_rgb, ba))
    bokeh = bokeh.filter(ImageFilter.GaussianBlur(radius=22))
    return Image.alpha_composite(img, bokeh)


# ============================================================================
# 1. TUTOR-PANDA (团团 — 毛绒熊猫)
# ============================================================================
def render_panda_layers() -> tuple[dict[str, Image.Image], Image.Image]:
    cream = (250, 246, 238, 255)
    cream_line = (92, 78, 70, 255)
    charcoal = (58, 52, 54, 255)
    charcoal_hi = (88, 80, 82, 255)
    scarf_main = (66, 146, 102, 255)
    scarf_dark = (42, 104, 70, 255)
    scarf_hi = (108, 186, 138, 255)
    gold_btn = (232, 186, 86, 255)

    # Body
    body = new_layer()
    d = ImageDraw.Draw(body)
    # Torso plump oval
    d.ellipse(_box(270, 1020, 810, 1740), fill=cream, outline=cream_line, width=_s(7))
    # Dark charcoal shoulder mantle
    d.pieslice(_box(264, 1016, 816, 1340), start=185, end=355, fill=charcoal, outline=cream_line, width=_s(6))
    # Soft belly inner patch + stitch line
    d.ellipse(_box(365, 1185, 715, 1620), fill=(254, 251, 246, 255))
    draw_dashed_arc(d, 540, 1405, 172, 214, 25, 155, dash_count=12, color=(196, 182, 168, 200), width=3.5)
    # Little tucked feet silhouettes near lower edge
    d.ellipse(_box(305, 1575, 485, 1755), fill=charcoal, outline=cream_line, width=_s(6))
    d.ellipse(_box(595, 1575, 775, 1755), fill=charcoal, outline=cream_line, width=_s(6))
    d.ellipse(_box(350, 1628, 440, 1712), fill=(224, 198, 186, 255))
    d.ellipse(_box(640, 1628, 730, 1712), fill=(224, 198, 186, 255))
    body = apply_3d_shading(body, plush_grain=5.5, seed=101)

    # Arms
    arm_l = new_layer()
    dl = ImageDraw.Draw(arm_l)
    dl.rounded_rectangle(_box(205, 1070, 385, 1430), radius=_s(90), fill=charcoal, outline=cream_line, width=_s(7))
    dl.ellipse(_box(252, 1320, 338, 1392), fill=(116, 104, 104, 165))
    arm_l = apply_3d_shading(arm_l, light_strength=0.18, plush_grain=4.5, seed=102)

    arm_r = new_layer()
    dr = ImageDraw.Draw(arm_r)
    dr.rounded_rectangle(_box(695, 1070, 875, 1430), radius=_s(90), fill=charcoal, outline=cream_line, width=_s(7))
    dr.ellipse(_box(742, 1320, 828, 1392), fill=(116, 104, 104, 165))
    arm_r = apply_3d_shading(arm_r, light_strength=0.18, plush_grain=4.5, seed=103)

    # Ears
    ear_l = new_layer()
    del_ = ImageDraw.Draw(ear_l)
    del_.ellipse(_box(255, 455, 455, 655), fill=charcoal, outline=cream_line, width=_s(7))
    del_.ellipse(_box(305, 505, 415, 615), fill=charcoal_hi)
    ear_l = apply_3d_shading(ear_l, light_strength=0.18, plush_grain=5.0, seed=104)

    ear_r = new_layer()
    der = ImageDraw.Draw(ear_r)
    der.ellipse(_box(625, 455, 825, 655), fill=charcoal, outline=cream_line, width=_s(7))
    der.ellipse(_box(665, 505, 775, 615), fill=charcoal_hi)
    ear_r = apply_3d_shading(ear_r, light_strength=0.18, plush_grain=5.0, seed=105)

    # Cozy Bamboo Knit Scarf (Accessory)
    acc = new_layer()
    da = ImageDraw.Draw(acc)
    # Scarf hanging tail on right side
    da.rounded_rectangle(_box(618, 1075, 738, 1365), radius=_s(32), fill=scarf_main, outline=scarf_dark, width=_s(6))
    for sy in range(1110, 1335, 28):
        da.line([_pt(632, sy), _pt(724, sy)], fill=scarf_hi, width=_s(4))
    # Fringe tassels
    for fx in range(632, 728, 22):
        da.line([_pt(fx, 1365), _pt(fx, 1408)], fill=scarf_dark, width=_s(7))
    # Neck wrap loop
    da.rounded_rectangle(_box(315, 998, 765, 1138), radius=_s(64), fill=scarf_main, outline=scarf_dark, width=_s(7))
    for rx in range(365, 725, 44):
        da.arc(_box(rx, 1004, rx + 36, 1132), start=250, end=110, fill=scarf_hi, width=_s(5))
    # Golden bamboo-leaf button
    da.ellipse(_box(636, 1034, 706, 1104), fill=gold_btn, outline=(146, 104, 34, 255), width=_s(5))
    da.polygon([_pt(654, 1082), _pt(674, 1052), _pt(692, 1058), _pt(670, 1088)], fill=(66, 146, 102, 255))
    acc = apply_3d_shading(acc, plush_grain=4.0, seed=106)

    # Head
    head = new_layer()
    dh = ImageDraw.Draw(head)
    dh.ellipse(_box(245, 515, 835, 1055), fill=cream, outline=cream_line, width=_s(7))
    # Subtle top plush head seam stitch
    draw_dashed_arc(dh, 540, 785, 282, 260, 232, 308, dash_count=7, color=(202, 190, 178, 175), width=3.2)
    # Iconic tilted teardrop panda eye patches (drawn softly on head)
    patch_l = new_layer()
    ImageDraw.Draw(patch_l).ellipse(_box(336, 682, 488, 864), fill=charcoal)
    patch_l = patch_l.rotate(16, center=_pt(412, 773), resample=Image.Resampling.BICUBIC)
    patch_r = new_layer()
    ImageDraw.Draw(patch_r).ellipse(_box(592, 682, 744, 864), fill=charcoal)
    patch_r = patch_r.rotate(-16, center=_pt(668, 773), resample=Image.Resampling.BICUBIC)
    head.alpha_composite(patch_l)
    head.alpha_composite(patch_r)
    # Rosy cheeks
    draw_soft_blush(head, 360, 875, 52, 30, (248, 166, 158, 150))
    draw_soft_blush(head, 720, 875, 52, 30, (248, 166, 158, 150))
    # Cute cocoa button nose
    dh = ImageDraw.Draw(head)
    dh.ellipse(_box(504, 816, 576, 864), fill=(68, 52, 48, 255))
    dh.ellipse(_box(522, 824, 548, 839), fill=(138, 118, 112, 180))
    head = apply_3d_shading(head, plush_grain=5.0, seed=107)

    # Eyes Open
    eyes_open = new_layer()
    deo = ImageDraw.Draw(eyes_open)
    for cx in (418, 662):
        deo.ellipse(_box(cx - 40, 728, cx + 40, 812), fill=(26, 22, 24, 255))
        deo.ellipse(_box(cx - 32, 736, cx + 32, 804), fill=(44, 34, 32, 255))
        deo.ellipse(_box(cx - 24, 744, cx + 24, 796), fill=(18, 16, 20, 255))
        # Dual crisp specular starlight catchlights
        deo.ellipse(_box(cx - 18, 742, cx + 2, 762), fill=(255, 255, 255, 255))
        deo.ellipse(_box(cx + 6, 774, cx + 18, 786), fill=(255, 246, 232, 220))

    # Eyes Closed
    eyes_closed = new_layer()
    dec = ImageDraw.Draw(eyes_closed)
    draw_thick_curve(dec, quad_bezier((378, 774), (418, 804), (458, 774)), (242, 234, 224, 255), 10)
    draw_thick_curve(dec, quad_bezier((622, 774), (662, 804), (702, 774)), (242, 234, 224, 255), 10)

    # Eyes Happy (crescents)
    eyes_happy = new_layer()
    deh = ImageDraw.Draw(eyes_happy)
    draw_thick_curve(deh, quad_bezier((376, 782), (418, 740), (460, 782)), (255, 248, 238, 255), 12)
    draw_thick_curve(deh, quad_bezier((620, 782), (662, 740), (704, 782)), (255, 248, 238, 255), 12)

    # Eyes Caring
    eyes_caring = new_layer()
    decr = ImageDraw.Draw(eyes_caring)
    for cx, tilt in ((418, -1), (662, 1)):
        decr.ellipse(_box(cx - 34, 738, cx + 34, 806), fill=(26, 22, 26, 255))
        decr.ellipse(_box(cx - 14, 748, cx + 4, 766), fill=(255, 252, 244, 245))
        draw_thick_curve(
            decr,
            quad_bezier((cx - 32, 720 - tilt * 8), (cx, 706), (cx + 32, 720 + tilt * 8)),
            (236, 228, 218, 230),
            7,
        )

    # Mouth Closed (cozy stitched W-smile)
    mouth_closed = new_layer()
    dmc = ImageDraw.Draw(mouth_closed)
    dmc.line([_pt(540, 862), _pt(540, 892)], fill=(76, 58, 52, 255), width=_s(7))
    draw_thick_curve(dmc, quad_bezier((486, 892), (514, 926), (540, 892)), (76, 58, 52, 255), 7.5)
    draw_thick_curve(dmc, quad_bezier((540, 892), (566, 926), (594, 892)), (76, 58, 52, 255), 7.5)

    # Mouth Open (cheerful rounded talking plush mouth)
    mouth_open = new_layer()
    dmo = ImageDraw.Draw(mouth_open)
    dmo.line([_pt(540, 862), _pt(540, 886)], fill=(76, 58, 52, 255), width=_s(7))
    dmo.ellipse(_box(496, 882, 584, 956), fill=(198, 92, 98, 255), outline=(76, 58, 52, 255), width=_s(7))
    dmo.ellipse(_box(516, 916, 564, 948), fill=(238, 138, 142, 255))

    backdrop = make_studio_backdrop(
        top_rgb=(234, 244, 236),
        mid_rgb=(212, 232, 219),
        bot_rgb=(184, 212, 195),
        glow_rgb=(252, 254, 246),
        bokeh_rgb=(136, 198, 152),
        seed=101,
    )
    layers = {
        "body": finalize_layer(body),
        "arm_l": finalize_layer(arm_l),
        "arm_r": finalize_layer(arm_r),
        "ear_l": finalize_layer(ear_l),
        "ear_r": finalize_layer(ear_r),
        "accessory": finalize_layer(acc),
        "head": finalize_layer(head),
        "eyes_open": finalize_layer(eyes_open),
        "eyes_closed": finalize_layer(eyes_closed),
        "eyes_happy": finalize_layer(eyes_happy),
        "eyes_caring": finalize_layer(eyes_caring),
        "mouth_closed": finalize_layer(mouth_closed),
        "mouth_open": finalize_layer(mouth_open),
    }
    return layers, backdrop


# ============================================================================
# 2. TUTOR-RABBIT (绒绒 — 毛绒兔子)
# ============================================================================
def render_rabbit_layers() -> tuple[dict[str, Image.Image], Image.Image]:
    fur = (252, 245, 236, 255)
    fur_line = (124, 96, 86, 255)
    pink_ear = (246, 192, 196, 255)
    sweater = (232, 142, 126, 255)
    sweater_dark = (176, 94, 82, 255)
    sweater_rib = (246, 174, 158, 255)
    collar = (255, 250, 240, 255)

    # Body (warm pastel apricot-coral ribbed knit sweater)
    body = new_layer()
    d = ImageDraw.Draw(body)
    d.ellipse(_box(285, 1035, 795, 1735), fill=sweater, outline=sweater_dark, width=_s(7))
    # Knit vertical ribs
    for rx in range(345, 750, 48):
        d.line([_pt(rx, 1095), _pt(rx, 1690)], fill=sweater_rib, width=_s(5))
    # Bottom ribbed hem
    d.rounded_rectangle(_box(315, 1585, 765, 1675), radius=_s(30), fill=sweater_dark)
    for rx in range(340, 745, 32):
        d.line([_pt(rx, 1595), _pt(rx, 1665)], fill=sweater_rib, width=_s(4))
    # Fluffy round bunny paws peeking underneath
    d.ellipse(_box(330, 1640, 470, 1760), fill=fur, outline=fur_line, width=_s(6))
    d.ellipse(_box(610, 1640, 750, 1760), fill=fur, outline=fur_line, width=_s(6))
    body = apply_3d_shading(body, plush_grain=5.0, seed=201)

    # Arms (sweater sleeves + soft vanilla bunny paws)
    arm_l = new_layer()
    dl = ImageDraw.Draw(arm_l)
    dl.rounded_rectangle(_box(225, 1095, 385, 1390), radius=_s(78), fill=sweater, outline=sweater_dark, width=_s(7))
    dl.rounded_rectangle(_box(232, 1315, 378, 1375), radius=_s(24), fill=collar, outline=sweater_dark, width=_s(5))
    dl.ellipse(_box(242, 1345, 368, 1455), fill=fur, outline=fur_line, width=_s(6))
    arm_l = apply_3d_shading(arm_l, plush_grain=4.5, seed=202)

    arm_r = new_layer()
    dr = ImageDraw.Draw(arm_r)
    dr.rounded_rectangle(_box(695, 1095, 855, 1390), radius=_s(78), fill=sweater, outline=sweater_dark, width=_s(7))
    dr.rounded_rectangle(_box(702, 1315, 848, 1375), radius=_s(24), fill=collar, outline=sweater_dark, width=_s(5))
    dr.ellipse(_box(712, 1345, 838, 1455), fill=fur, outline=fur_line, width=_s(6))
    arm_r = apply_3d_shading(arm_r, plush_grain=4.5, seed=203)

    # Long expressive floppy bunny ears
    ear_l = new_layer()
    del_ = ImageDraw.Draw(ear_l)
    del_.ellipse(_box(315, 195, 485, 650), fill=fur, outline=fur_line, width=_s(7))
    del_.ellipse(_box(352, 260, 448, 595), fill=pink_ear)
    ear_l = ear_l.rotate(14, center=_pt(430, 590), resample=Image.Resampling.BICUBIC)
    ear_l = apply_3d_shading(ear_l, plush_grain=5.0, seed=204)

    ear_r = new_layer()
    der = ImageDraw.Draw(ear_r)
    # Expressively tilted playful right bunny ear (clean single silhouette, no overlapping crease ring)
    der.ellipse(_box(595, 210, 765, 650), fill=fur, outline=fur_line, width=_s(7))
    der.ellipse(_box(632, 272, 728, 595), fill=pink_ear)
    ear_r = ear_r.rotate(-26, center=_pt(650, 590), resample=Image.Resampling.BICUBIC)
    ear_r = apply_3d_shading(ear_r, plush_grain=5.0, seed=205)

    # Peter Pan knit collar + clover brooch (Accessory)
    acc = new_layer()
    da = ImageDraw.Draw(acc)
    da.pieslice(_box(335, 960, 555, 1175), start=0, end=180, fill=collar, outline=sweater_dark, width=_s(6))
    da.pieslice(_box(525, 960, 745, 1175), start=0, end=180, fill=collar, outline=sweater_dark, width=_s(6))
    # Tiny golden-green clover pin at center collar
    for ox, oy in ((-14, 0), (14, 0), (0, -14)):
        da.ellipse(_box(540 + ox - 14, 1110 + oy - 14, 540 + ox + 14, 1110 + oy + 14), fill=(116, 178, 122, 255), outline=(66, 116, 74, 255), width=_s(4))
    da.ellipse(_box(530, 1100, 550, 1120), fill=(246, 206, 98, 255))
    acc = apply_3d_shading(acc, plush_grain=3.0, seed=206)

    # Head
    head = new_layer()
    dh = ImageDraw.Draw(head)
    dh.ellipse(_box(262, 540, 818, 1065), fill=fur, outline=fur_line, width=_s(7))
    # Cute tuft of forehead fluff
    dh.polygon([_pt(510, 548), _pt(540, 498), _pt(568, 548)], fill=fur)
    draw_thick_curve(dh, [(512, 545), (540, 502), (566, 545)], fur_line, 6.5)
    # Soft peach blush
    draw_soft_blush(head, 368, 868, 54, 30, (248, 162, 164, 155))
    draw_soft_blush(head, 712, 868, 54, 30, (248, 162, 164, 155))
    # Tiny embroidered pink triangle/heart nose
    dh = ImageDraw.Draw(head)
    dh.polygon([_pt(516, 822), _pt(564, 822), _pt(540, 854)], fill=(238, 136, 148, 255))
    dh.line([_pt(516, 822), _pt(564, 822), _pt(540, 854), _pt(516, 822)], fill=fur_line, width=_s(5))
    head = apply_3d_shading(head, plush_grain=5.0, seed=207)

    # Eyes Open (warm chestnut-amber glossy plush eyes)
    eyes_open = new_layer()
    deo = ImageDraw.Draw(eyes_open)
    for cx in (425, 655):
        deo.ellipse(_box(cx - 42, 740, cx + 42, 830), fill=(58, 36, 30, 255))
        deo.ellipse(_box(cx - 33, 750, cx + 33, 822), fill=(116, 68, 46, 255))
        deo.ellipse(_box(cx - 24, 758, cx + 24, 812), fill=(40, 24, 20, 255))
        deo.ellipse(_box(cx - 19, 754, cx + 3, 776), fill=(255, 255, 255, 255))
        deo.ellipse(_box(cx + 8, 790, cx + 20, 802), fill=(255, 246, 232, 230))
        # Soft curved upper eyelash accent
        draw_thick_curve(deo, quad_bezier((cx - 44, 762), (cx, 728), (cx + 44, 762)), (88, 56, 48, 255), 6.5)

    # Eyes Closed
    eyes_closed = new_layer()
    dec = ImageDraw.Draw(eyes_closed)
    draw_thick_curve(dec, quad_bezier((385, 786), (425, 816), (465, 786)), (96, 66, 58, 255), 9.5)
    draw_thick_curve(dec, quad_bezier((615, 786), (655, 816), (695, 786)), (96, 66, 58, 255), 9.5)

    # Eyes Happy
    eyes_happy = new_layer()
    deh = ImageDraw.Draw(eyes_happy)
    draw_thick_curve(deh, quad_bezier((382, 796), (425, 748), (468, 796)), (92, 62, 54, 255), 11)
    draw_thick_curve(deh, quad_bezier((612, 796), (655, 748), (698, 796)), (92, 62, 54, 255), 11)

    # Eyes Caring
    eyes_caring = new_layer()
    decr = ImageDraw.Draw(eyes_caring)
    for cx, tilt in ((425, -1), (655, 1)):
        decr.ellipse(_box(cx - 34, 754, cx + 34, 822), fill=(62, 38, 32, 255))
        decr.ellipse(_box(cx - 14, 764, cx + 4, 782), fill=(255, 254, 248, 245))
        draw_thick_curve(
            decr,
            quad_bezier((cx - 32, 734 - tilt * 8), (cx, 720), (cx + 32, 734 + tilt * 8)),
            (116, 82, 72, 255),
            6.5,
        )

    # Mouth Closed
    mouth_closed = new_layer()
    dmc = ImageDraw.Draw(mouth_closed)
    dmc.line([_pt(540, 854), _pt(540, 888)], fill=fur_line, width=_s(6.5))
    draw_thick_curve(dmc, quad_bezier((492, 886), (516, 916), (540, 888)), fur_line, 7)
    draw_thick_curve(dmc, quad_bezier((540, 888), (564, 916), (588, 886)), fur_line, 7)

    # Mouth Open
    mouth_open = new_layer()
    dmo = ImageDraw.Draw(mouth_open)
    dmo.line([_pt(540, 854), _pt(540, 880)], fill=fur_line, width=_s(6.5))
    dmo.ellipse(_box(504, 878, 576, 948), fill=(214, 102, 112, 255), outline=fur_line, width=_s(6.5))
    dmo.ellipse(_box(522, 912, 558, 942), fill=(246, 152, 158, 255))

    backdrop = make_studio_backdrop(
        top_rgb=(252, 242, 236),
        mid_rgb=(245, 224, 214),
        bot_rgb=(232, 202, 190),
        glow_rgb=(255, 250, 245),
        bokeh_rgb=(244, 176, 162),
        seed=202,
    )
    layers = {
        "body": finalize_layer(body),
        "arm_l": finalize_layer(arm_l),
        "arm_r": finalize_layer(arm_r),
        "ear_l": finalize_layer(ear_l),
        "ear_r": finalize_layer(ear_r),
        "accessory": finalize_layer(acc),
        "head": finalize_layer(head),
        "eyes_open": finalize_layer(eyes_open),
        "eyes_closed": finalize_layer(eyes_closed),
        "eyes_happy": finalize_layer(eyes_happy),
        "eyes_caring": finalize_layer(eyes_caring),
        "mouth_closed": finalize_layer(mouth_closed),
        "mouth_open": finalize_layer(mouth_open),
    }
    return layers, backdrop


# ============================================================================
# 3. TUTOR-HERO (星盾侠 — 原创面罩英雄)
# Strictly ZERO Ultraman court-listed traits:
#   - NO median head fin (smooth aerodynamic helmet dome + twin lateral gold ear comms wings)
#   - NO egg eyes (continuous angular hexagonal wrap-around cyan visor)
#   - NO round chest timer/light (clean matte navy tunic + diagonal gold shoulder sash)
#   - NO U-stripe chest plate (asymmetric sci-fi academy armor jacket + stepped pauldrons)
#   - NO silver+red palette (deep cobalt navy + starlight gold + electric cyan)
# ============================================================================
def _hex_points(cx: float, cy: float, r: float, angle_offset_deg: float = -30.0) -> list[tuple[int, int]]:
    pts = []
    for i in range(6):
        a = math.radians(i * 60.0 + angle_offset_deg)
        pts.append(_pt(cx + math.cos(a) * r, cy + math.sin(a) * r))
    return pts


def render_hero_layers() -> tuple[dict[str, Image.Image], Image.Image]:
    cobalt = (28, 52, 118, 255)
    cobalt_dark = (16, 30, 72, 255)
    slate = (42, 52, 76, 255)
    gold = (242, 194, 68, 255)
    gold_dark = (168, 122, 28, 255)
    cyan = (62, 224, 248, 255)
    cyan_soft = (146, 246, 255, 255)

    # Body: asymmetric cobalt sentinel jacket + diagonal gold sash + stepped pauldrons (NO chest light / NO U-stripes!)
    body = new_layer()
    d = ImageDraw.Draw(body)
    # Flowing asymmetric hero cape/scarf behind shoulders
    d.polygon(
        [_pt(240, 1085), _pt(840, 1085), _pt(895, 1745), _pt(195, 1745)],
        fill=(22, 38, 92, 255),
        outline=cobalt_dark,
        width=_s(6),
    )
    # Main armored torso (matte cobalt-navy + slate side panels)
    d.polygon(
        [
            _pt(305, 1075),
            _pt(775, 1075),
            _pt(745, 1730),
            _pt(335, 1730),
        ],
        fill=cobalt,
        outline=cobalt_dark,
        width=_s(7),
    )
    # Slate side rib panels (vertical, geometric, non-U)
    d.polygon([_pt(315, 1180), _pt(395, 1210), _pt(385, 1680), _pt(338, 1680)], fill=slate)
    d.polygon([_pt(765, 1180), _pt(685, 1210), _pt(695, 1680), _pt(742, 1680)], fill=slate)
    # High sci-fi collar
    d.polygon(
        [_pt(415, 1018), _pt(665, 1018), _pt(695, 1112), _pt(385, 1112)],
        fill=slate,
        outline=gold,
        width=_s(6),
    )
    # Asymmetric diagonal starlight-gold sash strap (NO round chest light!)
    d.polygon(
        [_pt(650, 1082), _pt(732, 1082), _pt(430, 1630), _pt(350, 1630)],
        fill=gold,
        outline=gold_dark,
        width=_s(5),
    )
    # Geometric stepped shoulder pauldrons
    d.polygon(
        [_pt(228, 1115), _pt(395, 1058), _pt(425, 1142), _pt(258, 1205)],
        fill=cobalt,
        outline=gold,
        width=_s(7),
    )
    d.polygon(
        [_pt(852, 1115), _pt(685, 1058), _pt(655, 1142), _pt(822, 1205)],
        fill=cobalt,
        outline=gold,
        width=_s(7),
    )
    # Utility belt
    d.rounded_rectangle(_box(336, 1595, 744, 1662), radius=_s(16), fill=slate, outline=gold, width=_s(6))
    d.polygon(_hex_points(540, 1628, 30, 0), fill=gold, outline=gold_dark, width=_s(4))
    body = apply_3d_shading(body, light_color=(210, 232, 255), shadow_color=(10, 18, 46), light_strength=0.28, shadow_strength=0.30)

    # Left arm carrying hexagonal translucent cyan-gold buckler shield
    arm_l = new_layer()
    dl = ImageDraw.Draw(arm_l)
    dl.rounded_rectangle(_box(212, 1130, 355, 1485), radius=_s(58), fill=cobalt, outline=cobalt_dark, width=_s(7))
    dl.rounded_rectangle(_box(218, 1340, 350, 1475), radius=_s(32), fill=slate, outline=gold, width=_s(6))
    arm_l = apply_3d_shading(arm_l, light_color=(210, 235, 255), shadow_color=(12, 20, 48))

    # Right armored gauntlet arm
    arm_r = new_layer()
    dr = ImageDraw.Draw(arm_r)
    dr.rounded_rectangle(_box(725, 1130, 868, 1485), radius=_s(58), fill=cobalt, outline=cobalt_dark, width=_s(7))
    dr.rounded_rectangle(_box(730, 1340, 862, 1475), radius=_s(32), fill=slate, outline=gold, width=_s(6))
    dr.line([_pt(746, 1385), _pt(846, 1385)], fill=cyan, width=_s(6))
    arm_r = apply_3d_shading(arm_r, light_color=(210, 235, 255), shadow_color=(12, 20, 48))

    # Lateral swept-back golden communication ear-wings (NO median crest!)
    ear_l = new_layer()
    del_ = ImageDraw.Draw(ear_l)
    del_.polygon(
        [_pt(315, 730), _pt(232, 608), _pt(276, 598), _pt(358, 704), _pt(346, 825), _pt(304, 804)],
        fill=gold,
        outline=gold_dark,
        width=_s(6),
    )
    del_.line([_pt(268, 628), _pt(324, 725)], fill=cyan, width=_s(5))
    ear_l = apply_3d_shading(ear_l, light_color=(255, 248, 210), shadow_color=(110, 74, 16))

    ear_r = new_layer()
    der = ImageDraw.Draw(ear_r)
    der.polygon(
        [_pt(765, 730), _pt(848, 608), _pt(804, 598), _pt(722, 704), _pt(734, 825), _pt(776, 804)],
        fill=gold,
        outline=gold_dark,
        width=_s(6),
    )
    der.line([_pt(812, 628), _pt(756, 725)], fill=cyan, width=_s(5))
    ear_r = apply_3d_shading(ear_r, light_color=(255, 248, 210), shadow_color=(110, 74, 16))

    # Hexagonal Energy Shield Accessory (mounted beside left forearm)
    acc = new_layer()
    da = ImageDraw.Draw(acc)
    da.polygon(_hex_points(275, 1350, 148, -30), fill=(42, 206, 242, 138), outline=cyan_soft, width=_s(9))
    da.polygon(_hex_points(275, 1350, 108, -30), fill=(76, 224, 252, 85), outline=gold, width=_s(6))
    da.polygon(_hex_points(275, 1350, 48, 0), fill=(255, 232, 134, 210), outline=gold_dark, width=_s(4))
    acc = add_soft_glow(acc, radius=14, strength=0.62)

    # Smooth faceted cobalt sentinel helmet (COMPLETELY SMOOTH CROWN — zero median ridge/fin!)
    head = new_layer()
    dh = ImageDraw.Draw(head)
    # Sleek rounded-faceted dome
    dh.ellipse(_box(300, 505, 780, 1015), fill=cobalt, outline=cobalt_dark, width=_s(7))
    # Subtle smooth geometric forehead brow plate (flat horizontal trapezoid, NOT a vertical fin)
    dh.polygon(
        [_pt(385, 585), _pt(695, 585), _pt(732, 676), _pt(348, 676)],
        fill=(38, 68, 146, 255),
        outline=gold,
        width=_s(5),
    )
    # Matte cheek armor & gold chin guard
    dh.polygon(
        [_pt(338, 818), _pt(438, 868), _pt(465, 995), _pt(368, 938)],
        fill=slate,
        outline=cobalt_dark,
        width=_s(5),
    )
    dh.polygon(
        [_pt(742, 818), _pt(642, 868), _pt(615, 995), _pt(712, 938)],
        fill=slate,
        outline=cobalt_dark,
        width=_s(5),
    )
    dh.polygon(
        [_pt(445, 932), _pt(635, 932), _pt(602, 1012), _pt(478, 1012)],
        fill=gold,
        outline=gold_dark,
        width=_s(6),
    )
    # Recessed dark visor housing socket (continuous angular wrap-around shape)
    visor_poly = [
        _pt(332, 704),
        _pt(465, 674),
        _pt(615, 674),
        _pt(748, 704),
        _pt(722, 824),
        _pt(612, 846),
        _pt(540, 818),
        _pt(468, 846),
        _pt(358, 824),
    ]
    dh.polygon(visor_poly, fill=(10, 22, 46, 255), outline=gold, width=_s(7))
    head = apply_3d_shading(head, light_color=(212, 236, 255), shadow_color=(10, 18, 44), light_strength=0.28)

    # Eyes Open: continuous angular hexagonal cyan tactical visor with geometric HUD light bars (ZERO egg eyes!)
    eyes_open = new_layer()
    deo = ImageDraw.Draw(eyes_open)
    inner_visor = [
        _pt(354, 718),
        _pt(468, 692),
        _pt(612, 692),
        _pt(726, 718),
        _pt(704, 808),
        _pt(606, 828),
        _pt(540, 802),
        _pt(474, 828),
        _pt(376, 808),
    ]
    deo.polygon(inner_visor, fill=(24, 152, 206, 235), outline=cyan_soft, width=_s(5))
    # Sharp geometric luminous HUD eye bars inside visor
    deo.polygon([_pt(386, 744), _pt(496, 736), _pt(486, 780), _pt(396, 782)], fill=(198, 252, 255, 255))
    deo.polygon([_pt(694, 744), _pt(584, 736), _pt(594, 780), _pt(684, 782)], fill=(198, 252, 255, 255))
    # Subtle glass specular streak across visor
    deo.polygon([_pt(390, 708), _pt(520, 702), _pt(485, 728), _pt(372, 734)], fill=(255, 255, 255, 110))
    eyes_open = add_soft_glow(eyes_open, radius=10, strength=0.58)

    # Eyes Closed: dimmed visor with sleek horizontal cyan scanline
    eyes_closed = new_layer()
    dec = ImageDraw.Draw(eyes_closed)
    dec.polygon(inner_visor, fill=(14, 72, 118, 210), outline=(74, 184, 216, 210), width=_s(4))
    dec.line([_pt(382, 762), _pt(502, 762)], fill=cyan_soft, width=_s(9))
    dec.line([_pt(578, 762), _pt(698, 762)], fill=cyan_soft, width=_s(9))
    eyes_closed = add_soft_glow(eyes_closed, radius=8, strength=0.5)

    # Eyes Happy: glowing upward chevrons inside visor
    eyes_happy = new_layer()
    deh = ImageDraw.Draw(eyes_happy)
    deh.polygon(inner_visor, fill=(26, 164, 214, 235), outline=gold, width=_s(5))
    draw_thick_curve(deh, [(390, 782), (442, 736), (494, 782)], (255, 246, 174, 255), 14)
    draw_thick_curve(deh, [(586, 782), (638, 736), (690, 782)], (255, 246, 174, 255), 14)
    eyes_happy = add_soft_glow(eyes_happy, radius=10, strength=0.62)

    # Eyes Caring: warm amber-cyan visor optics
    eyes_caring = new_layer()
    decr = ImageDraw.Draw(eyes_caring)
    decr.polygon(inner_visor, fill=(32, 138, 184, 225), outline=cyan_soft, width=_s(4))
    decr.rounded_rectangle(_box(394, 744, 492, 784), radius=_s(12), fill=(255, 228, 152, 245))
    decr.rounded_rectangle(_box(588, 744, 686, 784), radius=_s(12), fill=(255, 228, 152, 245))
    eyes_caring = add_soft_glow(eyes_caring, radius=9, strength=0.52)

    # Mouth Closed (sleek dark acoustic chin-grille faceplate with luminous resting vents)
    mouth_closed = new_layer()
    dmc = ImageDraw.Draw(mouth_closed)
    dmc.rounded_rectangle(_box(470, 868, 610, 926), radius=_s(16), fill=(18, 32, 64, 245), outline=gold_dark, width=_s(5))
    for vx in (494, 524, 554, 584):
        dmc.line([_pt(vx, 882), _pt(vx, 914)], fill=(96, 178, 224, 235), width=_s(8))

    # Mouth Open (illuminated cyan-gold voice equalizer bars on chin grille)
    mouth_open = new_layer()
    dmo = ImageDraw.Draw(mouth_open)
    for vx, bh in ((478, 16), (506, 28), (540, 38), (574, 28), (602, 16)):
        dmo.rounded_rectangle(
            _box(vx - 8, 898 - bh, vx + 8, 898 + bh),
            radius=_s(6),
            fill=cyan_soft if bh < 34 else gold,
        )
    mouth_open = add_soft_glow(mouth_open, radius=8, strength=0.68)

    backdrop = make_studio_backdrop(
        top_rgb=(20, 32, 68),
        mid_rgb=(28, 48, 98),
        bot_rgb=(16, 24, 52),
        glow_rgb=(66, 184, 232),
        bokeh_rgb=(242, 194, 68),
        seed=303,
    )
    layers = {
        "body": finalize_layer(body),
        "arm_l": finalize_layer(arm_l),
        "arm_r": finalize_layer(arm_r),
        "ear_l": finalize_layer(ear_l),
        "ear_r": finalize_layer(ear_r),
        "accessory": finalize_layer(acc),
        "head": finalize_layer(head),
        "eyes_open": finalize_layer(eyes_open),
        "eyes_closed": finalize_layer(eyes_closed),
        "eyes_happy": finalize_layer(eyes_happy),
        "eyes_caring": finalize_layer(eyes_caring),
        "mouth_closed": finalize_layer(mouth_closed),
        "mouth_open": finalize_layer(mouth_open),
    }
    return layers, backdrop


# ============================================================================
# 4. TUTOR-ROBOT (滴答 — LED 表情脸小机器人)
# ============================================================================
def _draw_pixel_matrix(
    draw: ImageDraw.ImageDraw,
    origin_x: float,
    origin_y: float,
    pattern: list[str],
    *,
    cell: float,
    gap: float,
    color: tuple[int, int, int, int],
) -> None:
    stride = cell + gap
    for r, row in enumerate(pattern):
        for c, ch in enumerate(row):
            if ch != "#":
                continue
            x0 = origin_x + c * stride
            y0 = origin_y + r * stride
            draw.rounded_rectangle(_box(x0, y0, x0 + cell, y0 + cell), radius=_s(cell * 0.28), fill=color)


def render_robot_layers() -> tuple[dict[str, Image.Image], Image.Image]:
    teal = (34, 158, 168, 255)
    teal_dark = (18, 96, 108, 255)
    pearl = (238, 245, 246, 255)
    amber = (244, 174, 54, 255)
    amber_dark = (168, 106, 22, 255)
    glass = (16, 26, 36, 255)
    led_cyan = (88, 246, 232, 255)
    led_amber = (255, 206, 86, 255)

    # Body: glossy rounded glacier-teal & pearl ceramic torso with slim rectangular status bar
    body = new_layer()
    d = ImageDraw.Draw(body)
    # Neck cylinder joint
    d.rounded_rectangle(_box(476, 1005, 604, 1110), radius=_s(24), fill=(62, 82, 92, 255), outline=teal_dark, width=_s(6))
    # Rounded pill ceramic torso
    d.rounded_rectangle(_box(305, 1085, 775, 1695), radius=_s(185), fill=pearl, outline=teal_dark, width=_s(7))
    # Teal shoulder yoke
    d.rounded_rectangle(_box(318, 1094, 762, 1280), radius=_s(135), fill=teal, outline=teal_dark, width=_s(6))
    # Recessed rectangular digital status badge (horizontal pill bar)
    d.rounded_rectangle(_box(418, 1345, 662, 1418), radius=_s(24), fill=glass, outline=teal_dark, width=_s(5))
    for i, col in enumerate((led_cyan, led_cyan, led_amber, led_cyan)):
        bx = 446 + i * 50
        d.rounded_rectangle(_box(bx, 1368, bx + 32, 1396), radius=_s(6), fill=col)
    # Warm amber lower bumper accent
    d.rounded_rectangle(_box(395, 1610, 685, 1665), radius=_s(26), fill=amber, outline=amber_dark, width=_s(5))
    body = apply_3d_shading(body, light_color=(244, 255, 255), shadow_color=(16, 42, 54), light_strength=0.30, shadow_strength=0.22)

    # Stubby glossy magnetic/ball-joint arms
    arm_l = new_layer()
    dl = ImageDraw.Draw(arm_l)
    dl.ellipse(_box(238, 1140, 344, 1246), fill=amber, outline=amber_dark, width=_s(6))
    dl.rounded_rectangle(_box(212, 1210, 348, 1475), radius=_s(68), fill=pearl, outline=teal_dark, width=_s(7))
    dl.rounded_rectangle(_box(224, 1335, 336, 1368), radius=_s(14), fill=teal)
    arm_l = apply_3d_shading(arm_l, light_color=(244, 255, 255), shadow_color=(18, 44, 56))

    arm_r = new_layer()
    dr = ImageDraw.Draw(arm_r)
    dr.ellipse(_box(736, 1140, 842, 1246), fill=amber, outline=amber_dark, width=_s(6))
    dr.rounded_rectangle(_box(732, 1210, 868, 1475), radius=_s(68), fill=pearl, outline=teal_dark, width=_s(7))
    dr.rounded_rectangle(_box(744, 1335, 856, 1368), radius=_s(14), fill=teal)
    arm_r = apply_3d_shading(arm_r, light_color=(244, 255, 255), shadow_color=(18, 44, 56))

    # Spring-mounted ear-speaker pods + glowing amber bobble antennae
    ear_l = new_layer()
    del_ = ImageDraw.Draw(ear_l)
    del_.rounded_rectangle(_box(245, 705, 336, 865), radius=_s(42), fill=teal, outline=teal_dark, width=_s(6))
    del_.ellipse(_box(264, 748, 316, 822), fill=amber, outline=amber_dark, width=_s(5))
    del_.line([_pt(290, 705), _pt(268, 535)], fill=teal_dark, width=_s(10))
    del_.ellipse(_box(238, 492, 298, 552), fill=amber, outline=amber_dark, width=_s(5))
    ear_l = apply_3d_shading(ear_l, light_color=(255, 252, 232), shadow_color=(20, 48, 56))

    ear_r = new_layer()
    der = ImageDraw.Draw(ear_r)
    der.rounded_rectangle(_box(744, 705, 835, 865), radius=_s(42), fill=teal, outline=teal_dark, width=_s(6))
    der.ellipse(_box(764, 748, 816, 822), fill=amber, outline=amber_dark, width=_s(5))
    der.line([_pt(790, 705), _pt(812, 535)], fill=teal_dark, width=_s(10))
    der.ellipse(_box(782, 492, 842, 552), fill=amber, outline=amber_dark, width=_s(5))
    ear_r = apply_3d_shading(ear_r, light_color=(255, 252, 232), shadow_color=(20, 48, 56))

    # Floating spark-clock orbit accessory
    acc = new_layer()
    da = ImageDraw.Draw(acc)
    da.ellipse(_box(682, 435, 774, 527), fill=(255, 224, 128, 220), outline=amber_dark, width=_s(5))
    da.ellipse(_box(698, 451, 758, 511), fill=(255, 248, 226, 255))
    da.line([_pt(728, 481), _pt(728, 462)], fill=teal_dark, width=_s(5))
    da.line([_pt(728, 481), _pt(746, 487)], fill=amber_dark, width=_s(5))
    acc = add_soft_glow(acc, radius=10, strength=0.55)

    # Head: rounded monitor ceramic shell + curved obsidian LED faceplate glass
    head = new_layer()
    dh = ImageDraw.Draw(head)
    dh.rounded_rectangle(_box(282, 530, 798, 1030), radius=_s(165), fill=pearl, outline=teal_dark, width=_s(8))
    # Top teal accent crown cap
    dh.rounded_rectangle(_box(360, 536, 720, 594), radius=_s(32), fill=teal, outline=teal_dark, width=_s(5))
    # Curved obsidian LED glass screen
    dh.rounded_rectangle(_box(334, 618, 746, 976), radius=_s(108), fill=glass, outline=teal, width=_s(7))
    # Subtle diagonal glossy glass sheen
    sheen = new_layer()
    ds = ImageDraw.Draw(sheen)
    ds.polygon([_pt(368, 646), _pt(540, 646), _pt(430, 792), _pt(354, 792)], fill=(255, 255, 255, 28))
    head.alpha_composite(sheen)
    head = apply_3d_shading(head, light_color=(244, 255, 255), shadow_color=(16, 42, 54), light_strength=0.28)

    # Pixel-LED Eyes Open
    eye_open_pat = [
        ".####.",
        "######",
        "##..##",
        "######",
        "######",
        ".####.",
    ]
    eyes_open = new_layer()
    deo = ImageDraw.Draw(eyes_open)
    _draw_pixel_matrix(deo, 386, 710, eye_open_pat, cell=14, gap=4, color=led_cyan)
    _draw_pixel_matrix(deo, 590, 710, eye_open_pat, cell=14, gap=4, color=led_cyan)
    eyes_open = add_soft_glow(eyes_open, radius=10, strength=0.68)

    # Pixel-LED Eyes Closed
    eye_closed_pat = [
        "......",
        "......",
        "######",
        "######",
        "......",
        "......",
    ]
    eyes_closed = new_layer()
    dec = ImageDraw.Draw(eyes_closed)
    _draw_pixel_matrix(dec, 386, 714, eye_closed_pat, cell=14, gap=4, color=led_cyan)
    _draw_pixel_matrix(dec, 590, 714, eye_closed_pat, cell=14, gap=4, color=led_cyan)
    eyes_closed = add_soft_glow(eyes_closed, radius=8, strength=0.6)

    # Pixel-LED Eyes Happy (^ ^)
    eye_happy_pat = [
        "..##..",
        ".####.",
        "##..##",
        "#....#",
        "......",
    ]
    eyes_happy = new_layer()
    deh = ImageDraw.Draw(eyes_happy)
    _draw_pixel_matrix(deh, 386, 718, eye_happy_pat, cell=14, gap=4, color=led_amber)
    _draw_pixel_matrix(deh, 590, 718, eye_happy_pat, cell=14, gap=4, color=led_amber)
    eyes_happy = add_soft_glow(eyes_happy, radius=10, strength=0.68)

    # Pixel-LED Eyes Caring
    eye_caring_pat = [
        ".####.",
        "######",
        "######",
        ".####.",
    ]
    eyes_caring = new_layer()
    decr = ImageDraw.Draw(eyes_caring)
    _draw_pixel_matrix(decr, 386, 728, eye_caring_pat, cell=14, gap=4, color=led_amber)
    _draw_pixel_matrix(decr, 590, 728, eye_caring_pat, cell=14, gap=4, color=led_amber)
    eyes_caring = add_soft_glow(eyes_caring, radius=9, strength=0.62)

    # Pixel-LED Mouth Closed (friendly dot smile)
    mouth_closed_pat = [
        "#......#",
        ".######.",
    ]
    mouth_closed = new_layer()
    dmc = ImageDraw.Draw(mouth_closed)
    _draw_pixel_matrix(dmc, 470, 868, mouth_closed_pat, cell=13, gap=4, color=led_cyan)
    mouth_closed = add_soft_glow(mouth_closed, radius=7, strength=0.6)

    # Pixel-LED Mouth Open (animated equalizer / open smile)
    mouth_open_pat = [
        "..#..#..",
        ".######.",
        "########",
        ".######.",
        "..####..",
    ]
    mouth_open = new_layer()
    dmo = ImageDraw.Draw(mouth_open)
    _draw_pixel_matrix(dmo, 470, 848, mouth_open_pat, cell=13, gap=4, color=led_amber)
    mouth_open = add_soft_glow(mouth_open, radius=9, strength=0.68)

    backdrop = make_studio_backdrop(
        top_rgb=(220, 240, 244),
        mid_rgb=(194, 224, 232),
        bot_rgb=(162, 200, 212),
        glow_rgb=(246, 254, 255),
        bokeh_rgb=(98, 206, 214),
        seed=404,
    )
    layers = {
        "body": finalize_layer(body),
        "arm_l": finalize_layer(arm_l),
        "arm_r": finalize_layer(arm_r),
        "ear_l": finalize_layer(ear_l),
        "ear_r": finalize_layer(ear_r),
        "accessory": finalize_layer(acc),
        "head": finalize_layer(head),
        "eyes_open": finalize_layer(eyes_open),
        "eyes_closed": finalize_layer(eyes_closed),
        "eyes_happy": finalize_layer(eyes_happy),
        "eyes_caring": finalize_layer(eyes_caring),
        "mouth_closed": finalize_layer(mouth_closed),
        "mouth_open": finalize_layer(mouth_open),
    }
    return layers, backdrop


# ============================================================================
# Composition, puppet.json & manifest.json emission
# ============================================================================
def _transform_layer(img: Image.Image, pivot: tuple[int, int], *, dx: float = 0, dy: float = 0, rot: float = 0) -> Image.Image:
    out = img
    if abs(rot) > 0.01:
        out = out.rotate(-rot, center=pivot, resample=Image.Resampling.BICUBIC)
    if abs(dx) > 0.01 or abs(dy) > 0.01:
        out = ImageChops.offset(out, int(round(dx)), int(round(dy)))
    return out


def compose_still(
    backdrop: Image.Image,
    layers: dict[str, Image.Image],
    layer_specs: list[dict[str, object]],
    *,
    eyes_key: str = "eyes_open",
    mouth_key: str = "mouth_closed",
    head_rot: float = 0.0,
    arm_r_rot: float = 0.0,
    arm_l_rot: float = 0.0,
    ear_perk: float = 0.0,
    eye_shift: tuple[float, float] = (0.0, 0.0),
) -> Image.Image:
    canvas = backdrop.copy()
    ordered = sorted(layer_specs, key=lambda item: int(item["z"]))  # type: ignore[arg-type]
    head_pivot = next((tuple(item["pivot"]) for item in ordered if item["id"] == "head"), (540, 960))

    for spec in ordered:
        lid = str(spec["id"])
        if lid.startswith("eyes_") and lid != eyes_key:
            continue
        if lid.startswith("mouth_") and lid != mouth_key:
            continue
        img = layers[lid]
        pivot = tuple(spec.get("pivot", (540, 960)))  # type: ignore[arg-type]
        rot = 0.0
        dx, dy = 0.0, 0.0
        if lid == "arm_r":
            rot = arm_r_rot
        elif lid == "arm_l":
            rot = arm_l_rot
        elif lid == "ear_l":
            rot = -ear_perk
        elif lid == "ear_r":
            rot = ear_perk
        elif lid == eyes_key:
            dx, dy = eye_shift
        if rot or dx or dy:
            img = _transform_layer(img, (int(pivot[0]), int(pivot[1])), dx=dx, dy=dy, rot=rot)
        if spec.get("parent") == "head" or lid == "head":
            if abs(head_rot) > 0.01:
                img = _transform_layer(img, (int(head_pivot[0]), int(head_pivot[1])), rot=head_rot)
        canvas.alpha_composite(img)
    return canvas.convert("RGB")


CHARACTER_BUILDERS: tuple[dict[str, object], ...] = (
    {
        "id": "tutor-panda",
        "slug": "panda",
        "name": "团团",
        "archetype": "plush",
        "render": render_panda_layers,
        "motion": {
            "breathe_hz": 0.23,
            "breathe_amp": 0.014,
            "blink_interval_s": [2.6, 5.8],
            "squash_max": 0.068,
            "bounce_px": 20,
        },
        "pivots": {
            "body": [540, 1500],
            "arm_l": [355, 1160],
            "arm_r": [725, 1160],
            "accessory": [540, 1080],
            "head": [540, 980],
            "ear_l": [365, 565],
            "ear_r": [715, 565],
            "eyes_open": [540, 770],
            "eyes_closed": [540, 770],
            "eyes_happy": [540, 770],
            "eyes_caring": [540, 770],
            "mouth_closed": [540, 895],
            "mouth_open": [540, 910],
        },
    },
    {
        "id": "tutor-rabbit",
        "slug": "rabbit",
        "name": "绒绒",
        "archetype": "plush",
        "render": render_rabbit_layers,
        "motion": {
            "breathe_hz": 0.27,
            "breathe_amp": 0.013,
            "blink_interval_s": [2.4, 5.4],
            "squash_max": 0.065,
            "bounce_px": 22,
        },
        "pivots": {
            "body": [540, 1500],
            "arm_l": [355, 1175],
            "arm_r": [725, 1175],
            "accessory": [540, 1090],
            "head": [540, 990],
            "ear_l": [430, 585],
            "ear_r": [650, 585],
            "eyes_open": [540, 785],
            "eyes_closed": [540, 785],
            "eyes_happy": [540, 785],
            "eyes_caring": [540, 785],
            "mouth_closed": [540, 895],
            "mouth_open": [540, 905],
        },
    },
    {
        "id": "tutor-hero",
        "slug": "hero",
        "name": "星盾侠",
        "archetype": "hero",
        "render": render_hero_layers,
        "motion": {
            "breathe_hz": 0.24,
            "breathe_amp": 0.011,
            "blink_interval_s": [3.0, 6.2],
            "squash_max": 0.052,
            "bounce_px": 16,
        },
        "pivots": {
            "body": [540, 1500],
            "arm_l": [330, 1165],
            "arm_r": [750, 1165],
            "accessory": [275, 1350],
            "head": [540, 965],
            "ear_l": [345, 745],
            "ear_r": [735, 745],
            "eyes_open": [540, 760],
            "eyes_closed": [540, 760],
            "eyes_happy": [540, 760],
            "eyes_caring": [540, 760],
            "mouth_closed": [540, 898],
            "mouth_open": [540, 898],
        },
    },
    {
        "id": "tutor-robot",
        "slug": "robot",
        "name": "滴答",
        "archetype": "robot",
        "render": render_robot_layers,
        "motion": {
            "breathe_hz": 0.28,
            "breathe_amp": 0.010,
            "blink_interval_s": [2.5, 5.6],
            "squash_max": 0.055,
            "bounce_px": 18,
        },
        "pivots": {
            "body": [540, 1500],
            "arm_l": [330, 1190],
            "arm_r": [750, 1190],
            "accessory": [728, 481],
            "head": [540, 985],
            "ear_l": [300, 765],
            "ear_r": [780, 765],
            "eyes_open": [540, 765],
            "eyes_closed": [540, 765],
            "eyes_happy": [540, 765],
            "eyes_caring": [540, 765],
            "mouth_closed": [540, 875],
            "mouth_open": [540, 885],
        },
    },
)


def build_layer_specs(pivots: dict[str, list[int]], archetype: str) -> list[dict[str, object]]:
    acc_parent = "arm_l" if archetype == "hero" else ("head" if archetype == "robot" else "body")
    return [
        {"id": "body", "src": "layers/body.webp", "pivot": pivots["body"], "z": 0, "role": "body"},
        {"id": "arm_l", "src": "layers/arm_l.webp", "pivot": pivots["arm_l"], "parent": "body", "z": 1, "role": "arm", "channels": ["swing"]},
        {"id": "arm_r", "src": "layers/arm_r.webp", "pivot": pivots["arm_r"], "parent": "body", "z": 1, "role": "arm", "channels": ["wave"]},
        {"id": "ear_l", "src": "layers/ear_l.webp", "pivot": pivots["ear_l"], "parent": "head", "z": 2, "role": "ear", "channels": ["swing"]},
        {"id": "ear_r", "src": "layers/ear_r.webp", "pivot": pivots["ear_r"], "parent": "head", "z": 2, "role": "ear", "channels": ["swing"]},
        {"id": "head", "src": "layers/head.webp", "pivot": pivots["head"], "parent": "body", "z": 3, "role": "head"},
        {"id": "accessory", "src": "layers/accessory.webp", "pivot": pivots["accessory"], "parent": acc_parent, "z": 4, "role": "accessory", "channels": ["swing"]},
        {"id": "eyes_open", "src": "layers/eyes_open.webp", "pivot": pivots["eyes_open"], "parent": "head", "z": 5, "role": "eyes_open", "channels": ["blink"]},
        {"id": "eyes_closed", "src": "layers/eyes_closed.webp", "pivot": pivots["eyes_closed"], "parent": "head", "z": 5, "visible": False, "role": "eyes_closed", "channels": ["blink"]},
        {"id": "eyes_happy", "src": "layers/eyes_happy.webp", "pivot": pivots["eyes_happy"], "parent": "head", "z": 5, "visible": False, "role": "eyes_mood", "moods": ["cheerful", "playful"]},
        {"id": "eyes_caring", "src": "layers/eyes_caring.webp", "pivot": pivots["eyes_caring"], "parent": "head", "z": 5, "visible": False, "role": "eyes_mood", "moods": ["warm", "concerned"]},
        {"id": "mouth_closed", "src": "layers/mouth_closed.webp", "pivot": pivots["mouth_closed"], "parent": "head", "z": 5, "role": "mouth_closed"},
        {"id": "mouth_open", "src": "layers/mouth_open.webp", "pivot": pivots["mouth_open"], "parent": "head", "z": 5, "optional": True, "role": "mouth_open", "channels": ["mouth"]},
    ]


def build_default_actions(archetype: str) -> dict[str, list[dict[str, object]]]:
    return {
        "celebrate": [
            {"t": 0.0, "layer": "root", "dy": 0, "scaleX": 1.0, "scaleY": 1.0},
            {"t": 0.25, "layer": "root", "dy": -52, "scaleX": 0.96, "scaleY": 1.05, "particles": "confetti"},
            {"t": 0.55, "layer": "root", "dy": -12, "scaleX": 1.04, "scaleY": 0.96},
            {"t": 0.8, "layer": "root", "dy": -36, "scaleX": 0.98, "scaleY": 1.03},
            {"t": 1.0, "layer": "root", "dy": 0, "scaleX": 1.0, "scaleY": 1.0},
        ],
        "comfort": [
            {"t": 0.0, "layer": "root", "scaleX": 1.0, "scaleY": 1.0},
            {"t": 0.5, "layer": "root", "dy": 12, "scaleX": 1.04, "scaleY": 1.04, "particles": "hearts"},
            {"t": 1.0, "layer": "root", "dy": 0, "scaleX": 1.0, "scaleY": 1.0},
        ],
        "curious": [
            {"t": 0.0, "layer": "head", "rotDeg": 0},
            {"t": 0.45, "layer": "head", "rotDeg": 9, "particles": "sparks"},
            {"t": 1.0, "layer": "head", "rotDeg": 0},
        ],
        "ack": [
            {"t": 0.0, "layer": "head", "dy": 0},
            {"t": 0.35, "layer": "head", "dy": 18, "rotDeg": 3},
            {"t": 0.7, "layer": "head", "dy": 12, "rotDeg": 2},
            {"t": 1.0, "layer": "head", "dy": 0, "rotDeg": 0},
        ],
        "hint": [
            {"t": 0.0, "layer": "arm_r", "rotDeg": 0, "dy": 0},
            {"t": 0.45, "layer": "arm_r", "rotDeg": -34, "dy": -20, "particles": "idea"},
            {"t": 1.0, "layer": "arm_r", "rotDeg": 0, "dy": 0},
        ],
        "greet": [
            {"t": 0.0, "layer": "arm_r", "rotDeg": 0},
            {"t": 0.3, "layer": "arm_r", "rotDeg": -42, "dy": -18, "particles": "sparks"},
            {"t": 0.55, "layer": "arm_r", "rotDeg": -22, "dy": -16},
            {"t": 0.8, "layer": "arm_r", "rotDeg": -44, "dy": -18},
            {"t": 1.0, "layer": "arm_r", "rotDeg": 0, "dy": 0},
        ],
        "farewell": [
            {"t": 0.0, "layer": "arm_r", "rotDeg": 0},
            {"t": 0.35, "layer": "arm_r", "rotDeg": -36, "dy": -14},
            {"t": 0.65, "layer": "arm_r", "rotDeg": -18, "dy": -12},
            {"t": 1.0, "layer": "arm_r", "rotDeg": 0, "dy": 0},
        ],
        "transform": [
            {"t": 0.0, "layer": "root", "dy": 0, "scaleX": 1.0, "scaleY": 1.0},
            {"t": 0.25, "layer": "root", "dy": 22, "scaleX": 1.05, "scaleY": 0.94},
            {"t": 0.6, "layer": "root", "dy": -48, "scaleX": 1.04, "scaleY": 1.06, "particles": "hex_pulse" if archetype == "hero" else "sparks"},
            {"t": 1.0, "layer": "root", "dy": 0, "scaleX": 1.0, "scaleY": 1.0},
        ],
        "sleepy": [
            {"t": 0.0, "layer": "head", "dy": 0, "rotDeg": 0},
            {"t": 0.5, "layer": "head", "dy": 20, "rotDeg": 9, "particles": "zzz"},
            {"t": 1.0, "layer": "head", "dy": 0, "rotDeg": 0},
        ],
    }


def render_all(out_root: Path) -> None:
    packs_root = out_root / "packs"
    portraits_root = out_root / "portraits"
    portraits_root.mkdir(parents=True, exist_ok=True)

    for entry in CHARACTER_BUILDERS:
        char_id = str(entry["id"])
        slug = str(entry["slug"])
        name = str(entry["name"])
        archetype = str(entry["archetype"])
        render_fn: Callable[[], tuple[dict[str, Image.Image], Image.Image]] = entry["render"]  # type: ignore[assignment]
        pivots: dict[str, list[int]] = entry["pivots"]  # type: ignore[assignment]
        motion: dict[str, object] = entry["motion"]  # type: ignore[assignment]

        pack_dir = packs_root / char_id
        layers_dir = pack_dir / "layers"
        stills_dir = pack_dir / "stills"
        layers_dir.mkdir(parents=True, exist_ok=True)
        stills_dir.mkdir(parents=True, exist_ok=True)

        rendered_layers, backdrop = render_fn()
        layer_specs = build_layer_specs(pivots, archetype)

        # Save RGBA WebP layers
        for lid, img in rendered_layers.items():
            img.save(layers_dir / f"{lid}.webp", format="WEBP", quality=86, method=6)

        # Compose anchor + 7 expression stills
        still_configs: dict[str, dict[str, object]] = {
            "cheerful": {"eyes_key": "eyes_happy", "mouth_key": "mouth_open", "head_rot": -2.5, "ear_perk": 6.0},
            "caring": {"eyes_key": "eyes_caring", "mouth_key": "mouth_closed", "head_rot": -5.0, "ear_perk": -5.0},
            "curious": {"eyes_key": "eyes_open", "mouth_key": "mouth_closed", "head_rot": 7.0, "ear_perk": 7.5},
            "focused": {"eyes_key": "eyes_open", "mouth_key": "mouth_closed", "head_rot": 0.0, "ear_perk": 4.0},
            "playful": {"eyes_key": "eyes_happy", "mouth_key": "mouth_closed", "head_rot": 5.5, "arm_r_rot": -22.0},
            "thinking": {"eyes_key": "eyes_open", "mouth_key": "mouth_closed", "head_rot": 6.5, "eye_shift": (-8.0, -10.0)},
            "praise": {"eyes_key": "eyes_happy", "mouth_key": "mouth_open", "head_rot": -3.5, "arm_r_rot": -30.0, "arm_l_rot": 22.0},
        }
        anchor_img = compose_still(backdrop, rendered_layers, layer_specs)
        anchor_img.save(pack_dir / "anchor.webp", format="WEBP", quality=84, method=6)
        anchor_img.save(portraits_root / f"{slug}.webp", format="WEBP", quality=84, method=6)

        stills_map: dict[str, str] = {}
        for slot, cfg in still_configs.items():
            still_img = compose_still(backdrop, rendered_layers, layer_specs, **cfg)  # type: ignore[arg-type]
            still_img.save(stills_dir / f"{slot}.webp", format="WEBP", quality=80, method=6)
            stills_map[slot] = f"stills/{slot}.webp"

        puppet_manifest = {
            "schema_version": 1,
            "character_id": char_id,
            "name": name,
            "archetype": archetype,
            "canvas": {"width": W, "height": H},
            "layers": layer_specs,
            "motion": motion,
            "actions": build_default_actions(archetype),
            "stills": stills_map,
            "moods": {
                "cheerful": {"showLayers": ["eyes_happy"], "hideLayers": ["eyes_open"]},
                "playful": {"showLayers": ["eyes_happy"], "hideLayers": ["eyes_open"]},
                "warm": {"showLayers": ["eyes_caring"], "hideLayers": ["eyes_open"]},
                "concerned": {"showLayers": ["eyes_caring"], "hideLayers": ["eyes_open"]},
            },
            "media": {
                "generator": "Companion Space Procedural Puppet Renderer (Pillow/NumPy)",
                "ai_generated": False,
                "license": "Apache-2.0",
            },
        }
        (pack_dir / "puppet.json").write_text(
            json.dumps(puppet_manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

        # Also emit TutorPack-compatible manifest.json so built-in discovery loads stills & license cleanly
        pack_manifest = {
            "schema_version": 1,
            "name": name,
            "aspect_ratio": "9:16",
            "crossfade_ms": 180,
            "canvas": {"width": W, "height": H, "fps": 60},
            "anchor": "anchor.webp",
            "clips": {},
            "stills": stills_map,
            "media": {
                "generator": "Companion Space Procedural Puppet Renderer (Pillow/NumPy)",
                "ai_generated": False,
                "image_generator": "Companion Space Procedural Puppet Renderer (Pillow/NumPy)",
                "video_generator": None,
            },
            "license": {
                "author": "Companion Space",
                "terms": "Apache-2.0",
                "license_url": None,
                "allow_redistribution": True,
            },
        }
        (pack_dir / "manifest.json").write_text(
            json.dumps(pack_manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

        total_bytes = sum(f.stat().st_size for f in pack_dir.rglob("*") if f.is_file())
        print(f"Rendered {char_id} ({name}) -> {pack_dir} ({total_bytes / 1024:.1f} KB)")


def install_staged_puppets(staged_root: Path, repo_root: Path) -> int:
    """Copy validated staged puppet packs/portraits into assets/avatars/ and sync LICENSES.md."""
    assets = repo_root / "assets" / "avatars"
    names = {"panda": "团团", "rabbit": "绒绒", "hero": "星盾侠", "robot": "滴答"}

    for slug in names:
        cid = f"tutor-{slug}"
        src_pack = staged_root / "packs" / cid
        dst_pack = assets / "packs" / cid
        if dst_pack.exists():
            shutil.rmtree(dst_pack)
        shutil.copytree(src_pack, dst_pack)
        shutil.copy2(staged_root / "portraits" / f"{slug}.webp", assets / "portraits" / f"{slug}.webp")

    lic_path = assets / "LICENSES.md"
    existing_lines = lic_path.read_text(encoding="utf-8").splitlines()
    header_lines: list[str] = []
    row_map: dict[str, str] = {}
    for line in existing_lines:
        if line.startswith("| `"):
            rel = line.split("`")[1]
            row_map[rel] = line
        elif not row_map:
            header_lines.append(line)

    gen = "Companion Space Procedural Puppet Renderer (Pillow/NumPy, non-AI)"
    lic_col = "Apache-2.0 (`allow_redistribution: true`; original procedural art)."

    for slug, zh in names.items():
        cid = f"tutor-{slug}"
        p_rel = f"portraits/{slug}.webp"
        row_map[p_rel] = (
            f"| `{p_rel}` | {gen} | Companion Space original puppet anchor portrait ({zh} / {cid}). | {lic_col} |"
        )
        pack_dir = assets / "packs" / cid
        for f in sorted(pack_dir.rglob("*.webp")):
            rel = f.relative_to(assets).as_posix()
            if rel.endswith("/anchor.webp"):
                desc = f"Companion Space original puppet anchor ({zh} / {cid})."
            elif "/layers/" in rel:
                desc = f"Companion Space RGBA puppet rig layer ({zh} / `{f.stem}`)."
            else:
                desc = f"Companion Space puppet expression still ({zh} / `{f.stem}`)."
            row_map[rel] = f"| `{rel}` | {gen} | {desc} | {lic_col} |"

    out_lines = header_lines + [row_map[k] for k in sorted(row_map.keys())]
    lic_path.write_text("\n".join(out_lines) + "\n", encoding="utf-8")
    print(f"Installed 4 puppet packs & portraits into {assets}; LICENSES.md rows: {len(row_map)}")
    return len(row_map)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Render 4 original Apache-2.0 layered puppet packs.")
    parser.add_argument("--out", default=str(Path(__file__).resolve().parent / "staged"), help="Output staging directory")
    parser.add_argument("--install", action="store_true", help="Also install staged packs into assets/avatars/ and sync LICENSES.md")
    parser.add_argument("--install-only", action="store_true", help="Skip rendering and only install staged packs into assets/avatars/")
    args = parser.parse_args(argv)
    out_dir = Path(args.out)
    if not args.install_only:
        render_all(out_dir)
    if args.install or args.install_only:
        install_staged_puppets(out_dir, Path(__file__).resolve().parents[2])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
