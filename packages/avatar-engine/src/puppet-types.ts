import type {
  StillSlot,
  TutorEmotion,
  VideoAvatarRuntimeConfig,
} from "./types";

export type PuppetArchetype = "plush" | "hero" | "robot" | "companion";

export type PuppetActionName =
  | "celebrate"
  | "comfort"
  | "curious"
  | "ack"
  | "hint"
  | "greet"
  | "farewell"
  | "transform"
  | "sleepy";

export type PuppetParticleKind =
  | "confetti"
  | "hearts"
  | "sparks"
  | "hex_pulse"
  | "zzz"
  | "idea";

export type PuppetLayerRole =
  | "background"
  | "body"
  | "head"
  | "ear"
  | "arm"
  | "eyes_open"
  | "eyes_closed"
  | "eyes_mood"
  | "mouth_closed"
  | "mouth_open"
  | "accessory"
  | "fx";

export interface PuppetCanvasSpec {
  width: number;
  height: number;
}

export interface PuppetLayerSpec {
  id: string;
  src: string;
  pivot?: [number, number];
  parent?: string | null;
  z: number;
  visible?: boolean;
  optional?: boolean;
  channels?: string[];
  moods?: TutorEmotion[];
  role?: PuppetLayerRole;
}

export interface PuppetMotionSpec {
  breathe_hz: number;
  breathe_amp: number;
  blink_interval_s: [number, number];
  squash_max: number;
  bounce_px: number;
}

export interface PuppetActionKeyframe {
  /** Normalized progress within the action [0, 1]. */
  t: number;
  /** Target layer id ("root", "body", "head", "ear_l", "ear_r", "arm_l", "arm_r", "accessory", etc.). */
  layer?: string;
  dx?: number;
  dy?: number;
  rotDeg?: number;
  scaleX?: number;
  scaleY?: number;
  opacity?: number;
  particles?: PuppetParticleKind;
}

export interface PuppetMoodVariant {
  showLayers?: string[];
  hideLayers?: string[];
  filter?: string;
}

export interface PuppetMediaInfo {
  generator?: string;
  ai_generated?: boolean;
  license?: string;
}

export interface PuppetManifest {
  schema_version: 1;
  character_id?: string;
  name?: string;
  archetype?: PuppetArchetype;
  canvas: PuppetCanvasSpec;
  layers: PuppetLayerSpec[];
  motion: PuppetMotionSpec;
  actions: Partial<Record<PuppetActionName, PuppetActionKeyframe[]>>;
  stills?: Partial<Record<StillSlot, string>>;
  moods?: Partial<Record<TutorEmotion, PuppetMoodVariant>>;
  media?: PuppetMediaInfo;
}

export interface PuppetRuntimeConfig {
  /** URL to puppet.json (defaults to /static/avatars/packs/<characterId>/puppet.json). */
  manifestUrl?: string;
  /** Base URL for resolving relative layer/still paths (defaults to manifestUrl directory). */
  baseUrl?: string;
  /** Optional preloaded puppet manifest for instant mount or deterministic tests. */
  manifest?: PuppetManifest;
}

export interface PuppetAvatarRuntimeConfig extends VideoAvatarRuntimeConfig {
  puppet?: PuppetRuntimeConfig;
}

export interface PuppetLayerTransform {
  id: string;
  z: number;
  visible: boolean;
  opacity: number;
  dx: number;
  dy: number;
  rotDeg: number;
  scaleX: number;
  scaleY: number;
  pivotX: number;
  pivotY: number;
}

export interface PuppetRigSnapshot {
  timeSec: number;
  situation: string;
  pose: string;
  emotion: TutorEmotion;
  activeAction: PuppetActionName | null;
  actionProgress: number;
  activeStill: StillSlot | "anchor";
  reducedMotion: boolean;
  speechLevel: number;
  mouthOpenRatio: number;
  blinkClosed: boolean;
  activeParticle: PuppetParticleKind | null;
  layers: Record<string, PuppetLayerTransform>;
}

export const PUPPET_ACTION_NAMES: readonly PuppetActionName[] = [
  "celebrate",
  "comfort",
  "curious",
  "ack",
  "hint",
  "greet",
  "farewell",
  "transform",
  "sleepy",
];

export const DEFAULT_PUPPET_MOTION: Readonly<PuppetMotionSpec> = {
  breathe_hz: 0.25,
  breathe_amp: 0.012,
  blink_interval_s: [2.5, 6.0],
  squash_max: 0.06,
  bounce_px: 18,
};
