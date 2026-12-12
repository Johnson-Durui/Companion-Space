import { icon } from "./icons.js";
import { TutorStage } from "./tutor-stage.js";
import { FlagshipController } from "./flagship-controller.js";
import { FLAGSHIP_STATIONS } from "./flagship-data.js";
import { renderBoboSvg, renderCustomRobotSvg, renderTrueFalseVisual } from "./bobo-svg.js";
import {
  ALL_SEVEN_SUBJECTS,
  BLUEPRINT_PARTS,
  BUILDER_CATALOG,
  CHAPTERS,
  EXACT_DRILLS,
  KNOWLEDGE_TREE_ITEMS,
  MAZE_LEVELS,
  PIXEL_COLOR_NAMES,
  PIXEL_COLORS,
  PIXEL_PICS,
  QUICK_MODE_INDICES,
  QUIZ_QUESTIONS,
  ROBOT_POWERS,
  TRUE_FALSE_CARDS,
} from "./lesson-data.js";

const $ = (id) => document.getElementById(id);
const stageIcons = ["book", "board", "game", "quiz", "people", "recap"];

function formatClock(minutes) {
  const totalSec = Math.round(minutes * 60);
  const mm = String(Math.floor(totalSec / 60)).padStart(2, "0");
  const ss = String(totalSec % 60).padStart(2, "0");
  return `${mm}:${ss}`;
}

class RoboticsDemoApp {
  constructor() {
    this.audioMap = {};
    this.tutorStage = new TutorStage({
      frame: $("tutorStageFrame"),
      poster: $("tutorPoster"),
      videoA: $("tutorVideoA"),
      videoB: $("tutorVideoB"),
      canvas: $("tutorMouthCanvas"),
      nameEl: $("tutorName"),
      roleEl: $("tutorRole"),
      waveEl: $("speechWave"),
    });

    this.state = {
      experience: "flagship", // "flagship" | "robotics"
      mode: "full", // "full" | "quick"
      chapterIdx: 0,
      visited: new Set([0]),
      energy: 1,
      playing: false,
      muted: false,
      speed: 1,
      lastClipKey: "ch01_intro",
      lastCustomText: "",

      // Interactive per-chapter states
      boboAwake: false,
      pickedGuesses: new Set(),

      tfIndex: 0,
      tfDone: {}, // idx -> { vote, correct }

      lesson1Step: 0,
      revealedPowers: new Set(),

      checkedParts: new Set(),
      activePartId: "eye",

      lesson2Step: 0,

      pixelPicIdx: 0,
      paintedDigits: [new Set(), new Set()],
      countedCells: [new Set(), new Set()],
      pixelSolved: [false, false],

      exactRound: 0,
      exactMode: "vague", // "vague" | "exact" | "mini"
      exactDizzy: false,
      miniStep: -1,

      lesson3Step: 0,
      shoePicked: [],
      shoeStatus: "",

      mazeLvl: 0,
      mazeProg: [],
      mazePos: [0, 1],
      mazeTrail: [],
      mazeRunning: false,
      mazeActiveStep: -1,
      mazeBumpStep: -1,
      mazeStatus: "",
      mazeSolved: [false, false, false],

      robotCfg: {
        head: "cam",
        body: "box",
        move: "wheel",
        tool: "claw",
        colorHex: "#2E8BFF",
        colorName: "天空蓝",
        name: "闪电号",
        launched: false,
      },

      quizIdx: 0,
      quizSolved: new Set(),
      quizWrongChoice: null,
      quizFeedback: "",

      treeLit: new Set([0]),

      chargedFull: false,
      certStudentName: "一年级（1）班 小小工程师",
    };

    this.autoTimer = null;
    this.mazeTimers = [];
    this.flagship = new FlagshipController(this);
  }

  async init() {
    document.querySelectorAll("[data-icon]").forEach(el => {
      el.innerHTML = icon(el.dataset.icon);
    });
    const [audio] = await Promise.all([
      fetch("./assets/audio-manifest.json").then(res => res.ok ? res.json() : null).catch(() => null),
      this.tutorStage.init("jimingge"),
    ]);
    this.audioMap = audio || {};
    if (!audio) {
      $("expRoboticsBtn").disabled = true;
      $("expRoboticsBtn").title = "机器人课音频清单加载失败，请刷新重试";
      $("expRoboticsBtn").textContent = "机器人课暂不可用";
    }

    this._buildEnergyMeter();
    this._bindGlobalEvents();
    this.setExperience("flagship", { speak: false });
    this._openLessonLocation();

    // Expose read/control helper for visual verification & showcase recording
    window.__demoApi = {
      setExperience: (exp) => this.setExperience(exp, { speak: false }),
      goToFlagshipStation: (idx, opts) => {
        if (this.state.experience !== "flagship") this.setExperience("flagship", { speak: false });
        this.flagship.goToStation(idx, opts || { speak: false });
      },
      goToChapter: (idx, opts) => {
        if (this.state.experience !== "robotics") this.setExperience("robotics", { speak: false });
        this.goToChapter(idx, opts);
      },
      selectTutor: (id) => this.selectTutor(id),
      setMode: (mode) => this.setMode(mode),
      wakeBobo: () => this._wakeBobo(),
      paintAllPixels: () => this._autoPaintDemoPixels(),
      runOptimalMaze: () => this._runOptimalMazeDemo(),
      answerCurrentQuiz: (optIdx) => this._handleQuizOption(optIdx),
      chargeGraduation: () => this._chargeFullEnergy(),
      getState: () => ({
        experience: this.state.experience,
        flagshipStationIdx: this.flagship.state.stationIdx,
        mode: this.state.mode,
        chapterIdx: this.state.chapterIdx,
        tutor: this.tutorStage.currentTutor?.id,
        energy: this.state.energy,
        playing: this.state.playing,
      }),
    };
  }

  _openLessonLocation() {
    const id = location.hash.slice(1);
    const idx = FLAGSHIP_STATIONS.findIndex(item => item.id === id);
    if (id === "robotics" && !$("expRoboticsBtn").disabled) {
      this.setExperience("robotics");
    } else if (idx > 0) {
      this.flagship.goToStation(idx);
    }
  }

  _toggleFocus() {
    const on = document.documentElement.classList.toggle("focus-mode");
    $("focusBtn").setAttribute("aria-pressed", String(on));
    $("focusBtn").title = on ? "退出专注（Esc）" : "专注模式（F）";
    $("focusBtn").innerHTML = icon(on ? "shrink" : "focus");
  }

  setExperience(exp, { speak = false } = {}) {
    const nextExp = exp === "robotics" ? "robotics" : "flagship";
    this._stopAutoPlay();
    this.flagship.cleanup();
    this._clearMazeTimers();
    this.toggleDrawer(false);
    this.tutorStage.stopSpeech(false);

    // Clear any temporary non-live tutor preview theme overrides
    document.documentElement.style.removeProperty("--accent");
    document.documentElement.style.removeProperty("--accent-strong");
    document.documentElement.style.removeProperty("--accent-soft");

    this.state.experience = nextExp;
    $("lessonStage").removeAttribute("data-station");
    document.title = (nextExp === "flagship" ? "一杯水里的物理课" : "机器人启蒙课") + " · 伴学空间";
    document.documentElement.setAttribute("data-experience", nextExp);
    $("expFlagshipBtn").classList.toggle("is-active", nextExp === "flagship");
    $("expFlagshipBtn").setAttribute("aria-pressed", String(nextExp === "flagship"));
    $("expRoboticsBtn").classList.toggle("is-active", nextExp === "robotics");
    $("expRoboticsBtn").setAttribute("aria-pressed", String(nextExp === "robotics"));
    $("roboticsTools").hidden = nextExp !== "robotics";

    this._buildTimelineDots();
    if (nextExp === "flagship") {
      $("jumpMapBtn").textContent = "19 位导师";
      this.flagship.goToStation(this.flagship.state.stationIdx, { speak });
    } else {
      $("jumpMapBtn").textContent = "任务地图";
      this.goToChapter(this.state.chapterIdx, { speak });
    }
  }

  _buildEnergyMeter() {
    const wrap = $("energyCells");
    wrap.innerHTML = "";
    for (let i = 0; i < 10; i++) {
      const cell = document.createElement("span");
      cell.className = "energy-cell";
      wrap.appendChild(cell);
    }
    this._renderEnergy();
  }

  _renderEnergy() {
    const cells = $("energyCells").children;
    const n = this.state.energy;
    for (let i = 0; i < cells.length; i++) {
      cells[i].classList.toggle("is-filled", i < n);
      cells[i].classList.toggle("is-full", n >= 10 && i < n);
    }
    $("energyCount").textContent = `${n}/10`;
  }

  _bumpEnergy(target) {
    if (target > this.state.energy) {
      this.state.energy = Math.min(10, target);
      this._renderEnergy();
    }
  }

  _buildTimelineDots() {
    const wrap = $("chapterDots");
    wrap.innerHTML = "";
    const scrubber = $("timelineScrubber");
    if (this.state.experience === "flagship") {
      scrubber.max = String(FLAGSHIP_STATIONS.length - 1);
      FLAGSHIP_STATIONS.forEach((st, i) => {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "chapter-dot is-labeled";
        btn.innerHTML = icon(stageIcons[i],20) + '<span class="wide-label">' + st.shortLabel + '</span><span class="short-label">' + st.mobile + '</span>';
        btn.title = `${i + 1}. ${st.title}`;
        btn.setAttribute("aria-label", btn.title);
        btn.addEventListener("click", () => {
          this._stopAutoPlay();
          this.flagship.goToStation(i, { speak: true });
        });
        wrap.appendChild(btn);
      });
      return;
    }

    scrubber.max = String(CHAPTERS.length - 1);
    CHAPTERS.forEach((ch) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "chapter-dot";
      btn.textContent = String(ch.index + 1);
      btn.title = `${ch.index + 1}. ${ch.title}（${ch.timeLabel}）`;
      btn.setAttribute("aria-label", btn.title);
      btn.addEventListener("click", () => {
        this._stopAutoPlay();
        this.goToChapter(ch.index, { speak: true });
      });
      wrap.appendChild(btn);
    });
  }

  _updateTimelineUI() {
    if (this.state.experience === "flagship") {
      const idx = this.flagship.state.stationIdx;
      const st = FLAGSHIP_STATIONS[idx];
      $("timelineScrubber").value = String(idx);
      $("timelineScrubber").style.setProperty("--progress", (100 * idx / (FLAGSHIP_STATIONS.length - 1)) + "%");
      $("chapterIndexLabel").textContent = `${idx + 1} / ${FLAGSHIP_STATIONS.length}`;
      $("prevChapterBtn").disabled = idx === 0;
      $("nextChapterBtn").disabled = idx === FLAGSHIP_STATIONS.length - 1;
      $("timelineNow").textContent = `第 ${idx + 1} 站 · ${st.shortLabel}`;
      $("timelineModeHint").textContent = "点击章节切换，左右方向键翻站";
      const dots = $("chapterDots").children;
      FLAGSHIP_STATIONS.forEach((_, i) => {
        const dot = dots[i];
        if (!dot) return;
        dot.classList.toggle("is-current", i === idx);
        dot.classList.toggle("is-visited", this.flagship.state.visitedStations.has(i));
        dot.setAttribute("aria-current", i === idx ? "step" : "false");
        dot.classList.remove("is-dimmed");
      });
      return;
    }

    const ch = CHAPTERS[this.state.chapterIdx];
    $("timelineScrubber").value = String(this.state.chapterIdx);
    $("timelineScrubber").style.setProperty("--progress", (100 * this.state.chapterIdx / (CHAPTERS.length - 1)) + "%");
    $("chapterIndexLabel").textContent = `${this.state.chapterIdx + 1} / ${CHAPTERS.length}`;
    $("prevChapterBtn").disabled = this.state.chapterIdx === 0;
    $("nextChapterBtn").disabled = this.state.chapterIdx === CHAPTERS.length - 1;

    if (this.state.mode === "quick") {
      const qPos = QUICK_MODE_INDICES.indexOf(this.state.chapterIdx);
      const qNum = qPos >= 0 ? qPos + 1 : 1;
      $("timelineNow").textContent = `速览 ${qNum} / ${QUICK_MODE_INDICES.length} · 原课 ${formatClock(ch.startMin)}`;
      $("timelineModeHint").textContent = "3分钟精华速览模式 · 自动串讲 6 个高光互动站";
    } else {
      $("timelineNow").textContent = `${formatClock(ch.startMin)} / 40:00`;
      $("timelineModeHint").textContent = "40分钟完整课堂 · 点击任意进度点即可跳转";
    }

    const dots = $("chapterDots").children;
    CHAPTERS.forEach((item, i) => {
      const dot = dots[i];
      if (!dot) return;
      dot.classList.toggle("is-current", i === this.state.chapterIdx);
      dot.classList.toggle("is-visited", this.state.visited.has(i));
      dot.setAttribute("aria-current", i === this.state.chapterIdx ? "step" : "false");
      dot.classList.toggle("is-dimmed", this.state.mode === "quick" && !QUICK_MODE_INDICES.includes(i));
    });
  }

  _bindGlobalEvents() {
    $("focusBtn").addEventListener("click", () => this._toggleFocus());
    // A learner taking over must not be sent to the next station by a running tour.
    const takeControl = () => {
      if (this.state.playing) this._stopAutoPlay();
    };
    $("lessonStage").addEventListener("click", takeControl, true);
    $("lessonStage").addEventListener("input", takeControl, true);
    $("replayVoiceBtn").addEventListener("click", takeControl);
    $("expFlagshipBtn").addEventListener("click", () => this.setExperience("flagship", { speak: false }));
    $("expRoboticsBtn").addEventListener("click", () => this.setExperience("robotics", { speak: false }));
    $("modeFullBtn").addEventListener("click", () => this.setMode("full"));
    $("modeQuickBtn").addEventListener("click", () => this.setMode("quick"));

    document.querySelectorAll(".tutor-opt").forEach((btn) => {
      btn.addEventListener("click", () => this.selectTutor(btn.dataset.tutor));
    });

    $("playPauseBtn").addEventListener("click", () => {
      if (this.state.playing) {
        this._stopAutoPlay();
      } else {
        this._startAutoPlay();
      }
    });

    $("prevChapterBtn").addEventListener("click", () => {
      this._stopAutoPlay();
      this._stepChapter(-1);
    });

    $("nextChapterBtn").addEventListener("click", () => {
      this._stopAutoPlay();
      this._stepChapter(1);
    });

    $("timelineScrubber").addEventListener("input", (e) => {
      this._stopAutoPlay();
      const idx = Number(e.target.value);
      if (this.state.experience === "flagship") this.flagship.goToStation(idx, { speak: true });
      else this.goToChapter(idx, { speak: true });
    });

    $("speedSelect").addEventListener("change", (e) => {
      this.state.speed = Number(e.target.value) || 1;
      this.tutorStage.setPlaybackRate(this.state.speed);
    });

    $("muteBtn").addEventListener("click", () => {
      this.state.muted = !this.state.muted;
      this.tutorStage.setMuted(this.state.muted);
      $("muteBtn").setAttribute("aria-pressed", String(this.state.muted));
      $("muteIcon").innerHTML = icon(this.state.muted ? "muted" : "volume");
    });

    $("replayVoiceBtn").addEventListener("click", () => {
      this.flagship.stopSlideTour();
      if (this.state.lastClipKey && this.audioMap[this.state.lastClipKey]) {
        this.speak(this.state.lastClipKey);
      } else if (this.state.lastCustomText) {
        this.speakText(this.state.lastCustomText);
      }
    });

    $("jumpMapBtn").addEventListener("click", () => {
      this._stopAutoPlay();
      if (this.state.experience === "flagship") this.flagship.goToStation(4, { speak: true });
      else this.goToChapter(1, { speak: true });
    });

    // Script Drawer
    const toggleDrawer = this.toggleDrawer = (open) => {
      const drawer = $("scriptDrawer");
      const isOpen = open ?? !drawer.classList.contains("is-open");
      const wasOpen = drawer.classList.contains("is-open");
      drawer.inert = !isOpen;
      drawer.classList.toggle("is-open", isOpen);
      if (isOpen) $("closeDrawerBtn").focus();
      else if (wasOpen) $("scriptDrawerBtn").focus();
      drawer.setAttribute("aria-hidden", String(!isOpen));
      $("scriptDrawerBtn").setAttribute("aria-expanded", String(isOpen));
    };
    $("scriptDrawerBtn").addEventListener("click", () => toggleDrawer());
    $("closeDrawerBtn").addEventListener("click", () => toggleDrawer(false));

    // Classroom Chant Overlay
    const showChant = () => {
      this._stopAutoPlay();
      $("chantOverlay").hidden = false;
      $("mainStage").inert = true;
      document.querySelector(".control-dock").inert = true;
      document.querySelector(".topbar").inert = true;
      $("closeChantBtn").focus();
      this.speak("ch01_chant", { clipSlot: "greet_wave", speaker: "课堂口令" });
    };
    const hideChant = () => {
      if ($("chantOverlay").hidden) return;
      $("chantOverlay").hidden = true;
      $("mainStage").inert = false;
      document.querySelector(".control-dock").inert = false;
      document.querySelector(".topbar").inert = false;
      $("chantBtn").focus();
    };
    $("chantBtn").addEventListener("click", showChant);
    $("closeChantBtn").addEventListener("click", hideChant);
    $("chantOverlay").addEventListener("click", (e) => {
      if (e.target === $("chantOverlay")) hideChant();
    });

    // Keyboard Shortcuts
    window.addEventListener("keydown", (e) => {
      if (e.target && ["INPUT", "TEXTAREA", "SELECT"].includes(e.target.tagName)) return;
      if (e.defaultPrevented || e.ctrlKey || e.altKey || e.metaKey) return;
      if (e.key === "Escape") {
        if (!$("chantOverlay").hidden) hideChant();
        else if (!$("scriptDrawer").inert) toggleDrawer(false);
        else if (document.documentElement.classList.contains("focus-mode")) this._toggleFocus();
      } else if (!$("chantOverlay").hidden || !$("scriptDrawer").inert) {
        return;
      } else if (e.key.toLowerCase() === "f") {
        this._toggleFocus();
      } else if (e.key === "ArrowRight") {
        this._stopAutoPlay();
        this._stepChapter(1);
      } else if (e.key === "ArrowLeft") {
        this._stopAutoPlay();
        this._stepChapter(-1);
      } else if (e.key === " " && !e.target.closest("button, a, [role=button]")) {
        e.preventDefault();
        if (this.state.playing) this._stopAutoPlay();
        else this._startAutoPlay();
      }
    });
  }

  async selectTutor(id) {
    this._stopAutoPlay();
    this.flagship.stopSlideTour();
    document.documentElement.style.removeProperty("--accent");
    document.documentElement.style.removeProperty("--accent-strong");
    document.documentElement.style.removeProperty("--accent-soft");
    const tutor = await this.tutorStage.selectTutor(id);
    if (!tutor || tutor !== this.tutorStage.currentTutor) return;
    this.flagship.state.triedTutors.add(tutor.id);
    this.flagship.state.previewTutorId = tutor.id;
    document.querySelectorAll(".tutor-opt").forEach((btn) => {
      const active = btn.dataset.tutor === tutor.id;
      btn.classList.toggle("is-active", active);
      btn.setAttribute("aria-pressed", String(active));
    });
    this.tutorStage.setClip("greet_wave", { oneShot: true });
    this.state.lastClipKey = "";
    this.state.lastCustomText = tutor.greeting;
    this._updateSubtitle(`${tutor.name} · ${tutor.title}`, tutor.greeting);
    if (this.state.experience === "flagship" && FLAGSHIP_STATIONS[this.flagship.state.stationIdx]?.id === "roster") {
      this.flagship._renderRosterStation($("lessonStage"));
    }
  }

  setMode(mode) {
    this._stopAutoPlay();
    this.state.mode = mode;
    $("modeFullBtn").classList.toggle("is-active", mode === "full");
    $("modeFullBtn").setAttribute("aria-selected", String(mode === "full"));
    $("modeQuickBtn").classList.toggle("is-active", mode === "quick");
    $("modeQuickBtn").setAttribute("aria-selected", String(mode === "quick"));

    if (mode === "quick" && !QUICK_MODE_INDICES.includes(this.state.chapterIdx)) {
      this.goToChapter(QUICK_MODE_INDICES[0], { speak: false });
    } else {
      this._updateTimelineUI();
    }
  }

  _stepChapter(delta) {
    if (this.state.experience === "flagship") {
      const next = Math.max(0, Math.min(FLAGSHIP_STATIONS.length - 1, this.flagship.state.stationIdx + delta));
      this.flagship.goToStation(next, { speak: true });
      return;
    }
    if (this.state.mode === "quick") {
      const curPos = QUICK_MODE_INDICES.indexOf(this.state.chapterIdx);
      const nextPos = Math.max(0, Math.min(QUICK_MODE_INDICES.length - 1, (curPos >= 0 ? curPos : 0) + delta));
      this.goToChapter(QUICK_MODE_INDICES[nextPos], { speak: true });
    } else {
      const next = Math.max(0, Math.min(CHAPTERS.length - 1, this.state.chapterIdx + delta));
      this.goToChapter(next, { speak: true });
    }
  }

  _startAutoPlay() {
    this.flagship.stopSlideTour();
    this.state.playing = true;
    this._updatePlayBtn();
    this._runGuidedBeat();
  }

  _stopAutoPlay() {
    this.state.playing = false;
    if (this.autoTimer) {
      window.clearTimeout(this.autoTimer);
      this.autoTimer = null;
    }
    this.tutorStage.stopSpeech(true);
    this._updatePlayBtn();
  }

  _updatePlayBtn() {
    $("playPauseBtn").setAttribute("aria-pressed", String(this.state.playing));
    $("playPauseIcon").innerHTML = icon(this.state.playing ? "pause" : "play", 15);
    $("playPauseText").textContent = this.state.playing ? "暂停演示" : "自动演示";
  }

  _runGuidedBeat() {
    if (!this.state.playing) return;
    if (this.state.experience === "flagship") {
      const st = FLAGSHIP_STATIONS[this.flagship.state.stationIdx];
      this.speakText(st.introSpeech, {
        clipSlot: st.clipSlot || "speak_explain_a",
        onEnd: () => {
          if (!this.state.playing) return;
          this.autoTimer = window.setTimeout(() => {
            if (!this.state.playing) return;
            const nextIdx = this.flagship.state.stationIdx + 1;
            if (nextIdx >= FLAGSHIP_STATIONS.length) {
              this._stopAutoPlay();
            } else {
              this.flagship.goToStation(nextIdx, { speak: false });
              this._runGuidedBeat();
            }
          }, 1200);
        },
      });
      return;
    }

    const ch = CHAPTERS[this.state.chapterIdx];

    // Trigger signature visual state for hands-free showcase
    if (ch.id === "opening" && !this.state.boboAwake) {
      this.state.boboAwake = true;
      this._renderChapter();
    } else if (ch.id === "pixels" && this.state.paintedDigits[0].size === 0) {
      this._autoPaintDemoPixels(false);
    } else if (ch.id === "finale" && !this.state.chargedFull) {
      this.state.chargedFull = true;
      this._bumpEnergy(10);
      this._renderChapter();
    }

    this.speak(ch.defaultAudio, {
      clipSlot: ch.tutorClip,
      onEnd: () => {
        if (!this.state.playing) return;
        this.autoTimer = window.setTimeout(() => {
          if (!this.state.playing) return;
          const nextIdx = this._getNextChapterIndex();
          if (nextIdx === null) {
            this._stopAutoPlay();
          } else {
            this.goToChapter(nextIdx, { speak: false });
            this._runGuidedBeat();
          }
        }, 1200);
      },
    });
  }

  _getNextChapterIndex() {
    if (this.state.mode === "quick") {
      const pos = QUICK_MODE_INDICES.indexOf(this.state.chapterIdx);
      if (pos < 0) return QUICK_MODE_INDICES[0];
      return pos + 1 < QUICK_MODE_INDICES.length ? QUICK_MODE_INDICES[pos + 1] : null;
    }
    return this.state.chapterIdx + 1 < CHAPTERS.length ? this.state.chapterIdx + 1 : null;
  }

  _updateSubtitle(speaker, text) {
    $("subtitleSpeaker").textContent = speaker;
    $("subtitleText").textContent = text;
    $("subtitleText").scrollTop = 0;
  }

  speak(clipKey, { clipSlot = "speak_explain_a", speaker = null, onEnd = null } = {}) {
    const entry = this.audioMap[clipKey];
    const tutorName = this.tutorStage.currentTutor?.name || "初棠";
    if (!entry) {
      if (onEnd) onEnd();
      return;
    }
    this.state.lastClipKey = clipKey;
    this.state.lastCustomText = entry.text;
    this._updateSubtitle(speaker || `${tutorName} × 机器人波波`, entry.text);
    this.tutorStage.speakClip(entry, { clipSlot, onEnd });
  }

  speakText(text, { clipSlot = "speak_explain_a", speaker = null, onEnd = null } = {}) {
    const tutorName = this.tutorStage.currentTutor?.name || "初棠";
    this.state.lastClipKey = "";
    this.state.lastCustomText = text;
    this._updateSubtitle(speaker || `${tutorName} · 课堂引导`, text);
    this.tutorStage.speakClip({ text }, { clipSlot, onEnd });
  }

  resetLessonScroll() {
    $("lessonStage").scrollTop = 0;
    if (window.scrollY > 0) window.scrollTo({top:0, behavior:"instant"});
  }

  goToChapter(idx, { speak = false } = {}) {
    this.resetLessonScroll();
    this._clearMazeTimers();
    this.tutorStage.stopSpeech();
    this.state.chapterIdx = Math.max(0, Math.min(CHAPTERS.length - 1, idx));
    this.state.visited.add(this.state.chapterIdx);

    const ch = CHAPTERS[this.state.chapterIdx];
    this._bumpEnergy(ch.energy);
    $("chapterTitle").textContent = ch.title;
    $("chapterSubtitle").textContent = ch.subtitle;
    $("chapterClock").textContent = ch.timeLabel;

    this._updateTimelineUI();
    this._renderScriptDrawer(ch);
    this._renderChapter();

    if (speak) {
      this.speak(ch.defaultAudio, { clipSlot: ch.tutorClip });
    } else {
      const entry = this.audioMap[ch.defaultAudio];
      const tutorName = this.tutorStage.currentTutor?.name || "初棠";
      if (entry?.text) {
        this.state.lastClipKey = ch.defaultAudio;
        this.state.lastCustomText = entry.text;
        this._updateSubtitle(`${tutorName} × 机器人波波`, entry.text);
      }
      this.tutorStage.setClip(ch.tutorClip === "greet_wave" ? "greet_wave" : "idle_breathe", {
        oneShot: ch.tutorClip === "greet_wave",
      });
    }
  }

  _renderScriptDrawer(ch) {
    const clip = this.audioMap[ch.defaultAudio];
    $("scriptDrawerBody").innerHTML = `
      <div class="drawer-block">
        <h4>当前环节与时长</h4>
        <p>${ch.title}（${ch.timeLabel} · 预计 ${ch.durationMin} 分钟）</p>
      </div>
      <div class="drawer-block">
        <h4>老师逐字引导词</h4>
        <p>${ch.teacherScript}</p>
      </div>
      <div class="drawer-block">
        <h4>黑板板书提示</h4>
        <p>${ch.boardNote}</p>
      </div>
      <div class="drawer-block">
        <h4>核心原声语音</h4>
        <p>${clip ? clip.text : "本节交互触发实时语音讲解"}</p>
      </div>
      <div class="drawer-block">
        <h4>儿童心理学设计依据</h4>
        <p>${ch.pedagogy}</p>
      </div>
    `;
  }

  _renderChapter() {
    const stage = $("lessonStage");
    const ch = CHAPTERS[this.state.chapterIdx];
    const renderers = {
      opening: () => this._renderOpening(stage),
      map: () => this._renderMap(stage),
      truefalse: () => this._renderTrueFalse(stage),
      lesson1: () => this._renderLesson1(stage),
      powers: () => this._renderPowers(stage),
      subjects: () => this._renderSubjects(stage),
      lesson2: () => this._renderLesson2(stage),
      pixels: () => this._renderPixels(stage),
      exact: () => this._renderExact(stage),
      lesson3: () => this._renderLesson3(stage),
      code: () => this._renderMaze(stage),
      build: () => this._renderBuilder(stage),
      quiz: () => this._renderQuiz(stage),
      summary: () => this._renderSummary(stage),
      finale: () => this._renderFinale(stage),
    };
    (renderers[ch.id] || renderers.opening)();
  }

  // 1. Opening
  _wakeBobo() {
    this.state.boboAwake = true;
    this._renderChapter();
    this.speak("ch01_intro", { clipSlot: "greet_wave" });
  }

  _renderOpening(stage) {
    const awake = this.state.boboAwake;
    stage.innerHTML = `
      <div class="stage-grid-2">
        <div class="stage-stack">
          <div class="opening-question-box">
            <div class="opening-question-label">今日探索大问题</div>
            <p class="opening-question-text">造一个机器人，要学好哪些课？</p>
          </div>
          <p style="margin:0; line-height:1.65; color:var(--text-secondary);">
            欢迎来到 40 分钟一年级机器人启蒙课！先一起唤醒电量低的机器人朋友「波波」，再猜一猜造机器人需要学校里的哪些课。答案先保密，闯完 8 个任务我们自己揭晓！
          </p>
          <div>
            <div style="font-size:var(--text-sm); font-weight:700; color:var(--text-secondary); margin-bottom:6px;">
              先大胆猜一猜（可多选，闯完关对照看看）：
            </div>
            <div class="guess-row" id="guessRow">
              ${ALL_SEVEN_SUBJECTS.map(
                (s) =>
                  `<button type="button" class="guess-choice ${this.state.pickedGuesses.has(s) ? "is-picked" : ""}" data-sub="${s}">${s}</button>`,
              ).join("")}
            </div>
          </div>
          <div style="display:flex; gap:12px; flex-wrap:wrap; margin-top:8px;">
            <button type="button" class="primary-action-btn" id="wakeBoboBtn">
              ${awake ? "波波已醒来 · 重听开场问候" : "倒数 3 · 2 · 1 唤醒波波"}
            </button>
            ${awake ? `<button type="button" class="secondary-action-btn" id="goMapFromOpen">出发看任务地图 →</button>` : ""}
          </div>
        </div>
        <div class="bobo-showcase-pad">
          ${renderBoboSvg(awake ? "wave" : "sleep", 196)}
          <div class="bobo-status-caption">
            ${awake ? "波波醒来啦！「大家好，我们一起找答案吧！」" : "波波电量低（1/10）正在打呼噜，快来叫醒它！"}
          </div>
        </div>
      </div>
    `;

    $("wakeBoboBtn").addEventListener("click", () => this._wakeBobo());
    const goMap = $("goMapFromOpen");
    if (goMap) goMap.addEventListener("click", () => this.goToChapter(1, { speak: true }));
    stage.querySelectorAll(".guess-choice").forEach((btn) => {
      btn.addEventListener("click", () => {
        const s = btn.dataset.sub;
        if (this.state.pickedGuesses.has(s)) this.state.pickedGuesses.delete(s);
        else this.state.pickedGuesses.add(s);
        btn.classList.toggle("is-picked");
        this._updateSubtitle("课堂猜想记录", `你猜了「${[...this.state.pickedGuesses].join("、") || "还没选"}」！记在心里，学完第 6 站揭晓答案。`);
      });
    });
  }

  // 2. Mission Map
  _renderMap(stage) {
    stage.innerHTML = `
      <div class="stage-stack">
        <div style="display:flex; align-items:center; justify-content:space-between; gap:12px; flex-wrap:wrap;">
          <p style="margin:0; color:var(--text-secondary);">点击任意一站立即直达体验；先试一试课堂控场口令吧！</p>
          <button type="button" class="primary-action-btn" id="practiceChantBtn">试一试口令：小小工程师！</button>
        </div>
        <div class="map-grid">
          ${CHAPTERS.map(
            (c) => `
            <button type="button" class="map-node ${c.kind === "lesson" ? "is-lesson" : ""} ${QUICK_MODE_INDICES.includes(c.index) ? "is-highlight" : ""}" data-go="${c.index}">
              <span class="map-node-time">${c.timeLabel}</span>
              <span class="map-node-title">${c.index + 1}. ${c.title}</span>
            </button>`,
          ).join("")}
        </div>
      </div>
    `;
    $("practiceChantBtn").addEventListener("click", () => {
      $("chantOverlay").hidden = false;
      this.speak("ch01_chant", { clipSlot: "greet_wave", speaker: "课堂口令" });
    });
    stage.querySelectorAll(".map-node").forEach((btn) => {
      btn.addEventListener("click", () => this.goToChapter(Number(btn.dataset.go), { speak: true }));
    });
  }

  // 3. True or False
  _renderTrueFalse(stage) {
    const idx = this.state.tfIndex;
    const card = TRUE_FALSE_CARDS[idx];
    const done = this.state.tfDone[idx];
    const solvedCount = Object.keys(this.state.tfDone).length;

    stage.innerHTML = `
      <div class="tf-stage">
        <div class="tf-progress-row">
          <div class="tf-tabs">
            ${TRUE_FALSE_CARDS.map(
              (c, i) => `
              <button type="button" class="tf-tab ${i === idx ? "is-active" : ""} ${this.state.tfDone[i] ? "is-done" : ""}" data-tf="${i}">
                第 ${i + 1} 题
              </button>`,
            ).join("")}
          </div>
          <span style="font-size:var(--text-sm); font-weight:700; color:var(--text-secondary);">已完成 ${solvedCount} / 6 题</span>
        </div>

        <div class="tf-card">
          <div class="tf-visual">${renderTrueFalseVisual(card.key)}</div>
          <div>
            <h3 class="tf-statement">「${card.statement}」</h3>
            <div class="tf-vote-row">
              <button type="button" class="vote-btn is-true" id="voteTrueBtn">🙆 真的！</button>
              <button type="button" class="vote-btn is-false" id="voteFalseBtn">🙅 假的！</button>
            </div>
            ${
              done
                ? `<div class="tf-reveal ${done.correct ? "" : "is-surprise"}">
                    <div class="tf-reveal-verdict">
                      ${done.correct ? "猜对啦！" : "没想到吧！"}正确答案：${card.answer ? "这是真的 ✓" : "这是假的 ✗"}
                    </div>
                    <p class="tf-reveal-desc">${card.fact}（${card.subjects}）</p>
                  </div>`
                : `<p style="margin:12px 0 0; font-size:var(--text-sm); color:var(--text-secondary);">先在心里做手势：真的头顶比圈，假的胸前打叉，再点击按钮揭晓！</p>`
            }
          </div>
        </div>

        <div style="display:flex; justify-content:space-between; align-items:center; gap:12px;">
          <button type="button" class="secondary-action-btn" id="tfSummaryAudioBtn">听本关规律总结（4 真 2 假）</button>
          ${
            idx < TRUE_FALSE_CARDS.length - 1
              ? `<button type="button" class="primary-action-btn" id="tfNextBtn">下一张卡片 →</button>`
              : `<button type="button" class="primary-action-btn" id="tfGoLesson1">进入知识小课堂① →</button>`
          }
        </div>
      </div>
    `;

    const vote = (choice) => {
      const correct = choice === card.answer;
      this.state.tfDone[idx] = { vote: choice, correct };
      this._renderChapter();
      this.speak(correct ? card.okAudio : card.wowAudio, {
        clipSlot: correct ? "react_celebrate" : "think_chin",
      });
    };

    $("voteTrueBtn").addEventListener("click", () => vote(true));
    $("voteFalseBtn").addEventListener("click", () => vote(false));
    $("tfSummaryAudioBtn").addEventListener("click", () => this.speak("ch03_summary", { clipSlot: "speak_explain_a" }));
    stage.querySelectorAll(".tf-tab").forEach((b) => {
      b.addEventListener("click", () => {
        this.state.tfIndex = Number(b.dataset.tf);
        this._renderChapter();
      });
    });
    const nextBtn = $("tfNextBtn");
    if (nextBtn) {
      nextBtn.addEventListener("click", () => {
        this.state.tfIndex += 1;
        this._renderChapter();
      });
    }
    const goL1 = $("tfGoLesson1");
    if (goL1) goL1.addEventListener("click", () => this.goToChapter(3, { speak: true }));
  }

  // 4. Knowledge Lesson 1
  _renderLesson1(stage) {
    const step = this.state.lesson1Step;
    const steps = [
      { label: "1. 比一比", audio: "ch04_compare_a" },
      { label: "2. 三个本领", audio: "ch04_three" },
      { label: "3. 人类好帮手", audio: "ch04_helper" },
      { label: "4. 记一记齐读", audio: "ch04_read" },
    ];

    let bodyHtml = "";
    if (step === 0) {
      bodyHtml = `
        <div class="chalk-card-grid">
          <div class="chalk-card">
            <h3>🌀 普通电风扇（普通机器）</h3>
            <p>插上电只会不停地转，不会看清前方，也不会自己拐弯想办法，所以<strong>不是</strong>机器人。</p>
          </div>
          <div class="chalk-card is-winner">
            <h3>🤖 扫地机器人（真正的机器人 ✓）</h3>
            <p>自己用雷达看清房间、想好清扫路线、主动绕开地上的袜子和障碍物，帮人打扫卫生！</p>
          </div>
        </div>`;
    } else if (step === 1) {
      bodyHtml = `
        <div class="chalk-card-grid">
          <div class="chalk-card"><h3>👀 1. 感知（看一看）</h3><p>用激光雷达和摄像头看清房间，就像人的眼睛和耳朵。</p></div>
          <div class="chalk-card"><h3>🧠 2. 思考（想一想）</h3><p>用芯片大脑想一想先扫哪里、怎么绕开障碍物。</p></div>
          <div class="chalk-card"><h3>⚙️ 3. 行动（动一动）</h3><p>电机带动轮子和刷子精准运动，帮人把地板打扫干净。</p></div>
        </div>`;
    } else if (step === 2) {
      bodyHtml = `
        <div class="chalk-card-grid">
          <div class="chalk-card"><h3>🌊 去危险的地方</h3><p>「海斗一号」下潜万米深海，「祝融号」远赴火星探测。</p></div>
          <div class="chalk-card"><h3>🏭 做又累又重复的活</h3><p>工厂机械臂不知疲倦地精准搬运、焊接与组装。</p></div>
          <div class="chalk-card"><h3>🏥 做又细又准的事</h3><p>手术辅助机器人帮医生完成毫米级精细操作。</p></div>
        </div>`;
    } else {
      bodyHtml = `
        <div class="chalk-mantra">
          「会感知，会思考，会行动，帮人做事的机器，叫机器人！」
        </div>
        <p style="margin:0; opacity:0.9;">跟着伴学老师和波波一起大声读一遍，边读边指眼睛、点脑袋、动手脚！</p>`;
    }

    stage.innerHTML = `
      <div class="chalkboard-panel">
        <div class="chalk-step-bar">
          <div class="chalk-steps">
            ${steps
              .map(
                (s, i) =>
                  `<button type="button" class="chalk-step-btn ${i === step ? "is-active" : ""}" data-l1="${i}">${s.label}</button>`,
              )
              .join("")}
          </div>
          <span style="font-size:var(--text-sm); opacity:0.85;">知识小课堂① · 什么是机器人</span>
        </div>
        ${bodyHtml}
        <div class="chalk-action-row">
          <button type="button" class="primary-action-btn" id="l1SpeakBtn">听波波讲解这一步</button>
          ${
            step < 3
              ? `<button type="button" class="chalk-step-btn" id="l1NextStep">下一步 →</button>`
              : `<button type="button" class="chalk-step-btn" id="l1ToPowers">去任务2 练一练 →</button>`
          }
        </div>
      </div>
    `;

    stage.querySelectorAll("[data-l1]").forEach((btn) => {
      btn.addEventListener("click", () => {
        this.state.lesson1Step = Number(btn.dataset.l1);
        this._renderChapter();
        this.speak(steps[this.state.lesson1Step].audio, { clipSlot: "speak_explain_a" });
      });
    });
    $("l1SpeakBtn").addEventListener("click", () => this.speak(steps[step].audio, { clipSlot: "speak_explain_a" }));
    const next = $("l1NextStep");
    if (next) {
      next.addEventListener("click", () => {
        this.state.lesson1Step += 1;
        this._renderChapter();
        this.speak(steps[this.state.lesson1Step].audio, { clipSlot: "speak_explain_a" });
      });
    }
    const toP = $("l1ToPowers");
    if (toP) toP.addEventListener("click", () => this.goToChapter(4, { speak: true }));
  }

  // 5. Robot Powers
  _renderPowers(stage) {
    stage.innerHTML = `
      <div class="stage-stack">
        <p style="margin:0; color:var(--text-secondary);">先猜一猜每个本领靠什么零件，再点击卡片揭晓答案并听真实语音讲解！</p>
        <div class="powers-grid">
          ${ROBOT_POWERS.map((p) => {
            const open = this.state.revealedPowers.has(p.id);
            return `
              <button type="button" class="power-card ${open ? "is-revealed" : ""}" data-power="${p.id}">
                <div class="power-icon-box" aria-hidden="true">${p.icon}</div>
                <h3>${p.power}</h3>
                <div style="font-size:var(--text-sm); color:var(--text-muted);">${p.pinyin}</div>
                ${
                  open
                    ? `<div class="power-part-name">${p.part}</div>
                       <p class="power-desc">${p.desc}</p>
                       <div style="font-size:var(--text-sm); font-weight:700; color:var(--ok);">${p.action}</div>`
                    : `<div class="power-part-name">点击揭晓核心部件</div>`
                }
              </button>`;
          }).join("")}
        </div>
        <div style="display:flex; gap:12px; align-items:center; flex-wrap:wrap; margin-top:auto;">
          <button type="button" class="primary-action-btn" id="powersChantBtn">三步合体一起念！</button>
          <span style="font-size:var(--text-sm); color:var(--text-secondary);">「感知看一看！思考想一想！行动动一动！合起来就是机器人！」</span>
        </div>
      </div>
    `;

    stage.querySelectorAll("[data-power]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const p = ROBOT_POWERS.find((x) => x.id === btn.dataset.power);
        this.state.revealedPowers.add(p.id);
        this._renderChapter();
        this.speak(p.audio, { clipSlot: "speak_explain_a" });
      });
    });
    $("powersChantBtn").addEventListener("click", () => {
      ROBOT_POWERS.forEach((p) => this.state.revealedPowers.add(p.id));
      this._renderChapter();
      this.speak("ch05_chant", { clipSlot: "react_celebrate" });
    });
  }

  // 6. Subjects Blueprint
  _renderSubjects(stage) {
    const counts = {};
    ALL_SEVEN_SUBJECTS.forEach((s) => (counts[s] = 0));
    BLUEPRINT_PARTS.forEach((part) => {
      if (this.state.checkedParts.has(part.id)) {
        part.subjects.forEach((s) => (counts[s] += 1));
      }
    });
    const active = BLUEPRINT_PARTS.find((p) => p.id === this.state.activePartId) || BLUEPRINT_PARTS[0];

    stage.innerHTML = `
      <div class="subjects-layout">
        <div class="blueprint-box">
          <div style="display:flex; justify-content:center;">${renderBoboSvg("happy", 142)}</div>
          <div class="part-btn-grid">
            ${BLUEPRINT_PARTS.map(
              (p) => `
              <button type="button" class="part-hotspot-btn ${p.id === active.id ? "is-active" : ""} ${this.state.checkedParts.has(p.id) ? "is-checked" : ""}" data-part="${p.id}">
                ${p.name}
              </button>`,
            ).join("")}
          </div>
          <div style="padding:12px 14px; border-radius:12px; background:#FFFFFF; border:1px solid #D4E4F7;">
            <strong style="color:var(--sky);">${active.name} · ${active.part}</strong>
            <p style="margin:6px 0 0; font-size:var(--text-sm); line-height:1.55; color:var(--text-primary);">${active.desc}</p>
          </div>
        </div>

        <div class="subject-bars">
          <div style="display:flex; justify-content:space-between; align-items:center;">
            <strong style="font-size:var(--text-body);">七门学科出场次数统计</strong>
            <button type="button" class="secondary-action-btn" id="revealAllPartsBtn">一键全点亮揭晓</button>
          </div>
          ${ALL_SEVEN_SUBJECTS.map((s) => {
            const n = counts[s];
            const pct = Math.round((n / 4) * 100);
            return `
              <div class="subject-bar-row ${s === "数学" ? "is-math" : ""}">
                <span class="subject-bar-name">${s}</span>
                <div class="subject-bar-track"><div class="subject-bar-fill" style="width:${pct}%"></div></div>
                <span class="subject-bar-count">${n} 次</span>
              </div>`;
          }).join("")}
          <p style="margin:6px 0 0; font-size:var(--text-sm); font-weight:700; color:var(--accent-strong);">
            ${
              this.state.checkedParts.size >= 5
                ? "揭晓：数学出现 4 次排第一！每一门课都有用，但数学用得最多！"
                : `已点亮 ${this.state.checkedParts.size} / 5 个部位，点完一起数数「数学」出现几次！`
            }
          </p>
        </div>
      </div>
    `;

    stage.querySelectorAll("[data-part]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const part = BLUEPRINT_PARTS.find((p) => p.id === btn.dataset.part);
        this.state.activePartId = part.id;
        this.state.checkedParts.add(part.id);
        this._renderChapter();
        this.speak(part.audio, { clipSlot: "speak_explain_a" });
      });
    });

    $("revealAllPartsBtn").addEventListener("click", () => {
      BLUEPRINT_PARTS.forEach((p) => this.state.checkedParts.add(p.id));
      this._renderChapter();
      this.speak("ch06_summary", { clipSlot: "react_celebrate" });
    });
  }

  // 7. Knowledge Lesson 2 (Math)
  _renderLesson2(stage) {
    const step = this.state.lesson2Step;
    const steps = [
      { label: "1. 用数字看", audio: "ch07_see_a" },
      { label: "2. 用数字动", audio: "ch07_move_a" },
      { label: "3. 用数字算", audio: "ch07_calc_a" },
      { label: "4. 记一记齐读", audio: "ch07_read" },
    ];

    const body =
      step === 0
        ? `<div class="chalk-card"><h3>🍎 像素：苹果在芯片里变成了数字！</h3><p>摄像头把画面分成一格一格的小方块叫「像素」，每一格都是数字。机器人算出这些数字，才知道自己看到了苹果。</p></div>`
        : step === 1
          ? `<div class="chalk-card"><h3>👣 向前走 5 步：数字让动作准确！</h3><p>只说「往前走」，波波不知道要走几步！必须说清楚：<strong>向前走 5 步（1、2、3、4、5）</strong>，轮子转几圈也要算准。</p></div>`
          : step === 2
            ? `<div class="chalk-card"><h3>🧮 芯片一秒算几十亿次！</h3><p>机器人找路时先向右走 4 步，再向下走 3 步：<strong>4 + 3 = 7</strong>，一共 7 步！数学帮机器人算得又快又对。</p></div>`
            : `<div class="chalk-mantra">「数字是机器人的语言。学好数学，机器人才能看得懂、做得准、算得对！」</div>`;

    stage.innerHTML = `
      <div class="chalkboard-panel">
        <div class="chalk-step-bar">
          <div class="chalk-steps">
            ${steps.map((s, i) => `<button type="button" class="chalk-step-btn ${i === step ? "is-active" : ""}" data-l2="${i}">${s.label}</button>`).join("")}
          </div>
          <span style="font-size:var(--text-sm); opacity:0.85;">知识小课堂② · 机器人和数学</span>
        </div>
        ${body}
        <div class="chalk-action-row">
          <button type="button" class="primary-action-btn" id="l2SpeakBtn">听波波讲解这一步</button>
          ${
            step < 3
              ? `<button type="button" class="chalk-step-btn" id="l2Next">下一步 →</button>`
              : `<button type="button" class="chalk-step-btn" id="l2ToPixels">进入 10×10 像素涂色实验 →</button>`
          }
        </div>
      </div>
    `;

    stage.querySelectorAll("[data-l2]").forEach((btn) => {
      btn.addEventListener("click", () => {
        this.state.lesson2Step = Number(btn.dataset.l2);
        this._renderChapter();
        this.speak(steps[this.state.lesson2Step].audio, { clipSlot: "speak_explain_a" });
      });
    });
    $("l2SpeakBtn").addEventListener("click", () => this.speak(steps[step].audio, { clipSlot: "speak_explain_a" }));
    const next = $("l2Next");
    if (next) {
      next.addEventListener("click", () => {
        this.state.lesson2Step += 1;
        this._renderChapter();
        this.speak(steps[this.state.lesson2Step].audio, { clipSlot: "speak_explain_a" });
      });
    }
    const toPx = $("l2ToPixels");
    if (toPx) toPx.addEventListener("click", () => this.goToChapter(7, { speak: true }));
  }

  // 8. 10x10 Pixel Coloring Lab
  _autoPaintDemoPixels(withAudio = true) {
    const pIdx = this.state.pixelPicIdx;
    [1, 2, 3, 4].forEach((d) => this.state.paintedDigits[pIdx].add(d));
    this._renderChapter();
    if (withAudio) {
      this.speak(PIXEL_PICS[pIdx].revealAudio, { clipSlot: "react_celebrate" });
    }
  }

  _renderPixels(stage) {
    const pIdx = this.state.pixelPicIdx;
    const pic = PIXEL_PICS[pIdx];
    const painted = this.state.paintedDigits[pIdx];
    const counted = this.state.countedCells[pIdx];
    const solved = this.state.pixelSolved[pIdx];
    const allPainted = [1, 2, 3, 4].every((d) => painted.has(d));

    const cellsHtml = [];
    pic.rows.forEach((rowStr, r) => {
      for (let c = 0; c < 10; c++) {
        const d = Number(rowStr[c]);
        const key = `${r}-${c}`;
        const isPainted = d === 0 || painted.has(d);
        const bg = isPainted ? PIXEL_COLORS[d] : "#ECE7DC";
        const fg = isPainted ? "transparent" : "#4F5861";
        const isTarget = allPainted && d === pic.targetDigit;
        const isCounted = counted.has(key);
        cellsHtml.push(
          `<button type="button" class="pixel-cell ${isTarget ? "is-target-ring" : ""} ${isCounted ? "is-counted" : ""}" style="background:${bg};color:${fg}" data-cell="${key}" data-digit="${d}" aria-label="第${r + 1}行第${c + 1}列数字${d}">${d}</button>`,
        );
      }
    });

    stage.innerHTML = `
      <div class="pixel-layout">
        <div class="pixel-grid" id="pixelGrid">${cellsHtml.join("")}</div>
        <div class="stage-stack">
          <div style="display:flex; gap:8px; flex-wrap:wrap;">
            ${PIXEL_PICS.map(
              (p, i) =>
                `<button type="button" class="secondary-action-btn ${i === pIdx ? "is-active" : ""}" style="${i === pIdx ? "border-color:var(--accent);background:var(--accent-soft);color:var(--accent-strong);" : ""}" data-pic="${i}">${p.name}</button>`,
            ).join("")}
          </div>

          <div>
            <div style="font-size:var(--text-sm); font-weight:700; color:var(--text-secondary); margin-bottom:8px;">
              第 1 步：点击数字按钮，把 10×10 格子涂上颜色（0 是白色背景不用涂）：
            </div>
            <div class="palette-row">
              ${[1, 2, 3, 4]
                .map(
                  (d) => `
                  <button type="button" class="digit-paint-btn ${painted.has(d) ? "is-painted" : ""}" data-paint="${d}">
                    <span class="color-swatch" style="background:${PIXEL_COLORS[d]}"></span>
                    <span>${d} ${PIXEL_COLOR_NAMES[d]}</span>
                  </button>`,
                )
                .join("")}
            </div>
          </div>

          ${
            allPainted
              ? `<div style="padding:14px 16px; border-radius:14px; background:var(--ok-soft); border:1px solid var(--ok);">
                  <strong style="color:var(--ok); font-size:var(--text-body);">${pic.banner}</strong>
                  <p style="margin:6px 0 10px; font-size:var(--text-sm);">第 2 步：请点击图里的${pic.targetLabel}数一数，一共有几个？</p>
                  <div style="display:flex; gap:10px; flex-wrap:wrap; align-items:center;">
                    ${pic.options
                      .map(
                        (opt) =>
                          `<button type="button" class="secondary-action-btn" data-pxans="${opt}" style="${solved && opt === pic.answer ? "background:var(--ok);color:#fff;border-color:var(--ok);" : ""}">${opt} 个</button>`,
                      )
                      .join("")}
                    <span style="font-size:var(--text-sm); font-weight:700; color:var(--text-secondary);">已点计数：${counted.size}</span>
                  </div>
                  ${solved ? `<div style="margin-top:8px; font-weight:800; color:var(--ok);">算式揭晓：${pic.equation}</div>` : ""}
                </div>`
              : `<div style="display:flex; gap:10px; align-items:center;">
                  <button type="button" class="primary-action-btn" id="paintAllBtn">一键按顺序涂色揭晓</button>
                </div>`
          }
        </div>
      </div>
    `;

    stage.querySelectorAll("[data-pic]").forEach((btn) => {
      btn.addEventListener("click", () => {
        this.state.pixelPicIdx = Number(btn.dataset.pic);
        this._renderChapter();
      });
    });

    stage.querySelectorAll("[data-paint]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const d = Number(btn.dataset.paint);
        painted.add(d);
        this._renderChapter();
        const nowAll = [1, 2, 3, 4].every((x) => painted.has(x));
        if (nowAll) {
          this.speak(pic.revealAudio, { clipSlot: "react_celebrate" });
        } else {
          this.speak(`ch08_paint${d}`, { clipSlot: "speak_explain_a" });
        }
      });
    });

    const paintAll = $("paintAllBtn");
    if (paintAll) paintAll.addEventListener("click", () => this._autoPaintDemoPixels(true));

    stage.querySelectorAll(".pixel-cell").forEach((cell) => {
      cell.addEventListener("click", () => {
        if (!allPainted) return;
        const d = Number(cell.dataset.digit);
        if (d === pic.targetDigit) {
          counted.add(cell.dataset.cell);
          this._renderChapter();
        }
      });
    });

    stage.querySelectorAll("[data-pxans]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const ans = Number(btn.dataset.pxans);
        if (ans === pic.answer) {
          this.state.pixelSolved[pIdx] = true;
          this._renderChapter();
          this.speak(pic.okAudio, { clipSlot: "react_celebrate" });
        } else {
          this.speakText("再一行一行数一数带黑框的彩色格子，没关系，调试一下！", { clipSlot: "think_chin" });
        }
      });
    });
  }

  // 9. Exact Commands
  _renderExact(stage) {
    const r = this.state.exactRound;
    const drill = EXACT_DRILLS[r];
    const isExact = this.state.exactMode === "exact";
    const isMini = this.state.exactMode === "mini";

    stage.innerHTML = `
      <div class="stage-grid-2">
        <div class="exact-card">
          <div style="display:flex; gap:8px; flex-wrap:wrap;">
            ${EXACT_DRILLS.map(
              (d, i) =>
                `<button type="button" class="tf-tab ${!isMini && i === r ? "is-active" : ""}" data-er="${i}">第 ${i + 1} 轮</button>`,
            ).join("")}
            <button type="button" class="tf-tab ${isMini ? "is-active" : ""}" id="miniModeBtn">小程序连做</button>
          </div>

          ${
            isMini
              ? `<div class="mini-prog-strip">
                  <div class="mini-prog-step ${this.state.miniStep === 0 ? "is-running" : ""}">① 拍手 2 下</div>
                  <div class="mini-prog-step ${this.state.miniStep === 1 ? "is-running" : ""}">② 原地跳 1 下</div>
                  <div class="mini-prog-step ${this.state.miniStep === 2 ? "is-running" : ""}">③ 转 1 圈</div>
                </div>
                <p style="margin:0; font-size:var(--text-sm); color:var(--text-secondary);">把 3 条准确的指令排成一串，按顺序执行，就是一个小程序！</p>
                <div style="display:flex; gap:10px;">
                  <button type="button" class="primary-action-btn" id="runMiniBtn">运行 3 步小程序！</button>
                </div>`
              : `<div class="command-banner ${isExact ? "is-exact" : ""}">
                  ${isExact ? `准确指令：${drill.exact}` : `模糊指令：${drill.vague}`}
                </div>
                <p style="margin:0; font-size:var(--text-body); line-height:1.6;">
                  ${isExact ? drill.exactReply : this.state.exactDizzy ? drill.vagueReply : "先点「波波，执行！」看看模糊的指令会发生什么！"}
                </p>
                <div style="display:flex; gap:10px; flex-wrap:wrap;">
                  ${
                    !isExact
                      ? `<button type="button" class="secondary-action-btn" id="tryVagueBtn">波波，执行！</button>
                         <button type="button" class="primary-action-btn" id="fixExactBtn">改成准确的数字 →</button>`
                      : `<button type="button" class="primary-action-btn" id="nextDrillBtn">${r < 2 ? "下一条指令 →" : "编成 3 步小程序 →"}</button>`
                  }
                </div>`
          }
        </div>

        <div class="bobo-showcase-pad">
          ${renderBoboSvg(isExact || this.state.miniStep >= 0 ? "cheer" : this.state.exactDizzy ? "dizzy" : "happy", 184)}
          <div class="bobo-status-caption">
            ${isExact ? "有了准确数字，波波立刻执行！" : this.state.exactDizzy ? "波波听不懂模糊词，算不出来啦！" : "全班起立，准备跟着做动作！"}
          </div>
        </div>
      </div>
    `;

    stage.querySelectorAll("[data-er]").forEach((btn) => {
      btn.addEventListener("click", () => {
        this.state.exactRound = Number(btn.dataset.er);
        this.state.exactMode = "vague";
        this.state.exactDizzy = false;
        this._renderChapter();
      });
    });

    $("miniModeBtn").addEventListener("click", () => {
      this.state.exactMode = "mini";
      this.state.miniStep = -1;
      this._renderChapter();
      this.speak("ch09_mini", { clipSlot: "speak_explain_a" });
    });

    const tryV = $("tryVagueBtn");
    if (tryV) {
      tryV.addEventListener("click", () => {
        this.state.exactDizzy = true;
        this._renderChapter();
        this.speak(drill.vagueAudio, { clipSlot: "think_chin" });
      });
    }
    const fixE = $("fixExactBtn");
    if (fixE) {
      fixE.addEventListener("click", () => {
        this.state.exactMode = "exact";
        this.state.exactDizzy = false;
        this._renderChapter();
        this.speak(drill.exactAudio, { clipSlot: "react_celebrate" });
      });
    }
    const nextD = $("nextDrillBtn");
    if (nextD) {
      nextD.addEventListener("click", () => {
        if (r < 2) {
          this.state.exactRound += 1;
          this.state.exactMode = "vague";
          this.state.exactDizzy = false;
        } else {
          this.state.exactMode = "mini";
          this.state.miniStep = -1;
          this.speak("ch09_mini", { clipSlot: "speak_explain_a" });
        }
        this._renderChapter();
      });
    }
    const runMini = $("runMiniBtn");
    if (runMini) {
      runMini.addEventListener("click", () => {
        this.speak("ch09_done", { clipSlot: "react_celebrate" });
        [0, 1, 2].forEach((stepIdx) => {
          window.setTimeout(() => {
            if (CHAPTERS[this.state.chapterIdx].id !== "exact") return;
            this.state.miniStep = stepIdx;
            this._renderChapter();
          }, stepIdx * 1100);
        });
      });
    }
  }

  // 10. Knowledge Lesson 3 (Program & Debug + Shoe Order Puzzle)
  _renderLesson3(stage) {
    const step = this.state.lesson3Step;
    const steps = [
      { label: "1. 什么是指令", audio: "ch10_a1" },
      { label: "2. 穿鞋排顺序", audio: "ch10_q2" },
      { label: "3. 程序与调试", audio: "ch10_a3" },
      { label: "4. 记一记齐读", audio: "ch10_read" },
    ];

    const shoeOptions = ["系鞋带", "穿袜子", "穿鞋"];
    let body = "";
    if (step === 0) {
      body = `<div class="chalk-card"><h3>🎯 指令要准确</h3><p>告诉机器人做一件事的话，叫做「指令」。指令必须说清楚、带准确数字（例如：拍手 3 下），机器人才算得出来！</p></div>`;
    } else if (step === 1) {
      body = `
        <div class="chalk-card">
          <h3>👟 互动排一排：点击卡片排出正确顺序（1 → 2 → 3）</h3>
          <p style="margin-bottom:12px;">已排顺序：<strong>${this.state.shoePicked.length ? this.state.shoePicked.join(" → ") : "请先点第一步！"}</strong></p>
          <div class="shoe-row">
            ${shoeOptions
              .map(
                (label) =>
                  `<button type="button" class="shoe-card-btn ${this.state.shoePicked.includes(label) ? "is-selected" : ""}" data-shoe="${label}">${label}</button>`,
              )
              .join("")}
          </div>
          ${this.state.shoeStatus ? `<p style="margin-top:12px; color:#FFE49E; font-weight:700;">${this.state.shoeStatus}</p>` : ""}
        </div>`;
    } else if (step === 2) {
      body = `<div class="chalk-card"><h3>🛠️ 程序与调试（Debug）</h3><p>把一条条准确的指令按顺序排好，就是<strong>程序</strong>。程序出错、机器人撞到石头也不怕，找到错误改过来叫做<strong>调试</strong>！工程师每天都在调试。</p></div>`;
    } else {
      body = `<div class="chalk-mantra">「准确的指令，按顺序排好，就是程序。出错不怕，调试一下！」</div>`;
    }

    stage.innerHTML = `
      <div class="chalkboard-panel">
        <div class="chalk-step-bar">
          <div class="chalk-steps">
            ${steps.map((s, i) => `<button type="button" class="chalk-step-btn ${i === step ? "is-active" : ""}" data-l3="${i}">${s.label}</button>`).join("")}
          </div>
          <span style="font-size:var(--text-sm); opacity:0.85;">知识小课堂③ · 什么是程序</span>
        </div>
        ${body}
        <div class="chalk-action-row">
          <button type="button" class="primary-action-btn" id="l3SpeakBtn">听波波讲解</button>
          ${step === 1 ? `<button type="button" class="chalk-step-btn" id="resetShoeBtn">重新排顺序</button>` : ""}
          ${step < 3 ? `<button type="button" class="chalk-step-btn" id="l3Next">下一步 →</button>` : `<button type="button" class="chalk-step-btn" id="l3ToMaze">去任务6 编程送波波回家 →</button>`}
        </div>
      </div>
    `;

    stage.querySelectorAll("[data-l3]").forEach((btn) => {
      btn.addEventListener("click", () => {
        this.state.lesson3Step = Number(btn.dataset.l3);
        this._renderChapter();
        this.speak(steps[this.state.lesson3Step].audio, { clipSlot: "speak_explain_a" });
      });
    });

    stage.querySelectorAll("[data-shoe]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const label = btn.dataset.shoe;
        if (this.state.shoePicked.includes(label)) return;
        this.state.shoePicked.push(label);
        if (this.state.shoePicked.length === 3) {
          const ok =
            this.state.shoePicked[0] === "穿袜子" &&
            this.state.shoePicked[1] === "穿鞋" &&
            this.state.shoePicked[2] === "系鞋带";
          if (ok) {
            this.state.shoeStatus = "排对啦！先穿袜子 → 再穿鞋 → 最后系鞋带！做事按顺序，机器人也一样！";
            this.speak("ch10_a2", { clipSlot: "react_celebrate" });
          } else {
            this.state.shoeStatus = "哈哈！顺序乱啦，袜子差点套到鞋子外面去！点「重新排顺序」调试一下吧！";
            this.speakText(this.state.shoeStatus, { clipSlot: "think_chin" });
          }
        }
        this._renderChapter();
      });
    });

    const resetShoe = $("resetShoeBtn");
    if (resetShoe) {
      resetShoe.addEventListener("click", () => {
        this.state.shoePicked = [];
        this.state.shoeStatus = "";
        this._renderChapter();
      });
    }
    $("l3SpeakBtn").addEventListener("click", () => this.speak(steps[step].audio, { clipSlot: "speak_explain_a" }));
    const next = $("l3Next");
    if (next) {
      next.addEventListener("click", () => {
        this.state.lesson3Step += 1;
        this._renderChapter();
        this.speak(steps[this.state.lesson3Step].audio, { clipSlot: "speak_explain_a" });
      });
    }
    const toMaze = $("l3ToMaze");
    if (toMaze) toMaze.addEventListener("click", () => this.goToChapter(10, { speak: true }));
  }

  // 11. 6x4 Maze Programming Game
  _clearMazeTimers() {
    this.mazeTimers.forEach((id) => window.clearTimeout(id));
    this.mazeTimers = [];
    this.state.mazeRunning = false;
  }

  _loadMazeLevel(lvlIdx) {
    this._clearMazeTimers();
    const lv = MAZE_LEVELS[lvlIdx];
    this.state.mazeLvl = lvlIdx;
    this.state.mazeProg = [];
    this.state.mazePos = [...lv.start];
    this.state.mazeTrail = [];
    this.state.mazeActiveStep = -1;
    this.state.mazeBumpStep = -1;
    this.state.mazeStatus = "";
    this._renderChapter();
  }

  _runOptimalMazeDemo() {
    const lv = MAZE_LEVELS[this.state.mazeLvl];
    this.state.mazeProg = [...lv.hint];
    this._renderChapter();
    this._runMazeProgram();
  }

  _runMazeProgram() {
    const lv = MAZE_LEVELS[this.state.mazeLvl];
    if (this.state.mazeProg.length === 0) {
      this.speakText("先点击方向箭头，帮波波排好程序指令吧！", { clipSlot: "think_chin" });
      return;
    }
    this._clearMazeTimers();
    this.state.mazeRunning = true;
    this.state.mazePos = [...lv.start];
    this.state.mazeTrail = [`${lv.start[0]}-${lv.start[1]}`];
    this.state.mazeActiveStep = -1;
    this.state.mazeBumpStep = -1;
    this.state.mazeStatus = "程序运行中…";
    this._renderChapter();

    const dirMap = { U: [0, -1], D: [0, 1], L: [-1, 0], R: [1, 0] };
    let [c, r] = lv.start;
    const steps = [...this.state.mazeProg];

    steps.forEach((d, idx) => {
      const tid = window.setTimeout(() => {
        if (CHAPTERS[this.state.chapterIdx].id !== "code") return;
        const [dc, dr] = dirMap[d];
        const nc = c + dc;
        const nr = r + dr;
        const outOfBounds = nc < 0 || nc >= lv.cols || nr < 0 || nr >= lv.rows;
        const hitObs = lv.obs.some(([oc, or]) => oc === nc && or === nr);

        if (outOfBounds || hitObs) {
          this._clearMazeTimers();
          this.state.mazeBumpStep = idx;
          this.state.mazeStatus = `第 ${idx + 1} 步撞到障碍啦！没关系，点击「撤销/清空」调试一下再出发！`;
          this._renderChapter();
          this.speak("ch11_bump", { clipSlot: "think_chin" });
          return;
        }

        c = nc;
        r = nr;
        this.state.mazePos = [c, r];
        this.state.mazeTrail.push(`${c}-${r}`);
        this.state.mazeActiveStep = idx;
        this._renderChapter();

        if (idx === steps.length - 1) {
          this.state.mazeRunning = false;
          if (c === lv.goal[0] && r === lv.goal[1]) {
            this.state.mazeSolved[lv.id] = true;
            this.state.mazeStatus = `成功到家！一共 ${steps.length} 步（${lv.sampleEq}）`;
            this._renderChapter();
            this.speak(lv.winAudio, { clipSlot: "react_celebrate" });
          } else {
            this.state.mazeStatus = "还差一点点就到家啦！再加几步指令调试一下吧！";
            this._renderChapter();
            this.speak("ch11_short", { clipSlot: "think_chin" });
          }
        }
      }, (idx + 1) * 420);
      this.mazeTimers.push(tid);
    });
  }

  _renderMaze(stage) {
    const lv = MAZE_LEVELS[this.state.mazeLvl];
    const arrowSymbol = { U: "↑ 上", D: "↓ 下", L: "← 左", R: "→ 右" };
    const tokenSymbol = { U: "↑", D: "↓", L: "←", R: "→" };

    const gridCells = [];
    for (let r = 0; r < lv.rows; r++) {
      for (let c = 0; c < lv.cols; c++) {
        const isBobo = this.state.mazePos[0] === c && this.state.mazePos[1] === r;
        const isGoal = lv.goal[0] === c && lv.goal[1] === r;
        const obs = lv.obs.find(([oc, or]) => oc === c && or === r);
        const deco = lv.deco.find(([dc, dr]) => dc === c && dr === r);
        const isTrail = this.state.mazeTrail.includes(`${c}-${r}`);
        let content = deco ? deco[2] : "";
        if (obs) content = obs[2];
        if (isGoal) content = "🏠";
        if (isBobo) content = "🤖";
        gridCells.push(
          `<div class="maze-cell ${isTrail ? "is-trail" : ""} ${isGoal ? "is-goal" : ""} ${isBobo ? "is-bobo" : ""}" aria-label="列${c + 1}行${r + 1}">${content}</div>`,
        );
      }
    }

    stage.innerHTML = `
      <div class="maze-layout">
        <div class="stage-stack">
          <div style="display:flex; gap:8px; flex-wrap:wrap;">
            ${MAZE_LEVELS.map(
              (item, i) =>
                `<button type="button" class="tf-tab ${i === lv.id ? "is-active" : ""} ${this.state.mazeSolved[i] ? "is-done" : ""}" data-mlvl="${i}">${item.name}</button>`,
            ).join("")}
          </div>
          <div class="maze-board">${gridCells.join("")}</div>
        </div>

        <div class="stage-stack">
          <div style="font-size:var(--text-sm); font-weight:700; color:var(--text-secondary);">点击箭头编排程序指令（最多 10 步）：</div>
          <div class="arrow-pad">
            ${["U", "D", "L", "R"].map((d) => `<button type="button" class="arrow-btn" data-dir="${d}">${arrowSymbol[d]}</button>`).join("")}
          </div>

          <div class="prog-tray" aria-label="程序指令槽">
            ${
              this.state.mazeProg.length
                ? this.state.mazeProg
                    .map(
                      (d, i) =>
                        `<span class="prog-token ${i === this.state.mazeActiveStep ? "is-active" : ""} ${i === this.state.mazeBumpStep ? "is-bad" : ""}">${tokenSymbol[d]}</span>`,
                    )
                    .join("")
                : `<span style="font-size:var(--text-sm); color:var(--text-muted);">点上方方向键，一步步排好程序…</span>`
            }
          </div>

          <div style="display:flex; gap:8px; flex-wrap:wrap;">
            <button type="button" class="primary-action-btn" id="mazeRunBtn" ${this.state.mazeRunning ? "disabled" : ""}>出发运行！</button>
            <button type="button" class="secondary-action-btn" id="mazeUndoBtn">撤销</button>
            <button type="button" class="secondary-action-btn" id="mazeClearBtn">清空</button>
            <button type="button" class="secondary-action-btn" id="mazeHintBtn">示范路线</button>
          </div>

          ${
            this.state.mazeStatus
              ? `<div class="equation-box" style="${this.state.mazeBumpStep >= 0 ? "background:var(--retry-soft);border-color:var(--retry);color:var(--retry);" : ""}">${this.state.mazeStatus}</div>`
              : `<div style="font-size:var(--text-sm); color:var(--text-secondary);">提示：${lv.sampleEq}</div>`
          }
        </div>
      </div>
    `;

    stage.querySelectorAll("[data-mlvl]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const idx = Number(btn.dataset.mlvl);
        this._loadMazeLevel(idx);
        this.speak(MAZE_LEVELS[idx].introAudio, { clipSlot: "speak_explain_a" });
      });
    });

    stage.querySelectorAll("[data-dir]").forEach((btn) => {
      btn.addEventListener("click", () => {
        if (this.state.mazeRunning || this.state.mazeProg.length >= 10) return;
        this.state.mazeProg.push(btn.dataset.dir);
        this.state.mazeBumpStep = -1;
        this._renderChapter();
      });
    });

    $("mazeRunBtn").addEventListener("click", () => this._runMazeProgram());
    $("mazeUndoBtn").addEventListener("click", () => {
      if (this.state.mazeRunning) return;
      this.state.mazeProg.pop();
      this.state.mazePos = [...lv.start];
      this.state.mazeTrail = [];
      this.state.mazeBumpStep = -1;
      this._renderChapter();
    });
    $("mazeClearBtn").addEventListener("click", () => this._loadMazeLevel(lv.id));
    $("mazeHintBtn").addEventListener("click", () => this._runOptimalMazeDemo());
  }

  // 12. Future Robot Builder
  _renderBuilder(stage) {
    const cfg = this.state.robotCfg;
    const headObj = BUILDER_CATALOG.head.find((x) => x.id === cfg.head);
    const bodyObj = BUILDER_CATALOG.body.find((x) => x.id === cfg.body);
    const moveObj = BUILDER_CATALOG.move.find((x) => x.id === cfg.move);
    const toolObj = BUILDER_CATALOG.tool.find((x) => x.id === cfg.tool);

    const subjSet = new Set(["数学", "科学", "美术", ...headObj.subjects, ...bodyObj.subjects, ...moveObj.subjects, ...toolObj.subjects]);
    const orderedSubj = ALL_SEVEN_SUBJECTS.filter((s) => subjSet.has(s));

    stage.innerHTML = `
      <div class="builder-layout">
        <div class="builder-preview">
          ${renderCustomRobotSvg(cfg)}
          <strong style="font-size:var(--text-heading); color:var(--text-primary);">${cfg.name}</strong>
          <button type="button" class="secondary-action-btn" id="nextRobotNameBtn">换个名字</button>
          <button type="button" class="primary-action-btn" id="launchRobotBtn" style="width:100%;">启动我的未来机器人！</button>
        </div>

        <div class="builder-controls">
          <div class="builder-group">
            <span class="builder-group-label">头部传感器（感知）</span>
            <div class="builder-options">
              ${BUILDER_CATALOG.head.map((x) => `<button type="button" class="builder-opt-btn ${cfg.head === x.id ? "is-active" : ""}" data-bk="head" data-bv="${x.id}">${x.label}</button>`).join("")}
            </div>
          </div>
          <div class="builder-group">
            <span class="builder-group-label">身体与芯片（思考）</span>
            <div class="builder-options">
              ${BUILDER_CATALOG.body.map((x) => `<button type="button" class="builder-opt-btn ${cfg.body === x.id ? "is-active" : ""}" data-bk="body" data-bv="${x.id}">${x.label}</button>`).join("")}
            </div>
          </div>
          <div class="builder-group">
            <span class="builder-group-label">移动机构（行动）</span>
            <div class="builder-options">
              ${BUILDER_CATALOG.move.map((x) => `<button type="button" class="builder-opt-btn ${cfg.move === x.id ? "is-active" : ""}" data-bk="move" data-bv="${x.id}">${x.label}</button>`).join("")}
            </div>
          </div>
          <div class="builder-group">
            <span class="builder-group-label">工作工具与外壳配色</span>
            <div class="builder-options">
              ${BUILDER_CATALOG.tool.map((x) => `<button type="button" class="builder-opt-btn ${cfg.tool === x.id ? "is-active" : ""}" data-bk="tool" data-bv="${x.id}">${x.label}</button>`).join("")}
              ${BUILDER_CATALOG.colors.map((c) => `<button type="button" class="builder-opt-btn ${cfg.colorHex === c.hex ? "is-active" : ""}" data-color="${c.hex}" data-cname="${c.name}" style="${cfg.colorHex === c.hex ? "" : `border-color:${c.hex}`}">${c.name}</button>`).join("")}
            </div>
          </div>

          <div class="manual-sheet">
            <strong>📋 ${cfg.name} · 专属学科说明书</strong><br />
            要造出它，需要学好：<strong>${orderedSubj.join(" · ")}</strong>（数学排第一！）<br />
            ${
              cfg.launched
                ? `<strong>✨ 我的梦想宣言：</strong>「我长大想造一台 ${cfg.name}，${toolObj.job}，所以我要学好${orderedSubj.slice(0, 3).join("、")}！」`
                : "点左侧「启动我的未来机器人！」生成你的梦想宣言！"
            }
          </div>
        </div>
      </div>
    `;

    stage.querySelectorAll("[data-bk]").forEach((btn) => {
      btn.addEventListener("click", () => {
        cfg[btn.dataset.bk] = btn.dataset.bv;
        this._renderChapter();
      });
    });
    stage.querySelectorAll("[data-color]").forEach((btn) => {
      btn.addEventListener("click", () => {
        cfg.colorHex = btn.dataset.color;
        cfg.colorName = btn.dataset.cname;
        this._renderChapter();
      });
    });
    $("nextRobotNameBtn").addEventListener("click", () => {
      const i = (BUILDER_CATALOG.names.indexOf(cfg.name) + 1) % BUILDER_CATALOG.names.length;
      cfg.name = BUILDER_CATALOG.names[i];
      this._renderChapter();
    });
    $("launchRobotBtn").addEventListener("click", () => {
      cfg.launched = true;
      this._renderChapter();
      this.speak("ch12_intro", { clipSlot: "react_celebrate" });
    });
  }

  // 13. Quick Quiz
  _handleQuizOption(optIdx) {
    const qIdx = this.state.quizIdx;
    const item = QUIZ_QUESTIONS[qIdx];
    if (optIdx === item.answer) {
      this.state.quizSolved.add(qIdx);
      this.state.quizWrongChoice = null;
      this.state.quizFeedback = item.okText;
      this._renderChapter();
      const allDone = this.state.quizSolved.size === QUIZ_QUESTIONS.length;
      this.speak(allDone ? "ch13_all_ok" : item.okAudio, { clipSlot: "react_celebrate" });
    } else {
      this.state.quizWrongChoice = optIdx;
      this.state.quizFeedback = item.hintText;
      this._renderChapter();
      this.speak(item.hintAudio, { clipSlot: "think_chin" });
    }
  }

  _renderQuiz(stage) {
    const qIdx = this.state.quizIdx;
    const item = QUIZ_QUESTIONS[qIdx];
    const isSolved = this.state.quizSolved.has(qIdx);

    stage.innerHTML = `
      <div class="stage-stack">
        <div class="tf-progress-row">
          <div class="tf-tabs">
            ${QUIZ_QUESTIONS.map(
              (_, i) =>
                `<button type="button" class="tf-tab ${i === qIdx ? "is-active" : ""} ${this.state.quizSolved.has(i) ? "is-done" : ""}" data-qi="${i}">第 ${i + 1} 题</button>`,
            ).join("")}
          </div>
          <span style="font-size:var(--text-sm); font-weight:700; color:var(--text-secondary);">答对 ${this.state.quizSolved.size} / 4 题 · 答错不扣分</span>
        </div>

        <div class="exact-card">
          <h3 style="margin:0; font-size:var(--text-heading); font-weight:800;">${item.q}</h3>
          <div class="quiz-options">
            ${item.options
              .map((opt, i) => {
                const cls =
                  isSolved && i === item.answer
                    ? "is-correct"
                    : this.state.quizWrongChoice === i
                      ? "is-wrong"
                      : "";
                return `<button type="button" class="quiz-option-btn ${cls}" data-qopt="${i}">${opt}</button>`;
              })
              .join("")}
          </div>
          ${
            this.state.quizFeedback
              ? `<div class="tf-reveal ${isSolved ? "" : "is-surprise"}">
                  <div class="tf-reveal-verdict">${isSolved ? "🎉 答对啦，充电成功！" : "🛠️ 没关系，调试一下！"}</div>
                  <p class="tf-reveal-desc">${this.state.quizFeedback}</p>
                </div>`
              : `<p style="margin:0; font-size:var(--text-sm); color:var(--text-secondary);">伸出 1、2、3 根手指比出你的答案，再点击选项验证！</p>`
          }
        </div>

        <div style="display:flex; justify-content:space-between; gap:10px; margin-top:auto;">
          <button type="button" class="secondary-action-btn" id="readQuizBtn">重听本题语音</button>
          ${
            qIdx < QUIZ_QUESTIONS.length - 1
              ? `<button type="button" class="primary-action-btn" id="nextQuizBtn">下一题 →</button>`
              : `<button type="button" class="primary-action-btn" id="quizToSummary">去课堂小结看知识树 →</button>`
          }
        </div>
      </div>
    `;

    stage.querySelectorAll("[data-qi]").forEach((btn) => {
      btn.addEventListener("click", () => {
        this.state.quizIdx = Number(btn.dataset.qi);
        this.state.quizWrongChoice = null;
        this.state.quizFeedback = "";
        this._renderChapter();
        this.speak(QUIZ_QUESTIONS[this.state.quizIdx].qAudio, { clipSlot: "think_chin" });
      });
    });

    stage.querySelectorAll("[data-qopt]").forEach((btn) => {
      btn.addEventListener("click", () => this._handleQuizOption(Number(btn.dataset.qopt)));
    });

    $("readQuizBtn").addEventListener("click", () => this.speak(item.qAudio, { clipSlot: "think_chin" }));
    const nextQ = $("nextQuizBtn");
    if (nextQ) {
      nextQ.addEventListener("click", () => {
        this.state.quizIdx += 1;
        this.state.quizWrongChoice = null;
        this.state.quizFeedback = "";
        this._renderChapter();
        this.speak(QUIZ_QUESTIONS[this.state.quizIdx].qAudio, { clipSlot: "think_chin" });
      });
    }
    const toSum = $("quizToSummary");
    if (toSum) toSum.addEventListener("click", () => this.goToChapter(13, { speak: true }));
  }

  // 14. Knowledge Tree Summary
  _renderSummary(stage) {
    stage.innerHTML = `
      <div class="chalkboard-panel">
        <div class="chalk-step-bar">
          <strong style="font-size:var(--text-body); color:#FFE49E;">🌳 课堂知识树 · 点亮每一条知识枝干</strong>
          <span style="font-size:var(--text-sm); opacity:0.85;">已点亮 ${this.state.treeLit.size} / 4 问</span>
        </div>
        <div class="tree-branch-grid">
          ${KNOWLEDGE_TREE_ITEMS.map((item, i) => {
            const lit = this.state.treeLit.has(i);
            return `
              <button type="button" class="tree-branch ${lit ? "is-lit" : ""}" data-tree="${i}">
                <h3>${item.q}</h3>
                <p>${lit ? item.a : "点击点亮这一条知识枝干…"}</p>
              </button>`;
          }).join("")}
        </div>
        <div class="chalk-mantra">
          「每一门课都有用，数学用得最多！学好每一门课，我也能造机器人！」
        </div>
        <div class="chalk-action-row">
          <button type="button" class="primary-action-btn" id="readTreeBtn">全班大声齐读总结！</button>
          <button type="button" class="chalk-step-btn" id="treeToFinale">进入毕业典礼 →</button>
        </div>
      </div>
    `;

    stage.querySelectorAll("[data-tree]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const i = Number(btn.dataset.tree);
        this.state.treeLit.add(i);
        this._renderChapter();
        this.speak(KNOWLEDGE_TREE_ITEMS[i].audio, { clipSlot: "speak_explain_a" });
      });
    });
    $("readTreeBtn").addEventListener("click", () => {
      [0, 1, 2, 3].forEach((i) => this.state.treeLit.add(i));
      this._renderChapter();
      this.speak("ch14_read", { clipSlot: "react_celebrate" });
    });
    $("treeToFinale").addEventListener("click", () => this.goToChapter(14, { speak: true }));
  }

  // 15. Graduation Finale
  _chargeFullEnergy() {
    this.state.chargedFull = true;
    this._bumpEnergy(10);
    this._renderChapter();
    this.speak("ch15_full", { clipSlot: "react_celebrate" });
  }

  _renderFinale(stage) {
    const full = this.state.chargedFull;
    stage.innerHTML = `
      <div class="stage-grid-2">
        <div class="stage-stack">
          <div class="cert-frame">
            <h3 class="cert-title">🏆 小小机器人工程师 · 毕业证书</h3>
            <div style="text-align:center;">
              <label for="certNameInput" class="sr-only">输入班级或学生姓名</label>
              <input id="certNameInput" class="cert-name-input" type="text" value="${this.state.certStudentName.replace(/"/g, "&quot;")}" />
            </div>
            <p style="margin:0; text-align:center; font-size:var(--text-sm); line-height:1.65; color:var(--text-primary);">
              已完成《一年级机器人启蒙课（40 分钟）》全部 8 项任务与 4 个小课堂，掌握机器人的三大本领、像素数字、准确指令、程序顺序与调试精神！
            </p>
            <div style="text-align:center; font-weight:800; color:var(--accent-strong);">
              「爱数学！爱科学！长大我来造机器人！」
            </div>
          </div>

          <div class="homework-box">
            <strong>🏠 回家小任务：</strong>在家里找一找哪里藏着数字（空调温度、电梯楼层、洗衣机定时、微波炉时间），讲给爸爸妈妈听：机器人和电器都靠这些数字工作！
          </div>

          <div style="display:flex; gap:10px; flex-wrap:wrap;">
            <button type="button" class="primary-action-btn" id="chargeFinalBtn">
              ${full ? "能量 10/10 已充满 · 重听祝贺！" : "3 · 2 · 1 全班齐喊：充电！"}
            </button>
            <button type="button" class="secondary-action-btn" id="byeWaveBtn">挥手下课再见</button>
          </div>
        </div>

        <div class="bobo-showcase-pad">
          ${renderBoboSvg(full ? "cheer" : "happy", 196)}
          <div class="bobo-status-caption">
            ${full ? "波波能量 10/10 满格！恭喜毕业！" : "点击左侧「充电！」点亮第 10 格能量！"}
          </div>
        </div>
      </div>
    `;

    $("certNameInput").addEventListener("input", (e) => {
      this.state.certStudentName = e.target.value;
    });
    $("chargeFinalBtn").addEventListener("click", () => this._chargeFullEnergy());
    $("byeWaveBtn").addEventListener("click", () => this.speak("ch15_bye", { clipSlot: "greet_wave" }));
  }
}

const app = new RoboticsDemoApp();
app.init().catch((err) => {
  console.error("Failed to initialize Companion-Space Robotics Demo:", err);
  const stage = $("lessonStage");
  if (stage) {
    stage.innerHTML = `<p class="loading" role="alert">课堂资源加载失败，请通过本地 HTTP 服务器或 GitHub Pages 打开本页面。</p>`;
  }
});
