import { parseSemanticCue } from "@companion-space/avatar-engine/choreographer";
import type {
  OneShotKind,
  SemanticCueDirective,
  Situation,
  TutorEmotion,
} from "@companion-space/avatar-engine/types";
import type { LessonEvent } from "../classroom/timeline";

export interface ReplayChoreographyResult {
  situation: Situation;
  sentenceSeq: number;
  cue: SemanticCueDirective | null;
  oneShot: OneShotKind | null;
  emotion: TutorEmotion;
}

const TEACH_CUE_CYCLE: readonly SemanticCueDirective[] = [
  { preferredSpeakSlot: "speak_explain_a", look: "student", emotion: "focused" },
  { preferredSpeakSlot: "speak_explain_b", look: "student", emotion: "focused" },
  { preferredSpeakSlot: "speak_calm", look: "student", emotion: "warm" },
  { oneShot: "hint", look: "student", emotion: "playful" },
  { oneShot: "ack", look: "student", emotion: "warm" },
  { preferredSpeakSlot: "speak_explain_a", look: "student", emotion: "curious" },
  { preferredSpeakSlot: "speak_explain_b", look: "student", emotion: "warm" },
];

const OPENING_CUE: SemanticCueDirective = {
  oneShot: "greet",
  look: "student",
  emotion: "cheerful",
};

const QUESTION_RE = /[?？吗呢]/;
const EMPHASIS_RE = /[!！注意重点关键记住一定千万]/;
const BOARD_REF_RE = /板书|公式|上面|这里|看这|步骤|集合|样本/;

function isValidEmotion(raw: unknown): raw is TutorEmotion {
  return (
    raw === "neutral" ||
    raw === "warm" ||
    raw === "cheerful" ||
    raw === "curious" ||
    raw === "focused" ||
    raw === "playful" ||
    raw === "concerned"
  );
}

/**
 * Derive rich contextual choreography for replay / pre-recorded lesson streams
 * (including legacy cue-less recordings such as sample replay.json).
 */
export function resolveReplayChoreography(params: {
  events: readonly LessonEvent[];
  position: number;
  playing: boolean;
  speaking: boolean;
  hasTray: boolean;
  fallbackEmotion: TutorEmotion;
  boardGuiding: boolean;
}): ReplayChoreographyResult {
  const { events, position, playing, speaking, hasTray, fallbackEmotion, boardGuiding } = params;
  const current = position > 0 ? events[position - 1] : undefined;

  let sayCount = 0;
  let hasUnspokenBoard = false;
  let latestExplicitCue: SemanticCueDirective | null = null;
  let latestCueSeq = -1;
  let stage = "opening";

  const endIndex = Math.min(position, events.length);
  for (let i = 0; i < endIndex; i += 1) {
    const ev = events[i]!;
    const isCurrent = i === endIndex - 1;
    if (ev.type === "state" && typeof ev.data.stage === "string") {
      stage = ev.data.stage;
    } else if (
      ev.type === "board" ||
      ev.type === "mark" ||
      ev.type === "board_param" ||
      ev.type === "point" ||
      ev.type === "slide_step"
    ) {
      hasUnspokenBoard = ev.data.op !== "clear";
    } else if (ev.type === "cue") {
      latestExplicitCue = parseSemanticCue(ev.data, ev.seq);
      latestCueSeq = ev.seq;
    } else if (ev.type === "say") {
      sayCount += 1;
      if (!isCurrent) {
        hasUnspokenBoard = false;
      }
    }
  }

  const gen = current?.gen ?? 0;
  const seg =
    current?.type === "say" && typeof current.data.seg === "number"
      ? current.data.seg
      : sayCount;
  const sentenceSeq = gen * 1000 + Math.max(0, seg);

  const situation: Situation = hasTray
    ? "wait"
    : playing && speaking
      ? boardGuiding
        ? "speaking_board"
        : "speaking"
      : playing
        ? "thinking"
        : position === 0
          ? "idle"
          : "paused";

  if (!current) {
    return {
      situation,
      sentenceSeq,
      cue: null,
      oneShot: null,
      emotion: fallbackEmotion,
    };
  }

  if (current.type === "cue") {
    const parsed = parseSemanticCue(current.data, current.seq);
    return {
      situation,
      sentenceSeq,
      cue: parsed,
      oneShot: parsed.oneShot ?? null,
      emotion: parsed.emotion ?? fallbackEmotion,
    };
  }

  if (current.type === "point" || current.type === "slide_step") {
    const cue: SemanticCueDirective = {
      look: "board",
      pose: "board_guiding",
      oneShot: "board_point",
      preferredSpeakSlot: "speak_board",
      emotion: "focused",
      seq: current.seq,
    };
    return {
      situation: playing && speaking ? "speaking_board" : situation,
      sentenceSeq,
      cue,
      oneShot: "board_point",
      emotion: "focused",
    };
  }

  if (current.type === "board" && current.data.op !== "clear") {
    const cue: SemanticCueDirective = {
      look: "board",
      pose: "board_guiding",
      oneShot: "board_glance",
      preferredSpeakSlot: "speak_board",
      emotion: "focused",
      seq: current.seq,
    };
    return {
      situation,
      sentenceSeq,
      cue,
      oneShot: "board_glance",
      emotion: "focused",
    };
  }

  if (current.type === "judge") {
    const verdict = typeof current.data.verdict === "string" ? current.data.verdict : "";
    if (verdict) {
      const correct = verdict === "correct";
      const oneShot: OneShotKind = correct ? "praise" : "comfort";
      const emotion: TutorEmotion = correct ? "cheerful" : "warm";
      return {
        situation,
        sentenceSeq,
        cue: { oneShot, look: "student", emotion, seq: current.seq },
        oneShot,
        emotion,
      };
    }
  }

  if (current.type === "say") {
    const text = typeof current.data.text === "string" ? current.data.text : "";
    const explicitEmotion = isValidEmotion(current.data.emotion) ? current.data.emotion : undefined;

    // Respect explicit cue immediately preceding this say event if present in the stream
    if (latestExplicitCue && latestCueSeq >= current.seq - 2) {
      return {
        situation:
          playing && speaking
            ? latestExplicitCue.look === "board" || boardGuiding
              ? "speaking_board"
              : "speaking"
            : situation,
        sentenceSeq,
        cue: { ...latestExplicitCue, seq: current.seq },
        oneShot: latestExplicitCue.oneShot ?? null,
        emotion: explicitEmotion ?? latestExplicitCue.emotion ?? fallbackEmotion,
      };
    }

    // Opening first sentence -> warm greeting wave
    if (stage === "opening" && sayCount === 1) {
      return {
        situation,
        sentenceSeq,
        cue: { ...OPENING_CUE, seq: current.seq },
        oneShot: "greet",
        emotion: explicitEmotion ?? "cheerful",
      };
    }

    // Unspoken board write/mark immediately preceding this say or explicit board reference -> look/point toward board
    if (hasUnspokenBoard || BOARD_REF_RE.test(text)) {
      const cue: SemanticCueDirective = {
        look: "board",
        pose: "board_guiding",
        preferredSpeakSlot: "speak_board",
        oneShot: hasUnspokenBoard ? "board_point" : "board_glance",
        emotion: explicitEmotion ?? "focused",
        seq: current.seq,
      };
      return {
        situation: playing && speaking ? "speaking_board" : situation,
        sentenceSeq,
        cue,
        oneShot: null,
        emotion: explicitEmotion ?? "focused",
      };
    }

    // Questioning or emphatic clauses get natural varied gestures
    if (QUESTION_RE.test(text)) {
      const cue: SemanticCueDirective = {
        look: "student",
        oneShot: "ack",
        preferredSpeakSlot: "speak_calm",
        emotion: explicitEmotion ?? "curious",
        seq: current.seq,
      };
      return {
        situation,
        sentenceSeq,
        cue,
        oneShot: null,
        emotion: explicitEmotion ?? "curious",
      };
    }

    if (EMPHASIS_RE.test(text)) {
      const cue: SemanticCueDirective = {
        look: "student",
        oneShot: "hint",
        preferredSpeakSlot: "speak_explain_b",
        emotion: explicitEmotion ?? "playful",
        seq: current.seq,
      };
      return {
        situation,
        sentenceSeq,
        cue,
        oneShot: null,
        emotion: explicitEmotion ?? "playful",
      };
    }

    // Varied non-repeating lecture choreography cycle
    const cycled = TEACH_CUE_CYCLE[(Math.max(1, sayCount) - 1) % TEACH_CUE_CYCLE.length]!;
    return {
      situation,
      sentenceSeq,
      cue: {
        ...cycled,
        emotion: explicitEmotion ?? cycled.emotion,
        seq: current.seq,
      },
      oneShot: null,
      emotion: explicitEmotion ?? cycled.emotion ?? fallbackEmotion,
    };
  }

  return {
    situation,
    sentenceSeq,
    cue: null,
    oneShot: null,
    emotion: fallbackEmotion,
  };
}
