import { useEffect, useMemo, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import type { TutorVideoBoxHandle } from "@companion-space/avatar-engine/video-box";
import { LessonText } from "@companion-space/board";
import {
  charactersKey,
  fetchCharacters,
  fetchSettings,
  fetchVoiceSettings,
  settingsKey,
  voiceSettingsKey,
  type Character,
} from "../../app/api";
import { Loading, Problem } from "../../app/ui";
import { ArrowLeft, Badge, Button, ChoiceCardGroup, RefreshCw } from "../../ui";
import { normalizeWordTimingStartMs } from "../characters/video-config";
import { restoreClassroom } from "../classroom/lesson-state";
import { captionDelay } from "../classroom/timeline";
import { prepareTutorSpeech, useTutorSpeech, type SpeakResult } from "../voice/use-tutor-speech";
import t from "../../locales/zh-CN.json";
import { ReplayStage } from "./replay-stage";
import { fetchSample, sampleKey, type Sample } from "./sample-api";

const copy = t.sample;

type SpeechLookahead = {
  requests: Map<number, ReturnType<typeof prepareTutorSpeech>>;
  position: number;
  pending: boolean;
  localNeural: boolean;
};

function readyLocalSpeech(result: SpeakResult) {
  return result.kind === "audio" && Boolean(result.audio_b64)
    && result.engine === "local_neural" && !result.degraded_from;
}

function SampleRecording({
  sample,
  teacher,
  preferCustom,
}: {
  sample: Sample;
  teacher?: Character | null;
  preferCustom: boolean;
}) {
  const events = useMemo(() => [...sample.events].sort((a, b) => a.seq - b.seq), [sample.events]);
  const [position, setPosition] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(1);
  const [choice, setChoice] = useState<string>();
  const [voiceDegraded, setVoiceDegraded] = useState(false);
  const [speaking, setSpeaking] = useState(false);
  const [selectedCustom, setCustomVoice] = useState<boolean>();
  const customVoice = selectedCustom ?? preferCustom;
  const recordingAvailable = Boolean(teacher && teacher.id === sample.narration?.character_id);
  const useRecording = recordingAvailable && !customVoice;
  const videoRef = useRef<TutorVideoBoxHandle>(null);
  const speech = useTutorSpeech();
  const { speak, stop } = speech;
  const lookahead = useRef<SpeechLookahead | null>(null);

  const row = events[position - 1];
  const finished = position >= events.length;
  const question = row?.type === "ask";
  const state = useMemo(() => restoreClassroom(events, row?.seq ?? 0), [events, row?.seq]);
  const options = question ? sample.branches[String(row.seq)] : undefined;
  const advancing = playing && !finished && !question;
  const feedback = choice ? options?.[choice] : undefined;

  useEffect(() => {
    const queue: SpeechLookahead = {
      requests: new Map(),
      position: 0,
      pending: false,
      localNeural: false,
    };
    lookahead.current = queue;
    return () => {
      lookahead.current = null;
      for (const request of queue.requests.values()) request.cancel();
    };
  }, [playing, question, finished, teacher, speed, sample, useRecording]);

  // Synthesize sample say lines via unified useTutorSpeech (WebAudio + 60fps viseme telemetry);
  // never silently invoke robotic Windows SAPI on failure — degrade cleanly to timed caption dwell with a visible notice.
  useEffect(() => {
    if (!advancing) {
      stop();
      return;
    }

    const isSay = row?.type === "say";
    const text = isSay ? String(row.data.text ?? "").trim() : "";
    const dwell = isSay
      ? Math.round(captionDelay(text, teacher?.voice.rate) / speed)
      : Math.round(200 / speed);

    if (!isSay || !text || !teacher) {
      const timer = window.setTimeout(() => setPosition((idx) => idx + 1), dwell);
      return () => window.clearTimeout(timer);
    }

    let cancelled = false;
    let fallbackTimer = 0;
    const queue = lookahead.current;
    if (!queue) return;
    queue.position = position;
    const prepared = queue.requests.get(row.seq);
    queue.requests.delete(row.seq);

    const fillLookahead = () => {
      // Keep at most three future lines, including the only synthesis request in flight.
      const limit = queue.localNeural ? 3 : 1;
      if (lookahead.current !== queue || queue.pending || queue.requests.size >= limit) return;
      for (const next of events.slice(queue.position)) {
        if (next.type === "ask") return;
        if (next.type !== "say" || queue.requests.has(next.seq)) continue;
        const nextText = String(next.data.text ?? "").trim();
        if (!nextText) continue;
        const request = prepareTutorSpeech({
          characterId: teacher.id,
          text: nextText,
          recordedSampleSeq: useRecording ? next.seq : undefined,
        });
        queue.requests.set(next.seq, request);
        queue.pending = true;
        void request.result.then((result) => {
          queue.pending = false;
          queue.localNeural = queue.localNeural && readyLocalSpeech(result);
          if (queue.localNeural) fillLookahead();
        }, () => {
          queue.pending = false;
          queue.localNeural = false;
        });
        return;
      }
    };

    const advanceNext = () => {
      if (cancelled) return;
      window.clearTimeout(fallbackTimer);
      setSpeaking(false);
      setPosition((idx) => idx + 1);
    };

    const runTimedCaptionDwell = () => {
      if (cancelled) return;
      queue.localNeural = false;
      setVoiceDegraded(true);
      setSpeaking(false);
      fallbackTimer = window.setTimeout(advanceNext, dwell);
    };

    void speak(
      {
        characterId: teacher.id,
        text: text.slice(0, 240),
        playbackRate: speed,
        recordedSampleSeq: useRecording ? row.seq : undefined,
      },
      {
        onStart: (result) => {
          if (!cancelled) {
            window.clearTimeout(fallbackTimer);
            setVoiceDegraded(false);
            setSpeaking(true);
            queue.localNeural = !useRecording && readyLocalSpeech(result);
            fillLookahead();
          }
        },
        onEnd: advanceNext,
        onError: () => {
          window.clearTimeout(fallbackTimer);
          runTimedCaptionDwell();
        },
        onLevel: (level) => videoRef.current?.pushSpeechLevel(level),
        onAudioTelemetry: (frame) => videoRef.current?.pushAudioTelemetry?.(frame),
        onSpeechChunk: (chunk) => videoRef.current?.pushSpeechChunk(chunk),
        onWordTimings: (timings, startAtMs) =>
          videoRef.current?.pushWordTimings?.(timings, normalizeWordTimingStartMs(startAtMs)),
      },
      prepared,
    ).then((played) => {
      if (cancelled || played) return;
      window.clearTimeout(fallbackTimer);
      runTimedCaptionDwell();
    });

    return () => {
      cancelled = true;
      window.clearTimeout(fallbackTimer);
      stop();
      setSpeaking(false);
    };
  }, [advancing, events, position, row, speak, speed, stop, teacher, useRecording]);

  function continueLesson() {
    const answerBeat =
      feedback && row
        ? events.findIndex(
            (event, index) => index >= position && event.type === "beat.end" && event.gen > row.gen,
          )
        : -1;
    setPosition(answerBeat >= 0 ? answerBeat + 1 : position + 1);
    setChoice(undefined);
    setPlaying(true);
  }

  // Ended -> Light Focus-style Recap container locked to 100dvh (§5.8)
  if (finished) {
    return (
      <div className="flex h-[100dvh] max-h-[100dvh] flex-col overflow-hidden bg-surface-page text-fg-primary">
        <header className="shrink-0 border-b border-line-subtle bg-surface-card/90 backdrop-blur-xs">
          <div className="mx-auto flex h-12 max-w-[880px] items-center justify-between gap-3 px-4">
            <Link
              to="/welcome"
              className="inline-flex min-h-9 items-center gap-1.5 rounded-md px-2 py-1 text-caption font-medium text-fg-secondary hover:bg-surface-sunken hover:text-fg-primary"
            >
              <ArrowLeft size={15} aria-hidden="true" />
              <span>{t.welcome.heading}</span>
            </Link>
            <Badge tone="neutral" data-testid="sample-prerecorded-badge">
              {t.classroom.sampleBadge}
            </Badge>
          </div>
        </header>
        <main id="main" className="mx-auto flex min-h-0 w-full max-w-[880px] flex-1 flex-col justify-center gap-5 overflow-y-auto px-4 py-6">
          <div className="grid gap-1.5">
            <h1 className="text-display font-semibold text-fg-primary">{sample.title}</h1>
            <p className="text-caption text-fg-secondary">
              {copy.recording} · {sample.model} · {sample.recorded_at}
            </p>
          </div>
          <section className="grid gap-3 rounded-lg border border-line-subtle bg-surface-card p-5 shadow-1">
            <h2 className="text-title font-semibold text-fg-primary">{t.classroom.recap}</h2>
            {sample.recap?.summary ? <LessonText source={sample.recap.summary} /> : null}
          </section>
          <div className="flex flex-wrap items-center gap-3">
            <Link
              to="/settings/ai"
              className="inline-flex min-h-11 items-center justify-center rounded-md bg-accent px-5 text-ui font-medium text-on-accent hover:bg-accent-strong"
            >
              {t.classroom.sampleConnectCta}
            </Link>
            <Button
              variant="secondary"
              leftIcon={<RefreshCw size={15} />}
              onClick={() => {
                setPosition(0);
                setChoice(undefined);
                setPlaying(true);
              }}
            >
              {copy.restart}
            </Button>
          </div>
        </main>
      </div>
    );
  }

  const tray = question ? (
    <section
      data-surface="paper"
      data-testid="answer-tray"
      aria-label={t.classroom.question}
      className="cs-stage-tray cs-tray-enter"
    >
      <div className="grid gap-1 border-b border-line-subtle bg-surface-card px-4 py-2.5">
        <span className="text-caption font-semibold text-accent-strong">{t.classroom.question}</span>
        {state.ask?.widget ? (
          <div className="text-ui font-medium leading-snug text-fg-primary [&>p]:m-0">
            <LessonText source={state.ask.widget.stem} />
          </div>
        ) : null}
      </div>

      <div className="overflow-y-auto px-4 py-2.5">
        {options && !feedback ? (
          <ChoiceCardGroup
            options={state.ask?.widget?.options ?? []}
            mode="single"
            value={choice ?? ""}
            label={t.classroom.question}
            onChange={(next) => setChoice(Array.isArray(next) ? next[0] : next)}
          />
        ) : (
          <div data-testid="sample-feedback" aria-live="polite" className="grid gap-2 text-ui text-fg-primary">
            {feedback?.map((line, index) => (
              <LessonText key={index} source={line} />
            ))}
          </div>
        )}
      </div>

      {!options || feedback ? (
        <div className="flex items-center justify-between gap-2 border-t border-line-subtle bg-surface-card px-4 py-2.5">
          <Button variant="primary" onClick={continueLesson}>
            {copy.continue}
          </Button>
        </div>
      ) : null}
    </section>
  ) : null;

  return (
    <ReplayStage
      title={sample.title}
      backTo="/welcome"
      backLabel={t.welcome.heading}
      events={events}
      position={position}
      playing={playing}
      speed={speed}
      speaking={advancing && speaking}
      teacher={teacher}
      videoRef={videoRef}
      disablePlay={question}
      tray={tray}
      topbarBadges={
        <>
          <Badge tone="neutral" data-testid="sample-prerecorded-badge">
            {t.classroom.sampleBadge}
          </Badge>
          {recordingAvailable ? (
            <select aria-label={copy.audioTrack} value={customVoice ? "custom" : "recorded"}
              className="min-h-9 rounded-md border border-line-subtle bg-surface-card px-2 text-caption"
              onChange={(event) => setCustomVoice(event.target.value === "custom")}>
              <option value="recorded">{copy.originalVoice}</option>
              <option value="custom">{copy.currentVoice}</option>
            </select>
          ) : null}
          {speech.loading && playing ? <span role="status" className="text-caption">{copy.preparingVoice}</span> : null}
          {voiceDegraded || speech.unavailable ? (
            <Link
              to="/settings/tutor"
              data-testid="sample-voice-degraded-link"
              className="inline-flex items-center gap-1.5 rounded-full border border-warn/40 bg-warn-soft px-2.5 py-0.5 text-caption font-medium text-warn-text hover:underline"
            >
              <span>{t.speech.unavailable}</span>
              <span>· {t.speech.fixVoice}</span>
            </Link>
          ) : null}
        </>
      }
      dockExtra={
        <Link
          to="/settings/ai"
          className="hidden min-h-11 items-center rounded-md border border-line-subtle bg-surface-card px-3 text-caption font-medium text-fg-primary hover:bg-surface-sunken lg:inline-flex"
        >
          {copy.connect}
        </Link>
      }
      onTogglePlay={() => {
        if (finished) {
          setPosition(0);
          setChoice(undefined);
          setPlaying(true);
        } else {
          setPlaying((prev) => !prev);
        }
      }}
      onSeekPosition={(nextIdx) => {
        setPlaying(false);
        setChoice(undefined);
        setPosition(nextIdx);
      }}
      onSpeedChange={setSpeed}
    />
  );
}

export default function SampleLesson() {
  const sample = useQuery({ queryKey: sampleKey, queryFn: fetchSample, staleTime: Infinity });
  const settings = useQuery({ queryKey: settingsKey, queryFn: fetchSettings, staleTime: 60_000 });
  const roster = useQuery({ queryKey: charactersKey, queryFn: fetchCharacters, staleTime: 60_000 });
  const teacher =
    roster.data?.find((entry) => entry.id === settings.data?.default_character_id) ??
    roster.data?.[0] ??
    null;

  const matchesRecording = Boolean(teacher && teacher.id === sample.data?.narration?.character_id);
  const voices = useQuery({
    queryKey: voiceSettingsKey, queryFn: fetchVoiceSettings, enabled: matchesRecording, staleTime: 60_000,
  });
  if (sample.isPending || roster.isPending || settings.isPending || (matchesRecording && voices.isPending)) {
    return (
      <main id="main" className="mx-auto flex h-[100dvh] max-h-[100dvh] max-w-[640px] flex-col justify-center overflow-hidden p-8">
        <h1 className="sr-only">{t.app.titles.sample}</h1>
        <Loading />
      </main>
    );
  }
  if (sample.isError) {
    return (
      <main id="main" className="mx-auto flex h-[100dvh] max-h-[100dvh] max-w-[640px] flex-col justify-center overflow-hidden p-8">
        <h1 className="sr-only">{t.app.titles.sample}</h1>
        <Problem error={sample.error} onRetry={() => void sample.refetch()} />
      </main>
    );
  }
  if (!sample.data) {
    return (
      <main id="main" className="mx-auto flex h-[100dvh] max-h-[100dvh] max-w-[640px] flex-col justify-center overflow-hidden p-8">
        <h1>{copy.open}</h1>
        <p className="notice">{copy.unavailable}</p>
      </main>
    );
  }
  const preferCustom = Boolean(voices.data?.default || (teacher && voices.data?.characters?.[teacher.id]));
  return <SampleRecording sample={sample.data} teacher={teacher} preferCustom={preferCustom} />;
}
