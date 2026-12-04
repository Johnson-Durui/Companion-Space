import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, Navigate, useNavigate } from "react-router";
import clsx from "clsx";
import type { TutorVideoBoxHandle } from "@companion-space/avatar-engine/video-box";
import { LessonText } from "@companion-space/board";
import {
  charactersKey,
  fetchCharacters,
  fetchSettings,
  settingsKey,
} from "../../app/api";
import { Loading, Problem } from "../../app/ui";
import {
  ArrowRight,
  Award,
  Badge,
  BookOpen,
  Button,
  Calendar,
  Card,
  CheckCircle2,
  Clock,
  Compass,
  FileUp,
  Flame,
  Layers,
  MasteryBar,
  Play,
  RotateCcw,
  Sparkles,
  Target,
  Volume2,
  VolumeX,
  WeightBar,
  Zap,
  toast,
} from "../../ui";
import t from "../../locales/zh-CN.json";
import { applyAudienceTheme } from "../../styles/tutor-themes";
import {
  fetchOptionalFocusGrowth,
  fetchOptionalFreshStart,
  getCourseSprint,
  sprintKeys,
  toggleCourseSprint,
  type ExtendedCourseDashboard,
  type SprintChecklistItem,
} from "../analysis/api";
import { TeacherPreview } from "../characters/teacher-preview";
import { normalizeWordTimingStartMs, resolveCharacterStill } from "../characters/video-config";
import { fetchLesson } from "../classroom/lesson-api";
import { courseKeys, listCourseDashboard, listCourses } from "../courses/api";
import { resolveCoursePrimaryAction } from "../courses/journey-helpers";
import type { Course, CourseDashboard } from "../courses/types";
import { getLearnerProfile, learnerKeys } from "../learner/api";
import { resolveLearnerNickname } from "../learner/nickname";
import { listDueSpecialtyFollowups, specialtyFollowupLink, specialtyKeys } from "../specialties/api";
import { buildPlanWhySentence, masteryLabel, masteryLevel, weightLabel } from "../plan/why-sentence";
import { fetchLearnerWeekSummary, progressKeys } from "../progress/api";
import { fetchSample, sampleKey } from "../replay/sample-api";
import { getReview, reviewKey, type ReviewCard } from "../review/api";
import { ReviewCardContext, ReviewVariantBadge } from "../review/card-context";
import { ConnectWizardDialog } from "../settings/connect-wizard";
import { useReadiness } from "../settings/use-readiness";
import { tutorGreeting, tutorLine } from "../tutors/use-active-tutor";
import {
  FestivalBanner,
  FocusGrowthWidget,
  TutorPeek,
  TutorRoomBackdrop,
  resolveTimeOfDay,
} from "../visuals";
import { useTutorSpeech } from "../voice/use-tutor-speech";

const copy = t.today;
const sprintCopy = t.sprint;
const trackCopy = t.tracks;

function timePeriodKey(): "morning" | "afternoon" | "evening" {
  const hour = new Date().getHours();
  if (hour < 12) return "morning";
  if (hour < 18) return "afternoon";
  return "evening";
}

function timePeriodGreeting(): string {
  const key = timePeriodKey();
  return copy[key];
}

function sortByExamDate(
  entries: Array<{ course: Course; summary?: ExtendedCourseDashboard }>,
): Array<{ course: Course; summary?: ExtendedCourseDashboard }> {
  return [...entries].sort((a, b) => {
    const aDays = a.summary?.effective_remaining_days ?? a.summary?.remaining_days;
    const bDays = b.summary?.effective_remaining_days ?? b.summary?.remaining_days;
    if (aDays != null && bDays != null) return aDays - bDays;
    if (aDays != null) return -1;
    if (bDays != null) return 1;
    const aHasToday = Boolean(a.summary?.today_lesson);
    const bHasToday = Boolean(b.summary?.today_lesson);
    if (aHasToday !== bHasToday) return aHasToday ? -1 : 1;
    return 0;
  });
}

const todayDateFmt = new Intl.DateTimeFormat("zh-CN", {
  month: "short",
  day: "numeric",
  weekday: "short",
});

function weekdayShortLabel(isoDate: string): string {
  const parsed = new Date(`${isoDate}T00:00:00`);
  if (Number.isNaN(parsed.getTime())) return "";
  const idx = (parsed.getDay() + 6) % 7;
  return t.richUi.weekDaysShort[idx] ?? "";
}

function sprintStepLabel(item: SprintChecklistItem): string {
  if (item.kind === "due_review") return sprintCopy.steps.due_reviews;
  if (item.kind === "mistake_redo") return sprintCopy.steps.high_freq_mistakes;
  if (item.kind === "timed_practice") return sprintCopy.steps.timed_practice;
  return item.kp_name ? `${sprintCopy.steps.focus_review} · ${item.kp_name}` : sprintCopy.steps.focus_review;
}

function WhyBarsRow({ entry }: { entry: NonNullable<CourseDashboard["today_lesson_why"]>[number] }) {
  return (
    <div className="grid gap-3 rounded-lg border border-line-subtle/90 bg-surface-sunken/55 p-3.5 text-ui text-fg-secondary">
      <div className="flex items-center gap-2 text-caption font-semibold text-fg-secondary">
        <span className="inline-flex h-5 w-5 items-center justify-center rounded-sm bg-accent-soft text-accent-strong">
          <Compass size={13} aria-hidden="true" />
        </span>
        <span>{t.richUi.whyHeader}</span>
      </div>
      <div className="grid gap-2.5 sm:grid-cols-[auto_auto_1fr] sm:items-center sm:gap-x-6">
        <WeightBar
          weight={entry.weight}
          label={copy.weightLabel}
          valueText={weightLabel(entry.weight)}
        />
        <MasteryBar
          probability={entry.mastery}
          status={masteryLevel(entry.mastery)}
          label={copy.masteryLabel}
          valueText={masteryLabel(entry.mastery)}
        />
        <p className="text-ui font-medium text-fg-primary">{buildPlanWhySentence(entry)}</p>
      </div>
    </div>
  );
}

function TodayDueReviewPreview({
  courseId,
  courseName,
  cards,
  showStartLink = false,
}: {
  courseId: string;
  courseName?: string;
  cards: ReviewCard[];
  showStartLink?: boolean;
}) {
  if (cards.length === 0) return null;
  return (
    <div
      data-testid="today-due-review-preview"
      className="grid min-w-0 gap-2.5 rounded-lg border border-line-subtle bg-surface-page/80 p-3.5"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2 text-caption font-semibold text-fg-secondary">
          <span>{copy.dueReviewPreviewTitle}</span>
          {courseName ? <Badge tone="neutral">{courseName}</Badge> : null}
        </div>
        {showStartLink ? (
          <Link
            className="text-caption font-semibold text-accent-strong hover:underline"
            to={`/courses/${courseId}/review/session`}
            data-testid="today-preview-start-review"
          >
            {copy.startReviewNow}
          </Link>
        ) : null}
      </div>
      <ul className="grid min-w-0 gap-2">
        {cards.map((card) => (
          <li
            key={card.id}
            data-testid="today-due-review-item"
            className="grid min-w-0 gap-2 rounded-md border border-line-subtle bg-surface-card p-3"
          >
            {card.kp_name || card.is_variant ? (
              <div className="flex flex-wrap items-center gap-1.5">
                {card.kp_name ? <Badge tone="neutral">{card.kp_name}</Badge> : null}
                <ReviewVariantBadge isVariant={card.is_variant} />
              </div>
            ) : null}
            <div className="line-clamp-2 break-words text-ui font-medium text-fg-primary [&_p]:m-0">
              <LessonText source={card.item?.stem || card.front} />
            </div>
            <ReviewCardContext card={card} compact />
          </li>
        ))}
      </ul>
    </div>
  );
}

export default function TodayPage() {
  const navigate = useNavigate();
  const queries = useQueryClient();
  const [connectOpen, setConnectOpen] = useState(false);
  const settings = useQuery({ queryKey: settingsKey, queryFn: fetchSettings });
  const courses = useQuery({ queryKey: courseKeys.all, queryFn: listCourses });
  const dashboard = useQuery({
    queryKey: courseKeys.dashboard,
    queryFn: () => listCourseDashboard() as Promise<ExtendedCourseDashboard[]>,
  });
  const followups = useQuery({ queryKey: specialtyKeys.dueFollowups, queryFn: listDueSpecialtyFollowups });
  const characters = useQuery({ queryKey: charactersKey, queryFn: fetchCharacters });
  const profile = useQuery({ queryKey: learnerKeys.profile, queryFn: getLearnerProfile });
  const weekSummary = useQuery({ queryKey: progressKeys.weekSummary, queryFn: fetchLearnerWeekSummary });
  const sample = useQuery({ queryKey: sampleKey, queryFn: fetchSample, staleTime: Infinity });
  const freshStart = useQuery({
    queryKey: ["rewards", "fresh-start"],
    queryFn: fetchOptionalFreshStart,
    staleTime: 5 * 60_000,
    retry: false,
  });
  const readiness = useReadiness();
  const speech = useTutorSpeech();
  const teacherVideoRef = useRef<TutorVideoBoxHandle>(null);
  const [speakSeq, setSpeakSeq] = useState(1);

  useEffect(() => {
    applyAudienceTheme(profile.data?.theme_band ?? null);
  }, [profile.data?.theme_band]);

  const summaryByCourse = new Map((dashboard.data ?? []).map((entry) => [entry.course_id, entry]));
  const combined = (courses.data ?? []).map((course) => ({
    course,
    summary: summaryByCourse.get(course.id),
  }));
  const plannedCourses = sortByExamDate(combined.filter((entry) => entry.summary?.has_plan));
  const primaryEntry = plannedCourses.find((entry) => entry.summary?.today_lesson?.status === "active")
    ?? plannedCourses[0] ?? null;
  const primaryCourseId = primaryEntry?.course.id ?? courses.data?.[0]?.id ?? "";
  const dueReviewEntry =
    (primaryEntry && (primaryEntry.summary?.due_review_count ?? 0) > 0 ? primaryEntry : null)
    ?? combined.find((entry) => (entry.summary?.due_review_count ?? 0) > 0)
    ?? null;
  const dueReviewCourseId = dueReviewEntry?.course.id ?? "";
  const dueReviewQuery = useQuery({
    queryKey: reviewKey(dueReviewCourseId, null),
    queryFn: () => getReview(dueReviewCourseId, null),
    enabled: Boolean(dueReviewCourseId),
    retry: false,
  });
  const dueReviewPreviewCards = Array.isArray(dueReviewQuery.data?.cards)
    ? dueReviewQuery.data.cards.slice(0, 3)
    : [];
  const primaryLesson = primaryEntry?.summary?.today_lesson;
  const resumeId = primaryLesson?.status === "active" ? primaryLesson.lesson_id : null;
  const resumeLesson = useQuery({
    queryKey: ["today", "resume-lesson", resumeId],
    queryFn: () => fetchLesson(resumeId!),
    enabled: Boolean(resumeId),
    retry: false,
  });

  const sprintQuery = useQuery({
    queryKey: sprintKeys.one(primaryCourseId),
    queryFn: () => getCourseSprint(primaryCourseId),
    enabled: Boolean(primaryCourseId),
    retry: false,
  });

  const allCharacters = characters.data ?? [];
  const teacher =
    allCharacters.find((entry) => entry.id === settings.data?.default_character_id) ?? allCharacters[0] ?? null;

  const focusGrowthQuery = useQuery({
    queryKey: ["rewards", "focus-growth", teacher?.id ?? "default"],
    queryFn: () => fetchOptionalFocusGrowth(teacher?.id),
    enabled: Boolean(teacher),
    staleTime: 60_000,
    retry: false,
  });

  const toggleSprint = useMutation({
    mutationFn: (enabled: boolean) => toggleCourseSprint(primaryCourseId, enabled),
    onSuccess: (updated) => {
      queries.setQueryData(sprintKeys.one(primaryCourseId), updated);
      void queries.invalidateQueries({ queryKey: courseKeys.dashboard });
      toast.success(t.common.saved);
    },
  });

  if (settings.isPending || courses.isPending || dashboard.isPending) {
    return <Loading />;
  }
  if (settings.isError) return <Problem error={settings.error} onRetry={() => void settings.refetch()} />;
  if (courses.isError) return <Problem error={courses.error} onRetry={() => void courses.refetch()} />;
  if (dashboard.isError) return <Problem error={dashboard.error} onRetry={() => void dashboard.refetch()} />;

  // §4.1 First-use rule: onboarding not completed AND no courses -> /welcome
  const onboardingCompleted = Boolean(settings.data.onboarding_completed_at);
  if (!onboardingCompleted && courses.data.length === 0) {
    return <Navigate to="/welcome" replace />;
  }

  const nickname = resolveLearnerNickname(profile.data?.nickname, teacher?.persona.address_user_as);
  const period = timePeriodGreeting();
  const greetingHeading = nickname
    ? copy.greetingWithName.replace("{period}", period).replace("{name}", nickname)
    : copy.greetingPlain.replace("{period}", period);

  const secondaryEntries = combined.filter((entry) => entry.course.id !== primaryEntry?.course.id);

  const totalDueLessons = dashboard.data.filter((entry) => Boolean(entry.today_lesson)).length;
  const totalDueReviews = dashboard.data.reduce((sum, entry) => sum + entry.due_review_count, 0);

  const summaryLine = !primaryEntry
    ? copy.summarySetup
    : totalDueLessons > 0 && totalDueReviews > 0
      ? copy.summaryBoth
          .replace("{lessons}", String(totalDueLessons))
          .replace("{reviews}", String(totalDueReviews))
      : totalDueLessons > 0
        ? copy.summaryLessons.replace("{lessons}", String(totalDueLessons))
        : totalDueReviews > 0
          ? copy.summaryReviews.replace("{reviews}", String(totalDueReviews))
          : copy.summaryClear;

  const firstCourse = courses.data[0] ?? null;
  const firstSummary = firstCourse ? summaryByCourse.get(firstCourse.id) : undefined;
  const hasMaterials = Boolean(firstSummary?.journey?.has_materials);
  const interviewDone = firstSummary?.journey?.steps.interview === "done";
  const hasAnyPlan = plannedCourses.length > 0;

  const checklist = [
    {
      id: "tutor",
      label: copy.checkTutor,
      done: Boolean(settings.data.default_character_id),
      to: "/tutors",
      action: undefined as (() => void) | undefined,
    },
    {
      id: "ai",
      label: copy.checkAi,
      done: readiness.readyForLessons,
      to: undefined,
      action: () => setConnectOpen(true),
    },
    {
      id: "materials",
      label: copy.checkMaterials,
      done: hasMaterials,
      to: firstCourse ? `/courses/${firstCourse.id}/setup` : "/courses?new=1",
      action: undefined,
    },
    {
      id: "interview",
      label: copy.checkInterview,
      done: interviewDone,
      to: firstCourse ? `/courses/${firstCourse.id}/setup?step=interview` : "/courses?new=1",
      action: undefined,
    },
    {
      id: "lesson",
      label: copy.checkFirstLesson,
      done: hasAnyPlan,
      to: firstCourse ? `/courses/${firstCourse.id}/setup` : "/courses?new=1",
      action: undefined,
    },
  ];
  const currentChecklistIndex = checklist.findIndex((item) => !item.done);

  const primaryAction = primaryEntry?.summary ? resolveCoursePrimaryAction(primaryEntry.summary) : null;
  const primarySummary = primaryEntry?.summary;
  const primaryWhy = primarySummary?.today_lesson_why?.[0];
  const primaryJourney = primarySummary?.journey;

  const sprintData = sprintQuery.data;
  const sprintActive = Boolean(sprintData?.sprint_mode ?? primarySummary?.sprint_mode);
  const sprintEligible = Boolean(sprintData?.eligible ?? primarySummary?.sprint_eligible);
  const hideGamification = Boolean(sprintData?.hide_gamification ?? primarySummary?.hide_gamification ?? sprintActive);
  const examEveActive = Boolean(sprintData?.exam_eve_checklist ?? primarySummary?.exam_eve_checklist);

  const effectiveTargetDate = primarySummary?.effective_target_date ?? primarySummary?.exam_date ?? null;
  const effectiveTargetName = primarySummary?.effective_target_name ?? primarySummary?.exam_name ?? null;
  const effectiveDaysLeft = primarySummary?.effective_remaining_days ?? primarySummary?.remaining_days ?? null;

  const teacherQuote = tutorGreeting(teacher) || tutorLine(teacher, timePeriodKey(), "");
  const doneChecklistCount = checklist.filter((item) => item.done).length;
  const weekMinutes = weekSummary.data?.total_minutes ?? 0;
  const streakDays = weekSummary.data?.streak_days ?? 0;
  const maxDayMinutes = Math.max(
    30,
    ...(weekSummary.data?.days.map((d) => d.minutes) ?? [30]),
  );

  const readAloudText = [
    greetingHeading,
    summaryLine,
    primarySummary?.today_lesson ? `${copy.todayLesson}：${primarySummary.today_lesson.title}` : "",
  ]
    .filter(Boolean)
    .join(" ");

  function speakWithPreview(textToSpeak: string) {
    void speech.speak(
      { characterId: teacher?.id, text: textToSpeak },
      {
        onStart: () => setSpeakSeq((n) => n + 1),
        onLevel: (level) => teacherVideoRef.current?.pushSpeechLevel(level),
        onAudioTelemetry: (frame) => teacherVideoRef.current?.pushAudioTelemetry?.(frame),
        onSpeechChunk: (chunk) => teacherVideoRef.current?.pushSpeechChunk(chunk),
        onWordTimings: (timings, startAtMs) =>
          teacherVideoRef.current?.pushWordTimings?.(timings, normalizeWordTimingStartMs(startAtMs)),
      },
    );
  }

  function handleReadAloud() {
    if (speech.speaking) {
      speech.stop();
      return;
    }
    speakWithPreview(readAloudText);
  }

  const showLegacyTrackPrompt = Boolean(profile.data && !profile.data.track_id);
  const quickImportCourseId = primaryEntry?.course.id ?? firstCourse?.id ?? "";
  const isResuming = Boolean(resumeId);
  const dueTask = !isResuming ? followups.data?.tasks[0] : undefined;
  const nextCourse = primaryEntry?.course ?? firstCourse;
  const nextSummary = primarySummary ?? firstSummary;
  const upcoming = nextSummary?.today_lesson ?? nextSummary?.today_practice;
  const nextAction = nextSummary ? resolveCoursePrimaryAction(nextSummary) : null;
  const dueReviewCount = nextSummary?.due_review_count ?? 0;
  const reviewNext = !dueTask && !upcoming && dueReviewCount > 0 && nextCourse;
  const nextTitle = dueTask?.first.title ?? upcoming?.title ?? nextAction?.statusText ?? copy.nextNewCourse;
  const resumeProgress = resumeLesson.data?.progress;
  const resumePoint = resumeProgress ? resumeLesson.data?.outline?.[resumeProgress.current_index - 1] : undefined;
  const nextReason = isResuming
    ? resumePoint && resumeProgress
      ? copy.nextResumePoint.replace("{point}", resumePoint.text || resumePoint.kp_name)
          .replace("{index}", String(resumeProgress.current_index)).replace("{total}", String(resumeProgress.total))
      : copy.nextResumeWhy
    : dueTask ? t.specialties.practiceAgain.due
      : reviewNext ? copy.nextReviewWhy : primaryWhy ? buildPlanWhySentence(primaryWhy) : copy.nextDefaultWhy;
  const nextMinutes = dueTask ? 5 : upcoming?.est_minutes
    ?? (reviewNext ? Math.max(1, Math.ceil(dueReviewCount * 0.8)) : null);
  const nextLink = dueTask ? specialtyFollowupLink(dueTask)
    : reviewNext ? `/courses/${nextCourse.id}/review` : nextAction?.to ?? "/courses?new=1";
  const nextLabel = dueTask ? t.specialties.practiceAgain.open
    : reviewNext ? t.courseHub.goReview : nextAction?.ctaLabel ?? copy.nextNewCourse;
  const showPreviewInPrimary =
    dueReviewPreviewCards.length > 0 && Boolean(reviewNext || !primaryEntry);
  const showPreviewInBento =
    dueReviewPreviewCards.length > 0 && !showPreviewInPrimary && Boolean(primaryEntry);

  return (
    <div className="grid min-w-0 gap-4 py-4 sm:gap-6 sm:py-8" data-testid="today-page" data-sprint-mode={sprintActive ? "true" : "false"}>
      <Card
        padding="lg"
        data-testid="today-primary-card"
        data-stage={nextAction?.stage}
        className="cs-featured-card grid min-w-0 grid-cols-[minmax(0,1fr)] items-center gap-4 sm:grid-cols-[minmax(0,1fr)_auto]"
      >
        <div className="grid min-w-0 gap-2">
          <div className="flex min-w-0 flex-wrap items-center gap-2 text-caption font-semibold text-fg-secondary">
            <span>{copy.nextTitle}</span>
            {dueTask ? <Badge tone="neutral">{courses.data.find((course) => course.id === dueTask.course_id)?.name}</Badge>
              : nextCourse ? <Badge tone="neutral">{nextCourse.name}</Badge> : null}
          </div>
          <h1 className="break-words text-title font-semibold text-fg-primary sm:text-headline">
            {reviewNext ? copy.nextReviews : nextTitle}
          </h1>
          <p className="break-words text-ui text-fg-secondary">{nextReason}</p>
          {nextMinutes ? (
            <span className="inline-flex items-center gap-1.5 text-caption text-fg-secondary">
              <Clock size={14} aria-hidden="true" />
              {copy.estMinutes.replace("{min}", String(nextMinutes))}
            </span>
          ) : null}
        </div>
        {!isResuming && !dueTask && !reviewNext && nextAction?.requiresAi && !readiness.readyForLessons ? (
          <Button variant="primary" size="lg" onClick={() => setConnectOpen(true)}>{copy.connectFirst}</Button>
        ) : (
          <Link className="button primary min-h-12" to={nextLink}>
            <Play size={16} aria-hidden="true" />
            {nextLabel}
          </Link>
        )}
        {showPreviewInPrimary && dueReviewCourseId ? (
          <div className="sm:col-span-2">
            <TodayDueReviewPreview
              courseId={dueReviewCourseId}
              courseName={dueReviewCourseId !== nextCourse?.id ? dueReviewEntry?.course.name : undefined}
              cards={dueReviewPreviewCards}
              showStartLink
            />
          </div>
        ) : null}
        {primaryWhy && !dueTask && !reviewNext ? (
          <details className="sm:col-span-2">
            <summary className="cursor-pointer py-1 text-caption text-fg-secondary">{t.richUi.whyHeader}</summary>
            <WhyBarsRow entry={primaryWhy} />
          </details>
        ) : null}
        {followups.isError ? (
          <div role="alert" className="flex flex-wrap items-center gap-2 text-caption text-danger-text sm:col-span-2">
            {t.specialties.practiceAgain.dueLoadError}
            <Button size="sm" variant="secondary" onClick={() => void followups.refetch()}>{t.common.retry}</Button>
          </div>
        ) : null}
        {(followups.data?.tasks.length ?? 0) > (dueTask ? 1 : 0) ? (
          <details className="text-caption text-fg-secondary sm:col-span-2">
            <summary className="cursor-pointer py-1">{copy.nextOtherPractice}</summary>
            <ul className="grid gap-1">
              {followups.data?.tasks.filter((task) => task.id !== dueTask?.id).map((task) => (
                <li key={task.id}><Link className="button quiet" to={specialtyFollowupLink(task)}>{task.first.title}</Link></li>
              ))}
            </ul>
          </details>
        ) : null}
      </Card>
      {/* Seasonal / Fresh-Start Non-Collectible Banner (G4b) */}
      {freshStart.data ? (
        <FestivalBanner
          event={freshStart.data}
          dismissLabel={t.common.cancel}
        />
      ) : null}

      {/* Gentle Track Picker Prompt for Legacy Profiles without track_id */}
      {showLegacyTrackPrompt ? (
        <div data-testid="legacy-track-prompt">
          <TutorPeek
            tutorName={teacher?.name ?? t.app.name}
            avatarUrl={teacher?.appearance.src}
            variant="inline"
            badge={trackCopy.legacyPromptTitle}
            message={trackCopy.legacyPromptBody}
            actionLabel={trackCopy.legacyPromptCta}
            onAction={() => navigate("/welcome")}
          />
        </div>
      ) : null}

      {/* Companion Studio Hero Stage wrapped in G4b TutorRoomBackdrop */}
      <TutorRoomBackdrop timeOfDay={resolveTimeOfDay()} intensity="subtle" className="rounded-xl">
        <section className="cs-hero-stage cs-enter-1 rounded-xl p-4 sm:p-7">
          {/* Decorative orbital rings & coordinate stars */}
          <svg
            aria-hidden="true"
            viewBox="0 0 420 260"
            fill="none"
            className="pointer-events-none absolute -top-6 -right-8 hidden h-[280px] w-[440px] opacity-50 md:block"
          >
            <circle cx="310" cy="130" r="118" stroke="var(--accent)" strokeOpacity="0.16" strokeDasharray="4 6" />
            <circle cx="310" cy="130" r="78" stroke="var(--accent)" strokeOpacity="0.22" />
            <circle cx="310" cy="130" r="40" stroke="var(--border-default)" strokeOpacity="0.45" strokeDasharray="2 5" />
            <path d="M168 190 C230 142 276 168 352 72" stroke="var(--accent)" strokeOpacity="0.22" strokeDasharray="3 5" />
            <circle cx="232" cy="86" r="3" fill="var(--accent)" fillOpacity="0.45" />
            <circle cx="352" cy="72" r="4" fill="var(--accent)" fillOpacity="0.6" />
            <circle cx="268" cy="176" r="2.5" fill="var(--accent)" fillOpacity="0.38" />
          </svg>

          <div className="relative z-10 grid min-w-0 items-center gap-3.5 sm:grid-cols-[auto_1fr] lg:grid-cols-[auto_1fr_auto] sm:gap-7">
            <div className="flex min-w-0 items-center gap-3.5 sm:contents">
              {teacher ? (
                <div className="relative shrink-0">
                  <div aria-hidden="true" className="cs-stage-aura" />
                  <div
                    className="relative aspect-[9/16] w-[76px] sm:w-[126px] overflow-hidden rounded-xl bg-surface-sunken shadow-2 ring-3 sm:ring-4 ring-surface-card"
                    data-still={resolveCharacterStill(teacher, "today_greeting").still}
                  >
                    <TeacherPreview
                      key={teacher.id}
                      character={teacher}
                      pose={speech.speaking ? "lecturing" : "greeting"}
                      situation={speech.speaking ? "speaking" : "idle"}
                      sentenceSeq={speakSeq}
                      emotion="cheerful"
                      gen={speakSeq}
                      disableIdleScheduler
                      videoRef={teacherVideoRef}
                    />
                  </div>
                  <span className="hidden sm:inline-flex absolute -bottom-2.5 left-1/2 -translate-x-1/2 items-center gap-1 rounded-full border border-line-subtle bg-surface-card/95 px-2.5 py-0.5 text-[11px] font-semibold whitespace-nowrap text-fg-primary shadow-1">
                    <span aria-hidden="true" className="h-1.5 w-1.5 rounded-full bg-ok" />
                    <span>{t.richUi.companionOnline}</span>
                  </span>
                </div>
              ) : null}

              <div className="grid min-w-0 flex-1 gap-1.5 sm:gap-2.5">
                <div className="flex flex-wrap items-center gap-1.5 sm:gap-2 text-caption">
                  <span className="inline-flex items-center gap-1.5 rounded-full bg-accent-soft/85 px-2.5 py-0.5 font-semibold text-accent-strong">
                    <Sparkles size={12} aria-hidden="true" />
                    <span>{t.richUi.todayStudioKicker}</span>
                  </span>
                  {sprintActive ? (
                    <Badge tone="warn" data-testid="today-sprint-badge">
                      <Zap size={12} aria-hidden="true" />
                      <span>{sprintCopy.badge}</span>
                    </Badge>
                  ) : null}
                  {teacher ? (
                    <span className="inline-flex sm:hidden items-center gap-1 rounded-full border border-line-subtle bg-surface-card/85 px-2 py-0.5 text-[11px] font-semibold text-fg-primary">
                      <span aria-hidden="true" className="h-1.5 w-1.5 rounded-full bg-ok" />
                      <span>{t.richUi.companionOnline}</span>
                    </span>
                  ) : null}
                  <span className="hidden sm:inline-flex items-center gap-1 rounded-full border border-line-subtle bg-surface-card/75 px-2.5 py-0.5 text-fg-secondary">
                    <Calendar size={12} aria-hidden="true" />
                    <span>{todayDateFmt.format(new Date())}</span>
                  </span>
                  {!hideGamification && streakDays > 0 ? (
                    <span
                      data-testid="today-hero-streak"
                      className="inline-flex items-center gap-1 rounded-full bg-warn-soft px-2.5 py-0.5 font-semibold text-warn-text"
                    >
                      <Flame size={12} aria-hidden="true" />
                      <span>{t.loopViz.todayWeekStreak.replace("{days}", String(streakDays))}</span>
                    </span>
                  ) : null}
                </div>

                <h2 className="text-title sm:text-display font-semibold tracking-tight text-fg-primary">
                  {greetingHeading}
                </h2>
                <p className="text-ui sm:text-body text-fg-secondary">{summaryLine}</p>

                {/* Quick actions: Read Aloud + Import Questions */}
                <div className="flex flex-wrap items-center gap-2 pt-0.5">
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    leftIcon={
                      speech.speaking ? (
                        <VolumeX size={14} aria-hidden="true" />
                      ) : (
                        <Volume2 size={14} aria-hidden="true" />
                      )
                    }
                    onClick={handleReadAloud}
                    data-testid="today-read-aloud-btn"
                  >
                    {speech.speaking ? trackCopy.stopReadAloud : trackCopy.readAloud}
                  </Button>
                  {speech.unavailable ? (
                    <Link
                      to="/settings/tutor"
                      role="status"
                      className="text-caption font-medium text-accent-strong hover:underline"
                    >
                      {t.speech.unavailable} · {t.speech.fixVoice}
                    </Link>
                  ) : null}
                  {quickImportCourseId ? (
                    <Link
                      className="button quiet min-h-9 px-3 text-caption"
                      to={`/courses/${quickImportCourseId}/analysis?tab=import`}
                      data-testid="today-import-questions-link"
                    >
                      <FileUp size={14} aria-hidden="true" />
                      <span>{trackCopy.importQuestions}</span>
                    </Link>
                  ) : null}
                </div>

                {teacher && teacherQuote ? (
                  <div className="mt-0.5 hidden sm:flex min-w-0 flex-wrap items-center gap-2.5">
                    <div className="inline-flex max-w-full flex-wrap items-center gap-2.5 rounded-tl-sm rounded-tr-xl rounded-br-xl rounded-bl-xl border border-line-subtle/90 bg-surface-card/92 px-4 py-2.5 text-ui text-fg-secondary shadow-1 backdrop-blur-sm">
                      <span className="inline-flex items-center gap-1.5 rounded-sm bg-accent-soft px-2 py-0.5 text-caption font-semibold text-accent-strong">
                        {teacher.name}
                      </span>
                      <span className="min-w-0 break-words text-fg-primary">{teacherQuote}</span>
                      {speech.speaking ? (
                        <span className="inline-flex h-3.5 items-end gap-0.5 px-1" aria-hidden="true">
                          <span className="cs-eq-bar h-2 w-0.5 rounded-full bg-accent" />
                          <span className="cs-eq-bar h-3.5 w-0.5 rounded-full bg-accent" />
                          <span className="cs-eq-bar h-2.5 w-0.5 rounded-full bg-accent" />
                        </span>
                      ) : null}
                      <button
                        type="button"
                        aria-label={t.speech.replay}
                        onClick={() => speakWithPreview(teacherQuote)}
                        className="inline-flex h-11 w-11 sm:h-9 sm:w-9 shrink-0 items-center justify-center rounded-full bg-accent-soft/75 text-accent-strong transition-transform duration-fast hover:scale-105 hover:bg-accent-soft active:scale-95"
                      >
                        <Volume2 size={16} aria-hidden="true" />
                      </button>
                    </div>
                    {speech.unavailable ? (
                      <div className="flex flex-wrap items-center gap-2 text-caption text-fg-tertiary">
                        <span role="status">{t.speech.unavailable}</span>
                        <Link
                          to="/settings/tutor"
                          className="font-medium text-accent-strong hover:underline"
                        >
                          {t.speech.fixVoice}
                        </Link>
                      </div>
                    ) : null}
                  </div>
                ) : null}
              </div>
            </div>

            {teacher && teacherQuote ? (
              <div className="flex sm:hidden min-w-0 items-center justify-between gap-2 rounded-lg border border-line-subtle/90 bg-surface-card/92 px-3 py-2 text-ui shadow-1">
                <div className="flex min-w-0 flex-1 items-center gap-2">
                  <span className="shrink-0 rounded-sm bg-accent-soft px-1.5 py-0.5 text-caption font-semibold text-accent-strong">
                    {teacher.name}
                  </span>
                  <span className="min-w-0 flex-1 truncate text-fg-primary">{teacherQuote}</span>
                </div>
                <button
                  type="button"
                  aria-label={t.speech.replay}
                  onClick={() => speakWithPreview(teacherQuote)}
                  className="inline-flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-accent-soft/75 text-accent-strong active:scale-95"
                >
                  <Volume2 size={17} aria-hidden="true" />
                </button>
              </div>
            ) : null}

            {/* Right-side Telemetry Cluster */}
            <div className="grid grid-cols-3 gap-2 sm:col-span-2 sm:gap-2.5 lg:col-span-1 lg:w-[306px]">
              <div className="grid gap-1 rounded-lg border border-line-subtle/85 bg-surface-card/88 p-2.5 sm:gap-1.5 sm:p-3 shadow-1 backdrop-blur-sm">
                <span className="inline-flex h-6 w-6 sm:h-7 sm:w-7 items-center justify-center rounded-md bg-accent-soft text-accent-strong">
                  <BookOpen size={14} aria-hidden="true" />
                </span>
                <div className="flex items-baseline gap-1 whitespace-nowrap">
                  <strong className="text-body sm:text-title font-semibold tabular-nums text-fg-primary">
                    {totalDueLessons}
                  </strong>
                  <span className="text-caption text-fg-tertiary">{t.richUi.statUnitLesson}</span>
                </div>
                <span className="truncate text-caption text-fg-secondary">{t.richUi.statDueLessons}</span>
              </div>

              <div className="grid gap-1 rounded-lg border border-line-subtle/85 bg-surface-card/88 p-2.5 sm:gap-1.5 sm:p-3 shadow-1 backdrop-blur-sm">
                <span className="inline-flex h-6 w-6 sm:h-7 sm:w-7 items-center justify-center rounded-md bg-info-soft text-info">
                  <Layers size={14} aria-hidden="true" />
                </span>
                <div className="flex items-baseline gap-1 whitespace-nowrap">
                  <strong className="text-body sm:text-title font-semibold tabular-nums text-fg-primary">
                    {totalDueReviews}
                  </strong>
                  <span className="text-caption text-fg-tertiary">{t.richUi.statUnitCard}</span>
                </div>
                <span className="truncate text-caption text-fg-secondary">{t.richUi.statDueReviews}</span>
              </div>

              <div className="grid gap-1 rounded-lg border border-line-subtle/85 bg-surface-card/88 p-2.5 sm:gap-1.5 sm:p-3 shadow-1 backdrop-blur-sm">
                <span className="inline-flex h-6 w-6 sm:h-7 sm:w-7 items-center justify-center rounded-md bg-ok-soft text-ok">
                  <Clock size={14} aria-hidden="true" />
                </span>
                <div className="flex items-baseline gap-1 whitespace-nowrap">
                  <strong className="text-body sm:text-title font-semibold tabular-nums text-fg-primary">
                    {weekMinutes}
                  </strong>
                  <span className="text-caption text-fg-tertiary">{t.richUi.statUnitMin}</span>
                </div>
                <span className="truncate text-caption text-fg-secondary">{t.richUi.statWeekFocus}</span>
              </div>
            </div>
          </div>
        </section>
      </TutorRoomBackdrop>

      {/* G0.5 Sprint Mode Card & Deterministic 4-Step Checklist */}
      {primaryCourseId && (sprintEligible || sprintActive) ? (
        <Card padding="lg" className="grid gap-4 border-warn/40" data-testid="today-sprint-card">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="grid gap-1">
              <div className="flex flex-wrap items-center gap-2">
                <Badge tone="warn">
                  <Zap size={12} aria-hidden="true" />
                  <span>{sprintCopy.badge}</span>
                </Badge>
                {sprintData?.days_left != null ? (
                  <span className="text-caption font-semibold text-fg-secondary">
                    {sprintCopy.autoHint.replace("{days}", String(sprintData.days_left))}
                  </span>
                ) : null}
              </div>
              <h2 className="text-title font-semibold text-fg-primary">{sprintCopy.title}</h2>
              <p className="text-ui text-fg-secondary">
                {sprintActive ? sprintCopy.gamificationHidden : sprintCopy.subtitle}
              </p>
            </div>
            <Button
              type="button"
              variant={sprintActive ? "secondary" : "primary"}
              size="sm"
              pending={toggleSprint.isPending}
              onClick={() => toggleSprint.mutate(!sprintActive)}
              data-testid="sprint-toggle-btn"
            >
              {sprintActive ? sprintCopy.toggleOff : sprintCopy.toggleOn}
            </Button>
          </div>

          {sprintData?.final_review_only ? (
            <div className="rounded-md border border-warn/35 bg-warn-soft px-3.5 py-2 text-ui text-warn-text">
              {sprintCopy.finalWindowNote}
            </div>
          ) : null}

          {sprintData && sprintData.items.length > 0 ? (
            <div className="grid gap-2.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="text-ui font-semibold text-fg-primary">{sprintCopy.checklistTitle}</h3>
                <span className="text-caption font-medium text-fg-secondary" data-testid="sprint-recitation-progress">
                  {sprintCopy.recitationProgress
                    .replace("{done}", String(sprintData.recitation.today_recited_count))
                    .replace("{total}", String(sprintData.recitation.recite_target))}
                </span>
              </div>
              <ol className="grid gap-2 sm:grid-cols-2" data-testid="sprint-checklist">
                {sprintData.items.map((item) => (
                  <li
                    key={`${item.order}-${item.kind}`}
                    data-sprint-kind={item.kind}
                    className="flex items-center justify-between gap-3 rounded-lg border border-line-subtle bg-surface-page px-3.5 py-2.5"
                  >
                    <div className="grid min-w-0 gap-0.5">
                      <strong className="truncate text-ui font-medium text-fg-primary">
                        {`${item.order}. ${sprintStepLabel(item)}`}
                      </strong>
                      <span className="text-caption text-fg-tertiary tabular-nums">
                        {copy.estMinutes.replace("{min}", String(item.est_minutes))}
                      </span>
                    </div>
                    {item.available ? (
                      <Link className="button quiet shrink-0 text-caption" to={item.target_route}>
                        {sprintCopy.stepTodo}
                      </Link>
                    ) : (
                      <Badge tone="ok">{sprintCopy.stepDone}</Badge>
                    )}
                  </li>
                ))}
              </ol>
            </div>
          ) : null}

          {examEveActive ? (
            <div
              className="grid gap-2 rounded-lg border border-accent/35 bg-accent-soft/45 p-3.5"
              data-testid="sprint-exam-eve"
            >
              <strong className="text-ui font-semibold text-fg-primary">{sprintCopy.examEveTitle}</strong>
              <p className="text-caption text-fg-secondary">{sprintCopy.examEveRest}</p>
              <ul className="grid gap-1 text-caption text-fg-primary">
                {sprintCopy.examEveItems.map((line) => (
                  <li key={line} className="inline-flex items-center gap-1.5">
                    <CheckCircle2 size={14} className="text-accent-strong shrink-0" aria-hidden="true" />
                    <span>{line}</span>
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
        </Card>
      ) : null}

      {/* G4b Focus Growth Widget (automatically hidden when sprint_mode / hideGamification is active!) */}
      {!hideGamification && teacher && focusGrowthQuery.data ? (
        <div data-testid="today-focus-growth">
          <FocusGrowthWidget
            title={focusGrowthQuery.data.title}
            tutorName={teacher.name}
            visualKind={focusGrowthQuery.data.visual_kind}
            focusBlocks={focusGrowthQuery.data.focus_blocks}
            stage={focusGrowthQuery.data.stage}
            stages={focusGrowthQuery.data.stages}
            gamificationEnabled={!hideGamification}
            compact
            actionLabel={t.studyRoom.enterRoom}
            onAction={() => navigate("/study-room")}
          />
        </div>
      ) : null}

      {/* First-use Checklist Mode when no course has a plan yet */}
      {!primaryEntry ? (
        <Card padding="lg" className="cs-featured-card cs-enter-2 grid gap-5" data-testid="today-checklist">
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div className="grid gap-1.5">
              <div className="flex flex-wrap items-center gap-2">
                <Badge tone="accent">
                  {t.richUi.checklistProgress
                    .replace("{done}", String(doneChecklistCount))
                    .replace("{total}", String(checklist.length))}
                </Badge>
              </div>
              <h2 className="text-title font-semibold text-fg-primary">{copy.checklistTitle}</h2>
              <p className="text-ui text-fg-secondary">{copy.checklistHint}</p>
            </div>
            {sample.data ? (
              <Link className="button quiet" to="/sample-lesson">
                <Play size={15} aria-hidden="true" />
                <span>{copy.trySample}</span>
              </Link>
            ) : null}
          </div>

          <div
            aria-hidden="true"
            className="h-2 w-full overflow-hidden rounded-full bg-surface-sunken"
          >
            <div
              className="h-full rounded-full bg-accent transition-[width] duration-base ease-out"
              style={{ width: `${Math.round((doneChecklistCount / checklist.length) * 100)}%` }}
            />
          </div>

          <ol className="grid gap-2.5">
            {checklist.map((item, idx) => {
              const isCurrent = idx === currentChecklistIndex;
              return (
                <li
                  key={item.id}
                  data-done={item.done}
                  className={clsx(
                    "flex flex-wrap items-center justify-between gap-3 rounded-lg border px-4 py-3.5 transition-colors duration-fast",
                    isCurrent
                      ? "border-accent/45 bg-surface-card shadow-1"
                      : "border-line-subtle bg-surface-card/75",
                  )}
                >
                  <span className="inline-flex items-center gap-3 text-ui">
                    {item.done ? (
                      <CheckCircle2 size={18} className="text-ok shrink-0" aria-hidden="true" />
                    ) : (
                      <span
                        className={clsx(
                          "inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-full border text-caption font-semibold tabular-nums",
                          isCurrent
                            ? "border-accent bg-accent text-on-accent"
                            : "border-line-control text-fg-secondary",
                        )}
                      >
                        {idx + 1}
                      </span>
                    )}
                    <span className={item.done ? "text-fg-secondary line-through" : "font-medium text-fg-primary"}>
                      {item.label}
                    </span>
                  </span>
                  {item.done ? (
                    <Badge tone="ok">{copy.stepDone}</Badge>
                  ) : isCurrent ? (
                    item.action ? (
                      <Button variant="primary" size="sm" onClick={item.action}>
                        {copy.stepContinue}
                      </Button>
                    ) : (
                      <Link className="button primary" to={item.to ?? "/courses"}>
                        {copy.stepContinue}
                      </Link>
                    )
                  ) : null}
                </li>
              );
            })}
          </ol>
        </Card>
      ) : null}

      {/* Active Learning Mode */}
      {primaryEntry && primarySummary && primaryAction ? (
        <>
          {primaryAction.stage === "today_done" || primaryAction.stage === "all_done" || primaryAction.stage === "exam_passed" ? (
          <Card padding="lg" data-testid="today-course-details" className="cs-featured-card grid gap-4">
            {primaryAction.stage === "all_done" || primaryAction.stage === "exam_passed" ? (
              <div className="grid gap-4">
                <div className="flex flex-wrap items-center gap-2">
                  <Badge tone="ok">{primaryEntry.course.name}</Badge>
                  <Badge tone="neutral">
                    {primaryAction.stage === "exam_passed" ? copy.examPassed : t.courseHub.stageLabels.all_done}
                  </Badge>
                </div>
                <h2 className="text-title font-semibold text-fg-primary">
                  {primaryAction.stage === "exam_passed"
                    ? t.courseHub.examPassedTitle
                    : t.courseHub.allDoneTitle}
                </h2>
                <p className="text-ui text-fg-secondary">
                  {primarySummary.secured_score !== null
                    ? t.courseHub.finishSummaryScore
                        .replace("{lessons}", String(primaryJourney?.lessons_completed ?? 0))
                        .replace("{mastered}", String(primaryJourney?.kps_mastered ?? 0))
                        .replace("{total}", String(primaryJourney?.kps_total ?? 0))
                        .replace("{score}", String(primarySummary.secured_score))
                    : t.courseHub.finishSummary
                        .replace("{lessons}", String(primaryJourney?.lessons_completed ?? 0))
                        .replace("{mastered}", String(primaryJourney?.kps_mastered ?? 0))
                        .replace("{total}", String(primaryJourney?.kps_total ?? 0))}
                </p>
                <div className="flex flex-wrap gap-2">
                  <Link className="button quiet" to={`/courses/${primaryEntry.course.id}/review`}>
                    {t.courseHub.continueDueReviews}
                  </Link>
                  <Link className="button quiet" to={`/courses/${primaryEntry.course.id}?settings=1`}>
                    {t.courseHub.setNewExamDate}
                  </Link>
                </div>
              </div>
            ) : (
              <div className="grid gap-4">
                <div className="flex items-center gap-2">
                  <Badge tone="ok">{primaryEntry.course.name}</Badge>
                </div>
                <h2 className="text-title font-semibold text-fg-primary">{t.courseHub.todayDoneTitle}</h2>
                <p className="text-ui text-fg-secondary">{t.courseHub.todayDoneHint}</p>
                <div className="flex flex-wrap gap-2">
                  <Link className="button quiet" to={`/courses/${primaryEntry.course.id}/plan`}>
                    {t.courseHub.learnNextEarly}
                  </Link>
                  <Link className="button quiet" to={`/courses/${primaryEntry.course.id}/review`}>
                    {t.courseHub.goReview}
                  </Link>
                  <Link className="button quiet" to={`/courses/${primaryEntry.course.id}/progress`}>
                    {t.courseHub.viewProgress}
                  </Link>
                </div>
              </div>
            )}
          </Card>
          ) : null}

          {/* Secondary Bento Row: Due Reviews + Track / School-Exam Countdown */}
          <section className="cs-enter-3 grid min-w-0 gap-5 md:grid-cols-[1fr_1.45fr]">
            {(() => {
              const dueCardCourseId =
                primarySummary.due_review_count > 0
                  ? primaryEntry.course.id
                  : dueReviewCourseId || primaryEntry.course.id;
              const dueCardCount =
                primarySummary.due_review_count > 0
                  ? primarySummary.due_review_count
                  : (dueReviewEntry?.summary?.due_review_count ?? 0);
              return (
                <Card
                  padding="lg"
                  data-testid="today-due-reviews-card"
                  className="cs-bento-card grid min-w-0 content-between gap-4"
                >
                  <div className="grid min-w-0 gap-4">
                    <div className="flex items-start justify-between gap-3">
                      <div className="grid gap-2">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="inline-flex h-8 w-8 items-center justify-center rounded-md bg-info-soft text-info">
                            <RotateCcw size={16} aria-hidden="true" />
                          </span>
                          <span className="text-caption font-semibold text-fg-secondary">{copy.dueReviews}</span>
                          <Badge tone="info">{t.richUi.reviewMemoryTag}</Badge>
                        </div>
                        {dueCardCount > 0 ? (
                          <h3 className="text-headline font-semibold tabular-nums text-fg-primary">
                            {copy.cardsCount.replace("{count}", String(dueCardCount))}{" "}
                            <span className="text-ui font-normal text-fg-secondary">
                              · {copy.estMinutes.replace("{min}", String(Math.max(1, Math.ceil(dueCardCount * 0.8))))}
                            </span>
                          </h3>
                        ) : (
                          <p className="text-ui text-fg-secondary">{copy.reviewEmpty}</p>
                        )}
                      </div>

                      <div aria-hidden="true" className="relative hidden sm:block h-14 w-12 shrink-0">
                        <span className="absolute top-1 left-2 h-11 w-9 rotate-6 rounded-sm border border-line-default bg-surface-sunken" />
                        <span className="absolute top-0.5 left-1 h-11 w-9 -rotate-3 rounded-sm border border-accent/30 bg-accent-soft/60" />
                        <span className="absolute top-2 left-0 grid h-11 w-9 place-items-center rounded-sm border border-line-default bg-surface-card shadow-1 text-accent-strong">
                          <Sparkles size={13} />
                        </span>
                      </div>
                    </div>

                    {showPreviewInBento && dueReviewCourseId ? (
                      <TodayDueReviewPreview
                        courseId={dueReviewCourseId}
                        courseName={
                          dueReviewCourseId !== primaryEntry.course.id ? dueReviewEntry?.course.name : undefined
                        }
                        cards={dueReviewPreviewCards}
                      />
                    ) : null}
                  </div>

                  <div className="flex flex-wrap gap-2">
                    {dueCardCount > 0 ? (
                      <Link
                        className="button primary w-full sm:w-auto min-h-11"
                        to={`/courses/${dueCardCourseId}/review/session`}
                        data-testid="today-bento-start-review"
                      >
                        <Play size={14} aria-hidden="true" />
                        <span>{copy.startReviewNow}</span>
                      </Link>
                    ) : null}
                    <Link
                      className="button quiet w-full sm:w-auto min-h-11"
                      to={`/courses/${dueCardCourseId}/review`}
                    >
                      <Play size={14} aria-hidden="true" />
                      <span>{copy.startReview}</span>
                    </Link>
                  </div>
                </Card>
              );
            })()}

            <Card padding="lg" className="cs-bento-card grid content-between gap-4" data-testid="today-countdown-card">
              {effectiveTargetDate && !primaryJourney?.exam_passed ? (
                <>
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="grid gap-2">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="inline-flex h-8 w-8 items-center justify-center rounded-md bg-accent-soft text-accent-strong">
                          <Target size={16} aria-hidden="true" />
                        </span>
                        <span className="text-caption font-semibold text-fg-secondary">
                          {effectiveDaysLeft === 0
                            ? copy.examToday
                            : effectiveTargetName
                              ? copy.daysLeft
                                  .replace("{exam}", effectiveTargetName)
                                  .replace("{days}", String(effectiveDaysLeft ?? 0))
                              : copy.daysLeftPlain.replace("{days}", String(effectiveDaysLeft ?? 0))}
                        </span>
                        {primarySummary.next_school_exam_name &&
                        primarySummary.next_school_exam_days != null &&
                        primarySummary.next_school_exam_name !== effectiveTargetName ? (
                          <Badge tone="info">
                            {trackCopy.countdownTitle
                              .replace("{name}", primarySummary.next_school_exam_name)
                              .replace("{days}", String(primarySummary.next_school_exam_days))}
                          </Badge>
                        ) : null}
                      </div>
                      {primarySummary.secured_score !== null && primarySummary.score_scale !== null ? (
                        <h3 className="text-headline font-semibold tabular-nums text-fg-primary">
                          {copy.securedLabel
                            .replace("{score}", String(primarySummary.secured_score))
                            .replace("{scale}", String(primarySummary.score_scale))}
                        </h3>
                      ) : (
                        <h3 className="text-title font-semibold text-fg-primary">
                          {copy.learnedKps
                            .replace("{learned}", String(primaryJourney?.kps_learned ?? 0))
                            .replace("{total}", String(primaryJourney?.kps_total ?? 0))}
                        </h3>
                      )}
                    </div>
                    <Badge tone="accent">{t.richUi.examTargetTag}</Badge>
                  </div>
                  {primarySummary.secured_score !== null && primarySummary.score_scale ? (
                    <div className="grid gap-2 rounded-md border border-line-subtle/80 bg-surface-sunken/45 p-3">
                      <div
                        role="img"
                        aria-label={copy.securedLabel
                          .replace("{score}", String(primarySummary.secured_score))
                          .replace("{scale}", String(primarySummary.score_scale))}
                        className="relative h-3 rounded-full bg-surface-sunken"
                      >
                        <span
                          className="absolute inset-y-0 left-0 rounded-full bg-accent transition-[width] duration-base ease-out"
                          style={{
                            width: `${Math.min(100, Math.round((primarySummary.secured_score / primarySummary.score_scale) * 100))}%`,
                          }}
                        />
                        {primarySummary.target_score ? (
                          <span
                            aria-hidden="true"
                            className="absolute -top-1.5 -bottom-1.5 w-0.5 rounded-full bg-fg-primary"
                            style={{
                              left: `${Math.min(100, Math.round((primarySummary.target_score / primarySummary.score_scale) * 100))}%`,
                            }}
                          />
                        ) : null}
                      </div>
                      <div className="flex justify-between text-caption font-medium tabular-nums text-fg-secondary">
                        <span>{copy.nowScore.replace("{score}", String(primarySummary.secured_score))}</span>
                        {primarySummary.target_score ? (
                          <span className="text-accent-strong">
                            {copy.targetScore.replace("{score}", String(primarySummary.target_score))}
                          </span>
                        ) : null}
                      </div>
                    </div>
                  ) : null}
                </>
              ) : (
                <>
                  <div className="grid gap-2">
                    <div className="flex items-center gap-2">
                      <span className="inline-flex h-8 w-8 items-center justify-center rounded-md bg-ok-soft text-ok">
                        <Award size={16} aria-hidden="true" />
                      </span>
                      <span className="text-caption font-semibold text-fg-secondary">{primaryEntry.course.name}</span>
                    </div>
                    <h3 className="text-title font-semibold text-fg-primary">
                      {copy.learnedKps
                        .replace("{learned}", String(primaryJourney?.kps_learned ?? 0))
                        .replace("{total}", String(primaryJourney?.kps_total ?? 0))}
                    </h3>
                  </div>
                  <div>
                    <Link className="button quiet" to={`/courses/${primaryEntry.course.id}?settings=1`}>
                      {copy.addExamDate}
                    </Link>
                  </div>
                </>
              )}
            </Card>
          </section>

          {/* This week rhythm strip */}
          {weekSummary.data ? (
            <Card
              padding="md"
              data-testid="today-week-row"
              className="cs-bento-card flex flex-wrap items-center justify-between gap-5"
            >
              <div className="flex flex-wrap items-center gap-4">
                <div className="inline-flex items-center gap-2">
                  <span className="inline-flex h-8 w-8 items-center justify-center rounded-md bg-accent-soft text-accent-strong">
                    <Calendar size={15} aria-hidden="true" />
                  </span>
                  <span className="text-ui font-semibold text-fg-primary">
                    {t.loopViz.todayWeekTitle}
                  </span>
                </div>
                <div className="flex items-end gap-2" aria-label={t.loopViz.todayWeekTitle}>
                  {weekSummary.data.days.map((entry) => {
                    const barHeight = entry.active
                      ? Math.max(10, Math.round((entry.minutes / maxDayMinutes) * 24))
                      : 6;
                    return (
                      <div
                        key={entry.day}
                        title={`${entry.day}: ${entry.minutes} ${t.learner.minutes}`}
                        className="grid justify-items-center gap-1"
                      >
                        <span className="flex h-6 w-5 items-end justify-center rounded-sm bg-surface-sunken/80 p-0.5">
                          <span
                            className={clsx(
                              "w-full rounded-[3px] transition-colors",
                              entry.active ? "bg-accent" : "bg-line-default/60",
                            )}
                            style={{ height: `${barHeight}px` }}
                          />
                        </span>
                        <span
                          className={clsx(
                            "text-[11px] leading-none font-medium",
                            entry.active ? "text-accent-strong font-semibold" : "text-fg-tertiary",
                          )}
                        >
                          {weekdayShortLabel(entry.day)}
                        </span>
                      </div>
                    );
                  })}
                </div>
              </div>
              <div className="flex flex-wrap items-center gap-2 text-caption text-fg-secondary">
                {weekSummary.data.total_minutes > 0 || weekSummary.data.lessons_completed > 0 || weekSummary.data.streak_days > 0 ? (
                  <>
                    <span className="inline-flex items-center rounded-full border border-line-subtle bg-surface-page px-3 py-1 tabular-nums font-medium text-fg-primary">
                      {t.loopViz.todayWeekMinutes.replace("{min}", String(weekSummary.data.total_minutes))}
                    </span>
                    <span className="inline-flex items-center rounded-full border border-line-subtle bg-surface-page px-3 py-1 tabular-nums">
                      {t.loopViz.todayWeekLessons.replace("{count}", String(weekSummary.data.lessons_completed))}
                    </span>
                    {!hideGamification && weekSummary.data.streak_days > 0 ? (
                      <span
                        data-testid="today-week-streak"
                        className="inline-flex items-center gap-1 rounded-full bg-accent-soft px-3 py-1 font-semibold text-accent-strong"
                      >
                        <Flame size={13} aria-hidden="true" />
                        <span>{t.loopViz.todayWeekStreak.replace("{days}", String(weekSummary.data.streak_days))}</span>
                      </span>
                    ) : null}
                  </>
                ) : (
                  <span>{t.loopViz.todayWeekEmpty}</span>
                )}
              </div>
            </Card>
          ) : null}
        </>
      ) : null}

      {/* Other courses */}
      {secondaryEntries.length > 0 ? (
        <section className="grid min-w-0 gap-3">
          <div className="flex items-center gap-2">
            <BookOpen size={15} className="text-fg-tertiary" aria-hidden="true" />
            <h2 className="text-ui font-semibold text-fg-secondary">{copy.moreCourses}</h2>
          </div>
          <div className="grid min-w-0 gap-3.5 md:grid-cols-2">
            {secondaryEntries.map(({ course, summary }) => {
              const action = resolveCoursePrimaryAction(
                summary ?? { course_id: course.id, has_plan: false },
              );
              const kpTotal = summary?.journey?.kps_total ?? 0;
              const kpLearned = summary?.journey?.kps_learned ?? 0;
              return (
                <Card
                  key={course.id}
                  padding="md"
                  data-testid="today-course-row"
                  data-stage={action.stage}
                  className="cs-bento-card grid min-w-0 gap-3"
                >
                  <div className="flex min-w-0 flex-wrap items-center justify-between gap-3">
                    <div className="flex min-w-0 flex-1 items-center gap-3">
                      <span className="inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-md bg-accent-soft/80 text-accent-strong">
                        <BookOpen size={18} aria-hidden="true" />
                      </span>
                      <div className="grid min-w-0 flex-1 gap-0.5">
                        <Link
                          to={`/courses/${course.id}`}
                          className="truncate text-body font-semibold text-fg-primary hover:text-accent-strong"
                        >
                          {course.name}
                        </Link>
                        <span className="truncate text-ui text-fg-secondary">{action.statusText}</span>
                      </div>
                    </div>
                    <Link className="button quiet shrink-0" to={action.to}>
                      <span>{action.ctaLabel}</span>
                      <ArrowRight size={15} aria-hidden="true" />
                    </Link>
                  </div>
                  {kpTotal > 0 ? (
                    <div className="grid gap-1 border-t border-line-subtle/80 pt-2.5">
                      <div className="flex justify-between text-caption text-fg-tertiary tabular-nums">
                        <span>{t.richUi.courseProgressLabel}</span>
                        <span>
                          {kpLearned} / {kpTotal}
                        </span>
                      </div>
                      <div className="h-1.5 overflow-hidden rounded-full bg-surface-sunken">
                        <div
                          className="h-full rounded-full bg-accent"
                          style={{ width: `${Math.min(100, Math.round((kpLearned / kpTotal) * 100))}%` }}
                        />
                      </div>
                    </div>
                  ) : null}
                </Card>
              );
            })}
          </div>
        </section>
      ) : null}

      <ConnectWizardDialog open={connectOpen} onOpenChange={setConnectOpen} />
    </div>
  );
}
