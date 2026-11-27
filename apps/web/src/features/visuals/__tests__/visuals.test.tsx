// @vitest-environment happy-dom
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  FestivalBanner,
  FocusGrowthWidget,
  JourneyMap,
  LevelUpCelebration,
  MicroBurst,
  SidekickPet,
  TutorPeek,
  TutorRoomBackdrop,
  resolveGrowthStage,
  resolveTimeOfDay,
  type FocusGrowthStage,
  type JourneyChapter,
} from "../index";

let container: HTMLDivElement;
let root: Root;
let reducedMotionMatches = false;
const reducedMotionListeners = new Set<(event: MediaQueryListEvent) => void>();

function installReducedMotionMatchMedia(initial: boolean): void {
  reducedMotionMatches = initial;
  reducedMotionListeners.clear();
  Object.defineProperty(window, "matchMedia", {
    writable: true,
    configurable: true,
    value: (query: string) => ({
      get matches() {
        return query.includes("prefers-reduced-motion") ? reducedMotionMatches : false;
      },
      media: query,
      onchange: null,
      addEventListener: (_type: string, listener: (event: MediaQueryListEvent) => void) => {
        if (query.includes("prefers-reduced-motion")) {
          reducedMotionListeners.add(listener);
        }
      },
      removeEventListener: (_type: string, listener: (event: MediaQueryListEvent) => void) => {
        reducedMotionListeners.delete(listener);
      },
      addListener: vi.fn(),
      removeListener: vi.fn(),
      dispatchEvent: vi.fn(),
    }),
  });
}

function setReducedMotionMatchMedia(matches: boolean): void {
  reducedMotionMatches = matches;
  act(() => {
    for (const listener of reducedMotionListeners) {
      listener({ matches } as MediaQueryListEvent);
    }
  });
}

beforeEach(() => {
  (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
  installReducedMotionMatchMedia(false);
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => {
    root.unmount();
  });
  container.remove();
  vi.restoreAllMocks();
});

function render(node: React.ReactNode) {
  act(() => {
    root.render(node);
  });
}

describe("features/visuals components (G4b + G5 + G-I12)", () => {
  it("TutorRoomBackdrop renders progressive SVG decor and custom blurred scene URL", () => {
    expect(resolveTimeOfDay(new Date(2026, 10, 27, 8))).toBe("morning");
    expect(resolveTimeOfDay(new Date(2026, 10, 27, 14))).toBe("afternoon");
    expect(resolveTimeOfDay(new Date(2026, 10, 27, 19))).toBe("evening");
    expect(resolveTimeOfDay(new Date(2026, 10, 27, 23))).toBe("night");

    render(
      <TutorRoomBackdrop
        timeOfDay="evening"
        unlockedDecor={["bookshelf", "desk_lamp", "plant", "star_globe"]}
      >
        <p>学习内容</p>
      </TutorRoomBackdrop>,
    );

    const room = container.querySelector(".vis-room")!;
    expect(room.getAttribute("data-tod")).toBe("evening");
    expect(room.getAttribute("data-scene-mode")).toBe("illustrated");
    expect(container.querySelector('[data-decor="bookshelf"]')).not.toBeNull();
    expect(container.querySelector('[data-decor="star_globe"]')).not.toBeNull();
    expect(container.textContent).toContain("学习内容");

    render(
      <TutorRoomBackdrop timeOfDay="night" sceneUrl="/static/scenes/xuechuan-night.webp">
        <p>夜读</p>
      </TutorRoomBackdrop>,
    );

    expect(container.querySelector(".vis-room")?.getAttribute("data-scene-mode")).toBe("custom");
    expect(container.querySelector("img.vis-room-photo")?.getAttribute("src")).toBe(
      "/static/scenes/xuechuan-night.webp",
    );
  });

  it("JourneyMap renders chapter islands, mastery stops, legend, and triggers click callbacks", () => {
    const onSelectStop = vi.fn();
    const onSelectGate = vi.fn();
    const chapters: JourneyChapter[] = [
      {
        id: "ch-1",
        title: "第一章 函数基础",
        stops: [
          { id: "kp-1", title: "定义域", masteryStatus: "mastered", masteryScore: 90 },
          { id: "kp-2", title: "单调性", masteryStatus: "fragile", masteryScore: 55 },
          { id: "kp-3", title: "含参最值", masteryStatus: "weak", masteryScore: 28, active: true },
        ],
        gate: { id: "gate-1", title: "阶段守关", status: "ready" },
      },
      {
        id: "ch-2",
        title: "第二章 指数对数",
        stops: [{ id: "kp-4", title: "对数运算", masteryStatus: "unseen" }],
      },
    ];

    render(
      <JourneyMap
        chapters={chapters}
        selectedStopId="kp-3"
        tutorAvatarUrl="/static/avatars/xuechuan.webp"
        tutorName="雪川"
        onSelectStop={onSelectStop}
        onSelectGate={onSelectGate}
      />,
    );

    expect(container.querySelectorAll('[data-chapter-id]').length).toBe(2);
    expect(container.querySelectorAll('[role="listitem"]').length).toBe(5);
    const activeStop = container.querySelector<HTMLButtonElement>('[data-stop-id="kp-3"]')!;
    expect(activeStop.getAttribute("aria-pressed")).toBe("true");
    expect(activeStop.getAttribute("aria-current")).toBe("step");
    expect(activeStop.getAttribute("data-mastery")).toBe("weak");

    act(() => {
      activeStop.click();
    });
    expect(onSelectStop).toHaveBeenCalledTimes(1);

    const gateBtn = container.querySelector<HTMLButtonElement>('[data-gate-id="gate-1"]')!;
    act(() => {
      gateBtn.click();
    });
    expect(onSelectGate).toHaveBeenCalledTimes(1);
  });

  it("FocusGrowthWidget resolves deterministic stages and hides when gamification is disabled", () => {
    const stages: FocusGrowthStage[] = [
      { stage: 1, min_focus_blocks: 0, label: "初亮主星", caption: "点亮主星" },
      { stage: 2, min_focus_blocks: 3, label: "内圈星环", caption: "淡蓝轨道" },
      { stage: 3, min_focus_blocks: 8, label: "双环交错", caption: "坐标清晰" },
      { stage: 4, min_focus_blocks: 16, label: "银河星图", caption: "星座弧线" },
      { stage: 5, min_focus_blocks: 30, label: "全天星穹", caption: "满室星轨" },
    ];

    const resolved = resolveGrowthStage(12, stages);
    expect(resolved.current.stage).toBe(3);
    expect(resolved.next?.stage).toBe(4);
    expect(resolved.progressPercent).toBe(50);

    render(
      <FocusGrowthWidget
        title="观星轨仪"
        tutorName="雪川"
        visualKind="star_orbit"
        focusBlocks={12}
        stages={stages}
      />,
    );

    const widget = container.querySelector('[data-growth-archetype="orbit"]')!;
    expect(widget.getAttribute("data-growth-stage")).toBe("3");
    expect(container.querySelector('[role="progressbar"]')?.getAttribute("aria-valuenow")).toBe("50");

    // Distinct archetype mapping
    render(
      <FocusGrowthWidget
        title="晴窗海棠枝"
        visualKind="flower_branch"
        focusBlocks={30}
        stages={stages}
      />,
    );
    expect(container.querySelector('[data-growth-archetype="blossom"]')).not.toBeNull();
    expect(container.querySelector('[role="progressbar"]')?.getAttribute("aria-valuenow")).toBe("100");

    // Gamification disabled hides widget completely
    render(
      <FocusGrowthWidget
        title="观星轨仪"
        visualKind="star_orbit"
        focusBlocks={12}
        stages={stages}
        gamificationEnabled={false}
      />,
    );
    expect(container.innerHTML).toBe("");
  });

  it("TutorPeek renders edge, inline, and empty-state variants with uncropped framing", () => {
    const onAction = vi.fn();
    render(
      <TutorPeek
        variant="empty-state"
        tutorName="初棠"
        avatarUrl="/static/avatars/chutang.webp"
        message="今天还没有安排任务，我们先挑一个小目标吧。"
        actionLabel="添加课程"
        onAction={onAction}
      />,
    );

    expect(container.querySelector('[data-peek-variant="empty-state"]')).not.toBeNull();
    const img = container.querySelector("img")!;
    expect(img.className).toContain("object-[50%_20%]");
    act(() => {
      container.querySelector("button")!.click();
    });
    expect(onAction).toHaveBeenCalledTimes(1);

    render(
      <TutorPeek
        variant="edge"
        tutorName="鹿眠"
        avatarUrl="/static/avatars/lumian.webp"
        message="花盆又开一朵啦"
      />,
    );
    expect(container.querySelector('[data-peek-variant="edge"]')).not.toBeNull();
  });

  it("FestivalBanner marks non-collectible metadata and dismisses cleanly", () => {
    const onDismiss = vi.fn();
    render(
      <FestivalBanner
        event={{
          id: "fresh-start-monday",
          kind: "fresh_start",
          name: "周一新起点",
          ui_badge: "新一周开始",
          message: "从今天的一小步轻松开启本周计划。",
        }}
        onDismiss={onDismiss}
      />,
    );

    const banner = container.querySelector("aside")!;
    expect(banner.getAttribute("data-collectible")).toBe("false");
    expect(banner.getAttribute("data-grants-xp")).toBe("false");

    const closeBtn = container.querySelector<HTMLButtonElement>('button[aria-label="关闭"]')!;
    act(() => {
      closeBtn.click();
    });
    expect(onDismiss).toHaveBeenCalledWith("fresh-start-monday");
    expect(container.querySelector("aside")).toBeNull();
  });

  it("MicroBurst and LevelUpCelebration honor gamificationEnabled and G-I12 prefers-reduced-motion", () => {
    // Normal motion
    render(<MicroBurst active kind="combo" comboCount={3} />);
    let burst = container.querySelector('[data-burst-kind="combo"]')!;
    expect(burst.getAttribute("data-reduced-motion")).toBe("false");
    expect(burst.className).toContain("vis-burst-enter");
    expect(container.querySelector('[data-burst-sparks="true"]')).not.toBeNull();

    // G-I12: prefers-reduced-motion active via matchMedia
    setReducedMotionMatchMedia(true);
    render(<MicroBurst active kind="combo" comboCount={3} />);
    burst = container.querySelector('[data-burst-kind="combo"]')!;
    expect(burst.getAttribute("data-reduced-motion")).toBe("true");
    expect(burst.className).not.toContain("vis-burst-enter");
    expect(container.querySelector('[data-burst-sparks="true"]')).toBeNull();

    // Gamification off hides both MicroBurst and LevelUpCelebration
    render(<MicroBurst active kind="correct" gamificationEnabled={false} />);
    expect(container.innerHTML).toBe("");

    const onClose = vi.fn();
    render(
      <LevelUpCelebration
        open
        level={5}
        title="升至 5 级"
        gamificationEnabled={false}
        onClose={onClose}
      />,
    );
    expect(container.innerHTML).toBe("");

    render(
      <LevelUpCelebration
        open
        level={5}
        title="升至 5 级"
        subtitle="稳扎稳打的进步"
        tutorName="初棠"
        onClose={onClose}
      />,
    );
    const dialog = container.querySelector('[role="dialog"]')!;
    expect(dialog.getAttribute("data-reduced-motion")).toBe("true");
    act(() => {
      window.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    });
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("SidekickPet supports idle/nudge/celebrate/transform/sleepy, gamification toggle, and G-I12 reduced motion", () => {
    const onDismiss = vi.fn();
    render(
      <SidekickPet
        name="团团"
        archetype="bunny"
        state="nudge"
        badge="L2"
        message="嘿，欢迎回来，我们接着第 3 步看吧。"
        onDismissNudge={onDismiss}
      />,
    );

    const petRoot = container.querySelector('[data-sidekick-state="nudge"]')!;
    expect(petRoot.getAttribute("data-nudge-level")).toBe("L2");
    expect(container.textContent).toContain("欢迎回来");

    render(<SidekickPet archetype="hero" state="transform" message="阶段测评达成" />);
    const hero = container.querySelector('[data-sidekick-state="transform"]')!;
    expect(hero.getAttribute("data-special-action")).toBe("transform");
    expect(hero.innerHTML).toContain("vis-pet-anim-transform");

    render(<SidekickPet archetype="plush" state="sleepy" message="夜深了，早点休息哦" />);
    expect(container.querySelector('[data-special-action="sleepy"]')).not.toBeNull();

    // G-I12 reduced motion disables bounce/float animations
    setReducedMotionMatchMedia(true);
    render(<SidekickPet archetype="hero" state="celebrate" />);
    const reducedPet = container.querySelector('[data-sidekick-state="celebrate"]')!;
    expect(reducedPet.getAttribute("data-reduced-motion")).toBe("true");
    expect(reducedPet.innerHTML).not.toContain("vis-pet-anim-celebrate");

    // Gamification off hides sidekick pet completely
    render(<SidekickPet state="nudge" gamificationEnabled={false} />);
    expect(container.innerHTML).toBe("");
  });

  it("visuals.css declares @media (prefers-reduced-motion: reduce) without !important or hex literals (G-I12)", () => {
    const cssPath = resolve(import.meta.dirname, "../visuals.css");
    const raw = readFileSync(cssPath, "utf8");
    expect(raw).toContain("@media (prefers-reduced-motion: reduce)");
    expect(raw).not.toMatch(/!important/i);
    expect(raw).not.toMatch(/#[0-9a-fA-F]{3,8}\b/);
  });
});
