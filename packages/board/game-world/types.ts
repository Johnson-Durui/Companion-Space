export const WORLD_ARCHETYPES = [
  "system_balancer",
  "flow_router",
  "conveyor_triage",
  "spatial_forge",
  "trajectory_lab",
] as const;

export type WorldArchetype = (typeof WORLD_ARCHETYPES)[number];

export const STYLE_PACK_IDS = [
  "flat-vector",
  "ink-and-paper",
  "neon-instrument",
  "cozy-pixel",
  "paper-cut-theatre",
] as const;

export type StylePackId = (typeof STYLE_PACK_IDS)[number];

export type LevelBeatKind = "teach" | "practice" | "twist" | "test";

export interface KnowledgeRuleSpec {
  id: string;
  kind: "skill" | "fact";
  statement: string;
  misconception: string;
  boundary: "exact" | "simplified";
  visible_consequence: string;
  kp_id?: string | null;
}

export interface OnboardingSpec {
  goal: string;
  first_action_id: string;
  prompt: string;
  confirm: string;
}

export type VerificationCheckId =
  | "opens_and_plays"
  | "newcomer_ready"
  | "visual_world"
  | "fun_and_fair"
  | "rules_decide_outcome"
  | "reproducible";

export interface VerificationCheckItem {
  id: VerificationCheckId;
  label: string;
  passed: boolean;
  detail: string;
}

export interface VerificationMetrics {
  informed_win_rate: number;
  random_win_rate: number;
  idle_win_rate: number;
  mono_max_win_rate: number;
  min_misconception_gap: number;
  determinism_hash: string;
}

export interface VerificationSummary {
  passed: boolean;
  score: number;
  source: "llm_verified" | "llm_repaired" | "synthesized_verified";
  checks: VerificationCheckItem[];
  metrics: VerificationMetrics;
}

/* --- Archetype 1: system_balancer --- */
export interface SystemBalancerMeter {
  id: string;
  label: string;
  unit: string;
  min: number;
  max: number;
  start: number;
  target_min: number;
  target_max: number;
  danger_low: number;
  danger_high: number;
  drift: number;
}

export interface SystemBalancerLever {
  id: string;
  label: string;
  verb: string;
  effects: Record<string, number>;
  rule_id: string;
  is_misconception?: boolean;
  cooldown?: number;
  cause_on_fail: string;
}

export interface SystemBalancerBeatConfig {
  meters: SystemBalancerMeter[];
  levers: SystemBalancerLever[];
  hold_turns: number;
}

/* --- Archetype 2: flow_router --- */
export interface FlowNode {
  id: string;
  label: string;
  kind: "source" | "switch" | "gate" | "sink";
  x: number;
  y: number;
  state_options?: string[];
  initial_state?: string;
  rule_id?: string;
}

export interface FlowEdge {
  id: string;
  from: string;
  to: string;
  active_when_state?: string | null;
  signal_transform?: string | null;
  is_trap?: boolean;
  trap_rule_id?: string | null;
  trap_cause?: string | null;
}

export interface FlowRouterBeatConfig {
  nodes: FlowNode[];
  edges: FlowEdge[];
  required_sinks: string[];
  target_signal: string;
}

/* --- Archetype 3: conveyor_triage --- */
export interface TriageBin {
  id: string;
  label: string;
  color_role: "accent" | "success" | "warning" | "info";
  rule_id: string;
}

export interface TriageItem {
  id: string;
  label: string;
  badges: string[];
  correct_bin: string;
  trap_bin?: string | null;
  rule_id: string;
  trap_cause: string;
}

export interface ConveyorTriageBeatConfig {
  bins: TriageBin[];
  items: TriageItem[];
  max_errors: number;
}

/* --- Archetype 4: spatial_forge --- */
export interface ForgeAxis {
  id: string;
  label: string;
}

export interface ForgeIngredient {
  id: string;
  label: string;
  symbol: string;
  vector: Record<string, number>;
  max_qty: number;
  rule_id: string;
  is_trap?: boolean;
  trap_cause?: string | null;
}

export interface SpatialForgeBeatConfig {
  axes: ForgeAxis[];
  target_profile: Record<string, number>;
  tolerance: number;
  ingredients: ForgeIngredient[];
  max_slots: number;
}

/* --- Archetype 5: trajectory_lab --- */
export type TrajectoryCurveMode = "parabola" | "wave" | "decay" | "orbit";

export interface TrajectoryControl {
  id: string;
  label: string;
  unit: string;
  min: number;
  max: number;
  step: number;
  start: number;
}

export interface TrajectoryZone {
  x: number;
  y: number;
  radius: number;
  label: string;
  rule_id?: string;
  cause?: string;
}

export interface TrajectoryLabBeatConfig {
  controls: [TrajectoryControl, TrajectoryControl];
  curve_mode: TrajectoryCurveMode;
  target_zone: TrajectoryZone;
  hazards: TrajectoryZone[];
  rule_id: string;
  max_launches: number;
}

export type WorldBeatConfig =
  | SystemBalancerBeatConfig
  | FlowRouterBeatConfig
  | ConveyorTriageBeatConfig
  | SpatialForgeBeatConfig
  | TrajectoryLabBeatConfig;

export interface LevelBeatSpec {
  index: number;
  kind: LevelBeatKind;
  title: string;
  goal_hint: string;
  rules: string[];
  new_concepts: string[];
  max_steps: number;
  config: WorldBeatConfig;
}

export interface PlayableWorldPublicSpec {
  game_id?: string;
  kp_id?: string;
  kp_name?: string;
  mechanic: "playable_world";
  schema_version: 1;
  title: string;
  prompt: string;
  tagline: string;
  practitioner: string;
  core_verb: string;
  archetype: WorldArchetype;
  style_pack: StylePackId;
  difficulty_tier: number;
  seed: number;
  inspiration?: string | null;
  parent_game_id?: string | null;
  knowledge_rules: KnowledgeRuleSpec[];
  beats: LevelBeatSpec[];
  onboarding: OnboardingSpec;
  verification: VerificationSummary;
  word_count: number;
}

/* --- Submit, Remix & Telemetry Contracts --- */
export interface PlayableWorldActionEntry {
  beat: number;
  action_id: string;
}

export interface PlayableWorldSubmitTelemetry {
  elapsed_ms: number;
  hints_used: number;
  previews_used: number;
  completed: boolean;
  violated_rules: Record<string, number>;
  followed_rules: Record<string, number>;
  last_cause: string | null;
}

export interface PlayableWorldSubmitPayload {
  seed: number;
  actions: PlayableWorldActionEntry[];
  telemetry: PlayableWorldSubmitTelemetry;
}

export interface MinigameRemixRequestPayload {
  instruction?: string;
  archetype?: WorldArchetype | null;
  style_pack?: StylePackId | null;
  difficulty_delta?: number;
  focus_violated_rules?: boolean;
  emit_to_board?: boolean;
}

export interface MinigameTelemetryPayload {
  beat_index: number;
  step: number;
  status: WorldStatus;
  progress: number;
  action_tags: string[];
  last_cause: string | null;
  cause_rule_id: string | null;
  violated_rules: Record<string, number>;
  followed_rules: Record<string, number>;
  observe_text: string;
}

export interface MinigameCoachingNudge {
  rule_id: string;
  statement: string;
  misconception: string;
  visible_consequence: string;
}

/* --- Deterministic Simulation Kernel Types (`window.__GA__`) --- */
export type WorldStatus = "playing" | "won" | "lost";

export interface WorldAction {
  id: string;
  type: string;
  label: string;
  target_id: string;
}

export interface SystemBalancerCoreState {
  meter_values: Record<string, number>;
  hold_streak: number;
  cooldowns: Record<string, number>;
  stability: number;
}

export interface FlowRouterCoreState {
  node_states: Record<string, string>;
  energized_nodes: string[];
  sink_signals: Record<string, string>;
  integrity: number;
  pulse_count: number;
}

export interface ConveyorTriageCoreState {
  order: number[];
  cursor: number;
  sorted_count: number;
  errors: number;
  streak: number;
}

export interface SpatialForgeCoreState {
  counts: Record<string, number>;
  attempts_left: number;
}

export interface TrajectoryLabCoreState {
  params: Record<string, number>;
  launches_left: number;
  last_outcome: "none" | "hit" | "hazard" | "miss";
}

export type WorldCoreState =
  | SystemBalancerCoreState
  | FlowRouterCoreState
  | ConveyorTriageCoreState
  | SpatialForgeCoreState
  | TrajectoryLabCoreState;

export interface WorldKernelState {
  archetype: WorldArchetype;
  seed: number;
  rng: number;
  beat_index: number;
  status: WorldStatus;
  steps: number;
  total_steps: number;
  last_cause: string | null;
  cause_rule_id: string | null;
  last_action_id: string | null;
  last_action_tags: string[];
  last_beat_won: boolean;
  violated_rules: Record<string, number>;
  followed_rules: Record<string, number>;
  core: WorldCoreState;
}

export interface WorldPreviewDelta {
  key: string;
  label: string;
  delta?: number;
  value?: number | string;
  tone: "good" | "bad" | "neutral";
  detail?: string;
}

export interface WorldActionPreview {
  action_id: string;
  tags: string[];
  status_after: WorldStatus;
  beat_won: boolean;
  beat_lost: boolean;
  deltas: WorldPreviewDelta[];
  cause_preview: string | null;
  state_after: WorldKernelState;
  curve_points?: Array<{ x: number; y: number }>;
  active_edges?: string[];
  trap_edges?: string[];
}

export interface WorldKernelStepResult {
  applied: boolean;
  beat_before: number;
  beat_after: number;
  beat_won: boolean;
  status: WorldStatus;
  tags: string[];
  last_cause: string | null;
  cause_rule_id: string | null;
  progress: number;
  hash: string;
  state: WorldKernelState;
}

export interface PlayableWorldKernel {
  reset(seed?: number): WorldKernelState;
  state(): WorldKernelState;
  status(): WorldStatus;
  legalActions(): WorldAction[];
  step(actionId: string): WorldKernelStepResult;
  progress(): number;
  phase(): string;
  snapshot(): string;
  restore(snap: string): WorldKernelState;
  withoutNotifications<T>(fn: () => T): T;
  actionTags(actionId: string): string[];
  preview(actionId: string): WorldActionPreview | null;
  stateHash(): string;
  observeText(): string;
  subscribe?(listener: (event: { type: string; state: WorldKernelState }) => void): () => void;
}

/* --- PostMessage Bridge (Section 6) --- */
export type WorldIframeReadyMessage = {
  source: "ga-world";
  gameId: string;
  type: "ready";
  hash: string;
};

export type WorldIframeTelemetryMessage = {
  source: "ga-world";
  gameId: string;
  type: "telemetry";
  beatBefore?: number;
  beatIndex: number;
  step: number;
  status: WorldStatus;
  progress: number;
  actionId: string;
  actionTags: string[];
  actions?: PlayableWorldActionEntry[];
  lastCause: string | null;
  causeRuleId: string | null;
  violatedRules: Record<string, number>;
  followedRules: Record<string, number>;
  previewsUsed: number;
  observeText: string;
  hash: string;
};

export type WorldIframeSyncMessage = {
  source: "ga-world";
  gameId: string;
  type: "sync";
  reason: "reset" | "undo";
  beatIndex: number;
  step: number;
  status: WorldStatus;
  progress: number;
  actions: PlayableWorldActionEntry[];
  violatedRules: Record<string, number>;
  followedRules: Record<string, number>;
  lastCause: string | null;
  previewsUsed: number;
  hintsUsed: number;
  hash: string;
};

export type WorldIframeCompleteMessage = {
  source: "ga-world";
  gameId: string;
  type: "complete";
  status: "won" | "lost";
  seed: number;
  actions: PlayableWorldActionEntry[];
  telemetry: PlayableWorldSubmitTelemetry;
  hash: string;
};

export type WorldIframeMessage =
  | WorldIframeReadyMessage
  | WorldIframeTelemetryMessage
  | WorldIframeSyncMessage
  | WorldIframeCompleteMessage;

export type WorldHostCommand =
  | { source: "ga-host"; gameId: string; type: "reset" }
  | { source: "ga-host"; gameId: string; type: "undo" }
  | { source: "ga-host"; gameId: string; type: "hint" }
  | { source: "ga-host"; gameId: string; type: "set_style_pack"; stylePack: StylePackId };
