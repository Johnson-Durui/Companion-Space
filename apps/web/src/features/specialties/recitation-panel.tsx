import { useId, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router";
import {
  AlertTriangle,
  Badge,
  Button,
  Card,
  Check,
  Field,
  Shield,
  Star,
  TextInput,
  Textarea,
} from "../../ui";
import t from "../../locales/zh-CN.json";
import {
  confirmRecitationResult,
  evaluateRecitation,
  getRecitationModelStatus,
  listRecitationResults,
  specialtyKeys,
  type RecitationResult,
  type RecitationTokenStatus,
} from "./api";

const copy = t.specialties.recitation;

export interface RecitationPanelProps {
  courseId: string;
  trackId?: string | null;
}

export function RecitationPanel({ courseId, trackId }: RecitationPanelProps) {
  const queries = useQueryClient();
  const [title, setTitle] = useState("");
  const [sourceText, setSourceText] = useState("");
  const [spokenText, setSpokenText] = useState("");
  const historyId = useId();
  const [selectedId, setSelectedId] = useState("");
  const [resolvedMap, setResolvedMap] = useState<Record<number, RecitationTokenStatus>>({});

  const statusQuery = useQuery({
    queryKey: specialtyKeys.recitationStatus(courseId),
    queryFn: () => getRecitationModelStatus(courseId),
    enabled: Boolean(courseId),
  });

  const historyQuery = useQuery({
    queryKey: specialtyKeys.recitationList(courseId),
    queryFn: () => listRecitationResults(courseId),
    enabled: Boolean(courseId),
  });

  const evaluateMutation = useMutation({
    mutationFn: () =>
      evaluateRecitation(courseId, {
        title: title.trim() || copy.title,
        source_text: sourceText.trim(),
        transcript_text: spokenText.trim(),
        track_id: trackId ?? undefined,
      }),
    onSuccess: (result) => {
      queries.setQueryData<{ results: RecitationResult[] }>(specialtyKeys.recitationList(courseId), (previous) => ({
        results: [result, ...(previous?.results ?? []).filter((entry) => entry.id !== result.id)],
      }));
      setSelectedId(result.id);
      setResolvedMap({});
      void queries.invalidateQueries({ queryKey: specialtyKeys.recitationList(courseId) });
    },
  });

  const confirmMutation = useMutation({
    mutationFn: (resultId: string) =>
      confirmRecitationResult(courseId, resultId, {
        confirmed: true,
        resolved_statuses: Object.keys(resolvedMap).length > 0 ? resolvedMap : undefined,
      }),
    onSuccess: (updated) => {
      queries.setQueryData<{ results: RecitationResult[] }>(specialtyKeys.recitationList(courseId), (previous) =>
        previous && { results: previous.results.map((entry) => entry.id === updated.id ? updated : entry) },
      );
      void queries.invalidateQueries({ queryKey: specialtyKeys.recitationList(courseId) });
    },
  });

  const modelStatus = statusQuery.data;
  const history = historyQuery.data?.results ?? [];
  const result = history.find((entry) => entry.id === selectedId) ?? history[0];

  return (
    <div className="grid gap-4" data-testid="recitation-panel">
      {modelStatus ? (
        modelStatus.ready ? (
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-ok bg-ok-soft/40 px-3.5 py-2.5 text-caption text-ok-text">
            <Badge tone="ok">{copy.asrReadyBadge}</Badge>
            <span>{modelStatus.engine} · {modelStatus.license}</span>
          </div>
        ) : (
          <Card
            padding="sm"
            data-testid="recitation-asr-guide"
            className="grid gap-2 border-warn bg-warn-soft/40"
          >
            <div className="flex flex-wrap items-center gap-2 text-ui font-semibold text-warn-text">
              <AlertTriangle size={16} aria-hidden="true" />
              <span>{copy.asrMissingTitle}</span>
              <Badge tone="warn">~{modelStatus.approximate_size_mb} MB</Badge>
              <Badge tone="neutral">{modelStatus.license}</Badge>
            </div>
            <p className="text-caption text-fg-secondary">{copy.asrMissingGuide}</p>
            <div className="flex flex-wrap items-center gap-3 text-caption">
              <Link className="font-medium text-accent-strong hover:underline" to="/settings/voice">
                {copy.asrDownloadHint}
              </Link>
              {modelStatus.license_url ? (
                <a
                  href={modelStatus.license_url}
                  target="_blank"
                  rel="noreferrer"
                  className="text-fg-secondary underline"
                >
                  {modelStatus.license}
                </a>
              ) : null}
            </div>
          </Card>
        )
      ) : null}

      <Card padding="md" className="grid gap-4">
        <div className="grid gap-1">
          <h2 className="text-title font-semibold text-fg-primary">{copy.title}</h2>
          <p className="text-ui text-fg-secondary">{copy.subtitle}</p>
        </div>

        <p
          data-audio-persisted="false"
          className="inline-flex items-center gap-2 rounded-md border border-line-subtle bg-surface-page px-3 py-2 text-caption text-fg-secondary"
        >
          <Shield size={14} aria-hidden="true" />
          <span>{copy.noAudioSavedNote}</span>
        </p>

        <Field label={copy.title}>
          <TextInput
            value={title}
            onChange={(event) => setTitle(event.target.value)}
            maxLength={160}
          />
        </Field>

        <div className="grid gap-3 md:grid-cols-2">
          <Field label={copy.passageLabel} required>
            <Textarea
              rows={4}
              value={sourceText}
              onChange={(event) => setSourceText(event.target.value)}
              aria-label={copy.passageLabel}
            />
          </Field>
          <Field label={copy.spokenLabel}>
            <Textarea
              rows={4}
              value={spokenText}
              onChange={(event) => setSpokenText(event.target.value)}
              aria-label={copy.spokenLabel}
            />
          </Field>
        </div>

        <div>
          <Button
            variant="primary"
            pending={evaluateMutation.isPending}
            disabled={!sourceText.trim()}
            onClick={() => evaluateMutation.mutate()}
          >
            <span>{copy.checkBtn}</span>
          </Button>
        </div>

        {evaluateMutation.isError ? (
          <p role="alert" className="text-ui text-danger-text">
            {t.specialties.common.error}
          </p>
        ) : null}

        {historyQuery.isError ? <p role="alert">{t.specialties.common.error}</p> : null}
        {result ? (
          <div
            data-testid="recitation-result"
            className="grid gap-4 rounded-lg border border-line-default bg-surface-page p-4"
          >
            <Field label={copy.historyLabel} htmlFor={historyId}>
              <select
                id={historyId}
                className="min-h-10 w-full rounded-md border border-line-control bg-surface-card px-3 py-2 text-ui"
                value={result.id}
                onChange={(event) => {
                  setSelectedId(event.target.value);
                  setResolvedMap({});
                }}
              >
                {history.map((entry) => (
                  <option key={entry.id} value={entry.id}>
                    {entry.title} · {new Date(entry.created_at).toLocaleString()}
                  </option>
                ))}
              </select>
            </Field>
            <div className="grid gap-1 text-ui">
              <span className="font-semibold">{copy.passageLabel}</span>
              <p className="whitespace-pre-wrap">{result.source_text}</p>
              <span className="font-semibold">{copy.spokenLabel}</span>
              <p className="whitespace-pre-wrap" data-testid="recitation-transcript">{result.transcript_text}</p>
            </div>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex flex-wrap items-center gap-2">
                <div
                  className="inline-flex items-center gap-1"
                  aria-label={copy.starsLabel.replace("{stars}", String(result.stars))}
                >
                  {[1, 2, 3, 4, 5].map((starIdx) => (
                    <Star
                      key={starIdx}
                      size={16}
                      aria-hidden="true"
                      className={
                        starIdx <= result.stars ? "fill-accent text-accent" : "text-line-control"
                      }
                    />
                  ))}
                </div>
                <span className="text-ui font-semibold text-fg-primary">
                  {copy.starsLabel.replace("{stars}", String(result.stars))}
                </span>
                {result.manual_confirmed ? (
                  <Badge tone="ok">{copy.manualConfirmed}</Badge>
                ) : null}
              </div>

              <div className="flex flex-wrap items-center gap-2 text-caption">
                <Badge tone="ok">{copy.matchLabel}: {result.matched_count}</Badge>
                <Badge tone="neutral" data-unclear-summary="true">
                  {copy.unclearLabel}: {result.unclear_count}
                </Badge>
                <Badge tone="retry">{copy.missingLabel}: {result.missing_count + result.wrong_count}</Badge>
              </div>
            </div>

            <div className="flex flex-wrap gap-1.5" data-testid="recitation-alignment">
              {result.alignment.map((token) => {
                const effectiveStatus = resolvedMap[token.index] ?? token.status;
                if (effectiveStatus === "unclear") {
                  return (
                    <button
                      key={token.index}
                      type="button"
                      data-token-status="unclear"
                      data-counted-wrong="false"
                      onClick={() =>
                        setResolvedMap((prev) => ({
                          ...prev,
                          [token.index]: "matched",
                        }))
                      }
                      className="inline-flex items-center gap-1 rounded-sm border border-dashed border-info bg-info-soft/60 px-2 py-0.5 text-ui text-info-text"
                      title={copy.unclearLabel}
                    >
                      <span>{token.expected}</span>
                      <span className="text-caption">({copy.unclearLabel})</span>
                    </button>
                  );
                }
                const toneClass =
                  effectiveStatus === "matched"
                    ? "bg-ok-soft text-ok-text"
                    : "bg-retry-soft text-retry-text";
                return (
                  <span
                    key={token.index}
                    data-token-status={effectiveStatus}
                    data-counted-wrong={effectiveStatus === "matched" ? "false" : "true"}
                    className={`inline-flex items-center rounded-sm px-2 py-0.5 text-ui ${toneClass}`}
                  >
                    {token.expected}
                  </span>
                );
              })}
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <Button
                size="sm"
                variant="primary"
                pending={confirmMutation.isPending}
                onClick={() => confirmMutation.mutate(result.id)}
              >
                <Check size={14} aria-hidden="true" />
                <span>{copy.manualConfirmBtn}</span>
              </Button>
            </div>
          </div>
        ) : null}
      </Card>
    </div>
  );
}
