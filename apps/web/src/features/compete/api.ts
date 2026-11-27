import { browserApiFetch } from "@companion-space/api-client";
import { ApiError, publicMessage } from "../../app/api";
import t from "../../locales/zh-CN.json";

export const GUEST_TOKEN_HEADER = "X-Guest-Token";

export type AiSparringPersona = "steady" | "daring";
export type GhostReplayMode = "last_week" | "personal_best" | "selected";
export type ChallengeDirection = "exported" | "imported";
export type LanRoomStatus = "lobby" | "active" | "finished";
export type LanAnswerVerdict = "correct" | "incorrect" | "dont_know";
export type CoopGoalStatus = "active" | "completed";

export interface GhostTimelineEntry {
  item_id: string;
  elapsed_ms: number;
  answer?: string | string[] | number | null;
  is_correct: boolean;
  cumulative_ms?: number | null;
}

export interface GhostRunRecord {
  id: string;
  space_id: string;
  item_set_key: string;
  timeline: GhostTimelineEntry[];
  total_ms: number;
  correct_count: number;
  total_count: number;
  accuracy: number;
  is_personal_best: boolean;
  created_at: string;
}

export interface GhostReplayEvent {
  index: number;
  item_id: string;
  elapsed_ms: number;
  offset_ms: number;
  is_correct: boolean;
  cumulative_correct: number;
}

export interface GhostReplay {
  source_run_id: string;
  space_id: string;
  item_set_key: string;
  label: "last_week" | "personal_best" | "selected" | "challenge";
  total_ms: number;
  correct_count: number;
  total_count: number;
  is_personal_best: boolean;
  created_at: string;
  events: GhostReplayEvent[];
}

export interface GhostRunCreatePayload {
  space_id: string;
  item_set_key: string;
  timeline: GhostTimelineEntry[];
  total_ms?: number | null;
}

export interface AiSparringTurn {
  index: number;
  item_id: string;
  elapsed_ms: number;
  offset_ms: number;
  is_correct: boolean;
  cumulative_correct: number;
}

export interface AiSparringMatch {
  match_id: string;
  space_id: string;
  partner_id: string;
  partner_name: string;
  is_ai: true;
  ai_badge: "AI";
  persona: AiSparringPersona;
  student_mastery: number;
  target_accuracy: number;
  seed: number;
  turns: AiSparringTurn[];
  correct_count: number;
  total_count: number;
  total_ms: number;
}

export interface AiSparringMatchPayload {
  space_id: string;
  item_ids: string[];
  persona: AiSparringPersona;
  seed?: number | null;
}

export interface AiLeagueEntry {
  rank: number;
  participant_id: string;
  display_name: string;
  is_self: boolean;
  is_ai: boolean;
  ai_badge: "AI" | null;
  mastery_before: number;
  mastery_after: number;
  mastery_improvement: number;
  persona: AiSparringPersona | null;
}

export interface AiWeeklyLeague {
  space_id: string;
  week_key: string;
  ranking_basis: "mastery_improvement";
  ranks_by_study_time: false;
  bottom_rank_hidden: boolean;
  peer_board_hidden_by_default: boolean;
  entries: AiLeagueEntry[];
}

export interface ChallengeItemSnapshot {
  item_id: string;
  type: "choice" | "multi" | "numeric" | "short";
  stem: string;
  options?: Array<Record<string, string>> | Record<string, string> | null;
  answer: unknown;
  tolerance?: number | string | null;
  accepted?: string[] | null;
  verify_status: "verified";
}

export interface ChallengeTimingEntry {
  item_id: string;
  elapsed_ms: number;
  is_correct: boolean;
}

export interface ChallengeBundle {
  schema_version: 1;
  code: string;
  nickname: string;
  items: ChallengeItemSnapshot[];
  timeline: ChallengeTimingEntry[];
  total_ms: number;
  correct_count: number;
  total_count: number;
}

export interface ChallengeExportPayload {
  space_id: string;
  item_ids: string[];
  timeline: ChallengeTimingEntry[];
  nickname?: string | null;
}

export interface ChallengeExportResponse {
  id: string;
  code: string;
  direction: "exported";
  nickname: string;
  bundle: ChallengeBundle;
  qr_uri: string;
  qr_modules: string[];
  qr_svg: string;
  created_at: string;
}

export interface ChallengeImportPayload {
  space_id?: string | null;
  payload: Record<string, unknown> | string;
}

export interface ChallengeImportResponse {
  id: string;
  code: string;
  direction: "imported";
  nickname: string;
  bundle: ChallengeBundle;
  ghost_replay: GhostReplay;
  created_at: string;
}

export interface ChallengeSummary {
  id: string;
  space_id: string | null;
  code: string;
  nickname: string;
  direction: ChallengeDirection;
  item_count: number;
  correct_count: number;
  total_ms: number;
  created_at: string;
}

export interface LanRoomItemPrompt {
  item_id: string;
  index: number;
  type: string;
  stem: string;
  options?: Array<Record<string, string>> | Record<string, string> | null;
}

export interface LanScoreboardEntry {
  rank: number;
  participant_id: string;
  nickname: string;
  correct_count: number;
  answered_count: number;
  total_ms: number;
}

export interface LanSelfProgress {
  participant_id: string;
  nickname: string;
  correct_count: number;
  answered_count: number;
  total_ms: number;
}

export interface LanScoreboard {
  ranking_basis: "correct_count";
  ranks_by_study_time: false;
  bottom_rank_hidden: boolean;
  total_participants: number;
  entries: LanScoreboardEntry[];
  self_progress: LanSelfProgress | null;
}

export interface LanRoomState {
  room_id: string;
  space_id: string;
  title: string;
  status: LanRoomStatus;
  current_index: number;
  total_items: number;
  current_item: LanRoomItemPrompt | null;
  participant_count: number;
  scoreboard: LanScoreboard;
  created_at: string;
}

export interface LanRoomCreatePayload {
  space_id: string;
  title?: string;
  item_ids?: string[] | null;
  max_items?: number;
  ttl_seconds?: number;
}

export interface LanRoomCreated {
  room_id: string;
  room_token: string;
  join_code: string;
  qr_uri: string;
  qr_modules: string[];
  qr_svg: string;
  expires_at: number;
  state: LanRoomState;
}

export interface LanRoomJoinPayload {
  join_code?: string | null;
  nickname?: string;
}

export interface LanJoinResponse {
  room_id: string;
  role: string;
  participant_id: string;
  nickname: string;
  guest_token: string;
  state: LanRoomState;
}

export interface LanRoomAnswerPayload {
  item_id: string;
  answer: unknown;
  elapsed_ms?: number;
  dont_know?: boolean;
  nickname?: string;
}

export interface LanAnswerResult {
  room_id: string;
  item_id: string;
  participant_id: string;
  verdict: LanAnswerVerdict;
  correct_count: number;
  answered_count: number;
}

export interface LanRoomClosed {
  room_id: string;
  closed: true;
  purged_participants: number;
  revoked_tokens: number;
}

export interface CoopGoalRecord {
  id: string;
  space_id: string | null;
  title: string;
  target_count: number;
  current_count: number;
  status: CoopGoalStatus;
  progress_ratio: number;
  created_at: string;
  updated_at: string;
}

export interface CoopGoalCreatePayload {
  space_id?: string | null;
  title: string;
  target_count: number;
}

export const competeKeys = {
  ghostRuns: (spaceId: string, itemSetKey?: string) =>
    ["compete", "ghost-runs", spaceId, itemSetKey ?? "all"] as const,
  ghostReplay: (spaceId: string, itemSetKey: string, mode: GhostReplayMode, runId?: string) =>
    ["compete", "ghost-replay", spaceId, itemSetKey, mode, runId ?? ""] as const,
  aiLeague: (spaceId: string, primaryTheme: boolean) =>
    ["compete", "ai-league", spaceId, primaryTheme] as const,
  challenges: (spaceId?: string, direction?: ChallengeDirection) =>
    ["compete", "challenges", spaceId ?? "all", direction ?? "all"] as const,
  roomState: (roomId: string) => ["compete", "room", roomId] as const,
  coopGoals: (spaceId?: string) => ["compete", "coop-goals", spaceId ?? "all"] as const,
};

async function ownerRequest<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers);
  if (init?.body && !(init.body instanceof FormData)) {
    headers.set("Content-Type", "application/json");
  }
  const response = await browserApiFetch(path, { ...init, headers });
  const body = response.status === 204 ? undefined : await response.json().catch(() => undefined);
  if (!response.ok) {
    throw new ApiError(publicMessage(body) ?? t.common.error, response.status);
  }
  return body as T;
}

/**
 * Guest room requests use the room-scoped `guest:<room>` token (`X-Guest-Token`)
 * with `credentials: "omit"` so owner cookies are NEVER sent for guest sessions.
 */
async function guestRequest<T>(
  path: string,
  guestToken?: string | null,
  init?: RequestInit,
): Promise<T> {
  const headers = new Headers(init?.headers);
  if (init?.body && !(init.body instanceof FormData)) {
    headers.set("Content-Type", "application/json");
  }
  if (guestToken && guestToken.trim()) {
    headers.set(GUEST_TOKEN_HEADER, guestToken.trim());
  }
  const response = await fetch(path, {
    ...init,
    headers,
    credentials: "omit",
    cache: "no-store",
  });
  const body = response.status === 204 ? undefined : await response.json().catch(() => undefined);
  if (!response.ok) {
    throw new ApiError(publicMessage(body) ?? t.common.error, response.status);
  }
  return body as T;
}

export function listGhostRuns(spaceId: string, itemSetKey?: string, limit = 50): Promise<GhostRunRecord[]> {
  const params = new URLSearchParams({ space_id: spaceId, limit: String(limit) });
  if (itemSetKey && itemSetKey.trim()) {
    params.set("item_set_key", itemSetKey.trim());
  }
  return ownerRequest<GhostRunRecord[]>(`/api/v2/compete/ghost-runs?${params.toString()}`);
}

export function createGhostRun(payload: GhostRunCreatePayload): Promise<GhostRunRecord> {
  return ownerRequest<GhostRunRecord>("/api/v2/compete/ghost-runs", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function getGhostReplay(
  spaceId: string,
  itemSetKey: string,
  mode: GhostReplayMode = "last_week",
  runId?: string,
): Promise<GhostReplay> {
  const params = new URLSearchParams({
    space_id: spaceId,
    item_set_key: itemSetKey,
    mode,
  });
  if (runId) {
    params.set("run_id", runId);
  }
  return ownerRequest<GhostReplay>(`/api/v2/compete/ghost-runs/replay?${params.toString()}`);
}

export function startAiSparringMatch(payload: AiSparringMatchPayload): Promise<AiSparringMatch> {
  return ownerRequest<AiSparringMatch>("/api/v2/compete/ai-sparring/match", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function getAiWeeklyLeague(spaceId: string, primaryTheme = false): Promise<AiWeeklyLeague> {
  const params = new URLSearchParams({
    space_id: spaceId,
    primary_theme: primaryTheme ? "true" : "false",
  });
  return ownerRequest<AiWeeklyLeague>(`/api/v2/compete/ai-league?${params.toString()}`);
}

export function listChallenges(
  spaceId?: string,
  direction?: ChallengeDirection,
): Promise<ChallengeSummary[]> {
  const params = new URLSearchParams();
  if (spaceId) params.set("space_id", spaceId);
  if (direction) params.set("direction", direction);
  const suffix = params.toString() ? `?${params.toString()}` : "";
  return ownerRequest<ChallengeSummary[]>(`/api/v2/compete/challenges${suffix}`);
}

export function exportChallenge(payload: ChallengeExportPayload): Promise<ChallengeExportResponse> {
  return ownerRequest<ChallengeExportResponse>("/api/v2/compete/challenges/export", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function importChallenge(payload: ChallengeImportPayload): Promise<ChallengeImportResponse> {
  return ownerRequest<ChallengeImportResponse>("/api/v2/compete/challenges/import", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function createLanRoom(payload: LanRoomCreatePayload): Promise<LanRoomCreated> {
  return ownerRequest<LanRoomCreated>("/api/v2/compete/rooms", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function startLanRoom(roomId: string): Promise<LanRoomState> {
  return ownerRequest<LanRoomState>(`/api/v2/compete/rooms/${encodeURIComponent(roomId)}/start`, {
    method: "POST",
    body: "{}",
  });
}

export function advanceLanRoom(roomId: string): Promise<LanRoomState> {
  return ownerRequest<LanRoomState>(`/api/v2/compete/rooms/${encodeURIComponent(roomId)}/next`, {
    method: "POST",
    body: "{}",
  });
}

export function closeLanRoom(roomId: string): Promise<LanRoomClosed> {
  return ownerRequest<LanRoomClosed>(`/api/v2/compete/rooms/${encodeURIComponent(roomId)}/close`, {
    method: "POST",
    body: "{}",
  });
}

export function joinLanRoomAsGuest(
  roomId: string,
  payload: LanRoomJoinPayload,
  guestToken?: string | null,
): Promise<LanJoinResponse> {
  return guestRequest<LanJoinResponse>(
    `/api/v2/compete/rooms/${encodeURIComponent(roomId)}/join`,
    guestToken,
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
  );
}

export function getLanRoomState(
  roomId: string,
  options?: { asGuestToken?: string | null },
): Promise<LanRoomState> {
  const path = `/api/v2/compete/rooms/${encodeURIComponent(roomId)}/state`;
  if (options?.asGuestToken) {
    return guestRequest<LanRoomState>(path, options.asGuestToken);
  }
  return ownerRequest<LanRoomState>(path);
}

export function submitLanRoomAnswer(
  roomId: string,
  payload: LanRoomAnswerPayload,
  options?: { asGuestToken?: string | null },
): Promise<LanAnswerResult> {
  const path = `/api/v2/compete/rooms/${encodeURIComponent(roomId)}/answer`;
  const init: RequestInit = { method: "POST", body: JSON.stringify(payload) };
  if (options?.asGuestToken) {
    return guestRequest<LanAnswerResult>(path, options.asGuestToken, init);
  }
  return ownerRequest<LanAnswerResult>(path, init);
}

export function listCoopGoals(spaceId?: string, status?: CoopGoalStatus): Promise<CoopGoalRecord[]> {
  const params = new URLSearchParams();
  if (spaceId) params.set("space_id", spaceId);
  if (status) params.set("status", status);
  const suffix = params.toString() ? `?${params.toString()}` : "";
  return ownerRequest<CoopGoalRecord[]>(`/api/v2/compete/coop-goals${suffix}`);
}

export function createCoopGoal(payload: CoopGoalCreatePayload): Promise<CoopGoalRecord> {
  return ownerRequest<CoopGoalRecord>("/api/v2/compete/coop-goals", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function incrementCoopGoal(goalId: string, delta = 1): Promise<CoopGoalRecord> {
  return ownerRequest<CoopGoalRecord>(
    `/api/v2/compete/coop-goals/${encodeURIComponent(goalId)}/progress`,
    {
      method: "POST",
      body: JSON.stringify({ delta }),
    },
  );
}

export function deleteCoopGoal(goalId: string): Promise<void> {
  return ownerRequest<void>(`/api/v2/compete/coop-goals/${encodeURIComponent(goalId)}`, {
    method: "DELETE",
  });
}
