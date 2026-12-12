// The public sample lesson runs these two scenarios entirely in the browser.
import { paintLabBackdrop, paintBalancer, paintRouter } from "./lab-instruments.js";

export const STYLE_PACKS = {
  "flat-vector": {
    id: "flat-vector",
    labelZh: "明快矢量",
    palette: {
      sky: "#F1F5F9",
      surface: "#FFFFFF",
      ink: "#16212E",
      accent: "#097484",
      danger: "#D64545",
      success: "#24725e",
      mid: "#5F7083",
      ground: "#E2EAF2",
    },
    texture: "grid",
  },
  "ink-and-paper": {
    id: "ink-and-paper",
    labelZh: "纸墨手绘",
    palette: {
      sky: "#F6EFE1",
      surface: "#FFFDF7",
      ink: "#231F1B",
      accent: "#BD442E",
      danger: "#A62626",
      success: "#2D7050",
      mid: "#6E6354",
      ground: "#EAE0CA",
    },
    texture: "paper-grain",
  },
  "neon-instrument": {
    id: "neon-instrument",
    labelZh: "铜金仪表",
    palette: {
      sky: "#f7f5ed",
      surface: "#fffdf7",
      ink: "#193b44",
      accent: "#176d70",
      danger: "#a64235",
      success: "#2e7260",
      mid: "#526766",
      ground: "#ece7d9",
      metal: "#976220",
      plot: "#edf4f4",
    },
    texture: "brass",
  },
  "cozy-pixel": {
    id: "cozy-pixel",
    labelZh: "暖意像素",
    palette: {
      sky: "#F8EFD8",
      surface: "#FFF9E8",
      ink: "#2E2119",
      accent: "#a74926",
      danger: "#C73A4A",
      success: "#32643f",
      mid: "#7B6354",
      ground: "#EAD9B8",
    },
    texture: "dither",
  },
  "paper-cut-theatre": {
    id: "paper-cut-theatre",
    labelZh: "剪纸剧场",
    palette: {
      sky: "#E7EFF6",
      surface: "#FCFBF7",
      ink: "#212630",
      accent: "#3D5CC9",
      danger: "#C93D4D",
      success: "#276d58",
      mid: "#667080",
      ground: "#D6E1EC",
    },
    texture: "paper-layers",
  },
};

export const STYLE_PACK_LIST = [
  STYLE_PACKS["flat-vector"],
  STYLE_PACKS["ink-and-paper"],
  STYLE_PACKS["neon-instrument"],
  STYLE_PACKS["cozy-pixel"],
  STYLE_PACKS["paper-cut-theatre"],
];

function clamp(value, low, high) {
  return Math.max(low, Math.min(high, value));
}

export class GameWorldEmbed {
  constructor(container, worldSpec, { styleId, soundCue, onEvent, completedBeats = new Set() } = {}) {
    this.container = container;
    this.spec = worldSpec;
    this.pack = STYLE_PACKS[styleId || worldSpec.defaultStyle || "flat-vector"] || STYLE_PACKS["flat-vector"];
    this.soundCue = soundCue || (() => {});
    this.onEvent = onEvent || (() => {});
    this.reducedMotion = Boolean(window.matchMedia?.("(prefers-reduced-motion: reduce)").matches);

    this.beatIdx = 0;
    this.completedBeats = completedBeats;
    this.hoveredActionId = null;
    this.particles = [];
    this.pulseAnim = null;
    this.hitRegions = [];
    this.rafId = 0;
    this.destroyed = false;

    this._initWorldState();
    this._mountDom();
  }

  _initWorldState() {
    const beat = this.spec.beats[this.beatIdx];
    this.beatCleared = false;
    this.exhausted = false;
    this.hoveredActionId = null;
    this.particles = [];
    this.causeText = beat.goal;
    this.coachBanner = "";
    this.coachKind = "info"; // "info" | "warn" | "ok"

    if (this.spec.archetype === "system_balancer") {
      this.value = beat.startVal;
      this.dialValue = this.value;
      this.valueStartedAt = 0;
      this.drift = beat.drift;
      this.holdCount = 0;
      this.stepCount = 0;
      this.history = [beat.startVal];
    } else {
      this.switches = { ...beat.initialSwitches };
      this.attempts = 0;
      this.arrived = false;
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
    this.restart();
  }

  restart() {
    const fromOverlay = this.overlay.contains(document.activeElement);
    this.overlay.hidden = true;
    this._initWorldState();
    this._renderDock();
    this._updateCauseBar();
    if (fromOverlay) this.dock.querySelector("button").focus({ preventScroll: true });
    this.soundCue("tap");
    this.onEvent({ type: "beat_select", beatIdx: this.beatIdx });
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
    this.root.dataset.style = this.pack.id;
    this._requestFrame();
  }

  _mountDom() {
    this.container.innerHTML = "";
    this.root = document.createElement("div");
    this.root.className = "gw-embed-root";
    this.status = document.createElement("div");
    this.status.className = "gw-status";
    this.phase = document.createElement("strong");
    this.metrics = document.createElement("span");
    this.status.append(this.phase, this.metrics);

    this.canvasWrap = document.createElement("div");
    this.canvasWrap.className = "gw-canvas-wrap";
    this.canvasWrap.dataset.mechanic = this.spec.archetype;

    this.canvas = document.createElement("canvas");
    this.canvas.className = "gw-canvas";
    this.canvas.setAttribute("role", "img");
    this.canvas.setAttribute("aria-label", `${this.spec.title}交互游戏画布`);
    this.ctx = this.canvas.getContext("2d");

    this.overlay = document.createElement("div");
    this.overlay.className = "gw-overlay";
    this.overlay.setAttribute("role", "region");
    this.overlay.hidden = true;

    this.canvasWrap.appendChild(this.canvas);
    this.canvasWrap.appendChild(this.overlay);

    this.causeBar = document.createElement("div");
    this.causeBar.className = "gw-cause-bar";
    this.causeBar.setAttribute("role", "status");

    this.dock = document.createElement("div");
    this.dock.className = "gw-action-dock";

    this.root.append(this.status, this.canvasWrap);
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
    const cssW = Math.max(1, Math.round(rect.width || 680));
    const cssH = Math.max(1, Math.round(rect.height || 284));
    const dpr = Math.min(2, Math.max(1.5, window.devicePixelRatio || 1));
    if (this.cssW === cssW && this.cssH === cssH && this.dpr === dpr) return;
    this.cssW = cssW;
    this.cssH = cssH;
    this.dpr = dpr;
    this.canvas.width = Math.round(cssW * dpr);
    this.canvas.height = Math.round(cssH * dpr);
    this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    this._requestFrame();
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
      if (this.beatCleared || this.exhausted) return;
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
    if (this.beatCleared || this.exhausted) return;
    this.stepCount += 1;
    const prev = this.value;
    const next = clamp(prev + act.delta + this.drift, 8, 96);
    this.dialValue = prev;
    this.valueStartedAt = performance.now();
    this.value = next;
    this.hoveredActionId = null;
    this.history.push(next);
    if (this.history.length > 14) this.history.shift();

    const inBand = next >= this.spec.targetMin && next <= this.spec.targetMax;
    if (act.isTrap && next < this.spec.targetMin) {
      this.holdCount = 0;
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
      this.exhausted = true;
      this._showOverlay("本轮步数已满", "别灰心，控制好步幅就能稳稳锁定安全带。", "再挑战一次", () => this.restart());
      this.soundCue("warn");
      this.onEvent({ type: "coach", message: "这轮步数用完啦！记住避开满载冲击，用微调风阀平滑压回安全带，再试一次！", clipSlot: "think_chin" });
    }
    this._updateCauseBar();
    this._renderDock();
  }

  _toggleSwitch(id) {
    if (this.beatCleared || this.exhausted || this.pulseAnim) return;
    this.switches[id] = !this.switches[id];
    this.hoveredActionId = null;
    const sw = this.spec.switches.find((s) => s.id === id);
    this.coachKind = sw?.isDanger && this.switches[id] ? "warn" : "info";
    this.coachBanner = `${sw?.label || id}已切换为「${this.switches[id] ? "接通" : "断开"}」` +
      (sw?.isDanger && this.switches[id] ? "（注意：该支路会形成正反馈循环！）" : "，点击「发射信号脉冲」验证通路。");
    this.soundCue("tap");
    this._renderDock();
    this._updateCauseBar();
  }

  _firePulse() {
    if (this.beatCleared || this.exhausted || this.pulseAnim) return;
    this.attempts += 1;
    this.hoveredActionId = null;
    const beat = this.spec.beats[this.beatIdx];
    const req = beat.requiredSwitches;
    const isTrap = Boolean(this.switches.sw_bypass);
    const ok = !isTrap && Object.keys(req).every((k) => Boolean(this.switches[k]) === Boolean(req[k]));

    this.pulseAnim = {
      startMs: performance.now(),
      durationMs: this.reducedMotion ? 160 : 1050,
      ok,
      isTrap,
    };
    this.coachKind = "info";
    this.coachBanner = "正在检验通路…";
    this.soundCue("tap");
    this._renderDock();
    this._updateCauseBar();
  }

  _finishPulse() {
    const anim = this.pulseAnim;
    this.pulseAnim = null;
    if (!anim) return;
    if (anim.ok) {
      this.arrived = true;
      this.coachKind = "ok";
      this.coachBanner = "负反馈信号顺利通过反相比较门与阻尼缓冲器，成功抵达稳态执行终端！";
      this._spawnParticles(this.cssW * 0.85, this.cssH * 0.45, this.pack.palette.success, 24);
      this._completeBeat();
    } else if (anim.isTrap) {
      this.coachKind = "warn";
      this.coachBanner = "正反馈旁路未断开！误差信号被直接放大并回灌，先断开「正反馈旁路」再发射。";
      this.soundCue("warn");
      this._spawnParticles(this.cssW * 0.51, this.cssH * 0.72, this.pack.palette.danger, 16);
      this.onEvent({ type: "coach", message: this.coachBanner, clipSlot: "think_chin" });
    } else {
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
    this.completedBeats.add(this.beatIdx);
    const beat = this.spec.beats[this.beatIdx];
    const completedBeats = [...this.completedBeats];
    this.soundCue("win");
    this._spawnParticles(this.cssW * .50, this.cssH * .42, this.pack.palette.success, 18);
    const next = this.spec.beats.findIndex((_, index) => index > this.beatIdx && !this.completedBeats.has(index));
    const pending = next >= 0 ? next : this.spec.beats.findIndex((_, index) => !this.completedBeats.has(index));

    if (pending < 0) {
      const message = `《${this.spec.title}》的三项实验均已通过。`;
      this._showOverlay("实验全部通过", message, "重新挑战", () => {
        this.completedBeats.clear();
        this.selectBeat(0);
      });
      this.onEvent({ type: "world_clear", worldId: this.spec.id, beatIdx: this.beatIdx, completedBeats, message, clipSlot: "react_celebrate" });
    } else {
      const stage = this.spec.beats[pending].label;
      const message = `「${beat.label}」已完成，接下来进入「${stage}」。`;
      this._showOverlay(`${beat.label}通过`, message, `进入${stage}`, () => this.selectBeat(pending));
      this.onEvent({ type: "beat_clear", worldId: this.spec.id, beatIdx: this.beatIdx, completedBeats, message, clipSlot: "react_celebrate" });
    }
  }

  _showOverlay(title, desc, btnLabel, onClick) {
    this.overlay.hidden = false;
    this.overlay.innerHTML = "";
    const box = document.createElement("div");
    box.className = "gw-overlay-card";
    const h = document.createElement("h4");
    h.textContent = title;
    this.overlay.setAttribute("aria-label", title);
    const p = document.createElement("p");
    p.textContent = desc;
    const btn = document.createElement("button");
    btn.type = "button";
    btn.textContent = btnLabel;
    btn.addEventListener("click", () => {
      this.overlay.hidden = true;
      onClick();
    });
    box.append(h, p, btn);
    this.overlay.appendChild(box);
    // Give keyboard users a next action, and bring the result into view on narrow screens.
    btn.focus({ preventScroll: true });
    btn.scrollIntoView({ block: "nearest" });
  }

  _updateCauseBar() {
    let previewText = "";
    if (this.spec.archetype === "system_balancer" && this.hoveredActionId && !this.exhausted && !this.beatCleared) {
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
    if (this.causeBar.textContent !== msg) this.causeBar.textContent = msg;
    const balancer = this.spec.archetype === "system_balancer";
    this.phase.textContent = `${this.spec.beats[this.beatIdx].label} · ${this.beatIdx + 1}/${this.spec.beats.length}`;
    this.metrics.textContent = balancer
      ? `连续稳态 ${this.holdCount}/${this.spec.holdRequired} · 步数 ${this.stepCount}/${this.spec.maxSteps} · 漂移 +${this.drift}°C`
      : `尝试 ${this.attempts} 次 · ${this.pulseAnim ? "脉冲发射中" : "切换开关后发射"}`;
    this.canvas.setAttribute("aria-label", balancer
      ? `核心温度 ${this.value}°C，目标区间 ${this.spec.targetMin} 至 ${this.spec.targetMax}°C`
      : "传感源经反相比较门与阻尼缓冲器连接执行端，另有正反馈旁路");
    this._requestFrame();
  }

  _buildDock() {
    const isBalancer = this.spec.archetype === "system_balancer";
    const actionIcons = { vent_fine: "↓", steady_trim: "≈", warm_boost: "↑", max_blast: "⇊" };
    const switchIcons = { sw_invert: "±", sw_damper: "∿", sw_bypass: "↶" };
    const controls = isBalancer ? this.spec.actions : this.spec.switches;
    this.buttons = controls.map((control) => {
      const btn = this._addDockButton(control.label, isBalancer ? actionIcons[control.id] : switchIcons[control.id]);
      btn.dataset.actionId = control.id;
      const preview = (id) => {
        this.hoveredActionId = id;
        this._updateCauseBar();
      };
      btn.addEventListener("mouseenter", () => preview(control.id));
      btn.addEventListener("mouseleave", () => preview(document.activeElement === btn && btn.matches(":focus-visible") ? control.id : null));
      btn.addEventListener("focus", () => preview(control.id));
      btn.addEventListener("blur", () => preview(null));
      btn.addEventListener("click", () => isBalancer ? this._applyBalancerAction(control) : this._toggleSwitch(control.id));
      return btn;
    });
    if (!isBalancer) {
      this.fireButton = this._addDockButton("发射信号脉冲", "→");
      this.fireButton.classList.add("is-primary");
      this.fireButton.addEventListener("click", () => this._firePulse());
    }
  }

  _addDockButton(label, icon) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "gw-dock-btn";
    const decoration = document.createElement("i");
    decoration.textContent = icon ?? "";
    decoration.setAttribute("aria-hidden", "true");
    const title = document.createElement("strong");
    title.textContent = label;
    btn.append(decoration, title, document.createElement("span"));
    this.dock.append(btn);
    return btn;
  }

  _renderDock() {
    if (!this.buttons) this._buildDock();
    const isBalancer = this.spec.archetype === "system_balancer";
    const controls = isBalancer ? this.spec.actions : this.spec.switches;
    const disabled = this.beatCleared || this.exhausted;
    this.buttons.forEach((btn, index) => {
      const control = controls[index];
      const info = btn.querySelector("span");
      btn.disabled = disabled;
      if (isBalancer) {
        btn.classList.toggle("is-trap", control.isTrap);
        info.textContent = `${control.delta > 0 ? "+" : "−"}${Math.abs(control.delta)}°C`;
      } else {
        const on = Boolean(this.switches[control.id]);
        btn.setAttribute("aria-pressed", String(on));
        btn.setAttribute("aria-disabled", String(Boolean(this.pulseAnim)));
        btn.classList.toggle("is-on", on);
        btn.classList.toggle("is-trap", control.isDanger && on);
        info.textContent = on ? "已接通" : "已断开";
      }
    });
    if (this.fireButton) {
      this.fireButton.disabled = disabled;
      this.fireButton.setAttribute("aria-disabled", String(Boolean(this.pulseAnim)));
      this.fireButton.querySelector("span").textContent = this.pulseAnim ? "检验中" : "验证闭环";
    }
  }

  _requestFrame() {
    if (!this.rafId && !this.destroyed && this.cssW && this.ctx) {
      this.rafId = window.requestAnimationFrame((now) => this._drawFrame(now));
    }
  }

  _drawFrame(now) {
    this.rafId = 0;
    if (this.destroyed) return;
    if (this.pulseAnim && now - this.pulseAnim.startMs >= this.pulseAnim.durationMs) {
      this._finishPulse();
    }
    const dt = Math.min(.05, (now - (this.lastFrame ?? now)) / 1000);
    this.lastFrame = now;

    const { ctx, cssW: w, cssH: h, pack } = this;
    ctx.save();
    paintLabBackdrop(ctx, w, h, pack);
    if (this.spec.archetype === "system_balancer") {
      const action = !this.exhausted && !this.beatCleared && this.spec.actions.find((item) => item.id === this.hoveredActionId);
      const prediction = action ? clamp(this.value + action.delta + this.drift, 8, 96) : null;
      paintBalancer(ctx, w, h, pack, {
        value: this.value,
        dialValue: this.reducedMotion ? this.value : this.dialValue,
        valueStartedAt: this.valueStartedAt,
        history: this.history,
        targetMin: this.spec.targetMin,
        targetMax: this.spec.targetMax,
        maxSteps: this.spec.maxSteps,
        prediction,
      }, now);
    } else {
      this.hitRegions = paintRouter(ctx, w, h, pack, {
        beatIdx: this.beatIdx,
        switches: this.switches,
        switchSpecs: this.spec.switches,
        hovered: this.hoveredActionId,
        pulse: this.pulseAnim,
        arrived: this.arrived,
        reducedMotion: this.reducedMotion,
      }, now);
    }

    this.particles = this.particles.filter((particle) => particle.life > 0);
    for (const particle of this.particles) {
      particle.x += particle.vx * dt;
      particle.y += particle.vy * dt;
      particle.vy += 180 * dt;
      particle.life -= dt;
      ctx.globalAlpha = clamp(particle.life / particle.maxLife, 0, 1);
      ctx.fillStyle = particle.color;
      ctx.fillRect(particle.x, particle.y, particle.size * .6, particle.size * .6);
    }
    ctx.restore();
    if (this.pulseAnim || this.particles.length || (!this.reducedMotion && now - (this.valueStartedAt ?? 0) < 550)) {
      this._requestFrame();
    }
  }
}
