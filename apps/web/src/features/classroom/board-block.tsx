import { BoardBlock as SharedBoardBlock } from "@companion-space/board";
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
  onZoom?: (block: Block) => void;
  onSaveToNote?: (block: Block) => void;
  onSavePlotParam?: (name: string, value: number) => void;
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
  onZoom,
  onSaveToNote,
  onSavePlotParam,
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
      onZoom={onZoom}
      onSaveToNote={onSaveToNote}
      onSavePlotParam={onSavePlotParam}
      labels={{
        locate: t.classroom.locate,
        renderError: t.classroom.boardRenderError,
        viewSource: t.classroom.boardViewSource,
        imageAlt: t.classroom.boardImageAlt,
        copy: t.classroom.boardCopy,
        copied: t.classroom.boardCopied,
        saveToNote: t.classroom.boardSaveToNote,
        savedToNote: t.classroom.boardSavedToNote,
        zoom: t.classroom.boardZoom,
        plotReset: t.classroom.boardPlotReset,
        plotPlay: t.classroom.boardPlotPlay,
        plotPause: t.classroom.boardPlotPause,
        plotSaveParam: t.classroom.boardPlotSaveParam,
      }}
    />
  );
}
