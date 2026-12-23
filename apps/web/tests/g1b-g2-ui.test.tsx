// @vitest-environment happy-dom
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api, type Character } from "../src/app/api";
import AnalysisPage from "../src/features/analysis/analysis-page";
import type {
  AnalysisReport,
  PaperReview,
  SprintChecklistResponse,
  TrackSummary,
  VersionGateResult,
} from "../src/features/analysis/api";
import Welcome from "../src/features/onboarding/welcome";
import TodayPage from "../src/features/today/today";
import t from "../src/locales/zh-CN.json";
import {
  AUDIENCE_THEME_BANDS,
  AUDIENCE_THEMES,
  applyAudienceTheme,
  resolveAudienceThemeBand,
} from "../src/styles/tutor-themes";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let root: Root | null = null;
let container: HTMLDivElement | null = null;

function mount(node: React.ReactNode) {
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
  act(() => {
    root!.render(node);
  });
  return container;
}

async function flush(ms = 40) {
  await act(async () => {
    await new Promise((resolveFn) => setTimeout(resolveFn, ms));
  });
}

function hexToRgb(hex: string): [number, number, number] {
  const clean = hex.replace("#", "");
  return [
    parseInt(clean.slice(0, 2), 16) / 255,
    parseInt(clean.slice(2, 4), 16) / 255,
    parseInt(clean.slice(4, 6), 16) / 255,
  ];
}

function srgbToLinear(c: number): number {
  return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
}

function relativeLuminance(hex: string): number {
  const [r, g, b] = hexToRgb(hex).map(srgbToLinear);
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

function contrastRatio(fgHex: string, bgHex: string): number {
  const l1 = relativeLuminance(fgHex);
  const l2 = relativeLuminance(bgHex);
  return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
}

function makeCharacter(id: string, name: string, theme: Character["theme"]): Character {
  return {
    id,
    name,
    schema_version: 3,
    appearance: {
      kind: "video_pack",
      src: `/static/avatars/portraits/${theme}.webp`,
      framing: {},
    },
    video_avatar: {
      aspect_ratio: "9:16",
      preferred_tier: "static",
      anchor_image: `/static/avatars/portraits/${theme}.webp`,
      loop_pack: { crossfade_ms: 180, clips: {} },
      local_sidecar: { driver_id: null, fps: 25, resolution: "512x896" },
      cloud_live: {
        connection_id: null,
        model: null,
        idle_suspend_sec: 30,
        max_session_minutes: 10,
        max_session_cost_cny: 20,
        action_prompts: {},
      },
    },
    voice: { engine: "edge", voice_id: "zh-CN-XiaoyiNeural", rate: 1.0, pitch: 0 },
    persona: {
      relationship: "伴学导师",
      traits: ["耐心"],
      catchphrases: ["我们一步一步来。"],
      address_user_as: "同学",
    },
    default_style_id: "guided",
    theme,
    tagline: "温和细致",
    greeting: "今天一起推进一个小目标吧！",
    lines: {},
    license: "Apache-2.0",
    pack_metadata: {
      author: "Companion Space",
      terms: "Apache-2.0",
      license_url: null,
      allow_redistribution: true,
      source_kind: "builtin",
    },
  };
}

const SAMPLE_TRACKS: TrackSummary[] = [
  {
    id: "track-alpha",
    name: "基础同步赛道",
    subtitle: "趣味节奏与阶段测验",
    theme_band: "primary",
    learner_level: "primary",
    grades: [1, 2, 3, 4, 5, 6],
    variants: null,
    subjects: [{ id: "math", name: "数学", full_score: 100 }],
    calendar: {
      kind: "school_term",
      known_dates: [{ date: "2026-06-25", what: "期末测评", verified: false }],
    },
    modules: ["recency", "dictation", "school_calendar"],
    interview_slots: ["grade", "subject_id", "school_exams"],
    session_minutes_default: 20,
    micro_check_minutes: 3,
    suggested_tutors: ["tutor-panda", "tutor-xuechuan"],
    copy: { hero: "快乐稳步成长" },
  },
  {
    id: "track-beta",
    name: "综合能力赛道",
    subtitle: "结构化备考与真题复盘",
    theme_band: "adult",
    learner_level: "postgrad_exam",
    grades: null,
    variants: [
      { id: "var-a", name: "方向 A", description: "学术类" },
      { id: "var-b", name: "方向 B", description: "综合类" },
    ],
    subjects: [{ id: "writing", name: "写作与综合", full_score: 150 }],
    calendar: {
      kind: "fixed_annual",
      known_dates: [{ date: "2026-12-20", what: "年度统考", verified: true }],
    },
    modules: ["recency", "region_match", "version_gate"],
    interview_slots: ["region", "exam_variant", "exam_date"],
    session_minutes_default: 45,
    micro_check_minutes: 5,
    suggested_tutors: ["tutor-shenyan"],
    copy: { hero: "冷静高效推进" },
  },
];

afterEach(() => {
  if (root) {
    act(() => root!.unmount());
    root = null;
  }
  container?.remove();
  container = null;
  delete document.documentElement.dataset.audience;
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("G1b Audience Themes & Contrast", () => {
  it("defines primary/teen/adult audience selectors and --font-handwriting in theme.css with WCAG AA contrast", () => {
    const themeCss = readFileSync(resolve(import.meta.dirname, "../src/styles/theme.css"), "utf8");
    expect(themeCss).toContain('[data-audience="primary"]');
    expect(themeCss).toContain('[data-audience="teen"]');
    expect(themeCss).toContain('[data-audience="adult"]');
    expect(themeCss).toContain("--font-handwriting");
    expect(themeCss).toContain("LXGW WenKai");

    expect(AUDIENCE_THEME_BANDS).toEqual(["primary", "teen", "adult"]);
    for (const band of AUDIENCE_THEME_BANDS) {
      const palette = AUDIENCE_THEMES[band];
      for (const bg of [palette.surfacePage, palette.surfaceCard]) {
        expect(contrastRatio(palette.textPrimary, bg), `${band} primary/${bg}`).toBeGreaterThanOrEqual(4.5);
        expect(contrastRatio(palette.textSecondary, bg), `${band} secondary/${bg}`).toBeGreaterThanOrEqual(4.5);
        expect(contrastRatio(palette.textTertiary, bg), `${band} tertiary/${bg}`).toBeGreaterThanOrEqual(4.5);
        expect(contrastRatio(palette.borderControl, bg), `${band} border/${bg}`).toBeGreaterThanOrEqual(3.0);
      }
    }

    applyAudienceTheme("primary");
    expect(document.documentElement.dataset.audience).toBe("primary");
    applyAudienceTheme("adult");
    expect(document.documentElement.dataset.audience).toBe("adult");
    applyAudienceTheme(null);
    expect(document.documentElement.dataset.audience).toBeUndefined();
    expect(resolveAudienceThemeBand("unknown")).toBeNull();
  });
});

describe("G1b Track-Driven Welcome Flow (No Age/PIN/Consent Walls)", () => {
  it("fetches tracks dynamically, applies audience theme, shows honest unverified badge, and keeps all tutors selectable", async () => {
    const characters = [
      makeCharacter("tutor-shenyan", "沈砚", "shenyan"),
      makeCharacter("tutor-panda", "团团", "panda"),
      makeCharacter("tutor-xuechuan", "雪川", "xuechuan"),
    ];

    vi.spyOn(api, "GET").mockImplementation((path: string) => {
      if (path === "/api/v2/characters") {
        return Promise.resolve({ data: characters, response: { ok: true, status: 200 } }) as never;
      }
      if (path === "/api/v2/settings") {
        return Promise.resolve({
          data: { default_character_id: "tutor-shenyan", onboarding_completed_at: null },
          response: { ok: true, status: 200 },
        }) as never;
      }
      if (path === "/api/v2/learner/profile") {
        return Promise.resolve({
          data: {
            nickname: "",
            level: "senior",
            pace: "normal",
            encouragement: "normal",
            preferred_style_id: "guided",
            interests: [],
            track_id: null,
            theme_band: null,
          },
          response: { ok: true, status: 200 },
        }) as never;
      }
      if (path === "/api/v2/settings/model-roles") {
        return Promise.resolve({ data: {}, response: { ok: true, status: 200 } }) as never;
      }
      if (path === "/api/v2/voice/status") {
        return Promise.resolve({
          data: { stt_configured: false, tts_configured: false, input_modes: [] },
          response: { ok: true, status: 200 },
        }) as never;
      }
      return Promise.resolve({ data: null, response: { ok: true, status: 200 } }) as never;
    });

    vi.spyOn(api, "PUT").mockImplementation((_path: string, init?: { body?: unknown }) =>
      Promise.resolve({ data: init?.body ?? {}, response: { ok: true, status: 200 } }) as never,
    );

    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith("/api/v2/tracks")) {
          return Promise.resolve(
            new Response(JSON.stringify({ tracks: SAMPLE_TRACKS }), {
              status: 200,
              headers: { "Content-Type": "application/json" },
            }),
          );
        }
        return Promise.resolve(new Response(JSON.stringify(null), { status: 404 }));
      }),
    );

    const client = new QueryClient({
      defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
    });
    const host = mount(
      <QueryClientProvider client={client}>
        <MemoryRouter initialEntries={["/welcome/course"]}>
          <Welcome />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    await flush();

    // Step 1 renders dynamic track cards with zero age/PIN gates
    const primaryCard = host.querySelector<HTMLButtonElement>('[data-testid="track-card-track-alpha"]');
    expect(primaryCard).not.toBeNull();
    expect(host.textContent).not.toContain("监护人同意");
    expect(host.textContent).not.toContain("家长 PIN");

    await act(async () => {
      primaryCard!.click();
    });
    expect(document.documentElement.dataset.audience).toBe("primary");

    const nextStep1 = host.querySelector<HTMLButtonElement>('[data-testid="welcome-track-continue"]');
    await act(async () => {
      nextStep1!.click();
    });
    await flush();

    // Step 2 displays honest unverified date badge for verified: false calendar date
    expect(host.querySelector('[data-testid="welcome-step-details"]')).not.toBeNull();
    expect(host.querySelector('[data-testid="unverified-date-badge"]')?.textContent).toBe(
      t.tracks.unverifiedDateBadge,
    );

    // Submit Step 2 -> Step 3 orders suggested tutors first, keeps all tutors freely selectable
    const nextStep2 = host.querySelector<HTMLButtonElement>('[data-testid="welcome-details-continue"]');
    await act(async () => {
      nextStep2!.click();
    });
    await flush();

    expect(host.querySelector('[data-testid="welcome-step-tutor"]')).not.toBeNull();
    expect(host.querySelector('[data-testid="suggested-tutors-strip"]')?.textContent).toContain("团团");
    // All 3 tutors (including non-suggested tutor-shenyan) remain visible and selectable
    expect(host.textContent).toContain("沈砚");
    expect(host.textContent).toContain("雪川");
  });
});

describe("G0.5 Today Page Sprint Checklist, Gamification Hiding & Legacy Prompt", () => {
  function setupTodayMocks(options: { sprintMode: boolean; trackId: string | null }) {
    const teacher = makeCharacter("tutor-xuechuan", "雪川", "xuechuan");
    vi.spyOn(api, "GET").mockImplementation((path: string) => {
      if (path === "/api/v2/settings") {
        return Promise.resolve({
          data: { default_character_id: teacher.id, onboarding_completed_at: "2026-11-01T00:00:00Z" },
          response: { ok: true, status: 200 },
        }) as never;
      }
      if (path === "/api/v2/characters") {
        return Promise.resolve({ data: [teacher], response: { ok: true, status: 200 } }) as never;
      }
      if (path === "/api/v2/learner/profile") {
        return Promise.resolve({
          data: {
            nickname: "小星",
            level: "senior",
            pace: "normal",
            encouragement: "normal",
            preferred_style_id: "guided",
            interests: [],
            track_id: options.trackId,
            theme_band: options.trackId ? "teen" : null,
          },
          response: { ok: true, status: 200 },
        }) as never;
      }
      if (path === "/api/v2/settings/model-roles") {
        return Promise.resolve({
          data: { live: { connection_id: "c1", model: "m1" }, analysis: { connection_id: "c1", model: "m1" } },
          response: { ok: true, status: 200 },
        }) as never;
      }
      if (path === "/api/v2/voice/status") {
        return Promise.resolve({
          data: { stt_configured: false, tts_configured: true, input_modes: [] },
          response: { ok: true, status: 200 },
        }) as never;
      }
      return Promise.resolve({ data: {}, response: { ok: true, status: 200 } }) as never;
    });

    const sprintPayload: SprintChecklistResponse = {
      course_id: "course-1",
      eligible: true,
      sprint_mode: options.sprintMode,
      exam_date: "2026-11-28",
      effective_target_date: "2026-11-28",
      effective_target_name: "期末测验",
      is_school_exam_target: true,
      days_left: 1,
      final_review_only: true,
      exam_eve_checklist: true,
      hide_gamification: options.sprintMode,
      items: [
        { order: 1, kind: "due_review", mode: "fsrs_due", target_route: "/courses/course-1/review", count: 5, est_minutes: 10, available: true },
        { order: 2, kind: "mistake_redo", mode: "mistake_cards", target_route: "/courses/course-1/mistakes", count: 3, est_minutes: 10, available: true },
        { order: 3, kind: "timed_practice", mode: "focused_practice", target_route: "/courses/course-1/practice", count: 1, est_minutes: 25, available: true },
        { order: 4, kind: "short_lesson", mode: "paused_final_window", target_route: "/courses/course-1/plan", count: 0, est_minutes: 15, available: false },
      ],
      recitation: { today_recited_count: 6, recite_target: 10, total_flashcards: 20, completed: false },
    };

    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL) => {
        const url = String(input);
        const jsonRes = (data: unknown) =>
          Promise.resolve(
            new Response(JSON.stringify(data), {
              status: 200,
              headers: { "Content-Type": "application/json" },
            }),
          );
        if (url.endsWith("/api/v2/courses")) {
          return jsonRes([{ id: "course-1", name: "数学冲刺", goal: "90+", brief: null }]);
        }
        if (url.endsWith("/api/v2/courses/dashboard")) {
          return jsonRes([
            {
              course_id: "course-1",
              has_plan: true,
              due_review_count: 5,
              today_lesson: { id: "pi-1", title: "函数单调性", est_minutes: 25, status: "todo", lesson_id: null },
              today_lesson_why: [],
              remaining_days: 1,
              exam_name: "期末测验",
              exam_date: "2026-11-28",
              secured_score: 78,
              score_scale: 100,
              effective_target_date: "2026-11-28",
              effective_target_name: "期末测验",
              effective_remaining_days: 1,
              sprint_eligible: true,
              sprint_mode: options.sprintMode,
              hide_gamification: options.sprintMode,
              exam_eve_checklist: true,
            },
          ]);
        }
        if (url.endsWith("/api/v2/courses/course-1/sprint")) {
          return jsonRes(sprintPayload);
        }
        if (url.endsWith("/api/v2/learner/week-summary")) {
          return jsonRes({
            total_minutes: 95,
            lessons_completed: 3,
            streak_days: 7,
            days: [{ day: "2026-11-27", minutes: 45, active: true }],
          });
        }
        if (url.endsWith("/api/v2/rewards/state")) {
          return jsonRes({
            focus_blocks: 5,
            focus_growth: { title: "星辰轨道", visual_kind: "star_orbit", focus_blocks: 5, stage: 2 },
          });
        }
        if (url.endsWith("/api/v2/rewards/fresh-start")) {
          return jsonRes({
            is_fresh_start: !options.sprintMode,
            cards: !options.sprintMode
              ? [{ id: "monday-fresh", kind: "fresh_start", title: "新一周重新出发", message: "今天定一个小目标。" }]
              : [],
          });
        }
        return Promise.resolve(new Response(JSON.stringify(null), { status: 404 }));
      }),
    );
  }

  it("hides streak badges and FocusGrowthWidget when sprint_mode is active while rendering 4-step sprint checklist and exam-eve panel", async () => {
    setupTodayMocks({ sprintMode: true, trackId: "track-alpha" });
    const client = new QueryClient({
      defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
    });
    const host = mount(
      <QueryClientProvider client={client}>
        <MemoryRouter initialEntries={["/"]}>
          <TodayPage />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    await flush(60);

    expect(host.querySelector('[data-testid="today-sprint-card"]')).not.toBeNull();
    expect(host.querySelectorAll('[data-testid="sprint-checklist"] li')).toHaveLength(4);
    expect(host.querySelector('[data-testid="sprint-recitation-progress"]')?.textContent).toContain("6 / 10");
    expect(host.querySelector('[data-testid="sprint-exam-eve"]')).not.toBeNull();
    expect(host.querySelector('[data-testid="today-import-questions-link"]')).not.toBeNull();
    expect(host.querySelector('[data-testid="today-read-aloud-btn"]')).not.toBeNull();

    // Gamification strictly hidden in sprint mode
    expect(host.querySelector('[data-testid="today-hero-streak"]')).toBeNull();
    expect(host.querySelector('[data-testid="today-week-streak"]')).toBeNull();
    expect(host.querySelector('[data-testid="today-focus-growth"]')).toBeNull();
  });

  it("shows streak, FocusGrowthWidget, and legacy track picker prompt when sprint_mode is off and profile has no track_id", async () => {
    setupTodayMocks({ sprintMode: false, trackId: null });
    const client = new QueryClient({
      defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
    });
    const host = mount(
      <QueryClientProvider client={client}>
        <MemoryRouter initialEntries={["/"]}>
          <TodayPage />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    await flush(60);

    expect(host.querySelector('[data-testid="legacy-track-prompt"]')).not.toBeNull();
    expect(host.querySelector('[data-event-id="monday-fresh"]')?.textContent).toContain("新一周重新出发");
    expect(host.querySelector('[data-testid="today-hero-streak"]')).not.toBeNull();
    expect(host.querySelector('[data-testid="today-week-streak"]')).not.toBeNull();
    expect(host.querySelector('[data-testid="today-focus-growth"]')).not.toBeNull();
  });
});

describe("G2a/b/c AnalysisPage Report, Paper Review & Version Gate Badges", () => {
  it("renders exam report breakdown, improvement list, stale notice, and G2c red/gray version gate badges + reverify flow", async () => {
    const sampleReport: AnalysisReport = {
      course_id: "course-1",
      has_past_papers: true,
      stale_papers: true,
      latest_year: 2022,
      prior_share: 0.3,
      past_paper_share: 0.7,
      summary_text: "近三年核心考点集中在函数与几何综合，建议优先补齐高权重薄弱项。",
      formula: { expression: "w_p = 0.5^(delta_p / 3) * r_p * b_p", half_life: 3, unit: "year", anchor: 2022 },
      papers: [
        {
          id: "p1",
          name: "2022 真题卷 A",
          year: 2022,
          region: "本地卷",
          recency_factor: 1.0,
          region_factor: 1.0,
          breakpoint_factor: 1.0,
          weight: 1.0,
        },
      ],
      top_kps: [{ kp_id: "kp-1", name: "导数应用", weight: 0.35 }],
      rising_kps: [{ kp_id: "kp-2", name: "概率统计", weight: 0.25 }],
      falling_kps: [],
      novel_patterns: [{ label: "跨章节情景综合题", detail: "结合图表阅读与推理" }],
      notes: [{ kind: "region", text: "本考区试卷系数按 1.0 计权。" }],
      improvement_list: [
        { kp_id: "kp-1", name: "导数应用", weight: 0.35, mastery: 0.2, gain: 0.28 },
        { kp_id: "kp-2", name: "概率统计", weight: 0.25, mastery: 0.8, gain: 0.05 },
      ],
      version_gate: {
        enabled: true,
        superseded_count: 1,
        unknown_count: 1,
        items: [
          {
            item_id: "item-old",
            paper_name: "2019 真题",
            stem: "依据旧规则判断效力",
            rule_status: "superseded",
            matched_rule: "旧版规则 A",
            replaced_by: "现行统一规则",
          },
          {
            item_id: "item-unk",
            paper_name: "2021 真题",
            stem: "待核验条文题干",
            rule_status: "unknown",
            note: "未命中本地核验表",
          },
          {
            item_id: "item-ok",
            paper_name: "2022 真题",
            stem: "现行有效规则题干",
            rule_status: "current",
          },
        ],
      },
    };

    const sampleReviewsSummary: PaperReview[] = [
      {
        id: "rev-1",
        title: "期中实考卷",
        provider_label: t.analysisG2.visionDefaultOption,
        mask_header: false,
      },
    ];

    const sampleReviewDetail: PaperReview = {
      ...sampleReviewsSummary[0],
      items: [
        {
          id: "ri-1",
          item_no: "1",
          stem: "求极限值",
          score: 0,
          max_score: 5,
          is_correct: false,
          verifier_status: "unverified",
          student_confirmed: false,
          suggested_error_category: "calculation",
        },
      ],
    };

    const reverified: VersionGateResult = {
      outcomes: [
        { item_id: "item-unk", previous_rule_status: "unknown", new_rule_status: "current" },
      ],
    };

    const samplePracticeSummaries = [
      {
        id: "ps-1",
        stats: {
          covered_kps: [{ kp_id: "kp-1", kp_name: "导数应用", item_count: 3 }],
          uncovered_kps: [],
          accuracy: { accuracy_rate: 0.75 },
        },
        summary: {
          overview: "练习覆盖核心导数题型",
          methods: [{ title: "求导判单调性", description: "先求导再找驻点", item_ids: ["item-a", "item-b"] }],
          error_traps: [{ title: "忽略定义域", description: "忘记检验端点", item_ids: ["item-c"] }],
        },
      },
    ];

    const fetchStub = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const jsonRes = (data: unknown) =>
        Promise.resolve(
          new Response(JSON.stringify(data), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          }),
        );
      if (url.endsWith("/api/v2/courses/course-1/analysis-report")) return jsonRes(sampleReport);
      if (url.endsWith("/api/v2/courses/course-1/practice-summaries")) return jsonRes(samplePracticeSummaries);
      if (url.endsWith("/api/v2/courses/course-1/import-questions") && init?.method === "POST") {
        return jsonRes({ items_count: 5, newly_mapped_count: 3, reused_mappings_count: 2 });
      }
      if (url.endsWith("/api/v2/courses/course-1/paper-reviews")) {
        return jsonRes({
          course_id: "course-1",
          reviews: sampleReviewsSummary,
          vision_options: {
            default_vision: { connection_id: "conn-1", label: "Cloud Vision", model: "vision-v1", is_local: false },
            local_connections: [
              { connection_id: "conn-local", label: "Ollama Vision", model: "qwen2.5vl", is_local: true },
            ],
          },
        });
      }
      if (url.endsWith("/api/v2/courses/course-1/paper-reviews/rev-1")) return jsonRes(sampleReviewDetail);
      if (url.endsWith("/api/v2/courses/course-1/paper-reviews/rev-1/confirm") && init?.method === "PATCH") {
        return jsonRes({
          review: {
            ...sampleReviewDetail,
            items: [{ ...sampleReviewDetail.items![0], student_confirmed: true }],
          },
          evidence_written_count: 0,
        });
      }
      if (url.endsWith("/api/v2/courses/course-1/version-gate/reverify") && init?.method === "POST") {
        return jsonRes(reverified);
      }
      return jsonRes([]);
    });
    vi.stubGlobal("fetch", fetchStub);

    const client = new QueryClient({
      defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
    });
    const host = mount(
      <QueryClientProvider client={client}>
        <MemoryRouter initialEntries={["/courses/course-1/analysis"]}>
          <Routes>
            <Route path="/courses/:courseId/analysis" element={<AnalysisPage />} />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    );
    await flush(50);

    // G2a report elements
    expect(host.querySelector('[data-testid="analysis-stale-warning"]')).not.toBeNull();
    expect(host.querySelector('[data-testid="analysis-paper-table"]')?.textContent).toContain("2022 真题卷 A");
    expect(host.querySelector('[data-testid="analysis-improvement-list"]')?.textContent).toContain("导数应用");

    // Expandable formula panel
    const formulaBtn = host.querySelector<HTMLButtonElement>('[data-testid="analysis-formula-toggle"]');
    expect(host.querySelector('[data-testid="analysis-formula-panel"]')).toBeNull();
    await act(async () => {
      formulaBtn!.click();
    });
    expect(host.querySelector('[data-testid="analysis-formula-panel"]')?.textContent).toContain("w_p");

    // Switch to Version Gate tab -> red/gray/green badges + reverify button
    const versionTab = Array.from(host.querySelectorAll<HTMLElement>('[role="tab"]')).find((el) =>
      el.textContent?.includes(t.analysisG2.tabs.versionGate),
    );
    expect(versionTab).toBeDefined();
    await act(async () => {
      versionTab!.click();
    });
    await flush();

    expect(host.querySelector('[data-testid="rule-badge-superseded"]')?.textContent).toBe(
      t.analysisG2.versionStatus.superseded,
    );
    expect(host.querySelector('[data-testid="rule-badge-unknown"]')?.textContent).toBe(
      t.analysisG2.versionStatus.unknown,
    );
    expect(host.querySelector('[data-testid="rule-badge-current"]')?.textContent).toBe(
      t.analysisG2.versionStatus.current,
    );

    const reverifyBtn = host.querySelector<HTMLButtonElement>('[data-testid="version-gate-reverify-btn"]');
    await act(async () => {
      reverifyBtn!.click();
    });
    await flush();
    expect(
      fetchStub.mock.calls.some(([u]) => String(u).endsWith("/api/v2/courses/course-1/version-gate/reverify")),
    ).toBe(true);
    expect(host.querySelector('[data-testid="version-gate-unknown-count"]')?.textContent).toContain("0");
    // Merged outcome preserves existing superseded item stem & badge
    expect(host.textContent).toContain("依据旧规则判断效力");

    // Switch to Practice Summary tab -> nested summary.methods & summary.error_traps render with citations
    const practiceSumTab = Array.from(host.querySelectorAll<HTMLElement>('[role="tab"]')).find((el) =>
      el.textContent?.includes(t.analysisG2.tabs.practiceSummary),
    );
    await act(async () => {
      practiceSumTab!.click();
    });
    await flush(50);
    expect(host.textContent).toContain("求导判单调性");
    expect(host.textContent).toContain("忽略定义域");
    expect(host.textContent).toContain("item-a");

    // Switch to Paper Review tab -> fetches detail when summary lacks items + reads local_connections + unwraps confirm
    const paperTab = Array.from(host.querySelectorAll<HTMLElement>('[role="tab"]')).find((el) =>
      el.textContent?.includes(t.analysisG2.tabs.paperReview),
    );
    await act(async () => {
      paperTab!.click();
    });
    await flush(60);

    expect(
      fetchStub.mock.calls.some(([u]) => String(u).endsWith("/api/v2/courses/course-1/paper-reviews/rev-1")),
    ).toBe(true);
    expect(host.querySelector('[data-testid="paper-review-checklist"]')).not.toBeNull();
    expect(host.querySelector('[data-testid="paper-review-checklist"]')?.textContent).toContain("求极限值");
    expect(host.querySelector('[data-testid="paper-review-checklist"]')?.textContent).toContain(
      t.analysisG2.unverifiedBadge,
    );

    const confirmBtn = Array.from(host.querySelectorAll<HTMLButtonElement>("button")).find((btn) =>
      btn.textContent?.includes(t.analysisG2.confirmItemsBtn),
    );
    expect(confirmBtn).toBeDefined();
    await act(async () => {
      confirmBtn!.click();
    });
    await flush(50);
    expect(
      fetchStub.mock.calls.some(([u]) => String(u).endsWith("/api/v2/courses/course-1/paper-reviews/rev-1/confirm")),
    ).toBe(true);
    expect(host.querySelector('[data-testid="paper-review-checklist"]')?.textContent).toContain("求极限值");
  });
});
