import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { Badge, Button, Card, CheckCircle2, EmptyState, Eye, EyeOff, Field, TextInput, Textarea } from "../../ui";
import t from "../../locales/zh-CN.json";
import { generateSourceCloze, type SourceClozeResult } from "./api";

const copy = t.specialties.sourceCloze;

export interface SourceClozePanelProps {
  courseId: string;
  trackId?: string | null;
}

export function SourceClozePanel({ courseId, trackId }: SourceClozePanelProps) {
  const [sourceText, setSourceText] = useState("");
  const [sourceLabel, setSourceLabel] = useState("");
  const [keywordsInput, setKeywordsInput] = useState("");
  const [result, setResult] = useState<SourceClozeResult | null>(null);
  const [revealedMap, setRevealedMap] = useState<Record<number, boolean>>({});

  const generateMutation = useMutation({
    mutationFn: () => {
      const keywords = keywordsInput
        .split(/[\n,\uff0c;]+/)
        .map((k) => k.trim())
        .filter(Boolean);
      return generateSourceCloze(courseId, {
        source_text: sourceText.trim(),
        source_label: sourceLabel.trim(),
        keywords: keywords.length > 0 ? keywords : undefined,
        track_id: trackId ?? undefined,
        save_cards: true,
      });
    },
    onSuccess: (res) => {
      setResult(res);
      setRevealedMap({});
    },
  });

  return (
    <div className="grid gap-4" data-testid="source-cloze-panel">
      <Card padding="md" className="grid gap-4">
        <div className="grid gap-1">
          <h2 className="text-title font-semibold text-fg-primary">{copy.title}</h2>
          <p className="text-ui text-fg-secondary">{copy.subtitle}</p>
        </div>

        <div className="grid gap-3 md:grid-cols-2">
          <Field label={copy.sourceRefLabel}>
            <TextInput
              value={sourceLabel}
              onChange={(event) => setSourceLabel(event.target.value)}
            />
          </Field>
          <Field label={t.specialties.dictation.wordsInputLabel}>
            <TextInput
              value={keywordsInput}
              onChange={(event) => setKeywordsInput(event.target.value)}
            />
          </Field>
        </div>

        <Field label={copy.sourceTextLabel} required>
          <Textarea
            rows={5}
            value={sourceText}
            onChange={(event) => setSourceText(event.target.value)}
            aria-label={copy.sourceTextLabel}
          />
        </Field>

        <div>
          <Button
            variant="primary"
            pending={generateMutation.isPending}
            disabled={!sourceText.trim()}
            onClick={() => generateMutation.mutate()}
          >
            <span>{copy.generateBtn}</span>
          </Button>
        </div>

        {generateMutation.isError ? (
          <p role="alert" className="text-ui text-danger-text">
            {t.specialties.common.error}
          </p>
        ) : null}

        {result ? (
          <div className="grid gap-3 border-t border-line-subtle pt-4" data-testid="source-cloze-cards">
            <div className="flex flex-wrap items-center gap-2 text-caption">
              <Badge tone="ok" icon={<CheckCircle2 size={12} aria-hidden="true" />}>
                {copy.verbatimVerified}: {result.accepted_count}
              </Badge>
              {result.rejected_count > 0 ? (
                <Badge tone="danger">× {result.rejected_count}</Badge>
              ) : null}
            </div>

            {result.cards.length > 0 ? (
              <div className="grid gap-2.5">
                {result.cards.map((card, idx) => {
                  const revealed = Boolean(revealedMap[idx]);
                  return (
                    <article
                      key={`${card.id ?? idx}`}
                      data-verbatim-verified="true"
                      className="grid gap-2 rounded-md border border-line-default bg-surface-page p-3.5"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <Badge tone="ok">{copy.verbatimVerified}</Badge>
                        <Button
                          size="sm"
                          variant="ghost"
                          onClick={() =>
                            setRevealedMap((prev) => ({ ...prev, [idx]: !prev[idx] }))
                          }
                        >
                          {revealed ? <EyeOff size={13} aria-hidden="true" /> : <Eye size={13} aria-hidden="true" />}
                          <span>{revealed ? copy.hideBlank : copy.revealBlank}</span>
                        </Button>
                      </div>
                      <p className="text-body text-fg-primary">{card.front}</p>
                      {revealed ? (
                        <p className="rounded-sm bg-ok-soft px-2.5 py-1 text-ui font-semibold text-ok-text">
                          {card.back}
                        </p>
                      ) : null}
                    </article>
                  );
                })}
              </div>
            ) : (
              <EmptyState title={copy.empty} />
            )}

            {result.rejected.length > 0 ? (
              <ul className="grid gap-1.5">
                {result.rejected.map((rej, idx) => (
                  <li
                    key={idx}
                    className="rounded-md border border-danger bg-danger-soft/40 px-3 py-2 text-caption text-danger-text"
                  >
                    {rej.candidate_answer} · {rej.reason}
                  </li>
                ))}
              </ul>
            ) : null}
          </div>
        ) : (
          <EmptyState title={copy.empty} />
        )}
      </Card>
    </div>
  );
}
