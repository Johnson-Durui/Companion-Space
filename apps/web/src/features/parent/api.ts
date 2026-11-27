import { ApiError, errorCodeOf, publicMessage } from "../../app/api";

export type SupervisionIntensity = "quiet" | "standard" | "strict";

export interface SessionIdentity {
  role: "owner" | "parent_ro" | "guest" | string;
  scope: string | null;
  read_only: boolean;
}

export interface PendingPraiseItem {
  id: string;
  message: string;
  from_label: string;
  created_at: string;
}

export interface ParentSettings {
  supervision_intensity: SupervisionIntensity;
  reward_pledge: string;
  rest_22_enabled: boolean;
  eye_40_enabled: boolean;
  pending_praise: PendingPraiseItem[];
  updated_at?: string | null;
}

export interface ParentRewardsSummary {
  level: number;
  total_xp: number;
  weekly_goal_days: number;
  weekly_days_completed: number;
  weekly_goal_reached: boolean;
  daily_streak: number;
  weekly_streak: number;
  freeze_cards: number;
  gamification_visible: boolean;
  weekly_goal_only: boolean;
}

export interface FeedbackCardMetrics {
  duration_minutes?: number;
  mastery_gain?: number;
  mastered_kps?: string[];
  accuracy_pct?: number;
  away_count?: number;
  away_seconds?: number;
  drift_count?: number;
  micro_checks_count?: number;
  [key: string]: unknown;
}

export interface LessonFeedbackCard {
  id: string;
  lesson_id: string;
  space_id: string;
  metrics: FeedbackCardMetrics;
  narrative: string;
  created_at: string;
}

export interface ReportComparison {
  label: "month_ago_vs_now" | "last_week_vs_this_week" | string;
  previous_period?: Record<string, unknown>;
  current_period?: Record<string, unknown>;
  accuracy_delta?: number | null;
  latency_delta_ms?: number | null;
  mastery_delta?: number | null;
  lessons_delta?: number | null;
}

export interface ProgressReport {
  id: string;
  space_id: string;
  period_kind: "weekly" | "stage_4w";
  period_start: string;
  period_end: string;
  metrics: Record<string, unknown>;
  comparison: ReportComparison;
  created_at: string;
}

export interface HomeworkSummary {
  assigned: number;
  in_progress: number;
  completed: number;
  checked: number;
}

export interface FocusSummary7d {
  lessons_tracked: number;
  away_count: number;
  away_seconds: number;
  drift_count: number;
  micro_checks_count: number;
}

export interface GentleRemindersState {
  rest_22_enabled: boolean;
  eye_40_enabled: boolean;
  rest_22_active_now: boolean;
  hard_lock: false;
}

export interface ParentOverviewResponse {
  settings: ParentSettings;
  rewards_summary: ParentRewardsSummary;
  recent_feedback_cards: LessonFeedbackCard[];
  recent_reports: ProgressReport[];
  homework_summary: HomeworkSummary;
  focus_summary_7d: FocusSummary7d;
  gentle_reminders: GentleRemindersState;
  change_log_count: number;
}

export interface SettingsChangeLogEntry {
  id: string;
  actor_role: string;
  setting_key: string;
  old_value: string | null;
  new_value: string | null;
  created_at: string;
}

export interface ParentPairingStatus {
  enabled: boolean;
  role: string;
  active_ticket: boolean;
  base_url: string;
  pair_url: string | null;
  pair_pin: string | null;
  expires_in_seconds: number;
  pairing_locked: boolean;
  qr_modules: string[];
  active_parent_sessions: number;
}

export interface ParentSettingsPatchInput {
  supervision_intensity?: SupervisionIntensity;
  reward_pledge?: string;
  rest_22_enabled?: boolean;
  eye_40_enabled?: boolean;
}

export interface ParentPraiseInput {
  message: string;
  from_label?: string;
}

export interface ParentPraiseResponse {
  praise: PendingPraiseItem;
  pending_praise: PendingPraiseItem[];
}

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
  const response = await fetch(url, {
    ...init,
    method,
    headers,
    credentials: "include",
    cache: "no-store",
  });
  const text = await response.text();
  let parsed: unknown = null;
  if (text) {
    try {
      parsed = JSON.parse(text);
    } catch {
      parsed = text;
    }
  }
  if (!response.ok) {
    throw new ApiError(
      publicMessage(parsed) ?? "请求失败，请稍后重试",
      response.status,
      errorCodeOf(parsed),
    );
  }
  return parsed as T;
}

export function fetchSessionIdentity(): Promise<SessionIdentity> {
  return requestJson<SessionIdentity>("/api/v2/session/me");
}

export function fetchParentOverview(): Promise<ParentOverviewResponse> {
  return requestJson<ParentOverviewResponse>("/api/v2/parent/overview");
}

export function patchParentSettings(
  payload: ParentSettingsPatchInput,
): Promise<ParentSettings> {
  return requestJson<ParentSettings>("/api/v2/parent/settings", {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function createParentPraise(
  payload: ParentPraiseInput,
): Promise<ParentPraiseResponse> {
  return requestJson<ParentPraiseResponse>("/api/v2/parent/praise", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function fetchParentChangeLog(
  limit = 50,
): Promise<SettingsChangeLogEntry[]> {
  const res = await requestJson<{ entries: SettingsChangeLogEntry[] }>(
    `/api/v2/parent/change-log?limit=${encodeURIComponent(String(limit))}`,
  );
  return Array.isArray(res.entries) ? res.entries : [];
}

export function fetchParentPairingStatus(): Promise<ParentPairingStatus> {
  return requestJson<ParentPairingStatus>(
    "/api/v2/system/mobile-access/parent-pairing",
  );
}

export function issueParentPairingTicket(): Promise<ParentPairingStatus> {
  return requestJson<ParentPairingStatus>(
    "/api/v2/system/mobile-access/parent-pairing",
    { method: "POST" },
  );
}

export function revokeParentSessions(): Promise<{ revoked: number }> {
  return requestJson<{ revoked: number }>(
    "/api/v2/system/mobile-access/revoke-parent-sessions",
    { method: "POST" },
  );
}

export function formatFeedbackCardForWeChat(card: LessonFeedbackCard): string {
  const dateLabel = card.created_at ? card.created_at.slice(0, 10) : "今日";
  const mins =
    typeof card.metrics.duration_minutes === "number"
      ? `${Math.round(card.metrics.duration_minutes)} 分钟`
      : "已完成";
  const accuracy =
    typeof card.metrics.accuracy_pct === "number"
      ? `${Math.round(card.metrics.accuracy_pct)}%`
      : null;
  const mastered = Array.isArray(card.metrics.mastered_kps)
    ? card.metrics.mastered_kps.filter(Boolean)
    : [];

  const lines = [
    `【晚间学习反馈 · ${dateLabel}】`,
    `学习时长：${mins}${accuracy ? ` ｜ 练习正确率：${accuracy}` : ""}`,
  ];
  if (mastered.length > 0) {
    lines.push(`掌握要点：${mastered.join("、")}`);
  }
  if (card.narrative) {
    lines.push(`老师小结：${card.narrative}`);
  }
  return lines.join("\n");
}
