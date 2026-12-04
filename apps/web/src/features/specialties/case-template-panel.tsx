import { useMemo, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router";
import { addNoteBlock, notesKeys } from "../notes/api";
import { Badge, Button, Card, CheckCircle2, Field, Layers, TextInput, Textarea } from "../../ui";
import t from "../../locales/zh-CN.json";
import { buildCaseTemplate, type CaseTemplateResult } from "./api";
import { normalizeCaseSteps, type TrackCaseStepConfig } from "./specialties-helpers";

const copy = t.specialties.caseTemplate;

export interface CaseTemplatePanelProps {
  courseId: string;
  trackId?: string | null;
  configuredSteps?: Array<string | TrackCaseStepConfig> | null;
}

export function CaseTemplatePanel({
  courseId,
  trackId,
  configuredSteps,
}: CaseTemplatePanelProps) {
  const steps = useMemo(() => normalizeCaseSteps(configuredSteps), [configuredSteps]);
  const [title, setTitle] = useState("");
  const [caseText, setCaseText] = useState("");
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [result, setResult] = useState<CaseTemplateResult | null>(null);
  const [previous, setPrevious] = useState<CaseTemplateResult | null>(null);
  const queries = useQueryClient();
  const save = useMutation({
    mutationFn: (body: { title: string; content: string }) =>
      addNoteBlock(courseId, "quick", {
        ...body, block_type: "text", default_title: t.notes.defaultQuickTitle,
      }),
    onSuccess: () => queries.invalidateQueries({ queryKey: notesKeys.list(courseId) }),
  });

  const buildMutation = useMutation({
    mutationFn: () =>
      buildCaseTemplate(courseId, {
        title: title.trim() || copy.title,
        case_text: caseText.trim(),
        step_inputs: drafts,
        track_id: trackId ?? undefined,
      }),
    onSuccess: (res) => {
      const prompt = (r: CaseTemplateResult) => r.blocks.find((b) => b.id === "case_prompt")?.content;
      if (!result || result.title !== res.title || prompt(result) !== prompt(res)) {
        setPrevious(null);
      } else if (res.steps.some((step, i) => step.draft !== result.steps[i]?.draft)) {
        setPrevious(result);
      }
      setResult(res);
      save.reset();
    },
  });
  const priorSteps = new Map(previous?.steps.map((s) => [s.id, s.draft]));
  const noteContent = result && [
    result.blocks.find((b) => b.id === "case_prompt")?.content,
    ...result.steps.map((s) => {
      const prior = priorSteps.get(s.id);
      return [
        s.label,
        prior !== undefined && prior !== s.draft && `${copy.before} ${prior || copy.blank}`,
        s.draft || copy.blank,
      ].filter(Boolean).join("\n");
    }),
  ].filter(Boolean).join("\n\n");

  return (
    <div className="grid gap-4" data-testid="case-template-panel">
      <Card padding="md" className="grid gap-4">
        <div className="grid gap-1">
          <div className="flex items-center gap-2">
            <Layers size={18} className="text-accent" aria-hidden="true" />
            <h2 className="text-title font-semibold text-fg-primary">{copy.title}</h2>
          </div>
          <p className="text-ui text-fg-secondary">{copy.subtitle}</p>
        </div>

        <Field label={copy.title}>
          <TextInput value={title} onChange={(event) => setTitle(event.target.value)} />
        </Field>

        <Field label={copy.casePromptLabel}>
          <Textarea
            rows={4}
            value={caseText}
            onChange={(event) => setCaseText(event.target.value)}
            aria-label={copy.casePromptLabel}
          />
        </Field>

        <div className="grid gap-3 md:grid-cols-2">
          {steps.map((step, idx) => (
            <div
              key={step.id}
              className="grid gap-2 rounded-md border border-line-subtle bg-surface-page p-3.5"
            >
              <div className="flex items-center justify-between gap-2">
                <strong className="text-ui font-semibold text-fg-primary">
                  {idx + 1}. {step.label}
                </strong>
                {drafts[step.id]?.trim() ? (
                  <CheckCircle2 size={15} className="text-ok" aria-hidden="true" />
                ) : null}
              </div>
              {step.hint ? <p className="text-caption text-fg-secondary">{step.hint}</p> : null}
              <Textarea
                rows={3}
                value={drafts[step.id] ?? ""}
                onChange={(event) =>
                  setDrafts((prev) => ({ ...prev, [step.id]: event.target.value }))
                }
                placeholder={copy.stepPlaceholder}
                aria-label={step.label}
              />
            </div>
          ))}
        </div>

        <div>
          <Button
            variant="primary"
            pending={buildMutation.isPending}
            disabled={save.isPending}
            onClick={() => buildMutation.mutate()}
          >
            <span>{copy.checkBtn}</span>
          </Button>
        </div>

        {buildMutation.isError ? (
          <p role="alert" className="text-ui text-danger-text">
            {t.specialties.common.error}
          </p>
        ) : null}

        {result ? (
          <div className="grid gap-3 border-t border-line-subtle pt-4" data-testid="case-template-board">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-ui font-semibold text-fg-primary">{copy.feedbackTitle}</h3>
              <Badge tone={result.completed_steps === result.step_count ? "ok" : "accent"}>
                {result.completed_steps} / {result.step_count}
              </Badge>
            </div>
            <div className="grid gap-2">
              {result.steps.map((step) => (
                <div
                  key={step.block_id}
                  className="grid gap-1 rounded-md border border-line-subtle bg-surface-page p-3"
                >
                  <div className="flex items-center justify-between gap-2">
                    <strong className="text-ui font-semibold text-fg-primary">
                      {step.order}. {step.label}
                    </strong>
                    <Badge tone={step.completed ? "ok" : "neutral"}>
                      {step.completed ? "✓" : "…"}
                    </Badge>
                  </div>
                  <p className="text-caption text-fg-secondary">{step.draft || step.hint || "—"}</p>
                  {priorSteps.has(step.id) && priorSteps.get(step.id) !== step.draft && (
                    <p className="text-caption text-fg-secondary">{copy.before} {priorSteps.get(step.id) || copy.blank}</p>
                  )}
                </div>
              ))}
            </div>
            {noteContent && (
              <div className="flex flex-wrap items-center gap-3">
                <Button
                  variant="secondary"
                  pending={save.isPending}
                  disabled={buildMutation.isPending || save.isSuccess || noteContent.length > 8000 || result.completed_steps === 0}
                  onClick={() => save.mutate({ title: result.title.slice(0, 120), content: noteContent })}
                >{save.isSuccess ? copy.saved : copy.save}</Button>
                {save.isSuccess && <Link className="text-ui text-accent-strong" to={`/courses/${courseId}/notes`}>{copy.openNotes}</Link>}
                {save.isError && <span role="alert">{t.specialties.common.error}</span>}
                {noteContent.length > 8000 && <span role="status">{copy.noteLimit}</span>}
              </div>
            )}
          </div>
        ) : null}
      </Card>
    </div>
  );
}
