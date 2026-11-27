import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  Badge,
  Button,
  Card,
  Clock,
  Field,
  Mic,
  Play,
  Shield,
  Square,
  TextInput,
  Textarea,
} from "../../ui";
import t from "../../locales/zh-CN.json";
import {
  finishOralExam,
  listOralExamSessions,
  specialtyKeys,
  startOralExam,
  submitOralExamTurn,
  type OralExamSession,
} from "./api";
import { formatCountdownSeconds, type TrackOralPartConfig } from "./specialties-helpers";

const copy = t.specialties.oralExam;

export interface OralExamPanelProps {
  courseId: string;
  trackId?: string | null;
  configuredParts?: TrackOralPartConfig[] | null;
}

export function OralExamPanel({
  courseId,
  trackId,
  configuredParts,
}: OralExamPanelProps) {
  const queries = useQueryClient();
  const [season, setSeason] = useState("");
  const [customPrompt, setCustomPrompt] = useState("");
  const [activeSession, setActiveSession] = useState<OralExamSession | null>(null);
  const [partIdx, setPartIdx] = useState(0);
  const [phase, setPhase] = useState<"idle" | "prep" | "talk">("idle");
  const [remainingSec, setRemainingSec] = useState(0);
  const [autoStoppedNotice, setAutoStoppedNotice] = useState(false);
  const [transcriptDraft, setTranscriptDraft] = useState("");
  const elapsedTalkRef = useRef(0);

  const sessionsQuery = useQuery({
    queryKey: specialtyKeys.oralExams(courseId),
    queryFn: () => listOralExamSessions(courseId),
    enabled: Boolean(courseId),
  });

  const session = activeSession ?? sessionsQuery.data?.sessions[0] ?? null;
  const currentPart = session?.parts[partIdx] ?? null;

  const startMutation = useMutation({
    mutationFn: () => {
      const firstPartId = configuredParts?.[0]?.id ?? "p1";
      return startOralExam(courseId, {
        track_id: trackId ?? undefined,
        season: season.trim() || undefined,
        custom_prompts: customPrompt.trim() ? { [firstPartId]: customPrompt.trim() } : undefined,
      });
    },
    onSuccess: (created) => {
      setActiveSession(created);
      setPartIdx(0);
      setPhase("idle");
      setRemainingSec(0);
      setAutoStoppedNotice(false);
      setTranscriptDraft("");
      void queries.invalidateQueries({ queryKey: specialtyKeys.oralExams(courseId) });
    },
  });

  const turnMutation = useMutation({
    mutationFn: (params: { partId: string; text: string; durationSec: number; timedOut: boolean }) => {
      if (!session) throw new Error("oral_exam_not_found");
      return submitOralExamTurn(courseId, session.id, {
        part_id: params.partId,
        transcript_text: params.text,
        duration_s: params.durationSec,
        timed_out: params.timedOut,
      });
    },
    onSuccess: (updated) => {
      setActiveSession(updated);
      setTranscriptDraft("");
      void queries.invalidateQueries({ queryKey: specialtyKeys.oralExams(courseId) });
    },
  });

  const finishMutation = useMutation({
    mutationFn: () => {
      if (!session) throw new Error("oral_exam_not_found");
      return finishOralExam(courseId, session.id);
    },
    onSuccess: (finished) => {
      setActiveSession(finished);
      setPhase("idle");
      void queries.invalidateQueries({ queryKey: specialtyKeys.oralExams(courseId) });
    },
  });

  useEffect(() => {
    if (phase === "idle" || !currentPart) return;
    const delayMs = remainingSec <= 0 ? 0 : 1000;
    const timer = window.setTimeout(() => {
      if (remainingSec <= 1) {
        if (phase === "prep") {
          setPhase("talk");
          setRemainingSec(currentPart.talk_s);
          elapsedTalkRef.current = 0;
        } else {
          // Auto-stop strictly on talk countdown expiry
          setPhase("idle");
          setRemainingSec(0);
          setAutoStoppedNotice(true);
          if (transcriptDraft.trim() && session && session.status === "active") {
            turnMutation.mutate({
              partId: currentPart.id,
              text: transcriptDraft.trim(),
              durationSec: currentPart.talk_s,
              timedOut: true,
            });
          }
        }
        return;
      }
      if (phase === "talk") {
        elapsedTalkRef.current += 1;
      }
      setRemainingSec((prev) => Math.max(0, prev - 1));
    }, delayMs);
    return () => window.clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [phase, remainingSec, currentPart?.id]);

  function startPartTimer() {
    if (!currentPart) return;
    setAutoStoppedNotice(false);
    elapsedTalkRef.current = 0;
    if (currentPart.prep_s > 0) {
      setPhase("prep");
      setRemainingSec(currentPart.prep_s);
    } else {
      setPhase("talk");
      setRemainingSec(currentPart.talk_s);
    }
  }

  function stopPartTimer() {
    setPhase("idle");
  }

  const estimate = session?.band_estimate ?? null;

  return (
    <div className="grid gap-4" data-testid="oral-exam-panel">
      <Card padding="md" className="grid gap-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="grid gap-1">
            <div className="flex flex-wrap items-center gap-2">
              <Mic size={18} className="text-accent" aria-hidden="true" />
              <h2 className="text-title font-semibold text-fg-primary">{copy.title}</h2>
              <Badge tone="warn" data-estimate="true">
                {t.specialties.estimateBadge}
              </Badge>
            </div>
            <p className="text-ui text-fg-secondary">{copy.subtitle}</p>
          </div>
          <Badge tone="neutral" data-audio-persisted="false" icon={<Shield size={12} aria-hidden="true" />}>
            {t.specialties.recitation.noAudioSavedNote}
          </Badge>
        </div>

        <p
          data-pronunciation-note="rough_estimate"
          className="flex items-start gap-2 rounded-md border border-warn bg-warn-soft/40 px-3 py-2 text-caption text-warn-text"
        >
          <AlertTriangle size={14} className="mt-0.5 shrink-0" aria-hidden="true" />
          <span>{copy.pronunciationRoughNote}</span>
        </p>

        <div className="grid gap-3 sm:grid-cols-[12rem_1fr_auto] sm:items-end">
          <Field label={copy.seasonPromptLabel}>
            <TextInput
              value={season}
              onChange={(event) => setSeason(event.target.value)}
              placeholder="2026-S1"
              aria-label={copy.seasonPromptLabel}
            />
          </Field>
          <Field label={copy.seasonPromptLabel}>
            <TextInput
              value={customPrompt}
              onChange={(event) => setCustomPrompt(event.target.value)}
            />
          </Field>
          <Button
            variant="primary"
            pending={startMutation.isPending}
            onClick={() => startMutation.mutate()}
          >
            <Play size={14} aria-hidden="true" />
            <span>{copy.startPartBtn}</span>
          </Button>
        </div>

        {startMutation.isError ? (
          <p role="alert" className="text-ui text-danger-text">
            {t.specialties.common.error}
          </p>
        ) : null}

        {session && currentPart ? (
          <div className="grid gap-4 rounded-lg border border-line-default bg-surface-page p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-1.5">
                {session.parts.map((part, idx) => (
                  <Button
                    key={part.id}
                    size="sm"
                    variant={idx === partIdx ? "primary" : "secondary"}
                    onClick={() => {
                      setPhase("idle");
                      setAutoStoppedNotice(false);
                      setPartIdx(idx);
                    }}
                  >
                    <span>
                      {part.name} ({part.talk_s}s)
                    </span>
                  </Button>
                ))}
              </div>

              <div className="flex items-center gap-2">
                <Badge tone={phase !== "idle" ? "accent" : "neutral"} icon={<Clock size={12} aria-hidden="true" />}>
                  {copy.timeRemaining.replace(
                    "{sec}",
                    phase !== "idle" ? formatCountdownSeconds(remainingSec) : String(currentPart.talk_s),
                  )}
                </Badge>
                {phase === "idle" ? (
                  <Button size="sm" variant="primary" onClick={startPartTimer}>
                    <Play size={13} aria-hidden="true" />
                    <span>{copy.startPartBtn}</span>
                  </Button>
                ) : (
                  <Button size="sm" variant="danger" onClick={stopPartTimer}>
                    <Square size={13} aria-hidden="true" />
                    <span>{copy.stopPartBtn}</span>
                  </Button>
                )}
              </div>
            </div>

            {autoStoppedNotice ? (
              <p role="status" data-auto-stopped="true" className="text-caption font-medium text-warn-text">
                {copy.autoStopped}
              </p>
            ) : null}

            {currentPart.prompt_text ? (
              <div className="rounded-md border border-line-subtle bg-surface-card p-3 text-ui text-fg-primary">
                <div className="mb-1 flex items-center gap-2 text-caption text-fg-tertiary">
                  <span>{currentPart.season}</span>
                  {currentPart.source_label ? <span>· {currentPart.source_label}</span> : null}
                </div>
                <p>{currentPart.prompt_text}</p>
              </div>
            ) : null}

            <Field label={copy.transcriptLabel}>
              <Textarea
                rows={4}
                value={transcriptDraft}
                onChange={(event) => setTranscriptDraft(event.target.value)}
                aria-label={copy.transcriptLabel}
              />
            </Field>

            <div className="flex flex-wrap items-center gap-2">
              <Button
                variant="secondary"
                pending={turnMutation.isPending}
                disabled={!transcriptDraft.trim() || session.status !== "active"}
                onClick={() =>
                  turnMutation.mutate({
                    partId: currentPart.id,
                    text: transcriptDraft.trim(),
                    durationSec: elapsedTalkRef.current || currentPart.talk_s,
                    timedOut: false,
                  })
                }
              >
                <span>{t.specialties.common.submit}</span>
              </Button>
              <Button
                variant="primary"
                pending={finishMutation.isPending}
                disabled={session.transcripts.length === 0 || session.status !== "active"}
                onClick={() => finishMutation.mutate()}
              >
                <span>{copy.evaluateBtn}</span>
              </Button>
            </div>
          </div>
        ) : null}

        {estimate ? (
          <div className="grid gap-4 border-t border-line-subtle pt-4" data-testid="oral-exam-estimate">
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-accent/30 bg-accent-soft/40 p-4">
              <div className="flex flex-wrap items-center gap-2">
                <strong className="text-headline font-semibold text-fg-primary">
                  {estimate.overall.low} – {estimate.overall.high} {estimate.overall.unit}
                </strong>
                <Badge tone="warn" data-estimate="true">
                  {t.specialties.estimateBadge}
                </Badge>
              </div>
              <Badge tone="neutral">{estimate.basis.rubric_title}</Badge>
            </div>

            <div className="grid gap-2.5 sm:grid-cols-2">
              {estimate.dimensions.map((dim) => (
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
                    <div className="grid gap-1">
                      <span className="text-caption font-medium text-fg-tertiary">
                        {copy.evidenceTitle}
                      </span>
                      {dim.evidence_quotes.map((quote, idx) => (
                        <blockquote
                          key={idx}
                          className="m-0 rounded-sm border-l-2 border-accent bg-surface-card px-2.5 py-1 text-caption text-fg-secondary"
                        >
                          “{quote}”
                        </blockquote>
                      ))}
                    </div>
                  ) : null}
                </div>
              ))}
            </div>

            {estimate.rewrite_demos.length > 0 ? (
              <div className="grid gap-2">
                <h3 className="text-ui font-semibold text-fg-primary">{copy.rewriteTitle}</h3>
                {estimate.rewrite_demos.map((demo, idx) => (
                  <div
                    key={idx}
                    className="grid gap-1 rounded-md border border-line-subtle bg-surface-page p-3 text-caption"
                  >
                    <p className="text-retry-text line-through">{demo.original}</p>
                    <p className="font-medium text-ok-text">{demo.improved}</p>
                    {demo.why ? <p className="text-fg-secondary">{demo.why}</p> : null}
                  </div>
                ))}
              </div>
            ) : null}
          </div>
        ) : null}
      </Card>
    </div>
  );
}
