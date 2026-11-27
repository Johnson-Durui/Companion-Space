import { useEffect, useMemo, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Award,
  Badge,
  Button,
  Card,
  CheckCircle2,
  Clock,
  EmptyState,
  Field,
  Play,
  RefreshCw,
  SegmentedControl,
  Square,
  TextInput,
  XCircle,
} from "../../ui";
import t from "../../locales/zh-CN.json";
import {
  competeKeys,
  createGhostRun,
  getGhostReplay,
  listGhostRuns,
  type GhostReplay,
  type GhostReplayMode,
  type GhostRunRecord,
  type GhostTimelineEntry,
} from "./api";
import {
  computeGhostProgress,
  formatDurationMs,
  formatPercent,
  usePrefersReducedMotion,
} from "./compete-helpers";

const copy = t.compete.ghostRace;
const commonCopy = t.compete.common;

export interface GhostRacePanelProps {
  courseId: string;
  externalReplay?: GhostReplay | null;
  onClearExternalReplay?: () => void;
}

export function GhostRacePanel({
  courseId,
  externalReplay,
  onClearExternalReplay,
}: GhostRacePanelProps) {
  const queries = useQueryClient();
  const reducedMotion = usePrefersReducedMotion();

  const [itemSetKey, setItemSetKey] = useState("set-default");
  const [mode, setMode] = useState<GhostReplayMode>("last_week");
  const [racing, setRacing] = useState(false);
  const [elapsedMs, setElapsedMs] = useState(0);
  const [myEntries, setMyEntries] = useState<GhostTimelineEntry[]>([]);
  const [lastSavedRun, setLastSavedRun] = useState<GhostRunRecord | null>(null);
  const lastStepAtRef = useRef<number>(0);

  const runsQuery = useQuery({
    queryKey: competeKeys.ghostRuns(courseId),
    queryFn: () => listGhostRuns(courseId),
    enabled: Boolean(courseId),
  });

  const availableSetKeys = useMemo(() => {
    const keys = new Set<string>();
    if (externalReplay?.item_set_key) keys.add(externalReplay.item_set_key);
    for (const run of runsQuery.data ?? []) {
      keys.add(run.item_set_key);
    }
    if (keys.size === 0) keys.add("set-default");
    return Array.from(keys);
  }, [externalReplay, runsQuery.data]);

  const activeSetKey = externalReplay?.item_set_key ?? (availableSetKeys.includes(itemSetKey) ? itemSetKey : availableSetKeys[0]);

  const replayQuery = useQuery({
    queryKey: competeKeys.ghostReplay(courseId, activeSetKey, mode),
    queryFn: () => getGhostReplay(courseId, activeSetKey, mode),
    enabled: Boolean(courseId && activeSetKey && !externalReplay && (runsQuery.data?.length ?? 0) > 0),
    retry: false,
  });

  const activeReplay = externalReplay ?? replayQuery.data ?? null;

  useEffect(() => {
    if (!racing) return;
    const stepMs = reducedMotion ? 500 : 100;
    const startedAt = Date.now() - elapsedMs;
    const timer = window.setInterval(() => {
      setElapsedMs(Date.now() - startedAt);
    }, stepMs);
    return () => window.clearInterval(timer);
    // Intentionally tied to racing / reducedMotion only to keep ticker smooth.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [racing, reducedMotion]);

  const saveRunMutation = useMutation({
    mutationFn: (timeline: GhostTimelineEntry[]) =>
      createGhostRun({
        space_id: courseId,
        item_set_key: activeSetKey,
        timeline,
        total_ms: Math.max(
          elapsedMs,
          timeline.reduce((acc, entry) => acc + entry.elapsed_ms, 0),
        ),
      }),
    onSuccess: (record) => {
      setLastSavedRun(record);
      setRacing(false);
      void queries.invalidateQueries({ queryKey: competeKeys.ghostRuns(courseId) });
      void queries.invalidateQueries({
        queryKey: competeKeys.ghostReplay(courseId, activeSetKey, mode),
      });
    },
  });

  const totalItems = activeReplay?.total_count ?? Math.max(3, myEntries.length + 1);
  const ghostSnapshot = useMemo(
    () => computeGhostProgress(activeReplay, elapsedMs),
    [activeReplay, elapsedMs],
  );
  const myRatio = totalItems > 0 ? Math.min(1, myEntries.length / totalItems) : 0;
  const myCorrectCount = myEntries.filter((entry) => entry.is_correct).length;
  const isAhead = myEntries.length > ghostSnapshot.completedCount || (
    myEntries.length === ghostSnapshot.completedCount && myCorrectCount >= ghostSnapshot.correctCount
  );

  function startRace() {
    setMyEntries([]);
    setElapsedMs(0);
    setLastSavedRun(null);
    lastStepAtRef.current = 0;
    setRacing(true);
  }

  function recordStep(isCorrect: boolean) {
    if (!racing) return;
    const nextIdx = myEntries.length;
    const targetItemId = activeReplay?.events[nextIdx]?.item_id ?? `item-${nextIdx + 1}`;
    const stepElapsed = Math.max(100, elapsedMs - lastStepAtRef.current);
    lastStepAtRef.current = elapsedMs;
    const nextEntries: GhostTimelineEntry[] = [
      ...myEntries,
      {
        item_id: targetItemId,
        elapsed_ms: stepElapsed,
        is_correct: isCorrect,
      },
    ];
    setMyEntries(nextEntries);
    if (activeReplay && nextEntries.length >= activeReplay.total_count) {
      saveRunMutation.mutate(nextEntries);
    }
  }

  function finishRace() {
    if (myEntries.length === 0) {
      setRacing(false);
      return;
    }
    saveRunMutation.mutate(myEntries);
  }

  return (
    <div
      className="grid gap-4"
      data-testid="ghost-race-panel"
      data-reduced-motion={reducedMotion ? "true" : "false"}
    >
      <Card padding="md" className="grid gap-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="grid gap-1">
            <h2 className="text-title font-semibold text-fg-primary">{copy.title}</h2>
            <p className="text-ui text-fg-secondary">{copy.subtitle}</p>
          </div>
          <SegmentedControl
            value={mode}
            onValueChange={(next) => {
              onClearExternalReplay?.();
              setMode(next);
            }}
            aria-label={copy.title}
            options={[
              { value: "last_week", label: copy.modeLastWeek },
              { value: "personal_best", label: copy.modePersonalBest },
            ]}
          />
        </div>

        <div className="grid gap-3 sm:grid-cols-[1fr_auto] sm:items-end">
          <Field label={copy.selectSet}>
            <TextInput
              value={activeSetKey}
              onChange={(event) => {
                onClearExternalReplay?.();
                setItemSetKey(event.target.value);
              }}
              aria-label={copy.selectSet}
            />
          </Field>
          <div className="flex flex-wrap items-center gap-2">
            {availableSetKeys.slice(0, 4).map((key) => (
              <Button
                key={key}
                size="sm"
                variant={activeSetKey === key ? "primary" : "secondary"}
                onClick={() => {
                  onClearExternalReplay?.();
                  setItemSetKey(key);
                }}
              >
                {key}
              </Button>
            ))}
            <Button
              size="sm"
              variant="ghost"
              onClick={() => void runsQuery.refetch()}
              aria-label={commonCopy.refresh}
            >
              <RefreshCw size={14} aria-hidden="true" />
            </Button>
          </div>
        </div>

        {lastSavedRun?.is_personal_best ? (
          <div
            data-personal-best="true"
            className="cs-pb-highlight flex flex-wrap items-center justify-between gap-2 rounded-md px-3.5 py-2.5 text-ui text-ok-text"
          >
            <span className="inline-flex items-center gap-2 font-semibold">
              <Award size={16} aria-hidden="true" />
              <span>{copy.pbBadge}</span>
            </span>
            <span>
              {copy.accuracy.replace("{pct}", String(Math.round(lastSavedRun.accuracy * 100)))} ·{" "}
              {copy.elapsed.replace("{sec}", String((lastSavedRun.total_ms / 1000).toFixed(1)))}
            </span>
          </div>
        ) : null}

        <div className="grid gap-3 rounded-md border border-line-subtle bg-surface-page p-4">
          <div className="flex flex-wrap items-center justify-between gap-2 text-ui">
            <span className="inline-flex items-center gap-1.5 font-medium text-fg-primary">
              <Clock size={15} aria-hidden="true" />
              <span>{copy.elapsed.replace("{sec}", (elapsedMs / 1000).toFixed(1))}</span>
            </span>
            {activeReplay ? (
              <Badge tone={isAhead ? "ok" : "warn"}>
                {isAhead ? copy.ahead : copy.behind}
              </Badge>
            ) : null}
          </div>

          <div className="grid gap-1.5">
            <div className="flex items-center justify-between text-caption text-fg-secondary">
              <span>{copy.yourProgress}</span>
              <span>
                {myEntries.length} / {totalItems} ({myCorrectCount})
              </span>
            </div>
            <div className="cs-ghost-track" role="progressbar" aria-valuenow={Math.round(myRatio * 100)} aria-valuemin={0} aria-valuemax={100}>
              <div className="cs-ghost-fill" style={{ width: `${Math.round(myRatio * 100)}%` }} />
            </div>
          </div>

          <div className="grid gap-1.5">
            <div className="flex items-center justify-between text-caption text-fg-secondary">
              <span className="inline-flex items-center gap-1.5">
                <span>{copy.ghostProgress}</span>
                {activeReplay?.is_personal_best ? (
                  <Badge tone="ok" data-personal-best="true">
                    {copy.pbBadge}
                  </Badge>
                ) : null}
              </span>
              <span>
                {activeReplay
                  ? `${ghostSnapshot.completedCount} / ${activeReplay.total_count} · ${formatDurationMs(activeReplay.total_ms)}`
                  : "—"}
              </span>
            </div>
            <div className="cs-ghost-track" data-testid="ghost-progress-track">
              <div
                className="cs-ghost-fill-peer"
                style={{ width: `${Math.round(ghostSnapshot.progressRatio * 100)}%` }}
              />
              {activeReplay?.events.map((ev) => {
                const pct = activeReplay.total_ms > 0
                  ? Math.min(100, Math.round((ev.offset_ms / activeReplay.total_ms) * 100))
                  : 0;
                return (
                  <span
                    key={`${ev.index}-${ev.item_id}`}
                    className="cs-ghost-marker"
                    style={{ left: `${pct}%` }}
                    title={`${ev.item_id} · ${formatDurationMs(ev.offset_ms)}`}
                  />
                );
              })}
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2 pt-1">
            {!racing ? (
              <Button variant="primary" onClick={startRace}>
                <Play size={14} aria-hidden="true" />
                <span>{copy.start}</span>
              </Button>
            ) : (
              <>
                <Button variant="primary" onClick={() => recordStep(true)}>
                  <CheckCircle2 size={14} aria-hidden="true" />
                  <span>+1 ✓</span>
                </Button>
                <Button variant="secondary" onClick={() => recordStep(false)}>
                  <XCircle size={14} aria-hidden="true" />
                  <span>+1 ✗</span>
                </Button>
                <Button
                  variant="ghost"
                  pending={saveRunMutation.isPending}
                  onClick={finishRace}
                >
                  <Square size={14} aria-hidden="true" />
                  <span>{copy.finish}</span>
                </Button>
              </>
            )}
          </div>
        </div>

        {activeReplay ? (
          <div className="grid gap-2" data-testid="ghost-timeline">
            <div className="flex flex-wrap items-center justify-between gap-2 text-caption text-fg-secondary">
              <span>{activeReplay.item_set_key}</span>
              <span>
                {copy.accuracy.replace(
                  "{pct}",
                  String(
                    activeReplay.total_count > 0
                      ? Math.round((activeReplay.correct_count / activeReplay.total_count) * 100)
                      : 0,
                  ),
                )}{" "}
                · {formatDurationMs(activeReplay.total_ms)}
              </span>
            </div>
            <ol className="grid gap-1.5 sm:grid-cols-2">
              {activeReplay.events.map((ev) => (
                <li
                  key={`${ev.index}-${ev.item_id}`}
                  data-ghost-event="true"
                  className="flex items-center justify-between gap-2 rounded-md border border-line-subtle bg-surface-card px-3 py-2 text-caption"
                >
                  <span className="inline-flex items-center gap-1.5 font-medium text-fg-primary">
                    {ev.is_correct ? (
                      <CheckCircle2 size={14} className="text-ok" aria-hidden="true" />
                    ) : (
                      <XCircle size={14} className="text-retry" aria-hidden="true" />
                    )}
                    <span>#{ev.index + 1} · {ev.item_id}</span>
                  </span>
                  <span className="font-mono text-fg-secondary">
                    +{formatDurationMs(ev.elapsed_ms)} ({formatDurationMs(ev.offset_ms)})
                  </span>
                </li>
              ))}
            </ol>
          </div>
        ) : (
          <EmptyState title={copy.empty} />
        )}
      </Card>

      {(runsQuery.data?.length ?? 0) > 0 ? (
        <Card padding="md" className="grid gap-3">
          <h3 className="text-ui font-semibold text-fg-primary">{copy.historyTitle}</h3>
          <ul className="grid gap-2">
            {runsQuery.data!.slice(0, 8).map((run) => (
              <li
                key={run.id}
                data-personal-best={run.is_personal_best ? "true" : undefined}
                className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-line-subtle bg-surface-page px-3 py-2 text-ui"
              >
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-medium text-fg-primary">{run.item_set_key}</span>
                  {run.is_personal_best ? (
                    <Badge tone="ok" data-personal-best="true">
                      {copy.pbBadge}
                    </Badge>
                  ) : null}
                </div>
                <div className="flex items-center gap-3 text-caption text-fg-secondary">
                  <span>{formatPercent(run.accuracy)}</span>
                  <span>{formatDurationMs(run.total_ms)}</span>
                </div>
              </li>
            ))}
          </ul>
        </Card>
      ) : null}
    </div>
  );
}
