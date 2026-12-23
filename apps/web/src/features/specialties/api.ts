import { browserApiFetch } from "@companion-space/api-client";
import type { AnswerReading } from "../../app/answer-reading";
import { ApiError, publicMessage } from "../../app/api";
import t from "../../locales/zh-CN.json";
import type { ExamItem } from "../courses/types";
import type { CourseTrackSpec } from "./specialties-helpers";

export interface TrackDetailPayload {
  track: CourseTrackSpec;
  enabled_modules: string[];
  rubrics: Array<{
    id: string;
    path: string;
    subject_id: string;
    title: string;
    is_estimate: boolean;
    max_rewrite: "none" | "sentence" | "full";
    scale: { min: number; max: number; step: number; unit: string };
    dimension_names: string[];
  }>;
  has_rule_versions: boolean;
}

export interface DictationWordItem {
  index: number;
  word: string;
  prompt: string;
  kp_id?: string | null;
  pause_ms: number;
  repeat: number;
  source_ref?: Record<string, unknown>;
}

export interface DictationUncertainChar {
  position: number;
  char: string;
  confidence: number;
}

export interface DictationGradedItem {
  index: number;
  word: string;
  written: string;
  status: "correct" | "missed" | "skipped" | "needs_confirm";
  note?: "capitals" | null;
  is_correct: boolean | null;
  needs_confirm: boolean;
  confirmed: boolean;
  confidence: number;
  uncertain_chars: DictationUncertainChar[];
  review_card_id?: string | null;
}

export interface DictationSession {
  id: string;
  course_id: string;
  status: "active" | "needs_confirm" | "graded";
  config: {
    track_id?: string | null;
    subject_id?: string | null;
    pause_ms: number;
    repeat: number;
    confirm_uncertain_chars: boolean;
    photo_grading?: boolean;
  };
  words: DictationWordItem[];
  results: DictationGradedItem[];
  created_at: string;
  updated_at: string;
}

export interface DictationGradeResult {
  id: string;
  course_id: string;
  status: "needs_confirm" | "graded";
  config: DictationSession["config"];
  total_words: number;
  correct_count: number;
  missed_count: number;
  needs_confirm_count: number;
  accuracy: number | null;
  created_review_card_ids: string[];
  results: DictationGradedItem[];
  updated_at: string;
}

export interface RecitationModelStatus {
  engine: string;
  model_id: string;
  runtime_available: boolean;
  model_installed: boolean;
  ready: boolean;
  approximate_size_mb: number;
  download_bytes: number;
  license: string;
  license_url: string;
  download_url: string;
  audio_persistence: "never";
  download_guide: {
    required: boolean;
    approximate_size_mb: number;
    license: string;
    license_url: string;
    settings_endpoint: string;
  };
}

export type RecitationTokenStatus = "matched" | "wrong" | "missing" | "unclear";

export interface RecitationAlignedToken {
  index: number;
  expected: string;
  spoken: string;
  confidence: number;
  status: RecitationTokenStatus;
}

export interface RecitationResult {
  id: string;
  course_id: string;
  title: string;
  source_text: string;
  transcript_text: string;
  alignment: RecitationAlignedToken[];
  total_tokens: number;
  evaluated_count: number;
  matched_count: number;
  wrong_count: number;
  missing_count: number;
  unclear_count: number;
  accuracy: number | null;
  stars: number;
  manual_confirmed: boolean;
  needs_manual_confirm: boolean;
  audio_persisted: false;
  min_confidence?: number;
  created_at: string;
}

export interface HomeworkCheckedItem {
  item_no: string;
  stem: string;
  type: string;
  student_answer: string;
  status: "correct" | "incorrect" | "uncertain" | "skipped" | "unreadable";
  is_correct: boolean | null;
  verifier_status: string;
  needs_revision: boolean;
  self_explanation_prompt: boolean;
  self_explanation?: string | null;
  attempt_count: number;
  answer_revealed: boolean;
  uncertain_reason?: string;
  reading?: AnswerReading | null;
  demonstration?: {
    worked_explanation: string;
    verified_answer: string;
  } | null;
}

export interface HomeworkCheckResult {
  check_id: string;
  course_id: string;
  title: string;
  summary: {
    total: number;
    correct: number;
    incorrect: number;
    uncertain: number;
  };
  items: HomeworkCheckedItem[];
  checked_at: string;
}

export interface HomeworkReviseResult {
  check_id: string;
  item_no: string;
  status: "correct" | "incorrect" | "uncertain" | "skipped" | "unreadable";
  is_correct: boolean | null;
  attempt_count: number;
  hint_stage: string;
  hint: string | null;
  answer_revealed: boolean;
  demonstration: {
    worked_explanation: string;
    verified_answer: string;
  } | null;
  self_explanation: string | null;
  degraded: boolean;
  degrade_reason: string | null;
}

export interface TeachBackPoint {
  id: string;
  text: string;
  required: boolean;
}

export interface TeachBackResult {
  topic: string;
  passed: boolean;
  coverage_ratio: number;
  covered_ids: string[];
  missing_ids: string[];
  missing_points: TeachBackPoint[];
  next_probe_point: TeachBackPoint | null;
  total_points: number;
  required_total: number;
  required_covered: number;
}

export interface RubricDimensionScore {
  id: string;
  name: string;
  weight_ratio: number;
  score: number;
  range: { low: number; high: number };
  band: string;
  is_estimate: true;
  evidence_quotes: string[];
  feedback: string;
}

export interface RubricSentenceRewrite {
  original: string;
  suggested: string;
  reason: string;
}

export interface RubricRevisionDiff {
  previous_review_id: string;
  previous_overall_mid: number;
  current_overall_mid: number;
  overall_delta: number;
  improved: boolean;
  dimension_deltas: Array<{
    dimension_id: string;
    name: string;
    previous_score: number | null;
    current_score: number;
    delta: number | null;
  }>;
  text_diff: {
    similarity: number;
    changed_ratio: number;
    added_sentences: string[];
    removed_sentences: string[];
    token_count_before: number;
    token_count_after: number;
    token_count_delta: number;
  };
}

export interface RubricReviewRecord {
  id: string;
  course_id: string;
  track_id: string | null;
  subject_id: string | null;
  mode: "essay" | "writing" | "translation" | "subjective";
  prompt_text: string;
  submission_text: string;
  revision_of_id: string | null;
  is_estimate: true;
  basis: {
    kind?: string;
    rubric_id?: string;
    rubric_path?: string;
    rubric_title?: string;
    scale?: { min: number; max: number; step: number; unit: string };
    dimensions_count?: number;
    max_rewrite?: "none" | "sentence" | "full";
    method?: string;
  };
  scores: {
    is_estimate: true;
    basis?: RubricReviewRecord["basis"];
    overall: {
      low: number;
      mid: number;
      high: number;
      unit: string;
      is_estimate: true;
    };
    dimensions: RubricDimensionScore[];
  };
  feedback: {
    max_rewrite: "none" | "sentence" | "full";
    strengths: string[];
    priority_improvements: string[];
    sentence_rewrites: RubricSentenceRewrite[];
    full_rewrite: string | null;
    coaching_rules: string[];
    revision_diff?: RubricRevisionDiff | null;
  };
  revision_diff: RubricRevisionDiff | null;
  created_at: string;
}

export interface OralExamPartSession {
  id: string;
  name: string;
  prep_s: number;
  talk_s: number;
  follow_up_s?: number | null;
  prompt_source: string;
  bank_item_id?: string | null;
  season: string;
  prompt_text: string;
  follow_ups: string[];
  source_label?: string | null;
  is_current_season?: boolean;
}

export interface OralExamTurnEntry {
  turn_index: number;
  part_id: string;
  transcript_text: string;
  duration_s: number;
  talk_limit_s: number;
  capped_by_timer: boolean;
  token_count: number;
  created_at: string;
}

export interface OralExamBandEstimate {
  is_estimate: true;
  basis: {
    kind: string;
    rubric_id: string;
    rubric_title: string;
    scale: { min: number; max: number; step: number; unit: string };
    turn_count: number;
    method: string;
  };
  overall: {
    low: number;
    mid: number;
    high: number;
    unit: string;
    is_estimate: true;
  };
  dimensions: Array<{
    id: string;
    name: string;
    weight_ratio: number;
    score: number;
    range: { low: number; high: number };
    band: string;
    is_estimate: true;
    is_rough_estimate?: boolean;
    pronunciation_note?: string | null;
    evidence_quotes: string[];
    feedback: string;
  }>;
  rewrite_demos: Array<{
    original: string;
    improved: string;
    why: string;
  }>;
  summary_advice: string;
  pronunciation_note: "rough_estimate" | "not_assessed";
  audio_persisted: false;
}

export interface OralExamSession {
  id: string;
  course_id: string;
  track_id: string | null;
  status: "active" | "completed";
  season: string | null;
  rubric_path: string | null;
  parts: OralExamPartSession[];
  transcripts: OralExamTurnEntry[];
  band_estimate: OralExamBandEstimate | null;
  pronunciation_note: "rough_estimate" | "not_assessed";
  audio_persisted: false;
  created_at: string;
  updated_at: string;
}

export interface ListeningSentenceItem {
  index: number;
  text: string;
  start_ms: number | null;
  end_ms: number | null;
}

export interface ListeningDictationResult {
  sentence_index: number;
  written: string;
  accuracy: number;
  is_exact: boolean;
  matched_count: number;
  total_tokens: number;
  missing_tokens: string[];
  extra_tokens: string[];
  checked_at: string;
}

export interface ListeningShadowingResult {
  sentence_index: number;
  transcript_text: string;
  score: number;
  is_estimate: true;
  basis: {
    kind: string;
    matched_count: number;
    total_tokens: number;
  };
  pronunciation_note: "rough_estimate";
  audio_persisted: false;
  missing_tokens: string[];
  checked_at: string;
}

export interface ListeningDrill {
  id: string;
  course_id: string;
  title: string;
  audio_material_id: string | null;
  source: string;
  speeds: number[];
  current_speed: number;
  shadowing_audio_persistence: "never";
  audio_persisted_from_mic: false;
  sentences: ListeningSentenceItem[];
  progress: {
    source_audio_url?: string | null;
    completed_indices?: number[];
    dictation_results?: Record<string, ListeningDictationResult>;
    shadowing_results?: Record<string, ListeningShadowingResult>;
    audio_material?: {
      material_id: string;
      title: string;
      filename: string;
      kind: string;
      source: string;
    } | null;
  };
  completed_count: number;
  total_sentences: number;
  latest_dictation?: ListeningDictationResult | null;
  latest_shadowing?: ListeningShadowingResult | null;
  created_at: string;
  updated_at: string;
}

export interface RetakeCandidate {
  rank: number;
  section_id: string;
  section_name: string;
  eligible: boolean;
  current_score: number;
  max_score: number;
  headroom: number;
  achievable_alone: boolean;
  needed_section_score: number | null;
  delta_needed: number | null;
  steps_needed: number | null;
  max_possible_overall: number;
  max_overall_gain: number;
  effort_factor: number;
  marginal_difficulty: number;
  roi_score: number;
}

export interface RetakeAdvisorResult {
  course_id: string;
  track_id: string | null;
  is_estimate: true;
  basis: {
    kind: string;
    aggregation_mode: string;
    score_step: number;
    window_days: number;
    requires_full_computer_test: boolean;
  };
  current_overall: number;
  target_overall: number;
  gap: number;
  target_already_met: boolean;
  eligible: boolean;
  within_window: boolean;
  window_days: number;
  days_elapsed: number | null;
  days_remaining: number | null;
  requires_full_computer_test: boolean;
  full_computer_test_completed: boolean;
  recommended_section: string | null;
  candidates: RetakeCandidate[];
}

export interface SourceClozeCard {
  id: string | null;
  course_id: string;
  card_subtype: "source_cloze";
  front: string;
  back: string;
  kp_id: string | null;
  source_ref: {
    kind: "source_cloze";
    source_label: string;
    clause_index: number;
    clause_text: string;
    segment_unit: string;
    verbatim_verified: true;
  };
  verbatim_verified: true;
  created_at: string;
}

export interface SourceClozeRejected {
  clause_index: number;
  clause_text: string;
  candidate_answer: string;
  reason: string;
  verbatim_verified: false;
}

export interface SourceClozeResult {
  course_id: string;
  track_id: string | null;
  verbatim_check: true;
  segment_unit: string;
  saved_count: number;
  accepted_count: number;
  rejected_count: number;
  cards: SourceClozeCard[];
  rejected: SourceClozeRejected[];
}

export interface SyllabusDiffRecord {
  id: string;
  course_id: string;
  old_label: string;
  new_label: string;
  diff: {
    diff_first_in_code: true;
    old_line_count: number;
    new_line_count: number;
    unchanged_count: number;
    added: string[];
    removed: string[];
    modified: Array<{ old: string; new: string; similarity: number }>;
    unified_diff: string[];
  };
  synthesis: {
    track_id?: string | null;
    added_count: number;
    removed_count: number;
    modified_count: number;
    unchanged_count: number;
    total_changes: number;
    recommended_weights: {
      new_boost: number;
      removed_weight: number;
      modified_boost: number;
    };
    matched_kps: {
      added: Array<{ kp_id: string; kp_name: string; matched_entry: string }>;
      removed: Array<{ kp_id: string; kp_name: string; matched_entry: string }>;
      modified: Array<{ kp_id: string; kp_name: string; matched_entry: string }>;
    };
    narrative_summary?: string | null;
    degraded?: boolean;
    degrade_reason?: string | null;
    applied_adjustments?: Array<{
      kp_id: string;
      kp_name: string;
      change: string;
      factor: number;
      before_weight: number;
      after_weight: number;
    }>;
  };
  applied_weights: boolean;
  adjustments?: Array<{
    kp_id: string;
    kp_name: string;
    change: string;
    factor: number;
    before_weight: number;
    after_weight: number;
  }>;
  created_at: string;
}

export interface CaseTemplateStepResult {
  order: number;
  id: string;
  block_id: string;
  label: string;
  hint: string;
  draft: string;
  completed: boolean;
}

export interface CaseTemplateResult {
  course_id: string;
  track_id: string | null;
  title: string;
  step_count: number;
  completed_steps: number;
  steps: CaseTemplateStepResult[];
  blocks: Array<{
    id: string;
    type: string;
    step_id?: string;
    order?: number;
    label?: string;
    hint?: string;
    content: string;
    completed?: boolean;
  }>;
  board_actions: Array<{
    op: string;
    id: string;
    type: string;
    content: string;
  }>;
}

export interface PrintableErrorBookItem {
  number: number;
  card_id: string;
  item_id: string;
  source_kind: string;
  item_type: string;
  kp_id?: string | null;
  kp_name?: string | null;
  stem: string;
  options?: Record<string, string> | Array<{ key: string; text: string }> | null;
  blank_space: {
    lines: number;
    min_height_mm: number;
    layout: "lined" | "grid" | "blank";
  };
  deep_link: string;
  qr_svg: string;
  qr_modules: string[];
  original_mistake?: string | null;
}

export interface PrintableErrorBookPayload {
  course_id: string;
  course_name: string;
  generated_at: string;
  print_mode: string;
  item_count: number;
  items: PrintableErrorBookItem[];
  answer_key: Array<{
    number: number;
    item_id: string;
    solution: string;
  }>;
}

export const specialtyKeys = {
  dueFollowups: ["specialties", "followups", "due"] as const,
  completedFollowups: (courseId: string) => ["specialties", courseId, "followups", "completed"] as const,
  followup: (courseId: string, id: string) => ["specialties", courseId, "followups", id] as const,
  trackDetail: (trackId: string) => ["tracks", trackId] as const,
  courseExamItems: (courseId: string) => ["specialties", courseId, "exam-items"] as const,
  dictation: (courseId: string) => ["specialties", courseId, "dictation"] as const,
  recitationStatus: (courseId: string) => ["specialties", courseId, "recitation", "status"] as const,
  recitationList: (courseId: string) => ["specialties", courseId, "recitation", "list"] as const,
  rubricGrades: (courseId: string) => ["specialties", courseId, "rubric-grade"] as const,
  oralExams: (courseId: string) => ["specialties", courseId, "oral-exam"] as const,
  listening: (courseId: string) => ["specialties", courseId, "listening"] as const,
  syllabusDiffs: (courseId: string) => ["specialties", courseId, "syllabus-diff"] as const,
  errorBookPrint: (courseId: string) => ["specialties", courseId, "error-book-print"] as const,
};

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

export type SpecialtyFollowupKind = "rubric_grading" | "oral_exam" | "listening_drill";

export interface SpecialtyFollowupEvidence {
  title: string;
  prompt: string;
  answer: string;
  evidence?: string | null;
  feedback?: string | null;
  score?: number | null;
  mode?: "essay" | "writing" | "translation" | "subjective";
  track_id?: string | null;
  subject_id?: string | null;
  rubric_path?: string | null;
}

export interface SpecialtyFollowup {
  id: string;
  course_id: string;
  kind: SpecialtyFollowupKind;
  source_id: string;
  focus_key: string;
  due_on: string;
  first: SpecialtyFollowupEvidence;
  second: SpecialtyFollowupEvidence | null;
}

function followupsPath(courseId: string, id?: string) {
  return `/api/v2/courses/${encodeURIComponent(courseId)}/specialty-followups${id ? `/${encodeURIComponent(id)}` : ""}`;
}

export function listDueSpecialtyFollowups(): Promise<{ tasks: SpecialtyFollowup[] }> {
  return request("/api/v2/specialty-followups/due");
}

type CompletedFollowup = Pick<SpecialtyFollowup, "id" | "course_id" | "kind" | "due_on"> & { title: string };

export function listCompletedFollowups(courseId: string): Promise<{ tasks: CompletedFollowup[] }> {
  return request(followupsPath(courseId));
}

export function fetchSpecialtyFollowup(courseId: string, id: string): Promise<SpecialtyFollowup> {
  return request(followupsPath(courseId, id));
}

export function scheduleSpecialtyFollowup(
  courseId: string, kind: SpecialtyFollowupKind, sourceId: string, focusKey: string,
): Promise<SpecialtyFollowup> {
  return request(followupsPath(courseId), {
    method: "POST",
    body: JSON.stringify({ kind, source_id: sourceId, focus_key: focusKey }),
  });
}

export function finishSpecialtyFollowup(courseId: string, id: string, attemptId: string): Promise<SpecialtyFollowup> {
  return request(followupsPath(courseId, id), {
    method: "PATCH",
    body: JSON.stringify({ attempt_id: attemptId }),
  });
}

export function specialtyFollowupLink(task: Pick<SpecialtyFollowup, "id" | "course_id">) {
  return `/courses/${encodeURIComponent(task.course_id)}/specialties?followup=${encodeURIComponent(task.id)}`;
}

export function fetchTrackDetail(trackId: string): Promise<TrackDetailPayload> {
  return request<TrackDetailPayload>(`/api/v2/tracks/${encodeURIComponent(trackId)}`);
}

export function listCourseExamItems(courseId: string): Promise<ExamItem[]> {
  return request<ExamItem[]>(
    `/api/v2/courses/${encodeURIComponent(courseId)}/exam-items`,
  );
}

// ---- Dictation ----
export function listDictationSessions(courseId: string): Promise<{ sessions: DictationSession[] }> {
  return request<{ sessions: DictationSession[] }>(
    `/api/v2/courses/${encodeURIComponent(courseId)}/specialties/dictation`,
  );
}

export function createDictationSession(
  courseId: string,
  payload: {
    words?: Array<string | { word: string; prompt?: string; kp_id?: string | null }>;
    limit?: number;
    pause_ms?: number;
    repeat?: number;
    track_id?: string | null;
    subject_id?: string | null;
  },
): Promise<DictationSession> {
  return request<DictationSession>(
    `/api/v2/courses/${encodeURIComponent(courseId)}/specialties/dictation`,
    { method: "POST", body: JSON.stringify(payload) },
  );
}

export function gradeDictationSession(
  courseId: string,
  sessionId: string,
  payload: {
    answers?: Array<
      | string
      | {
          index?: number;
          written: string;
          confidence?: number;
          char_confidences?: DictationUncertainChar[];
          confirmed?: boolean;
        }
    >;
    confirmations?: Record<number, string>;
    image_b64?: string | null;
    image_mime?: string | null;
    uncertain_threshold?: number;
  },
): Promise<DictationGradeResult> {
  return request<DictationGradeResult>(
    `/api/v2/courses/${encodeURIComponent(courseId)}/specialties/dictation/${encodeURIComponent(sessionId)}/grade`,
    { method: "POST", body: JSON.stringify(payload) },
  );
}

// ---- Recitation ----
export function getRecitationModelStatus(courseId: string): Promise<RecitationModelStatus> {
  return request<RecitationModelStatus>(
    `/api/v2/courses/${encodeURIComponent(courseId)}/specialties/recitation/model-status`,
  );
}

export function listRecitationResults(courseId: string): Promise<{ results: RecitationResult[] }> {
  return request<{ results: RecitationResult[] }>(
    `/api/v2/courses/${encodeURIComponent(courseId)}/specialties/recitation`,
  );
}

export function evaluateRecitation(
  courseId: string,
  payload: {
    title?: string;
    source_text: string;
    transcript_text?: string;
    segments?: Array<{ text: string; confidence: number }>;
    min_confidence?: number;
    track_id?: string | null;
    pcm16_b64?: string | null;
    sample_rate_hz?: number;
  },
): Promise<RecitationResult> {
  return request<RecitationResult>(
    `/api/v2/courses/${encodeURIComponent(courseId)}/specialties/recitation/evaluate`,
    { method: "POST", body: JSON.stringify(payload) },
  );
}

export function confirmRecitationResult(
  courseId: string,
  resultId: string,
  payload: {
    confirmed?: boolean;
    stars_override?: number;
    resolved_statuses?: Record<number, RecitationTokenStatus>;
  },
): Promise<RecitationResult> {
  return request<RecitationResult>(
    `/api/v2/courses/${encodeURIComponent(courseId)}/specialties/recitation/${encodeURIComponent(resultId)}/confirm`,
    { method: "PATCH", body: JSON.stringify(payload) },
  );
}

// ---- Homework Check & Teach-Back ----
export function submitHomeworkCheck(
  courseId: string,
  payload: {
    title?: string;
    items?: Array<{
      item_no?: string;
      stem: string;
      type?: string;
      student_answer?: string;
    }>;
    page_text?: string | null;
    image_b64?: string | null;
    image_mime?: string | null;
  },
): Promise<HomeworkCheckResult> {
  return request<HomeworkCheckResult>(
    `/api/v2/courses/${encodeURIComponent(courseId)}/specialties/homework-check/check`,
    { method: "POST", body: JSON.stringify(payload) },
  );
}

export function reviseHomeworkItem(
  courseId: string,
  payload: {
    check_id: string;
    item_no: string;
    revised_answer?: string | null;
    self_explanation?: string | null;
    skip_self_explanation?: boolean;
    request_hint?: boolean;
  },
): Promise<HomeworkReviseResult> {
  return request<HomeworkReviseResult>(
    `/api/v2/courses/${encodeURIComponent(courseId)}/specialties/homework-check/revise`,
    { method: "POST", body: JSON.stringify(payload) },
  );
}

export function submitTeachBack(
  courseId: string,
  payload: {
    topic: string;
    key_points: Array<string | { id?: string; text: string; required?: boolean }>;
    student_explanation: string;
  },
): Promise<TeachBackResult> {
  return request<TeachBackResult>(
    `/api/v2/courses/${encodeURIComponent(courseId)}/specialties/homework-check/teach-back`,
    { method: "POST", body: JSON.stringify(payload) },
  );
}

// ---- Rubric Grading ----
export function listRubricGrades(
  courseId: string,
  mode?: "essay" | "writing" | "translation" | "subjective",
): Promise<{ reviews: RubricReviewRecord[] }> {
  const qs = mode ? `?mode=${encodeURIComponent(mode)}` : "";
  return request<{ reviews: RubricReviewRecord[] }>(
    `/api/v2/courses/${encodeURIComponent(courseId)}/specialties/rubric-grade${qs}`,
  );
}

export function submitRubricGrade(
  courseId: string,
  payload: {
    submission_text: string;
    prompt_text?: string;
    mode?: "essay" | "writing" | "translation" | "subjective";
    track_id?: string | null;
    subject_id?: string | null;
    rubric_path?: string | null;
    revision_of_id?: string | null;
  },
): Promise<RubricReviewRecord> {
  return request<RubricReviewRecord>(
    `/api/v2/courses/${encodeURIComponent(courseId)}/specialties/rubric-grade`,
    { method: "POST", body: JSON.stringify(payload) },
  );
}

// ---- Oral Exam ----
export function listOralExamSessions(courseId: string): Promise<{ sessions: OralExamSession[] }> {
  return request<{ sessions: OralExamSession[] }>(
    `/api/v2/courses/${encodeURIComponent(courseId)}/specialties/oral-exam`,
  );
}

export function startOralExam(
  courseId: string,
  payload: {
    track_id?: string | null;
    season?: string | null;
    custom_prompts?: Record<string, string>;
    repeat_of_session_id?: string;
    repeat_part_id?: string;
  },
): Promise<OralExamSession> {
  return request<OralExamSession>(
    `/api/v2/courses/${encodeURIComponent(courseId)}/specialties/oral-exam/start`,
    { method: "POST", body: JSON.stringify(payload) },
  );
}

export function transcribeOralExam(courseId: string, pcm16B64: string): Promise<{ transcript_text: string }> {
  return request(`/api/v2/courses/${encodeURIComponent(courseId)}/specialties/oral-exam/transcribe`, {
    method: "POST",
    body: JSON.stringify({ pcm16_b64: pcm16B64 }),
  });
}

export function submitOralExamTurn(
  courseId: string,
  sessionId: string,
  payload: {
    part_id: string;
    transcript_text?: string;
    duration_s?: number;
    timed_out?: boolean;
    pcm16_b64?: string | null;
    sample_rate_hz?: number;
  },
): Promise<OralExamSession> {
  return request<OralExamSession>(
    `/api/v2/courses/${encodeURIComponent(courseId)}/specialties/oral-exam/${encodeURIComponent(sessionId)}/turn`,
    { method: "POST", body: JSON.stringify(payload) },
  );
}

export function finishOralExam(courseId: string, sessionId: string): Promise<OralExamSession> {
  return request<OralExamSession>(
    `/api/v2/courses/${encodeURIComponent(courseId)}/specialties/oral-exam/${encodeURIComponent(sessionId)}/finish`,
    { method: "POST", body: "{}" },
  );
}

// ---- Listening Drill ----
export function listListeningDrills(courseId: string, drillId?: string): Promise<{ drills: ListeningDrill[] }> {
  const selection = drillId ? `?drill_id=${encodeURIComponent(drillId)}` : "";
  return request<{ drills: ListeningDrill[] }>(
    `/api/v2/courses/${encodeURIComponent(courseId)}/specialties/listening${selection}`,
  );
}

export function createListeningDrill(
  courseId: string,
  payload: {
    title?: string;
    transcript_text?: string;
    sentences?: Array<string | { text: string; start_ms?: number | null; end_ms?: number | null }>;
    audio_material_id?: string | null;
    track_id?: string | null;
  },
): Promise<ListeningDrill> {
  return request<ListeningDrill>(
    `/api/v2/courses/${encodeURIComponent(courseId)}/specialties/listening`,
    { method: "POST", body: JSON.stringify(payload) },
  );
}

export function updateListeningProgress(
  courseId: string,
  drillId: string,
  payload: {
    sentence_index?: number;
    playback_speed?: number;
    dictation_text?: string;
    shadowing_transcript?: string;
    mark_completed?: boolean;
    pcm16_b64?: string | null;
    sample_rate_hz?: number;
  },
): Promise<ListeningDrill> {
  return request<ListeningDrill>(
    `/api/v2/courses/${encodeURIComponent(courseId)}/specialties/listening/${encodeURIComponent(drillId)}/progress`,
    { method: "PATCH", body: JSON.stringify(payload) },
  );
}

// ---- Retake Advisor ----
export function analyzeRetakeAdvisor(
  courseId: string,
  payload: {
    current_scores: Record<string, number>;
    target_overall: number;
    exam_date?: string | null;
    section_efforts?: Record<string, number>;
    full_computer_test_completed?: boolean;
    window_days?: number;
    score_step?: number;
    track_id?: string | null;
  },
): Promise<RetakeAdvisorResult> {
  return request<RetakeAdvisorResult>(
    `/api/v2/courses/${encodeURIComponent(courseId)}/specialties/retake-advisor`,
    { method: "POST", body: JSON.stringify(payload) },
  );
}

// ---- Source Cloze ----
export function generateSourceCloze(
  courseId: string,
  payload: {
    source_text?: string;
    candidates?: Array<{
      clause_index?: number;
      clause_text: string;
      answer: string;
      cloze_prompt?: string | null;
      kp_id?: string | null;
      label?: string | null;
    }>;
    keywords?: string[];
    source_label?: string;
    kp_id?: string | null;
    segment_unit?: "article" | "paragraph" | "sentence" | "stanza" | null;
    track_id?: string | null;
    save_cards?: boolean;
  },
): Promise<SourceClozeResult> {
  return request<SourceClozeResult>(
    `/api/v2/courses/${encodeURIComponent(courseId)}/specialties/source-cloze`,
    { method: "POST", body: JSON.stringify(payload) },
  );
}

// ---- Syllabus Diff ----
export function listSyllabusDiffs(courseId: string): Promise<{ diffs: SyllabusDiffRecord[] }> {
  return request<{ diffs: SyllabusDiffRecord[] }>(
    `/api/v2/courses/${encodeURIComponent(courseId)}/specialties/syllabus-diff`,
  );
}

export function createSyllabusDiff(
  courseId: string,
  payload: {
    old_text: string;
    new_text: string;
    old_label?: string;
    new_label?: string;
    track_id?: string | null;
    use_llm_summary?: boolean;
  },
): Promise<SyllabusDiffRecord> {
  return request<SyllabusDiffRecord>(
    `/api/v2/courses/${encodeURIComponent(courseId)}/specialties/syllabus-diff`,
    { method: "POST", body: JSON.stringify(payload) },
  );
}

export function applySyllabusDiffWeights(
  courseId: string,
  diffId: string,
  payload: {
    kp_actions?: Array<{ kp_id: string; change: "added" | "removed" | "modified" }>;
    new_boost?: number;
    removed_weight?: number;
    modified_boost?: number;
    track_id?: string | null;
  } = {},
): Promise<SyllabusDiffRecord> {
  return request<SyllabusDiffRecord>(
    `/api/v2/courses/${encodeURIComponent(courseId)}/specialties/syllabus-diff/${encodeURIComponent(diffId)}/apply-weights`,
    { method: "POST", body: JSON.stringify(payload) },
  );
}

// ---- Case Template ----
export function buildCaseTemplate(
  courseId: string,
  payload: {
    title?: string;
    case_text?: string;
    step_inputs?: Record<string, string>;
    track_id?: string | null;
  },
): Promise<CaseTemplateResult> {
  return request<CaseTemplateResult>(
    `/api/v2/courses/${encodeURIComponent(courseId)}/specialties/case-template`,
    { method: "POST", body: JSON.stringify(payload) },
  );
}

// ---- Printable Error Book ----
export function getPrintableErrorBook(
  courseId: string,
  params?: {
    kp_id?: string;
    since?: string;
    include_archived?: boolean;
    include_dictation?: boolean;
    limit?: number;
  },
): Promise<PrintableErrorBookPayload> {
  const qs = new URLSearchParams();
  if (params?.kp_id) qs.set("kp_id", params.kp_id);
  if (params?.since) qs.set("since", params.since);
  if (params?.include_archived !== undefined) {
    qs.set("include_archived", params.include_archived ? "true" : "false");
  }
  if (params?.include_dictation !== undefined) {
    qs.set("include_dictation", params.include_dictation ? "true" : "false");
  }
  if (params?.limit !== undefined) qs.set("limit", String(params.limit));
  const suffix = qs.toString() ? `?${qs.toString()}` : "";
  return request<PrintableErrorBookPayload>(
    `/api/v2/courses/${encodeURIComponent(courseId)}/specialties/error-book-print${suffix}`,
  );
}
