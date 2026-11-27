import { browserApiFetch } from "@companion-space/api-client";
import { ApiError, publicMessage } from "../../app/api";
import t from "../../locales/zh-CN.json";
import type { AudienceThemeBand } from "../../styles/tutor-themes";
import type { CourseDashboard } from "../courses/types";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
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

export interface TrackVariant {
  id: string;
  name: string;
  description?: string | null;
  regions?: string[] | null;
  verified?: boolean | null;
}

export interface TrackSubject {
  id: string;
  name: string;
  full_score: number;
  score_step?: number | null;
  optional?: boolean;
  note?: string | null;
}

export interface TrackCalendarDate {
  date: string;
  end_date?: string | null;
  what: string;
  region?: string | null;
  verified: boolean;
  source?: string | null;
}

export interface TrackCalendar {
  kind: "school_term" | "fixed_annual" | "fixed_biannual" | "rolling";
  next_cycle_hint?: string | null;
  known_dates: TrackCalendarDate[];
}

export interface TrackUiExperience {
  gamification_default?: boolean;
  show_streak_breaks?: boolean;
  weekly_goal_days_default?: number;
  voice_first?: boolean;
  read_aloud_default?: boolean;
  pomodoro_work_minutes?: number;
  pomodoro_break_minutes?: number;
  sprint_window_days?: number | null;
  peer_leaderboard_default?: boolean;
}

export interface TrackSummary {
  id: string;
  name: string;
  subtitle?: string | null;
  description?: string | null;
  theme_band: AudienceThemeBand;
  learner_level: "primary" | "junior" | "senior" | "undergrad" | "postgrad_exam";
  grades?: number[] | null;
  variants?: TrackVariant[] | null;
  subjects: TrackSubject[];
  calendar: TrackCalendar;
  modules: string[];
  interview_slots: string[];
  session_minutes_default: number;
  micro_check_minutes: number;
  suggested_tutors: string[];
  ui_experience?: TrackUiExperience | null;
  copy: Record<string, string>;
}

export interface TrackListResponse {
  tracks: TrackSummary[];
}

export interface SchoolExamItem {
  name: string;
  date: string;
}

export interface SprintChecklistItem {
  order: number;
  kind: "due_review" | "mistake_redo" | "timed_practice" | "short_lesson";
  mode: string;
  target_route: string;
  count: number;
  est_minutes: number;
  available: boolean;
  requires_reserved_paper?: boolean;
  has_reserved_paper?: boolean;
  kp_id?: string | null;
  kp_name?: string | null;
  plan_item_id?: string | null;
}

export interface RecitationProgress {
  today_recited_count: number;
  recite_target: number;
  total_flashcards: number;
  completed: boolean;
}

export interface SprintChecklistResponse {
  course_id: string;
  eligible: boolean;
  sprint_mode: boolean;
  exam_date: string | null;
  effective_target_date: string | null;
  effective_target_name: string | null;
  is_school_exam_target: boolean;
  days_left: number | null;
  final_review_only: boolean;
  exam_eve_checklist: boolean;
  hide_gamification: boolean;
  items: SprintChecklistItem[];
  recitation: RecitationProgress;
}

export interface RescheduleResponse {
  enrollment: Record<string, unknown>;
  plan: Record<string, unknown>;
  effective_target_date: string | null;
  effective_target_name: string | null;
  effective_remaining_days: number | null;
  sprint_eligible: boolean;
}

export type ExtendedCourseDashboard = CourseDashboard & {
  track_id?: string | null;
  subject_id?: string | null;
  next_school_exam_name?: string | null;
  next_school_exam_date?: string | null;
  next_school_exam_days?: number | null;
  effective_target_date?: string | null;
  effective_target_name?: string | null;
  effective_remaining_days?: number | null;
  sprint_eligible?: boolean;
  sprint_mode?: boolean;
  hide_gamification?: boolean;
  exam_eve_checklist?: boolean;
};

export type QuestionSourceKind =
  | "past_paper"
  | "practice_exam"
  | "practice"
  | "homework"
  | "error_set"
  | "own_exam";

export type PaperErrorTag =
  | "concept"
  | "calculation"
  | "reading"
  | "method"
  | "careless"
  | "time";

export type RuleVersionStatus = "current" | "superseded" | "unknown";

export interface ReportPaperWeight {
  paper_id?: string;
  id?: string;
  name: string;
  source_kind?: string;
  year?: number | null;
  sitting?: string | null;
  region?: string | null;
  paper_variant?: string | null;
  set_no?: string | null;
  recency_factor: number;
  region_factor: number;
  breakpoint_factor: number;
  effective_weight?: number;
  weight?: number;
  item_count?: number;
  included_in_weights?: boolean;
}

export interface ReportKpEntry {
  kp_id: string;
  name: string;
  weight: number;
  score_share?: number;
  mastery?: number;
  trend?: string;
  n_items?: number;
  slope?: number;
}

export interface ReportImprovementItem {
  kp_id: string;
  kp_name?: string;
  name?: string;
  weight: number;
  mastery: number;
  leverage?: number;
  gain?: number;
  status?: string;
  trend?: string;
}

export interface ReportNovelPattern {
  kp_id?: string;
  kp_name?: string;
  novel_types?: string[];
  weight?: number;
  label?: string;
  count?: number;
  detail?: string;
}

export interface AnalysisReport {
  course_id: string;
  track_id?: string | null;
  subject_id?: string | null;
  weighting_mode?: "legacy" | "track";
  has_past_papers?: boolean;
  stale_papers?: boolean;
  latest_year?: number | null;
  prior_share: number;
  past_paper_share?: number;
  summary_text?: string | null;
  summary_metadata?: Record<string, unknown>;
  formula?: {
    expression?: string;
    half_life?: number;
    unit?: string;
    anchor?: string | number | null;
    prior_share?: number;
  } | null;
  papers: ReportPaperWeight[];
  top_kps: ReportKpEntry[];
  rising_kps: ReportKpEntry[];
  falling_kps: ReportKpEntry[];
  novel_patterns: ReportNovelPattern[];
  notes?: Array<{ kind: string; text: string }>;
  breakpoint_notes?: Array<Record<string, unknown>>;
  region_notes?: Array<Record<string, unknown>>;
  improvement_list: ReportImprovementItem[];
  version_gate?: {
    enabled: boolean;
    superseded_count: number;
    unknown_count: number;
    items: VersionGateItem[];
  } | null;
}

export interface ImportQuestionsResult {
  paper_id?: string;
  material_id?: string;
  source_kind?: QuestionSourceKind;
  added_count?: number;
  reused_count?: number;
  items_count?: number;
  newly_mapped_count?: number;
  reused_mappings_count?: number;
  item_count?: number;
  cache_hit?: boolean;
  cached?: boolean;
  content_hash?: string;
}

export interface OralBankItem {
  id: string;
  season: string;
  part: string;
  prompt_text?: string;
  prompt?: string;
  topic?: string | null;
  is_current_season?: boolean;
}

export interface OralBankResponse {
  current_season?: string | null;
  items: OralBankItem[];
}

export interface PracticeSummaryInsight {
  title: string;
  detail?: string;
  description?: string;
  cited_item_ids?: string[];
  item_ids?: string[];
}

export interface PracticeSummary {
  id: string;
  created_at?: string;
  item_count?: number;
  accuracy?: number | null;
  stats?: {
    total_items?: number;
    covered_kps?: Array<{ kp_id: string; kp_name?: string; name?: string; item_count?: number }>;
    uncovered_kps?: Array<{ kp_id: string; kp_name?: string; name?: string }>;
    accuracy?: { accuracy_rate?: number | null };
  };
  summary?: {
    overview?: string;
    methods?: PracticeSummaryInsight[];
    error_traps?: PracticeSummaryInsight[];
  };
  covered_kps?: Array<{ kp_id: string; name?: string; kp_name?: string; count?: number }>;
  uncovered_kps?: Array<{ kp_id: string; name?: string; kp_name?: string; weight?: number }>;
  methods?: PracticeSummaryInsight[];
  error_traps?: PracticeSummaryInsight[];
  traps?: PracticeSummaryInsight[];
}

export interface VisionOption {
  connection_id: string;
  label: string;
  provider?: string;
  model?: string | null;
  is_local?: boolean;
}

export interface VisionOptionsPayload {
  default_vision?: VisionOption | null;
  local_connections?: VisionOption[];
  local_options?: VisionOption[];
}

export interface PaperReviewItem {
  id: string;
  item_id?: string;
  item_no?: string;
  no?: string;
  stem?: string | null;
  score?: number | null;
  earned_score?: number | null;
  max_score?: number | null;
  is_correct: boolean;
  verifier_status: "verified" | "unverified" | "disputed" | string;
  student_confirmed: boolean;
  self_explanation?: string | null;
  error_category?: PaperErrorTag | null;
  error_tag?: PaperErrorTag | null;
  suggested_error_category?: PaperErrorTag | null;
  suggested_error_tag?: PaperErrorTag | null;
  kp_name?: string | null;
}

export interface PaperReview {
  id: string;
  title: string;
  created_at?: string;
  provider_label?: string | null;
  mask_header?: boolean;
  status?: string;
  item_count?: number;
  confirmed_count?: number;
  items?: PaperReviewItem[];
}

export interface PaperReviewListPayload {
  reviews: PaperReview[];
  vision_options: VisionOptionsPayload | null;
}

export interface VersionGateItem {
  item_id?: string;
  id?: string;
  no?: string;
  stem?: string | null;
  paper_name?: string | null;
  rule_status?: RuleVersionStatus;
  new_rule_status?: RuleVersionStatus;
  previous_rule_status?: RuleVersionStatus;
  matched_rule?: string | null;
  replaced_by?: string | null;
  rule_refs?: Array<{ name?: string; matched_label?: string; replaced_by?: string | null; status?: string }>;
  note?: string | null;
  verified?: boolean;
}

export interface VersionGateResult {
  course_id?: string;
  enabled?: boolean;
  version_gate_enabled?: boolean;
  counts?: { current?: number; superseded?: number; unknown?: number };
  superseded_count?: number;
  unknown_count?: number;
  current_count?: number;
  items?: VersionGateItem[];
  outcomes?: VersionGateItem[];
}

export interface OptionalFestivalData {
  id: string;
  kind?: string;
  name: string;
  ui_badge?: string;
  ambient_effect?: string;
  message?: string;
}

export interface OptionalFocusGrowthData {
  title: string;
  visual_kind: string;
  focus_blocks: number;
  stage: number;
  stages?: Array<{ stage: number; min_focus_blocks: number; label: string; caption?: string }>;
}

export const trackKeys = {
  all: ["tracks"] as const,
  one: (id: string) => ["tracks", id] as const,
};

export const sprintKeys = {
  one: (courseId: string) => ["courses", courseId, "sprint"] as const,
};

export const analysisG2Keys = {
  report: (courseId: string) => ["courses", courseId, "analysis-report"] as const,
  oralBank: (courseId: string) => ["courses", courseId, "oral-bank"] as const,
  practiceSummaries: (courseId: string) => ["courses", courseId, "practice-summaries"] as const,
  paperReviews: (courseId: string) => ["courses", courseId, "paper-reviews"] as const,
  paperReview: (courseId: string, reviewId: string) =>
    ["courses", courseId, "paper-reviews", reviewId] as const,
  versionGate: (courseId: string) => ["courses", courseId, "version-gate"] as const,
};

export const listTracks = async (): Promise<TrackSummary[]> => {
  const data = await request<TrackListResponse>("/api/v2/tracks");
  return data.tracks ?? [];
};

export const getTrack = (trackId: string) =>
  request<{ track: TrackSummary; enabled_modules: string[] }>(`/api/v2/tracks/${encodeURIComponent(trackId)}`);

export const getCourseSprint = (courseId: string) =>
  request<SprintChecklistResponse>(`/api/v2/courses/${encodeURIComponent(courseId)}/sprint`);

export const toggleCourseSprint = (courseId: string, enabled?: boolean) =>
  request<SprintChecklistResponse>(`/api/v2/courses/${encodeURIComponent(courseId)}/sprint/toggle`, {
    method: "POST",
    body: JSON.stringify(enabled === undefined ? {} : { enabled }),
  });

export const rescheduleCourse = (
  courseId: string,
  body: { exam_date?: string | null; school_exams?: SchoolExamItem[] },
) =>
  request<RescheduleResponse>(`/api/v2/courses/${encodeURIComponent(courseId)}/reschedule`, {
    method: "POST",
    body: JSON.stringify(body),
  });

export const courseCalendarIcsUrl = (courseId: string) =>
  `/api/v2/courses/${encodeURIComponent(courseId)}/calendar.ics`;

export const getAnalysisReport = (courseId: string) =>
  request<AnalysisReport>(`/api/v2/courses/${encodeURIComponent(courseId)}/analysis-report`);

export const importQuestions = (
  courseId: string,
  payload: {
    source_kind: QuestionSourceKind;
    title: string;
    content?: string;
    file?: File | null;
    year?: number | null;
    sitting?: string | null;
    region?: string | null;
    paper_variant?: string | null;
    set_no?: string | null;
  },
) => {
  const path = `/api/v2/courses/${encodeURIComponent(courseId)}/import-questions`;
  if (payload.file) {
    const form = new FormData();
    form.append("file", payload.file);
    form.append(
      "metadata",
      JSON.stringify({
        source_kind: payload.source_kind,
        exam_name: payload.title,
        year: payload.year ?? null,
        sitting: payload.sitting || null,
        region: payload.region || null,
        paper_variant: payload.paper_variant || null,
        set_no: payload.set_no || null,
      }),
    );
    return request<ImportQuestionsResult>(path, { method: "POST", body: form });
  }
  return request<ImportQuestionsResult>(path, {
    method: "POST",
    body: JSON.stringify({
      filename: `${payload.title.replace(/[^\w.-]+/g, "_") || "questions"}.md`,
      source_kind: payload.source_kind,
      exam_name: payload.title,
      content: payload.content ?? "",
      year: payload.year ?? null,
      sitting: payload.sitting || null,
      region: payload.region || null,
      paper_variant: payload.paper_variant || null,
      set_no: payload.set_no || null,
      confirm_metadata: true,
    }),
  });
};

export const listOralBank = (courseId: string, currentOnly = false) =>
  request<OralBankResponse>(
    `/api/v2/courses/${encodeURIComponent(courseId)}/oral-bank?prioritize_current_season=${currentOnly ? "true" : "false"}`,
  );

export const importOralBank = (
  courseId: string,
  body: { season?: string; part?: string; prompts: string[] },
) =>
  request<{ imported: number; items: OralBankItem[] }>(
    `/api/v2/courses/${encodeURIComponent(courseId)}/oral-bank`,
    {
      method: "POST",
      body: JSON.stringify({
        raw_text: body.prompts.join("\n"),
        season: body.season || null,
        default_part: body.part || "p1",
      }),
    },
  );

export const listPracticeSummaries = (courseId: string) =>
  request<PracticeSummary[]>(`/api/v2/courses/${encodeURIComponent(courseId)}/practice-summaries`);

export const createPracticeSummary = (courseId: string) =>
  request<PracticeSummary>(`/api/v2/courses/${encodeURIComponent(courseId)}/practice-summaries`, {
    method: "POST",
    body: JSON.stringify({}),
  });

export const listPaperReviews = async (courseId: string): Promise<PaperReviewListPayload> => {
  const data = await request<PaperReview[] | { reviews?: PaperReview[]; vision_options?: VisionOptionsPayload | null }>(
    `/api/v2/courses/${encodeURIComponent(courseId)}/paper-reviews`,
  );
  if (Array.isArray(data)) {
    return { reviews: data, vision_options: null };
  }
  return {
    reviews: data?.reviews ?? [],
    vision_options: data?.vision_options ?? null,
  };
};

export const getPaperReview = (courseId: string, reviewId: string) =>
  request<PaperReview>(
    `/api/v2/courses/${encodeURIComponent(courseId)}/paper-reviews/${encodeURIComponent(reviewId)}`,
  );

export const uploadPaperReview = (
  courseId: string,
  payload: {
    title: string;
    file?: File | null;
    content?: string;
    vision_connection_id?: string | null;
    vision_model?: string | null;
    mask_header?: boolean;
  },
) => {
  const path = `/api/v2/courses/${encodeURIComponent(courseId)}/paper-reviews`;
  if (payload.file) {
    const form = new FormData();
    form.append("file", payload.file);
    form.append("title", payload.title);
    if (payload.content?.trim()) form.append("text_content", payload.content.trim());
    if (payload.vision_connection_id) form.append("vision_connection_id", payload.vision_connection_id);
    if (payload.vision_model) form.append("vision_model", payload.vision_model);
    form.append("mask_header", String(Boolean(payload.mask_header)));
    return request<PaperReview>(path, { method: "POST", body: form });
  }
  return request<PaperReview>(path, {
    method: "POST",
    body: JSON.stringify({
      title: payload.title,
      text_content: payload.content ?? "",
      vision_connection_id: payload.vision_connection_id ?? null,
      vision_model: payload.vision_model ?? null,
      mask_header: Boolean(payload.mask_header),
    }),
  });
};

export const confirmPaperReview = async (
  courseId: string,
  reviewId: string,
  items: Array<{
    item_id: string;
    score?: number | null;
    earned_score?: number | null;
    is_correct: boolean;
    student_confirmed: boolean;
    self_explanation?: string | null;
    error_category?: PaperErrorTag | null;
  }>,
): Promise<PaperReview> => {
  const res = await request<PaperReview | { review?: PaperReview }>(
    `/api/v2/courses/${encodeURIComponent(courseId)}/paper-reviews/${encodeURIComponent(reviewId)}/confirm`,
    {
      method: "PATCH",
      body: JSON.stringify({ items }),
    },
  );
  if (res && "review" in res && res.review) {
    return res.review;
  }
  return res as PaperReview;
};

export const checkVersionGate = (courseId: string) =>
  request<VersionGateResult>(
    `/api/v2/courses/${encodeURIComponent(courseId)}/version-gate/check`,
    { method: "POST", body: JSON.stringify({}) },
  );

export const reverifyVersionGate = (courseId: string, currentRuleText?: string) =>
  request<VersionGateResult>(
    `/api/v2/courses/${encodeURIComponent(courseId)}/version-gate/reverify`,
    {
      method: "POST",
      body: JSON.stringify(currentRuleText ? { current_rule_text: currentRuleText } : {}),
    },
  );

export async function fetchOptionalFreshStart(): Promise<OptionalFestivalData | null> {
  try {
    const response = await browserApiFetch("/api/v2/rewards/fresh-start");
    if (!response.ok) return null;
    const data = (await response.json()) as
      | {
          is_fresh_start?: boolean;
          cards?: Array<{
            id: string;
            kind?: string;
            title?: string;
            name?: string;
            message?: string;
            ui_badge?: string;
            ambient_effect?: string;
          }>;
          active?: boolean;
          event?: OptionalFestivalData | null;
        }
      | OptionalFestivalData
      | null;
    if (!data) return null;
    if ("is_fresh_start" in data) {
      if (!data.is_fresh_start || !data.cards?.length) return null;
      const card = data.cards[0];
      return {
        id: card.id,
        kind: card.kind ?? "fresh_start",
        name: card.title ?? card.name ?? "",
        message: card.message,
        ui_badge: card.ui_badge,
        ambient_effect: card.ambient_effect,
      };
    }
    if ("event" in data) return data.event ?? null;
    if ("id" in data && "name" in data) return data;
    return null;
  } catch {
    return null;
  }
}

export async function fetchOptionalFocusGrowth(tutorId?: string): Promise<OptionalFocusGrowthData | null> {
  try {
    const response = await browserApiFetch("/api/v2/rewards/state");
    if (!response.ok) return null;
    const data = (await response.json()) as {
      focus_blocks?: number;
      focus_growth?: OptionalFocusGrowthData | null;
      gamification_enabled?: boolean;
    };
    if (data.focus_growth) return data.focus_growth;
    if (typeof data.focus_blocks === "number" && tutorId) {
      return {
        title: t.focus.growthTitle,
        visual_kind: "star_orbit",
        focus_blocks: data.focus_blocks,
        stage: Math.min(5, Math.max(1, Math.floor(data.focus_blocks / 3) + 1)),
      };
    }
    return null;
  } catch {
    return null;
  }
}
