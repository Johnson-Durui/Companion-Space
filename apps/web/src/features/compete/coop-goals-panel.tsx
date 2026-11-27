import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Badge,
  Button,
  Card,
  EmptyState,
  Field,
  Plus,
  Target,
  TextInput,
  Trash2,
} from "../../ui";
import t from "../../locales/zh-CN.json";
import {
  competeKeys,
  createCoopGoal,
  deleteCoopGoal,
  incrementCoopGoal,
  listCoopGoals,
} from "./api";

const copy = t.compete.coopGoals;

export interface CoopGoalsPanelProps {
  courseId?: string;
}

export function CoopGoalsPanel({ courseId }: CoopGoalsPanelProps) {
  const queries = useQueryClient();
  const [title, setTitle] = useState("");
  const [targetCount, setTargetCount] = useState("50");

  const goalsQuery = useQuery({
    queryKey: competeKeys.coopGoals(courseId),
    queryFn: () => listCoopGoals(courseId),
  });

  const createMutation = useMutation({
    mutationFn: () =>
      createCoopGoal({
        space_id: courseId || null,
        title: title.trim(),
        target_count: Math.max(1, Math.min(10000, Number(targetCount) || 50)),
      }),
    onSuccess: () => {
      setTitle("");
      void queries.invalidateQueries({ queryKey: competeKeys.coopGoals(courseId) });
    },
  });

  const contributeMutation = useMutation({
    mutationFn: ({ goalId, delta }: { goalId: string; delta: number }) =>
      incrementCoopGoal(goalId, delta),
    onSuccess: () => {
      void queries.invalidateQueries({ queryKey: competeKeys.coopGoals(courseId) });
    },
  });

  const deleteMutation = useMutation({
    mutationFn: (goalId: string) => deleteCoopGoal(goalId),
    onSuccess: () => {
      void queries.invalidateQueries({ queryKey: competeKeys.coopGoals(courseId) });
    },
  });

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!title.trim()) return;
    createMutation.mutate();
  }

  return (
    <div className="grid gap-5" data-testid="coop-goals-panel">
      <Card padding="md" className="grid gap-4">
        <div className="grid gap-1">
          <div className="flex items-center gap-2">
            <Target size={18} className="text-accent" aria-hidden="true" />
            <h2 className="text-title font-semibold text-fg-primary">{copy.title}</h2>
          </div>
          <p className="text-ui text-fg-secondary">{copy.subtitle}</p>
        </div>

        <form className="grid gap-3 sm:grid-cols-[1fr_9rem_auto] sm:items-end" onSubmit={handleSubmit}>
          <Field label={copy.goalNameLabel} required>
            <TextInput
              value={title}
              onChange={(event) => setTitle(event.target.value)}
              placeholder={copy.goalNamePlaceholder}
              maxLength={100}
              required
            />
          </Field>
          <Field label={copy.targetCountLabel} required>
            <TextInput
              type="number"
              min={1}
              max={10000}
              value={targetCount}
              onChange={(event) => setTargetCount(event.target.value)}
              required
            />
          </Field>
          <Button
            type="submit"
            variant="primary"
            pending={createMutation.isPending}
            disabled={!title.trim()}
          >
            <Plus size={14} aria-hidden="true" />
            <span>{copy.createBtn}</span>
          </Button>
        </form>

        {createMutation.isError ? (
          <p role="alert" className="text-ui text-danger-text">
            {t.compete.common.error}
          </p>
        ) : null}
      </Card>

      {goalsQuery.data && goalsQuery.data.length > 0 ? (
        <div className="grid gap-3">
          {goalsQuery.data.map((goal) => {
            const pct = Math.min(100, Math.round(goal.progress_ratio * 100));
            return (
              <Card key={goal.id} padding="md" className="grid gap-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <h3 className="text-ui font-semibold text-fg-primary">{goal.title}</h3>
                    {goal.status === "completed" ? (
                      <Badge tone="ok">{copy.completedBadge}</Badge>
                    ) : null}
                  </div>
                  <span className="text-caption font-medium text-fg-secondary">
                    {copy.progressText
                      .replace("{current}", String(goal.current_count))
                      .replace("{target}", String(goal.target_count))}
                  </span>
                </div>

                <div
                  className="cs-coop-bar"
                  role="progressbar"
                  aria-valuenow={pct}
                  aria-valuemin={0}
                  aria-valuemax={100}
                >
                  <div className="cs-coop-fill" style={{ width: `${pct}%` }} />
                </div>

                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <Button
                      size="sm"
                      variant="primary"
                      pending={contributeMutation.isPending}
                      onClick={() => contributeMutation.mutate({ goalId: goal.id, delta: 1 })}
                    >
                      <span>{copy.contributeBtn}</span>
                    </Button>
                    <Button
                      size="sm"
                      variant="secondary"
                      pending={contributeMutation.isPending}
                      onClick={() => contributeMutation.mutate({ goalId: goal.id, delta: 5 })}
                    >
                      <span>+5</span>
                    </Button>
                  </div>
                  <Button
                    size="sm"
                    variant="ghost"
                    onClick={() => deleteMutation.mutate(goal.id)}
                    aria-label={t.common.remove}
                  >
                    <Trash2 size={14} aria-hidden="true" />
                  </Button>
                </div>
              </Card>
            );
          })}
        </div>
      ) : (
        <EmptyState title={copy.empty} />
      )}
    </div>
  );
}
