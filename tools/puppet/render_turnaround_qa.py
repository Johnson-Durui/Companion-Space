#!/usr/bin/env python3
"""Visual QA & Slow-Motion Turnaround Inspection renderer for Companion Space 2.5D rigs.

Reads a `rig25d/puppet.json` pack and renders:
  1. `original_vs_rig_3views.png`    — Original `anchor.webp` side-by-side with 2.5D Rig Front / Left -30° / Right +30°
  2. `exploded_layers_front.png`     — Every separated `front` RGBA layer on dark checkerboard
  3. `exploded_layers_sides.png`     — Separated `left` (-30°) and `right` (+30°) head/face/hair/eye/mouth layers
  4. `visemes_expressions_hands.png` — All 6 visemes (`closed/aa/ii/uu/ee/oo`) on front & +30°, all 5 eyelids, all 3 hand poses
  5. `slowmo_turnaround_strip.png`   — 7-angle slow-motion turnaround strip (-30°, -20°, -10°, 0°, +10°, +20°, +30°)
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PIL import Image, ImageDraw


def _checker(w: int, h: int, cell: int = 20) -> np.ndarray:
    yy, xx = np.mgrid[0:h, 0:w]
    c = (((xx // cell) + (yy // cell)) % 2 == 0)[..., None]
    return np.where(c, np.array([34, 62, 82], np.uint8), np.array([56, 88, 112], np.uint8))


_LAYER_CACHE: dict[tuple[str, str, int, int, tuple[int, ...] | None], np.ndarray] = {}


def _load_layer_on_canvas(rig_dir: Path, spec: dict[str, Any], variant: str | None, cw: int, ch: int) -> np.ndarray | None:
    rel = spec.get("variants", {}).get(variant) if variant else None
    rel = rel or spec.get("src")
    if not rel:
        return None
    bounds = spec.get("bounds")
    bkey = tuple(int(round(v)) for v in bounds) if (bounds and len(bounds) == 4) else None
    ckey = (str(rig_dir), rel, cw, ch, bkey)
    cached = _LAYER_CACHE.get(ckey)
    if cached is not None:
        return cached
    p = rig_dir / rel
    if not p.is_file():
        return None
    im = np.asarray(Image.open(p).convert("RGBA"), dtype=np.uint8)
    if bkey is not None:
        x, y, bw, bh = bkey
        canvas = np.zeros((ch, cw, 4), dtype=np.uint8)
        if im.shape[1] != bw or im.shape[0] != bh:
            im = cv2.resize(im, (bw, bh), interpolation=cv2.INTER_LANCZOS4)
        x0, y0 = max(0, x), max(0, y)
        x1, y1 = min(cw, x + bw), min(ch, y + bh)
        if x1 > x0 and y1 > y0:
            canvas[y0:y1, x0:x1] = im[(y0 - y) : (y1 - y), (x0 - x) : (x1 - x)]
        _LAYER_CACHE[ckey] = canvas
        return canvas
    if im.shape[1] != cw or im.shape[0] != ch:
        im = cv2.resize(im, (cw, ch), interpolation=cv2.INTER_LANCZOS4)
    _LAYER_CACHE[ckey] = im
    return im


def _alpha_over(dst: np.ndarray, src: np.ndarray, opacity: float = 1.0) -> np.ndarray:
    """Fast ROI-restricted Porter-Duff source-over compositing."""
    ys, xs = np.where(src[..., 3] > 0)
    if xs.size == 0:
        return dst
    y0, y1 = int(ys.min()), int(ys.max()) + 1
    x0, x1 = int(xs.min()), int(xs.max()) + 1
    s_roi = src[y0:y1, x0:x1]
    d_roi = dst[y0:y1, x0:x1]
    sa = (s_roi[..., 3:4].astype(np.float32) / 255.0) * max(0.0, min(1.0, opacity))
    da = d_roi[..., 3:4].astype(np.float32) / 255.0
    out_a = sa + da * (1.0 - sa)
    safe = np.where(out_a > 1e-5, out_a, 1.0)
    out_rgb = (
        s_roi[..., :3].astype(np.float32) * sa + d_roi[..., :3].astype(np.float32) * da * (1.0 - sa)
    ) / safe
    out_rgb = np.where(out_a > 1e-5, out_rgb, 0.0)
    dst[y0:y1, x0:x1, :3] = np.clip(out_rgb, 0, 255).astype(np.uint8)
    dst[y0:y1, x0:x1, 3:4] = np.clip(out_a * 255.0, 0, 255).astype(np.uint8)
    return dst


def _transform_rgba(
    rgba: np.ndarray,
    pivot: tuple[float, float],
    dx: float = 0.0,
    dy: float = 0.0,
    rot_deg: float = 0.0,
    scale_x: float = 1.0,
    scale_y: float = 1.0,
) -> np.ndarray:
    h, w = rgba.shape[:2]
    px, py = pivot
    rad = math.radians(rot_deg)
    ca, sa = math.cos(rad), math.sin(rad)
    # T(pivot + d) * R(rot) * S(sx, sy) * T(-pivot)
    a = ca * scale_x
    b = -sa * scale_y
    c = sa * scale_x
    d = ca * scale_y
    tx = (px + dx) - (a * px + b * py)
    ty = (py + dy) - (c * px + d * py)
    mat = np.array([[a, b, tx], [c, d, ty]], dtype=np.float32)
    return cv2.warpAffine(
        rgba,
        mat,
        (w, h),
        flags=cv2.INTER_LANCZOS4,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=(0, 0, 0, 0),
    )


def composite_rig_pose(
    rig_dir: Path,
    manifest: dict[str, Any],
    *,
    view: str = "front",
    yaw_deg: float = 0.0,
    viseme: str = "closed",
    eyelid: str = "open",
    gaze_px: tuple[float, float] = (0.0, 0.0),
    hand_r_variant: str = "relaxed",
    arm_r_angles: tuple[float, float, float] = (0.0, 0.0, 0.0),
) -> np.ndarray:
    """Composite a 2.5D rig pose matching `rig-25d-engine.ts` layering, sclera-clipping, and arm hierarchy."""
    cw = int(manifest["canvas"]["width"])
    ch = int(manifest["canvas"]["height"])
    vps = manifest["rig_25d"]["viewpoints"]
    front_vp = vps["front"]

    # Determine active view & optional smooth blend between front and side
    side_key = "right" if yaw_deg >= 0 else "left"
    side_vp = vps.get(side_key, front_vp)
    abs_yaw = abs(yaw_deg)
    if view in ("front", "left", "right") and abs_yaw == 0.0:
        active_vp = vps[view]
        use_yaw = float(active_vp.get("yaw_deg", 0.0))
        side_blend = 1.0 if view != "front" else 0.0
        side_key = view if view != "front" else "right"
        side_vp = vps.get(side_key, front_vp)
    else:
        use_yaw = yaw_deg
        blend_range = manifest["rig_25d"].get("view_blend_range_deg", [14.0, 20.0])
        b0, b1 = float(blend_range[0]), float(blend_range[1])
        t_b = max(0.0, min(1.0, (abs_yaw - b0) / max(1e-3, b1 - b0)))
        side_blend = t_b * t_b * (3.0 - 2.0 * t_b)
        active_vp = side_vp if side_blend >= 0.5 else front_vp

    front_lm = front_vp["landmarks"]
    side_lm = side_vp["landmarks"]
    turn_t = max(0.0, min(1.0, abs(math.sin(math.radians(use_yaw))) / math.sin(math.radians(30.0))))

    def interp_lm(k: str) -> tuple[float, float]:
        a = front_lm[k]
        b = side_lm[k]
        return (a[0] + (b[0] - a[0]) * turn_t, a[1] + (b[1] - a[1]) * turn_t)

    canvas = np.zeros((ch, cw, 4), dtype=np.uint8)

    def get_layer(vp_dict: dict[str, Any], lid: str, variant: str | None = None) -> tuple[np.ndarray | None, dict[str, Any] | None]:
        sp = vp_dict["layers"].get(lid) or front_vp["layers"].get(lid)
        if not sp:
            return None, None
        arr = _load_layer_on_canvas(rig_dir, sp, variant, cw, ch)
        return arr, sp

    # Background
    bg, _ = get_layer(front_vp, "background")
    if bg is not None:
        canvas = _alpha_over(canvas, bg)

    # Dynamic Z list
    far_ear_l = use_yaw < -10.0
    far_ear_r = use_yaw > 10.0
    draw_order = [
        ("back_hair", 10),
        ("body", 20),
        ("arm_upper_l", 22),
        ("arm_forearm_l", 24),
        ("hand_l", 26),
        ("arm_upper_r", 22),
        ("arm_forearm_r", 24),
        ("hand_r", 26),
        ("neck", 28),
        ("collar", 32),
        ("brooch", 35),
        ("ear_l", 34 if far_ear_l else 38),
        ("ear_r", 34 if far_ear_r else 38),
        ("face_base", 40),
        ("eye_l", 45),
        ("eye_r", 45),
        ("nose", 48),
        ("mouth", 50),
        ("brow_l", 52),
        ("brow_r", 52),
        ("front_hair_l", 60),
        ("front_hair_r", 60),
        ("front_hair_c", 64),
    ]
    draw_order.sort(key=lambda item: item[1])

    shoulder_dx = (use_yaw / 30.0) * 10.0
    for lid, _z in draw_order:
        if lid in ("body", "collar", "brooch"):
            arr, sp = get_layer(front_vp, lid)
            if arr is not None:
                piv = tuple(sp.get("pivot", [cw * 0.5, ch * 0.6]))
                arr = _transform_rgba(arr, piv, dx=shoulder_dx)
                canvas = _alpha_over(canvas, arr)
            continue

        if lid in ("arm_upper_l", "arm_forearm_l", "hand_l"):
            var = "relaxed" if lid == "hand_l" else None
            arr, sp = get_layer(front_vp, lid, var)
            if arr is not None:
                piv = tuple(sp.get("pivot", [cw * 0.5, ch * 0.6]))
                arr = _transform_rgba(arr, piv, dx=shoulder_dx)
                canvas = _alpha_over(canvas, arr)
            continue

        if lid in ("arm_upper_r", "arm_forearm_r", "hand_r"):
            var = hand_r_variant if lid == "hand_r" else None
            arr, sp = get_layer(front_vp, lid, var)
            if arr is not None:
                u_piv = tuple(front_vp["layers"]["arm_upper_r"]["pivot"])
                f_piv = tuple(front_vp["layers"]["arm_forearm_r"]["pivot"])
                h_piv = tuple(front_vp["layers"]["hand_r"]["pivot"])
                u_deg, f_deg, h_deg = arm_r_angles
                if lid == "hand_r" and abs(h_deg) > 0.01:
                    arr = _transform_rgba(arr, h_piv, rot_deg=h_deg)
                if lid in ("arm_forearm_r", "hand_r") and abs(f_deg) > 0.01:
                    arr = _transform_rgba(arr, f_piv, rot_deg=f_deg)
                arr = _transform_rgba(arr, u_piv, dx=shoulder_dx, rot_deg=u_deg)
                canvas = _alpha_over(canvas, arr)
            continue

        if lid in ("eye_l", "eye_r"):
            side = "l" if lid == "eye_l" else "r"
            ref_lm = active_vp["landmarks"][f"eye_{side}"]
            tgt_lm = interp_lm(f"eye_{side}")
            dx_e = tgt_lm[0] - ref_lm[0]
            dy_e = tgt_lm[1] - ref_lm[1]
            # Foreshorten far eye slightly when on front view before switching to side view
            is_far = (side == "r" and use_yaw > 0) or (side == "l" and use_yaw < 0)
            sx_e = (1.0 - 0.28 * turn_t) if (active_vp is front_vp and is_far) else 1.0

            if eyelid not in ("closed", "happy"):
                sclera, _ = get_layer(active_vp, f"eye_sclera_{side}")
                pupil, _ = get_layer(active_vp, f"pupil_{side}")
                if sclera is not None and pupil is not None:
                    p_shifted = _transform_rgba(pupil, tuple(ref_lm), dx=gaze_px[0], dy=gaze_px[1])
                    # Source-atop clip pupil strictly inside sclera alpha!
                    comp_eye = sclera.copy()
                    sa_m = sclera[..., 3:4].astype(np.float32) / 255.0
                    pa_m = p_shifted[..., 3:4].astype(np.float32) / 255.0
                    eff_a = pa_m * sa_m
                    comp_eye[..., :3] = np.clip(
                        p_shifted[..., :3].astype(np.float32) * eff_a
                        + sclera[..., :3].astype(np.float32) * (1.0 - eff_a),
                        0,
                        255,
                    ).astype(np.uint8)
                    comp_eye = _transform_rgba(comp_eye, tuple(ref_lm), dx=dx_e, dy=dy_e, scale_x=sx_e)
                    canvas = _alpha_over(canvas, comp_eye)

            lid_arr, _ = get_layer(active_vp, f"eyelid_{side}", eyelid)
            if lid_arr is not None:
                lid_arr = _transform_rgba(lid_arr, tuple(ref_lm), dx=dx_e, dy=dy_e, scale_x=sx_e)
                canvas = _alpha_over(canvas, lid_arr)
            continue

        if lid == "mouth":
            arr, _ = get_layer(active_vp, "mouth", viseme)
            if arr is not None:
                ref_m = active_vp["landmarks"]["mouth"]
                tgt_m = interp_lm("mouth")
                sx_m = math.cos(math.radians(use_yaw * 0.75)) if active_vp is front_vp else 1.0
                arr = _transform_rgba(arr, tuple(ref_m), dx=tgt_m[0] - ref_m[0], dy=tgt_m[1] - ref_m[1], scale_x=sx_m)
                canvas = _alpha_over(canvas, arr)
            continue

        if lid in ("nose", "brow_l", "brow_r", "ear_l", "ear_r"):
            arr, _ = get_layer(active_vp, lid)
            if arr is not None:
                lm_k = lid if lid in ("nose", "ear_l", "ear_r") else ("eye_l" if lid == "brow_l" else "eye_r")
                ref_p = active_vp["landmarks"][lm_k]
                tgt_p = interp_lm(lm_k)
                op = 0.25 if ((lid == "ear_l" and far_ear_l) or (lid == "ear_r" and far_ear_r)) else 1.0
                arr = _transform_rgba(arr, tuple(ref_p), dx=tgt_p[0] - ref_p[0], dy=tgt_p[1] - ref_p[1])
                canvas = _alpha_over(canvas, arr, opacity=op)
            continue

        # Blended structural layers: back_hair, neck, face_base, front_hair_*
        f_arr, _ = get_layer(front_vp, lid)
        s_arr, _ = get_layer(side_vp, lid)
        if f_arr is not None and side_blend < 0.99:
            ref_n = front_lm["nose"]
            tgt_n = interp_lm("nose")
            shift_f = (tgt_n[0] - ref_n[0]) * (0.18 if lid == "neck" else 0.55)
            f_w = _transform_rgba(f_arr, tuple(front_lm["head_pivot"]), dx=shift_f)
            canvas = _alpha_over(canvas, f_w, opacity=1.0 - side_blend)
        if s_arr is not None and side_blend > 0.01:
            ref_n = side_lm["nose"]
            tgt_n = interp_lm("nose")
            shift_s = (tgt_n[0] - ref_n[0]) * (0.18 if lid == "neck" else 0.55)
            s_w = _transform_rgba(s_arr, tuple(side_lm["head_pivot"]), dx=shift_s)
            canvas = _alpha_over(canvas, s_w, opacity=side_blend)

    return canvas


def generate_all_qa_sheets(rig_dir: Path, anchor_path: Path, out_dir: Path) -> dict[str, str]:
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest = json.loads((rig_dir / "puppet.json").read_text(encoding="utf-8-sig"))
    cw, ch = int(manifest["canvas"]["width"]), int(manifest["canvas"]["height"])

    # 1. Original anchor.webp vs 2.5D Rig Front / Left -30° / Right +30°
    anchor_im = Image.open(anchor_path).convert("RGB").resize((540, 960), Image.Resampling.LANCZOS)
    rig_front = Image.fromarray(composite_rig_pose(rig_dir, manifest, view="front")[..., :3]).resize((540, 960), Image.Resampling.LANCZOS)
    rig_left = Image.fromarray(composite_rig_pose(rig_dir, manifest, view="left")[..., :3]).resize((540, 960), Image.Resampling.LANCZOS)
    rig_right = Image.fromarray(composite_rig_pose(rig_dir, manifest, view="right")[..., :3]).resize((540, 960), Image.Resampling.LANCZOS)

    comp_3 = Image.new("RGB", (540 * 4, 960))
    for i, (im, label) in enumerate(
        [
            (anchor_im, "ORIGINAL anchor.webp"),
            (rig_front, "2.5D RIG FRONT (0 deg)"),
            (rig_left, "2.5D RIG LEFT (-30 deg)"),
            (rig_right, "2.5D RIG RIGHT (+30 deg)"),
        ]
    ):
        panel = im.copy()
        d = ImageDraw.Draw(panel)
        d.rectangle((10, 10, 320, 44), fill=(22, 34, 62))
        d.text((20, 20), label, fill=(240, 248, 255))
        comp_3.paste(panel, (i * 540, 0))
    p_orig_vs_rig = out_dir / "original_vs_rig_3views.png"
    comp_3.save(p_orig_vs_rig)

    # 2. Exploded Front Layers on Dark Checkerboard
    front_layers_spec = manifest["rig_25d"]["viewpoints"]["front"]["layers"]
    front_order = [
        "background", "back_hair", "body", "collar", "brooch", "neck",
        "ear_l", "ear_r", "face_base", "eye_sclera_l", "pupil_l", "eyelid_l",
        "eye_sclera_r", "pupil_r", "eyelid_r", "nose", "mouth", "brow_l",
        "brow_r", "front_hair_l", "front_hair_c", "front_hair_r",
        "arm_upper_l", "arm_forearm_l", "hand_l", "arm_upper_r", "arm_forearm_r", "hand_r",
    ]
    cell_w, cell_h = 270, 400
    cols = 7
    rows = math.ceil(len(front_order) / cols)
    exploded = Image.new("RGB", (cols * cell_w, rows * cell_h), (24, 34, 46))
    chk_cell = _checker(cell_w, cell_h, 16)
    for idx, lid in enumerate(front_order):
        sp = front_layers_spec.get(lid)
        if not sp:
            continue
        arr = _load_layer_on_canvas(rig_dir, sp, None, cw, ch)
        if arr is None:
            continue
        # Crop tightly around content (or show full for background/body) with 24px context
        ys, xs = np.where(arr[..., 3] > 5)
        if xs.size > 0 and lid not in ("background",):
            x0, y0 = max(0, int(xs.min()) - 20), max(0, int(ys.min()) - 20)
            x1, y1 = min(cw, int(xs.max()) + 20), min(ch, int(ys.max()) + 20)
            sub = arr[y0:y1, x0:x1]
        else:
            sub = arr
        sh, sw = sub.shape[:2]
        sc = min((cell_w - 16) / max(1, sw), (cell_h - 40) / max(1, sh))
        nw, nh = max(1, int(sw * sc)), max(1, int(sh * sc))
        res = cv2.resize(sub, (nw, nh), interpolation=cv2.INTER_AREA if sc < 1 else cv2.INTER_LANCZOS4)
        tile = chk_cell.copy()
        ox, oy = (cell_w - nw) // 2, 32 + (cell_h - 36 - nh) // 2
        a = res[..., 3:4].astype(np.float32) / 255.0
        tile[oy : oy + nh, ox : ox + nw] = (
            res[..., :3].astype(np.float32) * a + tile[oy : oy + nh, ox : ox + nw].astype(np.float32) * (1.0 - a)
        ).clip(0, 255).astype(np.uint8)
        t_im = Image.fromarray(tile)
        td = ImageDraw.Draw(t_im)
        td.rectangle((0, 0, cell_w, 28), fill=(18, 28, 44))
        td.text((8, 7), f"{lid} (z={sp.get('z')})", fill=(235, 245, 255))
        exploded.paste(t_im, ((idx % cols) * cell_w, (idx // cols) * cell_h))
    p_exploded = out_dir / "exploded_layers_front.png"
    exploded.save(p_exploded)

    # 3. Visemes (front + right +30°), Eyelids (5 states), and Hands (relaxed, open, point!)
    # Row 0: 6 visemes on front (zoomed face x=300..820, y=540..1080)
    # Row 1: 6 visemes on right +30° (zoomed face)
    # Row 2: 5 eyelids + gaze right test on front (zoomed face)
    # Row 3: 3 hand poses (relaxed idle, open gesture, board_point raised!) full bust
    tile_s = 320
    row3_h = 640
    veh = Image.new("RGB", (tile_s * 6, tile_s * 3 + row3_h), (20, 28, 42))
    visemes = ["closed", "aa", "ii", "uu", "ee", "oo"]
    for i, vis in enumerate(visemes):
        f_im = composite_rig_pose(rig_dir, manifest, view="front", viseme=vis)[..., :3]
        crop = Image.fromarray(f_im[540:1080, 300:840]).resize((tile_s, tile_s), Image.Resampling.LANCZOS)
        d = ImageDraw.Draw(crop)
        d.rectangle((6, 6, 175, 32), fill=(20, 30, 56))
        d.text((12, 12), f"FRONT mouth:{vis}", fill=(245, 250, 255))
        veh.paste(crop, (i * tile_s, 0))

        r_im = composite_rig_pose(rig_dir, manifest, view="right", viseme=vis)[..., :3]
        crop_r = Image.fromarray(r_im[540:1080, 300:840]).resize((tile_s, tile_s), Image.Resampling.LANCZOS)
        dr = ImageDraw.Draw(crop_r)
        dr.rectangle((6, 6, 185, 32), fill=(20, 30, 56))
        dr.text((12, 12), f"RIGHT+30 mouth:{vis}", fill=(245, 250, 255))
        veh.paste(crop_r, (i * tile_s, tile_s))

    eyelid_tests = [
        ("open", (0.0, 0.0), "lid:open gaze:center"),
        ("open", (12.0, -3.0), "lid:open gaze:right"),
        ("half", (0.0, 4.0), "lid:half"),
        ("closed", (0.0, 0.0), "lid:closed (blink)"),
        ("happy", (0.0, 0.0), "lid:happy"),
        ("caring", (0.0, 0.0), "lid:caring"),
    ]
    for i, (lid_v, gz, lbl) in enumerate(eyelid_tests):
        e_im = composite_rig_pose(rig_dir, manifest, view="front", eyelid=lid_v, gaze_px=gz)[..., :3]
        crop_e = Image.fromarray(e_im[540:1080, 300:840]).resize((tile_s, tile_s), Image.Resampling.LANCZOS)
        de = ImageDraw.Draw(crop_e)
        de.rectangle((6, 6, 200, 32), fill=(20, 30, 56))
        de.text((12, 12), lbl, fill=(245, 250, 255))
        veh.paste(crop_e, (i * tile_s, tile_s * 2))

    # Row 3: 3 Hand / Arm poses (true 1:1 square bust+hand crop x=0..1080, y=820..1900 -> 640x640, ZERO squashing!)
    hand_tests = [
        ("front", 0.0, "relaxed", (0.0, 0.0, 0.0), "IDLE relaxed arms"),
        ("right", 28.0, "open", (-24.0, -18.0, -6.0), "EXPLAIN open hand + right turn"),
        ("right", 30.0, "point", (-36.0, -22.0, -8.0), "BOARD_POINT +30 deg"),
    ]
    for i, (vw, yw, hv, angs, lbl) in enumerate(hand_tests):
        h_im = composite_rig_pose(
            rig_dir,
            manifest,
            view=vw,
            yaw_deg=yw,
            viseme="aa" if i == 1 else "closed",
            gaze_px=(10.0, 0.0) if yw > 0 else (0.0, 0.0),
            hand_r_variant=hv,
            arm_r_angles=angs,
        )[..., :3]
        crop_h = Image.fromarray(h_im[820:1900, 0:1080]).resize((tile_s * 2, row3_h), Image.Resampling.LANCZOS)
        dh = ImageDraw.Draw(crop_h)
        dh.rectangle((8, 8, 340, 36), fill=(20, 30, 56))
        dh.text((14, 14), lbl, fill=(245, 250, 255))
        veh.paste(crop_h, (i * tile_s * 2, tile_s * 3))
    p_veh = out_dir / "visemes_expressions_hands.png"
    veh.save(p_veh)

    # 4. 7-angle Slow-Motion Turnaround Strip (-30°, -20°, -10°, 0°, +10°, +20°, +30°)
    angles = [-30, -20, -10, 0, 10, 20, 30]
    sw_t, sh_t = 320, 568
    strip = Image.new("RGB", (sw_t * len(angles), sh_t))
    for i, deg in enumerate(angles):
        frame = composite_rig_pose(
            rig_dir,
            manifest,
            view="front",
            yaw_deg=float(deg),
            viseme="ee" if abs(deg) in (10, 30) else "closed",
            gaze_px=(deg / 30.0 * 10.0, 0.0),
        )[..., :3]
        tile = Image.fromarray(frame).resize((sw_t, sh_t), Image.Resampling.LANCZOS)
        ds = ImageDraw.Draw(tile)
        ds.rectangle((8, 8, 150, 36), fill=(20, 30, 56))
        ds.text((14, 14), f"YAW {deg:+d} deg", fill=(245, 250, 255))
        strip.paste(tile, (i * sw_t, 0))
    p_turn = out_dir / "slowmo_turnaround_strip.png"
    strip.save(p_turn)

    return {
        "original_vs_rig_3views": str(p_orig_vs_rig),
        "exploded_layers_front": str(p_exploded),
        "visemes_expressions_hands": str(p_veh),
        "slowmo_turnaround_strip": str(p_turn),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Render 2.5D rig visual QA and turnaround strips.")
    parser.add_argument("--rig-dir", required=True)
    parser.add_argument("--anchor", required=True)
    parser.add_argument("--out-dir", required=True)
    args = parser.parse_args(argv)
    out = generate_all_qa_sheets(Path(args.rig_dir), Path(args.anchor), Path(args.out_dir))
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
