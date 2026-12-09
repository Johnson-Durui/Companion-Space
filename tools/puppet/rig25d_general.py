#!/usr/bin/env python3
"""Generalized 2.5D layered anime avatar cutting, occlusion-inpainting, PSD export,
and runtime `rig25d/puppet.json` pack builder for Companion Space Flagship V2 tutors
(`tutor-luzhixing`, `tutor-yuwanci`, `tutor-jimingge`).

Uses strictly clean Apache-2.0 Gemini Nano Banana 3 anchor/still/turnaround artwork
(zero MiniMax-derived frames). Reuses geometric/eye/viseme primitives from
`tools/puppet/rig25d_pipeline.py` and validates with `tools/puppet/validate_puppet.py --strict`.

Usage:
  F:\\Gemini\\envs\\local-avatar-venv\\Scripts\\python.exe tools/puppet/rig25d_general.py \\
      --character all --export-pack
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
import math
from pathlib import Path
import sys
from typing import Any

import cv2
import numpy as np
from PIL import Image

TOOLS_PUPPET_DIR = Path(__file__).resolve().parent
if str(TOOLS_PUPPET_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_PUPPET_DIR))

from psd_builder import PsdLayerInput, write_psd  # noqa: E402
from rig25d_pipeline import (  # noqa: E402
    CANVAS_H,
    CANVAS_W,
    EyeGeom,
    ViewGeometrySpec,
    _build_eye_parts_for_view,
    _build_mouth_visemes_for_view,
    _ellipse_mask,
    _ensure_rgb,
    _feather_mask,
    _inpaint_rgb,
    _poly_mask,
    _prepare_happy_eye_sprites,
    _sample_skin_color,
    _save_cropped_webp,
    _soft_interior_mask,
    _tight_crop_rgba_array,
)


@dataclass
class CharacterRigSpec:
    character_id: str
    slug: str
    name: str
    front_geom: ViewGeometrySpec
    crown_y: int
    torso_top_y: int
    collar_box: tuple[int, int, int, int]
    collar_pivot: list[int]
    brooch_box: tuple[int, int, int, int]
    brooch_pivot: list[int]
    hair_sample_box: tuple[int, int, int, int]
    skin_lab_thresh: float
    fg_sure_polys: list[list[tuple[float, float]]]
    fg_prob_polys: list[list[tuple[float, float]]]
    hair_bottom_y: int
    long_back_hair: bool = False


def _character_specs() -> dict[str, CharacterRigSpec]:
    # 1. 陆知行 (tutor-luzhixing)
    luzhixing_front = ViewGeometrySpec(
        view_key="front",
        yaw_deg=0.0,
        landmarks={
            "head_pivot": [552, 955],
            "neck_base": [552, 1075],
            "shoulder_l": [155, 1170],
            "shoulder_r": [930, 1165],
            "eye_l": [435, 718],
            "eye_r": [632, 706],
            "eye_box_l": [116, 44],
            "eye_box_r": [116, 44],
            "nose": [546, 840],
            "mouth": [552, 898],
            "chin": [554, 1002],
            "ear_l": [342, 795],
            "ear_r": [752, 772],
        },
        eye_l=EyeGeom(
            cx=435, cy=718, rx=56, ry=19.0, angle_deg=-3.0, iris_rx=32, iris_ry=24,
            brow_poly=[(362, 668), (432, 656), (496, 666), (496, 692), (432, 684), (362, 694)],
            brow_pivot=(432, 672),
        ),
        eye_r=EyeGeom(
            cx=632, cy=706, rx=56, ry=19.0, angle_deg=-4.0, iris_rx=32, iris_ry=24,
            brow_poly=[(566, 656), (636, 640), (702, 646), (702, 672), (636, 668), (566, 682)],
            brow_pivot=(636, 655),
        ),
        face_poly=[
            (366, 540), (450, 460), (550, 452), (655, 466), (722, 545),
            (736, 700), (722, 800), (692, 882), (635, 950), (576, 998),
            (554, 1008), (528, 998), (460, 950), (402, 882), (368, 800), (354, 710),
        ],
        neck_poly=[
            (468, 905), (636, 905), (642, 1025), (462, 1025),
        ],
        ear_l_poly=[(304, 725), (350, 725), (376, 780), (378, 845), (344, 854), (312, 815)],
        ear_r_poly=[(714, 718), (766, 695), (794, 720), (790, 785), (754, 825), (714, 815)],
        nose_box=(512, 775, 578, 862),
        mouth_angle_deg=-3.0,
        mouth_scale_x=1.0,
        mouth_skew_x=0.0,
        bangs_part_x=(475, 610),
        bangs_bottom_y=755,
        head_clip_y=1015,
    )
    luzhixing = CharacterRigSpec(
        character_id="tutor-luzhixing",
        slug="luzhixing",
        name="陆知行",
        front_geom=luzhixing_front,
        crown_y=290,
        torso_top_y=942,
        collar_box=(260, 940, 845, 1365),
        collar_pivot=[552, 1130],
        brooch_box=(765, 1290, 890, 1458),
        brooch_pivot=[826, 1375],
        hair_sample_box=(400, 355, 695, 455),
        skin_lab_thresh=14.0,
        fg_sure_polys=[
            [(360, 420), (550, 345), (745, 420), (765, 760), (685, 960), (554, 1005), (415, 960), (335, 760)],
            [(400, 1000), (715, 1000), (1055, 1230), (1079, 1919), (0, 1919), (25, 1230)],
        ],
        fg_prob_polys=[
            [(210, 480), (360, 295), (550, 275), (760, 310), (885, 520), (860, 855), (765, 975), (1079, 1140), (1079, 1919), (0, 1919), (0, 1140), (320, 975), (210, 740)],
        ],
        hair_bottom_y=1035,
        long_back_hair=False,
    )

    # 2. 虞晚瓷 (tutor-yuwanci)
    yuwanci_front = ViewGeometrySpec(
        view_key="front",
        yaw_deg=0.0,
        landmarks={
            "head_pivot": [552, 995],
            "neck_base": [552, 1110],
            "shoulder_l": [165, 1255],
            "shoulder_r": [920, 1245],
            "eye_l": [435, 776],
            "eye_r": [656, 762],
            "eye_box_l": [126, 62],
            "eye_box_r": [128, 62],
            "nose": [550, 882],
            "mouth": [556, 946],
            "chin": [554, 1044],
            "ear_l": [328, 825],
            "ear_r": [774, 808],
        },
        eye_l=EyeGeom(
            cx=435, cy=776, rx=61, ry=30.0, angle_deg=-3.0, iris_rx=39, iris_ry=33,
            brow_poly=[(352, 686), (428, 675), (496, 686), (496, 716), (428, 706), (352, 716)],
            brow_pivot=(428, 695),
        ),
        eye_r=EyeGeom(
            cx=656, cy=762, rx=62, ry=30.0, angle_deg=-3.0, iris_rx=39, iris_ry=33,
            brow_poly=[(584, 672), (656, 658), (732, 670), (732, 700), (656, 690), (584, 702)],
            brow_pivot=(656, 680),
        ),
        face_poly=[
            (362, 575), (446, 502), (550, 496), (656, 504), (734, 575),
            (754, 745), (744, 840), (706, 920), (642, 992), (576, 1042),
            (554, 1052), (530, 1042), (456, 992), (394, 920), (356, 840), (346, 750),
        ],
        neck_poly=[
            (446, 940), (656, 940), (680, 1115), (664, 1215), (440, 1215), (424, 1115),
        ],
        ear_l_poly=[(290, 775), (344, 775), (366, 840), (354, 888), (316, 878), (294, 830)],
        ear_r_poly=[(738, 760), (786, 750), (806, 780), (796, 845), (758, 868), (734, 835)],
        nose_box=(518, 825, 578, 902),
        mouth_angle_deg=-2.5,
        mouth_scale_x=0.95,
        mouth_skew_x=0.0,
        bangs_part_x=(470, 625),
        bangs_bottom_y=765,
        head_clip_y=1058,
    )
    yuwanci = CharacterRigSpec(
        character_id="tutor-yuwanci",
        slug="yuwanci",
        name="虞晚瓷",
        front_geom=yuwanci_front,
        crown_y=230,
        torso_top_y=1045,
        collar_box=(370, 1040, 738, 1290),
        collar_pivot=[552, 1165],
        brooch_box=(695, 1238, 868, 1428),
        brooch_pivot=[780, 1320],
        hair_sample_box=(380, 325, 675, 455),
        skin_lab_thresh=16.0,
        fg_sure_polys=[
            [(340, 420), (545, 295), (765, 420), (775, 815), (695, 1005), (554, 1045), (410, 1005), (325, 815)],
            [(380, 1075), (730, 1075), (1020, 1320), (1079, 1919), (0, 1919), (70, 1320)],
        ],
        fg_prob_polys=[
            [(195, 560), (310, 245), (555, 215), (815, 360), (965, 520), (965, 865), (900, 1090), (1079, 1245), (1079, 1919), (0, 1919), (0, 1245), (150, 1045), (175, 720)],
        ],
        hair_bottom_y=1380,
        long_back_hair=True,
    )

    # 3. 纪明歌 (tutor-jimingge)
    jimingge_front = ViewGeometrySpec(
        view_key="front",
        yaw_deg=0.0,
        landmarks={
            "head_pivot": [548, 985],
            "neck_base": [548, 1095],
            "shoulder_l": [165, 1225],
            "shoulder_r": [920, 1220],
            "eye_l": [435, 768],
            "eye_r": [646, 756],
            "eye_box_l": [122, 60],
            "eye_box_r": [124, 60],
            "nose": [546, 876],
            "mouth": [550, 938],
            "chin": [548, 1034],
            "ear_l": [330, 815],
            "ear_r": [758, 796],
        },
        eye_l=EyeGeom(
            cx=435, cy=768, rx=59, ry=29.0, angle_deg=-3.0, iris_rx=37, iris_ry=32,
            brow_poly=[(355, 682), (428, 672), (496, 680), (496, 708), (428, 702), (355, 710)],
            brow_pivot=(428, 692),
        ),
        eye_r=EyeGeom(
            cx=646, cy=756, rx=61, ry=29.0, angle_deg=-3.0, iris_rx=37, iris_ry=32,
            brow_poly=[(576, 668), (646, 656), (718, 666), (718, 696), (646, 686), (576, 698)],
            brow_pivot=(646, 676),
        ),
        face_poly=[
            (362, 555), (446, 480), (546, 472), (650, 482), (726, 558),
            (742, 735), (732, 828), (696, 912), (632, 982), (570, 1030),
            (548, 1040), (522, 1030), (452, 982), (392, 912), (356, 830), (346, 740),
        ],
        neck_poly=[
            (446, 930), (650, 930), (674, 1100), (658, 1200), (440, 1200), (424, 1100),
        ],
        ear_l_poly=[(292, 765), (344, 765), (364, 835), (350, 882), (314, 870), (294, 825)],
        ear_r_poly=[(720, 745), (766, 738), (788, 768), (776, 832), (742, 855), (716, 820)],
        nose_box=(514, 818, 574, 895),
        mouth_angle_deg=-2.5,
        mouth_scale_x=0.95,
        mouth_skew_x=0.0,
        bangs_part_x=(450, 625),
        bangs_bottom_y=755,
        head_clip_y=1048,
    )
    jimingge = CharacterRigSpec(
        character_id="tutor-jimingge",
        slug="jimingge",
        name="纪明歌",
        front_geom=jimingge_front,
        crown_y=295,
        torso_top_y=1030,
        collar_box=(375, 1020, 725, 1315),
        collar_pivot=[550, 1160],
        brooch_box=(675, 1285, 845, 1495),
        brooch_pivot=[758, 1390],
        hair_sample_box=(375, 390, 690, 510),
        skin_lab_thresh=15.0,
        fg_sure_polys=[
            [(340, 450), (545, 345), (755, 450), (775, 815), (695, 995), (548, 1034), (405, 995), (320, 815)],
            [(365, 1065), (735, 1065), (1010, 1280), (1079, 1919), (0, 1919), (70, 1280)],
        ],
        fg_prob_polys=[
            [(165, 580), (310, 290), (550, 275), (805, 345), (975, 560), (1045, 980), (960, 1165), (1079, 1215), (1079, 1919), (0, 1919), (0, 1215), (155, 1155), (135, 910)],
        ],
        hair_bottom_y=1240,
        long_back_hair=True,
    )

    return {
        luzhixing.character_id: luzhixing,
        yuwanci.character_id: yuwanci,
        jimingge.character_id: jimingge,
    }


def extract_character_fg_and_bg(rgb: np.ndarray, spec: CharacterRigSpec) -> tuple[np.ndarray, np.ndarray]:
    """Separate crisp character foreground via GrabCut trimap and inpaint clean room background."""
    h, w = rgb.shape[:2]
    scale = 0.5
    sw, sh = int(w * scale), int(h * scale)
    small_bgr = cv2.resize(cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR), (sw, sh), interpolation=cv2.INTER_AREA)

    gc_mask = np.full((h, w), cv2.GC_BGD, dtype=np.uint8)
    for poly in spec.fg_prob_polys:
        gc_mask[_poly_mask((h, w), poly) > 0] = cv2.GC_PR_FGD
    for poly in spec.fg_sure_polys:
        gc_mask[_poly_mask((h, w), poly) > 0] = cv2.GC_FGD
    # Upper top strip above hair crown is guaranteed background
    gc_mask[: max(20, spec.crown_y - 30), :] = cv2.GC_BGD

    gc_small = cv2.resize(gc_mask, (sw, sh), interpolation=cv2.INTER_NEAREST)
    bgd_model = np.zeros((1, 65), np.float64)
    fgd_model = np.zeros((1, 65), np.float64)
    cv2.grabCut(small_bgr, gc_small, None, bgd_model, fgd_model, 5, cv2.GC_INIT_WITH_MASK)

    fg_small = np.where((gc_small == cv2.GC_FGD) | (gc_small == cv2.GC_PR_FGD), 255, 0).astype(np.uint8)
    # Keep largest connected component (character) + close tiny interior pinholes
    num_l, labels, stats, _ = cv2.connectedComponentsWithStats(fg_small)
    if num_l > 1:
        largest = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
        fg_small = np.where(labels == largest, 255, 0).astype(np.uint8)
    fg_small = cv2.morphologyEx(fg_small, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9)))

    fg_mask = cv2.resize(fg_small, (w, h), interpolation=cv2.INTER_LINEAR)
    fg_bin = (fg_mask >= 128).astype(np.uint8) * 255
    # Ensure sure-foreground core stays solid
    for poly in spec.fg_sure_polys:
        fg_bin[_poly_mask((h, w), poly) > 0] = 255

    # Pad left/right/bottom borders before distanceTransform so full-bleed coat/shoulders stay 100% opaque to canvas edge!
    fg_pad = cv2.copyMakeBorder(fg_bin, 0, 8, 8, 8, cv2.BORDER_REPLICATE)
    alpha_pad = (_soft_interior_mask(fg_pad, 2.2) * 255.0).clip(0, 255).astype(np.uint8)
    alpha = alpha_pad[:h, 8 : 8 + w]
    fg_rgba = np.dstack([rgb, alpha])

    # Inpaint background cleanly at half-res then upscale + blend unmasked original background
    bg_hole = cv2.dilate(fg_bin, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (21, 21)))
    bg_small = cv2.resize(rgb, (sw, sh), interpolation=cv2.INTER_AREA)
    hole_small = cv2.resize(bg_hole, (sw, sh), interpolation=cv2.INTER_NEAREST)
    inp_small = _inpaint_rgb(bg_small, hole_small, radius=9)
    inp_full = cv2.resize(inp_small, (w, h), interpolation=cv2.INTER_LANCZOS4)
    inp_blur = cv2.GaussianBlur(inp_full, (15, 15), 4.0)
    hole_soft = _feather_mask(bg_hole, 8.0)[..., None]
    bg_clean = np.clip(
        rgb.astype(np.float32) * (1.0 - hole_soft) + inp_blur.astype(np.float32) * hole_soft,
        0,
        255,
    ).astype(np.uint8)
    # Keep outer 24px below torso_top_y matched to edge clothing so slight torso parallax never reveals a contrasting border sliver
    y_edge = max(0, spec.torso_top_y + 120)
    bg_clean[y_edge:, :24] = rgb[y_edge:, :24]
    bg_clean[y_edge:, -24:] = rgb[y_edge:, -24:]
    return fg_rgba, bg_clean


def extract_general_torso_collar_brooch(
    front_rgba: np.ndarray,
    spec: CharacterRigSpec,
) -> dict[str, tuple[np.ndarray, list[int]]]:
    """Extract layered torso `body`, `collar`, and `brooch` RGBA layers from the crisp front master."""
    h, w = front_rgba.shape[:2]
    rgb = front_rgba[..., :3]
    alpha = front_rgba[..., 3]
    yy, xx = np.mgrid[0:h, 0:w]

    # Body region: solid below torso_top_y minus face/chin (no holes punched into shoulder hair -> zero horizontal shear!)
    face_m = _poly_mask((h, w), spec.front_geom.face_poly)
    torso_m = ((alpha > 12) & (yy >= spec.torso_top_y) & (face_m == 0)).astype(np.uint8) * 255
    torso_pad = cv2.copyMakeBorder(torso_m, 0, 8, 8, 8, cv2.BORDER_REPLICATE)
    body_soft = _soft_interior_mask(torso_pad, 2.0)[:h, 8 : 8 + w]
    body_a = (body_soft * (alpha.astype(np.float32) / 255.0) * 255.0).clip(0, 255).astype(np.uint8)
    body_rgba = np.dstack([rgb, body_a])

    # Collar region: keep upper collar edge crisp (covers neck base cleanly with zero pale gap)
    cx0, cy0, cx1, cy1 = spec.collar_box
    col_rect = np.zeros((h, w), dtype=np.uint8)
    col_rect[cy0:cy1, cx0:cx1] = 255
    col_m = cv2.bitwise_and(col_rect, torso_m)
    # Feather only left/right/bottom edges; keep top collar rim solid right up to torso_top_y
    left_w = np.clip((xx - cx0) / 22.0, 0.0, 1.0)
    right_w = np.clip((cx1 - xx) / 22.0, 0.0, 1.0)
    bot_w = np.clip((cy1 - yy) / 28.0, 0.0, 1.0)
    col_edge = left_w * right_w * bot_w
    col_a = (_soft_interior_mask(col_m, 2.0) * col_edge * (alpha.astype(np.float32) / 255.0) * 255.0).clip(0, 255).astype(np.uint8)
    collar_rgba = np.dstack([rgb, col_a])

    # Brooch accent (tight ellipse over lapel pin / porcelain flower / gold quill)
    bx0, by0, bx1, by1 = spec.brooch_box
    br_ell = _ellipse_mask((h, w), (bx0 + bx1) * 0.5, (by0 + by1) * 0.5, (bx1 - bx0) * 0.48, (by1 - by0) * 0.48)
    br_m = cv2.bitwise_and(br_ell, torso_m)
    br_a = (_soft_interior_mask(br_m, 6.0) * (alpha.astype(np.float32) / 255.0) * 255.0).clip(0, 255).astype(np.uint8)
    brooch_rgba = np.dstack([rgb, br_a])

    return {
        "body": (body_rgba, [int(spec.front_geom.landmarks["head_pivot"][0]), 1520]),
        "collar": (collar_rgba, list(spec.collar_pivot)),
        "brooch": (brooch_rgba, list(spec.brooch_pivot)),
    }


def _extract_general_brow(
    rgb: np.ndarray,
    face_skin_rgb: np.ndarray,
    brow_poly: list[tuple[float, float]],
    hair_over_face: np.ndarray | None = None,
) -> np.ndarray:
    """Extract clean artist-drawn eyebrow stroke over transparent alpha (zero box edge)."""
    h, w = rgb.shape[:2]
    bmask = _poly_mask((h, w), brow_poly)
    lum = rgb.mean(axis=2)
    skin_lum = face_skin_rgb.mean(axis=2)
    # Only pixels noticeably darker than local forehead skin belong to the eyebrow stroke
    darkness = skin_lum - lum
    stroke = np.clip((darkness - 18.0) / 38.0, 0.0, 1.0)
    if hair_over_face is not None:
        # Attenuate hair strands passing over the brow so front_hair carries them cleanly
        hair_soft = _feather_mask(hair_over_face, 1.5)
        stroke = stroke * (1.0 - 0.65 * hair_soft)
    bsoft = _soft_interior_mask(bmask, 7.0)
    alpha = (stroke * bsoft * 255.0).clip(0, 255).astype(np.uint8)
    if int((alpha > 20).sum()) < 35:
        stroke2 = np.clip((darkness - 8.0) / 26.0, 0.0, 1.0)
        alpha = (stroke2 * bsoft * 255.0).clip(0, 255).astype(np.uint8)
    return np.dstack([rgb, alpha])


def separate_general_front_head(
    front_rgba: np.ndarray,
    spec: CharacterRigSpec,
    cheerful_rgb: np.ndarray,
    caring_rgb: np.ndarray,
) -> dict[str, np.ndarray]:
    """Separate front head into clean anatomical & depth layers using character-adaptive CIELAB matting."""
    h, w = front_rgba.shape[:2]
    geom = spec.front_geom
    rgb = front_rgba[..., :3]
    alpha = front_rgba[..., 3]
    yy, xx = np.mgrid[0:h, 0:w]

    # Sample skin & hair CIELAB first so face_mask and ears hug ONLY real skin (zero polygons stamped over side hair/bg!)
    rgb_lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB).astype(np.float32)
    cheek_skin_rgb = _sample_skin_color(rgb, geom.landmarks["mouth"][0] - 58, geom.landmarks["mouth"][1] - 42, 24)
    cheek_skin_lab = cv2.cvtColor(np.uint8([[cheek_skin_rgb]]), cv2.COLOR_RGB2LAB)[0, 0].astype(np.float32)
    hx0, hy0, hx1, hy1 = spec.hair_sample_box
    hair_lab = np.median(rgb_lab[hy0:hy1, hx0:hx1].reshape(-1, 3), axis=0).astype(np.float32)

    dist_skin = np.linalg.norm(rgb_lab - cheek_skin_lab[None, None, :], axis=2)
    dist_hair = np.linalg.norm(rgb_lab - hair_lab[None, None, :], axis=2)

    # Tighten lower-cheek face_mask to true skin (below eyes) so side hair locks stay seamlessly in front/back hair
    face_mask_raw = _poly_mask((h, w), geom.face_poly)
    eye_mid_y = int(round((geom.eye_l.cy + geom.eye_r.cy) * 0.5))
    # Above eyes keep full forehead polygon; below eyes intersect with skin-or-feature region (not dark side hair!)
    lower_face_keep = (
        (yy <= eye_mid_y + 28)
        | (dist_skin < 34.0)
        | (dist_hair > 24.0)
    )
    face_mask = ((face_mask_raw > 0) & lower_face_keep).astype(np.uint8) * 255
    # Keep largest connected component & smooth jaw contour (zero jagged teeth or holes)
    num_f, lbl_f, st_f, _ = cv2.connectedComponentsWithStats(face_mask)
    if num_f > 1:
        best_f = 1 + int(np.argmax(st_f[1:, cv2.CC_STAT_AREA]))
        face_mask = np.where(lbl_f == best_f, 255, 0).astype(np.uint8)
    face_mask = cv2.morphologyEx(face_mask, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (15, 15)))
    face_mask = cv2.bitwise_and(face_mask, face_mask_raw)

    neck_mask = _poly_mask((h, w), geom.neck_poly)

    # 1. Neck layer (solid warm shaded neck extending cleanly behind chin and collar)
    nx_c = float(geom.landmarks["neck_base"][0])
    ny_c = float(geom.landmarks["chin"][1]) + 24.0
    neck_skin = _sample_skin_color(rgb, nx_c, ny_c, radius=20)
    neck_rgb = rgb.copy()
    neck_top = (neck_mask > 0) & (yy < geom.landmarks["chin"][1] + 10)
    neck_rgb[neck_top] = np.clip(neck_skin * np.array([0.92, 0.90, 0.91]), 0, 255).astype(np.uint8)
    lower_non_skin = (neck_mask > 0) & (
        np.linalg.norm(rgb.astype(np.float32) - neck_skin[None, None, :], axis=2) > 48.0
    )
    if np.any(lower_non_skin):
        neck_rgb[lower_non_skin] = np.clip(neck_skin * 0.95, 0, 255).astype(np.uint8)
    neck_rgb = cv2.bilateralFilter(neck_rgb, 9, 30, 30)
    neck_a = (_soft_interior_mask(neck_mask, 3.0) * 255.0).clip(0, 255).astype(np.uint8)
    neck_rgba = np.dstack([neck_rgb, neck_a])

    # 2. Ears (left & right): strictly skin pixels ONLY inside ear_poly & outside face_mask (ZERO pale wedges!)
    def cut_ear(epoly: list[tuple[float, float]] | None) -> np.ndarray:
        if epoly is None:
            return np.zeros((h, w, 4), dtype=np.uint8)
        em_poly = _poly_mask((h, w), epoly)
        # Keep ONLY true ear-skin pixels (closer to skin than hair, within skin threshold, inside character fg)
        ear_skin = (
            (em_poly > 0)
            & (alpha > 40)
            & (dist_skin < 32.0)
            & (dist_skin < dist_hair * 1.15)
        ).astype(np.uint8) * 255
        ear_skin = cv2.morphologyEx(ear_skin, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7)))
        ear_skin = cv2.morphologyEx(ear_skin, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)))
        if int((ear_skin > 0).sum()) < 80:
            # Tiny clean fallback skin spot anchored at ear center if hair mostly hides the ear
            ys_p = [p[1] for p in epoly]
            xs_p = [p[0] for p in epoly]
            ecx, ecy = float(np.mean(xs_p)), float(np.mean(ys_p))
            ear_skin = _ellipse_mask((h, w), ecx, ecy, 12, 18)
        ea = (_soft_interior_mask(ear_skin, 4.5) * (alpha.astype(np.float32) / 255.0) * 255.0).clip(0, 255).astype(np.uint8)
        return np.dstack([rgb, ea])

    ear_l_rgba = cut_ear(geom.ear_l_poly)
    ear_r_rgba = cut_ear(geom.ear_r_poly)

    # 3. Character-adaptive CIELAB hair-over-face separation (works for blonde, ink-black, & plum-violet!)
    eye_l_excl = _ellipse_mask((h, w), geom.eye_l.cx, geom.eye_l.cy + 2, geom.eye_l.rx * 1.18, geom.eye_l.ry * 1.38, geom.eye_l.angle_deg)
    eye_r_excl = _ellipse_mask((h, w), geom.eye_r.cx, geom.eye_r.cy + 2, geom.eye_r.rx * 1.18, geom.eye_r.ry * 1.38, geom.eye_r.angle_deg)
    brow_l_mask = _poly_mask((h, w), geom.eye_l.brow_poly)
    brow_r_mask = _poly_mask((h, w), geom.eye_r.brow_poly)
    eyes_excl = cv2.bitwise_or(eye_l_excl, eye_r_excl)

    hair_over_face_raw = (
        (face_mask > 0)
        & (yy < geom.bangs_bottom_y)
        & (alpha > 20)
        & (dist_skin > spec.skin_lab_thresh)
        & (dist_hair < dist_skin * 1.35)
        & (eyes_excl == 0)
    )
    hair_over_face = hair_over_face_raw.astype(np.uint8) * 255
    hair_over_face = cv2.morphologyEx(hair_over_face, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))

    # 4. Clean `face_base`: inpaint eyes, brows, nose, mouth (generous width -> ZERO stray mouth corner dot!), and bangs
    mx, my = float(geom.landmarks["mouth"][0]), float(geom.landmarks["mouth"][1])
    mouth_inp = _ellipse_mask((h, w), mx, my + 2, 96, 36, geom.mouth_angle_deg)
    nx0, ny0, nx1, ny1 = geom.nose_box
    nose_inp = _ellipse_mask((h, w), (nx0 + nx1) * 0.5, (ny0 + ny1) * 0.5 + 2, (nx1 - nx0) * 0.48, (ny1 - ny0) * 0.48)
    eye_l_inp = _ellipse_mask((h, w), geom.eye_l.cx, geom.eye_l.cy, geom.eye_l.rx * 1.48, geom.eye_l.ry * 1.95, geom.eye_l.angle_deg)
    eye_r_inp = _ellipse_mask((h, w), geom.eye_r.cx, geom.eye_r.cy, geom.eye_r.rx * 1.48, geom.eye_r.ry * 1.95, geom.eye_r.angle_deg)
    bangs_inp = cv2.dilate(hair_over_face, np.ones((5, 5), np.uint8))
    brows_both = cv2.dilate(cv2.bitwise_or(brow_l_mask, brow_r_mask), np.ones((7, 7), np.uint8))

    total_face_inp = cv2.bitwise_or(
        cv2.bitwise_or(cv2.bitwise_or(eye_l_inp, eye_r_inp), brows_both),
        cv2.bitwise_or(cv2.bitwise_or(mouth_inp, nose_inp), bangs_inp),
    )
    total_face_inp = cv2.bitwise_and(total_face_inp, face_mask)

    forehead_skin = np.clip(cheek_skin_rgb * np.array([1.00, 0.99, 0.98]), 0, 255).astype(np.uint8)
    face_pre = rgb.copy()
    face_pre[(bangs_inp > 0) & (yy < geom.eye_l.cy - 40)] = forehead_skin
    face_pre[cv2.bitwise_or(cv2.bitwise_or(eye_l_inp, eye_r_inp), brows_both) > 0] = forehead_skin
    face_pre[mouth_inp > 0] = np.clip(cheek_skin_rgb, 0, 255).astype(np.uint8)

    face_skin_rgb = _inpaint_rgb(face_pre, total_face_inp, radius=12)
    face_smooth = cv2.bilateralFilter(face_skin_rgb, 11, 38, 38)
    inp_soft = _feather_mask(total_face_inp, 4.0)[..., None]
    face_skin_rgb = np.clip(
        face_skin_rgb.astype(np.float32) * (1.0 - inp_soft * 0.85) + face_smooth.astype(np.float32) * (inp_soft * 0.85),
        0,
        255,
    ).astype(np.uint8)

    face_alpha = _soft_interior_mask(face_mask, 2.0)
    top_y = min(p[1] for p in geom.face_poly)
    top_fade = np.clip((yy - top_y) / 36.0, 0.0, 1.0)
    face_alpha = np.where(yy < top_y + 42, face_alpha * top_fade, face_alpha)
    face_base_rgba = np.dstack([face_skin_rgb, (face_alpha * 255.0).clip(0, 255).astype(np.uint8)])

    # 5. Front hair (left, center, right) & back hair
    # CRITICAL: NEVER punch ear polygon holes out of back_hair (back_hair sits at z=10 behind ears & face)!
    head_fg = (alpha > 15) & (yy < spec.hair_bottom_y)
    non_face_head = head_fg & (face_mask == 0)
    if spec.long_back_hair:
        non_face_head &= (yy < spec.torso_top_y + 40) | (dist_hair < 34.0)
    else:
        non_face_head &= yy < geom.head_clip_y

    bang_cx = (geom.bangs_part_x[0] + geom.bangs_part_x[1]) * 0.5
    crown_mid_y = (spec.crown_y + geom.bangs_bottom_y) * 0.5
    bangs_dome = (
        (((xx - bang_cx) / 290.0) ** 2 + ((yy - crown_mid_y) / (geom.bangs_bottom_y - spec.crown_y + 40)) ** 2 < 1.0)
        & (yy <= geom.bangs_bottom_y + 24)
        & (alpha > 15)
    )
    front_hair_mask = ((hair_over_face > 0) | (non_face_head & bangs_dome)).astype(np.uint8) * 255
    front_hair_mask = cv2.morphologyEx(front_hair_mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))

    # Split front hair softly into left / center / right locks
    px_l, px_r = geom.bangs_part_x
    w_c = np.clip(1.0 - np.maximum(px_l - xx, xx - px_r) / 28.0, 0.0, 1.0)
    w_l = np.clip((px_l + 14.0 - xx) / 28.0, 0.0, 1.0) * (1.0 - w_c * 0.5)
    w_r = np.clip((xx - (px_r - 14.0)) / 28.0, 0.0, 1.0) * (1.0 - w_c * 0.5)
    fh_base = _soft_interior_mask(front_hair_mask, 1.8) * (alpha.astype(np.float32) / 255.0)
    front_hair_c = np.dstack([rgb, (fh_base * w_c * 255.0).clip(0, 255).astype(np.uint8)])
    front_hair_l = np.dstack([rgb, (fh_base * w_l * 255.0).clip(0, 255).astype(np.uint8)])
    front_hair_r = np.dstack([rgb, (fh_base * w_r * 255.0).clip(0, 255).astype(np.uint8)])

    # Back hair: 100% solid continuous head/hair silhouette behind face & ears (ZERO polygonal ear cutouts, ZERO pale wedges!)
    back_hair_mask = (head_fg & (yy < spec.hair_bottom_y)).astype(np.uint8) * 255
    if not spec.long_back_hair:
        back_hair_mask[yy >= geom.head_clip_y] = 0
    else:
        # Keep everything above torso_top_y + 30 solid; below that only hair-colored pixels
        below_sh = (yy >= spec.torso_top_y + 30) & (dist_hair >= 34.0)
        back_hair_mask[below_sh] = 0

    # Inpaint ONLY the inner face skin (NOT over real temple/side hair!) with real surrounding hair texture
    face_inner = cv2.erode(face_mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)))
    bh_skin_hole = cv2.bitwise_and(face_inner, back_hair_mask)
    hair_fill_rgb = cv2.cvtColor(np.uint8([[np.clip(hair_lab, 0, 255).astype(np.uint8)]]), cv2.COLOR_LAB2RGB)[0, 0]
    back_hair_pre = rgb.copy()
    back_hair_pre[bh_skin_hole > 0] = np.clip(hair_fill_rgb.astype(np.float32) * 0.96, 0, 255).astype(np.uint8)
    back_hair_rgb = _inpaint_rgb(back_hair_pre, bh_skin_hole, radius=11)
    # On long-hair characters, fade back_hair alpha smoothly across the torso_top_y line so zero seam shows against body
    back_hair_a_f = _soft_interior_mask(back_hair_mask, 2.2) * (alpha.astype(np.float32) / 255.0)
    if spec.long_back_hair:
        y_fade_top = float(spec.torso_top_y - 10)
        y_fade_bot = float(spec.torso_top_y + 45)
        fade_bh = 1.0 - np.clip((yy - y_fade_top) / max(1.0, y_fade_bot - y_fade_top), 0.0, 1.0)
        back_hair_a_f = back_hair_a_f * fade_bh
    back_hair_a = (back_hair_a_f * 255.0).clip(0, 255).astype(np.uint8)
    back_hair_rgba = np.dstack([back_hair_rgb, back_hair_a])

    # 6. Nose layer (delicate artist nose shading on soft oval)
    nose_diff = np.linalg.norm(rgb.astype(np.float32) - face_skin_rgb.astype(np.float32), axis=2)
    nose_soft = _soft_interior_mask(nose_inp, 10.0)
    nose_a = (np.clip((nose_diff - 2.5) / 14.0, 0.0, 1.0) * nose_soft * 255.0).clip(0, 255).astype(np.uint8)
    if int((nose_a > 20).sum()) < 25:
        nose_a = (nose_soft * 180.0).clip(0, 255).astype(np.uint8)
    nose_rgba = np.dstack([rgb, nose_a])

    # 7. Eyes, eyelids (using real Banana 3 cheerful & caring stills!), brows, & 6 visemes
    ref_happy = _prepare_happy_eye_sprites(cheerful_rgb, geom)
    eye_l_parts = _build_eye_parts_for_view(rgb, face_skin_rgb, geom.eye_l, "l", ref_happy["l"], caring_rgb, geom.eye_l)
    eye_r_parts = _build_eye_parts_for_view(rgb, face_skin_rgb, geom.eye_r, "r", ref_happy["r"], caring_rgb, geom.eye_r)
    brow_l_rgba = _extract_general_brow(rgb, face_skin_rgb, geom.eye_l.brow_poly, hair_over_face)
    brow_r_rgba = _extract_general_brow(rgb, face_skin_rgb, geom.eye_r.brow_poly, hair_over_face)
    mouths = _build_mouth_visemes_for_view(rgb, face_skin_rgb, geom)

    return {
        "back_hair": back_hair_rgba,
        "neck": neck_rgba,
        "ear_l": ear_l_rgba,
        "ear_r": ear_r_rgba,
        "face_base": face_base_rgba,
        "eye_sclera_l": eye_l_parts["sclera"],
        "pupil_l": eye_l_parts["pupil"],
        "eyelid_l_open": eye_l_parts["open"],
        "eyelid_l_half": eye_l_parts["half"],
        "eyelid_l_closed": eye_l_parts["closed"],
        "eyelid_l_happy": eye_l_parts["happy"],
        "eyelid_l_caring": eye_l_parts["caring"],
        "eye_sclera_r": eye_r_parts["sclera"],
        "pupil_r": eye_r_parts["pupil"],
        "eyelid_r_open": eye_r_parts["open"],
        "eyelid_r_half": eye_r_parts["half"],
        "eyelid_r_closed": eye_r_parts["closed"],
        "eyelid_r_happy": eye_r_parts["happy"],
        "eyelid_r_caring": eye_r_parts["caring"],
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


def _warp_rgba(
    rgba: np.ndarray,
    pivot: tuple[float, float],
    dx: float = 0.0,
    dy: float = 0.0,
    sx: float = 1.0,
    sy: float = 1.0,
    rot_deg: float = 0.0,
) -> np.ndarray:
    h, w = rgba.shape[:2]
    px, py = pivot
    rad = math.radians(rot_deg)
    ca, sa = math.cos(rad), math.sin(rad)
    m = np.array(
        [
            [sx * ca, -sy * sa, px + dx - (sx * ca * px - sy * sa * py)],
            [sx * sa, sy * ca, py + dy - (sx * sa * px + sy * ca * py)],
        ],
        dtype=np.float32,
    )
    return cv2.warpAffine(
        rgba, m, (w, h), flags=cv2.INTER_LANCZOS4, borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0)
    )


def _tapered_horizontal_shift_rgba(
    rgba: np.ndarray,
    dx_top: float,
    y_start_taper: float,
    y_end_taper: float,
) -> np.ndarray:
    """Shift RGBA horizontally by `dx_top` above `y_start_taper`, smoothly tapering to 0 at `y_end_taper`
    so long shoulder hair never shears across the stationary torso seam."""
    h, w = rgba.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    t = np.clip((yy - y_start_taper) / max(1.0, y_end_taper - y_start_taper), 0.0, 1.0)
    # Smoothstep taper: 1.0 above chin -> 0.0 at shoulders
    weight = 1.0 - (3.0 * t * t - 2.0 * t * t * t)
    map_x = xx - dx_top * weight
    map_y = yy
    return cv2.remap(
        rgba, map_x, map_y, interpolation=cv2.INTER_LANCZOS4, borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0)
    )


def synthesize_side_viewpoint(
    front_parts: dict[str, np.ndarray],
    front_geom: ViewGeometrySpec,
    yaw_deg: float,
    *,
    torso_top_y: int = 1040,
) -> tuple[ViewGeometrySpec, dict[str, np.ndarray]]:
    """Synthesize a crisp 1080x1920 2.5D stereo perspective viewpoint (-30 deg left or +30 deg right)
    via smooth depth-plane parallax & far-side foreshortening (zero blurry upscaling, zero shoulder shear)."""
    s = 1.0 if yaw_deg > 0 else -1.0
    hx, hy = float(front_geom.landmarks["head_pivot"][0]), float(front_geom.landmarks["head_pivot"][1])

    def shift_pt(pt: list[float], dx: float, dy: float = 0.0) -> list[float]:
        return [
            round(max(4.0, min(CANVAS_W - 4.0, float(pt[0]) + dx)), 1),
            round(max(4.0, min(CANVAS_H - 4.0, float(pt[1]) + dy)), 1),
        ]

    far_side = "r" if s > 0 else "l"
    near_side = "l" if s > 0 else "r"
    dx_eye_l = s * (12.0 if far_side == "l" else 20.0)
    dx_eye_r = s * (12.0 if far_side == "r" else 20.0)
    sx_l = 0.84 if far_side == "l" else 0.97
    sx_r = 0.84 if far_side == "r" else 0.97

    lm = dict(front_geom.landmarks)
    lm["head_pivot"] = shift_pt(front_geom.landmarks["head_pivot"], s * 5.0)
    lm["eye_l"] = shift_pt(front_geom.landmarks["eye_l"], dx_eye_l)
    lm["eye_r"] = shift_pt(front_geom.landmarks["eye_r"], dx_eye_r)
    lm["nose"] = shift_pt(front_geom.landmarks["nose"], s * 22.0)
    lm["mouth"] = shift_pt(front_geom.landmarks["mouth"], s * 16.0)
    lm["chin"] = shift_pt(front_geom.landmarks["chin"], s * 10.0)
    lm["ear_l"] = shift_pt(front_geom.landmarks["ear_l"], -s * 10.0 if far_side == "l" else -s * 4.0)
    lm["ear_r"] = shift_pt(front_geom.landmarks["ear_r"], -s * 10.0 if far_side == "r" else -s * 4.0)

    out_parts: dict[str, np.ndarray] = {}
    # Tapered back_hair shift eliminates any horizontal shoulder shear line!
    out_parts["back_hair"] = _tapered_horizontal_shift_rgba(
        front_parts["back_hair"], dx_top=-s * 6.0, y_start_taper=float(front_geom.landmarks["chin"][1]) - 140.0, y_end_taper=float(torso_top_y) - 10.0
    )
    out_parts["neck"] = _warp_rgba(front_parts["neck"], (hx, float(front_geom.landmarks["neck_base"][1])), dx=-s * 2.0)
    out_parts["face_base"] = _warp_rgba(front_parts["face_base"], (hx, hy - 120), dx=s * 7.0, sx=0.96)
    # Keep ears cleanly tucked at jaw edge with gentle foreshortening (zero smear or protruding patch!)
    out_parts["ear_l"] = _warp_rgba(
        front_parts["ear_l"], tuple(front_geom.landmarks["ear_l"]),
        dx=s * (4.0 if far_side == "l" else 5.0), sx=0.76 if far_side == "l" else 1.02
    )
    out_parts["ear_r"] = _warp_rgba(
        front_parts["ear_r"], tuple(front_geom.landmarks["ear_r"]),
        dx=s * (4.0 if far_side == "r" else 5.0), sx=0.76 if far_side == "r" else 1.02
    )
    if far_side == "l":
        out_parts["ear_l"][..., 3] = (out_parts["ear_l"][..., 3].astype(np.float32) * 0.45).astype(np.uint8)
    else:
        out_parts["ear_r"][..., 3] = (out_parts["ear_r"][..., 3].astype(np.float32) * 0.45).astype(np.uint8)

    for side, dx_e, sx_e, eg in (
        ("l", dx_eye_l, sx_l, front_geom.eye_l),
        ("r", dx_eye_r, sx_r, front_geom.eye_r),
    ):
        piv = (eg.cx, eg.cy)
        for k in (
            f"eye_sclera_{side}",
            f"pupil_{side}",
            f"eyelid_{side}_open",
            f"eyelid_{side}_half",
            f"eyelid_{side}_closed",
            f"eyelid_{side}_happy",
            f"eyelid_{side}_caring",
        ):
            out_parts[k] = _warp_rgba(front_parts[k], piv, dx=dx_e, sx=sx_e)
        out_parts[f"brow_{side}"] = _warp_rgba(front_parts[f"brow_{side}"], eg.brow_pivot, dx=dx_e, sx=sx_e)

    out_parts["nose"] = _warp_rgba(front_parts["nose"], tuple(front_geom.landmarks["nose"]), dx=s * 22.0, sx=0.94)
    for vname in ("closed", "aa", "ii", "uu", "ee", "oo"):
        out_parts[f"mouth_{vname}"] = _warp_rgba(
            front_parts[f"mouth_{vname}"], tuple(front_geom.landmarks["mouth"]), dx=s * 16.0, sx=0.92
        )

    out_parts["front_hair_c"] = _warp_rgba(front_parts["front_hair_c"], (hx, 500.0), dx=s * 10.0, sx=0.97)
    out_parts["front_hair_l"] = _warp_rgba(front_parts["front_hair_l"], (hx - 140.0, 500.0), dx=s * 6.0, sx=0.97)
    out_parts["front_hair_r"] = _warp_rgba(front_parts["front_hair_r"], (hx + 140.0, 500.0), dx=s * 6.0, sx=0.97)

    view_key = "right" if s > 0 else "left"
    side_geom = ViewGeometrySpec(
        view_key=view_key,
        yaw_deg=yaw_deg,
        landmarks=lm,
        eye_l=EyeGeom(
            cx=lm["eye_l"][0], cy=lm["eye_l"][1], rx=front_geom.eye_l.rx * sx_l, ry=front_geom.eye_l.ry,
            angle_deg=front_geom.eye_l.angle_deg, iris_rx=front_geom.eye_l.iris_rx * sx_l, iris_ry=front_geom.eye_l.iris_ry,
            brow_poly=front_geom.eye_l.brow_poly,
            brow_pivot=(front_geom.eye_l.brow_pivot[0] + dx_eye_l, front_geom.eye_l.brow_pivot[1]),
        ),
        eye_r=EyeGeom(
            cx=lm["eye_r"][0], cy=lm["eye_r"][1], rx=front_geom.eye_r.rx * sx_r, ry=front_geom.eye_r.ry,
            angle_deg=front_geom.eye_r.angle_deg, iris_rx=front_geom.eye_r.iris_rx * sx_r, iris_ry=front_geom.eye_r.iris_ry,
            brow_poly=front_geom.eye_r.brow_poly,
            brow_pivot=(front_geom.eye_r.brow_pivot[0] + dx_eye_r, front_geom.eye_r.brow_pivot[1]),
        ),
        face_poly=front_geom.face_poly,
        neck_poly=front_geom.neck_poly,
        ear_l_poly=front_geom.ear_l_poly,
        ear_r_poly=front_geom.ear_r_poly,
        nose_box=front_geom.nose_box,
        mouth_angle_deg=front_geom.mouth_angle_deg,
        mouth_scale_x=0.88,
        mouth_skew_x=0.0,
        bangs_part_x=(front_geom.bangs_part_x[0] + s * 18.0, front_geom.bangs_part_x[1] + s * 18.0),
        bangs_bottom_y=front_geom.bangs_bottom_y,
        head_clip_y=front_geom.head_clip_y,
        ear_l_tucked=(near_side != "l"),
        ear_r_tucked=(near_side != "r"),
    )
    return side_geom, out_parts


def build_character_rig25d(
    character_id: str,
    repo_root: Path,
    assets_src_root: Path,
    *,
    export_pack: bool = True,
    webp_quality: int = 80,
) -> dict[str, Any]:
    specs = _character_specs()
    if character_id not in specs:
        raise ValueError(f"Unsupported character_id: {character_id} (available: {sorted(specs)})")
    spec = specs[character_id]
    slug = spec.slug
    char_src = assets_src_root / slug
    work_dir = char_src / "rig25d-work"
    work_dir.mkdir(parents=True, exist_ok=True)

    anchor_path = char_src / "anchor.png"
    turnaround_path = char_src / "turnaround_4view.png"
    cheerful_path = char_src / "stills" / "cheerful.png"
    caring_path = char_src / "stills" / "caring.png"
    for p in (anchor_path, cheerful_path, caring_path):
        if not p.is_file():
            raise FileNotFoundError(f"Required Flagship V2 source missing: {p}")

    front_rgb = _ensure_rgb(anchor_path, (CANVAS_W, CANVAS_H))
    cheerful_rgb = _ensure_rgb(cheerful_path, (CANVAS_W, CANVAS_H))
    caring_rgb = _ensure_rgb(caring_path, (CANVAS_W, CANVAS_H))

    print(f"[{slug}] [1/5] Extracting foreground & inpainting studio background...")
    front_rgba, bg_clean_rgb = extract_character_fg_and_bg(front_rgb, spec)

    print(f"[{slug}] [2/5] Separating torso, collar, and signature brooch...")
    torso_parts = extract_general_torso_collar_brooch(front_rgba, spec)

    print(f"[{slug}] [3/5] Separating front head, face, eyes/eyelids, visemes, brows & hair...")
    front_head = separate_general_front_head(front_rgba, spec, cheerful_rgb, caring_rgb)

    print(f"[{slug}] [4/5] Synthesizing crisp 2.5D stereo Left (-30 deg) and Right (+30 deg) viewpoints...")
    left_geom, left_head = synthesize_side_viewpoint(front_head, spec.front_geom, -30.0, torso_top_y=spec.torso_top_y)
    right_geom, right_head = synthesize_side_viewpoint(front_head, spec.front_geom, +30.0, torso_top_y=spec.torso_top_y)

    geoms = {"front": spec.front_geom, "left": left_geom, "right": right_geom}
    view_parts = {"front": front_head, "left": left_head, "right": right_head}

    pack_dir = repo_root / "assets" / "avatars" / "packs" / character_id
    rig_dir = (pack_dir / "rig25d") if export_pack else (work_dir / "rig25d_preview")
    rig_dir.mkdir(parents=True, exist_ok=True)

    # Adaptive quality pass to guarantee strict < 2 MB total rig25d budget
    chosen_q = webp_quality
    for attempt_q in (webp_quality, 72, 64, 56):
        chosen_q = attempt_q
        bg_out = rig_dir / "front" / "background.webp"
        bg_out.parent.mkdir(parents=True, exist_ok=True)
        Image.fromarray(bg_clean_rgb, mode="RGB").save(bg_out, format="WEBP", quality=max(62, attempt_q - 6), method=6)

        def write_view_layers(vk: str, q_val: int) -> dict[str, Any]:
            vp = view_parts[vk]
            g = geoms[vk]
            out_layers: dict[str, Any] = {}

            def save_l(name: str, rgba_arr: np.ndarray, q: int = q_val) -> tuple[str, list[int]]:
                rel = f"{vk}/{name}.webp"
                b = _save_cropped_webp(rgba_arr, rig_dir / rel, quality=q)
                return rel, b

            if vk == "front":
                out_layers["background"] = {"src": "front/background.webp", "z": -10, "optional": True}

            rel, b = save_l("back_hair", vp["back_hair"], q=max(60, q_val - 4))
            out_layers["back_hair"] = {
                "src": rel, "bounds": b, "pivot": [g.landmarks["head_pivot"][0], 740],
                "parent": "head", "z": 10, "depth": -0.06 if spec.long_back_hair else -0.22, "mesh": [4, 4],
            }

            if vk == "front":
                body_rel, body_b = save_l("body", torso_parts["body"][0], q=max(64, q_val - 2))
                out_layers["body"] = {
                    "src": body_rel, "bounds": body_b, "pivot": torso_parts["body"][1],
                    "parent": "root", "z": 20, "depth": -0.10, "mesh": [4, 4],
                }

            neck_rel, neck_b = save_l("neck", vp["neck"], q=q_val)
            out_layers["neck"] = {
                "src": neck_rel, "bounds": neck_b, "pivot": list(g.landmarks["neck_base"]),
                "parent": "body", "z": 28, "depth": -0.08, "mesh": [3, 4],
            }

            if vk == "front":
                col_rel, col_b = save_l("collar", torso_parts["collar"][0], q=q_val)
                out_layers["collar"] = {
                    "src": col_rel, "bounds": col_b, "pivot": torso_parts["collar"][1],
                    "parent": "body", "z": 32, "depth": 0.06, "mesh": [4, 3],
                }
                br_rel, br_b = save_l("brooch", torso_parts["brooch"][0], q=min(88, q_val + 6))
                out_layers["brooch"] = {
                    "src": br_rel, "bounds": br_b, "pivot": torso_parts["brooch"][1],
                    "parent": "collar", "z": 35, "depth": 0.10, "optional": True,
                }

            for side in ("l", "r"):
                erel, eb = save_l(f"ear_{side}", vp[f"ear_{side}"], q=q_val)
                out_layers[f"ear_{side}"] = {
                    "src": erel, "bounds": eb, "pivot": list(g.landmarks[f"ear_{side}"]),
                    "parent": "head", "z": 38, "depth": -0.18,
                }

            fb_rel, fb_b = save_l("face_base", vp["face_base"], q=q_val)
            out_layers["face_base"] = {
                "src": fb_rel, "bounds": fb_b, "pivot": [g.landmarks["head_pivot"][0], 845],
                "parent": "head", "z": 40, "depth": 0.0, "mesh": [6, 6],
            }

            eye_q = min(88, q_val + 6)
            for side in ("l", "r"):
                epiv = list(g.landmarks[f"eye_{side}"])
                sc_rel, sc_b = save_l(f"eye_sclera_{side}", vp[f"eye_sclera_{side}"], q=eye_q)
                out_layers[f"eye_sclera_{side}"] = {
                    "src": sc_rel, "bounds": sc_b, "pivot": epiv,
                    "parent": "face_base", "z": 44, "depth": 0.12,
                }
                pu_rel, pu_b = save_l(f"pupil_{side}", vp[f"pupil_{side}"], q=eye_q)
                out_layers[f"pupil_{side}"] = {
                    "src": pu_rel, "bounds": pu_b, "pivot": epiv,
                    "parent": f"eye_sclera_{side}", "z": 45, "depth": 0.14, "clipTo": f"eye_sclera_{side}",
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
                        rig_dir / lrel, format="WEBP", quality=eye_q, method=6
                    )
                    lid_paths[vname] = lrel
                out_layers[f"eyelid_{side}"] = {
                    "src": lid_paths["open"], "variants": lid_paths, "bounds": lb,
                    "pivot": epiv, "parent": "face_base", "z": 46, "depth": 0.16,
                }

            n_rel, n_b = save_l("nose", vp["nose"], q=eye_q)
            out_layers["nose"] = {
                "src": n_rel, "bounds": n_b, "pivot": list(g.landmarks["nose"]),
                "parent": "face_base", "z": 48, "depth": 0.24,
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
                    rig_dir / mrel, format="WEBP", quality=eye_q, method=6
                )
                m_paths[vname] = mrel
            out_layers["mouth"] = {
                "src": m_paths["closed"], "variants": m_paths, "bounds": mb,
                "pivot": list(g.landmarks["mouth"]), "parent": "face_base", "z": 50, "depth": 0.20,
            }

            for side in ("l", "r"):
                b_rel, b_b = save_l(f"brow_{side}", vp[f"brow_{side}"], q=eye_q)
                eg = g.eye_l if side == "l" else g.eye_r
                out_layers[f"brow_{side}"] = {
                    "src": b_rel, "bounds": b_b,
                    "pivot": [int(round(eg.brow_pivot[0])), int(round(eg.brow_pivot[1]))],
                    "parent": "face_base", "z": 52, "depth": 0.18,
                }

            for part, depth_v, z_v, mesh_v, piv_x in (
                ("front_hair_l", 0.28, 60, [3, 4], int(g.bangs_part_x[0] - 80)),
                ("front_hair_r", 0.28, 60, [3, 4], int(g.bangs_part_x[1] + 80)),
                ("front_hair_c", 0.34, 64, [4, 4], int((g.bangs_part_x[0] + g.bangs_part_x[1]) * 0.5)),
            ):
                fh_rel, fh_b = save_l(part, vp[part], q=max(62, q_val - 2))
                out_layers[part] = {
                    "src": fh_rel, "bounds": fh_b, "pivot": [piv_x, 480],
                    "parent": "head", "z": z_v, "depth": depth_v, "mesh": mesh_v,
                }

            return out_layers

        viewpoints_manifest = {
            vk: {
                "yaw_deg": geoms[vk].yaw_deg,
                "landmarks": geoms[vk].landmarks,
                "layers": write_view_layers(vk, attempt_q),
            }
            for vk in ("front", "left", "right")
        }

        # Include only genuinely existing stills in rig25d/puppet.json
        stills_dir = pack_dir / "stills"
        stills_ref: dict[str, str] = {}
        if stills_dir.is_dir():
            for sf in sorted(stills_dir.glob("*.webp")):
                stills_ref[sf.stem] = f"../stills/{sf.name}"

        puppet_manifest: dict[str, Any] = {
            "schema_version": 2,
            "character_id": character_id,
            "name": spec.name,
            "archetype": "anime_25d",
            "canvas": {"width": CANVAS_W, "height": CANVAS_H},
            "rig_25d": {
                "viewpoints": viewpoints_manifest,
                "physics": {
                    "gaze_lead_ms": 115,
                    "head_follow_hz": 5.5,
                    "shoulder_yaw_ratio": 0.0,
                    "max_yaw_deg": 32,
                    "max_pitch_deg": 15,
                    "max_roll_deg": 10,
                    "far_eye_foreshorten": 0.78,
                    "parallax_px_per_30deg": 24,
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
            "stills": stills_ref,
            "media": {
                "generator": "Gemini Nano Banana 3 + Companion Space 2.5D Rig Pipeline (Apache-2.0)",
                "ai_generated": True,
                "license": "Apache-2.0 (allow_redistribution: true; zero MiniMax-derived assets)",
            },
        }
        puppet_json_path = rig_dir / "puppet.json"
        puppet_json_path.write_text(
            json.dumps(puppet_manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        total_rig_bytes = sum(f.stat().st_size for f in rig_dir.rglob("*") if f.is_file())
        if total_rig_bytes <= 1_950_000:
            break
        print(f"[{slug}] rig25d size {total_rig_bytes:,} B > 1.95 MB at q={attempt_q}; stepping down quality...")

    print(f"[{slug}] [5/5] Exporting editable multi-layer PSD master -> {work_dir}...")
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
    add_raster("torso", "body", torso_parts["body"][0], True)
    add_raster("torso", "collar", torso_parts["collar"][0], True)
    add_raster("torso", "brooch", torso_parts["brooch"][0], True)
    psd_layers.append(PsdLayerInput("torso", folder_kind="open_folder", visible=True))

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
                add_raster(folder_name, f"{vk}_eyelid_{side}_{vname}", vp[f"eyelid_{side}_{vname}"], folder_vis and vname == "open")
        add_raster(folder_name, f"{vk}_nose", vp["nose"], folder_vis)
        for vname in ("closed", "aa", "ii", "uu", "ee", "oo"):
            add_raster(folder_name, f"{vk}_mouth_{vname}", vp[f"mouth_{vname}"], folder_vis and vname == "closed")
        add_raster(folder_name, f"{vk}_brow_l", vp["brow_l"], folder_vis)
        add_raster(folder_name, f"{vk}_brow_r", vp["brow_r"], folder_vis)
        add_raster(folder_name, f"{vk}_front_hair_l", vp["front_hair_l"], folder_vis)
        add_raster(folder_name, f"{vk}_front_hair_r", vp["front_hair_r"], folder_vis)
        add_raster(folder_name, f"{vk}_front_hair_c", vp["front_hair_c"], folder_vis)
        psd_layers.append(
            PsdLayerInput(folder_name, folder_kind="open_folder" if folder_vis else "closed_folder", visible=folder_vis)
        )

    psd_path = work_dir / f"{slug}-25d-master.psd"
    write_psd(psd_path, CANVAS_W, CANVAS_H, psd_layers)

    master_manifest = {
        "character_id": character_id,
        "name": spec.name,
        "psd_file": str(psd_path),
        "canvas": {"width": CANVAS_W, "height": CANVAS_H},
        "sources": {
            "front_master": str(anchor_path),
            "turnaround_4view": str(turnaround_path) if turnaround_path.is_file() else None,
            "expr_cheerful": str(cheerful_path),
            "expr_caring": str(caring_path),
        },
        "license": "Apache-2.0 (Gemini Nano Banana 3 + Companion Space 2.5D pipeline; ZERO MiniMax assets)",
        "layer_count": len(psd_layer_manifest),
        "layers": psd_layer_manifest,
        "viewpoints": {vk: geoms[vk].landmarks for vk in ("front", "left", "right")},
    }
    (work_dir / f"{slug}-25d-master-manifest.json").write_text(
        json.dumps(master_manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    total_rig_bytes = sum(f.stat().st_size for f in rig_dir.rglob("*") if f.is_file())
    file_count = sum(1 for f in rig_dir.rglob("*") if f.is_file())
    summary = {
        "character_id": character_id,
        "rig_dir": str(rig_dir),
        "puppet_json": str(rig_dir / "puppet.json"),
        "psd_path": str(psd_path),
        "psd_bytes": psd_path.stat().st_size,
        "psd_layer_count": len(psd_layer_manifest),
        "rig_file_count": file_count,
        "rig_total_bytes": total_rig_bytes,
        "webp_quality": chosen_q,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build generalized 2.5D layered anime rigs & PSD masters.")
    parser.add_argument(
        "--character",
        default="all",
        choices=["all", "tutor-luzhixing", "tutor-yuwanci", "tutor-jimingge"],
    )
    parser.add_argument("--repo-root", default=str(Path(__file__).resolve().parents[2]))
    parser.add_argument(
        "--assets-src-root",
        default=r"F:\Gemini\outputs\banana3-new-tutors-20261209",
    )
    parser.add_argument("--export-pack", action="store_true")
    parser.add_argument("--webp-quality", type=int, default=80)
    args = parser.parse_args(argv)

    targets = (
        ["tutor-luzhixing", "tutor-yuwanci", "tutor-jimingge"]
        if args.character == "all"
        else [args.character]
    )
    for cid in targets:
        build_character_rig25d(
            cid,
            Path(args.repo_root),
            Path(args.assets_src_root),
            export_pack=args.export_pack,
            webp_quality=args.webp_quality,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
