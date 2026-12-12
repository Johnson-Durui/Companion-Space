import type { StylePackId } from "./types";

export type CanvasTextureRecipe =
  | "grid"
  | "hatch"
  | "dither"
  | "paper-grain"
  | "instrument-plate"
  | "paper-layers";

export interface StylePackPalette {
  sky: string;
  surface: string;
  ink: string;
  accent: string;
  danger: string;
  success: string;
  warning: string;
  mid: string;
  ground: string;
}

export interface StylePackFonts {
  display: string;
  body: string;
  mono: string;
}

export interface StylePackRadii {
  card: number;
  button: number;
  pill: number;
}

export interface StylePackStroke {
  width: number;
  shadowOffsetX: number;
  shadowOffsetY: number;
  shadowBlur: number;
  shadowColor: string;
  outlineStyle: "clean" | "sketch" | "glow" | "pixel" | "cutout";
}

export interface StylePackMotion {
  fastMs: number;
  actionMs: number;
  idleMs: number;
}

export interface StylePackDefinition {
  id: StylePackId;
  name: string;
  labelZh: string;
  isDark: boolean;
  palette: StylePackPalette;
  fonts: StylePackFonts;
  radii: StylePackRadii;
  stroke: StylePackStroke;
  motion: StylePackMotion;
  texture: CanvasTextureRecipe;
  secondaryTexture?: CanvasTextureRecipe;
}

const SANS_STACK =
  '"Noto Sans SC", "PingFang SC", "Microsoft YaHei UI", "Microsoft YaHei", "Segoe UI", system-ui, -apple-system, sans-serif';
const SERIF_STACK =
  '"Noto Serif SC", "Songti SC", "STSong", "Microsoft YaHei", Georgia, serif';
const MONO_STACK =
  'ui-monospace, "Cascadia Mono", Consolas, "Noto Sans SC", "Microsoft YaHei", monospace';

export const STYLE_PACKS: Record<StylePackId, StylePackDefinition> = {
  "flat-vector": {
    id: "flat-vector",
    name: "Flat Vector",
    labelZh: "明快矢量",
    isDark: false,
    palette: {
      sky: "#F1F5F9",
      surface: "#FFFFFF",
      ink: "#16212E",
      accent: "#126B6D",
      danger: "#A7373D",
      success: "#197147",
      warning: "#885918",
      mid: "#5F7083",
      ground: "#E2EAF2",
    },
    fonts: {
      display: SANS_STACK,
      body: SANS_STACK,
      mono: MONO_STACK,
    },
    radii: {
      card: 14,
      button: 10,
      pill: 999,
    },
    stroke: {
      width: 2,
      shadowOffsetX: 0,
      shadowOffsetY: 4,
      shadowBlur: 12,
      shadowColor: "rgba(22, 33, 46, 0.08)",
      outlineStyle: "clean",
    },
    motion: {
      fastMs: 110,
      actionMs: 240,
      idleMs: 2400,
    },
    texture: "grid",
  },

  "ink-and-paper": {
    id: "ink-and-paper",
    name: "Ink & Paper",
    labelZh: "纸墨手绘",
    isDark: false,
    palette: {
      sky: "#F6EFE1",
      surface: "#FFFDF7",
      ink: "#231F1B",
      accent: "#BD442E",
      danger: "#A62626",
      success: "#2D7050",
      warning: "#855819",
      mid: "#6E6354",
      ground: "#EAE0CA",
    },
    fonts: {
      display: SERIF_STACK,
      body: SANS_STACK,
      mono: MONO_STACK,
    },
    radii: {
      card: 6,
      button: 5,
      pill: 999,
    },
    stroke: {
      width: 2,
      shadowOffsetX: 3,
      shadowOffsetY: 3,
      shadowBlur: 0,
      shadowColor: "rgba(35, 31, 27, 0.18)",
      outlineStyle: "sketch",
    },
    motion: {
      fastMs: 130,
      actionMs: 280,
      idleMs: 3000,
    },
    texture: "paper-grain",
    secondaryTexture: "hatch",
  },

  "neon-instrument": {
    id: "neon-instrument",
    name: "Brass Instrument",
    labelZh: "铜金仪表",
    isDark: false,
    palette: {
      sky: "#EDF5F5",
      surface: "#FFFDF7",
      ink: "#193B44",
      accent: "#976220",
      danger: "#A84635",
      success: "#176D70",
      warning: "#865719",
      mid: "#4C676D",
      ground: "#F7F5ED",
    },
    fonts: {
      display: SERIF_STACK,
      body: SANS_STACK,
      mono: MONO_STACK,
    },
    radii: {
      card: 10,
      button: 8,
      pill: 999,
    },
    stroke: {
      width: 1.75,
      shadowOffsetX: 0,
      shadowOffsetY: 0,
      shadowBlur: 14,
      shadowColor: "rgba(25, 59, 68, 0.13)",
      outlineStyle: "clean",
    },
    motion: {
      fastMs: 90,
      actionMs: 210,
      idleMs: 1900,
    },
    texture: "instrument-plate",
    secondaryTexture: "grid",
  },

  "cozy-pixel": {
    id: "cozy-pixel",
    name: "Cozy Pixel",
    labelZh: "暖意像素",
    isDark: false,
    palette: {
      sky: "#F8EFD8",
      surface: "#FFF9E8",
      ink: "#2E2119",
      accent: "#A04422",
      danger: "#AD3450",
      success: "#316D41",
      warning: "#84541A",
      mid: "#7B6354",
      ground: "#EAD9B8",
    },
    fonts: {
      display: MONO_STACK,
      body: SANS_STACK,
      mono: MONO_STACK,
    },
    radii: {
      card: 4,
      button: 3,
      pill: 4,
    },
    stroke: {
      width: 2.5,
      shadowOffsetX: 3,
      shadowOffsetY: 3,
      shadowBlur: 0,
      shadowColor: "rgba(46, 33, 25, 0.28)",
      outlineStyle: "pixel",
    },
    motion: {
      fastMs: 100,
      actionMs: 220,
      idleMs: 2200,
    },
    texture: "dither",
  },

  "paper-cut-theatre": {
    id: "paper-cut-theatre",
    name: "Paper-Cut Theatre",
    labelZh: "剪纸剧场",
    isDark: false,
    palette: {
      sky: "#E7EFF6",
      surface: "#FCFBF7",
      ink: "#212630",
      accent: "#3D5CC9",
      danger: "#A62D4C",
      success: "#206B53",
      warning: "#8A5C1D",
      mid: "#667080",
      ground: "#D6E1EC",
    },
    fonts: {
      display: SERIF_STACK,
      body: SANS_STACK,
      mono: MONO_STACK,
    },
    radii: {
      card: 16,
      button: 12,
      pill: 999,
    },
    stroke: {
      width: 1.5,
      shadowOffsetX: 0,
      shadowOffsetY: 6,
      shadowBlur: 14,
      shadowColor: "rgba(33, 38, 48, 0.16)",
      outlineStyle: "cutout",
    },
    motion: {
      fastMs: 120,
      actionMs: 260,
      idleMs: 2800,
    },
    texture: "paper-layers",
    secondaryTexture: "paper-grain",
  },
};

export const STYLE_PACK_LIST: readonly StylePackDefinition[] = [
  STYLE_PACKS["flat-vector"],
  STYLE_PACKS["ink-and-paper"],
  STYLE_PACKS["neon-instrument"],
  STYLE_PACKS["cozy-pixel"],
  STYLE_PACKS["paper-cut-theatre"],
];

export function resolveStylePack(id?: string | null): StylePackDefinition {
  if (id && id in STYLE_PACKS) {
    return STYLE_PACKS[id as StylePackId];
  }
  return STYLE_PACKS["flat-vector"];
}
