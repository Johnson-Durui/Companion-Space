// @vitest-environment happy-dom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  BoardBlock,
  LessonText,
  boardLines,
  boardMarkdown,
  boardPlotSize,
  parsePlotSpec,
  plotYDomain,
} from "@companion-space/board";
import { buildBoardDeckSlides, resolveActiveSlideIndex, type Block } from "../src/features/classroom/board";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let root: Root | null = null;
let host: HTMLDivElement | null = null;

function mount(node: React.ReactNode): HTMLDivElement {
  host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  act(() => root!.render(node));
  return host;
}

afterEach(() => {
  if (root) act(() => root!.unmount());
  root = null;
  host?.remove();
  host = null;
  vi.unstubAllGlobals();
});

const markup = (block: Partial<Block>) =>
  renderToStaticMarkup(<BoardBlock block={{ id: "b", type: "text", content: "", ...block }} />);

describe("formulas on the board", () => {
  const aligned = "\\begin{aligned}\nx^2 - 4 &= 0 \\\\\nx &= \\pm 2\n\\end{aligned}\nx = 2";

  it("draws a formula that is written over several lines as one", () => {
    const html = markup({ type: "math", content: aligned });
    expect(html).not.toContain("没画出来");
    expect(html.match(/data-board-line/g)).toHaveLength(2);
    // The tutor counts source lines, so the line after the formula is number 5.
    expect(html).toContain('data-board-line="b.5"');
  });

  it("points at a formula when the tutor names any of its lines", () => {
    const html = markup({ type: "math", content: aligned, point: 1, pointLine: 3 });
    expect(html).toContain('data-board-line="b.1" data-pointed="true"');
  });

  it("reads words with formulas in them, in steps and in text", () => {
    for (const type of ["steps", "math"]) {
      const html = markup({ type, content: "两边同时加 4：$x^2 = 4$，再开方" });
      expect(html).toContain("两边同时加 4：");
      expect(html).toContain("katex");
      expect(html).not.toContain("没画出来");
    }
    const html = markup({ content: "先看这一行\n$$\nE = mc^2\n$$\n再看这一行" });
    expect(html).not.toContain("$$");
    expect(html).toContain("katex-display");
  });

  it("knows formulas in backslash brackets", () => {
    const html = renderToStaticMarkup(<LessonText source={"斜率是 \\(k = 2\\)。"} />);
    expect(html).toContain("katex");
    expect(html).not.toContain("\\(");
  });

  it("shows the words of a formula it cannot set, not a drawing that failed", () => {
    const html = markup({ type: "math", content: "\\frac{1}{" });
    expect(html).toContain("\\frac{1}{");
    expect(html).not.toContain("没画出来");
  });

  it("sets list items in instead of showing them as code", () => {
    const html = markup({ content: "- 光从水里出来\n    - 折向水面\n1. 眼睛只知道直线" });
    expect(html).not.toContain("<pre>");
    expect(html).toContain("折向水面");
  });

  it("does not let an unclosed delimiter swallow the lines after it", () => {
    expect(boardLines("a\n$$\nb\nc").map((line) => line.text)).toEqual(["a", "$$", "b", "c"]);
    expect(boardLines("a\n\n$$\nb\n$$\nc").map((line) => [line.number, line.last])).toEqual([[1, 1], [2, 4], [5, 5]]);
  });

  it("copies such lines as Markdown that others can read", () => {
    const text = boardMarkdown([{ id: "b", type: "steps", content: `移项：$x = 3$\n${aligned}` }]);
    expect(text).toContain("移项：$x = 3$");
    expect(text).not.toContain("$$\n移项");
    expect(text.match(/\\begin\{aligned\}[\s\S]*\\end\{aligned\}/)).not.toBeNull();
  });
});

describe("pictures in lesson text", () => {
  it("never loads an address that a model wrote", () => {
    const html = renderToStaticMarkup(
      <LessonText source={"![图](https://example.com/x.png) ![页](/api/v2/materials/m/pages/1/image) ![坏](//example.com/y.png)"} />,
    );
    expect(html).not.toContain("example.com");
    expect(html).toContain("图");
    expect(html).toContain('src="/api/v2/materials/m/pages/1/image"');
  });
});

describe("graphs on the board", () => {
  const domain = async (spec: object) => plotYDomain((await parsePlotSpec(JSON.stringify(spec)))!);

  it("shows the whole curve, not a strip around zero", async () => {
    const [low, high] = await domain({ fn: ["x^2"], x: [-3, 3] });
    expect(low).toBeLessThanOrEqual(0);
    expect(low).toBeGreaterThan(-2);
    expect(high).toBeGreaterThan(9);
    expect(high).toBeLessThan(11);
  });

  it("is not flattened by a pole", async () => {
    const [low, high] = await domain({ fn: ["1/x"], x: [-4, 4] });
    expect(high).toBeLessThan(20);
    expect(low).toBeGreaterThan(-20);
    expect(high).toBeGreaterThan(1);
  });

  it("leaves room for what the sliders do and keeps marked points in view", async () => {
    const [low, high] = await domain({
      fn: ["a*x"], x: [0, 4], points: [[1, 12]],
      params: [{ name: "a", label: "斜率", min: -1, max: 2, step: 0.5, default: 1 }],
    });
    expect(low).toBeLessThanOrEqual(-4);
    expect(high).toBeGreaterThanOrEqual(12);
  });

  it("is tall enough to read on a laptop and on a phone, and never taller than its page", () => {
    expect(boardPlotSize(820).height).toBeGreaterThanOrEqual(220);
    expect(boardPlotSize(325).height).toBeGreaterThanOrEqual(190);
    expect(boardPlotSize(820, 180).height).toBe(180);
  });
});

describe("pages of the board on a small screen", () => {
  const block = (id: string): Block => ({ id, type: "text", content: `第 ${id} 段` });
  const board = ["a", "b", "c", "d"].map(block);
  const heights = (slides: ReturnType<typeof buildBoardDeckSlides>, sizes: Record<string, number>) =>
    Object.fromEntries(slides.flatMap((slide) => slide.items).flatMap((item) =>
      item.kind === "block" && sizes[item.sourceBlock.id] ? [[item.measureKey, sizes[item.sourceBlock.id]!]] : []));
  const build = (measuredHeights: Record<string, number>, pageStarts?: ReadonlySet<string>) =>
    buildBoardDeckSlides({
      board, dividers: [], answeredCards: [], slideBudgetPx: 300, containerWidth: 340, measuredHeights, pageStarts,
    });
  const ids = (slides: ReturnType<typeof buildBoardDeckSlides>) =>
    slides.map((slide) => slide.items.map((item) => (item.kind === "block" ? item.sourceBlock.id : item.kind)).join(""));

  it("keeps the beginning of a page the student has seen when heights become known", () => {
    const first = build({});
    const tall = build(heights(first, { a: 200, b: 200, c: 90, d: 90 }));
    expect(ids(tall)).toEqual(["a", "bc", "d"]);
    const known = heights(first, { a: 60, b: 200, c: 60, d: 90 });
    expect(ids(build(known))).toEqual(["ab", "cd"]);
    expect(ids(build(known, new Set(["blk:b"])))).toEqual(["a", "bc", "d"]);
  });

  it("stays with the passage the student went back to, not with its page number", () => {
    const first = build({});
    const before = build(heights(first, { a: 200, b: 200, c: 200, d: 200 }));
    expect(ids(before)).toEqual(["a", "b", "c", "d"]);
    const pin = { pinnedSlideIndex: 2, pinnedItemKey: "blk:c", pinnedAtPointSeq: -1 };
    expect(resolveActiveSlideIndex({ slides: before, pin, maxMutationSeq: 9 })).toBe(2);
    const after = build(heights(first, { a: 100, b: 100, c: 200, d: 200 }));
    expect(ids(after)).toEqual(["ab", "c", "d"]);
    expect(resolveActiveSlideIndex({ slides: after, pin, maxMutationSeq: 9 })).toBe(1);
  });
});

describe("copying from the board", () => {
  it("claims success only when the text is on the clipboard", async () => {
    vi.stubGlobal("navigator", { ...navigator, clipboard: undefined });
    const commands: string[] = [];
    let works = false;
    document.execCommand = ((command: string) => {
      commands.push(command);
      return works;
    }) as typeof document.execCommand;
    const page = mount(<BoardBlock block={{ id: "b", type: "text", content: "第一行" }} showTools />);
    const button = page.querySelector<HTMLButtonElement>('[data-testid="block-tools-b"] button')!;
    await act(async () => button.click());
    expect(commands).toEqual(["copy"]);
    expect(button.textContent).not.toBe("已复制");
    works = true;
    await act(async () => button.click());
    expect(button.textContent).toBe("已复制");
  });
});
