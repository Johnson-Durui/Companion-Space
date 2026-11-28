import { isCatalogClipSlot, ONE_SHOT_CLIPS } from "./catalog";
import type {
  ClipSlot,
  InstantAction,
  LessonPhase,
  OneShotKind,
  SemanticCueDirective,
  Situation,
  StillSlot,
  TutorEmotion,
  TutorPose,
} from "./types";

export { ONE_SHOT_CLIPS };

export const IDLE_COMPANION_MS = 15_000;
export const BOARD_GUIDE_HOLD_MS = 2_600;
export const REACTION_HOLD_MS = 2_800;

export function quickActionToInstantAction(kind: string): InstantAction | null {
  if (kind === "confused" || kind === "slower" || kind === "repeat") return "gentle_encourage";
  if (kind === "hint" || kind === "example") return "think_chin";
  if (kind === "show_answer" || kind.startsWith("locate:")) return "board_point";
  if (kind === "break") return "empathy_nod";
  return null;
}

export function quickActionToOneShot(kind: string): OneShotKind | null {
  if (kind === "confused" || kind === "slower" || kind === "repeat") return "comfort";
  if (kind === "hint" || kind === "example") return "hint";
  if (kind === "show_answer" || kind.startsWith("locate:")) return "board_point";
  if (kind === "break") return "ack";
  return null;
}

export function verdictToInstantAction(verdict: string | undefined): InstantAction | null {
  if (!verdict) return null;
  if (verdict === "correct") return "praise_thumbs_up";
  return "gentle_encourage";
}

export function verdictToOneShot(verdict: string | undefined, consecutiveCorrect = 0): OneShotKind | null {
  if (!verdict) return null;
  if (verdict === "correct") {
    return consecutiveCorrect >= 3 && consecutiveCorrect % 3 === 0 ? "surprise" : "praise";
  }
  return "comfort";
}

export function actionToClipSlot(action: InstantAction): ClipSlot {
  switch (action) {
    case "greet":
      return "speak_explain_a";
    case "empathy_nod":
      return "listen_nod";
    case "think_chin":
      return "think_chin";
    case "praise_thumbs_up":
    case "praise_clap":
      return "react_praise";
    case "gentle_encourage":
      return "react_comfort";
    case "board_point":
      return "board_point";
    case "farewell":
      return "idle_breathe";
  }
}

export function actionToEmotion(action: InstantAction): TutorEmotion {
  switch (action) {
    case "praise_thumbs_up":
    case "praise_clap":
      return "cheerful";
    case "gentle_encourage":
      return "warm";
    case "think_chin":
      return "curious";
    case "board_point":
      return "focused";
    case "empathy_nod":
    case "greet":
    case "farewell":
      return "warm";
  }
}

export function poseToClipSlot(pose: TutorPose, lectureVariant: 0 | 1): ClipSlot {
  switch (pose) {
    case "greeting":
      return "speak_explain_a";
    case "lecturing":
      return lectureVariant === 0 ? "speak_explain_a" : "speak_explain_b";
    case "board_guiding":
      return "board_point";
    case "listening_empathy":
      return "listen_nod";
    case "thinking":
      return "think_chin";
    case "feedback_reaction":
      return "idle_breathe";
    case "idle_companion":
      return "idle_breathe";
  }
}

export interface PhasePoseContext {
  quietCompanion?: boolean;
  instantAction?: InstantAction | null;
  boardGuiding?: boolean;
  isOpeningGreeting?: boolean;
  speaking?: boolean;
}

/**
 * Legacy Pose mapping retained for compatibility with Static/LocalSidecar/CloudLive drivers.
 */
export function phaseToTutorPose(phase: LessonPhase, ctx: PhasePoseContext = {}): TutorPose {
  if (ctx.instantAction) {
    if (ctx.instantAction === "board_point") return "board_guiding";
    if (ctx.instantAction === "think_chin") return "thinking";
    return "feedback_reaction";
  }
  switch (phase) {
    case "preparing":
    case "thinking":
    case "buffering":
      return "thinking";
    case "listening":
    case "judging":
      return "listening_empathy";
    case "awaiting":
      return ctx.quietCompanion ? "idle_companion" : "listening_empathy";
    case "speaking":
      if (ctx.boardGuiding) return "board_guiding";
      if (ctx.isOpeningGreeting) return "greeting";
      return "lecturing";
    case "feedback":
      if (ctx.speaking) {
        return ctx.boardGuiding ? "board_guiding" : "lecturing";
      }
      return "feedback_reaction";
    case "loading":
    case "lobby":
    case "connecting":
    case "paused":
    case "reconnecting":
    case "ending":
    case "ended":
    case "failed":
      return "idle_companion";
  }
}

export interface PhaseSituationContext {
  speaking?: boolean;
  hasBoardEvent?: boolean;
  quietCompanion?: boolean;
  typingRecently?: boolean;
  sentenceSeq?: number;
}

/**
 * Canonical mapping from LessonPhase + runtime context to tutor media Situation (spec/tutor-media.md §4.1).
 */
export function phaseToSituation(phase: LessonPhase, ctx: PhaseSituationContext = {}): Situation {
  switch (phase) {
    case "loading":
      return "loading";
    case "preparing":
      return "preparing";
    case "lobby":
    case "connecting":
      return "idle";
    case "thinking":
      return ctx.typingRecently ? "listening" : "thinking";
    case "buffering":
      return "thinking";
    case "speaking":
      return ctx.hasBoardEvent ? "speaking_board" : "speaking";
    case "feedback":
      if (ctx.speaking) {
        return ctx.hasBoardEvent ? "speaking_board" : "speaking";
      }
      return "idle";
    case "listening":
      return "listening";
    case "awaiting":
      if (ctx.typingRecently) return "listening";
      return ctx.quietCompanion ? "idle" : "wait";
    case "judging":
      return "review";
    case "paused":
      return "paused";
    case "reconnecting":
    case "failed":
      return "frozen";
    case "ending":
    case "ended":
      return "ended";
  }
}

/** Compatibility downgrade from Situation to legacy TutorPose (§4.0). */
export function situationToTutorPose(situation: Situation): TutorPose {
  switch (situation) {
    case "preparing":
    case "thinking":
      return "thinking";
    case "listening":
    case "wait":
    case "review":
      return "listening_empathy";
    case "speaking":
      return "lecturing";
    case "speaking_board":
      return "board_guiding";
    case "loading":
    case "idle":
    case "paused":
    case "frozen":
    case "ended":
      return "idle_companion";
  }
}

/** Compatibility downgrade from OneShotKind to legacy InstantAction (§4.0). */
export function oneShotToInstantAction(kind: OneShotKind): InstantAction | null {
  switch (kind) {
    case "greet":
      return "greet";
    case "farewell":
      return "farewell";
    case "ack":
      return "empathy_nod";
    case "hint":
      return "think_chin";
    case "comfort":
    case "encourage":
      return "gentle_encourage";
    case "celebrate":
      return "praise_clap";
    case "praise":
    case "surprise":
      return "praise_thumbs_up";
    case "board_point":
      return "board_point";
    case "board_glance":
      return null;
  }
}

/** Map Situation + active OneShotKind to desired still expression key (§4.6). */
export function resolveDesiredStill(
  situation: Situation,
  oneShot: OneShotKind | null,
): StillSlot | "anchor" {
  if (oneShot) {
    switch (oneShot) {
      case "praise":
      case "surprise":
      case "celebrate":
        return "praise";
      case "comfort":
      case "encourage":
        return "caring";
      case "hint":
        return "playful";
      case "greet":
        return "cheerful";
      case "board_point":
      case "board_glance":
        return "focused";
      case "ack":
      case "farewell":
        break;
    }
  }
  switch (situation) {
    case "ended":
      return "praise";
    case "wait":
      return "curious";
    case "review":
    case "preparing":
    case "speaking_board":
      return "focused";
    case "thinking":
      return "thinking";
    case "loading":
    case "idle":
    case "speaking":
    case "listening":
    case "paused":
    case "frozen":
      return "anchor";
  }
}

/** Map legacy InstantAction / TutorPose to desired still expression key when setSituation is not used. */
export function legacyPoseActionToStill(
  pose: TutorPose,
  action: InstantAction | null,
): StillSlot | "anchor" {
  if (action) {
    switch (action) {
      case "praise_thumbs_up":
      case "praise_clap":
        return "praise";
      case "gentle_encourage":
        return "caring";
      case "think_chin":
        return "thinking";
      case "board_point":
        return "focused";
      case "greet":
        return "cheerful";
      case "empathy_nod":
      case "farewell":
        break;
    }
  }
  switch (pose) {
    case "thinking":
      return "thinking";
    case "board_guiding":
      return "focused";
    case "listening_empathy":
      return "curious";
    case "greeting":
      return "cheerful";
    case "lecturing":
    case "feedback_reaction":
    case "idle_companion":
      return "anchor";
  }
}

export function resolveStillUrl(
  stills: Partial<Record<StillSlot, string>> | undefined,
  anchorImage: string,
  desired: StillSlot | "anchor",
): { still: StillSlot | "anchor"; url: string } {
  if (desired === "anchor" || !stills) {
    return { still: "anchor", url: anchorImage };
  }
  if (stills[desired]) {
    return { still: desired, url: stills[desired]! };
  }
  if (desired === "praise" && stills.cheerful) {
    return { still: "cheerful", url: stills.cheerful };
  }
  return { still: "anchor", url: anchorImage };
}

/**
 * Short-drama motion archetype aliases mapped to canonical 27-slot catalog IDs.
 * Bridges conceptual short-drama names (speak_hand, speak_point_list, speak_glance_board,
 * ack_nod, think_up, board_look, idle_shift, idle_habit) to ingested pack clips.
 */
export const SHORT_DRAMA_CLIP_ALIASES: Readonly<Record<string, ClipSlot>> = {
  // Speaking expressive archetypes
  speak_calm: "speak_calm",
  calm: "speak_calm",
  soft_speak: "speak_calm",
  speak_hand: "speak_explain_a",
  hand: "speak_explain_a",
  open_palm: "speak_explain_a",
  explain: "speak_explain_a",
  speak_explain_a: "speak_explain_a",
  speak_point_list: "speak_explain_b",
  point_list: "speak_explain_b",
  list: "speak_explain_b",
  list_points: "speak_explain_b",
  enumerate: "speak_explain_b",
  count: "speak_explain_b",
  fingers: "speak_explain_b",
  emphasis: "speak_explain_b",
  speak_explain_b: "speak_explain_b",
  speak_glance_board: "speak_board",
  glance_board: "speak_board",
  speak_board: "speak_board",
  // Board & gaze bridges
  board_look: "board_glance",
  look_board: "board_glance",
  board_glance: "board_glance",
  board_point: "board_point",
  point_board: "board_point",
  write: "board_point",
  board_write: "board_point",
  shrug: "speak_explain_a",
  // Thinking & listening bridges
  think_up: "think_gaze",
  look_up: "think_gaze",
  ponder_up: "think_gaze",
  think_gaze: "think_gaze",
  think_chin: "think_chin",
  chin: "think_chin",
  listen_nod: "listen_nod",
  listen_tilt: "listen_tilt",
  tilt: "listen_tilt",
  head_tilt: "listen_tilt",
  // Idle micro-life
  idle_breathe: "idle_breathe",
  idle_shift: "idle_glance",
  shift: "idle_glance",
  idle_glance: "idle_glance",
  idle_habit: "idle_fidget",
  habit: "idle_fidget",
  idle_fidget: "idle_fidget",
  // Expressive one-shots
  ack_nod: "nod_yes",
  nod_yes: "nod_yes",
  nod: "nod_yes",
  ack: "nod_yes",
  agree: "nod_yes",
  check_in: "nod_yes",
  hint_finger: "hint_finger",
  hint: "hint_finger",
  finger: "hint_finger",
  key_point: "hint_finger",
  insight: "hint_finger",
  aha: "hint_finger",
  greet_wave: "greet_wave",
  wave: "greet_wave",
  greet: "greet_wave",
  farewell_wave: "farewell_wave",
  farewell: "farewell_wave",
  bye: "farewell_wave",
  react_praise: "react_praise",
  praise: "react_praise",
  thumbs_up: "react_praise",
  react_clap: "react_clap",
  clap: "react_clap",
  react_surprise: "react_surprise",
  surprise: "react_surprise",
  amazed: "react_surprise",
  react_comfort: "react_comfort",
  comfort: "react_comfort",
  reassure: "react_comfort",
  react_encourage: "react_encourage",
  encourage: "react_encourage",
  cheer_up: "react_encourage",
  react_celebrate: "react_celebrate",
  celebrate: "react_celebrate",
  cheer: "react_celebrate",
};

export function resolveShortDramaClipAlias(token: string): ClipSlot | null {
  const key = token.trim().toLowerCase().replace(/[\s-]+/g, "_");
  if (!key) return null;
  if (SHORT_DRAMA_CLIP_ALIASES[key]) return SHORT_DRAMA_CLIP_ALIASES[key]!;
  if (isCatalogClipSlot(key)) return key;
  return null;
}

const EMOTION_ALIASES: Readonly<Record<string, TutorEmotion>> = {
  neutral: "neutral",
  calm: "neutral",
  warm: "warm",
  caring: "warm",
  gentle: "warm",
  empathetic: "warm",
  patient: "warm",
  encouraging: "warm",
  soft: "warm",
  cheerful: "cheerful",
  happy: "cheerful",
  bright: "cheerful",
  excited: "cheerful",
  proud: "cheerful",
  praise: "cheerful",
  curious: "curious",
  thoughtful: "curious",
  reflective: "curious",
  questioning: "curious",
  thinking: "curious",
  surprised: "curious",
  focused: "focused",
  serious: "focused",
  attentive: "focused",
  concentrated: "focused",
  earnest: "focused",
  playful: "playful",
  witty: "playful",
  light: "playful",
  concerned: "concerned",
  worried: "concerned",
  apologetic: "concerned",
};

export function normalizeCueEmotion(raw: unknown): TutorEmotion | undefined {
  if (typeof raw !== "string") return undefined;
  const key = raw.trim().toLowerCase().replace(/[\s-]+/g, "_");
  return EMOTION_ALIASES[key];
}

const CUE_ONE_SHOT_MAP: Readonly<Record<string, OneShotKind>> = {
  nod: "ack",
  nod_yes: "ack",
  ack: "ack",
  ack_nod: "ack",
  empathy_nod: "ack",
  agree: "ack",
  check_in: "ack",
  hint: "hint",
  hint_finger: "hint",
  finger: "hint",
  key_point: "hint",
  insight: "hint",
  aha: "hint",
  wave: "greet",
  greet: "greet",
  greet_wave: "greet",
  welcome: "greet",
  open_wave: "greet",
  farewell: "farewell",
  farewell_wave: "farewell",
  bye: "farewell",
  goodbye: "farewell",
  praise: "praise",
  praise_thumbs_up: "praise",
  thumbs_up: "praise",
  react_praise: "praise",
  clap: "praise",
  praise_clap: "praise",
  react_clap: "praise",
  surprise: "surprise",
  react_surprise: "surprise",
  amazed: "surprise",
  celebrate: "celebrate",
  react_celebrate: "celebrate",
  cheer: "celebrate",
  comfort: "comfort",
  react_comfort: "comfort",
  gentle_encourage: "comfort",
  reassure: "comfort",
  encourage: "encourage",
  react_encourage: "encourage",
  cheer_up: "encourage",
  point: "board_point",
  board_point: "board_point",
  point_board: "board_point",
  write: "board_point",
  board_write: "board_point",
  board_glance: "board_glance",
  board_look: "board_glance",
  look_board: "board_glance",
  glance_board: "board_glance",
};

const VALID_ONE_SHOT_KINDS: ReadonlySet<string> = new Set<OneShotKind>([
  "greet",
  "praise",
  "surprise",
  "comfort",
  "encourage",
  "hint",
  "ack",
  "board_glance",
  "board_point",
  "farewell",
  "celebrate",
]);

/**
 * Parse a classroom `<cue>` or `<point>` payload into a structured motion directive.
 */
export function parseSemanticCue(
  data: Record<string, unknown>,
  seq?: number,
): SemanticCueDirective {
  const directive: SemanticCueDirective = {};
  if (typeof seq === "number") directive.seq = seq;

  const emotion = normalizeCueEmotion(data.emotion ?? data.mood);
  if (emotion) directive.emotion = emotion;

  const rawLook = typeof data.look === "string" ? data.look.trim().toLowerCase() : "";
  if (
    rawLook === "board" ||
    rawLook === "blackboard" ||
    rawLook === "whiteboard" ||
    rawLook === "slide" ||
    rawLook === "screen" ||
    rawLook === "notes"
  ) {
    directive.look = "board";
    directive.pose = "board_guiding";
    directive.preferredSpeakSlot = "speak_board";
  } else if (
    rawLook === "student" ||
    rawLook === "camera" ||
    rawLook === "front" ||
    rawLook === "user" ||
    rawLook === "learner"
  ) {
    directive.look = "student";
  } else if (
    rawLook === "thinking" ||
    rawLook === "up" ||
    rawLook === "sky" ||
    rawLook === "ceiling" ||
    rawLook === "away"
  ) {
    directive.preferredLoopSlot = "think_gaze";
    directive.pose = "thinking";
  }

  const explicitOneShot =
    typeof data.oneshot === "string" ? data.oneshot.trim().toLowerCase() : "";
  if (explicitOneShot && VALID_ONE_SHOT_KINDS.has(explicitOneShot)) {
    directive.oneShot = explicitOneShot as OneShotKind;
    directive.instantAction = oneShotToInstantAction(directive.oneShot);
  }

  const rawToken = [data.gesture, data.oneshot, data.action, data.kind, data.clip, data.pose, data.beat]
    .find((val) => typeof val === "string" && val.trim().length > 0);
  const token = typeof rawToken === "string" ? rawToken.trim().toLowerCase().replace(/[\s-]+/g, "_") : "";

  if (token) {
    const mappedOneShot = CUE_ONE_SHOT_MAP[token];
    if (mappedOneShot && !directive.oneShot) {
      directive.oneShot = mappedOneShot;
      directive.instantAction = oneShotToInstantAction(mappedOneShot);
    }
    if (directive.oneShot === "board_point" || directive.oneShot === "board_glance") {
      directive.look = "board";
      directive.pose = "board_guiding";
      directive.preferredSpeakSlot = "speak_board";
    } else if (directive.oneShot === "hint") {
      directive.emotion = directive.emotion ?? "focused";
    }

    const aliasedSlot = resolveShortDramaClipAlias(token);
    if (aliasedSlot) {
      if (
        aliasedSlot === "speak_calm" ||
        aliasedSlot === "speak_explain_a" ||
        aliasedSlot === "speak_explain_b" ||
        aliasedSlot === "speak_board"
      ) {
        directive.preferredSpeakSlot = aliasedSlot;
        if (aliasedSlot === "speak_board") {
          directive.look = "board";
          directive.pose = "board_guiding";
        }
      } else if (
        aliasedSlot === "think_gaze" ||
        aliasedSlot === "think_chin" ||
        aliasedSlot === "listen_nod" ||
        aliasedSlot === "listen_tilt"
      ) {
        directive.preferredLoopSlot = aliasedSlot;
        if (aliasedSlot === "think_gaze" || aliasedSlot === "think_chin") {
          directive.pose = directive.pose ?? "thinking";
        }
      }
    } else if (token === "think" || token === "thinking" || token === "ponder" || token === "reflect") {
      directive.preferredLoopSlot = "think_gaze";
      directive.pose = directive.pose ?? "thinking";
    }
  } else if (directive.look === "board") {
    directive.oneShot = "board_glance";
  }

  return directive;
}

export type SpeakClipSlot = "speak_calm" | "speak_explain_a" | "speak_explain_b" | "speak_board";

/**
 * Closed-mouth expressive upper-body clips that can be smoothly woven into long continuous
 * lecturing when real-time Canvas lip-sync drives the mouth (or when core speaking clips reach
 * the 60s anti-repetition cap). Tier-1 clips are dedicated teaching gestures; Tier-2 clips
 * provide additional attentive posture shifts when Tier-1 clips are already used in the window.
 */
export const EXPRESSIVE_SPEAK_GESTURE_SLOTS: readonly ClipSlot[] = [
  "nod_yes",
  "hint_finger",
  "board_glance",
  "react_encourage",
  "board_point",
  "prepare_notes",
  "listen_tilt",
  "think_gaze",
  "idle_glance",
  "wait_gentle",
  "listen_nod",
];

export type ProsodyEnergyBand = "calm" | "active" | "emphatic";

export interface SpeakTransitionInput {
  availableClips: Partial<Record<ClipSlot, string>>;
  isFirstSentenceOfTurn: boolean;
  recentHistory: readonly ClipSlot[];
  /** Optional 60-second rolling window clip occurrence counts for GM anti-repetition enforcement. */
  rollingWindowCounts?: ReadonlyMap<ClipSlot, number>;
  /** Maximum appearances per clip within a 60-second rolling window when alternatives exist (default 2). */
  maxPerWindow?: number;
  energyBand?: ProsodyEnergyBand;
  emotion?: TutorEmotion;
  bridgedFrom?: "thinking" | "board" | "hint" | null;
  hasRecentBoardContext?: boolean;
  preferredSlot?: ClipSlot | null;
  /** True when Canvas lip-sync is active so closed-mouth gesture clips can join lecturing cadence. */
  allowExpressiveGestures?: boolean;
  random?: () => number;
}

/**
 * Base transition affinity matrix across speaking clips.
 * Models short-drama conversational flow:
 * calm opening -> single-hand gesture -> point-listing -> board glance -> calm return.
 */
const SPEAK_TRANSITION_MATRIX: Readonly<
  Record<SpeakClipSlot | "start", Readonly<Record<SpeakClipSlot, number>>>
> = {
  start: {
    speak_calm: 2.6,
    speak_explain_a: 1.4,
    speak_explain_b: 0.8,
    speak_board: 0.5,
  },
  speak_calm: {
    speak_calm: 0,
    speak_explain_a: 2.2,
    speak_explain_b: 1.5,
    speak_board: 0.75,
  },
  speak_explain_a: {
    speak_calm: 1.5,
    speak_explain_a: 0,
    speak_explain_b: 2.1,
    speak_board: 0.85,
  },
  speak_explain_b: {
    speak_calm: 1.8,
    speak_explain_a: 1.6,
    speak_explain_b: 0,
    speak_board: 0.8,
  },
  speak_board: {
    speak_calm: 1.7,
    speak_explain_a: 2.1,
    speak_explain_b: 1.2,
    speak_board: 0,
  },
};

const CORE_SPEAK_ORDER: readonly SpeakClipSlot[] = [
  "speak_calm",
  "speak_explain_a",
  "speak_explain_b",
];

/**
 * Weighted anti-repetition speaking transition selector.
 * Preserves I18 (legacy 8-clip packs without speak_calm) and I19b (single-clip packs & deterministic random=0),
 * while unlocking non-repetitive prosody-aware variety across 3- and 4-clip packs.
 */
export function selectNextSpeakClip(input: SpeakTransitionInput): ClipSlot | null {
  const {
    availableClips,
    isFirstSentenceOfTurn,
    recentHistory,
    rollingWindowCounts,
    maxPerWindow = 2,
    energyBand = "calm",
    emotion = "neutral",
    bridgedFrom = null,
    hasRecentBoardContext = false,
    preferredSlot = null,
    allowExpressiveGestures = false,
    random = Math.random,
  } = input;

  const countOf = (slot: ClipSlot): number => rollingWindowCounts?.get(slot) ?? 0;

  if (preferredSlot && availableClips[preferredSlot]) {
    return preferredSlot;
  }

  const corePool = CORE_SPEAK_ORDER.filter((slot) => Boolean(availableClips[slot]));
  const allCoreSaturated =
    Boolean(rollingWindowCounts) &&
    corePool.length > 0 &&
    corePool.every((slot) => countOf(slot) >= maxPerWindow);
  const includeBoard =
    Boolean(availableClips.speak_board) &&
    (hasRecentBoardContext ||
      bridgedFrom === "board" ||
      (allCoreSaturated && countOf("speak_board") < maxPerWindow));
  const orderedSlots: SpeakClipSlot[] = includeBoard
    ? [...CORE_SPEAK_ORDER, "speak_board"]
    : [...CORE_SPEAK_ORDER];
  const pool = orderedSlots.filter((slot) => Boolean(availableClips[slot]));

  if (pool.length === 0) {
    return null;
  }
  if (pool.length === 1) {
    return pool[0]!;
  }

  const lastSlot = recentHistory[0] ?? null;

  // Legacy 8-clip pack compatibility (I18): only speak_explain_a & speak_explain_b exist
  if (
    !availableClips.speak_calm &&
    pool.length === 2 &&
    pool.includes("speak_explain_a") &&
    pool.includes("speak_explain_b")
  ) {
    if (isFirstSentenceOfTurn) return "speak_explain_a";
    return lastSlot === "speak_explain_a" ? "speak_explain_b" : "speak_explain_a";
  }

  // Secondary expressive gesture pool for rich 27-clip packs:
  // - Always available as overflow when all core speaking clips hit the 60s anti-repetition cap
  //   (eliminates the 60-second motion freeze during long continuous lectures).
  // - When Canvas lip-sync is active (`allowExpressiveGestures`), also weaves into continuous
  //   lecturing after the opening beats so body posture stays varied and expressive.
  const availableGestures = EXPRESSIVE_SPEAK_GESTURE_SLOTS.filter(
    (slot) => Boolean(availableClips[slot]) && slot !== lastSlot,
  );
  const pickExpressiveGesture = (preferUnusedOnly: boolean): ClipSlot | null => {
    const unused = availableGestures.filter((slot) => countOf(slot) === 0);
    const underCapGestures = availableGestures.filter((slot) => countOf(slot) < maxPerWindow);
    const gesturePool = unused.length > 0 ? unused : preferUnusedOnly ? [] : underCapGestures;
    if (gesturePool.length === 0) return null;

    const weights = gesturePool.map((slot, idx) => {
      // Favor dedicated Tier-1 teaching gestures before falling back to Tier-2 listening/thinking shifts
      let w = idx < 6 ? 1.45 : 0.75;
      if (energyBand === "emphatic") {
        if (slot === "hint_finger" || slot === "board_point") w *= 1.9;
        else if (slot === "nod_yes" || slot === "react_encourage") w *= 1.35;
      } else if (energyBand === "active") {
        if (slot === "nod_yes" || slot === "board_glance" || slot === "hint_finger") w *= 1.5;
      } else {
        if (slot === "nod_yes" || slot === "listen_tilt" || slot === "idle_glance") w *= 1.4;
      }

      if (hasRecentBoardContext || bridgedFrom === "board") {
        if (slot === "board_glance" || slot === "board_point") w *= 1.9;
      }
      if (emotion === "warm" || emotion === "cheerful") {
        if (slot === "nod_yes" || slot === "react_encourage") w *= 1.6;
      } else if (emotion === "focused") {
        if (slot === "hint_finger" || slot === "board_glance" || slot === "prepare_notes") w *= 1.5;
      } else if (emotion === "curious" || emotion === "playful") {
        if (slot === "listen_tilt" || slot === "think_gaze" || slot === "hint_finger") w *= 1.5;
      }

      if (recentHistory.includes(slot)) w *= 0.35;
      if (countOf(slot) === 0) w *= 1.4;
      return Math.max(0.05, w);
    });
    return pickWeighted(gesturePool, weights, random);
  };

  // Opening sentence of a turn: calm anchor start unless bridged from thinking/hint/board or window-capped
  if (isFirstSentenceOfTurn && bridgedFrom !== "board") {
    if (bridgedFrom === "thinking" || bridgedFrom === "hint") {
      const bridgePool = (["speak_calm", "speak_explain_a", "speak_explain_b"] as const).filter(
        (slot) => Boolean(availableClips[slot]),
      );
      const freshBridge = bridgePool.filter((slot) => countOf(slot) < maxPerWindow);
      const bridgeCandidates = freshBridge.length > 0 ? freshBridge : bridgePool;
      if (bridgeCandidates.length === 1) return bridgeCandidates[0]!;
      const weights = bridgeCandidates.map((slot) => {
        if (slot === "speak_calm") return energyBand === "emphatic" ? 1.1 : 1.8;
        if (slot === "speak_explain_a") return energyBand === "calm" ? 1.4 : 2.1;
        return energyBand === "emphatic" ? 1.5 : 0.7;
      });
      return pickWeighted(bridgeCandidates, weights, random);
    }
    if (availableClips.speak_calm && countOf("speak_calm") < maxPerWindow && lastSlot !== "speak_calm") {
      return "speak_calm";
    }
    const freshOpening = pool.filter((slot) => slot !== lastSlot && countOf(slot) < maxPerWindow);
    if (freshOpening.length > 0) return freshOpening[0]!;
    const anyFreshOpening = pool.filter((slot) => countOf(slot) < maxPerWindow);
    if (anyFreshOpening.length > 0) return anyFreshOpening[0]!;
    const gestureOverflow = pickExpressiveGesture(false);
    if (gestureOverflow) return gestureOverflow;
    if (availableClips.speak_calm) return "speak_calm";
    if (availableClips.speak_explain_a) return "speak_explain_a";
    return pool[0]!;
  }

  const nonImmediate = pool.filter((slot) => slot !== lastSlot);
  const underCap = nonImmediate.filter((slot) => countOf(slot) < maxPerWindow);
  const anyUnderCap = pool.filter((slot) => countOf(slot) < maxPerWindow);

  // If all core speaking clips have hit the 60s rolling cap, draw smoothly from expressive gestures
  // instead of repeating a capped clip or freezing!
  if (rollingWindowCounts && underCap.length === 0) {
    const gestureOverflow = pickExpressiveGesture(false);
    if (gestureOverflow) {
      return gestureOverflow;
    }
  }

  // When Canvas lip-sync is active on a rich pack and the tutor has already delivered >= 2 speaking
  // beats (and was not just on a gesture clip), weave an unused expressive gesture periodically
  // so long lectures combine talking clips and upper-body gestures organically.
  const lastWasCoreSpeak =
    lastSlot === "speak_calm" ||
    lastSlot === "speak_explain_a" ||
    lastSlot === "speak_explain_b" ||
    lastSlot === "speak_board";
  if (
    allowExpressiveGestures &&
    lastWasCoreSpeak &&
    recentHistory.length >= 2 &&
    availableGestures.length >= 3 &&
    random() < (allCoreSaturated ? 0.85 : 0.36)
  ) {
    const wovenGesture = pickExpressiveGesture(true);
    if (wovenGesture) {
      return wovenGesture;
    }
  }

  const candidates =
    underCap.length > 0
      ? underCap
      : anyUnderCap.length > 0
        ? anyUnderCap
        : nonImmediate;
  if (candidates.length === 1) {
    return candidates[0]!;
  }

  const fromKey: SpeakClipSlot | "start" =
    lastSlot === "speak_calm" ||
    lastSlot === "speak_explain_a" ||
    lastSlot === "speak_explain_b" ||
    lastSlot === "speak_board"
      ? lastSlot
      : "start";

  const secondLast = recentHistory[1] ?? null;
  const thirdLast = recentHistory[2] ?? null;

  const weights = candidates.map((slot) => {
    let w = SPEAK_TRANSITION_MATRIX[fromKey][slot] || 1.0;

    // Prosody energy modulation
    if (energyBand === "emphatic") {
      if (slot === "speak_explain_b") w *= 1.85;
      else if (slot === "speak_explain_a") w *= 1.35;
      else if (slot === "speak_calm") w *= 0.55;
    } else if (energyBand === "active") {
      if (slot === "speak_explain_a") w *= 1.45;
      else if (slot === "speak_explain_b") w *= 1.25;
      else if (slot === "speak_calm") w *= 0.95;
    } else {
      if (slot === "speak_calm") w *= 1.55;
      else if (slot === "speak_explain_b") w *= 0.75;
    }

    // Emotion modulation
    if (emotion === "focused" || emotion === "curious") {
      if (slot === "speak_explain_b" || slot === "speak_board") w *= 1.25;
    } else if (emotion === "warm" || emotion === "concerned") {
      if (slot === "speak_calm") w *= 1.3;
    } else if (emotion === "cheerful" || emotion === "playful") {
      if (slot === "speak_explain_a") w *= 1.3;
    }

    // Anti-repetition recency decay (prevents A-B-A-B mechanical ping-pong across >=3 clips)
    if (candidates.length >= 2 && slot === secondLast) {
      w *= 0.28;
    } else if (slot === thirdLast) {
      w *= 0.65;
    } else if (!recentHistory.includes(slot)) {
      w *= 1.35;
    }

    // Rolling-window balance: strongly prefer unused slots in the current 60s window
    if (rollingWindowCounts) {
      const seen = countOf(slot);
      if (seen === 0) w *= 1.8;
      else if (seen >= maxPerWindow) w *= 0.1;
    }

    return Math.max(0.05, w);
  });

  return pickWeighted(candidates, weights, random);
}

function pickWeighted<T>(items: readonly T[], weights: readonly number[], random: () => number): T {
  const total = weights.reduce((sum, v) => sum + v, 0);
  if (total <= 0) return items[0]!;
  let cursor = random() * total;
  for (let i = 0; i < items.length; i += 1) {
    cursor -= weights[i]!;
    if (cursor < 0) return items[i]!;
  }
  return items[items.length - 1]!;
}

export interface ProsodyDecision {
  /** Smoothed [0, 1] level for subtle visual micro-presence. */
  presenceLevel: number;
  /** Current prosodic energy band. */
  energyBand: ProsodyEnergyBand;
  /** True on rising emphasis crest. */
  emphasisPeak: boolean;
  /** True on natural breath pause between spoken clauses. */
  clausePause: boolean;
  /** Total detected spoken clauses in current turn. */
  clauseCount: number;
  /** Suggested choreography transition when speaking continuously. */
  suggestion: "none" | "shift_speak_clip" | "interject_hint" | "interject_ack";
}

/** Minimum time a speaking clip stays visible before live prosody triggers an intra-sentence switch. */
export const MIN_PROSODY_CLIP_DWELL_MS = 2_800;
/** Cooldown between automatic prosodic one-shot interjections (hint_finger / nod_yes). */
export const PROSODY_INTERJECT_COOLDOWN_MS = 12_000;

/**
 * Tracks real-time speech RMS energy, emphasis crests, clause breath valleys, and speaking duration
 * to drive short-drama-style automatic gesture progression during continuous speech.
 */
export class SpeechProsodyTracker {
  private fastRms = 0;
  private slowRms = 0;
  private presenceLevel = 0;
  private lastSampleMs = 0;
  private clipStartedMs = 0;
  private voicedMsInClause = 0;
  private silenceMsInValley = 0;
  private highEnergyMs = 0;
  private pauseFiredInValley = false;
  private peakCooldownUntilMs = 0;
  private lastInterjectAtMs = -PROSODY_INTERJECT_COOLDOWN_MS;
  private clauseCount = 0;

  resetTurn(nowMs = 0): void {
    this.fastRms = 0;
    this.slowRms = 0;
    this.presenceLevel = 0;
    this.lastSampleMs = nowMs;
    this.clipStartedMs = nowMs;
    this.voicedMsInClause = 0;
    this.silenceMsInValley = 0;
    this.highEnergyMs = 0;
    this.pauseFiredInValley = false;
    this.peakCooldownUntilMs = nowMs;
    this.clauseCount = 0;
  }

  markClipSwitched(nowMs: number): void {
    this.clipStartedMs = nowMs;
    this.highEnergyMs = 0;
  }

  getEnergyBand(): ProsodyEnergyBand {
    const ref = Math.max(this.fastRms, this.slowRms);
    if (ref >= 0.52) return "emphatic";
    if (ref >= 0.24) return "active";
    return "calm";
  }

  getPresenceLevel(): number {
    return this.presenceLevel;
  }

  pushLevel(
    rawLevel: number,
    nowMs: number,
    ctx: {
      isSpeaking: boolean;
      currentSlot: ClipSlot | null;
      emotion: TutorEmotion;
      hasHintClip: boolean;
      hasAckClip: boolean;
    },
  ): ProsodyDecision {
    const level = Number.isFinite(rawLevel) ? Math.max(0, Math.min(1, rawLevel)) : 0;
    const dtMs = this.lastSampleMs > 0 ? Math.max(0, Math.min(250, nowMs - this.lastSampleMs)) : 40;
    this.lastSampleMs = nowMs;
    if (this.clipStartedMs === 0) this.clipStartedMs = nowMs;

    const prevSlow = this.slowRms;
    this.fastRms = this.fastRms + (level - this.fastRms) * 0.42;
    this.slowRms = this.slowRms + (level - this.slowRms) * 0.1;

    // Fast attack, gentle release for organic visual micro-presence
    const presenceAlpha = level > this.presenceLevel ? 0.38 : 0.14;
    this.presenceLevel = Math.max(0, Math.min(1, this.presenceLevel + (level - this.presenceLevel) * presenceAlpha));

    if (!ctx.isSpeaking) {
      return {
        presenceLevel: this.presenceLevel,
        energyBand: this.getEnergyBand(),
        emphasisPeak: false,
        clausePause: false,
        clauseCount: this.clauseCount,
        suggestion: "none",
      };
    }

    let emphasisPeak = false;
    let clausePause = false;

    if (this.fastRms >= 0.12) {
      this.voicedMsInClause += dtMs;
      this.silenceMsInValley = 0;
      this.pauseFiredInValley = false;
    } else {
      this.silenceMsInValley += dtMs;
      if (
        !this.pauseFiredInValley &&
        this.voicedMsInClause >= 420 &&
        this.silenceMsInValley >= 150
      ) {
        clausePause = true;
        this.pauseFiredInValley = true;
        this.voicedMsInClause = 0;
        this.clauseCount += 1;
      }
    }

    if (this.fastRms >= 0.62) {
      this.highEnergyMs += dtMs;
    } else {
      this.highEnergyMs = Math.max(0, this.highEnergyMs - dtMs * 0.5);
    }

    if (
      nowMs >= this.peakCooldownUntilMs &&
      ((this.fastRms >= 0.56 && this.fastRms - prevSlow >= 0.15) || this.highEnergyMs >= 220)
    ) {
      emphasisPeak = true;
      this.highEnergyMs = 0;
      this.peakCooldownUntilMs = nowMs + 1_600;
    }

    const energyBand = this.getEnergyBand();
    const clipDwellMs = nowMs - this.clipStartedMs;
    let suggestion: ProsodyDecision["suggestion"] = "none";

    if (clipDwellMs >= MIN_PROSODY_CLIP_DWELL_MS) {
      const canInterject = nowMs - this.lastInterjectAtMs >= PROSODY_INTERJECT_COOLDOWN_MS;
      if (
        emphasisPeak &&
        canInterject &&
        ctx.hasHintClip &&
        (ctx.emotion === "focused" || ctx.emotion === "curious" || ctx.emotion === "playful") &&
        (this.fastRms >= 0.68 || (this.fastRms >= 0.56 && level >= 0.72))
      ) {
        suggestion = "interject_hint";
        this.lastInterjectAtMs = nowMs;
      } else if (
        clausePause &&
        canInterject &&
        ctx.hasAckClip &&
        this.clauseCount >= 2 &&
        (ctx.emotion === "warm" || ctx.emotion === "cheerful")
      ) {
        suggestion = "interject_ack";
        this.lastInterjectAtMs = nowMs;
      } else if (
        clausePause ||
        (emphasisPeak && (ctx.currentSlot === "speak_calm" || clipDwellMs >= 3_600)) ||
        clipDwellMs >= 6_200
      ) {
        suggestion = "shift_speak_clip";
      }
    }

    return {
      presenceLevel: this.presenceLevel,
      energyBand,
      emphasisPeak,
      clausePause,
      clauseCount: this.clauseCount,
      suggestion,
    };
  }
}

const CLAUSE_BREAK_CHARS = new Set([",", "，", "、", ";", "；", ":", "：", "—", "…", ".", "。", "!", "！", "?", "？"]);
const EMPHASIS_CHARS = new Set(["!", "！", "?", "？"]);

/**
 * Deterministic text-prosody envelope [0, 1] for non-PCM speech modes (text dwell / browser TTS),
 * producing realistic clause breath dips at punctuation and natural syllable cadence.
 */
export function computeTextSpeechEnvelope(text: string, progress01: number): number {
  const trimmed = text.trim();
  if (!trimmed) return 0;
  const p = Math.max(0, Math.min(1, progress01));
  if (p >= 0.96) return 0.04;

  const chars = Array.from(trimmed);
  const len = chars.length;
  const idx = Math.min(len - 1, Math.floor(p * len));
  const ch = chars[idx] ?? "";
  const prev = idx > 0 ? (chars[idx - 1] ?? "") : "";

  if (CLAUSE_BREAK_CHARS.has(ch) || CLAUSE_BREAK_CHARS.has(prev)) {
    return 0.03;
  }

  const hasExclaim = chars.some((c) => EMPHASIS_CHARS.has(c));
  const base = hasExclaim ? 0.44 : 0.34;
  const syllableWave = Math.sin(p * Math.max(3, len * 0.85) * Math.PI) * 0.14;
  const phraseArc = Math.sin(p * Math.PI) * (hasExclaim ? 0.24 : 0.14);
  return Math.max(0.14, Math.min(0.86, base + syllableWave + phraseArc));
}
