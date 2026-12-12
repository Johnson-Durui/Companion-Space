import {
  createPlayableWorldKernel,
  parseMinigameSpec,
  type MinigameClientSubmitPayload,
  type MinigameCoachingNudge,
  type MinigameGradeOutcome,
  type MinigamePublicSpec,
  type MinigameTelemetryPayload,
  type PlayableWorldPublicSpec,
  type SlideBlockSpec,
} from "@companion-space/board";
import type { SlideDeckDetail, SlidePageView } from "../decks/api";
import type { Block } from "../classroom/board";
import t from "../../locales/zh-CN.json";
import type { SampleMinigameSolution, SampleSlideDeck } from "./sample-api";

export function buildSampleSlideDeckDetail(deck: SampleSlideDeck): SlideDeckDetail {
  const totalSlides = deck.slide_count || deck.slides.length;
  const slides: SlidePageView[] = deck.slides.map((entry) => {
    const normalizedBullets = (entry.bullets ?? []).map((item) =>
      typeof item === "string"
        ? { text: item, level: 0 }
        : { text: item.text, level: item.level ?? 0 },
    );
    const takeaways = [
      ...(entry.key_takeaways ?? []),
      ...(entry.key_takeaway ? [entry.key_takeaway] : []),
    ];
    const misconceptions = entry.misconceptions ?? [];
    const spotlight = entry.spotlight_boxes?.[0];

    const fallbackSpec: SlideBlockSpec = {
      deck_id: deck.deck_id,
      deck_title: deck.title,
      slide_no: entry.slide_no,
      total_slides: totalSlides,
      title: entry.title,
      subtitle: entry.subtitle,
      layout_kind: entry.layout_kind ?? (entry.image_url ? "two_column" : "bullets"),
      bullets: normalizedBullets,
      tables: entry.tables ?? [],
      takeaways,
      misconceptions,
      ...(entry.image_url ? { image_url: entry.image_url, has_image: true } : {}),
      ...(spotlight ? { spotlight_bbox: spotlight } : {}),
    };

    const slideBlockSpec: SlideBlockSpec = entry.slide_block_spec
      ? {
          ...entry.slide_block_spec,
          ...(entry.image_url && !entry.slide_block_spec.image_url
            ? { image_url: entry.image_url, has_image: true }
            : {}),
        }
      : fallbackSpec;

    return {
      slide_no: entry.slide_no,
      title: entry.title,
      layout_kind: slideBlockSpec.layout_kind ?? "bullets",
      slide_spec: {},
      slide_block_spec: slideBlockSpec,
      speaker_notes: entry.speaker_note ?? "",
      ai_script: {
        teaching_goal: entry.subtitle,
        narration_points: entry.speaker_note ? [entry.speaker_note] : undefined,
        key_takeaways: takeaways.length > 0 ? takeaways : undefined,
        misconception_callouts: misconceptions.length > 0 ? misconceptions : undefined,
      },
      kp_ids: [],
      check_item_ids: [],
      source_ref: {},
      image_url: entry.image_url ?? slideBlockSpec.image_url ?? null,
    };
  });

  return {
    id: deck.deck_id,
    course_id: "sample-lesson",
    origin: "generated",
    title: deck.title,
    status: "ready",
    slide_count: totalSlides,
    kp_ids: [],
    summary: {},
    created_at: "",
    updated_at: "",
    slides,
  };
}

function mapsEveryItem(
  expected: Record<string, string> | undefined,
  items: readonly { id: string }[],
  targets: readonly { id: string }[],
): boolean {
  return Boolean(expected && Object.keys(expected).length === items.length &&
    items.every(({ id }) => Object.hasOwn(expected, id) && targets.some((target) => target.id === expected[id])));
}

function solutionMatches(spec: MinigamePublicSpec, solution: SampleMinigameSolution): boolean {
  const mechanic = solution.mechanic ?? solution.kind;
  if (mechanic && mechanic !== spec.mechanic) return false;
  switch (spec.mechanic) {
    case "concept_match":
      return mapsEveryItem(solution.correct_pairs, spec.left_items, spec.right_items) &&
        new Set(Object.values(solution.correct_pairs ?? {})).size === spec.left_items.length;
    case "sequence_order": {
      const order = solution.correct_order;
      return Array.isArray(order) && order.length === spec.steps.length &&
        spec.steps.every(({ id }) => order.includes(id));
    }
    case "bucket_sort":
      return mapsEveryItem(solution.correct_buckets, spec.cards, spec.buckets);
    case "spot_error":
      return spec.lines.some(({ id }) => id === (solution.error_line_id ?? solution.error_step_ids?.[0])) &&
        spec.fixes.some(({ key }) => key === solution.fix_key);
    case "speed_blitz":
      return spec.rounds.every(({ id, options }) => options.some(({ key }) => key === solution.correct_answers?.[id]));
    case "playable_world":
      return true;
  }
}

function gradeParts(
  parts: readonly (readonly [id: string, correct: boolean])[],
  explanation: string,
  retryHint: string,
): MinigameGradeOutcome {
  const hits = parts.filter(([, correct]) => correct).length;
  const complete = hits === parts.length;
  return {
    verdict: complete ? "correct" : hits > 0 ? "partial" : "incorrect",
    status: complete ? "completed" : "active",
    hits,
    total: parts.length,
    part_outcomes: Object.fromEntries(parts.map(([id, correct]) => [id, correct ? "correct" : "incorrect"])),
    score: Math.round(100 * hits / parts.length),
    max_score: 100,
    streak: hits,
    combo_max: hits,
    avatar_oneshot: complete ? "praise" : "encourage",
    explanation: complete ? explanation : retryHint,
  };
}

function gradeSampleWorld(
  world: PlayableWorldPublicSpec,
  submission: MinigameClientSubmitPayload["submission"],
  explanation: string,
  retryHint: string,
): MinigameGradeOutcome | undefined {
  const { actions, seed } = submission;
  if (seed !== world.seed || !Array.isArray(actions) || actions.length > 1000) return undefined;

  const kernel = createPlayableWorldKernel(world);
  let beatsCompleted = 0;
  for (const action of actions) {
    if (kernel.status() !== "playing" || !action || typeof action !== "object" ||
        typeof action.action_id !== "string" || action.beat !== beatsCompleted) {
      return undefined;
    }
    const result = kernel.step(action.action_id);
    if (!result.applied) return undefined;
    if (result.beat_won) beatsCompleted += 1;
  }
  if (kernel.status() === "won") {
    const violations = Object.values(kernel.state().violated_rules).reduce((sum, count) => sum + count, 0);
    return {
      verdict: "correct",
      status: "completed",
      score: Math.max(70, 100 - violations * 8),
      max_score: 100,
      streak: beatsCompleted,
      avatar_oneshot: "celebrate",
      explanation,
    };
  }
  return {
    verdict: beatsCompleted > 0 ? "partial" : "incorrect",
    status: "active",
    score: Math.round(100 * beatsCompleted / world.beats.length),
    max_score: 100,
    streak: 0,
    avatar_oneshot: "encourage",
    explanation: retryHint,
  };
}

/**
 * Grades the built-in sample without network access or learning-data writes.
 * An unavailable or inconsistent exercise has no outcome.
 */
export function gradeSampleMinigameLocally(
  block: Block,
  payload: MinigameClientSubmitPayload,
  solutions?: Record<string, SampleMinigameSolution>,
  previous?: MinigameGradeOutcome,
): MinigameGradeOutcome | undefined {
  const spec = parseMinigameSpec(block.content);
  if (!spec || spec.mechanic !== payload.mechanic || (payload.game_id && payload.game_id !== spec.game_id)) {
    return undefined;
  }
  const sol = solutions?.[block.id] ?? (spec.game_id ? solutions?.[spec.game_id] : undefined);
  if (spec.mechanic !== "playable_world" && (!sol || !solutionMatches(spec, sol))) return undefined;

  const explanation = sol?.praise_line ?? sol?.explanation ?? t.sample.minigamePassed;
  const retryHint = sol?.retry_hint ?? t.sample.minigameRetry;
  const errorLine = sol?.error_line_id ?? sol?.error_step_ids?.[0];

  if (payload.hint_request) {
    return {
      verdict: "hint",
      status: "active",
      hint_level: 1,
      hint_target_id: Object.keys(sol?.correct_pairs ?? sol?.correct_buckets ?? {})[0] ?? errorLine ?? null,
      avatar_oneshot: "hint",
      explanation: retryHint,
    };
  }

  if (payload.dont_know) {
    const revealed: Record<string, unknown> = {};
    if (sol?.correct_pairs) revealed.pairs = sol.correct_pairs;
    if (sol?.correct_order) revealed.ordered_ids = sol.correct_order;
    if (sol?.correct_buckets) revealed.assignments = sol.correct_buckets;
    if (errorLine) revealed.error_line_id = errorLine;
    if (sol?.fix_key) revealed.fix_key = sol.fix_key;
    if (sol?.correct_answers) revealed.answers = sol.correct_answers;
    return {
      verdict: "dont_know",
      status: "completed",
      score: spec.mechanic === "speed_blitz" ? previous?.score ?? 0 : 0,
      max_score: 100,
      streak: 0,
      avatar_oneshot: "comfort",
      revealed_solution: Object.keys(revealed).length > 0 ? revealed : null,
      explanation: sol?.explanation ?? null,
    };
  }

  const submission = payload.submission;
  switch (spec.mechanic) {
    case "playable_world":
      return gradeSampleWorld(spec, submission, explanation, retryHint);
    case "concept_match": {
      const submitted = submission.pairs as Record<string, unknown> | undefined;
      return gradeParts(spec.left_items.map(({ id }) => [id, submitted?.[id] === sol?.correct_pairs?.[id]]), explanation, retryHint);
    }
    case "sequence_order": {
      const order = submission.ordered_ids;
      if (!Array.isArray(order) || order.length !== spec.steps.length) return undefined;
      return gradeParts(
        (sol?.correct_order ?? []).map((id, index) => [id, order[index] === id]),
        explanation,
        retryHint,
      );
    }
    case "bucket_sort": {
      const submitted = submission.assignments as Record<string, unknown> | undefined;
      return gradeParts(spec.cards.map(({ id }) => [id, submitted?.[id] === sol?.correct_buckets?.[id]]), explanation, retryHint);
    }
    case "spot_error":
      return gradeParts([
        ["error_line_id", submission.error_line_id === errorLine],
        ["fix_key", submission.fix_key === sol?.fix_key],
      ], explanation, retryHint);
    case "speed_blitz": {
      const index = payload.round_index ?? 0;
      const round = spec.rounds[index];
      if (!round || !round.options.some(({ key }) => key === submission.choice)) return undefined;
      const correct = submission.choice === sol?.correct_answers?.[round.id];
      const partOutcomes: NonNullable<MinigameGradeOutcome["part_outcomes"]> = {
        ...(index > 0 ? previous?.part_outcomes : undefined),
        [round.id]: correct ? "correct" : "incorrect",
      };
      const hits = Object.values(partOutcomes).filter((verdict) => verdict === "correct").length;
      const completed = index === spec.rounds.length - 1;
      const verdict = completed
        ? hits === spec.rounds.length ? "correct" : hits > 0 ? "partial" : "incorrect"
        : correct ? "correct" : "incorrect";
      return {
        verdict,
        status: completed ? "completed" : "active",
        hits,
        total: spec.rounds.length,
        part_outcomes: partOutcomes,
        current_round: index + 1,
        total_rounds: spec.rounds.length,
        score: Math.round(100 * hits / spec.rounds.length),
        max_score: 100,
        streak: correct ? (index > 0 ? previous?.streak ?? 0 : 0) + 1 : 0,
        avatar_oneshot: correct ? "praise" : "encourage",
        explanation: completed && verdict === "correct" ? explanation : correct ? t.sample.minigamePassed : retryHint,
      };
    }
  }
}

export function deriveSampleWorldCoaching(
  block: Block,
  payload: MinigameTelemetryPayload,
): MinigameCoachingNudge | null {
  const parsed = parseMinigameSpec(block.content);
  if (!parsed || parsed.mechanic !== "playable_world") return null;
  const violatedTag = payload.action_tags.find((tag) => tag.endsWith(":violate"));
  const ruleId =
    payload.cause_rule_id ??
    (violatedTag ? violatedTag.slice(0, violatedTag.lastIndexOf(":")) : null);
  if (!ruleId) return null;
  const rule = parsed.knowledge_rules.find((r) => r.id === ruleId);
  if (!rule) return null;
  return {
    rule_id: rule.id,
    statement: rule.statement,
    misconception: rule.misconception,
    visible_consequence: rule.visible_consequence,
  };
}
