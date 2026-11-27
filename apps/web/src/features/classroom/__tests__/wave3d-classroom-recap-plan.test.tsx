// @vitest-environment happy-dom
(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
import { act, useEffect } from "react";
import { createRoot, type Root } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import t from "../../../locales/zh-CN.json";
import { StudyCalendar, computeStreakDays } from "../../../ui/charts/activity";
import { useFocusChannel } from "../../focus";
import * as learnerApi from "../../learner/api";
import PlanPage, { buildJourneyChaptersFromPlan } from "../../plan/plan-page";
import * as lessonApi from "../lesson-api";
import { RecapView } from "../recap-view";
import { useClassroom } from "../use-classroom";

let root: Root | null = null;
let container: HTMLDivElement | null = null;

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
  Object.defineProperty(document, "hidden", { configurable: true, value: false });
  vi.useRealTimers();
  vi.restoreAllMocks();
});

describe("RecapView (G4b Redesigned Battle Report Card)", () => {
  it("renders uncropped portrait, handwritten tutor note, focus summary, cliffhanger, export button, and copy summary", async () => {
    vi.spyOn(lessonApi, "fetchLessonRecapSummary").mockResolvedValue({
      lesson_id: "les-g4",
      course_id: "course-g4",
      abandoned: false,
      finished_at: "2026-11-27T20:30:00Z",
      summary: "今天把极限定义的几何直觉吃透了，下一节直接上变形例题！",
      stats: {
        active_ms: 1_500_000,
        keypoints_done: 3,
        keypoints_total: 3,
        correct_count: 5,
        correct_with_hint_count: 1,
        revealed_count: 0,
        style_switches: 0,
        backfill_count: 0,
      },
      mastery_changes: [
        {
          kp_id: "kp-1",
          kp_name: "极限保号性",
          p_before: 0.4,
          p_after: 0.88,
          status: "mastered",
        },
      ],
      next: {
        id: "pi-2",
        kind: "lesson",
        title: "连续性与间断点",
        lesson_id: null,
        kp_ids: ["kp-2"],
        est_minutes: 25,
        status: "todo",
      },
      review_cards_created: 2,
      plan_change: { changed: false, diff: null },
    } as never);

    const writeTextSpy = vi.fn<(text: string) => Promise<void>>(async () => undefined);
    Object.defineProperty(navigator, "clipboard", {
      configurable: true,
      value: { writeText: writeTextSpy },
    });

    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });

    const el = mount(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={["/lessons/les-g4"]}>
          <RecapView
            lessonId="les-g4"
            courseId="course-g4"
            title="极限概念与保号性"
            board={[]}
            teacher={
              {
                id: "tutor-xuechuan",
                name: "雪川",
                greeting: "你好",
                default_style_id: "guided",
                appearance: {
                  kind: "portrait",
                  src: "/static/tutors/xuechuan.png",
                },
                voice: { rate: 1 },
              } as never
            }
            focusSummary={{ away_count: 1, away_seconds: 18, drift_count: 0 }}
          />
        </MemoryRouter>
      </QueryClientProvider>,
    );

    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 20));
    });

    // Uncropped portrait with object-[50%_20%]
    const portraitFrame = el.querySelector('[data-testid="recap-portrait-frame"]');
    expect(portraitFrame).toBeTruthy();
    const img = portraitFrame!.querySelector("img");
    expect(img?.className).toContain("object-[50%_20%]");

    // Peak highlight banner & deterministic badge
    expect(el.textContent).toContain(t.recapG4.heading);
    expect(el.textContent).toContain(t.recapG4.deterministicBadge);

    // Handwritten tutor note block
    const note = el.querySelector('[data-testid="recap-tutor-note"]');
    expect(note).toBeTruthy();
    expect(note!.innerHTML).toContain("--font-handwriting");

    // Focus aggregate summary
    expect(el.querySelector('[data-testid="recap-focus-summary"]')).toBeTruthy();

    // Next-lesson cliffhanger teaser
    const cliffhanger = el.querySelector('[data-testid="recap-cliffhanger"]');
    expect(cliffhanger?.textContent).toContain("连续性与间断点");

    // Export image button & one-click copy summary
    expect(el.textContent).toContain(t.recapG4.exportCard);
    const copyBtn = el.querySelector<HTMLButtonElement>('[data-testid="recap-copy-summary"]');
    expect(copyBtn).toBeTruthy();
    await act(async () => {
      copyBtn!.click();
    });
    expect(writeTextSpy).toHaveBeenCalledTimes(1);
    expect(writeTextSpy.mock.calls[0]?.[0]).toContain("极限概念与保号性");
  });
});

describe("useClassroom focus.state WS emission (G-I5)", () => {
  it("emits focus.state without ever triggering student.activity and captures focus.nudge", async () => {
    vi.useFakeTimers();
    const sentFrames: Array<{ type: string; data: Record<string, unknown> }> = [];
    let activeSocket: {
      readyState: number;
      onopen: (() => void) | null;
      onmessage: ((e: MessageEvent) => void) | null;
      onclose: ((e: CloseEvent) => void) | null;
      send: (raw: string) => void;
      close: () => void;
      addEventListener: () => void;
    } | null = null;

    vi.spyOn(lessonApi, "fetchLesson").mockResolvedValue({
      lesson_id: "les-focus",
      course_id: "course-1",
      title: "专注测试课",
      status: "in_progress",
      seq: 0,
      gen: 1,
      est_minutes: 20,
      active_ms: 0,
      outline: [],
      teacher: null,
    } as never);
    vi.spyOn(lessonApi, "fetchLessonEvents").mockResolvedValue([]);
    vi.spyOn(lessonApi, "openLessonSocket").mockImplementation(async () => {
      activeSocket = {
        readyState: WebSocket.OPEN,
        onopen: null,
        onmessage: null,
        onclose: null,
        send: (raw: string) => {
          sentFrames.push(JSON.parse(raw));
        },
        close: () => undefined,
        addEventListener: () => undefined,
      };
      queueMicrotask(() => activeSocket?.onopen?.());
      return activeSocket as unknown as WebSocket;
    });

    let latestNudgeText = "";

    function FocusWiringHarness() {
      const live = useClassroom("les-focus");
      useFocusChannel({
        enabled: true,
        intensity: "standard",
        sendFocusState: (payload) => {
          live.sendFocusState({
            state: payload.state,
            away_ms: payload.away_ms,
            source: payload.source,
          });
        },
      });
      useEffect(() => {
        latestNudgeText = live.latestFocusNudge?.message ?? "";
      }, [live.latestFocusNudge]);
      return <div data-connected={live.connected ? "true" : "false"} />;
    }

    mount(<FocusWiringHarness />);

    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
      await Promise.resolve();
    });

    // Simulate learner switching tabs for >30s -> FocusMonitor emits drifting & away
    Object.defineProperty(document, "hidden", { configurable: true, value: true });
    act(() => {
      document.dispatchEvent(new Event("visibilitychange"));
      vi.advanceTimersByTime(32_000);
    });

    const focusMessages = sentFrames.filter((m) => m.type === "focus.state");
    const activityMessages = sentFrames.filter((m) => m.type === "student.activity");
    expect(focusMessages.length).toBeGreaterThanOrEqual(1);
    const awayMsg = focusMessages.find(
      (m) => m.data.state === "away" && m.data.source === "visibility",
    );
    expect(awayMsg).toBeTruthy();
    // G-I6 strict wire allowlist: strictly 3 keys + integer away_ms
    expect(Object.keys(awayMsg!.data).sort()).toEqual(["away_ms", "source", "state"]);
    expect(Number.isInteger(awayMsg!.data.away_ms)).toBe(true);
    // G-I5 invariant: focus events MUST NEVER emit student.activity
    expect(activityMessages).toHaveLength(0);

    // Server L2 cue with focus_level reaches React state for SidekickPet
    act(() => {
      activeSocket?.onmessage?.(
        new MessageEvent("message", {
          data: JSON.stringify({
            lesson_id: "les-focus",
            seq: 99,
            gen: 1,
            type: "cue",
            data: { focus_level: "L2", message: "回来啦，我们接着这一步看" },
            t_ms: 1000,
          }),
        }),
      );
    });
    expect(latestNudgeText).toBe("回来啦，我们接着这一步看");
  });
});

describe("StudyCalendar authoritative backend streak (G3c)", () => {
  it("displays authoritative backend streak and freeze cards while preserving computeStreakDays", () => {
    const today = new Date("2026-11-27T12:00:00Z");
    expect(
      computeStreakDays([{ day: "2026-11-27", evidence_count: 2 }], today),
    ).toBe(1);

    const el = mount(
      <StudyCalendar
        trend={[{ day: "2026-11-27", evidence_count: 2 }]}
        label="学习日历"
        streakLabel="连续 {days} 天"
        activeDaysLabel="活跃 {count} 天"
        emptyLabel="暂无记录"
        today={today}
        backendStreak={{ daily_streak: 14, weekly_streak: 3, freeze_cards: 2 }}
      />,
    );

    const cal = el.querySelector('[data-testid="study-calendar"]');
    expect(cal?.getAttribute("data-streak-source")).toBe("backend");
    expect(el.querySelector('[data-testid="study-calendar-streak"]')?.textContent).toBe(
      "连续 14 天",
    );
    expect(el.querySelector('[data-testid="study-calendar-weekly-streak"]')?.textContent).toContain(
      "3",
    );
    expect(el.querySelector('[data-testid="study-calendar-freeze"]')?.textContent).toContain("2");
  });
});

describe("PlanPage JourneyMap integration (G4b)", () => {
  it("maps study plan groups to JourneyMap chapters/gates and toggles cleanly between List and Map views", async () => {
    const samplePlan: learnerApi.StudyPlan = {
      course_id: "c-map",
      reason: "setup",
      created_at: "2026-11-27T10:00:00Z",
      params: {},
      deferred: [],
      items: [
        {
          id: "item-1",
          kind: "lesson",
          title: "极限定义与性质",
          kp_ids: ["kp-1"],
          est_minutes: 25,
          status: "done",
          pinned: 0,
          why: [{ kp_id: "kp-1", kp_name: "极限定义", weight: 0.4, mastery: 0.9, highlighted: false }],
        },
        {
          id: "item-2",
          kind: "lesson",
          title: "洛必达法则应用",
          kp_ids: ["kp-2"],
          est_minutes: 30,
          status: "todo",
          pinned: 0,
          why: [{ kp_id: "kp-2", kp_name: "洛必达法则", weight: 0.5, mastery: 0.25, highlighted: true }],
        },
        {
          id: "item-3",
          kind: "practice",
          title: "单元阶段闯关测试",
          kp_ids: ["kp-1", "kp-2"],
          est_minutes: 40,
          status: "todo",
          pinned: 0,
          why: [],
        },
      ],
    } as unknown as learnerApi.StudyPlan;

    const chapters = buildJourneyChaptersFromPlan(
      [{ id: "seq", label: "按顺序学习", items: samplePlan.items }],
      "item-2",
    );
    expect(chapters).toHaveLength(1);
    expect(chapters[0]?.stops[0]?.masteryStatus).toBe("mastered");
    expect(chapters[0]?.stops[1]?.masteryStatus).toBe("weak");
    expect(chapters[0]?.gate?.id).toBe("item-3");

    vi.spyOn(learnerApi, "getPlan").mockResolvedValue(samplePlan);
    vi.spyOn(learnerApi, "getEnrollment").mockResolvedValue({
      course_id: "c-map",
      weekly_days: [1, 3, 5],
      session_minutes: 30,
    } as never);

    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });

    const el = mount(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={["/courses/c-map/plan"]}>
          <Routes>
            <Route path="/courses/:courseId/plan" element={<PlanPage />} />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    );

    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 20));
    });

    const mapBtn = el.querySelector<HTMLButtonElement>('[data-plan-view-btn="map"]');
    expect(mapBtn).toBeTruthy();
    act(() => {
      mapBtn!.click();
    });

    expect(el.querySelector('[data-testid="plan-journey-map-section"]')).toBeTruthy();
    expect(el.textContent).toContain("洛必达法则应用");

    // Click stop -> shows selected launch bar
    const stopBtn = Array.from(el.querySelectorAll("button")).find((btn) =>
      btn.textContent?.includes("洛必达法则应用"),
    );
    expect(stopBtn).toBeTruthy();
    act(() => {
      stopBtn!.click();
    });
    expect(el.querySelector('[data-testid="plan-map-selected-bar"]')?.textContent).toContain(
      "洛必达法则应用",
    );
  });
});
