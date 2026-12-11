import {
  parseMinigameSpec,
  type MinigameClientSubmitPayload,
  type MinigameCoachingNudge,
  type MinigameGradeOutcome,
  type MinigameTelemetryPayload,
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

function lookupSolution(
  block: Block,
  payload: MinigameClientSubmitPayload,
  solutions?: Record<string, SampleMinigameSolution>,
): SampleMinigameSolution | undefined {
  if (!solutions) return undefined;
  return (
    solutions[block.id] ??
    (payload.game_id ? solutions[payload.game_id] : undefined)
  );
}

/**
 * Pure client-side zero-network deterministic grader for built-in `/sample-lesson`.
 * Preserves invariant I11 (zero WebSocket, zero POST/PUT/DELETE requests on sample route).
 */
export function gradeSampleMinigameLocally(
  block: Block,
  payload: MinigameClientSubmitPayload,
  solutions?: Record<string, SampleMinigameSolution>,
): MinigameGradeOutcome {
  const parsed = parseMinigameSpec(block.content);
  const sol = lookupSolution(block, payload, solutions);
  const explanation = sol?.explanation ?? sol?.praise_line ?? t.sample.minigamePassed;
  const retryHint = sol?.retry_hint ?? t.sample.minigameRetry;

  if (payload.hint_request) {
    let hintTarget: string | null = null;
    if (sol?.correct_pairs) {
      hintTarget = Object.keys(sol.correct_pairs)[0] ?? null;
    } else if (sol?.correct_buckets) {
      hintTarget = Object.keys(sol.correct_buckets)[0] ?? null;
    } else if (sol?.error_line_id) {
      hintTarget = sol.error_line_id;
    } else if (sol?.error_step_ids?.[0]) {
      hintTarget = sol.error_step_ids[0];
    }
    return {
      verdict: "hint",
      status: "active",
      hint_level: 1,
      hint_target_id: hintTarget,
      avatar_oneshot: "hint",
      explanation: retryHint,
    };
  }

  if (payload.dont_know) {
    const revealed: Record<string, unknown> = {};
    if (sol?.correct_pairs) revealed.pairs = sol.correct_pairs;
    if (sol?.correct_order) revealed.order = sol.correct_order;
    if (sol?.correct_buckets) revealed.assignments = sol.correct_buckets;
    if (sol?.error_line_id || sol?.error_step_ids?.[0]) {
      revealed.line_id = sol.error_line_id ?? sol.error_step_ids?.[0];
    }
    if (sol?.fix_key) revealed.fix_key = sol.fix_key;
    return {
      verdict: "dont_know",
      status: "completed",
      score: 0,
      max_score: 100,
      streak: 0,
      avatar_oneshot: "comfort",
      revealed_solution: Object.keys(revealed).length > 0 ? revealed : null,
      explanation,
    };
  }

  if (payload.mechanic === "playable_world") {
    const telemetry = (payload.submission.telemetry ?? {}) as {
      completed?: boolean;
      violated_rules?: Record<string, number>;
      followed_rules?: Record<string, number>;
    };
    const completed = Boolean(telemetry.completed);
    const followedCount = Object.values(telemetry.followed_rules ?? {}).reduce(
      (sum, count) => sum + (typeof count === "number" ? count : 0),
      0,
    );
    const violatedCount = Object.values(telemetry.violated_rules ?? {}).reduce(
      (sum, count) => sum + (typeof count === "number" ? count : 0),
      0,
    );
    if (completed) {
      const score = Math.max(70, Math.min(100, 100 - violatedCount * 8));
      return {
        verdict: "correct",
        status: "completed",
        score,
        max_score: 100,
        streak: Math.max(1, followedCount),
        combo_max: Math.max(3, followedCount),
        avatar_oneshot: "celebrate",
        explanation: sol?.praise_line ?? explanation,
      };
    }
    return {
      verdict: followedCount > 0 ? "partial" : "incorrect",
      status: "active",
      score: Math.min(60, followedCount * 20),
      max_score: 100,
      streak: 0,
      avatar_oneshot: "encourage",
      explanation: retryHint,
    };
  }

  if (payload.mechanic === "concept_match" && sol?.correct_pairs) {
    const submitted = (payload.submission.pairs ?? {}) as Record<string, string>;
    const keys = Object.keys(sol.correct_pairs);
    const partOutcomes: Record<string, "correct" | "incorrect"> = {};
    let hits = 0;
    for (const leftId of keys) {
      const ok = submitted[leftId] === sol.correct_pairs[leftId];
      partOutcomes[leftId] = ok ? "correct" : "incorrect";
      if (ok) hits += 1;
    }
    const allCorrect = keys.length > 0 && hits === keys.length;
    return {
      verdict: allCorrect ? "correct" : hits > 0 ? "partial" : "incorrect",
      status: allCorrect ? "completed" : "active",
      hits,
      total: keys.length,
      part_outcomes: partOutcomes,
      score: keys.length > 0 ? Math.round((hits / keys.length) * 100) : 0,
      max_score: 100,
      streak: hits,
      combo_max: hits,
      avatar_oneshot: allCorrect ? "praise" : "encourage",
      explanation: allCorrect ? (sol.praise_line ?? explanation) : retryHint,
    };
  }

  if (payload.mechanic === "sequence_order" && sol?.correct_order) {
    const submitted = Array.isArray(payload.submission.order)
      ? payload.submission.order.map(String)
      : [];
    const expected = sol.correct_order;
    const partOutcomes: Record<string, "correct" | "incorrect"> = {};
    let hits = 0;
    expected.forEach((stepId, idx) => {
      const ok = submitted[idx] === stepId;
      partOutcomes[stepId] = ok ? "correct" : "incorrect";
      if (ok) hits += 1;
    });
    const allCorrect = expected.length > 0 && hits === expected.length;
    return {
      verdict: allCorrect ? "correct" : hits > 0 ? "partial" : "incorrect",
      status: allCorrect ? "completed" : "active",
      hits,
      total: expected.length,
      part_outcomes: partOutcomes,
      score: expected.length > 0 ? Math.round((hits / expected.length) * 100) : 0,
      max_score: 100,
      streak: hits,
      combo_max: hits,
      avatar_oneshot: allCorrect ? "praise" : "encourage",
      explanation: allCorrect ? (sol.praise_line ?? explanation) : retryHint,
    };
  }

  if (payload.mechanic === "bucket_sort" && sol?.correct_buckets) {
    const submitted = (payload.submission.assignments ?? {}) as Record<string, string>;
    const keys = Object.keys(sol.correct_buckets);
    const partOutcomes: Record<string, "correct" | "incorrect"> = {};
    let hits = 0;
    for (const cardId of keys) {
      const ok = submitted[cardId] === sol.correct_buckets[cardId];
      partOutcomes[cardId] = ok ? "correct" : "incorrect";
      if (ok) hits += 1;
    }
    const allCorrect = keys.length > 0 && hits === keys.length;
    return {
      verdict: allCorrect ? "correct" : hits > 0 ? "partial" : "incorrect",
      status: allCorrect ? "completed" : "active",
      hits,
      total: keys.length,
      part_outcomes: partOutcomes,
      score: keys.length > 0 ? Math.round((hits / keys.length) * 100) : 0,
      max_score: 100,
      streak: hits,
      combo_max: hits,
      avatar_oneshot: allCorrect ? "praise" : "encourage",
      explanation: allCorrect ? (sol.praise_line ?? explanation) : retryHint,
    };
  }

  if (payload.mechanic === "spot_error") {
    const expectedLine = sol?.error_line_id ?? sol?.error_step_ids?.[0];
    const expectedFix = sol?.fix_key;
    const chosenLine = String(payload.submission.line_id ?? "");
    const chosenFix = String(payload.submission.fix_key ?? "");
    const lineOk = Boolean(expectedLine && chosenLine === expectedLine);
    const fixOk = expectedFix ? chosenFix === expectedFix : true;
    const allCorrect = lineOk && fixOk;
    return {
      verdict: allCorrect ? "correct" : lineOk || fixOk ? "partial" : "incorrect",
      status: allCorrect ? "completed" : "active",
      hits: (lineOk ? 1 : 0) + (expectedFix ? (fixOk ? 1 : 0) : 0),
      total: expectedFix ? 2 : 1,
      score: allCorrect ? 100 : lineOk ? 50 : 0,
      max_score: 100,
      streak: allCorrect ? 2 : 0,
      combo_max: allCorrect ? 2 : 0,
      avatar_oneshot: allCorrect ? "praise" : "encourage",
      explanation: allCorrect ? (sol?.praise_line ?? explanation) : retryHint,
    };
  }

  if (payload.mechanic === "speed_blitz" && parsed?.mechanic === "speed_blitz") {
    const idx = payload.round_index ?? 0;
    const round = parsed.rounds[idx];
    const expected = round ? sol?.correct_answers?.[round.id] : undefined;
    const chosen = String(payload.submission.answer ?? "");
    const ok = Boolean(expected && chosen === expected);
    const isLast = idx >= parsed.rounds.length - 1;
    return {
      verdict: ok ? "correct" : "incorrect",
      status: isLast && payload.finalize ? "completed" : "active",
      hits: ok ? 1 : 0,
      total: parsed.rounds.length,
      current_round: idx + 1,
      total_rounds: parsed.rounds.length,
      score: ok ? 100 : 0,
      max_score: 100,
      streak: ok ? 1 : 0,
      avatar_oneshot: ok ? "praise" : "encourage",
      explanation: ok ? (sol?.praise_line ?? explanation) : retryHint,
    };
  }

  return {
    verdict: "correct",
    status: "completed",
    score: 100,
    max_score: 100,
    streak: 1,
    avatar_oneshot: "praise",
    explanation,
  };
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
