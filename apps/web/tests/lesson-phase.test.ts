import { describe, expect, it } from "vitest";
import { phaseToSituation } from "@companion-space/avatar-engine/choreographer";
import {
  isJudgingActive,
  lessonPhase,
  phaseStatusKey,
  reconnectDelayMs,
  resolvePhasePose,
  SPEAKING_TURN_GRACE_MS,
  type LessonPhaseInput,
} from "../src/features/classroom/lesson-phase";
import { advanceClassroom, initialClassroom } from "../src/features/classroom/lesson-state";
import { resolveReplayChoreography } from "../src/features/replay/replay-choreography";
import { buildReplayTimeline, formatMediaTime, indexAtTimeMs } from "../src/features/replay/replay-timeline";
import type { LessonEvent } from "../src/features/classroom/timeline";

function evt(seq: number, gen: number, type: string, data: Record<string, unknown> = {}): LessonEvent {
  return {
    lesson_id: "lesson-1",
    seq,
    gen,
    t_ms: seq * 100,
    type,
    data,
  };
}

function baseInput(overrides: Partial<LessonPhaseInput> = {}): LessonPhaseInput {
  return {
    loading: false,
    preparing: false,
    connected: true,
    started: true,
    resuming: false,
    reconnectAttempt: 0,
    fatalError: false,
    recording: false,
    audioSpeaking: false,
    audioBuffering: false,
    audioMode: true,
    pendingSubmit: null,
    previewVerdict: null,
    classroom: initialClassroom,
    roomSeq: 0,
    hasFirstBeat: true,
    ending: false,
    ended: false,
    tabPaused: false,
    quietCompanion: false,
    errorSeq: 0,
    ...overrides,
  };
}

describe("lessonPhase explicit state machine (experience-design §5.6.2)", () => {
  it("enters lobby on first visit (never paused) and paused only if lesson started previously", () => {
    expect(lessonPhase(baseInput({ started: false, roomSeq: 0, hasFirstBeat: false }))).toBe("lobby");
    expect(lessonPhase(baseInput({ started: false, roomSeq: 3, hasFirstBeat: true }))).toBe("paused");
    expect(lessonPhase(baseInput({ started: false, tabPaused: true, roomSeq: 0, hasFirstBeat: false }))).toBe("paused");
  });

  it("distinguishes buffering from speaking so avatar never speaks before audio starts", () => {
    const buffering = lessonPhase(baseInput({ audioBuffering: true, audioSpeaking: false }));
    expect(buffering).toBe("buffering");
    expect(
      resolvePhasePose(buffering, {
        quietCompanion: false,
        instantAction: null,
        classroom: initialClassroom,
        audioSpeaking: false,
      }),
    ).toBe("thinking");

    const speaking = lessonPhase(baseInput({ audioBuffering: false, audioSpeaking: true }));
    expect(speaking).toBe("speaking");
    expect(
      resolvePhasePose(speaking, {
        quietCompanion: false,
        instantAction: null,
        classroom: initialClassroom,
        audioSpeaking: true,
      }),
    ).toBe("greeting");
  });

  it("covers voice mode with judge.preview exiting judging immediately into feedback", () => {
    let state = advanceClassroom(initialClassroom, evt(1, 1, "ask", {
      kind: "item",
      purpose: "check",
      item_id: "q1",
      widget: { type: "choice", stem: "Pick A", options: [{ key: "A", text: "Yes" }, { key: "B", text: "No" }] },
    }));

    // Student submits objective answer -> enters judging
    const submit = { itemId: "q1", askSeq: 1, errorSeq: 0, submittedAtMs: 1000 };
    expect(lessonPhase(baseInput({ classroom: state, pendingSubmit: submit }))).toBe("judging");
    expect(phaseStatusKey("judging", false)).toBe("judging");

    // Judge preview arrives before realizer finishes -> leaves judging into feedback
    expect(
      lessonPhase(baseInput({
        classroom: state,
        pendingSubmit: submit,
        previewVerdict: { askSeq: 1, verdict: "correct" },
      })),
    ).toBe("feedback");

    // Full judge event arrives, followed by beat.start -> remains in feedback (never awaiting!)
    state = advanceClassroom(state, evt(2, 1, "judge", { verdict: "correct" }));
    state = advanceClassroom(state, evt(3, 2, "beat.start", { move: "TEACH" }));
    expect(state.judge).toBe("correct");
    expect(lessonPhase(baseInput({ classroom: state, pendingSubmit: submit, audioSpeaking: true }))).toBe("feedback");
  });

  it("covers text mode where audioMode=false and speaking is true during caption dwell", () => {
    const state = advanceClassroom(initialClassroom, evt(1, 1, "say", { text: "先看条件", seg: 1 }));
    expect(
      lessonPhase(baseInput({
        audioMode: false,
        audioSpeaking: true,
        classroom: state,
      })),
    ).toBe("speaking");
    expect(state.spokenLog).toHaveLength(1);
    expect(state.spokenLog[0]?.text).toBe("先看条件");
  });

  it("unlocks tray and returns to awaiting when error occurs or 20s judging timeout fires", () => {
    const state = advanceClassroom(initialClassroom, evt(1, 1, "ask", {
      kind: "item",
      purpose: "check",
      item_id: "q1",
      widget: { type: "choice", stem: "Pick A", options: [{ key: "A", text: "Yes" }] },
    }));
    const submit = { itemId: "q1", askSeq: 1, errorSeq: 2, submittedAtMs: 1000 };

    // Error arrives (errorSeq increments to 3) -> exits judging back to awaiting
    expect(isJudgingActive({ pendingSubmit: submit, previewVerdict: null, classroom: state, audioSpeaking: false, errorSeq: 3 })).toBe(false);
    expect(lessonPhase(baseInput({ classroom: state, pendingSubmit: submit, errorSeq: 3 }))).toBe("awaiting");

    // 20s timeout fires -> exits judging back to awaiting
    expect(lessonPhase(baseInput({
      classroom: state,
      pendingSubmit: { ...submit, timedOut: true },
      errorSeq: 2,
    }))).toBe("awaiting");
  });

  it("does not enter judging for ack questions and clears judge when the same item is re-asked", () => {
    const ackState = advanceClassroom(initialClassroom, evt(1, 1, "ask", {
      kind: "ack",
      purpose: "continue",
    }));
    expect(lessonPhase(baseInput({ classroom: ackState, pendingSubmit: null }))).toBe("awaiting");

    // Same item re-asked after incorrect verdict clears judge cleanly
    let state = advanceClassroom(initialClassroom, evt(1, 1, "ask", {
      kind: "item",
      purpose: "check",
      item_id: "q1",
      widget: { type: "choice", stem: "Try again", options: [{ key: "A", text: "1" }, { key: "B", text: "2" }] },
    }));
    state = advanceClassroom(state, evt(2, 1, "judge", { verdict: "incorrect" }));
    expect(state.judge).toBe("incorrect");
    // Re-asking q1 without beat.start still clears judge because judge was set
    state = advanceClassroom(state, evt(3, 2, "ask", {
      kind: "item",
      purpose: "check",
      item_id: "q1",
      widget: { type: "choice", stem: "Try again", options: [{ key: "A", text: "1" }, { key: "B", text: "2" }] },
    }));
    expect(state.judge).toBeUndefined();
    expect(state.askSeq).toBe(3);
    expect(lessonPhase(baseInput({ classroom: state }))).toBe("awaiting");
  });

  it("handles show_answer (judge without verdict) and partial verdict properly", () => {
    let state = advanceClassroom(initialClassroom, evt(1, 1, "ask", {
      kind: "item",
      purpose: "check",
      item_id: "q1",
      widget: { type: "choice", stem: "Pick", options: [{ key: "A", text: "1" }] },
    }));

    // show_answer returns answer without verdict -> stays awaiting, stores revealedAnswer
    state = advanceClassroom(state, evt(2, 1, "judge", { answer: "A" }));
    expect(state.judge).toBeUndefined();
    expect(state.revealedAnswer).toBe("A");
    expect(lessonPhase(baseInput({ classroom: state }))).toBe("awaiting");

    // partial verdict enters feedback with non-praise comfort action
    state = advanceClassroom(state, evt(3, 1, "judge", { verdict: "partial" }));
    expect(state.judge).toBe("partial");
    expect(state.avatar.instantAction).toBe("gentle_encourage");
    expect(lessonPhase(baseInput({ classroom: state }))).toBe("feedback");
  });

  it("inserts adaptation and stage dividers on beat.start and state transitions", () => {
    let state = advanceClassroom(initialClassroom, evt(1, 1, "state", { stage: "teaching", paused: false }));
    expect(state.dividers.some((d) => d.kind === "stage" && d.stage === "teaching")).toBe(true);
    state = advanceClassroom(state, evt(2, 2, "beat.start", { move: "REEXPLAIN", style: "analogy", attempt: 2 }));
    expect(state.dividers.some((d) => d.kind === "reexplain" && d.style === "analogy" && d.repeat === 2)).toBe(true);
    state = advanceClassroom(state, evt(3, 3, "beat.start", { move: "PREREQ_REMEDIATE", kp_name: "导数定义" }));
    expect(state.dividers.some((d) => d.kind === "prereq" && d.kpName === "导数定义")).toBe(true);
  });

  it("uses unbounded exponential backoff capped at 15s and builds time-based replay timelines", () => {
    expect(reconnectDelayMs(1)).toBe(500);
    expect(reconnectDelayMs(2)).toBeGreaterThan(reconnectDelayMs(1));
    expect(reconnectDelayMs(5)).toBeLessThanOrEqual(15_000);
    expect(reconnectDelayMs(100)).toBe(15_000);

    const sampleEvents = [
      evt(1, 1, "beat.start", { move: "OPEN" }),
      evt(2, 1, "say", { text: "先确认已知条件。", seg: 1 }),
      evt(3, 1, "board", { id: "b1", type: "text", content: "条件" }),
      evt(4, 1, "say", { text: "接下来我们一步步看结论。", seg: 2 }),
    ];
    const timeline = buildReplayTimeline(sampleEvents);
    expect(timeline.offsetsMs).toHaveLength(5);
    expect(timeline.totalMs).toBeGreaterThan(2000);
    expect(indexAtTimeMs(timeline, 0)).toBe(0);
    expect(indexAtTimeMs(timeline, timeline.totalMs)).toBe(4);
    expect(formatMediaTime(65_000)).toBe("01:05");
  });

  it("holds speaking phase across brief inter-clause buffering gaps without flashing thinking", () => {
    expect(SPEAKING_TURN_GRACE_MS).toBeGreaterThanOrEqual(800);
    // Pre-speech buffering (speakingHold=false) MUST remain buffering -> thinking
    const preSpeech = lessonPhase(baseInput({ audioBuffering: true, audioSpeaking: false, speakingHold: false }));
    expect(preSpeech).toBe("buffering");
    expect(phaseToSituation(preSpeech, { speaking: false })).toBe("thinking");

    // Inter-clause buffering gap (speakingHold=true) stays speaking so speaking rotation never resets
    const interClause = lessonPhase(baseInput({ audioBuffering: true, audioSpeaking: false, speakingHold: true }));
    expect(interClause).toBe("speaking");
    expect(phaseToSituation(interClause, { speaking: true })).toBe("speaking");

    // When an ask tray opens, speakingHold does NOT block awaiting
    const asked = advanceClassroom(initialClassroom, evt(1, 1, "ask", {
      kind: "ack",
      purpose: "continue",
    }));
    expect(lessonPhase(baseInput({ classroom: asked, audioSpeaking: false, speakingHold: true }))).toBe("awaiting");
  });

  it("synthesizes varied non-repeating choreography for cue-less replay recordings", () => {
    const sampleEvents: LessonEvent[] = [
      evt(1, 1, "state", { stage: "opening" }),
      evt(2, 1, "say", { seg: 1, text: "你好，今天我们一起看条件概率。" }),
      evt(3, 1, "state", { stage: "teaching" }),
      evt(4, 1, "board", { id: "b1", type: "text", content: "P(A|B) = P(AB)/P(B)" }),
      evt(5, 1, "say", { seg: 2, text: "看黑板上的公式，这是核心定义。" }),
      evt(6, 1, "say", { seg: 3, text: "你有没有注意到分母变成了事件B？" }),
      evt(7, 1, "say", { seg: 4, text: "一定要记住这个关键结论！" }),
      evt(8, 1, "say", { seg: 5, text: "我们再用掷骰子的例子来验证一遍。" }),
      evt(9, 1, "judge", { verdict: "correct" }),
    ];

    const opening = resolveReplayChoreography({
      events: sampleEvents,
      position: 2,
      playing: true,
      speaking: true,
      hasTray: false,
      fallbackEmotion: "warm",
      boardGuiding: false,
    });
    expect(opening.oneShot).toBe("greet");
    expect(opening.situation).toBe("speaking");

    const boardExplain = resolveReplayChoreography({
      events: sampleEvents,
      position: 5,
      playing: true,
      speaking: true,
      hasTray: false,
      fallbackEmotion: "warm",
      boardGuiding: false,
    });
    expect(boardExplain.situation).toBe("speaking_board");
    expect(boardExplain.cue?.preferredSpeakSlot).toBe("speak_board");

    const question = resolveReplayChoreography({
      events: sampleEvents,
      position: 6,
      playing: true,
      speaking: true,
      hasTray: false,
      fallbackEmotion: "warm",
      boardGuiding: false,
    });
    expect(question.emotion).toBe("curious");
    expect(question.cue?.oneShot).toBe("ack");

    const emphasis = resolveReplayChoreography({
      events: sampleEvents,
      position: 7,
      playing: true,
      speaking: true,
      hasTray: false,
      fallbackEmotion: "warm",
      boardGuiding: false,
    });
    expect(emphasis.cue?.oneShot).toBe("hint");
    expect(emphasis.sentenceSeq).toBeGreaterThan(question.sentenceSeq);

    const judge = resolveReplayChoreography({
      events: sampleEvents,
      position: 9,
      playing: true,
      speaking: false,
      hasTray: false,
      fallbackEmotion: "warm",
      boardGuiding: false,
    });
    expect(judge.oneShot).toBe("praise");
  });
});
