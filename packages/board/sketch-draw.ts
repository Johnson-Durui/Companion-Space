/** Turns the strokes a tutor wrote into paths with the slight sway of a hand. No framework, no DOM. */

export type Point = [number, number];
export type SketchColor = "ink" | "blue" | "red" | "green" | "orange" | "gray";
export type SketchStroke = {
  kind: "line" | "arrow" | "curve" | "shape" | "angle" | "rect" | "circle" | "ellipse" | "dot" | "text";
  points: Point[];
  numbers: number[];
  label: string;
  color: SketchColor | "none";
  fill?: SketchColor;
  dashed: boolean;
};
export type SketchStep = { note: string; strokes: SketchStroke[] };
export type SketchSpec = { alt: string; steps: SketchStep[] };

export type SketchPath = { d: string; color: SketchColor; dashed: boolean; step: number; order: number };
export type SketchFill = { d: string; color: SketchColor; step: number; order: number };
export type SketchDot = { at: Point; color: SketchColor; step: number; order: number };
export type SketchLabel = {
  at: Point; text: string; color: SketchColor; step: number; order: number; anchor: "start" | "middle" | "end";
};
export type SketchDrawing = {
  view: [number, number, number, number];
  fills: SketchFill[];
  paths: SketchPath[];
  dots: SketchDot[];
  labels: SketchLabel[];
  strokes: number;
};

const COLORS = new Set<string>(["ink", "blue", "red", "green", "orange", "gray"]);
const OF_POINTS: Record<string, [number, number]> = {
  line: [2, 12], arrow: [2, 12], curve: [3, 24], shape: [3, 16], angle: [3, 3],
};
const OF_NUMBERS: Record<string, number> = { rect: 4, circle: 3, ellipse: 4, dot: 2, text: 2 };
export const SKETCH_LETTER = 4.3;

function finite(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value);
}

function readPoint(value: unknown): Point | null {
  return Array.isArray(value) && value.length === 2 && finite(value[0]) && finite(value[1]) ? [value[0], value[1]] : null;
}

function readStroke(raw: unknown): SketchStroke | null {
  if (typeof raw !== "object" || raw === null) return null;
  const source = raw as Record<string, unknown>;
  const kind = [...Object.keys(OF_POINTS), ...Object.keys(OF_NUMBERS)].find((name) => name in source);
  if (!kind || !Array.isArray(source[kind])) return null;
  const value = source[kind] as unknown[];
  let points: Point[] = [];
  let numbers: number[] = [];
  if (kind in OF_POINTS) {
    const [fewest, most] = OF_POINTS[kind]!;
    const read = value.map(readPoint);
    if (read.length < fewest || read.length > most || read.some((point) => point === null)) return null;
    points = read as Point[];
  } else {
    if (value.length !== OF_NUMBERS[kind] || !value.every(finite)) return null;
    numbers = value as number[];
    if (numbers.slice(2).some((size) => size <= 0)) return null;
  }
  const label = typeof source.label === "string" ? source.label.trim().slice(0, 24) : "";
  if (kind === "text" && !label) return null;
  const color = typeof source.color === "string" && (COLORS.has(source.color) || source.color === "none")
    ? source.color as SketchColor | "none" : "ink";
  const fill = typeof source.fill === "string" && COLORS.has(source.fill) ? source.fill as SketchColor : undefined;
  return { kind: kind as SketchStroke["kind"], points, numbers, label, color, fill, dashed: source.dashed === true };
}

export function parseSketch(source: string): SketchSpec | null {
  let data: unknown;
  try {
    data = JSON.parse(source);
  } catch {
    return null;
  }
  if (typeof data !== "object" || data === null) return null;
  const { alt, steps, draw, note } = data as Record<string, unknown>;
  const read = (Array.isArray(steps) ? steps : [{ draw, note }]).map((entry): SketchStep => {
    const step = (typeof entry === "object" && entry !== null ? entry : {}) as Record<string, unknown>;
    return {
      note: typeof step.note === "string" ? step.note.trim() : "",
      strokes: (Array.isArray(step.draw) ? step.draw : []).flatMap((raw) => readStroke(raw) ?? []),
    };
  }).filter((step) => step.strokes.length > 0).slice(0, 6);
  return read.length ? { alt: typeof alt === "string" ? alt.trim() : "", steps: read } : null;
}

/** What a step shows, in words. Never empty, because a learner can ask about any step. */
export function sketchNotes(spec: SketchSpec): string[] {
  return spec.steps.map((step) => step.note || step.strokes.map((stroke) => stroke.label).filter(Boolean).join(", ") || "-");
}

const round = (value: number) => Math.round(value * 100) / 100;
const at = ([x, y]: Point) => `${round(x)} ${round(y)}`;
const distance = (a: Point, b: Point) => Math.hypot(b[0] - a[0], b[1] - a[1]);

/** A repeatable sway between -1 and 1, so that the same drawing looks the same on every page. */
function sway(seed: number): number {
  const value = Math.sin(seed * 12.9898 + 4.1414) * 43758.5453;
  return (value - Math.floor(value)) * 2 - 1;
}

function straight(from: Point, to: Point, seed: number, move = true): string {
  const length = distance(from, to);
  const bow = sway(seed) * Math.min(0.55, length * 0.012);
  const middle: Point = [
    (from[0] + to[0]) / 2 - ((to[1] - from[1]) / (length || 1)) * bow,
    (from[1] + to[1]) / 2 + ((to[0] - from[0]) / (length || 1)) * bow,
  ];
  return `${move ? `M${at(from)} ` : ""}Q${at(middle)} ${at(to)}`;
}

function chain(points: Point[], seed: number, closed = false): string {
  const all = closed ? [...points, points[0]!] : points;
  return all.slice(1).map((point, index) => straight(all[index]!, point, seed + index, index === 0)).join(" ");
}

function smooth(points: Point[]): string {
  let d = `M${at(points[0]!)}`;
  for (let index = 0; index < points.length - 1; index += 1) {
    const before = points[index - 1] ?? points[index]!;
    const [from, to] = [points[index]!, points[index + 1]!];
    const after = points[index + 2] ?? to;
    const out: Point = [from[0] + (to[0] - before[0]) / 6, from[1] + (to[1] - before[1]) / 6];
    const into: Point = [to[0] - (after[0] - from[0]) / 6, to[1] - (after[1] - from[1]) / 6];
    d += ` C${at(out)} ${at(into)} ${at(to)}`;
  }
  return d;
}

function round_(center: Point, rx: number, ry: number, seed: number): { outline: string; body: string } {
  const k = 0.5523;
  const [x, y] = center;
  const start = -0.12 + sway(seed) * 0.1;
  const on = (angle: number, grow = 1): Point => [x + Math.cos(angle) * rx * grow, y + Math.sin(angle) * ry * grow];
  const quarter = (angle: number, grow: number) => {
    const [from, to] = [on(angle, grow), on(angle + Math.PI / 2, grow)];
    const tangent = (a: number): Point => [-Math.sin(a) * rx * k * grow, Math.cos(a) * ry * k * grow];
    const [out, into] = [tangent(angle), tangent(angle + Math.PI / 2)];
    return `C${at([from[0] + out[0], from[1] + out[1]])} ${at([to[0] - into[0], to[1] - into[1]])} ${at(to)}`;
  };
  const turns = (grow: number) => [0, 1, 2, 3].map((index) => quarter(start + (index * Math.PI) / 2, grow)).join(" ");
  // A hand closes a circle a little past the place where it began.
  const past = on(start + 0.16, 1.012);
  return { outline: `M${at(on(start))} ${turns(1)} L${at(past)}`, body: `M${at(on(start))} ${turns(1)} Z` };
}

function arrowHead(from: Point, tip: Point): string {
  const length = distance(from, tip) || 1;
  const size = Math.min(2.8, Math.max(1.6, length * 0.3));
  const [ux, uy] = [(tip[0] - from[0]) / length, (tip[1] - from[1]) / length];
  const wing = (side: number): Point => [
    tip[0] - ux * size - uy * size * 0.55 * side, tip[1] - uy * size + ux * size * 0.55 * side,
  ];
  return `M${at(wing(1))} L${at(tip)} L${at(wing(-1))}`;
}

function along(points: Point[], share: number): { at: Point; direction: Point } {
  const lengths = points.slice(1).map((point, index) => distance(points[index]!, point));
  let left = lengths.reduce((sum, length) => sum + length, 0) * share;
  for (const [index, length] of lengths.entries()) {
    const [from, to] = [points[index]!, points[index + 1]!];
    if (left <= length || index === lengths.length - 1) {
      const part = length ? Math.min(1, left / length) : 0;
      return {
        at: [from[0] + (to[0] - from[0]) * part, from[1] + (to[1] - from[1]) * part],
        direction: [(to[0] - from[0]) / (length || 1), (to[1] - from[1]) / (length || 1)],
      };
    }
    left -= length;
  }
  return { at: points[0]!, direction: [1, 0] };
}

export function labelWidth(text: string): number {
  let width = 0;
  for (const letter of text) width += /[\u2e80-\u9fff\uf900-\ufaff\uff00-\uff60]/.test(letter) ? 1 : 0.56;
  return width * SKETCH_LETTER;
}

type Box = [number, number, number, number];
type Placed = { at: Point; anchor: SketchLabel["anchor"] };

function boxOf(place: Placed, text: string): Box {
  const width = labelWidth(text);
  const left = place.anchor === "start" ? place.at[0] : place.anchor === "end" ? place.at[0] - width : place.at[0] - width / 2;
  return [left, place.at[1] - SKETCH_LETTER * 0.86, left + width, place.at[1] + SKETCH_LETTER * 0.24];
}

/** The places a hand would try for a label, the most natural one first. */
function places(stroke: SketchStroke, outline: Point[]): Placed[] {
  const near = (point: Point, gap: number): Placed[] => [
    { at: [point[0] + gap, point[1] - gap * 0.4], anchor: "start" },
    { at: [point[0] - gap, point[1] - gap * 0.4], anchor: "end" },
    { at: [point[0], point[1] - gap], anchor: "middle" },
    { at: [point[0], point[1] + gap + SKETCH_LETTER * 0.8], anchor: "middle" },
    { at: [point[0] + gap, point[1] + gap + SKETCH_LETTER * 0.5], anchor: "start" },
    { at: [point[0] - gap, point[1] + gap + SKETCH_LETTER * 0.5], anchor: "end" },
  ];
  if (stroke.kind === "text") {
    return [{ at: [stroke.numbers[0]!, stroke.numbers[1]! + SKETCH_LETTER * 0.35], anchor: "middle" }];
  }
  if (stroke.kind === "dot") return near([stroke.numbers[0]!, stroke.numbers[1]!], 2);
  if (stroke.kind === "angle") {
    const [a, corner, b] = stroke.points as [Point, Point, Point];
    const unit = (point: Point): Point => {
      const length = distance(corner, point) || 1;
      return [(point[0] - corner[0]) / length, (point[1] - corner[1]) / length];
    };
    const [u, v] = [unit(a), unit(b)];
    let bisector: Point = [u[0] + v[0], u[1] + v[1]];
    const length = Math.hypot(...bisector);
    bisector = length > 0.05 ? [bisector[0] / length, bisector[1] / length] : [-u[1], u[0]];
    return [10.5, 13, 16].map((reach): Placed => ({
      at: [corner[0] + bisector[0] * reach, corner[1] + bisector[1] * reach + SKETCH_LETTER * 0.35], anchor: "middle",
    }));
  }
  if (["rect", "circle", "ellipse", "shape"].includes(stroke.kind)) {
    const xs = outline.map(([x]) => x);
    const ys = outline.map(([, y]) => y);
    const [left, right, top, bottom] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
    const middle = (left + right) / 2;
    return [
      { at: [middle, (top + bottom) / 2 + SKETCH_LETTER * 0.35], anchor: "middle" },
      { at: [right - 1.5, bottom - 1.8], anchor: "end" },
      { at: [left + 1.5, bottom - 1.8], anchor: "start" },
      { at: [right - 1.5, top + SKETCH_LETTER], anchor: "end" },
      { at: [left + 1.5, top + SKETCH_LETTER], anchor: "start" },
      { at: [middle, top - 1.4], anchor: "middle" },
      { at: [middle, bottom + SKETCH_LETTER], anchor: "middle" },
    ];
  }
  const beside = (share: number, side: number, gap: number): Placed => {
    const { at: point, direction } = along(outline, share);
    const normal: Point = [-direction[1] * side, direction[0] * side];
    const anchor = Math.abs(normal[0]) < 0.45 ? "middle" : normal[0] > 0 ? "start" : "end";
    return {
      at: [point[0] + normal[0] * gap, point[1] + normal[1] * gap + (normal[1] > 0 ? SKETCH_LETTER * 0.75 : 0)],
      anchor,
    };
  };
  const flat = outline.length === 2 && Math.abs(outline[0]![1] - outline[1]![1]) < 4 && distance(outline[0]!, outline[1]!) > 45;
  // A long level line, such as a surface or an axis, carries its name at one end.
  const shares = flat ? [0.93, 0.07, 0.8, 0.2, 0.5] : [0.5, 0.36, 0.64, 0.22, 0.8];
  return shares.flatMap((share) => [beside(share, -1, 1.7), beside(share, 1, 1.7)]);
}

function samples(points: Point[]): Point[] {
  return points.slice(1).flatMap((point, index) => {
    const from = points[index]!;
    const count = Math.max(1, Math.ceil(distance(from, point) / 1.5));
    return Array.from({ length: count + 1 }, (_, step): Point => [
      from[0] + ((point[0] - from[0]) * step) / count, from[1] + ((point[1] - from[1]) * step) / count,
    ]);
  });
}

export function drawSketch(spec: SketchSpec): SketchDrawing {
  const drawing: SketchDrawing = { view: [0, 0, 100, 60], fills: [], paths: [], dots: [], labels: [], strokes: 0 };
  const ink: Point[] = [];
  const wanted: { stroke: SketchStroke; outline: Point[]; step: number; order: number }[] = [];
  let order = 0;

  for (const [index, { strokes }] of spec.steps.entries()) {
    for (const stroke of strokes) {
      const step = index + 1;
      const seed = order * 7 + index;
      const color = stroke.color === "none" ? null : stroke.color;
      const line = (d: string) => {
        if (color) drawing.paths.push({ d, color, dashed: stroke.dashed, step, order });
      };
      const body = (d: string) => {
        if (stroke.fill) drawing.fills.push({ d, color: stroke.fill, step, order });
      };
      let outline: Point[] = stroke.points;
      if (stroke.kind === "line" || stroke.kind === "arrow") {
        line(chain(stroke.points, seed));
        if (stroke.kind === "arrow" && color) {
          const [from, tip] = stroke.points.slice(-2) as [Point, Point];
          drawing.paths.push({ d: arrowHead(from, tip), color, dashed: false, step, order });
        }
      } else if (stroke.kind === "curve") {
        line(smooth(stroke.points));
      } else if (stroke.kind === "shape") {
        outline = [...stroke.points, stroke.points[0]!];
        body(`${chain(stroke.points, seed, true)} Z`);
        line(chain(stroke.points, seed, true));
      } else if (stroke.kind === "rect") {
        const [x, y, width, height] = stroke.numbers as [number, number, number, number];
        const corners: Point[] = [[x, y], [x + width, y], [x + width, y + height], [x, y + height]];
        outline = [...corners, corners[0]!];
        body(`${chain(corners, seed, true)} Z`);
        line(chain(corners, seed, true));
      } else if (stroke.kind === "circle" || stroke.kind === "ellipse") {
        const [x, y, rx, ry = rx] = stroke.numbers as [number, number, number, number?];
        outline = Array.from({ length: 25 }, (_, turn): Point => [
          x + Math.cos((turn * Math.PI) / 12) * rx, y + Math.sin((turn * Math.PI) / 12) * ry,
        ]);
        const { outline: rim, body: disc } = round_([x, y], rx, ry, seed);
        body(disc);
        line(rim);
      } else if (stroke.kind === "angle") {
        const [a, corner, b] = stroke.points as [Point, Point, Point];
        const start = Math.atan2(a[1] - corner[1], a[0] - corner[0]);
        let turn = Math.atan2(b[1] - corner[1], b[0] - corner[0]) - start;
        if (turn > Math.PI) turn -= Math.PI * 2;
        if (turn < -Math.PI) turn += Math.PI * 2;
        const reach = Math.min(7, distance(corner, a) * 0.6, distance(corner, b) * 0.6);
        outline = Array.from({ length: 9 }, (_, part): Point => {
          const angle = start + (turn * part) / 8;
          return [corner[0] + Math.cos(angle) * reach, corner[1] + Math.sin(angle) * reach];
        });
        line(smooth(outline));
      } else {
        outline = [[stroke.numbers[0]!, stroke.numbers[1]!]];
        if (stroke.kind === "dot" && color) drawing.dots.push({ at: outline[0]!, color, step, order });
      }
      // What is only a tint may be written on. Lines and points may not.
      if (color && stroke.kind !== "text") ink.push(...(outline.length > 1 ? samples(outline) : outline));
      if (stroke.label) wanted.push({ stroke, outline, step, order });
      order += 1;
    }
  }
  drawing.strokes = order;

  const boxes: Box[] = [];
  // Names of single points have the fewest places to go, so they choose first.
  const rank = ({ stroke }: { stroke: SketchStroke }) => ["text", "dot", "angle"].indexOf(stroke.kind) + 1 || 9;
  for (const { stroke, outline, step, order: turn } of [...wanted].sort((a, b) => rank(a) - rank(b))) {
    let best: { place: Placed; box: Box; cost: number } | null = null;
    for (const [index, place] of places(stroke, outline).entries()) {
      const box = boxOf(place, stroke.label);
      const touches = ink.filter(([x, y]) => x > box[0] - 0.5 && x < box[2] + 0.5 && y > box[1] - 0.2 && y < box[3] + 0.2).length;
      const covers = boxes.filter((other) => box[0] < other[2] + 0.8 && box[2] > other[0] - 0.8
        && box[1] < other[3] && box[3] > other[1]).length;
      const outside = Math.max(0, 1 - box[0]) + Math.max(0, box[2] - 99) + Math.max(0, 1 - box[1]) + Math.max(0, box[3] - 59);
      const cost = touches * 1.2 + covers * 14 + outside * 2 + index * 0.35;
      if (!best || cost < best.cost) best = { place, box, cost };
    }
    if (!best) continue;
    boxes.push(best.box);
    drawing.labels.push({
      ...best.place, text: stroke.label, color: stroke.color === "none" ? stroke.fill ?? "ink" : stroke.color, step, order: turn,
    });
  }

  // The canvas grows when a drawing reaches over its edge, and shrinks around a small one.
  const all: Point[] = [
    ...ink, ...boxes.flatMap(([left, top, right, bottom]): Point[] => [[left, top], [right, bottom]]),
    ...wanted.flatMap(({ outline }) => outline),
  ];
  for (const { d } of drawing.fills) {
    for (const [, x, y] of d.matchAll(/(-?[\d.]+) (-?[\d.]+)/g)) all.push([Number(x), Number(y)]);
  }
  const xs = all.map(([x]) => x);
  const ys = all.map(([, y]) => y);
  const [left, right, top, bottom] = [Math.min(...xs) - 2, Math.max(...xs) + 2, Math.min(...ys) - 2, Math.max(...ys) + 2];
  const width = Math.max(right - left, 60);
  const height = Math.max(bottom - top, 30);
  drawing.view = [
    round((left + right) / 2 - width / 2), round((top + bottom) / 2 - height / 2), round(width), round(height),
  ];
  return drawing;
}
