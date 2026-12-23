import { oneShotToInstantAction, situationToTutorPose } from "./choreographer";
import { LoopPackVideoDriver, resolveClipUrl } from "./loop-pack-driver";
import { LivingPortraitDriver } from "./portrait-driver";
import { PuppetVideoDriver } from "./puppet-driver";
import { isPuppetManifestV2, type PuppetActionName, type PuppetManifest } from "./puppet-types";
import { LocalSidecarVideoDriver } from "./sidecar-driver";
import { StaticPortraitDriver } from "./static-driver";
import type {
  AudioLipSyncFrame,
  BoardTargetDirective,
  ClassroomAvatarAction,
  ClipSlot,
  DecodedSpeechChunk,
  InstantAction,
  ITutorVideoDriver,
  OneShotKind,
  SemanticCueDirective,
  SidecarSessionConnector,
  Situation,
  StillSlot,
  TutorEmotion,
  TutorPose,
  VideoAvatarRuntimeConfig,
  VideoAvatarTier,
  VideoDriverDegradedCode,
  VideoDriverStatusEvent,
  WordTiming,
} from "./types";

function inferPackBaseUrl(config: VideoAvatarRuntimeConfig): string | null {
  if (!config.characterId) return null;
  const candidates: string[] = [
    ...Object.values(config.loopPack?.clips ?? {}),
    ...Object.values(config.loopPack?.stills ?? {}),
    config.anchorImage ?? "",
  ].filter((u): u is string => typeof u === "string" && u.length > 0);

  const staticPrefix = `/static/avatars/packs/${config.characterId}/`;
  const apiPrefix = `/api/v2/characters/${config.characterId}/assets/`;
  for (const url of candidates) {
    if (url.startsWith(staticPrefix)) {
      return `/static/avatars/packs/${config.characterId}`;
    }
    if (url.startsWith(apiPrefix)) {
      return `/api/v2/characters/${config.characterId}/assets`;
    }
  }
  return null;
}

async function probeRig25DManifest(
  config: VideoAvatarRuntimeConfig,
): Promise<{ manifest: PuppetManifest; manifestUrl: string; baseUrl: string } | null> {
  if (typeof fetch !== "function") return null;
  const packBase = inferPackBaseUrl(config);
  if (!packBase) return null;
  const manifestUrl = `${packBase}/rig25d/puppet.json`;
  const baseUrl = `${packBase}/rig25d`;
  try {
    const response = await fetch(manifestUrl, { credentials: "same-origin" });
    if (!response.ok) return null;
    const parsed = (await response.json()) as PuppetManifest;
    if (!isPuppetManifestV2(parsed)) return null;
    return { manifest: parsed, manifestUrl, baseUrl };
  } catch {
    return null;
  }
}

export interface DriverManagerOptions {
  sidecarConnector?: SidecarSessionConnector;
  cloudDriverFactory?: () => ITutorVideoDriver;
  onStatusChange?: (event: VideoDriverStatusEvent) => void;
}

export class VideoDriverManager {
  private container: HTMLElement | null = null;
  private config: VideoAvatarRuntimeConfig | null = null;
  private driver: ITutorVideoDriver | null = null;
  private unsubscribe: (() => void) | null = null;
  private activeTier: VideoAvatarTier = "static";
  private lastPose: TutorPose = "idle_companion";
  private lastSituation: Situation | null = null;
  private lastSentenceSeq = 0;
  private lastEmotion: TutorEmotion = "neutral";
  private lastBoardTarget: BoardTargetDirective | null = null;
  private lastGen = 0;
  private mountVersion = 0;
  /** Tiers that have already failed here, so that two of them cannot hand over to each other for ever. */
  private readonly failedTiers = new Set<VideoAvatarTier>();

  constructor(private readonly options: DriverManagerOptions = {}) {}

  get currentTier(): VideoAvatarTier {
    return this.activeTier;
  }

  get activeDriver(): ITutorVideoDriver | null {
    return this.driver;
  }

  async mount(container: HTMLElement, config: VideoAvatarRuntimeConfig): Promise<void> {
    this.container = container;
    this.config = config;
    this.failedTiers.clear();
    const version = ++this.mountVersion;

    let resolvedConfig = config;
    if (
      !config.puppet?.manifest &&
      !config.puppet?.manifestUrl &&
      config.preferredTier === "puppet"
    ) {
      const probed = await probeRig25DManifest(config);
      if (version !== this.mountVersion) return;
      if (probed) {
        resolvedConfig = {
          ...config,
          puppet: {
            manifest: probed.manifest,
            manifestUrl: probed.manifestUrl,
            baseUrl: probed.baseUrl,
          },
        };
        this.config = resolvedConfig;
      }
    }

    const initialTier = this.selectStartTier(resolvedConfig);
    if (resolvedConfig.preferredTier === "cloud_live" && initialTier !== "cloud_live") {
      await this.activateTier(
        initialTier,
        version,
        "Cloud live driver is not configured; using local fallback.",
        "cloud_live_unavailable",
      );
      return;
    }
    await this.activateTier(initialTier, version);
  }

  async switchToFreeTier(
    reason = "Switched to local free tier.",
    code: VideoDriverDegradedCode = "switched_to_free",
  ): Promise<void> {
    if (!this.config || !this.container) return;
    const target = this.hasPlayableClips(this.config)
      ? "loop_pack"
      : this.hasPuppetRig(this.config)
        ? "puppet"
        : "static";
    const version = ++this.mountVersion;
    await this.activateTier(target, version, reason, code);
  }

  async unmount(): Promise<void> {
    this.mountVersion += 1;
    this.unsubscribe?.();
    this.unsubscribe = null;
    if (this.driver) {
      await this.driver.unmount();
      this.driver = null;
    }
    this.container = null;
    this.config = null;
  }

  pushSpeechLevel(level: number): void {
    this.driver?.pushSpeechLevel(level);
  }

  pushAudioTelemetry(frame: AudioLipSyncFrame): void {
    if (this.driver?.pushAudioTelemetry) {
      this.driver.pushAudioTelemetry(frame);
    } else {
      this.driver?.pushSpeechLevel(frame.rms);
    }
  }

  pushWordTimings(timings: WordTiming[], startAtMs?: number): void {
    this.driver?.pushWordTimings?.(timings, startAtMs);
  }

  pushSpeechChunk(chunk: DecodedSpeechChunk): void {
    this.driver?.pushSpeechChunk?.(chunk);
  }

  setPose(pose: TutorPose, gen: number): void {
    if (gen > 0 && gen < this.lastGen) return;
    this.lastGen = Math.max(this.lastGen, gen);
    this.lastPose = pose;
    this.driver?.setPose(pose, this.lastGen);
  }

  setSituation(situation: Situation, sentenceSeq: number, gen: number): void {
    if (gen > 0 && gen < this.lastGen) return;
    this.lastGen = Math.max(this.lastGen, gen);
    this.lastSituation = situation;
    this.lastSentenceSeq = sentenceSeq;
    const legacyPose = situationToTutorPose(situation);
    this.lastPose = legacyPose;
    if (this.driver?.setSituation) {
      this.driver.setSituation(situation, sentenceSeq, this.lastGen);
    } else {
      this.driver?.setPose(legacyPose, this.lastGen);
    }
  }

  setMood(emotion: TutorEmotion, intensity: number, gen: number): void {
    if (gen > 0 && gen < this.lastGen) return;
    this.lastGen = Math.max(this.lastGen, gen);
    this.lastEmotion = emotion;
    this.driver?.setMood(emotion, intensity, this.lastGen);
  }

  triggerInstantAction(action: InstantAction, gen: number): void {
    if (gen > 0 && gen < this.lastGen) return;
    this.lastGen = Math.max(this.lastGen, gen);
    this.driver?.triggerInstantAction(action, this.lastGen);
  }

  triggerOneShot(kind: OneShotKind, gen: number): void {
    if (gen > 0 && gen < this.lastGen) return;
    this.lastGen = Math.max(this.lastGen, gen);
    if (this.driver?.triggerOneShot) {
      this.driver.triggerOneShot(kind, this.lastGen);
      return;
    }
    const downgraded = oneShotToInstantAction(kind);
    if (downgraded) {
      this.driver?.triggerInstantAction(downgraded, this.lastGen);
    }
  }

  applySemanticCue(cue: SemanticCueDirective, gen: number): void {
    if (gen > 0 && gen < this.lastGen) return;
    this.lastGen = Math.max(this.lastGen, gen);
    if (cue.emotion) {
      this.lastEmotion = cue.emotion;
      this.driver?.setMood(cue.emotion, 1, this.lastGen);
    }
    if (this.driver?.applySemanticCue) {
      this.driver.applySemanticCue(cue, this.lastGen);
      return;
    }
    if (cue.oneShot) {
      this.triggerOneShot(cue.oneShot, this.lastGen);
    } else if (cue.instantAction) {
      this.triggerInstantAction(cue.instantAction, this.lastGen);
    } else if (cue.pose && !this.driver?.setSituation) {
      this.setPose(cue.pose, this.lastGen);
    }
  }

  triggerPuppetAction(action: PuppetActionName, gen: number): void {
    if (gen > 0 && gen < this.lastGen) return;
    this.lastGen = Math.max(this.lastGen, gen);
    if (this.driver instanceof PuppetVideoDriver) {
      this.driver.triggerPuppetAction(action, this.lastGen);
    }
  }

  triggerClassroomAction(action: ClassroomAvatarAction, gen: number): void {
    if (gen > 0 && gen < this.lastGen) return;
    this.lastGen = Math.max(this.lastGen, gen);
    if (this.driver?.triggerClassroomAction) {
      this.driver.triggerClassroomAction(action, this.lastGen);
      return;
    }
    if (action === "board_point") this.triggerOneShot("board_point", this.lastGen);
    else if (action === "board_glance") this.triggerOneShot("board_glance", this.lastGen);
    else if (action === "hinting") this.triggerOneShot("hint", this.lastGen);
    else if (action === "react_praise") this.triggerOneShot("praise", this.lastGen);
    else if (action === "react_comfort") this.triggerOneShot("comfort", this.lastGen);
    else if (action === "thinking") this.setSituation("thinking", this.lastSentenceSeq, this.lastGen);
    else if (action === "explaining") this.setSituation("speaking", this.lastSentenceSeq, this.lastGen);
    else this.setSituation("listening", this.lastSentenceSeq, this.lastGen);
  }

  setBoardTarget(target: BoardTargetDirective | null, gen = 0): void {
    if (gen > 0 && gen < this.lastGen) return;
    if (gen > 0) this.lastGen = Math.max(this.lastGen, gen);
    this.lastBoardTarget = target?.active ? target : null;
    this.driver?.setBoardTarget?.(this.lastBoardTarget, this.lastGen);
  }

  playClip(slot: ClipSlot, gen: number): void {
    if (gen > 0 && gen < this.lastGen) return;
    this.lastGen = Math.max(this.lastGen, gen);
    this.driver?.playClip?.(slot, this.lastGen);
  }

  showStill(still: StillSlot | "anchor"): void {
    this.driver?.showStill?.(still);
  }

  interrupt(gen: number): void {
    this.lastGen = Math.max(this.lastGen, gen);
    this.lastPose = "listening_empathy";
    this.lastBoardTarget = null;
    if (this.lastSituation !== null) this.lastSituation = "listening";
    this.driver?.interrupt(this.lastGen);
  }

  private hasPlayableClips(config: VideoAvatarRuntimeConfig): boolean {
    return Boolean(resolveClipUrl(config.loopPack.clips, "idle_breathe"));
  }

  private hasExplicitPuppetManifest(config: VideoAvatarRuntimeConfig): boolean {
    return Boolean(config.puppet?.manifest || config.puppet?.manifestUrl);
  }

  private hasPuppetRig(config: VideoAvatarRuntimeConfig): boolean {
    return Boolean(this.hasExplicitPuppetManifest(config) || config.preferredTier === "puppet");
  }

  private selectStartTier(config: VideoAvatarRuntimeConfig): VideoAvatarTier {
    if (config.preferredTier === "cloud_live" && this.options.cloudDriverFactory) {
      return "cloud_live";
    }
    if (config.preferredTier === "local_sidecar" && this.options.sidecarConnector) {
      return "local_sidecar";
    }
    if (config.preferredTier === "puppet" && this.hasPuppetRig(config)) {
      return "puppet";
    }
    if (
      (config.preferredTier === "loop_pack" ||
        config.preferredTier === "local_sidecar" ||
        config.preferredTier === "cloud_live") &&
      this.hasPlayableClips(config)
    ) {
      return "loop_pack";
    }
    // Without clips the drawn tutor still moves, if there is something to move it with.
    if (config.preferredTier !== "static" && this.hasPuppetRig(config)) {
      return "puppet";
    }
    return "static";
  }

  private nextFallbackTier(failed: VideoAvatarTier, config: VideoAvatarRuntimeConfig): VideoAvatarTier {
    if (failed === "cloud_live") {
      if (this.options.sidecarConnector && config.localSidecar?.driverId) return "local_sidecar";
      if (this.hasPlayableClips(config)) return "loop_pack";
      return this.hasPuppetRig(config) ? "puppet" : "static";
    }
    if (failed === "local_sidecar") {
      if (this.hasPlayableClips(config)) return "loop_pack";
      return this.hasPuppetRig(config) ? "puppet" : "static";
    }
    if (failed === "puppet") {
      return this.hasPlayableClips(config) && !this.failedTiers.has("loop_pack") ? "loop_pack" : "static";
    }
    if (failed === "loop_pack" && this.hasExplicitPuppetManifest(config) && !this.failedTiers.has("puppet")) {
      return "puppet";
    }
    return "static";
  }

  private createDriver(tier: VideoAvatarTier): ITutorVideoDriver {
    if (tier === "cloud_live" && this.options.cloudDriverFactory) {
      return this.options.cloudDriverFactory();
    }
    if (tier === "local_sidecar" && this.options.sidecarConnector) {
      return new LocalSidecarVideoDriver(this.options.sidecarConnector);
    }
    if (tier === "puppet") {
      const manifestUrl = this.config?.puppet?.manifestUrl ?? "";
      return /\/portrait\.json(\?|$)/.test(manifestUrl) ? new LivingPortraitDriver() : new PuppetVideoDriver();
    }
    if (tier === "loop_pack") {
      return new LoopPackVideoDriver();
    }
    return new StaticPortraitDriver();
  }

  private async activateTier(
    tier: VideoAvatarTier,
    version: number,
    degradedReason?: string,
    degradedCode?: VideoDriverDegradedCode,
  ): Promise<void> {
    if (!this.container || !this.config || version !== this.mountVersion) return;

    this.unsubscribe?.();
    this.unsubscribe = null;
    if (this.driver) {
      await this.driver.unmount();
      this.driver = null;
    }
    if (version !== this.mountVersion || !this.container || !this.config) return;

    const driver = this.createDriver(tier);
    this.driver = driver;
    this.activeTier = tier;

    this.unsubscribe = driver.onStatusChange((event) => {
      if (version !== this.mountVersion || this.driver !== driver) return;
      if (event.state === "degraded" && tier !== "static" && this.config) {
        this.failedTiers.add(tier);
        const fallback = this.nextFallbackTier(tier, this.config);
        this.options.onStatusChange?.({
          state: "degraded",
          tier,
          code: event.code,
          reason: event.reason,
          fallbackTier: fallback,
        });
        void this.activateTier(fallback, version, event.reason, event.code);
        return;
      }
      this.options.onStatusChange?.(
        (degradedReason || degradedCode) && event.state === "ready"
          ? { ...event, code: degradedCode ?? event.code, reason: degradedReason ?? event.reason }
          : event,
      );
    });

    await driver.mount(this.container, this.config);
    if (version !== this.mountVersion || this.driver !== driver) return;
    driver.setMood(this.lastEmotion, 1, this.lastGen);
    if (this.lastBoardTarget) {
      driver.setBoardTarget?.(this.lastBoardTarget, this.lastGen);
    }
    if (this.lastSituation !== null) {
      if (driver.setSituation) {
        driver.setSituation(this.lastSituation, this.lastSentenceSeq, this.lastGen);
      } else {
        driver.setPose(situationToTutorPose(this.lastSituation), this.lastGen);
      }
    } else {
      driver.setPose(this.lastPose, this.lastGen);
    }
  }
}
