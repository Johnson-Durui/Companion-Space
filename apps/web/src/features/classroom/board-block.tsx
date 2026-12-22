import {
  BoardBlock as SharedBoardBlock,
  type MinigameClientSubmitPayload,
  type MinigameCoachingNudge,
  type MinigameGradeOutcome,
  type MinigameRemixRequestPayload,
  type MinigameTelemetryPayload,
} from "@companion-space/board";
import t from "../../locales/zh-CN.json";
import type { Block } from "./board";

export interface ClassroomBoardBlockProps {
  block: Block;
  locate?: (target: string) => void;
  latestMarkSeq?: number;
  isActiveBlock?: boolean;
  progressiveSteps?: boolean;
  reducedMotion?: boolean;
  showTools?: boolean;
  lineStart?: number;
  compact?: boolean;
  room?: number;
  onZoom?: (block: Block) => void;
  onSaveToNote?: (block: Block) => void;
  onSavePlotParam?: (name: string, value: number) => void;
  onSubmitMinigame?: (
    payload: MinigameClientSubmitPayload,
  ) => Promise<MinigameGradeOutcome | void> | MinigameGradeOutcome | void;
  onRemixMinigame?: (
    gameId: string,
    req: MinigameRemixRequestPayload,
  ) => Promise<void> | void;
  onMinigameTelemetry?: (
    gameId: string,
    payload: MinigameTelemetryPayload,
  ) => Promise<MinigameCoachingNudge | null | void> | MinigameCoachingNudge | null | void;
}

export function BoardBlock({
  block,
  locate,
  latestMarkSeq,
  isActiveBlock,
  progressiveSteps,
  reducedMotion,
  showTools,
  lineStart,
  compact,
  room,
  onZoom,
  onSaveToNote,
  onSavePlotParam,
  onSubmitMinigame,
  onRemixMinigame,
  onMinigameTelemetry,
}: ClassroomBoardBlockProps) {
  return (
    <SharedBoardBlock
      block={block}
      locate={locate}
      latestMarkSeq={latestMarkSeq}
      isActiveBlock={isActiveBlock}
      progressiveSteps={progressiveSteps}
      reducedMotion={reducedMotion}
      showTools={showTools}
      lineStart={lineStart}
      compact={compact}
      room={room}
      minigameLabels={t.minigame}
      onZoom={onZoom}
      onSaveToNote={onSaveToNote}
      onSavePlotParam={onSavePlotParam}
      onSubmitMinigame={onSubmitMinigame}
      onRemixMinigame={onRemixMinigame}
      onMinigameTelemetry={onMinigameTelemetry}
      labels={{
        locate: t.classroom.locate,
        renderError: t.classroom.boardRenderError,
        viewSource: t.classroom.boardViewSource,
        imageAlt: t.classroom.boardImageAlt,
        copy: t.classroom.boardCopy,
        copied: t.classroom.boardCopied,
        copyFailed: t.classroom.boardCopyFailed,
        saveToNote: t.classroom.boardSaveToNote,
        savedToNote: t.classroom.boardSavedToNote,
        zoom: t.classroom.boardZoom,
        plotReset: t.classroom.boardPlotReset,
        plotPlay: t.classroom.boardPlotPlay,
        plotPause: t.classroom.boardPlotPause,
        plotSaveParam: t.classroom.boardPlotSaveParam,
        slideBadge: t.classroom.boardSlideBadge,
        slideTakeaway: t.classroom.boardSlideTakeaway,
        slidePitfall: t.classroom.boardSlidePitfall,
        slidePreviewImage: t.classroom.boardSlidePreviewImage,
        slideCardView: t.classroom.boardSlideCardView,
      }}
    />
  );
}
