export {
  BoardBlock,
  canSplitTextLines,
  nextRevealCount,
  normalizeMarkStyle,
  type BoardBlockProps,
  type BoardLabels,
  type NormalizedMarkStyle,
} from "./components";
export { DiagramBlock } from "./diagram";
export { boardMarkdown } from "./markdown";
export { LessonText, MathBlock } from "./math";
export { MinigameBlock, type MinigameBlockProps } from "./minigame";
export {
  parseMinigameSpec,
  validateMinigameObject,
  type BucketSortSpec,
  type ConceptMatchSpec,
  type MinigameClientSubmitPayload,
  type MinigameGradeOutcome,
  type MinigameLabels,
  type MinigameMechanic,
  type MinigamePublicSpec,
  type SequenceOrderSpec,
  type SpeedBlitzSpec,
  type SpotErrorSpec,
} from "./minigame-validation";
export { PlotBlock } from "./plot";
export { SlideBlock, type SlideBlockLabels } from "./slide";
export { applyBoardEvent, applyVisibleBoardEvent } from "./reducer";
export { blockTypes, type Block, type BlockType, type Board, type BoardEvent, type BoardMark, type Page } from "./types";
export {
  parseImageSpec,
  parsePlotSpec,
  parseSlideSpec,
  validPlotExpression,
  type ImageSpec,
  type PlotKeyframe,
  type PlotParam,
  type PlotSpec,
  type SlideBlockSpec,
  type SlideBulletSpec,
} from "./validation";
