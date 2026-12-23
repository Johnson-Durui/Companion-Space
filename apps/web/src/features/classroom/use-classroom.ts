import { useCallback, useEffect, useRef, useState } from "react";
import { computeTextSpeechEnvelope, parseSemanticCue } from "@companion-space/avatar-engine/choreographer";
import type {
  AudioLipSyncFrame,
  DecodedSpeechChunk,
  SemanticCueDirective,
  WordTiming,
} from "@companion-space/avatar-engine/types";
import { tutorVideoCoordinator } from "@companion-space/avatar-engine/video-coordinator";
import { SpeechOutput, parseCsa1Frame, type BrowserVoice, type SpeechFormat } from "../../audio";
import type { AnswerReading } from "../../app/answer-reading";
import { ApiError, bootstrapSession, classroomErrorMessage, errorCodeOf } from "../../app/api";
import t from "../../locales/zh-CN.json";
import { toast } from "../../ui";
import {
  sendMinigameTelemetry as sendMinigameTelemetryHttp,
  type MinigameCoachingNudge,
  type MinigameGradeResult,
  type MinigameSessionView,
  type MinigameTelemetryPayload,
} from "../minigames";
import { createSilentLipSyncFrame } from "../voice";
import type { SelectedTargetWirePayload } from "./board-target";
import { fetchLesson, fetchLessonEvents, openLessonSocket } from "./lesson-api";
import { reconnectDelayMs, SPEAKING_TURN_GRACE_MS, TAB_AWAY_PAUSE_MS } from "./lesson-phase";
import {
  advanceClassroom,
  initialClassroom,
  restoreClassroom,
  type ClassroomState,
  type Prefill,
  type SpokenEntry,
} from "./lesson-state";
import { captionDelay, Timeline, waitFor, type LessonEvent } from "./timeline";

type Format = SpeechFormat | "text" | "browser";
type AudioMeta = {
  format: Format;
  rate: number;
  browserVoice?: BrowserVoice;
  wordTimings?: WordTiming[];
};
type Room = Awaited<ReturnType<typeof fetchLesson>>;
type Command = (type: string, data?: Record<string, unknown>) => boolean;
export type ClassroomConflict = "other_tab" | "taken_over" | null;
export interface FocusNudgeNotice {
  level: string;
  message: string;
  seq: number;
}
export const PLAYABLE_WORLD_QUICK_ACTION = "minigame:playable_world" as const;

export interface FocusStateWireInput {
  state: string;
  away_ms: number;
  source: string;
}
export interface MinigameCoachingNotice {
  gameId: string;
  nudge: MinigameCoachingNudge;
  seq: number;
}
type Connection = {
  start: (audio: boolean) => Promise<void>;
  reconnect: (options?: { takeover?: boolean }) => Promise<void>;
  send: Command;
  sendFocusState: (payload: FocusStateWireInput) => boolean;
  sendMinigameTelemetry: (
    gameId: string,
    payload: MinigameTelemetryPayload,
  ) => Promise<MinigameCoachingNudge | null>;
  syncBoardFromMinigame: (session: MinigameSessionView) => void;
  triggerPlayableWorld: () => boolean;
  interrupt: (selectedTarget?: SelectedTargetWirePayload) => boolean;
  pause: (fromTabAway?: boolean) => void;
  upload: (frame: ArrayBuffer) => void;
  setVolume: (v: number) => void;
  setMuted: (m: boolean) => void;
  skipTextWait: () => void;
  setTextHold: (hold: boolean) => void;
};

const copy = t.classroom;

function readRememberedAudio(lessonId: string): boolean {
  try {
    const perLesson = window.localStorage.getItem(`cs:lesson:audio:${lessonId}`);
    if (perLesson === "0") return false;
    if (perLesson === "1") return true;
    const global = window.localStorage.getItem("cs:lesson:lastAudio");
    if (global === "0") return false;
  } catch {
    // Ignore storage access errors.
  }
  return true;
}

function writeRememberedAudio(lessonId: string, withAudio: boolean) {
  try {
    window.localStorage.setItem(`cs:lesson:audio:${lessonId}`, withAudio ? "1" : "0");
    window.localStorage.setItem("cs:lesson:lastAudio", withAudio ? "1" : "0");
  } catch {
    // Ignore storage access errors.
  }
}

function parseWordTimings(raw: unknown): WordTiming[] | undefined {
  if (!Array.isArray(raw) || raw.length === 0) return undefined;
  const out: WordTiming[] = [];
  for (const entry of raw) {
    if (!entry || typeof entry !== "object") continue;
    const item = entry as Record<string, unknown>;
    const offsetRaw = item.offsetMs ?? item.offset_ms;
    const durationRaw = item.durationMs ?? item.duration_ms;
    const offsetMs = typeof offsetRaw === "number" ? offsetRaw : Number(offsetRaw);
    const durationMs = typeof durationRaw === "number" ? durationRaw : Number(durationRaw);
    if (!Number.isFinite(offsetMs) || !Number.isFinite(durationMs)) continue;
    const text = typeof item.text === "string" ? item.text : "";
    out.push({ offsetMs: Math.max(0, offsetMs), durationMs: Math.max(0, durationMs), text });
  }
  return out.length > 0 ? out : undefined;
}

export function useClassroom(
  id: string,
  onSpeechLevel?: (level: number) => void,
  onSpeechChunk?: (chunk: DecodedSpeechChunk) => void,
  onJudgePreview?: (verdict: string, gen: number) => void,
  onCue?: (cue: SemanticCueDirective, gen: number) => void,
  onAudioTelemetry?: (frame: AudioLipSyncFrame) => void,
  onWordTimings?: (timings: WordTiming[], startAtMs?: number) => void,
  onMinigameResult?: (result: MinigameGradeResult, gen: number) => void,
) {
  const connection = useRef<Connection>(null);
  const onSpeechLevelRef = useRef(onSpeechLevel);
  onSpeechLevelRef.current = onSpeechLevel;
  const onSpeechChunkRef = useRef(onSpeechChunk);
  onSpeechChunkRef.current = onSpeechChunk;
  const onJudgePreviewRef = useRef(onJudgePreview);
  onJudgePreviewRef.current = onJudgePreview;
  const onCueRef = useRef(onCue);
  onCueRef.current = onCue;
  const onAudioTelemetryRef = useRef(onAudioTelemetry);
  onAudioTelemetryRef.current = onAudioTelemetry;
  const onWordTimingsRef = useRef(onWordTimings);
  onWordTimingsRef.current = onWordTimings;
  const onMinigameResultRef = useRef(onMinigameResult);
  onMinigameResultRef.current = onMinigameResult;

  const [room, setRoom] = useState<Room>();
  const [classroom, setClassroom] = useState(initialClassroom);
  const [connected, setConnected] = useState(false);
  const [started, setStarted] = useState(false);
  const [resuming, setResuming] = useState(false);
  const [audioSpeaking, setAudioSpeaking] = useState(false);
  const [speakingHold, setSpeakingHold] = useState(false);
  const [audioBuffering, setAudioBuffering] = useState(false);
  const [lastAudio, setLastAudio] = useState(() => readRememberedAudio(id));
  const [error, setError] = useState("");
  const [answerReading, setAnswerReading] = useState<AnswerReading | null>(null);
  const [errorSeq, setErrorSeq] = useState(0);
  const [fatalError, setFatalError] = useState(false);
  const [conflict, setConflict] = useState<ClassroomConflict>(null);
  const [vaultLocked, setVaultLocked] = useState(false);
  const [reconnectAttempt, setReconnectAttempt] = useState(0);
  const [fallback, setFallback] = useState("");
  const [prefill, setPrefill] = useState<Prefill>();
  const [previewVerdict, setPreviewVerdict] = useState<{ askSeq: number; verdict: string } | null>(null);
  const [transcript, setTranscript] = useState("");
  const [studentEntries, setStudentEntries] = useState<SpokenEntry[]>([]);
  const [echoProtected, setEchoProtected] = useState(false);
  const [recap, setRecap] = useState<Record<string, unknown>>();
  const [latency, setLatency] = useState<number>();
  const [audioTiming, setAudioTiming] = useState<{
    turnToText?: number; queueToAudio?: number; browserStart?: number; gap?: number;
  }>({});
  const [tabPaused, setTabPaused] = useState(false);
  const [textHold, setTextHoldState] = useState(false);
  const [ending, setEnding] = useState(false);
  const [hasFirstBeat, setHasFirstBeat] = useState(false);
  const [latestFocusNudge, setLatestFocusNudge] = useState<FocusNudgeNotice | null>(null);
  const [latestMinigameResult, setLatestMinigameResult] = useState<MinigameGradeResult | null>(null);
  const [minigameResults, setMinigameResults] = useState<Record<string, MinigameGradeResult>>({});
  const [latestMinigameCoaching, setLatestMinigameCoaching] = useState<MinigameCoachingNotice | null>(null);

  const askSeqRef = useRef<number | undefined>(undefined);
  askSeqRef.current = classroom.askSeq;
  const lastSeqRef = useRef<number>(0);
  const studentSubOrderRef = useRef<number>(0);
  const latestTeacherSeq = classroom.spokenLog.reduce((max, entry) => Math.max(max, entry.seq ?? 0), 0);
  if (latestTeacherSeq > lastSeqRef.current) {
    lastSeqRef.current = latestTeacherSeq;
    studentSubOrderRef.current = 0;
  }

  const appendStudentEntry = useCallback(
    (text: string, badge: "voice" | "text" | "quick", quickLabel?: string) => {
      const trimmed = text.trim();
      if (!trimmed) return;
      studentSubOrderRef.current += 1;
      const order = lastSeqRef.current * 1000 + studentSubOrderRef.current;
      setStudentEntries((prev) => [
        ...prev.slice(-199),
        {
          id: `s:${Date.now()}:${prev.length}`,
          role: "student",
          text: trimmed,
          badge,
          quickLabel,
          order,
        },
      ]);
    },
    [],
  );

  useEffect(() => {
    let socket: WebSocket | undefined;
    let timeline: Timeline | undefined;
    let current: Room | undefined;
    let closed = false;
    let timer = 0;
    let tabTimer = 0;
    let hiddenAt = 0;
    let offline = 0;
    let active = false;
    let audio = readRememberedAudio(id);
    let firstSound = 0;
    const segmentTimes = new Map<string, { turnToText?: number; queueToAudio?: number; firstFrame?: number }>();
    let previousEnd: { gen: number; seg: number; at: number } | undefined;
    let currentCaption: LessonEvent | undefined;
    let previewGen: number | undefined;
    let previewTail = Promise.resolve();
    let seq = 0;
    let textHoldFlag = false;
    let audioSpeakingNow = false;
    let speakingHoldTimer = 0;
    let speakingHoldNow = false;
    let beatActiveGen: number | null = null;
    let lastInterruptedGen = -1;
    let resolveTextWait: (() => void) | null = null;
    let pendingBoardFocus: { gen: number; explicit: boolean } | null = null;
    let pendingCueEmotion: ClassroomState["avatar"]["emotion"] | null = null;
    let cueSyntheticSeq = -1_000_000;
    const boardFocusedSegments = new Set<string>();
    const consumedPreviewCues = new Map<number, string[]>();
    const deferredBoardPreviews = new Map<number, LessonEvent[]>();
    const genSpeechStarted = new Set<number>();
    const events: LessonEvent[] = [];
    const cancelled = new Set<number>();
    const formats = new Map<string, AudioMeta>();
    const previewControllers = new Map<number, AbortController>();
    const previews = new Map<string, Promise<void>>();
    const previewVisuals = new Map<number, string[]>();
    const waiting = new Map<string, () => void>();
    const pendingTelemetry = new Map<
      string,
      Array<{ resolve: (nudge: MinigameCoachingNudge | null) => void; timer: number }>
    >();

    function clearPendingTelemetry() {
      for (const queue of pendingTelemetry.values()) {
        for (const entry of queue) {
          window.clearTimeout(entry.timer);
          entry.resolve(null);
        }
      }
      pendingTelemetry.clear();
    }

    function updateAudioSpeaking(speaking: boolean) {
      audioSpeakingNow = speaking;
      setAudioSpeaking(speaking);
    }

    function clearSpeakingHold() {
      if (speakingHoldTimer) {
        window.clearTimeout(speakingHoldTimer);
        speakingHoldTimer = 0;
      }
      if (speakingHoldNow) {
        speakingHoldNow = false;
        setSpeakingHold(false);
      }
    }

    function armSpeakingHold(gen: number) {
      if (closed || !active || cancelled.has(gen) || beatActiveGen !== gen) {
        clearSpeakingHold();
        return;
      }
      if (speakingHoldTimer) window.clearTimeout(speakingHoldTimer);
      speakingHoldNow = true;
      setSpeakingHold(true);
      speakingHoldTimer = window.setTimeout(() => {
        speakingHoldTimer = 0;
        speakingHoldNow = false;
        setSpeakingHold(false);
      }, SPEAKING_TURN_GRACE_MS);
    }

    function emitCue(cue: SemanticCueDirective, gen: number) {
      onCueRef.current?.(cue, gen);
      tutorVideoCoordinator.dispatchCue(cue, gen);
    }

    function flushDeferredBoardPreviews(gen: number) {
      genSpeechStarted.add(gen);
      const queued = deferredBoardPreviews.get(gen);
      if (!queued?.length) return;
      deferredBoardPreviews.delete(gen);
      for (const previewEvent of queued) {
        applyClassroomEvent(previewEvent);
      }
    }

    /**
     * Dispatch embodied cue side-effects imperatively (once, outside React state updaters)
     * and commit purely derived avatar metadata into ClassroomState.
     */
    function applyClassroomEvent(event: LessonEvent) {
      switch (event.type) {
        case "beat.start":
          beatActiveGen = event.gen;
          pendingBoardFocus = null;
          pendingCueEmotion = null;
          setClassroom((state) => advanceClassroom(state, event));
          return;
        case "beat.end":
          flushDeferredBoardPreviews(event.gen);
          if (beatActiveGen === event.gen) beatActiveGen = null;
          clearSpeakingHold();
          setClassroom((state) => advanceClassroom(state, event));
          return;
        case "ask":
          flushDeferredBoardPreviews(event.gen);
          clearSpeakingHold();
          setClassroom((state) => advanceClassroom(state, event));
          return;
        case "board":
          if (event.data.op === "clear") {
            pendingBoardFocus = null;
          } else {
            pendingBoardFocus = { gen: event.gen, explicit: false };
          }
          setClassroom((state) => advanceClassroom(state, event));
          return;
        case "mark":
        case "board_param":
          if (event.data.source !== "student") pendingBoardFocus = { gen: event.gen, explicit: true };
          setClassroom((state) => advanceClassroom(state, event));
          return;
        case "point":
        case "slide_step":
          pendingBoardFocus = { gen: event.gen, explicit: true };
          if (audioSpeakingNow || speakingHoldNow) {
            emitCue(
              {
                look: "board",
                pose: "board_guiding",
                oneShot: "board_point",
                preferredSpeakSlot: "speak_board",
                seq: event.seq,
              },
              event.gen,
            );
          }
          setClassroom((state) => advanceClassroom(state, event));
          return;
        case "cue": {
          const cue = parseSemanticCue(event.data, event.seq);
          if (cue.look === "board") {
            pendingBoardFocus = { gen: event.gen, explicit: true };
          } else if (cue.look === "student") {
            pendingBoardFocus = null;
          }
          if (cue.emotion) {
            pendingCueEmotion = cue.emotion;
          }
          const hasMotionCue = Boolean(
            cue.oneShot || cue.preferredSpeakSlot || cue.preferredLoopSlot,
          );
          emitCue(cue, event.gen);
          setClassroom((state) => {
            const next = advanceClassroom(state, event);
            const resolvedPose =
              cue.pose ??
              (cue.look === "student" && next.avatar.pose === "board_guiding"
                ? "lecturing"
                : next.avatar.pose);
            return {
              ...next,
              avatar: {
                ...next.avatar,
                emotion: cue.emotion ?? next.avatar.emotion,
                pose: resolvedPose,
                gestureSequence: hasMotionCue ? event.seq : next.avatar.gestureSequence,
                instantAction: null,
              },
            };
          });
          return;
        }
        case "say": {
          const seg = Number(event.data.seg);
          const segKey = `${event.gen}:${Number.isFinite(seg) ? seg : 0}`;
          let inlineCueEmotion: ClassroomState["avatar"]["emotion"] | null = null;
          if (event.data.cue && typeof event.data.cue === "object") {
            const rawInlineCue = event.data.cue as Record<string, unknown>;
            const cueSig = JSON.stringify(["cue", rawInlineCue]);
            const alreadyPreFired = consumedPreviewCues.get(event.gen);
            const preFiredIdx = alreadyPreFired?.indexOf(cueSig) ?? -1;
            const parsedInline = parseSemanticCue(
              rawInlineCue,
              event.seq > 0 ? event.seq : (cueSyntheticSeq += 1),
            );
            if (parsedInline.look === "board") {
              boardFocusedSegments.add(segKey);
            } else if (parsedInline.look === "student") {
              pendingBoardFocus = null;
            }
            if (parsedInline.emotion) {
              inlineCueEmotion = parsedInline.emotion;
            }
            if (preFiredIdx >= 0 && alreadyPreFired) {
              alreadyPreFired.splice(preFiredIdx, 1);
              if (parsedInline.preferredSpeakSlot) {
                emitCue(
                  {
                    preferredSpeakSlot: parsedInline.preferredSpeakSlot,
                    look: parsedInline.look,
                    emotion: parsedInline.emotion,
                  },
                  event.gen,
                );
              }
            } else {
              const pending = previewVisuals.get(event.gen) ?? [];
              pending.push(cueSig);
              previewVisuals.set(event.gen, pending);
              emitCue(parsedInline, event.gen);
            }
          }

          const pendingSnapshot =
            pendingBoardFocus !== null && pendingBoardFocus.gen === event.gen
              ? pendingBoardFocus
              : null;
          pendingBoardFocus = null;
          if (pendingSnapshot && (pendingSnapshot.explicit || (Number.isFinite(seg) && seg > 1))) {
            boardFocusedSegments.add(segKey);
          }

          const inheritedEmotion = inlineCueEmotion ?? pendingCueEmotion;
          pendingCueEmotion = null;
          const explicitBoardSegment = boardFocusedSegments.has(segKey);
          const rawEmotion = typeof event.data.emotion === "string" ? event.data.emotion : "";

          setClassroom((state) => {
            const next = advanceClassroom(state, event);
            const isOpeningFirstSeg = state.stage === "opening" && next.avatar.seg <= 1;
            const keepFromPending =
              pendingSnapshot !== null && (!isOpeningFirstSeg || pendingSnapshot.explicit);
            const boardFocused = explicitBoardSegment || keepFromPending;
            const resolvedEmotion =
              (!rawEmotion || rawEmotion === "neutral") && inheritedEmotion
                ? inheritedEmotion
                : next.avatar.emotion;

            if (boardFocused) {
              return {
                ...next,
                avatar: {
                  ...next.avatar,
                  pose: "board_guiding",
                  emotion: resolvedEmotion,
                  gaze: { active: true, x: 0.72, y: 0.05 },
                },
              };
            }
            if (resolvedEmotion !== next.avatar.emotion) {
              return {
                ...next,
                avatar: {
                  ...next.avatar,
                  emotion: resolvedEmotion,
                },
              };
            }
            return next;
          });
          return;
        }
        default:
          setClassroom((state) => advanceClassroom(state, event));
      }
    }

    const output = new SpeechOutput({
      onLevel: (level) => onSpeechLevelRef.current?.(level),
      onAudioTelemetry: (frame) => {
        const activeGen = beatActiveGen ?? previewGen;
        if (activeGen !== undefined && activeGen <= lastInterruptedGen) {
          return;
        }
        const enriched: AudioLipSyncFrame = {
          ...frame,
          playing: frame.playing ?? (audioSpeakingNow && frame.voiced),
          gen: frame.gen ?? activeGen ?? undefined,
        };
        onAudioTelemetryRef.current?.(enriched);
      },
      onWordTimings: (timings, startAtMs) => onWordTimingsRef.current?.(timings, startAtMs),
      onSpeechChunk: (chunk) => onSpeechChunkRef.current?.(chunk),
      onSegmentStart: (gen, seg) => {
        const now = performance.now();
        const key = `${gen}:${seg}`;
        const sample = segmentTimes.get(key);
        const metrics = {
          turnToText: sample?.turnToText, queueToAudio: sample?.queueToAudio,
          browserStart: sample?.firstFrame === undefined ? undefined : Math.round(now - sample.firstFrame),
          gap: previousEnd?.gen === gen && previousEnd.seg + 1 === seg ? Math.round(now - previousEnd.at) : undefined,
        };
        segmentTimes.delete(key);
        setAudioTiming(metrics);
        window.dispatchEvent(new CustomEvent("companion:lesson-audio-timing", { detail: metrics }));
        clearSpeakingHold();
        setAudioBuffering(false);
        updateAudioSpeaking(true);
        flushDeferredBoardPreviews(gen);
        if (firstSound) {
          setLatency(Math.round(performance.now() - firstSound));
          firstSound = 0;
        }
        if (currentCaption?.gen === gen && currentCaption.data.seg === seg) {
          applyClassroomEvent(currentCaption);
        }
      },
      onSegmentEnd: (gen, seg) => {
        previousEnd = { gen, seg, at: performance.now() };
        updateAudioSpeaking(false);
        onSpeechLevelRef.current?.(0);
        onAudioTelemetryRef.current?.(createSilentLipSyncFrame(gen));
        armSpeakingHold(gen);
      },
    });

    const send: Command = (type, data = {}) => {
      if (socket?.readyState !== WebSocket.OPEN) return false;
      socket.send(JSON.stringify({ type, data }));
      return true;
    };

    function waitForTextDwell(ms: number, signal: AbortSignal, spokenText = ""): Promise<void> {
      if (signal.aborted) return Promise.resolve();
      return new Promise<void>((resolve) => {
        let elapsed = 0;
        let lastTick = performance.now();
        let finished = false;
        const totalMs = Math.max(1, ms);
        const done = () => {
          if (finished) return;
          finished = true;
          window.clearInterval(interval);
          signal.removeEventListener("abort", done);
          if (resolveTextWait === done) resolveTextWait = null;
          onSpeechLevelRef.current?.(0);
          resolve();
        };
        resolveTextWait = done;
        const interval = window.setInterval(() => {
          const now = performance.now();
          if (!textHoldFlag) {
            elapsed += now - lastTick;
            if (spokenText) {
              onSpeechLevelRef.current?.(
                computeTextSpeechEnvelope(spokenText, Math.min(1, elapsed / totalMs)),
              );
            }
          } else {
            onSpeechLevelRef.current?.(0);
          }
          lastTick = now;
          if (elapsed >= ms) done();
        }, 60);
        signal.addEventListener("abort", done, { once: true });
      });
    }

    function stop(gen?: number) {
      previousEnd = undefined;
      for (const key of segmentTimes.keys()) {
        if (gen === undefined || key.startsWith(`${gen}:`)) segmentTimes.delete(key);
      }
      if (gen !== undefined) {
        cancelled.add(gen);
        timeline?.cancel(gen);
        previewControllers.get(gen)?.abort();
        previewControllers.delete(gen);
        deferredBoardPreviews.delete(gen);
        genSpeechStarted.delete(gen);
        if (beatActiveGen === gen) beatActiveGen = null;
        if (previewVisuals.delete(gen)) setClassroom(restoreClassroom(events, seq));
        if (previewGen === gen) previewGen = undefined;
      } else {
        for (const controller of previewControllers.values()) controller.abort();
        previewControllers.clear();
        deferredBoardPreviews.clear();
        genSpeechStarted.clear();
        beatActiveGen = null;
        previewGen = undefined;
        previewVisuals.clear();
      }
      clearSpeakingHold();
      resolveTextWait?.();
      output.stop(gen);
      updateAudioSpeaking(false);
      setAudioBuffering(false);
      onSpeechLevelRef.current?.(0);
      onAudioTelemetryRef.current?.(createSilentLipSyncFrame(gen ?? Math.max(0, lastInterruptedGen)));
    }

    function playbackGen() {
      return timeline?.playingGen ?? previewGen ?? beatActiveGen ?? undefined;
    }

    function interrupt(selectedTarget?: SelectedTargetWirePayload) {
      const gen = playbackGen();
      if (gen === undefined || !timeline) {
        // Double-interruption idempotency: still halt any lingering audio/preview cleanly
        stop();
        return false;
      }
      const alreadyCancelled = cancelled.has(gen) || gen <= lastInterruptedGen;
      lastInterruptedGen = Math.max(lastInterruptedGen, gen);
      const heard_seq = timeline.heardSeq;
      stop(gen);
      if (alreadyCancelled) return false;
      const payload: Record<string, unknown> = { gen, heard_seq };
      if (selectedTarget) {
        payload.selected_target = selectedTarget;
      }
      return send("student.interrupt", payload);
    }

    function pause(fromTabAway = false) {
      window.clearTimeout(tabTimer);
      tabTimer = 0;
      active = false;
      timeline?.dispose();
      stop();
      setStarted(false);
      setResuming(false);
      if (fromTabAway) setTabPaused(true);
      if (send("lesson.control", { action: "pause" })) {
        setClassroom((state) => ({ ...state, paused: true }));
      }
    }

    async function history() {
      const lesson = await fetchLesson(id);
      const latest = await fetchLessonEvents(id, seq);
      if (closed) return;
      current = lesson;
      for (const event of latest) {
        if (event.seq > seq) {
          events.push(event);
          seq = event.seq;
        }
      }
      setRoom(lesson);
      if (lesson.seq > 0) setHasFirstBeat(true);
      if (lesson.recap) {
        setEnding(false);
        setRecap(lesson.recap);
      }
      const after = lesson.status === "done" ? lesson.seq : lesson.playback_after_seq ?? lesson.seq;
      timeline?.dispose();
      formats.clear();
      previews.clear();
      previewVisuals.clear();
      previewControllers.clear();
      deferredBoardPreviews.clear();
      genSpeechStarted.clear();
      boardFocusedSegments.clear();
      consumedPreviewCues.clear();
      pendingBoardFocus = null;
      pendingCueEmotion = null;
      beatActiveGen = null;
      clearSpeakingHold();
      previewGen = undefined;
      previewTail = Promise.resolve();
      cancelled.clear();
      lastInterruptedGen = -1;
      output.stop();
      output.resetGeneration(lesson.gen);
      const lessonWithDeck = lesson as Room & {
        deck_id?: string | null;
        slide_no?: number | null;
      };
      const restored = restoreClassroom(events, after, true);
      setClassroom({
        ...restored,
        paused: lesson.status === "paused",
        segIdx: lesson.progress?.seg_idx ?? restored.segIdx,
        kpCursor: lesson.progress?.kp_cursor ?? restored.kpCursor,
        lastStyle: restored.lastStyle ?? lesson.style_id ?? undefined,
        deckId:
          lessonWithDeck.deck_id !== undefined
            ? (lessonWithDeck.deck_id ?? undefined)
            : restored.deckId,
        slideNo:
          typeof lessonWithDeck.slide_no === "number" && lessonWithDeck.slide_no >= 1
            ? lessonWithDeck.slide_no
            : restored.slideNo,
      });
      timeline = new Timeline(after, execute, () => {
        setError(copy.actionError);
        setErrorSeq((count) => count + 1);
      });
    }

    function formatOf(key: string, signal: AbortSignal) {
      if (formats.has(key) || signal.aborted) return Promise.resolve(formats.get(key));
      return new Promise<AudioMeta | undefined>((resolve) => {
        const limit = window.setTimeout(done, 20_000);
        function done() {
          window.clearTimeout(limit);
          signal.removeEventListener("abort", done);
          waiting.delete(key);
          resolve(formats.get(key));
        }
        waiting.set(key, done);
        signal.addEventListener("abort", done, { once: true });
      });
    }

    async function playSay(event: LessonEvent, signal: AbortSignal) {
      beatActiveGen = event.gen;
      setAudioBuffering(true);
      let usedTextDwell = false;
      try {
        const text = String(event.data.text ?? "");
        const seg = Number(event.data.seg);
        const meta = audio ? await formatOf(`${event.gen}:${seg}`, signal) : undefined;
        if (signal.aborted) return;
        if (meta && meta.format !== "text") {
          currentCaption = event;
          const browserVoice = meta.format === "browser" ? meta.browserVoice ?? { lang: "zh-CN" } : undefined;
          try {
            // Note: setAudioSpeaking(true) fires ONLY inside output.onSegmentStart once audio is audible!
            if (browserVoice) {
              await output.useBrowser(event.gen, seg, text, browserVoice, signal);
            } else {
              await output.play(event.gen, seg, { wordTimings: meta.wordTimings }, signal);
            }
            return;
          } catch {
            if (signal.aborted) return;
            setFallback(copy.textFallback);
          }
        } else if (audio) {
          setFallback(copy.textFallback);
        }
        // Text mode (or audio fallback): immediately display sentence and mark speaking during dwell.
        usedTextDwell = true;
        clearSpeakingHold();
        setAudioBuffering(false);
        updateAudioSpeaking(true);
        flushDeferredBoardPreviews(event.gen);
        applyClassroomEvent(event);
        await waitForTextDwell(captionDelay(text, current?.teacher?.voice.rate), signal, text);
      } finally {
        currentCaption = undefined;
        setAudioBuffering(false);
        updateAudioSpeaking(false);
        if (signal.aborted) {
          clearSpeakingHold();
        } else if (usedTextDwell) {
          armSpeakingHold(event.gen);
        }
        onSpeechLevelRef.current?.(0);
      }
    }

    async function execute(event: LessonEvent, signal: AbortSignal) {
      if (event.type === "say") {
        const preview = previews.get(`${event.gen}:${Number(event.data.seg)}`);
        if (preview) {
          await preview;
          if (!signal.aborted) applyClassroomEvent(event);
          return;
        }
        return playSay(event, signal);
      }
      if (event.type === "pause") {
        onSpeechLevelRef.current?.(0);
        if (!audio) {
          const pauseMs = Math.min(600, Math.max(0, Number(event.data.ms) || 0));
          if (pauseMs > 0) await waitFor(pauseMs, signal);
        }
        return;
      }
      if (event.type === "beat.start") {
        setHasFirstBeat(true);
        beatActiveGen = event.gen;
        output.setGeneration(event.gen);
        for (const key of formats.keys()) if (!key.startsWith(`${event.gen}:`)) formats.delete(key);
        setPrefill(undefined);
        setAnswerReading(null);
      }
      if (event.type === "ask") {
        setPreviewVerdict(null);
        setAnswerReading(null);
      }
      if (
        event.type === "board" ||
        event.type === "mark" ||
        event.type === "board_param" ||
        event.type === "point" ||
        event.type === "slide_step" ||
        event.type === "cue"
      ) {
        const pending = previewVisuals.get(event.gen);
        const index = pending?.indexOf(JSON.stringify([event.type, event.data])) ?? -1;
        if (pending && index >= 0) {
          pending.splice(index, 1);
          if (!pending.length) previewVisuals.delete(event.gen);
          return;
        }
      }
      applyClassroomEvent(event);
      if (event.type === "beat.end" && !signal.aborted) send("playback.done", { gen: event.gen });
      if (event.type === "state" && event.data.paused === true) {
        active = false;
        clearSpeakingHold();
        setStarted(false);
      }
    }

    function receive(packet: MessageEvent) {
      if (closed) return;
      if (packet.data instanceof ArrayBuffer) {
        try {
          const frame = parseCsa1Frame(packet.data);
          if (cancelled.has(frame.gen) || frame.gen <= lastInterruptedGen) return;
          const meta = formats.get(`${frame.gen}:${frame.seg}`);
          if (meta?.format === "mp3" || meta?.format === "pcm_s16le") {
              const sample = segmentTimes.get(`${frame.gen}:${frame.seg}`);
              if (sample && sample.firstFrame === undefined) sample.firstFrame = performance.now();
            output.pushFrame(packet.data, {
              format: meta.format,
              sampleRate: meta.rate,
              wordTimings: meta.wordTimings,
            });
          }
        } catch {
          setFallback(copy.textFallback);
        }
        return;
      }
      const event: LessonEvent = JSON.parse(packet.data);
      if (event.lesson_id !== id) return;
      if (
        event.gen <= lastInterruptedGen &&
        (event.type === "say.preview" ||
          event.type === "board.preview" ||
          event.type === "cue.preview" ||
          event.type === "audio" ||
          event.type === "judge.preview")
      ) {
        return;
      }
      switch (event.type) {
        case "minigame.result": {
          const raw = event.data as unknown as Partial<MinigameGradeResult>;
          if (raw && typeof raw.game_id === "string" && typeof raw.verdict === "string") {
            const result = raw as MinigameGradeResult;
            setLatestMinigameResult(result);
            setMinigameResults((prev) => ({ ...prev, [result.game_id]: result }));
            onMinigameResultRef.current?.(result, event.gen);
          }
          return;
        }
        case "minigame.telemetry": {
          const gameId = typeof event.data.game_id === "string" ? event.data.game_id : "";
          const rawNudge = event.data.coaching_nudge;
          const nudge =
            rawNudge &&
            typeof rawNudge === "object" &&
            !Array.isArray(rawNudge) &&
            typeof (rawNudge as Record<string, unknown>).rule_id === "string"
              ? (rawNudge as MinigameCoachingNudge)
              : null;
          if (gameId) {
            if (nudge) {
              setLatestMinigameCoaching({ gameId, nudge, seq: event.seq || Date.now() });
            }
            const queue = pendingTelemetry.get(gameId);
            const entry = queue?.shift();
            if (entry) {
              window.clearTimeout(entry.timer);
              if (queue && queue.length === 0) pendingTelemetry.delete(gameId);
              entry.resolve(nudge);
            }
          }
          return;
        }
        case "judge.preview": {
          if (cancelled.has(event.gen)) return;
          const verdict = typeof event.data.verdict === "string" ? event.data.verdict : "";
          if (verdict) {
            if (!event.data.game_id && askSeqRef.current !== undefined) {
              setPreviewVerdict({ askSeq: askSeqRef.current, verdict });
            }
            onJudgePreviewRef.current?.(verdict, event.gen);
          }
          return;
        }
        case "board.preview": {
          if (!audio || cancelled.has(event.gen)) return;
          const type = String(event.data.type);
          if (
            type !== "board" &&
            type !== "mark" &&
            type !== "board_param" &&
            type !== "point" &&
            type !== "slide_step" &&
            type !== "cue"
          ) {
            return;
          }
          const data = event.data.event as Record<string, unknown>;
          const signature = JSON.stringify([type, data]);
          const pending = previewVisuals.get(event.gen) ?? [];
          pending.push(signature);
          previewVisuals.set(event.gen, pending);
          const previewEvent: LessonEvent = { ...event, type, data };
          if (genSpeechStarted.has(event.gen) || type === "cue") {
            applyClassroomEvent(previewEvent);
          } else {
            const deferred = deferredBoardPreviews.get(event.gen) ?? [];
            deferred.push(previewEvent);
            deferredBoardPreviews.set(event.gen, deferred);
          }
          return;
        }
        case "cue.preview": {
          if (!audio || cancelled.has(event.gen)) return;
          // Only pre-fire while silent/buffering before audible speech starts;
          // mid-turn cues ride on say.preview.cue so they fire on the exact target segment start!
          if (!audioSpeakingNow && !speakingHoldNow) {
            const cueSig = JSON.stringify(["cue", event.data]);
            const pending = previewVisuals.get(event.gen) ?? [];
            pending.push(cueSig);
            previewVisuals.set(event.gen, pending);
            const fired = consumedPreviewCues.get(event.gen) ?? [];
            fired.push(cueSig);
            consumedPreviewCues.set(event.gen, fired);
            applyClassroomEvent({
              ...event,
              type: "cue",
              seq: event.seq > 0 ? event.seq : (cueSyntheticSeq += 1),
            });
          }
          return;
        }
        case "say.preview": {
          if (!audio || cancelled.has(event.gen)) return;
          beatActiveGen = event.gen;
          const previewSeg = Number(event.data.seg);
          const firstSeg = Number.isFinite(previewSeg) ? Math.min(1, Math.max(0, previewSeg)) : 1;
          if (previewGen !== event.gen) {
            if (previewGen !== undefined) previewControllers.get(previewGen)?.abort();
            previewGen = event.gen;
            output.setGeneration(event.gen, firstSeg);
          }
          const controller = previewControllers.get(event.gen) ?? new AbortController();
          previewControllers.set(event.gen, controller);
          const key = `${event.gen}:${Number(event.data.seg)}`;
          const turnToText = event.data.turn_to_text_ms;
          if (typeof turnToText === "number") segmentTimes.set(key, { turnToText });
          const playback = previewTail.catch(() => undefined).then(() => playSay(event, controller.signal));
          previewTail = playback;
          previews.set(key, playback);
          return;
        }
        case "audio": {
          if (cancelled.has(event.gen)) return;
          const seg = Number(event.data.seg);
          const format = event.data.format as Format;
          const key = `${event.gen}:${seg}`;
          const prev = formats.get(key);
          if (typeof event.data.queue_to_audio_ms === "number") {
            segmentTimes.set(key, { ...segmentTimes.get(key), queueToAudio: event.data.queue_to_audio_ms });
          }
          if (event.data.last && (format === "text" || format === "browser")) segmentTimes.delete(key);
          const parsedTimings = parseWordTimings(event.data.word_timings);
          const wordTimings = parsedTimings ?? prev?.wordTimings;
          formats.set(key, {
            format,
            rate: Number(event.data.sample_rate),
            browserVoice: event.data.browser_voice as BrowserVoice | undefined,
            wordTimings,
          });
          if (parsedTimings?.length) {
            output.setSegmentWordTimings(event.gen, seg, parsedTimings);
          }
          waiting.get(key)?.();
          if (event.data.last) {
            if (format === "mp3" || format === "pcm_s16le") output.finishSegment(event.gen, seg);
            else output.skipSegment(event.gen, seg);
          }
          return;
        }
        case "voice.fallback":
          if (!cancelled.has(event.gen)) {
            const engine = event.data.engine;
            setFallback(
              engine === "browser"
                ? copy.browserFallback
                : engine === "text"
                  ? copy.textFallback
                  : copy.engineFallback,
            );
          }
          return;
        case "voice.transcript": {
          const spoken = String(event.data.text ?? "");
          setTranscript(spoken);
          if (spoken.trim()) {
            studentSubOrderRef.current += 1;
            const order = Math.max(lastSeqRef.current, seq) * 1000 + studentSubOrderRef.current;
            setStudentEntries((prev) => [
              ...prev.slice(-199),
              {
                id: `v:${Date.now()}:${prev.length}`,
                role: "student",
                text: spoken,
                badge: "voice",
                order,
              },
            ]);
          }
          return;
        }
        case "voice.discarded":
          setTranscript(copy.noSpeech);
          if (event.data.protect) setEchoProtected(true);
          return;
        case "prefill":
          setPrefill(event.data as Prefill);
          return;
        case "cue": {
          if (typeof event.data.focus_level === "string") {
            const level = event.data.focus_level;
            const message = typeof event.data.message === "string" ? event.data.message : "";
            setLatestFocusNudge({ level, message, seq: event.seq || Date.now() });
          }
          break;
        }
        case "focus.nudge": {
          const level = typeof event.data.level === "string" ? event.data.level : "L2";
          const message = typeof event.data.message === "string" ? event.data.message : "";
          setLatestFocusNudge({ level, message, seq: event.seq || Date.now() });
          return;
        }
        case "recap":
          setEnding(false);
          setRecap(event.data);
          return;
        case "error":
          setResuming(false);
          setEnding(false);
          setAnswerReading(
            errorCodeOf(event.data) === "invalid_answer" ? (event.data as AnswerReading) : null,
          );
          setError(classroomErrorMessage(event.data, copy.actionError));
          setErrorSeq((count) => count + 1);
          return;
        case "state":
          if (active) setResuming(false);
          break;
        case "beat.cancelled":
          stop(event.gen);
          break;
      }
      if (event.seq > seq) {
        events.push(event);
        seq = event.seq;
        if (event.type === "board_param" && event.data.source === "student") {
          setClassroom((state) => advanceClassroom(state, event));
          toast.success(copy.boardPlotParamSaved);
        }
      }
      if (active) timeline?.append(event);
    }

    async function connect(options?: { takeover?: boolean }) {
      try {
        await history();
        if (closed || !current || current.status === "done" || current.status === "abandoned") return;
        const next = await openLessonSocket(id, options);
        if (closed) {
          next.addEventListener("open", () => next.close(), { once: true });
          return;
        }
        socket = next;
        next.onmessage = receive;
        next.onopen = () => {
          setConnected(true);
          setFatalError(false);
          setConflict(null);
          setVaultLocked(false);
          setError("");
          offline = 0;
          setReconnectAttempt(0);
          if (active && !document.hidden) {
            setResuming(true);
            send("lesson.control", { action: "resume", audio });
          }
        };
        next.onclose = (event) => {
          if (closed) return;
          setConnected(false);
          setEnding(false);
          clearPendingTelemetry();
          timeline?.dispose();
          stop();
          if (event.code === 4409) {
            const taken = event.reason === "taken_over";
            setFatalError(true);
            setConflict(taken ? "taken_over" : "other_tab");
            setError(taken ? copy.takenOver : copy.otherTab);
            return;
          }
          // Unbounded exponential backoff capped at 15 seconds (§5.6.12)
          offline += 1;
          setReconnectAttempt(offline);
          timer = window.setTimeout(() => void connect(), reconnectDelayMs(offline));
        };
      } catch (cause) {
        if (closed) return;
        if (cause instanceof ApiError && cause.status === 401) {
          try {
            const session = await bootstrapSession();
            if (closed) return;
            if (session.state === "ready") {
              await connect(options);
              return;
            }
            setVaultLocked(true);
            setFatalError(true);
            setError(copy.serviceRestartLocked);
            return;
          } catch {
            // Fall through to backoff retry if backend is still restarting
          }
        }
        if (cause instanceof ApiError && cause.status === 404) {
          setFatalError(true);
          setError(classroomErrorMessage(cause, copy.connectionError));
          return;
        }
        offline += 1;
        setReconnectAttempt(offline);
        setError(classroomErrorMessage(cause, copy.connectionError));
        timer = window.setTimeout(() => void connect(), reconnectDelayMs(offline));
      }
    }

    connection.current = {
      send(type, data) {
        setError("");
        setAnswerReading(null);
        if (
          type !== "student.activity" &&
          type !== "focus.state" &&
          type !== "student.plot_parameter" &&
          type !== "student.minigame_telemetry"
        ) {
          firstSound = performance.now();
        }
        const sent = send(type, data);
        if (sent && type === "lesson.control" && data?.action === "end") {
          // Silence local playback without cancelling the server's in-flight answer.
          setEnding(true);
          stop(playbackGen());
        }
        return sent;
      },
      // G-I5 & G-I6: Strictly allowlisted 3-key focus.state emitter; never triggers student.activity.
      sendFocusState(payload) {
        const awayMs = Math.min(86_400_000, Math.max(0, Math.round(Number(payload.away_ms) || 0)));
        return send("focus.state", {
          state: payload.state,
          away_ms: awayMs,
          source: payload.source,
        });
      },
      async sendMinigameTelemetry(gameId, payload) {
        if (socket?.readyState === WebSocket.OPEN) {
          const sent = send("student.minigame_telemetry", {
            game_id: gameId,
            beat_index: payload.beat_index,
            step: payload.step,
            status: payload.status,
            progress: payload.progress,
            action_tags: payload.action_tags,
            last_cause: payload.last_cause,
            cause_rule_id: payload.cause_rule_id,
            violated_rules: payload.violated_rules,
            followed_rules: payload.followed_rules,
            observe_text: payload.observe_text,
          });
          if (sent) {
            return await new Promise<MinigameCoachingNudge | null>((resolve) => {
              const queue = pendingTelemetry.get(gameId) ?? [];
              const entry = {
                resolve,
                timer: window.setTimeout(() => {
                  const list = pendingTelemetry.get(gameId);
                  if (list) {
                    const idx = list.indexOf(entry);
                    if (idx >= 0) list.splice(idx, 1);
                    if (list.length === 0) pendingTelemetry.delete(gameId);
                  }
                  resolve(null);
                }, 2500),
              };
              queue.push(entry);
              pendingTelemetry.set(gameId, queue);
            });
          }
        }
        try {
          const res = await sendMinigameTelemetryHttp(gameId, payload);
          const nudge = res.coaching_nudge ?? null;
          if (nudge) {
            setLatestMinigameCoaching({ gameId, nudge, seq: Date.now() });
          }
          return nudge;
        } catch {
          return null;
        }
      },
      syncBoardFromMinigame(session) {
        const blockId = `mg_${session.id.slice(-8)}`;
        const eventData: Record<string, unknown> = {
          op: "add",
          id: blockId,
          type: "minigame",
          source: "student",
          title: session.public_spec.title || session.kp_name,
          content: JSON.stringify(session.public_spec),
        };
        const targetSeq =
          typeof session.board_event_seq === "number" && session.board_event_seq > 0
            ? session.board_event_seq
            : null;
        // The live stream may have delivered this game and even cleared its page already.
        if (targetSeq !== null && targetSeq <= seq) return;
        if (targetSeq !== null && targetSeq === seq + 1) {
          const boardEvent: LessonEvent = {
            lesson_id: id,
            seq: targetSeq,
            gen: current?.gen ?? 0,
            t_ms: Date.now(),
            type: "board",
            data: eventData,
          };
          events.push(boardEvent);
          seq = targetSeq;
          if (active && timeline) timeline.append(boardEvent);
          else applyClassroomEvent(boardEvent);
          return;
        }
        if (targetSeq !== null && targetSeq > seq + 1) {
          void fetchLessonEvents(id, seq)
            .then((latest) => {
              if (closed) return;
              for (const ev of latest) {
                if (ev.seq > seq) {
                  events.push(ev);
                  seq = ev.seq;
                  if (active && timeline) timeline.append(ev);
                  else applyClassroomEvent(ev);
                }
              }
            })
            .catch(() => {
              if (!closed) {
                applyClassroomEvent({
                  lesson_id: id,
                  seq,
                  gen: current?.gen ?? 0,
                  t_ms: Date.now(),
                  type: "board",
                  data: eventData,
                });
              }
            });
          return;
        }
        applyClassroomEvent({
          lesson_id: id,
          seq,
          gen: current?.gen ?? 0,
          t_ms: Date.now(),
          type: "board",
          data: eventData,
        });
      },
      triggerPlayableWorld() {
        return send("student.quick", { kind: PLAYABLE_WORLD_QUICK_ACTION });
      },
      async start(withAudio) {
        setError("");
        setFallback("");
        setTabPaused(false);
        audio = withAudio;
        setLastAudio(withAudio);
        writeRememberedAudio(id, withAudio);
        if (withAudio) {
          try {
            await output.prepare();
          } catch {
            audio = false;
            setFallback(copy.textFallback);
          }
        }
        try {
          await history();
          if (closed) return;
          active = send("lesson.control", { action: "resume", audio });
          if (active) {
            setResuming(true);
            setStarted(true);
            setClassroom((state) => ({ ...state, paused: false }));
          }
        } catch {
          setError(copy.connectionError);
        }
      },
      async reconnect(options?: { takeover?: boolean }) {
        window.clearTimeout(timer);
        offline = 0;
        setReconnectAttempt(0);
        setFatalError(false);
        setConflict(null);
        setVaultLocked(false);
        setError("");
        if (!options?.takeover && socket?.readyState === WebSocket.OPEN) {
          await connection.current?.start(audio);
          return;
        }
        if (socket && socket.readyState !== WebSocket.CLOSED) {
          socket.onclose = null;
          socket.close();
          socket = undefined;
        }
        await connect(options);
      },
      interrupt,
      pause,
      upload: (frame) => {
        if (socket?.readyState === WebSocket.OPEN && socket.bufferedAmount < 128_000) socket.send(frame);
      },
      setVolume: (v) => output.setVolume(v),
      setMuted: (m) => output.setMuted(m),
      skipTextWait: () => resolveTextWait?.(),
      setTextHold: (hold) => {
        textHoldFlag = hold;
        setTextHoldState(hold);
      },
    };

    // D4 / §4.5: 30-second tab-switch rule
    const onVisibility = () => {
      if (document.hidden) {
        if (!active) return;
        hiddenAt = Date.now();
        clearSpeakingHold();
        output.stop();
        updateAudioSpeaking(false);
        onSpeechLevelRef.current?.(0);
        window.clearTimeout(tabTimer);
        tabTimer = window.setTimeout(() => {
          if (document.hidden && active) {
            pause(true);
          }
        }, TAB_AWAY_PAUSE_MS);
      } else {
        window.clearTimeout(tabTimer);
        tabTimer = 0;
        if (hiddenAt && active && Date.now() - hiddenAt < TAB_AWAY_PAUSE_MS) {
          hiddenAt = 0;
          if (socket?.readyState === WebSocket.OPEN) {
            send("lesson.control", { action: "resume", audio });
          }
        }
        hiddenAt = 0;
      }
    };
    document.addEventListener("visibilitychange", onVisibility);
    void connect();
    return () => {
      closed = true;
      connection.current = null;
      clearPendingTelemetry();
      window.clearTimeout(timer);
      window.clearTimeout(tabTimer);
      window.clearTimeout(speakingHoldTimer);
      document.removeEventListener("visibilitychange", onVisibility);
      const currentSocket = socket;
      if (currentSocket?.readyState === WebSocket.CONNECTING) {
        currentSocket.onopen = () => currentSocket.close();
      } else currentSocket?.close();
      timeline?.dispose();
      void output.close();
    };
  }, [id]);

  return {
    room,
    classroom,
    connected,
    started,
    resuming,
    speaking: audioSpeaking,
    audioSpeaking,
    speakingHold,
    audioBuffering,
    lastAudio,
    error,
    answerReading,
    errorSeq,
    fatalError,
    conflict,
    vaultLocked,
    reconnectAttempt,
    fallback,
    prefill,
    previewVerdict,
    transcript,
    studentEntries,
    appendStudentEntry,
    echoProtected,
    recap,
    latency,
    audioTiming,
    tabPaused,
    textHold,
    ending,
    hasFirstBeat,
    latestFocusNudge,
    clearFocusNudge: () => setLatestFocusNudge(null),
    latestMinigameResult,
    minigameResults,
    latestMinigameCoaching,
    clearMinigameCoaching: () => setLatestMinigameCoaching(null),
    start: (audio: boolean) => connection.current?.start(audio),
    reconnect: (options?: { takeover?: boolean }) => connection.current?.reconnect(options),
    send: (type: string, data?: Record<string, unknown>) => connection.current?.send(type, data) ?? false,
    sendFocusState: (payload: FocusStateWireInput) => connection.current?.sendFocusState(payload) ?? false,
    sendMinigameTelemetry: async (
      gameId: string,
      payload: MinigameTelemetryPayload,
    ): Promise<MinigameCoachingNudge | null> => {
      if (connection.current) {
        return connection.current.sendMinigameTelemetry(gameId, payload);
      }
      try {
        const res = await sendMinigameTelemetryHttp(gameId, payload);
        return res.coaching_nudge ?? null;
      } catch {
        return null;
      }
    },
    syncBoardFromMinigame: (session: MinigameSessionView) =>
      connection.current?.syncBoardFromMinigame(session),
    triggerPlayableWorld: () => connection.current?.triggerPlayableWorld() ?? false,
    pause: () => connection.current?.pause(false),
    interrupt: (selectedTarget?: SelectedTargetWirePayload) =>
      connection.current?.interrupt(selectedTarget) ?? false,
    upload: (frame: ArrayBuffer) => connection.current?.upload(frame),
    setVolume: (v: number) => connection.current?.setVolume(v),
    setMuted: (m: boolean) => connection.current?.setMuted(m),
    skipTextWait: () => connection.current?.skipTextWait(),
    setTextHold: (hold: boolean) => connection.current?.setTextHold(hold),
  };
}
