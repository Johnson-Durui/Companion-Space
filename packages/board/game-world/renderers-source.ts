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

  function drawProceduralBackdrop(ctx, w, h, pack, timeSec, reducedMotion) {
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

    if (tex === "neon-scan") {
      var glow = ctx.createRadialGradient(w * 0.5, h * 0.35, 16, w * 0.5, h * 0.45, Math.max(w, h) * 0.72);
      glow.addColorStop(0, hexToRgba(p.accent, 0.14));
      glow.addColorStop(1, "rgba(0,0,0,0)");
      ctx.fillStyle = glow;
      ctx.fillRect(0, 0, w, h);

      ctx.fillStyle = hexToRgba(p.accent, 0.045);
      var scanOffset = reducedMotion ? 0 : Math.floor((timeSec * 14) % 6);
      for (var sy = scanOffset; sy < h; sy += 6) {
        ctx.fillRect(0, sy, w, 1);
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
      if (st.archetype === "system_balancer") {
        metricHtml = '<span class="ga-pill" data-ga-meter="stability" data-ga-min="0" data-ga-max="3" data-ga-value="' + st.core.stability + '">稳态 ' + st.core.stability + '/3</span>' +
          '<span class="ga-pill" data-ga-meter="hold" data-ga-min="0" data-ga-max="' + beat.config.hold_turns + '" data-ga-value="' + st.core.hold_streak + '">保持 ' + st.core.hold_streak + '/' + beat.config.hold_turns + '</span>';
      } else if (st.archetype === "flow_router") {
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
      previewEl.innerHTML = "";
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
          btn.addEventListener("focus", function () { focusedActionIndex = idx; setHoverAction(act.id); });
          btn.addEventListener("blur", function () { if (hoveredActionId === act.id) setHoverAction(null); });
          btn.addEventListener("click", function () { executeAction(act.id); });
          dockEl.appendChild(btn);
        })(legal[i], i);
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

    function renderSystemBalancer(w, h, st, beat, preview, pack, timeSec) {
      var cfg = beat.config;
      var core = st.core;
      var p = pack.palette;
      var pad = 18;
      var meterAreaH = h * 0.56;
      var mCount = cfg.meters.length;
      var gap = 14;
      var mW = (w - pad * 2 - gap * (mCount - 1)) / mCount;
      var previewMap = {};
      if (preview && preview.deltas) {
        for (var d = 0; d < preview.deltas.length; d += 1) previewMap[preview.deltas[d].key] = preview.deltas[d];
      }

      for (var i = 0; i < mCount; i += 1) {
        var m = cfg.meters[i];
        var mx = pad + i * (mW + gap);
        var my = 14;
        var mh = meterAreaH - 18;
        var val = core.meter_values[m.id] !== undefined ? core.meter_values[m.id] : m.start;
        var inDanger = val < m.danger_low || val > m.danger_high;
        var inTarget = val >= m.target_min && val <= m.target_max;

        applyCardSurface(ctx, mx, my, mW, mh, pack, p.surface, inDanger ? p.danger : inTarget ? p.success : hexToRgba(p.ink, 0.22));

        // Meter header
        ctx.fillStyle = p.ink;
        ctx.font = "700 13px " + pack.fonts.body;
        ctx.textAlign = "left";
        ctx.fillText(fitLabel(ctx, m.label, mW - 64), mx + 12, my + 22);

        ctx.fillStyle = inDanger ? p.danger : inTarget ? p.success : p.accent;
        ctx.font = "700 14px " + pack.fonts.mono;
        ctx.textAlign = "right";
        ctx.fillText(String(val) + m.unit, mx + mW - 12, my + 22);

        // Gauge track
        var tx = mx + 14;
        var ty = my + 34;
        var tw = mW - 28;
        var th = Math.max(48, mh - 66);
        var span = Math.max(1, m.max - m.min);
        var yOf = function (v) { return ty + th - clamp((v - m.min) / span, 0, 1) * th; };

        drawRoundedRect(ctx, tx, ty, tw, th, 8);
        ctx.fillStyle = hexToRgba(p.ink, pack.isDark ? 0.14 : 0.06);
        ctx.fill();

        // Danger bands
        var yDangerHi = yOf(m.danger_high);
        var yDangerLo = yOf(m.danger_low);
        ctx.fillStyle = hexToRgba(p.danger, 0.2);
        ctx.fillRect(tx, ty, tw, Math.max(0, yDangerHi - ty));
        ctx.fillRect(tx, yDangerLo, tw, Math.max(0, ty + th - yDangerLo));

        // Target safe band
        var yTMax = yOf(m.target_max);
        var yTMin = yOf(m.target_min);
        ctx.fillStyle = hexToRgba(p.success, 0.24);
        ctx.fillRect(tx, yTMax, tw, Math.max(4, yTMin - yTMax));
        ctx.strokeStyle = p.success;
        ctx.lineWidth = 1.5;
        ctx.setLineDash([4, 3]);
        ctx.strokeRect(tx + 1, yTMax, tw - 2, Math.max(4, yTMin - yTMax));
        ctx.setLineDash([]);

        // Current fill bar
        var yVal = yOf(val);
        ctx.fillStyle = inDanger ? p.danger : inTarget ? p.success : p.accent;
        drawRoundedRect(ctx, tx + tw * 0.22, yVal, tw * 0.56, Math.max(4, ty + th - yVal), 5);
        ctx.fill();

        // Speculative preview ghost marker
        var pd = previewMap[m.id];
        if (pd && typeof pd.value === "number") {
          var yGhost = yOf(pd.value);
          ctx.save();
          ctx.strokeStyle = pd.tone === "bad" ? p.danger : pd.tone === "good" ? p.success : p.warning;
          ctx.lineWidth = 2.5;
          ctx.beginPath();
          ctx.moveTo(tx + 4, yGhost);
          ctx.lineTo(tx + tw - 4, yGhost);
          ctx.stroke();
          ctx.fillStyle = ctx.strokeStyle;
          ctx.font = "700 11px " + pack.fonts.mono;
          ctx.textAlign = "center";
          var dTxt = (pd.delta > 0 ? "+" : "") + pd.delta;
          ctx.fillText(dTxt, tx + tw * 0.5, Math.max(ty + 12, yGhost - 5));
          ctx.restore();
        }

        // Drift indicator footer
        ctx.fillStyle = p.mid;
        ctx.font = "600 11px " + pack.fonts.body;
        ctx.textAlign = "center";
        var driftStr = m.drift === 0 ? "自然漂移 0" : ("自然漂移 " + (m.drift > 0 ? "+" : "") + m.drift);
        ctx.fillText(driftStr + " · 安全带 [" + m.target_min + "-" + m.target_max + "]", mx + mW / 2, my + mh - 10);
      }

      // Lever console along bottom 38%
      var lvCount = cfg.levers.length;
      var lvY = meterAreaH + 10;
      var lvH = Math.max(66, h - lvY - 12);
      var lvW = (w - pad * 2 - gap * (lvCount - 1)) / lvCount;
      for (var l = 0; l < lvCount; l += 1) {
        var lv = cfg.levers[l];
        var lx = pad + l * (lvW + gap);
        var cd = core.cooldowns[lv.id] || 0;
        var isHov = hoveredActionId === lv.id;
        var borderCol = cd > 0 ? hexToRgba(p.mid, 0.35) : isHov ? p.accent : hexToRgba(p.ink, 0.24);
        applyCardSurface(ctx, lx, lvY, lvW, lvH, pack, cd > 0 ? hexToRgba(p.surface, 0.55) : p.surface, borderCol, pack.radii.button);

        // Mechanical lever handle illustration
        var cx = lx + 24;
        var cy = lvY + lvH * 0.52;
        ctx.strokeStyle = p.mid;
        ctx.lineWidth = 4;
        ctx.lineCap = "round";
        ctx.beginPath();
        ctx.moveTo(cx, cy + 12);
        var tilt = isHov ? -8 : 0;
        ctx.lineTo(cx + tilt, cy - 12);
        ctx.stroke();
        ctx.fillStyle = cd > 0 ? p.mid : isHov ? p.warning : p.accent;
        ctx.beginPath();
        ctx.arc(cx + tilt, cy - 14, 7, 0, Math.PI * 2);
        ctx.fill();

        ctx.fillStyle = cd > 0 ? p.mid : p.ink;
        ctx.font = "700 13px " + pack.fonts.body;
        ctx.textAlign = "left";
        ctx.fillText(fitLabel(ctx, zhActionLabel(lv.label), lvW - 50), lx + 42, lvY + 25);

        ctx.fillStyle = p.mid;
        ctx.font = "600 11px " + pack.fonts.body;
        var effStr = Object.keys(lv.effects).map(function (k) {
          var v = lv.effects[k];
          return (v > 0 ? "+" : "") + v;
        }).join(" / ");
        ctx.fillText(cd > 0 ? "冷却 " + cd + " 步" : fitLabel(ctx, zhToken(lv.verb) + " " + effStr, lvW - 50), lx + 42, lvY + 46);

        if (cd === 0) {
          hitRegions.push({ actionId: lv.id, x: lx, y: lvY, w: lvW, h: lvH, cx: lx + lvW / 2, cy: lvY + lvH / 2 });
        }
      }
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
      var nwDefault = Math.min(144, Math.max(106, w * 0.18));
      var marginX = Math.max(40, nwDefault / 2 + 12);
      var marginY = 38;
      for (var i = 0; i < cfg.nodes.length; i += 1) {
        var n = cfg.nodes[i];
        nodePos[n.id] = {
          x: marginX + clamp(n.x, 0.08, 0.92) * Math.max(40, w - marginX * 2),
          y: marginY + clamp(n.y, 0.12, 0.88) * Math.max(40, h - marginY * 2)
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

        ctx.save();
        ctx.beginPath();
        ctx.moveTo(a.x, a.y);
        ctx.quadraticCurveTo(midX, midY, b.x, b.y);
        ctx.lineWidth = isAct ? 4 : 2;
        ctx.strokeStyle = isTrap ? p.danger : isAct ? p.accent : hexToRgba(p.mid, 0.32);
        if (!isAct) ctx.setLineDash([5, 5]);
        if (preview && isAct) ctx.setLineDash([8, 4]);
        ctx.stroke();
        ctx.setLineDash([]);

        // Animated signal bead along active edges
        if (isAct && !reducedMotion) {
          var speed = Date.now() < pulseAnimUntilMs ? 1.8 : 0.55;
          var t = (timeSec * speed + e * 0.27) % 1;
          var px = (1 - t) * (1 - t) * a.x + 2 * (1 - t) * t * midX + t * t * b.x;
          var py = (1 - t) * (1 - t) * a.y + 2 * (1 - t) * t * midY + t * t * b.y;
          ctx.fillStyle = isTrap ? p.danger : p.success;
          ctx.beginPath();
          ctx.arc(px, py, Date.now() < pulseAnimUntilMs ? 6 : 4, 0, Math.PI * 2);
          ctx.fill();
        }

        // Edge condition / transform tag
        if (edge.active_when_state || edge.signal_transform) {
          var tag = (edge.active_when_state ? "[" + zhToken(edge.active_when_state) + "]" : "") +
            (edge.signal_transform ? " → " + zhToken(edge.signal_transform) : "");
          ctx.fillStyle = isTrap ? p.danger : p.mid;
          ctx.font = "600 10px " + pack.fonts.body;
          ctx.textAlign = "center";
          ctx.fillText(tag.trim(), midX, midY - 4);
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
        var nh = node.kind === "sink" ? 64 : 54;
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

        ctx.fillStyle = p.ink;
        ctx.font = "700 12px " + pack.fonts.body;
        ctx.textAlign = "center";
        ctx.fillText(fitLabel(ctx, node.label, nw - 14), centerX, ny + 20);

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
        ctx.fillText(fitLabel(ctx, ing.label, cardW - 20), ix + 10, cardY + 50);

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
      var plotH = h * 0.72;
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
        ctx.fillText(fitLabel(ctx, ctrl.label + ": " + val + ctrl.unit, cW - 76), cx + cW / 2, ctrlY + ctrlH / 2 + 4);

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
        ctx.fillStyle = "#181818";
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
      var timeSec = now / 1000;

      var dpr = Math.min(2, global.devicePixelRatio || 1);
      var rect = canvas.getBoundingClientRect();
      var w = Math.max(300, Math.floor(rect.width || 640));
      var h = Math.max(220, Math.floor(rect.height || 340));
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
      drawProceduralBackdrop(ctx, w, h, activePack, timeSec, reducedMotion);

      var st = kernel.state();
      var beat = spec.beats[Math.min(st.beat_index, spec.beats.length - 1)];
      var prev = computeActivePreview();

      if (st.archetype === "system_balancer") renderSystemBalancer(w, h, st, beat, prev, activePack, timeSec);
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
      return { x: evt.clientX - rect.left, y: evt.clientY - rect.top };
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
        setHoverAction(legal[focusedActionIndex].id);
        return;
      }
      if (k === "ArrowLeft" || k === "ArrowUp") {
        evt.preventDefault();
        focusedActionIndex = (focusedActionIndex - 1 + legal.length) % legal.length;
        setHoverAction(legal[focusedActionIndex].id);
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
