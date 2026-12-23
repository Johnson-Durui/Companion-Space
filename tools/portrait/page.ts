/** Draws living portraits for `sheet.mjs`: the landmarks on the picture, a contact sheet, and a check of the resting frame. */
import { compilePortrait, parsePortrait } from "../../packages/avatar-engine/src/portrait-landmarks";
import type { PortraitEye, PortraitGeometry, PortraitLandmarks, PortraitPoint } from "../../packages/avatar-engine/src/portrait-landmarks";
import { PortraitMotion } from "../../packages/avatar-engine/src/portrait-motion";
import { PortraitRenderer, restPose } from "../../packages/avatar-engine/src/portrait-renderer";
import type { PortraitPose, PortraitView } from "../../packages/avatar-engine/src/portrait-renderer";
import type { LipSyncViseme } from "../../packages/avatar-engine/src/types";

interface Sitter {
  tutor: string;
  landmarks: PortraitLandmarks;
  geometry: PortraitGeometry;
  anchor: HTMLImageElement;
  renderer: PortraitRenderer;
  still: string;
}

let sitter: Sitter | null = null;

async function picture(url: string): Promise<HTMLImageElement> {
  const image = new Image();
  image.src = url;
  await image.decode();
  return image;
}

async function seat(tutor: string): Promise<Sitter> {
  if (sitter?.tutor === tutor) return sitter;
  sitter?.renderer.dispose();
  const pack = `/assets/avatars/packs/${tutor}`;
  const file = await fetch(`${pack}/portrait.json?${Date.now()}`);
  if (!file.ok) throw new Error(`There is no assets/avatars/packs/${tutor}/portrait.json.`);
  const landmarks = parsePortrait(await file.json());
  const geometry = compilePortrait(landmarks);
  const anchor = await picture(`${pack}/anchor.webp`);
  const renderer = await PortraitRenderer.create(geometry, landmarks.canvas, anchor);
  if (!renderer) throw new Error("This browser has no WebGL 2.");
  sitter = { tutor, landmarks, geometry, anchor, renderer, still: "" };
  return sitter;
}

function draw(who: Sitter, pose: Partial<PortraitPose>, view: PortraitView, width: number, height: number): HTMLCanvasElement {
  const { canvas } = who.renderer;
  canvas.width = width;
  canvas.height = height;
  who.renderer.draw({ ...restPose(), ...pose }, view);
  return canvas;
}

/** One picture of a tutor in a given pose, as a PNG address. */
async function shot(tutor: string, pose: Partial<PortraitPose>, view: PortraitView, width: number, height: number, still = ""): Promise<string> {
  const who = await seat(tutor);
  if (who.still !== still) {
    who.renderer.setStill(still ? await picture(`/assets/avatars/packs/${tutor}/stills/${still}.webp`) : null, who.geometry.stills.get(still) ?? null);
    who.still = still;
  }
  return draw(who, { still: still ? 1 : 0, ...pose }, view, width, height).toDataURL("image/png");
}

/** The mouth the tutor really makes for a loud, long vowel. */
function mouthFor(who: Sitter, viseme: LipSyncViseme): PortraitPose["mouth"] {
  const motion = new PortraitMotion(who.geometry, () => 0.5);
  const voiced = viseme !== "sil";
  for (let i = 0; i < 40; i += 1) {
    motion.hear({ rms: voiced ? 0.3 : 0, open: voiced ? 0.9 : 0, spread: 0, round: 0, sibilant: 0, viseme, voiced, emphasis: 0, audioTimeMs: i * 16, playing: true });
    motion.advance(1 / 60);
  }
  return { ...motion.pose.mouth };
}

function sheetOf(width: number, height: number) {
  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  const pen = canvas.getContext("2d")!;
  pen.fillStyle = "#fff";
  pen.fillRect(0, 0, width, height);
  const label = (text: string, x: number, y: number) => {
    pen.font = "20px sans-serif";
    pen.lineWidth = 4;
    pen.strokeStyle = "#fff";
    pen.strokeText(text, x + 8, y + 26);
    pen.fillStyle = "#c00";
    pen.fillText(text, x + 8, y + 26);
  };
  return { canvas, pen, label };
}

/** Rest, blink, glances, turns, a nod and six mouths, then eyes and mouth from close by. */
async function sheet(tutor: string): Promise<string> {
  const who = await seat(tutor);
  const { geometry, landmarks } = who;
  const s = geometry.scale;
  const eyes = (closed: number, lookX = 0): PortraitPose["eyes"] => [{ closed, lookX, lookY: 0 }, { closed, lookX, lookY: 0 }];
  const turned = (yaw: number, pitch = 0): Partial<PortraitPose> => ({ yaw: yaw * s, pitch: pitch * s, headX: 0.27 * yaw * s, headY: 0.35 * pitch * s });
  const glance = Math.min(geometry.eyes[0].iris[3], geometry.eyes[1].iris[3], 7 * s);
  const poses: [string, Partial<PortraitPose>][] = [
    ["rest", {}],
    ["blink, half", { eyes: eyes(0.5) }],
    ["blink, closed", { eyes: eyes(1) }],
    ["looks left", { eyes: eyes(0, -glance) }],
    ["looks right", { eyes: eyes(0, glance) }],
    ["turned left", turned(-13)],
    ["turned right", turned(13)],
    ["nod", turned(0, 5)],
    ...(["aa", "ee", "ih", "oh", "ou", "fv"] as const).map((viseme): [string, Partial<PortraitPose>] => [viseme, { mouth: mouthFor(who, viseme) }]),
  ];
  const CELL = 432;
  const [left, right] = [landmarks.eyes[0].iris, landmarks.eyes[1].iris];
  const apart = Math.hypot(right[0] - left[0], right[1] - left[1]);
  const middle = 0.5 * (left[0] + right[0]);
  const head: PortraitView = [middle - 1.45 * apart, 0.5 * (left[1] + right[1]) - 1.15 * apart, 2.9 * apart, 2.9 * apart];
  const [eyesAt, mouthsAt] = [3 * CELL, 3 * CELL + (5 * CELL) / 9 + 4];
  const { canvas, pen, label } = sheetOf(5 * CELL, mouthsAt + CELL / 1.5);
  poses.forEach(([name, pose], i) => {
    const [x, y] = [(i % 5) * CELL, Math.floor(i / 5) * CELL];
    pen.drawImage(draw(who, pose, head, CELL, CELL), x, y);
    label(name, x, y);
  });
  const near = (centre: PortraitPoint, wide: number, ratio: number): PortraitView => [centre[0] - wide / 2, centre[1] - wide / ratio / 2, wide, wide / ratio];
  const both = near([middle, 0.5 * (left[1] + right[1])], 1.9 * apart, 3);
  const lips = near([landmarks.mouth.lip[0], landmarks.mouth.lip[1] - 0.05 * apart], 1.1 * apart, 1.5);
  [0, 0.5, 1].forEach((closed, i) => {
    pen.drawImage(draw(who, { eyes: eyes(closed) }, both, (5 * CELL) / 3, (5 * CELL) / 9), (i * 5 * CELL) / 3, eyesAt);
    label(["open", "half", "closed"][i]!, (i * 5 * CELL) / 3, eyesAt);
  });
  (["sil", "aa", "ih", "oh", "ou"] as const).forEach((viseme, i) => {
    pen.drawImage(draw(who, { mouth: mouthFor(who, viseme) }, lips, CELL, CELL / 1.5), i * CELL, mouthsAt);
    label(viseme, i * CELL, mouthsAt);
  });
  return canvas.toDataURL("image/png");
}

/** The measured points and lines on the untouched picture, whole and enlarged. */
async function marks(tutor: string): Promise<string> {
  const { landmarks, anchor } = await seat(tutor);
  const { width, height } = landmarks.canvas;
  const { canvas, pen, label } = sheetOf(width + 1500, height);
  const line = (points: readonly PortraitPoint[], color: string, place: (p: PortraitPoint) => [number, number]) => {
    pen.strokeStyle = pen.fillStyle = color;
    pen.lineWidth = 1.5;
    pen.beginPath();
    points.forEach((point, i) => pen[i ? "lineTo" : "moveTo"](...place(point)));
    pen.stroke();
    for (const point of points) {
      const [x, y] = place(point);
      pen.beginPath();
      pen.arc(x, y, 3, 0, 7);
      pen.fill();
    }
  };
  pen.drawImage(anchor, 0, 0, width, height);
  const same = (p: PortraitPoint): [number, number] => [p[0], p[1]];
  const { head } = landmarks;
  line([head.left, head.top, head.right], "#e60", same);
  line([landmarks.nose, landmarks.chin, landmarks.neck], "#06f", same);
  line(landmarks.shoulders, "#0a0", same);
  for (const strand of landmarks.strands) line([strand.root, strand.tip], "#c0c", same);

  const enlarged = (points: readonly PortraitPoint[], top: number, tall: number, body: (place: (p: PortraitPoint) => [number, number], zoom: number) => void) => {
    const xs = points.map((p) => p[0]);
    const ys = points.map((p) => p[1]);
    const [x0, x1, y0, y1] = [Math.min(...xs) - 14, Math.max(...xs) + 14, Math.min(...ys) - 14, Math.max(...ys) + 14];
    const zoom = Math.min(1480 / (x1 - x0), tall / (y1 - y0));
    pen.imageSmoothingQuality = "high";
    pen.drawImage(anchor, x0, y0, x1 - x0, y1 - y0, width + 20, top, (x1 - x0) * zoom, (y1 - y0) * zoom);
    body((p) => [width + 20 + (p[0] - x0) * zoom, top + (p[1] - y0) * zoom], zoom);
  };
  const eye = (name: string, { upper, lower, fold, brow, iris, rim }: PortraitEye, top: number) => {
    enlarged([...upper, ...lower, ...fold, ...brow], top, 640, (place, zoom) => {
      line(brow, "#a0f", place);
      line(fold, "#0a0", place);
      line(upper, "#e00", place);
      line(lower, "#06f", place);
      if (rim) line(rim, "#e90", place);
      pen.strokeStyle = "#0bb";
      pen.beginPath();
      pen.arc(...place([iris[0], iris[1]]), iris[2] * zoom, 0, 7);
      pen.stroke();
    });
    label(name, width + 20, top);
  };
  eye("left eye", landmarks.eyes[0], 0);
  eye("right eye", landmarks.eyes[1], 650);
  const { mouth } = landmarks;
  enlarged([...mouth.line, mouth.lip], 1300, height - 1300, (place) => {
    line(mouth.line, "#e00", place);
    line([mouth.lip], "#06f", place);
  });
  label("mouth", width + 20, 1300);
  return canvas.toDataURL("image/png");
}

/** Largest difference between the resting frame and the portrait, in steps of 255. */
async function difference(tutor: string): Promise<number> {
  const who = await seat(tutor);
  const { width, height } = who.landmarks.canvas;
  const read = (source: CanvasImageSource) => {
    const canvas = document.createElement("canvas");
    canvas.width = width;
    canvas.height = height;
    const pen = canvas.getContext("2d", { willReadFrequently: true })!;
    pen.drawImage(source, 0, 0);
    return pen.getImageData(0, 0, width, height).data;
  };
  const drawn = read(draw(who, {}, [0, 0, width, height], width, height));
  const painted = read(who.anchor);
  return drawn.reduce((most, value, i) => Math.max(most, Math.abs(value - painted[i]!)), 0);
}

Object.assign(window, { portrait: { shot, sheet, marks, difference } });
