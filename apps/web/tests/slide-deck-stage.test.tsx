// @vitest-environment happy-dom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";
import { SlideBlock } from "../../../packages/board/slide";
import { parseSlideSpec } from "../../../packages/board/validation";
import { advanceClassroom, initialClassroom } from "../src/features/classroom/lesson-state";
import { SlideDeckStage, type ClassroomDeckSurfaceMode } from "../src/features/classroom/slide-deck-stage";
import type { SlideDeckDetail } from "../src/features/decks/api";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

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
  container?.remove();
  container = null;
  vi.restoreAllMocks();
});

const LABELS = {
  locate: "这行没懂",
  renderError: "这张图没画出来",
  viewSource: "查看原始内容",
  imageAlt: "课程资料原页",
  slideBadge: "课件",
  slideTakeaway: "核心结论",
  slidePitfall: "易错提醒",
  slidePreviewImage: "原页画面",
  slideCardView: "要点卡片",
};

describe("packages/board SlideBlock & validation", () => {
  it("parses valid SlideBlockSpec and safely falls back on invalid JSON", () => {
    expect(parseSlideSpec("not-json")).toBeNull();
    expect(parseSlideSpec(JSON.stringify({ slide_no: 0, title: "Bad" }))).toBeNull();

    const badHtml = renderToStaticMarkup(
      <SlideBlock
        block={{ id: "slide_main", type: "slide", content: "<script>alert(1)</script>" }}
        labels={LABELS}
      />,
    );
    expect(badHtml).toContain(LABELS.renderError);
    expect(badHtml).not.toContain("<script>");
  });

  it("renders hierarchical bullets, pointer spotlight, callouts, locate callback, and image preview toggle", async () => {
    const located: string[] = [];
    const spec = {
      deck_id: "dk_1",
      deck_title: "线性代数精讲",
      slide_no: 2,
      total_slides: 4,
      title: "特征值与特征向量",
      subtitle: "几何直观与代数判据",
      layout_kind: "visual" as const,
      bullets: [
        { text: "非零向量 $v$ 满足 $Av = \\lambda v$", level: 0 },
        { text: "特征方程 $\\det(A - \\lambda I) = 0$", level: 1 },
      ],
      tables: [],
      takeaways: ["特征向量方向在变换下保持共线"],
      misconceptions: ["零向量不能作为特征向量"],
      material_id: "mat_123",
      page_no: 2,
      has_image: true,
      active_bullet: 2,
      spotlight_bbox: [0.1, 0.2, 0.7, 0.6] as const,
    };

    const host = mount(
      <SlideBlock
        block={{
          id: "slide_main",
          type: "slide",
          title: spec.title,
          content: JSON.stringify(spec),
          pointLine: 2,
        }}
        locate={(target) => located.push(target)}
        labels={LABELS}
      />,
    );

    const card = host.querySelector('[data-testid="slide-block-slide_main"]')!;
    expect(card.getAttribute("data-block-id")).toBe("slide_main");
    expect(card.getAttribute("data-slide-no")).toBe("2");
    expect(host.textContent).toContain("特征值与特征向量");
    expect(host.textContent).toContain("特征向量方向在变换下保持共线");
    expect(host.textContent).toContain("零向量不能作为特征向量");

    const line2 = host.querySelector('[data-board-line="slide_main.2"]')!;
    expect(line2.getAttribute("data-pointed")).toBe("true");

    await act(async () => {
      host.querySelector<HTMLButtonElement>('[data-testid="locate-slide_main-2"]')!.click();
    });
    expect(located).toEqual(["slide_main.2"]);

    // Switch to original slide image preview and check spotlight bbox
    const buttons = Array.from(host.querySelectorAll<HTMLButtonElement>("button"));
    const previewBtn = buttons.find((b) => b.textContent === LABELS.slidePreviewImage)!;
    await act(async () => {
      previewBtn.click();
    });
    expect(host.querySelector('[data-testid="slide-spotlight-bbox"]')).not.toBeNull();
  });
});

describe("ClassroomState slide_step & SlideDeckStage synchronization", () => {
  it("updates deckId, slideNo, activePoint, and board_guiding pose on board + slide_step events", () => {
    const spec1 = JSON.stringify({
      deck_id: "dk_live",
      slide_no: 1,
      total_slides: 3,
      title: "Cover",
      bullets: [{ text: "Intro", level: 0 }],
    });
    const afterBoard = advanceClassroom(initialClassroom, {
      lesson_id: "ls_1",
      seq: 1,
      gen: 1,
      t_ms: 0,
      type: "board",
      data: { op: "add", id: "slide_main", type: "slide", title: "Cover", content: spec1 },
    });
    expect(afterBoard.deckId).toBe("dk_live");
    expect(afterBoard.slideNo).toBe(1);

    const afterStep = advanceClassroom(afterBoard, {
      lesson_id: "ls_1",
      seq: 2,
      gen: 1,
      t_ms: 10,
      type: "slide_step",
      data: { slide: 2, bullet: 1, target: "slide_main" },
    });
    expect(afterStep.slideNo).toBe(2);
    expect(afterStep.activePoint).toEqual({ blockId: "slide_main", line: 1, seq: 2 });
    expect(afterStep.avatar.pose).toBe("board_guiding");
    expect(afterStep.avatar.instantAction).toBe("board_point");
  });

  it("supports teacher-synced slide follow, student free browsing, explain-this-slide, and surface modes", async () => {
    const deck: SlideDeckDetail = {
      id: "dk_stage",
      course_id: "sp_1",
      material_id: "mat_1",
      origin: "uploaded",
      title: "概率论精讲课件",
      status: "ready",
      slide_count: 2,
      kp_ids: ["kp_1"],
      summary: { overview: "条件概率与全概率公式" },
      created_at: "2026-01-01T00:00:00Z",
      updated_at: "2026-01-01T00:00:00Z",
      slides: [
        {
          slide_no: 1,
          title: "条件概率定义",
          layout_kind: "bullet",
          slide_spec: {},
          slide_block_spec: {
            deck_id: "dk_stage",
            deck_title: "概率论精讲课件",
            slide_no: 1,
            total_slides: 2,
            title: "条件概率定义",
            layout_kind: "bullet",
            bullets: [
              { text: "样本空间缩减到已知事件 B", level: 0 },
              { text: "公式 P(A|B) = P(AB) / P(B)", level: 0, bbox: [0.1, 0.4, 0.5, 0.6] },
            ],
            tables: [],
            takeaways: ["分母要求 P(B) > 0"],
            misconceptions: [],
            image_url: "/api/v2/sample-lesson/slides/1",
            has_image: true,
          },
          speaker_notes: "",
          ai_script: { narration_points: ["先从缩减样本空间理解"] },
          kp_ids: ["kp_1"],
          check_item_ids: [],
          source_ref: {},
        },
        {
          slide_no: 2,
          title: "全概率公式",
          layout_kind: "bullet",
          slide_spec: {},
          slide_block_spec: {
            deck_id: "dk_stage",
            deck_title: "概率论精讲课件",
            slide_no: 2,
            total_slides: 2,
            title: "全概率公式",
            layout_kind: "bullet",
            bullets: [{ text: "完备事件组划分样本空间", level: 0 }],
            tables: [],
            takeaways: ["按原因拆解结果概率"],
            misconceptions: ["划分必须两两互斥且并集为全集"],
            has_image: false,
          },
          speaker_notes: "",
          ai_script: { narration_points: ["先画树状图再求和"] },
          kp_ids: ["kp_1"],
          check_item_ids: [],
          source_ref: {},
        },
      ],
    };

    let browsed: number | null = null;
    let surfaceMode: ClassroomDeckSurfaceMode = "deck";
    const explained: number[] = [];
    const asked: number[] = [];
    const worldLaunches: Array<{ slide_no: number; title: string }> = [];

    const renderStage = () =>
      act(() => {
        root!.render(
          <SlideDeckStage
            deck={deck}
            teacherSlideNo={1}
            browsedSlideNo={browsed}
            surfaceMode={surfaceMode}
            activePoint={{ blockId: "slide_main", line: 2, seq: 5 }}
            ready
            onChangeBrowsedSlide={(next) => {
              browsed = next;
              renderStage();
            }}
            onChangeSurfaceMode={(next) => {
              surfaceMode = next;
              renderStage();
            }}
            onExplainSlide={(no) => explained.push(no)}
            onAskOnSlide={(s) => asked.push(s.slide_no)}
            onLocateBullet={() => undefined}
            onLaunchSlidePlayableWorld={(s) =>
              worldLaunches.push({ slide_no: s.slide_no, title: s.title })
            }
          />,
        );
      });

    container = document.createElement("div");
    document.body.appendChild(container);
    root = createRoot(container);
    renderStage();

    // Initially follows teacher on Slide 1 with bullet #2 pointed
    const stageEl = container.querySelector('[data-testid="classroom-slide-deck-stage"]')!;
    expect(stageEl.getAttribute("data-following-teacher")).toBe("true");
    expect(stageEl.getAttribute("data-active-slide")).toBe("1");
    expect(
      container.querySelector('[data-board-line="slide_main.2"]')?.getAttribute("data-pointed"),
    ).toBe("true");

    const original = [...container.querySelectorAll<HTMLButtonElement>("button")].find(
      (button) => button.textContent === LABELS.slidePreviewImage,
    )!;
    await act(async () => original.click());
    const spotlight = container.querySelector<HTMLElement>('[data-testid="slide-spotlight-bbox"]');
    expect(spotlight?.style.left).toBe("10%");
    expect(spotlight?.style.top).toBe("40%");

    function swipe(node: Element, from: { x: number; y: number }, to: { x: number; y: number }) {
      const start = new Event("touchstart", { bubbles: true });
      Object.defineProperty(start, "touches", { value: [{ clientX: from.x, clientY: from.y }] });
      const end = new Event("touchend", { bubbles: true });
      Object.defineProperty(end, "changedTouches", { value: [{ clientX: to.x, clientY: to.y }] });
      node.dispatchEvent(start);
      node.dispatchEvent(end);
    }

    const slideCard = container.querySelector('[data-testid="slide-block-slide_main"]')!;
    const filmstrip = container.querySelector('[data-testid="slide-thumbnail-strip"]')!;
    await act(async () => {
      swipe(filmstrip, { x: 175, y: 120 }, { x: 65, y: 122 });
      swipe(slideCard, { x: 175, y: 250 }, { x: 110, y: 110 });
    });
    expect(stageEl.getAttribute("data-active-slide")).toBe("1");

    await act(async () => {
      swipe(slideCard, { x: 175, y: 120 }, { x: 65, y: 122 });
    });
    expect(stageEl.getAttribute("data-active-slide")).toBe("2");

    await act(async () => {
      container!.querySelector<HTMLButtonElement>('[data-testid="slide-prev-btn"]')!.click();
    });
    expect(stageEl.getAttribute("data-active-slide")).toBe("1");

    // Student clicks Thumbnail #2 -> enters free browse on Slide 2
    await act(async () => {
      container!.querySelector<HTMLButtonElement>('[data-testid="slide-thumb-2"]')!.click();
    });
    expect(stageEl.getAttribute("data-following-teacher")).toBe("false");
    expect(stageEl.getAttribute("data-active-slide")).toBe("2");
    expect(container.querySelector('[data-testid="sync-back-teacher-slide-btn"]')).not.toBeNull();

    // Student clicks "Ask on slide", "Playable world on slide" & "Explain this slide" on Slide 2
    await act(async () => {
      container!.querySelector<HTMLButtonElement>('[data-testid="ask-on-slide-btn"]')!.click();
    });
    expect(asked).toEqual([2]);

    await act(async () => {
      container!.querySelector<HTMLButtonElement>('[data-testid="slide-playable-world-btn"]')!.click();
    });
    expect(worldLaunches).toEqual([{ slide_no: 2, title: "全概率公式" }]);

    await act(async () => {
      container!.querySelector<HTMLButtonElement>('[data-testid="explain-this-slide-btn"]')!.click();
    });
    expect(explained).toEqual([2]);
    // Explaining syncs browsedSlideNo back to null
    expect(stageEl.getAttribute("data-following-teacher")).toBe("true");

    // Switch surface mode to "board" -> hides slide card while keeping mode switcher
    await act(async () => {
      container!.querySelector<HTMLButtonElement>('[data-testid="slide-surface-board"]')!.click();
    });
    expect(surfaceMode).toBe("board");
    expect(container.querySelector('[data-testid="slide-block-slide_main"]')).toBeNull();
  });
});
