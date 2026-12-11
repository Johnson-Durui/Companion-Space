// Self-Contained Zero-Dependency Game-Anything Playable World Engine (Static Demo)
// Supports system_balancer & flow_router with all 5 authentic style packs and 100% Chinese Canvas HUD.

export const STYLE_PACKS = {
  "flat-vector": {
    id: "flat-vector",
    labelZh: "明快矢量",
    isDark: false,
    palette: {
      sky: "#F1F5F9",
      surface: "#FFFFFF",
      ink: "#16212E",
      accent: "#0F8B8D",
      danger: "#D64545",
      success: "#1F9D62",
      warning: "#D98A1A",
      mid: "#5F7083",
      ground: "#E2EAF2",
    },
    radii: { card: 12, btn: 10 },
    stroke: { width: 2, ox: 0, oy: 4, blur: 10, color: "rgba(22,33,46,0.08)", style: "clean" },
    texture: "grid",
  },
  "ink-and-paper": {
    id: "ink-and-paper",
    labelZh: "纸墨手绘",
    isDark: false,
    palette: {
      sky: "#F6EFE1",
      surface: "#FFFDF7",
      ink: "#231F1B",
      accent: "#BD442E",
      danger: "#A62626",
      success: "#2D7050",
      warning: "#B07210",
      mid: "#6E6354",
      ground: "#EAE0CA",
    },
    radii: { card: 6, btn: 5 },
    stroke: { width: 2, ox: 3, oy: 3, blur: 0, color: "rgba(35,31,27,0.18)", style: "sketch" },
    texture: "paper-grain",
    secondaryTexture: "hatch",
  },
  "neon-instrument": {
    id: "neon-instrument",
    labelZh: "霓虹仪表",
    isDark: true,
    palette: {
      sky: "#09101D",
      surface: "#121D30",
      ink: "#E7F2FF",
      accent: "#22D3EE",
      danger: "#FB4B6E",
      success: "#34D399",
      warning: "#FBBF24",
      mid: "#8298B5",
      ground: "#0E1729",
    },
    radii: { card: 10, btn: 8 },
    stroke: { width: 1.75, ox: 0, oy: 0, blur: 14, color: "rgba(34,211,238,0.28)", style: "glow" },
    texture: "neon-scan",
    secondaryTexture: "grid",
  },
  "cozy-pixel": {
    id: "cozy-pixel",
    labelZh: "暖意像素",
    isDark: false,
    palette: {
      sky: "#F8EFD8",
      surface: "#FFF9E8",
      ink: "#2E2119",
      accent: "#DC6A38",
      danger: "#C73A4A",
      success: "#479858",
      warning: "#D49520",
      mid: "#7B6354",
      ground: "#EAD9B8",
    },
    radii: { card: 4, btn: 3 },
    stroke: { width: 2.5, ox: 3, oy: 3, blur: 0, color: "rgba(46,33,25,0.28)", style: "pixel" },
    texture: "dither",
  },
  "paper-cut-theatre": {
    id: "paper-cut-theatre",
    labelZh: "剪纸剧场",
    isDark: false,
    palette: {
      sky: "#E7EFF6",
      surface: "#FCFBF7",
      ink: "#212630",
      accent: "#3D5CC9",
      danger: "#C93D4D",
      success: "#258C68",
      warning: "#D4851C",
      mid: "#667080",
      ground: "#D6E1EC",
    },
    radii: { card: 16, btn: 12 },
    stroke: { width: 1.5, ox: 0, oy: 6, blur: 14, color: "rgba(33,38,48,0.16)", style: "cutout" },
    texture: "paper-layers",
    secondaryTexture: "paper-grain",
  },
};

export const STYLE_PACK_LIST = [
  STYLE_PACKS["flat-vector"],
  STYLE_PACKS["ink-and-paper"],
  STYLE_PACKS["neon-instrument"],
  STYLE_PACKS["cozy-pixel"],
  STYLE_PACKS["paper-cut-theatre"],
];

const FONT_UI = '"Noto Sans SC", "PingFang SC", "Microsoft YaHei UI", system-ui, sans-serif';

function clamp(v, lo, hi) {
  return Math.max(lo, Math.min(hi, v));
}

function hexRgba(hex, a) {
  const h = (hex || "#000000").replace("#", "");
  const r = parseInt(h.slice(0, 2), 16) || 0;
  const g = parseInt(h.slice(2, 4), 16) || 0;
  const b = parseInt(h.slice(4, 6), 16) || 0;
  return `rgba(${r},${g},${b},${a})`;
}

function roundRect(ctx, x, y, w, h, r) {
  const rad = Math.max(0, Math.min(r, w / 2, h / 2));
  ctx.beginPath();
  ctx.moveTo(x + rad, y);
  ctx.arcTo(x + w, y, x + w, y + h, rad);
  ctx.arcTo(x + w, y + h, x, y + h, rad);
  ctx.arcTo(x, y + h, x, y, rad);
  ctx.arcTo(x, y, x + w, y, rad);
  ctx.closePath();
}

function drawBackdrop(ctx, w, h, pack, timeSec, reducedMotion) {
  const p = pack.palette;
  const grad = ctx.createLinearGradient(0, 0, 0, h);
  grad.addColorStop(0, p.sky);
  grad.addColorStop(1, p.ground);
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, w, h);

  ctx.save();
  if (pack.texture === "grid" || pack.secondaryTexture === "grid") {
    ctx.strokeStyle = hexRgba(p.ink, pack.isDark ? 0.085 : 0.055);
    ctx.lineWidth = 1;
    ctx.beginPath();
    for (let gx = 28; gx < w; gx += 28) {
      ctx.moveTo(gx + 0.5, 0);
      ctx.lineTo(gx + 0.5, h);
    }
    for (let gy = 28; gy < h; gy += 28) {
      ctx.moveTo(0, gy + 0.5);
      ctx.lineTo(w, gy + 0.5);
    }
    ctx.stroke();
  }
  if (pack.texture === "paper-grain" || pack.secondaryTexture === "paper-grain") {
    ctx.fillStyle = hexRgba(p.ink, 0.04);
    let seed = 1337;
    for (let i = 0; i < 120; i++) {
      seed = (seed * 1664525 + 1013904223) >>> 0;
      const px = ((seed % 997) / 997) * w;
      seed = (seed * 1664525 + 1013904223) >>> 0;
      const py = ((seed % 991) / 991) * h;
      ctx.fillRect(px, py, 1.5, 1.5);
    }
  }
  if (pack.texture === "hatch" || pack.secondaryTexture === "hatch") {
    ctx.strokeStyle = hexRgba(p.mid, 0.08);
    ctx.lineWidth = 1;
    ctx.beginPath();
    for (let d = -h; d < w + h; d += 22) {
      ctx.moveTo(d, h * 0.74);
      ctx.lineTo(d + h * 0.26, h);
    }
    ctx.stroke();
  }
  if (pack.texture === "neon-scan") {
    const glow = ctx.createRadialGradient(w * 0.5, h * 0.38, 16, w * 0.5, h * 0.45, Math.max(w, h) * 0.7);
    glow.addColorStop(0, hexRgba(p.accent, 0.14));
    glow.addColorStop(1, "rgba(0,0,0,0)");
    ctx.fillStyle = glow;
    ctx.fillRect(0, 0, w, h);
    ctx.fillStyle = hexRgba(p.accent, 0.045);
    const offset = reducedMotion ? 0 : Math.floor((timeSec * 14) % 6);
    for (let sy = offset; sy < h; sy += 6) {
      ctx.fillRect(0, sy, w, 1);
    }
  }
  if (pack.texture === "dither") {
    ctx.fillStyle = hexRgba(p.accent, 0.07);
    for (let dy = Math.floor(h * 0.75); dy < h; dy += 8) {
      const shift = ((dy / 8) % 2) * 4;
      for (let dx = shift; dx < w; dx += 8) {
        ctx.fillRect(dx, dy, 3, 3);
      }
    }
  }
  if (pack.texture === "paper-layers") {
    ctx.shadowColor = hexRgba(p.ink, 0.12);
    ctx.shadowBlur = 12;
    ctx.shadowOffsetY = -4;
    ctx.fillStyle = hexRgba(p.surface, 0.5);
    ctx.beginPath();
    ctx.moveTo(0, h * 0.78);
    ctx.quadraticCurveTo(w * 0.3, h * 0.69, w * 0.6, h * 0.78);
    ctx.quadraticCurveTo(w * 0.84, h * 0.84, w, h * 0.74);
    ctx.lineTo(w, h);
    ctx.lineTo(0, h);
    ctx.closePath();
    ctx.fill();
  }
  ctx.restore();
}

function drawCard(ctx, x, y, w, h, pack, fill, stroke, radOverride) {
  const st = pack.stroke;
  const r = radOverride ?? pack.radii.card;
  ctx.save();
  ctx.shadowColor = st.color;
  ctx.shadowBlur = st.blur;
  ctx.shadowOffsetX = st.ox;
  ctx.shadowOffsetY = st.oy;
  roundRect(ctx, x, y, w, h, r);
  ctx.fillStyle = fill;
  ctx.fill();
  ctx.restore();

  ctx.save();
  roundRect(ctx, x, y, w, h, r);
  ctx.strokeStyle = stroke;
  ctx.lineWidth = st.width;
  ctx.stroke();
  if (st.style === "sketch") {
    ctx.strokeStyle = hexRgba(stroke, 0.32);
    ctx.lineWidth = 1;
    roundRect(ctx, x + 2, y + 2, w - 4, h - 4, Math.max(0, r - 2));
    ctx.stroke();
  }
  ctx.restore();
}

export class GameWorldEmbed {
  constructor(container, worldSpec, { styleId, soundCue, onEvent } = {}) {
    this.container = container;
    this.spec = worldSpec;
    this.pack = STYLE_PACKS[styleId || worldSpec.defaultStyle || "flat-vector"] || STYLE_PACKS["flat-vector"];
    this.soundCue = soundCue || (() => {});
    this.onEvent = onEvent || (() => {});
    this.reducedMotion = Boolean(window.matchMedia?.("(prefers-reduced-motion: reduce)").matches);

    this.beatIdx = 0;
    this.hoveredActionId = null;
    this.particles = [];
    this.shakeUntil = 0;
    this.pulseAnim = null;
    this.hitRegions = [];
    this.rafId = 0;
    this.destroyed = false;

    this._initWorldState();
    this._mountDom();
    this._startLoop();
  }

  _initWorldState() {
    const beat = this.spec.beats[this.beatIdx];
    this.cleared = false;
    this.beatCleared = false;
    this.causeText = beat.goal;
    this.coachBanner = "";
    this.coachKind = "info"; // "info" | "warn" | "ok"

    if (this.spec.archetype === "system_balancer") {
      this.value = beat.startVal;
      this.drift = beat.drift;
      this.holdCount = 0;
      this.stepCount = 0;
      this.history = [beat.startVal];
    } else {
      this.switches = { ...beat.initialSwitches };
      this.attempts = 0;
      this.pulseAnim = null;
    }
  }

  setStyle(styleId) {
    if (!STYLE_PACKS[styleId]) return;
    this.pack = STYLE_PACKS[styleId];
    this._syncContainerTheme();
    this.soundCue("tap");
  }

  selectBeat(idx) {
    if (idx < 0 || idx >= this.spec.beats.length) return;
    this.beatIdx = idx;
    this._initWorldState();
    this._renderDock();
    this._updateCauseBar();
    this.soundCue("tap");
  }

  restart() {
    this._initWorldState();
    this._renderDock();
    this._updateCauseBar();
    this.soundCue("tap");
  }

  destroy() {
    this.destroyed = true;
    if (this.rafId) window.cancelAnimationFrame(this.rafId);
    if (this.ro) this.ro.disconnect();
  }

  _syncContainerTheme() {
    const p = this.pack.palette;
    this.root.style.setProperty("--gw-bg", p.surface);
    this.root.style.setProperty("--gw-sky", p.sky);
    this.root.style.setProperty("--gw-ink", p.ink);
    this.root.style.setProperty("--gw-mid", p.mid);
    this.root.style.setProperty("--gw-accent", p.accent);
    this.root.style.setProperty("--gw-danger", p.danger);
    this.root.style.setProperty("--gw-success", p.success);
    this.root.style.setProperty("--gw-ground", p.ground);
    this.root.dataset.dark = this.pack.isDark ? "1" : "0";
  }

  _mountDom() {
    this.container.innerHTML = "";
    this.root = document.createElement("div");
    this.root.className = "gw-embed-root";

    this.canvasWrap = document.createElement("div");
    this.canvasWrap.className = "gw-canvas-wrap";

    this.canvas = document.createElement("canvas");
    this.canvas.className = "gw-canvas";
    this.canvas.setAttribute("role", "img");
    this.canvas.setAttribute("aria-label", `${this.spec.title}交互游戏画布`);
    this.ctx = this.canvas.getContext("2d");

    this.overlay = document.createElement("div");
    this.overlay.className = "gw-overlay";
    this.overlay.hidden = true;

    this.canvasWrap.appendChild(this.canvas);
    this.canvasWrap.appendChild(this.overlay);

    this.causeBar = document.createElement("div");
    this.causeBar.className = "gw-cause-bar";

    this.dock = document.createElement("div");
    this.dock.className = "gw-action-dock";

    this.root.appendChild(this.canvasWrap);
    this.root.appendChild(this.causeBar);
    this.root.appendChild(this.dock);
    this.container.appendChild(this.root);

    this._syncContainerTheme();
    this._bindCanvasInput();
    this._renderDock();
    this._updateCauseBar();

    this._resizeCanvas();
    if (typeof ResizeObserver !== "undefined") {
      this.ro = new ResizeObserver(() => this._resizeCanvas());
      this.ro.observe(this.canvasWrap);
    }
  }

  _resizeCanvas() {
    const rect = this.canvasWrap.getBoundingClientRect();
    const cssW = Math.max(300, Math.round(rect.width || 680));
    const cssH = Math.max(250, Math.min(350, Math.round(cssW * 0.48)));
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    this.cssW = cssW;
    this.cssH = cssH;
    this.canvas.style.width = `${cssW}px`;
    this.canvas.style.height = `${cssH}px`;
    this.canvas.width = Math.round(cssW * dpr);
    this.canvas.height = Math.round(cssH * dpr);
    this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  }

  _bindCanvasInput() {
    const getPos = (e) => {
      const r = this.canvas.getBoundingClientRect();
      return { x: e.clientX - r.left, y: e.clientY - r.top };
    };
    this.canvas.addEventListener("mousemove", (e) => {
      const { x, y } = getPos(e);
      let hit = null;
      for (const reg of this.hitRegions) {
        if (x >= reg.x && x <= reg.x + reg.w && y >= reg.y && y <= reg.y + reg.h) {
          hit = reg.id;
          break;
        }
      }
      this.canvas.style.cursor = hit ? "pointer" : "default";
      if (this.hoveredActionId !== hit) {
        this.hoveredActionId = hit;
        this._updateCauseBar();
      }
    });
    this.canvas.addEventListener("mouseleave", () => {
      this.hoveredActionId = null;
      this.canvas.style.cursor = "default";
      this._updateCauseBar();
    });
    this.canvas.addEventListener("click", (e) => {
      if (this.cleared || this.beatCleared) return;
      const { x, y } = getPos(e);
      for (const reg of this.hitRegions) {
        if (x >= reg.x && x <= reg.x + reg.w && y >= reg.y && y <= reg.y + reg.h) {
          if (reg.kind === "switch") this._toggleSwitch(reg.id);
          else if (reg.kind === "pulse") this._firePulse();
          break;
        }
      }
    });
  }

  _spawnParticles(cx, cy, color, count = 18) {
    if (this.reducedMotion) return;
    for (let i = 0; i < count; i++) {
      const ang = (Math.PI * 2 * i) / count + (Math.random() - 0.5) * 0.4;
      const spd = 45 + Math.random() * 110;
      this.particles.push({
        x: cx,
        y: cy,
        vx: Math.cos(ang) * spd,
        vy: Math.sin(ang) * spd - 20,
        life: 0.7 + Math.random() * 0.35,
        maxLife: 1.0,
        size: 3 + Math.random() * 4,
        color,
      });
    }
  }

  _applyBalancerAction(act) {
    if (this.cleared || this.beatCleared) return;
    this.stepCount += 1;
    const prev = this.value;
    const next = clamp(prev + act.delta + this.drift, 8, 96);
    this.value = next;
    this.history.push(next);
    if (this.history.length > 14) this.history.shift();

    const inBand = next >= this.spec.targetMin && next <= this.spec.targetMax;
    if (act.isTrap && !inBand) {
      this.holdCount = 0;
      this.shakeUntil = performance.now() + 340;
      this.coachKind = "warn";
      this.coachBanner = act.coachMsg;
      this.soundCue("warn");
      this._spawnParticles(this.cssW * 0.28, this.cssH * 0.5, this.pack.palette.danger, 14);
      this.onEvent({ type: "coach", message: act.coachMsg, clipSlot: "think_chin" });
    } else if (inBand) {
      this.holdCount += 1;
      this.coachKind = "ok";
      this.coachBanner = `漂亮！温度稳定在 ${next}°C 安全带内（保持 ${this.holdCount} / ${this.spec.holdRequired} 步）`;
      this.soundCue("ok");
      this._spawnParticles(this.cssW * 0.62, this.cssH * 0.48, this.pack.palette.success, 14);
      if (this.holdCount >= this.spec.holdRequired) {
        this._completeBeat();
      } else {
        this.onEvent({ type: "action", message: this.coachBanner, clipSlot: "speak_explain_a" });
      }
    } else {
      this.holdCount = 0;
      this.coachKind = "info";
      const dir = next > this.spec.targetMax ? "仍偏高，可继续微调散热" : "偏低了，点「温和补热脉宽」回调";
      this.coachBanner = `当前 ${next}°C（含自然升温 +${this.drift}°C）：${dir}`;
      this.soundCue("tap");
    }

    if (!this.beatCleared && this.stepCount >= this.spec.maxSteps) {
      this._showOverlay("本轮步数已满", "别灰心，控制好步幅就能稳稳锁定安全带。", "再挑战一次", () => this.restart());
      this.soundCue("warn");
      this.onEvent({ type: "coach", message: "这轮步数用完啦！记住避开满载冲击，用微调风阀平滑压回安全带，再试一次！", clipSlot: "think_chin" });
    }
    this._updateCauseBar();
    this._renderDock();
  }

  _toggleSwitch(id) {
    if (this.cleared || this.beatCleared || this.pulseAnim) return;
    this.switches[id] = !this.switches[id];
    const sw = this.spec.switches.find((s) => s.id === id);
    this.coachKind = sw?.isDanger && this.switches[id] ? "warn" : "info";
    this.coachBanner = `${sw?.label || id}已切换为「${this.switches[id] ? "接通" : "断开"}」` +
      (sw?.isDanger && this.switches[id] ? "（注意：该支路会形成正反馈循环！）" : "，点击「发射信号脉冲」验证通路。");
    this.soundCue("tap");
    this._renderDock();
    this._updateCauseBar();
  }

  _firePulse() {
    if (this.cleared || this.beatCleared || this.pulseAnim) return;
    this.attempts += 1;
    const beat = this.spec.beats[this.beatIdx];
    const req = beat.requiredSwitches;
    const isTrap = Boolean(this.switches.sw_bypass);
    const ok = !isTrap && Object.keys(req).every((k) => Boolean(this.switches[k]) === Boolean(req[k]));

    this.pulseAnim = {
      startMs: performance.now(),
      durationMs: this.reducedMotion ? 160 : 880,
      ok,
      isTrap,
    };
    this.soundCue("tap");
  }

  _finishPulse() {
    const anim = this.pulseAnim;
    this.pulseAnim = null;
    if (!anim) return;
    if (anim.ok) {
      this.coachKind = "ok";
      this.coachBanner = "负反馈信号顺利通过反相比较门与阻尼缓冲器，成功抵达稳态执行终端！";
      this._spawnParticles(this.cssW * 0.85, this.cssH * 0.45, this.pack.palette.success, 24);
      this._completeBeat();
    } else if (anim.isTrap) {
      this.shakeUntil = performance.now() + 340;
      this.coachKind = "warn";
      this.coachBanner = "正反馈旁路未断开！误差信号被直接放大并回灌，先断开「正反馈旁路」再发射。";
      this.soundCue("warn");
      this._spawnParticles(this.cssW * 0.51, this.cssH * 0.72, this.pack.palette.danger, 16);
      this.onEvent({ type: "coach", message: this.coachBanner, clipSlot: "think_chin" });
    } else {
      this.shakeUntil = performance.now() + 260;
      this.coachKind = "warn";
      this.coachBanner = "信号在主干通路中断！请检查「反相比较门」和「阻尼缓冲器」是否全部接通。";
      this.soundCue("warn");
      this.onEvent({ type: "coach", message: this.coachBanner, clipSlot: "think_chin" });
    }
    this._updateCauseBar();
    this._renderDock();
  }

  _completeBeat() {
    this.beatCleared = true;
    const isLast = this.beatIdx >= this.spec.beats.length - 1;
    this.soundCue("win");
    this._spawnParticles(this.cssW * 0.5, this.cssH * 0.42, this.pack.palette.success, 28);
    if (isLast) {
      this.cleared = true;
      const msg = `太棒了！《${this.spec.title}》全部 3 个节拍已通过规则验算并完美通关！`;
      this._showOverlay("本关通关", msg, "再挑战一次", () => {
        this.beatIdx = 0;
        this.restart();
      });
      this.onEvent({ type: "world_clear", worldId: this.spec.id, message: msg, clipSlot: "react_celebrate" });
    } else {
      const nextBeat = this.spec.beats[this.beatIdx + 1];
      const msg = `已完成「${this.spec.beats[this.beatIdx].label}」节拍！下一节拍「${nextBeat.label}」难度升级。`;
      this._showOverlay(`节拍通过 · ${this.spec.beats[this.beatIdx].label}`, msg, `进入「${nextBeat.label}」节拍`, () => {
        this.beatIdx += 1;
        this.restart();
      });
      this.onEvent({ type: "beat_clear", worldId: this.spec.id, beatIdx: this.beatIdx, message: msg, clipSlot: "react_celebrate" });
    }
  }

  _showOverlay(title, desc, btnLabel, onClick) {
    this.overlay.hidden = false;
    this.overlay.innerHTML = "";
    const box = document.createElement("div");
    box.className = "gw-overlay-card";
    const h = document.createElement("h4");
    h.textContent = title;
    const p = document.createElement("p");
    p.textContent = desc;
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "primary-action-btn";
    btn.textContent = btnLabel;
    btn.addEventListener("click", () => {
      this.overlay.hidden = true;
      onClick();
    });
    box.append(h, p, btn);
    this.overlay.appendChild(box);
  }

  _updateCauseBar() {
    let previewText = "";
    if (this.spec.archetype === "system_balancer" && this.hoveredActionId) {
      const act = this.spec.actions.find((a) => a.id === this.hoveredActionId);
      if (act) {
        const pred = clamp(this.value + act.delta + this.drift, 8, 96);
        const safe = pred >= this.spec.targetMin && pred <= this.spec.targetMax;
        previewText = `因果预览：${act.label}（${act.delta > 0 ? "+" : ""}${act.delta}°C）叠加漂移 +${this.drift}°C → 预计 ${pred}°C（${safe ? "落入安全带" : pred < this.spec.targetMin ? "将低于下限超调" : "仍高于安全带"}）`;
      }
    } else if (this.spec.archetype === "flow_router" && this.hoveredActionId) {
      const sw = this.spec.switches.find((s) => s.id === this.hoveredActionId);
      if (sw) previewText = `节点说明：${sw.label} · ${sw.desc}`;
    }

    const msg = previewText || this.coachBanner || this.causeText;
    this.causeBar.dataset.kind = previewText ? "preview" : this.coachKind;
    this.causeBar.textContent = msg;
  }

  _renderDock() {
    this.overlay.hidden = !(this.cleared || this.beatCleared);
    this.dock.innerHTML = "";

    if (this.spec.archetype === "system_balancer") {
      this.spec.actions.forEach((act) => {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = `gw-dock-btn${act.isTrap ? " is-trap" : ""}`;
        btn.innerHTML = `<strong>${act.label}</strong><span>${act.delta > 0 ? "+" : ""}${act.delta}°C</span>`;
        btn.disabled = this.cleared || this.beatCleared;
        btn.addEventListener("mouseenter", () => {
          this.hoveredActionId = act.id;
          this._updateCauseBar();
        });
        btn.addEventListener("mouseleave", () => {
          this.hoveredActionId = null;
          this._updateCauseBar();
        });
        btn.addEventListener("click", () => this._applyBalancerAction(act));
        this.dock.appendChild(btn);
      });
    } else {
      this.spec.switches.forEach((sw) => {
        const on = Boolean(this.switches[sw.id]);
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = `gw-dock-btn${on ? " is-on" : ""}${sw.isDanger && on ? " is-trap" : ""}`;
        btn.innerHTML = `<strong>${sw.label}</strong><span>${on ? "已接通" : "已断开"}</span>`;
        btn.disabled = this.cleared || this.beatCleared;
        btn.addEventListener("mouseenter", () => {
          this.hoveredActionId = sw.id;
          this._updateCauseBar();
        });
        btn.addEventListener("mouseleave", () => {
          this.hoveredActionId = null;
          this._updateCauseBar();
        });
        btn.addEventListener("click", () => this._toggleSwitch(sw.id));
        this.dock.appendChild(btn);
      });
      const fireBtn = document.createElement("button");
      fireBtn.type = "button";
      fireBtn.className = "gw-dock-btn is-primary";
      fireBtn.innerHTML = `<strong>发射信号脉冲</strong><span>验证闭环</span>`;
      fireBtn.disabled = this.cleared || this.beatCleared;
      fireBtn.addEventListener("click", () => this._firePulse());
      this.dock.appendChild(fireBtn);
    }
  }

  _startLoop() {
    let lastMs = performance.now();
    const tick = (nowMs) => {
      if (this.destroyed) return;
      const dt = Math.min(0.05, Math.max(0.004, (nowMs - lastMs) / 1000));
      lastMs = nowMs;

      if (this.pulseAnim && nowMs - this.pulseAnim.startMs >= this.pulseAnim.durationMs) {
        this._finishPulse();
      }
      this._updateParticles(dt);
      this._drawFrame(nowMs);
      this.rafId = window.requestAnimationFrame(tick);
    };
    this.rafId = window.requestAnimationFrame(tick);
  }

  _updateParticles(dt) {
    for (let i = this.particles.length - 1; i >= 0; i--) {
      const pt = this.particles[i];
      pt.x += pt.vx * dt;
      pt.y += pt.vy * dt;
      pt.vy += 180 * dt;
      pt.life -= dt;
      if (pt.life <= 0) this.particles.splice(i, 1);
    }
  }

  _drawFrame(nowMs) {
    const ctx = this.ctx;
    const w = this.cssW || 680;
    const h = this.cssH || 310;
    const pack = this.pack;
    const p = pack.palette;
    const tSec = nowMs * 0.001;

    ctx.save();
    if (nowMs < this.shakeUntil && !this.reducedMotion) {
      const amp = ((this.shakeUntil - nowMs) / 340) * 5;
      ctx.translate((Math.random() - 0.5) * amp * 2, (Math.random() - 0.5) * amp * 2);
    }

    drawBackdrop(ctx, w, h, pack, tSec, this.reducedMotion);
    this.hitRegions = [];

    // Top Chinese HUD strip (responsive for narrow mobile widths)
    const beat = this.spec.beats[this.beatIdx];
    const compactHud = w < 520;
    ctx.font = `700 ${compactHud ? 11 : 13}px ${FONT_UI}`;
    const hudH = 34;
    drawCard(ctx, 14, 12, w - 28, hudH, pack, hexRgba(p.surface, pack.isDark ? 0.92 : 0.96), hexRgba(p.ink, 0.14), 9);

    ctx.fillStyle = p.accent;
    const leftHud = compactHud
      ? `${this.beatIdx + 1}/${this.spec.beats.length} ${beat.label}`
      : `节拍 ${this.beatIdx + 1}/${this.spec.beats.length} · ${beat.label}`;
    ctx.fillText(leftHud, 24, 33);

    ctx.font = `600 ${compactHud ? 11 : 13}px ${FONT_UI}`;
    ctx.fillStyle = p.ink;
    if (this.spec.archetype === "system_balancer") {
      const metrics = compactHud
        ? `${this.value}°C  保持 ${this.holdCount}/${this.spec.holdRequired}  步 ${this.stepCount}/${this.spec.maxSteps}`
        : `稳态 ${this.value}°C   保持 ${this.holdCount}/${this.spec.holdRequired}   步数 ${this.stepCount}/${this.spec.maxSteps}   自然漂移 +${this.drift}°C`;
      const mw = ctx.measureText(metrics).width;
      ctx.fillText(metrics, w - 24 - mw, 33);
      this._drawBalancerScene(ctx, w, h, pack, tSec);
    } else {
      const metrics = compactHud
        ? `尝试 ${this.attempts} 次 · 点击节点`
        : `尝试 ${this.attempts} 次   点击画布节点或下方按钮切换开关`;
      const mw = ctx.measureText(metrics).width;
      ctx.fillText(metrics, w - 24 - mw, 33);
      this._drawRouterScene(ctx, w, h, pack, nowMs, tSec);
    }

    // Particles
    for (const pt of this.particles) {
      ctx.save();
      ctx.globalAlpha = clamp(pt.life / pt.maxLife, 0, 1);
      ctx.fillStyle = pt.color;
      ctx.beginPath();
      ctx.arc(pt.x, pt.y, pt.size, 0, Math.PI * 2);
      ctx.fill();
      ctx.restore();
    }

    ctx.restore();
  }

  _drawBalancerScene(ctx, w, h, pack, tSec) {
    const p = pack.palette;
    const topY = 58;
    const botY = h - 18;
    const sceneH = botY - topY;

    // Left: Vertical Thermodynamic Gauge
    const gx = 24;
    const gw = Math.min(180, Math.max(130, Math.round(w * 0.25)));
    drawCard(ctx, gx, topY, gw, sceneH, pack, p.surface, hexRgba(p.ink, 0.18));

    ctx.font = `700 13px ${FONT_UI}`;
    ctx.fillStyle = p.mid;
    ctx.fillText("核心热负荷仪表", gx + 14, topY + 24);

    const barX = gx + 28;
    const barW = 36;
    const barTop = topY + 40;
    const barBot = botY - 22;
    const barH = barBot - barTop;

    const valToY = (v) => barBot - ((clamp(v, 0, 100) / 100) * barH);

    // Track
    roundRect(ctx, barX, barTop, barW, barH, 8);
    ctx.fillStyle = hexRgba(p.ink, pack.isDark ? 0.16 : 0.08);
    ctx.fill();

    // Target safe band [42..62]
    const yHi = valToY(this.spec.targetMax);
    const yLo = valToY(this.spec.targetMin);
    ctx.fillStyle = hexRgba(p.success, 0.26);
    ctx.fillRect(barX - 4, yHi, barW + 8, yLo - yHi);
    ctx.strokeStyle = p.success;
    ctx.lineWidth = 2;
    ctx.strokeRect(barX - 4, yHi, barW + 8, yLo - yHi);

    // Fill level
    const curY = valToY(this.value);
    const inBand = this.value >= this.spec.targetMin && this.value <= this.spec.targetMax;
    const fillCol = inBand ? p.success : this.value > this.spec.targetMax ? p.danger : p.warning;
    roundRect(ctx, barX + 3, curY, barW - 6, barBot - curY, 5);
    ctx.fillStyle = fillCol;
    ctx.fill();

    // Current readout (top) & Safe band label (bottom — zero overlap with hover preview!)
    ctx.font = `800 22px ${FONT_UI}`;
    ctx.fillStyle = fillCol;
    ctx.fillText(`${this.value}°C`, barX + barW + 14, topY + 66);
    ctx.font = `600 12px ${FONT_UI}`;
    ctx.fillStyle = p.success;
    ctx.fillText("目标带", barX + barW + 14, barBot - 18);
    ctx.fillText(`${this.spec.targetMin}-${this.spec.targetMax}°C`, barX + barW + 14, barBot - 2);

    // Hover speculative preview ghost marker (drawn cleanly with backing pill)
    if (this.hoveredActionId) {
      const act = this.spec.actions.find((a) => a.id === this.hoveredActionId);
      if (act) {
        const pred = clamp(this.value + act.delta + this.drift, 8, 96);
        const py = clamp(valToY(pred), topY + 86, barBot - 38);
        ctx.save();
        ctx.setLineDash([4, 3]);
        ctx.strokeStyle = p.accent;
        ctx.lineWidth = 2;
        ctx.beginPath();
        ctx.moveTo(barX - 8, valToY(pred));
        ctx.lineTo(barX + barW + 8, valToY(pred));
        ctx.stroke();
        ctx.setLineDash([]);
        roundRect(ctx, barX + barW + 10, py - 11, 62, 22, 6);
        ctx.fillStyle = pack.isDark ? "#0D1626" : "#FFFFFF";
        ctx.fill();
        ctx.strokeStyle = p.accent;
        ctx.lineWidth = 1.4;
        ctx.stroke();
        ctx.font = `700 12px ${FONT_UI}`;
        ctx.fillStyle = p.accent;
        ctx.fillText(`→ ${pred}°C`, barX + barW + 16, py + 4);
        ctx.restore();
      }
    }

    // Right: Live History Convergence Plot
    const rx = gx + gw + 16;
    const rw = w - rx - 24;
    drawCard(ctx, rx, topY, rw, sceneH, pack, p.surface, hexRgba(p.ink, 0.18));

    ctx.font = `700 13px ${FONT_UI}`;
    ctx.fillStyle = p.mid;
    ctx.fillText("实时热负荷轨迹与安全稳态带", rx + 16, topY + 24);

    const px1 = rx + 24;
    const py1 = topY + 38;
    const px2 = rx + rw - 18;
    const py2 = botY - 26;
    const ph = py2 - py1;
    const pw = px2 - px1;
    const pValY = (v) => py2 - (clamp(v, 0, 100) / 100) * ph;

    // Safe band fill
    const syHi = pValY(this.spec.targetMax);
    const syLo = pValY(this.spec.targetMin);
    ctx.fillStyle = hexRgba(p.success, 0.16);
    ctx.fillRect(px1, syHi, pw, syLo - syHi);
    ctx.strokeStyle = hexRgba(p.success, 0.65);
    ctx.setLineDash([5, 4]);
    ctx.beginPath();
    ctx.moveTo(px1, syHi);
    ctx.lineTo(px2, syHi);
    ctx.moveTo(px1, syLo);
    ctx.lineTo(px2, syLo);
    ctx.stroke();
    ctx.setLineDash([]);

    // Axes
    ctx.strokeStyle = hexRgba(p.ink, 0.25);
    ctx.lineWidth = 1.5;
    ctx.beginPath();
    ctx.moveTo(px1, py1);
    ctx.lineTo(px1, py2);
    ctx.lineTo(px2, py2);
    ctx.stroke();

    // Plot line
    const n = this.history.length;
    const stepX = pw / Math.max(8, 12);
    ctx.beginPath();
    for (let i = 0; i < n; i++) {
      const vx = px1 + i * stepX + 10;
      const vy = pValY(this.history[i]);
      if (i === 0) ctx.moveTo(vx, vy);
      else ctx.lineTo(vx, vy);
    }
    ctx.strokeStyle = p.accent;
    ctx.lineWidth = 3;
    ctx.stroke();

    // Points
    for (let i = 0; i < n; i++) {
      const vx = px1 + i * stepX + 10;
      const vy = pValY(this.history[i]);
      const okPt = this.history[i] >= this.spec.targetMin && this.history[i] <= this.spec.targetMax;
      ctx.beginPath();
      ctx.arc(vx, vy, i === n - 1 ? 6 : 4, 0, Math.PI * 2);
      ctx.fillStyle = okPt ? p.success : p.accent;
      ctx.fill();
      if (i === n - 1 && !this.reducedMotion) {
        const pulse = 7 + Math.sin(tSec * 5) * 2.5;
        ctx.beginPath();
        ctx.arc(vx, vy, pulse, 0, Math.PI * 2);
        ctx.strokeStyle = hexRgba(okPt ? p.success : p.accent, 0.45);
        ctx.lineWidth = 2;
        ctx.stroke();
      }
    }

    // Hold progress ticks at bottom-right of plot
    const dotsX = px2 - 120;
    ctx.font = `600 12px ${FONT_UI}`;
    ctx.fillStyle = p.mid;
    ctx.fillText("稳态连持：", dotsX - 58, py2 + 18);
    for (let k = 0; k < this.spec.holdRequired; k++) {
      const dx = dotsX + k * 28;
      roundRect(ctx, dx, py2 + 7, 20, 11, 4);
      ctx.fillStyle = k < this.holdCount ? p.success : hexRgba(p.ink, 0.16);
      ctx.fill();
    }
  }

  _drawRouterScene(ctx, w, h, pack, nowMs, tSec) {
    const p = pack.palette;
    const srcPos = { x: w * 0.13, y: h * 0.50 };
    const dstPos = { x: w * 0.87, y: h * 0.50 };
    const nodes = {};
    for (const sw of this.spec.switches) {
      nodes[sw.id] = { x: w * sw.x, y: h * sw.y, sw };
    }

    const drawWire = (a, b, active, isDanger = false) => {
      ctx.save();
      ctx.beginPath();
      ctx.moveTo(a.x, a.y);
      ctx.lineTo(b.x, b.y);
      ctx.strokeStyle = active ? (isDanger ? p.danger : p.accent) : hexRgba(p.mid, 0.35);
      ctx.lineWidth = active ? 4 : 2;
      if (!active) ctx.setLineDash([6, 5]);
      ctx.stroke();
      ctx.restore();
    };

    const invOn = Boolean(this.switches.sw_invert);
    const dampOn = Boolean(this.switches.sw_damper);
    const bypOn = Boolean(this.switches.sw_bypass);

    // Main negative feedback path
    drawWire(srcPos, nodes.sw_invert, invOn);
    drawWire(nodes.sw_invert, nodes.sw_damper, invOn && dampOn);
    drawWire(nodes.sw_damper, dstPos, invOn && dampOn && !bypOn);
    // Danger positive feedback bypass
    drawWire(srcPos, nodes.sw_bypass, bypOn, true);
    drawWire(nodes.sw_bypass, dstPos, bypOn, true);

    // Source & Target Terminals
    const drawTerminal = (pos, title, sub, col, clickablePulse = false) => {
      const bw = 112;
      const bh = 62;
      const bx = pos.x - bw / 2;
      const by = pos.y - bh / 2;
      drawCard(ctx, bx, by, bw, bh, pack, p.surface, col, 12);
      ctx.font = `700 13px ${FONT_UI}`;
      ctx.fillStyle = col;
      ctx.textAlign = "center";
      ctx.fillText(title, pos.x, pos.y - 4);
      ctx.font = `600 11px ${FONT_UI}`;
      ctx.fillStyle = p.mid;
      ctx.fillText(sub, pos.x, pos.y + 15);
      ctx.textAlign = "left";
      if (clickablePulse) {
        this.hitRegions.push({ id: "pulse", kind: "pulse", x: bx, y: by, w: bw, h: bh });
      }
    };

    drawTerminal(srcPos, "热敏传感源", "点击发射脉冲", p.accent, true);
    drawTerminal(dstPos, "稳态执行端", "目标安全闭环", p.success, false);

    // Switch nodes
    for (const sw of this.spec.switches) {
      const pos = nodes[sw.id];
      const on = Boolean(this.switches[sw.id]);
      const hovered = this.hoveredActionId === sw.id;
      const bw = 128;
      const bh = 62;
      const bx = pos.x - bw / 2;
      const by = pos.y - bh / 2;
      const strokeCol = sw.isDanger ? (on ? p.danger : p.mid) : (on ? p.accent : p.warning);
      const fillCol = hovered ? hexRgba(strokeCol, 0.16) : p.surface;

      drawCard(ctx, bx, by, bw, bh, pack, fillCol, strokeCol, 12);
      ctx.textAlign = "center";
      ctx.font = `700 13px ${FONT_UI}`;
      ctx.fillStyle = p.ink;
      ctx.fillText(sw.label, pos.x, pos.y - 5);
      ctx.font = `700 12px ${FONT_UI}`;
      ctx.fillStyle = strokeCol;
      ctx.fillText(on ? "● 已接通（点击切换）" : "○ 已断开（点击切换）", pos.x, pos.y + 16);
      ctx.textAlign = "left";

      // Beat-0 onboarding halo on first switch when off
      if (this.beatIdx === 0 && sw.id === "sw_invert" && !on && !this.reducedMotion) {
        const pad = 4 + Math.sin(tSec * 5) * 2.5;
        ctx.save();
        roundRect(ctx, bx - pad, by - pad, bw + pad * 2, bh + pad * 2, 14);
        ctx.strokeStyle = hexRgba(p.accent, 0.75);
        ctx.lineWidth = 2.5;
        ctx.stroke();
        ctx.font = `700 11px ${FONT_UI}`;
        ctx.fillStyle = p.accent;
        ctx.fillText("先点这里", bx + 4, by - 8);
        ctx.restore();
      }
      this.hitRegions.push({ id: sw.id, kind: "switch", x: bx, y: by, w: bw, h: bh });
    }

    // Animated pulse packet
    if (this.pulseAnim) {
      const prog = clamp((nowMs - this.pulseAnim.startMs) / this.pulseAnim.durationMs, 0, 1);
      const pts = this.pulseAnim.isTrap
        ? [srcPos, nodes.sw_bypass, dstPos]
        : [srcPos, nodes.sw_invert, nodes.sw_damper, dstPos];
      const segCount = pts.length - 1;
      const scaled = prog * segCount;
      const idx = Math.min(segCount - 1, Math.floor(scaled));
      const f = scaled - idx;
      const px = pts[idx].x + (pts[idx + 1].x - pts[idx].x) * f;
      const py = pts[idx].y + (pts[idx + 1].y - pts[idx].y) * f;
      ctx.save();
      ctx.beginPath();
      ctx.arc(px, py, 9, 0, Math.PI * 2);
      ctx.fillStyle = this.pulseAnim.ok ? p.success : p.danger;
      ctx.shadowColor = this.pulseAnim.ok ? p.success : p.danger;
      ctx.shadowBlur = 16;
      ctx.fill();
      ctx.restore();
    }
  }
}
