import type {
  ClassroomAvatarAction,
  Rig25DViseme,
  StillSlot,
  TutorEmotion,
  VideoAvatarRuntimeConfig,
  VisemeWeights,
} from "./types";

export type PuppetArchetype = "plush" | "hero" | "robot" | "companion" | "anime_25d";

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

export type Rig25DViewpointKey = "front" | "left" | "right";

export type Rig25DEyelidVariant = "open" | "half" | "closed" | "happy" | "caring";

export type Rig25DHandVariant = "relaxed" | "point" | "open";

export type Rig25DCanonicalLayerId =
  | "background"
  | "back_hair"
  | "body"
  | "arm_upper_l"
  | "arm_forearm_l"
  | "hand_l"
  | "arm_upper_r"
  | "arm_forearm_r"
  | "hand_r"
  | "neck"
  | "collar"
  | "brooch"
  | "ear_l"
  | "ear_r"
  | "face_base"
  | "eye_sclera_l"
  | "pupil_l"
  | "eyelid_l"
  | "eye_sclera_r"
  | "pupil_r"
  | "eyelid_r"
  | "nose"
  | "mouth"
  | "brow_l"
  | "brow_r"
  | "front_hair_l"
  | "front_hair_r"
  | "front_hair_c";

export interface Rig25DLandmarks {
  head_pivot: [number, number];
  neck_base: [number, number];
  shoulder_l: [number, number];
  shoulder_r: [number, number];
  eye_l: [number, number];
  eye_r: [number, number];
  eye_box_l?: [number, number];
  eye_box_r?: [number, number];
  nose: [number, number];
  mouth: [number, number];
  chin: [number, number];
  ear_l: [number, number];
  ear_r: [number, number];
}

export interface Rig25DLayerSpec {
  src: string;
  /** Optional cropped sprite bounds [x, y, width, height] in canvas pixel coordinates. */
  bounds?: [number, number, number, number];
  pivot?: [number, number];
  parent?: string | null;
  z: number;
  /** Relative 3D depth offset along Z axis in [-1, 1] for parallax & dynamic occlusion. */
  depth?: number;
  /** Optional subdivision mesh grid [cols, rows] for piecewise-affine Canvas 2D warping. */
  mesh?: [number, number];
  /** Optional clipping mask layer id (e.g. "eye_sclera_l" for "pupil_l"). */
  clipTo?: string;
  /** Optional variant sprite paths (e.g. mouth visemes, eyelid states, hand poses). */
  variants?: Record<string, string>;
  optional?: boolean;
  visible?: boolean;
}

export interface Rig25DViewpointSpec {
  yaw_deg: number;
  landmarks: Rig25DLandmarks;
  layers: Partial<Record<string, Rig25DLayerSpec>>;
}

export interface Rig25DPhysicsSpec {
  /** Milliseconds that eye gaze leads head rotation when shifting focus (80-150ms typical). */
  gaze_lead_ms: number;
  /** Head/neck exponential tracking responsiveness in Hz. */
  head_follow_hz: number;
  /** Fraction of head yaw propagated smoothly to shoulders/collar. */
  shoulder_yaw_ratio: number;
  max_yaw_deg: number;
  max_pitch_deg: number;
  max_roll_deg: number;
  /** Perspective horizontal width ratio for the far-side eye at full side turn (~0.72). */
  far_eye_foreshorten: number;
  /** Horizontal parallax shift in canvas pixels at 30 deg yaw per unit depth. */
  parallax_px_per_30deg: number;
  /** Yaw degree interval [startDeg, endDeg] for landmark-aligned front-to-side morphing. */
  view_blend_range_deg: [number, number];
  /** Maximum pupil translation [maxDxPx, maxDyPx] inside sclera contour. */
  pupil_max_offset_px: [number, number];
  /** Natural horizontal reach envelope [minAbsX, maxAbsX] for direct arm pointing. */
  arm_reach_x: [number, number];
  /** Natural vertical reach envelope [minY, maxY] for direct arm pointing. */
  arm_reach_y: [number, number];
}

export interface Rig25DSpec {
  viewpoints: {
    front: Rig25DViewpointSpec;
    left?: Rig25DViewpointSpec;
    right?: Rig25DViewpointSpec;
  };
  physics?: Partial<Rig25DPhysicsSpec>;
}

export interface PuppetManifestV1 {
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

export interface PuppetManifestV2 {
  schema_version: 2;
  character_id?: string;
  name?: string;
  archetype?: PuppetArchetype;
  canvas: PuppetCanvasSpec;
  rig_25d: Rig25DSpec;
  layers?: PuppetLayerSpec[];
  motion?: Partial<PuppetMotionSpec>;
  actions?: Partial<Record<PuppetActionName, PuppetActionKeyframe[]>>;
  stills?: Partial<Record<StillSlot, string>>;
  moods?: Partial<Record<TutorEmotion, PuppetMoodVariant>>;
  media?: PuppetMediaInfo;
}

export type PuppetManifest = PuppetManifestV1 | PuppetManifestV2;

export function isPuppetManifestV2(
  manifest: PuppetManifest | null | undefined,
): manifest is PuppetManifestV2 {
  return Boolean(
    manifest &&
      manifest.schema_version === 2 &&
      manifest.rig_25d &&
      manifest.rig_25d.viewpoints &&
      manifest.rig_25d.viewpoints.front,
  );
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

export interface Rig25DLayerRuntimeState {
  id: string;
  z: number;
  visible: boolean;
  opacity: number;
  dx: number;
  dy: number;
  rotDeg: number;
  scaleX: number;
  scaleY: number;
  foreshortenX: number;
  activeView: Rig25DViewpointKey;
  viewBlend: number;
  variant?: string;
  occluded: boolean;
}

export interface Rig25DRuntimeSnapshot {
  classroomAction: ClassroomAvatarAction;
  gazeX: number;
  gazeY: number;
  gazeTargetX: number;
  gazeTargetY: number;
  headYawDeg: number;
  headPitchDeg: number;
  headRollDeg: number;
  shoulderYawDeg: number;
  activeView: Rig25DViewpointKey;
  sideBlendWeight: number;
  eyeForeshortenL: number;
  eyeForeshortenR: number;
  earOccludedL: boolean;
  earOccludedR: boolean;
  earZL: number;
  earZR: number;
  faceBaseZ: number;
  neckAnchorGapPx: number;
  broochAnchorGapPx: number;
  activeViseme: Rig25DViseme;
  visemeWeights: VisemeWeights;
  eyelidVariantL: Rig25DEyelidVariant;
  eyelidVariantR: Rig25DEyelidVariant;
  handVariantL: Rig25DHandVariant;
  handVariantR: Rig25DHandVariant;
  pointingSide: "left" | "right" | null;
  armReachFallback: boolean;
  boardTargetActive: boolean;
  boardTargetId: string | null;
  interruptSettling: boolean;
  layers: Record<string, Rig25DLayerRuntimeState>;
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
  rig25d?: Rig25DRuntimeSnapshot;
}

export const DEFAULT_RIG_25D_PHYSICS: Readonly<Rig25DPhysicsSpec> = {
  gaze_lead_ms: 115,
  head_follow_hz: 5.5,
  shoulder_yaw_ratio: 0.28,
  max_yaw_deg: 34,
  max_pitch_deg: 16,
  max_roll_deg: 12,
  far_eye_foreshorten: 0.72,
  parallax_px_per_30deg: 42,
  view_blend_range_deg: [14, 20],
  pupil_max_offset_px: [14, 9],
  arm_reach_x: [0.15, 1.0],
  arm_reach_y: [-0.55, 0.55],
};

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
