#!/usr/bin/env python3
"""Validate layered puppet packs (`puppet.json` + RGBA layers + stills + size budget).

Usage:
  python tools/puppet/validate_puppet.py <puppet_dir> [--max-bytes 2097152] [--strict] [--json]
"""

from __future__ import annotations

import argparse
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, UnidentifiedImageError

VALID_LAYER_ID_RE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
REQUIRED_BASE_LAYERS = ("body", "head", "eyes_open", "eyes_closed")
VALID_ACTIONS = frozenset({
    "celebrate",
    "comfort",
    "curious",
    "ack",
    "hint",
    "greet",
    "farewell",
    "transform",
    "sleepy",
})
VALID_STILL_SLOTS = frozenset({
    "cheerful",
    "caring",
    "curious",
    "focused",
    "playful",
    "thinking",
    "praise",
})
ALLOWED_IMAGE_SUFFIXES = frozenset({".webp", ".png"})
DEFAULT_MAX_PACK_BYTES = 2 * 1024 * 1024  # 2 MB hard budget per puppet

# Guard against accidental franchise infringement tokens inside character metadata.
_FORBIDDEN_FRANCHISE_TOKENS = (
    "\u5965\u7279",  # banned tokusatsu prefix
    "ultraman",
    "tsuburaya",
    "m78",
)


@dataclass
class ValidationReport:
    puppet_dir: str
    ok: bool = True
    total_bytes: int = 0
    max_bytes: int = DEFAULT_MAX_PACK_BYTES
    layer_count: int = 0
    still_count: int = 0
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    file_sizes: dict[str, int] = field(default_factory=dict)

    def add_error(self, message: str) -> None:
        self.ok = False
        self.errors.append(message)

    def add_warning(self, message: str) -> None:
        self.warnings.append(message)

    def to_dict(self) -> dict[str, Any]:
        return {
            "puppet_dir": self.puppet_dir,
            "ok": self.ok,
            "total_bytes": self.total_bytes,
            "max_bytes": self.max_bytes,
            "layer_count": self.layer_count,
            "still_count": self.still_count,
            "errors": self.errors,
            "warnings": self.warnings,
            "file_sizes": self.file_sizes,
        }


def _safe_child(root: Path, rel_path: str) -> Path | None:
    if not isinstance(rel_path, str) or not rel_path.strip():
        return None
    normalized = rel_path.replace("\\", "/").strip()
    if normalized.startswith("/") or ":" in normalized or ".." in Path(normalized).parts:
        return None
    resolved_root = root.resolve()
    candidate = (root / normalized).resolve()
    if not candidate.is_relative_to(resolved_root):
        return None
    return candidate


def _check_parent_cycles(layers: list[dict[str, Any]], report: ValidationReport) -> None:
    by_id = {layer["id"]: layer for layer in layers if isinstance(layer.get("id"), str)}
    for lid in by_id:
        visited: set[str] = set()
        cursor: str | None = lid
        while cursor is not None:
            if cursor in visited:
                report.add_error(f"Cycle detected in layer parent hierarchy involving '{lid}'")
                break
            visited.add(cursor)
            parent = by_id[cursor].get("parent")
            if parent is None:
                break
            if not isinstance(parent, str) or parent not in by_id:
                report.add_error(f"Layer '{cursor}' references unknown parent '{parent}'")
                break
            cursor = parent


def _inspect_image(
    path: Path,
    expected_size: tuple[int, int],
    *,
    require_transparency: bool,
    label: str,
    report: ValidationReport,
) -> None:
    if path.suffix.lower() not in ALLOWED_IMAGE_SUFFIXES:
        report.add_error(f"{label}: unsupported image extension '{path.suffix}' (use .webp or .png)")
        return
    try:
        with Image.open(path) as img:
            width, height = img.size
            if (width, height) != expected_size:
                report.add_error(
                    f"{label}: dimensions {width}x{height} do not match canvas {expected_size[0]}x{expected_size[1]}"
                )
            if require_transparency:
                if "A" not in img.getbands():
                    report.add_error(f"{label}: missing alpha channel (must be RGBA transparent layer)")
                    return
                alpha = np.asarray(img.getchannel("A"), dtype=np.uint8)
                total = alpha.size
                transparent_ratio = float(np.count_nonzero(alpha < 16)) / max(1, total)
                opaque_ratio = float(np.count_nonzero(alpha >= 16)) / max(1, total)
                if transparent_ratio < 0.05:
                    report.add_error(
                        f"{label}: insufficient transparency ({transparent_ratio:.1%} transparent; expected >= 5%)"
                    )
                if opaque_ratio < 0.0005:
                    report.add_error(
                        f"{label}: layer appears completely empty ({opaque_ratio:.3%} visible pixels)"
                    )
    except (UnidentifiedImageError, OSError) as exc:
        report.add_error(f"{label}: unreadable image ({exc})")


def _check_originality_text(text: str, source_label: str, report: ValidationReport) -> None:
    lowered = text.lower()
    for token in _FORBIDDEN_FRANCHISE_TOKENS:
        if token in lowered:
            report.add_error(
                f"{source_label}: contains forbidden franchise token {token!r}"
            )


def validate_puppet_dir(
    puppet_dir: Path | str,
    *,
    max_bytes: int = DEFAULT_MAX_PACK_BYTES,
    strict: bool = False,
) -> ValidationReport:
    root = Path(puppet_dir)
    report = ValidationReport(puppet_dir=str(root), max_bytes=max_bytes)

    if not root.is_dir():
        report.add_error(f"Puppet directory does not exist: {root}")
        return report

    # Calculate total pack disk budget (< 2 MB)
    total_bytes = 0
    for file in sorted(root.rglob("*")):
        if file.is_file():
            size = file.stat().st_size
            rel = file.relative_to(root).as_posix()
            report.file_sizes[rel] = size
            total_bytes += size
    report.total_bytes = total_bytes
    if total_bytes > max_bytes:
        report.add_error(
            f"Total puppet pack size {total_bytes:,} bytes exceeds budget of {max_bytes:,} bytes"
        )

    puppet_json = root / "puppet.json"
    if not puppet_json.is_file():
        report.add_error("Missing required puppet.json")
        return report

    raw_text = puppet_json.read_text(encoding="utf-8-sig")
    _check_originality_text(raw_text, "puppet.json", report)
    manifest_json = root / "manifest.json"
    if manifest_json.is_file():
        _check_originality_text(
            manifest_json.read_text(encoding="utf-8-sig"), "manifest.json", report
        )

    try:
        data = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        report.add_error(f"puppet.json is not valid JSON: {exc}")
        return report

    if not isinstance(data, dict):
        report.add_error("puppet.json root must be a JSON object")
        return report

    if data.get("schema_version") != 1:
        report.add_error(f"Unsupported schema_version: {data.get('schema_version')!r} (expected 1)")

    # Canvas validation
    canvas = data.get("canvas")
    if not isinstance(canvas, dict):
        report.add_error("Missing or invalid 'canvas' object")
        return report
    cw = canvas.get("width")
    ch = canvas.get("height")
    if not isinstance(cw, int) or not isinstance(ch, int) or cw < 256 or ch < 256 or cw > 4096 or ch > 4096:
        report.add_error(f"Invalid canvas dimensions: {cw}x{ch} (must be integers in 256..4096)")
        return report
    ratio = cw / ch
    if not (0.50 <= ratio <= 0.80):
        report.add_warning(f"Unusual portrait aspect ratio {cw}x{ch} ({ratio:.3f}); expected 9:16 or 3:4")

    # Layers validation
    layers = data.get("layers")
    if not isinstance(layers, list) or not layers:
        report.add_error("'layers' must be a non-empty list")
        return report

    seen_ids: set[str] = set()
    valid_layers: list[dict[str, Any]] = []
    for idx, layer in enumerate(layers):
        if not isinstance(layer, dict):
            report.add_error(f"layers[{idx}] must be an object")
            continue
        lid = layer.get("id")
        if not isinstance(lid, str) or not VALID_LAYER_ID_RE.match(lid):
            report.add_error(f"layers[{idx}]: invalid layer id {lid!r} (must match {VALID_LAYER_ID_RE.pattern})")
            continue
        if lid in seen_ids:
            report.add_error(f"Duplicate layer id '{lid}'")
            continue
        seen_ids.add(lid)
        valid_layers.append(layer)

        z = layer.get("z")
        if not isinstance(z, int):
            report.add_error(f"Layer '{lid}': 'z' must be an integer")

        pivot = layer.get("pivot")
        if pivot is not None:
            if (
                not isinstance(pivot, list)
                or len(pivot) != 2
                or not all(isinstance(v, (int, float)) for v in pivot)
            ):
                report.add_error(f"Layer '{lid}': 'pivot' must be [x, y] numbers")
            else:
                px, py = float(pivot[0]), float(pivot[1])
                if not (0 <= px <= cw and 0 <= py <= ch):
                    report.add_error(
                        f"Layer '{lid}': pivot [{px}, {py}] is outside canvas bounds 0..{cw} x 0..{ch}"
                    )

        src = layer.get("src")
        target = _safe_child(root, src) if isinstance(src, str) else None
        if target is None or not target.is_file():
            report.add_error(f"Layer '{lid}': missing or invalid src file {src!r}")
        else:
            is_bg = layer.get("role") == "background" or lid == "background"
            _inspect_image(
                target,
                (cw, ch),
                require_transparency=not is_bg,
                label=f"layer '{lid}' ({src})",
                report=report,
            )

    report.layer_count = len(valid_layers)
    for req_id in REQUIRED_BASE_LAYERS:
        if req_id not in seen_ids:
            report.add_error(f"Missing required base layer '{req_id}'")

    _check_parent_cycles(valid_layers, report)

    # Motion validation
    motion = data.get("motion")
    if not isinstance(motion, dict):
        report.add_error("Missing or invalid 'motion' object")
    else:
        breathe_hz = motion.get("breathe_hz")
        breathe_amp = motion.get("breathe_amp")
        squash_max = motion.get("squash_max")
        bounce_px = motion.get("bounce_px")
        blink = motion.get("blink_interval_s")
        if not isinstance(breathe_hz, (int, float)) or not (0.05 <= float(breathe_hz) <= 2.0):
            report.add_error(f"motion.breathe_hz out of range: {breathe_hz!r}")
        if not isinstance(breathe_amp, (int, float)) or not (0.0 <= float(breathe_amp) <= 0.15):
            report.add_error(f"motion.breathe_amp out of range: {breathe_amp!r}")
        if not isinstance(squash_max, (int, float)) or not (0.0 <= float(squash_max) <= 0.30):
            report.add_error(f"motion.squash_max out of range: {squash_max!r}")
        if not isinstance(bounce_px, (int, float)) or not (0.0 <= float(bounce_px) <= 120.0):
            report.add_error(f"motion.bounce_px out of range: {bounce_px!r}")
        if (
            not isinstance(blink, list)
            or len(blink) != 2
            or not all(isinstance(v, (int, float)) for v in blink)
            or not (0.5 <= float(blink[0]) <= float(blink[1]) <= 20.0)
        ):
            report.add_error(f"motion.blink_interval_s invalid: {blink!r}")

    # Actions validation
    actions = data.get("actions")
    if not isinstance(actions, dict):
        report.add_error("Missing or invalid 'actions' object")
    else:
        for action_name, keyframes in actions.items():
            if action_name not in VALID_ACTIONS:
                msg = f"Unrecognized action name '{action_name}'"
                if strict:
                    report.add_error(msg)
                else:
                    report.add_warning(msg)
            if not isinstance(keyframes, list):
                report.add_error(f"actions.{action_name} must be a list of keyframes")
                continue
            for k_idx, kf in enumerate(keyframes):
                if not isinstance(kf, dict):
                    report.add_error(f"actions.{action_name}[{k_idx}] must be an object")
                    continue
                t_val = kf.get("t")
                if not isinstance(t_val, (int, float)) or not (0.0 <= float(t_val) <= 1.0):
                    report.add_error(f"actions.{action_name}[{k_idx}].t must be in [0, 1]")
                target_layer = kf.get("layer")
                if target_layer is not None and target_layer != "root" and target_layer not in seen_ids:
                    report.add_error(
                        f"actions.{action_name}[{k_idx}] references unknown layer '{target_layer}'"
                    )

    # Stills validation
    stills = data.get("stills")
    if stills is not None:
        if not isinstance(stills, dict):
            report.add_error("'stills' must be an object mapping still slot -> relative path")
        else:
            for slot, rel in stills.items():
                if slot not in VALID_STILL_SLOTS:
                    report.add_error(f"Unknown still slot '{slot}' in puppet.json")
                    continue
                target = _safe_child(root, rel) if isinstance(rel, str) else None
                if target is None or not target.is_file():
                    report.add_error(f"Still '{slot}': missing or invalid file {rel!r}")
                else:
                    _inspect_image(
                        target,
                        (cw, ch),
                        require_transparency=False,
                        label=f"still '{slot}' ({rel})",
                        report=report,
                    )
                    report.still_count += 1

    # Anchor validation when present
    anchor_file = root / "anchor.webp"
    if anchor_file.is_file():
        _inspect_image(
            anchor_file,
            (cw, ch),
            require_transparency=False,
            label="anchor.webp",
            report=report,
        )
    elif strict:
        report.add_error("Strict mode requires anchor.webp in puppet directory")

    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate a Companion Space layered puppet directory.")
    parser.add_argument("puppet_dir", help="Path to puppet directory containing puppet.json")
    parser.add_argument("--max-bytes", type=int, default=DEFAULT_MAX_PACK_BYTES, help="Max total size in bytes")
    parser.add_argument("--strict", action="store_true", help="Enable strict schema and anchor checks")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Print machine-readable JSON output")
    args = parser.parse_args(argv)

    report = validate_puppet_dir(args.puppet_dir, max_bytes=args.max_bytes, strict=args.strict)
    if args.as_json:
        print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2))
    else:
        status = "PASS" if report.ok else "FAIL"
        mb = report.total_bytes / (1024 * 1024)
        print(
            f"[{status}] {report.puppet_dir} — {report.layer_count} layers, "
            f"{report.still_count} stills, {report.total_bytes:,} bytes ({mb:.2f} MB)"
        )
        for warning in report.warnings:
            print(f"  WARN: {warning}")
        for err in report.errors:
            print(f"  ERROR: {err}")
    return 0 if report.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
