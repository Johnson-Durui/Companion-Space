import type { SlideBlockSpec } from "@companion-space/board";
import { ensureOK } from "../../app/api";
import type { LessonEvent } from "../classroom/timeline";
import t from "../../locales/zh-CN.json";

export interface SampleTrackOption {
  id: string;
  title: string;
  subtitle?: string;
}

export interface SampleSlideEntry {
  slide_no: number;
  title: string;
  subtitle?: string;
  layout_kind?: string;
  bullets?: Array<string | { text: string; level?: number }>;
  tables?: string[];
  image_url?: string | null;
  speaker_note?: string;
  key_takeaway?: string;
  key_takeaways?: string[];
  misconceptions?: string[];
  spotlight_boxes?: Array<[number, number, number, number]>;
  slide_block_spec?: SlideBlockSpec;
}

export interface SampleSlideDeck {
  deck_id: string;
  title: string;
  slide_count: number;
  slides: SampleSlideEntry[];
}

export interface SampleMinigameSolution {
  kind?: string;
  mechanic?: string;
  correct_pairs?: Record<string, string>;
  correct_order?: string[];
  correct_buckets?: Record<string, string>;
  error_step_ids?: string[];
  error_line_id?: string;
  fix_key?: string;
  correct_answers?: Record<string, string>;
  playable_world?: Record<string, unknown>;
  praise_line?: string;
  retry_hint?: string;
  explanation?: string;
}

export interface SampleChapterStop {
  id: string;
  label: string;
  event_index: number;
}

export type Sample = {
  schema_version: 1;
  model: string;
  recorded_at: string;
  title: string;
  course: string;
  events: LessonEvent[];
  narration?: { character_id: string };
  branches: Record<string, Record<string, string[]>>;
  choice_answers?: Record<string, string>;
  recap: { summary?: string } | null;
  track?: string;
  available_tracks?: SampleTrackOption[];
  slide_deck?: SampleSlideDeck | null;
  minigame_solutions?: Record<string, SampleMinigameSolution>;
  chapters?: SampleChapterStop[];
};

export const sampleKey = ["sample-lesson"] as const;

export function sampleTrackKey(track?: string) {
  return track ? (["sample-lesson", track] as const) : sampleKey;
}

export async function fetchSample(track?: unknown): Promise<Sample | null> {
  const trackParam = typeof track === "string" && track.trim() ? track.trim() : undefined;
  const url = trackParam
    ? `/api/v2/sample-lesson?track=${encodeURIComponent(trackParam)}`
    : "/api/v2/sample-lesson";
  const res = await fetch(url);
  if (res.status === 404) return null;
  const payload = await res.json();
  ensureOK(res, payload);
  if (payload?.schema_version !== 1 || !Array.isArray(payload.events) || !payload.branches) {
    throw new Error(t.sample.unavailable);
  }
  return payload as Sample;
}
