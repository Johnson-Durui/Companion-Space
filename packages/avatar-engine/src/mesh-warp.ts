export interface Point2D {
  x: number;
  y: number;
}

export interface RectBounds {
  x: number;
  y: number;
  w: number;
  h: number;
}

export interface MeshDeformVertex {
  /** Normalized horizontal coordinate within the layer bounds [0, 1]. */
  u: number;
  /** Normalized vertical coordinate within the layer bounds [0, 1]. */
  v: number;
  /** Undeformed canvas X coordinate in pixels. */
  x: number;
  /** Undeformed canvas Y coordinate in pixels. */
  y: number;
}

export type VertexDeformFn = (vertex: MeshDeformVertex) => Point2D;

export interface FaceMeshParams {
  pivotX: number;
  pivotY: number;
  centerX: number;
  centerY: number;
  radiusX: number;
  radiusZ: number;
  deltaYawRad: number;
  deltaPitchRad: number;
  rollRad: number;
  translateX: number;
  translateY: number;
  depthOffset?: number;
}

export interface NeckMeshParams {
  topOffsetX: number;
  topOffsetY: number;
  bottomOffsetX: number;
  bottomOffsetY: number;
  topYawShiftX: number;
  bottomYawShiftX: number;
  rollRad: number;
  pivotX: number;
  pivotY: number;
}

export interface TorsoCollarMeshParams {
  pivotX: number;
  pivotY: number;
  radiusX: number;
  radiusZ: number;
  shoulderYawRad: number;
  breatheLiftY: number;
  breatheScaleX: number;
  breatheScaleY: number;
  translateX: number;
  translateY: number;
}

export interface HairMeshParams extends FaceMeshParams {
  swayX: number;
  swayY: number;
  parallaxX: number;
  parallaxY: number;
  rootPinPower?: number;
}

export interface EyeOrbitalParams {
  centerX: number;
  centerY: number;
  halfWidth: number;
  halfHeight: number;
  foreshortenX: number;
  /** Positive for right eye (viewer right), negative for left eye (viewer left). */
  sideSign: -1 | 1;
  yawRad: number;
  pitchRad: number;
  rollRad: number;
  targetCenterX: number;
  targetCenterY: number;
}

export interface ContourCageParams {
  srcBounds: RectBounds;
  dstBounds: RectBounds;
  /** Morph fraction from `srcBounds` (0) to `dstBounds` (1). */
  morphT: number;
}

export interface ThinPlateSpline2D {
  readonly anchors: ReadonlyArray<Point2D>;
  readonly weightsX: ReadonlyArray<number>;
  readonly weightsY: ReadonlyArray<number>;
  readonly affineX: readonly [number, number, number];
  readonly affineY: readonly [number, number, number];
}

const EPSILON = 1e-6;
const TRIANGLE_BLEED_PX = 0.65;

function clamp(v: number, lo: number, hi: number): number {
  return Math.max(lo, Math.min(hi, v));
}

function rotateAround(x: number, y: number, px: number, py: number, rad: number): Point2D {
  if (Math.abs(rad) < 1e-5) return { x, y };
  const c = Math.cos(rad);
  const s = Math.sin(rad);
  const rx = x - px;
  const ry = y - py;
  return {
    x: px + rx * c - ry * s,
    y: py + rx * s + ry * c,
  };
}

/**
 * Solve the exact 2D affine matrix `[a, b, c, d, e, f]` mapping source triangle
 * `(s0, s1, s2)` to destination triangle `(d0, d1, d2)` for `CanvasRenderingContext2D.transform`.
 */
export function solveAffineTriangle(
  s0: Point2D,
  s1: Point2D,
  s2: Point2D,
  d0: Point2D,
  d1: Point2D,
  d2: Point2D,
): [number, number, number, number, number, number] | null {
  const u1 = s1.x - s0.x;
  const v1 = s1.y - s0.y;
  const u2 = s2.x - s0.x;
  const v2 = s2.y - s0.y;
  const det = u1 * v2 - u2 * v1;
  if (Math.abs(det) < EPSILON) return null;

  const invDet = 1 / det;
  const p1 = d1.x - d0.x;
  const q1 = d1.y - d0.y;
  const p2 = d2.x - d0.x;
  const q2 = d2.y - d0.y;

  const a = (p1 * v2 - p2 * v1) * invDet;
  const c = (u1 * p2 - u2 * p1) * invDet;
  const e = d0.x - a * s0.x - c * s0.y;

  const b = (q1 * v2 - q2 * v1) * invDet;
  const d = (u1 * q2 - u2 * q1) * invDet;
  const f = d0.y - b * s0.x - d * s0.y;

  return [a, b, c, d, e, f];
}

function dilateTriangle(p0: Point2D, p1: Point2D, p2: Point2D, bleedPx: number): [Point2D, Point2D, Point2D] {
  const cx = (p0.x + p1.x + p2.x) / 3;
  const cy = (p0.y + p1.y + p2.y) / 3;
  const expand = (p: Point2D): Point2D => {
    const vx = p.x - cx;
    const vy = p.y - cy;
    const len = Math.hypot(vx, vy);
    if (len < EPSILON) return p;
    const scale = bleedPx / len;
    return { x: p.x + vx * scale, y: p.y + vy * scale };
  };
  return [expand(p0), expand(p1), expand(p2)];
}

/**
 * Render an image onto a Canvas 2D context using a lightweight piecewise-affine
 * triangle grid deformation with centroid seam dilation (zero hairline cracks).
 */
export function drawWarpedMesh(
  ctx: CanvasRenderingContext2D,
  image: CanvasImageSource,
  srcWidth: number,
  srcHeight: number,
  bounds: RectBounds,
  cols: number,
  rows: number,
  deform: VertexDeformFn,
): void {
  const safeCols = Math.max(1, Math.min(12, Math.round(cols)));
  const safeRows = Math.max(1, Math.min(12, Math.round(rows)));
  if (srcWidth <= 0 || srcHeight <= 0 || bounds.w <= 0 || bounds.h <= 0) return;

  const stride = safeCols + 1;
  const srcPts: Point2D[] = new Array((safeCols + 1) * (safeRows + 1));
  const dstPts: Point2D[] = new Array((safeCols + 1) * (safeRows + 1));

  for (let r = 0; r <= safeRows; r += 1) {
    const v = r / safeRows;
    const sy = v * srcHeight;
    const cy = bounds.y + v * bounds.h;
    for (let c = 0; c <= safeCols; c += 1) {
      const u = c / safeCols;
      const sx = u * srcWidth;
      const cx = bounds.x + u * bounds.w;
      const idx = r * stride + c;
      srcPts[idx] = { x: sx, y: sy };
      dstPts[idx] = deform({ u, v, x: cx, y: cy });
    }
  }

  const drawTri = (i0: number, i1: number, i2: number) => {
    const s0 = srcPts[i0]!;
    const s1 = srcPts[i1]!;
    const s2 = srcPts[i2]!;
    const d0 = dstPts[i0]!;
    const d1 = dstPts[i1]!;
    const d2 = dstPts[i2]!;

    const mat = solveAffineTriangle(s0, s1, s2, d0, d1, d2);
    if (!mat) return;

    const [c0, c1, c2] = dilateTriangle(d0, d1, d2, TRIANGLE_BLEED_PX);
    ctx.save();
    ctx.beginPath();
    ctx.moveTo(c0.x, c0.y);
    ctx.lineTo(c1.x, c1.y);
    ctx.lineTo(c2.x, c2.y);
    ctx.closePath();
    ctx.clip();
    if (typeof ctx.transform === "function") {
      ctx.transform(mat[0], mat[1], mat[2], mat[3], mat[4], mat[5]);
      ctx.drawImage(image, 0, 0);
    } else {
      // Minimal headless fallback if canvas context stub lacks transform()
      ctx.drawImage(image, bounds.x, bounds.y, bounds.w, bounds.h);
    }
    ctx.restore();
  };

  for (let r = 0; r < safeRows; r += 1) {
    for (let c = 0; c < safeCols; c += 1) {
      const tl = r * stride + c;
      const tr = tl + 1;
      const bl = tl + stride;
      const br = bl + 1;
      drawTri(tl, tr, br);
      drawTri(tl, br, bl);
    }
  }
}

/**
 * Cylindrical / ovoid 2.5D head-surface deformation.
 * Midline features shift along the curved volume (`sin(yaw) * z`), the far cheek
 * foreshortens smoothly, and the near cheek expands slightly — avoiding flat horizontal squashing.
 */
export function deformFacePoint(x: number, y: number, params: FaceMeshParams): Point2D {
  const rx = Math.max(1, params.radiusX);
  const rz = params.radiusZ;
  const relX = x - params.centerX;
  const relY = y - params.centerY;

  const normX = clamp(relX / rx, -1.25, 1.25);
  const normY = clamp(relY / (rx * 1.25), -1.25, 1.25);
  const surfaceZ = Math.sqrt(Math.max(0.08, 1 - Math.min(0.92, normX * normX * 0.72 + normY * normY * 0.22)));
  const z = (surfaceZ + (params.depthOffset ?? 0)) * rz;

  const cosY = Math.cos(params.deltaYawRad);
  const sinY = Math.sin(params.deltaYawRad);
  const cosP = Math.cos(params.deltaPitchRad);
  const sinP = Math.sin(params.deltaPitchRad);

  // Subtle perspective depth factor: points rotating toward viewer grow slightly, far edge recedes
  const rotatedZ = z * cosY - relX * sinY;
  const perspective = 1 + clamp((rotatedZ - z) / (rx * 6.5), -0.09, 0.09);

  const warpedX = params.centerX + (relX * cosY + z * sinY) * perspective;
  const pitchArchY = z * sinP * 0.42;
  const cheekTiltY = normX * sinY * sinP * rx * 0.08;
  const warpedY = params.centerY + relY * (0.94 + 0.06 * cosP) + pitchArchY + cheekTiltY;

  const rolled = rotateAround(warpedX, warpedY, params.pivotX, params.pivotY, params.rollRad);
  return {
    x: rolled.x + params.translateX,
    y: rolled.y + params.translateY,
  };
}

/**
 * Top-to-bottom pinned neck deformation: bottom vertices stay 100% locked to collar/shoulders
 * (`weight = 0`) while top vertices track the head chin/pivot (`weight = 1`), preventing neck detachment.
 */
export function deformNeckVertex(vertex: MeshDeformVertex, params: NeckMeshParams): Point2D {
  // Smooth Hermite weight: 1 at top (v=0), 0 at bottom (v=1)
  const inv = clamp(1 - vertex.v, 0, 1);
  const headWeight = inv * inv * (3 - 2 * inv);
  const bodyWeight = 1 - headWeight;

  const rolled = rotateAround(vertex.x, vertex.y, params.pivotX, params.pivotY, params.rollRad * headWeight * 0.6);
  const dx =
    params.topOffsetX * headWeight +
    params.bottomOffsetX * bodyWeight +
    params.topYawShiftX * headWeight +
    params.bottomYawShiftX * bodyWeight;
  const dy = params.topOffsetY * headWeight + params.bottomOffsetY * bodyWeight;

  return {
    x: rolled.x + dx,
    y: rolled.y + dy,
  };
}

/**
 * Curved torso / knit collar deformation with gentle shoulder yaw and breathing lift.
 * Exported as a point evaluator so accessories (e.g., star brooch) lock rigidly onto the collar surface.
 */
export function evaluateTorsoCollarPoint(
  x: number,
  y: number,
  vNorm: number,
  params: TorsoCollarMeshParams,
): Point2D {
  const rx = Math.max(1, params.radiusX);
  const relX = x - params.pivotX;
  const relY = y - params.pivotY;
  const normX = clamp(relX / rx, -1.2, 1.2);
  const chestZ = Math.sqrt(Math.max(0.1, 1 - Math.min(0.88, normX * normX * 0.65))) * params.radiusZ;

  // Bottom of torso (vNorm -> 1) stays grounded; upper chest/collar rotates & breathes smoothly
  const upperWeight = clamp(1 - vNorm * 0.78, 0.12, 1);
  const yaw = params.shoulderYawRad * upperWeight;
  const cosY = Math.cos(yaw);
  const sinY = Math.sin(yaw);

  const sx = relX * params.breatheScaleX;
  const sy = relY * params.breatheScaleY;
  const px = params.pivotX + sx * cosY + chestZ * sinY;
  const py = params.pivotY + sy + params.breatheLiftY * upperWeight + normX * sinY * 6;

  return {
    x: px + params.translateX * upperWeight,
    y: py + params.translateY * upperWeight,
  };
}

/**
 * Hair mesh deformation: crown/roots stay anchored to head surface while lower strands exhibit
 * depth parallax and secondary spring follow-through.
 */
export function deformHairVertex(vertex: MeshDeformVertex, params: HairMeshParams): Point2D {
  const base = deformFacePoint(vertex.x, vertex.y, params);
  const pinPower = params.rootPinPower ?? 1.6;
  const tipWeight = Math.pow(clamp(vertex.v, 0, 1), pinPower);
  return {
    x: base.x + params.parallaxX + params.swayX * tipWeight,
    y: base.y + params.parallaxY + params.swayY * tipWeight,
  };
}

/**
 * Orbital perspective warp for a single eye region (sclera, eyelid, iris mask).
 * Applies asymmetric far-corner foreshortening so turning 30° narrows the far eye naturally
 * along the skull curvature instead of squashing it uniformly.
 */
export function deformEyeOrbitalVertex(vertex: MeshDeformVertex, params: EyeOrbitalParams): Point2D {
  const relX = vertex.x - params.centerX;
  const relY = vertex.y - params.centerY;
  const nx = clamp(relX / Math.max(1, params.halfWidth), -1.2, 1.2);

  // Outer corner of the far eye foreshortens slightly more than its inner nasal corner
  const turningTowardThisEye = params.yawRad * params.sideSign > 0;
  const outerBias = turningTowardThisEye ? Math.max(0, nx * params.sideSign) : 0;
  const localForeshorten = params.foreshortenX * (1 - outerBias * 0.12 * Math.min(1, Math.abs(params.yawRad) / 0.52));

  const wx = params.targetCenterX + relX * localForeshorten;
  const slantY = nx * Math.sin(params.yawRad) * Math.sin(params.pitchRad) * 6;
  const wy = params.targetCenterY + relY * (1 - Math.abs(Math.sin(params.pitchRad)) * 0.08) + slantY;

  return rotateAround(wx, wy, params.targetCenterX, params.targetCenterY, params.rollRad);
}

/**
 * Exact contour-cage interpolation between two viewpoint bounding boxes.
 * When `front` evaluates with `morphT = turnT` and `side` evaluates with `morphT = 1 - turnT`,
 * every normalized mesh vertex `(u, v)` lands on the exact same pixel (0 px silhouette drift).
 */
export function deformContourCagePoint(u: number, v: number, params: ContourCageParams): Point2D {
  const sx = params.srcBounds.x + u * params.srcBounds.w;
  const sy = params.srcBounds.y + v * params.srcBounds.h;
  const dx = params.dstBounds.x + u * params.dstBounds.w;
  const dy = params.dstBounds.y + v * params.dstBounds.h;
  const t = clamp(params.morphT, 0, 1);
  return {
    x: sx + (dx - sx) * t,
    y: sy + (dy - sy) * t,
  };
}

function tpsKernel(dx: number, dy: number): number {
  const r2 = dx * dx + dy * dy;
  if (r2 < 1e-9) return 0;
  return 0.5 * r2 * Math.log(r2);
}

function solveLinearSystem(matrix: number[][], rhs: number[]): number[] | null {
  const n = rhs.length;
  const a = matrix.map((row, idx) => [...row, rhs[idx] ?? 0]);

  for (let col = 0; col < n; col += 1) {
    let pivotRow = col;
    let pivotAbs = Math.abs(a[col]![col]!);
    for (let r = col + 1; r < n; r += 1) {
      const candidate = Math.abs(a[r]![col]!);
      if (candidate > pivotAbs) {
        pivotAbs = candidate;
        pivotRow = r;
      }
    }
    if (pivotAbs < 1e-10) return null;
    if (pivotRow !== col) {
      const tmp = a[col]!;
      a[col] = a[pivotRow]!;
      a[pivotRow] = tmp;
    }

    const pivotVal = a[col]![col]!;
    for (let c = col; c <= n; c += 1) {
      a[col]![c] = a[col]![c]! / pivotVal;
    }
    for (let r = 0; r < n; r += 1) {
      if (r === col) continue;
      const factor = a[r]![col]!;
      if (Math.abs(factor) < 1e-12) continue;
      for (let c = col; c <= n; c += 1) {
        a[r]![c] = a[r]![c]! - factor * a[col]![c]!;
      }
    }
  }

  return a.map((row) => row[n]!);
}

/**
 * Fit an exact 2D Thin-Plate Spline (minimum bending energy) mapping `srcAnchors` onto `dstAnchors`.
 * Used to morph `front` and `side` facial silhouettes and interior landmarks onto a single shared
 * target cage during intermediate head turns, eliminating double-chin / double-cheek ghosting.
 */
export function fitThinPlateSpline(
  srcAnchors: ReadonlyArray<Point2D>,
  dstAnchors: ReadonlyArray<Point2D>,
  regularization = 1e-4,
): ThinPlateSpline2D | null {
  const n = srcAnchors.length;
  if (n < 3 || dstAnchors.length !== n) return null;
  const size = n + 3;
  const mat: number[][] = Array.from({ length: size }, () => new Array<number>(size).fill(0));
  const rhsX = new Array<number>(size).fill(0);
  const rhsY = new Array<number>(size).fill(0);

  for (let i = 0; i < n; i += 1) {
    const pi = srcAnchors[i]!;
    const di = dstAnchors[i]!;
    rhsX[i] = di.x;
    rhsY[i] = di.y;
    for (let j = 0; j < n; j += 1) {
      if (i === j) {
        mat[i]![j] = regularization;
      } else {
        const pj = srcAnchors[j]!;
        mat[i]![j] = tpsKernel(pi.x - pj.x, pi.y - pj.y);
      }
    }
    mat[i]![n] = 1;
    mat[i]![n + 1] = pi.x;
    mat[i]![n + 2] = pi.y;
    mat[n]![i] = 1;
    mat[n + 1]![i] = pi.x;
    mat[n + 2]![i] = pi.y;
  }

  const solX = solveLinearSystem(mat, rhsX);
  const solY = solveLinearSystem(mat, rhsY);
  if (!solX || !solY) return null;

  return {
    anchors: srcAnchors.map((p) => ({ x: p.x, y: p.y })),
    weightsX: solX.slice(0, n),
    weightsY: solY.slice(0, n),
    affineX: [solX[n]!, solX[n + 1]!, solX[n + 2]!],
    affineY: [solY[n]!, solY[n + 1]!, solY[n + 2]!],
  };
}

/** Evaluate a fitted 2D Thin-Plate Spline at `(x, y)`. */
export function evaluateThinPlateSpline(tps: ThinPlateSpline2D, x: number, y: number): Point2D {
  let outX = tps.affineX[0] + tps.affineX[1] * x + tps.affineX[2] * y;
  let outY = tps.affineY[0] + tps.affineY[1] * x + tps.affineY[2] * y;
  for (let i = 0; i < tps.anchors.length; i += 1) {
    const a = tps.anchors[i]!;
    const u = tpsKernel(x - a.x, y - a.y);
    outX += tps.weightsX[i]! * u;
    outY += tps.weightsY[i]! * u;
  }
  return { x: outX, y: outY };
}
