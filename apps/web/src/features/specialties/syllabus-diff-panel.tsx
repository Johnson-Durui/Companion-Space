import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Badge, Button, Card, Check, Field, Textarea, TrendingUp } from "../../ui";
import t from "../../locales/zh-CN.json";
import {
  applySyllabusDiffWeights,
  createSyllabusDiff,
  listSyllabusDiffs,
  specialtyKeys,
  type SyllabusDiffRecord,
} from "./api";

const copy = t.specialties.syllabusDiff;

export interface SyllabusDiffPanelProps {
  courseId: string;
  trackId?: string | null;
}

export function SyllabusDiffPanel({ courseId, trackId }: SyllabusDiffPanelProps) {
  const queries = useQueryClient();
  const [oldText, setOldText] = useState("");
  const [newText, setNewText] = useState("");
  const [activeDiff, setActiveDiff] = useState<SyllabusDiffRecord | null>(null);

  const historyQuery = useQuery({
    queryKey: specialtyKeys.syllabusDiffs(courseId),
    queryFn: () => listSyllabusDiffs(courseId),
    enabled: Boolean(courseId),
  });

  const diffMutation = useMutation({
    mutationFn: () =>
      createSyllabusDiff(courseId, {
        old_text: oldText.trim(),
        new_text: newText.trim(),
        track_id: trackId ?? undefined,
      }),
    onSuccess: (created) => {
      setActiveDiff(created);
      void queries.invalidateQueries({ queryKey: specialtyKeys.syllabusDiffs(courseId) });
    },
  });

  const applyMutation = useMutation({
    mutationFn: (diffId: string) =>
      applySyllabusDiffWeights(courseId, diffId, {
        track_id: trackId ?? undefined,
      }),
    onSuccess: (updated) => {
      setActiveDiff(updated);
      void queries.invalidateQueries({ queryKey: specialtyKeys.syllabusDiffs(courseId) });
    },
  });

  const record = activeDiff ?? historyQuery.data?.diffs[0] ?? null;
  const adjustments = record?.adjustments ?? record?.synthesis.applied_adjustments ?? [];

  return (
    <div className="grid gap-4" data-testid="syllabus-diff-panel">
      <Card padding="md" className="grid gap-4">
        <div className="grid gap-1">
          <h2 className="text-title font-semibold text-fg-primary">{copy.title}</h2>
          <p className="text-ui text-fg-secondary">{copy.subtitle}</p>
        </div>

        <div className="grid gap-3 md:grid-cols-2">
          <Field label={copy.oldLabel} required>
            <Textarea
              rows={5}
              value={oldText}
              onChange={(event) => setOldText(event.target.value)}
              aria-label={copy.oldLabel}
            />
          </Field>
          <Field label={copy.newLabel} required>
            <Textarea
              rows={5}
              value={newText}
              onChange={(event) => setNewText(event.target.value)}
              aria-label={copy.newLabel}
            />
          </Field>
        </div>

        <div>
          <Button
            variant="primary"
            pending={diffMutation.isPending}
            disabled={!oldText.trim() || !newText.trim()}
            onClick={() => diffMutation.mutate()}
          >
            <span>{copy.compareBtn}</span>
          </Button>
        </div>

        {diffMutation.isError ? (
          <p role="alert" className="text-ui text-danger-text">
            {t.specialties.common.error}
          </p>
        ) : null}

        {record ? (
          <div className="grid gap-4 border-t border-line-subtle pt-4" data-testid="syllabus-diff-result">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-2 text-caption">
                <Badge tone="ok">{copy.addedTitle}: {record.diff.added.length}</Badge>
                <Badge tone="danger">{copy.removedTitle}: {record.diff.removed.length}</Badge>
                <Badge tone="warn">{copy.changedTitle}: {record.diff.modified.length}</Badge>
              </div>
              {record.applied_weights ? (
                <Badge tone="ok" icon={<Check size={12} aria-hidden="true" />}>
                  {copy.boostApplied}
                </Badge>
              ) : (
                <Button
                  size="sm"
                  variant="primary"
                  pending={applyMutation.isPending}
                  onClick={() => applyMutation.mutate(record.id)}
                >
                  <TrendingUp size={14} aria-hidden="true" />
                  <span>{copy.applyBoostBtn}</span>
                </Button>
              )}
            </div>

            <div className="grid gap-3 md:grid-cols-3">
              <div className="grid content-start gap-2 rounded-md border border-ok bg-ok-soft/30 p-3">
                <h3 className="text-caption font-semibold text-ok-text">{copy.addedTitle}</h3>
                <ul className="grid gap-1 text-caption text-fg-primary">
                  {record.diff.added.map((line, idx) => (
                    <li key={idx}>+ {line}</li>
                  ))}
                </ul>
              </div>

              <div className="grid content-start gap-2 rounded-md border border-danger bg-danger-soft/30 p-3">
                <h3 className="text-caption font-semibold text-danger-text">{copy.removedTitle}</h3>
                <ul className="grid gap-1 text-caption text-fg-primary">
                  {record.diff.removed.map((line, idx) => (
                    <li key={idx}>- {line}</li>
                  ))}
                </ul>
              </div>

              <div className="grid content-start gap-2 rounded-md border border-warn bg-warn-soft/30 p-3">
                <h3 className="text-caption font-semibold text-warn-text">{copy.changedTitle}</h3>
                <ul className="grid gap-1.5 text-caption text-fg-primary">
                  {record.diff.modified.map((item, idx) => (
                    <li key={idx} className="grid gap-0.5">
                      <span className="text-fg-tertiary line-through">{item.old}</span>
                      <span>→ {item.new}</span>
                    </li>
                  ))}
                </ul>
              </div>
            </div>

            {adjustments.length > 0 ? (
              <div className="flex flex-wrap gap-2">
                {adjustments.map((adj) => (
                  <Badge key={adj.kp_id} tone="accent">
                    {adj.kp_name}: {adj.before_weight.toFixed(2)} → {adj.after_weight.toFixed(2)}
                  </Badge>
                ))}
              </div>
            ) : null}
          </div>
        ) : null}
      </Card>
    </div>
  );
}
