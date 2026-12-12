// Live Flow HD Tutor Video Stage + Real-Time Mouth Atlas Lip-Sync Compositor

const VISEME_ORDER = ["sil", "ih", "aa", "oh", "ou", "ee"];

function clamp(v, lo, hi) {
  return Math.max(lo, Math.min(hi, v));
}

function lerp(a, b, t) {
  return a + (b - a) * t;
}

function sampleTrack(clipTrack, timeMs) {
  if (!clipTrack || !clipTrack.tracks || clipTrack.tracks.length === 0) {
    return { dx: 0, dy: 0, scale: 1, rotDeg: 0, occluded: 0 };
  }
  const tracks = clipTrack.tracks;
  if (tracks.length === 1 || timeMs <= tracks[0][0]) {
    const s = tracks[0];
    return { dx: s[1], dy: s[2], scale: s[3], rotDeg: s[4], occluded: s[5] };
  }
  const last = tracks[tracks.length - 1];
  if (timeMs >= last[0]) {
    return { dx: last[1], dy: last[2], scale: last[3], rotDeg: last[4], occluded: last[5] };
  }
  let lo = 0;
  let hi = tracks.length - 1;
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1;
    if (tracks[mid][0] <= timeMs) lo = mid;
    else hi = mid;
  }
  const a = tracks[lo];
  const b = tracks[hi];
  const span = Math.max(1, b[0] - a[0]);
  const t = clamp((timeMs - a[0]) / span, 0, 1);
  return {
    dx: lerp(a[1], b[1], t),
    dy: lerp(a[2], b[2], t),
    scale: lerp(a[3], b[3], t),
    rotDeg: lerp(a[4], b[4], t),
    occluded: lerp(a[5], b[5], t),
  };
}

export class TutorStage {
  constructor(elements) {
    this.frame = elements.frame;
    this.poster = elements.poster;
    this.videoA = elements.videoA;
    this.videoB = elements.videoB;
    this.canvas = elements.canvas;
    this.ctx = this.canvas.getContext("2d");
    this.nameEl = elements.nameEl;
    this.roleEl = elements.roleEl;
    this.waveEl = elements.waveEl;

    this.tutors = [];
    this.currentTutor = null;
    this.rig = null;
    this.atlasImg = null;
    this.atlasReady = false;

    this.activeSlot = null;
    this.selectionId = 0;
    this.clipId = 0;
    this.speechId = 0;
    this.activeVideo = this.videoA;
    this.standbyVideo = this.videoB;
    this.oneShotTimer = null;

    // Audio & lip-sync state
    this.audio = new Audio();
    this.audio.crossOrigin = "anonymous";
    this.audio.preload = "auto";
    this.audioCtx = null;
    this.analyser = null;
    this.freqData = null;
    this.sourceNode = null;

    this.isSpeaking = false;
    this.isMuted = false;
    this.playbackRate = 1;
    this.currentText = "";
    this.speakStartMs = 0;
    this.smoothOpen = 0;
    this.smoothAlpha = 0;
    this.activeViseme = "sil";
    this.rafId = 0;
    this.lastFrameMs = performance.now();

    this.onSpeechEnd = null;

    this._startLoop();
  }

  async init(defaultId = "jimingge") {
    const res = await fetch("./assets/tutors-manifest.json");
    this.tutors = await res.json();
    await this.selectTutor(defaultId);
    return this.tutors;
  }

  getTutor(id) {
    return this.tutors.find((t) => t.id === id) || this.tutors[0];
  }

  async selectTutor(id) {
    const tutor = this.getTutor(id);
    if (!tutor) return;
    const selection = ++this.selectionId;
    ++this.clipId;
    clearTimeout(this.oneShotTimer);
    this.oneShotTimer = null;
    this.activeSlot = null;
    this.rig = null;
    for (const video of [this.videoA, this.videoB]) {
      video.pause();
      video.classList.remove("is-visible");
    }
    this.currentTutor = tutor;
    document.documentElement.setAttribute("data-tutor", tutor.id);
    this.nameEl.textContent = tutor.name;
    this.roleEl.textContent = tutor.title;
    this.poster.src = `${tutor.basePath}/anchor.webp`;
    this.poster.alt = `伴学老师${tutor.name}`;

    // Load lipsync rig & mouth atlas
    this.atlasReady = false;
    try {
      const rigRes = await fetch(`${tutor.basePath}/lipsync.json`);
      const rig = await rigRes.json();
      if (selection !== this.selectionId) return;
      this.rig = rig;
      if (this.rig?.canvas) {
        this.canvas.width = this.rig.canvas.width || 720;
        this.canvas.height = this.rig.canvas.height || 1280;
      }
      const img = new Image();
      img.onload = () => {
        if (selection === this.selectionId) {
          this.atlasImg = img;
          this.atlasReady = true;
        }
      };
      img.src = `${tutor.basePath}/${this.rig.atlasUrl || "mouth_atlas.webp"}`;
    } catch {
      if (selection !== this.selectionId) return;
      this.rig = null;
      this.atlasReady = false;
    }

    this.setClip(this.isSpeaking ? "speak_explain_a" : "idle_breathe", { force: true });
    return tutor;
  }

  setClip(slot, { oneShot = false, force = false } = {}) {
    if (!this.currentTutor) return;
    const validSlot = this.currentTutor.clips.includes(slot) ? slot : "idle_breathe";
    const request = ++this.clipId;

    if (this.oneShotTimer) {
      window.clearTimeout(this.oneShotTimer);
      this.oneShotTimer = null;
    }

    if (!force && this.activeSlot === validSlot && !oneShot && this.activeVideo.loop) return;
    const src = `${this.currentTutor.basePath}/${validSlot}.mp4`;
    const nextVideo = this.standbyVideo;
    const prevVideo = this.activeVideo;

    nextVideo.loop = !oneShot;
    nextVideo.muted = true;
    nextVideo.playsInline = true;
    if (nextVideo.getAttribute("data-src") !== src) {
      nextVideo.setAttribute("data-src", src);
      nextVideo.src = src;
      nextVideo.load();
    } else {
      nextVideo.currentTime = 0;
    }

    const reveal = () => {
      if (request !== this.clipId) return;
      nextVideo.classList.add("is-visible");
      prevVideo.pause();
      prevVideo.classList.remove("is-visible");
      this.activeVideo = nextVideo;
      this.standbyVideo = prevVideo;
      this.activeSlot = validSlot;
    };

    const p = nextVideo.play();
    if (p && typeof p.then === "function") {
      p.then(reveal).catch(() => {
        if (request !== this.clipId) return;
        // Keep the tutor's portrait when motion is unavailable or blocked.
        this.activeSlot = null;
        prevVideo.pause();
        prevVideo.classList.remove("is-visible");
      });
    } else {
      reveal();
    }

    if (oneShot) {
      const durMs = this.rig?.clips?.[validSlot]?.durationMs || 3800;
      this.oneShotTimer = window.setTimeout(() => {
        this.oneShotTimer = null;
        this.setClip(this.isSpeaking ? "speak_explain_a" : "idle_breathe");
      }, Math.min(durMs, 4200));
    }
  }

  setMuted(muted) {
    this.isMuted = muted;
    this.audio.muted = muted;
    if (muted && this.utterance) {
      this.utterance.onend = this.utterance.onerror = null;
      this.utterance = null;
      window.speechSynthesis.cancel();
      this._readSilently(this.speechId);
    }
  }

  setPlaybackRate(rate) {
    this.playbackRate = rate;
    this.audio.playbackRate = rate;
  }

  _ensureAnalyser() {
    if (this.analyser) {
      if (this.audioCtx?.state === "suspended") {
        this.audioCtx.resume().catch(() => {});
      }
      return;
    }
    const AC = window.AudioContext || window.webkitAudioContext;
    if (!AC) return;
    try {
      this.audioCtx = new AC();
      this.analyser = this.audioCtx.createAnalyser();
      this.analyser.fftSize = 256;
      this.analyser.smoothingTimeConstant = 0.55;
      this.sourceNode = this.audioCtx.createMediaElementSource(this.audio);
      this.sourceNode.connect(this.analyser);
      this.analyser.connect(this.audioCtx.destination);
      this.freqData = new Uint8Array(this.analyser.frequencyBinCount);
    } catch {
      this.analyser = null;
    }
  }

  speakClip(clipInfo, { clipSlot = "speak_explain_a", onEnd = null } = {}) {
    this.stopSpeech(false);
    const id = this.speechId;
    this.onSpeechEnd = onEnd;
    this.currentText = clipInfo?.text || "";
    this.speakStartMs = performance.now();
    this.isSpeaking = true;
    this.waveEl.classList.add("is-speaking");

    if (clipSlot && clipSlot !== "speak_explain_a") {
      this.setClip(clipSlot, { oneShot: true });
    } else {
      this.setClip("speak_explain_a");
    }

    if (clipInfo?.src) {
      this._ensureAnalyser();
      this.audio.src = clipInfo.src;
      this.audio.muted = this.isMuted;
      this.audio.playbackRate = this.playbackRate;
      this.audio.onended = () => this._finishSpeech(id);
      const unavailable = () => this._readSilently(id, (clipInfo.duration || 4) * 1000);
      this.audio.onerror = unavailable;
      this.audio.play()?.catch(unavailable);
      return;
    }

    // Speech and video promises can settle after a new mentor or slide has taken over.
    if (!this.isMuted && window.speechSynthesis && this.currentText) {
      try {
        const utterance = new SpeechSynthesisUtterance(this.currentText);
        this.utterance = utterance;
        utterance.lang = "zh-CN";
        utterance.rate = clamp(this.playbackRate, 0.8, 1.6);
        utterance.onend = () => this._finishSpeech(id);
        utterance.onerror = () => this._readSilently(id);
        window.speechSynthesis.speak(utterance);
        // Some devices report neither an error nor a start when no voice is installed.
        this._fallbackTimer = setTimeout(() => {
          if (this.utterance !== utterance) return;
          utterance.onend = utterance.onerror = null;
          this.utterance = null;
          window.speechSynthesis.cancel();
          this._finishSpeech(id);
        }, 4000 + Math.max(3000, this.currentText.length * 420 / this.playbackRate));
        return;
      } catch {
        // Fall through to paced subtitles.
      }
    }
    this._readSilently(id);
  }

  _readSilently(id, duration = this.currentText.length * 165) {
    if (id !== this.speechId || !this.isSpeaking) return;
    clearTimeout(this._fallbackTimer);
    const remaining = Math.max(2000, duration / this.playbackRate) - (performance.now() - this.speakStartMs);
    this._fallbackTimer = setTimeout(() => this._finishSpeech(id), Math.max(100, remaining));
  }

  stopSpeech(resetClip = true) {
    ++this.speechId;
    this.audio.onended = this.audio.onerror = null;
    if (this.utterance) {
      this.utterance.onend = this.utterance.onerror = null;
      this.utterance = null;
    }
    if (this._fallbackTimer) {
      window.clearTimeout(this._fallbackTimer);
      this._fallbackTimer = null;
    }
    this.onSpeechEnd = null;
    try {
      this.audio.pause();
      this.audio.currentTime = 0;
    } catch {
      // ignore
    }
    if (typeof window.speechSynthesis !== "undefined") {
      try {
        window.speechSynthesis.cancel();
      } catch {
        // ignore
      }
    }
    this.isSpeaking = false;
    this.waveEl.classList.remove("is-speaking");
    if (resetClip) {
      this.setClip("idle_breathe");
    }
  }

  _finishSpeech(id) {
    if (!this.isSpeaking || this.speechId !== id) return;
    this.utterance = null;
    this.audio.onended = this.audio.onerror = null;
    if (this._fallbackTimer) {
      window.clearTimeout(this._fallbackTimer);
      this._fallbackTimer = null;
    }
    const cb = this.onSpeechEnd;
    this.onSpeechEnd = null;
    this.isSpeaking = false;
    this.waveEl.classList.remove("is-speaking");
    if (!this.oneShotTimer) {
      this.setClip("idle_breathe");
    }
    if (cb) cb();
  }

  _sampleViseme(nowMs) {
    if (!this.isSpeaking) {
      return { open: 0, viseme: "sil" };
    }
    // Live audio spectral energy when playing unmuted MP3
    if (this.analyser && this.freqData && !this.audio.paused && !this.isMuted) {
      this.analyser.getByteFrequencyData(this.freqData);
      let low = 0;
      let mid = 0;
      let high = 0;
      for (let i = 1; i < 8; i++) low += this.freqData[i];
      for (let i = 8; i < 24; i++) mid += this.freqData[i];
      for (let i = 24; i < 52; i++) high += this.freqData[i];
      low /= 7 * 255;
      mid /= 16 * 255;
      high /= 28 * 255;
      const energy = low * 0.45 + mid * 0.45 + high * 0.1;
      if (energy < 0.045) {
        return { open: 0.03, viseme: "sil" };
      }
      const open = clamp(energy * 2.5, 0.12, 1);
      let viseme = "ih";
      if (energy > 0.34 && low >= mid * 0.9) viseme = "aa";
      else if (low > mid * 1.15) viseme = energy > 0.24 ? "oh" : "ou";
      else if (high > low * 0.65) viseme = "ee";
      else viseme = energy > 0.22 ? "aa" : "ih";
      return { open, viseme };
    }

    // Smooth syllable-timed fallback envelope (when muted or autoplay blocked)
    const elapsed = (nowMs - this.speakStartMs) * 0.001 * this.playbackRate;
    const syllIdx = Math.floor(elapsed * 4.8);
    const phase = (elapsed * 4.8) % 1;
    const pulse = Math.sin(phase * Math.PI);
    const ch = this.currentText[syllIdx % Math.max(1, this.currentText.length)] || "好";
    if (/[，。！？、；：“”\s]/.test(ch) || pulse < 0.18) {
      return { open: 0.02, viseme: "sil" };
    }
    let viseme = "aa";
    if (/[我哦喔多国说活过所做错波]/.test(ch)) viseme = "oh";
    else if (/[不步数图度出主住书读初]/.test(ch)) viseme = "ou";
    else if (/[一你里几题比计义理细第机]/.test(ch)) viseme = "ee";
    else if (syllIdx % 3 === 1) viseme = "ih";
    return { open: clamp(pulse * 0.92, 0.15, 0.95), viseme };
  }

  _startLoop() {
    const tick = (nowMs) => {
      const dtSec = clamp((nowMs - this.lastFrameMs) / 1000, 0.004, 0.1);
      this.lastFrameMs = nowMs;

      const { open, viseme } = this._sampleViseme(nowMs);
      const openAlpha = 1 - Math.exp(-(open > this.smoothOpen ? 24 : 14) * dtSec);
      this.smoothOpen = lerp(this.smoothOpen, open, openAlpha);
      this.activeViseme = this.smoothOpen >= 0.06 ? viseme : "sil";

      const targetAlpha = this.isSpeaking && this.smoothOpen >= 0.05 ? clamp(this.smoothOpen * 4.5, 0, 1) : 0;
      const alphaRate = targetAlpha > this.smoothAlpha ? 28 : 16;
      this.smoothAlpha = lerp(this.smoothAlpha, targetAlpha, 1 - Math.exp(-alphaRate * dtSec));

      if (this.smoothAlpha >= .02 || this.mouthWasVisible) this._renderMouth();
      this.mouthWasVisible = this.smoothAlpha >= .02;
      this.rafId = window.requestAnimationFrame(tick);
    };
    this.rafId = window.requestAnimationFrame(tick);
  }

  _renderMouth() {
    const ctx = this.ctx;
    if (!ctx) return;
    ctx.clearRect(0, 0, this.canvas.width, this.canvas.height);
    if (!this.atlasReady || !this.atlasImg || !this.rig || this.smoothAlpha < 0.02) return;

    const track = this.rig.clips?.[this.activeSlot];
    const vidMs = (this.activeVideo?.currentTime || 0) * 1000;
    const pose = sampleTrack(track, vidMs);
    if (pose.occluded > 0.7) return;

    const visemes = this.rig.visemes?.length ? this.rig.visemes : VISEME_ORDER;
    const idx = Math.max(0, visemes.indexOf(this.activeViseme));
    const pw = this.rig.mouth.width;
    const ph = this.rig.mouth.height;
    const drawX = this.rig.mouth.cx + pose.dx;
    const drawY = this.rig.mouth.cy + pose.dy;

    const visAlpha = this.smoothAlpha * clamp(1 - pose.occluded, 0, 1);
    if (visAlpha < 0.02) return;

    ctx.save();
    ctx.globalAlpha = visAlpha;
    ctx.translate(drawX, drawY);
    if (Math.abs(pose.rotDeg) > 0.04) {
      ctx.rotate((pose.rotDeg * Math.PI) / 180);
    }
    const sx = pose.scale;
    const sy = pose.scale * (0.94 + this.smoothOpen * 0.12);
    ctx.scale(sx, sy);
    ctx.drawImage(this.atlasImg, idx * pw, 0, pw, ph, -pw * 0.5, -ph * 0.5, pw, ph);
    ctx.restore();
  }
}
