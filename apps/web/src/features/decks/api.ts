import { browserApiFetch } from "@companion-space/api-client";
import type { SlideBlockSpec } from "@companion-space/board";
import { ensureOK } from "../../app/api";
import type { LessonView } from "../classroom/lesson-api";

export type DeckOrigin = "uploaded" | "generated";
export type DeckStatus = "pending" | "analyzing" | "ready" | "failed";

export interface SlideSpotlightCue {
  bullet_index: number;
  gesture: string;
  note?: string;
}

export interface SlideAiScript {
  teaching_goal?: string;
  narration_points?: string[];
  key_takeaways?: string[];
  misconception_callouts?: string[];
  spotlight_cues?: SlideSpotlightCue[];
}

export interface SlidePageView {
  slide_no: number;
  title: string;
  layout_kind: string;
  slide_spec: Record<string, unknown>;
  slide_block_spec: SlideBlockSpec;
  speaker_notes: string;
  ai_script: SlideAiScript;
  kp_ids: string[];
  check_item_ids: string[];
  source_ref: Record<string, unknown>;
  image_url?: string | null;
}

export interface SlideDeckSummary {
  id: string;
  course_id: string;
  material_id?: string | null;
  origin: DeckOrigin;
  title: string;
  status: DeckStatus;
  slide_count: number;
  kp_ids: string[];
  summary: {
    overview?: string;
    teaching_arc?: string;
    estimated_minutes?: number;
    plan_item_id?: string;
  };
  error?: string | null;
  created_at: string;
  updated_at: string;
}

export interface SlideDeckDetail extends SlideDeckSummary {
  slides: SlidePageView[];
}

export type LessonViewWithDeck = LessonView & {
  deck_id?: string | null;
  slide_no?: number | null;
};

export interface OpenDeckLessonResponse {
  plan_item_id: string;
  lesson: LessonViewWithDeck;
}

export const deckKeys = {
  all: (courseId: string) => ["courses", courseId, "decks"] as const,
  one: (courseId: string, deckId: string) => ["courses", courseId, "decks", deckId] as const,
};

async function parseJson<T>(response: Response): Promise<T> {
  const body = await response.json().catch(() => undefined);
  ensureOK(response, body);
  return body as T;
}

export async function listCourseDecks(courseId: string): Promise<SlideDeckSummary[]> {
  const response = await browserApiFetch(`/api/v2/courses/${encodeURIComponent(courseId)}/decks`);
  return parseJson<SlideDeckSummary[]>(response);
}

export async function getCourseDeck(courseId: string, deckId: string): Promise<SlideDeckDetail> {
  const response = await browserApiFetch(
    `/api/v2/courses/${encodeURIComponent(courseId)}/decks/${encodeURIComponent(deckId)}`,
  );
  return parseJson<SlideDeckDetail>(response);
}

export async function uploadCourseDeck(
  courseId: string,
  file: File,
  options?: { title?: string; autoAnalyze?: boolean },
): Promise<SlideDeckDetail> {
  const form = new FormData();
  form.append("file", file);
  if (options?.title) form.append("title", options.title);
  if (options?.autoAnalyze) form.append("auto_analyze", "true");
  const response = await browserApiFetch(`/api/v2/courses/${encodeURIComponent(courseId)}/decks/upload`, {
    method: "POST",
    body: form,
  });
  return parseJson<SlideDeckDetail>(response);
}

export async function generateCourseDeck(
  courseId: string,
  payload: {
    title?: string;
    kp_ids?: string[];
    plan_item_id?: string;
    target_slides?: number;
  } = {},
): Promise<SlideDeckDetail> {
  const response = await browserApiFetch(`/api/v2/courses/${encodeURIComponent(courseId)}/decks/generate`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return parseJson<SlideDeckDetail>(response);
}

export async function analyzeCourseDeck(
  courseId: string,
  deckId: string,
  background = false,
): Promise<SlideDeckDetail> {
  const response = await browserApiFetch(
    `/api/v2/courses/${encodeURIComponent(courseId)}/decks/${encodeURIComponent(deckId)}/analyze`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ background }),
    },
  );
  return parseJson<SlideDeckDetail>(response);
}

export async function deleteCourseDeck(courseId: string, deckId: string): Promise<void> {
  const response = await browserApiFetch(
    `/api/v2/courses/${encodeURIComponent(courseId)}/decks/${encodeURIComponent(deckId)}`,
    { method: "DELETE" },
  );
  if (!response.ok) {
    const body = await response.json().catch(() => undefined);
    ensureOK(response, body);
  }
}

export function exportCourseDeckUrl(courseId: string, deckId: string): string {
  return `/api/v2/courses/${encodeURIComponent(courseId)}/decks/${encodeURIComponent(deckId)}/export.pptx`;
}

export async function openCourseDeckLesson(
  courseId: string,
  deckId: string,
  autoAnalyze = true,
): Promise<OpenDeckLessonResponse> {
  const response = await browserApiFetch(
    `/api/v2/courses/${encodeURIComponent(courseId)}/decks/${encodeURIComponent(deckId)}/lesson`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ auto_analyze: autoAnalyze }),
    },
  );
  return parseJson<OpenDeckLessonResponse>(response);
}

export async function attachDeckToLesson(
  lessonId: string,
  deckId: string | null,
  slideNo = 1,
): Promise<LessonViewWithDeck> {
  const response = await browserApiFetch(`/api/v2/lessons/${encodeURIComponent(lessonId)}/deck`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ deck_id: deckId, slide_no: slideNo }),
  });
  return parseJson<LessonViewWithDeck>(response);
}
