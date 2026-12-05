// @vitest-environment happy-dom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  BoardBlock as SharedBoardBlock,
  MinigameBlock,
  parseMinigameSpec,
  type Block,
  type MinigameClientSubmitPayload,
  type MinigameGradeOutcome,
} from "@companion-space/board";
import { SoundCuePlayer } from "../src/audio/sound-cues";
import { estimateDeckItemHeight } from "../src/features/classroom/board";
import { BoardPanel } from "../src/features/classroom/board-panel";
import { SlideDeckStage } from "../src/features/classroom/slide-deck-stage";
import type { SlideDeckDetail } from "../src/features/decks/api";
import { MinigameLauncher } from "../src/features/minigames";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let root: Root | null = null;
let container: HTMLDivElement | null = null;

function mount(node: React.ReactNode): HTMLDivElement {
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
  act(() => {
    root!.render(node);
  });
  return container;
}

afterEach(() => {
  if (root) {
    act(() => root!.unmount());
    root = null;
  }
  container?.remove();
  container = null;
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("packages/board MinigameBlock & validation", () => {
  it("validates bounded specs and safely falls back on malformed JSON without script injection", () => {
    expect(parseMinigameSpec("not-json")).toBeNull();
    expect(parseMinigameSpec(JSON.stringify({ mechanic: "unknown", prompt: "x" }))).toBeNull();

    const badMarkup = renderToStaticMarkup(
      <MinigameBlock source="<script>alert(1)</script>" errorLabel="互动组件未能加载" />,
    );
    expect(badMarkup).toContain("互动组件未能加载");
    expect(badMarkup).not.toContain("<script>");
  });

  it("supports tap-to-pair and keyboard pairing in concept_match plus hint & score display", async () => {
    const submissions: MinigameClientSubmitPayload[] = [];
    const spec = {
      game_id: "mg_match_1",
      mechanic: "concept_match" as const,
      title: "细胞器功能配对",
      prompt: "将细胞结构与对应生理功能配成一对，例如 $ATP$ 合成。",
      left_items: [
        { id: "L1", text: "线粒体" },
        { id: "L2", text: "核糖体" },
      ],
      right_items: [
        { id: "R2", text: "多肽链合成" },
        { id: "R1", text: "有氧呼吸产能" },
      ],
    };

    const onSubmit = vi.fn(async (payload: MinigameClientSubmitPayload): Promise<MinigameGradeOutcome> => {
      submissions.push(payload);
      if (payload.hint_request) {
        return { verdict: "hint", hint_target_id: "L1", avatar_oneshot: "hint" };
      }
      return {
        verdict: "correct",
        status: "completed",
        score: 100,
        streak: 3,
        combo_max: 3,
        xp_awarded: 5,
        part_outcomes: { L1: "correct", L2: "correct" },
        explanation: "线粒体负责有氧呼吸产能，核糖体负责翻译合成多肽链。",
      };
    });

    const host = mount(<MinigameBlock spec={spec} onSubmit={onSubmit} />);

    // Request hint first
    const hintBtn = host.querySelector<HTMLButtonElement>('[data-testid="minigame-hint-btn"]')!;
    await act(async () => {
      hintBtn.click();
    });
    expect(host.querySelector('[data-testid="match-left-L1"]')?.getAttribute("data-hinted")).toBe("true");

    // Pair L1 -> R1 by click, and L2 -> R2 by keyboard ("2" then "A")
    await act(async () => {
      host.querySelector<HTMLButtonElement>('[data-testid="match-left-L1"]')!.click();
    });
    await act(async () => {
      host.querySelector<HTMLButtonElement>('[data-testid="match-right-R1"]')!.click();
    });

    const blockEl = host.querySelector<HTMLElement>('[data-testid="minigame-block-concept_match"]')!;
    await act(async () => {
      blockEl.dispatchEvent(new KeyboardEvent("keydown", { key: "2", bubbles: true }));
    });
    await act(async () => {
      blockEl.dispatchEvent(new KeyboardEvent("keydown", { key: "A", bubbles: true }));
    });

    const submitBtn = host.querySelector<HTMLButtonElement>('[data-testid="minigame-submit-btn"]')!;
    expect(submitBtn.disabled).toBe(false);
    await act(async () => {
      submitBtn.click();
    });

    expect(submissions.at(-1)?.submission).toEqual({
      pairs: { L1: "R1", L2: "R2" },
    });
    expect(host.querySelector('[data-testid="minigame-score-pill"]')?.textContent).toContain("100");
    expect(host.querySelector('[data-testid="minigame-streak-pill"]')?.textContent).toContain("×3");
    expect(host.querySelector('[data-testid="minigame-feedback-banner"]')?.getAttribute("data-verdict")).toBe("correct");
  });

  it("supports step ordering & reordering in sequence_order and read-only replay mode", async () => {
    const spec = {
      game_id: "mg_seq_1",
      mechanic: "sequence_order" as const,
      title: "实验操作排序",
      prompt: "按正确先后顺序排列显微镜观察步骤。",
      steps: [
        { id: "S2", text: "低倍镜对光调焦" },
        { id: "S1", text: "放置玻片标本并压片" },
        { id: "S3", text: "转换高倍镜细准焦观察" },
      ],
    };

    let submitted: MinigameClientSubmitPayload | null = null;
    const host = mount(
      <MinigameBlock
        spec={spec}
        onSubmit={(payload) => {
          submitted = payload;
          return { verdict: "correct", status: "completed", score: 100 };
        }}
      />,
    );

    // Click S2, S1, S3 then move S1 up before S2
    await act(async () => {
      host.querySelector<HTMLButtonElement>('[data-testid="seq-pool-S2"]')!.click();
    });
    await act(async () => {
      host.querySelector<HTMLButtonElement>('[data-testid="seq-pool-S1"]')!.click();
    });
    await act(async () => {
      host.querySelector<HTMLButtonElement>('[data-testid="seq-pool-S3"]')!.click();
    });
    await act(async () => {
      host.querySelector<HTMLButtonElement>('[data-testid="seq-up-S1"]')!.click();
    });
    await act(async () => {
      host.querySelector<HTMLButtonElement>('[data-testid="minigame-submit-btn"]')!.click();
    });

    expect(submitted).toMatchObject({
      mechanic: "sequence_order",
      submission: { ordered_ids: ["S1", "S2", "S3"] },
    });

    // Read-only replay mode omits submit controls and renders replay badge
    const replayHtml = renderToStaticMarkup(<MinigameBlock spec={spec} readOnly />);
    expect(replayHtml).toContain("课堂回放预览");
    expect(replayHtml).not.toContain("minigame-submit-btn");
  });

  it("supports bucket_sort, spot_error, and multi-round speed_blitz", async () => {
    // bucket_sort
    const bucketSpec = {
      mechanic: "bucket_sort" as const,
      title: "跨膜运输归类",
      prompt: "按是否消耗能量归类。",
      buckets: [
        { id: "B1", label: "被动运输" },
        { id: "B2", label: "主动运输" },
      ],
      cards: [
        { id: "C1", text: "自由扩散" },
        { id: "C2", text: "钠钾泵转运" },
        { id: "C3", text: "协助扩散" },
      ],
    };
    const bucketPayloads: MinigameClientSubmitPayload[] = [];
    const bucketHost = mount(
      <MinigameBlock
        spec={bucketSpec}
        onSubmit={(p) => {
          bucketPayloads.push(p);
          return { verdict: "correct", status: "completed", score: 100 };
        }}
      />,
    );
    await act(async () => {
      bucketHost.querySelector<HTMLButtonElement>('[data-testid="bucket-assign-B1"]')!.click();
    });
    await act(async () => {
      bucketHost.querySelector<HTMLButtonElement>('[data-testid="bucket-assign-B2"]')!.click();
    });
    await act(async () => {
      bucketHost.querySelector<HTMLButtonElement>('[data-testid="bucket-assign-B1"]')!.click();
    });
    await act(async () => {
      bucketHost.querySelector<HTMLButtonElement>('[data-testid="minigame-submit-btn"]')!.click();
    });
    expect(bucketPayloads[0]?.submission).toEqual({
      assignments: { C1: "B1", C2: "B2", C3: "B1" },
    });
    act(() => root!.unmount());
    root = null;
    container?.remove();

    // spot_error
    const spotSpec = {
      mechanic: "spot_error" as const,
      title: "推导找错",
      prompt: "定位错误步骤并选出修正项。",
      lines: [
        { id: "N1", line_no: 1, text: "设 $2x + 4 = 10$" },
        { id: "N2", line_no: 2, text: "移项得 $2x = 14$" },
      ],
      fixes: [
        { key: "A", text: "移项变号应得 $2x = 6$" },
        { key: "B", text: "两边同时乘以 4" },
      ],
    };
    const spotPayloads: MinigameClientSubmitPayload[] = [];
    const spotHost = mount(
      <MinigameBlock
        spec={spotSpec}
        onSubmit={(p) => {
          spotPayloads.push(p);
          return { verdict: "correct", status: "completed", score: 100 };
        }}
      />,
    );
    await act(async () => {
      spotHost.querySelector<HTMLButtonElement>('[data-testid="spot-line-N2"]')!.click();
    });
    await act(async () => {
      spotHost.querySelector<HTMLButtonElement>('[data-testid="spot-fix-A"]')!.click();
    });
    await act(async () => {
      spotHost.querySelector<HTMLButtonElement>('[data-testid="minigame-submit-btn"]')!.click();
    });
    expect(spotPayloads[0]?.submission).toEqual({ error_line_id: "N2", fix_key: "A" });
    act(() => root!.unmount());
    root = null;
    container?.remove();

    // speed_blitz round advancement
    const blitzSpec = {
      mechanic: "speed_blitz" as const,
      title: "快问快答",
      prompt: "选出正确项。",
      time_limit_sec: 30,
      rounds: [
        { id: "Q1", item_id: "i1", stem: "第一题", options: [{ key: "A", text: "选A" }, { key: "B", text: "选B" }] },
        { id: "Q2", item_id: "i2", stem: "第二题", options: [{ key: "A", text: "选A2" }, { key: "B", text: "选B2" }] },
      ],
    };
    const blitzHost = mount(
      <MinigameBlock
        spec={blitzSpec}
        reducedMotion
        onSubmit={(p) => {
          if (p.round_index === 0) {
            return { verdict: "correct", status: "active", current_round: 1, total_rounds: 2, streak: 1, score: 50 };
          }
          return { verdict: "correct", status: "completed", current_round: 2, total_rounds: 2, streak: 2, score: 100 };
        }}
      />,
    );
    expect(blitzHost.querySelector('[data-testid="blitz-stem"]')?.textContent).toContain("第一题");
    await act(async () => {
      blitzHost.querySelector<HTMLButtonElement>('[data-testid="blitz-opt-A"]')!.click();
    });
    await act(async () => {
      blitzHost.querySelector<HTMLButtonElement>('[data-testid="minigame-submit-btn"]')!.click();
    });
    expect(blitzHost.querySelector('[data-testid="blitz-stem"]')?.textContent).toContain("第二题");
  });
});

describe("MinigameLauncher & SoundCuePlayer combo/fanfare", () => {
  it("launches lesson mini-game and triggers immediate avatar micro-reaction + fanfare cue on full clear", async () => {
    const avatarShots: string[] = [];
    const soundCues: string[] = [];
    const bursts: Array<{ streak: number; verdict: string }> = [];

    const fetchSpy = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/minigames/launch")) {
        return new Response(
          JSON.stringify({
            id: "mg_live_1",
            course_id: "course_1",
            lesson_id: "lesson_1",
            kp_id: "kp_1",
            kp_name: "函数单调性判别",
            mechanic: "spot_error",
            verify_status: "verified",
            status: "active",
            public_spec: {
              game_id: "mg_live_1",
              mechanic: "spot_error",
              title: "单调性推导找错",
              prompt: "找出有误的一步并选出修正方案。",
              lines: [
                { id: "L1", line_no: 1, text: "任取 $x_1 < x_2$" },
                { id: "L2", line_no: 2, text: "由 $x_1 - x_2 > 0$ 推出递增" },
              ],
              fixes: [
                { key: "A", text: "因为 $x_1 < x_2$，所以 $x_1 - x_2 < 0$" },
                { key: "B", text: "无需比较符号" },
              ],
            },
            score: 0,
            max_score: 100,
            streak: 0,
            combo_max: 0,
            attempts: 0,
            hint_level: 0,
            current_round: 0,
            total_rounds: 1,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response(
        JSON.stringify({
          game_id: "mg_live_1",
          mechanic: "spot_error",
          status: "completed",
          verdict: "correct",
          hits: 2,
          total: 2,
          part_outcomes: { line: "correct", fix: "correct" },
          score: 100,
          max_score: 100,
          streak: 3,
          combo_max: 3,
          attempts: 1,
          hint_level: 0,
          current_round: 1,
          total_rounds: 1,
          avatar_oneshot: "celebrate",
          instant_ack_text: "答对啦！",
          xp_awarded: 5,
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    });
    vi.stubGlobal("fetch", fetchSpy);

    const host = mount(
      <MinigameLauncher
        courseId="course_1"
        lessonId="lesson_1"
        reducedMotion
        onAvatarOneShot={(kind) => avatarShots.push(kind)}
        onSoundCue={(cue) => soundCues.push(cue)}
        onComboBurst={(streak, verdict) => bursts.push({ streak, verdict })}
      />,
    );

    await act(async () => {
      host.querySelector<HTMLButtonElement>('[data-testid="classroom-minigame-trigger"]')!.click();
    });

    const pickBtn = document.querySelector<HTMLButtonElement>('[data-testid="minigame-pick-spot_error"]')!;
    expect(pickBtn).toBeTruthy();
    await act(async () => {
      pickBtn.click();
    });

    expect(soundCues).toContain("your_turn");
    await act(async () => {
      document.querySelector<HTMLButtonElement>('[data-testid="spot-line-L2"]')!.click();
    });
    await act(async () => {
      document.querySelector<HTMLButtonElement>('[data-testid="spot-fix-A"]')!.click();
    });
    await act(async () => {
      document.querySelector<HTMLButtonElement>('[data-testid="minigame-submit-btn"]')!.click();
    });

    expect(avatarShots).toContain("celebrate");
    expect(soundCues).toContain("fanfare");
    expect(bursts).toContainEqual({ streak: 3, verdict: "correct" });

    // SoundCuePlayer gracefully handles combo & fanfare when AudioContext is unavailable in headless DOM
    const player = new SoundCuePlayer();
    player.unlock();
    expect(player.play("combo")).toBeTypeOf("boolean");
    expect(player.play("fanfare")).toBeTypeOf("boolean");
  });

  it("wires interactive minigame blocks into classroom BoardPanel, enforces slide height budget, and triggers SlideDeckStage game button", async () => {
    const mgSpec = {
      game_id: "mg_board_live_1",
      mechanic: "concept_match" as const,
      title: "概念配对闯关",
      prompt: "将左侧词条与右侧结果配对。",
      left_items: [
        { id: "L1", text: "一阶导数为零" },
        { id: "L2", text: "二阶导数大于零" },
      ],
      right_items: [
        { id: "R1", text: "驻点必要条件" },
        { id: "R2", text: "局部下凸判定" },
      ],
    };
    const mgBlock: Block = {
      id: "mg_board_1",
      type: "minigame",
      title: "概念配对闯关",
      content: JSON.stringify(mgSpec),
    };

    // Height budget guarantees dedicated single-slide allocation on desktop & mobile
    const estimated = estimateDeckItemHeight({
      kind: "block",
      key: "blk:mg_board_1",
      measureKey: "blk:mg_board_1",
      block: mgBlock,
      sourceBlock: mgBlock,
      lineStart: 1,
      lineEnd: 1,
      isContinuation: false,
    });
    expect(estimated).toBeGreaterThanOrEqual(260);

    // SharedBoardBlock without onSubmitMinigame defaults to readOnly replay mode
    const replayHtml = renderToStaticMarkup(<SharedBoardBlock block={mgBlock} />);
    expect(replayHtml).toContain('data-readonly="true"');
    expect(replayHtml).toContain("课堂回放预览");

    // Live BoardPanel forwards interactive submissions with source block + payload
    const boardSubmits: Array<{ blockId: string; payload: MinigameClientSubmitPayload }> = [];
    const panelHost = mount(
      <BoardPanel
        title="微积分导数课堂"
        stage="teaching"
        board={[mgBlock]}
        dividers={[]}
        answeredCards={[]}
        ready
        reducedMotion
        trayKey="closed:0:"
        onLocate={() => {}}
        onSubmitMinigame={(blk, payload) => {
          boardSubmits.push({ blockId: blk.id, payload });
          return { verdict: "correct", status: "completed", score: 100, streak: 1, xp_awarded: 15 };
        }}
      />,
    );

    await act(async () => {
      panelHost.querySelector<HTMLButtonElement>('[data-testid="match-left-L1"]')!.click();
    });
    await act(async () => {
      panelHost.querySelector<HTMLButtonElement>('[data-testid="match-right-R1"]')!.click();
    });
    await act(async () => {
      panelHost.querySelector<HTMLButtonElement>('[data-testid="match-left-L2"]')!.click();
    });
    await act(async () => {
      panelHost.querySelector<HTMLButtonElement>('[data-testid="match-right-R2"]')!.click();
    });
    await act(async () => {
      panelHost.querySelector<HTMLButtonElement>('[data-testid="minigame-submit-btn"]')!.click();
    });

    expect(boardSubmits).toHaveLength(1);
    expect(boardSubmits[0]?.blockId).toBe("mg_board_1");
    expect(boardSubmits[0]?.payload.submission).toEqual({ pairs: { L1: "R1", L2: "R2" } });

    act(() => root!.unmount());
    root = null;
    container?.remove();

    // SlideDeckStage exposes per-slide mini-game launch button
    const launchedSlides: number[] = [];
    const sampleDeck: SlideDeckDetail = {
      id: "deck_1",
      course_id: "sp_1",
      material_id: null,
      origin: "generated",
      title: "导数精讲课件",
      status: "ready",
      slide_count: 1,
      kp_ids: ["kp_1"],
      summary: {},
      created_at: "2026-12-05T00:00:00Z",
      updated_at: "2026-12-05T00:00:00Z",
      slides: [
        {
          slide_no: 1,
          title: "极值判别法",
          layout_kind: "bullets",
          slide_spec: {},
          slide_block_spec: {
            deck_id: "deck_1",
            slide_no: 1,
            total_slides: 1,
            title: "极值判别法",
            bullets: [{ level: 0, text: "驻点与二阶导数符号" }],
            tables: [],
            takeaways: ["二阶导数大于零对应极小值"],
            misconceptions: [],
            has_image: false,
          },
          speaker_notes: "",
          ai_script: { narration_points: ["先求驻点"] },
          kp_ids: ["kp_1"],
          check_item_ids: [],
          source_ref: {},
        },
      ],
    };
    const deckHost = mount(
      <SlideDeckStage
        deck={sampleDeck}
        teacherSlideNo={1}
        browsedSlideNo={null}
        surfaceMode="deck"
        ready
        onChangeBrowsedSlide={() => {}}
        onChangeSurfaceMode={() => {}}
        onExplainSlide={() => {}}
        onAskOnSlide={() => {}}
        onLocateBullet={() => {}}
        onLaunchSlideMinigame={(no) => launchedSlides.push(no)}
      />,
    );
    const slideGameBtn = deckHost.querySelector<HTMLButtonElement>('[data-testid="slide-minigame-btn"]');
    expect(slideGameBtn).toBeTruthy();
    await act(async () => {
      slideGameBtn!.click();
    });
    expect(launchedSlides).toEqual([1]);
  });
});
