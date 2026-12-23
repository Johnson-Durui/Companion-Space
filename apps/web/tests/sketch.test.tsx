// @vitest-environment happy-dom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { expect, it, vi } from "vitest";
import { BoardBlock, boardMarkdown, drawSketch, parseSketch, sketchNotes, type Block } from "../../../packages/board";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const pencil = {
  alt: "笔尖的光在水面拐弯",
  steps: [
    { note: "水面和铅笔", draw: [
      { rect: [4, 28, 92, 30], fill: "blue", color: "none" },
      { line: [[4, 28], [96, 28]], color: "blue", label: "水面" },
      { line: [[40, 6], [70, 52]], label: "铅笔" },
      { dot: [70, 52], label: "笔尖 A" },
    ] },
    { note: "光拐了弯", draw: [
      { arrow: [[70, 52], [47, 28]], color: "red" }, { arrow: [[47, 28], [20, 10]], color: "red", label: "光" },
      { line: [[47, 28], [74, 46]], color: "red", dashed: true }, { angle: [[47, 14], [47, 28], [20, 10]], label: "θ₁" },
    ] },
  ],
};
const block = (content: unknown, more: Partial<Block> = {}): Block => ({
  id: "b1", type: "sketch", content: typeof content === "string" ? content : JSON.stringify(content), ...more,
});

function show(node: React.ReactNode) {
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);
  act(() => root.render(node));
  return { host, close: () => act(() => { root.unmount(); host.remove(); }) };
}

it("draws every stroke and says in words what each step shows", () => {
  const { host, close } = show(<BoardBlock block={block(pencil, { title: "拐弯的光" })} locate={vi.fn()} />);
  const canvas = host.querySelector("[data-testid='sketch-b1']")!;
  expect(canvas.querySelector("title")!.textContent).toBe(pencil.alt);
  expect([...canvas.querySelectorAll("text")].map((label) => label.textContent).sort()).toEqual(["θ₁", "光", "水面", "笔尖 A", "铅笔"].sort());
  expect([...host.querySelectorAll("[data-board-line]")].map((line) => line.getAttribute("data-board-line"))).toEqual(["b1.1", "b1.2"]);
  expect(host.textContent).toContain("光拐了弯");
  // A tint without an outline is a fill and no path of its own.
  expect(drawSketch(parseSketch(JSON.stringify(pencil))!).fills).toHaveLength(1);
  close();
});

it("lets the learner ask about a step, and lights the step the tutor points at", () => {
  const locate = vi.fn();
  const { host, close } = show(<BoardBlock block={block(pencil, { point: "p1", pointLine: 2 })} locate={locate} />);
  act(() => host.querySelector<HTMLButtonElement>("[data-testid='locate-b1-2']")!.click());
  expect(locate).toHaveBeenCalledWith("b1.2");
  const lit = (value: string) => host.querySelectorAll(`svg [data-lit='${value}']`).length;
  expect(lit("yes")).toBeGreaterThan(3);
  expect(lit("no")).toBeGreaterThan(3);
  expect(host.querySelector("[data-board-line='b1.2']")!.getAttribute("data-pointed")).toBe("true");
  close();
});

it("keeps labels readable: on the canvas, off each other", () => {
  const { labels, view } = drawSketch(parseSketch(JSON.stringify(pencil))!);
  const boxes = labels.map(({ at, text, anchor }) => {
    const width = [...text].reduce((sum, letter) => sum + (/[\u2e80-\u9fff]/.test(letter) ? 1 : 0.56), 0) * 4.3;
    const left = anchor === "start" ? at[0] : anchor === "end" ? at[0] - width : at[0] - width / 2;
    return [left, at[1] - 3.7, left + width, at[1] + 1] as const;
  });
  for (const [index, a] of boxes.entries()) {
    expect(a[0]).toBeGreaterThanOrEqual(view[0]);
    expect(a[2]).toBeLessThanOrEqual(view[0] + view[2]);
    for (const b of boxes.slice(index + 1)) {
      expect(a[0] < b[2] && a[2] > b[0] && a[1] < b[3] && a[3] > b[1]).toBe(false);
    }
  }
});

it("is the same drawing every time and grows when something reaches over the edge", () => {
  const spec = parseSketch(JSON.stringify(pencil))!;
  expect(drawSketch(spec)).toEqual(drawSketch(spec));
  const wide = drawSketch(parseSketch('{"draw":[{"line":[[-9,10],[109,66]]}]}')!).view;
  expect(wide[0]).toBeLessThan(-9);
  expect(wide[0] + wide[2]).toBeGreaterThan(109);
  expect(wide[1] + wide[3]).toBeGreaterThan(66);
});

it("treats what a model wrote as words and numbers, never as markup", () => {
  const { host, close } = show(<BoardBlock block={block({
    alt: "<img src=x onerror=alert(1)>",
    steps: [{ note: "<script>alert(1)</script>", draw: [
      { dot: [5, 5], label: "<b>A</b>", color: "url(javascript:alert(1))" }, { line: [[0, "0\" onload=\"x"], [1, 1]] }, { image: "http://x/y.png" },
    ] }],
  })} />);
  expect(host.querySelector("script, img, b, image")).toBeNull();
  expect(host.querySelector("svg text")!.textContent).toBe("<b>A</b>");
  expect(host.querySelector("svg circle")!.getAttribute("data-color")).toBe("ink");
  expect(host.querySelectorAll("svg path")).toHaveLength(0);
  close();
});

it("shows what was written when nothing can be drawn", () => {
  for (const broken of ["not json", "[]", '{"steps":[]}', '{"draw":[{"line":[[1,1]]}]}']) {
    expect(parseSketch(broken)).toBeNull();
    const { host, close } = show(<BoardBlock block={block(broken)} />);
    expect(host.querySelector("svg")).toBeNull();
    expect(host.querySelector("[role='note']")).not.toBeNull();
    close();
  }
});

it("copies a drawing as the words of its steps", () => {
  expect(boardMarkdown([block(pencil, { title: "拐弯的光" })])).toBe("### 拐弯的光\n\n笔尖的光在水面拐弯\n1. 水面和铅笔\n2. 光拐了弯\n");
  expect(sketchNotes(parseSketch('{"draw":[{"dot":[1,1],"label":"A"}]}')!)).toEqual(["A"]);
});
