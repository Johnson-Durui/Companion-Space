export type MinigameMechanic =
  | "concept_match"
  | "sequence_order"
  | "bucket_sort"
  | "spot_error"
  | "speed_blitz";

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
  | SpeedBlitzSpec;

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
  if (!source || source.length > 24_000) return null;
  try {
    const parsed: unknown = JSON.parse(source);
    return validateMinigameObject(parsed);
  } catch {
    return null;
  }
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

  return null;
}
