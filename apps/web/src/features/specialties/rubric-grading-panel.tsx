import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Badge,
  Button,
  Card,
  Field,
  SegmentedControl,
  Textarea,
  TrendingUp,
} from "../../ui";
import t from "../../locales/zh-CN.json";
import {
  listRubricGrades,
  specialtyKeys,
  submitRubricGrade,
  type RubricReviewRecord,
  type SpecialtyFollowup,
} from "./api";
import { FollowupSaveError, ScheduleFollowupButton, useCompleteFollowup } from "./followup-card";

const copy = t.specialties.rubricGrade;
type RubricMode = "essay" | "writing" | "translation" | "subjective";

export interface RubricGradingPanelProps {
  courseId: string;
  trackId?: string | null;
  subjectId?: string | null;
  followup?: SpecialtyFollowup;
}

export function RubricGradingPanel({
  courseId,
  trackId,
  subjectId,
  followup,
}: RubricGradingPanelProps) {
  const queries = useQueryClient();
  const complete = useCompleteFollowup(followup);
  const [mode, setMode] = useState<RubricMode>(followup?.first.mode ?? "essay");
  const [promptText, setPromptText] = useState(followup?.first.prompt ?? "");
  const [submissionText, setSubmissionText] = useState("");
  const [secondDraft, setSecondDraft] = useState("");
  const [activeReview, setActiveReview] = useState<RubricReviewRecord | null>(null);

  const historyQuery = useQuery({
    queryKey: specialtyKeys.rubricGrades(courseId),
    queryFn: () => listRubricGrades(courseId),
    enabled: Boolean(courseId) && !followup,
  });

  const gradeMutation = useMutation({
    mutationFn: (opts?: { revisionOfId?: string; textOverride?: string }) =>
      submitRubricGrade(courseId, {
        submission_text: (opts?.textOverride ?? submissionText).trim(),
        prompt_text: promptText.trim(),
        mode,
        track_id: followup?.first.track_id ?? trackId ?? undefined,
        subject_id: followup?.first.subject_id ?? subjectId ?? undefined,
        rubric_path: followup?.first.rubric_path,
        revision_of_id: followup?.source_id ?? opts?.revisionOfId ?? undefined,
      }),
    onSuccess: (review) => {
      setActiveReview(review);
      void queries.invalidateQueries({ queryKey: specialtyKeys.rubricGrades(courseId) });
      if (followup) complete.mutate(review.id);
    },
  });

  const review = activeReview ?? historyQuery.data?.reviews[0] ?? null;

  return (
    <div className="grid gap-4" data-testid="rubric-grading-panel">
      <Card padding="md" className="grid gap-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="grid gap-1">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-title font-semibold text-fg-primary">{copy.title}</h2>
              <Badge tone="warn" data-estimate="true">
                {t.specialties.estimateBadge}
              </Badge>
            </div>
            <p className="text-ui text-fg-secondary">{copy.subtitle}</p>
          </div>
          {!followup ? <SegmentedControl
            value={mode}
            onValueChange={setMode}
            aria-label={copy.title}
            options={[
              { value: "essay", label: "Essay" },
              { value: "writing", label: "Writing" },
              { value: "translation", label: "Translation" },
              { value: "subjective", label: "Subjective" },
            ]}
          /> : null}
        </div>

        <p className="rounded-md border border-line-subtle bg-surface-page px-3 py-2 text-caption text-fg-secondary">
          {t.specialties.estimateNotice}
        </p>

        {!followup ? <Field label={copy.promptLabel}>
          <Textarea
            rows={2}
            value={promptText}
            onChange={(event) => setPromptText(event.target.value)}
            aria-label={copy.promptLabel}
          />
        </Field> : null}

        <Field label={copy.answerLabel} required>
          <Textarea
            rows={5}
            value={submissionText}
            onChange={(event) => setSubmissionText(event.target.value)}
            aria-label={copy.answerLabel}
          />
        </Field>

        <div>
          <Button
            variant="primary"
            pending={gradeMutation.isPending || complete.isPending}
            disabled={!submissionText.trim() || (Boolean(followup) && Boolean(activeReview))}
            onClick={() => gradeMutation.mutate(undefined)}
          >
            <span>{copy.gradeBtn}</span>
          </Button>
        </div>

        {gradeMutation.isError ? (
          <p role="alert" className="text-ui text-danger-text">
            {t.specialties.common.error}
          </p>
        ) : null}

        {complete.isError && activeReview ? (
          <FollowupSaveError retry={() => complete.mutate(activeReview.id)} />
        ) : null}

        {review && !followup ? (
          <div className="grid gap-4 border-t border-line-subtle pt-4" data-testid="rubric-review-result">
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-accent/30 bg-accent-soft/40 p-4">
              <div className="grid gap-1">
                <span className="text-caption font-medium text-fg-secondary">
                  {copy.totalEstimate}
                </span>
                <div className="flex flex-wrap items-center gap-2">
                  <strong className="text-headline font-semibold text-fg-primary">
                    {review.scores.overall.low} – {review.scores.overall.high}{" "}
                    {review.scores.overall.unit}
                  </strong>
                  <Badge tone="warn" data-estimate="true">
                    {t.specialties.estimateBadge}
                  </Badge>
                </div>
              </div>
              {review.basis.rubric_title ? (
                <Badge tone="neutral">{review.basis.rubric_title}</Badge>
              ) : null}
            </div>

            <div className="grid gap-2.5">
              <h3 className="text-ui font-semibold text-fg-primary">{copy.dimensionsTitle}</h3>
              <div className="grid gap-2.5 sm:grid-cols-2">
                {review.scores.dimensions.map((dim) => (
                  <div
                    key={dim.id}
                    className="grid gap-2 rounded-md border border-line-subtle bg-surface-page p-3.5"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-medium text-fg-primary">{dim.name}</span>
                      <div className="flex items-center gap-1.5">
                        <span className="font-mono font-semibold text-accent-strong">
                          {dim.score} ({dim.range.low}–{dim.range.high})
                        </span>
                        <Badge tone="warn" data-estimate="true">
                          {t.specialties.estimateBadge}
                        </Badge>
                      </div>
                    </div>
                    {dim.feedback ? (
                      <p className="text-caption text-fg-secondary">{dim.feedback}</p>
                    ) : null}
                    {dim.evidence_quotes.length > 0 ? (
                      <ul className="grid gap-1">
                        {dim.evidence_quotes.map((quote, idx) => (
                          <li
                            key={idx}
                            className="rounded-sm border-l-2 border-accent bg-surface-card px-2.5 py-1 text-caption text-fg-secondary"
                          >
                            “{quote}”
                          </li>
                        ))}
                      </ul>
                    ) : null}
                    {dim.feedback || dim.evidence_quotes.length ? (
                      <ScheduleFollowupButton
                        key={review.id}
                        courseId={courseId}
                        kind="rubric_grading"
                        sourceId={review.id}
                        focusKey={dim.id}
                      />
                    ) : null}
                  </div>
                ))}
              </div>
            </div>

            {review.feedback.sentence_rewrites.length > 0 ? (
              <div className="grid gap-2" data-testid="rubric-rewrite-diff">
                <h3 className="text-ui font-semibold text-fg-primary">{copy.rewriteDiffTitle}</h3>
                {review.feedback.sentence_rewrites.map((rw, idx) => (
                  <div
                    key={idx}
                    className="grid gap-1.5 rounded-md border border-line-subtle bg-surface-page p-3 text-caption"
                  >
                    <p className="text-retry-text line-through">{rw.original}</p>
                    <p className="font-medium text-ok-text">{rw.suggested}</p>
                    {rw.reason ? <p className="text-fg-secondary">{rw.reason}</p> : null}
                  </div>
                ))}
              </div>
            ) : null}

            {review.revision_diff ? (
              <div
                data-testid="rubric-revision-diff"
                className="grid gap-2.5 rounded-lg border border-ok bg-ok-soft/40 p-4"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="inline-flex items-center gap-1.5 text-ui font-semibold text-fg-primary">
                    <TrendingUp size={15} aria-hidden="true" />
                    <span>{copy.secondDraftDiffTitle}</span>
                  </span>
                  <Badge tone={review.revision_diff.improved ? "ok" : "neutral"}>
                    {copy.deltaImproved.replace(
                      "{delta}",
                      String(review.revision_diff.overall_delta),
                    )}
                  </Badge>
                </div>
                <div className="flex flex-wrap gap-2">
                  {review.revision_diff.dimension_deltas.map((dd) => (
                    <Badge key={dd.dimension_id} tone={(dd.delta ?? 0) > 0 ? "ok" : "neutral"}>
                      {dd.name}: {dd.previous_score ?? "—"} → {dd.current_score}
                    </Badge>
                  ))}
                </div>
              </div>
            ) : null}

            <div className="grid gap-3 border-t border-line-subtle pt-3">
              <Field label={copy.secondDraftLabel}>
                <Textarea
                  rows={4}
                  value={secondDraft}
                  onChange={(event) => setSecondDraft(event.target.value)}
                  aria-label={copy.secondDraftLabel}
                />
              </Field>
              <div>
                <Button
                  variant="secondary"
                  pending={gradeMutation.isPending}
                  disabled={!secondDraft.trim()}
                  onClick={() =>
                    gradeMutation.mutate({
                      revisionOfId: review.id,
                      textOverride: secondDraft,
                    })
                  }
                >
                  <span>{copy.gradeSecondBtn}</span>
                </Button>
              </div>
            </div>
          </div>
        ) : null}
      </Card>
    </div>
  );
}
