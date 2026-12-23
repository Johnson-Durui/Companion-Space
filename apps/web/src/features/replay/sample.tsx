import { useEffect, useMemo, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router";
import clsx from "clsx";
import type { TutorVideoBoxHandle } from "@companion-space/avatar-engine/video-box";
import {
  LessonText,
  type MinigameClientSubmitPayload,
  type MinigameTelemetryPayload,
} from "@companion-space/board";
import { SoundCuePlayer } from "../../audio";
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
import { ArrowLeft, Badge, Button, ChoiceCardGroup, RefreshCw, toast } from "../../ui";
import { normalizeWordTimingStartMs } from "../characters/video-config";
import type { Block } from "../classroom/board";
import { restoreClassroom } from "../classroom/lesson-state";
import { SlideDeckStage, type ClassroomDeckSurfaceMode } from "../classroom/slide-deck-stage";
import { captionDelay } from "../classroom/timeline";
import { MicroBurst } from "../visuals";
import { prepareTutorSpeech, silenceReason, type SpeakResult, useTutorSpeech } from "../voice/use-tutor-speech";
import t from "../../locales/zh-CN.json";
import { ReplayStage } from "./replay-stage";
import { fetchSample, sampleTrackKey, type Sample } from "./sample-api";
import { SamplePractice, sampleExercises, type PracticeResults } from "./sample-practice";
import {
  buildSampleSlideDeckDetail,
  deriveSampleWorldCoaching,
  gradeSampleMinigameLocally,
} from "./sample-grader";

const copy = t.sample;

const FEATURED_SAMPLE_TUTOR_IDS = [
  "tutor-luzhixing",
  "tutor-yuwanci",
  "tutor-jimingge",
  "tutor-chutang",
  "tutor-xuechuan",
  "tutor-lanyue",
] as const;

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
  switchableTutors,
  onSelectTutor,
  selectedTrack,
  onSelectTrack,
  preferCustom,
}: {
  sample: Sample;
  teacher?: Character | null;
  switchableTutors: readonly Character[];
  onSelectTutor: (characterId: string) => void;
  selectedTrack?: string;
  onSelectTrack: (trackId: string) => void;
  preferCustom: boolean;
}) {
  const events = useMemo(() => {
    // A recorded learner's verdict is never evidence for the viewer's branch choice.
    const interactive = new Set(sample.events.filter((event) => event.type === "ask" && sample.branches[event.seq])
      .map((event) => event.data.item_id).filter(Boolean));
    return [...sample.events].sort((a, b) => a.seq - b.seq).map((event) =>
      event.type === "judge" && interactive.has(event.data.item_id)
        ? { ...event, data: { item_id: event.data.item_id } }
        : event,
    );
  }, [sample]);
  const exercises = useMemo(() => sampleExercises(events, sample.branches), [events, sample.branches]);
  const [results, setResults] = useState<PracticeResults>({});
  const [position, setPosition] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(1);
  const [choice, setChoice] = useState<string>();
  const [voiceDegraded, setVoiceDegraded] = useState(false);
  const [speaking, setSpeaking] = useState(false);
  const [selectedCustom, setCustomVoice] = useState<boolean>();
  const [browsedSlideNo, setBrowsedSlideNo] = useState<number | null>(null);
  const [manualSurfaceMode, setManualSurfaceMode] = useState<ClassroomDeckSurfaceMode | null>(null);
  const [burstSeq, setBurstSeq] = useState(0);
  const [burstCount, setBurstCount] = useState(1);
  const [burstVisible, setBurstVisible] = useState(false);
  const soundCuesRef = useRef<SoundCuePlayer | null>(null);

  const customVoice = selectedCustom ?? preferCustom;
  const recordingAvailable = Boolean(teacher && teacher.id === sample.narration?.character_id);
  const useRecording = recordingAvailable && !customVoice;
  const videoRef = useRef<TutorVideoBoxHandle>(null);
  const speech = useTutorSpeech();
  const { speak, stop } = speech;
  const lookahead = useRef<SpeechLookahead | null>(null);

  useEffect(() => {
    soundCuesRef.current = new SoundCuePlayer();
    return () => {
      void soundCuesRef.current?.close();
      soundCuesRef.current = null;
    };
  }, []);

  useEffect(() => {
    if (!burstVisible) return;
    const timer = window.setTimeout(() => setBurstVisible(false), 1400);
    return () => window.clearTimeout(timer);
  }, [burstVisible, burstSeq]);

  const row = events[position - 1];
  const finished = position >= events.length;
  const activeChapter = sample.chapters?.filter((chapter) => chapter.event_index <= position).at(-1)
    ?? sample.chapters?.[0];
  const chapterButton = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (finished || !activeChapter) return;
    const reveal = () => chapterButton.current?.scrollIntoView({ block: "nearest", inline: "nearest" });
    reveal();
    window.addEventListener("resize", reveal);
    return () => window.removeEventListener("resize", reveal);
  }, [activeChapter, finished]);
  const question = row?.type === "ask";
  const state = useMemo(() => restoreClassroom(events, row?.seq ?? 0), [events, row?.seq]);
  const options = question ? sample.branches[String(row.seq)] : undefined;
  const practicePause = exercises.some((exercise) => exercise.pauseAt === position);
  const advancing = playing && !finished && !question && !practicePause;
  const feedback = choice ? options?.[choice] : undefined;

  const deckDetail = useMemo(
    () => (sample.slide_deck ? buildSampleSlideDeckDetail(sample.slide_deck) : null),
    [sample.slide_deck],
  );
  const teacherSlideNo = state.slideNo ?? deckDetail?.slides[0]?.slide_no ?? 1;
  const hasInteractiveBoardBlocks = useMemo(
    () => state.board.some((b) => b.type !== "slide"),
    [state.board],
  );
  // Keep an interactive chart visible when the narration updates a slide bullet.
  const firstEvent = activeChapter && events[activeChapter.event_index - 1];
  const focusBoard = (firstEvent?.type === "board" && firstEvent.data.type === "plot")
    || state.board.some((block) =>
      block.id === state.activeBlockId && (block.type === "minigame" || block.type === "plot"),
    );
  const effectiveSurfaceMode: ClassroomDeckSurfaceMode =
    manualSurfaceMode ?? (focusBoard ? "board" : hasInteractiveBoardBlocks ? "split" : "deck");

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
  }, [advancing, teacher, speed, sample, useRecording]);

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
      for (let i = queue.position; i < events.length; i++) {
        const next = events[i]!;
        if (next.type === "ask" || exercises.some((exercise) => exercise.pauseAt === i + 1)) return;
        if (next.type !== "say" || queue.requests.has(next.seq)) continue;
        const nextText = String(next.data.text ?? "").trim();
        if (!nextText) continue;
        const request = prepareTutorSpeech({
          characterId: teacher.id,
          text: nextText,
          recordedSampleSeq: useRecording ? next.seq : undefined,
          recordedSampleTrack: sample.track,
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
        recordedSampleTrack: sample.track,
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
  }, [advancing, events, exercises, position, row, sample.track, speak, speed, stop, teacher, useRecording]);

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

  function jumpToEventIndex(nextIdx: number, autoPlay = false) {
    const clamped = Math.max(0, Math.min(events.length, nextIdx));
    setBurstVisible(false);
    setPlaying(autoPlay);
    setChoice(undefined);
    setBrowsedSlideNo(null);
    setManualSurfaceMode(null);
    setPosition(clamped);
  }

  function findSlideEventIndex(slideNo: number): number {
    const exact = events.findIndex(
      (ev) => ev.type === "slide_step" && Number(ev.data.slide ?? ev.data.slide_no) === slideNo,
    );
    if (exact >= 0) return exact + 1;
    const boardIdx = events.findIndex((ev) => {
      if (ev.type !== "board" || ev.data.type !== "slide" || typeof ev.data.content !== "string") {
        return false;
      }
      try {
        const parsed = JSON.parse(ev.data.content) as { slide_no?: number };
        return Number(parsed.slide_no) === slideNo;
      } catch {
        return false;
      }
    });
    return boardIdx >= 0 ? boardIdx + 1 : -1;
  }

  function findChapterByKind(pattern: RegExp): number {
    const ch = sample.chapters?.find((item) => pattern.test(item.id) || pattern.test(item.label));
    if (ch) return ch.event_index;
    const evIdx = events.findIndex(
      (ev) => ev.type === "board" && ev.data.type === "minigame" && typeof ev.data.content === "string" && pattern.test(ev.data.content),
    );
    return evIdx >= 0 ? evIdx + 1 : -1;
  }

  function handleExplainSlide(slideNo: number) {
    const idx = findSlideEventIndex(slideNo);
    setBrowsedSlideNo(null);
    if (idx > 0) {
      jumpToEventIndex(idx, true);
    } else {
      videoRef.current?.playClip("speak_explain_a", state.avatar.gen + 1);
      toast.info(copy.slideExplainPrompt.replace("{no}", String(slideNo)), {
        dedupeKey: "sample-slide-explain",
      });
    }
  }

  function handleSampleMinigameSubmit(block: Block, payload: MinigameClientSubmitPayload) {
    const outcome = gradeSampleMinigameLocally(block, payload, sample.minigame_solutions, results[block.id]?.grade);
    if (!outcome) {
      toast.error(copy.gradeUnavailable, { dedupeKey: "sample-grade" });
      return;
    }
    const { verdict } = outcome;
    if (verdict !== "hint") {
      setResults((prev) => ({
        ...prev,
        [block.id]: {
          attempts: (prev[block.id]?.attempts ?? 0) + (verdict === "dont_know" ? 0 : 1),
          grade: outcome,
          verdict: payload.mechanic === "speed_blitz" && outcome.status === "active" ? "answered" : verdict,
        },
      }));
    }
    const nextGen = state.avatar.gen + 1;
    if (outcome.verdict === "correct") {
      videoRef.current?.triggerInstantAction(
        outcome.avatar_oneshot === "celebrate" ? "praise_clap" : "praise_thumbs_up",
        nextGen,
      );
      setBurstCount(Math.max(1, outcome.streak ?? 1));
      setBurstSeq((prev) => prev + 1);
      setBurstVisible(true);
      soundCuesRef.current?.play(outcome.status === "completed" ? "fanfare" : "correct");
    } else if (outcome.verdict === "hint") {
      videoRef.current?.triggerInstantAction("empathy_nod", nextGen);
    } else {
      videoRef.current?.triggerInstantAction("gentle_encourage", nextGen);
      soundCuesRef.current?.play("retry");
    }
    return outcome;
  }

  function handleSampleMinigameTelemetry(
    block: Block,
    _gameId: string,
    payload: MinigameTelemetryPayload,
  ) {
    const nudge = deriveSampleWorldCoaching(block, payload);
    if (nudge) {
      videoRef.current?.triggerInstantAction("gentle_encourage", state.avatar.gen + 1);
      soundCuesRef.current?.play("retry");
    }
    return nudge;
  }

  // Ended -> Light Focus-style Recap container locked to 100dvh (§5.8)
  if (finished) {
    return (
      <div
        data-theme={teacher?.theme || undefined}
        className="cs-atelier-recap flex h-[100dvh] max-h-[100dvh] flex-col overflow-hidden bg-surface-page text-fg-primary"
      >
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
        <main id="main" className="mx-auto grid min-h-0 w-full max-w-[880px] flex-1 auto-rows-max content-start gap-5 overflow-y-auto px-4 py-6 sm:py-10">
          <div className="grid gap-2 border-b border-line-default pb-4 sm:pb-6">
            <h1 className="text-headline font-semibold text-fg-primary sm:text-display">{sample.title}</h1>
            <p className="text-caption text-fg-secondary">
              {copy.recording} · {sample.model} · {sample.recorded_at}
            </p>
          </div>
          <SamplePractice exercises={exercises} results={results} onPractice={jumpToEventIndex} />
          <section className="grid gap-3 border-t-2 border-t-accent bg-surface-card p-4 sm:p-5">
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
                setResults({});
                jumpToEventIndex(0, true);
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
            onChange={(next) => {
              const key = Array.isArray(next) ? next[0] : next;
              if (!key || !options[key]) return;
              setChoice(key);
              const id = `choice:${row.seq}`;
              const expected = sample.choice_answers?.[row.seq];
              setResults((prev) => ({
                ...prev,
                [id]: {
                  attempts: (prev[id]?.attempts ?? 0) + 1,
                  choice: key,
                  feedback: options[key].join(""),
                  verdict: !expected || !options[expected] ? "answered" : expected === key ? "correct" : "incorrect",
                },
              }));
            }}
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

  const chapterStrip = (
    <div className="cs-sample-chapters shrink-0 border-b border-line-subtle px-2 py-1.5 sm:px-3">
      <div className="flex items-center justify-between gap-1">
        <nav aria-label={copy.chapterJump} data-testid="sample-chapter-strip"
          className="flex min-w-0 items-center gap-0.5 overflow-x-auto">
          {sample.chapters?.map((ch) => {
            const isActive = ch === activeChapter;
            return (
              <button
                key={ch.id}
                ref={isActive ? chapterButton : undefined}
                type="button"
                data-testid={`sample-chapter-${ch.id}`}
                aria-current={isActive ? "step" : undefined}
                onClick={() => jumpToEventIndex(ch.event_index, false)}
                className={clsx(
                  "min-h-10 shrink-0 rounded-sm px-2 text-caption font-medium transition-colors duration-fast",
                  isActive
                    ? "bg-surface-card text-accent-strong shadow-1"
                    : "text-fg-secondary hover:text-fg-primary",
                )}
              >
                {ch.label}
              </button>
            );
          })}
        </nav>
        <Button data-testid="sample-open-recap" variant="secondary" className="min-h-11 shrink-0"
          onClick={() => jumpToEventIndex(events.length)}>
          {copy.openRecap}
        </Button>
      </div>
      {practicePause && (
        <div className="flex items-center justify-between gap-2 pt-1">
          <span role="status" className="text-caption text-fg-secondary">{copy.practiceTurn}</span>
          <Button variant="primary" className="min-h-11 shrink-0" onClick={continueLesson}>{copy.continue}</Button>
        </div>
      )}
    </div>
  );

  const deckStageNode = deckDetail ? (
    <SlideDeckStage
      deck={deckDetail}
      initialView={sample.track === "flagship" ? "image" : undefined}
      flagshipPresentation={sample.track === "flagship"}
      teacherSlideNo={teacherSlideNo}
      browsedSlideNo={browsedSlideNo}
      surfaceMode={effectiveSurfaceMode}
      activePoint={state.activePoint}
      ready
      onChangeBrowsedSlide={setBrowsedSlideNo}
      onChangeSurfaceMode={setManualSurfaceMode}
      onExplainSlide={handleExplainSlide}
      onAskOnSlide={() => {
        toast.info(copy.slideAskPrompt, { dedupeKey: "sample-slide-ask" });
      }}
      onLocateBullet={() => {
        toast.info(copy.slideAskPrompt, { dedupeKey: "sample-slide-locate" });
      }}
      onLaunchSlidePlayableWorld={() => {
        const idx = findChapterByKind(/playable_world|world|游戏世界/);
        if (idx > 0) jumpToEventIndex(idx, false);
      }}
      onLaunchSlideMinigame={() => {
        const idx = findChapterByKind(/minigame|concept_match|spot_error|小游戏|闯关/);
        if (idx > 0) jumpToEventIndex(idx, false);
      }}
    />
  ) : undefined;

  return (
    <ReplayStage
      title={sample.title}
      flagshipPresentation={sample.track === "flagship"}
      mobileTitle={<span data-testid="sample-mobile-recording" className="text-caption">{copy.mobileRecording}</span>}
      backTo="/welcome"
      backLabel={t.welcome.heading}
      events={events}
      position={position}
      playing={playing && !practicePause}
      speed={speed}
      speaking={advancing && speaking}
      teacher={teacher}
      stageTheme={teacher?.theme || undefined}
      videoRef={videoRef}
      disablePlay={question}
      allowMinigameInteraction
      preferBoard={effectiveSurfaceMode === "board"}
      topBanner={chapterStrip}
      deckStage={deckStageNode}
      hideBoardStack={Boolean(deckDetail && effectiveSurfaceMode === "deck")}
      onSubmitMinigame={handleSampleMinigameSubmit}
      onMinigameTelemetry={handleSampleMinigameTelemetry}
      burstOverlay={
        <MicroBurst
          key={burstSeq}
          active={burstVisible}
          kind={burstCount >= 2 ? "combo" : "correct"}
          comboCount={burstCount}
        />
      }
      tray={tray}
      topbarBadges={
        <>
          {sample.available_tracks && sample.available_tracks.length > 1 ? (
            <select
              aria-label={copy.trackSwitch}
              data-testid="sample-track-select"
              value={selectedTrack ?? sample.track ?? sample.available_tracks[0]!.id}
              className="min-h-9 max-w-[min(30vw,118px)] truncate rounded-md border border-line-subtle bg-surface-card px-1.5 text-caption text-fg-primary sm:max-w-[200px] sm:px-2 md:max-w-none"
              onChange={(event) => onSelectTrack(event.target.value)}
            >
              {sample.available_tracks.map((trk) => (
                <option key={trk.id} value={trk.id}>
                  {trk.title}
                </option>
              ))}
            </select>
          ) : null}
          {switchableTutors.length > 1 && teacher ? (
            <select
              aria-label={copy.switchTutor}
              data-testid="sample-tutor-select"
              value={teacher.id}
              className="min-h-9 max-w-[78px] truncate rounded-md border border-line-subtle bg-surface-card px-1.5 text-caption font-medium text-fg-primary sm:max-w-[112px] sm:px-2 md:max-w-none"
              onChange={(event) => onSelectTutor(event.target.value)}
            >
              {switchableTutors.map((entry) => (
                <option key={entry.id} value={entry.id}>
                  {entry.name}
                </option>
              ))}
            </select>
          ) : null}
          <span className="hidden md:inline-flex">
            <Badge tone="neutral" data-testid="sample-prerecorded-badge">
              {t.classroom.sampleBadge}
            </Badge>
          </span>
          {recordingAvailable ? (
            <select aria-label={copy.audioTrack} value={customVoice ? "custom" : "recorded"}
              className="hidden min-h-9 rounded-md border border-line-subtle bg-surface-card px-2 text-caption sm:inline-block"
              onChange={(event) => setCustomVoice(event.target.value === "custom")}>
              <option value="recorded">{copy.originalVoice}</option>
              <option value="custom">{copy.currentVoice}</option>
            </select>
          ) : null}
          {speech.loading && playing ? <span role="status" className="hidden text-caption md:inline">{copy.preparingVoice}</span> : null}
          {voiceDegraded || speech.unavailable ? (
            <Link
              to="/settings/tutor"
              data-testid="sample-voice-degraded-link"
              className="hidden items-center gap-1.5 rounded-full border border-warn/40 bg-warn-soft px-2.5 py-0.5 text-caption font-medium text-warn-text hover:underline md:inline-flex"
            >
              <span>{silenceReason(speech.degradedReason)}</span>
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
        if (practicePause) continueLesson();
        else setPlaying((prev) => !prev);
      }}
      onSeekPosition={(nextIdx) => jumpToEventIndex(nextIdx)}
      onSpeedChange={setSpeed}
    />
  );
}

export default function SampleLesson() {
  const [search, setSearch] = useSearchParams();
  const requestedTrack = search.get("track");
  const selectedTrack = requestedTrack === "flagship" || requestedTrack === "probability" ? requestedTrack : undefined;
  const [overrideTutorId, setOverrideTutorId] = useState<string | undefined>(undefined);

  const sample = useQuery({
    queryKey: sampleTrackKey(selectedTrack),
    queryFn: () => fetchSample(selectedTrack),
    staleTime: Infinity,
  });
  const settings = useQuery({ queryKey: settingsKey, queryFn: fetchSettings, staleTime: 60_000 });
  const roster = useQuery({ queryKey: charactersKey, queryFn: fetchCharacters, staleTime: 60_000 });

  const switchableTutors = useMemo(() => {
    const all = roster.data ?? [];
    if (all.length === 0) return [];
    const byId = new Map(all.map((entry) => [entry.id, entry]));
    const picked: Character[] = [];
    for (const id of FEATURED_SAMPLE_TUTOR_IDS) {
      const found = byId.get(id);
      if (found) picked.push(found);
    }
    const savedId = settings.data?.default_character_id;
    if (savedId && !picked.some((entry) => entry.id === savedId)) {
      const saved = byId.get(savedId);
      if (saved) picked.unshift(saved);
    }
    return picked.length > 0 ? picked : all.slice(0, 6);
  }, [roster.data, settings.data?.default_character_id]);

  const defaultTutorId =
    overrideTutorId ??
    settings.data?.default_character_id ??
    switchableTutors[0]?.id;

  const teacher =
    roster.data?.find((entry) => entry.id === defaultTutorId) ??
    switchableTutors[0] ??
    roster.data?.[0] ??
    null;

  const matchesRecording = Boolean(teacher && teacher.id === sample.data?.narration?.character_id);
  const voices = useQuery({
    queryKey: voiceSettingsKey,
    queryFn: fetchVoiceSettings,
    enabled: matchesRecording,
    staleTime: 60_000,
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
  return (
    <SampleRecording
      key={sample.data.track ?? sample.data.title}
      sample={sample.data}
      teacher={teacher}
      switchableTutors={switchableTutors}
      onSelectTutor={setOverrideTutorId}
      selectedTrack={selectedTrack}
      onSelectTrack={(track) => {
        const next = new URLSearchParams(search);
        next.set("track", track);
        setSearch(next);
      }}
      preferCustom={preferCustom}
    />
  );
}
