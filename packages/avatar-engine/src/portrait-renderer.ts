/**
 * Draws a portrait through a smooth warp: one picture, one rectangle, one fragment shader.
 *
 * For every pixel of the canvas the shader asks which point of the untouched picture belongs
 * there. Nothing is cut out of the picture. The inside of an open mouth is the only thing painted.
 */
import {
  BROW_REACH,
  CURVE_SAMPLES,
  MAX_STRANDS,
  SHOULDER_SAMPLES,
  type EyeGeometry,
  type FaceGeometry,
  type MouthGeometry,
  type PortraitGeometry,
} from "./portrait-landmarks";

export interface EyePose {
  /** 0 as painted, 1 closed. */
  closed: number;
  /** Shift of the iris in pixels of the picture. */
  lookX: number;
  lookY: number;
}

export interface MouthPose {
  /** How far the upper lip rises and the lower lip drops, in pixels of the picture. */
  rise: number;
  drop: number;
  /** Width of the mouth compared to the painted one. */
  width: number;
  /** 0 pointed corners, 1 round like an o. */
  round: number;
  /** How much of the upper teeth shows, 0 to 1. */
  teeth: number;
  /** How far the chin follows, in pixels of the picture. */
  jaw: number;
}

/** One moment of the portrait. The rest pose draws the picture exactly as it is. */
export interface PortraitPose {
  /** How far the shoulders have risen, in pixels of the picture. */
  breath: number;
  /** Shift of the whole head. */
  headX: number;
  headY: number;
  /** Shift of the nose against the outline of the head: the turn and the nod. */
  yaw: number;
  pitch: number;
  /** Tilt around the neck in radians. */
  roll: number;
  /** Shift of the tip of every strand, x and y in turn. */
  strands: Float32Array;
  eyes: readonly [EyePose, EyePose];
  mouth: MouthPose;
  /** Share of the expression still laid over the portrait, 0 to 1. */
  still: number;
}

export function restPose(): PortraitPose {
  return {
    breath: 0,
    headX: 0,
    headY: 0,
    yaw: 0,
    pitch: 0,
    roll: 0,
    strands: new Float32Array(MAX_STRANDS * 2),
    eyes: [
      { closed: 0, lookX: 0, lookY: 0 },
      { closed: 0, lookX: 0, lookY: 0 },
    ],
    mouth: { rise: 0, drop: 0, width: 1, round: 0, teeth: 0, jaw: 0 },
    still: 0,
  };
}

/** Part of the picture to draw: left, top, width, height in its pixels. */
export type PortraitView = readonly [x: number, y: number, width: number, height: number];

/** The rectangle is drawn in tiles, so that clothes and background do not pay for eyes, mouth and hair. */
const TILES = [18, 32] as const;
const FACE_PART = 1 << MAX_STRANDS;

const VERTEX_SHADER = `#version 300 es
precision highp float;
precision highp int;

uniform vec4 uView;
uniform vec2 uSize;
uniform float uScale;
uniform vec4 uFrame;
uniform vec2 uNose;
uniform vec2 uChin;
uniform vec4 uStrands[${MAX_STRANDS}];
uniform vec3 uSway[${MAX_STRANDS}];
uniform float uBreath;
uniform vec2 uShift;
uniform vec2 uTurn;
uniform float uRoll;
uniform vec4 uEyeBox[4];
uniform bool uHasMouth[2];
uniform vec4 uMouthSpan[2];

out vec2 vPoint;
flat out int vParts;            // one bit for each strand that can reach the tile, one for eyes and mouth

const vec2 TILES = vec2(${TILES[0].toFixed(1)}, ${TILES[1].toFixed(1)});

bool meets(vec2 middle, vec2 around, vec2 low, vec2 high) {
  return all(greaterThan(middle + around, low)) && all(lessThan(middle - around, high));
}

void main() {
  vec2 tile = vec2(gl_InstanceID % ${TILES[0]}, gl_InstanceID / ${TILES[0]});
  vec2 at = (tile + vec2(gl_VertexID & 1, gl_VertexID >> 1)) / TILES;
  vPoint = uView.xy + at * uView.zw;
  gl_Position = vec4(at.x * 2.0 - 1.0, 1.0 - at.y * 2.0, 0.0, 1.0);

  // The tile in the frame of the face, with room for the furthest way a pixel can be moved.
  vec2 p = uView.xy + (tile + 0.5) / TILES * uView.zw - uFrame.xy;
  vec2 middle = vec2(p.x * uFrame.z + p.y * uFrame.w, p.y * uFrame.z - p.x * uFrame.w);
  float room = 0.5 * length(uView.zw / TILES) + 1.1 * abs(uBreath) + length(uShift) + 1.2 * length(uTurn) + abs(uRoll) * uSize.y + 2.0;
  vParts = 0;
  for (int i = 0; i < ${MAX_STRANDS}; i++) {
    if (uSway[i].z <= 0.0) continue;
    vec2 axis = uStrands[i].zw - uStrands[i].xy;
    vec2 to = middle - uStrands[i].xy;
    if (distance(to, axis * clamp(dot(to, axis) / dot(axis, axis), 0.0, 1.0)) < room + uSway[i].z) vParts |= 1 << i;
    room += length(uSway[i].xy);
  }
  for (int i = 0; i < 4; i++) {
    if (meets(middle, vec2(room), uEyeBox[i].xz, uEyeBox[i].yw + vec2(0.0, 75.0 * uScale))) vParts |= ${FACE_PART};
  }
  for (int i = 0; i < 2; i++) {
    float centre = 0.5 * (uMouthSpan[i].x + uMouthSpan[i].y);
    float side = max(0.95 * (uMouthSpan[i].y - uMouthSpan[i].x), 230.0 * uScale);
    if (uHasMouth[i] && meets(middle, vec2(room), vec2(centre - side, uNose.y), vec2(centre + side, uChin.y + 96.0 * uScale))) vParts |= ${FACE_PART};
  }
}`;

const FRAGMENT_SHADER = `#version 300 es
precision highp float;
precision highp int;
precision highp sampler2D;

in vec2 vPoint;
flat in int vParts;
out vec4 color;

uniform sampler2D uPortrait;
uniform sampler2D uStill;
uniform sampler2D uCurves;      // rows of samples: two for each eye, one for mouth and glasses; portrait first, then still
uniform vec2 uSize;             // of the picture
uniform float uPixel;           // size of a canvas pixel, in pixels of the picture
uniform float uLod;
uniform float uScale;

uniform vec4 uFrame;            // point between the eyes, cosine and sine of the tilt of the face
uniform vec2 uNose;
uniform vec2 uChin;
uniform vec2 uNeck;
uniform vec4 uHead;             // nose to edge of the head: left, right, top, bottom
uniform float uShoulders[${SHOULDER_SAMPLES}];
uniform vec4 uStrands[${MAX_STRANDS}];       // root, tip
uniform vec3 uSway[${MAX_STRANDS}];          // shift of the tip, radius

uniform float uBreath;
uniform vec2 uShift;
uniform vec2 uTurn;
uniform float uRoll;
uniform float uMix;

uniform vec4 uEyeBox[4];        // left, right, top, bottom
uniform vec3 uIris[4];
uniform vec3 uLook[4];          // closed, shift of the iris
uniform bool uHasMouth[2];
uniform vec4 uMouthSpan[2];     // left, right, height of the lower lip, weight of the closed line
uniform vec3 uMouthArch[2];
uniform vec3 uMouthColors[6];   // inside, tongue, teeth
uniform vec4 uMouth[2];         // rise, drop, width, round
uniform vec2 uMouthMore[2];     // teeth, jaw

float ease(float t) { return t * t * (3.0 - 2.0 * t); }

vec2 toFace(vec2 p) {
  p -= uFrame.xy;
  return vec2(p.x * uFrame.z + p.y * uFrame.w, p.y * uFrame.z - p.x * uFrame.w);
}

vec3 pick(sampler2D picture, vec2 q) {
  vec2 p = uFrame.xy + vec2(q.x * uFrame.z - q.y * uFrame.w, q.x * uFrame.w + q.y * uFrame.z);
  return textureLod(picture, p / uSize, uLod).rgb;
}

vec4 curveAt(int row, float along) {
  float at = clamp(along, 0.0, 1.0) * ${(CURVE_SAMPLES - 1).toFixed(1)};
  int i = min(int(at), ${CURVE_SAMPLES - 2});
  return mix(texelFetch(uCurves, ivec2(i, row), 0), texelFetch(uCurves, ivec2(i + 1, row), 0), at - float(i));
}

// The chest rises; the head, the frame and the bottom edge of the picture stay.
vec2 breathe(vec2 p) {
  float at = clamp(p.x / uSize.x, 0.0, 1.0) * ${(SHOULDER_SAMPLES - 1).toFixed(1)};
  int i = min(int(at), ${SHOULDER_SAMPLES - 2});
  float contour = mix(uShoulders[i], uShoulders[i + 1], at - float(i));
  float above = smoothstep(contour - 130.0 * uScale, contour + 40.0 * uScale, p.y);
  float below = 1.0 - smoothstep(contour + 0.3 * (uSize.y - contour), uSize.y, p.y);
  float side = p.x / uSize.x * 2.0 - 1.0;
  float widen = 0.42 * side * (1.0 - side * side);
  return p + uBreath * above * below * vec2(-widen, 1.0);
}

// The head tilts and shifts as one piece around the neck. Its middle moves against its outline.
vec2 turnHead(vec2 q) {
  vec2 from = q - uNose;
  float edge = length(from / vec2(from.x < 0.0 ? uHead.x : uHead.y, from.y < 0.0 ? uHead.z : uHead.w));
  float held = (1.0 - smoothstep(0.96, 1.7, edge)) * (1.0 - smoothstep(uChin.y, uNeck.y, q.y));
  float angle = -uRoll * held;
  float s = sin(angle);
  float c = cos(angle);
  vec2 arm = q - uNeck;
  q = uNeck + vec2(arm.x * c - arm.y * s, arm.x * s + arm.y * c) - uShift * held;

  from = q - uNose;
  edge = length(from / vec2(from.x < 0.0 ? uHead.x : uHead.y, from.y < 0.0 ? uHead.z : uHead.w));
  float depth = max(0.0, 1.0 - edge * edge);
  depth *= sqrt(depth);
  float tip = 0.14 * exp(-dot(from, from) / (1800.0 * uScale * uScale));
  return q - uTurn * (depth + tip);
}

vec2 swayStrands(vec2 q) {
  vec2 moved = q;
  for (int i = 0; i < ${MAX_STRANDS}; i++) {
    if ((vParts & (1 << i)) == 0) continue;
    float radius = uSway[i].z;
    vec2 root = uStrands[i].xy;
    vec2 axis = uStrands[i].zw - root;
    float along = clamp(dot(q - root, axis) / dot(axis, axis), 0.0, 1.0);
    float apart = distance(q, root + axis * along);
    moved -= uSway[i].xy * along * along * (1.0 - smoothstep(radius * 0.35, radius, apart));
  }
  return moved;
}

// A narrow strip of skin that grows would show every hair and lash in it as a long streak. What
// grows a lot is filled with the skin of its surroundings, the bright parts counting most.
vec3 grownSkin(sampler2D picture, int row, vec4 box, float x, float v) {
  vec3 sum = vec3(0.0);
  float weight = 0.0;
  for (int k = -4; k <= 4; k++) {
    float side = x + float(k) * 4.5 * uScale;
    vec4 at = curveAt(row, (side - box.x) / (box.y - box.x));
    vec3 skin = pick(picture, vec2(side, mix(at.x, at.y, v)));
    float light = dot(skin, vec3(0.299, 0.587, 0.114));
    float share = (1.0 - abs(float(k)) / 5.5) * light * light * light;
    sum += share * skin;
    weight += share;
  }
  return sum / max(weight, 1e-4);
}

vec3 paintEye(sampler2D picture, int index, int row, vec2 q) {
  vec4 box = uEyeBox[index];
  float along = (q.x - box.x) / (box.y - box.x);
  vec4 at = curveAt(row, along);
  float brow = at.x, fold = at.y, lash = at.z, lid = at.w;
  vec4 travel = curveAt(row + 1, along) * vec4(vec3(uLook[index].x), 1.0);
  float drop = travel.x;
  float lift = travel.z;

  // Upper lid: the lashes travel down as they are, the skin between them and the brow stretches.
  // The brow sinks a little with it.
  vec2 upper = vec2(q.x, q.y - drop);
  float band = max(fold, lash - 11.0 * uScale);
  float sink = 0.13 * travel.y;
  float grown = 0.0;
  if (q.y < brow + sink) {
    upper.y = q.y - sink * smoothstep(brow - ${BROW_REACH.toFixed(1)} * uScale, brow + sink, q.y);
  } else if (q.y < fold + travel.y) {
    float u = clamp((q.y - brow - sink) / (fold - brow + travel.y - sink), 0.0, 1.0);
    upper.y = q.y - mix(sink, travel.y, mix(u, ease(u), 0.25));
    grown = smoothstep(1.5, 4.0, 1.0 + (travel.y - sink) / max(0.5, fold - brow))
      * smoothstep(0.0, 1.6, q.y - brow - sink) * smoothstep(0.0, 1.6, fold + travel.y - q.y);
  } else if (q.y < band + drop) {
    float u = (q.y - fold - travel.y) / max(0.5, band - fold + drop - travel.y);
    upper.y = q.y - mix(travel.y, drop, clamp(u, 0.0, 1.0));
  }

  // The last row of the lashes already holds some of the eyeball; it stays behind.
  float edge = lash + drop - 1.5 * uScale * uLook[index].x;

  // Lower lid: comes up to meet the lashes, and most of the skin that follows is that next to it.
  // Outside the corners the skin below simply gives way.
  float rim = lid - lift;
  vec2 lower = q;
  float below_ = 1.0 - clamp((q.y - rim) / (22.0 * uScale + 2.7 * lift), 0.0, 1.0);
  lower.y += lift * below_ * below_ * below_ * (4.0 - 3.0 * below_);
  lower.y -= travel.w * drop * (1.0 - smoothstep(0.0, 8.0 * uScale + 2.4 * drop, q.y - edge));

  // Eyeball: the iris moves as one piece, the white gives way towards the corners. What the lids
  // throw on the white, their shadow, stays with the lids.
  vec3 iris = uIris[index];
  vec2 look = uLook[index].yz;
  float aside = q.x - iris.x - look.x;
  float reach = aside < 0.0 ? iris.x + look.x - iris.z - box.x : box.y - iris.x - look.x - iris.z;
  float slide = 1.0 - smoothstep(0.0, 1.0, (abs(aside) - iris.z - 1.0) / max(4.0, reach - 22.0 * uScale));
  vec2 ball = q - look * slide;
  vec4 there = curveAt(row, (ball.x - box.x) / (box.y - box.x));
  float open = max(0.001, lid - lash);
  float height = clamp((q.y - lash) / open, 0.0, 1.0);
  float white = smoothstep(0.0, 9.0 * uScale, abs(aside) - iris.z);
  ball.y = mix(clamp(ball.y, min(there.z + 1.5, there.w), max(there.w - 1.5, there.z)), mix(there.z, there.w, height), white);

  float inside = smoothstep(0.0, 2.5, q.y - lash) * smoothstep(0.0, 2.5, lid - q.y);
  vec3 eyeball = mix(pick(picture, q), pick(picture, ball), inside);
  eyeball *= 1.0 - 0.3 * smoothstep(0.0, 8.0, drop) * exp(-max(0.0, q.y - edge) / (5.0 * uScale));

  float half_ = 0.6 * uPixel;
  // Where the white fades into the skin without a line, above all in the inner corner, the lid
  // brings that transition along.
  float fade = white * min(7.0 * uScale, 0.6 * max(0.0, rim - edge)) * smoothstep(0.0, 3.0 * uScale, lift);
  vec3 below = mix(eyeball, pick(picture, lower), smoothstep(rim - half_ - fade, rim + half_, q.y));
  // Glasses stay where they are. Where their rim runs over the lid, what lies below it takes its
  // place on the moving lid.
  float glass = curveAt(index / 2 * 5 + 4, along)[1 + index % 2];
  float thick = 2.2 * uScale;
  vec3 above = pick(picture, upper);
  float hidden = smoothstep(0.0, thick, drop) * (1.0 - smoothstep(0.9 * thick, 1.5 * thick, abs(upper.y - glass)));
  if (hidden > 0.0) above = mix(above, pick(picture, vec2(q.x, glass + 1.5 * thick)), hidden);
  if (grown > 0.0) {
    float v = clamp((upper.y - brow) / max(0.5, fold - brow), 0.0, 1.0);
    vec3 skin = grownSkin(picture, row, box, q.x, v);
    // A strand of hair across the lid stands out from the skin well inside the strip; it stays.
    float inner = smoothstep(2.0, 5.0, min(v, 1.0 - v) * (fold - brow) / uScale);
    float strand = smoothstep(0.06, 0.2, abs(dot(skin - above, vec3(0.299, 0.587, 0.114))));
    above = mix(above, skin, grown * (1.0 - inner * strand));
  }
  vec3 result = mix(above, below, smoothstep(edge - half_, edge + half_, q.y));
  if (abs(q.y - glass) < thick) result = mix(pick(picture, q), result, smoothstep(0.4 * thick, thick, abs(q.y - glass)));
  return result;
}

vec3 paintMouth(sampler2D picture, int face, int row, vec2 q) {
  vec4 span = uMouthSpan[face];
  vec4 shape = uMouth[face];
  vec3 arch = uMouthArch[face];
  float jaw = uMouthMore[face].y;
  float middle = 0.5 * (span.x + span.y);
  float halfWidth = 0.5 * (span.y - span.x);

  // Narrower, wider or rounder: the corners slide, the cheeks give way.
  float x = q.x - middle;
  float y = q.y;
  // The lower lip narrows with them, the line of the jaw next to it hardly moves.
  float lips = y < arch.x ? 0.0 : 0.2 * (span.z + shape.y);
  float near = 1.0 - smoothstep(0.0, 1.0, (abs(y - arch.x) - lips) / ((y < arch.x ? 42.0 : 57.0) * uScale));
  float width = mix(1.0, shape.z, near);
  float outer = halfWidth * 1.9;
  float corner = halfWidth * width;
  float away = abs(x);
  float beyond = clamp((away - corner) / (outer - corner), 0.0, 1.0);
  away = away < corner ? away / width : away + (halfWidth - corner) * (1.0 - beyond) * (1.0 - beyond);
  float t = sign(x) * away / halfWidth;
  y += shape.w * arch.z * min(t * t, 1.0) * near * (1.0 - ease(beyond));

  float line = curveAt(row, 0.5 + 0.5 * t).x;
  float smoothLine = arch.x + arch.y * t + arch.z * t * t;
  // Round lips open only as far as their painted part goes, not to the ends of the drawn line.
  float reach = mix(0.975, 0.86, shape.w);
  float bow = max(0.0, 1.0 - t * t / (reach * reach));
  bow = mix(bow, sqrt(bow), shape.w);
  // Once open, the lips no longer follow every bend of the closed line.
  float parted = step(abs(t), 1.0) * smoothstep(0.0, 9.0 * uScale, shape.x + shape.y);
  float top = mix(line, smoothLine, parted * shape.w) - shape.x * bow;
  float bottom = max(top, mix(line, smoothLine, parted) + shape.y * bow);

  // The lips keep their own drawing; only the edge itself follows the shape of the opening. The
  // drawn line of the closed mouth parts with them, so its colour and weight stay those of the
  // portrait. On rounder lips it gets shorter from its ends inwards, and at last it is gone.
  float gap = bottom - top;
  float ownLine = 0.25 * span.w * smoothstep(0.0, 3.0 * span.w, gap);
  vec2 source = vec2(middle + t * halfWidth, y);
  float hidden = mix(1.2 * span.w, 8.0 * uScale, smoothstep(0.45, 0.82, abs(t))) * (1.0 - smoothstep(1.1, 1.3, abs(t)));
  float beside;
  if (y < 0.5 * (top + bottom)) {
    float s = max(0.0, top - y);
    float way = mix(line + ownLine - top, shape.x * bow, smoothstep(0.0, 10.0 * uScale, s));
    source.y = top - s + way * (1.0 - smoothstep(0.0, 1.0, s / (0.72 * (line - uNose.y))));
    beside = -max(0.0, hidden * (1.0 - smoothstep(0.0, 16.0 * uScale, s)) - s);
  } else {
    // The lip drops as one piece; between lip and chin its way shortens to that of the jaw.
    float s = max(0.0, y - bottom);
    float side = 1.0 - smoothstep(0.35, 1.0, abs(q.x - uChin.x) / (190.0 * uScale));
    float toChin = uChin.y - line;
    float way = mix(bottom - line, shape.y * bow, smoothstep(0.0, 10.0 * uScale + 2.0 * abs(line - smoothLine), s));
    way = mix(way, jaw * side, smoothstep(span.z + 2.0, 0.92 * toChin, s));
    source.y = bottom + s - way * (1.0 - smoothstep(uChin.y - 4.0, uChin.y + 95.0 * uScale, y));
    beside = max(0.0, hidden * (1.0 - smoothstep(0.0, 16.0 * uScale, s)) - s);
  }
  vec3 skin = pick(picture, source);
  float ends = mix(1.16, 0.74, smoothstep(0.1, 0.6, shape.w));
  float gone = max(smoothstep(0.45, 0.75, shape.w), smoothstep(ends, ends + 0.14, abs(t)));
  if (gone > 0.0 && beside != 0.0) skin = mix(skin, pick(picture, source + vec2(0.0, beside)), gone);
  if (gap < 0.05) return skin;

  // The inside, the way the illustrators paint it: teeth above, the tongue below in their shadow,
  // and the dark only towards the corners.
  int at = face * 3;
  vec3 tongue = uMouthColors[at + 1];
  vec3 dark = mix(uMouthColors[at], tongue, 0.15 * shape.w);
  float show = uMouthMore[face].x;
  float tall = shape.x + shape.y;
  float teethEnd = max(0.0, 1.0 - (t / 0.86) * (t / 0.86));
  // Their edge ignores the small bends of the drawn line.
  float bite = 0.5 * min(line, smoothLine);
  for (float side = -1.0; side < 2.0; side += 2.0) {
    float next = clamp(t + 0.3 * side, -1.0, 1.0);
    bite += 0.25 * (min(curveAt(row, 0.5 + 0.5 * next).x, arch.x + arch.y * next + arch.z * next * next) + arch.y * (t - next) + arch.z * (t * t - next * next));
  }
  float teethLow = bite - shape.x * bow + show * min(0.42 * tall, 8.5 * uScale) * pow(teethEnd, 0.6);
  float below = max(top, teethLow);
  float across = t / (reach * mix(0.9, 0.96, shape.w));
  float tongueTop = bottom - gap * mix(1.12, 0.62, shape.w) * sqrt(max(0.0, 1.0 - across * across));
  float shadow = 1.0 - smoothstep(0.12, 0.52, (y - max(below, tongueTop)) / max(1.0, bottom - below));
  vec3 inside = mix(tongue, mix(dark, tongue, 0.55), shadow);
  inside = mix(dark, inside, smoothstep(-1.0 * uScale, 2.0 * uScale, y - tongueTop) * (1.0 - smoothstep(0.86, 1.0, abs(across))));
  // Lips that hardly part show no more than a slightly stronger line.
  inside = mix(dark, inside, smoothstep(1.5, 7.0, gap / uScale));

  float half_ = 0.6 * uPixel + 0.25;
  float teeth = (1.0 - smoothstep(teethLow - half_, teethLow + half_, y)) * smoothstep(0.0, 0.2, teethEnd) * smoothstep(0.0, 0.15, show) * smoothstep(3.0, 7.0, gap / uScale);
  inside = mix(inside, uMouthColors[at + 2] * (0.88 + 0.12 * smoothstep(0.0, 4.0 * uScale, y - top)), teeth);

  float soft = 0.6 * uPixel + 0.15;
  vec3 result = mix(skin, inside, smoothstep(-soft, soft, y - top) * smoothstep(-soft, soft, bottom - y));

  // Where the drawn line fades or is hidden, a thin one still marks the edge of the opening.
  float aside = smoothstep(0.3, 0.9, abs(t));
  float fade = 0.8 + 0.5 * uPixel;
  float thin = mix(0.3, 0.12, shape.w) * span.w;
  float above = (1.0 - smoothstep(thin, thin + fade, top - y)) * step(y, top + 0.5);
  float under = (1.0 - smoothstep(thin, thin + fade, y - bottom)) * step(bottom - 0.5, y);
  float ink = max(above * mix(0.3, 0.5, aside), under * mix(0.12, 0.5, aside));
  ink = max(ink, 0.8 * shape.w * max(above, under));
  ink = max(ink, (1.0 - smoothstep(0.2, 0.2 + fade, abs(y - teethLow))) * mix(0.15, 0.5, aside) * step(0.02, show * teethEnd) * step(y, bottom));
  return mix(result, dark, ink * smoothstep(0.5, 4.0, gap) * step(abs(t), 1.0));
}

vec3 paintFace(sampler2D picture, int face, vec2 q) {
  for (int side = 0; side < 2; side++) {
    int index = face * 2 + side;
    vec4 box = uEyeBox[index];
    if (q.x > box.x && q.x < box.y && q.y > box.z && q.y < box.w + 75.0 * uScale && uLook[index] != vec3(0.0)) {
      return paintEye(picture, index, face * 5 + side * 2, q);
    }
  }
  if (uHasMouth[face] && uMouth[face] != vec4(0.0, 0.0, 1.0, 0.0)) {
    vec4 span = uMouthSpan[face];
    float middle = 0.5 * (span.x + span.y);
    if (abs(q.x - middle) < max(0.95 * (span.y - span.x), 230.0 * uScale) && q.y > uNose.y && q.y < uChin.y + 96.0 * uScale) {
      return paintMouth(picture, face, face * 5 + 4, q);
    }
  }
  return pick(picture, q);
}

void main() {
  vec2 q = turnHead(toFace(breathe(vPoint)));
  if ((vParts & ${FACE_PART - 1}) != 0) q = swayStrands(q);
  bool face = (vParts & ${FACE_PART}) != 0;
  vec3 result = vec3(0.0);
  if (uMix < 1.0) result += (1.0 - uMix) * (face ? paintFace(uPortrait, 0, q) : pick(uPortrait, q));
  if (uMix > 0.0) result += uMix * (face ? paintFace(uStill, 1, q) : pick(uStill, q));
  color = vec4(result, 1.0);
}`;

const UNIFORMS = [
  "uView", "uPortrait", "uStill", "uCurves", "uSize", "uPixel", "uLod", "uScale", "uFrame", "uNose", "uChin", "uNeck",
  "uHead", "uShoulders", "uStrands", "uSway", "uBreath", "uShift", "uTurn", "uRoll", "uMix", "uEyeBox", "uIris", "uLook",
  "uHasMouth", "uMouthSpan", "uMouthArch", "uMouthColors", "uMouth", "uMouthMore",
] as const;
type UniformName = (typeof UNIFORMS)[number];

const CURVE_ROWS = 10;
/** Height of the glasses of a face that wears none: far above the picture. */
const NO_RIM = -1e5;

function compile(gl: WebGL2RenderingContext, type: number, source: string): WebGLShader {
  const shader = gl.createShader(type)!;
  gl.shaderSource(shader, source);
  gl.compileShader(shader);
  return shader;
}

interface Surface {
  canvas: HTMLCanvasElement;
  gl: WebGL2RenderingContext;
  program: WebGLProgram;
}

/** Owns the WebGL objects of one portrait. */
export class PortraitRenderer {
  /** The surface of the last portrait waits for the next one: a new context and program cost time and memory. */
  private static spare: Surface | null = null;

  private program: WebGLProgram | null = null;
  private vertices: WebGLVertexArrayObject | null = null;
  private portrait: WebGLTexture | null = null;
  private still: WebGLTexture | null = null;
  private curves: WebGLTexture | null = null;
  private uniforms = {} as Record<UniformName, WebGLUniformLocation | null>;
  private readonly curveData = new Float32Array(CURVE_SAMPLES * 4 * CURVE_ROWS);
  private stillFace: FaceGeometry | null = null;
  private dropped = false;
  private readonly sway = new Float32Array(MAX_STRANDS * 3);
  private readonly look = new Float32Array(12);
  private readonly mouth = new Float32Array(8);
  private readonly mouthMore = new Float32Array(4);

  private constructor(
    readonly canvas: HTMLCanvasElement,
    private readonly gl: WebGL2RenderingContext,
    private readonly geometry: PortraitGeometry,
    private readonly size: { width: number; height: number },
  ) {}

  /** Null when the browser cannot draw it; the caller then keeps showing the plain picture. */
  static async create(
    geometry: PortraitGeometry,
    size: { width: number; height: number },
    picture: TexImageSource,
  ): Promise<PortraitRenderer | null> {
    const spare = PortraitRenderer.spare?.gl.isContextLost() ? null : PortraitRenderer.spare;
    PortraitRenderer.spare = null;
    const canvas = spare?.canvas ?? document.createElement("canvas");
    const gl =
      spare?.gl ??
      canvas.getContext("webgl2", {
        alpha: false,
        antialias: false,
        depth: false,
        stencil: false,
        powerPreference: "low-power",
      });
    if (!gl) return null;
    const renderer = new PortraitRenderer(canvas, gl, geometry, size);
    renderer.program = spare?.program ?? null;
    if (await renderer.build(picture)) return renderer;
    renderer.dispose();
    return null;
  }

  /** After the browser has given a lost context back, nothing of what it held is left. */
  rebuild(picture: TexImageSource): Promise<boolean> {
    this.program = null;
    return this.build(picture);
  }

  private async compileProgram(): Promise<WebGLProgram | null> {
    const { gl } = this;
    const program = gl.createProgram();
    const vertex = compile(gl, gl.VERTEX_SHADER, VERTEX_SHADER);
    const fragment = compile(gl, gl.FRAGMENT_SHADER, FRAGMENT_SHADER);
    gl.attachShader(program, vertex);
    gl.attachShader(program, fragment);
    gl.linkProgram(program);
    // A first compilation can take a second. Asking for the result too early would freeze the page.
    const parallel = gl.getExtension("KHR_parallel_shader_compile");
    while (parallel && !gl.isContextLost() && !gl.getProgramParameter(program, parallel.COMPLETION_STATUS_KHR)) {
      await new Promise((done) => setTimeout(done, 16));
      if (this.dropped) return null;
    }
    if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
      if (!gl.isContextLost()) {
        console.warn("Portrait shader:", gl.getShaderInfoLog(vertex), gl.getShaderInfoLog(fragment), gl.getProgramInfoLog(program));
      }
      return null;
    }
    gl.deleteShader(vertex);
    gl.deleteShader(fragment);
    return program;
  }

  private async build(picture: TexImageSource): Promise<boolean> {
    const { gl, geometry } = this;
    const program = this.program ?? (await this.compileProgram());
    if (!program) return false;
    this.program = program;
    this.vertices = gl.createVertexArray();
    for (const name of UNIFORMS) this.uniforms[name] = gl.getUniformLocation(program, name);

    gl.useProgram(program);
    gl.bindVertexArray(this.vertices);
    gl.disable(gl.BLEND);
    gl.disable(gl.DITHER);
    const u = this.uniforms;
    gl.uniform1i(u.uPortrait, 0);
    gl.uniform1i(u.uStill, 1);
    gl.uniform1i(u.uCurves, 2);
    gl.uniform2f(u.uSize, this.size.width, this.size.height);
    gl.uniform1f(u.uScale, geometry.scale);
    gl.uniform4f(u.uFrame, ...geometry.frame);
    gl.uniform2f(u.uNose, ...geometry.nose);
    gl.uniform2f(u.uChin, ...geometry.chin);
    gl.uniform2f(u.uNeck, ...geometry.neck);
    gl.uniform4f(u.uHead, ...geometry.head);
    gl.uniform1fv(u.uShoulders, geometry.shoulders);
    gl.uniform4fv(u.uStrands, geometry.strands);

    this.portrait = this.upload(0, picture);
    this.curves = gl.createTexture();
    gl.activeTexture(gl.TEXTURE2);
    gl.bindTexture(gl.TEXTURE_2D, this.curves);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.NEAREST);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.NEAREST);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    this.still = null;
    this.stillFace = null;
    this.describeFace(0, geometry);
    this.describeFace(1, geometry);
    return gl.getError() === gl.NO_ERROR;
  }

  /** Give the shader the still to fade to, with its own face if it has been measured. */
  setStill(picture: TexImageSource | null, face: FaceGeometry | null): void {
    const { gl } = this;
    if (this.still) gl.deleteTexture(this.still);
    this.still = picture ? this.upload(1, picture) : null;
    this.stillFace = face;
    this.describeFace(1, face ?? this.geometry);
  }

  draw(pose: PortraitPose, view?: PortraitView): void {
    const { gl, uniforms: u } = this;
    if (!this.program || gl.isContextLost()) return;
    const { width, height } = gl.canvas;
    const [left, top, across, down] = view ?? [0, 0, this.size.width, this.size.height];
    gl.viewport(0, 0, width, height);
    gl.uniform4f(u.uView, left, top, across, down);
    const pixel = across / width;
    gl.uniform1f(u.uPixel, pixel);
    gl.uniform1f(u.uLod, Math.max(0, Math.log2(pixel) - 0.7));
    gl.uniform1f(u.uBreath, pose.breath);
    gl.uniform2f(u.uShift, pose.headX, pose.headY);
    gl.uniform2f(u.uTurn, pose.yaw, pose.pitch);
    gl.uniform1f(u.uRoll, pose.roll);
    for (let i = 0; i < MAX_STRANDS; i += 1) {
      this.sway[i * 3] = pose.strands[i * 2]!;
      this.sway[i * 3 + 1] = pose.strands[i * 2 + 1]!;
      this.sway[i * 3 + 2] = this.geometry.strandRadius[i]!;
    }
    gl.uniform3fv(u.uSway, this.sway);

    const mix = this.still ? pose.still : 0;
    gl.uniform1f(u.uMix, mix);
    // A still without a measured face keeps its painted eyes and mouth.
    for (let face = 0; face < 2; face += 1) {
      const measured = face === 0 || this.stillFace !== null;
      for (let side = 0; side < 2; side += 1) {
        const eye = pose.eyes[side]!;
        this.look.set(measured ? [eye.closed, eye.lookX, eye.lookY] : [0, 0, 0], (face * 2 + side) * 3);
      }
      const { rise, drop, width: wide, round, teeth, jaw } = pose.mouth;
      this.mouth.set(measured ? [rise, drop, wide, round] : [0, 0, 1, 0], face * 4);
      this.mouthMore.set(measured ? [teeth, jaw] : [0, 0], face * 2);
    }
    gl.uniform3fv(u.uLook, this.look);
    gl.uniform4fv(u.uMouth, this.mouth);
    gl.uniform2fv(u.uMouthMore, this.mouthMore);
    gl.drawArraysInstanced(gl.TRIANGLE_STRIP, 0, 4, TILES[0] * TILES[1]);
  }

  /** Free all pictures. One surface is kept, others go back: browsers allow only a few at a time. */
  dispose(): void {
    const { canvas, gl, program } = this;
    this.dropped = true;
    for (const texture of [this.portrait, this.still, this.curves]) {
      if (texture) gl.deleteTexture(texture);
    }
    if (this.vertices) gl.deleteVertexArray(this.vertices);
    this.portrait = this.still = this.curves = null;
    this.vertices = null;
    this.program = null;
    canvas.width = canvas.height = 1;
    if (program && !PortraitRenderer.spare && !gl.isContextLost()) {
      PortraitRenderer.spare = { canvas, gl, program };
      // Nobody draws here for a while, so nothing else would send the deletions off.
      gl.flush();
      return;
    }
    if (program) gl.deleteProgram(program);
    gl.getExtension("WEBGL_lose_context")?.loseContext();
  }

  private upload(unit: number, picture: TexImageSource): WebGLTexture | null {
    const { gl } = this;
    const texture = gl.createTexture();
    gl.activeTexture(gl.TEXTURE0 + unit);
    gl.bindTexture(gl.TEXTURE_2D, texture);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    // Room for all sizes at once; otherwise the graphics driver allocates everything twice.
    const { width, height } = picture as { width: number; height: number };
    gl.texStorage2D(gl.TEXTURE_2D, 1 + Math.floor(Math.log2(Math.max(width, height))), gl.RGB8, width, height);
    gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, 0, gl.RGB, gl.UNSIGNED_BYTE, picture);
    gl.generateMipmap(gl.TEXTURE_2D);
    return texture;
  }

  private describeFace(index: 0 | 1, face: FaceGeometry): void {
    const { gl, curveData } = this;
    const row = CURVE_SAMPLES * 4;
    const setEye = (eye: EyeGeometry, side: number) => {
      curveData.set(eye.curves, (index * 5 + side * 2) * row);
      curveData.set(eye.travel, (index * 5 + side * 2 + 1) * row);
      for (let i = 0; i < CURVE_SAMPLES; i += 1) curveData[(index * 5 + 4) * row + i * 4 + 1 + side] = eye.rim?.[i] ?? NO_RIM;
      // An array element has a location of its own.
      gl.uniform4f(this.element("uEyeBox", index * 2 + side), ...eye.box);
      gl.uniform3f(this.element("uIris", index * 2 + side), eye.iris[0], eye.iris[1], eye.iris[2]);
    };
    setEye(face.eyes[0], 0);
    setEye(face.eyes[1], 1);
    const mouth: MouthGeometry | null = face.mouth;
    gl.uniform1i(this.element("uHasMouth", index), mouth ? 1 : 0);
    if (mouth) {
      mouth.line.forEach((y, i) => {
        curveData[(index * 5 + 4) * row + i * 4] = y;
      });
      gl.uniform4f(this.element("uMouthSpan", index), ...mouth.span);
      gl.uniform3f(this.element("uMouthArch", index), ...mouth.arch);
      gl.uniform3fv(this.element("uMouthColors", index * 3), mouth.colors);
    }
    gl.activeTexture(gl.TEXTURE2);
    gl.bindTexture(gl.TEXTURE_2D, this.curves);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA32F, CURVE_SAMPLES, CURVE_ROWS, 0, gl.RGBA, gl.FLOAT, curveData);
  }

  private element(name: UniformName, index: number): WebGLUniformLocation | null {
    return this.gl.getUniformLocation(this.program!, `${name}[${index}]`);
  }
}
