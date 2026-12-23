import type { PlotSpec } from "./validation";

const SAMPLES = 160;

type Range = [number, number];

function quantile(sorted: readonly number[], share: number): number {
  return sorted[Math.min(sorted.length - 1, Math.max(0, Math.round(share * (sorted.length - 1))))]!;
}

function spanOf(values: readonly number[]): Range | null {
  if (!values.length) return null;
  const sorted = [...values].sort((a, b) => a - b);
  const low = sorted[0]!;
  const high = sorted[sorted.length - 1]!;
  const innerLow = quantile(sorted, 0.06);
  const innerHigh = quantile(sorted, 0.94);
  const inner = innerHigh - innerLow;
  // Near a pole a few samples are enormous. The part around them would be a flat line.
  if (inner > 0 && high - low > inner * 5) {
    return [Math.max(low, innerLow - inner * 0.4), Math.min(high, innerHigh + inner * 0.4)];
  }
  return [low, high];
}

/** The curves as functions, NaN where they have no value. The texts never become code, which the browser would refuse. */
export async function plotCurves(spec: PlotSpec): Promise<((scope: Record<string, number>) => number)[]> {
  const { parse } = await import("mathjs/number");
  return spec.fn.map((fn) => {
    const curve = parse(fn).compile();
    return (scope) => {
      try {
        const value: unknown = curve.evaluate({ ...scope });
        return typeof value === "number" ? value : Number.NaN;
      } catch {
        return Number.NaN;
      }
    };
  });
}

/** The part of the y axis that shows the curves, their points and what the sliders do to them. */
export async function plotYDomain(spec: PlotSpec): Promise<Range> {
  const curves = await plotCurves(spec);
  const [from, to] = spec.x;
  const sample = (scope: Record<string, number>): number[] => {
    const values: number[] = [];
    for (const curve of curves) {
      for (let index = 0; index <= SAMPLES; index += 1) {
        const value = curve({ ...scope, x: from + ((to - from) * index) / SAMPLES });
        if (Number.isFinite(value)) values.push(value);
      }
    }
    return values;
  };

  const start = Object.fromEntries((spec.params ?? []).map((param) => [param.name, param.default]));
  let range = spanOf(sample(start));
  if (range && spec.params?.length) {
    const [low, high] = range;
    const reach = high - low > 1e-9 ? high - low : Math.max(1, Math.abs(low) * 0.5);
    const scopes = [
      ...spec.params.flatMap((param) => [param.min, param.max].map((value) => ({ ...start, [param.name]: value }))),
      ...(spec.keyframes ?? []).map((frame) => ({ ...start, ...frame.values })),
    ];
    for (const scope of scopes) {
      const moved = spanOf(sample(scope));
      if (!moved) continue;
      // The axis stays still while a slider moves, so the curve is what changes.
      range = [
        Math.max(low - reach, Math.min(range[0], moved[0])),
        Math.min(high + reach, Math.max(range[1], moved[1])),
      ];
    }
  }

  const marked = [...spec.points, ...spec.holes, ...spec.labels.map(({ at }) => at)].map(([, y]) => y);
  let low = Math.min(range?.[0] ?? Number.POSITIVE_INFINITY, ...marked);
  let high = Math.max(range?.[1] ?? Number.NEGATIVE_INFINITY, ...marked);
  if (!Number.isFinite(low) || !Number.isFinite(high)) return [-1, 1];
  const height = high - low;
  if (height < 1e-9) {
    const room = Math.max(1, Math.abs(low) * 0.5);
    return [low - room, high + room];
  }
  // Show the x axis when it is close.
  if (low > 0 && low < height * 0.6) low = 0;
  if (high < 0 && -high < height * 0.6) high = 0;
  const pad = (high - low) * 0.08;
  return [low - pad, high + pad];
}

/** Width and height of a graph on the lesson board, where it shares the page with other blocks. */
export function boardPlotSize(
  containerWidth: number,
  room = Number.POSITIVE_INFINITY,
): { width: number; height: number } {
  const width = Math.max(240, Math.min(600, Math.round(containerWidth)));
  const height = width < 480 ? width * 0.62 : width * 0.37;
  return { width, height: Math.round(Math.max(150, Math.min(height, room))) };
}
