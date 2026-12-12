// @vitest-environment happy-dom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  buildBoardDeckSlides,
  findSlideIndexForPoint,
  resolveSlideBudgetPx,
  type Block,
} from "../board";
import { BoardPanel } from "../board-panel";
import { advanceClassroom, initialClassroom, restoreClassroom, type AnsweredCard } from "../lesson-state";
import type { LessonEvent } from "../timeline";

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

function makeEvent(
  seq: number,
  type: string,
  data: Record<string, unknown> = {},
  gen = 1,
): LessonEvent {
  return { lesson_id: "lesson-deck", seq, gen, type, data, t_ms: seq * 100 };
}

afterEach(() => {
  if (root) {
    act(() => root!.unmount());
    root = null;
  }
  container?.remove();
  container = null;
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("Single-screen auto-deck blackboard (BoardPanel & buildBoardDeckSlides)", () => {
  it("keeps student games across interruptions without revealing them early in a replay", () => {
    const events = [
      makeEvent(1, "board", { op: "add", id: "start", type: "text", content: "Opening" }),
      makeEvent(2, "board", { op: "add", id: "later", type: "text", content: "Unheard" }),
      makeEvent(3, "board", { op: "add", id: "game", type: "minigame", content: "{}", source: "student" }),
      makeEvent(4, "beat.cancelled", { heard_seq: 1 }),
    ];
    const ids = (through: number, live = false) =>
      restoreClassroom(events, through, live).board.map(({ id }) => id);
    expect(ids(1)).toEqual(["start"]);
    expect(ids(1, true)).toEqual(["start"]);
    expect(ids(4)).toEqual(["start", "game"]);
  });

  it("restores a student plot selection across an interrupted teacher turn", () => {
    const board = makeEvent(1, "board", { op: "add", id: "b1", type: "plot", content: "{}" });
    const teacher = makeEvent(3, "board_param", { target: "b1", name: "a", value: 5 });
    const student = makeEvent(4, "board_param", { target: "b1", name: "a", value: 2, source: "student" });
    const cancelled = makeEvent(5, "beat.cancelled", { heard_seq: 1 });
    const restored = restoreClassroom([board, teacher, student, cancelled], 5);
    expect(restored.board[0].paramValues).toEqual({ a: 2 });
    expect(restoreClassroom([board, teacher, student], 1, true).board[0].paramValues).toEqual({ a: 2 });
    expect(restoreClassroom([board, teacher, student], 1).board[0].paramValues).toBeUndefined();
  });

  it("keeps compact 6-block mixed lesson on Slide 0 at 1440x900 while partitioning dense pages at 720px & with trayOpen", () => {
    // 1. 6-block mixed board (text + 3-line steps + math + 2-row table + plot + diagram fallback) fits on 1 slide at 1440x900
    const sixBlocks: Block[] = [
      { id: "b-text", type: "text", content: "先确认已知条件。\n再检查边界取值。" },
      { id: "b-steps", type: "steps", title: "三步推导示例", content: "y = x^2 + 1\ny' = 2x\ny'(1) = 2" },
      { id: "b-math", type: "math", content: "x^2+1" },
      { id: "b-table", type: "table", content: "| x | y |\n|---|---|\n| 1 | 2 |" },
      {
        id: "b-plot",
        type: "plot",
        content: '{"fn":["a*x^2","x+1"],"x":[-2,2],"params":[{"name":"a","label":"系数 a","min":0.5,"max":2,"step":0.5,"default":1}]}',
      },
      { id: "b-diagram", type: "diagram", content: "flowchart TD\nA -->" },
    ];
    const budget900 = resolveSlideBudgetPx({ trayOpen: false, fallbackWindowHeight: 900 });
    const slides900 = buildBoardDeckSlides({
      board: sixBlocks,
      dividers: [],
      answeredCards: [],
      slideBudgetPx: budget900,
    });
    expect(slides900).toHaveLength(1);

    // 2. Dense multi-visual page partitions into >= 2 slides at 720px and finer slides when AnswerTray opens
    const denseBlocks: Block[] = [
      { id: "b1", type: "callout", title: "前提定义", content: "闭区间连续且开区间可导是中值定理成立的两个基本前提条件。" },
      { id: "b2", type: "steps", title: "导数推导", content: "f(x) = x^3 - 3x\nf'(x) = 3x^2 - 3\nf'(1) = 0\nf''(1) = 6" },
      { id: "b3", type: "math", content: "\\lim_{x \\to 0} \\frac{\\sin x}{x} = 1" },
      {
        id: "b4",
        type: "plot",
        title: "函数图像",
        content: JSON.stringify({
          fn: ["a*x^2"],
          x: [-3, 3],
          params: [{ name: "a", label: "系数 a", min: -2, max: 2, step: 0.5, default: 1 }],
        }),
      },
      { id: "b5", type: "diagram", title: "判定流程", content: "flowchart TD\nA[检验连续] --> B[检验可导]" },
      { id: "b6", type: "image", title: "教材原图", content: '{"material_id":"mat_1","page":1}' },
      { id: "b7", type: "callout", variant: "warning", title: "易错提醒", content: "切勿遗漏闭区间端点处连续性的核对。" },
    ];
    const answeredCards: AnsweredCard[] = [
      {
        id: "ans:10",
        pageIndex: 0,
        afterBlockCount: 3,
        stem: "函数在一点处可导能否推出连续？",
        verdict: "correct",
        studentAnswer: "A",
      },
    ];

    const budgetClosed = resolveSlideBudgetPx({ trayOpen: false, fallbackWindowHeight: 720 });
    const slidesClosed = buildBoardDeckSlides({
      board: denseBlocks,
      dividers: [],
      answeredCards,
      trayOpen: false,
      slideBudgetPx: budgetClosed,
    });
    expect(slidesClosed.length).toBeGreaterThanOrEqual(2);
    const seenBlockIds = slidesClosed.flatMap((slide) =>
      slide.items.filter((item) => item.kind === "block").map((item) => item.sourceBlock.id),
    );
    expect(seenBlockIds).toEqual(["b1", "b2", "b3", "b4", "b5", "b6", "b7"]);
    expect(
      slidesClosed.some((slide) => slide.items.some((item) => item.kind === "answered")),
    ).toBe(true);

    const budgetTrayOpen = resolveSlideBudgetPx({ trayOpen: true, fallbackWindowHeight: 720 });
    expect(budgetTrayOpen).toBeLessThan(budgetClosed);
    const slidesTrayOpen = buildBoardDeckSlides({
      board: denseBlocks,
      dividers: [],
      answeredCards: [],
      trayOpen: true,
      slideBudgetPx: budgetTrayOpen,
    });
    expect(slidesTrayOpen.length).toBeGreaterThan(slidesClosed.length);
  });

  it("auto-advances to the latest slide as blocks stream in, auto-switches to activePoint on earlier slides, and resumes latest on new blocks", () => {
    vi.stubGlobal("innerHeight", 660);

    let state = initialClassroom;
    let seq = 0;
    const push = (type: string, data: Record<string, unknown>) => {
      seq += 1;
      state = advanceClassroom(state, makeEvent(seq, type, data));
    };

    push("board", { op: "add", id: "b1", type: "steps", title: "第一组公式", content: "a_1 = 1\na_2 = 2\na_3 = 3\na_4 = 4" });
    push("board", { op: "add", id: "b2", type: "callout", title: "关键性质", content: "单调有界数列必有极限。" });
    push("board", { op: "add", id: "b3", type: "plot", title: "收敛趋势", content: '{"fn":["1/x"],"x":[1,10]}' });
    push("board", { op: "add", id: "b4", type: "diagram", title: "收敛结构", content: "flowchart LR\nA[有界] --> B[收敛]" });
    push("board", { op: "add", id: "b5", type: "steps", title: "第二组推导", content: "S_n = 1 - 1/(n+1)\n\\lim S_n = 1\n|S_n - 1| < \\varepsilon" });
    push("board", { op: "add", id: "b6", type: "callout", title: "小结结论", content: "先定界再证单调。" });

    const renderState = () => (
      <BoardPanel
        title="数列极限课堂"
        stage={state.stage}
        board={[...state.board]}
        pages={state.boardPages}
        dividers={[...state.dividers]}
        answeredCards={[...state.answeredCards]}
        activeBlockId={state.activeBlockId}
        activePoint={state.activePoint}
        latestMarkSeq={state.latestMarkSeq}
        ready
        reducedMotion
        trayKey="closed"
        onLocate={() => {}}
      />
    );

    const host = mount(renderState());
    const boardEl = host.querySelector<HTMLElement>('[data-testid="lesson-board"]')!;
    const slideCount = Number(boardEl.getAttribute("data-slide-count"));
    expect(slideCount).toBeGreaterThanOrEqual(2);

    // 1. Live stream lands on the latest virtual slide automatically
    expect(Number(boardEl.getAttribute("data-slide-index"))).toBe(slideCount - 1);
    expect(host.querySelector('[data-block-id="b6"]')).not.toBeNull();
    expect(host.querySelector('[data-block-id="b1"]')).toBeNull();
    expect(host.querySelector('[data-testid="board-pagination"]')).not.toBeNull();

    // 2. Teacher points back to line 2 of b1 on Slide 0 -> automatically switches to Slide 0!
    push("point", { target: "b1.2" });
    act(() => {
      root!.render(renderState());
    });
    expect(Number(boardEl.getAttribute("data-slide-index"))).toBe(0);
    const pointedLine = host.querySelector('[data-board-line="b1.2"]');
    expect(pointedLine).not.toBeNull();
    expect(pointedLine?.getAttribute("data-pointed")).toBe("true");
    expect(host.querySelector('[data-testid="back-to-latest"]')).not.toBeNull();

    const latestButton = host.querySelector<HTMLButtonElement>('[data-testid="back-to-latest"]')!;
    act(() => latestButton.click());
    expect(Number(boardEl.getAttribute("data-slide-index"))).toBe(slideCount - 1);
    push("point", { target: "b1.2" });
    act(() => { root!.render(renderState()); });
    expect(Number(boardEl.getAttribute("data-slide-index"))).toBe(0);

    // 3. Teacher writes a brand new block b7 -> automatically advances back to the latest slide!
    push("board", { op: "add", id: "b7", type: "text", content: "补充一道同型辨析。" });
    act(() => {
      root!.render(renderState());
    });
    const nextCount = Number(boardEl.getAttribute("data-slide-count"));
    expect(Number(boardEl.getAttribute("data-slide-index"))).toBe(nextCount - 1);
    expect(host.querySelector('[data-block-id="b7"]')).not.toBeNull();
  });

  it("keeps the newly selected exercise when collapsing a slide deck resets its scroll position", () => {
    vi.stubGlobal("innerHeight", 620);
    const blocks: Block[] = Array.from({ length: 5 }, (_, i) => ({
      id: `b${i}`, type: "image", content: JSON.stringify({ material_id: "mat", page: i + 1 }),
    }));
    const host = mount(
      <BoardPanel title="Replay" stage="teaching" board={blocks} dividers={[]} answeredCards={[]}
        ready={false} reducedMotion trayKey="closed" deckStage={<section />} activeBlockId="b4" onLocate={() => {}} />,
    );
    const board = host.querySelector<HTMLElement>('[data-testid="lesson-board"]')!;
    const last = Number(board.dataset.slideCount) - 1;
    expect(last).toBeGreaterThan(0);
    expect(Number(board.dataset.slideIndex)).toBe(last);
    act(() => { board.dispatchEvent(new Event("scroll")); });
    expect(Number(board.dataset.slideIndex)).toBe(last);
  });

  it("supports prev/next buttons, scroll-to-top rewind, back-to-latest, and ArrowLeft/ArrowRight/PageUp/PageDown shortcuts while ignoring form inputs", () => {
    vi.stubGlobal("innerHeight", 620);

    const blocks: Block[] = [
      { id: "s1", type: "steps", title: "步骤一", content: "u = x^2\ndu = 2x dx\n\\int 2x e^{x^2} dx = e^{x^2} + C" },
      { id: "s2", type: "diagram", title: "换元结构", content: "flowchart LR\nX[原积分] --> U[换元 u]" },
      { id: "s3", type: "plot", title: "原函数图像", content: '{"fn":["exp(x)"],"x":[-2,2]}' },
      { id: "s4", type: "image", title: "示意页", content: '{"material_id":"mat_2","page":1}' },
      { id: "s5", type: "callout", title: "凑微分核心", content: "观察被积函数中是否出现内层函数的导数因子。" },
    ];

    const host = mount(
      <div>
        <input data-testid="composer-input" type="text" />
        <BoardPanel
          title="换元积分法"
          stage="teaching"
          board={blocks}
          dividers={[]}
          answeredCards={[]}
          ready
          reducedMotion
          trayKey="closed"
          onLocate={() => {}}
        />
      </div>,
    );

    const boardEl = host.querySelector<HTMLElement>('[data-testid="lesson-board"]')!;
    const totalSlides = Number(boardEl.getAttribute("data-slide-count"));
    expect(totalSlides).toBeGreaterThanOrEqual(2);
    expect(Number(boardEl.getAttribute("data-slide-index"))).toBe(totalSlides - 1);

    // ArrowLeft inside text input must NOT flip slides
    const input = host.querySelector<HTMLInputElement>('[data-testid="composer-input"]')!;
    act(() => {
      input.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowLeft", bubbles: true }));
    });
    expect(Number(boardEl.getAttribute("data-slide-index"))).toBe(totalSlides - 1);

    // ArrowLeft on window/board flips one slide back and exposes back-to-latest
    act(() => {
      window.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowLeft", bubbles: true }));
    });
    expect(Number(boardEl.getAttribute("data-slide-index"))).toBe(totalSlides - 2);
    expect(host.querySelector('[data-testid="back-to-latest"]')).not.toBeNull();

    // PageUp flips all the way to Slide 0
    act(() => {
      window.dispatchEvent(new KeyboardEvent("keydown", { key: "PageUp", bubbles: true }));
      window.dispatchEvent(new KeyboardEvent("keydown", { key: "PageUp", bubbles: true }));
    });
    expect(Number(boardEl.getAttribute("data-slide-index"))).toBe(0);
    expect(host.querySelector<HTMLButtonElement>('button[aria-label="上一页"]')?.disabled).toBe(true);

    // ArrowRight advances one slide forward
    act(() => {
      window.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowRight", bubbles: true }));
    });
    expect(Number(boardEl.getAttribute("data-slide-index"))).toBe(1);

    // Clicking back-to-latest returns immediately to latest slide and hides button
    if (Number(boardEl.getAttribute("data-slide-index")) < totalSlides - 1) {
      act(() => {
        host.querySelector<HTMLButtonElement>('[data-testid="back-to-latest"]')!.click();
      });
    }
    expect(Number(boardEl.getAttribute("data-slide-index"))).toBe(totalSlides - 1);
    expect(host.querySelector('[data-testid="back-to-latest"]')).toBeNull();

    // Explicit scroll-to-top event on non-overflowing latest slide rewinds to Slide 0 and shows back-to-latest (I7)
    act(() => {
      boardEl.scrollTop = 0;
      boardEl.dispatchEvent(new Event("scroll"));
    });
    expect(Number(boardEl.getAttribute("data-slide-index"))).toBe(0);
    const backBtn = host.querySelector<HTMLButtonElement>('[data-testid="back-to-latest"]');
    expect(backBtn).not.toBeNull();
    act(() => {
      backBtn!.click();
    });
    expect(Number(boardEl.getAttribute("data-slide-index"))).toBe(totalSlides - 1);
    expect(host.querySelector('[data-testid="back-to-latest"]')).toBeNull();
  });

  it("splits an oversized multi-line steps derivation across continuation slides while preserving 1-based [data-board-line] and locate()", () => {
    const sixteenLines = Array.from({ length: 16 }, (_, idx) => `x_{${idx + 1}} = x_{${idx}} + ${idx + 1}`).join("\n");
    const longSteps: Block = {
      id: "long-deriv",
      type: "steps",
      title: "递推展开",
      content: sixteenLines,
      point: 99,
      pointLine: 14,
    };

    const slides = buildBoardDeckSlides({
      board: [longSteps],
      dividers: [],
      answeredCards: [],
      slideBudgetPx: 180,
    });
    expect(slides.length).toBeGreaterThanOrEqual(3);
    expect(findSlideIndexForPoint(slides, { blockId: "long-deriv", line: 2, seq: 1 })).toBe(0);
    const line14Slide = findSlideIndexForPoint(slides, { blockId: "long-deriv", line: 14, seq: 2 });
    expect(line14Slide).toBeGreaterThan(0);

    const located: string[] = [];
    const savedBlocks: Block[] = [];
    vi.stubGlobal("innerHeight", 585);
    const host = mount(
      <BoardPanel
        title="递推专项"
        stage="teaching"
        board={[longSteps]}
        dividers={[]}
        answeredCards={[]}
        activeBlockId="long-deriv"
        activePoint={{ blockId: "long-deriv", line: 14, seq: 2 }}
        trayOpen
        ready
        reducedMotion
        trayKey="open:1"
        onLocate={(target) => located.push(target)}
        onSaveToNote={(blk) => savedBlocks.push(blk)}
      />,
    );

    const line14 = host.querySelector('[data-board-line="long-deriv.14"]');
    expect(line14).not.toBeNull();
    expect(line14?.getAttribute("data-pointed")).toBe("true");
    expect(host.querySelector('[data-board-line="long-deriv.1"]')).toBeNull();

    const locateBtn = host.querySelector<HTMLButtonElement>('[data-testid="locate-long-deriv-14"]');
    expect(locateBtn).not.toBeNull();
    act(() => {
      locateBtn!.click();
    });
    expect(located).toEqual(["long-deriv.14"]);

    const saveBtn = host.querySelector<HTMLButtonElement>('[data-testid="save-note-block-long-deriv"]');
    expect(saveBtn).not.toBeNull();
    act(() => {
      saveBtn!.click();
    });
    expect(savedBlocks).toHaveLength(1);
    expect(savedBlocks[0]?.content.split("\n")).toHaveLength(16);
  });

  it("re-partitions dynamically when ResizeObserver reports taller rendered block heights and supports lightbox zoom", () => {
    let observerCallback: ResizeObserverCallback | null = null;
    class ControlledResizeObserver {
      constructor(cb: ResizeObserverCallback) {
        observerCallback = cb;
      }
      observe() {}
      unobserve() {}
      disconnect() {}
    }
    vi.stubGlobal("ResizeObserver", ControlledResizeObserver);

    const blocks: Block[] = [
      { id: "m1", type: "text", content: "第一段简短引导" },
      { id: "m2", type: "plot", title: "可放大图像", content: '{"fn":["x^2"],"x":[-2,2]}' },
    ];

    const host = mount(
      <BoardPanel
        title="测量自适应"
        stage="teaching"
        board={blocks}
        dividers={[]}
        answeredCards={[]}
        ready
        reducedMotion
        trayKey="closed"
        onLocate={() => {}}
      />,
    );

    const boardEl = host.querySelector<HTMLElement>('[data-testid="lesson-board"]')!;
    const headerEl = host.querySelector<HTMLElement>('[data-testid="board-cover"]')!;
    expect(Number(boardEl.getAttribute("data-slide-count"))).toBe(1);

    const itemNodes = Array.from(host.querySelectorAll<HTMLElement>("[data-deck-measure-key]"));
    expect(itemNodes).toHaveLength(2);
    expect(observerCallback).not.toBeNull();

    act(() => {
      const entries = [
        { target: boardEl, contentRect: { height: 280, width: 640 } },
        { target: headerEl, contentRect: { height: 30, width: 640 } },
        { target: itemNodes[0]!, contentRect: { height: 120, width: 640 } },
        { target: itemNodes[1]!, contentRect: { height: 190, width: 640 } },
      ] as unknown as ResizeObserverEntry[];
      observerCallback!(entries, {} as ResizeObserver);
    });

    expect(Number(boardEl.getAttribute("data-slide-count"))).toBe(2);
    expect(Number(boardEl.getAttribute("data-slide-index"))).toBe(1);
    expect(host.querySelector('[data-block-id="m2"]')).not.toBeNull();
    expect(host.querySelector('[data-block-id="m1"]')).toBeNull();

    const zoomBtn = host.querySelector<HTMLButtonElement>('[data-testid="zoom-block-m2"]');
    expect(zoomBtn).not.toBeNull();
    act(() => {
      zoomBtn!.click();
    });
    expect(document.body.querySelector('[data-testid="board-lightbox"]')).not.toBeNull();
  });
});
