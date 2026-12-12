// The canvas carries the instruments. Matching DOM controls carry the game state for assistive technology.
const UI = '"Noto Sans SC", "Microsoft YaHei UI", system-ui, sans-serif';
const SERIF = 'Georgia, "Times New Roman", serif';
const TAU = Math.PI * 2;

function tint(color, opacity) {
  return `${color}${Math.round(opacity * 255).toString(16).padStart(2, "0")}`;
}

function line(ctx, points, color, width = 1, dash = []) {
  ctx.beginPath();
  points.forEach(([x, y], index) => index ? ctx.lineTo(x, y) : ctx.moveTo(x, y));
  ctx.strokeStyle = color;
  ctx.lineWidth = width;
  ctx.setLineDash(dash);
  ctx.stroke();
  ctx.setLineDash([]);
}

function circle(ctx, x, y, radius, color, width = 0) {
  ctx.beginPath();
  ctx.arc(x, y, radius, 0, TAU);
  if (width) {
    ctx.strokeStyle = color;
    ctx.lineWidth = width;
    ctx.stroke();
  } else {
    ctx.fillStyle = color;
    ctx.fill();
  }
}

function label(ctx, text, x, y, color, size = 12, align = "left", face = UI, weight = 500) {
  ctx.fillStyle = color;
  ctx.textAlign = align;
  ctx.textBaseline = "middle";
  ctx.font = `${weight} ${size}px ${face}`;
  ctx.fillText(text, x, y);
}

export function paintLabBackdrop(ctx, w, h, pack) {
  const { sky, ground, accent, ink, surface, metal } = pack.palette;
  const lamp = ctx.createRadialGradient(w * .38, h * .16, 5, w * .38, h * .36, w * .76);
  lamp.addColorStop(0, surface);
  lamp.addColorStop(.57, sky);
  lamp.addColorStop(1, ground);
  ctx.fillStyle = lamp;
  ctx.fillRect(0, 0, w, h);

  // Recessed chassis, register marks, and each paper or instrument surface.
  ctx.strokeStyle = tint(ink, .10);
  ctx.lineWidth = 1;
  ctx.strokeRect(8.5, 8.5, w - 17, h - 17);
  const gridColor = tint(metal ?? ink, pack.texture === "grid" ? .13 : .074);
  for (let x = 24; x < w - 12; x += 24) line(ctx, [[x + .5, 9], [x + .5, h - 9]], gridColor);
  for (let y = 24; y < h - 12; y += 24) line(ctx, [[9, y + .5], [w - 9, y + .5]], gridColor);
  if (pack.texture === "dither" || pack.texture === "paper-grain") {
    for (let i = 0; i < 180; i++) {
      const x = 14 + (i * 139 % 997) * (w - 28) / 997;
      const y = 14 + (i * 263 % 991) * (h - 28) / 991;
      ctx.fillStyle = tint(accent, i % 4 === 0 ? .15 : .08);
      const size = pack.texture === "dither" ? 3 : 1.2;
      ctx.fillRect(x, y, size, size);
    }
  }
  if (pack.texture === "paper-layers") {
    ctx.fillStyle = tint(accent, .09);
    ctx.beginPath();
    ctx.moveTo(9, h * .74);
    ctx.bezierCurveTo(w * .4, h * .83, w * .53, h * .55, w - 9, h * .75);
    ctx.lineTo(w - 9, h - 9);
    ctx.lineTo(9, h - 9);
    ctx.fill();
  }
  for (const x of [15, w - 15]) {
    for (const y of [15, h - 15]) {
      circle(ctx, x, y, 3, tint(metal ?? accent, .49), 1);
      line(ctx, [[x - 2, y + 1], [x + 2, y - 1]], tint(metal ?? accent, .54));
    }
  }
}

const gaugeAngle = (value) => (135 + value * 2.7) * Math.PI / 180;
const polar = (x, y, r, a) => [x + Math.cos(a) * r, y + Math.sin(a) * r];

function arc(ctx, x, y, radius, from, to, color, width) {
  ctx.beginPath();
  ctx.arc(x, y, radius, gaugeAngle(from), gaugeAngle(to));
  ctx.strokeStyle = color;
  ctx.lineWidth = width;
  ctx.stroke();
}

function drawGauge(ctx, x, y, r, state, pack, now) {
  const p = pack.palette;
  const { value, dialValue, valueStartedAt, targetMin, targetMax, prediction } = state;
  const progress = Math.min(1, Math.max(0, (now - valueStartedAt) / 550));
  const animated = dialValue + (value - dialValue) * (1 - (1 - progress) ** 3);
  const inBand = value >= targetMin && value <= targetMax;

  const bezel = ctx.createLinearGradient(x - r, y - r, x + r, y + r);
  bezel.addColorStop(0, "#9d743d");
  bezel.addColorStop(.26, "#dcc9a4");
  bezel.addColorStop(.43, "#f1e5cc");
  bezel.addColorStop(.68, "#ad8750");
  bezel.addColorStop(.86, "#d2b98e");
  bezel.addColorStop(1, "#927146");
  const face = ctx.createRadialGradient(x - r * .45, y - r * .48, 2, x, y, r);
  face.addColorStop(0, p.surface);
  face.addColorStop(1, p.sky);
  ctx.save();
  if (pack.texture === "brass" || pack.texture === "paper-layers") {
    ctx.shadowColor = tint(p.ink, .17);
    ctx.shadowBlur = 18;
    ctx.shadowOffsetY = 8;
  }
  if (pack.texture === "dither") {
    // Square steps maintain the silhouette at every device pixel ratio.
    const grid = 5;
    ctx.fillStyle = p.accent;
    for (let yy = -r; yy <= r; yy += grid) {
      const xx = Math.ceil(Math.sqrt(r ** 2 - yy ** 2) / grid) * grid;
      ctx.fillRect(x - xx, y + yy, xx * 2 + grid, grid);
    }
  } else {
    circle(ctx, x, y, r + 8, p.ground);
    circle(ctx, x, y, r + 4, pack.texture === "brass" ? bezel : tint(p.accent, .50), pack.texture === "brass" ? 5 : 1.4);
    if (p.metal) circle(ctx, x, y, r + 6.6, tint(p.metal, .42), .9);
  }
  ctx.restore();
  circle(ctx, x, y, pack.texture === "dither" ? r - 4 : r, pack.texture === "grid" ? p.surface : face);
  if (pack.texture !== "grid") circle(ctx, x, y, r - 6, tint(p.metal ?? p.accent, .32), 1);

  [r * .54, r * .64].forEach((radius) => circle(ctx, x, y, radius, tint(p.ink, .08), 1));
  arc(ctx, x, y, r * .91, 0, 100, tint(p.mid, .3), 3);
  arc(ctx, x, y, r * .91, 0, targetMin, tint(p.accent, .50), 3);
  arc(ctx, x, y, r * .91, targetMin, targetMax, p.success, 5);
  arc(ctx, x, y, r * .91, targetMax, 100, tint(p.danger, .72), 3);

  for (let tick = 0; tick <= 100; tick += 2) {
    const heavy = tick % 10 === 0;
    const a = gaugeAngle(tick);
    line(ctx, [polar(x, y, r * (heavy ? .75 : .80), a), polar(x, y, r * .86, a)], tint(p.metal ?? p.ink, heavy ? .87 : .53), heavy ? 1.3 : 1);
    if (tick % 20 === 0) {
      const [tx, ty] = tick === 0 || tick === 100
        ? [x + r * (tick === 0 ? -.61 : .61), y + r * .70]
        : polar(x, y, r * .69, a);
      label(ctx, String(tick), tx, ty, p.mid, r > 100 ? 11 : 10, "center", SERIF);
    }
  }

  if (prediction != null && value !== prediction) {
    arc(ctx, x, y, r * .98, Math.min(value, prediction), Math.max(value, prediction), tint(p.accent, .8), 1.5);
    const angle = gaugeAngle(prediction);
    line(ctx, [polar(x, y, r * .31, angle), polar(x, y, r * .83, angle)], p.accent, 1.4, [4, 3]);
  }

  const a = gaugeAngle(animated);
  const needleColor = inBand ? p.success : p.metal ? p.ink : p.accent;
  ctx.beginPath();
  [
    polar(x, y, r * .81, a),
    polar(x, y, 4.3, a + Math.PI / 2),
    polar(x, y, r * .19, a + Math.PI),
    polar(x, y, 4.3, a - Math.PI / 2),
  ].forEach(([nx, ny], index) => index ? ctx.lineTo(nx, ny) : ctx.moveTo(nx, ny));
  ctx.closePath();
  ctx.fillStyle = needleColor;
  ctx.fill();
  circle(ctx, x, y, 7, p.ground);
  circle(ctx, x, y, 6, tint(p.metal ?? p.accent, .8), 1);
  circle(ctx, x, y, 2, needleColor);

  label(ctx, "核心温度", x, y + r * .30, p.mid, 12, "center");
  const numberSize = Math.round(r * .37);
  const unitSize = Math.round(r * .185);
  const number = String(value);
  ctx.font = `500 ${numberSize}px ${SERIF}`;
  const numberWidth = ctx.measureText(number).width;
  ctx.font = `500 ${unitSize}px ${SERIF}`;
  const unitWidth = ctx.measureText("°C").width;
  const left = x - (numberWidth + unitWidth + 4) / 2;
  label(ctx, number, left, y + r * .59, p.ink, numberSize, "left", SERIF, 500);
  label(ctx, "°C", left + numberWidth + 4, y + r * .63, p.ink, unitSize, "left", SERIF, 500);
  label(ctx, inBand ? "稳态区间内" : value < targetMin ? "低于稳态区间" : "高于稳态区间", x, y + r * .83, inBand ? p.success : p.mid, 11, "center");
}

function drawTrace(ctx, x, y, w, h, state, p) {
  const plot = { left: x + 34, right: x + w, top: y + 39, bottom: y + h - 25 };
  const toY = (number) => plot.bottom - (plot.bottom - plot.top) * number / 100;
  const stepWidth = (plot.right - plot.left) / state.maxSteps;
  const toX = (index) => plot.left + index * stepWidth;
  const { targetMin, targetMax, prediction, history } = state;
  label(ctx, "温度记录", x, y + 6, p.ink, 15, "left", UI, 650);
  label(ctx, `目标 ${targetMin}–${targetMax}°C`, x + w, y + 6, p.success, 12, "right");
  if (p.plot) {
    ctx.fillStyle = p.plot;
    ctx.fillRect(plot.left, plot.top, plot.right - plot.left, plot.bottom - plot.top);
    for (let step = 1; step <= state.maxSteps; step++) {
      const tx = toX(step);
      line(ctx, [[tx, plot.top], [tx, plot.bottom]], tint(p.accent, .14));
    }
  }
  const bandTop = toY(targetMax);
  const bandBottom = toY(targetMin);
  ctx.fillStyle = tint(p.success, .18);
  ctx.fillRect(plot.left, bandTop, plot.right - plot.left, bandBottom - bandTop);
  for (let tick = 0; tick <= 100; tick += 25) {
    const ty = toY(tick);
    line(ctx, [[plot.left, ty], [plot.right, ty]], tint(p.ink, .18));
    label(ctx, String(tick), plot.left - 9, ty, p.mid, 11, "right", SERIF);
  }
  for (const bound of [bandTop, bandBottom]) {
    line(ctx, [[plot.left, bound], [plot.right, bound]], tint(p.success, .52), 1, [4, 4]);
  }
  const path = history.map((value, index) => [toX(index), toY(value)]);
  line(ctx, path, p.accent, 2.5);
  const [px, py] = path.at(-1);
  circle(ctx, px, py, 8, tint(p.accent, .18));
  circle(ctx, px, py, 3.6, p.accent);
  if (prediction != null && history.length <= state.maxSteps) {
    const nx = toX(history.length);
    const ny = toY(prediction);
    line(ctx, [[px, py], [nx, ny]], p.accent, 2, [4, 4]);
    circle(ctx, nx, ny, 5, p.accent, 1.3);
    label(ctx, `预计 ${prediction}°C`, Math.min(nx + 12, plot.right - 63), Math.max(plot.top + 8, ny - 14), p.ink, 11);
  }
  label(ctx, "起点", plot.left, plot.bottom + 16, p.mid, 11);
  label(ctx, `${state.maxSteps} 步`, plot.right, plot.bottom + 16, p.mid, 11, "right");
}

export function paintBalancer(ctx, w, h, pack, state, now) {
  const narrow = w < 590;
  const radius = narrow ? Math.min(99, w * .33) : Math.min(h * .37, w * .19);
  const gaugeX = narrow ? w / 2 : Math.min(w * .26, radius + 128);
  const gaugeY = narrow ? radius + 27 : h * .50;
  const traceX = narrow ? 25 : gaugeX + radius + 37;
  const traceY = narrow ? gaugeY + radius + 31 : 39;
  drawGauge(ctx, gaugeX, gaugeY, radius, state, pack, now);
  drawTrace(ctx, traceX, traceY, w - traceX - 25, h - traceY - (narrow ? 20 : 48), state, pack.palette);
}

function drawTerminal(ctx, pos, title, glyph, color, p, size, hot = false) {
  const { x, y } = pos;
  circle(ctx, x, y, size + 8, tint(color, hot ? .30 : .12), 1);
  circle(ctx, x, y, size + 4, p.ground);
  circle(ctx, x, y, size + 4, tint(p.metal ?? color, .64), 1.5);
  circle(ctx, x, y, size, p.surface);
  circle(ctx, x, y, size - 3, tint(color, .44), 1);
  ctx.save();
  ctx.translate(x, y);
  if (glyph === "source") {
    line(ctx, [[-12, 4], [-7, 4], [-3, -7], [3, 7], [7, -3], [12, -3]], color, 2);
  } else {
    circle(ctx, 0, 0, 9, color, 1);
    circle(ctx, 0, 0, 4, color, 1.5);
    circle(ctx, 0, 0, 1.5, color);
  }
  ctx.restore();
  label(ctx, title, x, y + size + 20, p.ink, 11, "center", UI, 600);
}

function drawSwitch(ctx, pos, sw, on, hover, size, p, showHint) {
  const x = pos.x;
  const y = pos.y;
  const color = on ? sw.isDanger ? p.danger : p.success : hover || showHint ? p.accent : p.mid;
  if (hover || showHint) circle(ctx, x, y, size + 9, tint(color, .60), 1);
  circle(ctx, x, y, size + 4, p.ground);
  circle(ctx, x, y, size + 4, tint(p.metal ?? color, .64), 1.5);
  circle(ctx, x, y, size, p.surface);
  circle(ctx, x, y, size - 3, tint(color, .44), 1);
  const offset = size * .39;
  line(ctx, [[x - offset, y], [x + offset, y + (on ? 0 : -offset * .9)]], color, 2.6);
  circle(ctx, x - offset, y, 2.6, color);
  circle(ctx, x + offset, y, 2.6, color);
  label(ctx, sw.label, x, y + size + 18, p.ink, 11, "center", UI, 600);
  label(ctx, on ? "接通" : "断开", x, y + size + 35, color, 10, "center");
  if (showHint) label(ctx, "先接通", x, y - size - 18, color, 11, "center", UI, 650);
}

function arrow(ctx, a, b, color) {
  const mid = { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 };
  const angle = Math.atan2(b.y - a.y, b.x - a.x);
  line(ctx, [polar(mid.x, mid.y, 5, angle + 2.5), [mid.x, mid.y], polar(mid.x, mid.y, 5, angle - 2.5)], color, 1.5);
}

function drawWire(ctx, points, color, wired, p, arrowIndex) {
  const coords = points.map(({x, y}) => [x, y]);
  line(ctx, coords, p.ground, 6);
  line(ctx, coords, wired ? tint(color, .75) : tint(p.mid, .42), wired ? 2.5 : 1.6, wired ? [] : [5, 6]);
  if (wired && arrowIndex != null) arrow(ctx, points[arrowIndex], points[arrowIndex + 1], color);
}

function tracePoint(path, fraction) {
  const spans = path.slice(1).map((p, index) => Math.hypot(p.x - path[index].x, p.y - path[index].y));
  let distance = spans.reduce((sum, span) => sum + span, 0) * fraction;
  for (let i = 0; i < spans.length; i++) {
    if (distance <= spans[i] || i === spans.length - 1) {
      const ratio = Math.min(1, distance / spans[i]);
      const a = path[i];
      const b = path[i + 1];
      return { x: a.x + (b.x - a.x) * ratio, y: a.y + (b.y - a.y) * ratio };
    }
    distance -= spans[i];
  }
  return path[0];
}

export function paintRouter(ctx, w, h, pack, state, now) {
  const p = pack.palette;
  const narrow = w < 530;
  const front = Math.round(h * .36);
  const branchY = Math.round(h * .73);
  const size = narrow ? Math.max(14, Math.min(20, w * .056)) : Math.min(29, Math.floor(h * .10));
  const source = { x: w * .10 + 8, y: front };
  const target = { x: w * .90 - 8, y: front };
  const invert = { x: w * .36, y: front };
  const damper = { x: w * .64, y: front };
  const bypass = { x: w * .50, y: branchY };
  const fork = { x: (source.x + invert.x) / 2, y: front };
  const ret = { x: (damper.x + target.x) / 2, y: front };
  const down = { x: fork.x, y: branchY };
  const up = { x: ret.x, y: branchY };
  const loopRight = { x: ret.x, y: h * .21 };
  const loopLeft = { x: fork.x, y: h * .21 };
  const mainColor = p.success;
  const { sw_invert: inverterOn, sw_damper: damperOn, sw_bypass: bypassOn } = state.switches;
  const g = Math.min(1, (w - 20) / 400);
  label(ctx, "纠偏主回路", 26, h * .16, p.ink, 13 * g, "left", UI, 600);
  label(ctx, "正反馈旁路", 26, branchY - 18, bypassOn ? p.danger : p.mid, 11);

  drawWire(ctx, [source, fork, invert], p.accent, true, p, 0);
  drawWire(ctx, [invert, damper], mainColor, inverterOn, p, 0);
  drawWire(ctx, [damper, ret, target], mainColor, inverterOn && damperOn, p, 1);
  drawWire(ctx, [fork, down, bypass, up, ret], p.danger, bypassOn, p, 1);
  if (bypassOn) drawWire(ctx, [ret, loopRight, loopLeft, fork], p.danger, true, p, 1);
  circle(ctx, fork.x, front, 3, p.accent);
  circle(ctx, ret.x, front, 3, inverterOn && damperOn ? mainColor : p.mid);

  drawTerminal(ctx, source, "传感源", "source", p.accent, p, size, state.hovered === "pulse");
  drawTerminal(ctx, target, "执行端", "target", mainColor, p, size, state.arrived);
  const positions = { sw_invert: invert, sw_damper: damper, sw_bypass: bypass };
  const hitRegions = [{ id: "pulse", kind: "pulse", x: source.x - size - 5, y: source.y - size - 5, w: size * 2 + 10, h: size * 2 + 28 }];
  for (const sw of state.switchSpecs) {
    const pos = positions[sw.id];
    const isOn = state.switches[sw.id];
    drawSwitch(ctx, pos, sw, isOn, state.hovered === sw.id, size, p, state.beatIdx === 0 && sw.id === "sw_invert" && !isOn);
    hitRegions.push({ id: sw.id, kind: "switch", x: pos.x - size - 5, y: pos.y - size - 5, w: size * 2 + 10, h: size * 2 + 40 });
  }

  const pulse = state.pulse;
  if (pulse) {
    const path = pulse.isTrap ? [source, fork, down, bypass, up, ret, loopRight, loopLeft, fork]
      : !inverterOn ? [source, fork, invert]
        : !damperOn ? [source, fork, invert, damper]
          : [source, fork, invert, damper, ret, target];
    const fraction = Math.max(0, Math.min(1, (now - pulse.startMs) / pulse.durationMs));
    const color = pulse.isTrap ? p.danger : mainColor;
    const point = tracePoint(path, state.reducedMotion ? 1 : fraction);
    for (let i = 7; i >= 1 && !state.reducedMotion; i--) {
      const tail = tracePoint(path, Math.max(0, fraction - i * .014));
      circle(ctx, tail.x, tail.y, 5.5 - i * .48, tint(color, (8 - i) * .09));
    }
    circle(ctx, point.x, point.y, 12, tint(color, .20));
    circle(ctx, point.x, point.y, 5, color);
    circle(ctx, point.x, point.y, 2, p.surface);
  }
  return hitRegions;
}
