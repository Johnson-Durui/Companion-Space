import { afterEach, describe, expect, it, vi } from "vitest";
import { LoopPackVideoDriver } from "../loop-pack-driver";
import type { ClipSlot, OneShotKind, Situation, TutorEmotion, VideoAvatarRuntimeConfig } from "../types";

const FULL_LECTURE_CLIPS: Partial<Record<ClipSlot, string>> = {
  idle_breathe: "/clips/idle_breathe.webm",
  idle_glance: "/clips/idle_glance.webm",
  idle_fidget: "/clips/idle_fidget.webm",
  listen_nod: "/clips/listen_nod.webm",
  listen_tilt: "/clips/listen_tilt.webm",
  wait_gentle: "/clips/wait_gentle.webm",
  think_gaze: "/clips/think_gaze.webm",
  think_chin: "/clips/think_chin.webm",
  prepare_notes: "/clips/prepare_notes.webm",
  read_answer: "/clips/read_answer.webm",
  speak_calm: "/clips/speak_calm.webm",
  speak_explain_a: "/clips/speak_explain_a.webm",
  speak_explain_b: "/clips/speak_explain_b.webm",
  speak_board: "/clips/speak_board.webm",
  board_point: "/clips/board_point.webm",
  board_glance: "/clips/board_glance.webm",
  greet_wave: "/clips/greet_wave.webm",
  farewell_wave: "/clips/farewell_wave.webm",
  react_praise: "/clips/react_praise.webm",
  react_clap: "/clips/react_clap.webm",
  react_surprise: "/clips/react_surprise.webm",
  react_comfort: "/clips/react_comfort.webm",
  react_encourage: "/clips/react_encourage.webm",
  react_celebrate: "/clips/react_celebrate.webm",
  hint_finger: "/clips/hint_finger.webm",
  nod_yes: "/clips/nod_yes.webm",
  intro_voice: "/clips/intro_voice.webm",
};

/** Deterministic Mulberry32 PRNG for reproducible GM motion naturalness tests. */
function createSeededRng(seed: number): () => number {
  let state = seed >>> 0;
  return () => {
    state = (state + 0x6d2b79f5) >>> 0;
    let t = Math.imul(state ^ (state >>> 15), 1 | state);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

interface ClipEvent {
  timeMs: number;
  slot: ClipSlot;
}

/**
 * Computes the maximum number of times any single clip starts within any 60-second
 * rolling window [t, t + 60_000).
 */
function maxOccurrencesInRollingWindow(
  events: readonly ClipEvent[],
  windowMs = 60_000,
): { maxCount: number; worstClip: ClipSlot | null; windowStartMs: number } {
  let maxCount = 0;
  let worstClip: ClipSlot | null = null;
  let windowStartMs = 0;

  for (let i = 0; i < events.length; i += 1) {
    const startMs = events[i]!.timeMs;
    const endMs = startMs + windowMs;
    const counts = new Map<ClipSlot, number>();
    for (let j = i; j < events.length && events[j]!.timeMs < endMs; j += 1) {
      const slot = events[j]!.slot;
      const next = (counts.get(slot) ?? 0) + 1;
      counts.set(slot, next);
      if (next > maxCount) {
        maxCount = next;
        worstClip = slot;
        windowStartMs = startMs;
      }
    }
  }
  return { maxCount, worstClip, windowStartMs };
}

function createSimulationHarness(defaultDurationSec = 5.2) {
  const videos: Array<{
    src: string;
    loop: boolean;
    duration: number;
    readyState: number;
    currentTime: number;
    dataset: Record<string, string>;
    style: Record<string, unknown>;
    onended: (() => void) | null;
    onerror: (() => void) | null;
  }> = [];

  const makeElement = (tag: string) => {
    const attrs = new Map<string, string>();
    const listeners = new Map<string, Set<() => void>>();
    const style: Record<string, unknown> = {
      setProperty(k: string, v: string) {
        style[k] = v;
      },
    };
    const el = {
      tagName: tag.toUpperCase(),
      className: "",
      dataset: {} as Record<string, string>,
      style,
      children: [] as unknown[],
      src: "",
      loop: false,
      muted: false,
      playsInline: false,
      preload: "",
      readyState: 4,
      duration: defaultDurationSec,
      currentTime: 0,
      onended: null as (() => void) | null,
      onerror: null as (() => void) | null,
      append(...items: unknown[]) {
        this.children.push(...items);
      },
      replaceChildren(...items: unknown[]) {
        this.children = [...items];
      },
      remove() {},
      getAttribute(name: string) {
        return name === "src" ? (this.src || null) : (attrs.get(name) ?? null);
      },
      setAttribute(name: string, value: string) {
        attrs.set(name, value);
      },
      removeAttribute(name: string) {
        if (name === "src") this.src = "";
        attrs.delete(name);
      },
      addEventListener(name: string, cb: () => void) {
        const set = listeners.get(name) ?? new Set();
        set.add(cb);
        listeners.set(name, set);
      },
      removeEventListener(name: string, cb: () => void) {
        listeners.get(name)?.delete(cb);
      },
      load: vi.fn(),
      play: vi.fn(() => Promise.resolve()),
      pause: vi.fn(),
    };
    if (tag === "video") videos.push(el);
    return el;
  };

  vi.stubGlobal("document", { createElement: makeElement, hidden: false });
  vi.stubGlobal("window", { setTimeout, clearTimeout, setInterval, clearInterval });

  return {
    container: makeElement("div") as unknown as HTMLElement,
    videos,
  };
}

interface LectureBeat {
  startSec: number;
  durationSec: number;
  kind: "situation" | "oneshot";
  situation?: Situation;
  oneShot?: OneShotKind;
  emotion?: TutorEmotion;
  sentenceSeq?: number;
  speakEnergy?: number;
}

/**
 * 5-minute (300 s) structured 1-on-1 lecture schedule combining opening greeting,
 * multi-sentence explanations, board guidance, thinking pauses, student answers,
 * hints, praise/comfort feedback, quiet waiting, and closing farewell.
 */
function buildFiveMinuteLectureSchedule(): LectureBeat[] {
  const beats: LectureBeat[] = [];
  let t = 0;
  let sentenceSeq = 1;

  const pushSituation = (
    durationSec: number,
    situation: Situation,
    emotion: TutorEmotion = "warm",
    speakEnergy = 0,
  ) => {
    const seq = situation === "speaking" || situation === "speaking_board" ? sentenceSeq++ : sentenceSeq;
    beats.push({
      startSec: t,
      durationSec,
      kind: "situation",
      situation,
      emotion,
      sentenceSeq: seq,
      speakEnergy,
    });
    t += durationSec;
  };

  const pushOneShot = (durationSec: number, oneShot: OneShotKind, emotion: TutorEmotion = "cheerful") => {
    beats.push({
      startSec: t,
      durationSec,
      kind: "oneshot",
      oneShot,
      emotion,
    });
    t += durationSec;
  };

  // Minute 0-1: Opening greeting -> intro explanation -> board point -> question wait -> praise
  pushOneShot(5, "greet", "cheerful");
  pushSituation(7, "speaking", "warm", 0.35);
  pushSituation(7, "speaking", "focused", 0.55);
  pushOneShot(5, "board_point", "focused");
  pushSituation(8, "speaking_board", "focused", 0.48);
  pushSituation(7, "wait", "curious");
  pushSituation(7, "listening", "warm");
  pushSituation(6, "review", "focused");
  pushOneShot(5, "praise", "cheerful");
  pushSituation(6, "idle", "warm");

  // Minute 1-2: Concept breakdown -> thinking -> hint -> student retry -> comfort
  pushSituation(7, "thinking", "curious");
  pushSituation(7, "speaking", "warm", 0.42);
  pushSituation(8, "speaking", "focused", 0.65);
  pushSituation(8, "speaking_board", "focused", 0.45);
  pushSituation(7, "wait", "warm");
  pushOneShot(5, "hint", "playful");
  pushSituation(7, "listening", "warm");
  pushSituation(6, "review", "focused");
  pushOneShot(5, "comfort", "concerned");

  // Minute 2-3: Re-explanation with analogy -> board glance -> ack -> praise
  pushSituation(7, "speaking", "warm", 0.38);
  pushOneShot(5, "board_glance", "focused");
  pushSituation(8, "speaking_board", "focused", 0.52);
  pushSituation(8, "speaking", "cheerful", 0.58);
  pushSituation(7, "listening", "warm");
  pushOneShot(5, "ack", "warm");
  pushSituation(7, "thinking", "curious");
  pushSituation(7, "wait", "curious");
  pushOneShot(5, "praise", "cheerful");

  // Minute 3-4: Worked step check -> encourage -> listening -> surprise
  pushSituation(7, "idle", "warm");
  pushSituation(8, "speaking", "focused", 0.46);
  pushSituation(8, "speaking", "focused", 0.68);
  pushOneShot(5, "board_point", "focused");
  pushSituation(7, "speaking_board", "focused", 0.44);
  pushSituation(7, "wait", "curious");
  pushOneShot(5, "encourage", "warm");
  pushSituation(7, "listening", "warm");
  pushOneShot(5, "surprise", "cheerful");

  // Minute 4-5: Recap synthesis -> celebrate -> farewell (reaches >= 300s)
  pushSituation(7, "thinking", "curious");
  pushSituation(8, "speaking", "warm", 0.4);
  pushSituation(8, "speaking_board", "focused", 0.5);
  pushSituation(7, "speaking", "cheerful", 0.55);
  pushSituation(7, "listening", "warm");
  pushSituation(6, "review", "focused");
  pushOneShot(5, "celebrate", "cheerful");
  pushSituation(7, "idle", "warm");
  pushOneShot(5, "farewell", "warm");

  return beats;
}

describe("GM Motion Naturalness: 5-minute seeded lecture simulation", () => {
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("verifies rolling-window counter catches mechanical repetition (> 2 in 60s)", () => {
    const repetitive: ClipEvent[] = [
      { timeMs: 0, slot: "speak_calm" },
      { timeMs: 18_000, slot: "speak_calm" },
      { timeMs: 36_000, slot: "speak_calm" },
    ];
    const check = maxOccurrencesInRollingWindow(repetitive, 60_000);
    expect(check.maxCount).toBe(3);
    expect(check.worstClip).toBe("speak_calm");
  });

  it.each([101, 2026, 7777])(
    "produces >= 6 distinct clips and <= 2 occurrences per clip in any 60s rolling window (seed=%i)",
    async (seed) => {
      vi.useFakeTimers();
      vi.setSystemTime(new Date("2026-11-27T10:00:00Z"));
      const rng = createSeededRng(seed);
      const { container, videos } = createSimulationHarness(5.2);

      const config: VideoAvatarRuntimeConfig = {
        characterId: "tutor-chutang",
        name: "Chutang",
        aspectRatio: "9:16",
        preferredTier: "loop_pack",
        anchorImage: "/anchor.webp",
        loopPack: {
          crossfadeMs: 180,
          clips: FULL_LECTURE_CLIPS,
        },
        random: rng,
      };

      const driver = new LoopPackVideoDriver();
      await driver.mount(container, config);

      const events: ClipEvent[] = [];
      let elapsedMs = 0;
      let lastObserved: ClipSlot | null = driver.getActiveClipSlot();
      const recordIfChanged = () => {
        const cur = driver.getActiveClipSlot();
        if (cur && cur !== lastObserved) {
          events.push({ timeMs: elapsedMs, slot: cur });
          lastObserved = cur;
        }
      };

      const schedule = buildFiveMinuteLectureSchedule();
      const totalSec = schedule.reduce((sum, b) => sum + b.durationSec, 0);
      expect(totalSec).toBeGreaterThanOrEqual(300);

      let gen = 1;
      for (const beat of schedule) {
        gen += 1;
        if (beat.emotion) {
          driver.setMood(beat.emotion, 1, gen);
        }
        if (beat.kind === "oneshot" && beat.oneShot) {
          driver.triggerOneShot(beat.oneShot, gen);
        } else if (beat.kind === "situation" && beat.situation) {
          driver.setSituation(beat.situation, beat.sentenceSeq ?? 0, gen);
        }
        recordIfChanged();

        const stepMs = 500;
        const steps = Math.round((beat.durationSec * 1000) / stepMs);
        let clipElapsedMs = 0;
        for (let s = 0; s < steps; s += 1) {
          vi.advanceTimersByTime(stepMs);
          elapsedMs += stepMs;
          clipElapsedMs += stepMs;

          if (beat.speakEnergy && beat.speakEnergy > 0) {
            // Smooth voice cadence within a single spoken turn
            const modulated =
              beat.speakEnergy * (0.75 + 0.25 * Math.sin((s / Math.max(1, steps)) * Math.PI * 2));
            driver.pushSpeechLevel(modulated);
          } else {
            driver.pushSpeechLevel(0);
          }

          // Simulate one-shot natural clip completion around ~4.5s so return-to-base triggers cleanly
          if (beat.kind === "oneshot" && clipElapsedMs === 4_500) {
            const cur = driver.getActiveClipSlot();
            const active = videos.find((v) => cur && v.src.includes(cur) && v.onended);
            active?.onended?.();
          }
          recordIfChanged();
        }
      }

      const distinctClips = new Set(events.map((e) => e.slot));
      const rolling = maxOccurrencesInRollingWindow(events, 60_000);

      expect(distinctClips.size).toBeGreaterThanOrEqual(6);
      expect(
        rolling.maxCount,
        `Clip "${rolling.worstClip}" appeared ${rolling.maxCount} times in 60s window starting at ${rolling.windowStartMs}ms`,
      ).toBeLessThanOrEqual(2);

      await driver.unmount();
    },
  );
});
