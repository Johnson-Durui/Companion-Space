import type {
  MinigameCoachingNudge,
  MinigameGradeOutcome,
  MinigameMechanic,
  MinigamePublicSpec,
  MinigameRemixRequestPayload,
  MinigameTelemetryPayload,
  StylePackId,
  WorldArchetype,
} from "@companion-space/board";
import { ApiError, errorCodeOf, publicMessage } from "../../app/api";

export type {
  MinigameCoachingNudge,
  MinigameMechanic,
  MinigamePublicSpec,
  MinigameRemixRequestPayload,
  MinigameTelemetryPayload,
  StylePackId,
  WorldArchetype,
};

export type MinigameRequestMechanic = "auto" | MinigameMechanic;
export type WorldArchetypeOption = "auto" | WorldArchetype;
export type StylePackOption = "auto" | StylePackId;

export interface MinigameLaunchBasePayload {
  kp_id?: string | null;
  mechanic?: MinigameRequestMechanic;
  deck_id?: string | null;
  slide_no?: number | null;
  slide_index?: number | null;
  emit_to_board?: boolean;
  inspiration?: string | null;
  archetype?: WorldArchetype | null;
  style_pack?: StylePackId | null;
  difficulty_tier?: number | null;
}

export interface CourseMinigameLaunchPayload extends MinigameLaunchBasePayload {
  lesson_id?: string | null;
}

export interface MinigameTelemetryResponse {
  ok: boolean;
  coaching_nudge?: MinigameCoachingNudge | null;
}

export interface MinigameSessionView {
  id: string;
  course_id: string;
  lesson_id?: string | null;
  kp_id: string;
  kp_name: string;
  deck_id?: string | null;
  slide_no?: number | null;
  mechanic: MinigameMechanic;
  verify_status: "verified" | "unverified";
  status: "active" | "completed" | "abandoned";
  public_spec: MinigamePublicSpec;
  score: number;
  max_score: number;
  streak: number;
  combo_max: number;
  attempts: number;
  hint_level: number;
  current_round: number;
  total_rounds: number;
  verdict?: string | null;
  revealed_solution?: Record<string, unknown> | null;
  explanation?: string | null;
  board_event_seq?: number | null;
}

export interface MinigameGradeResult extends MinigameGradeOutcome {
  game_id: string;
  mechanic: MinigameMechanic;
  status: "active" | "completed" | "abandoned";
  verdict: "correct" | "partial" | "incorrect" | "dont_know" | "hint";
  hits: number;
  total: number;
  score: number;
  max_score: number;
  streak: number;
  combo_max: number;
  attempts: number;
  hint_level: number;
  current_round: number;
  total_rounds: number;
  avatar_oneshot: "praise" | "surprise" | "celebrate" | "comfort" | "encourage" | "hint";
  instant_ack_text: string;
}

function readCsrfToken(): string | null {
  if (typeof document === "undefined") return null;
  const match = document.cookie.match(/(?:^|;\s*)companion_csrf=([^;]+)/);
  return match ? decodeURIComponent(match[1]) : null;
}

async function requestMinigameJson<T>(url: string, init?: RequestInit): Promise<T> {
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
      publicMessage(parsed) ?? "互动关卡请求失败",
      res.status,
      errorCodeOf(parsed),
    );
  }
  return parsed as T;
}

export function launchCourseMinigame(
  courseId: string,
  payload: CourseMinigameLaunchPayload,
): Promise<MinigameSessionView> {
  return requestMinigameJson<MinigameSessionView>(
    `/api/v2/courses/${encodeURIComponent(courseId)}/minigames/launch`,
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
  );
}

export function launchLessonMinigame(
  lessonId: string,
  payload: MinigameLaunchBasePayload = {},
): Promise<MinigameSessionView> {
  return requestMinigameJson<MinigameSessionView>(
    `/api/v2/lessons/${encodeURIComponent(lessonId)}/minigames/launch`,
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
  );
}

export function fetchLessonMinigames(lessonId: string): Promise<MinigameSessionView[]> {
  return requestMinigameJson<MinigameSessionView[]>(
    `/api/v2/lessons/${encodeURIComponent(lessonId)}/minigames`,
  );
}

export function fetchMinigame(gameId: string): Promise<MinigameSessionView> {
  return requestMinigameJson<MinigameSessionView>(
    `/api/v2/minigames/${encodeURIComponent(gameId)}`,
  );
}

export function submitMinigame(
  gameId: string,
  payload: {
    submission: Record<string, unknown>;
    round_index?: number;
    hint_request?: boolean;
    dont_know?: boolean;
    finalize?: boolean;
  },
): Promise<MinigameGradeResult> {
  return requestMinigameJson<MinigameGradeResult>(
    `/api/v2/minigames/${encodeURIComponent(gameId)}/submit`,
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
  );
}

export function remixMinigame(
  gameId: string,
  payload: MinigameRemixRequestPayload,
): Promise<MinigameSessionView> {
  return requestMinigameJson<MinigameSessionView>(
    `/api/v2/minigames/${encodeURIComponent(gameId)}/remix`,
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
  );
}

export function sendMinigameTelemetry(
  gameId: string,
  payload: MinigameTelemetryPayload,
): Promise<MinigameTelemetryResponse> {
  return requestMinigameJson<MinigameTelemetryResponse>(
    `/api/v2/minigames/${encodeURIComponent(gameId)}/telemetry`,
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
  );
}
