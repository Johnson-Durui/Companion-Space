import {
  STYLE_PACK_IDS,
  WORLD_ARCHETYPES,
  type ConveyorTriageBeatConfig,
  type FlowRouterBeatConfig,
  type KnowledgeRuleSpec,
  type LevelBeatKind,
  type LevelBeatSpec,
  type OnboardingSpec,
  type PlayableWorldPublicSpec,
  type SpatialForgeBeatConfig,
  type StylePackId,
  type SystemBalancerBeatConfig,
  type TrajectoryCurveMode,
  type TrajectoryLabBeatConfig,
  type VerificationCheckItem,
  type VerificationSummary,
  type WorldArchetype,
  type WorldBeatConfig,
} from "./game-world/types";

export type MinigameMechanic =
  | "concept_match"
  | "sequence_order"
  | "bucket_sort"
  | "spot_error"
  | "speed_blitz"
  | "playable_world";

export type ConceptMatchItem = { id: string; text: string };
export type SequenceStepItem = { id: string; text: string };
export type BucketDef = { id: string; label: string };
export type BucketCardItem = { id: string; text: string };
export type SpotErrorLine = { id: string; line_no: number; text: string };
export type ChoiceOptionItem = { key: string; text: string };
export type SpeedBlitzRound = {
  id: string;
  item_id: string;
  stem: string;
  options: readonly ChoiceOptionItem[];
};

type BaseMinigameSpec = {
  game_id?: string;
  title: string;
  prompt: string;
  kp_id?: string;
  kp_name?: string;
};

export type ConceptMatchSpec = BaseMinigameSpec & {
  mechanic: "concept_match";
  left_items: readonly ConceptMatchItem[];
  right_items: readonly ConceptMatchItem[];
};

export type SequenceOrderSpec = BaseMinigameSpec & {
  mechanic: "sequence_order";
  steps: readonly SequenceStepItem[];
};

export type BucketSortSpec = BaseMinigameSpec & {
  mechanic: "bucket_sort";
  buckets: readonly BucketDef[];
  cards: readonly BucketCardItem[];
};

export type SpotErrorSpec = BaseMinigameSpec & {
  mechanic: "spot_error";
  lines: readonly SpotErrorLine[];
  fixes: readonly ChoiceOptionItem[];
};

export type SpeedBlitzSpec = BaseMinigameSpec & {
  mechanic: "speed_blitz";
  time_limit_sec: number;
  rounds: readonly SpeedBlitzRound[];
};

export type MinigamePublicSpec =
  | ConceptMatchSpec
  | SequenceOrderSpec
  | BucketSortSpec
  | SpotErrorSpec
  | SpeedBlitzSpec
  | PlayableWorldPublicSpec;

export type MinigameClientSubmitPayload = {
  game_id?: string;
  mechanic: MinigameMechanic;
  submission: Record<string, unknown>;
  round_index?: number;
  hint_request?: boolean;
  dont_know?: boolean;
  finalize?: boolean;
};

export type MinigameGradeOutcome = {
  verdict: "correct" | "partial" | "incorrect" | "dont_know" | "hint";
  status?: "active" | "completed" | "abandoned";
  hits?: number;
  total?: number;
  part_outcomes?: Readonly<Record<string, "correct" | "incorrect">>;
  score?: number;
  max_score?: number;
  streak?: number;
  combo_max?: number;
  attempts?: number;
  hint_level?: number;
  hint_target_id?: string | null;
  current_round?: number;
  total_rounds?: number;
  avatar_oneshot?: "praise" | "surprise" | "celebrate" | "comfort" | "encourage" | "hint";
  revealed_solution?: Record<string, unknown> | null;
  explanation?: string | null;
  xp_awarded?: number;
  mastery_delta?: {
    kp_id: string;
    p_before: number;
    p_after: number;
    status: string;
  } | null;
};

export type MinigameLabels = {
  mechanicConceptMatch?: string;
  mechanicSequenceOrder?: string;
  mechanicBucketSort?: string;
  mechanicSpotError?: string;
  mechanicSpeedBlitz?: string;
  mechanicPlayableWorld?: string;
  remix?: string;
  verificationBadge?: string;
  stylePack?: string;
  finishSubmit?: string;
  submit?: string;
  submitting?: string;
  reset?: string;
  undo?: string;
  hint?: string;
  dontKnow?: string;
  moveUp?: string;
  moveDown?: string;
  removeStep?: string;
  leftColumn?: string;
  rightColumn?: string;
  pairSelectedHint?: string;
  sequenceSlotsLabel?: string;
  sequencePoolLabel?: string;
  sequenceEmptyHint?: string;
  bucketCurrentCard?: string;
  bucketAllPlaced?: string;
  spotSelectLine?: string;
  spotSelectFix?: string;
  blitzRoundOf?: string;
  blitzUntimed?: string;
  blitzTimed?: string;
  scoreLabel?: string;
  streakLabel?: string;
  verdictCorrect?: string;
  verdictPartial?: string;
  verdictIncorrect?: string;
  verdictRevealed?: string;
  hintHighlightNote?: string;
  readOnlyBadge?: string;
  xpEarned?: string;
};

const ID_RE = /^[A-Za-z0-9_-]{1,64}$/;

function cleanId(raw: unknown): string | null {
  if (typeof raw !== "string") return null;
  const trimmed = raw.trim();
  return ID_RE.test(trimmed) ? trimmed : null;
}

function cleanText(raw: unknown, maxLen = 320): string | null {
  if (typeof raw !== "string") return null;
  const trimmed = raw.trim();
  if (!trimmed || trimmed.length > maxLen) return null;
  return trimmed;
}

function parseTextItems(raw: unknown, minCount: number, maxCount: number): { id: string; text: string }[] | null {
  if (!Array.isArray(raw) || raw.length < minCount || raw.length > maxCount) return null;
  const seen = new Set<string>();
  const result: { id: string; text: string }[] = [];
  for (const item of raw) {
    if (!item || typeof item !== "object" || Array.isArray(item)) return null;
    const obj = item as Record<string, unknown>;
    const id = cleanId(obj.id);
    const text = cleanText(obj.text, 260);
    if (!id || !text || seen.has(id)) return null;
    seen.add(id);
    result.push({ id, text });
  }
  return result;
}

function parseChoiceOptions(raw: unknown, minCount: number, maxCount: number): ChoiceOptionItem[] | null {
  if (!Array.isArray(raw) || raw.length < minCount || raw.length > maxCount) return null;
  const seen = new Set<string>();
  const result: ChoiceOptionItem[] = [];
  for (const item of raw) {
    if (!item || typeof item !== "object" || Array.isArray(item)) return null;
    const obj = item as Record<string, unknown>;
    const key = cleanId(obj.key);
    const text = cleanText(obj.text, 240);
    if (!key || !text || seen.has(key.toLowerCase())) return null;
    seen.add(key.toLowerCase());
    result.push({ key, text });
  }
  return result;
}

export function parseMinigameSpec(source: string): MinigamePublicSpec | null {
  if (!source || source.length > 64_000) return null;
  try {
    const parsed: unknown = JSON.parse(source);
    return validateMinigameObject(parsed);
  } catch {
    return null;
  }
}

function isPlainObject(raw: unknown): raw is Record<string, unknown> {
  return Boolean(raw) && typeof raw === "object" && !Array.isArray(raw);
}

function isFiniteNum(raw: unknown): raw is number {
  return typeof raw === "number" && Number.isFinite(raw);
}

function cleanNumberRecord(raw: unknown): Record<string, number> | null {
  if (!isPlainObject(raw)) return null;
  const out: Record<string, number> = {};
  for (const [k, v] of Object.entries(raw)) {
    const id = cleanId(k);
    if (!id || !isFiniteNum(v)) return null;
    out[id] = v;
  }
  return out;
}

function validateBeatConfig(archetype: WorldArchetype, raw: unknown): WorldBeatConfig | null {
  if (!isPlainObject(raw)) return null;

  if (archetype === "system_balancer") {
    if (!Array.isArray(raw.meters) || raw.meters.length < 1 || raw.meters.length > 4) return null;
    if (!Array.isArray(raw.levers) || raw.levers.length < 2 || raw.levers.length > 6) return null;
    if (!isFiniteNum(raw.hold_turns) || raw.hold_turns < 1 || raw.hold_turns > 6) return null;
    const meters: SystemBalancerBeatConfig["meters"] = [];
    for (const entry of raw.meters) {
      if (!isPlainObject(entry)) return null;
      const id = cleanId(entry.id);
      const label = cleanText(entry.label, 80);
      const unit = typeof entry.unit === "string" && entry.unit.length <= 16 ? entry.unit : "";
      if (
        !id ||
        !label ||
        !isFiniteNum(entry.min) ||
        !isFiniteNum(entry.max) ||
        entry.max <= entry.min ||
        !isFiniteNum(entry.start) ||
        !isFiniteNum(entry.target_min) ||
        !isFiniteNum(entry.target_max) ||
        !isFiniteNum(entry.danger_low) ||
        !isFiniteNum(entry.danger_high) ||
        !isFiniteNum(entry.drift)
      ) {
        return null;
      }
      meters.push({
        id,
        label,
        unit,
        min: entry.min,
        max: entry.max,
        start: entry.start,
        target_min: entry.target_min,
        target_max: entry.target_max,
        danger_low: entry.danger_low,
        danger_high: entry.danger_high,
        drift: entry.drift,
      });
    }
    const levers: SystemBalancerBeatConfig["levers"] = [];
    for (const entry of raw.levers) {
      if (!isPlainObject(entry)) return null;
      const id = cleanId(entry.id);
      const label = cleanText(entry.label, 80);
      const verb = cleanText(entry.verb, 48) ?? label;
      const effects = cleanNumberRecord(entry.effects);
      const rule_id = cleanId(entry.rule_id);
      const cause_on_fail = cleanText(entry.cause_on_fail, 200);
      if (!id || !label || !verb || !effects || !rule_id || !cause_on_fail) return null;
      levers.push({
        id,
        label,
        verb,
        effects,
        rule_id,
        ...(typeof entry.is_misconception === "boolean" ? { is_misconception: entry.is_misconception } : {}),
        ...(isFiniteNum(entry.cooldown) ? { cooldown: Math.max(0, Math.min(4, Math.round(entry.cooldown))) } : {}),
        cause_on_fail,
      });
    }
    return { meters, levers, hold_turns: Math.round(raw.hold_turns) };
  }

  if (archetype === "flow_router") {
    if (!Array.isArray(raw.nodes) || raw.nodes.length < 3 || raw.nodes.length > 10) return null;
    if (!Array.isArray(raw.edges) || raw.edges.length < 2 || raw.edges.length > 20) return null;
    if (!Array.isArray(raw.required_sinks) || raw.required_sinks.length < 1) return null;
    const target_signal = cleanText(raw.target_signal, 40);
    if (!target_signal) return null;
    const nodes: FlowRouterBeatConfig["nodes"] = [];
    for (const entry of raw.nodes) {
      if (!isPlainObject(entry)) return null;
      const id = cleanId(entry.id);
      const label = cleanText(entry.label, 80);
      const kind = entry.kind;
      if (
        !id ||
        !label ||
        (kind !== "source" && kind !== "switch" && kind !== "gate" && kind !== "sink") ||
        !isFiniteNum(entry.x) ||
        !isFiniteNum(entry.y)
      ) {
        return null;
      }
      const state_options = Array.isArray(entry.state_options)
        ? entry.state_options.filter((v): v is string => typeof v === "string" && v.trim().length > 0)
        : undefined;
      nodes.push({
        id,
        label,
        kind,
        x: entry.x,
        y: entry.y,
        ...(state_options && state_options.length > 0 ? { state_options } : {}),
        ...(typeof entry.initial_state === "string" ? { initial_state: entry.initial_state } : {}),
        ...(cleanId(entry.rule_id) ? { rule_id: cleanId(entry.rule_id)! } : {}),
      });
    }
    const edges: FlowRouterBeatConfig["edges"] = [];
    for (const entry of raw.edges) {
      if (!isPlainObject(entry)) return null;
      const id = cleanId(entry.id);
      const from = cleanId(entry.from);
      const to = cleanId(entry.to);
      if (!id || !from || !to) return null;
      edges.push({
        id,
        from,
        to,
        active_when_state: typeof entry.active_when_state === "string" ? entry.active_when_state : null,
        signal_transform: typeof entry.signal_transform === "string" ? entry.signal_transform : null,
        ...(typeof entry.is_trap === "boolean" ? { is_trap: entry.is_trap } : {}),
        trap_rule_id: cleanId(entry.trap_rule_id) ?? null,
        trap_cause: cleanText(entry.trap_cause, 200) ?? null,
      });
    }
    const required_sinks = raw.required_sinks.map(cleanId).filter((v): v is string => Boolean(v));
    if (required_sinks.length !== raw.required_sinks.length) return null;
    return { nodes, edges, required_sinks, target_signal };
  }

  if (archetype === "conveyor_triage") {
    if (!Array.isArray(raw.bins) || raw.bins.length < 2 || raw.bins.length > 4) return null;
    if (!Array.isArray(raw.items) || raw.items.length < 2 || raw.items.length > 12) return null;
    const max_errors = isFiniteNum(raw.max_errors) ? Math.max(0, Math.min(5, Math.round(raw.max_errors))) : 1;
    const bins: ConveyorTriageBeatConfig["bins"] = [];
    for (const entry of raw.bins) {
      if (!isPlainObject(entry)) return null;
      const id = cleanId(entry.id);
      const label = cleanText(entry.label, 80);
      const rule_id = cleanId(entry.rule_id);
      const role = entry.color_role;
      if (
        !id ||
        !label ||
        !rule_id ||
        (role !== "accent" && role !== "success" && role !== "warning" && role !== "info")
      ) {
        return null;
      }
      bins.push({ id, label, color_role: role, rule_id });
    }
    const items: ConveyorTriageBeatConfig["items"] = [];
    for (const entry of raw.items) {
      if (!isPlainObject(entry)) return null;
      const id = cleanId(entry.id);
      const label = cleanText(entry.label, 120);
      const correct_bin = cleanId(entry.correct_bin);
      const rule_id = cleanId(entry.rule_id);
      const trap_cause = cleanText(entry.trap_cause, 200);
      if (!id || !label || !correct_bin || !rule_id || !trap_cause || !Array.isArray(entry.badges)) return null;
      const badges = entry.badges
        .map((b) => cleanText(b, 48))
        .filter((b): b is string => Boolean(b));
      items.push({
        id,
        label,
        badges,
        correct_bin,
        trap_bin: cleanId(entry.trap_bin) ?? null,
        rule_id,
        trap_cause,
      });
    }
    return { bins, items, max_errors };
  }

  if (archetype === "spatial_forge") {
    if (!Array.isArray(raw.axes) || raw.axes.length < 2 || raw.axes.length > 4) return null;
    if (!Array.isArray(raw.ingredients) || raw.ingredients.length < 2 || raw.ingredients.length > 6) return null;
    const target_profile = cleanNumberRecord(raw.target_profile);
    if (!target_profile || !isFiniteNum(raw.max_slots) || raw.max_slots < 1) return null;
    const tolerance = isFiniteNum(raw.tolerance) ? Math.max(0, raw.tolerance) : 0;
    const axes: SpatialForgeBeatConfig["axes"] = [];
    for (const entry of raw.axes) {
      if (!isPlainObject(entry)) return null;
      const id = cleanId(entry.id);
      const label = cleanText(entry.label, 80);
      if (!id || !label) return null;
      axes.push({ id, label });
    }
    const ingredients: SpatialForgeBeatConfig["ingredients"] = [];
    for (const entry of raw.ingredients) {
      if (!isPlainObject(entry)) return null;
      const id = cleanId(entry.id);
      const label = cleanText(entry.label, 80);
      const symbol = cleanText(entry.symbol, 8);
      const vector = cleanNumberRecord(entry.vector);
      const rule_id = cleanId(entry.rule_id);
      if (!id || !label || !symbol || !vector || !rule_id || !isFiniteNum(entry.max_qty) || entry.max_qty < 1) {
        return null;
      }
      ingredients.push({
        id,
        label,
        symbol,
        vector,
        max_qty: Math.round(entry.max_qty),
        rule_id,
        ...(typeof entry.is_trap === "boolean" ? { is_trap: entry.is_trap } : {}),
        trap_cause: cleanText(entry.trap_cause, 200) ?? null,
      });
    }
    return {
      axes,
      target_profile,
      tolerance,
      ingredients,
      max_slots: Math.round(raw.max_slots),
    };
  }

  // trajectory_lab
  if (!Array.isArray(raw.controls) || raw.controls.length !== 2) return null;
  const curve_mode = raw.curve_mode as TrajectoryCurveMode;
  if (
    curve_mode !== "parabola" &&
    curve_mode !== "wave" &&
    curve_mode !== "decay" &&
    curve_mode !== "orbit"
  ) {
    return null;
  }
  const parseZone = (z: unknown) => {
    if (!isPlainObject(z)) return null;
    const label = cleanText(z.label, 80);
    if (!label || !isFiniteNum(z.x) || !isFiniteNum(z.y) || !isFiniteNum(z.radius) || z.radius <= 0) return null;
    return {
      x: z.x,
      y: z.y,
      radius: z.radius,
      label,
      ...(cleanId(z.rule_id) ? { rule_id: cleanId(z.rule_id)! } : {}),
      ...(cleanText(z.cause, 200) ? { cause: cleanText(z.cause, 200)! } : {}),
    };
  };
  const controls: TrajectoryLabBeatConfig["controls"][number][] = [];
  for (const entry of raw.controls) {
    if (!isPlainObject(entry)) return null;
    const id = cleanId(entry.id);
    const label = cleanText(entry.label, 64);
    const unit = typeof entry.unit === "string" && entry.unit.length <= 16 ? entry.unit : "";
    if (
      !id ||
      !label ||
      !isFiniteNum(entry.min) ||
      !isFiniteNum(entry.max) ||
      entry.max <= entry.min ||
      !isFiniteNum(entry.step) ||
      entry.step <= 0 ||
      !isFiniteNum(entry.start)
    ) {
      return null;
    }
    controls.push({ id, label, unit, min: entry.min, max: entry.max, step: entry.step, start: entry.start });
  }
  const target_zone = parseZone(raw.target_zone);
  if (!target_zone || !Array.isArray(raw.hazards) || raw.hazards.length < 1 || raw.hazards.length > 4) return null;
  const hazards = raw.hazards.map(parseZone).filter((z): z is NonNullable<typeof z> => Boolean(z));
  if (hazards.length !== raw.hazards.length) return null;
  const rule_id = cleanId(raw.rule_id);
  if (!rule_id || !isFiniteNum(raw.max_launches) || raw.max_launches < 1) return null;
  return {
    controls: [controls[0]!, controls[1]!],
    curve_mode,
    target_zone,
    hazards,
    rule_id,
    max_launches: Math.round(raw.max_launches),
  };
}

function validatePlayableWorld(
  base: BaseMinigameSpec,
  obj: Record<string, unknown>,
): PlayableWorldPublicSpec | null {
  if (obj.schema_version !== 1) return null;
  const archetype = obj.archetype as WorldArchetype;
  if (!WORLD_ARCHETYPES.includes(archetype)) return null;
  const style_pack = obj.style_pack as StylePackId;
  if (!STYLE_PACK_IDS.includes(style_pack)) return null;

  const tagline = cleanText(obj.tagline, 180);
  const practitioner = cleanText(obj.practitioner, 80);
  const core_verb = cleanText(obj.core_verb, 64);
  if (!tagline || !practitioner || !core_verb) return null;
  if (!isFiniteNum(obj.difficulty_tier) || obj.difficulty_tier < 0 || obj.difficulty_tier > 3) return null;
  if (!isFiniteNum(obj.seed)) return null;
  const word_count = isFiniteNum(obj.word_count) ? Math.max(0, Math.round(obj.word_count)) : 0;

  if (!Array.isArray(obj.knowledge_rules) || obj.knowledge_rules.length < 1 || obj.knowledge_rules.length > 8) {
    return null;
  }
  const knowledge_rules: KnowledgeRuleSpec[] = [];
  for (const entry of obj.knowledge_rules) {
    if (!isPlainObject(entry)) return null;
    const id = cleanId(entry.id);
    const kind = entry.kind;
    const statement = cleanText(entry.statement, 180);
    const misconception = cleanText(entry.misconception, 200);
    const boundary = entry.boundary;
    const visible_consequence = cleanText(entry.visible_consequence, 200);
    if (
      !id ||
      (kind !== "skill" && kind !== "fact") ||
      !statement ||
      !misconception ||
      (boundary !== "exact" && boundary !== "simplified") ||
      !visible_consequence
    ) {
      return null;
    }
    knowledge_rules.push({
      id,
      kind,
      statement,
      misconception,
      boundary,
      visible_consequence,
      kp_id: cleanId(entry.kp_id) ?? null,
    });
  }

  if (!isPlainObject(obj.onboarding)) return null;
  const obGoal = cleanText(obj.onboarding.goal, 180);
  const obFirst = cleanText(obj.onboarding.first_action_id, 80);
  const obPrompt = cleanText(obj.onboarding.prompt, 180);
  const obConfirm = cleanText(obj.onboarding.confirm, 180);
  if (!obGoal || !obFirst || !obPrompt || !obConfirm) return null;
  const onboarding: OnboardingSpec = {
    goal: obGoal,
    first_action_id: obFirst,
    prompt: obPrompt,
    confirm: obConfirm,
  };

  if (!isPlainObject(obj.verification) || !isPlainObject(obj.verification.metrics)) return null;
  const v = obj.verification;
  const vm = v.metrics as Record<string, unknown>;
  const source = v.source;
  if (
    typeof v.passed !== "boolean" ||
    !isFiniteNum(v.score) ||
    (source !== "llm_verified" && source !== "llm_repaired" && source !== "synthesized_verified") ||
    !Array.isArray(v.checks) ||
    !isFiniteNum(vm.informed_win_rate) ||
    !isFiniteNum(vm.random_win_rate) ||
    !isFiniteNum(vm.idle_win_rate) ||
    !isFiniteNum(vm.mono_max_win_rate) ||
    !isFiniteNum(vm.min_misconception_gap) ||
    typeof vm.determinism_hash !== "string"
  ) {
    return null;
  }
  const checks: VerificationCheckItem[] = [];
  for (const item of v.checks) {
    if (!isPlainObject(item)) return null;
    const id = item.id as VerificationCheckItem["id"];
    const label = cleanText(item.label, 120);
    const detail = cleanText(item.detail, 240);
    if (!id || !label || !detail || typeof item.passed !== "boolean") return null;
    checks.push({ id, label, passed: item.passed, detail });
  }
  const verification: VerificationSummary = {
    passed: v.passed,
    score: Math.round(v.score),
    source,
    checks,
    metrics: {
      informed_win_rate: vm.informed_win_rate,
      random_win_rate: vm.random_win_rate,
      idle_win_rate: vm.idle_win_rate,
      mono_max_win_rate: vm.mono_max_win_rate,
      min_misconception_gap: vm.min_misconception_gap,
      determinism_hash: vm.determinism_hash,
    },
  };

  if (!Array.isArray(obj.beats) || obj.beats.length < 1 || obj.beats.length > 6) return null;
  const beats: LevelBeatSpec[] = [];
  for (let i = 0; i < obj.beats.length; i += 1) {
    const entry = obj.beats[i];
    if (!isPlainObject(entry)) return null;
    const kind = entry.kind as LevelBeatKind;
    if (kind !== "teach" && kind !== "practice" && kind !== "twist" && kind !== "test") return null;
    const title = cleanText(entry.title, 120);
    const goal_hint = cleanText(entry.goal_hint, 180);
    if (!title || !goal_hint || !isFiniteNum(entry.max_steps) || entry.max_steps < 1) return null;
    const rules = Array.isArray(entry.rules)
      ? entry.rules.map(cleanId).filter((r): r is string => Boolean(r))
      : [];
    const new_concepts = Array.isArray(entry.new_concepts)
      ? entry.new_concepts.map((c) => cleanText(c, 80)).filter((c): c is string => Boolean(c))
      : [];
    const config = validateBeatConfig(archetype, entry.config);
    if (!config) return null;
    beats.push({
      index: isFiniteNum(entry.index) ? Math.round(entry.index) : i,
      kind,
      title,
      goal_hint,
      rules,
      new_concepts,
      max_steps: Math.round(entry.max_steps),
      config,
    });
  }

  return {
    ...base,
    mechanic: "playable_world",
    schema_version: 1,
    tagline,
    practitioner,
    core_verb,
    archetype,
    style_pack,
    difficulty_tier: Math.round(obj.difficulty_tier),
    seed: Math.trunc(obj.seed) >>> 0,
    inspiration: cleanText(obj.inspiration, 200) ?? null,
    parent_game_id: cleanId(obj.parent_game_id) ?? null,
    knowledge_rules,
    beats,
    onboarding,
    verification,
    word_count,
  };
}

export function validateMinigameObject(parsed: unknown): MinigamePublicSpec | null {
  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) return null;
  const obj = parsed as Record<string, unknown>;
  const mechanic = obj.mechanic;
  const prompt = cleanText(obj.prompt, 320);
  if (typeof mechanic !== "string" || !prompt) return null;

  const title = cleanText(obj.title, 120) ?? prompt.slice(0, 48);
  const game_id = cleanId(obj.game_id) ?? undefined;
  const kp_id = cleanId(obj.kp_id) ?? undefined;
  const kp_name = cleanText(obj.kp_name, 120) ?? undefined;
  const base: BaseMinigameSpec = {
    ...(game_id ? { game_id } : {}),
    title,
    prompt,
    ...(kp_id ? { kp_id } : {}),
    ...(kp_name ? { kp_name } : {}),
  };

  if (mechanic === "concept_match") {
    const left_items = parseTextItems(obj.left_items, 2, 6);
    const right_items = parseTextItems(obj.right_items, 2, 8);
    if (!left_items || !right_items || right_items.length < left_items.length) return null;
    return { ...base, mechanic: "concept_match", left_items, right_items };
  }

  if (mechanic === "sequence_order") {
    const steps = parseTextItems(obj.steps, 3, 7);
    if (!steps) return null;
    return { ...base, mechanic: "sequence_order", steps };
  }

  if (mechanic === "bucket_sort") {
    if (!Array.isArray(obj.buckets) || obj.buckets.length < 2 || obj.buckets.length > 4) return null;
    const seenBuckets = new Set<string>();
    const buckets: BucketDef[] = [];
    for (const entry of obj.buckets) {
      if (!entry || typeof entry !== "object" || Array.isArray(entry)) return null;
      const b = entry as Record<string, unknown>;
      const id = cleanId(b.id);
      const label = cleanText(b.label, 96);
      if (!id || !label || seenBuckets.has(id)) return null;
      seenBuckets.add(id);
      buckets.push({ id, label });
    }
    const cards = parseTextItems(obj.cards, 3, 10);
    if (!cards) return null;
    return { ...base, mechanic: "bucket_sort", buckets, cards };
  }

  if (mechanic === "spot_error") {
    if (!Array.isArray(obj.lines) || obj.lines.length < 2 || obj.lines.length > 8) return null;
    const seenLines = new Set<string>();
    const lines: SpotErrorLine[] = [];
    for (let idx = 0; idx < obj.lines.length; idx += 1) {
      const entry = obj.lines[idx];
      if (!entry || typeof entry !== "object" || Array.isArray(entry)) return null;
      const l = entry as Record<string, unknown>;
      const id = cleanId(l.id);
      const text = cleanText(l.text, 280);
      const rawLineNo = typeof l.line_no === "number" && Number.isInteger(l.line_no) ? l.line_no : idx + 1;
      if (!id || !text || seenLines.has(id)) return null;
      seenLines.add(id);
      lines.push({ id, line_no: rawLineNo, text });
    }
    const fixes = parseChoiceOptions(obj.fixes, 2, 6);
    if (!fixes) return null;
    return { ...base, mechanic: "spot_error", lines, fixes };
  }

  if (mechanic === "speed_blitz") {
    if (!Array.isArray(obj.rounds) || obj.rounds.length < 1 || obj.rounds.length > 8) return null;
    const seenRounds = new Set<string>();
    const rounds: SpeedBlitzRound[] = [];
    for (const entry of obj.rounds) {
      if (!entry || typeof entry !== "object" || Array.isArray(entry)) return null;
      const r = entry as Record<string, unknown>;
      const id = cleanId(r.id);
      const item_id = cleanId(r.item_id) ?? id;
      const stem = cleanText(r.stem, 360);
      const options = parseChoiceOptions(r.options, 2, 6);
      if (!id || !item_id || !stem || !options || seenRounds.has(id)) return null;
      seenRounds.add(id);
      rounds.push({ id, item_id, stem, options });
    }
    const rawLimit = typeof obj.time_limit_sec === "number" ? Math.round(obj.time_limit_sec) : 45;
    const time_limit_sec = Math.max(15, Math.min(180, rawLimit));
    return { ...base, mechanic: "speed_blitz", time_limit_sec, rounds };
  }

  if (mechanic === "playable_world") {
    return validatePlayableWorld(base, obj);
  }

  return null;
}
