import { useEffect, useRef } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useLocation, useNavigate } from "react-router";
import type { TutorVideoBoxHandle } from "@companion-space/avatar-engine/video-box";
import { LessonText } from "@companion-space/board";
import { classroomErrorMessage, type Character } from "../../app/api";
import t from "../../locales/zh-CN.json";
import {
  ArrowLeft,
  ArrowRight,
  Badge,
  Button,
  Card,
  Check,
  Clock,
  Copy,
  Download,
  Play,
  RotateCcw,
  Sparkles,
  TutorAvatar,
} from "../../ui";
import { ExportImageButton } from "../../ui/export-image-button";
import { useCopy } from "../../ui/use-copy";
import { TeacherPreview } from "../characters/teacher-preview";
import { resolveCharacterStill } from "../characters/video-config";
import { isLessonItem, isTimedPracticeItem, planItemDisplayTitle } from "../plan/item-kind";
import { PlanDiffList, summarizePlanDiff } from "../plan/plan-diff";
import { masteryLabel } from "../plan/why-sentence";
import type { PlanDiff } from "../learner/api";
import { boardMarkdown, type Block } from "./board";
import { BoardBlock } from "./board-block";
import { createPointPlanItem, fetchLessonRecapSummary, resumeLesson } from "./lesson-api";
import { PageBelief, PageNext } from "../onepage/page-recap";

const copy = t.classroom;
const recapCopy = t.recapView;
const recapG4 = t.recapG4;
const focusCopy = t.focus;
const dateFmt = new Intl.DateTimeFormat("zh-CN", { month: "short", day: "numeric" });

function downloadBoardMarkdown(title: string, board: Block[]) {
  const md = boardMarkdown(board);
  const blob = new Blob([`# ${title}\n\n${md}\n`], { type: "text/markdown;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = `${title || "board"}.md`;
  anchor.click();
  URL.revokeObjectURL(url);
}

export interface RecapFocusSummary {
  away_count?: number;
  away_seconds?: number;
  drift_count?: number;
  micro_checks_count?: number;
}

export interface RecapViewProps {
  lessonId: string;
  courseId: string;
  title: string;
  summary?: string;
  board: Block[];
  teacher?: Character | null;
  focusSummary?: RecapFocusSummary | null;
  onResumed?: () => void;
}

function buildRecapPlainSummary(params: {
  title: string;
  minutes: number | null;
  summary: string;
  masteredNames: string[];
  nextTitle?: string;
}): string {
  const lines = [`[${recapG4.heading}] ${params.title}`];
  if (params.minutes) {
    lines.push(recapCopy.duration.replace("{min}", String(params.minutes)));
  }
  if (params.masteredNames.length > 0) {
    lines.push(`${t.today.masteryMastered}: ${params.masteredNames.join(" / ")}`);
  }
  if (params.summary) {
    lines.push(`${recapCopy.teacherSummary}: ${params.summary}`);
  }
  if (params.nextTitle) {
    lines.push(recapCopy.nextLesson.replace("{title}", params.nextTitle));
  }
  return lines.join("\n");
}

export function RecapView({
  lessonId,
  courseId,
  title,
  summary,
  board,
  teacher,
  focusSummary,
  onResumed,
}: RecapViewProps) {
  const navigate = useNavigate();
  const location = useLocation();
  const queries = useQueryClient();
  const celebrateRef = useRef<TutorVideoBoxHandle>(null);
  const celebratedRef = useRef(false);
  const posterRef = useRef<HTMLDivElement>(null);
  const { copied: copiedSummary, copy: copySummary } = useCopy();

  const detail = useQuery({
    queryKey: ["lesson-recap-summary", lessonId],
    queryFn: () => fetchLessonRecapSummary(lessonId),
    enabled: Boolean(lessonId),
  });

  const reteach = useMutation({
    mutationFn: (kpId: string) => createPointPlanItem(courseId, kpId),
    onSuccess: (created) => navigate(`/plan-items/${created.plan_item_id}/lesson`),
  });

  const resume = useMutation({
    mutationFn: () => resumeLesson(lessonId),
    onSuccess: () => {
      void queries.invalidateQueries({ queryKey: ["lesson-recap-summary", lessonId] });
      if (onResumed) {
        onResumed();
        return;
      }
      const target = `/lessons/${encodeURIComponent(lessonId)}`;
      if (location.pathname === target || location.pathname === `/lessons/${lessonId}`) {
        window.location.reload();
      } else {
        void navigate(target, { replace: true });
      }
    },
  });

  const data = detail.data;
  const abandoned = Boolean(data?.abandoned);
  const hasCelebrateClip = Boolean(teacher?.video_avatar?.loop_pack?.clips?.react_celebrate);
  const recapStill = resolveCharacterStill(teacher, "recap");

  useEffect(() => {
    if (!teacher || abandoned || celebratedRef.current || !hasCelebrateClip) return;
    celebratedRef.current = true;
    const timer = window.setTimeout(() => {
      celebrateRef.current?.triggerOneShot("celebrate", 1);
    }, 120);
    return () => window.clearTimeout(timer);
  }, [abandoned, hasCelebrateClip, teacher]);

  const minutes = data ? Math.max(1, Math.round((data.stats.active_ms || 0) / 60_000)) : null;
  const finishedDate = data?.finished_at ? dateFmt.format(new Date(data.finished_at)) : null;
  const displaySummary = (summary && summary.trim()) || data?.summary || "";

  const extraRecord = data as unknown as Record<string, unknown> | undefined;
  const resolvedFocus: RecapFocusSummary | null =
    focusSummary ??
    (extraRecord && typeof extraRecord.focus_summary === "object" && extraRecord.focus_summary !== null
      ? (extraRecord.focus_summary as RecapFocusSummary)
      : null);

  const masteredEntries = (data?.mastery_changes ?? []).filter((entry) => entry.status === "mastered");

  const adaptLine = data
    ? data.stats.style_switches > 0 && data.stats.backfill_count > 0
      ? recapCopy.adaptBoth
          .replace("{switches}", String(data.stats.style_switches))
          .replace("{backfills}", String(data.stats.backfill_count))
      : data.stats.style_switches > 0
        ? recapCopy.adaptSwitchOnly.replace("{switches}", String(data.stats.style_switches))
        : data.stats.backfill_count > 0
          ? recapCopy.adaptBackfillOnly.replace("{backfills}", String(data.stats.backfill_count))
          : ""
    : "";

  const nextItem = data?.next ?? null;
  const nextHref = nextItem
    ? isLessonItem(nextItem.kind)
      ? nextItem.lesson_id
        ? `/lessons/${nextItem.lesson_id}`
        : `/plan-items/${nextItem.id}/lesson`
      : isTimedPracticeItem(nextItem.kind)
        ? `/plan-items/${nextItem.id}/practice`
        : `/courses/${courseId}/plan`
    : null;

  const handleCopySummary = async () => {
    const plain = buildRecapPlainSummary({
      title,
      minutes,
      summary: displaySummary,
      masteredNames: masteredEntries.map((e) => e.kp_name),
      nextTitle: nextItem ? planItemDisplayTitle(nextItem) : undefined,
    });
    await copySummary(plain);
  };

  const hasFocusMetrics = Boolean(
    resolvedFocus &&
      ((resolvedFocus.away_count ?? 0) > 0 ||
        (resolvedFocus.drift_count ?? 0) > 0 ||
        (resolvedFocus.micro_checks_count ?? 0) > 0 ||
        (resolvedFocus.away_seconds ?? 0) > 0),
  );

  return (
    <div
      data-surface="desk"
      data-phase="ended"
      data-testid="lesson-recap"
      className="min-h-dvh bg-surface-page text-fg-primary"
    >
      <header className="sticky top-0 z-sticky border-b border-line-subtle bg-surface-card/95 pt-[env(safe-area-inset-top)] backdrop-blur-sm">
        <div className="mx-auto flex h-14 max-w-[880px] items-center justify-between gap-4 px-4 sm:px-6">
          <Link
            to="/"
            className="inline-flex min-h-11 items-center gap-1.5 text-ui font-medium text-fg-secondary hover:text-fg-primary"
          >
            <ArrowLeft size={16} aria-hidden="true" />
            <span>{t.app.backToday}</span>
          </Link>
          <span className="truncate text-caption text-fg-tertiary">{title}</span>
        </div>
      </header>

      <main
        id="main"
        className="mx-auto grid max-w-[880px] gap-5 px-4 pb-[max(2.5rem,env(safe-area-inset-bottom))] pt-6 sm:px-6 sm:py-8"
      >
        {/* Exportable Post-Lesson Battle Report Poster */}
        <div
          ref={posterRef}
          data-testid="recap-poster-card"
          className="grid gap-5 rounded-xl border border-line-subtle bg-surface-card p-5 shadow-2 sm:p-6"
        >
          {/* Peak Highlight Banner + Uncropped Tutor Portrait */}
          <div className="flex flex-wrap items-center gap-4 rounded-lg bg-accent-soft/45 p-4 sm:gap-5">
            {teacher ? (
              !abandoned && hasCelebrateClip ? (
                <div className="h-36 w-28 shrink-0 overflow-hidden rounded-xl border border-line-subtle bg-surface-sunken shadow-1">
                  <TeacherPreview
                    character={teacher}
                    situation="ended"
                    emotion="cheerful"
                    videoRef={celebrateRef}
                  />
                </div>
              ) : recapStill.url ? (
                <div
                  data-testid="recap-portrait-frame"
                  className="h-36 w-28 shrink-0 overflow-hidden rounded-xl border border-line-subtle bg-surface-sunken shadow-1"
                >
                  <img
                    src={recapStill.url}
                    alt={teacher.name}
                    className="h-full w-full object-cover object-[50%_20%]"
                  />
                </div>
              ) : (
                <TutorAvatar
                  src={recapStill.url}
                  still={recapStill.still}
                  name={teacher.name}
                  size="xl"
                />
              )
            ) : null}

            <div className="grid min-w-0 flex-1 gap-2">
              <div className="flex flex-wrap items-center gap-2">
                <span className="inline-flex items-center gap-1 rounded-full bg-surface-card px-2.5 py-0.5 text-caption font-semibold text-accent-strong shadow-1">
                  <Sparkles size={13} aria-hidden="true" />
                  <span>{abandoned ? recapCopy.abandonedTitle : recapG4.heading}</span>
                </span>
                {!abandoned ? (
                  <Badge tone="ok">{recapG4.deterministicBadge}</Badge>
                ) : null}
              </div>

              <h1 className="text-display font-semibold text-fg-primary">{title}</h1>

              {finishedDate || minutes ? (
                <p className="text-ui text-fg-secondary">
                  {[
                    finishedDate,
                    minutes ? recapCopy.duration.replace("{min}", String(minutes)) : null,
                  ]
                    .filter(Boolean)
                    .join(" · ")}
                </p>
              ) : null}

              {!abandoned && masteredEntries.length > 0 ? (
                <div className="flex flex-wrap gap-1.5 pt-0.5">
                  {masteredEntries.map((entry) => (
                    <Badge key={entry.kp_id} tone="ok">
                      {entry.kp_name}
                    </Badge>
                  ))}
                </div>
              ) : null}
            </div>
          </div>

          {!abandoned ? (
            <>
              <PageBelief believed={data?.believed} ownWords={data?.own_words} />
              {/* B2 Stats */}
              {data ? (
                <section
                  className="grid gap-3 rounded-lg border border-line-subtle bg-surface-page p-4"
                  data-testid="recap-stats"
                >
                  <h2 className="text-title font-semibold text-fg-primary">
                    {recapCopy.achievedTitle}
                  </h2>
                  <div className="flex flex-wrap gap-2">
                    {data.stats.keypoints_total > 0 ? (
                      <Badge tone="accent">
                        {recapCopy.keypoints
                          .replace("{done}", String(data.stats.keypoints_done))
                          .replace("{total}", String(data.stats.keypoints_total))}
                      </Badge>
                    ) : null}
                    {data.stats.correct_count > 0 ? (
                      <Badge tone="ok">
                        {recapCopy.correct.replace("{count}", String(data.stats.correct_count))}
                      </Badge>
                    ) : null}
                    {data.stats.correct_with_hint_count > 0 ? (
                      <Badge tone="neutral">
                        {recapCopy.correctHint.replace(
                          "{count}",
                          String(data.stats.correct_with_hint_count),
                        )}
                      </Badge>
                    ) : null}
                    {data.stats.revealed_count > 0 ? (
                      <Badge tone="warn">
                        {recapCopy.revealed.replace("{count}", String(data.stats.revealed_count))}
                      </Badge>
                    ) : null}
                  </div>
                  {adaptLine ? <p className="text-ui text-fg-secondary">{adaptLine}</p> : null}
                </section>
              ) : null}

              {/* Handwritten-style Tutor Annotation Card */}
              {displaySummary ? (
                <section
                  data-testid="recap-tutor-note"
                  className="grid gap-2.5 rounded-lg border border-line-subtle border-l-4 border-l-accent bg-surface-page p-4"
                >
                  <h2 className="text-title font-semibold text-fg-primary">
                    {recapCopy.teacherSummary}
                  </h2>
                  <div
                    className="prose-like text-body leading-relaxed text-fg-primary"
                    style={{ fontFamily: "var(--font-handwriting)" }}
                  >
                    <LessonText source={displaySummary} />
                  </div>
                </section>
              ) : null}

              {/* Focus Aggregate Summary (if present) */}
              {hasFocusMetrics && resolvedFocus ? (
                <section
                  data-testid="recap-focus-summary"
                  className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-line-subtle bg-surface-sunken/70 px-4 py-3 text-caption text-fg-secondary"
                >
                  <span className="inline-flex items-center gap-1.5 font-semibold text-fg-primary">
                    <Clock size={14} aria-hidden="true" />
                    <span>{focusCopy.growthTitle}</span>
                  </span>
                  <div className="flex flex-wrap items-center gap-3 tabular-nums">
                    <span>
                      {t.focus.heading}: {resolvedFocus.away_count ?? 0} /{" "}
                      {Math.round(resolvedFocus.away_seconds ?? 0)}s
                    </span>
                    {typeof resolvedFocus.drift_count === "number" ? (
                      <span>· {resolvedFocus.drift_count}</span>
                    ) : null}
                  </div>
                </section>
              ) : null}

              {/* Next-Lesson Cliffhanger Teaser */}
              {nextItem ? (
                <div
                  data-testid="recap-cliffhanger"
                  className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-dashed border-accent/50 bg-accent-soft/30 px-4 py-3"
                >
                  <div className="grid gap-0.5">
                    <span className="text-caption font-semibold text-accent-strong">
                      {recapCopy.nextTitle}
                    </span>
                    <span className="text-ui font-medium text-fg-primary">
                      {recapCopy.nextLesson.replace("{title}", planItemDisplayTitle(nextItem))}
                    </span>
                  </div>
                  <ArrowRight size={16} className="text-accent-strong" aria-hidden="true" />
                </div>
              ) : null}
            </>
          ) : null}
        </div>

        {/* Poster Export & Copy Action Bar */}
        {!abandoned ? (
          <div className="flex flex-wrap items-center gap-2.5" data-testid="recap-export-bar">
            <ExportImageButton
              targetRef={posterRef}
              filename={`recap-${lessonId}.png`}
              label={recapG4.exportCard}
              size="sm"
            />
            <Button
              type="button"
              variant="secondary"
              size="sm"
              data-testid="recap-copy-summary"
              leftIcon={
                copiedSummary ? (
                  <Check size={14} aria-hidden="true" />
                ) : (
                  <Copy size={14} aria-hidden="true" />
                )
              }
              onClick={() => void handleCopySummary()}
            >
              {copiedSummary ? t.compete.challenges.copied : copy.recap}
            </Button>
          </div>
        ) : null}

        {abandoned ? (
          <Card padding="lg" className="grid gap-4">
            <p className="text-body text-fg-secondary">{recapCopy.abandonedHint}</p>
            <div className="flex flex-wrap items-center gap-3">
              <Button variant="primary" pending={resume.isPending} onClick={() => resume.mutate()}>
                {recapCopy.resumeThis}
              </Button>
              <Link className="button quiet" to={`/courses/${courseId}`}>
                {copy.back}
              </Link>
            </div>
            {resume.isError ? (
              <p role="alert" className="text-ui text-danger-text">
                {classroomErrorMessage(resume.error, copy.actionError)}
              </p>
            ) : null}
          </Card>
        ) : (
          <>
            {/* Mastery Changes */}
            {data?.mastery_changes && data.mastery_changes.length > 0 ? (
              <Card padding="lg" className="grid gap-3" data-testid="recap-mastery">
                <h2 className="text-title font-semibold text-fg-primary">
                  {recapCopy.masteryChanges}
                </h2>
                <ul className="grid gap-2.5">
                  {data.mastery_changes.map((entry) => {
                    const shaky = entry.status !== "mastered";
                    return (
                      <li
                        key={entry.kp_id}
                        className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-line-subtle bg-surface-page px-3.5 py-2.5"
                      >
                        <div className="grid gap-0.5">
                          <strong className="text-ui font-medium text-fg-primary">
                            {entry.kp_name}
                          </strong>
                          <span className="text-caption text-fg-secondary">
                            {masteryLabel(entry.p_before)} → {masteryLabel(entry.p_after)} (
                            {Math.round(entry.p_before * 100)}% → {Math.round(entry.p_after * 100)}%)
                          </span>
                        </div>
                        {shaky ? (
                          <Button
                            variant="ghost"
                            size="sm"
                            pending={reteach.isPending}
                            leftIcon={<RotateCcw size={14} aria-hidden="true" />}
                            onClick={() => reteach.mutate(entry.kp_id)}
                          >
                            {recapCopy.reteach}
                          </Button>
                        ) : (
                          <Badge tone="ok">{t.today.masteryMastered}</Badge>
                        )}
                      </li>
                    );
                  })}
                </ul>
              </Card>
            ) : null}

            {/* Next Actions */}
            <Card padding="lg" className="grid gap-4">
              <h2 className="text-title font-semibold text-fg-primary">{recapCopy.nextTitle}</h2>
              {data?.plan_change?.changed ? (
                <div className="grid gap-1.5 rounded-md bg-accent-soft/50 px-3.5 py-2.5 text-ui text-fg-primary">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span>
                      {recapCopy.planAdjusted}
                      {summarizePlanDiff(data.plan_change.diff as PlanDiff | null | undefined)
                        ? `：${summarizePlanDiff(data.plan_change.diff as PlanDiff | null | undefined)}`
                        : ""}
                    </span>
                    <Link
                      className="font-medium text-accent-strong hover:underline"
                      to={`/courses/${courseId}/plan`}
                    >
                      {recapCopy.viewPlan}
                    </Link>
                  </div>
                  <PlanDiffList diff={data.plan_change.diff as PlanDiff | null | undefined} compact />
                </div>
              ) : null}
              <div className="grid gap-2.5 sm:flex sm:flex-wrap sm:items-center sm:gap-3">
                {data?.page_lesson_id ? (
                  <PageNext pageLessonId={data.page_lesson_id} />
                ) : nextItem && nextHref ? (
                  <Link className="button primary min-h-11 justify-center" to={nextHref}>
                    <Play size={15} aria-hidden="true" />
                    <span>
                      {recapCopy.nextLesson.replace("{title}", planItemDisplayTitle(nextItem))}
                    </span>
                  </Link>
                ) : (
                  <Link className="button primary min-h-11 justify-center" to={`/courses/${courseId}`}>
                    <span>{copy.back}</span>
                    <ArrowRight size={15} aria-hidden="true" />
                  </Link>
                )}

                {typeof data?.review_cards_created === "number" && data.review_cards_created > 0 ? (
                  <Link
                    className="button quiet min-h-11 justify-center"
                    to={`/courses/${courseId}/review`}
                  >
                    {recapCopy.newReviewCards.replace("{count}", String(data.review_cards_created))}
                  </Link>
                ) : null}

                <Link
                  className="button quiet min-h-11 justify-center"
                  to={`/lessons/${lessonId}/history`}
                >
                  {t.history.replay}
                </Link>
                {nextItem ? (
                  <Link className="button quiet min-h-11 justify-center" to={`/courses/${courseId}`}>
                    {copy.back}
                  </Link>
                ) : null}
              </div>
            </Card>
          </>
        )}

        {/* Board Notes */}
        {board.length > 0 ? (
          <Card padding="md">
            <details className="grid gap-3">
              <summary className="flex cursor-pointer items-center justify-between gap-2 text-ui font-semibold text-fg-primary select-none">
                <span>{recapCopy.boardNotes}</span>
                <Button
                  variant="ghost"
                  size="sm"
                  leftIcon={<Download size={14} aria-hidden="true" />}
                  onClick={(event) => {
                    event.preventDefault();
                    downloadBoardMarkdown(title, board);
                  }}
                >
                  {recapCopy.downloadBoard}
                </Button>
              </summary>
              <div className="grid gap-4 pt-3">
                {board.map((block) => (
                  <BoardBlock key={block.id} block={block} />
                ))}
              </div>
            </details>
          </Card>
        ) : null}
      </main>
    </div>
  );
}
