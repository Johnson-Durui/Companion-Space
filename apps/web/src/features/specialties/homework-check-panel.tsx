import { useState, type ChangeEvent } from "react";
import { useMutation } from "@tanstack/react-query";
import {
  Badge,
  Button,
  Card,
  CheckCircle2,
  Field,
  HelpCircle,
  Lightbulb,
  MessageSquareText,
  TextInput,
  Textarea,
  Upload,
  XCircle,
} from "../../ui";
import { explainReading } from "../../app/answer-reading";
import t from "../../locales/zh-CN.json";
import {
  reviseHomeworkItem,
  submitHomeworkCheck,
  submitTeachBack,
  type HomeworkCheckResult,
  type HomeworkReviseResult,
  type TeachBackResult,
} from "./api";
import { fileToBase64 } from "./specialties-helpers";

const copy = t.specialties.homeworkCheck;

export interface HomeworkCheckPanelProps {
  courseId: string;
}

export function HomeworkCheckPanel({ courseId }: HomeworkCheckPanelProps) {
  const [pageText, setPageText] = useState("");
  const [photoPayload, setPhotoPayload] = useState<{ base64: string; mime: string; name: string } | null>(null);
  const [checkResult, setCheckResult] = useState<HomeworkCheckResult | null>(null);
  const [selfExplanations, setSelfExplanations] = useState<Record<string, string>>({});
  const [revisedAnswers, setRevisedAnswers] = useState<Record<string, string>>({});
  const [revisions, setRevisions] = useState<Record<string, HomeworkReviseResult>>({});

  // Teach-the-Tutor state
  const [teachTopic, setTeachTopic] = useState("");
  const [teachPointsInput, setTeachPointsInput] = useState("");
  const [teachExplanation, setTeachExplanation] = useState("");
  const [teachResult, setTeachResult] = useState<TeachBackResult | null>(null);

  const checkMutation = useMutation({
    mutationFn: () =>
      submitHomeworkCheck(courseId, {
        page_text: pageText.trim() || undefined,
        image_b64: photoPayload?.base64 ?? undefined,
        image_mime: photoPayload?.mime ?? undefined,
      }),
    onSuccess: (res) => {
      setCheckResult(res);
      setRevisions({});
    },
  });

  const reviseMutation = useMutation({
    mutationFn: (params: {
      itemNo: string;
      requestHint: boolean;
      skipSelfExplain?: boolean;
    }) => {
      if (!checkResult) throw new Error("homework_check_not_found");
      return reviseHomeworkItem(courseId, {
        check_id: checkResult.check_id,
        item_no: params.itemNo,
        revised_answer: revisedAnswers[params.itemNo]?.trim() || undefined,
        self_explanation: selfExplanations[params.itemNo]?.trim() || undefined,
        skip_self_explanation: Boolean(params.skipSelfExplain),
        request_hint: params.requestHint,
      });
    },
    onSuccess: (res) => {
      setRevisions((prev) => ({ ...prev, [res.item_no]: res }));
    },
  });

  const teachMutation = useMutation({
    mutationFn: () => {
      const points = teachPointsInput
        .split(/[\n,;]+/)
        .map((p) => p.trim())
        .filter(Boolean);
      return submitTeachBack(courseId, {
        topic: teachTopic.trim() || copy.teachBackTitle,
        key_points: points.length > 0 ? points : [teachTopic.trim() || copy.teachBackTitle],
        student_explanation: teachExplanation.trim(),
      });
    },
    onSuccess: (res) => {
      setTeachResult(res);
    },
  });

  async function handlePhotoUpload(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    if (!file) return;
    const encoded = await fileToBase64(file);
    setPhotoPayload({ ...encoded, name: file.name });
  }

  return (
    <div className="grid gap-5" data-testid="homework-check-panel">
      <Card padding="md" className="grid gap-4">
        <div className="grid gap-1">
          <h2 className="text-title font-semibold text-fg-primary">{copy.title}</h2>
          <p className="text-ui text-fg-secondary">{copy.subtitle}</p>
        </div>

        <p
          data-spoiler-free-notice="true"
          className="rounded-md border border-line-subtle bg-surface-page px-3 py-2 text-caption text-fg-secondary"
        >
          {copy.noSpoilerNote}
        </p>

        <Field label={copy.textLabel}>
          <Textarea
            rows={4}
            value={pageText}
            onChange={(event) => setPageText(event.target.value)}
            aria-label={copy.textLabel}
          />
        </Field>

        <div className="flex flex-wrap items-center gap-3">
          <label className="button quiet cursor-pointer">
            <Upload size={14} aria-hidden="true" />
            <span>{photoPayload ? photoPayload.name : copy.photoLabel}</span>
            <input
              type="file"
              accept="image/*"
              className="sr-only"
              onChange={(event) => void handlePhotoUpload(event)}
            />
          </label>
          <Button
            variant="primary"
            pending={checkMutation.isPending}
            disabled={!pageText.trim() && !photoPayload}
            onClick={() => checkMutation.mutate()}
          >
            <span>{copy.submitBtn}</span>
          </Button>
        </div>

        {checkMutation.isError ? (
          <p role="alert" className="text-ui text-danger-text">
            {t.specialties.common.error}
          </p>
        ) : null}

        {checkResult ? (
          <div className="grid gap-3" data-testid="homework-check-results">
            <div className="flex flex-wrap items-center gap-2 text-caption">
              <Badge tone="ok">{copy.verdictCorrect}: {checkResult.summary.correct}</Badge>
              <Badge tone="retry">{copy.verdictWrong}: {checkResult.summary.incorrect}</Badge>
              <Badge tone="warn">{copy.verdictUncertain}: {checkResult.summary.uncertain}</Badge>
            </div>

            {checkResult.items.map((item) => {
              const rev = revisions[item.item_no];
              const status = rev?.status ?? item.status;
              const attempts = rev?.attempt_count ?? item.attempt_count;
              const revealed = rev?.answer_revealed ?? item.answer_revealed;
              const demo = rev?.demonstration ?? item.demonstration;
              const nextHintLevel = Math.min(3, attempts + 1);

              return (
                <article
                  key={item.item_no}
                  data-homework-item={item.item_no}
                  data-item-status={status}
                  data-spoiler-free={revealed ? "false" : "true"}
                  className="grid gap-3 rounded-lg border border-line-default bg-surface-page p-4"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <strong className="text-ui font-semibold text-fg-primary">
                      #{item.item_no} · {item.stem}
                    </strong>
                    {status === "correct" ? (
                      <Badge tone="ok" icon={<CheckCircle2 size={12} aria-hidden="true" />}>
                        {copy.verdictCorrect}
                      </Badge>
                    ) : status === "uncertain" ? (
                      <Badge tone="warn" icon={<HelpCircle size={12} aria-hidden="true" />}>
                        {copy.verdictUncertain}
                      </Badge>
                    ) : status === "skipped" || status === "unreadable" ? (
                      <Badge tone="warn" icon={<HelpCircle size={12} aria-hidden="true" />}>
                        {status === "skipped" ? copy.verdictSkipped : copy.verdictUnreadable}
                      </Badge>
                    ) : (
                      <Badge tone="retry" icon={<XCircle size={12} aria-hidden="true" />}>
                        {copy.verdictWrong}
                      </Badge>
                    )}
                  </div>

                  {status === "uncertain" && item.uncertain_reason ? (
                    <p className="text-caption text-warn-text">
                      {copy.uncertainReasons[item.uncertain_reason as keyof typeof copy.uncertainReasons] ?? copy.verdictUncertain}
                    </p>
                  ) : null}
                  {item.reading && status !== "correct" ? (
                    <p className="text-caption text-warn-text">{explainReading(item.reading)}</p>
                  ) : null}

                  {status === "incorrect" || status === "skipped" || status === "unreadable" ? (
                    <div className="grid gap-2.5 border-t border-line-subtle pt-3">
                      <Field label={copy.selfExplainLabel}>
                        <TextInput
                          value={selfExplanations[item.item_no] ?? ""}
                          onChange={(event) =>
                            setSelfExplanations((prev) => ({
                              ...prev,
                              [item.item_no]: event.target.value,
                            }))
                          }
                          placeholder={copy.selfExplainPlaceholder}
                        />
                      </Field>
                      <div className="grid gap-2 sm:grid-cols-[1fr_auto_auto] sm:items-center">
                        <TextInput
                          value={revisedAnswers[item.item_no] ?? ""}
                          onChange={(event) =>
                            setRevisedAnswers((prev) => ({
                              ...prev,
                              [item.item_no]: event.target.value,
                            }))
                          }
                          aria-label={`#${item.item_no}`}
                        />
                        <Button
                          size="sm"
                          variant="secondary"
                          pending={reviseMutation.isPending}
                          onClick={() =>
                            reviseMutation.mutate({ itemNo: item.item_no, requestHint: true })
                          }
                        >
                          <Lightbulb size={14} aria-hidden="true" />
                          <span>
                            {attempts >= 2
                              ? copy.workedDemoBtn
                              : copy.nextHintBtn.replace("{level}", String(nextHintLevel))}
                          </span>
                        </Button>
                        <Button
                          size="sm"
                          variant="primary"
                          pending={reviseMutation.isPending}
                          disabled={!revisedAnswers[item.item_no]?.trim()}
                          onClick={() =>
                            reviseMutation.mutate({
                              itemNo: item.item_no,
                              requestHint: false,
                              skipSelfExplain: !selfExplanations[item.item_no]?.trim(),
                            })
                          }
                        >
                          <span>{t.specialties.common.submit}</span>
                        </Button>
                      </div>

                      {!revealed ? (
                        <p className="text-caption text-fg-tertiary">{copy.workedDemoUnlockHint}</p>
                      ) : null}

                      {rev?.hint ? (
                        <div className="rounded-md border border-accent/30 bg-accent-soft/50 px-3 py-2 text-ui text-fg-primary">
                          {rev.hint}
                        </div>
                      ) : null}

                      {revealed && demo ? (
                        <div
                          data-worked-demo="true"
                          className="grid gap-1.5 rounded-md border border-ok bg-ok-soft/40 p-3 text-ui"
                        >
                          <strong className="font-semibold text-ok-text">
                            {demo.verified_answer}
                          </strong>
                          <p className="text-fg-primary">{demo.worked_explanation}</p>
                        </div>
                      ) : null}
                    </div>
                  ) : null}
                </article>
              );
            })}
          </div>
        ) : null}
      </Card>

      <Card padding="md" className="grid gap-4" data-testid="teach-back-panel">
        <div className="grid gap-1">
          <div className="flex items-center gap-2">
            <MessageSquareText size={18} className="text-accent" aria-hidden="true" />
            <h2 className="text-title font-semibold text-fg-primary">{copy.teachBackTitle}</h2>
          </div>
          <p className="text-ui text-fg-secondary">{copy.teachBackSubtitle}</p>
        </div>

        <div className="grid gap-3 md:grid-cols-2">
          <Field label={copy.teachBackTitle}>
            <TextInput
              value={teachTopic}
              onChange={(event) => setTeachTopic(event.target.value)}
            />
          </Field>
          <Field label={copy.coveredPoints}>
            <TextInput
              value={teachPointsInput}
              onChange={(event) => setTeachPointsInput(event.target.value)}
            />
          </Field>
        </div>

        <Field label={copy.teachBackSubtitle}>
          <Textarea
            rows={4}
            value={teachExplanation}
            onChange={(event) => setTeachExplanation(event.target.value)}
            placeholder={copy.teachBackPlaceholder}
          />
        </Field>

        <div>
          <Button
            variant="primary"
            pending={teachMutation.isPending}
            disabled={!teachExplanation.trim()}
            onClick={() => teachMutation.mutate()}
          >
            <span>{copy.teachBackSubmit}</span>
          </Button>
        </div>

        {teachResult ? (
          <div className="grid gap-3 rounded-lg border border-line-default bg-surface-page p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <strong className="text-ui font-semibold text-fg-primary">
                {copy.coverageLabel.replace(
                  "{pct}",
                  String(Math.round(teachResult.coverage_ratio * 100)),
                )}
              </strong>
              <Badge tone={teachResult.passed ? "ok" : "warn"}>
                {teachResult.required_covered} / {teachResult.required_total}
              </Badge>
            </div>
            <div
              className="cs-specialty-progress"
              role="progressbar"
              aria-valuenow={Math.round(teachResult.coverage_ratio * 100)}
              aria-valuemin={0}
              aria-valuemax={100}
            >
              <div
                className="cs-specialty-progress-fill"
                style={{ width: `${Math.round(teachResult.coverage_ratio * 100)}%` }}
              />
            </div>

            {teachResult.missing_points.length > 0 ? (
              <div className="grid gap-1.5">
                <span className="text-caption font-medium text-fg-secondary">
                  {copy.missingPoints}
                </span>
                <div className="flex flex-wrap gap-1.5">
                  {teachResult.missing_points.map((pt) => (
                    <Badge key={pt.id} tone="warn">
                      {pt.text}
                    </Badge>
                  ))}
                </div>
              </div>
            ) : null}
          </div>
        ) : null}
      </Card>
    </div>
  );
}
