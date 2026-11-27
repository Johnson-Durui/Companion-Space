import { ApiError, errorCodeOf, publicMessage } from "../../app/api";

async function requestJson<T>(path: string, init: RequestInit = {}): Promise<T> {
  const method = (init.method ?? "GET").toUpperCase();
  const headers = new Headers(init.headers);
  if (init.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  if (typeof document !== "undefined" && !["GET", "HEAD", "OPTIONS"].includes(method)) {
    const token = document.cookie.match(/(?:^|;\s*)companion_csrf=([^;]+)/)?.[1];
    if (token) headers.set("X-CSRF-Token", token);
  }
  const response = await fetch(path, {
    ...init,
    method,
    headers,
    credentials: "include",
    cache: "no-store",
  });
  const text = await response.text();
  let parsed: unknown = undefined;
  if (text) {
    try {
      parsed = JSON.parse(text);
    } catch {
      parsed = text;
    }
  }
  if (!response.ok) {
    throw new ApiError(
      publicMessage(parsed) ?? "请求失败",
      response.status,
      errorCodeOf(parsed),
    );
  }
  return parsed as T;
}

export interface LevelInfo {
  level: number;
  title: string;
  badge_icon: string;
  total_xp: number;
  step_xp: number;
  current_level_xp: number;
  next_level: number;
  next_level_xp: number;
  xp_to_next_level: number;
  milestone_unlocks: string[];
}

export interface RewardsStateResponse {
  total_xp: number;
  level: number;
  level_info: LevelInfo;
  daily_streak: number;
  weekly_streak: number;
  freeze_cards: number;
  max_freeze_cards: number;
  weekly_goal_days: number;
  weekly_days_completed: number;
  weekly_goal_reached: boolean;
  theme_band: "primary" | "teen" | "adult";
  weekly_goal_only: boolean;
  show_streak_breaks: boolean;
  gamification_enabled: boolean;
  sprint_mode_hidden: boolean;
  gamification_visible: boolean;
  deterministic_only: true;
  updated_at: string;
}

export interface StickerProgressItem {
  id: string;
  tutor_id: string;
  slot: number;
  title: string;
  caption: string;
  motif: string;
  unlocked: boolean;
  unlocked_at: string | null;
  metric: string;
  current: number;
  threshold: number;
}

export interface AchievementProgressItem {
  id: string;
  category: string;
  title: string;
  description: string;
  icon: string;
  unlocked: boolean;
  unlocked_at: string | null;
  metric: string;
  current: number;
  threshold: number;
}

export interface StoryChapterUnlock {
  tutor_id: string;
  chapter_no: number;
  unlocked_at: string;
  title?: string;
  excerpt?: string;
}

export interface FocusGrowthEntry {
  tutor_id: string;
  tutor_name: string;
  object_id: string;
  title: string;
  visual_kind: string;
  focus_blocks: number;
  total_focus_blocks: number;
  stage: number;
  stage_label: string;
  visual_state: string;
  caption: string;
  next_stage_blocks: number | null;
  grants_xp: false;
}

export interface RewardsCollectionResponse {
  deterministic_only: true;
  gamification_visible: boolean;
  sprint_mode_hidden: boolean;
  level_info: LevelInfo;
  achievements: AchievementProgressItem[];
  stickers: Record<string, StickerProgressItem[]>;
  story_chapters: StoryChapterUnlock[];
  focus_growth: FocusGrowthEntry[];
}

export interface TimeCapsuleItem {
  id: string;
  space_id: string | null;
  unlock_date: string;
  is_unlocked: boolean;
  message: string | null;
  opened_at: string | null;
  created_at: string;
}

export interface RewardsSettingsPatch {
  weekly_goal_days?: number;
  gamification_enabled?: boolean;
}

export function fetchRewardsState(courseId?: string): Promise<RewardsStateResponse> {
  const qs = courseId ? `?course_id=${encodeURIComponent(courseId)}` : "";
  return requestJson<RewardsStateResponse>(`/api/v2/rewards/state${qs}`);
}

export function fetchRewardsCollection(options?: {
  tutorId?: string;
  courseId?: string;
}): Promise<RewardsCollectionResponse> {
  const params = new URLSearchParams();
  if (options?.tutorId) params.set("tutor_id", options.tutorId);
  if (options?.courseId) params.set("course_id", options.courseId);
  const qs = params.toString() ? `?${params.toString()}` : "";
  return requestJson<RewardsCollectionResponse>(`/api/v2/rewards/collection${qs}`);
}

export function updateRewardsSettings(
  patch: RewardsSettingsPatch,
): Promise<RewardsStateResponse> {
  return requestJson<RewardsStateResponse>("/api/v2/rewards/settings", {
    method: "PATCH",
    body: JSON.stringify(patch),
  });
}

export async function fetchTimeCapsules(openUnlocked = false): Promise<TimeCapsuleItem[]> {
  const qs = openUnlocked ? "?open_unlocked=true" : "";
  const data = await requestJson<{ capsules?: TimeCapsuleItem[] } | TimeCapsuleItem[]>(
    `/api/v2/rewards/time-capsules${qs}`,
  );
  if (Array.isArray(data)) return data;
  return Array.isArray(data.capsules) ? data.capsules : [];
}

export function createTimeCapsule(payload: {
  message: string;
  unlock_date: string;
  space_id?: string | null;
}): Promise<TimeCapsuleItem> {
  return requestJson<TimeCapsuleItem>("/api/v2/rewards/time-capsules", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}
