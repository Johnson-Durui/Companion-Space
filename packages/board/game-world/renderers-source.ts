/**
 * Self-contained HTML5 Canvas 2D renderer + interaction + onboarding + postMessage
 * bridge injected into the sandboxed `<iframe sandbox="allow-scripts">` alongside
 * `GA_KERNEL_JS_SOURCE` and `STYLE_PACKS`.
 *
 * Implements all 5 Game-Anything archetypes with:
 * - High-DPI Canvas 2D rendering (>= 60% stage area, procedural style-pack textures)
 * - Direct Canvas hit-testing + accessible >= 44px action dock + keyboard navigation
 * - Speculative consequence preview (`withoutNotifications` -> `data-ga-delta`)
 * - In-scene Beat-0 onboarding halo advancing only on real state mutation
 * - Animated feedback particles, probe trails, conveyor motion, and `data-ga-cause`
 */
export const GA_RENDERERS_JS_SOURCE = String.raw`
(function (global) {
  "use strict";

  function clamp(v, lo, hi) {
    return v < lo ? lo : v > hi ? hi : v;
  }

  function hexToRgba(hex, alpha) {
    if (!hex || hex[0] !== "#") return "rgba(0,0,0," + alpha + ")";
    var h = hex.slice(1);
    if (h.length === 3) h = h[0] + h[0] + h[1] + h[1] + h[2] + h[2];
    var r = parseInt(h.slice(0, 2), 16) || 0;
    var g = parseInt(h.slice(2, 4), 16) || 0;
    var b = parseInt(h.slice(4, 6), 16) || 0;
    return "rgba(" + r + "," + g + "," + b + "," + alpha + ")";
  }

  function drawRoundedRect(ctx, x, y, w, h, r) {
    var rad = Math.max(0, Math.min(r, w / 2, h / 2));
    ctx.beginPath();
    ctx.moveTo(x + rad, y);
    ctx.arcTo(x + w, y, x + w, y + h, rad);
    ctx.arcTo(x + w, y + h, x, y + h, rad);
    ctx.arcTo(x, y + h, x, y, rad);
    ctx.arcTo(x, y, x + w, y, rad);
    ctx.closePath();
  }

  function fitLabel(ctx, text, maxW) {
    var s = String(text || "");
    if (ctx.measureText(s).width <= maxW) return s;
    var lo = 0;
    var hi = s.length;
    while (lo < hi) {
      var mid = (lo + hi + 1) >> 1;
      if (ctx.measureText(s.slice(0, mid) + "...").width <= maxW) lo = mid;
      else hi = mid - 1;
    }
    return s.slice(0, Math.max(1, lo)) + "...";
  }

  function drawProceduralBackdrop(ctx, w, h, pack) {
    var p = pack.palette;
    var grad = ctx.createLinearGradient(0, 0, 0, h);
    grad.addColorStop(0, p.sky);
    grad.addColorStop(1, p.ground);
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, w, h);

    ctx.save();
    var tex = pack.texture;
    if (tex === "grid" || pack.secondaryTexture === "grid") {
      var step = 28;
      ctx.strokeStyle = hexToRgba(p.ink, pack.isDark ? 0.09 : 0.055);
      ctx.lineWidth = 1;
      ctx.beginPath();
      for (var gx = step; gx < w; gx += step) {
        ctx.moveTo(gx + 0.5, 0);
        ctx.lineTo(gx + 0.5, h);
      }
      for (var gy = step; gy < h; gy += step) {
        ctx.moveTo(0, gy + 0.5);
        ctx.lineTo(w, gy + 0.5);
      }
      ctx.stroke();
    }

    if (tex === "paper-grain" || pack.secondaryTexture === "paper-grain") {
      ctx.fillStyle = hexToRgba(p.ink, 0.04);
      var seed = 1337;
      for (var i = 0; i < 140; i += 1) {
        seed = (seed * 1664525 + 1013904223) >>> 0;
        var px = (seed % 997) / 997 * w;
        seed = (seed * 1664525 + 1013904223) >>> 0;
        var py = (seed % 991) / 991 * h;
        ctx.fillRect(px, py, 1.5, 1.5);
      }
    }

    if (tex === "hatch" || pack.secondaryTexture === "hatch") {
      ctx.strokeStyle = hexToRgba(p.mid, 0.07);
      ctx.lineWidth = 1;
      ctx.beginPath();
      for (var d = -h; d < w + h; d += 22) {
        ctx.moveTo(d, h * 0.72);
        ctx.lineTo(d + h * 0.28, h);
      }
      ctx.stroke();
    }

    if (tex === "instrument-plate") {
      var light = ctx.createRadialGradient(w * 0.46, h * 0.02, 8, w * 0.46, h * 0.47, Math.max(w, h) * 0.70);
      light.addColorStop(0, p.surface);
      light.addColorStop(0.62, hexToRgba(p.surface, 0.50));
      light.addColorStop(1, hexToRgba(p.surface, 0.02));
      ctx.fillStyle = light;
      ctx.fillRect(0, 0, w, h);
      ctx.strokeStyle = hexToRgba(p.accent, 0.22);
      ctx.strokeRect(7.5, 7.5, w - 15, h - 15);
      for (var screw = 0; screw < 4; screw += 1) {
        var sx = screw % 2 ? w - 15 : 15;
        var sy = screw > 1 ? h - 15 : 15;
        ctx.beginPath();
        ctx.arc(sx, sy, 3, 0, Math.PI * 2);
        ctx.stroke();
        ctx.beginPath();
        ctx.moveTo(sx - 1.5, sy + 1.5);
        ctx.lineTo(sx + 1.5, sy - 1.5);
        ctx.stroke();
      }
    }

    if (tex === "dither") {
      ctx.fillStyle = hexToRgba(p.accent, 0.06);
      for (var dy = Math.floor(h * 0.74); dy < h; dy += 8) {
        var shift = ((dy / 8) % 2) * 4;
        for (var dx = shift; dx < w; dx += 8) {
          ctx.fillRect(dx, dy, 3, 3);
        }
      }
    }

    if (tex === "paper-layers") {
      ctx.shadowColor = hexToRgba(p.ink, 0.12);
      ctx.shadowBlur = 14;
      ctx.shadowOffsetY = -4;
      ctx.fillStyle = hexToRgba(p.surface, 0.45);
      ctx.beginPath();
      ctx.moveTo(0, h * 0.78);
      ctx.quadraticCurveTo(w * 0.28, h * 0.68, w * 0.56, h * 0.77);
      ctx.quadraticCurveTo(w * 0.82, h * 0.85, w, h * 0.73);
      ctx.lineTo(w, h);
      ctx.lineTo(0, h);
      ctx.closePath();
      ctx.fill();

      ctx.fillStyle = hexToRgba(p.ground, 0.75);
      ctx.beginPath();
      ctx.moveTo(0, h * 0.87);
      ctx.quadraticCurveTo(w * 0.4, h * 0.81, w, h * 0.89);
      ctx.lineTo(w, h);
      ctx.lineTo(0, h);
      ctx.closePath();
      ctx.fill();
    }
    ctx.restore();
  }

  function applyCardSurface(ctx, x, y, w, h, pack, fill, stroke, radiusOverride) {
    var st = pack.stroke;
    var rad = radiusOverride !== undefined ? radiusOverride : pack.radii.card;
    ctx.save();
    ctx.shadowColor = st.shadowColor;
    ctx.shadowBlur = st.shadowBlur;
    ctx.shadowOffsetX = st.shadowOffsetX;
    ctx.shadowOffsetY = st.shadowOffsetY;
    drawRoundedRect(ctx, x, y, w, h, rad);
    ctx.fillStyle = fill;
    ctx.fill();
    ctx.restore();

    ctx.save();
    drawRoundedRect(ctx, x, y, w, h, rad);
    ctx.strokeStyle = stroke;
    ctx.lineWidth = st.width;
    ctx.stroke();
    if (st.outlineStyle === "sketch") {
      ctx.strokeStyle = hexToRgba(stroke, 0.3);
      ctx.lineWidth = 1;
      drawRoundedRect(ctx, x + 2, y + 2, w - 4, h - 4, Math.max(0, rad - 2));
      ctx.stroke();
    }
    ctx.restore();
  }

  var BEAT_KIND_ZH = {
    teach: "导学",
    practice: "练习",
    twist: "变式",
    test: "检验"
  };

  var TOKEN_ZH = {
    "parabola": "抛物线",
    "wave": "波形",
    "decay": "衰减曲线",
    "orbit": "环绕轨道",
    "Pulse": "发射脉冲",
    "Forge": "立即合成",
    "Launch": "发射探测",
    "Hold Bin": "暂存区",
    "Target": "目标区",
    "DANGER": "失控告警",
    "TARGET": "安全目标",
    "MATCH": "已达标",
    "route": "归入该仓",
    "hit": "命中目标",
    "hazard": "触发陷阱",
    "miss": "偏离目标",
    "bypass": "旁路",
    "filter": "稳压",
    "valid": "正常",
    "corrupt": "异常",
    "none": "待接收",
    "vent": "泄压",
    "short": "短路",
    "stage": "稳态",
    "gate": "门控",
    "source": "信号源",
    "sink": "输出端",
    "switch": "节点开关",
    "adjust": "微调",
    "dampen": "缓冲",
    "overdrive": "过载",
    "verified": "已验证",
    "in-spec": "达标",
    "raw": "原始",
    "outlier": "离群"
  };

  function zhToken(raw) {
    var s = String(raw || "");
    if (TOKEN_ZH[s]) return TOKEN_ZH[s];
    var low = s.toLowerCase();
    if (TOKEN_ZH[low]) return TOKEN_ZH[low];
    return s;
  }

  function zhActionLabel(label) {
    var s = String(label || "");
    if (TOKEN_ZH[s]) return TOKEN_ZH[s];
    return s
      .replace(/^Tune\s+/i, "调节 ")
      .replace(/^Damp\s+/i, "缓冲 ")
      .replace(/^Max\s+/i, "满载 ");
  }

  function zhBeatKind(kind) {
    return BEAT_KIND_ZH[String(kind || "").toLowerCase()] || String(kind || "");
  }

  function bootstrapGameWorld(config) {
    var spec = config.spec;
    var packs = config.stylePacks;
    var gameId = config.gameId || spec.game_id || "ga_world";
    var reducedMotion = Boolean(
      config.reducedMotion ||
      (global.matchMedia && global.matchMedia("(prefers-reduced-motion: reduce)").matches)
    );
    var runtime = global.__GA_RUNTIME__;
    var kernel = runtime.createPlayableWorldKernel(spec);
    global.__GA__ = kernel;

    var activePack = packs[spec.style_pack] || packs["flat-vector"];
    var hoveredActionId = null;
    var focusedActionIndex = -1;
    var legalIndexById = new Map();
    var restoringDockFocus = false;
    var hintActionId = null;
    var hintUntilMs = 0;
    var onboardingDone = false;
    var onboardingConfirmUntil = 0;
    var previewsUsed = 0;
    var lastPreviewCountedId = null;
    var hintsUsed = 0;
    var startTimeMs = Date.now();
    var actionLog = [];
    var undoStack = [];
    var hitRegions = [];
    var particles = [];
    var shakeUntilMs = 0;
    var pulseAnimUntilMs = 0;
    var probeAnim = null; // { points, startMs, durationMs, outcome, hitIndex }
    var conveyorSlideMs = 0;
    var meterDisplayValues = Object.create(null);
    var meterDisplayBeat = -1;
    var canvasDrawW = 640;
    var canvasDrawH = 340;
    var completionEmitted = false;

    var rootEl = document.getElementById("ga-root");
    var hudEl = document.getElementById("ga-hud");
    var canvas = document.getElementById("ga-canvas");
    var ctx = canvas.getContext("2d");
    var causeEl = document.getElementById("ga-cause");
    var previewEl = document.getElementById("ga-preview");
    var dockEl = document.getElementById("ga-dock");
    var overlayEl = document.getElementById("ga-overlay");

    function syncThemeCssVars(pack) {
      var p = pack.palette;
      var s = rootEl.style;
      s.setProperty("--ga-sky", p.sky);
      s.setProperty("--ga-surface", p.surface);
      s.setProperty("--ga-ink", p.ink);
      s.setProperty("--ga-accent", p.accent);
      s.setProperty("--ga-danger", p.danger);
      s.setProperty("--ga-success", p.success);
      s.setProperty("--ga-warning", p.warning);
      s.setProperty("--ga-mid", p.mid);
      s.setProperty("--ga-ground", p.ground);
      s.setProperty("--ga-font-display", pack.fonts.display);
      s.setProperty("--ga-font-body", pack.fonts.body);
      s.setProperty("--ga-font-mono", pack.fonts.mono);
      s.setProperty("--ga-radius-card", pack.radii.card + "px");
      s.setProperty("--ga-radius-btn", pack.radii.button + "px");
      rootEl.setAttribute("data-style-pack", pack.id);
    }

    function spawnParticles(cx, cy, color, count) {
      if (reducedMotion) return;
      for (var i = 0; i < count; i += 1) {
        var ang = (Math.PI * 2 * i) / count + (Math.random() - 0.5) * 0.4;
        var spd = 48 + Math.random() * 110;
        particles.push({
          x: cx,
          y: cy,
          vx: Math.cos(ang) * spd,
          vy: Math.sin(ang) * spd - 20,
          life: 1,
          decay: 1.5 + Math.random() * 0.9,
          size: 3 + Math.random() * 4,
          color: color
        });
      }
    }

    function postToHost(payload) {
      if (global.parent && global.parent !== global) {
        global.parent.postMessage(Object.assign({ source: "ga-world", gameId: gameId }, payload), "*");
      }
    }

    function pickRecommendedAction() {
      var st = kernel.state();
      var legal = kernel.legalActions();
      if (!legal.length) return null;
      if (st.beat_index === 0 && st.steps === 0 && spec.onboarding && spec.onboarding.first_action_id) {
        var match = legal.find(function (a) { return a.id === spec.onboarding.first_action_id; });
        if (match) return match.id;
      }
      var bestId = null;
      kernel.withoutNotifications(function () {
        for (var i = 0; i < legal.length; i += 1) {
          var tags = kernel.actionTags(legal[i].id);
          if (tags.some(function (t) { return t.indexOf(":follow") > 0; })) {
            bestId = legal[i].id;
            break;
          }
        }
      });
      return bestId || legal[0].id;
    }

    function setHoverAction(actionId) {
      if (hoveredActionId === actionId) return;
      hoveredActionId = actionId;
      if (actionId && actionId !== lastPreviewCountedId) {
        previewsUsed += 1;
        lastPreviewCountedId = actionId;
      }
      renderPreviewStrip();
      syncDockHighlight();
    }

    function computeActivePreview() {
      if (!hoveredActionId || kernel.status() !== "playing") return null;
      return kernel.preview(hoveredActionId);
    }

    function renderHud() {
      var st = kernel.state();
      var beat = spec.beats[Math.min(st.beat_index, spec.beats.length - 1)];
      var metricHtml = "";
      var readableStatus = [];
      if (st.archetype === "system_balancer") {
        readableStatus = beat.config.meters.map(function (meter) {
          var value = st.core.meter_values[meter.id] ?? meter.start;
          var state = value < meter.danger_low || value > meter.danger_high ? "越过警戒线" :
            value >= meter.target_min && value <= meter.target_max ? "目标带内" : "目标带外";
          return meter.label + " " + value + meter.unit + "，" + state + "，目标 " + meter.target_min + " 至 " + meter.target_max + meter.unit;
        });
        metricHtml = '<span class="ga-pill" data-ga-meter="stability" data-ga-min="0" data-ga-max="3" data-ga-value="' + st.core.stability + '">稳态 ' + st.core.stability + '/3</span>' +
          '<span class="ga-pill" data-ga-meter="hold" data-ga-min="0" data-ga-max="' + beat.config.hold_turns + '" data-ga-value="' + st.core.hold_streak + '">保持 ' + st.core.hold_streak + '/' + beat.config.hold_turns + '</span>';
      } else if (st.archetype === "flow_router") {
        readableStatus = beat.config.nodes.map(function (node) {
          if (node.kind === "sink") {
            return node.label + " 输出 " + zhToken(st.core.sink_signals[node.id] || "none") + "，要求 " + zhToken(beat.config.target_signal);
          }
          var state = st.core.node_states[node.id];
          return state ? node.label + " " + zhToken(state) : node.label;
        });
        metricHtml = '<span class="ga-pill" data-ga-meter="integrity" data-ga-min="0" data-ga-max="3" data-ga-value="' + st.core.integrity + '">信号 ' + st.core.integrity + '/3</span>';
      } else if (st.archetype === "conveyor_triage") {
        metricHtml = '<span class="ga-pill" data-ga-meter="sorted" data-ga-min="0" data-ga-max="' + st.core.order.length + '" data-ga-value="' + st.core.sorted_count + '">分拣 ' + st.core.sorted_count + '/' + st.core.order.length + '</span>' +
          '<span class="ga-pill" data-ga-meter="errors" data-ga-min="0" data-ga-max="' + beat.config.max_errors + '" data-ga-value="' + st.core.errors + '">失误 ' + st.core.errors + '/' + beat.config.max_errors + '</span>';
      } else if (st.archetype === "spatial_forge") {
        metricHtml = '<span class="ga-pill" data-ga-meter="attempts" data-ga-min="0" data-ga-max="3" data-ga-value="' + st.core.attempts_left + '">尝试 ' + st.core.attempts_left + '/3</span>';
      } else {
        metricHtml = '<span class="ga-pill" data-ga-meter="launches" data-ga-min="0" data-ga-max="' + beat.config.max_launches + '" data-ga-value="' + st.core.launches_left + '">发射 ' + st.core.launches_left + '/' + beat.config.max_launches + '</span>';
      }

      hudEl.innerHTML =
        '<div class="ga-hud-left">' +
          '<span class="ga-beat-tag">' + (st.beat_index + 1) + '/' + spec.beats.length + ' ' + zhBeatKind(beat.kind) + '</span>' +
          '<span class="ga-goal-hint"></span>' +
        '</div>' +
        '<div class="ga-hud-right">' +
          metricHtml +
          '<span class="ga-pill">步数 ' + st.steps + '/' + beat.max_steps + '</span>' +
        '</div>';
      hudEl.querySelector(".ga-goal-hint").textContent = beat.goal_hint || beat.title;
      canvas.setAttribute("aria-label", [spec.title].concat(readableStatus).join("。"));
    }

    function renderPreviewStrip() {
      var prev = computeActivePreview();
      if (!prev || !prev.deltas || !prev.deltas.length) {
        previewEl.innerHTML = '<span class="ga-preview-idle"></span>';
        previewEl.querySelector(".ga-preview-idle").textContent =
          !onboardingDone && kernel.state().beat_index === 0
            ? (spec.onboarding.prompt || spec.tagline)
            : (zhToken(spec.core_verb) + " · " + spec.tagline);
        previewEl.setAttribute("data-ga-preview", "idle");
        return;
      }
      previewEl.setAttribute("data-ga-preview", prev.action_id);
      previewEl.innerHTML = '<span class="ga-preview-idle">操作预览</span>';
      for (var i = 0; i < prev.deltas.length; i += 1) {
        var d = prev.deltas[i];
        var chip = document.createElement("span");
        chip.className = "ga-delta-chip";
        chip.setAttribute("data-tone", d.tone);
        var txt = zhToken(d.label) + "：";
        if (typeof d.delta === "number") {
          var sign = d.delta > 0 ? "+" : "";
          txt += sign + d.delta + (d.value !== undefined ? " → " + d.value : "");
          chip.setAttribute("data-ga-delta", String(d.delta));
        } else {
          txt += zhToken(d.value);
          chip.setAttribute("data-ga-delta", String(d.value));
        }
        if (d.detail) txt += "（" + zhToken(d.detail) + "）";
        chip.textContent = txt;
        previewEl.appendChild(chip);
      }
    }

    function renderCauseBanner() {
      var st = kernel.state();
      var now = Date.now();
      if (st.last_cause) {
        causeEl.hidden = false;
        causeEl.setAttribute("data-tone", "danger");
        causeEl.setAttribute("data-ga-cause", st.cause_rule_id || "rule");
        causeEl.textContent = (st.cause_rule_id ? "[" + st.cause_rule_id + "] " : "") + st.last_cause;
      } else if (now < onboardingConfirmUntil && spec.onboarding && spec.onboarding.confirm) {
        causeEl.hidden = false;
        causeEl.setAttribute("data-tone", "success");
        causeEl.removeAttribute("data-ga-cause");
        causeEl.textContent = spec.onboarding.confirm;
      } else {
        causeEl.hidden = true;
        causeEl.textContent = "";
        causeEl.removeAttribute("data-ga-cause");
      }
    }

    function renderOverlay() {
      var status = kernel.status();
      if (status === "playing") {
        overlayEl.hidden = true;
        return;
      }
      overlayEl.hidden = false;
      overlayEl.setAttribute("data-status", status);
      var st = kernel.state();
      overlayEl.innerHTML = "";
      var card = document.createElement("div");
      card.className = "ga-overlay-card";
      var h = document.createElement("div");
      h.className = "ga-overlay-title";
      h.textContent = status === "won" ? "本关通关" : "本轮中止";
      var sub = document.createElement("div");
      sub.className = "ga-overlay-sub";
      sub.textContent = status === "won"
        ? spec.practitioner + " · 共 " + st.total_steps + " 步"
        : (st.last_cause || "调整调控思路，再试一次");
      var btn = document.createElement("button");
      btn.type = "button";
      btn.className = "ga-overlay-btn";
      btn.textContent = "再挑战一次";
      btn.addEventListener("click", function () { resetGame(); });
      card.appendChild(h);
      card.appendChild(sub);
      card.appendChild(btn);
      overlayEl.appendChild(card);
    }

    function syncDockHighlight() {
      var btns = dockEl.querySelectorAll("button[data-ga-action]");
      var now = Date.now();
      for (var i = 0; i < btns.length; i += 1) {
        var b = btns[i];
        var id = b.getAttribute("data-ga-action");
        b.setAttribute("data-hovered", id === hoveredActionId ? "true" : "false");
        var isHint = (id === hintActionId && now < hintUntilMs) ||
          (!onboardingDone && kernel.state().beat_index === 0 && id === spec.onboarding.first_action_id);
        b.setAttribute("data-hinted", isHint ? "true" : "false");
      }
    }

    function renderDock() {
      var legal = kernel.legalActions();
      legalIndexById = new Map(legal.map(function (action, index) { return [action.id, index]; }));
      var oldFocus = dockEl.contains(document.activeElement) && document.activeElement.matches(":focus-visible") ? focusedActionIndex : -1;
      if (oldFocus < 0) focusedActionIndex = -1;
      dockEl.innerHTML = "";
      for (var i = 0; i < legal.length; i += 1) {
        (function (act, idx) {
          var btn = document.createElement("button");
          btn.type = "button";
          btn.className = "ga-action-btn";
          btn.setAttribute("data-ga-action", act.id);
          if (act.id === "pulse" || act.id === "forge" || act.id === "launch") {
            btn.setAttribute("data-primary", "true");
          }
          var keySpan = document.createElement("span");
          keySpan.className = "ga-key";
          keySpan.textContent = String(idx + 1);
          var lblSpan = document.createElement("span");
          lblSpan.textContent = zhActionLabel(act.label);
          btn.appendChild(keySpan);
          btn.appendChild(lblSpan);
          btn.addEventListener("mouseenter", function () { setHoverAction(act.id); });
          btn.addEventListener("mouseleave", function () { if (hoveredActionId === act.id) setHoverAction(null); });
          btn.addEventListener("focus", function () {
            focusedActionIndex = idx;
            if (!restoringDockFocus) setHoverAction(act.id);
          });
          btn.addEventListener("blur", function () { if (hoveredActionId === act.id) setHoverAction(null); });
          btn.addEventListener("click", function () { executeAction(act.id); });
          dockEl.appendChild(btn);
        })(legal[i], i);
      }
      if (oldFocus >= 0 && legal.length) {
        restoringDockFocus = true;
        dockEl.children[Math.min(oldFocus, legal.length - 1)].focus({ preventScroll: true });
        restoringDockFocus = false;
      } else if (oldFocus >= 0) {
        focusedActionIndex = -1;
      }
      syncDockHighlight();
    }

    function executeAction(actionId) {
      if (kernel.status() !== "playing") return;
      var beforeState = kernel.state();
      var snap = kernel.snapshot();
      var beatBefore = beforeState.beat_index;
      var beatCfg = spec.beats[beatBefore].config;

      if (beforeState.archetype === "trajectory_lab" && actionId === "launch") {
        var pts = runtime.computeTrajectoryCurve(beatCfg, beforeState.core.params);
        var ev = runtime.evaluateTrajectory(beatCfg, pts);
        probeAnim = {
          points: pts,
          startMs: Date.now(),
          durationMs: reducedMotion ? 10 : 520,
          outcome: ev.outcome,
          hitIndex: ev.hitIndex >= 0 ? ev.hitIndex : pts.length - 1
        };
      }

      var res = kernel.step(actionId);
      if (!res.applied) return;

      undoStack.push({ snap: snap, logLen: actionLog.length });
      if (undoStack.length > 64) undoStack.shift();
      actionLog.push({ beat: beatBefore, action_id: actionId });

      if (!onboardingDone && beatBefore === 0) {
        onboardingDone = true;
        onboardingConfirmUntil = Date.now() + 2400;
      }
      if (actionId === hintActionId) {
        hintActionId = null;
        hintUntilMs = 0;
      }

      var w = canvas.clientWidth || 640;
      var h = canvas.clientHeight || 360;
      var violated = res.tags.some(function (t) { return t.indexOf(":violate") > 0; });
      if (res.last_cause || violated) {
        shakeUntilMs = Date.now() + 260;
        spawnParticles(w * 0.5, h * 0.45, activePack.palette.danger, 14);
      } else if (res.beat_won) {
        spawnParticles(w * 0.5, h * 0.42, activePack.palette.success, 24);
      } else {
        spawnParticles(w * 0.5, h * 0.5, activePack.palette.accent, 8);
      }

      if (beforeState.archetype === "flow_router" && actionId === "pulse") {
        pulseAnimUntilMs = Date.now() + 550;
      }
      if (beforeState.archetype === "conveyor_triage") {
        conveyorSlideMs = Date.now() + 280;
      }

      hoveredActionId = null;
      lastPreviewCountedId = null;
      renderHud();
      renderDock();
      renderPreviewStrip();
      renderCauseBanner();
      renderOverlay();

      var st = res.state;
      postToHost({
        type: "telemetry",
        beatBefore: beatBefore,
        beatIndex: st.beat_index,
        step: st.steps,
        status: st.status,
        progress: res.progress,
        actionId: actionId,
        actionTags: res.tags,
        actions: actionLog.slice(),
        lastCause: res.last_cause,
        causeRuleId: res.cause_rule_id,
        violatedRules: st.violated_rules,
        followedRules: st.followed_rules,
        previewsUsed: previewsUsed,
        observeText: kernel.observeText(),
        hash: res.hash
      });

      if ((st.status === "won" || st.status === "lost") && !completionEmitted) {
        completionEmitted = true;
        postToHost({
          type: "complete",
          status: st.status,
          seed: st.seed,
          actions: actionLog.slice(),
          telemetry: {
            elapsed_ms: Math.max(0, Date.now() - startTimeMs),
            hints_used: hintsUsed,
            previews_used: previewsUsed,
            completed: st.status === "won",
            violated_rules: st.violated_rules,
            followed_rules: st.followed_rules,
            last_cause: st.last_cause
          },
          hash: res.hash
        });
      }
    }

    function emitStateSync(reason) {
      var st = kernel.state();
      postToHost({
        type: "sync",
        reason: reason,
        beatIndex: st.beat_index,
        step: st.steps,
        status: st.status,
        progress: kernel.progress(),
        actions: actionLog.slice(),
        violatedRules: st.violated_rules,
        followedRules: st.followed_rules,
        lastCause: st.last_cause,
        previewsUsed: previewsUsed,
        hintsUsed: hintsUsed,
        hash: kernel.stateHash()
      });
    }

    function resetGame() {
      kernel.reset(spec.seed);
      meterDisplayBeat = -1;
      actionLog = [];
      undoStack = [];
      hoveredActionId = null;
      lastPreviewCountedId = null;
      hintActionId = null;
      hintUntilMs = 0;
      previewsUsed = 0;
      hintsUsed = 0;
      onboardingDone = false;
      onboardingConfirmUntil = 0;
      completionEmitted = false;
      probeAnim = null;
      startTimeMs = Date.now();
      renderHud();
      renderDock();
      renderPreviewStrip();
      renderCauseBanner();
      renderOverlay();
      emitStateSync("reset");
    }

    function undoMove() {
      if (!undoStack.length) return;
      var entry = undoStack.pop();
      kernel.restore(entry.snap);
      actionLog = actionLog.slice(0, entry.logLen);
      completionEmitted = false;
      hoveredActionId = null;
      renderHud();
      renderDock();
      renderPreviewStrip();
      renderCauseBanner();
      renderOverlay();
      emitStateSync("undo");
    }

    function triggerHint() {
      if (kernel.status() !== "playing") return;
      var rec = pickRecommendedAction();
      if (!rec) return;
      hintsUsed += 1;
      hintActionId = rec;
      hintUntilMs = Date.now() + 2800;
      setHoverAction(rec);
      syncDockHighlight();
    }

    /* --- 5 Archetype Canvas Renderers --- */

    function renderInstrumentDial(cx, cy, radius, val, shown, meter, delta, pack) {
      var p = pack.palette;
      var start = Math.PI * 0.80;
      var sweep = Math.PI * 1.4;
      var span = Math.max(1, meter.max - meter.min);
      function angle(v) { return start + clamp((v - meter.min) / span, 0, 1) * sweep; }
      function ring(r, from, to, stroke, width) {
        ctx.beginPath();
        ctx.arc(cx, cy, r, from, to);
        ctx.strokeStyle = stroke;
        ctx.lineWidth = width;
        ctx.stroke();
      }
      function tick(a, inner, outer) {
        ctx.beginPath();
        ctx.moveTo(cx + Math.cos(a) * inner, cy + Math.sin(a) * inner);
        ctx.lineTo(cx + Math.cos(a) * outer, cy + Math.sin(a) * outer);
      }

      var isSafe = val >= meter.target_min && val <= meter.target_max;
      var isDanger = val < meter.danger_low || val > meter.danger_high;
      var signal = isDanger ? p.danger : isSafe ? p.success : p.accent;
      var face = ctx.createLinearGradient(cx, cy - radius, cx, cy + radius);
      face.addColorStop(0, p.surface);
      face.addColorStop(1, p.ground);

      ctx.save();
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.lineCap = "round";
      ctx.fillStyle = hexToRgba(p.ink, pack.isDark ? 0.05 : 0.13);
      ctx.beginPath();
      ctx.ellipse(cx, cy + radius * 0.93, radius * 0.85, radius * 0.18, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = face;
      ctx.beginPath();
      ctx.arc(cx, cy, radius, 0, Math.PI * 2);
      ctx.fill();
      if (pack.texture === "instrument-plate") {
        var bevel = ctx.createLinearGradient(cx - radius, cy - radius, cx + radius, cy + radius);
        bevel.addColorStop(0, p.accent);
        bevel.addColorStop(0.28, hexToRgba(p.accent, 0.28));
        bevel.addColorStop(0.62, hexToRgba(p.accent, 0.72));
        bevel.addColorStop(1, p.accent);
        ring(radius - 2, 0, Math.PI * 2, bevel, 5);
        ring(radius - 5, 0, Math.PI * 2, p.surface, 1);
      } else {
        ring(radius, 0, Math.PI * 2, hexToRgba(p.accent, 0.42), 1.5);
      }
      ring(radius - 8, 0, Math.PI * 2, hexToRgba(p.ink, 0.17), 1);

      var scale = radius * 0.84;
      var stroke = radius >= 48 ? 4 : 3;
      ring(scale, start, start + sweep, hexToRgba(p.mid, 0.25), stroke);
      ring(scale, start, angle(meter.danger_low), hexToRgba(p.danger, 0.65), stroke);
      ring(scale, angle(meter.danger_high), start + sweep, hexToRgba(p.danger, 0.65), stroke);
      ring(scale, angle(meter.target_min), angle(meter.target_max), p.success, stroke);

      for (var tickIndex = 0; tickIndex <= 20; tickIndex += 1) {
        var major = tickIndex % 5 === 0;
        var alpha = major ? 0.64 : 0.26;
        var a = start + sweep * tickIndex / 20;
        tick(a, radius * (major ? 0.64 : 0.70), radius * 0.75);
        ctx.strokeStyle = hexToRgba(p.ink, alpha);
        ctx.lineWidth = major ? 1.4 : 1;
        ctx.stroke();
      }

      if (delta && typeof delta.value === "number") {
        var ghostAngle = angle(delta.value);
        var ghost = delta.tone === "bad" ? p.danger : delta.tone === "good" ? p.success : p.warning;
        ctx.setLineDash([2, 2]);
        tick(ghostAngle, radius * 0.54, radius * 0.98);
        ctx.strokeStyle = ghost;
        ctx.lineWidth = 2;
        ctx.stroke();
        ctx.setLineDash([]);
      }

      var needleAngle = angle(shown);
      tick(needleAngle, radius * 0.64, radius * 0.96);
      ctx.strokeStyle = signal;
      ctx.lineWidth = stroke;
      ctx.stroke();
      ctx.beginPath();
      ctx.arc(cx + Math.cos(needleAngle) * radius * 0.969, cy + Math.sin(needleAngle) * radius * 0.969, 2.2, 0, Math.PI * 2);
      ctx.fillStyle = signal;
      ctx.fill();

      ctx.font = "650 " + Math.round(clamp(radius * 0.56, 19, 55)) + "px " + pack.fonts.mono;
      ctx.fillStyle = p.ink;
      ctx.fillText(String(val) + meter.unit, cx, cy + 1, radius * 1.6);

      ctx.font = "650 " + Math.round(clamp(radius * 0.15, 10, 14)) + "px " + pack.fonts.body;
      ctx.fillStyle = signal;
      ctx.fillText(isDanger ? "越过警戒线" : isSafe ? "目标带内" : "目标带外", cx, cy + radius * 0.42, radius * 1.55);
      ctx.restore();
    }

    function renderMeterRail(w, cy, radius, trackWidth, count, pack, preview) {
      if (count < 2) return;
      var p = pack.palette;
      var left = 10 + 0.5 * trackWidth;
      var right = 10 + (count - 0.5) * trackWidth;
      var railY = cy + radius * 0.12;
      var railWeight = Math.round(clamp(radius * 0.10, 4, 11));

      ctx.save();
      ctx.lineCap = "round";
      ctx.beginPath();
      ctx.moveTo(left, railY + 3);
      ctx.lineTo(right, railY + 3);
      ctx.strokeStyle = hexToRgba(p.ink, 0.20);
      ctx.lineWidth = railWeight + 3;
      ctx.stroke();
      ctx.beginPath();
      ctx.moveTo(left, railY);
      ctx.lineTo(right, railY);
      ctx.strokeStyle = p.mid;
      ctx.lineWidth = railWeight;
      ctx.stroke();
      ctx.strokeStyle = p.ground;
      ctx.lineWidth = railWeight - 2;
      ctx.stroke();
      ctx.strokeStyle = hexToRgba(p.accent, 0.64);
      ctx.lineWidth = 1;
      ctx.stroke();

      for (var i = 1; i < count; i += 1) {
        var cx = 10 + i * trackWidth;
        var size = Math.min(15, (trackWidth * 0.5 - radius) * 0.68, radius * 0.17);
        if (size < 5) continue;
        var active = preview && preview.deltas && preview.deltas.length > 1;
        ctx.fillStyle = p.ground;
        ctx.strokeStyle = active ? p.success : p.accent;
        ctx.lineWidth = 1.4;
        ctx.beginPath();
        ctx.arc(cx, railY, size, 0, Math.PI * 2);
        ctx.fill();
        ctx.stroke();
        ctx.beginPath();
        ctx.moveTo(cx - size * 0.5, railY);
        ctx.lineTo(cx + size * 0.5, railY);
        ctx.moveTo(cx, railY - size * 0.5);
        ctx.lineTo(cx, railY + size * 0.5);
        ctx.stroke();
        if (w >= 620 && count === 2) {
          ctx.fillStyle = active ? p.success : p.mid;
          ctx.textAlign = "center";
          ctx.font = "600 11px " + pack.fonts.body;
          ctx.fillText("变量联动", cx, railY + size + 24);
        }
      }
      ctx.restore();
    }

    function renderSystemBalancer(w, h, st, beat, preview, pack) {
      var cfg = beat.config;
      var p = pack.palette;
      var count = cfg.meters.length;
      var compact = w < 475;
      // The dock repeats every canvas action for touch and keyboard. On small
      // screens it serves as the sole lever bank, keeping the dials legible.
      var bankHeight = compact ? 0 : 76;
      var areaHeight = h - bankHeight;
      var trackWidth = (w - 20) / count;
      var radius = Math.max(24, Math.min(105, trackWidth * 0.43, (areaHeight - 87) * 0.5));
      var cy = Math.max(radius + 40, areaHeight * 0.47);
      var previousBeat = meterDisplayBeat;
      meterDisplayBeat = st.beat_index;
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      if (cfg.levers.some(function (lever) {
        return Object.values(lever.effects).filter(function (v) { return v !== 0; }).length > 1;
      })) renderMeterRail(w, cy, radius, trackWidth, count, pack, preview);

      for (var i = 0; i < count; i += 1) {
        var meter = cfg.meters[i];
        var cx = 10 + (i + 0.5) * trackWidth;
        var val = st.core.meter_values[meter.id] ?? meter.start;
        var lerpVal = meterDisplayValues[meter.id];
        lerpVal = reducedMotion || previousBeat !== st.beat_index || lerpVal === undefined
          ? val
          : lerpVal + (val - lerpVal) * 0.21;
        meterDisplayValues[meter.id] = Math.abs(val - lerpVal) < 0.02 ? val : lerpVal;

        ctx.font = "700 " + (compact ? 12 : 16) + "px " + pack.fonts.display;
        ctx.fillStyle = p.ink;
        ctx.fillText(meter.label, cx, cy - radius - 20, trackWidth - 9);

        var delta = preview && preview.deltas && preview.deltas.find(function (item) { return item.key === meter.id; });
        renderInstrumentDial(cx, cy, radius, val, lerpVal, meter, delta, pack);

        var footerY = Math.min(cy + radius + 20, areaHeight - 27);
        ctx.font = "650 " + (compact ? 10 : 12) + "px " + pack.fonts.body;
        ctx.fillStyle = p.success;
        ctx.fillText("目标 " + meter.target_min + "–" + meter.target_max + meter.unit, cx, footerY, trackWidth - 8);
        ctx.fillStyle = p.mid;
        ctx.fillText("每步漂移 " + (meter.drift > 0 ? "+" : "") + meter.drift, cx, footerY + 17, trackWidth - 8);
      }
      ctx.textBaseline = "alphabetic";

      if (compact) return;
      var bankY = h - bankHeight + 5;
      var lvCount = cfg.levers.length;
      var gap = 8;
      var lvW = (w - 24 - gap * (lvCount - 1)) / lvCount;
      var lvH = bankHeight - 17;
      for (var l = 0; l < lvCount; l += 1) {
        var lv = cfg.levers[l];
        var lx = 12 + l * (lvW + gap);
        var cd = st.core.cooldowns[lv.id] || 0;
        var selected = hoveredActionId === lv.id;
        var stroke = selected ? p.accent : hexToRgba(p.ink, 0.16);
        applyCardSurface(ctx, lx, bankY, lvW, lvH, pack, selected ? p.ground : p.surface, stroke, pack.radii.button);

        var pivotX = lx + 21;
        var pivotY = bankY + 40;
        var handleColor = cd > 0 ? p.mid : p.accent;
        ctx.lineCap = "round";
        ctx.lineWidth = 3;
        ctx.strokeStyle = p.mid;
        ctx.beginPath();
        ctx.moveTo(pivotX, pivotY);
        ctx.lineTo(pivotX + (selected ? 8 : -5), pivotY - 20);
        ctx.stroke();
        ctx.beginPath();
        ctx.arc(pivotX, pivotY, 6, 0, Math.PI * 2);
        ctx.fillStyle = p.ground;
        ctx.fill();
        ctx.lineWidth = 1;
        ctx.stroke();
        ctx.beginPath();
        ctx.arc(pivotX + (selected ? 8 : -5), pivotY - 20, 5, 0, Math.PI * 2);
        ctx.fillStyle = handleColor;
        ctx.fill();

        ctx.fillStyle = cd > 0 ? p.mid : p.ink;
        ctx.font = "700 12px " + pack.fonts.body;
        ctx.textAlign = "left";
        var actionIndex = legalIndexById.get(lv.id);
        ctx.fillText(cd > 0 ? "冷却 · " + cd + " 步" : actionIndex === undefined ? "拨杆" : "拨杆 " + (actionIndex + 1), lx + 38, bankY + 23);
        ctx.fillStyle = p.mid;
        ctx.font = "600 11px " + pack.fonts.mono;
        var effStr = Object.values(lv.effects).map(function (v) { return (v > 0 ? "+" : "") + v; }).join(" / ");
        ctx.fillText(fitLabel(ctx, effStr, lvW - 47), lx + 38, bankY + 43);
        if (actionIndex !== undefined) hitRegions.push({ actionId: lv.id, x: lx, y: bankY, w: lvW, h: lvH, cx: lx + lvW / 2, cy: bankY + lvH / 2 });
      }
      ctx.lineCap = "butt";
    }

    function renderFlowRouter(w, h, st, beat, preview, pack, timeSec) {
      var cfg = beat.config;
      var core = st.core;
      var p = pack.palette;
      var prop = runtime.propagateFlow(cfg, core.node_states);
      var activeEdgeSet = {};
      var trapEdgeSet = {};
      var edgeList = (preview && preview.active_edges) ? preview.active_edges : prop.active_edges;
      var trapList = (preview && preview.trap_edges) ? preview.trap_edges : prop.hit_traps.map(function (e) { return e.id; });
      for (var ae = 0; ae < edgeList.length; ae += 1) activeEdgeSet[edgeList[ae]] = true;
      for (var te = 0; te < trapList.length; te += 1) trapEdgeSet[trapList[te]] = true;

      var nodePos = {};
      var portrait = w < 480;
      var nwDefault = Math.min(146, Math.max(74, w * (portrait ? 0.24 : 0.175)));
      var marginX = Math.max(40, nwDefault / 2 + 12);
      var marginY = 36;
      for (var i = 0; i < cfg.nodes.length; i += 1) {
        var n = cfg.nodes[i];
        nodePos[n.id] = {
          x: marginX + clamp(portrait ? n.y : n.x, 0, 1) * Math.max(40, w - marginX * 2),
          y: marginY + clamp(portrait ? n.x : n.y, 0, 1) * Math.max(40, h - marginY * 2)
        };
      }

      // Draw edges
      for (var e = 0; e < cfg.edges.length; e += 1) {
        var edge = cfg.edges[e];
        var a = nodePos[edge.from];
        var b = nodePos[edge.to];
        if (!a || !b) continue;
        var isAct = Boolean(activeEdgeSet[edge.id]);
        var isTrap = Boolean(trapEdgeSet[edge.id]);
        var midX = (a.x + b.x) / 2;
        var midY = (a.y + b.y) / 2 - (edge.is_trap ? 16 : -10);

        // A recessed channel makes the selected route readable before the pulse.
        ctx.save();
        ctx.lineCap = "round";
        ctx.beginPath();
        ctx.moveTo(a.x, a.y);
        ctx.quadraticCurveTo(midX, midY, b.x, b.y);
        ctx.lineWidth = 9;
        ctx.strokeStyle = hexToRgba(p.mid, 0.18);
        ctx.stroke();
        ctx.lineWidth = 5;
        ctx.strokeStyle = p.surface;
        ctx.stroke();
        ctx.lineWidth = isAct ? 2.5 : 1.25;
        ctx.strokeStyle = isTrap ? p.danger : isAct ? p.success : hexToRgba(p.mid, 0.54);
        if (!isAct || preview) ctx.setLineDash([4, 6]);
        ctx.stroke();
        ctx.setLineDash([]);

        var dirX = b.x - a.x;
        var dirY = b.y - a.y;
        var direction = Math.atan2(dirY, dirX);
        var arrowT = 0.52;
        var invT = 1 - arrowT;
        var arrowX = invT * invT * a.x + 2 * arrowT * invT * midX + arrowT * arrowT * b.x;
        var arrowY = invT * invT * a.y + 2 * arrowT * invT * midY + arrowT * arrowT * b.y;
        ctx.beginPath();
        ctx.moveTo(arrowX + Math.cos(direction) * 6, arrowY + Math.sin(direction) * 6);
        ctx.lineTo(arrowX + Math.cos(direction + 2.4) * 5, arrowY + Math.sin(direction + 2.4) * 5);
        ctx.lineTo(arrowX + Math.cos(direction - 2.4) * 5, arrowY + Math.sin(direction - 2.4) * 5);
        ctx.closePath();
        ctx.fillStyle = isTrap ? p.danger : isAct ? p.success : p.mid;
        ctx.fill();

        if (isAct && !reducedMotion) {
          var pulseActive = Date.now() < pulseAnimUntilMs;
          var speed = pulseActive ? 1.5 : 0.35;
          var t = (timeSec * speed + e * 0.19) % 1;
          var px = (1 - t) * (1 - t) * a.x + 2 * (1 - t) * t * midX + t * t * b.x;
          var py = (1 - t) * (1 - t) * a.y + 2 * (1 - t) * t * midY + t * t * b.y;
          var color = isTrap ? p.danger : p.success;
          ctx.fillStyle = hexToRgba(color, 0.2);
          ctx.beginPath();
          ctx.arc(px, py, pulseActive ? 11 : 7, 0, Math.PI * 2);
          ctx.fill();
          ctx.fillStyle = color;
          ctx.beginPath();
          ctx.arc(px, py, pulseActive ? 4.5 : 3, 0, Math.PI * 2);
          ctx.fill();
        }

        // Edge condition / transform tag
        if (edge.active_when_state || edge.signal_transform) {
          var tag = (edge.active_when_state ? "[" + zhToken(edge.active_when_state) + "]" : "") +
            (edge.signal_transform ? " → " + zhToken(edge.signal_transform) : "");
          ctx.fillStyle = isTrap ? p.danger : p.mid;
          ctx.font = "600 10px " + pack.fonts.body;
          ctx.textAlign = "center";
          var labelX = portrait ? clamp(arrowX + (dirX < 0 ? -23 : 23), 32, w - 32) : arrowX;
          ctx.fillText(tag.trim(), labelX, arrowY - 11, portrait ? 61 : 100);
        }
        ctx.restore();
      }

      // Draw nodes
      for (var k = 0; k < cfg.nodes.length; k += 1) {
        var node = cfg.nodes[k];
        var pos = nodePos[node.id];
        var energized = core.energized_nodes.indexOf(node.id) >= 0;
        var canToggle = Boolean(node.state_options && node.state_options.length >= 2);
        var actId = canToggle ? ("toggle:" + node.id) : (node.kind === "source" ? "pulse" : null);
        var isHov = actId && hoveredActionId === actId;
        var nw = nwDefault;
        var nh = node.kind === "sink" ? 69 : 59;
        var nx = clamp(pos.x - nw / 2, 8, w - nw - 8);
        var ny = clamp(pos.y - nh / 2, 8, h - nh - 8);
        var centerX = nx + nw / 2;

        var strokeCol = hexToRgba(p.ink, 0.26);
        if (isHov) strokeCol = p.warning;
        else if (node.kind === "sink") {
          var gotSig = core.sink_signals[node.id];
          strokeCol = gotSig === cfg.target_signal ? p.success : energized ? p.warning : hexToRgba(p.mid, 0.4);
        } else if (node.kind === "source" || energized) {
          strokeCol = p.accent;
        }

        applyCardSurface(ctx, nx, ny, nw, nh, pack, p.surface, strokeCol, node.kind === "switch" ? pack.radii.button : pack.radii.card);
        ctx.fillStyle = strokeCol;
        ctx.fillRect(nx + 1, ny + nh * 0.32, pack.stroke.width + 1, nh * 0.36);
        ctx.fillRect(nx + nw - pack.stroke.width - 2, ny + nh * 0.32, pack.stroke.width + 1, nh * 0.36);
        if (node.kind !== "sink") {
          ctx.fillStyle = hexToRgba(strokeCol, 0.28);
          ctx.beginPath();
          ctx.arc(centerX, ny + nh - 7, 4, 0, Math.PI * 2);
          ctx.fill();
          ctx.fillStyle = strokeCol;
          ctx.beginPath();
          ctx.arc(centerX, ny + nh - 7, 1.8, 0, Math.PI * 2);
          ctx.fill();
        }

        ctx.fillStyle = p.ink;
        ctx.font = "700 12px " + pack.fonts.body;
        ctx.textAlign = "center";
        ctx.fillText(node.label, centerX, ny + 20, nw - 12);

        if (node.kind === "sink") {
          var outSig = core.sink_signals[node.id] || "none";
          ctx.fillStyle = outSig === cfg.target_signal ? p.success : outSig === "corrupt" ? p.danger : p.accent;
          ctx.font = "700 10px " + pack.fonts.body;
          ctx.fillText(fitLabel(ctx, "输出：" + zhToken(outSig), nw - 12), centerX, ny + 37);
          ctx.fillStyle = p.mid;
          ctx.font = "600 10px " + pack.fonts.body;
          ctx.fillText(fitLabel(ctx, "要求：" + zhToken(cfg.target_signal), nw - 12), centerX, ny + 52);
        } else {
          var subTxt = zhToken(node.kind);
          if (canToggle) subTxt = "状态：" + zhToken(core.node_states[node.id] || node.state_options[0]);
          else if (node.kind === "source") subTxt = "点击发射脉冲";
          ctx.fillStyle = p.accent;
          ctx.font = "700 10px " + pack.fonts.body;
          ctx.fillText(fitLabel(ctx, subTxt, nw - 12), centerX, ny + 40);
        }

        if (actId) {
          hitRegions.push({ actionId: actId, x: nx, y: ny, w: nw, h: nh, cx: centerX, cy: ny + nh / 2 });
        }
      }
    }

    function renderConveyorTriage(w, h, st, beat, preview, pack, timeSec) {
      var cfg = beat.config;
      var core = st.core;
      var p = pack.palette;
      var beltY = h * 0.28;
      var beltH = 44;

      // Moving conveyor track
      ctx.save();
      drawRoundedRect(ctx, 18, beltY, w - 36, beltH, 10);
      ctx.fillStyle = hexToRgba(p.ink, pack.isDark ? 0.34 : 0.1);
      ctx.fill();
      ctx.strokeStyle = hexToRgba(p.ink, 0.25);
      ctx.lineWidth = 2;
      ctx.stroke();

      var beltShift = reducedMotion ? 0 : (timeSec * 42) % 28;
      ctx.strokeStyle = hexToRgba(p.mid, 0.35);
      ctx.lineWidth = 2;
      for (var bx = 26 + beltShift; bx < w - 26; bx += 28) {
        ctx.beginPath();
        ctx.moveTo(bx, beltY + 6);
        ctx.lineTo(bx + 10, beltY + beltH / 2);
        ctx.lineTo(bx, beltY + beltH - 6);
        ctx.stroke();
      }
      ctx.restore();

      // Upcoming queue crates on the left + current active crate in center scanner
      var curItem = core.cursor < core.order.length ? cfg.items[core.order[core.cursor]] : null;
      if (core.cursor + 1 < core.order.length) {
        var nextItem = cfg.items[core.order[core.cursor + 1]];
        applyCardSurface(ctx, 28, beltY - 12, Math.min(130, w * 0.22), 58, pack, hexToRgba(p.surface, 0.72), hexToRgba(p.mid, 0.35), 8);
        ctx.fillStyle = p.mid;
        ctx.font = "600 11px " + pack.fonts.body;
        ctx.textAlign = "center";
        ctx.fillText("下一件", 28 + Math.min(130, w * 0.22) / 2, beltY + 6);
        ctx.fillText(fitLabel(ctx, nextItem.label, Math.min(116, w * 0.2)), 28 + Math.min(130, w * 0.22) / 2, beltY + 28);
      }

      if (curItem) {
        var slideFrac = Date.now() < conveyorSlideMs && !reducedMotion ? (conveyorSlideMs - Date.now()) / 280 : 0;
        var cardW = Math.min(310, w * 0.56);
        var cardH = 96;
        var cardX = w / 2 - cardW / 2 - slideFrac * 80;
        var cardY = Math.max(12, beltY - 30);

        applyCardSurface(ctx, cardX, cardY, cardW, cardH, pack, p.surface, p.accent);
        ctx.fillStyle = p.ink;
        ctx.font = "700 15px " + pack.fonts.display;
        ctx.textAlign = "center";
        ctx.fillText(fitLabel(ctx, curItem.label, cardW - 24), cardX + cardW / 2, cardY + 32);

        // Attribute badges
        var badges = curItem.badges || [];
        var bGap = 8;
        var bCount = Math.max(1, badges.length);
        var bW = Math.min(126, (cardW - 24 - bGap * (bCount - 1)) / bCount);
        var totalBW = bW * badges.length + bGap * Math.max(0, badges.length - 1);
        var bStartX = cardX + (cardW - totalBW) / 2;
        for (var bi = 0; bi < badges.length; bi += 1) {
          var bxx = bStartX + bi * (bW + bGap);
          drawRoundedRect(ctx, bxx, cardY + 50, bW, 28, 999);
          ctx.fillStyle = hexToRgba(p.accent, 0.14);
          ctx.fill();
          ctx.fillStyle = p.ink;
          ctx.font = "600 11px " + pack.fonts.body;
          ctx.textAlign = "center";
          ctx.fillText(fitLabel(ctx, zhToken(badges[bi]), bW - 10), bxx + bW / 2, cardY + 68);
        }
      }

      // Chutes & Bins
      var binCount = cfg.bins.length;
      var pad = 18;
      var gap = 14;
      var binW = (w - pad * 2 - gap * (binCount - 1)) / binCount;
      var binY = h * 0.62;
      var binH = Math.max(78, h - binY - 14);
      var roleColor = { accent: p.accent, success: p.success, warning: p.warning, info: p.accent };

      for (var i = 0; i < binCount; i += 1) {
        var bin = cfg.bins[i];
        var bx2 = pad + i * (binW + gap);
        var actId = "route:" + bin.id;
        var isHov = hoveredActionId === actId;
        var col = roleColor[bin.color_role] || p.accent;

        // Diverter chute connector
        ctx.save();
        ctx.strokeStyle = isHov ? col : hexToRgba(p.mid, 0.35);
        ctx.lineWidth = isHov ? 4 : 2;
        ctx.beginPath();
        ctx.moveTo(w / 2, beltY + beltH + 10);
        ctx.quadraticCurveTo(w / 2, binY - 14, bx2 + binW / 2, binY);
        ctx.stroke();
        ctx.restore();

        applyCardSurface(ctx, bx2, binY, binW, binH, pack, isHov ? hexToRgba(col, 0.16) : p.surface, isHov ? col : hexToRgba(col, 0.65), pack.radii.button);
        ctx.fillStyle = col;
        ctx.fillRect(bx2 + 12, binY + 10, binW - 24, 5);
        ctx.fillStyle = p.ink;
        ctx.font = "700 14px " + pack.fonts.body;
        ctx.textAlign = "center";
        ctx.fillText(fitLabel(ctx, zhToken(bin.label), binW - 18), bx2 + binW / 2, binY + 42);
        ctx.fillStyle = p.mid;
        ctx.font = "600 11px " + pack.fonts.body;
        ctx.fillText("按键 " + (i + 1) + " · 归入", bx2 + binW / 2, binY + binH - 14);

        hitRegions.push({ actionId: actId, x: bx2, y: binY, w: binW, h: binH, cx: bx2 + binW / 2, cy: binY + binH / 2 });
      }
    }

    function renderSpatialForge(w, h, st, beat, preview, pack, timeSec) {
      var cfg = beat.config;
      var core = st.core;
      var p = pack.palette;
      var profile = runtime.computeForgeProfile(cfg, core.counts);
      var totalSlots = 0;
      for (var key in core.counts) totalSlots += core.counts[key] || 0;
      var previewMap = {};
      if (preview && preview.deltas) {
        for (var d = 0; d < preview.deltas.length; d += 1) previewMap[preview.deltas[d].key] = preview.deltas[d];
      }

      // Top panel: Crucible Target Balance Axes + Forge Anvil button
      var pad = 16;
      var topH = h * 0.48;
      var anvilW = Math.min(156, w * 0.28);
      var axisBoxW = w - pad * 3 - anvilW;
      applyCardSurface(ctx, pad, 12, axisBoxW, topH - 16, pack, p.surface, hexToRgba(p.ink, 0.2));

      var axCount = cfg.axes.length;
      var rowH = (topH - 42) / Math.max(1, axCount);
      for (var i = 0; i < axCount; i += 1) {
        var ax = cfg.axes[i];
        var ry = 26 + i * rowH;
        var curVal = profile[ax.id] || 0;
        var targetVal = cfg.target_profile[ax.id] || 0;
        var maxScale = Math.max(Math.abs(targetVal) * 1.5, Math.abs(curVal) * 1.2, 6);
        var matched = Math.abs(curVal - targetVal) <= cfg.tolerance + 1e-9;

        ctx.fillStyle = p.ink;
        ctx.font = "700 12px " + pack.fonts.body;
        ctx.textAlign = "left";
        ctx.fillText(fitLabel(ctx, ax.label, 120), pad + 12, ry + 14);

        ctx.fillStyle = matched ? p.success : p.accent;
        ctx.font = "700 12px " + pack.fonts.mono;
        ctx.textAlign = "right";
        ctx.fillText(curVal + " / " + targetVal, pad + axisBoxW - 12, ry + 14);

        var barX = pad + 12;
        var barY = ry + 20;
        var barW = axisBoxW - 24;
        var barH = 14;
        drawRoundedRect(ctx, barX, barY, barW, barH, 6);
        ctx.fillStyle = hexToRgba(p.ink, pack.isDark ? 0.16 : 0.08);
        ctx.fill();

        var curFrac = clamp(curVal / maxScale, 0, 1);
        drawRoundedRect(ctx, barX, barY, Math.max(4, barW * curFrac), barH, 6);
        ctx.fillStyle = matched ? p.success : p.accent;
        ctx.fill();

        // Preview ghost bar
        var pd = previewMap[ax.id];
        if (pd && typeof pd.value === "number" && pd.value !== curVal) {
          var pFrac = clamp(pd.value / maxScale, 0, 1);
          ctx.fillStyle = hexToRgba(pd.tone === "good" ? p.success : p.warning, 0.45);
          drawRoundedRect(ctx, barX, barY + 2, Math.max(4, barW * pFrac), barH - 4, 4);
          ctx.fill();
        }

        // Target dashed marker
        var tX = barX + clamp(targetVal / maxScale, 0, 1) * barW;
        ctx.strokeStyle = p.ink;
        ctx.lineWidth = 2;
        ctx.beginPath();
        ctx.moveTo(tX, barY - 3);
        ctx.lineTo(tX, barY + barH + 3);
        ctx.stroke();
      }

      // Anvil / Forge Strike button
      var anvilX = pad * 2 + axisBoxW;
      var canForge = totalSlots > 0;
      var forgeHov = hoveredActionId === "forge";
      applyCardSurface(
        ctx,
        anvilX,
        12,
        anvilW,
        topH - 16,
        pack,
        canForge ? (forgeHov ? p.accent : hexToRgba(p.accent, 0.15)) : hexToRgba(p.surface, 0.55),
        canForge ? p.accent : hexToRgba(p.mid, 0.35)
      );
      ctx.fillStyle = forgeHov && canForge ? p.surface : p.ink;
      ctx.font = "700 15px " + pack.fonts.body;
      ctx.textAlign = "center";
      ctx.fillText("合成验证", anvilX + anvilW / 2, 12 + (topH - 16) * 0.44);
      ctx.font = "600 11px " + pack.fonts.body;
      ctx.fillText("槽位 " + totalSlots + "/" + cfg.max_slots, anvilX + anvilW / 2, 12 + (topH - 16) * 0.66);
      if (canForge) {
        hitRegions.push({ actionId: "forge", x: anvilX, y: 12, w: anvilW, h: topH - 16, cx: anvilX + anvilW / 2, cy: 12 + (topH - 16) / 2 });
      }

      // Bottom panel: Ingredient workbench cards with + / - hit regions
      var ingCount = cfg.ingredients.length;
      var gap = 12;
      var cardW = (w - pad * 2 - gap * (ingCount - 1)) / ingCount;
      var cardY = topH + 8;
      var cardH = Math.max(84, h - cardY - 12);
      for (var g = 0; g < ingCount; g += 1) {
        var ing = cfg.ingredients[g];
        var ix = pad + g * (cardW + gap);
        var qty = core.counts[ing.id] || 0;
        var addId = "add:" + ing.id;
        var subId = "sub:" + ing.id;
        var isAddHov = hoveredActionId === addId;
        var isSubHov = hoveredActionId === subId;

        applyCardSurface(ctx, ix, cardY, cardW, cardH, pack, p.surface, isAddHov || isSubHov ? p.accent : hexToRgba(p.ink, 0.22), pack.radii.button);

        // Symbol badge
        drawRoundedRect(ctx, ix + 10, cardY + 10, 34, 24, 6);
        ctx.fillStyle = hexToRgba(p.accent, 0.16);
        ctx.fill();
        ctx.fillStyle = p.accent;
        ctx.font = "700 12px " + pack.fonts.mono;
        ctx.textAlign = "center";
        ctx.fillText(ing.symbol, ix + 27, cardY + 26);

        // Qty pill
        ctx.fillStyle = qty > 0 ? p.success : p.mid;
        ctx.font = "700 13px " + pack.fonts.mono;
        ctx.textAlign = "right";
        ctx.fillText("x" + qty + "/" + ing.max_qty, ix + cardW - 10, cardY + 26);

        ctx.fillStyle = p.ink;
        ctx.font = "700 12px " + pack.fonts.body;
        ctx.textAlign = "left";
        ctx.fillText(ing.label, ix + 10, cardY + 50, cardW - 20);

        // Vector summary
        var vecTxt = cfg.axes.map(function (ax) {
          var v = ing.vector[ax.id] || 0;
          return (v > 0 ? "+" : "") + v;
        }).join(" ");
        ctx.fillStyle = p.mid;
        ctx.font = "600 10px " + pack.fonts.mono;
        ctx.fillText(fitLabel(ctx, vecTxt, cardW - 20), ix + 10, cardY + 66);

        // Direct +/- hit targets
        var btnH = 24;
        var btnY = cardY + cardH - btnH - 8;
        var halfW = (cardW - 26) / 2;
        if (qty > 0) {
          drawRoundedRect(ctx, ix + 10, btnY, halfW, btnH, 6);
          ctx.fillStyle = isSubHov ? p.warning : hexToRgba(p.mid, 0.18);
          ctx.fill();
          ctx.fillStyle = isSubHov ? p.surface : p.ink;
          ctx.font = "700 13px " + pack.fonts.mono;
          ctx.textAlign = "center";
          ctx.fillText("-", ix + 10 + halfW / 2, btnY + 16);
          hitRegions.push({ actionId: subId, x: ix + 10, y: btnY, w: halfW, h: btnH, cx: ix + 10 + halfW / 2, cy: btnY + btnH / 2 });
        }
        if (qty < ing.max_qty && totalSlots < cfg.max_slots) {
          var plusX = ix + 16 + halfW;
          drawRoundedRect(ctx, plusX, btnY, halfW, btnH, 6);
          ctx.fillStyle = isAddHov ? p.accent : hexToRgba(p.accent, 0.22);
          ctx.fill();
          ctx.fillStyle = isAddHov ? p.surface : p.ink;
          ctx.font = "700 13px " + pack.fonts.mono;
          ctx.textAlign = "center";
          ctx.fillText("+", plusX + halfW / 2, btnY + 16);
          hitRegions.push({ actionId: addId, x: plusX, y: btnY, w: halfW, h: btnH, cx: plusX + halfW / 2, cy: btnY + btnH / 2 });
        }
      }
    }

    function renderTrajectoryLab(w, h, st, beat, preview, pack, timeSec) {
      var cfg = beat.config;
      var core = st.core;
      var p = pack.palette;
      var plotX = 16;
      var plotY = 12;
      var plotW = w - 32;
      var compactPlot = w < 480;
      var plotH = compactPlot ? h - 64 : h * 0.72;
      applyCardSurface(ctx, plotX, plotY, plotW, plotH, pack, p.surface, hexToRgba(p.ink, 0.2));

      var toX = function (nx) { return plotX + clamp(nx, 0.02, 0.98) * plotW; };
      var toY = function (ny) { return plotY + clamp(ny, 0.04, 0.96) * plotH; };
      var scaleR = Math.min(plotW, plotH);

      // Subtle coordinate axes
      ctx.save();
      ctx.strokeStyle = hexToRgba(p.mid, 0.16);
      ctx.lineWidth = 1;
      for (var g = 1; g < 5; g += 1) {
        var gx = plotX + (plotW * g) / 5;
        var gy = plotY + (plotH * g) / 5;
        ctx.beginPath();
        ctx.moveTo(gx, plotY);
        ctx.lineTo(gx, plotY + plotH);
        ctx.moveTo(plotX, gy);
        ctx.lineTo(plotX + plotW, gy);
        ctx.stroke();
      }
      ctx.restore();

      // Hazard zones
      for (var hi = 0; hi < cfg.hazards.length; hi += 1) {
        var hz = cfg.hazards[hi];
        var hx = toX(hz.x);
        var hy = toY(hz.y);
        var hr = hz.radius * scaleR;
        ctx.save();
        ctx.fillStyle = hexToRgba(p.danger, 0.2);
        ctx.strokeStyle = p.danger;
        ctx.lineWidth = 2;
        ctx.setLineDash([5, 4]);
        ctx.beginPath();
        ctx.arc(hx, hy, hr, 0, Math.PI * 2);
        ctx.fill();
        ctx.stroke();
        ctx.setLineDash([]);
        ctx.fillStyle = p.danger;
        ctx.font = "700 10px " + pack.fonts.mono;
        ctx.textAlign = "center";
        ctx.fillText(fitLabel(ctx, hz.label, hr * 2.2), hx, hy + 4);
        ctx.restore();
      }

      // Target zone
      var tz = cfg.target_zone;
      var tx = toX(tz.x);
      var ty = toY(tz.y);
      var tr = tz.radius * scaleR;
      var pulse = reducedMotion ? 0 : Math.sin(timeSec * 3.5) * 3;
      ctx.save();
      ctx.fillStyle = hexToRgba(p.success, 0.22);
      ctx.strokeStyle = p.success;
      ctx.lineWidth = 2.5;
      ctx.beginPath();
      ctx.arc(tx, ty, tr + pulse, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
      ctx.beginPath();
      ctx.arc(tx, ty, Math.max(4, tr * 0.4), 0, Math.PI * 2);
      ctx.stroke();
      ctx.fillStyle = p.success;
      ctx.font = "700 11px " + pack.fonts.body;
      ctx.textAlign = "center";
      ctx.fillText(fitLabel(ctx, zhToken(tz.label), tr * 2.6), tx, ty - tr - 6);
      ctx.restore();

      // Current curve
      var curPoints = runtime.computeTrajectoryCurve(cfg, core.params);
      ctx.save();
      ctx.strokeStyle = p.accent;
      ctx.lineWidth = 2.5;
      ctx.beginPath();
      for (var i = 0; i < curPoints.length; i += 1) {
        var px = toX(curPoints[i].x);
        var py = toY(curPoints[i].y);
        if (i === 0) ctx.moveTo(px, py);
        else ctx.lineTo(px, py);
      }
      ctx.stroke();
      // Emitter origin
      ctx.fillStyle = p.accent;
      ctx.beginPath();
      ctx.arc(toX(curPoints[0].x), toY(curPoints[0].y), 6, 0, Math.PI * 2);
      ctx.fill();
      ctx.restore();

      // Ghost speculative preview curve on hover/focus
      if (preview && preview.curve_points && preview.curve_points.length) {
        var gPts = preview.curve_points;
        var gTone = preview.deltas[0] ? preview.deltas[0].tone : "neutral";
        ctx.save();
        ctx.strokeStyle = gTone === "good" ? p.success : gTone === "bad" ? p.danger : p.warning;
        ctx.lineWidth = 2.5;
        ctx.setLineDash([7, 5]);
        ctx.beginPath();
        for (var j = 0; j < gPts.length; j += 1) {
          var gx2 = toX(gPts[j].x);
          var gy2 = toY(gPts[j].y);
          if (j === 0) ctx.moveTo(gx2, gy2);
          else ctx.lineTo(gx2, gy2);
        }
        ctx.stroke();
        ctx.setLineDash([]);
        ctx.restore();
      }

      // Active animated launch probe
      if (probeAnim) {
        var elapsed = Date.now() - probeAnim.startMs;
        var frac = clamp(elapsed / Math.max(1, probeAnim.durationMs), 0, 1);
        var idx = Math.min(probeAnim.hitIndex, Math.floor(frac * probeAnim.hitIndex));
        var pt = probeAnim.points[idx];
        if (pt) {
          ctx.save();
          ctx.fillStyle = probeAnim.outcome === "hit" ? p.success : probeAnim.outcome === "hazard" ? p.danger : p.warning;
          ctx.beginPath();
          ctx.arc(toX(pt.x), toY(pt.y), 7, 0, Math.PI * 2);
          ctx.fill();
          ctx.restore();
        }
        if (frac >= 1 && elapsed > probeAnim.durationMs + 400) probeAnim = null;
      }

      if (compactPlot) {
        var readingW = (w - 32) / cfg.controls.length;
        ctx.textAlign = "center";
        for (var cIndex = 0; cIndex < cfg.controls.length; cIndex += 1) {
          var parameter = cfg.controls[cIndex];
          var actual = core.params[parameter.id] ?? parameter.start;
          var center = 16 + (cIndex + 0.5) * readingW;
          ctx.fillStyle = p.mid;
          ctx.font = "650 11px " + pack.fonts.body;
          ctx.fillText(parameter.label, center, h - 32, readingW - 12);
          ctx.fillStyle = p.ink;
          ctx.font = "700 14px " + pack.fonts.mono;
          ctx.fillText(String(actual) + parameter.unit, center, h - 12, readingW - 12);
        }
        return;
      }

      // Bottom interactive parameter console + Launch button
      var ctrlY = plotY + plotH + 10;
      var ctrlH = Math.max(54, h - ctrlY - 10);
      var launchW = Math.min(132, w * 0.24);
      var gap = 10;
      var cW = (w - 32 - launchW - gap * 2) / 2;

      for (var c = 0; c < cfg.controls.length; c += 1) {
        var ctrl = cfg.controls[c];
        var cx = 16 + c * (cW + gap);
        var val = core.params[ctrl.id] !== undefined ? core.params[ctrl.id] : ctrl.start;
        var decId = "dec:" + ctrl.id;
        var incId = "inc:" + ctrl.id;

        applyCardSurface(ctx, cx, ctrlY, cW, ctrlH, pack, p.surface, hexToRgba(p.ink, 0.22), pack.radii.button);
        ctx.fillStyle = p.ink;
        ctx.font = "700 12px " + pack.fonts.body;
        ctx.textAlign = "center";
        ctx.fillText(ctrl.label + ": " + val + ctrl.unit, cx + cW / 2, ctrlY + ctrlH / 2 + 4, cW - 76);

        var bSize = Math.min(34, ctrlH - 14);
        var bY = ctrlY + (ctrlH - bSize) / 2;
        if (val - ctrl.step >= ctrl.min - 1e-6) {
          var decHov = hoveredActionId === decId;
          drawRoundedRect(ctx, cx + 8, bY, bSize, bSize, 6);
          ctx.fillStyle = decHov ? p.accent : hexToRgba(p.mid, 0.18);
          ctx.fill();
          ctx.fillStyle = decHov ? p.surface : p.ink;
          ctx.font = "700 15px " + pack.fonts.mono;
          ctx.fillText("-", cx + 8 + bSize / 2, bY + bSize * 0.68);
          hitRegions.push({ actionId: decId, x: cx + 8, y: bY, w: bSize, h: bSize, cx: cx + 8 + bSize / 2, cy: bY + bSize / 2 });
        }
        if (val + ctrl.step <= ctrl.max + 1e-6) {
          var incHov = hoveredActionId === incId;
          var incX = cx + cW - bSize - 8;
          drawRoundedRect(ctx, incX, bY, bSize, bSize, 6);
          ctx.fillStyle = incHov ? p.accent : hexToRgba(p.accent, 0.22);
          ctx.fill();
          ctx.fillStyle = incHov ? p.surface : p.ink;
          ctx.font = "700 15px " + pack.fonts.mono;
          ctx.fillText("+", incX + bSize / 2, bY + bSize * 0.68);
          hitRegions.push({ actionId: incId, x: incX, y: bY, w: bSize, h: bSize, cx: incX + bSize / 2, cy: bY + bSize / 2 });
        }
      }

      var lx = 16 + (cW + gap) * 2;
      var lHov = hoveredActionId === "launch";
      applyCardSurface(ctx, lx, ctrlY, launchW, ctrlH, pack, lHov ? p.accent : hexToRgba(p.accent, 0.18), p.accent, pack.radii.button);
      ctx.fillStyle = lHov ? p.surface : p.ink;
      ctx.font = "700 13px " + pack.fonts.body;
      ctx.textAlign = "center";
      ctx.fillText("发射探测", lx + launchW / 2, ctrlY + ctrlH / 2 + 5);
      hitRegions.push({ actionId: "launch", x: lx, y: ctrlY, w: launchW, h: ctrlH, cx: lx + launchW / 2, cy: ctrlY + ctrlH / 2 });
    }

    function drawOnboardingAndHintHalo(w, h, timeSec) {
      var st = kernel.state();
      if (st.status !== "playing") return;
      var now = Date.now();
      var targetId = null;
      var badgeText = null;
      if (hintActionId && now < hintUntilMs) {
        targetId = hintActionId;
        badgeText = "提示";
      } else if (!onboardingDone && st.beat_index === 0 && spec.onboarding && spec.onboarding.first_action_id) {
        targetId = spec.onboarding.first_action_id;
        badgeText = "先点这里";
      }
      if (!targetId) return;
      var reg = hitRegions.find(function (r) { return r.actionId === targetId; });
      if (!reg) return;

      var pulse = reducedMotion ? 0 : Math.sin(timeSec * 5) * 3;
      ctx.save();
      ctx.strokeStyle = activePack.palette.warning;
      ctx.lineWidth = 3;
      drawRoundedRect(ctx, reg.x - 4 - pulse * 0.5, reg.y - 4 - pulse * 0.5, reg.w + 8 + pulse, reg.h + 8 + pulse, 10);
      ctx.stroke();

      if (badgeText) {
        // Compact non-overlapping corner tag; full prompt lives in #ga-preview below the canvas
        ctx.font = "700 11px " + activePack.fonts.body;
        var bh = 20;
        var tw = Math.ceil(ctx.measureText(badgeText).width) + 14;
        var bx = clamp(reg.x + reg.w - tw + 2, 6, w - tw - 6);
        var by = reg.h >= 40
          ? clamp(reg.y - 10, 4, h - bh - 4)
          : (reg.y + reg.h + bh + 4 <= h ? reg.y + reg.h + 2 : clamp(reg.y - bh - 4, 4, h - bh - 4));
        drawRoundedRect(ctx, bx, by, tw, bh, 999);
        ctx.fillStyle = activePack.palette.warning;
        ctx.fill();
        ctx.fillStyle = activePack.isDark ? activePack.palette.sky : activePack.palette.surface;
        ctx.textAlign = "center";
        ctx.fillText(badgeText, bx + tw / 2, by + 14);
      }
      ctx.restore();
    }

    function renderParticles(dt) {
      for (var i = particles.length - 1; i >= 0; i -= 1) {
        var pt = particles[i];
        pt.x += pt.vx * dt;
        pt.y += pt.vy * dt;
        pt.vy += 180 * dt;
        pt.life -= pt.decay * dt;
        if (pt.life <= 0) {
          particles.splice(i, 1);
          continue;
        }
        ctx.save();
        ctx.globalAlpha = clamp(pt.life, 0, 1);
        ctx.fillStyle = pt.color;
        ctx.beginPath();
        ctx.arc(pt.x, pt.y, pt.size, 0, Math.PI * 2);
        ctx.fill();
        ctx.restore();
      }
    }

    var lastFrameMs = Date.now();
    function renderFrame() {
      var now = Date.now();
      var dt = Math.min(0.05, (now - lastFrameMs) / 1000);
      lastFrameMs = now;
      if (onboardingConfirmUntil && now >= onboardingConfirmUntil) {
        onboardingConfirmUntil = 0;
        renderCauseBanner();
      }
      var timeSec = now / 1000;

      var dpr = Math.min(2, global.devicePixelRatio || 1);
      var rect = canvas.getBoundingClientRect();
      var w = canvasDrawW = Math.max(280, Math.floor(rect.width || 640));
      var h = canvasDrawH = Math.max(220, Math.floor(rect.height || 340));
      if (canvas.width !== Math.floor(w * dpr) || canvas.height !== Math.floor(h * dpr)) {
        canvas.width = Math.floor(w * dpr);
        canvas.height = Math.floor(h * dpr);
      }

      ctx.save();
      ctx.scale(dpr, dpr);
      if (!reducedMotion && now < shakeUntilMs) {
        var mag = ((shakeUntilMs - now) / 260) * 5;
        ctx.translate(Math.sin(now * 0.08) * mag, 0);
      }

      hitRegions = [];
      drawProceduralBackdrop(ctx, w, h, activePack);

      var st = kernel.state();
      var beat = spec.beats[Math.min(st.beat_index, spec.beats.length - 1)];
      var prev = computeActivePreview();

      if (st.archetype === "system_balancer") renderSystemBalancer(w, h, st, beat, prev, activePack);
      else if (st.archetype === "flow_router") renderFlowRouter(w, h, st, beat, prev, activePack, timeSec);
      else if (st.archetype === "conveyor_triage") renderConveyorTriage(w, h, st, beat, prev, activePack, timeSec);
      else if (st.archetype === "spatial_forge") renderSpatialForge(w, h, st, beat, prev, activePack, timeSec);
      else renderTrajectoryLab(w, h, st, beat, prev, activePack, timeSec);

      drawOnboardingAndHintHalo(w, h, timeSec);
      renderParticles(dt);
      ctx.restore();

      global.requestAnimationFrame(renderFrame);
    }

    function canvasPoint(evt) {
      var rect = canvas.getBoundingClientRect();
      return {
        x: (evt.clientX - rect.left) * canvasDrawW / Math.max(1, rect.width),
        y: (evt.clientY - rect.top) * canvasDrawH / Math.max(1, rect.height)
      };
    }

    function hitTest(pt) {
      for (var i = hitRegions.length - 1; i >= 0; i -= 1) {
        var r = hitRegions[i];
        if (pt.x >= r.x && pt.x <= r.x + r.w && pt.y >= r.y && pt.y <= r.y + r.h) return r;
      }
      return null;
    }

    canvas.addEventListener("mousemove", function (evt) {
      var hit = hitTest(canvasPoint(evt));
      canvas.style.cursor = hit ? "pointer" : "default";
      setHoverAction(hit ? hit.actionId : null);
    });

    canvas.addEventListener("mouseleave", function () {
      canvas.style.cursor = "default";
      setHoverAction(null);
    });

    canvas.addEventListener("click", function (evt) {
      var hit = hitTest(canvasPoint(evt));
      if (hit) executeAction(hit.actionId);
    });

    global.addEventListener("keydown", function (evt) {
      if (evt.metaKey || evt.ctrlKey || evt.altKey) return;
      var k = evt.key;
      if ((k === "Enter" || k === " ") && evt.target instanceof HTMLButtonElement) return;
      if (k === "r" || k === "R") { evt.preventDefault(); resetGame(); return; }
      if (k === "z" || k === "Z") { evt.preventDefault(); undoMove(); return; }
      if (k === "h" || k === "H") { evt.preventDefault(); triggerHint(); return; }
      var legal = kernel.legalActions();
      if (!legal.length) return;
      if (/^[1-9]$/.test(k)) {
        var act = legal[Number(k) - 1];
        if (act) { evt.preventDefault(); executeAction(act.id); }
        return;
      }
      if (k === "ArrowRight" || k === "ArrowDown") {
        evt.preventDefault();
        focusedActionIndex = (focusedActionIndex + 1) % legal.length;
        dockEl.querySelectorAll("button[data-ga-action]")[focusedActionIndex]?.focus();
        return;
      }
      if (k === "ArrowLeft" || k === "ArrowUp") {
        evt.preventDefault();
        focusedActionIndex = ((focusedActionIndex < 0 ? 0 : focusedActionIndex) - 1 + legal.length) % legal.length;
        dockEl.querySelectorAll("button[data-ga-action]")[focusedActionIndex]?.focus();
        return;
      }
      if (k === "Enter" || k === " ") {
        var target = hoveredActionId ||
          (legal.find(function (a) { return a.id === "pulse" || a.id === "forge" || a.id === "launch"; }) || legal[0]).id;
        if (target) { evt.preventDefault(); executeAction(target); }
      }
    });

    global.addEventListener("message", function (evt) {
      var msg = evt.data;
      if (!msg || msg.source !== "ga-host") return;
      if (msg.gameId && msg.gameId !== gameId) return;
      if (msg.type === "reset") resetGame();
      else if (msg.type === "undo") undoMove();
      else if (msg.type === "hint") triggerHint();
      else if (msg.type === "set_style_pack" && msg.stylePack && packs[msg.stylePack]) {
        activePack = packs[msg.stylePack];
        syncThemeCssVars(activePack);
      }
    });

    syncThemeCssVars(activePack);
    renderHud();
    renderDock();
    renderPreviewStrip();
    renderCauseBanner();
    renderOverlay();
    postToHost({ type: "ready", hash: kernel.stateHash() });
    global.requestAnimationFrame(renderFrame);
  }

  global.__GA_BOOTSTRAP__ = bootstrapGameWorld;
})(window);
`;
