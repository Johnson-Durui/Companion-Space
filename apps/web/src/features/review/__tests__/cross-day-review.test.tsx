// @vitest-environment happy-dom
import { act, type ReactNode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api, charactersKey, settingsKey, type Character } from "../../../app/api";
import t from "../../../locales/zh-CN.json";
import TodayPage from "../../today/today";
import {
  mistakesKey,
  reviewKey,
  type MistakeCard,
  type ReviewCard,
} from "../api";
import { ReviewCardRunner } from "../review-card-runner";
import { cleanCitationExcerpt } from "../card-context";
import Review from "../review";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let root: Root | null = null;
let container: HTMLDivElement | null = null;

function mount(node: ReactNode) {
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

afterEach(() => {
  if (root) {
    act(() => {
      root!.unmount();
    });
    root = null;
  }
  if (container) {
    container.remove();
    container = null;
  }
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

function makeTeacher(): Character {
  return {
    id: "tutor-xuechuan",
    name: "雪川",
    tagline: "严谨清晰的数学老师",
    builtin: true,
    appearance: {
      style: "xuechuan",
      src: "/assets/avatars/packs/xuechuan/still.png",
      voice_hint: "",
      portrait_tone: "cool",
    },
    persona: {
      voice: "calm",
      tone: "encouraging",
      address_user_as: "同学",
      greetings: { morning: "早上好", afternoon: "下午好", evening: "晚上好" },
      encouragement: ["继续保持"],
    },
    voice: { tts_voice: "zh-CN-XiaoxiaoNeural", rate: "+0%", pitch: "+0Hz" },
    teaching_defaults: { style_id: "guided", pace: "normal" },
    media: null,
  } as unknown as Character;
}

const VARIANT_DUE_CARD: ReviewCard = {
  id: "card-variant-1",
  kp_id: "kp-tri-sas",
  kp_name: "全等三角形判定 SAS",
  kind: "item",
  front: "在 △DEF 中，DE = PQ，∠E = ∠Q，补充哪个条件可用 SAS 判定全等？",
  due_at: "2026-11-30T08:00:00Z",
  state: "review",
  is_variant: true,
  source_citations: [
    {
      material_id: "mat-geo-1",
      title: "八年级数学上册",
      filename: "grade8-math.pdf",
      page_no: 18,
      excerpt: "两边和它们的夹角分别相等的两个三角形全等（简写为边角边或 SAS）。",
    },
  ],
  original_mistake: {
    verdict: "incorrect",
    answer: "A",
    detail: { value: "A", gap: "把非夹角当作夹角使用" },
    original_stem: "已知 AB = DE，BC = EF，补充哪一角可由 SAS 判定全等？",
    original_item_ref: "item-orig-1",
    created_at: "2026-11-29T10:00:00Z",
  },
  item: {
    type: "choice",
    stem: "在 △DEF 中，DE = PQ，∠E = ∠Q，补充哪个条件可用 SAS 判定全等？",
    options: [
      { key: "A", text: "DF = PR（新变式选项A）" },
      { key: "B", text: "EF = QR" },
    ],
  },
};

function setupTodayEnvironment(options: { hasTodayLesson: boolean }) {
  const teacher = makeTeacher();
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
          level: "junior",
          pace: "normal",
          encouragement: "normal",
          preferred_style_id: "guided",
          interests: [],
          track_id: "junior-math",
          theme_band: "teen",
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
        return jsonRes([{ id: "c-math", name: "八年级几何", goal: "掌握全等证明", brief: null }]);
      }
      if (url.endsWith("/api/v2/courses/dashboard")) {
        return jsonRes([
          {
            course_id: "c-math",
            has_plan: true,
            due_review_count: 1,
            today_lesson: options.hasTodayLesson
              ? { id: "pi-2", title: "角平分线性质", est_minutes: 20, status: "todo", lesson_id: null }
              : null,
            today_lesson_why: [],
            remaining_days: 14,
            exam_name: "期中测验",
            exam_date: "2026-12-14",
            secured_score: 76,
            score_scale: 100,
            journey: {
              has_materials: true,
              steps: { interview: "done" },
              lessons_completed: 1,
              kps_learned: 1,
              kps_mastered: 0,
              kps_total: 4,
            },
          },
        ]);
      }
      if (url.endsWith("/api/v2/courses/c-math/review")) {
        return jsonRes({ cards: [VARIANT_DUE_CARD], warmup: false });
      }
      if (url.endsWith("/api/v2/learner/week-summary")) {
        return jsonRes({
          total_minutes: 35,
          lessons_completed: 1,
          streak_days: 2,
          days: [{ day: "2026-11-30", minutes: 35, active: true }],
        });
      }
      return Promise.resolve(new Response(JSON.stringify(null), { status: 404 }));
    }),
  );
}

describe("Cross-day review context: original mistake, textbook citations, and variant badge", () => {
  it("renders variant badge, original mistake without mis-mapping variant options, and textbook citation in ReviewCardRunner", () => {
    const qc = new QueryClient();
    const host = mount(
      <QueryClientProvider client={qc}>
        <ReviewCardRunner card={VARIANT_DUE_CARD} onAdvance={vi.fn()} />
      </QueryClientProvider>,
    );

    expect(host.querySelector('[data-testid="review-variant-badge"]')?.textContent).toContain(
      t.review.variantBadge,
    );
    expect(host.querySelector('[data-testid="review-variant-hint"]')?.textContent).toContain(
      t.review.variantHint,
    );

    const mistakeBox = host.querySelector('[data-testid="review-original-mistake"]');
    expect(mistakeBox).not.toBeNull();
    expect(mistakeBox!.textContent).toContain(t.review.previousAttempt);
    expect(mistakeBox!.textContent).toContain("A");
    // Must NOT map original answer "A" onto the NEW variant's option A text
    expect(mistakeBox!.textContent).not.toContain("新变式选项A");
    expect(mistakeBox!.textContent).toContain("把非夹角当作夹角使用");
    expect(mistakeBox!.textContent).toContain("已知 AB = DE，BC = EF");

    const citations = host.querySelector('[data-testid="review-source-citations"]');
    expect(citations).not.toBeNull();
    expect(citations!.textContent).toContain("八年级数学上册 · 第 18 页");
    expect(citations!.textContent).toContain("两边和它们的夹角分别相等");
  });

  it("handles dont_know / revealed attempts and flashcard textbook citations cleanly in ReviewCardRunner", () => {
    const qc = new QueryClient();
    const dontKnowCard: ReviewCard = {
      id: "card-dk",
      kp_id: "kp-1",
      kp_name: "勾股定理",
      kind: "item",
      front: "直角边为 3 和 4，斜边为？",
      due_at: "2026-11-30T08:00:00Z",
      is_variant: false,
      original_mistake: {
        verdict: "dont_know",
        answer: null,
        detail: {},
        created_at: "2026-11-29T09:00:00Z",
      },
      item: { type: "short", stem: "直角边为 3 和 4，斜边为？" },
    };

    const host = mount(
      <QueryClientProvider client={qc}>
        <ReviewCardRunner card={dontKnowCard} onAdvance={vi.fn()} />
      </QueryClientProvider>,
    );

    expect(host.querySelector('[data-testid="review-variant-badge"]')).toBeNull();
    expect(host.querySelector('[data-testid="review-original-mistake"]')?.textContent).toContain(
      t.review.dontKnowRecord,
    );
  });

  it("surfaces due review preview context and mistake book citations + variant badges on Review page", () => {
    const mistakeCard: MistakeCard = {
      ...VARIANT_DUE_CARD,
      kp_name: "全等三角形判定 SAS",
      original_mistake: VARIANT_DUE_CARD.original_mistake ?? null,
    };

    const client = new QueryClient({ defaultOptions: { queries: { staleTime: Infinity } } });
    client.setQueryData(settingsKey, { default_character_id: null });
    client.setQueryData(charactersKey, []);
    client.setQueryData(reviewKey("c-math", null), { cards: [VARIANT_DUE_CARD] });
    client.setQueryData(mistakesKey("c-math", "", "", false), { cards: [mistakeCard] });

    const host = mount(
      <QueryClientProvider client={client}>
        <MemoryRouter initialEntries={["/courses/c-math/review"]}>
          <Routes>
            <Route path="/courses/:courseId/review" element={<Review embedded />} />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    );

    const duePreview = host.querySelector('[data-testid="review-due-preview"]');
    expect(duePreview).not.toBeNull();
    expect(duePreview!.textContent).toContain(t.review.variantBadge);
    expect(duePreview!.textContent).toContain("把非夹角当作夹角使用");
    expect(duePreview!.textContent).toContain("八年级数学上册 · 第 18 页");

    const mistakeItem = host.querySelector('[data-testid="mistake-item"]');
    expect(mistakeItem).not.toBeNull();
    expect(mistakeItem!.querySelector('[data-testid="review-variant-badge"]')).not.toBeNull();
    expect(mistakeItem!.textContent).toContain(`${t.review.original}：A`);
    expect(mistakeItem!.textContent).toContain("已知 AB = DE，BC = EF");
    expect(mistakeItem!.querySelector('[data-testid="review-source-citations"]')?.textContent).toContain(
      "八年级数学上册 · 第 18 页",
    );
  });

  it("keeps mistakes whose question is withdrawn or lost and says what can be done with them", () => {
    const card = { kp_id: null, kp_name: null, due_at: "2026-11-30T08:00:00Z", original_mistake: null };
    const client = new QueryClient({ defaultOptions: { queries: { staleTime: Infinity } } });
    client.setQueryData(settingsKey, { default_character_id: null });
    client.setQueryData(charactersKey, []);
    client.setQueryData(reviewKey("c-law", null), { cards: [] });
    client.setQueryData(mistakesKey("c-law", "", "", false), { cards: [
      { ...card, id: "old-rule", kind: "item", front: "旧规定的题", item: { type: "short", stem: "旧规定的题" },
        question_state: "withdrawn", question_reason: "rule_outdated" },
      { ...card, id: "lost", kind: "flashcard", front: "丢了原题的题", back: "讲解还在", question_state: "lost" },
    ] satisfies MistakeCard[] });
    const host = mount(
      <QueryClientProvider client={client}>
        <MemoryRouter initialEntries={["/courses/c-law/review"]}>
          <Routes><Route path="/courses/:courseId/review" element={<Review embedded />} /></Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    );

    const [withdrawn, lost] = Array.from(host.querySelectorAll('[data-testid="mistake-item"]'));
    expect(withdrawn!.textContent).toContain(t.review.questionNotes.rule_outdated);
    expect(withdrawn!.querySelector("button")).toBeNull();
    expect(lost!.textContent).toContain(t.review.questionNotes.lost);

    act(() => lost!.querySelector("button")!.click());
    const dialog = document.querySelector('[data-testid="review-card-runner"]')!;
    act(() => dialog.querySelector("button")!.click());
    expect(dialog.textContent).toContain("讲解还在");
  });

  it("shows due review preview above the fold in TodayPage primary card after finishing lessons", async () => {
    setupTodayEnvironment({ hasTodayLesson: false });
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
    await flush(80);

    const previews = host.querySelectorAll('[data-testid="today-due-review-preview"]');
    expect(previews).toHaveLength(1);

    const primaryCard = host.querySelector('[data-testid="today-primary-card"]');
    expect(primaryCard).not.toBeNull();
    expect(primaryCard!.querySelector('[data-testid="today-due-review-preview"]')).not.toBeNull();
    expect(primaryCard!.textContent).toContain(t.review.variantBadge);
    expect(primaryCard!.textContent).toContain("把非夹角当作夹角使用");
    expect(primaryCard!.textContent).toContain("八年级数学上册 · 第 18 页");

    const startSessionLink = primaryCard!.querySelector<HTMLAnchorElement>(
      '[data-testid="today-preview-start-review"]',
    );
    expect(startSessionLink?.getAttribute("href")).toBe("/courses/c-math/review/session");
  });

  it("shows due review preview inside TodayPage due-reviews bento card when a new lesson is also scheduled", async () => {
    setupTodayEnvironment({ hasTodayLesson: true });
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
    await flush(80);

    const previews = host.querySelectorAll('[data-testid="today-due-review-preview"]');
    expect(previews).toHaveLength(1);

    const bentoCard = host.querySelector('[data-testid="today-due-reviews-card"]');
    expect(bentoCard).not.toBeNull();
    expect(bentoCard!.querySelector('[data-testid="today-due-review-preview"]')).not.toBeNull();
    expect(bentoCard!.textContent).toContain(t.review.variantBadge);
    expect(bentoCard!.textContent).toContain("八年级数学上册 · 第 18 页");
    expect(
      bentoCard!.querySelector<HTMLAnchorElement>('[data-testid="today-bento-start-review"]')?.getAttribute("href"),
    ).toBe("/courses/c-math/review/session");
  });

  it("strips HTML page comments / markdown headings from excerpts and renders inline LaTeX math in original_stem and citations", () => {
    expect(
      cleanCitationExcerpt("<!-- page: 1 --> # 二次函数平移 ## 要点 把 $y=(x-a)^2-4$ 向右平移 <!-- page: 2"),
    ).toBe("二次函数平移 要点 把 $y=(x-a)^2-4$ 向右平移");

    const mathCard: ReviewCard = {
      id: "card-math-tex",
      kp_id: "kp-quad",
      kp_name: "二次函数顶点平移",
      kind: "item",
      front: "若把 $y=(x-a)^2-4$ 的参数 $a$ 从 $-1$ 改到 $2$，顶点如何移动？",
      due_at: "2026-11-30T08:00:00Z",
      is_variant: true,
      source_citations: [
        {
          material_id: "mat-quad",
          title: "高中数学必修一",
          page_no: 1,
          excerpt: "<!-- page: 1 --> # 二次函数平移 把 $y=(x-a)^2-4$ 的参数 $a$ 从 $-1$ 改到 $2$ 时顶点向右移 3 个单位。",
        },
      ],
      original_mistake: {
        verdict: "incorrect",
        answer: "A",
        detail: { value: "A" },
        original_stem: "把 $y=(x-a)^2-4$ 的参数 $a$ 从 $-1$ 改到 $2$，新顶点坐标是？",
        created_at: "2026-11-29T10:00:00Z",
      },
      item: {
        type: "short",
        stem: "若把 $y=(x-a)^2-4$ 的参数 $a$ 从 $-1$ 改到 $2$，顶点如何移动？",
      },
    };

    const qc = new QueryClient();
    const host = mount(
      <QueryClientProvider client={qc}>
        <ReviewCardRunner card={mathCard} onAdvance={vi.fn()} />
      </QueryClientProvider>,
    );

    const excerptEl = host.querySelector('[data-testid="review-source-excerpt"]');
    expect(excerptEl).not.toBeNull();
    expect(excerptEl!.textContent).not.toContain("<!--");
    expect(excerptEl!.textContent).not.toContain("# ");
    expect(excerptEl!.textContent).not.toContain("$y=");
    expect(excerptEl!.querySelector(".katex")).not.toBeNull();

    const origStemEl = host.querySelector('[data-testid="review-original-stem"]');
    expect(origStemEl).not.toBeNull();
    expect(origStemEl!.textContent).not.toContain("$y=");
    expect(origStemEl!.querySelector(".katex")).not.toBeNull();
  });

  it("shows the solution and self-rating controls when an open-question review answer returns unjudged", async () => {
    const openCard: ReviewCard = {
      id: "card-open-explain",
      kp_id: "kp-refraction",
      kp_name: "光的折射",
      kind: "item",
      front: "为什么插在水里的铅笔看起来像折断了？",
      due_at: "2026-11-30T08:00:00Z",
      item: {
        type: "explain",
        stem: "为什么插在水里的铅笔看起来像折断了？",
      },
    };
    const calls: Array<{ url: string; body: unknown }> = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        const body = init?.body ? JSON.parse(String(init.body)) : null;
        calls.push({ url, body });
        if (url.endsWith("/api/v2/review/cards/card-open-explain/answer")) {
          return new Response(
            JSON.stringify({
              card_id: "card-open-explain",
              verdict: "unjudged",
              rating: null,
              answer: "水下射出的光在水面发生折射，人眼逆着折射光看去觉得笔尖变浅。",
              solution: "光从水中斜射入空气时折射角大于入射角。",
              due_at: "2026-11-30T08:00:00Z",
              state: "active",
              kp_id: "kp-refraction",
              kp_name: "光的折射",
              before_mastery: { probability: 0.4, status: "learning" },
              mastery: { probability: 0.4, status: "learning" },
            }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          );
        }
        if (url.endsWith("/api/v2/review/cards/card-open-explain/rate")) {
          return new Response(
            JSON.stringify({
              id: "card-open-explain",
              due_at: "2026-12-03T08:00:00Z",
              state: "active",
              kp_id: "kp-refraction",
              kp_name: "光的折射",
              before_mastery: { probability: 0.4, status: "learning" },
              mastery: { probability: 0.4, status: "learning" },
            }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          );
        }
        return new Response(JSON.stringify(null), { status: 404 });
      }),
    );

    const onAdvance = vi.fn();
    const qc = new QueryClient({ defaultOptions: { mutations: { retry: false } } });
    const host = mount(
      <QueryClientProvider client={qc}>
        <ReviewCardRunner card={openCard} onAdvance={onAdvance} />
      </QueryClientProvider>,
    );

    const input = host.querySelector("input")!;
    const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value")!.set!;
    act(() => {
      setter.call(input, "光出水面拐了弯，眼睛倒推位置变浅了");
      input.dispatchEvent(new Event("input", { bubbles: true }));
    });
    act(() => {
      host.querySelector('button[type="submit"]')!.dispatchEvent(new MouseEvent("click", { bubbles: true }));
    });
    await flush(40);

    const feedback = host.querySelector('[data-testid="review-feedback"]');
    expect(feedback).not.toBeNull();
    expect(feedback!.textContent).toContain(t.loopViz.reviewUnjudged);
    expect(feedback!.textContent).toContain("光从水中斜射入空气时折射角大于入射角。");
    expect(host.querySelector('[data-testid="review-next-btn"]')).toBeNull();

    const selfRate = host.querySelector('[data-testid="review-self-rate"]');
    expect(selfRate).not.toBeNull();
    const goodBtn = Array.from(selfRate!.querySelectorAll("button")).find(
      (btn) => btn.textContent?.trim() === t.review.ratings.good,
    );
    expect(goodBtn).toBeDefined();
    act(() => {
      goodBtn!.click();
    });
    await flush(40);

    expect(calls).toHaveLength(2);
    expect(calls[1]).toEqual({
      url: "/api/v2/review/cards/card-open-explain/rate",
      body: { rating: "good" },
    });
    expect(host.querySelector('[data-testid="review-self-rate"]')).toBeNull();
    expect(feedback!.textContent).toContain(`${t.loopViz.reviewRated} · ${t.review.ratings.good}`);

    const nextBtn = host.querySelector<HTMLButtonElement>('[data-testid="review-next-btn"]');
    expect(nextBtn).not.toBeNull();
    act(() => {
      nextBtn!.click();
    });
    expect(onAdvance).toHaveBeenCalledTimes(1);
    expect(onAdvance.mock.calls[0]![0]).toMatchObject({
      cardId: "card-open-explain",
      kind: "item",
      verdict: "rated",
      rating: "good",
    });
  });
});
