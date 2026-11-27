// @vitest-environment happy-dom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  MANDATORY_AI_DISCLOSURE_LABEL,
  ScenePackPlayer,
  type ScenePackSummary,
} from "../index";

let root: Root | null = null;
let container: HTMLDivElement | null = null;

function setReducedMotion(matches: boolean): void {
  Object.defineProperty(window, "matchMedia", {
    configurable: true,
    writable: true,
    value: (query: string) => ({
      matches: query.includes("prefers-reduced-motion") ? matches : false,
      media: query,
      onchange: null,
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
      addListener: () => undefined,
      removeListener: () => undefined,
      dispatchEvent: () => false,
    }),
  });
}

function mount(node: React.ReactNode): HTMLDivElement {
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
  act(() => {
    root!.render(node);
  });
  return container;
}

afterEach(() => {
  if (root) {
    act(() => root!.unmount());
    root = null;
  }
  if (container) {
    container.remove();
    container = null;
  }
  setReducedMotion(false);
  vi.restoreAllMocks();
});

const SAMPLE_SCENE: ScenePackSummary = {
  id: "scene-cafe-ordering",
  title: "街角咖啡馆点单情景",
  source: "genie-4",
  ai_generated: true,
  ai_disclosure_label: "AI 生成示意",
  duration_s: 32,
  resolution: "1280x720",
  audio: "replace",
  theme_bands: ["primary", "teen", "adult"],
  use: ["situational_english", "unit_hook"],
  tags: { subject_hint: "口语情景", mood: "warm" },
  open_question: "如果你要换一杯热拿铁并少放糖，你会怎么礼貌地表达？",
  media_url: "/api/v2/scenes/scene-cafe-ordering/media",
  poster_url: "/static/scenes/cafe-poster.webp",
  redistribution_allowed: false,
  subtitles: [
    { t: 0, text: "Good afternoon! What can I get for you today?" },
    { t: 12, text: "Would you like that iced or hot?" },
  ],
};

describe("ScenePackPlayer (G9 + G-I9 + G-I12)", () => {
  it("always renders mandatory AI 生成示意 badge, <=40s cap, situational TTS, and follow-up question", () => {
    setReducedMotion(false);
    const onSpeak = vi.fn();
    const onFollowUp = vi.fn();
    const onLogUsage = vi.fn();

    const el = mount(
      <ScenePackPlayer
        scene={{ ...SAMPLE_SCENE, duration_s: 55 }}
        placement="situational_english"
        courseId="course-9"
        onSpeakSubtitle={onSpeak}
        onFollowUpQuestion={onFollowUp}
        onLogUsage={onLogUsage}
      />,
    );

    // G-I9 mandatory disclosure badge
    const badge = el.querySelector('[data-ai-generated="true"]');
    expect(badge).toBeTruthy();
    expect(badge!.textContent).toContain(MANDATORY_AI_DISCLOSURE_LABEL);

    // <= 40s duration cap enforced
    const capBadge = el.querySelector('[data-scene-duration-badge="true"]');
    expect(capBadge?.textContent).toContain("40s / ≤40s");

    // Video muted when audio==="replace"
    const video = el.querySelector("video");
    expect(video).toBeTruthy();
    expect(video!.muted).toBe(true);

    // Situational subtitle + TTS trigger
    const ttsBtn = el.querySelector<HTMLButtonElement>('[data-scene-tts-btn="true"]');
    expect(ttsBtn).toBeTruthy();
    act(() => {
      ttsBtn!.click();
    });
    expect(onSpeak).toHaveBeenCalledWith(
      "Good afternoon! What can I get for you today?",
      "scene-cafe-ordering",
    );
    expect(onLogUsage).toHaveBeenCalledWith(
      "scene-cafe-ordering",
      "situational_english",
      "course-9",
    );

    // Follow-up open_question button
    const followUpBtn = el.querySelector<HTMLButtonElement>('[data-scene-followup-btn="true"]');
    expect(followUpBtn).toBeTruthy();
    act(() => {
      followUpBtn!.click();
    });
    expect(onFollowUp).toHaveBeenCalledWith(
      SAMPLE_SCENE.open_question,
      "scene-cafe-ordering",
    );
  });

  it("falls back to static poster with no video element under prefers-reduced-motion (G-I12)", () => {
    setReducedMotion(true);
    const el = mount(<ScenePackPlayer scene={SAMPLE_SCENE} placement="unit_hook" />);

    expect(el.querySelector("video")).toBeNull();
    expect(el.querySelector('[data-reduced-motion-fallback="true"]')).toBeTruthy();
    expect(el.querySelector("img")?.getAttribute("src")).toBe(
      "/static/scenes/cafe-poster.webp",
    );
    // Mandatory AI disclosure badge remains visible even in static reduced-motion fallback
    const badge = el.querySelector('[data-ai-generated="true"]');
    expect(badge?.textContent).toContain(MANDATORY_AI_DISCLOSURE_LABEL);
  });
});
