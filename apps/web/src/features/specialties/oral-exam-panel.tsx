import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router";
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
  type SpecialtyFollowup,
} from "./api";
import { FollowupSaveError, ScheduleFollowupButton, useCompleteFollowup } from "./followup-card";
import { formatCountdownSeconds, type TrackOralPartConfig } from "./specialties-helpers";
import { useOralRecording } from "./use-oral-recording";

const copy = t.specialties.oralExam;

export interface OralExamPanelProps {
  courseId: string;
  trackId?: string | null;
  configuredParts?: TrackOralPartConfig[] | null;
  followup?: SpecialtyFollowup;
}

export function OralExamPanel({
  courseId,
  trackId,
  configuredParts,
  followup,
}: OralExamPanelProps) {
  const queries = useQueryClient();
  const complete = useCompleteFollowup(followup);
  const [season, setSeason] = useState("");
  const [customPrompt, setCustomPrompt] = useState("");
  const [activeSession, setActiveSession] = useState<OralExamSession | null>(null);
  const [partIdx, setPartIdx] = useState(0);
  const [phase, setPhase] = useState<"idle" | "prep" | "talk">("idle");
  const [remainingSec, setRemainingSec] = useState(0);
  const [autoStoppedNotice, setAutoStoppedNotice] = useState(false);
  const [transcriptDraft, setTranscriptDraft] = useState("");
  const [confirmTranscript, setConfirmTranscript] = useState(false);
  const phaseStartedAt = useRef(0);
  const phaseEndsAt = useRef(0);
  const elapsedTalkRef = useRef(0);
  const recording = useOralRecording(courseId, (text) => {
    setTranscriptDraft(text);
    setConfirmTranscript(true);
  });
  const recordingBusy = recording.state !== "idle";

  const sessionsQuery = useQuery({
    queryKey: specialtyKeys.oralExams(courseId),
    queryFn: () => listOralExamSessions(courseId),
    enabled: Boolean(courseId) && !followup,
  });

  const session = activeSession ?? (followup ? null : sessionsQuery.data?.sessions[0]) ?? null;
  const currentPart = session?.parts[partIdx] ?? null;

  const startMutation = useMutation({
    mutationFn: () => {
      if (followup) {
        return startOralExam(courseId, {
          repeat_of_session_id: followup.source_id,
          repeat_part_id: followup.focus_key,
        });
      }
      const firstPartId = configuredParts?.[0]?.id ?? "p1";
      return startOralExam(courseId, {
        track_id: trackId ?? undefined,
        season: season.trim() || undefined,
        custom_prompts: customPrompt.trim() ? { [firstPartId]: customPrompt.trim() } : undefined,
      });
    },
    onSuccess: (created) => {
      recording.cancel();
      setActiveSession(created);
      setPartIdx(0);
      setPhase("idle");
      setRemainingSec(0);
      setAutoStoppedNotice(false);
      setTranscriptDraft("");
      setConfirmTranscript(false);
      void queries.invalidateQueries({ queryKey: specialtyKeys.oralExams(courseId) });
      if (followup && created.status === "completed") complete.mutate(created.id);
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
      setConfirmTranscript(false);
      setAutoStoppedNotice(false);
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
      if (followup) complete.mutate(finished.id);
    },
  });

  useEffect(() => {
    if (phase === "idle" || !currentPart) return;
    const timer = window.setInterval(() => {
      const remaining = Math.max(0, Math.ceil((phaseEndsAt.current - performance.now()) / 1000));
      setRemainingSec(remaining);
      if (remaining === 0) {
        if (phase === "prep") {
          phaseStartedAt.current = performance.now();
          phaseEndsAt.current = phaseStartedAt.current + currentPart.talk_s * 1000;
          setPhase("talk");
          setRemainingSec(currentPart.talk_s);
          elapsedTalkRef.current = 0;
          recording.startTalk();
        } else {
          setPhase("idle");
          setAutoStoppedNotice(true);
          elapsedTalkRef.current = currentPart.talk_s;
          if (recording.state === "recording") void recording.transcribe();
        }
      }
    }, 150);
    return () => window.clearInterval(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [phase, currentPart?.id, recording.state]);

  async function startPartTimer(useMicrophone: boolean) {
    if (!currentPart || recordingBusy) return;
    setAutoStoppedNotice(false);
    elapsedTalkRef.current = 0;
    if (useMicrophone && !(await recording.start(currentPart.prep_s === 0, currentPart.talk_s))) return;
    if (useMicrophone) setConfirmTranscript(false);
    const nextPhase = currentPart.prep_s > 0 ? "prep" : "talk";
    const seconds = nextPhase === "prep" ? currentPart.prep_s : currentPart.talk_s;
    phaseStartedAt.current = performance.now();
    phaseEndsAt.current = phaseStartedAt.current + seconds * 1000;
    setPhase(nextPhase);
    setRemainingSec(seconds);
  }

  function stopPartTimer() {
    if (phase === "talk") {
      elapsedTalkRef.current = Math.round((performance.now() - phaseStartedAt.current) / 1000);
      if (recording.state === "recording") void recording.transcribe();
    } else {
      recording.cancel();
    }
    setPhase("idle");
  }

  const estimate = session?.band_estimate;
  const usesTextDimensions = estimate?.basis.method === "transcript_dimensions_only";
  const partAnswered = session?.transcripts.some((turn) => turn.part_id === currentPart?.id);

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
          data-pronunciation-note="not_assessed"
          className="flex items-start gap-2 rounded-md border border-warn bg-warn-soft/40 px-3 py-2 text-caption text-warn-text"
        >
          <AlertTriangle size={14} className="mt-0.5 shrink-0" aria-hidden="true" />
          <span>{copy.pronunciationRoughNote}</span>
        </p>

        {followup ? (
          !session ? (
            <Button variant="primary" pending={startMutation.isPending} onClick={() => startMutation.mutate()}>
              <Play size={14} aria-hidden="true" />
              {copy.startRepeat}
            </Button>
          ) : null
        ) : <div className="grid gap-3 sm:grid-cols-[12rem_1fr_auto] sm:items-end">
          <Field label={copy.seasonPromptLabel}>
            <TextInput
              value={season}
              onChange={(event) => setSeason(event.target.value)}
              placeholder="2026-S1"
              aria-label={copy.seasonPromptLabel}
            />
          </Field>
          <Field label={copy.customPromptLabel}>
            <TextInput
              value={customPrompt}
              onChange={(event) => setCustomPrompt(event.target.value)}
            />
          </Field>
          <Button
            variant="primary"
            pending={startMutation.isPending}
            disabled={recordingBusy || phase !== "idle"}
            onClick={() => startMutation.mutate()}
          >
            <Play size={14} aria-hidden="true" />
            <span>{copy.startPartBtn}</span>
          </Button>
        </div>}

        {startMutation.isError ? (
          <p role="alert" className="text-ui text-danger-text">
            {t.specialties.common.error}
          </p>
        ) : null}

        {complete.isError && session ? (
          <FollowupSaveError retry={() => complete.mutate(session.id)} />
        ) : null}

        {session?.status === "active" && currentPart ? (
          <div className="grid gap-4 rounded-lg border border-line-default bg-surface-page p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-1.5">
                {session.parts.map((part, idx) => (
                  <Button
                    key={part.id}
                    size="sm"
                    variant={idx === partIdx ? "primary" : "secondary"}
                    disabled={recordingBusy || phase !== "idle" || turnMutation.isPending}
                    onClick={() => {
                      recording.cancel();
                      setAutoStoppedNotice(false);
                      setConfirmTranscript(false);
                      setTranscriptDraft("");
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
                  <>
                    <Button
                      size="sm" variant="primary" pending={recording.state === "starting"}
                      disabled={recordingBusy || !currentPart.prompt_text} onClick={() => void startPartTimer(true)}
                    >
                      <Mic size={13} aria-hidden="true" />
                      {copy.recordBtn}
                    </Button>
                    <Button size="sm" variant="secondary" disabled={recordingBusy} onClick={() => void startPartTimer(false)}>
                      {copy.startPartBtn}
                    </Button>
                  </>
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
                {partAnswered && currentPart.follow_ups.length > 0 ? (
                  <div className="mt-2">
                    <p className="text-caption font-semibold">{copy.followups}</p>
                    <ul className="list-disc pl-5">
                      {currentPart.follow_ups.map((question, index) => <li key={index}>{question}</li>)}
                    </ul>
                  </div>
                ) : null}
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
            <p role="status" className="text-caption text-fg-secondary">
              {recording.state === "recording" ? copy.recording
                : recording.state === "transcribing" ? copy.transcribing
                  : confirmTranscript ? copy.transcribed : null}
            </p>
            {recording.error ? (
              <div role="alert" className="flex flex-wrap items-center gap-2 text-caption text-danger-text">
                {recording.error === "microphone" ? copy.micError
                  : recording.error === "empty" ? copy.recordEmpty : copy.transcribeError}
                {recording.error === "transcribe" ? (
                  <>
                    <Button size="sm" variant="secondary" onClick={() => void recording.transcribe()}>
                      {copy.retryTranscript}
                    </Button>
                    <Link className="button quiet" to="/settings/voice">{copy.asrSettings}</Link>
                  </>
                ) : null}
              </div>
            ) : null}

            <div className="flex flex-wrap items-center gap-2">
              <Button
                variant="secondary"
                pending={turnMutation.isPending}
                disabled={!transcriptDraft.trim() || recordingBusy || phase !== "idle"}
                onClick={() =>
                  turnMutation.mutate({
                    partId: currentPart.id,
                    text: transcriptDraft.trim(),
                    durationSec: elapsedTalkRef.current,
                    timedOut: autoStoppedNotice,
                  })
                }
              >
                <span>{t.specialties.common.submit}</span>
              </Button>
              <Button
                variant="primary"
                pending={finishMutation.isPending || complete.isPending}
                disabled={session.transcripts.length === 0 || phase !== "idle" || recordingBusy || turnMutation.isPending}
                onClick={() => finishMutation.mutate()}
              >
                <span>{copy.evaluateBtn}</span>
              </Button>
            </div>
            {turnMutation.isError || finishMutation.isError ? (
              <p role="alert" className="text-ui text-danger-text">{t.specialties.common.error}</p>
            ) : null}
          </div>
        ) : null}

        {estimate ? (
          <div className="grid gap-4 border-t border-line-subtle pt-4" data-testid="oral-exam-estimate">
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-accent/30 bg-accent-soft/40 p-4">
              {usesTextDimensions ? <div className="flex flex-wrap items-center gap-2">
                <strong className="text-headline font-semibold text-fg-primary">
                  {estimate.overall.low} – {estimate.overall.high} {estimate.overall.unit}
                </strong>
                <Badge tone="warn" data-estimate="true">
                  {t.specialties.estimateBadge}
                </Badge>
              </div> : null}
              <Badge tone="neutral">{estimate.basis.rubric_title}</Badge>
            </div>

            <div className="grid gap-2.5 sm:grid-cols-2">
              {estimate.dimensions.filter((dim) => !dim.id.includes("pronunciation")).map((dim) => (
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
            {!followup && session ? session.parts
              .filter((part) => part.prompt_text && session.transcripts.some((turn) => turn.part_id === part.id))
              .map((part) => (
                <div key={`${session.id}:${part.id}`} className="grid gap-1">
                  <span className="text-caption text-fg-secondary">{part.name}</span>
                  <ScheduleFollowupButton courseId={courseId} kind="oral_exam" sourceId={session.id} focusKey={part.id} />
                </div>
              )) : null}
          </div>
        ) : null}
      </Card>
    </div>
  );
}
