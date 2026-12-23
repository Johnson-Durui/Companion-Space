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
export { boardLines, dollarFormulas, wholeFormula, type BoardLine } from "./lines";
export { boardMarkdown } from "./markdown";
export { LessonText, MathBlock } from "./math";
export { MinigameBlock, type MinigameBlockProps } from "./minigame";
export { PlayableWorldView, type PlayableWorldViewProps } from "./game-world/PlayableWorldView";
export {
  computeForgeProfile,
  computeStateHash,
  computeTrajectoryCurve,
  createPlayableWorldKernel,
  evaluateTrajectory,
  fnv1a32Hex,
  GA_KERNEL_JS_SOURCE,
  imul32,
  mulberry32Step,
  propagateFlow,
  round4,
  canonicalJson,
} from "./game-world/kernel-source";
export { buildSandboxHtml, type BuildSandboxHtmlOptions } from "./game-world/sandbox-html";
export {
  resolveStylePack,
  STYLE_PACK_LIST,
  STYLE_PACKS,
  type CanvasTextureRecipe,
  type StylePackDefinition,
  type StylePackPalette,
} from "./game-world/style-packs";
export {
  STYLE_PACK_IDS,
  WORLD_ARCHETYPES,
  type ConveyorTriageBeatConfig,
  type FlowEdge,
  type FlowNode,
  type FlowRouterBeatConfig,
  type ForgeAxis,
  type ForgeIngredient,
  type KnowledgeRuleSpec,
  type LevelBeatKind,
  type LevelBeatSpec,
  type MinigameCoachingNudge,
  type MinigameRemixRequestPayload,
  type MinigameTelemetryPayload,
  type OnboardingSpec,
  type PlayableWorldActionEntry,
  type PlayableWorldKernel,
  type PlayableWorldPublicSpec,
  type PlayableWorldSubmitPayload,
  type PlayableWorldSubmitTelemetry,
  type SpatialForgeBeatConfig,
  type StylePackId,
  type SystemBalancerBeatConfig,
  type SystemBalancerLever,
  type SystemBalancerMeter,
  type TrajectoryControl,
  type TrajectoryCurveMode,
  type TrajectoryLabBeatConfig,
  type TrajectoryZone,
  type TriageBin,
  type TriageItem,
  type VerificationCheckId,
  type VerificationCheckItem,
  type VerificationMetrics,
  type VerificationSummary,
  type WorldAction,
  type WorldActionPreview,
  type WorldArchetype,
  type WorldBeatConfig,
  type WorldHostCommand,
  type WorldIframeMessage,
  type WorldIframeSyncMessage,
  type WorldKernelState,
  type WorldKernelStepResult,
  type WorldPreviewDelta,
  type WorldStatus,
} from "./game-world/types";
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
export { boardPlotSize, plotYDomain } from "./plot-domain";
export { SketchBlock } from "./sketch";
export { drawSketch, parseSketch, sketchNotes, type SketchDrawing, type SketchSpec } from "./sketch-draw";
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
