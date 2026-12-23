import { useEffect, useRef, useState, type ChangeEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Badge,
  Button,
  Card,
  Check,
  CheckCircle2,
  Field,
  Pause,
  Play,
  RotateCcw,
  SkipForward,
  TextInput,
  Textarea,
  Upload,
  Volume2,
  XCircle,
} from "../../ui";
import t from "../../locales/zh-CN.json";
import { useActiveTutor } from "../tutors/use-active-tutor";
import { useTutorSpeech } from "../voice/use-tutor-speech";
import {
  createDictationSession,
  gradeDictationSession,
  listDictationSessions,
  specialtyKeys,
  type DictationGradeResult,
  type DictationSession,
} from "./api";
import { fileToBase64 } from "./specialties-helpers";

const copy = t.specialties.dictation;

export interface DictationPanelProps {
  courseId: string;
  trackId?: string | null;
  defaultPauseMs?: number;
  defaultRepeat?: number;
}

export function DictationPanel({
  courseId,
  trackId,
  defaultPauseMs = 4000,
  defaultRepeat = 2,
}: DictationPanelProps) {
  const queries = useQueryClient();
  const { tutor } = useActiveTutor(false);
  const speech = useTutorSpeech();

  const [wordsInput, setWordsInput] = useState("");
  const [activeSession, setActiveSession] = useState<DictationSession | null>(null);
  const [currentIdx, setCurrentIdx] = useState(0);
  const [autoPlaying, setAutoPlaying] = useState(false);
  const [writtenMap, setWrittenMap] = useState<Record<number, string>>({});
  const [confirmDrafts, setConfirmDrafts] = useState<Record<number, string>>({});
  const [photoPayload, setPhotoPayload] = useState<{ base64: string; mime: string; name: string } | null>(null);
  const [gradeResult, setGradeResult] = useState<DictationGradeResult | null>(null);
  const timerRef = useRef<number | null>(null);

  const sessionsQuery = useQuery({
    queryKey: specialtyKeys.dictation(courseId),
    queryFn: () => listDictationSessions(courseId),
    enabled: Boolean(courseId),
  });

  const session = activeSession ?? sessionsQuery.data?.sessions[0] ?? null;

  useEffect(() => {
    return () => {
      if (timerRef.current !== null) window.clearTimeout(timerRef.current);
    };
  }, []);

  const createMutation = useMutation({
    mutationFn: () => {
      const words = wordsInput
        .split(/[\n,\uff0c;]+/)
        .map((w) => w.trim())
        .filter(Boolean);
      return createDictationSession(courseId, {
        words: words.length > 0 ? words : undefined,
        pause_ms: defaultPauseMs,
        repeat: defaultRepeat,
        track_id: trackId ?? undefined,
      });
    },
    onSuccess: (created) => {
      setActiveSession(created);
      setCurrentIdx(0);
      setWrittenMap({});
      setConfirmDrafts({});
      setGradeResult(null);
      void queries.invalidateQueries({ queryKey: specialtyKeys.dictation(courseId) });
    },
  });

  const gradeMutation = useMutation({
    mutationFn: (opts?: { confirmations?: Record<number, string> }) => {
      if (!session) throw new Error("dictation_not_found");
      if (opts?.confirmations) {
        return gradeDictationSession(courseId, session.id, {
          confirmations: opts.confirmations,
        });
      }
      if (photoPayload) {
        return gradeDictationSession(courseId, session.id, {
          image_b64: photoPayload.base64,
          image_mime: photoPayload.mime,
        });
      }
      const answers = session.words.map((item) => ({
        index: item.index,
        written: writtenMap[item.index] ?? "",
      }));
      return gradeDictationSession(courseId, session.id, { answers });
    },
    onSuccess: (graded) => {
      setGradeResult(graded);
      const nextConfirms: Record<number, string> = {};
      for (const item of graded.results) {
        if (item.needs_confirm) {
          nextConfirms[item.index] = item.written;
        }
      }
      setConfirmDrafts(nextConfirms);
      void queries.invalidateQueries({ queryKey: specialtyKeys.dictation(courseId) });
    },
  });

  async function speakWordAt(index: number) {
    if (!session || !session.words[index]) return;
    const item = session.words[index];
    setCurrentIdx(index);
    await speech.speak({
      characterId: tutor?.id,
      text: item.prompt || item.word,
    });
  }

  function startAutoRead(fromIdx = currentIdx) {
    if (!session || session.words.length === 0) return;
    setAutoPlaying(true);
    const runStep = async (idx: number, rep: number) => {
      if (!session.words[idx]) {
        setAutoPlaying(false);
        return;
      }
      await speakWordAt(idx);
      const maxRep = session.config.repeat || defaultRepeat;
      const pause = session.config.pause_ms || defaultPauseMs;
      timerRef.current = window.setTimeout(() => {
        if (rep + 1 < maxRep) {
          void runStep(idx, rep + 1);
        } else if (idx + 1 < session.words.length) {
          void runStep(idx + 1, 0);
        } else {
          setAutoPlaying(false);
        }
      }, pause);
    };
    void runStep(fromIdx, 0);
  }

  function pauseReading() {
    setAutoPlaying(false);
    speech.stop();
    if (timerRef.current !== null) {
      window.clearTimeout(timerRef.current);
      timerRef.current = null;
    }
  }

  async function handlePhotoUpload(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    if (!file) return;
    const encoded = await fileToBase64(file);
    setPhotoPayload({ ...encoded, name: file.name });
  }

  const gradedResults = gradeResult?.results ?? session?.results ?? [];
  const needsConfirmItems = gradedResults.filter((item) => item.needs_confirm);

  return (
    <div className="grid gap-4" data-testid="dictation-panel">
      <Card padding="md" className="grid gap-4">
        <div className="grid gap-1">
          <h2 className="text-title font-semibold text-fg-primary">{copy.title}</h2>
          <p className="text-ui text-fg-secondary">{copy.subtitle}</p>
        </div>

        <Field label={copy.wordsInputLabel}>
          <Textarea
            rows={2}
            value={wordsInput}
            onChange={(event) => setWordsInput(event.target.value)}
            aria-label={copy.wordsInputLabel}
          />
        </Field>

        <div className="flex flex-wrap items-center gap-2">
          <Button
            variant="primary"
            pending={createMutation.isPending}
            onClick={() => createMutation.mutate()}
          >
            <Volume2 size={15} aria-hidden="true" />
            <span>{copy.playBtn}</span>
          </Button>
          {session ? (
            <>
              {autoPlaying ? (
                <Button variant="secondary" onClick={pauseReading}>
                  <Pause size={14} aria-hidden="true" />
                  <span>{copy.pauseBtn}</span>
                </Button>
              ) : (
                <Button variant="secondary" onClick={() => startAutoRead(currentIdx)}>
                  <Play size={14} aria-hidden="true" />
                  <span>{copy.playBtn}</span>
                </Button>
              )}
              <Button variant="ghost" onClick={() => void speakWordAt(currentIdx)}>
                <RotateCcw size={14} aria-hidden="true" />
                <span>{copy.repeatBtn}</span>
              </Button>
              <Button
                variant="ghost"
                disabled={currentIdx + 1 >= session.words.length}
                onClick={() => void speakWordAt(currentIdx + 1)}
              >
                <SkipForward size={14} aria-hidden="true" />
                <span>{copy.nextBtn}</span>
              </Button>
            </>
          ) : null}
        </div>

        {createMutation.isError ? (
          <p role="alert" className="text-ui text-danger-text">
            {t.specialties.common.error}
          </p>
        ) : null}

        {session ? (
          <div className="grid gap-4 border-t border-line-subtle pt-4">
            <div className="flex flex-wrap items-center justify-between gap-2 text-caption text-fg-secondary">
              <span>
                #{currentIdx + 1} / {session.words.length}
              </span>
              <span>
                {Math.round(session.config.pause_ms / 1000)}s · ×{session.config.repeat}
              </span>
            </div>

            <div className="grid gap-2.5 sm:grid-cols-2">
              {session.words.map((item) => (
                <div
                  key={item.index}
                  className="grid gap-1.5 rounded-md border border-line-subtle bg-surface-page p-3"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-caption font-medium text-fg-secondary">
                      #{item.index + 1}
                    </span>
                    <Button
                      size="sm"
                      variant="ghost"
                      onClick={() => void speakWordAt(item.index)}
                      aria-label={copy.repeatBtn}
                    >
                      <Volume2 size={13} aria-hidden="true" />
                    </Button>
                  </div>
                  <TextInput
                    value={writtenMap[item.index] ?? ""}
                    onChange={(event) =>
                      setWrittenMap((prev) => ({ ...prev, [item.index]: event.target.value }))
                    }
                    aria-label={`${copy.submitAnswerLabel} ${item.index + 1}`}
                  />
                </div>
              ))}
            </div>

            <div className="flex flex-wrap items-center gap-3">
              <label className="button quiet cursor-pointer">
                <Upload size={14} aria-hidden="true" />
                <span>{photoPayload ? photoPayload.name : copy.photoInputLabel}</span>
                <input
                  type="file"
                  accept="image/*"
                  className="sr-only"
                  onChange={(event) => void handlePhotoUpload(event)}
                />
              </label>
              <Button
                variant="primary"
                pending={gradeMutation.isPending}
                onClick={() => gradeMutation.mutate(undefined)}
              >
                <Check size={14} aria-hidden="true" />
                <span>{copy.checkBtn}</span>
              </Button>
            </div>
          </div>
        ) : null}

        {needsConfirmItems.length > 0 ? (
          <div
            data-testid="dictation-uncertain-chars"
            className="grid gap-3 rounded-lg border border-warn bg-warn-soft/40 p-4"
          >
            <h3 className="text-ui font-semibold text-warn-text">{copy.uncertainTitle}</h3>
            <div className="grid gap-2.5">
              {needsConfirmItems.map((item) => (
                <div
                  key={item.index}
                  className="grid gap-2 rounded-md border border-line-subtle bg-surface-card p-3 sm:grid-cols-[1fr_auto] sm:items-center"
                >
                  <div className="grid gap-1.5">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <Badge tone="warn">#{item.index + 1}</Badge>
                      {item.uncertain_chars.map((uc, idx) => (
                        <Badge key={`${uc.position}-${idx}`} tone="warn" data-uncertain-char="true">
                          {uc.char} ({Math.round(uc.confidence * 100)}%)
                        </Badge>
                      ))}
                    </div>
                    <TextInput
                      value={confirmDrafts[item.index] ?? item.written}
                      onChange={(event) =>
                        setConfirmDrafts((prev) => ({ ...prev, [item.index]: event.target.value }))
                      }
                      aria-label={`${copy.confirmCharBtn} ${item.index + 1}`}
                    />
                  </div>
                  <Button
                    size="sm"
                    variant="primary"
                    pending={gradeMutation.isPending}
                    onClick={() =>
                      gradeMutation.mutate({
                        confirmations: { [item.index]: confirmDrafts[item.index] ?? item.written },
                      })
                    }
                  >
                    <span>{copy.confirmCharBtn}</span>
                  </Button>
                </div>
              ))}
            </div>
          </div>
        ) : null}

        {gradeResult ? (
          <div className="grid gap-3 rounded-lg border border-line-default bg-surface-page p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <strong className="text-ui font-semibold text-fg-primary">
                {copy.scoreSummary
                  .replace("{correct}", String(gradeResult.correct_count))
                  .replace("{total}", String(gradeResult.total_words))}
              </strong>
              {gradeResult.created_review_card_ids.length > 0 ? (
                <Badge tone="accent">{copy.missedQueued}</Badge>
              ) : null}
            </div>
            <ul className="grid gap-1.5 sm:grid-cols-2">
              {gradeResult.results.map((item) => (
                <li
                  key={item.index}
                  className="flex items-center justify-between gap-2 rounded-md border border-line-subtle bg-surface-card px-3 py-2 text-caption"
                >
                  <span className="inline-flex items-center gap-1.5 font-medium text-fg-primary">
                    {item.status === "correct" ? (
                      <CheckCircle2 size={14} className="text-ok" aria-hidden="true" />
                    ) : (
                      <XCircle size={14} className="text-retry" aria-hidden="true" />
                    )}
                    <span>{item.word}</span>
                  </span>
                  <span className="text-fg-secondary">
                    {item.status === "skipped" ? copy.skipped : item.written || "—"}
                    {item.note === "capitals" ? ` · ${copy.capitals}` : ""}
                  </span>
                </li>
              ))}
            </ul>
          </div>
        ) : null}
      </Card>
    </div>
  );
}
