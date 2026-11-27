export type SpecialtyTabId =
  | "dictation"
  | "recitation"
  | "homework_check"
  | "rubric_grading"
  | "error_book_print"
  | "oral_exam"
  | "listening_drill"
  | "retake_advisor"
  | "cbt_exam"
  | "source_cloze"
  | "syllabus_diff"
  | "case_template";

export const ALL_SPECIALTY_TABS: readonly SpecialtyTabId[] = [
  "dictation",
  "recitation",
  "homework_check",
  "rubric_grading",
  "error_book_print",
  "oral_exam",
  "listening_drill",
  "retake_advisor",
  "cbt_exam",
  "source_cloze",
  "syllabus_diff",
  "case_template",
] as const;

export interface TrackOralPartConfig {
  id: string;
  name?: string | null;
  prep_s: number;
  talk_s: number;
  follow_up_s?: number | null;
}

export interface TrackCaseStepConfig {
  id: string;
  label: string;
  hint?: string | null;
}

export interface TrackModulesSubset {
  dictation?: { pause_ms: number; repeat: number; photo_grading?: boolean; confirm_uncertain_chars?: boolean } | null;
  recitation?: { min_confidence: number; local_asr_required?: boolean } | null;
  rubric_grading?: { rubric?: string | null; by_subject?: Record<string, string> | null; max_rewrite: "none" | "sentence" | "full" } | null;
  oral_exam?: { parts: TrackOralPartConfig[]; rubric: string; pronunciation_disclaimer?: boolean } | null;
  listening_drill?: { speeds: number[]; sentence_split: boolean; dictation_mode?: boolean } | null;
  retake_advisor?: { window_days: number; score_step?: number | null; eligible_sections?: string[] | null; requires_full_computer_test?: boolean } | null;
  source_cloze?: { verbatim_check: true; segment_unit?: string | null } | null;
  syllabus_diff?: { new_boost: number; removed_weight: number; modified_boost?: number | null } | null;
  case_template?: { steps: Array<string | TrackCaseStepConfig> } | null;
  school_calendar?: { supports_custom_exams?: boolean; replan_on_date_change?: boolean } | null;
}

export interface CourseTrackSpec {
  id: string;
  name: string;
  theme_band?: "primary" | "teen" | "adult";
  exam?: {
    full_score: number;
    score_unit: string;
    sections: Array<{ id: string; name: string; minutes: number; full_score?: number | null }>;
  };
  subjects?: Array<{ id: string; name: string; full_score: number; score_step?: number | null; rubric?: string | null }>;
  modules?: TrackModulesSubset | null;
}

/**
 * Dynamically resolve visible specialty capability tabs strictly from `track.modules` (G-I1).
 * Never branches on track IDs or reserved exam names!
 * Falls back to ALL tools when a course has no assigned track so every capability stays accessible.
 */
export function resolveSpecialtyTabs(
  modules: TrackModulesSubset | null | undefined,
  enabledModuleIds?: string[] | null,
): SpecialtyTabId[] {
  const keys = new Set<string>();
  if (modules) {
    for (const [key, val] of Object.entries(modules)) {
      if (val !== null && val !== undefined) {
        keys.add(key);
      }
    }
  }
  if (enabledModuleIds) {
    for (const id of enabledModuleIds) {
      if (id) keys.add(id);
    }
  }

  if (keys.size === 0) {
    return [...ALL_SPECIALTY_TABS];
  }

  const tabs: SpecialtyTabId[] = [];
  const push = (id: SpecialtyTabId) => {
    if (!tabs.includes(id)) tabs.push(id);
  };

  if (keys.has("dictation")) push("dictation");
  if (keys.has("recitation")) push("recitation");
  if (keys.has("dictation") || keys.has("recitation") || keys.has("school_calendar")) {
    push("homework_check");
  }
  if (keys.has("rubric_grading")) push("rubric_grading");
  // Printable error book is useful across every course with missed items.
  push("error_book_print");
  if (keys.has("oral_exam")) push("oral_exam");
  if (keys.has("listening_drill")) push("listening_drill");
  if (keys.has("retake_advisor")) push("retake_advisor");
  if (keys.has("oral_exam") || keys.has("listening_drill") || keys.has("retake_advisor") || keys.has("rubric_grading")) {
    push("cbt_exam");
  }
  if (keys.has("source_cloze")) push("source_cloze");
  if (keys.has("syllabus_diff")) push("syllabus_diff");
  if (keys.has("case_template")) push("case_template");

  return tabs.length > 0 ? tabs : [...ALL_SPECIALTY_TABS];
}

export function formatCountdownSeconds(seconds: number): string {
  const safe = Math.max(0, Math.floor(seconds));
  const mins = Math.floor(safe / 60);
  const secs = safe % 60;
  return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
}

export function normalizeCaseSteps(
  steps: Array<string | TrackCaseStepConfig> | null | undefined,
): TrackCaseStepConfig[] {
  if (!steps || steps.length === 0) {
    return [
      { id: "step_1", label: "1" },
      { id: "step_2", label: "2" },
      { id: "step_3", label: "3" },
      { id: "step_4", label: "4" },
    ];
  }
  return steps.map((entry, idx) =>
    typeof entry === "string"
      ? { id: `step_${idx + 1}`, label: entry }
      : { id: entry.id || `step_${idx + 1}`, label: entry.label, hint: entry.hint ?? null },
  );
}

/**
 * Render an SVG string safely as a data URL for `<img>` or validate strict inline SVG.
 * Only accepts self-contained `<svg ...>...</svg>` without `<script>` or event handlers.
 */
export function isSafeQrSvg(svg: string | null | undefined): boolean {
  if (!svg) return false;
  const trimmed = svg.trim();
  if (!trimmed.startsWith("<svg") || !trimmed.endsWith("</svg>")) return false;
  if (/<script\b|on[a-z]+\s*=|javascript:/i.test(trimmed)) return false;
  return true;
}

export function encodeSvgToDataUrl(svg: string): string {
  return `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`;
}

export function fileToBase64(file: File): Promise<{ base64: string; mime: string }> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const raw = typeof reader.result === "string" ? reader.result : "";
      const comma = raw.indexOf(",");
      const base64 = comma >= 0 ? raw.slice(comma + 1) : raw;
      resolve({ base64, mime: file.type || "image/jpeg" });
    };
    reader.onerror = () => reject(new Error("file_read_failed"));
    reader.readAsDataURL(file);
  });
}

export interface CbtQuestion {
  id: string;
  no: string;
  type: string;
  stem: string;
  options: Array<{ key: string; text: string }>;
}

export function buildCbtQuestionsFromExamItems(
  items: Array<{
    id: string;
    no?: string;
    type?: string;
    stem: string;
    options?: Record<string, string> | Array<{ key: string; text: string }> | null;
  }>,
): CbtQuestion[] {
  return items.map((item, idx) => {
    const opts = Array.isArray(item.options)
      ? item.options
      : item.options
        ? Object.entries(item.options).map(([key, text]) => ({ key, text }))
        : [];
    return {
      id: item.id,
      no: item.no || String(idx + 1),
      type: item.type || (opts.length > 0 ? "choice" : "short"),
      stem: item.stem,
      options: opts,
    };
  });
}
