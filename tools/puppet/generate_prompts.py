#!/usr/bin/env python3
"""Generate layered image prompts for non-anime Companion Space puppet characters.

Supports three original archetypes:
  - plush (毛绒玩偶: tutor-panda 团团, tutor-rabbit 绒绒)
  - hero  (原创面罩英雄: tutor-hero 星盾侠 — strictly excluding all 5 court-listed legacy tokusatsu traits)
  - robot (LED 表情脸小机器人: tutor-robot 滴答)

Usage:
  python tools/puppet/generate_prompts.py [--archetype all|plush|hero|robot] [--out tools/puppet/prompts]
"""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict, dataclass
from pathlib import Path

CANVAS_W = 1080
CANVAS_H = 1920

COMMON_AVOID = (
    "text, letters, watermark, logo, signature, border, frame, UI chrome, extra limbs, "
    "photorealistic human skin, or imitation of any existing copyrighted franchise, toy brand, or studio."
)


@dataclass(frozen=True)
class PuppetCharacterPromptSpec:
    id: str
    slug: str
    name: str
    archetype: str
    role_zh: str
    palette_desc: str
    material_style: str
    silhouette_locks: str
    expression_notes: str
    accessory_desc: str
    originality_notes: str
    layers: tuple[dict[str, object], ...]


PUPPET_SPECS: tuple[PuppetCharacterPromptSpec, ...] = (
    PuppetCharacterPromptSpec(
        id="tutor-panda",
        slug="panda",
        name="团团",
        archetype="plush",
        role_zh="毛绒熊猫伴学伙伴 · 温柔慢拍",
        palette_desc="warm cream-ivory fleece, soft charcoal-espresso limbs and ears, sage-bamboo green knit scarf with golden leaf button",
        material_style="tactile storybook handmade plush illustration, soft matte wool felt texture, subtle running-stitch seams, warm diffused rim lighting",
        silhouette_locks="plump rounded teddy-panda silhouette centered on 1080x1920 grid, symmetrical round plush ears at top-left/right, cozy green knit scarf draped around neck",
        expression_notes="glossy stitched button eyes with dual starlight reflections, warm rosy embroidered cheeks, gentle stitched W-smile, soft curved closed blink arcs",
        accessory_desc="hand-knitted bamboo-green ribbed scarf with short fringed tails and a single wooden-gold bamboo-leaf button",
        originality_notes="100% original Companion Space plush design; distinct cream-espresso wool texture and bamboo-leaf scarf motif",
        layers=(
            {"id": "body", "pivot": [540, 1480], "z": 0, "desc": "plump cream-ivory plush torso with charcoal shoulder trim and soft belly shading, transparent RGBA background"},
            {"id": "arm_l", "pivot": [355, 1180], "z": 1, "desc": "left charcoal-espresso rounded plush paw resting gently, transparent RGBA background"},
            {"id": "arm_r", "pivot": [725, 1180], "z": 1, "desc": "right charcoal-espresso rounded plush paw positioned for waving and hints, transparent RGBA background"},
            {"id": "accessory", "pivot": [540, 1080], "z": 2, "desc": "knitted bamboo-green ribbed scarf with golden bamboo-leaf button, transparent RGBA background"},
            {"id": "head", "pivot": [540, 960], "z": 3, "desc": "round cream-ivory plush panda head with soft teardrop espresso eye patches, cocoa button nose, rosy cheek puffs, no eyes or mouth drawn"},
            {"id": "ear_l", "pivot": [370, 560], "z": 2, "desc": "fluffy charcoal-espresso left round panda ear with subtle warm rim highlight"},
            {"id": "ear_r", "pivot": [710, 560], "z": 2, "desc": "fluffy charcoal-espresso right round panda ear with subtle warm rim highlight"},
            {"id": "eyes_open", "pivot": [540, 770], "z": 4, "desc": "glossy dark button-stitch eyes with twin starlight catchlights"},
            {"id": "eyes_closed", "pivot": [540, 770], "z": 4, "desc": "gentle downward-curved embroidered blink eyelashes"},
            {"id": "mouth_open", "pivot": [540, 890], "z": 4, "desc": "cheerful rounded plush speaking mouth with soft berry inner tint"},
        ),
    ),
    PuppetCharacterPromptSpec(
        id="tutor-rabbit",
        slug="rabbit",
        name="绒绒",
        archetype="plush",
        role_zh="毛绒兔子伴学伙伴 · 细心倾听",
        palette_desc="vanilla-cream velvet fur, blush-apricot inner ears, warm pastel apricot-coral ribbed knit sweater with cream collar",
        material_style="storybook handmade linen-plush illustration, velvety fleece grain, delicate embroidery stitching, soft studio daylight",
        silhouette_locks="soft oval bunny head with two long expressive floppy plush ears (left ear gently perked with curved tip, right ear adorably folded), cozy knit sweater torso",
        expression_notes="warm amber-chestnut glossy eyes with bright sparkle highlights, tiny embroidered Y-shaped pink nose, rosy peach cheek puffs",
        accessory_desc="scalloped cream Peter Pan knit collar with a tiny embroidered golden-apricot clover brooch",
        originality_notes="100% original Companion Space plush bunny with asymmetric floppy ear silhouette and knit clover sweater",
        layers=(
            {"id": "body", "pivot": [540, 1480], "z": 0, "desc": "plush bunny torso wearing pastel apricot-coral ribbed knit sweater, transparent RGBA background"},
            {"id": "arm_l", "pivot": [365, 1185], "z": 1, "desc": "left cream plush paw peeking from coral knit sweater cuff"},
            {"id": "arm_r", "pivot": [715, 1185], "z": 1, "desc": "right cream plush paw peeking from coral knit sweater cuff"},
            {"id": "accessory", "pivot": [540, 1075], "z": 2, "desc": "scalloped cream knit collar with tiny golden clover brooch"},
            {"id": "head", "pivot": [540, 965], "z": 3, "desc": "plump vanilla-cream plush rabbit head with tiny pink Y-nose and rosy cheeks, no eyes or mouth"},
            {"id": "ear_l", "pivot": [430, 580], "z": 2, "desc": "long velvet bunny left ear gently perked with blush-pink inner lining"},
            {"id": "ear_r", "pivot": [650, 580], "z": 2, "desc": "long velvet bunny right ear softly folded at top with blush-pink inner lining"},
            {"id": "eyes_open", "pivot": [540, 795], "z": 4, "desc": "big warm chestnut-amber plush eyes with starry twin highlights"},
            {"id": "eyes_closed", "pivot": [540, 795], "z": 4, "desc": "soft smiling closed curved lashes"},
            {"id": "mouth_open", "pivot": [540, 905], "z": 4, "desc": "warm oval embroidered talking mouth"},
        ),
    ),
    PuppetCharacterPromptSpec(
        id="tutor-hero",
        slug="hero",
        name="星盾侠",
        archetype="hero",
        role_zh="原创面罩英雄导师 · 勇敢闯关",
        palette_desc="deep midnight cobalt-navy armor, luminous starlight-gold trim, electric cyan holographic visor and hexagonal forearm shield, slate-graphite undersuit",
        material_style="clean cel-shaded sci-fi sentinel illustration with metallic specular sheen, crisp beveled armor plates, dynamic translucent cyan energy accents",
        silhouette_locks=(
            "smooth faceted cobalt-navy sentinel helmet dome with twin swept-back lateral golden communication antennae on the sides "
            "(completely smooth rounded crown), continuous angular hexagonal wrap-around cyan tactical visor, "
            "asymmetric academy sentinel jacket with diagonal gold shoulder sash and left-forearm hexagonal holographic energy shield"
        ),
        expression_notes="expressive geometric holographic light bars inside angular cyan visor (confident twin light bars, cheerful upward chevrons, dimmed blink scanline), illuminated acoustic chin-grille equalizer",
        accessory_desc="translucent luminous cyan-gold hexagonal energy buckler shield mounted on left forearm with floating geometric starlight ring",
        originality_notes=(
            "Original sci-fi sentinel design strictly excluding all 5 court-listed legacy traits: "
            "smooth crown (no median head crest), continuous angular hexagonal visor (no oval/egg eyes), "
            "clean asymmetric diagonal gold sash (no round chest indicator light, no U-shaped striped chest plate), "
            "cobalt-gold-cyan palette (no silver-red line scheme)."
        ),
        layers=(
            {"id": "body", "pivot": [540, 1480], "z": 0, "desc": "deep cobalt-navy asymmetric armored sentinel jacket with stepped gold shoulder pauldrons and diagonal gold sash strap, clean plain matte chest, transparent RGBA"},
            {"id": "arm_l", "pivot": [335, 1150], "z": 1, "desc": "left cobalt armored sentinel arm carrying translucent cyan-gold hexagonal forearm buckler shield"},
            {"id": "arm_r", "pivot": [745, 1150], "z": 1, "desc": "right cobalt-and-gold articulated gauntlet arm ready to salute or point"},
            {"id": "accessory", "pivot": [310, 1320], "z": 2, "desc": "luminous hexagonal cyan-gold energy aura crest hovering around left forearm shield"},
            {"id": "head", "pivot": [540, 955], "z": 3, "desc": "smooth faceted cobalt-navy sentinel helmet with matte slate cheek vents and gold chin guard, completely smooth dome crown"},
            {"id": "ear_l", "pivot": [360, 745], "z": 2, "desc": "left swept-back golden lateral helmet communication wing fin"},
            {"id": "ear_r", "pivot": [720, 745], "z": 2, "desc": "right swept-back golden lateral helmet communication wing fin"},
            {"id": "eyes_open", "pivot": [540, 765], "z": 4, "desc": "angular hexagonal wrap-around cyan tactical visor with crisp luminous optical bars"},
            {"id": "eyes_closed", "pivot": [540, 765], "z": 4, "desc": "dimmed angular cyan visor showing thin horizontal standby scanline"},
            {"id": "mouth_open", "pivot": [540, 895], "z": 4, "desc": "luminous cyan-gold acoustic voice equalizer bars on chin grille"},
        ),
    ),
    PuppetCharacterPromptSpec(
        id="tutor-robot",
        slug="robot",
        name="滴答",
        archetype="robot",
        role_zh="LED 表情脸小机器人 · 条理清晰",
        palette_desc="glossy glacier-teal and pearl-cream ceramic shell, warm amber-gold articulated joints, obsidian curved glass faceplate with crisp cyan-mint and amber pixel-LED display",
        material_style="sleek friendly industrial-design desk-companion illustration, soft ceramic specular reflections, glowing pixel-LED dot-matrix screen with subtle phosphor bloom",
        silhouette_locks="rounded pill-square monitor head with curved dark glass faceplate, dual spring-mounted ear-speaker pods with glowing amber bobble antennae, rounded compact ceramic body with slim horizontal status bar",
        expression_notes="crisp pixel-LED dot-matrix eyes on curved obsidian screen (bright cyan rounded blocks, joyful ^ ^ pixel arcs, horizontal blink bars, dynamic LED waveform mouth)",
        accessory_desc="floating warm-amber holographic spark-clock charm and magnetic shoulder clip",
        originality_notes="100% original Companion Space desk-companion LED robot; glossy glacier-teal ceramic body and pixel-matrix display",
        layers=(
            {"id": "body", "pivot": [540, 1480], "z": 0, "desc": "glossy rounded glacier-teal and pearl-cream ceramic robot torso with slim rectangular status ribbon and amber trim"},
            {"id": "arm_l", "pivot": [355, 1180], "z": 1, "desc": "left articulated stubby pearl-cream robot arm with glowing teal ring joint"},
            {"id": "arm_r", "pivot": [725, 1180], "z": 1, "desc": "right articulated stubby pearl-cream robot arm with glowing teal ring joint"},
            {"id": "accessory", "pivot": [745, 535], "z": 2, "desc": "floating warm-amber geometric spark badge orbiting beside right antenna"},
            {"id": "head", "pivot": [540, 965], "z": 3, "desc": "rounded glacier-teal ceramic head framing a curved glossy dark obsidian LED faceplate glass, screen blank"},
            {"id": "ear_l", "pivot": [345, 760], "z": 2, "desc": "left circular teal speaker-ear pod with slender amber-tipped spring antenna"},
            {"id": "ear_r", "pivot": [735, 760], "z": 2, "desc": "right circular teal speaker-ear pod with slender amber-tipped spring antenna"},
            {"id": "eyes_open", "pivot": [540, 775], "z": 4, "desc": "crisp cyan-mint pixel-LED dot-matrix rounded square eyes with subtle phosphor glow"},
            {"id": "eyes_closed", "pivot": [540, 775], "z": 4, "desc": "sleek horizontal cyan pixel-LED blink lines"},
            {"id": "mouth_open", "pivot": [540, 885], "z": 4, "desc": "lively cyan-amber pixel-LED audio equalizer wave mouth"},
        ),
    ),
)


def build_anchor_prompt(spec: PuppetCharacterPromptSpec) -> str:
    return "\n".join([
        f"Use case: original non-anime tutor puppet master anchor illustration for Companion Space ({spec.name} / {spec.id}).",
        f"Archetype: {spec.archetype} ({spec.role_zh}).",
        f"Character design: {spec.silhouette_locks}.",
        f"Color palette: {spec.palette_desc}.",
        f"Material & rendering style: {spec.material_style}.",
        f"Expression: {spec.expression_notes}.",
        f"Signature accessory: {spec.accessory_desc}.",
        f"Composition: full-bleed vertical 9:16 ({CANVAS_W}x{CANVAS_H}), eye-level straight-on centered half-body framing, soft clean harmonious studio backdrop.",
        f"Originality lock: {spec.originality_notes}.",
        f"Avoid: {COMMON_AVOID}",
    ])


def build_layer_prompt(spec: PuppetCharacterPromptSpec, layer: dict[str, object]) -> str:
    pivot = layer["pivot"]
    return "\n".join([
        f"Use case: aligned transparent RGBA puppet rig layer '{layer['id']}' for {spec.name} ({spec.id}).",
        f"Master canvas: {CANVAS_W}x{CANVAS_H} PNG/WebP with 100% transparent alpha background (zero backdrop).",
        f"Registration pivot: [{pivot[0]}, {pivot[1]}] at z={layer['z']}. Align pixel-accurately to Image 1 (master anchor).",
        f"Draw ONLY this layer: {layer['desc']}.",
        f"Style & palette lock: {spec.material_style}; {spec.palette_desc}.",
        f"Originality lock: {spec.originality_notes}.",
        f"Avoid: {COMMON_AVOID}",
    ])


def generate_prompt_bundle(archetype: str = "all") -> dict[str, object]:
    selected = [
        spec for spec in PUPPET_SPECS if archetype == "all" or spec.archetype == archetype
    ]
    bundle: list[dict[str, object]] = []
    for spec in selected:
        layer_prompts = [
            {
                "layer_id": layer["id"],
                "pivot": layer["pivot"],
                "z": layer["z"],
                "prompt": build_layer_prompt(spec, layer),
            }
            for layer in spec.layers
        ]
        bundle.append({
            "spec": asdict(spec),
            "anchor_prompt": build_anchor_prompt(spec),
            "layer_prompts": layer_prompts,
        })
    return {"schema_version": 1, "canvas": {"width": CANVAS_W, "height": CANVAS_H}, "characters": bundle}


def render_markdown(bundle: dict[str, object]) -> str:
    lines = [
        "# Puppet Layer Image Prompts (Plush / Hero / Robot)",
        "",
        f"> Master registration canvas: `{CANVAS_W}x{CANVAS_H}` RGBA WebP (transparent layers, `< 2 MB` total budget per puppet).",
        "",
    ]
    for item in bundle["characters"]:  # type: ignore[index]
        spec = item["spec"]
        lines.append(f"## {spec['name']} (`{spec['id']}` · {spec['archetype']})")
        lines.append("")
        lines.append(f"- **Role**: {spec['role_zh']}")
        lines.append(f"- **Originality**: {spec['originality_notes']}")
        lines.append("")
        lines.append("### Master Anchor Portrait (`anchor.webp`)")
        lines.append("```text")
        lines.append(item["anchor_prompt"])
        lines.append("```")
        lines.append("")
        lines.append("### Layered RGBA Rig Parts (`layers/*.webp`)")
        for lp in item["layer_prompts"]:
            lines.append(f"#### `{lp['layer_id']}` (z={lp['z']}, pivot={lp['pivot']})")
            lines.append("```text")
            lines.append(lp["prompt"])
            lines.append("```")
            lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate layered image prompts for puppet characters.")
    parser.add_argument("--archetype", choices=("all", "plush", "hero", "robot"), default="all")
    parser.add_argument("--out", default=None, help="Optional output directory for prompts.md and prompts.json")
    args = parser.parse_args(argv)

    bundle = generate_prompt_bundle(args.archetype)
    md = render_markdown(bundle)
    if args.out:
        out_dir = Path(args.out)
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "puppet-prompts.md").write_text(md, encoding="utf-8")
        (out_dir / "puppet-prompts.json").write_text(
            json.dumps(bundle, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        print(f"Wrote puppet prompts for {len(bundle['characters'])} characters to {out_dir}")
    else:
        print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
