import { useEffect, useRef, useState, type ChangeEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Badge,
  Button,
  Card,
  Field,
  Headphones,
  Play,
  Shield,
  TextInput,
  Textarea,
  Upload,
  Volume2,
} from "../../ui";
import t from "../../locales/zh-CN.json";
import { courseKeys, listMaterials } from "../courses/api";
import { useTutorSpeech } from "../voice/use-tutor-speech";
import {
  createListeningDrill,
  listListeningDrills,
  specialtyKeys,
  updateListeningProgress,
  type ListeningDrill,
  type SpecialtyFollowup,
} from "./api";
import { FollowupSaveError, ScheduleFollowupButton, useCompleteFollowup } from "./followup-card";

const copy = t.specialties.listeningDrill;

export interface ListeningDrillPanelProps {
  courseId: string;
  trackId?: string | null;
  configuredSpeeds?: number[] | null;
  followup?: SpecialtyFollowup;
}

export function ListeningDrillPanel({
  courseId,
  trackId,
  configuredSpeeds,
  followup,
}: ListeningDrillPanelProps) {
  const queries = useQueryClient();
  const complete = useCompleteFollowup(followup);
  const completed = Boolean(followup?.second);
  const speech = useTutorSpeech();
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const stopAtRef = useRef<number | null>(null);
  const stopTimer = useRef<number | undefined>(undefined);

  function scheduleClipEnd() {
    window.clearTimeout(stopTimer.current);
    const audio = audioRef.current;
    const end = stopAtRef.current;
    if (!audio || audio.paused || end === null) return;
    const remaining = end - audio.currentTime;
    if (remaining <= 0) {
      stopAtRef.current = null;
      audio.pause();
    } else {
      stopTimer.current = window.setTimeout(scheduleClipEnd, Math.max(10, remaining * 1000 / audio.playbackRate));
    }
  }

  useEffect(() => () => window.clearTimeout(stopTimer.current), []);

  const [title, setTitle] = useState("");
  const [transcriptText, setTranscriptText] = useState("");
  const [selectedMaterialId, setSelectedMaterialId] = useState("");
  const [activeDrill, setActiveDrill] = useState<ListeningDrill | null>(null);
  const [sentenceIdx, setSentenceIdx] = useState(() => Number(followup?.focus_key ?? 0));
  const [speed, setSpeed] = useState<number>(1.0);
  const [dictationDraft, setDictationDraft] = useState("");
  const [shadowingDraft, setShadowingDraft] = useState("");
  const [localAudio, setLocalAudio] = useState<{ url: string; name: string } | null>(null);
  const [playError, setPlayError] = useState(false);

  const materialsQuery = useQuery({
    queryKey: courseKeys.materials(courseId),
    queryFn: () => listMaterials(courseId),
    enabled: Boolean(courseId) && !followup,
  });

  const drillsQuery = useQuery({
    queryKey: [...specialtyKeys.listening(courseId), followup?.source_id ?? null],
    queryFn: () => listListeningDrills(courseId, followup?.source_id),
    enabled: Boolean(courseId),
  });

  const drill = activeDrill ?? drillsQuery.data?.drills[0] ?? null;
  const speeds = drill?.speeds ?? configuredSpeeds ?? [0.75, 1.0];
  const activeSentence = drill?.sentences[sentenceIdx] ?? null;
  const packAudioUrl = drill?.progress.source_audio_url ?? "";
  const audioUrl = localAudio?.url ??
    (/^\/api\/v2\/representative-lessons\/[a-z0-9-]+\/listening\.wav$/.test(packAudioUrl) ? packAudioUrl : null);

  useEffect(() => {
    if (audioRef.current) {
      audioRef.current.playbackRate = speed;
    }
  }, [speed, audioUrl]);

  useEffect(() => {
    const activeUrl = localAudio?.url;
    return () => {
      if (activeUrl) {
        URL.revokeObjectURL(activeUrl);
      }
    };
  }, [localAudio]);

  function handleLocalAudioFile(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    if (!file) return;
    const url = URL.createObjectURL(file);
    setLocalAudio({ url, name: file.name });
  }

  const createMutation = useMutation({
    mutationFn: () =>
      createListeningDrill(courseId, {
        title: title.trim() || copy.title,
        transcript_text: transcriptText.trim(),
        audio_material_id: selectedMaterialId || undefined,
        track_id: trackId ?? undefined,
      }),
    onSuccess: (created) => {
      setActiveDrill(created);
      setSentenceIdx(0);
      setSpeed(created.current_speed || 1.0);
      setDictationDraft("");
      setShadowingDraft("");
      void queries.invalidateQueries({ queryKey: specialtyKeys.listening(courseId) });
    },
  });

  const progressMutation = useMutation({
    mutationFn: (payload: Parameters<typeof updateListeningProgress>[2]) => {
      if (!drill) throw new Error("listening_drill_not_found");
      return updateListeningProgress(courseId, drill.id, payload);
    },
    onSuccess: (updated, submitted) => {
      setActiveDrill(updated);
      void queries.invalidateQueries({ queryKey: specialtyKeys.listening(courseId) });
      if (followup && submitted.dictation_text && updated.latest_dictation) complete.mutate(updated.id);
    },
  });

  function switchSpeed(nextSpeed: number) {
    setSpeed(nextSpeed);
    if (audioRef.current) {
      audioRef.current.playbackRate = nextSpeed;
    }
    if (drill && !completed) {
      progressMutation.mutate({ playback_speed: nextSpeed });
    }
  }

  async function playSentence() {
    if (!activeSentence) return;
    const audio = audioRef.current;
    setPlayError(false);
    if (audio && activeSentence.start_ms != null && activeSentence.end_ms != null) {
      speech.stop();
      try {
        audio.currentTime = activeSentence.start_ms / 1000;
        stopAtRef.current = activeSentence.end_ms / 1000;
        await audio.play();
      } catch {
        setPlayError(true);
      }
      return;
    }
    if (audio) {
      try {
        stopAtRef.current = null;
        await audio.play();
      } catch {
        setPlayError(true);
      }
      return;
    }
    await speech.speak({ text: activeSentence.text });
  }

  const latestDictation = drill?.progress.dictation_results?.[String(sentenceIdx)] ?? null;
  const latestShadowing =
    drill?.latest_shadowing ??
    drill?.progress.shadowing_results?.[String(sentenceIdx)] ??
    null;

  return (
    <div className="grid gap-4" data-testid="listening-drill-panel">
      <Card padding="md" className="grid gap-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="grid gap-1">
            <div className="flex items-center gap-2">
              <Headphones size={18} className="text-accent" aria-hidden="true" />
              <h2 className="text-title font-semibold text-fg-primary">{copy.title}</h2>
            </div>
            <p className="text-ui text-fg-secondary">{copy.subtitle}</p>
          </div>
          <Badge tone="neutral" data-audio-persisted="false" icon={<Shield size={12} aria-hidden="true" />}>
            {t.specialties.recitation.noAudioSavedNote}
          </Badge>
        </div>

        {!followup ? <div className="grid gap-3 md:grid-cols-2">
          <Field label={copy.title}>
            <TextInput value={title} onChange={(event) => setTitle(event.target.value)} />
          </Field>
          {(materialsQuery.data?.length ?? 0) > 0 ? (
            <Field label={copy.audioLabel}>
              <select
                value={selectedMaterialId}
                onChange={(event) => setSelectedMaterialId(event.target.value)}
                className="min-h-10 w-full px-3 py-2 text-ui"
              >
                <option value="">—</option>
                {materialsQuery.data!.map((mat) => (
                  <option key={mat.id} value={mat.id}>
                    {mat.title || mat.filename}
                  </option>
                ))}
              </select>
            </Field>
          ) : null}
        </div> : null}

        {!followup ? <Field label={copy.subtitle}>
          <Textarea
            rows={3}
            value={transcriptText}
            onChange={(event) => setTranscriptText(event.target.value)}
          />
        </Field> : null}

        {!followup ? <div>
          <Button
            variant="primary"
            pending={createMutation.isPending}
            disabled={!transcriptText.trim()}
            onClick={() => createMutation.mutate()}
          >
            <Play size={14} aria-hidden="true" />
            <span>{t.specialties.common.submit}</span>
          </Button>
        </div> : null}
        {drillsQuery.isError || createMutation.isError || progressMutation.isError ? (
          <p role="alert" className="text-caption text-danger-text">{t.specialties.common.error}</p>
        ) : null}
        {complete.isError && drill ? (
          <FollowupSaveError retry={() => complete.mutate(drill.id)} />
        ) : null}

        {drill && activeSentence ? (
          <div className="grid gap-4 border-t border-line-subtle pt-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-1.5">
                {drill.sentences.map((sent) => (
                  <Button
                    key={sent.index}
                    size="sm"
                    variant={sent.index === sentenceIdx ? "primary" : "secondary"}
                    disabled={Boolean(followup) || progressMutation.isPending}
                    onClick={() => {
                      audioRef.current?.pause();
                      speech.stop();
                      setSentenceIdx(sent.index);
                      setDictationDraft("");
                      setShadowingDraft("");
                    }}
                  >
                    #{sent.index + 1}
                  </Button>
                ))}
              </div>

              <div className="flex flex-wrap items-center gap-1.5" data-testid="listening-speed-controls">
                {speeds.map((spd) => (
                  <Button
                    key={spd}
                    size="sm"
                    variant={speed === spd ? "primary" : "secondary"}
                    data-speed={spd}
                    onClick={() => switchSpeed(spd)}
                  >
                    {spd === 0.75 ? copy.speed075 : spd === 1.0 ? copy.speed100 : `${spd}×`}
                  </Button>
                ))}
                <Button size="sm" variant="ghost" onClick={() => void playSentence()}>
                  <Volume2 size={14} aria-hidden="true" />
                  {audioUrl ? copy.playOriginal : copy.playReading}
                </Button>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-3">
              {drill.progress.audio_material ? (
                <Badge tone="neutral" data-testid="listening-linked-material">
                  {drill.progress.audio_material.title || drill.progress.audio_material.filename}
                </Badge>
              ) : null}
              <label className="button quiet cursor-pointer">
                <Upload size={14} aria-hidden="true" />
                <span>{localAudio ? localAudio.name : copy.audioLabel}</span>
                <input
                  type="file"
                  accept="audio/*"
                  className="sr-only"
                  onChange={handleLocalAudioFile}
                />
              </label>
            </div>

            {audioUrl ? (
              <audio
                ref={audioRef}
                controls
                src={audioUrl}
                onPlaying={scheduleClipEnd}
                onRateChange={scheduleClipEnd}
                onSeeked={scheduleClipEnd}
                onTimeUpdate={scheduleClipEnd}
                onPause={() => window.clearTimeout(stopTimer.current)}
                onLoadedMetadata={() => {
                  if (audioRef.current) {
                    audioRef.current.playbackRate = speed;
                  }
                }}
              />
            ) : null}
            {playError ? <p role="alert" className="text-caption text-danger-text">{copy.originalError}</p> : null}

            {!completed ? <div className="grid gap-3 md:grid-cols-2">
              <div className="grid content-start gap-2 rounded-md border border-line-subtle bg-surface-page p-3.5">
                <Textarea
                  rows={3}
                  value={dictationDraft}
                  onChange={(event) => setDictationDraft(event.target.value)}
                  placeholder={copy.dictationPlaceholder}
                  aria-label={copy.dictationPlaceholder}
                />
                <Button
                  size="sm"
                  variant="primary"
                  pending={progressMutation.isPending || complete.isPending}
                  disabled={!dictationDraft.trim()}
                  onClick={() =>
                    progressMutation.mutate({
                      sentence_index: sentenceIdx,
                      playback_speed: speed,
                      dictation_text: dictationDraft.trim(),
                    })
                  }
                >
                  <span>{copy.checkSentenceBtn}</span>
                </Button>
                {latestDictation && !followup ? (
                  <div className="flex flex-wrap items-center gap-2 text-caption">
                    <Badge tone={latestDictation.is_exact ? "ok" : "warn"}>
                      {Math.round(latestDictation.accuracy * 100)}%
                    </Badge>
                    {latestDictation.missing_tokens.length > 0 ? (
                      <span className="text-fg-secondary">
                        -{latestDictation.missing_tokens.join(", ")}
                      </span>
                    ) : null}
                  </div>
                ) : null}
                {!followup && latestDictation && !latestDictation.is_exact ? (
                  <ScheduleFollowupButton
                    key={`${drill.id}:${sentenceIdx}`}
                    courseId={courseId}
                    kind="listening_drill"
                    sourceId={drill.id}
                    focusKey={String(sentenceIdx)}
                  />
                ) : null}
              </div>

              {!followup ? <div className="grid content-start gap-2 rounded-md border border-line-subtle bg-surface-page p-3.5">
                <Field label={copy.shadowingLabel}>
                  <Textarea
                    rows={3}
                    value={shadowingDraft}
                    onChange={(event) => setShadowingDraft(event.target.value)}
                    aria-label={copy.shadowingLabel}
                  />
                </Field>
                <Button
                  size="sm"
                  variant="secondary"
                  pending={progressMutation.isPending}
                  disabled={!shadowingDraft.trim()}
                  onClick={() =>
                    progressMutation.mutate({
                      sentence_index: sentenceIdx,
                      shadowing_transcript: shadowingDraft.trim(),
                    })
                  }
                >
                  <span>{copy.shadowingBtn}</span>
                </Button>
                {latestShadowing ? (
                  <div className="flex flex-wrap items-center gap-2 text-caption">
                    <Badge tone="info" data-estimate="true">
                      {copy.shadowingScore.replace(
                        "{pct}",
                        String(Math.round(latestShadowing.score * 100)),
                      )}
                    </Badge>
                    <Badge tone="warn" data-estimate="true">
                      {t.specialties.estimateBadge}
                    </Badge>
                  </div>
                ) : null}
              </div> : null}
            </div> : null}
          </div>
        ) : null}
      </Card>
    </div>
  );
}
