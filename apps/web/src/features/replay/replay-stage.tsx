import { useEffect, useImperativeHandle, useMemo, useRef, useState, type ReactNode, type Ref } from "react";
import { Link } from "react-router";
import type { LessonPhase } from "@companion-space/avatar-engine/types";
import { TutorVideoBox, type TutorVideoBoxHandle } from "@companion-space/avatar-engine/video-box";
import "@companion-space/avatar-engine/video-box.css";
import type {
  MinigameClientSubmitPayload,
  MinigameCoachingNudge,
  MinigameGradeOutcome,
  MinigameTelemetryPayload,
} from "@companion-space/board";
import type { Character } from "../../app/api";
import { StageShell, type StageMobileView, type StageViewMode } from "../../shell/StageShell";
import {
  ArrowLeft,
  Badge,
  Button,
  Captions,
  CaptionsOff,
  Download,
  Monitor,
  Pause,
  PictureInPicture2,
  Play,
  Select,
  Slider,
} from "../../ui";
import t from "../../locales/zh-CN.json";
import { createSidecarConnector } from "../characters/sidecar-connector";
import { toVideoAvatarConfig, videoBoxLabels } from "../characters/video-config";
import { boardMarkdown, type Block } from "../classroom/board";
import { BoardPanel } from "../classroom/board-panel";
import { restoreClassroom, type ClassroomState } from "../classroom/lesson-state";
import type { LessonEvent } from "../classroom/timeline";
import { resolveReplayChoreography } from "./replay-choreography";
import { buildReplayTimeline, formatMediaTime, indexAtTimeMs } from "./replay-timeline";

const SPEED_OPTIONS = [
  { value: "0.75", label: "0.75×" },
  { value: "1", label: "1×" },
  { value: "1.25", label: "1.25×" },
  { value: "1.5", label: "1.5×" },
  { value: "2", label: "2×" },
];

export interface ReplayStageProps {
  title: string;
  mobileTitle?: ReactNode;
  backTo: string;
  backLabel: string;
  events: readonly LessonEvent[];
  position: number;
  playing: boolean;
  speed: number;
  speaking?: boolean;
  teacher?: Character | null;
  stageTheme?: string;
  videoRef?: Ref<TutorVideoBoxHandle>;
  topbarBadges?: ReactNode;
  topBanner?: ReactNode;
  deckStage?: ReactNode;
  hideBoardStack?: boolean;
  allowMinigameInteraction?: boolean;
  burstOverlay?: ReactNode;
  dockExtra?: ReactNode;
  tray?: ReactNode;
  disablePlay?: boolean;
  onTogglePlay: () => void;
  onSeekPosition: (nextIndex: number) => void;
  onSpeedChange: (nextSpeed: number) => void;
  onSubmitMinigame?: (
    block: Block,
    payload: MinigameClientSubmitPayload,
  ) => Promise<MinigameGradeOutcome | void> | MinigameGradeOutcome | void;
  onMinigameTelemetry?: (
    block: Block,
    gameId: string,
    payload: MinigameTelemetryPayload,
  ) => Promise<MinigameCoachingNudge | null | void> | MinigameCoachingNudge | null | void;
  renderState?: (state: ClassroomState) => ReactNode;
}

export function ReplayStage({
  title,
  mobileTitle,
  backTo,
  backLabel,
  events,
  position,
  playing,
  speed,
  speaking = false,
  teacher,
  stageTheme,
  videoRef,
  topbarBadges,
  topBanner,
  deckStage,
  hideBoardStack = false,
  allowMinigameInteraction = false,
  burstOverlay,
  dockExtra,
  tray,
  disablePlay = false,
  onTogglePlay,
  onSeekPosition,
  onSpeedChange,
  onSubmitMinigame,
  onMinigameTelemetry,
}: ReplayStageProps) {
  const internalVideoRef = useRef<TutorVideoBoxHandle | null>(null);
  const lastDispatchedChoreoRef = useRef<string>("");
  useImperativeHandle(
    videoRef,
    () => ({
      pushSpeechLevel: (level) => internalVideoRef.current?.pushSpeechLevel(level),
      pushAudioTelemetry: (frame) => internalVideoRef.current?.pushAudioTelemetry?.(frame),
      pushWordTimings: (timings, startAtMs) =>
        internalVideoRef.current?.pushWordTimings?.(timings, startAtMs),
      pushSpeechChunk: (chunk) => internalVideoRef.current?.pushSpeechChunk(chunk),
      triggerInstantAction: (action, gen) =>
        internalVideoRef.current?.triggerInstantAction(action, gen),
      triggerOneShot: (kind, gen) => internalVideoRef.current?.triggerOneShot(kind, gen),
      triggerPuppetAction: (action, gen) =>
        internalVideoRef.current?.triggerPuppetAction(action, gen),
      applySemanticCue: (cue, gen) => internalVideoRef.current?.applySemanticCue(cue, gen),
      playClip: (slot, gen) => internalVideoRef.current?.playClip(slot, gen),
      showStill: (still) => internalVideoRef.current?.showStill(still),
      interrupt: (gen) => internalVideoRef.current?.interrupt(gen),
      switchToFreeTier: async () => {
        await internalVideoRef.current?.switchToFreeTier();
      },
    }),
    [],
  );
  const [showCaption, setShowCaption] = useState(true);
  const [reducedMotion, setReducedMotion] = useState(false);
  const [storedViewMode, setStoredViewMode] = useState<StageViewMode | null>(null);
  const [mobileOverride, setMobileOverride] = useState<StageMobileView>();
  const [isCompactTablet, setIsCompactTablet] = useState<boolean>(() =>
    typeof window !== "undefined" ? window.innerWidth >= 768 && window.innerWidth < 1100 : false,
  );

  useEffect(() => {
    const query = window.matchMedia("(prefers-reduced-motion: reduce)");
    const update = () => setReducedMotion(query.matches);
    update();
    query.addEventListener("change", update);
    return () => query.removeEventListener("change", update);
  }, []);

  useEffect(() => {
    const onResize = () => {
      setIsCompactTablet(window.innerWidth >= 768 && window.innerWidth < 1100);
    };
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, []);

  const effectiveViewMode: StageViewMode = isCompactTablet
    ? (storedViewMode ?? "board-first")
    : (storedViewMode ?? "split");

  const ordered = useMemo(() => [...events].sort((a, b) => a.seq - b.seq), [events]);
  const timeline = useMemo(
    () => buildReplayTimeline(ordered, teacher?.voice.rate),
    [ordered, teacher?.voice.rate],
  );
  const current = ordered[position - 1];
  const state = useMemo(
    () => restoreClassroom(ordered, current?.seq ?? 0),
    [ordered, current?.seq],
  );
  const playingGame = allowMinigameInteraction && state.board.some(
    (block) => block.id === state.activeBlockId && block.type === "minigame",
  );
  const mobileView = mobileOverride ?? (playingGame ? "board" : "teacher");
  const finalBoard = useMemo(
    () => restoreClassroom(ordered, Infinity).boardPages.flatMap((page) => page.blocks),
    [ordered],
  );
  const currentMs = timeline.offsetsMs[Math.min(position, timeline.offsetsMs.length - 1)] ?? 0;

  const labels = useMemo(() => videoBoxLabels(), []);
  const sidecarConnector = useMemo(() => createSidecarConnector(), []);
  const teacherConfig = useMemo(
    () => (teacher ? toVideoAvatarConfig(teacher, reducedMotion) : null),
    [teacher, reducedMotion],
  );

  const phase: LessonPhase = tray
    ? "awaiting"
    : playing && speaking
      ? "speaking"
      : playing
        ? "thinking"
        : position === 0
          ? "lobby"
          : "paused";

  const statusLabel = tray
    ? t.classroom.waiting
    : phase === "speaking"
      ? t.classroom.speaking
      : phase === "thinking"
        ? t.classroom.thinking
        : phase === "lobby"
          ? t.classroom.waitingStart
          : t.classroom.paused;

  const resolvedPose = tray
    ? "listening_empathy"
    : phase === "speaking"
      ? state.avatar.pose === "board_guiding"
        ? "board_guiding"
        : "lecturing"
      : phase === "thinking"
        ? "thinking"
        : "idle_companion";

  const choreography = useMemo(
    () =>
      resolveReplayChoreography({
        events: ordered,
        position,
        playing,
        speaking,
        hasTray: Boolean(tray),
        fallbackEmotion: state.avatar.emotion,
        boardGuiding: state.avatar.pose === "board_guiding",
      }),
    [ordered, position, playing, speaking, tray, state.avatar.emotion, state.avatar.pose],
  );

  // Dispatch synthesized/explicit choreography cues strictly in a committed effect (never during render).
  useEffect(() => {
    if (!playing || !current) return;
    if (current.type === "say" && !speaking) return;
    const key = `${position}:${current.seq}:${speaking ? 1 : 0}`;
    if (lastDispatchedChoreoRef.current === key) return;
    lastDispatchedChoreoRef.current = key;
    const handle = internalVideoRef.current;
    if (!handle) return;
    if (choreography.cue) {
      handle.applySemanticCue(choreography.cue, state.avatar.gen);
    }
    if (choreography.oneShot && !choreography.cue?.oneShot) {
      handle.triggerOneShot(choreography.oneShot, state.avatar.gen);
    }
  }, [choreography, current, playing, position, speaking, state.avatar.gen]);

  function downloadBoard() {
    const url = URL.createObjectURL(
      new Blob([boardMarkdown(finalBoard)], { type: "text/markdown;charset=utf-8" }),
    );
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = `${title.replace(/[\\/:*?"<>|]/g, "-").slice(0, 80) || "lesson"}.md`;
    anchor.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  const topbar = (
    <>
      <div className="flex min-w-0 flex-1 items-center gap-1.5 sm:gap-3">
        <Link
          to={backTo}
          aria-label={backLabel}
          className="inline-flex min-h-9 shrink-0 items-center gap-1.5 rounded-md px-1.5 py-1 text-caption font-medium text-fg-secondary hover:bg-surface-card hover:text-fg-primary sm:px-2"
        >
          <ArrowLeft size={15} aria-hidden="true" />
          <span className="hidden sm:inline">{backLabel}</span>
        </Link>
        <h1 className="min-w-0 truncate text-ui font-semibold text-fg-primary" aria-label={title}>
          {mobileTitle ? <><span className="md:hidden">{mobileTitle}</span><span className="hidden md:inline">{title}</span></> : title}
        </h1>
      </div>
      <div className="flex min-w-0 shrink-0 items-center gap-1.5 sm:gap-2">
        {topbarBadges}
        <button
          type="button"
          data-testid="replay-mobile-view"
          className="inline-flex min-h-11 min-w-11 items-center justify-center rounded-md border border-line-subtle text-caption font-medium md:hidden"
          onClick={() => setMobileOverride(mobileView === "teacher" ? "board" : "teacher")}
        >
          {mobileView === "teacher" ? t.classroom.mobileViewBoard : t.classroom.mobileViewTeacher}
        </button>
        <button
          type="button"
          data-testid="view-mode-toggle"
          aria-label={t.classroom.viewToggleHint}
          aria-pressed={effectiveViewMode === "board-first"}
          title={effectiveViewMode === "board-first" ? t.classroom.viewSplit : t.classroom.viewBoardFirst}
          onClick={() =>
            setStoredViewMode(effectiveViewMode === "split" ? "board-first" : "split")
          }
          className="hidden min-h-9 items-center gap-1.5 rounded-md border border-line-subtle bg-surface-card px-2.5 text-caption font-medium text-fg-secondary hover:text-fg-primary md:inline-flex"
        >
          {effectiveViewMode === "board-first" ? (
            <Monitor size={15} aria-hidden="true" />
          ) : (
            <PictureInPicture2 size={15} aria-hidden="true" />
          )}
          <span className="hidden xl:inline">
            {effectiveViewMode === "board-first" ? t.classroom.viewSplit : t.classroom.viewBoardFirst}
          </span>
        </button>
      </div>
    </>
  );

  const stageNode = (
    <div className="relative flex h-full min-h-0 flex-none items-center justify-center sm:flex-1 sm:w-full">
      {teacherConfig ? (
        <TutorVideoBox
          ref={internalVideoRef}
          config={teacherConfig}
          pose={resolvedPose}
          situation={choreography.situation}
          sentenceSeq={choreography.sentenceSeq}
          phase={phase}
          emotion={choreography.emotion}
          gen={state.avatar.gen}
          statusLabel={statusLabel}
          caption={state.caption || t.history.emptyCaption}
          captionVisible={showCaption}
          showSoundBars={playing && speaking}
          stageMode
          labels={labels}
          sidecarConnector={sidecarConnector}
        />
      ) : (
        <div
          data-testid="tutor-video-box"
          className="flex h-full w-full flex-col justify-end rounded-lg border border-line-subtle bg-surface-card p-5"
        >
          {showCaption ? (
            <p className="text-body leading-relaxed text-fg-primary" aria-live="polite">
              {state.caption || t.history.emptyCaption}
            </p>
          ) : null}
          <p className="mt-3 flex items-center justify-between text-ui font-semibold text-fg-primary">
            <span>{t.classroom.teacher}</span>
            <Badge tone="neutral">{statusLabel}</Badge>
          </p>
        </div>
      )}
    </div>
  );

  const boardNode = (
    <div className="relative flex min-h-0 flex-1 flex-col overflow-hidden">
      {mobileView === "board" && showCaption && playing && state.caption && !tray ? (
        <p aria-live="polite" className="max-h-[15dvh] shrink-0 overflow-y-auto border-b border-line-subtle px-3 py-2 text-ui md:hidden">
          {state.caption}
        </p>
      ) : null}
      <BoardPanel
        title={title}
        stage={state.stage}
        board={[...state.board]}
        pages={state.boardPages}
        dividers={[...state.dividers]}
        answeredCards={[...state.answeredCards]}
        activeBlockId={state.activeBlockId}
        activePoint={state.activePoint}
        latestMarkSeq={state.latestMarkSeq}
        progressiveSteps={false}
        trayOpen={Boolean(tray)}
        ready={false}
        allowMinigameInteraction={allowMinigameInteraction}
        reducedMotion={reducedMotion}
        trayKey={`${Boolean(tray)}:${position}`}
        topBanner={topBanner}
        deckStage={deckStage}
        hideBoardStack={hideBoardStack}
        onLocate={() => {}}
        onSubmitMinigame={onSubmitMinigame}
        onMinigameTelemetry={onMinigameTelemetry}
      />
      {burstOverlay}
      {tray}
    </div>
  );

  const dockBtnBase =
    "min-h-11 min-w-11 shrink-0 items-center justify-center gap-1.5 rounded-md border border-line-subtle bg-surface-card text-fg-primary text-caption font-medium transition-[background-color,border-color,color,transform] duration-fast ease-out hover:border-line-control hover:bg-surface-sunken active:not-disabled:scale-[0.97] disabled:opacity-45 disabled:cursor-not-allowed";

  const finished = ordered.length > 0 && position >= ordered.length;

  const dockNode = (
    <div className="flex h-full w-full items-center justify-between gap-3">
      <div className="flex shrink-0 items-center gap-2">
        <Button
          variant="primary"
          size="md"
          disabled={disablePlay || !ordered.length}
          leftIcon={playing && !disablePlay ? <Pause size={16} /> : <Play size={16} />}
          onClick={onTogglePlay}
          className="min-h-11"
        >
          {finished ? t.sample.restart : playing && !disablePlay ? t.history.pause : t.history.play}
        </Button>
      </div>

      <div className="flex min-w-0 flex-1 items-center gap-3">
        <span
          data-testid="replay-time-display"
          className="shrink-0 text-caption tabular-nums text-fg-secondary"
        >
          {formatMediaTime(currentMs)} / {formatMediaTime(timeline.totalMs)}
        </span>
        <div className="min-w-0 flex-1">
          <Slider
            value={currentMs}
            min={0}
            max={Math.max(1, timeline.totalMs)}
            step={Math.max(100, Math.round(timeline.totalMs / Math.max(1, ordered.length)))}
            disabled={!ordered.length}
            aria-label={t.history.position}
            onValueChange={(nextMs) => {
              onSeekPosition(indexAtTimeMs(timeline, nextMs));
            }}
          />
        </div>
      </div>

      <div className="flex shrink-0 items-center gap-1.5">
        <div className="hidden w-20 sm:block">
          <Select
            options={SPEED_OPTIONS}
            value={String(speed)}
            aria-label={t.classroom.speed}
            onValueChange={(next) => onSpeedChange(Number(next) || 1)}
          />
        </div>

        <button
          type="button"
          aria-label={t.classroom.toggleCaption}
          aria-pressed={showCaption}
          title={t.classroom.toggleCaption}
          onClick={() => setShowCaption((prev) => !prev)}
          className={`${dockBtnBase} hidden sm:inline-flex ${showCaption ? "border-accent text-accent-strong" : ""}`}
        >
          {showCaption ? <Captions size={18} aria-hidden="true" /> : <CaptionsOff size={18} aria-hidden="true" />}
        </button>

        <button
          type="button"
          disabled={!finalBoard.length}
          aria-label={t.history.exportBoard}
          title={t.history.exportBoard}
          onClick={downloadBoard}
          className={`${dockBtnBase} inline-flex px-2.5`}
        >
          <Download size={16} aria-hidden="true" />
          <span className="hidden md:inline">{t.history.exportBoard}</span>
        </button>

        {dockExtra}
      </div>
    </div>
  );

  return (
    <div className="contents" data-theme={stageTheme || teacher?.theme || undefined}>
      <StageShell
        className="cs-replay-stage"
        mobileView={mobileView}
        phase={phase}
        viewMode={effectiveViewMode}
        trayOpen={Boolean(tray)}
        topbar={topbar}
        stage={stageNode}
        board={boardNode}
        dock={dockNode}
      />
    </div>
  );
}
