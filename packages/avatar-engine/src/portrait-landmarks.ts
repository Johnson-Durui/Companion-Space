/**
 * The measured face of a portrait: where the picture may be bent, and along which lines.
 *
 * All points are pixels of the picture itself. `tools/portrait` draws them on the portrait, so
 * that they can be checked by eye.
 */

export type PortraitPoint = readonly [x: number, y: number];

export interface PortraitEye {
  /** Lower edge of the upper lashes, corner to corner, left to right. */
  upper: readonly PortraitPoint[];
  /** Upper edge of the lower lid, corner to corner, left to right. */
  lower: readonly PortraitPoint[];
  /** Just above the fold of the lid. From here down to the lashes the lid travels as one piece. */
  fold: readonly PortraitPoint[];
  /** Lower edge of the brow. Nothing above it moves when the eye closes. */
  brow: readonly PortraitPoint[];
  /** Centre and radius. */
  iris: readonly [x: number, y: number, radius: number];
  /** Upper rim of a pair of glasses that crosses the lid. It stays; the lid moves behind it. */
  rim?: readonly PortraitPoint[];
}

export interface PortraitMouthColors {
  /** The dark towards the corners of the open mouth. */
  inside: string;
  tongue: string;
  teeth: string;
}

export interface PortraitMouth {
  /** Middle of the closed line, corner to corner, left to right. */
  line: readonly PortraitPoint[];
  /** Thickness of that line in the middle of the mouth. */
  weight: number;
  /** Lowest point of the lower lip. */
  lip: PortraitPoint;
  colors: PortraitMouthColors;
  /** Scales how far this mouth opens; 1 suits a mouth about 120 px wide. */
  open?: number;
}

/** A loose strand or ribbon: held at the root, free at the tip. */
export interface PortraitStrand {
  root: PortraitPoint;
  tip: PortraitPoint;
  /** Half the width of the zone that follows the strand. */
  radius: number;
}

export interface PortraitFace {
  eyes: readonly [left: PortraitEye, right: PortraitEye];
  mouth?: PortraitMouth;
}

export interface PortraitLandmarks extends PortraitFace {
  schema_version: 1;
  canvas: { width: number; height: number };
  /** Outermost points of the head, hair included, but not of hair that hangs down. */
  head: { left: PortraitPoint; right: PortraitPoint; top: PortraitPoint };
  nose: PortraitPoint;
  chin: PortraitPoint;
  /** Pit of the neck: the point the head tilts around. */
  neck: PortraitPoint;
  /** Contour of the shoulders from the left edge of the picture to the right one. */
  shoulders: readonly PortraitPoint[];
  strands: readonly PortraitStrand[];
  mouth: PortraitMouth;
  /** Expression stills with a face of their own; they can blink and speak like the portrait. */
  stills?: Readonly<Record<string, PortraitFace>>;
}

export class PortraitLandmarkError extends Error {
  constructor(where: string, problem: string) {
    super(`portrait.json: ${where} ${problem}`);
    this.name = "PortraitLandmarkError";
  }
}

type Bounds = { width: number; height: number };

function record(value: unknown, where: string): Record<string, unknown> {
  if (typeof value !== "object" || value === null || Array.isArray(value)) {
    throw new PortraitLandmarkError(where, "must be an object");
  }
  return value as Record<string, unknown>;
}

function positive(value: unknown, where: string): number {
  if (typeof value !== "number" || !Number.isFinite(value) || value <= 0) {
    throw new PortraitLandmarkError(where, "must be a number above zero");
  }
  return value;
}

function point(value: unknown, where: string, bounds: Bounds): PortraitPoint {
  if (!Array.isArray(value) || value.length !== 2 || !value.every((n) => typeof n === "number" && Number.isFinite(n))) {
    throw new PortraitLandmarkError(where, "must be a point [x, y]");
  }
  const [x, y] = value as [number, number];
  if (x < 0 || y < 0 || x > bounds.width || y > bounds.height) {
    throw new PortraitLandmarkError(where, `[${x}, ${y}] lies outside the picture`);
  }
  return [x, y];
}

function curve(value: unknown, where: string, bounds: Bounds): PortraitPoint[] {
  if (!Array.isArray(value) || value.length < 3) {
    throw new PortraitLandmarkError(where, "needs at least three points");
  }
  const points = value.map((entry, index) => point(entry, `${where}[${index}]`, bounds));
  for (let i = 1; i < points.length; i += 1) {
    if (points[i]![0] <= points[i - 1]![0]) {
      throw new PortraitLandmarkError(`${where}[${i}]`, "must lie to the right of the point before it");
    }
  }
  return points;
}

function parseEye(value: unknown, where: string, bounds: Bounds): PortraitEye {
  const raw = record(value, where);
  const upper = curve(raw.upper, `${where}.upper`, bounds);
  const lower = curve(raw.lower, `${where}.lower`, bounds);
  const fold = curve(raw.fold, `${where}.fold`, bounds);
  const brow = curve(raw.brow, `${where}.brow`, bounds);
  if (!Array.isArray(raw.iris) || raw.iris.length !== 3) {
    throw new PortraitLandmarkError(`${where}.iris`, "must be [x, y, radius]");
  }
  const [x, y] = point(raw.iris.slice(0, 2), `${where}.iris`, bounds);
  const radius = positive(raw.iris[2], `${where}.iris radius`);

  const left = Math.max(upper[0]![0], lower[0]![0]);
  const right = Math.min(upper[upper.length - 1]![0], lower[lower.length - 1]![0]);
  if (x <= left || x >= right || 2 * radius >= right - left) {
    throw new PortraitLandmarkError(`${where}.iris`, "does not fit between the corners of the eye");
  }
  const open = [upper, lower, fold, brow].map((points) => smoothCurve(points)) as [Curve, Curve, Curve, Curve];
  const [upperAt, lowerAt, foldAt, browAt] = open;
  // The centre of a narrow eye can hide behind the lid; some of the iris has to show.
  if (y <= browAt(x) || y >= lowerAt(x) || y + radius <= upperAt(x)) {
    throw new PortraitLandmarkError(`${where}.iris`, "must show between the lids");
  }
  for (const share of [0.25, 0.5, 0.75]) {
    const at = left + (right - left) * share;
    if (!(browAt(at) < foldAt(at) && foldAt(at) < upperAt(at) && upperAt(at) < lowerAt(at))) {
      throw new PortraitLandmarkError(where, `brow, fold, upper and lower lid must follow each other downwards at x = ${Math.round(at)}`);
    }
  }
  const eye: PortraitEye = { upper, lower, fold, brow, iris: [x, y, radius] };
  return raw.rim === undefined ? eye : { ...eye, rim: curve(raw.rim, `${where}.rim`, bounds) };
}

const HEX = /^#[0-9a-f]{6}$/i;

function parseMouth(value: unknown, where: string, bounds: Bounds): PortraitMouth {
  const raw = record(value, where);
  const line = curve(raw.line, `${where}.line`, bounds);
  const lip = point(raw.lip, `${where}.lip`, bounds);
  const middle = smoothCurve(line)(lip[0]);
  if (lip[0] <= line[0]![0] || lip[0] >= line[line.length - 1]![0] || lip[1] <= middle) {
    throw new PortraitLandmarkError(`${where}.lip`, "must lie below the mouth line");
  }
  const rawColors = record(raw.colors, `${where}.colors`);
  const colors = Object.fromEntries(
    (["inside", "tongue", "teeth"] as const).map((name) => {
      const color = rawColors[name];
      if (typeof color !== "string" || !HEX.test(color)) {
        throw new PortraitLandmarkError(`${where}.colors.${name}`, "must be a colour like #7a2a30");
      }
      return [name, color];
    }),
  ) as unknown as PortraitMouthColors;
  const weight = positive(raw.weight, `${where}.weight`);
  const open = raw.open === undefined ? undefined : positive(raw.open, `${where}.open`);
  return open === undefined ? { line, weight, lip, colors } : { line, weight, lip, colors, open };
}

function parseEyes(value: unknown, where: string, bounds: Bounds): [PortraitEye, PortraitEye] {
  if (!Array.isArray(value) || value.length !== 2) {
    throw new PortraitLandmarkError(where, "must hold two eyes, the left one of the picture first");
  }
  const eyes: [PortraitEye, PortraitEye] = [
    parseEye(value[0], `${where}[0]`, bounds),
    parseEye(value[1], `${where}[1]`, bounds),
  ];
  if (eyes[0].iris[0] >= eyes[1].iris[0]) {
    throw new PortraitLandmarkError(where, "must name the left eye of the picture first");
  }
  return eyes;
}

/** Check a `portrait.json` and return it with known types. Throws a readable error. */
export function parsePortrait(value: unknown): PortraitLandmarks {
  const raw = record(value, "file");
  if (raw.schema_version !== 1) throw new PortraitLandmarkError("schema_version", "must be 1");
  const rawCanvas = record(raw.canvas, "canvas");
  const canvas = { width: positive(rawCanvas.width, "canvas.width"), height: positive(rawCanvas.height, "canvas.height") };

  const rawHead = record(raw.head, "head");
  const head = {
    left: point(rawHead.left, "head.left", canvas),
    right: point(rawHead.right, "head.right", canvas),
    top: point(rawHead.top, "head.top", canvas),
  };
  const nose = point(raw.nose, "nose", canvas);
  const chin = point(raw.chin, "chin", canvas);
  const neck = point(raw.neck, "neck", canvas);
  const eyes = parseEyes(raw.eyes, "eyes", canvas);
  const mouth = parseMouth(raw.mouth, "mouth", canvas);
  const shoulders = curve(raw.shoulders, "shoulders", canvas);

  const eyeLevel = Math.max(eyes[0].iris[1], eyes[1].iris[1]);
  if (!(head.top[1] < eyeLevel && eyeLevel < nose[1] && nose[1] < mouth.line[0]![1] && mouth.lip[1] < chin[1] && chin[1] < neck[1])) {
    throw new PortraitLandmarkError("face", "must read head top, eyes, nose, mouth, chin, neck from top to bottom");
  }
  if (!(head.left[0] < eyes[0].upper[0]![0] && eyes[1].upper[eyes[1].upper.length - 1]![0] < head.right[0])) {
    throw new PortraitLandmarkError("head", "must enclose both eyes");
  }

  if (raw.strands !== undefined && !Array.isArray(raw.strands)) {
    throw new PortraitLandmarkError("strands", "must be a list");
  }
  const strands = ((raw.strands as unknown[] | undefined) ?? []).map((entry, index): PortraitStrand => {
    const where = `strands[${index}]`;
    const strand = record(entry, where);
    return {
      root: point(strand.root, `${where}.root`, canvas),
      tip: point(strand.tip, `${where}.tip`, canvas),
      radius: positive(strand.radius, `${where}.radius`),
    };
  });
  if (strands.length > MAX_STRANDS) {
    throw new PortraitLandmarkError("strands", `may name at most ${MAX_STRANDS}`);
  }

  const landmarks: PortraitLandmarks = { schema_version: 1, canvas, head, nose, chin, neck, shoulders, eyes, mouth, strands };
  if (raw.stills === undefined) return landmarks;
  const stills = Object.fromEntries(
    Object.entries(record(raw.stills, "stills")).map(([name, entry]): [string, PortraitFace] => {
      const face = record(entry, `stills.${name}`);
      const own = parseEyes(face.eyes, `stills.${name}.eyes`, canvas);
      return [name, face.mouth === undefined
        ? { eyes: own }
        : { eyes: own, mouth: parseMouth(face.mouth, `stills.${name}.mouth`, canvas) }];
    }),
  );
  return { ...landmarks, stills };
}

export type Curve = (x: number) => number;

/** A smooth curve through points that run from left to right; level beyond its ends. */
export function smoothCurve(points: readonly PortraitPoint[]): Curve {
  const n = points.length;
  const slopes: number[] = [];
  const step = (i: number) => (points[i + 1]![1] - points[i]![1]) / (points[i + 1]![0] - points[i]![0]);
  for (let i = 0; i < n; i += 1) {
    if (i === 0) slopes.push(step(0));
    else if (i === n - 1) slopes.push(step(n - 2));
    else {
      const before = points[i]![0] - points[i - 1]![0];
      const after = points[i + 1]![0] - points[i]![0];
      slopes.push((step(i - 1) * after + step(i) * before) / (before + after));
    }
  }
  return (x) => {
    if (x <= points[0]![0]) return points[0]![1];
    if (x >= points[n - 1]![0]) return points[n - 1]![1];
    let i = 0;
    while (x > points[i + 1]![0]) i += 1;
    const [x0, y0] = points[i]!;
    const [x1, y1] = points[i + 1]!;
    const h = x1 - x0;
    const t = (x - x0) / h;
    const u = 1 - t;
    return y0 * u * u * (1 + 2 * t) + y1 * t * t * (3 - 2 * t) + h * t * u * (slopes[i]! * u - slopes[i + 1]! * t);
  };
}

/** Samples per curve handed to the shader. */
export const CURVE_SAMPLES = 64;
export const SHOULDER_SAMPLES = 16;
export const MAX_STRANDS = 6;

export interface EyeGeometry {
  /** Four values per sample: brow, fold, upper lid, lower lid. */
  curves: Float32Array;
  /**
   * Four values per sample, for the closed eye: how far the lashes and the fold come down, how far
   * the lower lid comes up, and whether the sample lies outside the corners (0 to 1).
   */
  travel: Float32Array;
  /** Left and right end of the curves, highest and lowest point that moves with the lids. */
  box: readonly [left: number, right: number, top: number, bottom: number];
  /** One value per sample: height of the rim of the glasses. */
  rim: Float32Array | null;
  /** Centre and radius of the iris, and how far it may wander sideways. */
  iris: readonly [x: number, y: number, radius: number, reach: number];
}

export interface MouthGeometry {
  line: Float32Array;
  /** Left and right corner, height of the lower lip, thickness of the closed line. */
  span: readonly [left: number, right: number, lip: number, weight: number];
  /** Even curve through corners and middle; the teeth follow this instead of the drawn line. */
  arch: readonly [height: number, slope: number, bend: number];
  colors: Float32Array;
  /** How far this mouth opens, compared to one about 120 px wide. */
  open: number;
}

export interface FaceGeometry {
  eyes: readonly [EyeGeometry, EyeGeometry];
  mouth: MouthGeometry | null;
}

export interface PortraitGeometry extends FaceGeometry {
  /** Point between the eyes in the picture, cosine and sine of the tilt of the face. */
  frame: readonly [x: number, y: number, cos: number, sin: number];
  /** Everything below is measured in the tilted frame of the face, from the point between the eyes. */
  nose: PortraitPoint;
  chin: PortraitPoint;
  neck: PortraitPoint;
  /** Distance from the nose to the edge of the head: left, right, top, bottom. */
  head: readonly [left: number, right: number, top: number, bottom: number];
  shoulders: Float32Array;
  /** Root and tip of every strand. */
  strands: Float32Array;
  strandRadius: Float32Array;
  /** Distance between the eyes over that of a typical portrait; scales all motion. */
  scale: number;
  stills: ReadonlyMap<string, FaceGeometry>;
}

const TYPICAL_EYE_DISTANCE = 205;
/** Share of the opening that the upper lid closes; the lower lid does the rest, more of it in very tall eyes. */
const LID_SHARE = 0.7;
const TALL_LID_SHARE = 0.6;
/** Highest point of the closed lash line, from the inner corner (0) to the outer one (1). */
const CREST = 0.55;
/** How far above its lower edge the brow still follows the lid. */
export const BROW_REACH = 38;

function softMax(a: number, b: number, round: number): number {
  return (a + b + Math.hypot(a - b, round)) / 2;
}

function softMin(a: number, b: number, round: number): number {
  return -softMax(-a, -b, round);
}

/** 1 at zero, 0 from one onwards. */
function smoothFade(t: number): number {
  const u = Math.max(0, Math.min(1, t));
  return 1 - u * u * (3 - 2 * u);
}

function rgb(hex: string): [number, number, number] {
  return [1, 3, 5].map((at) => parseInt(hex.slice(at, at + 2), 16) / 255) as [number, number, number];
}

/** Turn measured points into what the shader reads. */
export function compilePortrait(landmarks: PortraitLandmarks): PortraitGeometry {
  const [left, right] = landmarks.eyes;
  const dx = right.iris[0] - left.iris[0];
  const dy = right.iris[1] - left.iris[1];
  const distance = Math.hypot(dx, dy);
  const cos = dx / distance;
  const sin = dy / distance;
  const origin: PortraitPoint = [(left.iris[0] + right.iris[0]) / 2, (left.iris[1] + right.iris[1]) / 2];
  const scale = distance / TYPICAL_EYE_DISTANCE;
  const toFace = ([x, y]: PortraitPoint): PortraitPoint => {
    const px = x - origin[0];
    const py = y - origin[1];
    return [px * cos + py * sin, py * cos - px * sin];
  };
  const inFace = (points: readonly PortraitPoint[]) => points.map(toFace);

  const compileEye = (eye: PortraitEye, outer: -1 | 1): EyeGeometry => {
    const upper = inFace(eye.upper);
    const lower = inFace(eye.lower);
    const left = Math.max(upper[0]![0], lower[0]![0]);
    const right = Math.min(upper[upper.length - 1]![0], lower[lower.length - 1]![0]);
    const upperAt = smoothCurve(upper);
    const lowerAt = smoothCurve(lower);
    const foldAt = smoothCurve(inFace(eye.fold));
    const browAt = smoothCurve(inFace(eye.brow));
    const opening = (x: number) => (x <= left || x >= right ? 0 : Math.max(0, lowerAt(x) - upperAt(x)));
    const width = right - left;

    // The closed eye is a clean arch, as the illustrators draw it: the lash line comes down as a
    // whole, wing of lashes included, and the lower lid rises to meet it.
    const fromInner = (x: number) => (outer > 0 ? x - left : right - x) / width;
    const middle = outer > 0 ? left + CREST * width : right - CREST * width;
    const tall = 1 - smoothFade((opening(middle) / width - 0.48) / 0.12);
    const fall = (LID_SHARE + (TALL_LID_SHARE - LID_SHARE) * tall) * opening(middle);
    const crest = upperAt(middle) + fall;
    // How far the lashes may come down, seen from the crest (0) to a corner (1). The inner corner
    // holds the lid, the outer one goes along.
    const most = (aside: number, inner: boolean) =>
      fall * (inner ? 1.05 + 0.9 * aside - 1.4 * aside * aside : 1.05 - 0.42 * aside * aside);
    const least = (inner: boolean) => fall * (inner ? 0.2 : 0.4);
    // The arch ends at corners that lie within these limits, so that it runs into them evenly.
    const archEnd = (corner: number, inner: boolean, sag: number) => {
      const from = upperAt(corner) - crest;
      const lowest = inner ? Math.min(most(1, true), Math.max(0.145 * width, sag * width - from - 0.03 * width)) : most(1, false);
      return Math.max(from + least(inner), Math.min(from + lowest, sag * width));
    };
    const [innerEnd, outerEnd] = outer > 0
      ? [archEnd(left, true, 0.075), archEnd(right, false, 0.045)]
      : [archEnd(right, true, 0.075), archEnd(left, false, 0.045)];
    const lashDrop = (x: number) => {
      const s = fromInner(x);
      const at = Math.max(0, Math.min(1, s));
      const inner = at < CREST;
      const aside = inner ? (CREST - at) / CREST : (at - CREST) / (1 - CREST);
      const wanted = crest + (inner ? innerEnd : outerEnd) * aside * aside - upperAt(Math.max(left, Math.min(right, x)));
      const drop = softMin(softMax(wanted, least(inner), 3 * scale), most(aside, inner), 3 * scale);
      const outside = s < 0 ? (-s * width) / (22 * scale) : s > 1 ? ((s - 1) * width) / (48 * scale) : 0;
      return drop * smoothFade(outside);
    };
    // The fold above it follows more softly.
    const foldDrop = (x: number) => {
      let sum = 0;
      for (let k = -8; k <= 8; k += 1) sum += (9 - Math.abs(k)) * lashDrop(x + 2.2 * scale * k);
      return (0.88 * sum) / 81;
    };
    const start = left - (outer < 0 ? 48 : 22) * scale;
    const end = right + (outer > 0 ? 48 : 22) * scale;

    const curves = new Float32Array(CURVE_SAMPLES * 4);
    const travel = new Float32Array(CURVE_SAMPLES * 4);
    const rimAt = eye.rim && smoothCurve(inFace(eye.rim));
    const rim = rimAt ? new Float32Array(CURVE_SAMPLES) : null;
    let top = Infinity;
    let bottom = -Infinity;
    for (let i = 0; i < CURVE_SAMPLES; i += 1) {
      const x = start + ((end - start) * i) / (CURVE_SAMPLES - 1);
      const lash = upperAt(x);
      const height = opening(x);
      const fold = Math.min(foldAt(x), lash - 3);
      const brow = Math.min(browAt(x), fold - 3);
      const drop = lashDrop(x);
      // The rim of the lower lid disappears under the lashes.
      const tucked = 2.5 * scale * Math.min(1, height / (6 * scale));
      const outside = Math.min(1, Math.max(left - x, x - right, 0) / (10 * scale));
      curves.set([brow, fold, lash, lash + height], i * 4);
      travel.set([drop, foldDrop(x), Math.max(0, height - drop) + tucked, outside], i * 4);
      if (rim && rimAt) rim[i] = rimAt(x);
      top = Math.min(top, brow - BROW_REACH * scale);
      bottom = Math.max(bottom, lash + height, lash + drop);
    }
    const iris = toFace([eye.iris[0], eye.iris[1]]);
    const radius = eye.iris[2];
    const room = Math.min(iris[0] - radius - left, right - iris[0] - radius);
    return { curves, travel, rim, box: [start, end, top, bottom], iris: [iris[0], iris[1], radius, Math.max(2, room * 0.55)] };
  };

  const compileMouth = (mouth: PortraitMouth): MouthGeometry => {
    const line = inFace(mouth.line);
    const from = line[0]!;
    const to = line[line.length - 1]!;
    const at = smoothCurve(line);
    const samples = new Float32Array(CURVE_SAMPLES);
    for (let i = 0; i < CURVE_SAMPLES; i += 1) {
      samples[i] = at(from[0] + ((to[0] - from[0]) * i) / (CURVE_SAMPLES - 1));
    }
    const middle = (from[0] + to[0]) / 2;
    const half = (to[0] - from[0]) / 2;
    // Average over the middle, so that the small dip of the upper lip does not count.
    const height = (at(middle - half * 0.3) + at(middle) + at(middle + half * 0.3)) / 3;
    const slope = (to[1] - from[1]) / 2;
    const bend = (to[1] + from[1]) / 2 - height;
    const { inside, tongue, teeth } = mouth.colors;
    return {
      line: samples,
      span: [from[0], to[0], Math.max(8, toFace(mouth.lip)[1] - height), mouth.weight],
      arch: [height, slope, bend],
      colors: new Float32Array([...rgb(inside), ...rgb(tongue), ...rgb(teeth)]),
      open: mouth.open ?? 1,
    };
  };

  const compileFace = (face: PortraitFace): FaceGeometry => ({
    eyes: [compileEye(face.eyes[0], -1), compileEye(face.eyes[1], 1)],
    mouth: face.mouth ? compileMouth(face.mouth) : null,
  });

  const nose = toFace(landmarks.nose);
  const chin = toFace(landmarks.chin);
  const contour = smoothCurve(landmarks.shoulders);
  const shoulders = new Float32Array(SHOULDER_SAMPLES);
  for (let i = 0; i < SHOULDER_SAMPLES; i += 1) {
    shoulders[i] = contour((landmarks.canvas.width * i) / (SHOULDER_SAMPLES - 1));
  }
  const strands = new Float32Array(MAX_STRANDS * 4);
  const strandRadius = new Float32Array(MAX_STRANDS);
  landmarks.strands.forEach((strand, index) => {
    strands.set([...toFace(strand.root), ...toFace(strand.tip)], index * 4);
    strandRadius[index] = strand.radius;
  });

  return {
    ...compileFace(landmarks),
    frame: [origin[0], origin[1], cos, sin],
    nose,
    chin,
    neck: toFace(landmarks.neck),
    head: [
      nose[0] - toFace(landmarks.head.left)[0],
      toFace(landmarks.head.right)[0] - nose[0],
      nose[1] - toFace(landmarks.head.top)[1],
      (chin[1] - nose[1]) * 1.9,
    ],
    shoulders,
    strands,
    strandRadius,
    scale,
    stills: new Map(Object.entries(landmarks.stills ?? {}).map(([name, face]) => [name, compileFace(face)])),
  };
}
