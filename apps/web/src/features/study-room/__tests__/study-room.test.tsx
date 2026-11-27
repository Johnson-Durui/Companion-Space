// @vitest-environment happy-dom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  AmbientAudioEngine,
  StudyRoomPage,
  TutorCallOverlay,
  type StudyRoomSessionPayload,
} from "../index";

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
  vi.restoreAllMocks();
});

describe("AmbientAudioEngine (procedural Web Audio)", () => {
  it("supports play, volume, mute, stop, and dispose safely without AudioContext", () => {
    const engine = new AmbientAudioEngine();
    expect(engine.getTrack()).toBeNull();
    engine.play("rain");
    expect(engine.getTrack()).toBe("rain");
    expect(engine.isPlaying()).toBe(true);
    engine.setVolume(0.6);
    expect(engine.getVolume()).toBeCloseTo(0.6);
    engine.setMuted(true);
    expect(engine.isMuted()).toBe(true);
    engine.stop();
    expect(engine.getTrack()).toBeNull();
    expect(engine.isPlaying()).toBe(false);
    engine.dispose();
  });
});

describe("StudyRoomPage", () => {
  it("uses 25/5 Pomodoro defaults for teen/adult and 15/5 for primary themeBand", () => {
    const teenEl = mount(
      <StudyRoomPage
        themeBand="teen"
        tutorName="雪川"
        onSyncSession={vi.fn(async () => null)}
      />,
    );
    expect(teenEl.textContent).toContain("25:00");
    expect(teenEl.textContent).toContain("25 分钟专注 / 5 分钟伸展");
    expect(teenEl.textContent).toContain("不刷经验值");

    act(() => root!.unmount());
    container!.remove();

    const primaryEl = mount(
      <StudyRoomPage
        themeBand="primary"
        tutorName="晴空"
        onSyncSession={vi.fn(async () => null)}
      />,
    );
    expect(primaryEl.textContent).toContain("15:00");
    expect(primaryEl.textContent).toContain("15 分钟专注 / 5 分钟伸展");
  });

  it("syncs create & complete with grants_xp=false, shows stretch break prompt, and updates tasks/audio", async () => {
    const syncSpy = vi.fn(
      async (action: "create" | "complete"): Promise<StudyRoomSessionPayload> => ({
        id: "sr-1",
        space_id: "course-1",
        tutor_id: "tutor-xuechuan",
        mode: "pomodoro",
        planned_minutes: 25,
        break_minutes: 5,
        completed_minutes: action === "complete" ? 25 : 0,
        tasks: [],
        goal_text: null,
        report_text: null,
        status: action === "complete" ? "completed" : "active",
        xp_awarded: 0,
        grants_xp: false,
      }),
    );

    const el = mount(
      <StudyRoomPage
        courseId="course-1"
        tutorName="雪川"
        initialFocusBlocks={1}
        onSyncSession={syncSpy}
      />,
    );

    // Start Pomodoro -> sync create
    const startBtn = Array.from(el.querySelectorAll("button")).find((b) =>
      b.textContent?.includes("开始专注"),
    );
    expect(startBtn).toBeTruthy();
    await act(async () => {
      startBtn!.click();
    });
    expect(syncSpy).toHaveBeenCalledWith(
      "create",
      expect.objectContaining({ mode: "pomodoro", planned_minutes: 25 }),
    );

    // Complete Pomodoro -> stretch break prompt & sync complete
    const completeBtn = Array.from(el.querySelectorAll("button")).find((b) =>
      b.textContent?.includes("完成并汇报"),
    );
    await act(async () => {
      completeBtn!.click();
    });
    expect(syncSpy).toHaveBeenCalledWith(
      "complete",
      expect.objectContaining({ status: "completed" }),
      "sr-1",
    );
    expect(el.querySelector('[data-break-prompt="true"]')).toBeTruthy();

    // Add task to checklist
    const taskInput = el.querySelector<HTMLInputElement>('input[placeholder="添加小任务…"]');
    const addBtn = el.querySelector<HTMLButtonElement>('button[aria-label="添加任务"]');
    act(() => {
      const setter = Object.getOwnPropertyDescriptor(
        HTMLInputElement.prototype,
        "value",
      )?.set;
      setter?.call(taskInput, "复述例题推导");
      taskInput!.dispatchEvent(new Event("input", { bubbles: true }));
    });
    act(() => {
      addBtn!.click();
    });
    expect(el.textContent).toContain("复述例题推导");

    // Toggle ambient audio track & stop
    const rainBtn = el.querySelector<HTMLButtonElement>('[data-ambient-track="rain"]');
    act(() => {
      rainBtn!.click();
    });
    expect(el.querySelector('[data-ambient-playing="true"]')).toBeTruthy();

    const stopBtn = Array.from(el.querySelectorAll("button")).find(
      (b) => b.textContent?.trim() === "停止",
    );
    act(() => {
      stopBtn!.click();
    });
    expect(el.querySelector('[data-ambient-playing="false"]')).toBeTruthy();
  });
});

describe("TutorCallOverlay", () => {
  it("renders uncropped portrait, calendar .ics link, and triggers start / snooze / dismiss", () => {
    const onStartLesson = vi.fn();
    const onSnooze = vi.fn();
    const onDismiss = vi.fn();
    const el = mount(
      <TutorCallOverlay
        open
        courseId="course-42"
        courseName="函数专题"
        tutorName="雪川"
        tutorAvatarUrl="/static/tutors/xuechuan.png"
        greetingText="到点啦，我们一起用 15 分钟把今天的核心题型拿下！"
        onStartLesson={onStartLesson}
        onSnooze={onSnooze}
        onDismiss={onDismiss}
      />,
    );

    expect(el.querySelector('[role="dialog"]')).toBeTruthy();
    const portrait = el.querySelector("img");
    expect(portrait?.className).toContain("object-[50%_20%]");

    const icsLink = el.querySelector<HTMLAnchorElement>(
      'a[href="/api/v2/courses/course-42/calendar.ics"]',
    );
    expect(icsLink).toBeTruthy();

    const startBtn = Array.from(el.querySelectorAll("button")).find((b) =>
      b.textContent?.includes("开始上课"),
    );
    const snoozeBtn = Array.from(el.querySelectorAll("button")).find((b) =>
      b.textContent?.includes("稍后 5 分钟"),
    );
    const dismissBtn = el.querySelector<HTMLButtonElement>('button[aria-label="关闭来电提醒"]');
    act(() => {
      startBtn!.click();
      snoozeBtn!.click();
      dismissBtn!.click();
    });
    expect(onStartLesson).toHaveBeenCalledTimes(1);
    expect(onSnooze).toHaveBeenCalledWith(5);
    expect(onDismiss).toHaveBeenCalledTimes(1);
  });
});
