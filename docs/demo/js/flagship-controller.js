// Flagship 6-Station Zero-Backend Classroom Controller
import {
  ALL_19_TUTORS,
  BOARD_PRESETS,
  FLAGSHIP_MINIGAMES,
  FLAGSHIP_SLIDES,
  FLAGSHIP_STATIONS,
  FLAGSHIP_WORLDS,
} from "./flagship-data.js";
import { GameWorldEmbed, STYLE_PACK_LIST } from "./game-world-embed.js";

export class SoundCueEngine {
  constructor(isMutedFn) {
    this.isMutedFn = isMutedFn;
    this.ctx = null;
  }

  _ensureCtx() {
    if (this.ctx) {
      if (this.ctx.state === "suspended") this.ctx.resume().catch(() => {});
      return this.ctx;
    }
    const AC = window.AudioContext || window.webkitAudioContext;
    if (!AC) return null;
    try {
      this.ctx = new AC();
    } catch {
      this.ctx = null;
    }
    return this.ctx;
  }

  play(kind) {
    if (this.isMutedFn()) return;
    const ctx = this._ensureCtx();
    if (!ctx) return;
    const now = ctx.currentTime;
    const tone = (freq, dur, startOffset = 0, type = "sine", vol = 0.08) => {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = type;
      osc.frequency.setValueAtTime(freq, now + startOffset);
      gain.gain.setValueAtTime(0.0001, now + startOffset);
      gain.gain.exponentialRampToValueAtTime(vol, now + startOffset + 0.015);
      gain.gain.exponentialRampToValueAtTime(0.0001, now + startOffset + dur);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(now + startOffset);
      osc.stop(now + startOffset + dur + 0.02);
    };
    if (kind === "tap") {
      tone(520, 0.06, 0, "triangle", 0.05);
    } else if (kind === "ok") {
      tone(587.33, 0.11, 0, "sine", 0.08);
      tone(880, 0.16, 0.08, "sine", 0.08);
    } else if (kind === "warn") {
      tone(240, 0.14, 0, "sawtooth", 0.045);
      tone(196, 0.18, 0.1, "sawtooth", 0.045);
    } else if (kind === "win") {
      tone(523.25, 0.12, 0, "sine", 0.08);
      tone(659.25, 0.12, 0.09, "sine", 0.08);
      tone(783.99, 0.14, 0.18, "sine", 0.09);
      tone(1046.5, 0.28, 0.28, "triangle", 0.09);
    }
  }
}

export class FlagshipController {
  constructor(app) {
    this.app = app;
    this.sound = new SoundCueEngine(() => this.app.state.muted);
    this.activeWorldEmbed = null;
    this.slideTourTimers = [];

    this.state = {
      stationIdx: 0,
      visitedStations: new Set([0]),

      // Station 1: PPT Slide Deck
      slideIdx: 0,
      teacherSlideIdx: 0,
      activeBulletIdx: 0,
      slideRenderMode: "image", // "image" | "card"
      slideLayoutMode: "deck", // "deck" | "split"
      viewedSlides: new Set([0]),

      // Station 2: Parametric Board
      lambda: 1.15,
      amp: 1.0,
      omega: 0.8,
      activePresetId: "critical",
      boardInteracted: false,

      // Station 3: Game-Anything World
      worldIdx: 0,
      styleId: "neon-instrument",
      clearedWorlds: new Set(),

      // Station 4: Mini-Games
      miniTab: "conceptMatch", // "conceptMatch" | "spotError"
      selectedLeftId: null,
      matchedPairs: new Set(), // left ids
      miniCombo: 0,
      miniBestCombo: 0,
      miniFeedback: "",
      miniFeedbackKind: "info",
      spotPicked: new Set(),
      spotCleared: false,

      // Station 5: 19-Tutor Roster
      rosterFilter: "all", // "all" | "hd25d" | "hd720" | "sd576" | "puppet"
      previewTutorId: null,
      triedTutors: new Set(["luzhixing"]),
    };

    this._keyHandler = (e) => this._handleStationKey(e);
    window.addEventListener("keydown", this._keyHandler);
  }

  cleanup() {
    this._clearSlideTimers();
    if (this.activeWorldEmbed) {
      this.activeWorldEmbed.destroy();
      this.activeWorldEmbed = null;
    }
  }

  _clearSlideTimers() {
    this.slideTourTimers.forEach((id) => window.clearTimeout(id));
    this.slideTourTimers = [];
  }

  goToStation(idx, { speak = false } = {}) {
    const safeIdx = Math.max(0, Math.min(FLAGSHIP_STATIONS.length - 1, idx));
    this.cleanup();
    this.app.tutorStage.stopSpeech(false);
    this.state.stationIdx = safeIdx;
    this.state.visitedStations.add(safeIdx);
    const st = FLAGSHIP_STATIONS[safeIdx];

    document.getElementById("chapterTitle").textContent = st.title;
    document.getElementById("chapterSubtitle").textContent = st.subtitle;
    document.getElementById("chapterClock").textContent = `第 ${safeIdx + 1} / ${FLAGSHIP_STATIONS.length} 站`;

    const stage = document.getElementById("lessonStage");
    stage.scrollTop = 0;

    if (st.id === "ppt") this._renderPptStation(stage);
    else if (st.id === "board") this._renderBoardStation(stage);
    else if (st.id === "game-world") this._renderGameWorldStation(stage);
    else if (st.id === "minigames") this._renderMiniGamesStation(stage);
    else if (st.id === "roster") this._renderRosterStation(stage);
    else this._renderSummaryStation(stage);

    this.app._updateTimelineUI();

    if (st.introSpeech) {
      const tutor = this.app.tutorStage.currentTutor;
      const speakerLabel = tutor ? `${tutor.name} · ${st.shortLabel}` : `伴学老师 · ${st.shortLabel}`;
      if (speak) {
        this.app.speakText(st.introSpeech, { clipSlot: st.clipSlot || "speak_explain_a", speaker: speakerLabel });
      } else {
        this.app.state.lastClipKey = "";
        this.app.state.lastCustomText = st.introSpeech;
        this.app._updateSubtitle(speakerLabel, st.introSpeech);
      }
    }
  }

  _handleStationKey(e) {
    if (this.app.state.experience !== "flagship") return;
    if (e.target && ["INPUT", "TEXTAREA", "SELECT"].includes(e.target.tagName)) return;
    const st = FLAGSHIP_STATIONS[this.state.stationIdx];
    if (st?.id === "minigames" && ["1", "2", "3", "4"].includes(e.key)) {
      const idx = Number(e.key) - 1;
      if (this.state.miniTab === "conceptMatch") {
        const left = FLAGSHIP_MINIGAMES.conceptMatch.left[idx];
        if (left && !this.state.matchedPairs.has(left.id)) {
          this.state.selectedLeftId = left.id;
          this.sound.play("tap");
          this._renderMiniGamesStation(document.getElementById("lessonStage"));
        }
      } else {
        const step = FLAGSHIP_MINIGAMES.spotError.steps[idx];
        if (step) this._pickSpotErrorStep(step.id);
      }
    }
  }

  // ==================== STATION 1: PPT SLIDE-DECK STAGE ====================
  _renderPptStation(stage) {
    const slide = FLAGSHIP_SLIDES[this.state.slideIdx];
    const activeBullet = slide.bullets[this.state.activeBulletIdx] || slide.bullets[0];
    const isSynced = this.state.slideIdx === this.state.teacherSlideIdx;
    const [bx, by, bw, bh] = activeBullet.box || [0.06, 0.25, 0.44, 0.30];

    stage.innerHTML = `
      <div class="fs-ppt-shell">
        <div class="fs-ppt-toolbar">
          <div class="fs-seg-group" role="tablist" aria-label="课件视图模式">
            <button type="button" class="fs-seg-item ${this.state.slideLayoutMode === "deck" ? "is-active" : ""}" data-ppt-layout="deck">课件精讲</button>
            <button type="button" class="fs-seg-item ${this.state.slideLayoutMode === "split" ? "is-active" : ""}" data-ppt-layout="split">课件 + 板书</button>
          </div>

          <div class="fs-seg-group" role="tablist" aria-label="课件画质模式">
            <button type="button" class="fs-seg-item ${this.state.slideRenderMode === "image" ? "is-active" : ""}" data-ppt-render="image">原页画质</button>
            <button type="button" class="fs-seg-item ${this.state.slideRenderMode === "card" ? "is-active" : ""}" data-ppt-render="card">卡片精讲</button>
          </div>

          <div class="fs-ppt-sync-note">
            ${isSynced
              ? `老师正在讲第 ${slide.slideNo} 页`
              : `自由浏览第 ${slide.slideNo} 页 · <button type="button" class="fs-inline-link" id="syncTeacherSlideBtn">回到第 ${this.state.teacherSlideIdx + 1} 页</button>`
            }
          </div>

          <div class="fs-ppt-pager">
            <button type="button" class="fs-step-btn" id="pptPrevSlideBtn" ${this.state.slideIdx === 0 ? "disabled" : ""} aria-label="上一页">‹</button>
            <span class="fs-pager-num">${slide.slideNo} / ${FLAGSHIP_SLIDES.length}</span>
            <button type="button" class="fs-step-btn" id="pptNextSlideBtn" ${this.state.slideIdx === FLAGSHIP_SLIDES.length - 1 ? "disabled" : ""} aria-label="下一页">›</button>
          </div>
        </div>

        <div class="fs-ppt-stage-grid ${this.state.slideLayoutMode === "split" ? "is-split" : ""}">
          <div class="fs-ppt-main-pane">
            ${this.state.slideRenderMode === "image"
              ? `
                <div class="fs-slide-image-frame">
                  <img src="${slide.imageUrl}" alt="第 ${slide.slideNo} 页：${slide.title}" class="fs-slide-img" />
                  <div class="fs-spotlight-box" style="left:${(bx * 100).toFixed(1)}%; top:${(by * 100).toFixed(1)}%; width:${(bw * 100).toFixed(1)}%; height:${(bh * 100).toFixed(1)}%;"></div>
                </div>
              `
              : `
                <article class="fs-slide-card-surface">
                  <div class="fs-slide-progress-line"><span style="width:${((slide.slideNo / FLAGSHIP_SLIDES.length) * 100).toFixed(0)}%"></span></div>
                  <div class="fs-slide-card-head">
                    <h3>${slide.title}</h3>
                    <p>${slide.subtitle}</p>
                  </div>
                  <div class="fs-spotlight-list">
                    ${slide.bullets.map((b, bi) => `
                      <button type="button" class="fs-spotlight-row ${bi === this.state.activeBulletIdx ? "is-focused" : ""}" data-bullet-idx="${bi}">
                        <strong>${b.heading}</strong>
                        <span>${b.detail}</span>
                      </button>
                    `).join("")}
                  </div>
                  <div class="fs-slide-takeaway">
                    <strong>本页核心结论：</strong>${slide.keyTakeaway}
                  </div>
                </article>
              `
            }

            <div class="fs-ppt-bullet-strip" aria-label="要点聚光切换">
              ${slide.bullets.map((b, bi) => `
                <button type="button" class="fs-bullet-tab ${bi === this.state.activeBulletIdx ? "is-active" : ""}" data-bullet-idx="${bi}">
                  ${b.heading}
                </button>
              `).join("")}
            </div>
          </div>

          ${this.state.slideLayoutMode === "split"
            ? `
              <aside class="fs-ppt-notes-pane" aria-label="同步板书推导">
                <h4>同步板书 · 第 ${slide.slideNo} 页</h4>
                <div class="fs-formula-box">dT / dt = (Q<sub>in</sub> - Q<sub>out</sub>) / C</div>
                <p class="fs-notes-lead"><strong>当前聚光：${activeBullet.heading}</strong></p>
                <p class="fs-notes-body">${activeBullet.detail}</p>
                <div class="fs-notes-rule"></div>
                <p class="fs-notes-takeaway">${slide.keyTakeaway}</p>
                <button type="button" class="fs-outline-btn" id="jumpBoardFromPpt">去参数白板拖动阻尼曲线 →</button>
              </aside>
            `
            : ""
          }
        </div>

        <!-- Bottom Slide Filmstrip + Direct Teaching Actions -->
        <div class="fs-ppt-footer">
          <div class="fs-filmstrip" role="listbox" aria-label="全部 5 页课件缩略图">
            ${FLAGSHIP_SLIDES.map((s, idx) => `
              <button type="button" role="option" class="fs-thumb-card ${idx === this.state.slideIdx ? "is-selected" : ""} ${idx === this.state.teacherSlideIdx ? "is-teacher-here" : ""}" data-slide-idx="${idx}" aria-selected="${idx === this.state.slideIdx}">
                <img src="${s.imageUrl}" alt="第 ${s.slideNo} 页缩略图" loading="lazy" />
                <span>${s.slideNo}. ${s.title.replace("？", "")}</span>
              </button>
            `).join("")}
          </div>

          <div class="fs-ppt-actions">
            <button type="button" class="primary-action-btn" id="teachThisSlideBtn">请老师讲这一页</button>
            <button type="button" class="secondary-action-btn" id="pptToGameBtn">把本页变成互动世界 →</button>
          </div>
        </div>
      </div>
    `;

    stage.querySelectorAll("[data-ppt-layout]").forEach((btn) => {
      btn.addEventListener("click", () => {
        this.state.slideLayoutMode = btn.dataset.pptLayout;
        this.sound.play("tap");
        this._renderPptStation(stage);
      });
    });

    stage.querySelectorAll("[data-ppt-render]").forEach((btn) => {
      btn.addEventListener("click", () => {
        this.state.slideRenderMode = btn.dataset.pptRender;
        this.sound.play("tap");
        this._renderPptStation(stage);
      });
    });

    stage.querySelectorAll("[data-bullet-idx]").forEach((btn) => {
      btn.addEventListener("click", () => {
        this._clearSlideTimers();
        const bi = Number(btn.dataset.bulletIdx);
        this.state.activeBulletIdx = bi;
        const b = slide.bullets[bi];
        this.sound.play("tap");
        this._renderPptStation(stage);
        this.app.speakText(b.speech, { clipSlot: "speak_explain_a" });
      });
    });

    stage.querySelectorAll("[data-slide-idx]").forEach((btn) => {
      btn.addEventListener("click", () => {
        this._clearSlideTimers();
        const idx = Number(btn.dataset.slideIdx);
        this.state.slideIdx = idx;
        this.state.activeBulletIdx = 0;
        this.state.viewedSlides.add(idx);
        this.sound.play("tap");
        this._renderPptStation(stage);
      });
    });

    document.getElementById("pptPrevSlideBtn")?.addEventListener("click", () => {
      if (this.state.slideIdx > 0) {
        this._clearSlideTimers();
        this.state.slideIdx -= 1;
        this.state.activeBulletIdx = 0;
        this.state.viewedSlides.add(this.state.slideIdx);
        this.sound.play("tap");
        this._renderPptStation(stage);
      }
    });

    document.getElementById("pptNextSlideBtn")?.addEventListener("click", () => {
      if (this.state.slideIdx < FLAGSHIP_SLIDES.length - 1) {
        this._clearSlideTimers();
        this.state.slideIdx += 1;
        this.state.activeBulletIdx = 0;
        this.state.viewedSlides.add(this.state.slideIdx);
        this.sound.play("tap");
        this._renderPptStation(stage);
      }
    });

    document.getElementById("syncTeacherSlideBtn")?.addEventListener("click", () => {
      this.state.slideIdx = this.state.teacherSlideIdx;
      this.state.activeBulletIdx = 0;
      this._renderPptStation(stage);
    });

    document.getElementById("teachThisSlideBtn")?.addEventListener("click", () => {
      this._runSlideGuidedTour(stage);
    });

    document.getElementById("pptToGameBtn")?.addEventListener("click", () => {
      this.goToStation(2, { speak: true });
    });

    document.getElementById("jumpBoardFromPpt")?.addEventListener("click", () => {
      this.goToStation(1, { speak: true });
    });
  }

  _runSlideGuidedTour(stage) {
    this._clearSlideTimers();
    const sIdx = this.state.slideIdx;
    const slide = FLAGSHIP_SLIDES[sIdx];
    this.state.teacherSlideIdx = sIdx;
    this.state.viewedSlides.add(sIdx);

    const stepBullet = (bi) => {
      if (this.app.state.experience !== "flagship" || FLAGSHIP_STATIONS[this.state.stationIdx]?.id !== "ppt") return;
      if (this.state.slideIdx !== sIdx || bi >= slide.bullets.length) return;
      this.state.activeBulletIdx = bi;
      this._renderPptStation(stage);
      const b = slide.bullets[bi];
      this.app.speakText(b.speech, {
        clipSlot: bi === 0 ? "speak_explain_a" : "speak_explain_a",
        onEnd: () => {
          if (bi + 1 < slide.bullets.length) {
            const t = window.setTimeout(() => stepBullet(bi + 1), 350);
            this.slideTourTimers.push(t);
          }
        },
      });
    };
    this.sound.play("ok");
    stepBullet(0);
  }

  // ==================== STATION 2: PARAMETRIC INTERACTIVE BOARD ====================
  _renderBoardStation(stage) {
    const preset = BOARD_PRESETS.find((p) => p.id === this.state.activePresetId) || BOARD_PRESETS[1];
    stage.innerHTML = `
      <div class="fs-board-shell">
        <div class="fs-board-topbar">
          <div class="fs-formula-inline">响应方程：y(t) = A · e<sup>-λt</sup> · cos(ωt)</div>
          <div class="fs-seg-group" role="tablist" aria-label="阻尼关键帧预设">
            ${BOARD_PRESETS.map((p) => `
              <button type="button" class="fs-seg-item ${p.id === this.state.activePresetId ? "is-active" : ""}" data-board-preset="${p.id}">
                ${p.label}
              </button>
            `).join("")}
          </div>
        </div>

        <div class="fs-board-canvas-card">
          <canvas id="dampingCanvas" class="fs-damping-canvas" width="840" height="320" aria-label="阻尼反馈曲线交互画布"></canvas>
        </div>

        <div class="fs-board-controls">
          <label class="fs-slider-item" for="lambdaSlider">
            <div class="fs-slider-head">
              <span>阻尼系数 λ</span>
              <strong id="lambdaReadout">${this.state.lambda.toFixed(2)}</strong>
            </div>
            <input type="range" id="lambdaSlider" min="0.15" max="2.60" step="0.05" value="${this.state.lambda}" />
          </label>

          <label class="fs-slider-item" for="ampSlider">
            <div class="fs-slider-head">
              <span>初始扰动振幅 A</span>
              <strong id="ampReadout">${this.state.amp.toFixed(2)}</strong>
            </div>
            <input type="range" id="ampSlider" min="0.40" max="1.40" step="0.05" value="${this.state.amp}" />
          </label>

          <div class="fs-board-verdict" id="boardVerdict">
            ${preset.note}
          </div>
        </div>

        <div class="fs-board-footer">
          <button type="button" class="primary-action-btn" id="boardToWorldBtn">把这条曲线放进互动游戏世界实战 →</button>
        </div>
      </div>
    `;

    const drawPlot = () => {
      const canvas = document.getElementById("dampingCanvas");
      if (!canvas) return;
      const rect = canvas.getBoundingClientRect();
      const cssW = Math.max(300, Math.round(rect.width || 760));
      const cssH = Math.max(220, Math.min(310, Math.round(cssW * 0.38)));
      const dpr = Math.min(2, window.devicePixelRatio || 1);
      canvas.style.height = `${cssH}px`;
      canvas.width = Math.round(cssW * dpr);
      canvas.height = Math.round(cssH * dpr);
      const ctx = canvas.getContext("2d");
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

      // Background
      ctx.fillStyle = "#FFFDF8";
      ctx.fillRect(0, 0, cssW, cssH);

      const padL = 52;
      const padR = 24;
      const padT = 22;
      const padB = 34;
      const pw = cssW - padL - padR;
      const ph = cssH - padT - padB;
      const midY = padT + ph * 0.52;
      const scaleY = ph * 0.36;

      // Grid
      ctx.strokeStyle = "#EFEAE0";
      ctx.lineWidth = 1;
      for (let i = 0; i <= 6; i++) {
        const gx = padL + (i / 6) * pw;
        ctx.beginPath();
        ctx.moveTo(gx, padT);
        ctx.lineTo(gx, padT + ph);
        ctx.stroke();
      }

      // Safe band (+/- 0.15)
      const bandHalf = 0.15 * scaleY;
      ctx.fillStyle = "rgba(30, 123, 77, 0.14)";
      ctx.fillRect(padL, midY - bandHalf, pw, bandHalf * 2);
      ctx.strokeStyle = "rgba(30, 123, 77, 0.55)";
      ctx.setLineDash([5, 4]);
      ctx.beginPath();
      ctx.moveTo(padL, midY - bandHalf);
      ctx.lineTo(padL + pw, midY - bandHalf);
      ctx.moveTo(padL, midY + bandHalf);
      ctx.lineTo(padL + pw, midY + bandHalf);
      ctx.stroke();
      ctx.setLineDash([]);

      // Zero axis
      ctx.strokeStyle = "#9BA5B2";
      ctx.lineWidth = 1.2;
      ctx.beginPath();
      ctx.moveTo(padL, midY);
      ctx.lineTo(padL + pw, midY);
      ctx.stroke();

      // Main axes
      ctx.strokeStyle = "#4F5861";
      ctx.lineWidth = 1.8;
      ctx.beginPath();
      ctx.moveTo(padL, padT);
      ctx.lineTo(padL, padT + ph);
      ctx.lineTo(padL + pw, padT + ph);
      ctx.stroke();

      const lam = this.state.lambda;
      const amp = this.state.amp;
      const om = lam < 0.9 ? 3.4 : lam < 1.5 ? 0.85 : 0.25;

      // Envelope dashed curve
      ctx.strokeStyle = "rgba(94, 62, 0, 0.28)";
      ctx.setLineDash([4, 4]);
      ctx.lineWidth = 1.4;
      ctx.beginPath();
      for (let i = 0; i <= 160; i++) {
        const t = (i / 160) * 6.0;
        const x = padL + (t / 6.0) * pw;
        const y = midY - amp * Math.exp(-lam * t) * scaleY;
        if (i === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      }
      ctx.stroke();
      ctx.setLineDash([]);

      // Primary curve
      const accent = getComputedStyle(document.documentElement).getPropertyValue("--accent").trim() || "#5E3E00";
      ctx.strokeStyle = accent;
      ctx.lineWidth = 3.2;
      ctx.beginPath();
      let settleT = null;
      for (let i = 0; i <= 220; i++) {
        const t = (i / 220) * 6.0;
        const val = amp * Math.exp(-lam * t) * Math.cos(om * t);
        if (Math.abs(val) > 0.15) settleT = t;
        const x = padL + (t / 6.0) * pw;
        const y = midY - val * scaleY;
        if (i === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      }
      ctx.stroke();

      // Settling point marker
      const stT = Math.min(5.9, (settleT ?? 0.4) + 0.15);
      const sx = padL + (stT / 6.0) * pw;
      ctx.fillStyle = "#1E7B4D";
      ctx.beginPath();
      ctx.arc(sx, midY, 5, 0, Math.PI * 2);
      ctx.fill();

      ctx.font = '700 12px "Noto Sans SC", system-ui, sans-serif';
      ctx.fillStyle = "#4F5861";
      ctx.fillText("偏差 ΔT", 6, padT + 14);
      ctx.fillText("时间 t (秒)", padL + pw - 58, padT + ph + 24);
      ctx.fillStyle = "#1E7B4D";
      ctx.fillText(`进入安全稳态带：约 ${stT.toFixed(1)} 秒`, Math.min(padL + pw - 165, Math.max(padL + 10, sx - 60)), padT + 18);
    };

    const updateVerdict = () => {
      const lam = this.state.lambda;
      const v = document.getElementById("boardVerdict");
      if (!v) return;
      if (lam < 0.75) {
        v.textContent = `当前 λ = ${lam.toFixed(2)}（欠阻尼）：惯性过大反复冲过目标线，需增大阻尼减少震荡。`;
      } else if (lam <= 1.55) {
        v.textContent = `当前 λ = ${lam.toFixed(2)}（临界阻尼黄金带）：零超调最快锁定安全带，最佳控制状态！`;
      } else {
        v.textContent = `当前 λ = ${lam.toFixed(2)}（过阻尼）：平稳无震荡，但回到稳态的耗时被拉长。`;
      }
    };

    drawPlot();

    stage.querySelectorAll("[data-board-preset]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const p = BOARD_PRESETS.find((item) => item.id === btn.dataset.boardPreset);
        if (!p) return;
        this.state.activePresetId = p.id;
        this.state.lambda = p.lambda;
        this.state.amp = p.amp;
        this.state.omega = p.omega;
        this.state.boardInteracted = true;
        this.sound.play("tap");
        this._renderBoardStation(stage);
        this.app.speakText(p.speech, { clipSlot: "speak_explain_a" });
      });
    });

    document.getElementById("lambdaSlider")?.addEventListener("input", (e) => {
      this.state.lambda = Number(e.target.value);
      this.state.activePresetId = "";
      this.state.boardInteracted = true;
      document.getElementById("lambdaReadout").textContent = this.state.lambda.toFixed(2);
      stage.querySelectorAll("[data-board-preset]").forEach((b) => b.classList.remove("is-active"));
      updateVerdict();
      drawPlot();
    });

    document.getElementById("ampSlider")?.addEventListener("input", (e) => {
      this.state.amp = Number(e.target.value);
      this.state.boardInteracted = true;
      document.getElementById("ampReadout").textContent = this.state.amp.toFixed(2);
      drawPlot();
    });

    document.getElementById("boardToWorldBtn")?.addEventListener("click", () => {
      this.goToStation(2, { speak: true });
    });
  }

  // ==================== STATION 3: GAME-ANYTHING PLAYABLE WORLD ====================
  _renderGameWorldStation(stage) {
    if (this.activeWorldEmbed) {
      this.activeWorldEmbed.destroy();
      this.activeWorldEmbed = null;
    }
    const world = FLAGSHIP_WORLDS[this.state.worldIdx];
    stage.innerHTML = `
      <div class="fs-gw-shell">
        <div class="fs-gw-head-row1">
          <div class="fs-gw-title-col">
            <h3>${world.title}</h3>
            <span>${world.roleLabel} · ${world.archetypeLabel} · 规则验算 100/100</span>
          </div>
          <div class="fs-seg-group" role="tablist" aria-label="切换互动游戏世界">
            ${FLAGSHIP_WORLDS.map((w, wi) => `
              <button type="button" class="fs-seg-item ${wi === this.state.worldIdx ? "is-active" : ""}" data-world-idx="${wi}">
                ${w.archetypeLabel}${this.state.clearedWorlds.has(w.id) ? " ✓" : ""}
              </button>
            `).join("")}
          </div>
        </div>

        <div class="fs-gw-head-row2">
          <div class="fs-beat-rail" id="gwBeatRail" aria-label="节拍进度">
            ${world.beats.map((b, bi) => `
              <button type="button" class="fs-beat-node ${bi === 0 ? "is-active" : ""}" data-beat-idx="${bi}">
                ${bi + 1}. ${b.label}
              </button>
            `).join("")}
          </div>

          <div class="fs-style-bar" role="radiogroup" aria-label="切换 5 套画风">
            ${STYLE_PACK_LIST.map((sp) => `
              <button type="button" role="radio" class="fs-style-opt ${sp.id === this.state.styleId ? "is-active" : ""}" data-style-id="${sp.id}" aria-checked="${sp.id === this.state.styleId}">
                ${sp.labelZh}
              </button>
            `).join("")}
          </div>

          <button type="button" class="fs-step-btn" id="gwResetBtn" title="重置当前节拍">重置</button>
        </div>

        <div id="gwEmbedMount" class="fs-gw-mount"></div>
      </div>
    `;

    const mount = document.getElementById("gwEmbedMount");
    this.activeWorldEmbed = new GameWorldEmbed(mount, world, {
      styleId: this.state.styleId,
      soundCue: (kind) => this.sound.play(kind),
      onEvent: (evt) => {
        if (evt.type === "world_clear") {
          this.state.clearedWorlds.add(evt.worldId);
          this.app.speakText(evt.message, { clipSlot: "react_celebrate" });
          const tab = stage.querySelector(`[data-world-idx="${this.state.worldIdx}"]`);
          if (tab && !tab.textContent.includes("✓")) tab.textContent = `${world.archetypeLabel} ✓`;
        } else if (evt.type === "beat_clear") {
          this.app.speakText(evt.message, { clipSlot: "react_celebrate" });
          stage.querySelectorAll("[data-beat-idx]").forEach((el) => {
            const bi = Number(el.dataset.beatIdx);
            el.classList.toggle("is-done", bi <= evt.beatIdx);
            el.classList.toggle("is-active", bi === evt.beatIdx + 1);
          });
        } else if (evt.type === "coach") {
          this.app.speakText(evt.message, { clipSlot: "think_chin" });
        }
      },
    });

    stage.querySelectorAll("[data-world-idx]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const wi = Number(btn.dataset.worldIdx);
        this.state.worldIdx = wi;
        this.state.styleId = FLAGSHIP_WORLDS[wi].defaultStyle;
        this.sound.play("tap");
        this._renderGameWorldStation(stage);
      });
    });

    stage.querySelectorAll("[data-beat-idx]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const bi = Number(btn.dataset.beatIdx);
        this.activeWorldEmbed?.selectBeat(bi);
        stage.querySelectorAll("[data-beat-idx]").forEach((el) => {
          el.classList.toggle("is-active", Number(el.dataset.beatIdx) === bi);
        });
      });
    });

    stage.querySelectorAll("[data-style-id]").forEach((btn) => {
      btn.addEventListener("click", () => {
        this.state.styleId = btn.dataset.styleId;
        this.activeWorldEmbed?.setStyle(this.state.styleId);
        stage.querySelectorAll("[data-style-id]").forEach((el) => {
          const on = el.dataset.styleId === this.state.styleId;
          el.classList.toggle("is-active", on);
          el.setAttribute("aria-checked", String(on));
        });
      });
    });

    document.getElementById("gwResetBtn")?.addEventListener("click", () => {
      this.activeWorldEmbed?.restart();
    });
  }

  // ==================== STATION 4: DUAL CLASSROOM MINI-GAMES ====================
  _renderMiniGamesStation(stage) {
    const cm = FLAGSHIP_MINIGAMES.conceptMatch;
    const se = FLAGSHIP_MINIGAMES.spotError;
    const isMatch = this.state.miniTab === "conceptMatch";
    const matchDone = this.state.matchedPairs.size >= cm.left.length;

    stage.innerHTML = `
      <div class="fs-mini-shell">
        <div class="fs-mini-head">
          <div class="fs-seg-group" role="tablist" aria-label="切换随堂小游戏机制">
            <button type="button" class="fs-seg-item ${isMatch ? "is-active" : ""}" data-mini-tab="conceptMatch">
              概念配对${matchDone ? " ✓" : ""}
            </button>
            <button type="button" class="fs-seg-item ${!isMatch ? "is-active" : ""}" data-mini-tab="spotError">
              火眼找错${this.state.spotCleared ? " ✓" : ""}
            </button>
          </div>

          <div class="fs-combo-readout">
            当前连击 <strong>×${this.state.miniCombo}</strong> · 最高 <strong>×${this.state.miniBestCombo}</strong>
          </div>
        </div>

        <p class="fs-mini-instruction">${isMatch ? cm.instruction : se.instruction}</p>

        ${isMatch
          ? `
            <div class="fs-match-grid">
              <div class="fs-match-col">
                ${cm.left.map((item, idx) => {
                  const matched = this.state.matchedPairs.has(item.id);
                  const sel = this.state.selectedLeftId === item.id;
                  return `
                    <button type="button" class="fs-match-card ${matched ? "is-matched" : ""} ${sel ? "is-selected" : ""}" data-match-left="${item.id}" ${matched ? "disabled" : ""}>
                      <span class="fs-key-hint">${idx + 1}</span>
                      <div>
                        <strong>${item.label}</strong>
                        <small>${item.hint}</small>
                      </div>
                    </button>
                  `;
                }).join("")}
              </div>

              <div class="fs-match-col">
                ${cm.right.map((item) => {
                  const matched = this.state.matchedPairs.has(item.match);
                  return `
                    <button type="button" class="fs-match-card is-right ${matched ? "is-matched" : ""}" data-match-right="${item.id}" ${matched ? "disabled" : ""}>
                      <span>${item.label}</span>
                    </button>
                  `;
                }).join("")}
              </div>
            </div>
          `
          : `
            <div class="fs-spot-list">
              ${se.steps.map((s, idx) => {
                const picked = this.state.spotPicked.has(s.id);
                const stateCls = picked ? (s.isError ? "is-caught" : "is-safe-picked") : "";
                return `
                  <button type="button" class="fs-spot-card ${stateCls}" data-spot-id="${s.id}">
                    <span class="fs-key-hint">${idx + 1}</span>
                    <div class="fs-spot-body">
                      <strong>${s.stepNo}</strong>
                      <p>${s.text}</p>
                      ${picked ? `<small class="fs-spot-note">${s.feedback}</small>` : ""}
                    </div>
                  </button>
                `;
              }).join("")}
            </div>
          `
        }

        ${this.state.miniFeedback
          ? `<div class="fs-mini-feedback" data-kind="${this.state.miniFeedbackKind}">${this.state.miniFeedback}</div>`
          : ""
        }

        <div class="fs-mini-footer">
          <button type="button" class="secondary-action-btn" id="resetMiniBtn">重玩当前小游戏</button>
          <button type="button" class="primary-action-btn" id="miniNextBtn">
            ${isMatch && matchDone ? "继续挑战「火眼找错」 →" : "去 19 位全明星导师试演台 →"}
          </button>
        </div>
      </div>
    `;

    stage.querySelectorAll("[data-mini-tab]").forEach((btn) => {
      btn.addEventListener("click", () => {
        this.state.miniTab = btn.dataset.miniTab;
        this.state.miniFeedback = "";
        this.sound.play("tap");
        this._renderMiniGamesStation(stage);
      });
    });

    stage.querySelectorAll("[data-match-left]").forEach((btn) => {
      btn.addEventListener("click", () => {
        this.state.selectedLeftId = btn.dataset.matchLeft;
        this.sound.play("tap");
        this._renderMiniGamesStation(stage);
      });
    });

    stage.querySelectorAll("[data-match-right]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const right = cm.right.find((r) => r.id === btn.dataset.matchRight);
        if (!right) return;
        if (!this.state.selectedLeftId) {
          this.state.miniFeedback = "先点选左侧一个概念词卡（或按键盘 1 到 4），再点右侧对应的原理！";
          this.state.miniFeedbackKind = "info";
          this._renderMiniGamesStation(stage);
          return;
        }
        if (right.match === this.state.selectedLeftId) {
          this.state.matchedPairs.add(this.state.selectedLeftId);
          this.state.selectedLeftId = null;
          this.state.miniCombo += 1;
          this.state.miniBestCombo = Math.max(this.state.miniBestCombo, this.state.miniCombo);
          const allDone = this.state.matchedPairs.size >= cm.left.length;
          this.state.miniFeedback = allDone
            ? `全部 4 组概念配对成功！达成 ×${this.state.miniCombo} 连击！`
            : `配对准确！连击 ×${this.state.miniCombo}，继续配对下一组。`;
          this.state.miniFeedbackKind = "ok";
          this.sound.play(allDone ? "win" : "ok");
          this.app.speakText(this.state.miniFeedback, { clipSlot: allDone ? "react_celebrate" : "speak_explain_a" });
        } else {
          this.state.miniCombo = 0;
          this.state.miniFeedback = "这两张词卡还不够对应，再看一眼「速率相等」和「反向抵消」的关键词！";
          this.state.miniFeedbackKind = "warn";
          this.sound.play("warn");
          this.app.speakText(this.state.miniFeedback, { clipSlot: "think_chin" });
        }
        this._renderMiniGamesStation(stage);
      });
    });

    stage.querySelectorAll("[data-spot-id]").forEach((btn) => {
      btn.addEventListener("click", () => this._pickSpotErrorStep(btn.dataset.spotId));
    });

    document.getElementById("resetMiniBtn")?.addEventListener("click", () => {
      if (isMatch) {
        this.state.matchedPairs.clear();
        this.state.selectedLeftId = null;
      } else {
        this.state.spotPicked.clear();
        this.state.spotCleared = false;
      }
      this.state.miniFeedback = "";
      this.sound.play("tap");
      this._renderMiniGamesStation(stage);
    });

    document.getElementById("miniNextBtn")?.addEventListener("click", () => {
      if (isMatch && matchDone) {
        this.state.miniTab = "spotError";
        this.state.miniFeedback = "";
        this._renderMiniGamesStation(stage);
      } else {
        this.goToStation(4, { speak: true });
      }
    });
  }

  _pickSpotErrorStep(stepId) {
    const se = FLAGSHIP_MINIGAMES.spotError;
    const step = se.steps.find((s) => s.id === stepId);
    if (!step) return;
    this.state.spotPicked.add(stepId);
    if (step.isError) {
      this.state.miniCombo += 1;
      this.state.miniBestCombo = Math.max(this.state.miniBestCombo, this.state.miniCombo);
      const caughtCount = se.steps.filter((s) => s.isError && this.state.spotPicked.has(s.id)).length;
      if (caughtCount >= 2) {
        this.state.spotCleared = true;
        this.state.miniFeedback = `2 处推理漏洞全部揪出！${step.feedback}`;
        this.state.miniFeedbackKind = "ok";
        this.sound.play("win");
        this.app.speakText(this.state.miniFeedback, { clipSlot: "react_celebrate" });
      } else {
        this.state.miniFeedback = `已找出 1/2 处漏洞：${step.feedback}`;
        this.state.miniFeedbackKind = "ok";
        this.sound.play("ok");
        this.app.speakText(this.state.miniFeedback, { clipSlot: "speak_explain_a" });
      }
    } else {
      this.state.miniCombo = 0;
      this.state.miniFeedback = `${step.stepNo} 其实没有错：${step.feedback}`;
      this.state.miniFeedbackKind = "warn";
      this.sound.play("warn");
      this.app.speakText(this.state.miniFeedback, { clipSlot: "think_chin" });
    }
    this._renderMiniGamesStation(document.getElementById("lessonStage"));
  }

  // ==================== STATION 5: 19-TUTOR ALL-STAR AUDITION ====================
  _renderRosterStation(stage) {
    const filter = this.state.rosterFilter;
    const filtered = filter === "all"
      ? ALL_19_TUTORS
      : ALL_19_TUTORS.filter((t) => t.tier === filter);
    const activeLiveId = this.app.tutorStage.currentTutor?.id || "luzhixing";
    const preview = ALL_19_TUTORS.find((t) => t.id === (this.state.previewTutorId || activeLiveId)) || ALL_19_TUTORS[0];

    stage.innerHTML = `
      <div class="fs-roster-shell">
        <div class="fs-roster-topbar">
          <div class="fs-seg-group" role="tablist" aria-label="按导师规格筛选">
            <button type="button" class="fs-seg-item ${filter === "all" ? "is-active" : ""}" data-rfilter="all">全部 19</button>
            <button type="button" class="fs-seg-item ${filter === "hd25d" ? "is-active" : ""}" data-rfilter="hd25d">720p + 2.5D（4）</button>
            <button type="button" class="fs-seg-item ${filter === "hd720" ? "is-active" : ""}" data-rfilter="hd720">720p 高清（7）</button>
            <button type="button" class="fs-seg-item ${filter === "sd576" ? "is-active" : ""}" data-rfilter="sd576">576p 动态（4）</button>
            <button type="button" class="fs-seg-item ${filter === "puppet" ? "is-active" : ""}" data-rfilter="puppet">分层木偶（4）</button>
          </div>
        </div>

        <div class="fs-roster-preview-bar" style="border-left-color:${preview.accent}">
          <div class="fs-roster-preview-main">
            <strong>${preview.name} · ${preview.role}</strong>
            <span>${preview.specs}</span>
            <p>「${preview.greeting}」</p>
          </div>
          <div class="fs-roster-preview-status">
            ${preview.live
              ? `<span class="fs-live-status">已在左侧实时播放 720p 动态口型</span>`
              : `<span class="fs-local-status">已预览主题色与人设语音（完整 27 槽动态内置于本地版）</span>`
            }
          </div>
        </div>

        <div class="fs-roster-grid">
          ${filtered.map((t) => {
            const isSelected = t.id === (this.state.previewTutorId || activeLiveId);
            return `
              <button type="button" class="fs-tutor-card ${isSelected ? "is-selected" : ""}" data-roster-tutor="${t.id}" style="--card-accent:${t.accent}">
                <div class="fs-tutor-thumb-wrap">
                  <img src="${t.thumb}" alt="${t.name}" loading="lazy" />
                </div>
                <div class="fs-tutor-meta">
                  <div class="fs-tutor-name-row">
                    <span class="fs-accent-dot" style="background:${t.accent}"></span>
                    <strong>${t.name}</strong>
                    ${t.live ? `<span class="fs-live-note">实时视频</span>` : ""}
                  </div>
                  <span class="fs-tutor-role-line">${t.role}</span>
                  <span class="fs-tutor-tier-line">${t.tierLabel}</span>
                </div>
              </button>
            `;
          }).join("")}
        </div>
      </div>
    `;

    stage.querySelectorAll("[data-rfilter]").forEach((btn) => {
      btn.addEventListener("click", () => {
        this.state.rosterFilter = btn.dataset.rfilter;
        this.sound.play("tap");
        this._renderRosterStation(stage);
      });
    });

    stage.querySelectorAll("[data-roster-tutor]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const tid = btn.dataset.rosterTutor;
        const t = ALL_19_TUTORS.find((x) => x.id === tid);
        if (!t) return;
        this.state.previewTutorId = tid;
        this.state.triedTutors.add(tid);
        this.sound.play("tap");

        if (t.live) {
          document.documentElement.style.removeProperty("--accent");
          document.documentElement.style.removeProperty("--accent-strong");
          document.documentElement.style.removeProperty("--accent-soft");
          await this.app.selectTutor(tid);
          this.app.speakText(t.greeting, { clipSlot: "greet_wave", speaker: `${t.name} · ${t.role}` });
        } else {
          // Preview theme accent + voice line cleanly while preserving active live video stage
          document.documentElement.style.setProperty("--accent", t.accent);
          document.documentElement.style.setProperty("--accent-strong", t.accent);
          document.documentElement.style.setProperty("--accent-soft", t.accentSoft);
          this.app.speakText(t.greeting, { clipSlot: "speak_explain_a", speaker: `${t.name}（本地版内置）· ${t.role}` });
        }
        this._renderRosterStation(stage);
      });
    });
  }

  // ==================== STATION 6: COMPLETION REPORT & LOCAL LAUNCH ====================
  _renderSummaryStation(stage) {
    const slidesViewed = this.state.viewedSlides.size;
    const worldsCleared = this.state.clearedWorlds.size;
    const matchCount = this.state.matchedPairs.size;
    const tutorsTried = this.state.triedTutors.size;

    stage.innerHTML = `
      <div class="fs-summary-shell">
        <div class="fs-summary-hero">
          <h3>本节旗舰互动课堂已完成</h3>
          <p>你刚才在纯静态浏览器里零配置体验了伴学空间的核心课堂能力。回到本地部署后，可直接导入你自己的 PDF、PPT、试卷或笔记，由 19 位原创导师为你实时生成专属互动课堂。</p>
        </div>

        <div class="fs-summary-metrics">
          <div class="fs-metric-item">
            <span class="fs-metric-val">${slidesViewed} / 5</span>
            <span class="fs-metric-lbl">PPT 精讲浏览页数</span>
          </div>
          <div class="fs-metric-item">
            <span class="fs-metric-val">${worldsCleared} / 2</span>
            <span class="fs-metric-lbl">互动游戏世界通关</span>
          </div>
          <div class="fs-metric-item">
            <span class="fs-metric-val">×${this.state.miniBestCombo}</span>
            <span class="fs-metric-lbl">随堂小游戏最高连击</span>
          </div>
          <div class="fs-metric-item">
            <span class="fs-metric-val">${tutorsTried} / 19</span>
            <span class="fs-metric-lbl">试演与预览导师数</span>
          </div>
        </div>

        <div class="fs-summary-checklist">
          <div>
            <strong>本地版解锁的完整能力</strong>
            <ul>
              <li>一键扫描 6 项本机 AI 订阅（Antigravity / Codex / Claude Code / Gemini CLI / Copilot / Ollama）或单个 API Key 开箱即用</li>
              <li>上传任意教材 PDF / 课件 PPTX，自动拆解考点地图、生成 16:9 课件聚光精讲与 Game-Anything 互动游戏世界</li>
              <li>完整内置 19 位原创导师（11 位 720p Flow HD 27 槽动态、4 位 2.5D 分层骨骼、15 条 24 kHz 棚录参考音）</li>
            </ul>
          </div>
        </div>

        <div class="fs-summary-cta-row">
          <a class="primary-action-btn fs-cta-link" href="https://github.com/Johnson-Durui/Companion-Space" target="_blank" rel="noopener noreferrer">
            前往 GitHub 下载本地版与源码 ↗
          </a>
          <button type="button" class="secondary-action-btn" id="switchToRoboticsCta">
            继续体验：40 分钟机器人启蒙课（98 段神经原声）→
          </button>
        </div>
      </div>
    `;

    document.getElementById("switchToRoboticsCta")?.addEventListener("click", () => {
      this.app.setExperience("robotics");
    });
  }
}
