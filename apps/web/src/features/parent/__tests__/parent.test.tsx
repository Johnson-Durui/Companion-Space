// @vitest-environment happy-dom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  formatFeedbackCardForWeChat,
  ParentPage,
  type ParentOverviewResponse,
  type ParentPairingStatus,
  type SettingsChangeLogEntry,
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

const SAMPLE_OVERVIEW: ParentOverviewResponse = {
  settings: {
    supervision_intensity: "standard",
    reward_pledge: "本周打卡满 5 天，周末一起去骑车",
    rest_22_enabled: true,
    eye_40_enabled: true,
    pending_praise: [
      {
        id: "pr-1",
        message: "昨天订正错题特别认真！",
        from_label: "妈妈",
        created_at: "2026-11-27T18:00:00Z",
      },
    ],
  },
  rewards_summary: {
    level: 4,
    total_xp: 460,
    weekly_goal_days: 5,
    weekly_days_completed: 4,
    weekly_goal_reached: false,
    daily_streak: 6,
    weekly_streak: 2,
    freeze_cards: 2,
    gamification_visible: true,
    weekly_goal_only: false,
  },
  recent_feedback_cards: [
    {
      id: "fc-1",
      lesson_id: "les-9",
      space_id: "sp-1",
      metrics: {
        duration_minutes: 28,
        accuracy_pct: 86,
        away_count: 1,
        mastered_kps: ["函数单调性", "图像对称性"],
      },
      narrative: "本节节奏稳定，独立完成了两道变形练习。",
      created_at: "2026-11-27T20:10:00Z",
    },
  ],
  recent_reports: [
    {
      id: "rep-4w",
      space_id: "sp-1",
      period_kind: "stage_4w",
      period_start: "2026-10-30",
      period_end: "2026-11-27",
      metrics: { lessons: 16 },
      comparison: {
        label: "month_ago_vs_now",
        accuracy_delta: 12.5,
        mastery_delta: 18.0,
        lessons_delta: 4,
        latency_delta_ms: -420,
      },
      created_at: "2026-11-27T21:00:00Z",
    },
  ],
  homework_summary: {
    assigned: 1,
    in_progress: 1,
    completed: 3,
    checked: 2,
  },
  focus_summary_7d: {
    lessons_tracked: 5,
    away_count: 2,
    away_seconds: 95,
    drift_count: 1,
    micro_checks_count: 4,
  },
  gentle_reminders: {
    rest_22_enabled: true,
    eye_40_enabled: true,
    rest_22_active_now: false,
    hard_lock: false,
  },
  change_log_count: 1,
};

const SAMPLE_CHANGELOG: SettingsChangeLogEntry[] = [
  {
    id: "cl-1",
    actor_role: "owner",
    setting_key: "supervision_intensity",
    old_value: "quiet",
    new_value: "standard",
    created_at: "2026-11-27T19:00:00Z",
  },
];

const SAMPLE_PAIRING: ParentPairingStatus = {
  enabled: true,
  role: "parent_ro",
  active_ticket: true,
  base_url: "http://192.168.1.10:3000",
  pair_url: "http://192.168.1.10:3000/parent?ticket=abc123",
  pair_pin: "482913",
  expires_in_seconds: 540,
  pairing_locked: false,
  qr_modules: ["###.#", "#...#", "##.##", "#.#.#", "###.#"],
  active_parent_sessions: 1,
};

describe("ParentPage", () => {
  it("hides all write forms and pairing controls in parent_ro read-only mode", () => {
    const el = mount(
      <ParentPage
        initialSession={{ role: "parent_ro", scope: "parent", read_only: true }}
        initialOverview={SAMPLE_OVERVIEW}
        initialChangeLog={SAMPLE_CHANGELOG}
        initialPairing={SAMPLE_PAIRING}
      />,
    );

    const rootSection = el.querySelector('[data-parent-dashboard="true"]');
    expect(rootSection?.getAttribute("data-parent-readonly")).toBe("true");
    expect(el.querySelector('[data-readonly-badge="true"]')).toBeTruthy();

    // Zero owner write controls rendered
    expect(el.querySelector('[data-owner-controls="true"]')).toBeNull();
    expect(el.querySelector('[data-parent-settings-form="true"]')).toBeNull();
    expect(el.querySelector('[data-issue-pairing-btn="true"]')).toBeNull();
    expect(el.querySelector('[data-send-praise-btn="true"]')).toBeNull();

    // Still shows feedback cards, 4-week "一个月前的你 vs 现在" report, and transparent change log
    expect(el.textContent).toContain("本节节奏稳定，独立完成了两道变形练习。");
    expect(el.textContent).toContain("一个月前的你 vs 现在");
    expect(el.textContent).toContain("+12.5%");
    expect(el.textContent).toContain("陪伴提醒强度");
    expect(el.querySelector('[data-change-log-list="true"]')).toBeTruthy();
  });

  it("exposes pairing QR, supervision settings save, praise form, and WeChat copy in owner mode", async () => {
    const onSaveSettings = vi.fn(async (payload) => ({
      ...SAMPLE_OVERVIEW.settings,
      ...payload,
    }));
    const onSendPraise = vi.fn(async (payload) => ({
      praise: {
        id: "pr-2",
        message: payload.message,
        from_label: payload.from_label ?? "家长",
        created_at: "2026-11-27T21:15:00Z",
      },
      pending_praise: [
        ...SAMPLE_OVERVIEW.settings.pending_praise,
        {
          id: "pr-2",
          message: payload.message,
          from_label: payload.from_label ?? "家长",
          created_at: "2026-11-27T21:15:00Z",
        },
      ],
    }));

    const writeTextSpy = vi.fn(async () => undefined);
    Object.defineProperty(navigator, "clipboard", {
      configurable: true,
      value: { writeText: writeTextSpy },
    });

    const el = mount(
      <ParentPage
        initialSession={{ role: "owner", scope: null, read_only: false }}
        initialOverview={SAMPLE_OVERVIEW}
        initialChangeLog={SAMPLE_CHANGELOG}
        initialPairing={SAMPLE_PAIRING}
        onSaveSettings={onSaveSettings}
        onSendPraise={onSendPraise}
      />,
    );

    expect(
      el.querySelector('[data-parent-dashboard="true"]')?.getAttribute("data-parent-readonly"),
    ).toBe("false");

    // QR SVG exists with zero hex literals
    const qrSvg = el.querySelector('[data-qr-matrix="true"]');
    expect(qrSvg).toBeTruthy();
    expect(qrSvg!.outerHTML).not.toMatch(/#[0-9a-fA-F]{3,6}/);
    expect(el.textContent).toContain("482913");

    // Change supervision intensity to strict and save
    const strictBtn = el.querySelector<HTMLButtonElement>('[data-intensity-option="strict"]');
    act(() => {
      strictBtn!.click();
    });
    const saveBtn = el.querySelector<HTMLButtonElement>('[data-save-settings-btn="true"]');
    await act(async () => {
      saveBtn!.click();
    });
    expect(onSaveSettings).toHaveBeenCalledWith(
      expect.objectContaining({ supervision_intensity: "strict" }),
    );

    // Send praise message
    const praiseInput = el.querySelector<HTMLInputElement>('input[aria-label="鼓励留言内容"]');
    act(() => {
      const setter = Object.getOwnPropertyDescriptor(
        HTMLInputElement.prototype,
        "value",
      )?.set;
      setter?.call(praiseInput, "今晚的错题复盘真棒！");
      praiseInput!.dispatchEvent(new Event("input", { bubbles: true }));
    });
    const sendBtn = el.querySelector<HTMLButtonElement>('[data-send-praise-btn="true"]');
    await act(async () => {
      sendBtn!.click();
    });
    expect(onSendPraise).toHaveBeenCalledWith(
      expect.objectContaining({ message: "今晚的错题复盘真棒！" }),
    );
    expect(el.textContent).toContain("今晚的错题复盘真棒！");

    // WeChat plain-text copy button
    const copyWeChatBtn = el.querySelector<HTMLButtonElement>('[data-copy-wechat-btn="fc-1"]');
    await act(async () => {
      copyWeChatBtn!.click();
    });
    expect(writeTextSpy).toHaveBeenCalledWith(
      formatFeedbackCardForWeChat(SAMPLE_OVERVIEW.recent_feedback_cards[0]),
    );
  });
});
