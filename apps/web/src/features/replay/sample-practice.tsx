import type { MinigameGradeOutcome } from "@companion-space/board";
import t from "../../locales/zh-CN.json";
import { Badge, Button } from "../../ui";
import type { LessonEvent } from "../classroom/timeline";
import type { Sample } from "./sample-api";

const copy = t.sample;

export type PracticeResults = Record<string, {
  attempts: number;
  verdict: Exclude<MinigameGradeOutcome["verdict"], "hint"> | "answered";
  choice?: string;
  feedback?: string;
  grade?: MinigameGradeOutcome;
}>;

type Exercise = {
  id: string;
  title: string;
  position: number;
  pauseAt?: number;
};

export function sampleExercises(events: readonly LessonEvent[], branches: Sample["branches"]) {
  const exercises: Exercise[] = [];
  for (const [index, event] of events.entries()) {
    const { data } = event;
    if (event.type === "board" && data.op === "add" && data.type === "minigame" && typeof data.id === "string") {
      const end = events.findIndex((next, i) => i > index && next.gen === event.gen && next.type === "beat.end");
      exercises.push({
        id: data.id,
        title: String(data.title || copy.practiceTitle),
        position: index + 1,
        pauseAt: end >= 0 ? end + 1 : undefined,
      });
    }
    // Only branch questions can be answered by the viewer. Other asks belong to the recording.
    if (event.type === "ask" && branches[event.seq]) {
      const widget = data.widget as { stem?: string } | undefined;
      exercises.push({ id: `choice:${event.seq}`, title: widget?.stem || t.classroom.question, position: index + 1 });
    }
  }
  return exercises;
}

export function SamplePractice({
  exercises,
  results,
  onPractice,
}: {
  exercises: readonly Exercise[];
  results: PracticeResults;
  onPractice: (position: number) => void;
}) {
  if (!exercises.length) return null;
  const attempted = exercises.filter(({ id }) => results[id]?.attempts).length;
  return (
    <section aria-labelledby="practice-title" className="border-t-2 border-t-accent bg-surface-card p-4 sm:p-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="practice-title" className="text-title font-semibold">{copy.practiceTitle}</h2>
        <Badge tone="accent">
          {copy.practiceProgress.replace("{attempted}", String(attempted)).replace("{total}", String(exercises.length))}
        </Badge>
      </div>
      <p className="mt-1 text-caption text-fg-secondary">{copy.practicePrivacy}</p>
      <ol className="mt-3 divide-y divide-line-subtle">
        {exercises.map(({ id, position, title }) => {
          const result = results[id];
          const verdict = result?.verdict ?? "unattempted";
          const score = result?.grade?.score;
          const feedback = result?.feedback ?? result?.grade?.explanation;
          const action = result ? copy.practiceAgain : copy.practiceStart;
          return (
            <li
              key={id}
              data-testid="sample-practice-row"
              data-result={verdict}
              data-attempts={result?.attempts ?? 0}
              className="flex flex-wrap items-center justify-between gap-3 py-3 last:pb-0 sm:flex-nowrap"
            >
              <div className="grid min-w-0 gap-1.5">
                <p className="text-ui font-medium">{title}</p>
                <div className="flex flex-wrap items-center gap-2 text-caption tabular-nums text-fg-secondary">
                  <Badge tone={verdict === "correct" ? "ok" : verdict === "partial" || verdict === "incorrect" ? "retry" : "neutral"}>
                    {copy.practiceResults[verdict]}
                  </Badge>
                  {result?.choice && <span>{copy.practiceChoice.replace("{key}", result.choice)}</span>}
                  {score != null && verdict !== "dont_know" && <span>{copy.practiceScore.replace("{score}", String(score))}</span>}
                  {result?.attempts > 0 && <span>{copy.practiceTries.replace("{count}", String(result.attempts))}</span>}
                </div>
                {feedback && (verdict === "incorrect" || verdict === "partial") && (
                  <p className="text-caption leading-relaxed text-fg-secondary">{feedback}</p>
                )}
              </div>
              <Button variant="secondary" className="min-h-11 shrink-0" aria-label={`${action} · ${title}`} onClick={() => onPractice(position)}>
                {action}
              </Button>
            </li>
          );
        })}
      </ol>
    </section>
  );
}
