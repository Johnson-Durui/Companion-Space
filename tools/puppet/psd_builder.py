#!/usr/bin/env python3
"""Pure-Python Adobe Photoshop (.psd) multi-layer RGBA writer for Companion Space 2.5D rigs.

Exports standard Photoshop PSD v1 (8-bit RGB+Alpha, PackBits RLE compressed) with:
- Full RGBA layer records with tight bounding boxes, opacity, visibility, and Unicode names (`luni`)
- Optional hierarchical layer groups (`lsct` section dividers)
- Pre-composited merged RGB/RGBA preview image so OS thumbnails, Photoshop, Clip Studio Paint,
  Krita, GIMP, and `psd-tools` open the file cleanly with all editable layers intact.

Apache-2.0 — zero GPL or proprietary dependencies (uses only Python stdlib, NumPy, and Pillow).
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

import numpy as np
from PIL import Image


@dataclass(frozen=True)
class PsdLayerInput:
    """Single raster RGBA layer or folder marker to embed in a PSD file."""

    name: str
    image: Image.Image | None = None
    offset: tuple[int, int] = (0, 0)  # (x, y) top-left on canvas
    visible: bool = True
    opacity: int = 255  # 0..255
    folder_kind: str | None = None  # "open_folder" | "closed_folder" | "divider" | None


def packbits_encode_row(data: bytes) -> bytes:
    """Encode a single scanline using Macintosh PackBits RLE (PSD compression type 1)."""
    n = len(data)
    if n == 0:
        return b""
    out = bytearray()
    i = 0
    while i < n:
        # Check for run of identical bytes (length >= 3)
        run_len = 1
        while i + run_len < n and run_len < 128 and data[i + run_len] == data[i]:
            run_len += 1
        if run_len >= 3:
            out.append((257 - run_len) & 0xFF)
            out.append(data[i])
            i += run_len
            continue

        # Otherwise emit a literal run up to 128 bytes, stopping before a run of >= 3
        lit_start = i
        i += 1
        while i < n and (i - lit_start) < 128:
            if i + 2 < n and data[i] == data[i + 1] == data[i + 2]:
                break
            i += 1
        lit_len = i - lit_start
        out.append(lit_len - 1)
        out.extend(data[lit_start:i])
    return bytes(out)


def _encode_channel_rle(channel_2d: np.ndarray) -> bytes:
    """Encode a 2D uint8 channel array as PSD compression=1 (RLE)."""
    height, width = channel_2d.shape
    if height == 0 or width == 0:
        return struct.pack(">H", 0)
    rows: list[bytes] = []
    counts: list[int] = []
    for y in range(height):
        encoded = packbits_encode_row(channel_2d[y].tobytes())
        rows.append(encoded)
        counts.append(len(encoded))
    header = struct.pack(">H", 1) + struct.pack(f">{height}H", *counts)
    return header + b"".join(rows)


def _pascal_string_padded4(name: str) -> bytes:
    """Encode a Pascal string padded to a multiple of 4 bytes (ASCII fallback)."""
    ascii_bytes = name.encode("ascii", errors="replace")[:255]
    raw = bytes([len(ascii_bytes)]) + ascii_bytes
    pad = (4 - (len(raw) % 4)) % 4
    return raw + (b"\x00" * pad)


def _tagged_block(key: bytes, payload: bytes) -> bytes:
    """Build an 8BIM Additional Layer Information tagged block (even-byte padded)."""
    if len(payload) % 2 == 1:
        payload = payload + b"\x00"
    return b"8BIM" + key + struct.pack(">I", len(payload)) + payload


def _luni_block(name: str) -> bytes:
    """Unicode layer name tagged block (`luni`)."""
    utf16 = name.encode("utf-16-be")
    # PSD Unicode string: uint32 character count + UTF-16BE units + optional 2-byte NUL
    payload = struct.pack(">I", len(name)) + utf16
    return _tagged_block(b"luni", payload)


def _lsct_block(divider_type: int) -> bytes:
    """Layer section divider tagged block (`lsct`: 1=open folder, 2=closed folder, 3=bounding divider)."""
    payload = struct.pack(">I4s4s", divider_type, b"8BIM", b"norm")
    return _tagged_block(b"lsct", payload)


def _tight_crop_rgba(
    img: Image.Image, offset: tuple[int, int], canvas_w: int, canvas_h: int
) -> tuple[np.ndarray, tuple[int, int, int, int]]:
    """Convert layer image to clipped tight-cropped RGBA array and (top, left, bottom, right)."""
    rgba = np.asarray(img.convert("RGBA"), dtype=np.uint8)
    lh, lw = rgba.shape[:2]
    ox, oy = int(offset[0]), int(offset[1])

    # Clip layer to canvas rectangle [0, canvas_w) x [0, canvas_h)
    x0 = max(0, ox)
    y0 = max(0, oy)
    x1 = min(canvas_w, ox + lw)
    y1 = min(canvas_h, oy + lh)
    if x1 <= x0 or y1 <= y0:
        return np.zeros((0, 0, 4), dtype=np.uint8), (0, 0, 0, 0)

    clipped = rgba[(y0 - oy) : (y1 - oy), (x0 - ox) : (x1 - ox)]
    alpha = clipped[..., 3]
    ys, xs = np.where(alpha > 0)
    if xs.size == 0:
        return np.zeros((0, 0, 4), dtype=np.uint8), (0, 0, 0, 0)

    ty0, ty1 = int(ys.min()), int(ys.max()) + 1
    tx0, tx1 = int(xs.min()), int(xs.max()) + 1
    sub = clipped[ty0:ty1, tx0:tx1]
    return sub, (y0 + ty0, x0 + tx0, y0 + ty1, x0 + tx1)


def composite_layers_rgba(
    layers: Sequence[PsdLayerInput], width: int, height: int
) -> Image.Image:
    """Alpha-composite visible raster layers bottom-to-top onto a canvas."""
    acc = np.zeros((height, width, 4), dtype=np.float32)
    for layer in layers:
        if layer.folder_kind is not None or layer.image is None or not layer.visible:
            continue
        sub, (top, left, bottom, right) = _tight_crop_rgba(layer.image, layer.offset, width, height)
        if sub.size == 0:
            continue
        src_rgb = sub[..., :3].astype(np.float32) / 255.0
        src_a = (sub[..., 3:4].astype(np.float32) / 255.0) * (max(0, min(255, layer.opacity)) / 255.0)

        dst = acc[top:bottom, left:right]
        dst_rgb = dst[..., :3]
        dst_a = dst[..., 3:4]

        out_a = src_a + dst_a * (1.0 - src_a)
        safe_a = np.where(out_a > 1e-6, out_a, 1.0)
        out_rgb = (src_rgb * src_a + dst_rgb * dst_a * (1.0 - src_a)) / safe_a
        dst[..., :3] = np.where(out_a > 1e-6, out_rgb, 0.0)
        dst[..., 3:4] = out_a
        acc[top:bottom, left:right] = dst

    out_u8 = np.clip(acc * 255.0 + 0.5, 0, 255).astype(np.uint8)
    return Image.fromarray(out_u8, mode="RGBA")


def write_psd(
    output_path: Path | str,
    width: int,
    height: int,
    layers: Sequence[PsdLayerInput],
    *,
    composite_preview: Image.Image | None = None,
) -> Path:
    """Write a multi-layer Adobe Photoshop `.psd` file (layers ordered bottom-to-top).

    To create a group folder containing layers [L1, L2], emit bottom-to-top:
      1. PsdLayerInput("</Layer group>", folder_kind="divider")
      2. L1, L2
      3. PsdLayerInput("Group Name", folder_kind="open_folder")
    """
    out_path = Path(output_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    # 1. File Header (26 bytes): 8BPS, version=1, 6 reserved bytes, channels=4 (RGBA), H, W, depth=8, mode=3 (RGB)
    header = struct.pack(">4sH6sHIIHH", b"8BPS", 1, b"\x00" * 6, 4, height, width, 8, 3)

    # 2. Color Mode Data Section (empty for RGB)
    color_mode_section = struct.pack(">I", 0)

    # 3. Image Resources Section (resolution info 72 DPI so Photoshop displays cleanly)
    res_payload = struct.pack(">IHHIHH", 72 << 16, 1, 1, 72 << 16, 1, 1)
    res_block = b"8BIM" + struct.pack(">H", 1005) + b"\x00\x00" + struct.pack(">I", len(res_payload)) + res_payload
    image_resources_section = struct.pack(">I", len(res_block)) + res_block

    # 4. Layer and Mask Information Section
    layer_records = bytearray()
    channel_image_data = bytearray()

    for layer in layers:
        if layer.folder_kind is not None:
            top = left = bottom = right = 0
            # Folder/divider markers still have 4 empty channel entries (-1, 0, 1, 2)
            encoded_channels: list[tuple[int, bytes]] = [
                (-1, struct.pack(">H", 0)),
                (0, struct.pack(">H", 0)),
                (1, struct.pack(">H", 0)),
                (2, struct.pack(">H", 0)),
            ]
        else:
            if layer.image is None:
                sub = np.zeros((0, 0, 4), dtype=np.uint8)
                top = left = bottom = right = 0
            else:
                sub, (top, left, bottom, right) = _tight_crop_rgba(layer.image, layer.offset, width, height)
            encoded_channels = [
                (-1, _encode_channel_rle(sub[..., 3]) if sub.size else struct.pack(">H", 0)),
                (0, _encode_channel_rle(sub[..., 0]) if sub.size else struct.pack(">H", 0)),
                (1, _encode_channel_rle(sub[..., 1]) if sub.size else struct.pack(">H", 0)),
                (2, _encode_channel_rle(sub[..., 2]) if sub.size else struct.pack(">H", 0)),
            ]

        # Layer rectangle (top, left, bottom, right) + channel count (4)
        layer_records.extend(struct.pack(">iiiiH", top, left, bottom, right, len(encoded_channels)))
        for ch_id, ch_bytes in encoded_channels:
            layer_records.extend(struct.pack(">hI", ch_id, len(ch_bytes)))
            channel_image_data.extend(ch_bytes)

        # Blend mode signature ('8BIM'), blend key ('norm'), opacity, clipping(0), flags, filler(0)
        flags = 0 if layer.visible else 0x02
        if layer.folder_kind is not None:
            flags |= 0x18  # pixel data irrelevant to appearance
        blend_key = b"pass" if layer.folder_kind in ("open_folder", "closed_folder") else b"norm"
        layer_records.extend(
            struct.pack(">4s4sBBBB", b"8BIM", blend_key, max(0, min(255, layer.opacity)), 0, flags, 0)
        )

        # Extra data field: layer mask (0), blending ranges (0), pascal name, tagged blocks (luni + optional lsct)
        extra = bytearray()
        extra.extend(struct.pack(">I", 0))  # mask data length
        extra.extend(struct.pack(">I", 0))  # blending ranges length
        extra.extend(_pascal_string_padded4(layer.name))
        extra.extend(_luni_block(layer.name))
        if layer.folder_kind == "open_folder":
            extra.extend(_lsct_block(1))
        elif layer.folder_kind == "closed_folder":
            extra.extend(_lsct_block(2))
        elif layer.folder_kind == "divider":
            extra.extend(_lsct_block(3))

        layer_records.extend(struct.pack(">I", len(extra)))
        layer_records.extend(extra)

    # Layer info block: negative layer count tells PSD readers the first alpha channel is merged transparency
    layer_info = struct.pack(">h", -len(layers)) + bytes(layer_records) + bytes(channel_image_data)
    if len(layer_info) % 2 == 1:
        layer_info += b"\x00"

    # Global layer mask info (empty = 4 zero bytes)
    layer_and_mask_body = struct.pack(">I", len(layer_info)) + layer_info + struct.pack(">I", 0)
    layer_and_mask_section = struct.pack(">I", len(layer_and_mask_body)) + layer_and_mask_body

    # 5. Image Data Section (merged composite preview, RLE planar R, G, B, A)
    merged = (
        composite_preview.convert("RGBA").resize((width, height), Image.Resampling.LANCZOS)
        if composite_preview is not None
        else composite_layers_rgba(layers, width, height)
    )
    merged_arr = np.asarray(merged, dtype=np.uint8)
    # Planar RLE: compression=1, followed by byte counts for ALL rows of ALL 4 channels, then row data
    all_counts: list[int] = []
    all_rows: list[bytes] = []
    for ch_idx in (0, 1, 2, 3):
        plane = merged_arr[..., ch_idx]
        for y in range(height):
            enc = packbits_encode_row(plane[y].tobytes())
            all_counts.append(len(enc))
            all_rows.append(enc)

    image_data_section = (
        struct.pack(">H", 1)
        + struct.pack(f">{len(all_counts)}H", *all_counts)
        + b"".join(all_rows)
    )

    out_path.write_bytes(
        header + color_mode_section + image_resources_section + layer_and_mask_section + image_data_section
    )
    return out_path
