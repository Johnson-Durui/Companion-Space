import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router";
import { Button, Card, RotateCcw } from "../../ui";
import t from "../../locales/zh-CN.json";
import {
  finishSpecialtyFollowup,
  scheduleSpecialtyFollowup,
  specialtyFollowupLink,
  specialtyKeys,
  type SpecialtyFollowup,
  type SpecialtyFollowupEvidence,
  type SpecialtyFollowupKind,
} from "./api";

const copy = t.specialties.practiceAgain;

export function ScheduleFollowupButton({ courseId, kind, sourceId, focusKey }: {
  courseId: string;
  kind: SpecialtyFollowupKind;
  sourceId: string;
  focusKey: string;
}) {
  const queries = useQueryClient();
  const schedule = useMutation({
    mutationFn: () => scheduleSpecialtyFollowup(courseId, kind, sourceId, focusKey),
    onSuccess: (task) => {
      queries.setQueryData(specialtyKeys.followup(courseId, task.id), task);
      void queries.invalidateQueries({ queryKey: specialtyKeys.dueFollowups });
    },
  });
  return (
    <div className="grid justify-items-start gap-1">
      {schedule.data ? (
        <Link className="button quiet" to={specialtyFollowupLink(schedule.data)}>
          {schedule.data.second ? copy.compare : copy.scheduled}
        </Link>
      ) : (
        <Button size="sm" variant="secondary" pending={schedule.isPending} onClick={() => schedule.mutate()}>
          <RotateCcw size={13} aria-hidden="true" />
          {copy.schedule}
        </Button>
      )}
      {schedule.isError ? <p role="alert" className="text-caption text-danger-text">{copy.scheduleError}</p> : null}
    </div>
  );
}

export function useCompleteFollowup(task?: SpecialtyFollowup) {
  const queries = useQueryClient();
  return useMutation({
    mutationFn: (attemptId: string) => {
      if (!task) throw new Error("specialty_followup_missing");
      return finishSpecialtyFollowup(task.course_id, task.id, attemptId);
    },
    onSuccess: (result) => {
      queries.setQueryData(specialtyKeys.followup(result.course_id, result.id), result);
      void queries.invalidateQueries({ queryKey: specialtyKeys.completedFollowups(result.course_id) });
      void queries.invalidateQueries({ queryKey: specialtyKeys.dueFollowups });
    },
  });
}

export function FollowupSaveError({ retry }: { retry: () => void }) {
  return (
    <div role="alert" className="flex flex-wrap items-center gap-2 text-ui text-danger-text">
      {copy.saveError}
      <Button size="sm" variant="secondary" onClick={retry}>{t.common.retry}</Button>
    </div>
  );
}

function AnswerEvidence({ heading, evidence, kind }: {
  heading: string; evidence: SpecialtyFollowupEvidence; kind: SpecialtyFollowupKind;
}) {
  const score = evidence.score == null ? null : kind === "listening_drill"
    ? new Intl.NumberFormat("zh-CN", { style: "percent", maximumFractionDigits: 0 }).format(evidence.score)
    : new Intl.NumberFormat("zh-CN", { maximumFractionDigits: 2 }).format(evidence.score);
  return (
    <section className="grid content-start gap-2 rounded-lg border border-line-subtle p-3">
      <div className="flex flex-wrap justify-between gap-2">
        <h2 className="text-ui font-semibold text-fg-primary">{heading}</h2>
        {score ? (
          <span className="text-caption text-fg-secondary">
            {(kind === "listening_drill" ? copy.matchScore : copy.estimatedScore).replace("{score}", score)}
          </span>
        ) : null}
      </div>
      <p className="whitespace-pre-wrap break-words text-ui text-fg-primary">{evidence.answer}</p>
      {evidence.evidence ? (
        <blockquote className="border-l-2 border-accent pl-2 text-caption text-fg-secondary">{evidence.evidence}</blockquote>
      ) : null}
      {evidence.feedback ? <p className="text-caption text-fg-secondary">{evidence.feedback}</p> : null}
    </section>
  );
}

export function FollowupCard({ task }: { task: SpecialtyFollowup }) {
  return (
    <Card padding="md" className="grid gap-3" data-testid="specialty-followup">
      <h1 className="text-title font-semibold text-fg-primary">{copy.title} · {task.first.title}</h1>
      {task.first.prompt ? <p className="whitespace-pre-wrap text-ui text-fg-secondary">{task.first.prompt}</p> : null}
      <div className={task.second ? "grid gap-3 sm:grid-cols-2" : "grid gap-3"}>
        <AnswerEvidence heading={copy.firstAnswer} evidence={task.first} kind={task.kind} />
        {task.second ? <AnswerEvidence heading={copy.secondAnswer} evidence={task.second} kind={task.kind} /> : null}
      </div>
      {task.second ? <Link className="button quiet justify-self-start" to="/">{copy.backToday}</Link> : null}
    </Card>
  );
}
