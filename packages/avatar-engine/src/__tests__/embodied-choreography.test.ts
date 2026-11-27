import { afterEach, describe, expect, it, vi } from "vitest";
import {
  computeTextSpeechEnvelope,
  MIN_PROSODY_CLIP_DWELL_MS,
  parseSemanticCue,
  resolveShortDramaClipAlias,
  selectNextSpeakClip,
  SpeechProsodyTracker,
} from "../choreographer";
import { VideoDriverManager } from "../driver-manager";
import { LoopPackVideoDriver } from "../loop-pack-driver";
import { tutorVideoCoordinator } from "../video-coordinator";
import type { ClipSlot, SemanticCueDirective, VideoAvatarRuntimeConfig } from "../types";

const FULL_27_CLIPS: Partial<Record<ClipSlot, string>> = {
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

function createDomHarness(defaultDuration = 5.0) {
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
  const surfaceRef: {
    current: { dataset: Record<string, string>; style: Record<string, unknown> } | null;
  } = { current: null };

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
      duration: defaultDuration,
      currentTime: 0,
      onended: null as (() => void) | null,
      onerror: null as (() => void) | null,
      append(...items: unknown[]) {
        this.children.push(...items);
      },
      replaceChildren(...items: unknown[]) {
        this.children = [...items];
        surfaceRef.current =
          (items[0] as { dataset: Record<string, string>; style: Record<string, unknown> }) ?? null;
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
    getSurface: () => surfaceRef.current,
  };
}

function makeFullConfig(overrides: Partial<VideoAvatarRuntimeConfig> = {}): VideoAvatarRuntimeConfig {
  return {
    characterId: "tutor-chutang",
    name: "Chutang",
    aspectRatio: "9:16",
    preferredTier: "loop_pack",
    anchorImage: "/anchor.webp",
    loopPack: {
      crossfadeMs: 180,
      clips: FULL_27_CLIPS,
      stills: {
        cheerful: "/stills/cheerful.webp",
        caring: "/stills/caring.webp",
        curious: "/stills/curious.webp",
        focused: "/stills/focused.webp",
        playful: "/stills/playful.webp",
        thinking: "/stills/thinking.webp",
        praise: "/stills/praise.webp",
      },
    },
    ...overrides,
  };
}

describe("Short-Drama Embodied Choreography: Prosody, Bridges & Semantic Cues", () => {
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("maps short-drama gesture aliases and <cue> payloads to canonical 27-slot directives", () => {
    expect(resolveShortDramaClipAlias("speak_hand")).toBe("speak_explain_a");
    expect(resolveShortDramaClipAlias("speak_point_list")).toBe("speak_explain_b");
    expect(resolveShortDramaClipAlias("speak_glance_board")).toBe("speak_board");
    expect(resolveShortDramaClipAlias("ack_nod")).toBe("nod_yes");
    expect(resolveShortDramaClipAlias("think_up")).toBe("think_gaze");
    expect(resolveShortDramaClipAlias("board_look")).toBe("board_glance");
    expect(resolveShortDramaClipAlias("idle_shift")).toBe("idle_glance");
    expect(resolveShortDramaClipAlias("idle_habit")).toBe("idle_fidget");

    const listCue = parseSemanticCue({ gesture: "point_list", emotion: "focused" }, 12);
    expect(listCue.preferredSpeakSlot).toBe("speak_explain_b");
    expect(listCue.emotion).toBe("focused");
    expect(listCue.seq).toBe(12);

    const boardCue = parseSemanticCue({ look: "board", gesture: "point" }, 15);
    expect(boardCue.look).toBe("board");
    expect(boardCue.pose).toBe("board_guiding");
    expect(boardCue.oneShot).toBe("board_point");
    expect(boardCue.preferredSpeakSlot).toBe("speak_board");

    const nodCue = parseSemanticCue({ gesture: "nod", emotion: "gentle" }, 18);
    expect(nodCue.oneShot).toBe("ack");
    expect(nodCue.emotion).toBe("warm");

    // Canonical lsp_parser / live.py cue & cue.preview format ({gesture, look, emotion, oneshot, action, pose})
    const writeCue = parseSemanticCue(
      { gesture: "write", look: "board", emotion: "focused", oneshot: "board_point", pose: "board_guiding" },
      19,
    );
    expect(writeCue.look).toBe("board");
    expect(writeCue.oneShot).toBe("board_point");
    expect(writeCue.preferredSpeakSlot).toBe("speak_board");

    const thinkCue = parseSemanticCue(
      { gesture: "think", look: "thinking", emotion: "curious", action: "think_chin", pose: "thinking" },
      20,
    );
    expect(thinkCue.pose).toBe("thinking");
    expect(thinkCue.preferredLoopSlot).toBe("think_gaze");

    const shrugCue = parseSemanticCue({ gesture: "shrug", look: "student", emotion: "warm" }, 21);
    expect(shrugCue.look).toBe("student");
    expect(shrugCue.preferredSpeakSlot).toBe("speak_explain_a");
  });

  it("uses weighted anti-repetition transition graph across speaking clips without A-B-A-B monotony", () => {
    let seed = 0.42;
    const prng = () => {
      seed = (seed * 9301 + 49297) % 233280;
      return seed / 233280;
    };

    const history: ClipSlot[] = [];
    const sequence: ClipSlot[] = [];
    for (let i = 0; i < 12; i += 1) {
      const next = selectNextSpeakClip({
        availableClips: FULL_27_CLIPS,
        isFirstSentenceOfTurn: i === 0,
        recentHistory: history,
        energyBand: i % 3 === 2 ? "emphatic" : "active",
        emotion: i % 4 === 0 ? "focused" : "warm",
        hasRecentBoardContext: true,
        random: prng,
      });
      expect(next).not.toBeNull();
      if (i > 0) {
        // Never repeats immediately back-to-back
        expect(next).not.toBe(sequence[i - 1]);
      }
      sequence.push(next!);
      history.unshift(next!);
      if (history.length > 4) history.pop();
    }

    const uniqueUsed = new Set(sequence);
    // Explores >= 3 distinct speaking clips instead of ping-ponging between 2
    expect(uniqueUsed.size).toBeGreaterThanOrEqual(3);
  });

  it("detects live speech emphasis peaks and clause pauses to drive automatic intra-sentence motion transitions", async () => {
    vi.useFakeTimers();
    const { container, getSurface } = createDomHarness(5.5);
    let rIdx = 0;
    const samples = [0.65, 0.35, 0.82, 0.25];
    const driver = new LoopPackVideoDriver();
    await driver.mount(
      container,
      makeFullConfig({
        random: () => samples[rIdx++ % samples.length]!,
      }),
    );

    driver.setMood("warm", 1, 1);
    driver.setSituation("speaking", 1, 1);
    expect(driver.getActiveClipSlot()).toBe("speak_calm");

    // Feed active speech levels for 2.9s (>= MIN_PROSODY_CLIP_DWELL_MS) followed by a clause breath pause
    for (let step = 0; step < 60; step += 1) {
      vi.advanceTimersByTime(50);
      driver.pushSpeechLevel(0.42);
    }
    expect(Number(getSurface()?.style["--speech-presence"])).toBeGreaterThan(0.2);

    // Clause pause (low level for 200ms) automatically shifts speaking clip mid-sentence!
    for (let step = 0; step < 5; step += 1) {
      vi.advanceTimersByTime(50);
      driver.pushSpeechLevel(0.01);
    }
    const afterClausePause = driver.getActiveClipSlot();
    expect(afterClausePause).not.toBe("speak_calm");
    expect(["speak_explain_a", "speak_explain_b", "speak_board"]).toContain(afterClausePause);

    // Advance past dwell + interject cooldown with focused mood and strong emphasis peak -> triggers hint_finger interjection
    driver.setMood("focused", 1, 2);
    vi.advanceTimersByTime(MIN_PROSODY_CLIP_DWELL_MS + 100);
    for (let step = 0; step < 6; step += 1) {
      vi.advanceTimersByTime(50);
      driver.pushSpeechLevel(0.88);
    }
    expect(driver.getActiveClipSlot()).toBe("hint_finger");

    // Once hint_finger finishes (5.5s duration + 0.4s safety margin), automatically resumes speaking seamlessly!
    vi.advanceTimersByTime(6000);
    expect(["speak_calm", "speak_explain_a", "speak_explain_b", "speak_board"]).toContain(
      driver.getActiveClipSlot(),
    );

    await driver.unmount();
  });

  it("chains multi-beat bridges: board_look -> board_point -> speak_board -> student-facing speak, think_up -> speak_*, and idle_breathe <-> glance <-> fidget", async () => {
    vi.useFakeTimers();
    const { container, videos } = createDomHarness(5.0);
    const driver = new LoopPackVideoDriver();
    await driver.mount(
      container,
      makeFullConfig({
        random: () => 0.72,
      }),
    );

    // 1. Silent board cue triggers board_glance -> chains into board_point -> settles into speak_board -> rotates back to student!
    driver.setSituation("idle", 0, 1);
    driver.applySemanticCue({ look: "board", oneShot: "board_point", seq: 1 }, 1);
    expect(driver.getActiveClipSlot()).toBe("board_glance");

    const glanceVid = videos.find((v) => v.src.includes("board_glance") && v.onended);
    glanceVid?.onended?.();
    expect(driver.getActiveClipSlot()).toBe("board_point");

    // Teacher starts speaking about the board -> settles into speak_board, then bridges back to student-facing speak_*
    vi.advanceTimersByTime(1600);
    driver.setSituation("speaking_board", 1, 2);
    vi.advanceTimersByTime(1600);
    expect(driver.getActiveClipSlot()).toBe("speak_board");

    const speakBoardVid = videos.find((v) => v.src.includes("speak_board") && v.onended);
    speakBoardVid?.onended?.();
    expect(["speak_calm", "speak_explain_a", "speak_explain_b"]).toContain(driver.getActiveClipSlot());

    // 2. think_gaze (think_up) <-> think_chin -> bridges naturally into expressive speaking
    driver.setSituation("thinking", 1, 3);
    const firstThink = driver.getActiveClipSlot();
    expect(["think_gaze", "think_chin"]).toContain(firstThink);

    driver.setSituation("speaking", 2, 4);
    expect(["speak_calm", "speak_explain_a", "speak_explain_b"]).toContain(driver.getActiveClipSlot());

    // 3. Idle scheduler weaves both idle_glance and idle_fidget separated by full idle_breathe rounds
    driver.setSituation("idle", 2, 5);
    const idleSeen: string[] = [driver.getActiveClipSlot() ?? ""];
    for (let step = 0; step < 14; step += 1) {
      vi.advanceTimersByTime(6000);
      const cur = driver.getActiveClipSlot() ?? "";
      const activeVid = videos.find((v) => v.src.includes(cur) && v.onended);
      activeVid?.onended?.();
      idleSeen.push(driver.getActiveClipSlot() ?? "");
    }
    expect(idleSeen).toContain("idle_glance");
    expect(idleSeen).toContain("idle_fidget");
    for (let i = 1; i < idleSeen.length; i += 1) {
      if (idleSeen[i] === "idle_glance" || idleSeen[i] === "idle_fidget") {
        expect(idleSeen[i - 1]).toBe("idle_breathe");
      }
    }

    await driver.unmount();
  });

  it("strictly disables audio micro-presence and video motion under reducedMotion while forwarding cues through coordinator", async () => {
    vi.useFakeTimers();
    const { container, getSurface } = createDomHarness(5.0);
    const manager = new VideoDriverManager();
    await manager.mount(container, makeFullConfig({ reducedMotion: true }));

    const unregister = tutorVideoCoordinator.registerCueReceiver((cue: SemanticCueDirective, gen: number) => {
      manager.applySemanticCue(cue, gen);
    });

    manager.pushSpeechLevel(0.9);
    expect(getSurface()?.dataset.reducedMotion).toBe("true");
    expect(getSurface()?.style["--speech-presence"]).toBe("0");

    // Dispatching semantic cues updates expression stills cleanly under reducedMotion
    tutorVideoCoordinator.dispatchCue({ oneShot: "hint", emotion: "playful", seq: 10 }, 2);
    expect(getSurface()?.dataset.still).toBe("playful");

    tutorVideoCoordinator.dispatchCue({ oneShot: "comfort", emotion: "warm", seq: 11 }, 3);
    expect(getSurface()?.dataset.still).toBe("caring");

    unregister();
    await manager.unmount();
  });

  it("computes clause-aware speech cadence envelopes from text punctuation", () => {
    const tracker = new SpeechProsodyTracker();
    expect(tracker.getEnergyBand()).toBe("calm");

    const text = "First clause, second clause!";
    const commaPos = text.indexOf(",") / text.length;
    const midWordPos = 0.15;
    expect(computeTextSpeechEnvelope(text, commaPos)).toBeLessThanOrEqual(0.05);
    expect(computeTextSpeechEnvelope(text, midWordPos)).toBeGreaterThan(0.2);
    expect(computeTextSpeechEnvelope("", 0.5)).toBe(0);
  });
});
