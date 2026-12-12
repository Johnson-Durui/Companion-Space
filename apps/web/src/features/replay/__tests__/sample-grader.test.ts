import { describe, expect, it } from "vitest";
import { playable_world as sampleWorld } from "../../../../../../content/sample-course/flagship-showcase/minigames.json";
import type { Block } from "../../classroom/board";
import { resolveReplayChoreography } from "../replay-choreography";
import { buildSampleSlideDeckDetail, gradeSampleMinigameLocally } from "../sample-grader";

describe("sample-grader & slide_step choreography", () => {
  it("converts sample slide_deck into SlideDeckDetail with image_url preserved", () => {
    const detail = buildSampleSlideDeckDetail({
      deck_id: "flagship-deck",
      title: "平衡与反馈",
      slide_count: 2,
      slides: [
        {
          slide_no: 1,
          title: "动态平衡",
          bullets: ["输入等于输出", { text: "扰动后自动回稳", level: 1 }],
          image_url: "/api/v2/sample-lesson/slides/1",
          key_takeaway: "平衡是动态过程",
        },
        {
          slide_no: 2,
          title: "负反馈回路",
          bullets: ["检测偏差", "反向修正"],
        },
      ],
    });

    expect(detail.slide_count).toBe(2);
    expect(detail.slides[0]?.image_url).toBe("/api/v2/sample-lesson/slides/1");
    expect(detail.slides[0]?.slide_block_spec.has_image).toBe(true);
    expect(detail.slides[0]?.slide_block_spec.bullets).toEqual([
      { text: "输入等于输出", level: 0 },
      { text: "扰动后自动回稳", level: 1 },
    ]);
  });

  it("grades complete matching answers and withholds results for missing or incompatible solutions", () => {
    const matchBlock: Block = {
      id: "mg_match_1",
      type: "minigame",
      content: JSON.stringify({
        mechanic: "concept_match",
        title: "概念配对",
        prompt: "匹配要点",
        left_items: [{ id: "l1", text: "负反馈" }, { id: "l2", text: "正反馈" }],
        right_items: [{ id: "r1", text: "抑制偏差" }, { id: "r2", text: "放大偏差" }],
      }),
    };
    const solutions = {
      mg_match_1: {
        kind: "concept_match",
        correct_pairs: { l1: "r1", l2: "r2" },
        praise_line: "全部配对准确！",
      },
    };

    const ok = gradeSampleMinigameLocally(
      matchBlock,
      { mechanic: "concept_match", submission: { pairs: { l1: "r1", l2: "r2" } } },
      solutions,
    );
    expect(ok).toMatchObject({ verdict: "correct", score: 100, avatar_oneshot: "praise" });

    const partial = gradeSampleMinigameLocally(
      matchBlock,
      { mechanic: "concept_match", submission: { pairs: { l1: "r1", l2: "r1" } } },
      solutions,
    );
    expect(partial).toMatchObject({ verdict: "partial", hits: 1 });

    expect(gradeSampleMinigameLocally(
      matchBlock,
      { mechanic: "concept_match", submission: {} },
    )).toBeUndefined();
    expect(gradeSampleMinigameLocally(
      matchBlock,
      { mechanic: "concept_match", submission: { pairs: { l1: "r1", l2: "r2" } } },
      { mg_match_1: { correct_pairs: { l1: "r1" } } },
    )).toBeUndefined();
    expect(gradeSampleMinigameLocally(
      matchBlock,
      { mechanic: "bucket_sort", submission: {} },
      solutions,
    )).toBeUndefined();
    expect(gradeSampleMinigameLocally(
      matchBlock,
      { mechanic: "concept_match", submission: {}, dont_know: true },
      solutions,
    )).toMatchObject({
      verdict: "dont_know",
      score: 0,
      revealed_solution: { pairs: { l1: "r1", l2: "r2" } },
      explanation: null,
    });
  });

  it("grades the sample world from real actions even if telemetry claims a different result", () => {
    const worldBlock: Block = { id: "sample-world", type: "minigame", content: JSON.stringify(sampleWorld) };
    const actions = [
      { beat: 0, action_id: "lv_trim" },
      { beat: 0, action_id: "lv_trim" },
      { beat: 1, action_id: "lv_vent" },
      { beat: 1, action_id: "lv_hold" },
      { beat: 1, action_id: "lv_hold" },
      { beat: 2, action_id: "lv_core" },
      { beat: 2, action_id: "lv_couple" },
      { beat: 2, action_id: "lv_core" },
      { beat: 2, action_id: "lv_couple" },
    ];

    expect(gradeSampleMinigameLocally(worldBlock, {
      mechanic: "playable_world",
      submission: { seed: sampleWorld.seed, actions, telemetry: { completed: false } },
    })).toMatchObject({ verdict: "correct", status: "completed" });
    expect(gradeSampleMinigameLocally(worldBlock, {
      mechanic: "playable_world",
      submission: { seed: sampleWorld.seed, actions: [], telemetry: { completed: true } },
    })).toMatchObject({ verdict: "incorrect", status: "active" });
    expect(gradeSampleMinigameLocally(worldBlock, {
      mechanic: "playable_world",
      submission: { seed: sampleWorld.seed + 1, actions },
    })).toBeUndefined();
  });

  it("accepts the selection fields emitted by the ordering and error repair boards", () => {
    const steps = ["a", "b", "c"].map((id) => ({ id, text: id }));
    const options = [{ key: "a", text: "A" }, { key: "b", text: "B" }];
    const orderBlock: Block = {
      id: "game", type: "minigame", content: JSON.stringify({ mechanic: "sequence_order", prompt: "Order", steps }),
    };
    expect(gradeSampleMinigameLocally(orderBlock, {
      mechanic: "sequence_order", submission: { ordered_ids: ["b", "c", "a"] },
    }, { game: { correct_order: ["b", "c", "a"] } })).toMatchObject({ verdict: "correct" });
    for (const ordered_ids of [["b", "c"], ["b", "c", "a", "a"]]) {
      expect(gradeSampleMinigameLocally(orderBlock, {
        mechanic: "sequence_order", submission: { ordered_ids },
      }, { game: { correct_order: ["b", "c", "a"] } })).toBeUndefined();
    }
    expect(gradeSampleMinigameLocally({
      id: "game", type: "minigame", content: JSON.stringify({ mechanic: "spot_error", prompt: "Fix", lines: steps, fixes: options }),
    }, {
      mechanic: "spot_error", submission: { error_line_id: "b", fix_key: "a" },
    }, { game: { error_line_id: "b", fix_key: "a" } })).toMatchObject({ verdict: "correct" });
  });

  it("starts the next timed question after a selection and ends on the last round", () => {
    const options = [{ key: "a", text: "A" }, { key: "b", text: "B" }];
    const rounds = ["q1", "q2"].map((id) => ({ id, stem: id, options }));
    const block: Block = {
      id: "blitz", type: "minigame", content: JSON.stringify({ mechanic: "speed_blitz", prompt: "Quiz", rounds }),
    };
    const solutions = { blitz: { correct_answers: { q1: "b", q2: "a" } } };
    const first = gradeSampleMinigameLocally(block, {
      mechanic: "speed_blitz", submission: { choice: "a" }, round_index: 0,
    }, solutions);
    expect(first).toMatchObject({ verdict: "incorrect", status: "active", current_round: 1 });
    expect(gradeSampleMinigameLocally(block, {
      mechanic: "speed_blitz", submission: { choice: "a" }, round_index: 1,
    }, solutions, first)).toMatchObject({
      verdict: "partial",
      status: "completed",
      score: 50,
      part_outcomes: { q1: "incorrect", q2: "correct" },
    });
  });

  it("points tutor toward board on slide_step replay events", () => {
    const res = resolveReplayChoreography({
      events: [{ lesson_id: "sample", seq: 3, gen: 1, t_ms: 1200, type: "slide_step", data: { slide_no: 2, bullet: 1 } }],
      position: 1,
      playing: true,
      speaking: true,
      hasTray: false,
      fallbackEmotion: "warm",
      boardGuiding: false,
    });
    expect(res.oneShot).toBe("board_point");
    expect(res.cue?.pose).toBe("board_guiding");
    expect(res.situation).toBe("speaking_board");
  });
});
