/**
 * A tutor who breathes, blinks, looks about and speaks, drawn from one untouched portrait.
 *
 * The plain picture always lies underneath the canvas, and the canvas shows only frames that were
 * really drawn. So without WebGL, after a lost context or while something still loads there is a
 * picture, never an empty box. With reduced motion there is nothing but the picture.
 */
import {
  legacyPoseActionToStill,
  oneShotToInstantAction,
  resolveDesiredStill,
  resolveStillUrl,
  situationToTutorPose,
} from "./choreographer";
import { compilePortrait, parsePortrait, type PortraitGeometry, type PortraitLandmarks } from "./portrait-landmarks";
import { PortraitMotion, type PortraitActivity } from "./portrait-motion";
import { PortraitRenderer, type PortraitView } from "./portrait-renderer";
import type {
  AudioLipSyncFrame,
  BoardTargetDirective,
  ClassroomAvatarAction,
  InstantAction,
  ITutorVideoDriver,
  OneShotKind,
  SemanticCueDirective,
  Situation,
  StillSlot,
  TutorEmotion,
  TutorPose,
  VideoAvatarRuntimeConfig,
  VideoDriverCapabilities,
  VideoDriverStatusEvent,
  WordTiming,
} from "./types";

type Expression = StillSlot | "anchor";
type Picture = ImageBitmap | HTMLImageElement;

const INSTANT_ACTIONS: readonly InstantAction[] = [
  "greet",
  "empathy_nod",
  "think_chin",
  "praise_thumbs_up",
  "praise_clap",
  "gentle_encourage",
  "board_point",
  "farewell",
];

const ACTIVITY: Readonly<Record<Situation, PortraitActivity>> = {
  loading: "rest",
  preparing: "think",
  idle: "rest",
  thinking: "think",
  speaking: "speak",
  speaking_board: "speak",
  listening: "listen",
  wait: "listen",
  review: "think",
  paused: "rest",
  frozen: "rest",
  ended: "rest",
};

const POSE_SITUATION: Readonly<Record<TutorPose, Situation>> = {
  greeting: "speaking",
  lecturing: "speaking",
  board_guiding: "speaking_board",
  listening_empathy: "listening",
  thinking: "thinking",
  feedback_reaction: "idle",
  idle_companion: "idle",
};

const INSTANT_ONE_SHOT: Readonly<Record<InstantAction, OneShotKind | null>> = {
  greet: "greet",
  empathy_nod: "ack",
  think_chin: null,
  praise_thumbs_up: "praise",
  praise_clap: "celebrate",
  gentle_encourage: "encourage",
  board_point: "board_point",
  farewell: "farewell",
};

/** Depths of the nods that go with a reaction, in pixels of a typical portrait. */
const NODS: Readonly<Partial<Record<OneShotKind, readonly number[]>>> = {
  greet: [3.5],
  farewell: [5],
  ack: [4, 2],
  praise: [4.5, 2.5],
  surprise: [4.5, 2.5],
  celebrate: [4.5, 2.5],
  comfort: [3],
  encourage: [4],
};

/** A mood shows for a moment. "Warm" is how the portraits are painted. */
const MOOD: Readonly<Record<TutorEmotion, Expression>> = {
  neutral: "anchor",
  warm: "anchor",
  cheerful: "cheerful",
  curious: "curious",
  focused: "focused",
  playful: "playful",
  concerned: "caring",
};

/** Where the board stands when nobody says where to look: to the right of the tutor. */
const BOARD = { x: 0.78, y: 0.06 };
const EXPRESSION_SECONDS = 2.6;
const FADE_IN_SECONDS = 0.28;
const FADE_OUT_SECONDS = 0.24;
/** How long the browser may take to give a lost WebGL context back. */
const CONTEXT_PATIENCE_MS = 5000;

function prefersReducedMotion(explicit?: boolean): boolean {
  if (typeof explicit === "boolean") return explicit;
  return typeof window.matchMedia === "function" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

async function load(url: string): Promise<Response> {
  const response = await fetch(url, { credentials: "same-origin" });
  if (!response.ok) throw new Error(`${url} answered with ${response.status}.`);
  return response;
}

async function loadLandmarks(url: string): Promise<PortraitLandmarks> {
  return parsePortrait(await (await load(url)).json());
}

/** Decoded away from the main thread where the browser can do that. */
async function loadPicture(url: string): Promise<Picture> {
  if (typeof createImageBitmap === "function") return createImageBitmap(await (await load(url)).blob());
  const image = new Image();
  image.src = url;
  await image.decode();
  return image;
}

function release(picture: Picture): void {
  if ("close" in picture) picture.close();
}

export class LivingPortraitDriver implements ITutorVideoDriver {
  readonly id = "living-portrait";

  private root: HTMLDivElement | null = null;
  private pictures: [HTMLImageElement, HTMLImageElement] | null = null;
  private front: 0 | 1 = 0;
  private canvas: HTMLCanvasElement | null = null;
  private renderer: PortraitRenderer | null = null;
  private geometry: PortraitGeometry | null = null;
  private motion: PortraitMotion | null = null;
  private size = { width: 1080, height: 1920 };
  private view: PortraitView = [0, 0, 1080, 1920];

  private anchorImage = "";
  private stills: Partial<Record<StillSlot, string>> = {};
  private hasClips = false;
  private reducedMotion = false;

  private situation: Situation = "idle";
  private pose: TutorPose = "idle_companion";
  /** Situations say more than poses; once one has arrived, poses are only noted. */
  private hasSituation = false;
  private emotion: TutorEmotion | null = null;
  private boardTarget: { x: number; y: number } | null = null;
  private currentGen = 0;

  /** The expression that should be seen, for how many more seconds, and the one the graphics card holds. */
  private wanted: { still: StillSlot; url: string; seconds: number } | null = null;
  private loaded: StillSlot | null = null;
  private loading = false;
  private faded = 0;
  private momentTimer: number | undefined;

  private telemetryAt = -Infinity;
  private inView = true;
  private suspended = false;
  private contextLost = false;
  private contextTimer: number | undefined;
  private frameRequest: number | null = null;
  private lastFrame = 0;
  private resizes: ResizeObserver | null = null;
  private sightings: IntersectionObserver | null = null;
  private mountSeq = 0;
  private readonly listeners = new Set<(event: VideoDriverStatusEvent) => void>();

  getCapabilities(): VideoDriverCapabilities {
    return {
      tier: "puppet",
      lipSyncQuality: "mouth_overlay",
      supportsInstantActions: INSTANT_ACTIONS,
      supportsCustomActionPrompt: false,
      hasMeteredCost: false,
    };
  }

  /** Shows the picture at once; done when it moves, or when it is clear that it cannot. */
  async mount(container: HTMLElement, config: VideoAvatarRuntimeConfig): Promise<void> {
    await this.unmount();
    const seq = this.mountSeq;
    this.anchorImage = config.anchorImage;
    this.stills = config.loopPack?.stills ?? {};
    this.hasClips = Boolean(config.loopPack?.clips?.idle_breathe);
    this.reducedMotion = prefersReducedMotion(config.reducedMotion);
    this.showPicture(container, config.name);
    if (this.reducedMotion) {
      this.emit({ state: "ready", tier: "puppet" });
      return;
    }

    try {
      const manifest =
        config.puppet?.manifestUrl ?? `/static/avatars/packs/${config.characterId}/portrait.json`;
      const [landmarks, picture] = await Promise.all([loadLandmarks(manifest), loadPicture(this.anchorImage)]);
      try {
        if (seq === this.mountSeq) await this.bringToLife(landmarks, picture, seq, config.random);
      } finally {
        release(picture);
      }
    } catch (error) {
      if (seq === this.mountSeq) this.fail(error instanceof Error ? error.message : String(error));
    }
  }

  async unmount(): Promise<void> {
    this.mountSeq += 1;
    this.rest();
    this.root?.remove();
    this.root = null;
    this.pictures = null;
    this.front = 0;
    this.situation = "idle";
    this.pose = "idle_companion";
    this.hasSituation = false;
    this.emotion = null;
    this.boardTarget = null;
    this.suspended = false;
  }

  pushSpeechLevel(level: number): void {
    // The telemetry of the same sound knows more than its loudness.
    if (performance.now() - this.telemetryAt > 500) this.motion?.hearLevel(level);
  }

  pushAudioTelemetry(frame: AudioLipSyncFrame): void {
    if (frame.gen && frame.gen < this.currentGen) return;
    this.telemetryAt = performance.now();
    this.motion?.hear(frame);
  }

  pushWordTimings(timings: WordTiming[], startAtMs = Date.now()): void {
    if (this.awake) this.motion?.expectWords(timings, (startAtMs - Date.now()) / 1000);
  }

  setPose(pose: TutorPose, gen: number): void {
    if (!this.accept(gen)) return;
    this.pose = pose;
    this.note("pose", pose);
    if (!this.hasSituation) this.follow(POSE_SITUATION[pose]);
  }

  setSituation(situation: Situation, _sentenceSeq: number, gen: number): void {
    if (!this.accept(gen)) return;
    this.hasSituation = true;
    this.pose = situationToTutorPose(situation);
    this.note("pose", this.pose);
    this.follow(situation);
  }

  setMood(emotion: TutorEmotion, _intensity: number, gen: number): void {
    if (!this.accept(gen)) return;
    const before = this.emotion;
    this.emotion = emotion;
    this.note("emotion", emotion);
    // The first mood is how the lesson begins, not a change of heart.
    if (before !== null && before !== emotion) this.express(MOOD[emotion]);
  }

  triggerOneShot(kind: OneShotKind, gen: number): void {
    if (!this.accept(gen)) return;
    this.note("action", oneShotToInstantAction(kind) ?? kind);
    const toBoard = kind === "board_point" || kind === "board_glance";
    if (toBoard) this.motion?.glance(this.boardTarget ?? BOARD, kind === "board_point" ? 3.2 : 1.6);
    this.motion?.nodYes(...(NODS[kind] ?? []));
    // Painted eyes cannot look at the board, so the living face does that.
    if (!toBoard || this.reducedMotion) this.express(resolveDesiredStill("idle", kind));
  }

  triggerInstantAction(action: InstantAction, gen: number): void {
    const oneShot = INSTANT_ONE_SHOT[action];
    if (oneShot) this.triggerOneShot(oneShot, gen);
    else if (this.accept(gen)) this.express("thinking");
    this.note("action", action);
  }

  triggerClassroomAction(action: ClassroomAvatarAction, gen: number): void {
    if (action === "board_point" || action === "board_glance") this.triggerOneShot(action, gen);
    else if (action === "react_praise") this.triggerOneShot("praise", gen);
    else if (action === "react_comfort") this.triggerOneShot("comfort", gen);
    else if (action === "hinting") this.triggerOneShot("hint", gen);
    else this.setSituation(action === "explaining" ? "speaking" : action, 0, gen);
  }

  setBoardTarget(target: BoardTargetDirective | null, gen = 0): void {
    if (!this.accept(gen)) return;
    this.boardTarget = target?.active ? { x: target.x, y: target.y } : null;
    this.note("boardTarget", target?.active ? (target.targetId ?? `${target.x.toFixed(2)},${target.y.toFixed(2)}`) : null);
    this.motion?.setBoard(this.boardTarget);
  }

  applySemanticCue(cue: SemanticCueDirective, gen: number): void {
    if (!this.accept(gen)) return;
    if (cue.emotion) this.setMood(cue.emotion, 1, gen);
    if (cue.boardTarget !== undefined) this.setBoardTarget(cue.boardTarget, gen);
    if (cue.classroomAction) this.triggerClassroomAction(cue.classroomAction, gen);
    else if (cue.oneShot) this.triggerOneShot(cue.oneShot, gen);
    else if (cue.instantAction) this.triggerInstantAction(cue.instantAction, gen);
    else if (cue.look === "board") this.setSituation("speaking_board", 0, gen);
    else {
      if (cue.look === "student") this.setBoardTarget(null, gen);
      if (cue.pose) this.setPose(cue.pose, gen);
    }
  }

  /** Hold one expression until something else happens; "anchor" goes back to the living portrait. */
  showStill(still: Expression): void {
    this.express(still, Infinity);
  }

  interrupt(gen: number): void {
    this.currentGen = Math.max(this.currentGen, gen);
    this.motion?.hush();
    this.boardTarget = null;
    this.motion?.setBoard(null);
    this.pose = "listening_empathy";
    this.note("pose", this.pose);
    this.note("action", null);
    this.note("boardTarget", null);
    this.express("anchor", Infinity);
    this.follow("listening");
  }

  async suspend(_reason: string): Promise<void> {
    this.suspended = true;
    this.run();
    this.emit({ state: "suspended", tier: "puppet" });
  }

  async resume(): Promise<void> {
    this.suspended = false;
    this.run();
    this.emit({ state: "ready", tier: "puppet" });
  }

  onStatusChange(cb: (event: VideoDriverStatusEvent) => void): () => void {
    this.listeners.add(cb);
    return () => this.listeners.delete(cb);
  }

  /** One step of the performance; also for tests, which have no animation frames. */
  advanceFrame(seconds: number): void {
    const { motion } = this;
    if (!motion) return;
    motion.advance(seconds);
    this.fadeExpression(seconds);
    this.paint();
  }

  private accept(gen: number): boolean {
    if (gen > 0 && gen < this.currentGen) return false;
    this.currentGen = Math.max(this.currentGen, gen);
    return true;
  }

  private note(name: string, value: string | null): void {
    if (!this.root) return;
    if (value === null) delete this.root.dataset[name];
    else this.root.dataset[name] = value;
  }

  private emit(event: VideoDriverStatusEvent): void {
    for (const listener of this.listeners) listener(event);
  }

  private showPicture(container: HTMLElement, name: string): void {
    const root = document.createElement("div");
    root.className = "tvb-surface tvb-portrait";
    root.dataset.tier = "puppet";
    root.dataset.reducedMotion = String(this.reducedMotion);
    this.pictures = [document.createElement("img"), document.createElement("img")];
    this.pictures.forEach((picture, i) => {
      picture.className = "tvb-anchor tvb-still-layer";
      picture.decoding = "async";
      picture.alt = i === 0 ? name : "";
      picture.style.opacity = i === 0 ? "1" : "0";
    });
    this.pictures[0].src = this.anchorImage;
    this.pictures[1].setAttribute("aria-hidden", "true");
    root.append(...this.pictures);
    this.root = root;
    this.note("pose", this.pose);
    this.note("situation", this.situation);
    this.note("still", "anchor");
    container.replaceChildren(root);
  }

  private async bringToLife(landmarks: PortraitLandmarks, picture: Picture, seq: number, random?: () => number): Promise<void> {
    const geometry = compilePortrait(landmarks);
    const renderer = await PortraitRenderer.create(geometry, landmarks.canvas, picture);
    const { root } = this;
    if (seq !== this.mountSeq || !root) {
      renderer?.dispose();
      return;
    }
    if (!renderer) throw new Error("This browser cannot draw the portrait with WebGL 2.");
    const { canvas } = renderer;
    canvas.className = "tvb-canvas";
    canvas.setAttribute("aria-hidden", "true");
    canvas.style.opacity = "0";
    this.size = landmarks.canvas;
    this.canvas = canvas;
    this.geometry = geometry;
    this.renderer = renderer;
    this.motion = new PortraitMotion(geometry, random);
    this.motion.setActivity(ACTIVITY[this.situation]);
    this.motion.setBoard(this.boardTarget);

    canvas.addEventListener("webglcontextlost", this.onContextLost);
    canvas.addEventListener("webglcontextrestored", this.onContextRestored);
    document.addEventListener("visibilitychange", this.onVisibilityChange);
    root.append(canvas);
    if (typeof ResizeObserver !== "undefined") {
      this.resizes = new ResizeObserver(() => this.fit());
      this.resizes.observe(root);
    }
    if (typeof IntersectionObserver !== "undefined") {
      this.sightings = new IntersectionObserver(
        (entries) => {
          this.inView = entries.at(-1)?.isIntersecting ?? true;
          this.run();
        },
        { threshold: 0.05 },
      );
      this.sightings.observe(root);
    }
    // The first frame is the portrait as painted, so nobody sees the canvas take over.
    this.fit();
    this.run();
    this.emit({ state: "ready", tier: "puppet" });
  }

  /** Stop everything that costs something. The picture stays. */
  private rest(): void {
    if (this.frameRequest !== null) cancelAnimationFrame(this.frameRequest);
    this.frameRequest = null;
    window.clearTimeout(this.momentTimer);
    window.clearTimeout(this.contextTimer);
    this.resizes?.disconnect();
    this.sightings?.disconnect();
    this.resizes = null;
    this.sightings = null;
    document.removeEventListener("visibilitychange", this.onVisibilityChange);
    this.canvas?.removeEventListener("webglcontextlost", this.onContextLost);
    this.canvas?.removeEventListener("webglcontextrestored", this.onContextRestored);
    this.canvas?.remove();
    this.renderer?.dispose();
    this.renderer = null;
    this.canvas = null;
    this.geometry = null;
    this.motion = null;
    this.wanted = null;
    this.loaded = null;
    this.loading = false;
    this.faded = 0;
    this.inView = true;
    this.contextLost = false;
    this.telemetryAt = -Infinity;
  }

  private fail(reason: string): void {
    this.rest();
    this.emit({
      state: "degraded",
      tier: "puppet",
      code: "portrait_unavailable",
      reason,
      fallbackTier: this.hasClips ? "loop_pack" : "static",
    });
  }

  private follow(situation: Situation): void {
    const before = this.situation;
    this.situation = situation;
    this.note("situation", situation);
    if (this.reducedMotion) {
      if (this.momentTimer === undefined) this.swapPicture(this.usualExpression());
      return;
    }
    // What was held on request ends when the lesson moves on.
    if (situation !== before && this.wanted?.seconds === Infinity) this.wanted = null;
    this.motion?.setActivity(ACTIVITY[situation]);
    if (situation === "speaking_board" && before !== situation && !this.boardTarget) this.motion?.glance(BOARD, 2.4);
    this.run();
  }

  /** What reduced motion shows between two reactions. */
  private usualExpression(): Expression {
    return this.hasSituation ? resolveDesiredStill(this.situation, null) : legacyPoseActionToStill(this.pose, null);
  }

  private express(desired: Expression, seconds = EXPRESSION_SECONDS): void {
    if (this.reducedMotion) {
      window.clearTimeout(this.momentTimer);
      this.momentTimer = undefined;
      this.swapPicture(desired);
      if (seconds === Infinity) return;
      this.momentTimer = window.setTimeout(() => {
        this.momentTimer = undefined;
        this.note("action", null);
        this.swapPicture(this.usualExpression());
      }, seconds * 1000);
      return;
    }
    const { still, url } = resolveStillUrl(this.stills, this.anchorImage, desired);
    this.wanted = still === "anchor" ? null : { still, url, seconds };
    if (this.wanted && this.loaded === null) void this.loadExpression();
  }

  private async loadExpression(): Promise<void> {
    const { wanted, mountSeq: seq } = this;
    if (!wanted || !this.motion || this.loading) return;
    this.loading = true;
    // A missing expression is no reason to stop: the portrait goes on without it.
    const picture = await loadPicture(wanted.url).catch(() => null);
    if (seq !== this.mountSeq || !this.renderer) {
      if (picture) release(picture);
      return;
    }
    this.loading = false;
    if (picture && !this.contextLost && this.wanted?.still === wanted.still) {
      this.renderer.setStill(picture, this.geometry?.stills.get(wanted.still) ?? null);
      this.loaded = wanted.still;
    } else if (this.wanted === wanted) this.wanted = null;
    if (picture) release(picture);
    if (this.wanted && this.loaded === null) void this.loadExpression();
  }

  private fadeExpression(seconds: number): void {
    const { motion, geometry, wanted } = this;
    if (!motion || !geometry) return;
    // A painted mouth that does not move must not be seen while the tutor speaks.
    const mute = wanted !== null && wanted.seconds !== Infinity && !geometry.stills.has(wanted.still);
    if (mute && (motion.speaking || ACTIVITY[this.situation] === "speak")) this.wanted = null;
    const shown = this.wanted !== null && this.wanted.still === this.loaded;
    if (shown && (this.wanted!.seconds -= seconds) <= 0) this.wanted = null;
    this.faded = Math.max(0, Math.min(1, this.faded + (shown ? seconds / FADE_IN_SECONDS : -seconds / FADE_OUT_SECONDS)));
    motion.pose.still = this.faded * this.faded * (3 - 2 * this.faded);
    this.note("still", shown && this.loaded ? this.loaded : "anchor");
    if (this.loaded !== null && !shown && this.faded === 0) {
      this.renderer?.setStill(null, null);
      this.loaded = null;
      if (this.wanted) void this.loadExpression();
    }
  }

  /** Cross-fade the plain pictures; only for reduced motion. */
  private swapPicture(desired: Expression): void {
    if (!this.pictures) return;
    const { still, url } = resolveStillUrl(this.stills, this.anchorImage, desired);
    if (this.root?.dataset.still === still) return;
    this.note("still", still);
    const before = this.pictures[this.front];
    this.front = this.front === 0 ? 1 : 0;
    const next = this.pictures[this.front];
    if (next.getAttribute("src") !== url) next.src = url;
    next.style.opacity = "1";
    before.style.opacity = "0";
  }

  /** Show the same part of the picture as the plain one underneath, in pixels of the screen. */
  private fit(): void {
    const { root, canvas, pictures, size } = this;
    if (!root || !canvas || !pictures || !root.clientWidth || !root.clientHeight) return;
    const scale = Math.max(root.clientWidth / size.width, root.clientHeight / size.height);
    const across = root.clientWidth / scale;
    const down = root.clientHeight / scale;
    const [x, y] = getComputedStyle(pictures[0]).objectPosition.split(" ").map((part) => parseFloat(part) / 100);
    this.view = [(size.width - across) * (Number.isFinite(x) ? x! : 0.5), (size.height - down) * (Number.isFinite(y) ? y! : 0.18), across, down];
    // More pixels than the picture has would only cost time.
    const density = Math.min(1, scale * (window.devicePixelRatio || 1));
    const width = Math.max(1, Math.round(across * density));
    const height = Math.max(1, Math.round(down * density));
    if (canvas.width !== width) canvas.width = width;
    if (canvas.height !== height) canvas.height = height;
    this.paint();
  }

  private paint(): void {
    if (this.motion && !this.contextLost) this.renderer?.draw(this.motion.pose, this.view);
  }

  /** Somebody can see the portrait, and it may move. */
  private get awake(): boolean {
    return (
      this.motion !== null &&
      this.inView &&
      !document.hidden &&
      !this.suspended &&
      !this.contextLost &&
      this.situation !== "frozen" &&
      this.situation !== "loading"
    );
  }

  private run(): void {
    if (!this.canvas) return;
    const { awake } = this;
    this.canvas.style.opacity = this.contextLost || this.situation === "frozen" || this.situation === "loading" ? "0" : "1";
    if (awake && this.frameRequest === null) {
      this.lastFrame = performance.now();
      this.frameRequest = requestAnimationFrame(this.onFrame);
    } else if (!awake) {
      if (this.frameRequest !== null) cancelAnimationFrame(this.frameRequest);
      this.frameRequest = null;
      this.motion?.hush();
    }
  }

  private readonly onFrame = (now: number): void => {
    this.frameRequest = requestAnimationFrame(this.onFrame);
    const since = now - this.lastFrame;
    // Breath and slow turns are smooth at 30 pictures a second; blinks, glances and words get every frame.
    const quick = this.motion!.quick || (this.faded > 0 && this.faded < 1);
    if (since < (quick ? 12.5 : 26.3)) return;
    this.lastFrame = now;
    this.advanceFrame(since / 1000);
  };

  private readonly onVisibilityChange = (): void => this.run();

  private readonly onContextLost = (event: Event): void => {
    // Without this the browser never gives the context back.
    event.preventDefault();
    this.contextLost = true;
    this.loaded = null;
    this.faded = 0;
    this.run();
    this.awaitContext();
  };

  private awaitContext(): void {
    window.clearTimeout(this.contextTimer);
    this.contextTimer = window.setTimeout(() => {
      if (document.hidden) this.awaitContext();
      else this.fail("The browser took the WebGL context away and did not give it back.");
    }, CONTEXT_PATIENCE_MS);
  }

  private readonly onContextRestored = async (): Promise<void> => {
    window.clearTimeout(this.contextTimer);
    const { mountSeq: seq } = this;
    const picture = await loadPicture(this.anchorImage).catch(() => null);
    const drawable = picture !== null && Boolean(await this.renderer?.rebuild(picture));
    if (seq === this.mountSeq && this.renderer) {
      if (drawable) {
        this.contextLost = false;
        this.paint();
        this.run();
      } else this.fail("The portrait could not be drawn again after the WebGL context was lost.");
    }
    if (picture) release(picture);
  };
}
