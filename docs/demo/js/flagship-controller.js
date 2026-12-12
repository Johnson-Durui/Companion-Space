import { icon } from "./icons.js";
import { mountDampingLab } from "./damping-lab.js";
import {
  ALL_19_TUTORS,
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
    this.selectedBeats = FLAGSHIP_WORLDS.map(() => 0);
    this.worldProgress = FLAGSHIP_WORLDS.map(() => new Set());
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
      lambda: 1,
      amp: 1.0,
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
      triedTutors: new Set(["jimingge"]),
    };

    this._keyHandler = (e) => this._handleStationKey(e);
    window.addEventListener("keydown", this._keyHandler);
  }

  // Keep keyboard focus when a selection replaces the controls under the pointer.
  _paint(stage, html) {
    const active = document.activeElement;
    let selector;
    if (stage.contains(active) && active !== stage) {
      const attr = active.getAttributeNames().find(name => name.startsWith("data-"));
      if (active.id) selector = "#" + CSS.escape(active.id);
      else if (attr === "data-ppt-layout") selector = "[data-ppt-layout]";
      else if (attr) selector = `[${attr}="${CSS.escape(active.getAttribute(attr))}"]`;
    }
    stage.innerHTML = html;
    if (selector) {
      const next = stage.querySelector(selector);
      if (next && !next.disabled) next.focus({preventScroll:true});
    }
  }

  cleanup() {
    this.disposeBoard?.();
    this.disposeBoard = null;
    this.state.showFocus = false;
    this._clearSlideTimers();
    if (this.activeWorldEmbed) {
      this.activeWorldEmbed.destroy();
      this.activeWorldEmbed = null;
    }
  }

  stopSlideTour() {
    if (!this.tourRunning) return;
    this._clearSlideTimers();
    this.state.showFocus = false;
    this._renderPptStation(document.getElementById("lessonStage"));
  }

  _clearSlideTimers() {
    this.tourRunning = false;
    this.slideTourTimers.forEach((id) => window.clearTimeout(id));
    this.slideTourTimers = [];
  }

  goToStation(idx, { speak = false } = {}) {
    const safeIdx = Math.max(0, Math.min(FLAGSHIP_STATIONS.length - 1, idx));
    this.cleanup();
    this.app.tutorStage.stopSpeech();
    this.state.stationIdx = safeIdx;
    this.state.visitedStations.add(safeIdx);
    const st = FLAGSHIP_STATIONS[safeIdx];

    document.getElementById("chapterTitle").textContent = st.title;
    document.getElementById("chapterSubtitle").textContent = st.subtitle;
    document.getElementById("chapterClock").textContent = `第 ${safeIdx + 1} / ${FLAGSHIP_STATIONS.length} 站`;

    const stage = document.getElementById("lessonStage");
    stage.dataset.station = st.id;
    this.app.resetLessonScroll();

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
    if (this.app.state.experience !== "flagship" || e.defaultPrevented || e.altKey || e.ctrlKey || e.metaKey) return;
    if (e.target && ["INPUT", "TEXTAREA", "SELECT"].includes(e.target.tagName)) return;
    const st = FLAGSHIP_STATIONS[this.state.stationIdx];
    if (st?.id === "minigames" && ["1", "2", "3", "4"].includes(e.key)) {
      if (e.repeat) return;
      if (this.app.state.playing) this.app._stopAutoPlay();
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

  // The same five plates are used for quiet reading, guided explanations and notes.
  _renderPptStation(stage) {
    const { slideIdx, activeBulletIdx, teacherSlideIdx, slideLayoutMode, slideRenderMode } = this.state;
    const slide = FLAGSHIP_SLIDES[slideIdx];
    const active = slide.bullets[activeBulletIdx];
    const split = slideLayoutMode === "split";
    const illustrated = slideRenderMode === "image";
    const guided = this.tourRunning && slideIdx === teacherSlideIdx;
    const highlighted = this.state.showFocus && illustrated;
    const single = slideIdx === teacherSlideIdx;
    const mode = (name, label, current) => `<button type="button" data-ppt-render="${name}" aria-pressed="${current}">${label}</button>`;
    const bullet = (b, i, full) => `
      <button type="button" data-bullet-idx="${i}" aria-pressed="${i === activeBulletIdx && this.state.showFocus}">
        <span class="bullet-no">0${i + 1}</span><strong>${b.heading}</strong>
        ${full ? `<span>${b.detail}</span>` : ""}
      </button>`;

    this._paint(stage, `
      <div class="fs-ppt-shell">
        <div class="fs-ppt-toolbar">
          <div class="fs-view-picker" role="group" aria-label="课件视图">
            ${mode("image", "插画<span class=\"wide-view\">课件</span>", illustrated)}
            ${mode("card", "卡片<span class=\"wide-view\">精讲</span>", !illustrated)}
          </div>
          <button class="notes-btn" type="button" data-ppt-layout="${split ? "deck" : "split"}" aria-pressed="${split}" aria-label="${split ? "收起板书" : "课件与板书"}">
            ${icon("panel")}<span>${split ? "收起板书" : "板书"}</span>
          </button>
          <div class="fs-ppt-sync-note">
            ${single ? "" : `<button type="button" id="syncTeacherSlideBtn">${icon("again",16)} 跟上老师<span> · 第 ${teacherSlideIdx + 1} 页</span></button>`}
          </div>
          <a class="notes-btn" href="./assets/lesson.pptx" download="一杯水里的物理课.pptx" aria-label="下载可编辑课件" title="下载可编辑课件">${icon("download")}<span>课件</span></a>
          <button class="primary-action-btn" type="button" id="teachThisSlideBtn" aria-pressed="${guided}">
            ${icon(guided ? "pause" : "talk",19)}<span>${guided ? "暂停讲解" : "请老师讲<span class=\"wide-view\">这一页</span>"}</span>
          </button>
        </div>

        <div class="fs-ppt-stage-grid ${split ? "is-split" : ""}">
          <div class="fs-ppt-main-pane">
            ${illustrated ? `
              <article class="fs-slide-image-frame" data-slide="${slide.slideNo}">
                <img class="fs-slide-img" src="${slide.imageUrl}" alt="${slide.alt}" fetchpriority="high" />
                <div class="fs-slide-copy">
                  <p class="plate-chapter"><em>0${slide.slideNo}</em> ${slide.chapter}</p>
                  <h2>${slide.headline[0]}<br/>${slide.headline[1]}</h2>
                  <p class="plate-subtitle">${slide.subtitle}</p>
                  <p class="plate-formula">${slide.formula}</p>
                </div>
                ${highlighted ? `<div class="fs-spotlight-box" data-point="${activeBulletIdx}"><strong>${active.heading}</strong><span>${active.detail}</span></div>` : ""}
              </article>` : `
              <article class="fs-slide-card-surface">
                <div class="fs-card-copy">
                  <p class="plate-chapter"><em>0${slide.slideNo}</em> ${slide.chapter}</p>
                  <h2>${slide.title}</h2>
                  <div class="fs-spotlight-list">${slide.bullets.map((b,i) => bullet(b,i,true)).join("")}</div>
                </div>
                <img class="fs-card-plate" src="${slide.imageUrl}" alt="${slide.alt}" />
              </article>`}
          </div>
          ${split ? `<aside class="fs-ppt-notes-pane" aria-label="同步板书">
            <h3>同步板书</h3>
            <div class="fs-formula-box">${slide.formula}</div>
            <strong>${active.heading}</strong><p>${active.detail}</p>
            <p>${slide.keyTakeaway}</p>
            <button type="button" id="jumpBoardFromPpt">试试函数白板 ${icon("forward")}</button>
          </aside>` : ""}
        </div>

        <div class="fs-ppt-bullet-strip" aria-label="选择讲解要点">
          ${illustrated ? slide.bullets.map((b,i)=>bullet(b,i,false)).join("") : `<span class="fs-card-takeaway">${slide.keyTakeaway}</span>`}
          <button type="button" id="pptToGameBtn">进入实验室 ${icon("forward",17)}</button>
        </div>
        <div class="fs-ppt-footer">
          <button type="button" id="pptPrevSlideBtn" ${slideIdx === 0 ? "disabled" : ""} aria-label="上一页">${icon("left")}</button>
          <div class="fs-filmstrip" role="group" aria-label="五页课件缩略图">
            ${FLAGSHIP_SLIDES.map((s, i) => `
              <button type="button" class="fs-thumb-card" data-slide-idx="${i}" aria-pressed="${i === slideIdx}" title="${s.title}" aria-label="第 ${i+1} 页，${s.chapter}">
                <img src="${s.imageUrl}" alt="" />
                <span><em>0${i + 1}</em>${s.chapter}</span>
              </button>`).join("")}
          </div>
          <button type="button" id="pptNextSlideBtn" ${slideIdx === FLAGSHIP_SLIDES.length - 1 ? "disabled" : ""} aria-label="下一页">${icon("right")}</button>
        </div>
      </div>
    `);
    const turn = (idx) => {
      this._clearSlideTimers();
      this.app.tutorStage.stopSpeech();
      this.state.slideIdx = idx;
      this.state.viewedSlides.add(idx);
      this.state.activeBulletIdx = 0;
      this.state.showFocus = false;
      this.sound.play("tap");
      this._renderPptStation(stage);
    };
    stage.querySelectorAll("[data-slide-idx]").forEach(btn => {
      btn.onclick = () => turn(Number(btn.dataset.slideIdx));
    });
    stage.querySelector("#pptPrevSlideBtn").onclick = () => turn(slideIdx - 1);
    stage.querySelector("#pptNextSlideBtn").onclick = () => turn(slideIdx + 1);
    const sync = stage.querySelector("#syncTeacherSlideBtn");
    if (sync) sync.onclick = () => turn(this.state.teacherSlideIdx);
    stage.querySelector("[data-ppt-layout]").onclick = () => {
      this.state.slideLayoutMode = split ? "deck" : "split";
      this._renderPptStation(stage);
    };
    stage.querySelectorAll("[data-ppt-render]").forEach(btn => {
      btn.onclick = () => {
        this.state.slideRenderMode = btn.dataset.pptRender;
        this._renderPptStation(stage);
      };
    });
    stage.querySelectorAll("[data-bullet-idx]").forEach(btn => {
      btn.onclick = () => {
        this._clearSlideTimers();
        const bi = Number(btn.dataset.bulletIdx);
        this.state.showFocus = !this.state.showFocus || bi !== activeBulletIdx;
        this.state.activeBulletIdx = bi;
        this._renderPptStation(stage);
        if (this.state.showFocus) this.app.speakText(slide.bullets[bi].speech);
        else this.app.tutorStage.stopSpeech();
      };
    });
    stage.querySelector("#teachThisSlideBtn").onclick = () => {
      if (guided) {
        this._clearSlideTimers();
        this.app.tutorStage.stopSpeech();
        this.state.showFocus = false;
        this._renderPptStation(stage);
      } else this._runSlideGuidedTour(stage);
    };
    stage.querySelector("#pptToGameBtn").onclick = () => this.goToStation(2, {speak:true});
    const board = stage.querySelector("#jumpBoardFromPpt");
    if (board) board.onclick = () => this.goToStation(1, {speak:true});
  }

  _runSlideGuidedTour(stage) {
    this._clearSlideTimers();
    this.tourRunning = true;
    this.state.teacherSlideIdx = this.state.slideIdx;
    const slide = FLAGSHIP_SLIDES[this.state.slideIdx];
    const advance = (index) => {
      if (!this.tourRunning) return;
      if (index === slide.bullets.length) {
        this.tourRunning = false;
        this.state.showFocus = false;
        this._renderPptStation(stage);
        return;
      }
      this.state.activeBulletIdx = index;
      this.state.showFocus = true;
      this._renderPptStation(stage);
      this.app.speakText(slide.bullets[index].speech, {
        onEnd: () => {
          this.slideTourTimers.push(window.setTimeout(() => advance(index + 1), 350));
        },
      });
    };
    this.sound.play("ok");
    advance(0);
  }

  _renderBoardStation(stage) {
    this.disposeBoard = mountDampingLab(stage, this.state, {
      speak: text => this.app.speakText(text),
      enter: () => this.goToStation(2, {speak:true}),
    });
  }

  _renderGameWorldStation(stage) {
    this.activeWorldEmbed?.destroy();
    const world = FLAGSHIP_WORLDS[this.state.worldIdx];
    const completed = this.worldProgress[this.state.worldIdx];
    const current = this.selectedBeats[this.state.worldIdx];
    this._paint(stage, `
      <div class="fs-gw-shell">
        <div class="station-heading">
          <h2>${world.title}</h2>
          <div class="fs-seg-group" role="group" aria-label="切换实验">
            ${FLAGSHIP_WORLDS.map((w, i) => `
              <button type="button" aria-pressed="${i === this.state.worldIdx}" data-world-idx="${i}">
                ${w.archetypeLabel}${this.state.clearedWorlds.has(w.id) ? icon("check",15) : ""}
              </button>`).join("")}
          </div>
        </div>
        <div class="fs-gw-tools">
          <div class="fs-beat-rail" id="gwBeatRail" aria-label="关卡">
            ${world.beats.map((b,i) => `
              <button type="button" data-beat-idx="${i}" aria-pressed="${i===current}" class="${completed.has(i) ? "is-done" : ""}">
                <em>0${i+1}</em> ${b.label}
              </button>`).join("")}
          </div>
          <div class="fs-style-bar" role="radiogroup" aria-label="切换画风">
            ${STYLE_PACK_LIST.map(sp => `
              <button type="button" role="radio" data-style-id="${sp.id}" aria-checked="${sp.id === this.state.styleId}">
                ${sp.labelZh}
              </button>`).join("")}
          </div>
          <button type="button" id="gwResetBtn" title="重置当前关卡" aria-label="重置当前关卡">${icon("again",17)} 重置</button>
        </div>
        <div id="gwEmbedMount" class="fs-gw-mount"></div>
      </div>
    `);
    const refresh = (idx) => {
      this.selectedBeats[this.state.worldIdx] = idx;
      for (const el of stage.querySelectorAll("[data-beat-idx]")) {
        const i = Number(el.dataset.beatIdx);
        el.setAttribute("aria-pressed", String(i===idx));
        el.classList.toggle("is-done", completed.has(i));
      }
    };
    this.activeWorldEmbed = new GameWorldEmbed(stage.querySelector("#gwEmbedMount"), world, {
      styleId: this.state.styleId,
      completedBeats: completed,
      soundCue: kind => this.sound.play(kind),
      onEvent: evt => {
        if (evt.type === "beat_select") refresh(evt.beatIdx);
        if (evt.type === "world_clear" || evt.type === "beat_clear") {
          refresh(evt.beatIdx);
          if (evt.type === "world_clear") {
            this.state.clearedWorlds.add(world.id);
            const tab = stage.querySelector("[data-world-idx][aria-pressed=true]");
            if (!tab.querySelector("svg")) tab.insertAdjacentHTML("beforeend", icon("check",15));
          }
          this.app.speakText(evt.message, {clipSlot:"react_celebrate"});
        } else if (evt.type === "coach") {
          this.app.speakText(evt.message, {clipSlot:"think_chin"});
        }
      },
    });
    if (current) this.activeWorldEmbed.selectBeat(current);
    stage.querySelectorAll("[data-world-idx]").forEach(btn => {
      btn.onclick = () => {
        if (this.state.worldIdx === Number(btn.dataset.worldIdx)) return;
        this.state.worldIdx = Number(btn.dataset.worldIdx);
        this.sound.play("tap");
        this._renderGameWorldStation(stage);
        this.app.speakText(FLAGSHIP_WORLDS[this.state.worldIdx].summary);
      };
    });
    stage.querySelectorAll("[data-beat-idx]").forEach(btn => {
      btn.onclick = () => this.activeWorldEmbed.selectBeat(Number(btn.dataset.beatIdx));
    });
    const styles = [...stage.querySelectorAll("[data-style-id]")];
    styles.forEach((btn,i) => {
      btn.onclick = () => {
        this.state.styleId = btn.dataset.styleId;
        this.activeWorldEmbed.setStyle(this.state.styleId);
        styles.forEach(el => el.setAttribute("aria-checked", String(el === btn)));
      };
      btn.onkeydown = event => {
        if (!["ArrowLeft","ArrowRight"].includes(event.key)) return;
        event.preventDefault();
        const next = styles[(i + (event.key === "ArrowRight" ? 1 : -1) + styles.length) % styles.length];
        next.focus();
        next.click();
      };
    });
    stage.querySelector("#gwResetBtn").onclick = () => this.activeWorldEmbed.restart();
  }

  _renderMiniGamesStation(stage) {
    const cm = FLAGSHIP_MINIGAMES.conceptMatch;
    const se = FLAGSHIP_MINIGAMES.spotError;
    const isMatch = this.state.miniTab === "conceptMatch";
    const matchDone = this.state.matchedPairs.size === cm.left.length;
    const wires = cm.left.map(({id},i) => {
      if (!this.state.matchedPairs.has(id)) return "";
      const from = i * 25 + 12.5;
      const to = cm.right.findIndex(r=>r.match===id) * 25 + 12.5;
      return `<path d="M0 ${from} C54 ${from} 46 ${to} 100 ${to}" class="${id === this.state.lastMatch ? "new-pair" : ""}" vector-effect="non-scaling-stroke"/>`;
    }).join("");
    this._paint(stage, `
      <div class="fs-mini-shell">
        <div class="station-heading">
          <h2>${isMatch ? "把概念和原理连起来" : "找出两处推理错误"}</h2>
          <div class="fs-seg-group" role="group" aria-label="练习方式">
            <button type="button" aria-pressed="${isMatch}" data-mini-tab="conceptMatch">概念配对 ${matchDone ? icon("check",14) : ""}</button>
            <button type="button" aria-pressed="${!isMatch}" data-mini-tab="spotError">火眼找错 ${this.state.spotCleared ? icon("check",14) : ""}</button>
          </div>
        </div>
        <div class="fs-mini-head">
          <p>${isMatch ? cm.instruction : se.instruction}</p>
          <div class="fs-combo-readout">连击 <strong>×${this.state.miniCombo}</strong> 最高 <strong>×${this.state.miniBestCombo}</strong></div>
        </div>
        ${isMatch ? `
          <div class="fs-match-grid">
            <div class="fs-match-col">
              ${cm.left.map((item,idx) => {
                const matched = this.state.matchedPairs.has(item.id);
                return `<button type="button" class="fs-match-card ${matched ? "is-matched" : ""}" aria-pressed="${this.state.selectedLeftId === item.id}" data-match-left="${item.id}" ${matched ? "disabled" : ""}>
                  <span class="fs-key-hint">${matched ? icon("check") : "0"+(idx+1)}</span>
                  <span class="match-content"><strong>${item.label}</strong><small>${item.hint}</small></span>
                </button>`;
              }).join("")}
            </div>
            <svg class="match-links" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">${wires}</svg>
            <div class="fs-match-col">
              ${cm.right.map(item => {
                const matched = this.state.matchedPairs.has(item.match);
                return `<button type="button" class="fs-match-card is-right ${matched ? "is-matched" : ""}" data-match-right="${item.id}" ${matched ? "disabled" : ""}>
                  <span>${item.label}</span>
                </button>`;
              }).join("")}
            </div>
          </div>` : `
          <div class="fs-spot-list">
            ${se.steps.map((item,i) => {
              const picked = this.state.spotPicked.has(item.id);
              return `<button type="button" class="fs-spot-card ${picked ? (item.isError ? "is-caught" : "is-safe-picked") : ""}" data-spot-id="${item.id}" ${picked ? "disabled" : ""}>
                <span class="fs-key-hint">0${i+1}</span>
                <span class="fs-spot-body">${item.text}
                  ${picked ? `<small>${item.isError ? "发现错误" : "这一步正确"} · ${item.feedback}</small>` : ""}
                </span>
              </button>`;
            }).join("")}
          </div>`}
        <div class="fs-mini-footer">
          <button type="button" class="reset" id="resetMiniBtn">${icon("again",16)} 重玩</button>
          <div class="fs-mini-feedback" role="status" data-kind="${this.state.miniFeedbackKind}">${this.state.miniFeedback}</div>
          <button type="button" class="secondary-action-btn" id="miniNextBtn">
            ${isMatch && matchDone ? "挑战找错" : "去选导师"} ${icon("forward",16)}
          </button>
        </div>
      </div>
    `);
    this.state.lastMatch = null;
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
          this.state.miniFeedback = "先选左边的概念，可以直接按数字键 1 到 4。";
          this.state.miniFeedbackKind = "info";
          this._renderMiniGamesStation(stage);
          return;
        }
        if (right.match === this.state.selectedLeftId) {
          this.state.lastMatch = this.state.selectedLeftId;
          this.state.matchedPairs.add(this.state.selectedLeftId);
          this.state.selectedLeftId = null;
          this.state.miniCombo += 1;
          this.state.miniBestCombo = Math.max(this.state.miniBestCombo, this.state.miniCombo);
          const allDone = this.state.matchedPairs.size >= cm.left.length;
          this.state.miniFeedback = allDone
            ? `四组都配对成功了，接下来试试找错。`
            : `配对成功。${cm.left.find(item => item.id === right.match).label}，${right.label}。`;
          this.state.miniFeedbackKind = "ok";
          this.sound.play(allDone ? "win" : "ok");
          this.app.speakText(this.state.miniFeedback, { clipSlot: allDone ? "react_celebrate" : "speak_explain_a" });
        } else {
          this.state.miniCombo = 0;
          this.state.miniFeedback = "还没对上。读一读左侧的提示，再选一次。";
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
      this.state.miniCombo = 0;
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
    if (!step || this.state.spotPicked.has(stepId)) return;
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

  _renderRosterStation(stage) {
    const {rosterFilter,previewTutorId} = this.state;
    const live = this.app.tutorStage.currentTutor;
    const preview = ALL_19_TUTORS.find(t=>t.id === (previewTutorId || live.id)) || ALL_19_TUTORS[0];
    const filters = [["all","全部"], ["hd25d","立体动态"], ["hd720","高清动态"], ["sd576","轻量动态"], ["puppet","绘本伙伴"]];
    const filtered = ALL_19_TUTORS.filter(t => rosterFilter==="all" || t.tier===rosterFilter);
    this._paint(stage, `
      <div class="fs-roster-shell">
        <div class="station-heading">
          <h2>下一堂，跟谁学？</h2>
          <div class="fs-seg-group" role="group" aria-label="按导师类型筛选">
            ${filters.map(([id,label]) => `<button type="button" data-rfilter="${id}" aria-pressed="${rosterFilter===id}">${label}</button>`).join("")}
          </div>
        </div>
        <div class="fs-roster-preview-bar">
          <img src="${preview.thumb}" alt="" />
          <div>
            <strong>${preview.name}</strong><span>${preview.role}</span>
            <p>${preview.greeting}</p>
          </div>
          <small>${preview.live ? "正在陪你上课" : "形象预览 · 本地版可选"}</small>
        </div>
        <div class="fs-roster-grid">
          ${filtered.map(t => `
            <button type="button" class="fs-tutor-card" data-roster-tutor="${t.id}" aria-pressed="${preview.id === t.id}" title="${t.name} · ${t.role} · ${t.tierLabel}">
              <img src="${t.thumb}" alt="" loading="lazy" />
              <span class="fs-tutor-name">${t.name}</span>
              ${t.live ? `<span class="live-tutor" aria-label="可切换动态导师">${icon("play",10)}</span>` : ""}
            </button>`).join("")}
        </div>
      </div>
    `);
    stage.querySelectorAll("[data-rfilter]").forEach(btn => {
      btn.onclick = () => {
        this.state.rosterFilter = btn.dataset.rfilter;
        this.sound.play("tap");
        this._renderRosterStation(stage);
      };
    });
    stage.querySelectorAll("[data-roster-tutor]").forEach(btn => {
      btn.onclick = async () => {
        const tutor = ALL_19_TUTORS.find(t => t.id === btn.dataset.rosterTutor);
        this.state.previewTutorId = tutor.id;
        this.state.triedTutors.add(tutor.id);
        this.sound.play("tap");
        if (tutor.live) {
          await this.app.selectTutor(tutor.id);
          if (this.app.state.experience !== "flagship" || this.state.stationIdx !== 4 || this.state.previewTutorId !== tutor.id) return;
        } else {
          this.app.tutorStage.stopSpeech();
          this._renderRosterStation(stage);
        }
        this.app.speakText(tutor.greeting, {
          clipSlot: tutor.live ? "greet_wave" : "speak_explain_a",
          speaker: tutor.live ? tutor.name + " · " + tutor.role : tutor.name + " · 人设预览",
        });
      };
    });
  }

  _renderSummaryStation(stage) {
    const { viewedSlides, clearedWorlds, boardInteracted, matchedPairs, spotCleared, miniBestCombo, triedTutors } = this.state;
    const records = [
      [0, "课件精讲", `读过 ${viewedSlides.size} / 5 页`],
      [1, "阻尼实验", boardInteracted ? "已调节曲线" : "还没尝试"],
      [2, "互动游戏", `通过 ${clearedWorlds.size} / 2 个实验`],
      [3, "随堂闯关", `配对 ${matchedPairs.size} / 4 · 找错${spotCleared ? "通过" : "未完成"} · 最高连击 ${miniBestCombo}`],
      [4, "导师画廊", `见过 ${triedTutors.size} / 19 位`],
    ];
    this._paint(stage, `
      <div class="fs-summary-shell">
        <div class="fs-summary-hero">
          <h2>再看这杯水</h2>
          <p>如果关掉加热板，温度计的读数会怎样变化？</p>
        </div>
        <div class="summary-heading"><h3>这次试课的足迹</h3><span>点击任意一行，回到那一站</span></div>
        <div class="fs-summary-records">
          ${records.map(([idx,title,value]) => `
            <button type="button" data-return="${idx}">
              <span><em>0${idx+1}</em>${title}</span><span>${value}</span>${icon("forward",16)}
            </button>`).join("")}
        </div>
        <div class="fs-summary-cta-row">
          <a class="secondary-action-btn" href="https://github.com/Johnson-Durui/Companion-Space" target="_blank" rel="noopener noreferrer">用自己的教材上课 ${icon("link")}</a>
          <button type="button" class="primary-action-btn" id="switchToRoboticsCta" ${document.getElementById("expRoboticsBtn").disabled ? "disabled" : ""}>
            机器人启蒙课 ${icon("forward")}
          </button>
        </div>
      </div>
    `);
    stage.querySelectorAll("[data-return]").forEach(btn => {
      btn.onclick = () => this.goToStation(Number(btn.dataset.return));
    });
    stage.querySelector("#switchToRoboticsCta").onclick = () => this.app.setExperience("robotics");
  }
}
