import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import type {
  MinigameClientSubmitPayload,
  MinigameGradeOutcome,
  MinigameLabels,
} from "../minigame-validation";
import { buildSandboxHtml } from "./sandbox-html";
import { STYLE_PACK_LIST } from "./style-packs";
import {
  WORLD_ARCHETYPES,
  type MinigameCoachingNudge,
  type MinigameRemixRequestPayload,
  type MinigameTelemetryPayload,
  type PlayableWorldActionEntry,
  type PlayableWorldPublicSpec,
  type PlayableWorldSubmitPayload,
  type StylePackId,
  type WorldArchetype,
  type WorldHostCommand,
  type WorldIframeMessage,
  type WorldStatus,
} from "./types";
import styles from "./playable-world.module.css";

const ARCHETYPE_LABELS: Record<WorldArchetype, string> = {
  system_balancer: "动态平衡台",
  flow_router: "流路节点网",
  conveyor_triage: "传送分拣线",
  spatial_forge: "配比合成炉",
  trajectory_lab: "轨迹实验室",
};

const PRACTITIONER_ZH: Record<string, string> = {
  "Systems Operator": "系统调控师",
  "Network Engineer": "流路工程师",
  "Triage Specialist": "分拣专家",
  "Synthesis Architect": "合成架构师",
  "Lab Experimenter": "轨迹实验员",
};

const BEAT_KIND_LABELS: Record<string, string> = {
  teach: "导学",
  practice: "练习",
  twist: "变式",
  test: "检验",
};

function pct(v: number): string {
  return `${Math.round(v * 100)}%`;
}

export interface PlayableWorldViewProps {
  spec: PlayableWorldPublicSpec;
  labels?: MinigameLabels;
  readOnly?: boolean;
  reducedMotion?: boolean;
  compact?: boolean;
  outcome?: MinigameGradeOutcome | null;
  submitting?: boolean;
  onActivity?: () => void;
  onSubmit?: (
    payload: MinigameClientSubmitPayload,
  ) => Promise<MinigameGradeOutcome | void> | MinigameGradeOutcome | void;
  onRemixMinigame?: (gameId: string, req: MinigameRemixRequestPayload) => Promise<void> | void;
  onMinigameTelemetry?: (
    gameId: string,
    payload: MinigameTelemetryPayload,
  ) => Promise<MinigameCoachingNudge | null | void> | MinigameCoachingNudge | null | void;
}

export function PlayableWorldView({
  spec,
  labels,
  readOnly = false,
  reducedMotion = false,
  compact = false,
  outcome = null,
  submitting = false,
  onActivity,
  onSubmit,
  onRemixMinigame,
  onMinigameTelemetry,
}: PlayableWorldViewProps) {
  const gameId = spec.game_id ?? `pw_${spec.archetype}_${spec.seed}`;
  const iframeRef = useRef<HTMLIFrameElement>(null);
  const startMsRef = useRef<number>(Date.now());
  const actionsRef = useRef<PlayableWorldActionEntry[]>([]);
  const liveBeatIndexRef = useRef<number>(0);
  const autoSubmittedRef = useRef(false);

  const [activeStylePack, setActiveStylePack] = useState<StylePackId>(spec.style_pack);
  const [liveBeatIndex, setLiveBeatIndex] = useState(0);
  const [liveStatus, setLiveStatus] = useState<WorldStatus>("playing");
  const [hintsUsed, setHintsUsed] = useState(0);
  const [previewsUsed, setPreviewsUsed] = useState(0);
  const [violatedRules, setViolatedRules] = useState<Record<string, number>>({});
  const [followedRules, setFollowedRules] = useState<Record<string, number>>({});
  const [lastCause, setLastCause] = useState<string | null>(null);
  const [coachingNudge, setCoachingNudge] = useState<MinigameCoachingNudge | null>(null);
  const [verifyOpen, setVerifyOpen] = useState(false);
  const [remixOpen, setRemixOpen] = useState(false);
  const [remixInstruction, setRemixInstruction] = useState("");
  const [remixBusy, setRemixBusy] = useState(false);

  const specKey = `${gameId}:${spec.seed}:${spec.archetype}:${spec.title}:${spec.beats.length}`;

  useEffect(() => {
    setActiveStylePack(spec.style_pack);
    setLiveBeatIndex(0);
    setLiveStatus("playing");
    setHintsUsed(0);
    setPreviewsUsed(0);
    setViolatedRules({});
    setFollowedRules({});
    setLastCause(null);
    setCoachingNudge(null);
    setRemixOpen(false);
    setRemixInstruction("");
    actionsRef.current = [];
    liveBeatIndexRef.current = 0;
    autoSubmittedRef.current = false;
    startMsRef.current = Date.now();
  }, [specKey, spec.style_pack]);

  const sandboxDoc = useMemo(
    () =>
      buildSandboxHtml(spec, {
        stylePack: spec.style_pack,
        reducedMotion,
        gameId,
      }),
    [spec, reducedMotion, gameId],
  );

  const sendHostCommand = useCallback(
    (
      cmd:
        | { type: "reset" }
        | { type: "undo" }
        | { type: "hint" }
        | { type: "set_style_pack"; stylePack: StylePackId },
    ) => {
      const target = iframeRef.current?.contentWindow;
      if (!target) return;
      const message: WorldHostCommand = { source: "ga-host", gameId, ...cmd };
      target.postMessage(message, "*");
    },
    [gameId],
  );

  const submitWorldPayload = useCallback(
    (payload: PlayableWorldSubmitPayload, dontKnow = false) => {
      if (!onSubmit || readOnly || submitting) return;
      onActivity?.();
      void onSubmit({
        game_id: spec.game_id,
        mechanic: "playable_world",
        submission: payload as unknown as Record<string, unknown>,
        finalize: true,
        ...(dontKnow ? { dont_know: true } : {}),
      });
    },
    [onActivity, onSubmit, readOnly, spec.game_id, submitting],
  );

  useEffect(() => {
    const handleMessage = (event: MessageEvent) => {
      if (
        event.source !== null &&
        iframeRef.current?.contentWindow &&
        event.source !== iframeRef.current.contentWindow
      ) {
        return;
      }
      const data = event.data as WorldIframeMessage | undefined;
      if (!data || data.source !== "ga-world" || data.gameId !== gameId) return;

      if (data.type === "ready") {
        return;
      }

      if (data.type === "sync") {
        actionsRef.current = data.actions.slice();
        liveBeatIndexRef.current = data.beatIndex;
        autoSubmittedRef.current = false;
        setLiveBeatIndex(data.beatIndex);
        setLiveStatus(data.status);
        setViolatedRules(data.violatedRules);
        setFollowedRules(data.followedRules);
        setLastCause(data.lastCause);
        setPreviewsUsed(data.previewsUsed);
        setHintsUsed(data.hintsUsed);
        if (data.reason === "reset") {
          startMsRef.current = Date.now();
          setCoachingNudge(null);
        } else if (!data.lastCause) {
          setCoachingNudge(null);
        }
        return;
      }

      if (data.type === "telemetry") {
        onActivity?.();
        if (Array.isArray(data.actions)) {
          actionsRef.current = data.actions.slice();
        } else {
          const prevBeat =
            typeof data.beatBefore === "number"
              ? data.beatBefore
              : Math.min(liveBeatIndexRef.current, Math.max(0, spec.beats.length - 1));
          actionsRef.current = [...actionsRef.current, { beat: prevBeat, action_id: data.actionId }];
        }
        liveBeatIndexRef.current = data.beatIndex;
        setLiveBeatIndex(data.beatIndex);
        setLiveStatus(data.status);
        setPreviewsUsed(data.previewsUsed);
        setViolatedRules(data.violatedRules);
        setFollowedRules(data.followedRules);
        setLastCause(data.lastCause);

        if (data.status === "won") {
          setCoachingNudge(null);
        }

        const violatedTag = data.actionTags.find((tag) => tag.endsWith(":violate"));
        const violatedRuleId =
          data.causeRuleId ?? (violatedTag ? violatedTag.slice(0, violatedTag.lastIndexOf(":")) : null);
        const fallbackRule = violatedRuleId
          ? spec.knowledge_rules.find((r) => r.id === violatedRuleId) ?? null
          : null;

        const telemetryBody: MinigameTelemetryPayload = {
          beat_index: data.beatIndex,
          step: data.step,
          status: data.status,
          progress: data.progress,
          action_tags: data.actionTags,
          last_cause: data.lastCause,
          cause_rule_id: data.causeRuleId,
          violated_rules: data.violatedRules,
          followed_rules: data.followedRules,
          observe_text: data.observeText,
        };

        if (onMinigameTelemetry) {
          void Promise.resolve(onMinigameTelemetry(gameId, telemetryBody)).then((nudge) => {
            if (nudge) {
              setCoachingNudge(nudge);
            } else if (violatedTag && fallbackRule) {
              setCoachingNudge({
                rule_id: fallbackRule.id,
                statement: fallbackRule.statement,
                misconception: fallbackRule.misconception,
                visible_consequence: fallbackRule.visible_consequence,
              });
            }
          });
        } else if (violatedTag && fallbackRule) {
          setCoachingNudge({
            rule_id: fallbackRule.id,
            statement: fallbackRule.statement,
            misconception: fallbackRule.misconception,
            visible_consequence: fallbackRule.visible_consequence,
          });
        }
        return;
      }

      if (data.type === "complete") {
        setLiveStatus(data.status);
        actionsRef.current = data.actions;
        setViolatedRules(data.telemetry.violated_rules);
        setFollowedRules(data.telemetry.followed_rules);
        setLastCause(data.telemetry.last_cause);
        if (data.status === "won") {
          setCoachingNudge(null);
        }
        if (data.status === "won" && !autoSubmittedRef.current && !readOnly && onSubmit) {
          autoSubmittedRef.current = true;
          submitWorldPayload({
            seed: data.seed,
            actions: data.actions,
            telemetry: data.telemetry,
          });
        }
      }
    };

    window.addEventListener("message", handleMessage);
    return () => window.removeEventListener("message", handleMessage);
  }, [gameId, onActivity, onMinigameTelemetry, onSubmit, readOnly, spec.beats.length, spec.knowledge_rules, submitWorldPayload]);

  const handleStyleSwitch = (packId: StylePackId) => {
    onActivity?.();
    setActiveStylePack(packId);
    sendHostCommand({ type: "set_style_pack", stylePack: packId });
  };

  const handleReset = () => {
    onActivity?.();
    actionsRef.current = [];
    liveBeatIndexRef.current = 0;
    autoSubmittedRef.current = false;
    startMsRef.current = Date.now();
    setLiveBeatIndex(0);
    setLiveStatus("playing");
    setHintsUsed(0);
    setPreviewsUsed(0);
    setViolatedRules({});
    setFollowedRules({});
    setLastCause(null);
    setCoachingNudge(null);
    sendHostCommand({ type: "reset" });
  };

  const handleUndo = () => {
    onActivity?.();
    sendHostCommand({ type: "undo" });
  };

  const handleHint = () => {
    onActivity?.();
    setHintsUsed((n) => n + 1);
    sendHostCommand({ type: "hint" });
  };

  const handleManualSubmit = (dontKnow = false) => {
    submitWorldPayload(
      {
        seed: spec.seed,
        actions: actionsRef.current.slice(),
        telemetry: {
          elapsed_ms: Math.max(0, Date.now() - startMsRef.current),
          hints_used: hintsUsed,
          previews_used: previewsUsed,
          completed: liveStatus === "won",
          violated_rules: violatedRules,
          followed_rules: followedRules,
          last_cause: lastCause,
        },
      },
      dontKnow,
    );
  };

  const runRemix = async (req: MinigameRemixRequestPayload) => {
    if (!onRemixMinigame || remixBusy || readOnly) return;
    onActivity?.();
    setRemixBusy(true);
    try {
      await onRemixMinigame(gameId, req);
      setRemixOpen(false);
      setRemixInstruction("");
    } finally {
      setRemixBusy(false);
    }
  };

  const handleRemixFormSubmit = (event: FormEvent) => {
    event.preventDefault();
    const trimmed = remixInstruction.trim();
    if (!trimmed) return;
    void runRemix({
      instruction: trimmed,
      style_pack: activeStylePack,
      emit_to_board: true,
    });
  };

  const isCompleted = outcome?.status === "completed" || outcome?.verdict === "dont_know";
  const verification = spec.verification;

  return (
    <section
      className={styles.shell}
      data-testid="minigame-block-playable_world"
      data-mechanic="playable_world"
      data-archetype={spec.archetype}
      data-compact={compact ? "true" : undefined}
      data-readonly={readOnly ? "true" : undefined}
      aria-label={spec.title}
    >
      {/* Row 1: Clean Title + Inline Subtitle + Verifier / Remix */}
      <header className={styles.header}>
        <div className={styles.titleGroup}>
          <h4 className={styles.title}>{spec.title}</h4>
          <span className={styles.metaSubtitle}>
            {PRACTITIONER_ZH[spec.practitioner] ?? spec.practitioner}
            {" · "}
            {ARCHETYPE_LABELS[spec.archetype]}
            {readOnly ? ` · ${labels?.readOnlyBadge ?? "课堂回放预览"}` : ""}
          </span>
        </div>

        <div className={styles.headerActions}>
          <button
            type="button"
            className={styles.verifyBtn}
            data-testid="world-verify-toggle"
            data-passed={verification.passed ? "true" : "false"}
            aria-expanded={verifyOpen}
            onClick={() => setVerifyOpen((prev) => !prev)}
          >
            {labels?.verificationBadge ?? "规则验算"} {verification.score}/100
          </button>

          {!readOnly && onRemixMinigame ? (
            <button
              type="button"
              className={styles.actionBtn}
              data-testid="world-remix-toggle"
              aria-expanded={remixOpen}
              onClick={() => setRemixOpen((prev) => !prev)}
            >
              {labels?.remix ?? "改一改"}
            </button>
          ) : null}
        </div>
      </header>

      {/* Row 2: Connected Beat Stepper + Connected 5-Style Switcher */}
      <div className={styles.metaRow}>
        <div className={styles.beatRail} aria-label="关卡节拍进度">
          {spec.beats.map((beat, idx) => {
            const state =
              liveStatus === "won" || idx < liveBeatIndex
                ? "done"
                : idx === liveBeatIndex
                  ? "active"
                  : "pending";
            return (
              <span
                key={`${beat.index}-${beat.kind}`}
                className={styles.beatStep}
                data-state={state}
                data-testid={`world-beat-${idx}`}
              >
                <span className={styles.beatDot} aria-hidden="true" />
                <span>
                  {idx + 1} {BEAT_KIND_LABELS[beat.kind] ?? beat.kind}
                </span>
              </span>
            );
          })}
        </div>

        <div
          className={styles.styleSwitcher}
          role="group"
          aria-label={labels?.stylePack ?? "画面风格"}
        >
          {STYLE_PACK_LIST.map((pack) => (
            <button
              key={pack.id}
              type="button"
              className={styles.styleBtn}
              data-testid={`world-style-${pack.id}`}
              aria-pressed={activeStylePack === pack.id}
              title={pack.labelZh}
              onClick={() => handleStyleSwitch(pack.id)}
            >
              <svg
                className={styles.swatchDot}
                viewBox="0 0 12 12"
                aria-hidden="true"
              >
                <circle cx="6" cy="6" r="6" fill={pack.palette.sky} />
                <path d="M6 0 A6 6 0 0 1 12 6 L6 6 Z" fill={pack.palette.accent} />
                <path d="M6 6 L12 6 A6 6 0 0 1 6 12 Z" fill={pack.palette.ink} />
              </svg>
              <span>{pack.labelZh}</span>
            </button>
          ))}
        </div>
      </div>

      {/* Expandable Verification Quality Drawer */}
      {verifyOpen ? (
        <div className={styles.verifyDrawer} data-testid="world-verify-drawer">
          <div className={styles.verifyHeader}>
            <strong>
              {verification.passed ? "已通过 6 项质量核验" : "核验告警"} · {verification.source}
            </strong>
            <div className={styles.verifyMetrics}>
              <span className={styles.metricChip}>
                正确策略 {pct(verification.metrics.informed_win_rate)}
              </span>
              <span className={styles.metricChip}>
                随机乱点 {pct(verification.metrics.random_win_rate)}
              </span>
              <span className={styles.metricChip}>
                单键连点 {pct(verification.metrics.mono_max_win_rate)}
              </span>
              <span className={styles.metricChip}>
                区分度 {pct(verification.metrics.min_misconception_gap)}
              </span>
              <span className={styles.metricChip}>
                复现指纹 {verification.metrics.determinism_hash}
              </span>
            </div>
          </div>

          <div className={styles.checksGrid}>
            {verification.checks.map((chk) => (
              <div
                key={chk.id}
                className={styles.checkItem}
                data-passed={chk.passed ? "true" : "false"}
              >
                <span className={styles.checkLabel}>
                  {chk.passed ? "通过" : "告警"} · {chk.label}
                </span>
                <span className={styles.checkDetail}>{chk.detail}</span>
              </div>
            ))}
          </div>
        </div>
      ) : null}

      {/* Remix / Improve ("改一改") Popover */}
      {remixOpen && !readOnly && onRemixMinigame ? (
        <div className={styles.remixPanel} data-testid="world-remix-panel">
          <div className={styles.presetRow}>
            <button
              type="button"
              disabled={remixBusy}
              className={styles.presetBtn}
              data-testid="world-remix-harder"
              onClick={() =>
                void runRemix({
                  instruction: "提升一级难度，加入更精细的权衡约束",
                  difficulty_delta: 1,
                  emit_to_board: true,
                })
              }
            >
              +1 难度
            </button>
            <button
              type="button"
              disabled={remixBusy}
              className={styles.presetBtn}
              data-testid="world-remix-focus-rules"
              onClick={() =>
                void runRemix({
                  instruction: "围绕刚才触发的易错点强化关卡",
                  focus_violated_rules: true,
                  emit_to_board: true,
                })
              }
            >
              聚焦易错规则
            </button>
            {WORLD_ARCHETYPES.filter((a) => a !== spec.archetype)
              .slice(0, 3)
              .map((alt) => (
                <button
                  key={alt}
                  type="button"
                  disabled={remixBusy}
                  className={styles.presetBtn}
                  data-testid={`world-remix-arch-${alt}`}
                  onClick={() =>
                    void runRemix({
                      instruction: `切换为${ARCHETYPE_LABELS[alt]}玩法`,
                      archetype: alt,
                      style_pack: activeStylePack,
                      emit_to_board: true,
                    })
                  }
                >
                  换：{ARCHETYPE_LABELS[alt]}
                </button>
              ))}
          </div>
          <form className={styles.remixForm} onSubmit={handleRemixFormSubmit}>
            <input
              type="text"
              className={styles.remixInput}
              data-testid="world-remix-input"
              value={remixInstruction}
              onChange={(e) => setRemixInstruction(e.target.value)}
              placeholder="告诉老师你想怎么改，例如：换个场景、收紧预算、增加一个陷阱…"
            />
            <button
              type="submit"
              disabled={remixBusy || !remixInstruction.trim()}
              className={styles.primaryBtn}
              data-testid="world-remix-submit"
            >
              {remixBusy ? "重塑中…" : "生成新版"}
            </button>
          </form>
        </div>
      ) : null}

      {/* Primary Sandboxed HTML5 Canvas 2D World Stage */}
      <div className={styles.stageWrap}>
        <iframe
          ref={iframeRef}
          sandbox="allow-scripts"
          title={spec.title}
          srcDoc={sandboxDoc}
          className={styles.stageFrame}
          data-testid="playable-world-iframe"
        />
      </div>

      {/* Real-Time Tutor Misconception Coaching Nudge */}
      {coachingNudge ? (
        <div
          role="status"
          className={styles.nudgeBanner}
          data-testid="world-coaching-nudge"
        >
          <div className={styles.nudgeBody}>
            <span className={styles.nudgeTitle}>
              导师点拨 [{coachingNudge.rule_id}] · {coachingNudge.statement}
            </span>
            <span className={styles.nudgeDetail}>
              {coachingNudge.visible_consequence}
            </span>
          </div>
          <button
            type="button"
            className={styles.actionBtn}
            onClick={() => setCoachingNudge(null)}
          >
            知道了
          </button>
        </div>
      ) : null}

      {/* Grade Outcome Banner */}
      {outcome && outcome.verdict !== "hint" ? (
        <div
          role="status"
          data-testid="minigame-feedback-banner"
          data-verdict={outcome.verdict}
          className={styles.outcomeBanner}
        >
          <span className={styles.outcomeTitle}>
            {outcome.verdict === "correct"
              ? labels?.verdictCorrect ?? "全部通关！规则掌握扎实"
              : outcome.verdict === "partial"
                ? labels?.verdictPartial ?? "已记录部分进展，可继续微调"
                : outcome.verdict === "dont_know"
                  ? labels?.verdictRevealed ?? "已结束挑战并记录复盘"
                  : labels?.verdictIncorrect ?? "本次尚未通关，再观察规则试试"}
            {outcome.score !== undefined ? ` · ${outcome.score} 分` : ""}
          </span>
          {outcome.explanation ? (
            <span className={styles.outcomeDetail}>{outcome.explanation}</span>
          ) : null}
        </div>
      ) : null}

      {/* Interactive Footer Controls */}
      {!readOnly ? (
        <footer className={styles.footer}>
          <div className={styles.footerGroup}>
            <button
              type="button"
              className={styles.actionBtn}
              data-testid="world-undo-btn"
              disabled={submitting}
              onClick={handleUndo}
            >
              {labels?.undo ?? "撤销"}
            </button>
            <button
              type="button"
              className={styles.actionBtn}
              data-testid="world-reset-btn"
              disabled={submitting}
              onClick={handleReset}
            >
              {labels?.reset ?? "重置"}
            </button>
            <button
              type="button"
              className={styles.actionBtn}
              data-testid="world-hint-btn"
              disabled={submitting || liveStatus !== "playing"}
              onClick={handleHint}
            >
              {labels?.hint ?? "提示"}
            </button>
          </div>

          {onSubmit ? (
            <div className={styles.footerGroup}>
              <button
                type="button"
                className={styles.actionBtn}
                data-testid="world-giveup-btn"
                disabled={submitting || Boolean(isCompleted)}
                onClick={() => handleManualSubmit(true)}
              >
                {labels?.dontKnow ?? "先看复盘"}
              </button>
              <button
                type="button"
                className={styles.primaryBtn}
                data-testid="world-submit-btn"
                disabled={submitting || Boolean(isCompleted)}
                onClick={() => handleManualSubmit(false)}
              >
                {submitting
                  ? labels?.submitting ?? "判分中…"
                  : labels?.finishSubmit ?? "提交闯关记录"}
              </button>
            </div>
          ) : null}
        </footer>
      ) : null}
    </section>
  );
}
