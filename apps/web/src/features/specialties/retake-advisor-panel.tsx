import { useMemo, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { Link } from "react-router";
import { ArrowRight, Badge, Button, Card, Field, TextInput, TrendingUp } from "../../ui";
import t from "../../locales/zh-CN.json";
import { analyzeRetakeAdvisor, type RetakeAdvisorResult } from "./api";
import type { CourseTrackSpec } from "./specialties-helpers";

const copy = t.specialties.retakeAdvisor;

export interface RetakeAdvisorPanelProps {
  courseId: string;
  track?: CourseTrackSpec | null;
}

export function RetakeAdvisorPanel({ courseId, track }: RetakeAdvisorPanelProps) {
  const defaultSections = useMemo(() => {
    if (track?.exam?.sections && track.exam.sections.length > 0) {
      return track.exam.sections.map((sec) => ({ id: sec.id, name: sec.name }));
    }
    return [
      { id: "listening", name: "Listening" },
      { id: "reading", name: "Reading" },
      { id: "writing", name: "Writing" },
      { id: "speaking", name: "Speaking" },
    ];
  }, [track]);

  const [scores, setScores] = useState<Record<string, string>>(() =>
    Object.fromEntries(defaultSections.map((sec) => [sec.id, "6.0"])),
  );
  const [targetOverall, setTargetOverall] = useState("7.0");
  const [result, setResult] = useState<RetakeAdvisorResult | null>(null);

  const analyzeMutation = useMutation({
    mutationFn: () => {
      const numericScores: Record<string, number> = {};
      for (const sec of defaultSections) {
        const parsed = Number(scores[sec.id]);
        if (Number.isFinite(parsed) && parsed >= 0) {
          numericScores[sec.id] = parsed;
        }
      }
      return analyzeRetakeAdvisor(courseId, {
        current_scores: numericScores,
        target_overall: Number(targetOverall) || 7.0,
        track_id: track?.id ?? undefined,
      });
    },
    onSuccess: (res) => {
      setResult(res);
    },
  });

  return (
    <div className="grid gap-4" data-testid="retake-advisor-panel">
      <Card padding="md" className="grid gap-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="grid gap-1">
            <div className="flex flex-wrap items-center gap-2">
              <TrendingUp size={18} className="text-accent" aria-hidden="true" />
              <h2 className="text-title font-semibold text-fg-primary">{copy.title}</h2>
              <Badge tone="warn" data-estimate="true">
                {t.specialties.estimateBadge}
              </Badge>
            </div>
            <p className="text-ui text-fg-secondary">{copy.subtitle}</p>
          </div>
          <Link
            className="button quiet"
            to={`/courses/${encodeURIComponent(courseId)}?settings=1`}
            data-testid="retake-reschedule-link"
          >
            <span>{copy.rescheduleLink}</span>
            <ArrowRight size={14} aria-hidden="true" />
          </Link>
        </div>

        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
          {defaultSections.map((sec) => (
            <Field key={sec.id} label={sec.name}>
              <TextInput
                type="number"
                step="0.5"
                min={0}
                value={scores[sec.id] ?? ""}
                onChange={(event) =>
                  setScores((prev) => ({ ...prev, [sec.id]: event.target.value }))
                }
                aria-label={`${copy.currentScoresLabel} ${sec.name}`}
              />
            </Field>
          ))}
          <Field label={copy.targetScoreLabel}>
            <TextInput
              type="number"
              step="0.5"
              min={0}
              value={targetOverall}
              onChange={(event) => setTargetOverall(event.target.value)}
              aria-label={copy.targetScoreLabel}
            />
          </Field>
        </div>

        <div>
          <Button
            variant="primary"
            pending={analyzeMutation.isPending}
            onClick={() => analyzeMutation.mutate()}
          >
            <span>{copy.analyzeBtn}</span>
          </Button>
        </div>

        {analyzeMutation.isError ? (
          <p role="alert" className="text-ui text-danger-text">
            {t.specialties.common.error}
          </p>
        ) : null}

        {result ? (
          <div className="grid gap-3 border-t border-line-subtle pt-4" data-testid="retake-roi-table">
            <div className="flex flex-wrap items-center gap-2 text-caption">
              <Badge tone="neutral">
                {result.current_overall} → {result.target_overall}
              </Badge>
              <Badge tone="warn" data-estimate="true">
                {t.specialties.estimateBadge}
              </Badge>
              <Badge tone={result.eligible ? "ok" : "warn"}>
                {result.window_days}d
              </Badge>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full border-collapse text-left text-ui">
                <thead>
                  <tr className="border-b border-line-subtle text-caption text-fg-tertiary">
                    <th className="py-2 pr-3 font-medium">{copy.colSection}</th>
                    <th className="py-2 pr-3 font-medium">{copy.colCurrent}</th>
                    <th className="py-2 pr-3 font-medium">{copy.colGap}</th>
                    <th className="py-2 text-right font-medium">{copy.colRoi}</th>
                  </tr>
                </thead>
                <tbody>
                  {result.candidates.map((cand) => (
                    <tr
                      key={cand.section_id}
                      className="border-b border-line-subtle last:border-b-0"
                    >
                      <td className="py-2.5 pr-3 font-medium text-fg-primary">
                        <span className="inline-flex items-center gap-1.5">
                          <span>#{cand.rank} · {cand.section_name}</span>
                          {result.recommended_section === cand.section_id ? (
                            <Badge tone="ok">TOP</Badge>
                          ) : null}
                        </span>
                      </td>
                      <td className="py-2.5 pr-3 font-mono text-fg-secondary">
                        {cand.current_score} / {cand.max_score}
                      </td>
                      <td className="py-2.5 pr-3 font-mono text-fg-secondary">
                        {cand.delta_needed !== null ? `+${cand.delta_needed}` : "—"}
                      </td>
                      <td className="py-2.5 text-right font-mono font-semibold text-accent-strong">
                        {cand.roi_score.toFixed(2)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        ) : null}
      </Card>
    </div>
  );
}
