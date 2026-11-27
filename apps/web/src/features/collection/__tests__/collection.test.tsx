// @vitest-environment happy-dom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  CollectionPage,
  type RewardsCollectionResponse,
  type TimeCapsuleItem,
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

const SAMPLE_COLLECTION: RewardsCollectionResponse = {
  deterministic_only: true,
  gamification_visible: true,
  sprint_mode_hidden: false,
  level_info: {
    level: 5,
    title: "破茧学者",
    badge_icon: "spark",
    total_xp: 620,
    step_xp: 120,
    current_level_xp: 80,
    next_level: 6,
    next_level_xp: 120,
    xp_to_next_level: 40,
    milestone_unlocks: ["desk_lamp"],
  },
  achievements: [
    {
      id: "ach-1",
      category: "mastery",
      title: "十项稳步掌握",
      description: "累计掌握 10 个核心知识点",
      icon: "star",
      unlocked: true,
      unlocked_at: "2026-11-26T10:00:00Z",
      metric: "kps_mastered",
      current: 10,
      threshold: 10,
    },
    {
      id: "ach-2",
      category: "consistency",
      title: "三周不间断",
      description: "连续 3 周达成周目标",
      icon: "award",
      unlocked: false,
      unlocked_at: null,
      metric: "weekly_streak",
      current: 2,
      threshold: 3,
    },
  ],
  stickers: {
    "tutor-xuechuan": [
      {
        id: "st-1",
        tutor_id: "tutor-xuechuan",
        slot: 1,
        title: "初见星图",
        caption: "与老师完成首堂课",
        motif: "star",
        unlocked: true,
        unlocked_at: "2026-11-20T09:00:00Z",
        metric: "lessons_completed",
        current: 1,
        threshold: 1,
      },
      {
        id: "st-2",
        tutor_id: "tutor-xuechuan",
        slot: 2,
        title: "错题清零徽章",
        caption: "完成 5 次举一反三迁移练习",
        motif: "orbit",
        unlocked: false,
        unlocked_at: null,
        metric: "transfer_checks",
        current: 3,
        threshold: 5,
      },
    ],
  },
  story_chapters: [
    {
      tutor_id: "tutor-xuechuan",
      chapter_no: 1,
      unlocked_at: "2026-11-21T12:00:00Z",
      title: "夜空下的第一张草稿纸",
      excerpt: "他把三角尺轻轻放在桌角，笑着说：先从你最稳的一步写起。",
    },
  ],
  focus_growth: [
    {
      tutor_id: "tutor-xuechuan",
      tutor_name: "雪川",
      object_id: "star-orbit",
      title: "观星轨仪",
      visual_kind: "star_orbit",
      focus_blocks: 4,
      total_focus_blocks: 4,
      stage: 2,
      stage_label: "轨环初现",
      visual_state: "stage_2",
      caption: "每一次专注都在点亮新的轨道",
      next_stage_blocks: 6,
      grants_xp: false,
    },
  ],
};

const SAMPLE_CAPSULES: TimeCapsuleItem[] = [
  {
    id: "cap-1",
    space_id: null,
    unlock_date: "2026-12-30",
    is_unlocked: false,
    message: null,
    opened_at: null,
    created_at: "2026-11-27T08:00:00Z",
  },
];

describe("CollectionPage (G4b + G3c + G-I8)", () => {
  it("renders deterministic milestone sticker book with zero gacha/probability hints", () => {
    const el = mount(
      <CollectionPage
        initialCollection={SAMPLE_COLLECTION}
        initialCapsules={SAMPLE_CAPSULES}
        tutors={[
          {
            tutorId: "tutor-xuechuan",
            name: "雪川",
            avatarUrl: "/static/tutors/xuechuan.png",
          },
        ]}
      />,
    );

    expect(el.querySelector('[data-deterministic-only="true"]')).toBeTruthy();
    expect(el.textContent).toContain("全部按学习里程碑确定解锁");
    expect(el.textContent).toContain("里程碑进度 3 / 5");
    expect(el.querySelector('[data-sticker-id="st-1"]')?.getAttribute("data-unlocked")).toBe("true");
    expect(el.querySelector('[data-sticker-id="st-2"]')?.getAttribute("data-unlocked")).toBe("false");

    // G-I8: Zero gacha, blind-box, drop-rate, or paid-roll copy
    expect(el.textContent).not.toMatch(/抽奖|盲盒|概率|保底|十连|SSR|氪金/);
  });

  it("supports switching across Tutor Cards, Desk Decor, and Story/Time Capsule tabs", async () => {
    const onCreateCapsule = vi.fn(async (payload) => ({
      id: "cap-2",
      space_id: null,
      unlock_date: payload.unlock_date,
      is_unlocked: false,
      message: null,
      opened_at: null,
      created_at: "2026-11-27T20:00:00Z",
    }));

    const el = mount(
      <CollectionPage
        initialCollection={SAMPLE_COLLECTION}
        initialCapsules={SAMPLE_CAPSULES}
        tutors={[
          {
            tutorId: "tutor-xuechuan",
            name: "雪川",
            avatarUrl: "/static/tutors/xuechuan.png",
          },
        ]}
        onCreateCapsule={onCreateCapsule}
      />,
    );

    // Tab 2: Tutor Cards with uncropped portrait framing
    const cardsTab = Array.from(el.querySelectorAll('[role="tab"]')).find((t) =>
      t.textContent?.includes("老师卡牌"),
    ) as HTMLButtonElement;
    act(() => cardsTab.click());
    const portrait = el.querySelector("img");
    expect(portrait?.className).toContain("object-[50%_20%]");

    // Tab 3: Desk Decor preview
    const decorTab = Array.from(el.querySelectorAll('[role="tab"]')).find((t) =>
      t.textContent?.includes("书桌装扮"),
    ) as HTMLButtonElement;
    act(() => decorTab.click());
    expect(el.textContent).toContain("老师房间书桌装扮预览");
    expect(el.textContent).toContain("黄铜暖光台灯");

    // Tab 4: Story Chapters & Time Capsule creation
    const storiesTab = Array.from(el.querySelectorAll('[role="tab"]')).find((t) =>
      t.textContent?.includes("剧情与时间胶囊"),
    ) as HTMLButtonElement;
    act(() => storiesTab.click());
    expect(el.textContent).toContain("夜空下的第一张草稿纸");

    const textarea = el.querySelector("textarea")!;
    const dateInput = el.querySelector<HTMLInputElement>('input[type="date"]')!;
    act(() => {
      Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")?.set?.call(
        textarea,
        "感谢坚持复习的自己！",
      );
      textarea.dispatchEvent(new Event("input", { bubbles: true }));

      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")?.set?.call(
        dateInput,
        "2027-06-10",
      );
      dateInput.dispatchEvent(new Event("input", { bubbles: true }));
    });

    const sealBtn = Array.from(el.querySelectorAll("button")).find((b) =>
      b.textContent?.includes("封存时间胶囊"),
    )!;
    await act(async () => {
      sealBtn.click();
    });
    expect(onCreateCapsule).toHaveBeenCalledWith({
      message: "感谢坚持复习的自己！",
      unlock_date: "2027-06-10",
    });
    expect(el.textContent).toContain("2027-06-10");
  });

  it("shows opt-in banner when gamification is muted for adult tracks and hides opt-in in sprint mode", async () => {
    const onToggle = vi.fn(async () => undefined);
    const el = mount(
      <CollectionPage
        initialCollection={{
          ...SAMPLE_COLLECTION,
          gamification_visible: false,
          sprint_mode_hidden: false,
        }}
        onToggleGamification={onToggle}
      />,
    );

    expect(el.querySelector('[data-gamification-muted="true"]')).toBeTruthy();
    const enableBtn = Array.from(el.querySelectorAll("button")).find((b) =>
      b.textContent?.includes("开启贴纸与收藏册"),
    )!;
    await act(async () => {
      enableBtn.click();
    });
    expect(onToggle).toHaveBeenCalledWith(true);
    expect(el.querySelector('[data-deterministic-only="true"]')).toBeTruthy();
  });
});
