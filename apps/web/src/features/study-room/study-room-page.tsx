import { useCallback, useEffect, useMemo, useState } from "react";
import clsx from "clsx";
import {
  ApiError,
  errorCodeOf,
  fetchCharacters,
  fetchSettings,
  publicMessage,
  type Character,
} from "../../app/api";
import { Button } from "../../ui/button";
import {
  Check,
  Pause,
  Play,
  Plus,
  RotateCcw,
  Trash2,
  Volume2,
  VolumeX,
} from "../../ui/icons";
import { TutorAvatar } from "../../ui/tutor-avatar";
import { TeacherPreview } from "../characters/teacher-preview";
import { CameraPresenceBar, useFocusChannel } from "../focus";
import {
  FocusGrowthWidget,
  SidekickPet,
  TutorRoomBackdrop,
  type FocusGrowthStage,
  type RoomTimeOfDay,
} from "../visuals";
import {
  AMBIENT_TRACKS,
  AmbientAudioEngine,
  type AmbientTrackId,
} from "./ambient-audio";

export interface StudyRoomTask {
  id: string;
  title: string;
  done: boolean;
}

export interface StudyRoomSessionPayload {
  id: string;
  space_id: string | null;
  tutor_id: string | null;
  mode: string;
  planned_minutes: number;
  break_minutes: number;
  completed_minutes: number;
  tasks: StudyRoomTask[];
  goal_text: string | null;
  report_text: string | null;
  status: "active" | "completed" | "abandoned";
  xp_awarded: number;
  grants_xp: false;
  stretch_break_recommended?: boolean;
  eye_break_recommended?: boolean;
}

export interface StudyRoomPageProps {
  courseId?: string | null;
  tutorId?: string;
  tutorName?: string;
  tutorAvatarUrl?: string | null;
  themeBand?: "primary" | "teen" | "adult";
  timeOfDay?: RoomTimeOfDay;
  growthTitle?: string;
  growthVisualKind?: string;
  initialFocusBlocks?: number;
  growthStages?: FocusGrowthStage[];
  gamificationEnabled?: boolean;
  audioEngine?: AmbientAudioEngine;
  onSyncSession?: (
    action: "create" | "complete",
    body: Record<string, unknown>,
    sessionId?: string,
  ) => Promise<StudyRoomSessionPayload | null>;
  className?: string;
}

async function defaultSyncSession(
  action: "create" | "complete",
  body: Record<string, unknown>,
  sessionId?: string,
): Promise<StudyRoomSessionPayload | null> {
  const path =
    action === "create"
      ? "/api/v2/study-room/sessions"
      : `/api/v2/study-room/sessions/${encodeURIComponent(sessionId ?? "")}`;
  const method = action === "create" ? "POST" : "PATCH";
  const headers = new Headers({ "Content-Type": "application/json" });
  if (typeof document !== "undefined") {
    const token = document.cookie.match(/(?:^|;\s*)companion_csrf=([^;]+)/)?.[1];
    if (token) headers.set("X-CSRF-Token", token);
  }
  const response = await fetch(path, {
    method,
    headers,
    credentials: "include",
    cache: "no-store",
    body: JSON.stringify(body),
  });
  if (!response.ok) {
    let errBody: unknown;
    try {
      errBody = await response.json();
    } catch {
      // Non-JSON error body
    }
    throw new ApiError(
      publicMessage(errBody) ?? "同步自习记录失败",
      response.status,
      errorCodeOf(errBody),
    );
  }
  return (await response.json()) as StudyRoomSessionPayload;
}

function formatClock(totalSeconds: number): string {
  const safe = Math.max(0, Math.floor(totalSeconds));
  const m = Math.floor(safe / 60);
  const s = safe % 60;
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

export function StudyRoomPage({
  courseId = null,
  tutorId = "tutor-xuechuan",
  tutorName = "雪川",
  tutorAvatarUrl = null,
  themeBand = "teen",
  timeOfDay,
  growthTitle = "观星轨仪",
  growthVisualKind = "star_orbit",
  initialFocusBlocks = 2,
  growthStages,
  gamificationEnabled = true,
  audioEngine,
  onSyncSession = defaultSyncSession,
  className,
}: StudyRoomPageProps) {
  const [liveTutor, setLiveTutor] = useState<{
    id: string;
    name: string;
    avatarUrl: string | null;
    character: Character;
  } | null>(null);

  useEffect(() => {
    if (tutorAvatarUrl || typeof fetch !== "function") return;
    let cancelled = false;
    Promise.all([
      fetchSettings().catch(() => null),
      fetchCharacters().catch(() => []),
    ])
      .then(([settings, characters]) => {
        if (cancelled || !characters.length) return;
        const preferredId = settings?.default_character_id;
        const active =
          characters.find((item) => item.id === preferredId)
          ?? characters[0];
        if (active?.appearance?.src) {
          setLiveTutor({
            id: active.id ?? tutorId,
            name: active.name ?? tutorName,
            avatarUrl: active.appearance.src,
            character: active,
          });
        }
      })
      .catch(() => {
        // Offline or unit-test environment
      });
    return () => {
      cancelled = true;
    };
  }, [tutorAvatarUrl, tutorId, tutorName]);

  const effectiveTutorId = liveTutor?.id ?? tutorId;
  const effectiveTutorName = liveTutor?.name ?? tutorName;
  const effectiveAvatarUrl = tutorAvatarUrl ?? liveTutor?.avatarUrl ?? null;
  const effectiveCharacter = tutorAvatarUrl ? null : (liveTutor?.character ?? null);

  const workMinutes = themeBand === "primary" ? 15 : 25;
  const breakMinutes = 5;
  const totalSeconds = workMinutes * 60;

  const [secondsLeft, setSecondsLeft] = useState(totalSeconds);
  const [running, setRunning] = useState(false);
  const [completedBlocks, setCompletedBlocks] = useState(initialFocusBlocks);
  const [showBreakPrompt, setShowBreakPrompt] = useState(false);
  const [goalText, setGoalText] = useState("");
  const [reportText, setReportText] = useState("");
  const [newTaskTitle, setNewTaskTitle] = useState("");
  const [tasks, setTasks] = useState<StudyRoomTask[]>([
    { id: "t-1", title: "完成今日到期复习卡", done: false },
    { id: "t-2", title: "整理一道错题的思路步骤", done: false },
  ]);
  const [activeSessionId, setActiveSessionId] = useState<string | null>(null);

  // Camera presence optional toggle (default OFF, zero PIN/age locks)
  const [cameraEnabled, setCameraEnabled] = useState(false);
  const [cameraConsentGranted, setCameraConsentGranted] = useState(false);

  // Procedural ambient sound state
  const [ownedEngine] = useState<AmbientAudioEngine | null>(() =>
    audioEngine ? null : new AmbientAudioEngine(),
  );
  const engine = audioEngine ?? ownedEngine!;

  const [activeTrack, setActiveTrack] = useState<AmbientTrackId | null>(null);
  const [ambientVolume, setAmbientVolume] = useState(() => engine.getVolume());
  const [ambientMuted, setAmbientMuted] = useState(() => engine.isMuted());

  useEffect(() => {
    return () => {
      ownedEngine?.dispose();
    };
  }, [ownedEngine]);

  const focus = useFocusChannel({
    enabled: running,
    intensity: "standard",
    cameraEnabled,
    cameraConsentGranted,
  });

  const completePomodoro = useCallback(async () => {
    setRunning(false);
    setShowBreakPrompt(true);
    setCompletedBlocks((prev) => prev + 1);
    const elapsedMinutes = Math.max(1, Math.round((totalSeconds - secondsLeft) / 60) || workMinutes);
    if (activeSessionId) {
      await onSyncSession(
        "complete",
        {
          status: "completed",
          completed_minutes: elapsedMinutes,
          tasks,
          goal_text: goalText || null,
          report_text: reportText || null,
        },
        activeSessionId,
      ).catch(() => null);
      setActiveSessionId(null);
    }
  }, [activeSessionId, goalText, onSyncSession, reportText, secondsLeft, tasks, totalSeconds, workMinutes]);

  useEffect(() => {
    if (!running) return;
    const timer = window.setInterval(() => {
      setSecondsLeft((prev) => {
        if (prev <= 1) {
          window.clearInterval(timer);
          void completePomodoro();
          return 0;
        }
        return prev - 1;
      });
    }, 1000);
    return () => window.clearInterval(timer);
  }, [completePomodoro, running]);

  const handleToggleTimer = async () => {
    if (running) {
      setRunning(false);
      return;
    }
    setShowBreakPrompt(false);
    if (secondsLeft === 0) {
      setSecondsLeft(totalSeconds);
    }
    setRunning(true);
    if (!activeSessionId) {
      const created = await onSyncSession("create", {
        space_id: courseId,
        tutor_id: effectiveTutorId,
        mode: "pomodoro",
        planned_minutes: workMinutes,
        tasks,
        goal_text: goalText || null,
      }).catch(() => null);
      if (created?.id) {
        setActiveSessionId(created.id);
      }
    }
  };

  const handleResetTimer = () => {
    setRunning(false);
    setShowBreakPrompt(false);
    setSecondsLeft(totalSeconds);
  };

  const handleAddTask = () => {
    const clean = newTaskTitle.trim();
    if (!clean) return;
    setTasks((prev) => [...prev, { id: `task-${Date.now()}`, title: clean, done: false }]);
    setNewTaskTitle("");
  };

  const handleTrackSelect = (trackId: AmbientTrackId) => {
    if (activeTrack === trackId) {
      engine.stop();
      setActiveTrack(null);
    } else {
      engine.play(trackId);
      setActiveTrack(trackId);
    }
  };

  const handleMuteToggle = () => {
    const next = !ambientMuted;
    engine.setMuted(next);
    setAmbientMuted(next);
  };

  const handleStopAudio = () => {
    engine.stop();
    setActiveTrack(null);
  };

  const progressRatio = useMemo(
    () => Math.max(0, Math.min(1, (totalSeconds - secondsLeft) / Math.max(1, totalSeconds))),
    [secondsLeft, totalSeconds],
  );
  const ringCircumference = 2 * Math.PI * 102;
  const ringOffset = ringCircumference * (1 - progressRatio);
  const isLateNight = new Date().getHours() >= 22;

  return (
    <TutorRoomBackdrop
      timeOfDay={timeOfDay}
      unlockedDecor={["bookshelf", "desk_lamp", "plant", "star_globe"]}
      className={clsx("min-h-full w-full overflow-x-clip", className)}
    >
      <div className="mx-auto max-w-6xl space-y-5 px-4 py-6 sm:px-6">
        <header className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-line-subtle bg-surface-card/90 px-5 py-3.5 shadow-1">
          <div>
            <h1 className="text-title font-semibold text-fg-primary">陪伴自习室</h1>
            <p className="text-caption text-fg-secondary">
              {workMinutes} 分钟专注 / {breakMinutes} 分钟伸展 · 番茄钟仅记录专注统计，不刷经验值
            </p>
          </div>
          <CameraPresenceBar
            enabled={cameraEnabled && focus.cameraActive}
            consentGranted={cameraConsentGranted}
            presenceState={focus.cameraState}
            errorCode={focus.cameraError}
            onGrantConsent={() => setCameraConsentGranted(true)}
            onToggle={(next) => {
              setCameraEnabled(next);
              if (!next) focus.stopCamera();
            }}
          />
        </header>

        <div className="grid grid-cols-1 gap-5 lg:grid-cols-[260px_minmax(0,1fr)_310px]">
          {/* Left: Tutor Seated + Sidekick Companion */}
          <aside className="flex flex-col gap-4 rounded-xl border border-line-subtle bg-surface-card p-4 shadow-1">
            <div className="relative aspect-[3/4] w-full overflow-hidden rounded-lg bg-surface-sunken">
              {effectiveCharacter ? (
                <TeacherPreview
                  key={effectiveCharacter.id}
                  character={effectiveCharacter}
                  situation={showBreakPrompt ? "ended" : running ? "wait" : "idle"}
                  pose={running ? "listening_empathy" : "idle_companion"}
                  emotion={showBreakPrompt ? "cheerful" : "warm"}
                  gen={running ? 2 : 1}
                  disableIdleScheduler={false}
                />
              ) : effectiveAvatarUrl ? (
                <img
                  src={effectiveAvatarUrl}
                  alt={effectiveTutorName}
                  className="h-full w-full object-cover object-[50%_20%]"
                />
              ) : (
                <div className="grid h-full w-full place-items-center">
                  <TutorAvatar name={effectiveTutorName} size="xl" ring />
                </div>
              )}
              <span className="absolute bottom-2.5 left-2.5 z-10 rounded-full bg-surface-card/90 px-2.5 py-1 text-caption font-semibold text-accent-strong shadow-1">
                {running ? `${effectiveTutorName}正在陪你安静自习` : `${effectiveTutorName}在书桌旁等你开工`}
              </span>
            </div>

            <SidekickPet
              name="伴宠"
              archetype="bunny"
              state={showBreakPrompt ? "celebrate" : isLateNight ? "sleepy" : "idle"}
              gamificationEnabled={gamificationEnabled}
              message={
                showBreakPrompt
                  ? "这轮番茄完成啦！起来伸个懒腰，看看远处吧。"
                  : isLateNight
                    ? "夜深了，做完这轮记得早点休息哦。"
                    : "安心专注，到点我会提醒你活动肩膀。"
              }
            />
          </aside>

          {/* Center: Pomodoro Ring + Stretch Break + Focus Growth */}
          <section className="flex flex-col items-center justify-between gap-5 rounded-xl border border-line-subtle bg-surface-card p-6 text-center shadow-1">
            <div className="relative grid h-60 w-60 place-items-center" role="timer" aria-label="番茄计时器">
              <svg viewBox="0 0 240 240" className="absolute inset-0 h-full w-full" aria-hidden="true">
                <circle
                  cx="120"
                  cy="120"
                  r="102"
                  fill="none"
                  stroke="var(--surface-sunken)"
                  strokeWidth="12"
                />
                <circle
                  cx="120"
                  cy="120"
                  r="102"
                  fill="none"
                  stroke="var(--accent)"
                  strokeWidth="12"
                  strokeLinecap="round"
                  strokeDasharray={ringCircumference}
                  strokeDashoffset={ringOffset}
                  transform="rotate(-90 120 120)"
                />
              </svg>
              <div className="relative z-10 space-y-1">
                <div className="font-mono text-display font-bold text-fg-primary tabular-nums">
                  {formatClock(secondsLeft)}
                </div>
                <div className="text-caption font-medium text-fg-secondary">
                  {running ? "专注进行中" : showBreakPrompt ? "本轮已完成" : "准备开工"}
                </div>
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-center gap-2.5">
              <Button
                variant="primary"
                size="md"
                leftIcon={
                  running ? (
                    <Pause className="h-4 w-4" aria-hidden="true" />
                  ) : (
                    <Play className="h-4 w-4" aria-hidden="true" />
                  )
                }
                onClick={() => void handleToggleTimer()}
              >
                {running ? "暂停番茄" : "开始专注"}
              </Button>
              <Button
                variant="secondary"
                size="md"
                leftIcon={<Check className="h-4 w-4" aria-hidden="true" />}
                onClick={() => void completePomodoro()}
              >
                完成并汇报
              </Button>
              <Button
                variant="ghost"
                size="md"
                leftIcon={<RotateCcw className="h-4 w-4" aria-hidden="true" />}
                onClick={handleResetTimer}
              >
                重置
              </Button>
            </div>

            {showBreakPrompt ? (
              <div
                role="status"
                data-break-prompt="true"
                className="w-full rounded-lg border border-ok bg-ok-soft p-4 text-left space-y-2"
              >
                <div className="text-ui font-semibold text-ok-text">
                  本轮番茄打卡成功 · 建议休息 {breakMinutes} 分钟
                </div>
                <p className="text-caption text-fg-secondary">
                  先远眺窗外 20 秒、放松肩颈，再写一句简短汇报告诉{tutorName}老师这轮完成了什么。
                </p>
                <textarea
                  rows={2}
                  value={reportText}
                  onChange={(e) => setReportText(e.target.value)}
                  placeholder="写一句结束汇报…"
                  className="w-full rounded-md border border-line-control bg-surface-card px-3 py-1.5 text-ui text-fg-primary"
                />
              </div>
            ) : null}

            <FocusGrowthWidget
              title={growthTitle}
              tutorName={tutorName}
              visualKind={growthVisualKind}
              focusBlocks={completedBlocks}
              stages={growthStages}
              gamificationEnabled={gamificationEnabled}
              compact
              className="w-full text-left"
            />
          </section>

          {/* Right: Opening Goal, Task Checklist & Procedural Ambient Audio */}
          <aside className="flex flex-col gap-4">
            <section className="rounded-xl border border-line-subtle bg-surface-card p-4 shadow-1 space-y-2">
              <label htmlFor="study-room-goal" className="text-caption font-semibold text-fg-tertiary">
                开工约定目标
              </label>
              <input
                id="study-room-goal"
                type="text"
                value={goalText}
                onChange={(e) => setGoalText(e.target.value)}
                placeholder="这轮专注准备完成什么？"
                className="h-10 w-full rounded-md border border-line-control bg-surface-page px-3 text-ui text-fg-primary"
              />
            </section>

            <section className="rounded-xl border border-line-subtle bg-surface-card p-4 shadow-1 space-y-3">
              <div className="flex items-center justify-between">
                <h2 className="text-caption font-semibold text-fg-tertiary">自习任务清单</h2>
                <span className="text-caption text-fg-secondary">
                  {tasks.filter((t) => t.done).length}/{tasks.length}
                </span>
              </div>
              <ul className="space-y-2">
                {tasks.map((task) => (
                  <li
                    key={task.id}
                    className="flex items-center gap-2 rounded-md bg-surface-page px-2.5 py-2"
                  >
                    <input
                      type="checkbox"
                      checked={task.done}
                      aria-label={task.title}
                      onChange={() =>
                        setTasks((prev) =>
                          prev.map((item) =>
                            item.id === task.id ? { ...item, done: !item.done } : item,
                          ),
                        )
                      }
                      className="h-4 w-4 accent-accent"
                    />
                    <span
                      className={clsx(
                        "flex-1 text-ui",
                        task.done ? "line-through text-fg-tertiary" : "text-fg-primary",
                      )}
                    >
                      {task.title}
                    </span>
                    <button
                      type="button"
                      aria-label={`移除 ${task.title}`}
                      onClick={() => setTasks((prev) => prev.filter((item) => item.id !== task.id))}
                      className="text-fg-tertiary hover:text-danger"
                    >
                      <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                    </button>
                  </li>
                ))}
              </ul>
              <div className="flex gap-2">
                <input
                  type="text"
                  value={newTaskTitle}
                  onChange={(e) => setNewTaskTitle(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") handleAddTask();
                  }}
                  placeholder="添加小任务…"
                  className="h-9 min-w-0 flex-1 rounded-md border border-line-control bg-surface-page px-2.5 text-ui text-fg-primary"
                />
                <Button
                  variant="secondary"
                  size="sm"
                  aria-label="添加任务"
                  leftIcon={<Plus className="h-3.5 w-3.5" aria-hidden="true" />}
                  onClick={handleAddTask}
                >
                  添加
                </Button>
              </div>
            </section>

            <section
              data-ambient-playing={activeTrack ? "true" : "false"}
              className="rounded-xl border border-line-subtle bg-surface-card p-4 shadow-1 space-y-3"
            >
              <div className="flex items-center justify-between gap-2">
                <h2 className="text-caption font-semibold text-fg-tertiary">环境白噪音（本地合成）</h2>
                <div className="flex items-center gap-1">
                  <button
                    type="button"
                    aria-label={ambientMuted ? "取消静音" : "静音"}
                    onClick={handleMuteToggle}
                    className="inline-grid h-7 w-7 place-items-center rounded-md text-fg-secondary hover:bg-surface-sunken"
                  >
                    {ambientMuted ? (
                      <VolumeX className="h-4 w-4" aria-hidden="true" />
                    ) : (
                      <Volume2 className="h-4 w-4" aria-hidden="true" />
                    )}
                  </button>
                  {activeTrack ? (
                    <Button variant="ghost" size="sm" onClick={handleStopAudio}>
                      停止
                    </Button>
                  ) : null}
                </div>
              </div>

              <div className="grid grid-cols-2 gap-2">
                {AMBIENT_TRACKS.map((track) => {
                  const isPlaying = activeTrack === track.id;
                  return (
                    <button
                      key={track.id}
                      type="button"
                      data-ambient-track={track.id}
                      aria-pressed={isPlaying}
                      onClick={() => handleTrackSelect(track.id)}
                      className={clsx(
                        "rounded-lg border px-3 py-2 text-left text-caption font-semibold transition-colors duration-fast",
                        isPlaying
                          ? "border-accent bg-accent-soft text-accent-strong"
                          : "border-line-subtle bg-surface-page text-fg-secondary hover:bg-surface-sunken",
                      )}
                    >
                      {track.label}
                    </button>
                  );
                })}
              </div>

              <div className="flex items-center gap-2.5 text-caption text-fg-tertiary">
                <span>音量</span>
                <input
                  type="range"
                  aria-label="环境声音量"
                  min={0}
                  max={100}
                  value={Math.round(ambientVolume * 100)}
                  onChange={(e) => {
                    const next = Number(e.target.value) / 100;
                    engine.setVolume(next);
                    setAmbientVolume(next);
                  }}
                  className="flex-1 accent-accent"
                />
                <span className="w-9 text-right tabular-nums">
                  {Math.round(ambientVolume * 100)}%
                </span>
              </div>
            </section>
          </aside>
        </div>
      </div>
    </TutorRoomBackdrop>
  );
}
