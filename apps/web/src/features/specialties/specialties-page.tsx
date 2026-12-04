import "./error-book-print.css";
import { useMemo, useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useParams, useSearchParams } from "react-router";
import { Loading, Problem } from "../../app/ui";
import {
  Badge,
  BookOpen,
  Button,
  Clock,
  FileText,
  Headphones,
  Layers,
  MessageSquareText,
  Mic,
  Pencil,
  Sparkles,
  Tabs,
  TrendingUp,
  Volume2,
} from "../../ui";
import t from "../../locales/zh-CN.json";
import { getEnrollment, learnerKeys } from "../learner/api";
import { fetchSpecialtyFollowup, fetchTrackDetail, listCompletedFollowups, specialtyFollowupLink, specialtyKeys } from "./api";
import { CaseTemplatePanel } from "./case-template-panel";
import { CbtExamPanel } from "./cbt-exam";
import { DictationPanel } from "./dictation-panel";
import { ErrorBookPrintPanel } from "./error-book-print-panel";
import { FollowupCard } from "./followup-card";
import { HomeworkCheckPanel } from "./homework-check-panel";
import { ListeningDrillPanel } from "./listening-drill-panel";
import { OralExamPanel } from "./oral-exam-panel";
import { RecitationPanel } from "./recitation-panel";
import { RetakeAdvisorPanel } from "./retake-advisor-panel";
import { RubricGradingPanel } from "./rubric-grading-panel";
import { SourceClozePanel } from "./source-cloze-panel";
import {
  ALL_SPECIALTY_TABS,
  resolveSpecialtyTabs,
  type CourseTrackSpec,
  type SpecialtyTabId,
} from "./specialties-helpers";
import { SyllabusDiffPanel } from "./syllabus-diff-panel";

export interface SpecialtiesPageProps {
  courseId?: string;
  initialTrack?: CourseTrackSpec | null;
  initialTab?: SpecialtyTabId;
}

const TAB_LABELS: Record<SpecialtyTabId, string> = {
  dictation: t.specialties.tabs.dictation,
  recitation: t.specialties.tabs.recitation,
  homework_check: t.specialties.tabs.homeworkCheck,
  rubric_grading: t.specialties.tabs.rubricGrade,
  error_book_print: t.specialties.tabs.printableErrorBook,
  oral_exam: t.specialties.tabs.oralExam,
  listening_drill: t.specialties.tabs.listeningDrill,
  retake_advisor: t.specialties.tabs.retakeAdvisor,
  cbt_exam: t.specialties.tabs.cbtExam,
  source_cloze: t.specialties.tabs.sourceCloze,
  syllabus_diff: t.specialties.tabs.syllabusDiff,
  case_template: t.specialties.tabs.caseTemplate,
};

function tabIcon(id: SpecialtyTabId): ReactNode {
  switch (id) {
    case "dictation":
      return <Volume2 size={14} aria-hidden="true" />;
    case "recitation":
      return <Mic size={14} aria-hidden="true" />;
    case "homework_check":
      return <MessageSquareText size={14} aria-hidden="true" />;
    case "rubric_grading":
      return <Pencil size={14} aria-hidden="true" />;
    case "error_book_print":
      return <FileText size={14} aria-hidden="true" />;
    case "oral_exam":
      return <Mic size={14} aria-hidden="true" />;
    case "listening_drill":
      return <Headphones size={14} aria-hidden="true" />;
    case "retake_advisor":
      return <TrendingUp size={14} aria-hidden="true" />;
    case "cbt_exam":
      return <Clock size={14} aria-hidden="true" />;
    case "source_cloze":
      return <BookOpen size={14} aria-hidden="true" />;
    case "syllabus_diff":
      return <Sparkles size={14} aria-hidden="true" />;
    case "case_template":
      return <Layers size={14} aria-hidden="true" />;
  }
}

export function SpecialtiesPage({
  courseId: courseIdProp,
  initialTrack,
  initialTab,
}: SpecialtiesPageProps) {
  const params = useParams();
  const courseId = courseIdProp ?? params.courseId ?? "";
  const [searchParams] = useSearchParams();
  const followupId = searchParams.get("followup") ?? "";
  const [showAllTools, setShowAllTools] = useState(false);
  const [selectedTab, setSelectedTab] = useState<SpecialtyTabId | undefined>(initialTab);

  const enrollmentQuery = useQuery({
    queryKey: learnerKeys.enrollment(courseId),
    queryFn: () => getEnrollment(courseId),
    enabled: Boolean(courseId) && initialTrack === undefined,
  });

  const enrollmentRecord = enrollmentQuery.data as
    | { track_id?: string | null; subject_id?: string | null }
    | undefined;
  const resolvedTrackId = initialTrack?.id ?? enrollmentRecord?.track_id ?? null;
  const resolvedSubjectId = enrollmentRecord?.subject_id ?? null;

  const trackQuery = useQuery({
    queryKey: specialtyKeys.trackDetail(resolvedTrackId ?? ""),
    queryFn: () => fetchTrackDetail(resolvedTrackId!),
    enabled: Boolean(resolvedTrackId) && initialTrack === undefined,
  });

  const trackSpec: CourseTrackSpec | null =
    initialTrack ?? trackQuery.data?.track ?? null;
  const followupQuery = useQuery({
    queryKey: specialtyKeys.followup(courseId, followupId),
    queryFn: () => fetchSpecialtyFollowup(courseId, followupId),
    enabled: Boolean(courseId && followupId),
  });
  const followup = followupQuery.data;
  const history = useQuery({
    queryKey: specialtyKeys.completedFollowups(courseId),
    queryFn: () => listCompletedFollowups(courseId),
    enabled: Boolean(courseId) && !followupId,
  });
  const enabledModules = trackQuery.data?.enabled_modules ?? null;

  const trackDrivenTabs = useMemo(
    () => resolveSpecialtyTabs(trackSpec?.modules, enabledModules),
    [trackSpec, enabledModules],
  );

  const visibleTabs = showAllTools ? [...ALL_SPECIALTY_TABS] : trackDrivenTabs;
  const activeTab: SpecialtyTabId =
    selectedTab && visibleTabs.includes(selectedTab) ? selectedTab : visibleTabs[0];

  function renderPanel(id: SpecialtyTabId): ReactNode {
    switch (id) {
      case "dictation":
        return (
          <DictationPanel
            courseId={courseId}
            trackId={trackSpec?.id}
            defaultPauseMs={trackSpec?.modules?.dictation?.pause_ms}
            defaultRepeat={trackSpec?.modules?.dictation?.repeat}
          />
        );
      case "recitation":
        return <RecitationPanel key={courseId} courseId={courseId} trackId={trackSpec?.id} />;
      case "homework_check":
        return <HomeworkCheckPanel courseId={courseId} />;
      case "rubric_grading":
        return (
          <RubricGradingPanel
            courseId={courseId}
            trackId={trackSpec?.id}
            subjectId={resolvedSubjectId}
            followup={followup?.kind === id ? followup : undefined}
          />
        );
      case "error_book_print":
        return <ErrorBookPrintPanel courseId={courseId} />;
      case "oral_exam":
        return (
          <OralExamPanel
            courseId={courseId}
            trackId={trackSpec?.id}
            configuredParts={trackSpec?.modules?.oral_exam?.parts}
            followup={followup?.kind === id ? followup : undefined}
          />
        );
      case "listening_drill":
        return (
          <ListeningDrillPanel
            courseId={courseId}
            trackId={trackSpec?.id}
            configuredSpeeds={trackSpec?.modules?.listening_drill?.speeds}
            followup={followup?.kind === id ? followup : undefined}
          />
        );
      case "retake_advisor":
        return <RetakeAdvisorPanel courseId={courseId} track={trackSpec} />;
      case "cbt_exam":
        return <CbtExamPanel courseId={courseId} />;
      case "source_cloze":
        return <SourceClozePanel courseId={courseId} trackId={trackSpec?.id} />;
      case "syllabus_diff":
        return <SyllabusDiffPanel courseId={courseId} trackId={trackSpec?.id} />;
      case "case_template":
        return (
          <CaseTemplatePanel
            key={courseId}
            courseId={courseId}
            trackId={trackSpec?.id}
            configuredSteps={trackSpec?.modules?.case_template?.steps}
          />
        );
    }
  }

  if (followupId) {
    if (followupQuery.isPending) return <Loading />;
    if (followupQuery.isError) {
      return <Problem error={followupQuery.error} onRetry={() => void followupQuery.refetch()} />;
    }
    if (followup) {
      return (
        <div className="grid min-w-0 gap-4 py-4" key={followup.id}>
          <Link className="button quiet justify-self-start" to={`/courses/${encodeURIComponent(courseId)}/specialties`}>
            {t.specialties.heading}
          </Link>
          <FollowupCard task={followup} />
          {!followup.second || followup.kind === "listening_drill" ? renderPanel(followup.kind) : null}
        </div>
      );
    }
  }

  return (
    <div className="grid min-w-0 gap-5 py-4 sm:py-6" data-testid="specialties-workspace">
      <div className="cs-print-hidden cs-hero-stage rounded-xl p-5 sm:p-6">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="grid gap-1">
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="text-title font-semibold text-fg-primary sm:text-headline">
                {t.specialties.heading}
              </h1>
              {trackSpec?.name ? <Badge tone="accent">{trackSpec.name}</Badge> : null}
            </div>
            <p className="text-ui text-fg-secondary">{t.specialties.lead}</p>
          </div>

          {trackSpec ? (
            <Button
              size="sm"
              variant="secondary"
              onClick={() => setShowAllTools((prev) => !prev)}
            >
              <span>
                {showAllTools ? t.specialties.trackToolsToggle : t.specialties.allToolsToggle}
              </span>
            </Button>
          ) : null}
        </div>
      </div>

      {history.data?.tasks.length ? (
        <details className="cs-print-hidden rounded-lg border border-line-subtle p-3">
          <summary className="cursor-pointer text-ui font-semibold">{t.specialties.practiceAgain.history}</summary>
          <ul className="mt-2 grid gap-1">
            {history.data.tasks.map((task) => (
              <li key={task.id}>
                <Link className="button quiet" to={specialtyFollowupLink(task)}>
                  <time dateTime={task.due_on}>{task.due_on}</time>
                  <span>{TAB_LABELS[task.kind]} · {task.title}</span>
                </Link>
              </li>
            ))}
          </ul>
        </details>
      ) : null}
      {history.isError ? (
        <div role="alert" className="flex items-center gap-2 text-ui text-danger-text">
          {t.specialties.practiceAgain.historyError}
          <Button size="sm" variant="secondary" onClick={() => void history.refetch()}>{t.common.retry}</Button>
        </div>
      ) : null}
      <Tabs
        value={activeTab}
        onValueChange={(next) => setSelectedTab(next as SpecialtyTabId)}
        items={visibleTabs.map((id) => ({
          value: id,
          label: TAB_LABELS[id],
          icon: tabIcon(id),
          content: renderPanel(id),
        }))}
      />
    </div>
  );
}

export default SpecialtiesPage;
