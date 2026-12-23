/**
 * How a portrait moves: breath, blinks, glances, small turns of the head, hair that follows late
 * and a mouth that follows the voice. It knows nothing of the page or of WebGL, and the same
 * source of random numbers always gives the same performance.
 *
 * A student looks at a tutor for a whole lesson, so everything is small and mostly at rest.
 * Lengths are pixels of a typical portrait; `geometry.scale` fits them to this one.
 */
import { MAX_STRANDS, type PortraitGeometry } from "./portrait-landmarks";
import { restPose, type PortraitPose } from "./portrait-renderer";
import type { AudioLipSyncFrame, LipSyncViseme, WordTiming } from "./types";

export type PortraitActivity = "rest" | "listen" | "think" | "speak";

interface Glide {
  value: number;
  speed: number;
}

/** Move towards a target without overshooting; the result does not depend on the frame rate. */
function glide(state: Glide, target: number, rate: number, dt: number): number {
  const gap = state.value - target;
  const pull = (state.speed + rate * gap) * dt;
  const fade = Math.exp(-rate * dt);
  state.speed = (state.speed - rate * pull) * fade;
  state.value = target + (gap + pull) * fade;
  return state.value;
}

/** Share of the way to a new value that is done after `dt` seconds. */
function share(dt: number, time: number): number {
  return 1 - Math.exp(-dt / time);
}

function clamp(value: number, low: number, high: number): number {
  return Math.max(low, Math.min(high, value));
}

function ramp(from: number, to: number, value: number): number {
  const t = clamp((value - from) / (to - from), 0, 1);
  return t * t * (3 - 2 * t);
}

function unit(value: number | undefined): number {
  return typeof value === "number" && Number.isFinite(value) ? clamp(value, 0, 1) : 0;
}

/** In, a moment of rest, slowly out, a moment of rest. */
function breathAt(phase: number): number {
  return phase < 0.44 ? ramp(0, 0.4, phase) : 1 - ramp(0.44, 0.94, phase);
}

const BLINK_CLOSING = 0.075;
const BLINK_CLOSED = 0.035;
const BLINK_OPENING = 0.17;

/** The lids fall faster than they rise, and land softly. */
function lidAt(since: number): number {
  if (since < 0) return 0;
  if (since < BLINK_CLOSING) return ramp(0, BLINK_CLOSING, since);
  const u = (since - BLINK_CLOSING - BLINK_CLOSED) / BLINK_OPENING;
  if (u <= 0) return 1;
  if (u >= 1) return 0;
  return 1 - 3 * u + 2 * u * Math.sqrt(u);
}

type Vowel = "aa" | "ee" | "ii" | "oo" | "uu" | "fv";

/** A stressed vowel: rise of the upper lip, drop of the lower one, width, roundness, teeth. */
const VOWELS: Record<Vowel, readonly [rise: number, drop: number, width: number, round: number, teeth: number]> = {
  aa: [2.5, 21, 1, 0.3, 0.9],
  ee: [1.5, 11, 1.04, 0.25, 1],
  ii: [1, 8.5, 1.02, 0.2, 0.85],
  oo: [6, 14, 0.62, 1, 0],
  uu: [3.5, 7.5, 0.52, 1, 0],
  fv: [0.6, 5, 1, 0.15, 1],
};
const VOWEL_NAMES = Object.keys(VOWELS) as Vowel[];

const VISEME_VOWEL: Record<Exclude<LipSyncViseme, "sil">, Vowel> = {
  aa: "aa",
  ee: "ee",
  ih: "ii",
  oh: "oo",
  ou: "uu",
  fv: "fv",
};

/** Common characters whose syllable begins with closed lips: b, p, m. */
const CLOSED_LIPS =
  /[bpm八把爸吧罢白百摆败班般板版半办伴扮帮榜棒包宝保报抱杯悲北背倍被备本笨崩逼比笔彼必毕闭壁避边编变便遍辩标表别宾冰兵并病波玻播伯博不布步部补怕拍排牌派盘判盼旁胖跑炮陪配喷盆朋碰批皮疲脾匹片偏篇骗票漂拼贫品平评苹凭瓶破迫扑铺普谱妈马吗码骂嘛买卖麦满慢忙猫毛冒帽么没每美妹门们梦迷米密蜜面眠棉苗描秒妙灭民敏名明命鸣摸模末磨某母木目幕慕默]/i;

export class PortraitMotion {
  readonly pose: PortraitPose = restPose();

  /** Seconds since the portrait came alive. */
  private time = 0;
  private activity: PortraitActivity = "rest";
  private board: { x: number; y: number } | null = null;
  private boardUntil = Infinity;

  private breathPhase = 0;
  private breathPeriod: number;
  private breathDepth = 1;
  private readonly breathInHead: Glide = { value: 0, speed: 0 };

  private readonly turn: Glide = { value: 0, speed: 0 };
  private readonly nod: Glide = { value: 0, speed: 0 };
  private readonly tilt: Glide = { value: 0, speed: 0 };
  private posture = { turn: 0, nod: 0, tilt: 0, rate: 2.2, until: 0 };
  /** Short nods on top of the posture. */
  private readonly beat: Glide = { value: 0, speed: 0 };
  private beats: { at: number; depth: number }[] = [];
  private lastBeat = -10;

  private blinkStart = -10;
  private nextBlink: number;
  private readonly droop: Glide = { value: 0, speed: 0 };

  private gazeFrom = { x: 0, y: 0 };
  private gazeTo = { x: 0, y: 0 };
  private jumpStart = -10;
  private gazeUntil: number;
  private readonly reach: number;

  private readonly hair: { x: Glide; y: Glide; swing: number }[];

  private heardAt = -10;
  private loudness = 0;
  private loudest = 0.12;
  private emphasis = 0;
  private readonly heardVowels: Record<Vowel, number> = { aa: 0, ee: 0, ii: 0, oo: 0, uu: 0, fv: 0 };
  private closures: number[] = [];
  private words: { from: number; to: number; text: string }[] = [];
  private levelVowel: Vowel = "aa";
  private levelVowelUntil = 0;
  private voicedSince = -10;
  private silentSince = -10;
  private phraseEnded = true;
  private readonly lips = { rise: 0, drop: 0, width: 1, round: 0, teeth: 0 };

  constructor(
    private readonly geometry: PortraitGeometry,
    private readonly random: () => number = Math.random,
  ) {
    // Two portraits on one page must not blink and breathe together.
    this.breathPeriod = this.between(4, 5.4);
    this.nextBlink = this.between(1, 4);
    this.gazeUntil = this.between(0.6, 2.4);
    this.posture.until = this.between(0.8, 2.6);
    this.reach = Math.min(geometry.eyes[0].iris[3], geometry.eyes[1].iris[3], 10 * geometry.scale) / geometry.scale;
    this.hair = Array.from({ length: MAX_STRANDS }, (_, i) => {
      const [rootX, rootY, tipX, tipY] = geometry.strands.subarray(i * 4, i * 4 + 4) as unknown as [number, number, number, number];
      const length = Math.hypot(tipX - rootX, tipY - rootY) / geometry.scale;
      // Long strands swing slowly.
      return { x: { value: 0, speed: 0 }, y: { value: 0, speed: 0 }, swing: 2 * Math.PI * clamp(1.9 - length / 380, 0.95, 1.8) };
    });
  }

  setActivity(activity: PortraitActivity): void {
    if (activity === this.activity) return;
    const before = this.activity;
    this.activity = activity;
    if (activity === "speak") {
      // The head gathers itself just before the first word.
      this.takePosture(this.between(-5, 5), this.between(-4, -1.5), this.between(-0.003, 0.003), 4.6, 1.6);
      if (Math.abs(this.gazeTo.x) + Math.abs(this.gazeTo.y) > 2) this.lookAt(0, 0, this.between(1.2, 2.6));
    } else if (before === "speak") {
      this.settle();
    } else {
      this.posture.until = Math.min(this.posture.until, this.time + this.between(0.1, 0.6));
      this.gazeUntil = Math.min(this.gazeUntil, this.time + this.between(0.1, 0.5));
    }
  }

  /** Where the board is, seen from the tutor: -1 to 1 on both axes, or null to look at the student. */
  setBoard(target: { x: number; y: number } | null, seconds = Infinity): void {
    const same = target && this.board && target.x === this.board.x && target.y === this.board.y;
    this.boardUntil = this.time + seconds;
    if (same || (!target && !this.board)) return;
    this.board = target ? { x: clamp(target.x, -1, 1), y: clamp(target.y, -1, 1) } : null;
    if (this.board) this.lookAtBoard();
    else {
      this.lookAt(0, 0, this.between(1.4, 3));
      this.settle();
    }
  }

  /** Look at the board now, and back after the given seconds unless it is being explained anyway. */
  glance(target: { x: number; y: number }, seconds: number): void {
    if (this.board && this.boardUntil === Infinity) this.lookAtBoard();
    else {
      this.board = null;
      this.setBoard(target, seconds);
    }
  }

  /** Nod with the given depths in pixels, one after the other. */
  nodYes(...depths: number[]): void {
    this.beats = depths.map((depth, i) => ({ at: this.time + 0.08 + i * 0.42, depth }));
  }

  /** One frame of the engine's lip-sync telemetry. */
  hear(frame: AudioLipSyncFrame): void {
    const open = unit(frame.open);
    const voiced = frame.playing !== false && (frame.voiced || (frame.viseme !== "sil" && open >= 0.06));
    this.heardAt = this.time;
    this.loudness = voiced ? Math.max(unit(frame.rms), open * 0.04) : 0;
    this.emphasis = voiced ? unit(frame.emphasis) : 0;
    if (!voiced) return;
    const weights = frame.visemeWeights;
    for (const name of VOWEL_NAMES) this.heardVowels[name] = name !== "fv" && weights ? unit(weights[name]) ** 2 : 0;
    if (frame.viseme !== "sil") {
      const named = VISEME_VOWEL[frame.viseme];
      if (!weights || named === "fv") this.heardVowels[named] = 1;
    }
  }

  /** Only the loudness is known: the vowels are made up. */
  hearLevel(level: number): void {
    this.heardAt = this.time;
    this.loudness = level > 0.04 ? level / 4 : 0;
    this.emphasis = 0;
    if (this.time > this.levelVowelUntil) {
      this.levelVowelUntil = this.time + this.between(0.13, 0.26);
      this.levelVowel = VOWEL_NAMES[Math.floor(this.random() * 5)] ?? "aa";
    }
    for (const name of VOWEL_NAMES) this.heardVowels[name] = name === this.levelVowel ? 1 : 0;
  }

  /** Words with the time in seconds until the first of them is spoken: the lips close for b, p and m. */
  expectWords(timings: readonly WordTiming[], startsIn: number): void {
    const start = this.time + startsIn;
    this.words = timings.map((word) => ({
      from: start + word.offsetMs / 1000,
      to: start + (word.offsetMs + word.durationMs) / 1000,
      text: word.text,
    }));
    this.closures = this.words.flatMap(({ from, to, text }) =>
      [...text].flatMap((character, i, all) =>
        CLOSED_LIPS.test(character) ? [from + ((to - from) * i) / all.length] : [],
      ),
    );
  }

  /** The voice was cut off: the mouth closes at once. */
  hush(): void {
    this.loudness = 0;
    this.emphasis = 0;
    this.heardAt = -10;
    this.words = [];
    this.closures = [];
    this.beats = [];
  }

  /** Move on by the given number of seconds and return the new pose. */
  advance(seconds: number): PortraitPose {
    this.time += seconds;
    const dt = Math.min(seconds, 0.1);
    if (this.time > this.boardUntil) this.setBoard(null);
    this.listenToSelf();
    this.breathe(dt);
    this.moveHead(dt);
    this.moveEyes(dt);
    this.moveLips(dt);
    this.moveHair(dt);
    return this.pose;
  }

  private between(low: number, high: number): number {
    return low + (high - low) * this.random();
  }

  /** The voice is heard, or fell silent only a moment ago. */
  get speaking(): boolean {
    return this.time - this.silentSince < 0.12 || this.voicedSince > this.silentSince;
  }

  /** Something quick is going on that needs every frame: a word, a blink, a glance or a nod. */
  get quick(): boolean {
    const { time } = this;
    return (
      this.speaking ||
      time - this.blinkStart < BLINK_CLOSING + BLINK_CLOSED + BLINK_OPENING ||
      time - this.jumpStart < 0.05 ||
      Math.abs(this.beat.speed) > 6
    );
  }

  /** Follow the phrases of the voice: the head moves on in the pauses, not in the middle of a word. */
  private listenToSelf(): void {
    const { time } = this;
    if (time - this.heardAt > 0.2) this.loudness = 0;
    const voiced = this.loudness > 0.07 * this.loudest;
    if (voiced) {
      if (this.voicedSince <= this.silentSince) {
        this.voicedSince = time;
        this.phraseEnded = false;
      }
      // Stressed syllables come with a small nod, but not all of them.
      if (this.emphasis > 0.45 && time - this.lastBeat > 0.8) {
        this.lastBeat = time;
        if (this.random() < 0.6) this.beats.push({ at: time, depth: this.between(1.2, 3.2) * (0.6 + 0.6 * this.emphasis) });
      }
      return;
    }
    if (this.voicedSince > this.silentSince) this.silentSince = time;
    const pause = time - this.silentSince;
    if (!this.phraseEnded && pause > 0.16) {
      this.phraseEnded = true;
      if (this.board) this.lookAtBoard();
      else this.takePosture(this.between(-9, 9), this.between(-2.5, 3), this.between(-0.004, 0.004), 4.2, this.between(2.6, 4.5));
      if (this.random() < 0.5 && time - this.blinkStart > 1.3) this.nextBlink = Math.min(this.nextBlink, time + this.between(0.05, 0.25));
    }
  }

  private breathe(dt: number): void {
    this.breathPhase += dt / this.breathPeriod;
    if (this.breathPhase >= 1) {
      this.breathPhase %= 1;
      this.breathPeriod = this.between(4, 5.4) * (this.activity === "speak" ? 0.82 : 1);
      this.breathDepth = this.between(0.8, 1.08);
    }
    this.pose.breath = 4.6 * this.geometry.scale * this.breathDepth * breathAt(this.breathPhase);
    glide(this.breathInHead, this.pose.breath, 7, dt);
  }

  private takePosture(turn: number, nod: number, tilt: number, rate: number, seconds: number): void {
    this.posture = { turn, nod, tilt, rate, until: this.time + seconds };
  }

  private settle(): void {
    this.takePosture(this.between(-1.5, 1.5), this.between(-0.5, 1), this.between(-0.001, 0.001), 2.6, this.between(2.5, 4.5));
  }

  private moveHead(dt: number): void {
    const { posture, pose, geometry } = this;
    if (this.time > posture.until) {
      const { board } = this;
      if (board) this.takePosture(this.gazeTo.x * 1.15 + this.between(-1.5, 1.5), 3 * board.y + this.between(-1.5, 1.5), board.x * 0.002, 3.4, this.between(2.2, 4));
      else if (this.activity === "think") this.takePosture(this.gazeTo.x * 0.9 + this.between(-2, 2), this.between(-3.5, 0), this.between(0.002, 0.005) * Math.sign(this.gazeTo.x || 1), 2.2, this.between(2.6, 4.6));
      else if (this.activity === "listen") {
        this.takePosture(this.between(-4, 4), this.between(-0.5, 3), this.between(-0.005, 0.005), 2.4, this.between(3.2, 6));
        if (this.random() < 0.45) this.nodYes(this.between(3, 4.5), this.between(1.5, 2.5));
      } else if (this.speaking) this.takePosture(this.between(-8, 8), this.between(-2, 3), this.between(-0.004, 0.004), 3.6, this.between(2.4, 4.2));
      else if (this.random() < 0.35) this.settle();
      else this.takePosture(this.between(-5.5, 5.5), this.between(-1.5, 2.5), this.between(-0.003, 0.003), 2, this.between(3.6, 8));
    }
    while (this.beats.length && this.beats[0]!.at <= this.time) {
      // An impulse whose peak is the wanted depth.
      this.beat.speed += this.beats.shift()!.depth * 8.5 * Math.E;
    }
    const nudge = glide(this.beat, 0, 8.5, dt);
    // Nobody holds the head perfectly still.
    const swayX = 0.7 * Math.sin(this.time * 0.83) + 0.4 * Math.sin(this.time * 1.37 + 1.1) - 0.4 * Math.sin(1.1) * Math.exp(-this.time);
    const swayY = 0.6 * Math.sin(this.time * 0.61);
    const turn = glide(this.turn, posture.turn, posture.rate, dt) + swayX;
    const nod = glide(this.nod, posture.nod, posture.rate, dt) + nudge + swayY;
    pose.yaw = turn * geometry.scale;
    pose.pitch = nod * geometry.scale;
    pose.headX = 0.27 * pose.yaw;
    pose.headY = 0.35 * pose.pitch - 0.4 * this.breathInHead.value;
    pose.roll = glide(this.tilt, posture.tilt, posture.rate, dt) + 0.0003 * turn;
  }

  private lookAt(x: number, y: number, seconds: number): void {
    this.gazeFrom = this.gazeNow();
    const far = Math.hypot(x - this.gazeFrom.x, y - this.gazeFrom.y);
    this.gazeTo = { x, y };
    this.jumpStart = this.time;
    this.gazeUntil = this.time + seconds;
    // People often blink while their eyes travel.
    if (far > 4 && this.random() < 0.4 && this.time - this.blinkStart > 1) this.nextBlink = this.time;
  }

  private lookAtBoard(): void {
    const { x, y } = this.board!;
    this.lookAt(x * 10, y * 3.5, this.between(1.8, 3.6));
    // The eyes arrive first, the head follows.
    this.takePosture(x * this.between(11, 13), 3.5 * y + this.between(-1, 1), x * 0.0025, 3.8, this.between(2.2, 3.8));
  }

  private gazeNow(): { x: number; y: number } {
    const done = ramp(0, 0.05, this.time - this.jumpStart);
    return {
      x: this.gazeFrom.x + (this.gazeTo.x - this.gazeFrom.x) * done,
      y: this.gazeFrom.y + (this.gazeTo.y - this.gazeFrom.y) * done,
    };
  }

  private chooseGaze(): void {
    const { board, activity, random } = this;
    const away = Math.abs(this.gazeTo.x) + Math.abs(this.gazeTo.y) > 2.5;
    const side = random() < 0.5 ? -1 : 1;
    const student = (low: number, high: number) => this.lookAt(this.between(-1.1, 1.1), this.between(-0.6, 0.6), this.between(low, high));
    if (board) {
      if (away && random() < 0.6) student(0.8, 1.8);
      else this.lookAtBoard();
    } else if (activity === "think") {
      if (away && random() < 0.25) student(0.6, 1.2);
      else this.lookAt((away ? Math.sign(this.gazeTo.x) || side : side) * this.between(4.5, 8), this.between(-2.6, -0.8), this.between(1.1, 2.6));
    } else if (away) student(1.8, 4.6);
    else if (random() < (activity === "listen" ? 0.1 : 0.24)) this.lookAt(side * this.between(3.5, 6.5), this.between(-1, 2.2), this.between(0.45, 1.3));
    else student(1.1, 3.6);
  }

  private moveEyes(dt: number): void {
    if (this.time > this.gazeUntil) this.chooseGaze();
    if (this.time > this.nextBlink) {
      const again = this.time - this.blinkStart < 0.6;
      this.blinkStart = this.time;
      const [low, high] = this.activity === "think" ? [2.4, 6.5] : this.activity === "listen" ? [2.6, 6.2] : [1.9, 5.6];
      this.nextBlink = this.time + (!again && this.random() < 0.16 ? this.between(0.3, 0.42) : this.between(low, high));
    }
    const { pose, geometry, reach } = this;
    const aim = this.gazeNow();
    // While the head turns, the eyes stay on what they look at.
    const x = clamp(aim.x - 0.33 * this.turn.value, -reach, reach) * geometry.scale;
    const y = clamp(aim.y - 0.25 * this.nod.value, -2.6, 2.6) * geometry.scale;
    const half = glide(this.droop, this.activity === "think" ? 0.2 : 0, 5, dt);
    const open = 1 - half - 0.014 * Math.max(0, y);
    const closed = 1 - open * (1 - lidAt(this.time - this.blinkStart));
    for (const eye of pose.eyes) {
      eye.closed = closed < 0.002 ? 0 : closed;
      eye.lookX = x;
      eye.lookY = y;
    }
  }

  /** How far the lips are pressed together for a b, p or m that is due now. */
  private pressed(): number {
    const { closures, time } = this;
    while (closures.length && closures[0]! < time - 0.12) closures.shift();
    return closures.reduce((most, at) => Math.max(most, 1 - ramp(0.025, 0.075, Math.abs(time - at + 0.012))), 0);
  }

  private moveLips(dt: number): void {
    const { lips, heardVowels, geometry } = this;
    this.loudest = Math.max(0.1, this.loudness, this.loudest * Math.exp(-dt / 5));
    const loud = this.loudness / this.loudest;
    // Lips part with the voice, wide only for the loudest syllables, and close where it stops.
    let opening = ramp(0.04, 0.17, loud) * (0.2 + 0.8 * loud ** 1.1) * (1 - this.pressed());
    let [rise, drop, width, round, teeth] = [0, 0, lips.width, lips.round, lips.teeth];
    const sum = VOWEL_NAMES.reduce((total, name) => total + heardVowels[name], 0);
    if (opening > 0.01 && sum > 0) {
      [rise, drop, width, round, teeth] = [0, 0, 0, 0, 0];
      for (const name of VOWEL_NAMES) {
        const part = heardVowels[name] / sum;
        const vowel = VOWELS[name];
        rise += part * vowel[0];
        drop += part * vowel[1];
        width += part * vowel[2];
        round += part * vowel[3];
        teeth += part * vowel[4];
      }
    } else opening = 0;
    const open = geometry.mouth?.open ?? 1;
    const parting = share(dt, drop * opening > lips.drop ? 0.045 : 0.06);
    lips.rise += (rise * opening - lips.rise) * parting;
    lips.drop += (drop * opening - lips.drop) * parting;
    const shaping = share(dt, 0.11);
    lips.width += (width - lips.width) * shaping;
    lips.round += (round - lips.round) * shaping;
    lips.teeth += (teeth - lips.teeth) * shaping;

    // Closed lips always have the shape they were painted with.
    const gap = lips.rise + lips.drop;
    const shaped = ramp(0.3, 8, gap);
    const { mouth } = this.pose;
    const size = gap < 0.12 ? 0 : open * geometry.scale;
    mouth.rise = lips.rise * size;
    mouth.drop = lips.drop * size;
    mouth.width = size ? 1 + (lips.width - 1) * shaped : 1;
    mouth.round = size ? lips.round * shaped : 0;
    mouth.teeth = lips.teeth;
    mouth.jaw = 0.32 * mouth.drop;
  }

  private moveHair(dt: number): void {
    const { pose, geometry } = this;
    const steps = Math.max(1, Math.ceil(dt / 0.012));
    const h = dt / steps;
    for (let i = 0; i < MAX_STRANDS; i += 1) {
      if (!geometry.strandRadius[i]) continue;
      const strand = this.hair[i]!;
      // Where the tip would be if the strand were stiff.
      const tipX = geometry.strands[i * 4 + 2]!;
      const tipY = geometry.strands[i * 4 + 3]!;
      const stiffX = pose.headX + 0.7 * pose.yaw - pose.roll * (tipY - geometry.neck[1]);
      const stiffY = pose.headY + 0.7 * pose.pitch + pose.roll * (tipX - geometry.neck[0]);
      for (const [state, stiff] of [[strand.x, stiffX], [strand.y, stiffY]] as const) {
        for (let k = 0; k < steps; k += 1) {
          state.speed += (strand.swing ** 2 * (stiff - state.value) - 0.7 * strand.swing * state.speed) * h;
          state.value += state.speed * h;
        }
      }
      const most = 7 * geometry.scale;
      pose.strands[i * 2] = clamp(strand.x.value - stiffX, -most, most);
      pose.strands[i * 2 + 1] = 0.6 * clamp(strand.y.value - stiffY, -most, most);
    }
  }
}
