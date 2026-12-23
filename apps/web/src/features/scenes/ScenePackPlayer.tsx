import { useMemo, useRef, useState } from "react";
import clsx from "clsx";
import { ApiError, errorCodeOf, publicMessage } from "../../app/api";
import t from "../../locales/zh-CN.json";
import { Button } from "../../ui/button";
import {
  MessageSquareText,
  Pause,
  Play,
  Sparkles,
  Volume2,
  VolumeX,
} from "../../ui/icons";
import { usePrefersReducedMotion } from "../visuals";
import { silenceReason, useTutorSpeech } from "../voice/use-tutor-speech";

export type SceneSource =
  | "genie-4"
  | "video-model"
  | "local-h3"
  | "hy-world-2"
  | "images-2.6";

export type SceneAudioPolicy = "keep" | "mute" | "replace";

export type SceneThemeBand = "primary" | "teen" | "adult";

export type SceneUse =
  | "unit_hook"
  | "picture_writing"
  | "situational_english"
  | "room_background"
  | "background"
  | "break_roam"
  | "reward"
  | "case_context"
  | "spot_the_glitch"
  | "before_after";

export interface SceneTags {
  subject_hint?: string | null;
  unit_hint?: string | null;
  topic_hint?: string | null;
  mood?: string | null;
}

export interface SceneRecordingEvent {
  t: number;
  text: string;
}

export interface SceneManifest {
  id: string;
  schema_version: 1;
  title: string;
  source: SceneSource;
  ai_generated: true;
  ai_disclosure_label: string;
  file: string;
  poster_file?: string | null;
  duration_s: number;
  resolution: string;
  audio: SceneAudioPolicy;
  theme_bands: SceneThemeBand[];
  track_ids?: string[] | null;
  tags: SceneTags;
  use: SceneUse[];
  learning_point_count?: 1;
  contains_readable_text?: false;
  open_question?: string | null;
  recording?: {
    prompt: string;
    seed_image?: string | null;
    camera_path: string;
    events?: SceneRecordingEvent[];
  };
}

export interface ScenePackSummary {
  id: string;
  title: string;
  source: SceneSource;
  ai_generated: true;
  ai_disclosure_label: string;
  duration_s: number;
  resolution: string;
  audio: SceneAudioPolicy;
  theme_bands: SceneThemeBand[];
  use: SceneUse[];
  tags: SceneTags;
  open_question: string | null;
  media_url: string;
  redistribution_allowed: boolean;
  poster_url?: string | null;
  subtitles?: SceneRecordingEvent[];
}

export interface ScenePackDetail {
  manifest: SceneManifest;
  media_url: string;
  media_mime: string;
}

export interface SceneCatalogListResponse {
  scenes: ScenePackSummary[];
  rejected: Array<{ pack_dir: string; reason: string }>;
}

export interface SceneUsageRecord {
  id: string;
  space_id: string | null;
  scene_id: string;
  placement: SceneUse;
  created_at: string;
}

export type ScenePlayerInput = ScenePackSummary | ScenePackDetail;

export interface ScenePackPlayerProps {
  scene: ScenePlayerInput;
  placement?: SceneUse;
  courseId?: string | null;
  posterUrl?: string | null;
  subtitles?: SceneRecordingEvent[];
  onFollowUpQuestion?: (question: string, sceneId: string) => void;
  onSpeakSubtitle?: (text: string, sceneId: string) => void;
  onLogUsage?: (
    sceneId: string,
    placement: SceneUse,
    spaceId?: string | null,
  ) => Promise<void> | void;
  compact?: boolean;
  className?: string;
}

export const MAX_SCENE_DURATION_S = 40;
export const MANDATORY_AI_DISCLOSURE_LABEL = "AI 生成示意";

const PLACEMENT_LABELS: Record<SceneUse, string> = {
  unit_hook: "单元情景导入",
  picture_writing: "看图写作素材",
  situational_english: "情景口语对练",
  room_background: "陪伴背景氛围",
  background: "学习背景场景",
  break_roam: "课间放松漫游",
  reward: "里程碑奖励场景",
  case_context: "案例情境还原",
  spot_the_glitch: "细节观察挑战",
  before_after: "变化过程对比",
};

function readCsrfToken(): string | null {
  if (typeof document === "undefined") return null;
  const match = document.cookie.match(/(?:^|;\s*)companion_csrf=([^;]+)/);
  return match ? decodeURIComponent(match[1]) : null;
}

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const method = (init?.method ?? "GET").toUpperCase();
  const headers = new Headers(init?.headers ?? {});
  if (init?.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  if (!["GET", "HEAD", "OPTIONS"].includes(method)) {
    const csrf = readCsrfToken();
    if (csrf && !headers.has("X-CSRF-Token")) {
      headers.set("X-CSRF-Token", csrf);
    }
  }
  const res = await fetch(url, {
    ...init,
    method,
    headers,
    credentials: "include",
    cache: "no-store",
  });
  const text = await res.text();
  let parsed: unknown = null;
  if (text) {
    try {
      parsed = JSON.parse(text);
    } catch {
      parsed = text;
    }
  }
  if (!res.ok) {
    throw new ApiError(
      publicMessage(parsed) ?? "场景包请求失败，请稍后重试",
      res.status,
      errorCodeOf(parsed),
    );
  }
  return parsed as T;
}

export function fetchScenePacks(params?: {
  use?: SceneUse;
  theme_band?: SceneThemeBand;
}): Promise<SceneCatalogListResponse> {
  const search = new URLSearchParams();
  if (params?.use) search.set("use", params.use);
  if (params?.theme_band) search.set("theme_band", params.theme_band);
  const query = search.toString();
  return requestJson<SceneCatalogListResponse>(
    `/api/v2/scenes${query ? `?${query}` : ""}`,
  );
}

export function fetchScenePackDetail(sceneId: string): Promise<ScenePackDetail> {
  return requestJson<ScenePackDetail>(
    `/api/v2/scenes/${encodeURIComponent(sceneId)}`,
  );
}

export function logSceneUsage(
  sceneId: string,
  placement: SceneUse,
  spaceId?: string | null,
): Promise<SceneUsageRecord> {
  return requestJson<SceneUsageRecord>(
    `/api/v2/scenes/${encodeURIComponent(sceneId)}/usage`,
    {
      method: "POST",
      body: JSON.stringify({ placement, space_id: spaceId ?? null }),
    },
  );
}

interface NormalizedScene {
  id: string;
  title: string;
  source: SceneSource;
  durationS: number;
  resolution: string;
  audio: SceneAudioPolicy;
  uses: SceneUse[];
  openQuestion: string | null;
  mediaUrl: string;
  posterUrl: string | null;
  subtitles: SceneRecordingEvent[];
  mood: string | null;
}

function normalizeSceneInput(
  input: ScenePlayerInput,
  posterUrlOverride?: string | null,
  subtitlesOverride?: SceneRecordingEvent[],
): NormalizedScene {
  if ("manifest" in input) {
    const m = input.manifest;
    return {
      id: m.id,
      title: m.title,
      source: m.source,
      durationS: Math.min(Math.max(1, m.duration_s), MAX_SCENE_DURATION_S),
      resolution: m.resolution,
      audio: m.audio,
      uses: m.use,
      openQuestion: m.open_question ?? null,
      mediaUrl: input.media_url,
      posterUrl: posterUrlOverride ?? null,
      subtitles: subtitlesOverride ?? m.recording?.events ?? [],
      mood: m.tags.mood ?? null,
    };
  }
  return {
    id: input.id,
    title: input.title,
    source: input.source,
    durationS: Math.min(Math.max(1, input.duration_s), MAX_SCENE_DURATION_S),
    resolution: input.resolution,
    audio: input.audio,
    uses: input.use,
    openQuestion: input.open_question ?? null,
    mediaUrl: input.media_url,
    posterUrl: posterUrlOverride ?? input.poster_url ?? null,
    subtitles: subtitlesOverride ?? input.subtitles ?? [],
    mood: input.tags.mood ?? null,
  };
}

export function ScenePackPlayer({
  scene: rawScene,
  placement,
  courseId = null,
  posterUrl,
  subtitles,
  onFollowUpQuestion,
  onSpeakSubtitle,
  onLogUsage,
  compact = false,
  className,
}: ScenePackPlayerProps) {
  const reducedMotion = usePrefersReducedMotion();
  const speech = useTutorSpeech();
  const scene = useMemo(
    () => normalizeSceneInput(rawScene, posterUrl, subtitles),
    [posterUrl, rawScene, subtitles],
  );
  const activePlacement: SceneUse = placement ?? scene.uses[0] ?? "unit_hook";
  const isSituationalLanguage =
    activePlacement === "situational_english" || scene.audio === "replace";
  const isBackgroundLike =
    activePlacement === "room_background" ||
    activePlacement === "background" ||
    activePlacement === "break_roam";
  const isImageAsset = /\.(?:webp|png|jpg|jpeg)(?:\?.*)?$/i.test(scene.mediaUrl);

  const videoRef = useRef<HTMLVideoElement | null>(null);
  const [playback, setPlayback] = useState<{
    sceneId: string;
    playing: boolean;
    time: number;
    usageLogged: boolean;
  }>({
    sceneId: scene.id,
    playing: false,
    time: 0,
    usageLogged: false,
  });
  const [muted, setMuted] = useState(scene.audio !== "keep");

  const playing = playback.sceneId === scene.id ? playback.playing : false;
  const currentTime = playback.sceneId === scene.id ? playback.time : 0;
  const usageLogged = playback.sceneId === scene.id ? playback.usageLogged : false;

  const activeSubtitle = useMemo(() => {
    if (scene.subtitles.length === 0) return null;
    const sorted = [...scene.subtitles].sort((a, b) => a.t - b.t);
    let current = sorted[0];
    for (const item of sorted) {
      if (item.t <= currentTime + 0.1) {
        current = item;
      }
    }
    return current;
  }, [currentTime, scene.subtitles]);

  const recordUsageOnce = () => {
    if (usageLogged || !onLogUsage) return;
    setPlayback((prev) => ({
      sceneId: scene.id,
      playing: prev.sceneId === scene.id ? prev.playing : false,
      time: prev.sceneId === scene.id ? prev.time : 0,
      usageLogged: true,
    }));
    void Promise.resolve(onLogUsage(scene.id, activePlacement, courseId)).catch(
      () => undefined,
    );
  };

  const handleTogglePlay = () => {
    if (reducedMotion || isImageAsset) return;
    const video = videoRef.current;
    if (!video) return;
    if (playing) {
      video.pause();
      setPlayback((prev) => ({
        sceneId: scene.id,
        playing: false,
        time: prev.sceneId === scene.id ? prev.time : 0,
        usageLogged: prev.sceneId === scene.id ? prev.usageLogged : false,
      }));
      return;
    }
    if (video.currentTime >= scene.durationS) {
      video.currentTime = 0;
    }
    recordUsageOnce();
    const res = video.play();
    if (res && typeof res.catch === "function") {
      res.catch(() =>
        setPlayback((prev) => ({
          ...prev,
          sceneId: scene.id,
          playing: false,
        })),
      );
    }
    setPlayback((prev) => ({
      sceneId: scene.id,
      playing: true,
      time: prev.sceneId === scene.id ? prev.time : 0,
      usageLogged: true,
    }));
  };

  const handleTimeUpdate = () => {
    const video = videoRef.current;
    if (!video) return;
    if (video.currentTime >= scene.durationS) {
      video.pause();
      video.currentTime = scene.durationS;
      setPlayback((prev) => ({
        sceneId: scene.id,
        playing: false,
        time: scene.durationS,
        usageLogged: prev.sceneId === scene.id ? prev.usageLogged : false,
      }));
      return;
    }
    setPlayback((prev) => ({
      sceneId: scene.id,
      playing: prev.sceneId === scene.id ? prev.playing : false,
      time: video.currentTime,
      usageLogged: prev.sceneId === scene.id ? prev.usageLogged : false,
    }));
  };

  const handleSpeak = (text: string) => {
    recordUsageOnce();
    if (onSpeakSubtitle) {
      onSpeakSubtitle(text, scene.id);
    } else {
      void speech.speak({ text });
    }
  };

  const handleFollowUp = () => {
    if (!scene.openQuestion) return;
    recordUsageOnce();
    onFollowUpQuestion?.(scene.openQuestion, scene.id);
  };

  const progressPct = Math.min(
    100,
    Math.round((currentTime / Math.max(1, scene.durationS)) * 100),
  );

  return (
    <figure
      className={clsx(
        "overflow-hidden rounded-xl border border-line-subtle bg-surface-card shadow-1",
        className,
      )}
      data-scene-player={scene.id}
      data-scene-placement={activePlacement}
      data-scene-duration-cap={MAX_SCENE_DURATION_S}
    >
      {/* Media Stage */}
      <div
        className={clsx(
          "relative w-full overflow-hidden bg-surface-sunken",
          compact ? "aspect-[16/9]" : "aspect-video",
        )}
      >
        {/* MANDATORY ALWAYS-VISIBLE AI DISCLOSURE BADGE (G-I9) */}
        <div
          className="pointer-events-none absolute left-3 top-3 z-20 inline-flex items-center gap-1.5 rounded-full border border-line-subtle bg-surface-card/90 px-3 py-1 text-caption font-semibold text-fg-primary shadow-1 backdrop-blur-sm"
          data-ai-generated="true"
          data-ai-disclosure-badge="true"
        >
          <Sparkles className="h-3.5 w-3.5 text-accent-strong" aria-hidden="true" />
          <span>{MANDATORY_AI_DISCLOSURE_LABEL}</span>
        </div>

        {/* Placement & <=40s Cap Pill */}
        <div className="pointer-events-none absolute right-3 top-3 z-20 flex items-center gap-1.5">
          <span className="rounded-full bg-surface-card/90 px-2.5 py-1 text-caption font-medium text-fg-secondary backdrop-blur-sm">
            {PLACEMENT_LABELS[activePlacement]}
          </span>
          <span
            className="rounded-full bg-surface-card/90 px-2 py-1 font-mono text-caption text-fg-secondary backdrop-blur-sm"
            data-scene-duration-badge="true"
          >
            {Math.round(scene.durationS)}s / ≤{MAX_SCENE_DURATION_S}s
          </span>
        </div>

        {/* Reduced-motion static poster fallback (G-I12) or static image scene */}
        {reducedMotion || isImageAsset ? (
          <div
            className="relative flex h-full w-full flex-col items-center justify-center bg-surface-sunken p-6 text-center"
            data-reduced-motion-fallback={reducedMotion ? "true" : "false"}
          >
            {scene.posterUrl || isImageAsset ? (
              <img
                src={scene.posterUrl ?? scene.mediaUrl}
                alt={`${scene.title}（${MANDATORY_AI_DISCLOSURE_LABEL}）`}
                className="absolute inset-0 h-full w-full object-cover"
              />
            ) : (
              <div className="space-y-2">
                <p className="text-ui font-semibold text-fg-primary">
                  {scene.title}
                </p>
                <p className="text-caption text-fg-secondary">
                  {PLACEMENT_LABELS[activePlacement]} · {scene.resolution}
                </p>
              </div>
            )}
            {reducedMotion ? (
              <span className="relative z-10 mt-auto rounded-full bg-surface-card/90 px-3 py-1 text-caption font-medium text-fg-secondary shadow-1">
                已启用减弱动态效果 · 静态预览模式
              </span>
            ) : null}
          </div>
        ) : (
          <video
            ref={videoRef}
            src={scene.mediaUrl}
            poster={scene.posterUrl ?? undefined}
            muted={scene.audio === "mute" || scene.audio === "replace" || muted}
            loop={isBackgroundLike}
            playsInline
            onTimeUpdate={handleTimeUpdate}
            onEnded={() =>
              setPlayback((prev) => ({
                ...prev,
                sceneId: scene.id,
                playing: false,
              }))
            }
            aria-label={`${scene.title}（${MANDATORY_AI_DISCLOSURE_LABEL}）`}
            className="h-full w-full object-cover"
          />
        )}

        {/* Subtitles overlay for situational_english or audio==="replace" */}
        {isSituationalLanguage && activeSubtitle ? (
          <div
            className="absolute inset-x-3 bottom-3 z-20 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-line-subtle bg-surface-card/95 px-3.5 py-2.5 text-ui text-fg-primary shadow-1 backdrop-blur-sm"
            data-scene-subtitle="true"
          >
            <span className="min-w-0 flex-1 leading-snug">{activeSubtitle.text}</span>
            <Button
              type="button"
              size="sm"
              variant="secondary"
              leftIcon={<Volume2 className="h-3.5 w-3.5" aria-hidden="true" />}
              onClick={() => handleSpeak(activeSubtitle.text)}
              data-scene-tts-btn="true"
            >
              朗读台词
            </Button>
          </div>
        ) : null}
      </div>

      {/* Controls & Metadata Footer */}
      <figcaption className="space-y-3 p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="min-w-0">
            <h3 className="truncate text-ui font-semibold text-fg-primary">
              {scene.title}
            </h3>
            <p className="text-caption text-fg-tertiary">
              来源：{scene.source} · {scene.resolution}
              {scene.mood ? ` · ${scene.mood}` : ""}
            </p>
          </div>

          {!reducedMotion && !isImageAsset ? (
            <div className="flex items-center gap-2">
              <Button
                type="button"
                size="sm"
                variant="secondary"
                leftIcon={
                  playing ? (
                    <Pause className="h-3.5 w-3.5" aria-hidden="true" />
                  ) : (
                    <Play className="h-3.5 w-3.5" aria-hidden="true" />
                  )
                }
                onClick={handleTogglePlay}
                data-scene-play-btn="true"
              >
                {playing ? "暂停" : "播放片段"}
              </Button>
              {scene.audio === "keep" ? (
                <Button
                  type="button"
                  size="sm"
                  variant="ghost"
                  aria-label={muted ? "取消静音" : "静音"}
                  onClick={() => setMuted((prev) => !prev)}
                >
                  {muted ? (
                    <VolumeX className="h-4 w-4" aria-hidden="true" />
                  ) : (
                    <Volume2 className="h-4 w-4" aria-hidden="true" />
                  )}
                </Button>
              ) : null}
            </div>
          ) : null}
        </div>

        {/* Duration Progress Bar */}
        {!reducedMotion && !isImageAsset ? (
          <div
            className="h-1.5 w-full overflow-hidden rounded-full bg-surface-sunken"
            role="progressbar"
            aria-label="场景播放进度"
            aria-valuenow={progressPct}
            aria-valuemin={0}
            aria-valuemax={100}
          >
            <div
              className="h-full rounded-full bg-accent transition-[width] duration-base"
              style={{ width: `${progressPct}%` }}
            />
          </div>
        ) : null}

        {/* Situational Language Dialogue Chips */}
        {isSituationalLanguage && scene.subtitles.length > 0 ? (
          <div className="space-y-1.5">
            <p className="text-caption font-semibold text-fg-tertiary">
              场景口语台词（点击由本地语音朗读）
            </p>
            <div className="flex flex-wrap gap-1.5">
              {scene.subtitles.map((line, idx) => (
                <button
                  key={`${line.t}-${idx}`}
                  type="button"
                  onClick={() => {
                    setPlayback((prev) => ({
                      sceneId: scene.id,
                      playing: prev.sceneId === scene.id ? prev.playing : false,
                      time: line.t,
                      usageLogged: prev.sceneId === scene.id ? prev.usageLogged : false,
                    }));
                    handleSpeak(line.text);
                  }}
                  className="rounded-lg border border-line-subtle bg-surface-page px-2.5 py-1 text-left text-caption text-fg-primary transition-colors duration-fast hover:border-accent"
                >
                  {line.text}
                </button>
              ))}
            </div>
            {!onSpeakSubtitle && speech.unavailable ? (
              <p role="status" className="flex flex-wrap items-center gap-2 text-caption text-fg-tertiary">
                <span>{silenceReason(speech.degradedReason)}</span>
                <a href="/settings/tutor" className="font-medium text-accent-strong hover:underline">
                  {t.speech.fixVoice}
                </a>
              </p>
            ) : null}
          </div>
        ) : null}

        {/* Follow-up Open Question Block */}
        {scene.openQuestion ? (
          <div
            className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-line-subtle bg-surface-page p-3"
            data-scene-open-question="true"
          >
            <div className="min-w-0 flex-1 space-y-0.5">
              <span className="text-caption font-semibold text-accent-strong">
                观察与思考引导
              </span>
              <p className="text-ui text-fg-primary">{scene.openQuestion}</p>
            </div>
            {onFollowUpQuestion ? (
              <Button
                type="button"
                size="sm"
                leftIcon={<MessageSquareText className="h-3.5 w-3.5" aria-hidden="true" />}
                onClick={handleFollowUp}
                data-scene-followup-btn="true"
              >
                围绕画面提问
              </Button>
            ) : null}
          </div>
        ) : null}
      </figcaption>
    </figure>
  );
}
