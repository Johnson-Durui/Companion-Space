import { useCallback, useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { PlayableWorldView } from "./game-world/PlayableWorldView";
import type {
  MinigameCoachingNudge,
  MinigameRemixRequestPayload,
  MinigameTelemetryPayload,
} from "./game-world/types";
import { LessonText } from "./math";
import {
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
import boardStyles from "./board.module.css";
import styles from "./minigame.module.css";

const DEFAULT_LABELS: Required<MinigameLabels> = {
  mechanicConceptMatch: "概念配对",
  mechanicSequenceOrder: "步骤排序",
  mechanicBucketSort: "分类归仓",
  mechanicSpotError: "火眼找错",
  mechanicSpeedBlitz: "快问快答",
  mechanicPlayableWorld: "互动游戏世界",
  remix: "改一改",
  verificationBadge: "ga verify",
  stylePack: "画面风格包",
  finishSubmit: "提交闯关记录",
  submit: "提交核对",
  submitting: "判分中…",
  reset: "重排",
  undo: "撤销一步",
  hint: "给个提示",
  dontKnow: "不会，看解析",
  moveUp: "上移",
  moveDown: "下移",
  removeStep: "移出",
  leftColumn: "左侧线索",
  rightColumn: "右侧配对项",
  pairSelectedHint: "请点击右侧卡片完成配对",
  sequenceSlotsLabel: "已排顺序（按 1 → N 执行）",
  sequencePoolLabel: "待排步骤（点击依次放入）",
  sequenceEmptyHint: "点击下方步骤卡片排好顺序",
  bucketCurrentCard: "当前待归类卡片",
  bucketAllPlaced: "全部卡片已归仓，点击任意标签可调整",
  spotSelectLine: "第 1 步：点击找出有误的一行",
  spotSelectFix: "第 2 步：选择正确的修正方案",
  blitzRoundOf: "第 {current} / {total} 题",
  blitzUntimed: "不限时模式",
  blitzTimed: "节奏计时",
  scoreLabel: "得分 {score}",
  streakLabel: "连对 ×{streak}",
  verdictCorrect: "全部通关！思路完全正确",
  verdictPartial: "答对一部分，再微调试试",
  verdictIncorrect: "还没对上，观察线索再试一次",
  verdictRevealed: "已揭晓参考解析",
  hintHighlightNote: "已标出可优先核查的位置",
  readOnlyBadge: "课堂回放预览",
  xpEarned: "+{xp} 经验",
};

function mechanicTitle(mechanic: MinigameMechanic, labels: Required<MinigameLabels>): string {
  switch (mechanic) {
    case "concept_match":
      return labels.mechanicConceptMatch;
    case "sequence_order":
      return labels.mechanicSequenceOrder;
    case "bucket_sort":
      return labels.mechanicBucketSort;
    case "spot_error":
      return labels.mechanicSpotError;
    case "speed_blitz":
      return labels.mechanicSpeedBlitz;
    case "playable_world":
      return labels.mechanicPlayableWorld;
  }
}

export interface MinigameBlockProps {
  source?: string;
  spec?: MinigamePublicSpec;
  errorLabel?: string;
  viewSourceLabel?: string;
  labels?: MinigameLabels;
  readOnly?: boolean;
  reducedMotion?: boolean;
  compact?: boolean;
  externalOutcome?: MinigameGradeOutcome | null;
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

export function MinigameBlock({
  source = "",
  spec: providedSpec,
  errorLabel = "互动组件未能加载",
  viewSourceLabel = "查看原始内容",
  labels: providedLabels,
  readOnly = false,
  reducedMotion = false,
  compact = false,
  externalOutcome = null,
  onActivity,
  onSubmit,
  onRemixMinigame,
  onMinigameTelemetry,
}: MinigameBlockProps) {
  const labels: Required<MinigameLabels> = useMemo(
    () => ({ ...DEFAULT_LABELS, ...providedLabels }),
    [providedLabels],
  );

  const parsedSpec = useMemo<MinigamePublicSpec | null>(() => {
    if (providedSpec) return validateMinigameObject(providedSpec);
    return parseMinigameSpec(source);
  }, [providedSpec, source]);

  const [submitting, setSubmitting] = useState(false);
  const [localOutcome, setLocalOutcome] = useState<MinigameGradeOutcome | null>(null);
  const outcome = externalOutcome ?? localOutcome;

  // 1. Concept Match state
  const [selectedLeft, setSelectedLeft] = useState<string | null>(null);
  const [pairs, setPairs] = useState<Record<string, string>>({});

  // 2. Sequence Order state
  const [orderedIds, setOrderedIds] = useState<string[]>([]);

  // 3. Bucket Sort state
  const [assignments, setAssignments] = useState<Record<string, string>>({});
  const [activeCardId, setActiveCardId] = useState<string | null>(null);

  // 4. Spot Error state
  const [errorLineId, setErrorLineId] = useState<string | null>(null);
  const [fixKey, setFixKey] = useState<string | null>(null);

  // 5. Speed Blitz state
  const [blitzRoundIdx, setBlitzRoundIdx] = useState(0);
  const [blitzSelectedKey, setBlitzSelectedKey] = useState<string | null>(null);
  const [untimed, setUntimed] = useState(false);
  const [remainingSec, setRemainingSec] = useState<number>(45);
  const shellRef = useRef<HTMLDivElement>(null);

  const specIdentity = parsedSpec
    ? `${parsedSpec.game_id ?? ""}:${parsedSpec.mechanic}:${parsedSpec.title}`
    : "invalid";

  useEffect(() => {
    setLocalOutcome(null);
    setSelectedLeft(null);
    setPairs({});
    setOrderedIds([]);
    setAssignments({});
    setActiveCardId(null);
    setErrorLineId(null);
    setFixKey(null);
    setBlitzRoundIdx(0);
    setBlitzSelectedKey(null);
    if (parsedSpec?.mechanic === "speed_blitz") {
      setRemainingSec(parsedSpec.time_limit_sec);
    }
  }, [specIdentity, parsedSpec]);

  const isCompleted = outcome?.status === "completed" || outcome?.verdict === "dont_know" ||
    (outcome?.verdict === "correct" && parsedSpec?.mechanic !== "speed_blitz");
  const isLocked = readOnly || submitting || Boolean(isCompleted);

  // Gentle visual pace bar for speed_blitz (never auto-fails or penalizes mastery)
  useEffect(() => {
    if (
      !parsedSpec ||
      parsedSpec.mechanic !== "speed_blitz" ||
      untimed ||
      isLocked ||
      reducedMotion
    ) {
      return;
    }
    const timer = window.setInterval(() => {
      setRemainingSec((prev) => (prev > 0 ? prev - 1 : 0));
    }, 1000);
    return () => window.clearInterval(timer);
  }, [parsedSpec, untimed, isLocked, reducedMotion]);

  const dispatchSubmit = useCallback(
    async (payload: MinigameClientSubmitPayload) => {
      if (!onSubmit || submitting || readOnly) return;
      onActivity?.();
      setSubmitting(true);
      try {
        const res = await onSubmit(payload);
        if (res && typeof res === "object") {
          setLocalOutcome(res);
          if (
            parsedSpec?.mechanic === "speed_blitz" &&
            typeof res.current_round === "number" &&
            res.status !== "completed"
          ) {
            setBlitzRoundIdx(res.current_round);
            setBlitzSelectedKey(null);
          }
        }
      } finally {
        setSubmitting(false);
      }
    },
    [onActivity, onSubmit, parsedSpec?.mechanic, readOnly, submitting],
  );

  if (!parsedSpec) {
    return (
      <div className={boardStyles.fallback} role="note">
        <p className={boardStyles.fallbackTitle}>{errorLabel}</p>
        {source ? (
          <details className={boardStyles.fallbackDetails}>
            <summary>{viewSourceLabel}</summary>
            <pre>
              <code>{source}</code>
            </pre>
          </details>
        ) : null}
      </div>
    );
  }

  if (parsedSpec.mechanic === "playable_world") {
    return (
      <PlayableWorldView
        spec={parsedSpec}
        labels={labels}
        readOnly={readOnly}
        reducedMotion={reducedMotion}
        compact={compact}
        outcome={outcome}
        submitting={submitting}
        onActivity={onActivity}
        onSubmit={onSubmit ? dispatchSubmit : undefined}
        onRemixMinigame={onRemixMinigame}
        onMinigameTelemetry={onMinigameTelemetry}
      />
    );
  }

  const canSubmit = (() => {
    if (isLocked) return false;
    switch (parsedSpec.mechanic) {
      case "concept_match":
        return Object.keys(pairs).length === parsedSpec.left_items.length;
      case "sequence_order":
        return orderedIds.length === parsedSpec.steps.length;
      case "bucket_sort":
        return Object.keys(assignments).length === parsedSpec.cards.length;
      case "spot_error":
        return Boolean(errorLineId && fixKey);
      case "speed_blitz":
        return Boolean(blitzSelectedKey);
    }
  })();

  const buildCurrentSubmission = (): Record<string, unknown> => {
    switch (parsedSpec.mechanic) {
      case "concept_match":
        return { pairs };
      case "sequence_order":
        return { ordered_ids: orderedIds };
      case "bucket_sort":
        return { assignments };
      case "spot_error":
        return { error_line_id: errorLineId, fix_key: fixKey };
      case "speed_blitz":
        return { choice: blitzSelectedKey };
    }
  };

  const handlePrimarySubmit = () => {
    if (!canSubmit) return;
    void dispatchSubmit({
      game_id: parsedSpec.game_id,
      mechanic: parsedSpec.mechanic,
      submission: buildCurrentSubmission(),
      ...(parsedSpec.mechanic === "speed_blitz" ? { round_index: blitzRoundIdx } : {}),
    });
  };

  const handleHint = () => {
    if (isLocked) return;
    void dispatchSubmit({
      game_id: parsedSpec.game_id,
      mechanic: parsedSpec.mechanic,
      submission: buildCurrentSubmission(),
      hint_request: true,
    });
  };

  const handleDontKnow = () => {
    if (isLocked) return;
    void dispatchSubmit({
      game_id: parsedSpec.game_id,
      mechanic: parsedSpec.mechanic,
      submission: buildCurrentSubmission(),
      dont_know: true,
      finalize: true,
    });
  };

  const handleReset = () => {
    if (isLocked) return;
    onActivity?.();
    setSelectedLeft(null);
    setPairs({});
    setOrderedIds([]);
    setAssignments({});
    setActiveCardId(null);
    setErrorLineId(null);
    setFixKey(null);
    setBlitzSelectedKey(null);
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (isLocked || event.metaKey || event.ctrlKey || event.altKey) return;
    const key = event.key;

    if (key === "Enter" && canSubmit) {
      const targetTag = (event.target as HTMLElement | null)?.tagName?.toLowerCase();
      if (targetTag !== "button") {
        event.preventDefault();
        handlePrimarySubmit();
        return;
      }
    }

    if (parsedSpec.mechanic === "concept_match") {
      if (/^[1-6]$/.test(key)) {
        const left = parsedSpec.left_items[Number(key) - 1];
        if (left) {
          event.preventDefault();
          onActivity?.();
          setSelectedLeft((prev) => (prev === left.id ? null : left.id));
        }
      } else if (/^[a-fA-F]$/.test(key) && selectedLeft) {
        const idx = key.toUpperCase().charCodeAt(0) - 65;
        const right = parsedSpec.right_items[idx];
        if (right) {
          event.preventDefault();
          onActivity?.();
          setPairs((prev) => {
            const cleaned = Object.fromEntries(
              Object.entries(prev).filter(([lid, rid]) => lid !== selectedLeft && rid !== right.id),
            );
            return { ...cleaned, [selectedLeft]: right.id };
          });
          setSelectedLeft(null);
        }
      }
      return;
    }

    if (parsedSpec.mechanic === "sequence_order") {
      if (key === "Backspace" && orderedIds.length > 0) {
        event.preventDefault();
        onActivity?.();
        setOrderedIds((prev) => prev.slice(0, -1));
      } else if (/^[1-7]$/.test(key)) {
        const remaining = parsedSpec.steps.filter((step) => !orderedIds.includes(step.id));
        const picked = remaining[Number(key) - 1];
        if (picked) {
          event.preventDefault();
          onActivity?.();
          setOrderedIds((prev) => [...prev, picked.id]);
        }
      }
      return;
    }

    if (parsedSpec.mechanic === "bucket_sort") {
      if (/^[1-4]$/.test(key)) {
        const bucket = parsedSpec.buckets[Number(key) - 1];
        const currentCard =
          (activeCardId ? parsedSpec.cards.find((c) => c.id === activeCardId) : undefined) ??
          parsedSpec.cards.find((c) => !assignments[c.id]);
        if (bucket && currentCard) {
          event.preventDefault();
          onActivity?.();
          setAssignments((prev) => ({ ...prev, [currentCard.id]: bucket.id }));
          setActiveCardId(null);
        }
      }
      return;
    }

    if (parsedSpec.mechanic === "spot_error") {
      if (/^[1-6]$/.test(key)) {
        const line = parsedSpec.lines[Number(key) - 1];
        if (line) {
          event.preventDefault();
          onActivity?.();
          setErrorLineId(line.id);
        }
      } else if (/^[a-fA-F]$/.test(key)) {
        const upper = key.toUpperCase();
        const fix = parsedSpec.fixes.find((f) => f.key.toUpperCase() === upper);
        if (fix) {
          event.preventDefault();
          onActivity?.();
          setFixKey(fix.key);
        }
      }
      return;
    }

    if (parsedSpec.mechanic === "speed_blitz") {
      const round = parsedSpec.rounds[blitzRoundIdx];
      if (!round) return;
      if (/^[1-6]$/.test(key)) {
        const opt = round.options[Number(key) - 1];
        if (opt) {
          event.preventDefault();
          onActivity?.();
          setBlitzSelectedKey(opt.key);
        }
      } else if (/^[a-fA-F]$/.test(key)) {
        const upper = key.toUpperCase();
        const opt = round.options.find((o) => o.key.toUpperCase() === upper);
        if (opt) {
          event.preventDefault();
          onActivity?.();
          setBlitzSelectedKey(opt.key);
        }
      }
    }
  };

  const streakCount = outcome?.streak ?? 0;
  const displayScore = outcome?.score ?? 0;
  const hintTarget = outcome?.hint_target_id ?? null;

  return (
    <section
      ref={shellRef}
      tabIndex={0}
      onKeyDown={handleKeyDown}
      data-testid={`minigame-block-${parsedSpec.mechanic}`}
      data-mechanic={parsedSpec.mechanic}
      data-compact={compact ? "true" : undefined}
      data-readonly={readOnly ? "true" : undefined}
      aria-label={parsedSpec.title}
      className={styles.shell}
    >
      {/* Top HUD */}
      <header className={styles.hud}>
        <div className={styles.hudLeft}>
          <span className={styles.mechanicPill}>
            {mechanicTitle(parsedSpec.mechanic, labels)}
          </span>
          <h4 className={styles.gameTitle}>{parsedSpec.title}</h4>
        </div>
        <div className={styles.hudRight}>
          {readOnly ? (
            <span className={styles.statPill}>{labels.readOnlyBadge}</span>
          ) : null}
          {streakCount >= 2 ? (
            <span className={styles.statPill} data-tone="combo" data-testid="minigame-streak-pill">
              {labels.streakLabel.replace("{streak}", String(streakCount))}
            </span>
          ) : null}
          {outcome?.score !== undefined ? (
            <span
              className={styles.statPill}
              data-tone={outcome.verdict === "correct" ? "ok" : undefined}
              data-testid="minigame-score-pill"
            >
              {labels.scoreLabel.replace("{score}", String(displayScore))}
            </span>
          ) : null}
          {outcome?.xp_awarded && outcome.xp_awarded > 0 ? (
            <span className={styles.statPill} data-tone="ok">
              {labels.xpEarned.replace("{xp}", String(outcome.xp_awarded))}
            </span>
          ) : null}
        </div>
      </header>

      <div className={styles.prompt}>
        <LessonText source={parsedSpec.prompt} />
      </div>

      {/* Mechanic Body */}
      {parsedSpec.mechanic === "concept_match" ? (
        <ConceptMatchView
          spec={parsedSpec}
          selectedLeft={selectedLeft}
          pairs={pairs}
          locked={isLocked}
          partOutcomes={outcome?.part_outcomes}
          hintTarget={hintTarget}
          labels={labels}
          onPickLeft={(lid) => {
            onActivity?.();
            if (pairs[lid] && selectedLeft === null) {
              setPairs((prev) => {
                const next = { ...prev };
                delete next[lid];
                return next;
              });
              setSelectedLeft(lid);
              return;
            }
            setSelectedLeft((prev) => (prev === lid ? null : lid));
          }}
          onPickRight={(rid) => {
            onActivity?.();
            if (!selectedLeft) {
              const existingLeft = Object.entries(pairs).find(([, target]) => target === rid)?.[0];
              if (existingLeft) {
                setPairs((prev) => {
                  const next = { ...prev };
                  delete next[existingLeft];
                  return next;
                });
              }
              return;
            }
            setPairs((prev) => {
              const cleaned = Object.fromEntries(
                Object.entries(prev).filter(([lid, target]) => lid !== selectedLeft && target !== rid),
              );
              return { ...cleaned, [selectedLeft]: rid };
            });
            setSelectedLeft(null);
          }}
        />
      ) : null}

      {parsedSpec.mechanic === "sequence_order" ? (
        <SequenceOrderView
          spec={parsedSpec}
          orderedIds={orderedIds}
          locked={isLocked}
          partOutcomes={outcome?.part_outcomes}
          hintTarget={hintTarget}
          labels={labels}
          onAddStep={(sid) => {
            onActivity?.();
            if (!orderedIds.includes(sid)) {
              setOrderedIds((prev) => [...prev, sid]);
            }
          }}
          onMoveStep={(index, delta) => {
            onActivity?.();
            setOrderedIds((prev) => {
              const nextIdx = index + delta;
              if (nextIdx < 0 || nextIdx >= prev.length) return prev;
              const copy = [...prev];
              const [item] = copy.splice(index, 1);
              copy.splice(nextIdx, 0, item!);
              return copy;
            });
          }}
          onRemoveAt={(index) => {
            onActivity?.();
            setOrderedIds((prev) => prev.filter((_, idx) => idx !== index));
          }}
        />
      ) : null}

      {parsedSpec.mechanic === "bucket_sort" ? (
        <BucketSortView
          spec={parsedSpec}
          assignments={assignments}
          activeCardId={activeCardId}
          locked={isLocked}
          partOutcomes={outcome?.part_outcomes}
          hintTarget={hintTarget}
          labels={labels}
          onSelectCard={(cid) => {
            onActivity?.();
            setActiveCardId((prev) => (prev === cid ? null : cid));
          }}
          onAssignBucket={(cid, bid) => {
            onActivity?.();
            setAssignments((prev) => ({ ...prev, [cid]: bid }));
            setActiveCardId(null);
          }}
        />
      ) : null}

      {parsedSpec.mechanic === "spot_error" ? (
        <SpotErrorView
          spec={parsedSpec}
          errorLineId={errorLineId}
          fixKey={fixKey}
          locked={isLocked}
          partOutcomes={outcome?.part_outcomes}
          hintTarget={hintTarget}
          labels={labels}
          onSelectLine={(lid) => {
            onActivity?.();
            setErrorLineId(lid);
          }}
          onSelectFix={(fkey) => {
            onActivity?.();
            setFixKey(fkey);
          }}
        />
      ) : null}

      {parsedSpec.mechanic === "speed_blitz" ? (
        <SpeedBlitzView
          spec={parsedSpec}
          roundIndex={Math.min(blitzRoundIdx, parsedSpec.rounds.length - 1)}
          selectedKey={blitzSelectedKey}
          untimed={untimed}
          remainingSec={remainingSec}
          locked={isLocked}
          partOutcomes={outcome?.part_outcomes}
          labels={labels}
          onToggleUntimed={() => {
            onActivity?.();
            setUntimed((prev) => !prev);
          }}
          onSelectOption={(okey) => {
            onActivity?.();
            setBlitzSelectedKey(okey);
          }}
        />
      ) : null}

      {/* Feedback Banner */}
      {outcome && outcome.verdict !== "hint" ? (
        <div
          role="status"
          data-testid="minigame-feedback-banner"
          data-verdict={outcome.verdict}
          className={styles.feedbackBanner}
        >
          <span className={styles.feedbackTitle}>
            {outcome.verdict === "correct"
              ? labels.verdictCorrect
              : outcome.verdict === "partial"
                ? labels.verdictPartial
                : outcome.verdict === "dont_know"
                  ? labels.verdictRevealed
                  : labels.verdictIncorrect}
          </span>
          {outcome.explanation ? (
            <div className={styles.feedbackExplanation}>
              <LessonText source={outcome.explanation} />
            </div>
          ) : null}
        </div>
      ) : outcome?.verdict === "hint" ? (
        <div role="status" data-testid="minigame-hint-banner" className={styles.feedbackBanner}>
          <span className={styles.feedbackTitle}>{labels.hintHighlightNote}</span>
        </div>
      ) : null}

      {/* Interactive Footer */}
      {!readOnly && onSubmit ? (
        <footer className={styles.footer}>
          <div className={styles.footerGroup}>
            <button
              type="button"
              disabled={!canSubmit || isLocked}
              data-testid="minigame-submit-btn"
              onClick={handlePrimarySubmit}
              className={styles.primaryBtn}
            >
              {submitting ? labels.submitting : labels.submit}
            </button>
            {parsedSpec.mechanic === "sequence_order" && orderedIds.length > 0 && !isLocked ? (
              <button
                type="button"
                data-testid="minigame-undo-btn"
                onClick={() => {
                  onActivity?.();
                  setOrderedIds((prev) => prev.slice(0, -1));
                }}
                className={styles.secondaryBtn}
              >
                {labels.undo}
              </button>
            ) : null}
            {!isLocked ? (
              <button
                type="button"
                data-testid="minigame-reset-btn"
                onClick={handleReset}
                className={styles.secondaryBtn}
              >
                {labels.reset}
              </button>
            ) : null}
          </div>
          {!isLocked ? (
            <div className={styles.footerGroup}>
              {parsedSpec.mechanic !== "speed_blitz" ? (
                <button
                  type="button"
                  data-testid="minigame-hint-btn"
                  onClick={handleHint}
                  className={styles.secondaryBtn}
                >
                  {labels.hint}
                </button>
              ) : null}
              <button
                type="button"
                data-testid="minigame-dont-know-btn"
                onClick={handleDontKnow}
                className={styles.secondaryBtn}
              >
                {labels.dontKnow}
              </button>
            </div>
          ) : null}
        </footer>
      ) : null}
    </section>
  );
}

function ConceptMatchView({
  spec,
  selectedLeft,
  pairs,
  locked,
  partOutcomes,
  hintTarget,
  labels,
  onPickLeft,
  onPickRight,
}: {
  spec: ConceptMatchSpec;
  selectedLeft: string | null;
  pairs: Record<string, string>;
  locked: boolean;
  partOutcomes?: Readonly<Record<string, "correct" | "incorrect">>;
  hintTarget: string | null;
  labels: Required<MinigameLabels>;
  onPickLeft: (id: string) => void;
  onPickRight: (id: string) => void;
}) {
  const pairIndexByLeft = useMemo(() => {
    const map = new Map<string, number>();
    spec.left_items.forEach((item, idx) => {
      if (pairs[item.id]) map.set(item.id, idx + 1);
    });
    return map;
  }, [pairs, spec.left_items]);

  const pairIndexByRight = useMemo(() => {
    const map = new Map<string, number>();
    spec.left_items.forEach((item, idx) => {
      const rid = pairs[item.id];
      if (rid) map.set(rid, idx + 1);
    });
    return map;
  }, [pairs, spec.left_items]);

  return (
    <div className={styles.matchGrid}>
      <div className={styles.matchColumn}>
        <span className={styles.columnHeading}>
          {selectedLeft ? labels.pairSelectedHint : labels.leftColumn}
        </span>
        {spec.left_items.map((item, idx) => {
          const pNum = pairIndexByLeft.get(item.id);
          const outcome = partOutcomes?.[item.id];
          return (
            <button
              key={item.id}
              type="button"
              disabled={locked}
              data-testid={`match-left-${item.id}`}
              aria-pressed={selectedLeft === item.id}
              data-selected={selectedLeft === item.id ? "true" : undefined}
              data-paired={pNum !== undefined ? "true" : undefined}
              data-outcome={outcome}
              data-hinted={hintTarget === item.id ? "true" : undefined}
              onClick={() => onPickLeft(item.id)}
              className={styles.cardBtn}
            >
              <span className={styles.keyBadge}>{idx + 1}</span>
              <span className={styles.cardBody}>
                <LessonText source={item.text} />
              </span>
              {pNum !== undefined ? <span className={styles.pairBadge}>#{pNum}</span> : null}
            </button>
          );
        })}
      </div>

      <div className={styles.matchColumn}>
        <span className={styles.columnHeading}>{labels.rightColumn}</span>
        {spec.right_items.map((item, idx) => {
          const pNum = pairIndexByRight.get(item.id);
          const letter = String.fromCharCode(65 + idx);
          return (
            <button
              key={item.id}
              type="button"
              disabled={locked}
              data-testid={`match-right-${item.id}`}
              data-paired={pNum !== undefined ? "true" : undefined}
              onClick={() => onPickRight(item.id)}
              className={styles.cardBtn}
            >
              <span className={styles.keyBadge}>{letter}</span>
              <span className={styles.cardBody}>
                <LessonText source={item.text} />
              </span>
              {pNum !== undefined ? <span className={styles.pairBadge}>#{pNum}</span> : null}
            </button>
          );
        })}
      </div>
    </div>
  );
}

function SequenceOrderView({
  spec,
  orderedIds,
  locked,
  partOutcomes,
  hintTarget,
  labels,
  onAddStep,
  onMoveStep,
  onRemoveAt,
}: {
  spec: SequenceOrderSpec;
  orderedIds: string[];
  locked: boolean;
  partOutcomes?: Readonly<Record<string, "correct" | "incorrect">>;
  hintTarget: string | null;
  labels: Required<MinigameLabels>;
  onAddStep: (id: string) => void;
  onMoveStep: (index: number, delta: number) => void;
  onRemoveAt: (index: number) => void;
}) {
  const stepById = useMemo(
    () => new Map(spec.steps.map((step) => [step.id, step])),
    [spec.steps],
  );
  const remaining = useMemo(
    () => spec.steps.filter((step) => !orderedIds.includes(step.id)),
    [orderedIds, spec.steps],
  );

  return (
    <div className={styles.sequenceSection}>
      <span className={styles.columnHeading}>{labels.sequenceSlotsLabel}</span>
      {orderedIds.length === 0 ? (
        <p className={styles.prompt}>{labels.sequenceEmptyHint}</p>
      ) : (
        <div className={styles.slotList}>
          {orderedIds.map((sid, idx) => {
            const step = stepById.get(sid);
            if (!step) return null;
            const slotKey = `slot-${idx + 1}`;
            const outcome = partOutcomes?.[sid];
            return (
              <div key={sid} className={styles.slotRow}>
                <button
                  type="button"
                  disabled={locked}
                  data-testid={`seq-placed-${sid}`}
                  data-outcome={outcome}
                  data-hinted={hintTarget === slotKey ? "true" : undefined}
                  onClick={() => onRemoveAt(idx)}
                  className={styles.cardBtn}
                >
                  <span className={styles.pairBadge}>{idx + 1}</span>
                  <span className={styles.cardBody}>
                    <LessonText source={step.text} />
                  </span>
                </button>
                {!locked ? (
                  <div className={styles.slotControls}>
                    <button
                      type="button"
                      disabled={idx === 0}
                      aria-label={labels.moveUp}
                      data-testid={`seq-up-${sid}`}
                      onClick={() => onMoveStep(idx, -1)}
                      className={styles.iconActionBtn}
                    >
                      ↑
                    </button>
                    <button
                      type="button"
                      disabled={idx === orderedIds.length - 1}
                      aria-label={labels.moveDown}
                      data-testid={`seq-down-${sid}`}
                      onClick={() => onMoveStep(idx, 1)}
                      className={styles.iconActionBtn}
                    >
                      ↓
                    </button>
                  </div>
                ) : null}
              </div>
            );
          })}
        </div>
      )}

      {remaining.length > 0 ? (
        <>
          <span className={styles.columnHeading}>{labels.sequencePoolLabel}</span>
          <div className={styles.poolWrap}>
            {remaining.map((step, idx) => (
              <button
                key={step.id}
                type="button"
                disabled={locked}
                data-testid={`seq-pool-${step.id}`}
                onClick={() => onAddStep(step.id)}
                className={styles.cardBtn}
              >
                <span className={styles.keyBadge}>{idx + 1}</span>
                <span className={styles.cardBody}>
                  <LessonText source={step.text} />
                </span>
              </button>
            ))}
          </div>
        </>
      ) : null}
    </div>
  );
}

function BucketSortView({
  spec,
  assignments,
  activeCardId,
  locked,
  partOutcomes,
  hintTarget,
  labels,
  onSelectCard,
  onAssignBucket,
}: {
  spec: BucketSortSpec;
  assignments: Record<string, string>;
  activeCardId: string | null;
  locked: boolean;
  partOutcomes?: Readonly<Record<string, "correct" | "incorrect">>;
  hintTarget: string | null;
  labels: Required<MinigameLabels>;
  onSelectCard: (id: string) => void;
  onAssignBucket: (cardId: string, bucketId: string) => void;
}) {
  const currentCard = useMemo(() => {
    if (activeCardId) {
      return spec.cards.find((c) => c.id === activeCardId) ?? null;
    }
    return spec.cards.find((c) => !assignments[c.id]) ?? null;
  }, [activeCardId, assignments, spec.cards]);

  return (
    <div className={styles.sequenceSection}>
      {!locked && currentCard ? (
        <div className={styles.spotlightBox} data-testid="bucket-spotlight">
          <span className={styles.columnHeading}>{labels.bucketCurrentCard}</span>
          <div className={styles.cardBody}>
            <LessonText source={currentCard.text} />
          </div>
          <div className={styles.bucketTargets}>
            {spec.buckets.map((bucket, idx) => (
              <button
                key={bucket.id}
                type="button"
                data-testid={`bucket-assign-${bucket.id}`}
                onClick={() => onAssignBucket(currentCard.id, bucket.id)}
                className={styles.bucketTargetBtn}
              >
                <span className={styles.keyBadge}>{idx + 1}</span>
                <span>{bucket.label}</span>
              </button>
            ))}
          </div>
        </div>
      ) : !locked ? (
        <p className={styles.prompt}>{labels.bucketAllPlaced}</p>
      ) : null}

      <div className={styles.bucketsGrid}>
        {spec.buckets.map((bucket) => {
          const bucketCards = spec.cards.filter((card) => assignments[card.id] === bucket.id);
          return (
            <div key={bucket.id} className={styles.bucketBox} data-testid={`bucket-box-${bucket.id}`}>
              <span className={styles.bucketTitle}>
                {bucket.label} ({bucketCards.length})
              </span>
              <div className={styles.bucketChips}>
                {bucketCards.map((card) => (
                  <button
                    key={card.id}
                    type="button"
                    disabled={locked}
                    data-testid={`bucket-chip-${card.id}`}
                    data-selected={activeCardId === card.id ? "true" : undefined}
                    data-outcome={partOutcomes?.[card.id]}
                    data-hinted={hintTarget === card.id ? "true" : undefined}
                    onClick={() => onSelectCard(card.id)}
                    className={styles.chipBtn}
                  >
                    <span className={styles.cardBody}>
                      <LessonText source={card.text} />
                    </span>
                  </button>
                ))}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

function SpotErrorView({
  spec,
  errorLineId,
  fixKey,
  locked,
  partOutcomes,
  hintTarget,
  labels,
  onSelectLine,
  onSelectFix,
}: {
  spec: SpotErrorSpec;
  errorLineId: string | null;
  fixKey: string | null;
  locked: boolean;
  partOutcomes?: Readonly<Record<string, "correct" | "incorrect">>;
  hintTarget: string | null;
  labels: Required<MinigameLabels>;
  onSelectLine: (id: string) => void;
  onSelectFix: (key: string) => void;
}) {
  return (
    <div className={styles.sequenceSection}>
      <span className={styles.columnHeading}>{labels.spotSelectLine}</span>
      <div className={styles.slotList}>
        {spec.lines.map((line, idx) => {
          const selected = errorLineId === line.id;
          const inHintHalf =
            (hintTarget === "top_half" && idx < spec.lines.length / 2) ||
            (hintTarget === "bottom_half" && idx >= spec.lines.length / 2);
          return (
            <button
              key={line.id}
              type="button"
              disabled={locked}
              data-testid={`spot-line-${line.id}`}
              data-selected={selected ? "true" : undefined}
              data-outcome={selected ? partOutcomes?.line : undefined}
              data-hinted={inHintHalf ? "true" : undefined}
              onClick={() => onSelectLine(line.id)}
              className={styles.cardBtn}
            >
              <span className={styles.keyBadge}>{line.line_no}</span>
              <span className={styles.cardBody}>
                <LessonText source={line.text} />
              </span>
            </button>
          );
        })}
      </div>

      <span className={styles.columnHeading}>{labels.spotSelectFix}</span>
      <div className={styles.optionsGrid}>
        {spec.fixes.map((fix) => {
          const selected = fixKey === fix.key;
          return (
            <button
              key={fix.key}
              type="button"
              disabled={locked}
              data-testid={`spot-fix-${fix.key}`}
              data-selected={selected ? "true" : undefined}
              data-outcome={selected ? partOutcomes?.fix : undefined}
              onClick={() => onSelectFix(fix.key)}
              className={styles.cardBtn}
            >
              <span className={styles.keyBadge}>{fix.key}</span>
              <span className={styles.cardBody}>
                <LessonText source={fix.text} />
              </span>
            </button>
          );
        })}
      </div>
    </div>
  );
}

function SpeedBlitzView({
  spec,
  roundIndex,
  selectedKey,
  untimed,
  remainingSec,
  locked,
  partOutcomes,
  labels,
  onToggleUntimed,
  onSelectOption,
}: {
  spec: SpeedBlitzSpec;
  roundIndex: number;
  selectedKey: string | null;
  untimed: boolean;
  remainingSec: number;
  locked: boolean;
  partOutcomes?: Readonly<Record<string, "correct" | "incorrect">>;
  labels: Required<MinigameLabels>;
  onToggleUntimed: () => void;
  onSelectOption: (key: string) => void;
}) {
  const round = spec.rounds[roundIndex] ?? spec.rounds[0]!;
  const pct = Math.max(0, Math.min(100, Math.round((remainingSec / Math.max(1, spec.time_limit_sec)) * 100)));

  return (
    <div className={styles.sequenceSection}>
      <div className={styles.blitzTopRow}>
        <div className={styles.roundDots} aria-hidden="true">
          {spec.rounds.map((r, idx) => {
            const state =
              partOutcomes?.[r.id] ?? (idx === roundIndex ? "active" : undefined);
            return <span key={r.id} className={styles.roundDot} data-state={state} />;
          })}
        </div>
        <div className={styles.hudRight}>
          <span className={styles.statPill} data-testid="blitz-round-counter">
            {labels.blitzRoundOf
              .replace("{current}", String(roundIndex + 1))
              .replace("{total}", String(spec.rounds.length))}
          </span>
          {!locked ? (
            <button
              type="button"
              data-testid="blitz-untimed-toggle"
              onClick={onToggleUntimed}
              className={styles.secondaryBtn}
            >
              {untimed ? labels.blitzUntimed : `${labels.blitzTimed} ${remainingSec}s`}
            </button>
          ) : null}
        </div>
      </div>

      {!untimed && !locked ? (
        <div className={styles.timerTrack} aria-hidden="true">
          <div className={styles.timerFill} style={{ width: `${pct}%` }} />
        </div>
      ) : null}

      <div className={styles.blitzStem} data-testid="blitz-stem">
        <LessonText source={round.stem} />
      </div>

      <div className={styles.optionsGrid}>
        {round.options.map((opt) => (
          <button
            key={opt.key}
            type="button"
            disabled={locked}
            data-testid={`blitz-opt-${opt.key}`}
            data-selected={selectedKey === opt.key ? "true" : undefined}
            onClick={() => onSelectOption(opt.key)}
            className={styles.cardBtn}
          >
            <span className={styles.keyBadge}>{opt.key}</span>
            <span className={styles.cardBody}>
              <LessonText source={opt.text} />
            </span>
          </button>
        ))}
      </div>
    </div>
  );
}
