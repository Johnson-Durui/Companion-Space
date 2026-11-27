import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import {
  ArrowLeft,
  ArrowRight,
  Badge,
  Button,
  Card,
  ChoiceCardGroup,
  Clock,
  EmptyState,
  Flag,
  Play,
  TextInput,
} from "../../ui";
import t from "../../locales/zh-CN.json";
import { listCourseExamItems, specialtyKeys } from "./api";
import {
  buildCbtQuestionsFromExamItems,
  formatCountdownSeconds,
  type CbtQuestion,
} from "./specialties-helpers";

const copy = t.specialties.cbtExam;

export interface CbtExamPanelProps {
  courseId: string;
  durationMinutes?: number;
  questions?: CbtQuestion[];
}

export function CbtExamPanel({
  courseId,
  durationMinutes = 30,
  questions: injectedQuestions,
}: CbtExamPanelProps) {
  const [started, setStarted] = useState(false);
  const [submitted, setSubmitted] = useState(false);
  const [secondsLeft, setSecondsLeft] = useState(durationMinutes * 60);
  const [currentIdx, setCurrentIdx] = useState(0);
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [flagged, setFlagged] = useState<Record<string, boolean>>({});

  const examItemsQuery = useQuery({
    queryKey: specialtyKeys.courseExamItems(courseId),
    queryFn: () => listCourseExamItems(courseId),
    enabled: Boolean(courseId) && !injectedQuestions,
  });

  const questions =
    injectedQuestions ??
    buildCbtQuestionsFromExamItems(examItemsQuery.data ?? []);

  useEffect(() => {
    if (!started || submitted) return;
    const timer = window.setTimeout(() => {
      setSecondsLeft((prev) => {
        if (prev <= 1) {
          setSubmitted(true);
          return 0;
        }
        return prev - 1;
      });
    }, 1000);
    return () => window.clearTimeout(timer);
  }, [started, submitted, secondsLeft]);

  function startExam() {
    setSecondsLeft(durationMinutes * 60);
    setCurrentIdx(0);
    setSubmitted(false);
    setStarted(true);
  }

  const currentQuestion = questions[currentIdx] ?? null;
  const answeredCount = questions.filter((q) => Boolean(answers[q.id]?.trim())).length;
  const flaggedCount = questions.filter((q) => Boolean(flagged[q.id])).length;

  return (
    <div className="grid gap-4" data-testid="cbt-exam-panel">
      <Card padding="md" className="grid gap-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="grid gap-1">
            <h2 className="text-title font-semibold text-fg-primary">{copy.title}</h2>
            <p className="text-ui text-fg-secondary">{copy.subtitle}</p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Badge
              tone={secondsLeft <= 60 && started ? "danger" : "accent"}
              icon={<Clock size={12} aria-hidden="true" />}
              data-testid="cbt-countdown"
            >
              {copy.timeLeft.replace("{time}", formatCountdownSeconds(secondsLeft))}
            </Badge>
            {!started ? (
              <Button
                size="sm"
                variant="primary"
                disabled={questions.length === 0}
                onClick={startExam}
              >
                <Play size={14} aria-hidden="true" />
                <span>{copy.startBtn}</span>
              </Button>
            ) : !submitted ? (
              <Button size="sm" variant="primary" onClick={() => setSubmitted(true)}>
                <span>{copy.submitBtn}</span>
              </Button>
            ) : (
              <Button size="sm" variant="secondary" onClick={startExam}>
                <span>{t.specialties.common.reset}</span>
              </Button>
            )}
          </div>
        </div>

        {questions.length === 0 ? (
          <EmptyState title={copy.empty} />
        ) : (
          <div className="grid gap-4 lg:grid-cols-[1fr_16rem]">
            <div className="grid content-start gap-4 rounded-lg border border-line-default bg-surface-page p-4">
              {currentQuestion ? (
                <>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <Badge tone="accent">
                      #{currentQuestion.no} / {questions.length}
                    </Badge>
                    <Button
                      size="sm"
                      variant={flagged[currentQuestion.id] ? "secondary" : "ghost"}
                      data-flagged={flagged[currentQuestion.id] ? "true" : "false"}
                      onClick={() =>
                        setFlagged((prev) => ({
                          ...prev,
                          [currentQuestion.id]: !prev[currentQuestion.id],
                        }))
                      }
                    >
                      <Flag size={14} aria-hidden="true" />
                      <span>{flagged[currentQuestion.id] ? copy.flaggedBtn : copy.flagBtn}</span>
                    </Button>
                  </div>

                  <p className="text-body font-medium text-fg-primary">{currentQuestion.stem}</p>

                  {currentQuestion.options.length > 0 ? (
                    <ChoiceCardGroup
                      options={currentQuestion.options.map((opt) => ({
                        key: opt.key,
                        text: opt.text,
                      }))}
                      value={answers[currentQuestion.id] ?? ""}
                      onChange={(val) => {
                        if (submitted) return;
                        setAnswers((prev) => ({
                          ...prev,
                          [currentQuestion.id]: Array.isArray(val) ? val[0] ?? "" : val,
                        }));
                      }}
                      label={currentQuestion.stem}
                    />
                  ) : (
                    <TextInput
                      value={answers[currentQuestion.id] ?? ""}
                      disabled={submitted}
                      onChange={(event) =>
                        setAnswers((prev) => ({
                          ...prev,
                          [currentQuestion.id]: event.target.value,
                        }))
                      }
                      placeholder={copy.answerPlaceholder}
                    />
                  )}

                  <div className="flex items-center justify-between gap-2 border-t border-line-subtle pt-3">
                    <Button
                      size="sm"
                      variant="secondary"
                      disabled={currentIdx <= 0}
                      onClick={() => setCurrentIdx((idx) => Math.max(0, idx - 1))}
                    >
                      <ArrowLeft size={14} aria-hidden="true" />
                      <span>{copy.prevBtn}</span>
                    </Button>
                    <Button
                      size="sm"
                      variant="secondary"
                      disabled={currentIdx + 1 >= questions.length}
                      onClick={() => setCurrentIdx((idx) => Math.min(questions.length - 1, idx + 1))}
                    >
                      <span>{copy.nextBtn}</span>
                      <ArrowRight size={14} aria-hidden="true" />
                    </Button>
                  </div>
                </>
              ) : null}

              {submitted ? (
                <div
                  role="status"
                  data-cbt-submitted="true"
                  className="rounded-md border border-ok bg-ok-soft/40 px-3.5 py-2.5 text-ui font-medium text-ok-text"
                >
                  {answeredCount} / {questions.length} · ⚑ {flaggedCount}
                </div>
              ) : null}
            </div>

            <aside
              data-testid="cbt-navigator"
              className="grid content-start gap-3 rounded-lg border border-line-subtle bg-surface-page p-4"
            >
              <div className="flex items-center justify-between text-caption font-semibold text-fg-primary">
                <span>{copy.navigatorTitle}</span>
                <span>
                  {answeredCount}/{questions.length}
                </span>
              </div>
              <div className="grid grid-cols-5 gap-1.5">
                {questions.map((q, idx) => {
                  const isCurrent = idx === currentIdx;
                  const isAnswered = Boolean(answers[q.id]?.trim());
                  const isFlagged = Boolean(flagged[q.id]);
                  return (
                    <button
                      key={q.id}
                      type="button"
                      data-nav-index={idx}
                      data-flagged={isFlagged ? "true" : "false"}
                      onClick={() => setCurrentIdx(idx)}
                      className={clsx(
                        "relative flex h-9 items-center justify-center rounded-sm border text-caption font-medium",
                        isCurrent
                          ? "border-accent bg-accent text-on-accent"
                          : isAnswered
                            ? "border-ok bg-ok-soft text-ok-text"
                            : "border-line-control bg-surface-card text-fg-primary",
                      )}
                    >
                      <span>{q.no}</span>
                      {isFlagged ? (
                        <span
                          aria-hidden="true"
                          className="absolute top-0.5 right-0.5 h-2 w-2 rounded-full bg-warn"
                        />
                      ) : null}
                    </button>
                  );
                })}
              </div>
            </aside>
          </div>
        )}
      </Card>
    </div>
  );
}
