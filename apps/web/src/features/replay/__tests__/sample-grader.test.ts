import { describe, expect, it } from "vitest";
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

  it("grades concept_match and playable_world deterministically without network calls", () => {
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
    expect(ok.verdict).toBe("correct");
    expect(ok.score).toBe(100);
    expect(ok.avatar_oneshot).toBe("praise");

    const partial = gradeSampleMinigameLocally(
      matchBlock,
      { mechanic: "concept_match", submission: { pairs: { l1: "r1", l2: "r1" } } },
      solutions,
    );
    expect(partial.verdict).toBe("partial");
    expect(partial.hits).toBe(1);

    const worldBlock: Block = { id: "pw_1", type: "minigame", content: "{}" };
    const cleared = gradeSampleMinigameLocally(worldBlock, {
      mechanic: "playable_world",
      submission: { telemetry: { completed: true, followed_rules: { K1: 2 }, violated_rules: {} } },
    });
    expect(cleared.verdict).toBe("correct");
    expect(cleared.avatar_oneshot).toBe("celebrate");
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
