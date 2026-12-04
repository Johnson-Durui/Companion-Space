// @vitest-environment happy-dom
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, resolve } from "node:path";
import { act, type ReactNode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { CbtExamPanel } from "../cbt-exam";
import { ErrorBookPrintPanel } from "../error-book-print-panel";
import { FollowupCard, ScheduleFollowupButton } from "../followup-card";
import { HomeworkCheckPanel } from "../homework-check-panel";
import { ListeningDrillPanel } from "../listening-drill-panel";
import { OralExamPanel } from "../oral-exam-panel";
import { RecitationPanel } from "../recitation-panel";
import { RubricGradingPanel } from "../rubric-grading-panel";
import { ALL_SPECIALTY_TABS, resolveSpecialtyTabs } from "../specialties-helpers";

let container: HTMLDivElement;
let root: Root;
let queryClient: QueryClient;

function jsonResponse(data: unknown, status = 200): Response {
  return new Response(JSON.stringify(data), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

async function flushUi(rounds = 4) {
  for (let i = 0; i < rounds; i += 1) {
    await act(async () => {
      await Promise.resolve();
      await new Promise((r) => setTimeout(r, 0));
    });
  }
}

function renderWithProviders(node: ReactNode) {
  act(() => {
    root.render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter>{node}</MemoryRouter>
      </QueryClientProvider>,
    );
  });
}

function collectProductFiles(dir: string): string[] {
  const out: string[] = [];
  for (const entry of readdirSync(dir)) {
    if (entry === "__tests__") continue;
    const full = join(dir, entry);
    if (statSync(full).isDirectory()) {
      out.push(...collectProductFiles(full));
    } else if (!entry.includes(".test.")) {
      out.push(full);
    }
  }
  return out;
}

beforeEach(() => {
  (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
  queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
});

afterEach(() => {
  act(() => {
    root.unmount();
  });
  container.remove();
  vi.restoreAllMocks();
});

describe("G7a/G7b/G7c Specialty Workspace (specialties)", () => {
  it("replays a completed listening followup without writing another attempt or changing drill progress", async () => {
    const audio = "/api/v2/representative-lessons/cet4/listening.wav";
    const send = vi.spyOn(globalThis, "fetch").mockImplementation(async (input) =>
      String(input).includes("/specialties/listening?") ? jsonResponse({ drills: [{
        id: "drill", title: "Listening", speeds: [0.75, 1],
        sentences: [{ index: 0, text: "A sentence.", start_ms: 200, end_ms: 1200 }],
        progress: { source_audio_url: audio },
      }] }) : jsonResponse([]),
    );
    const first = { title: "Listening", prompt: "", answer: "A" };
    renderWithProviders(<ListeningDrillPanel courseId="course" followup={{
      id: "task", course_id: "course", kind: "listening_drill", source_id: "drill", focus_key: "0",
      due_on: "2026-11-29", first, second: { ...first, answer: "A sentence." },
    }} />);
    await flushUi();
    expect(container.querySelector("audio")?.getAttribute("src")).toBe(audio);
    expect(container.querySelector("textarea")).toBeNull();
    await act(async () => { container.querySelector<HTMLButtonElement>('[data-speed="0.75"]')?.click(); });
    await flushUi();
    expect(container.querySelector("audio")?.playbackRate).toBe(0.75);
    expect(send.mock.calls.some(([, options]) => options?.method === "PATCH")).toBe(false);
  });

  it("schedules one rubric focus and exposes its resumable comparison link", async () => {
    const task = {
      id: "followup-1", course_id: "course-1", source_id: "review-1", focus_key: "structure",
      kind: "rubric_grading" as const, due_on: "2026-11-29",
      first: { title: "Structure", prompt: "A writing task", answer: "First draft.", feedback: "Add a conclusion." },
      second: null,
    };
    const send = vi.spyOn(globalThis, "fetch").mockResolvedValue(jsonResponse(task));
    renderWithProviders(
      <ScheduleFollowupButton courseId="course-1" kind="rubric_grading" sourceId="review-1" focusKey="structure" />,
    );
    await act(async () => {
      container.querySelector("button")?.click();
    });
    await flushUi();
    expect(send).toHaveBeenCalledWith("/api/v2/courses/course-1/specialty-followups", expect.objectContaining({
      method: "POST", body: JSON.stringify({ kind: "rubric_grading", source_id: "review-1", focus_key: "structure" }),
    }));
    expect(container.querySelector("a")?.pathname).toBe("/courses/course-1/specialties");
    expect(container.querySelector("a")?.search).toBe("?followup=followup-1");

    renderWithProviders(<FollowupCard task={{
      ...task, second: { ...task.first, answer: "Revised conclusion." },
    }} />);
    expect(container.textContent).toContain("First draft.");
    expect(container.textContent).toContain("Revised conclusion.");
  });

  it("renders mandatory G-I9 data-estimate='true' badges on rubric grading and oral exam estimates", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/specialties/rubric-grade")) {
        return jsonResponse({
          reviews: [
            {
              id: "rev-1",
              course_id: "c1",
              track_id: null,
              subject_id: null,
              mode: "writing",
              prompt_text: "Discuss urban parks.",
              submission_text: "Parks improve city life.",
              revision_of_id: null,
              is_estimate: true,
              basis: { rubric_title: "Generic Writing Rubric" },
              scores: {
                is_estimate: true,
                overall: { low: 6.0, mid: 6.5, high: 7.0, unit: "band", is_estimate: true },
                dimensions: [
                  {
                    id: "coherence",
                    name: "Coherence",
                    weight_ratio: 0.5,
                    score: 6.5,
                    range: { low: 6.0, high: 7.0 },
                    band: "B",
                    is_estimate: true,
                    evidence_quotes: ["Parks improve city life."],
                    feedback: "Clear opening sentence.",
                  },
                ],
              },
              feedback: {
                max_rewrite: "sentence",
                strengths: ["Clear topic"],
                priority_improvements: ["Add examples"],
                sentence_rewrites: [
                  {
                    original: "Parks improve city life.",
                    suggested: "Public parks measurably improve urban well-being.",
                    reason: "Stronger phrasing",
                  },
                ],
                full_rewrite: null,
                coaching_rules: [],
              },
              revision_diff: null,
              created_at: "2026-11-27T00:00:00Z",
            },
          ],
        });
      }
      if (url.includes("/specialties/oral-exam")) {
        return jsonResponse({
          sessions: [
            {
              id: "oral-1",
              course_id: "c1",
              track_id: null,
              status: "completed",
              season: "2026-S3",
              rubric_path: "rubrics/speaking.json",
              parts: [
                {
                  id: "p1",
                  name: "Part 1",
                  prep_s: 0,
                  talk_s: 60,
                  prompt_source: "custom",
                  season: "2026-S3",
                  prompt_text: "Describe a park you enjoy.",
                  follow_ups: [],
                },
              ],
              transcripts: [
                {
                  turn_index: 0,
                  part_id: "p1",
                  transcript_text: "I enjoy walking in the riverside park.",
                  duration_s: 45,
                  talk_limit_s: 60,
                  capped_by_timer: false,
                  token_count: 7,
                  created_at: "2026-11-27T00:00:00Z",
                },
              ],
              band_estimate: {
                is_estimate: true,
                basis: {
                  kind: "track_rubric",
                  rubric_id: "speaking",
                  rubric_title: "Speaking Rubric",
                  scale: { min: 0, max: 9, step: 0.5, unit: "band" },
                  turn_count: 1,
                  method: "transcript_dimensions_only",
                },
                overall: { low: 6.0, mid: 6.5, high: 7.0, unit: "band", is_estimate: true },
                dimensions: [
                  {
                    id: "fluency",
                    name: "Fluency",
                    weight_ratio: 1.0,
                    score: 6.5,
                    range: { low: 6.0, high: 7.0 },
                    band: "B",
                    is_estimate: true,
                    evidence_quotes: ["walking in the riverside park"],
                    feedback: "Natural pacing.",
                  },
                ],
                rewrite_demos: [
                  {
                    original: "I enjoy walking in the riverside park.",
                    improved: "I love taking evening strolls along the riverside park.",
                    why: "Richer vocabulary",
                  },
                ],
                summary_advice: "Keep expanding examples.",
                pronunciation_note: "not_assessed",
                audio_persisted: false,
              },
              pronunciation_note: "not_assessed",
              audio_persisted: false,
              created_at: "2026-11-27T00:00:00Z",
              updated_at: "2026-11-27T00:00:00Z",
            },
          ],
        });
      }
      return jsonResponse({});
    });

    renderWithProviders(<RubricGradingPanel courseId="c1" />);
    await flushUi();
    expect(container.querySelectorAll('[data-estimate="true"]').length).toBeGreaterThanOrEqual(3);
    expect(container.querySelector('[data-testid="rubric-rewrite-diff"]')).not.toBeNull();

    renderWithProviders(<OralExamPanel courseId="c1" />);
    await flushUi();
    expect(container.querySelectorAll('[data-estimate="true"]').length).toBeGreaterThanOrEqual(3);
    expect(container.querySelector('[data-pronunciation-note="not_assessed"]')).not.toBeNull();
    expect(container.querySelector('[data-audio-persisted="false"]')).not.toBeNull();
  });

  it("renders recitation 'unclear' segments neutrally without marking wrong plus local ASR guide (G-I14)", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/recitation/model-status")) {
        return jsonResponse({
          engine: "sherpa-onnx",
          model_id: "paraformer-zh",
          runtime_available: false,
          model_installed: false,
          ready: false,
          approximate_size_mb: 250,
          download_bytes: 262144000,
          license: "Apache-2.0",
          license_url: "https://www.apache.org/licenses/LICENSE-2.0",
          download_url: "https://example.invalid/model",
          audio_persistence: "never",
          download_guide: {
            required: true,
            approximate_size_mb: 250,
            license: "Apache-2.0",
            license_url: "https://www.apache.org/licenses/LICENSE-2.0",
            settings_endpoint: "/api/v2/voice/stt",
          },
        });
      }
      return jsonResponse({
        results: [
          {
            id: "rec-1",
            course_id: "c1",
            title: "Poem Check",
            source_text: "spring wind returns",
            transcript_text: "spring ... returns",
            alignment: [
              { index: 0, expected: "spring", spoken: "spring", confidence: 0.96, status: "matched" },
              { index: 1, expected: "wind", spoken: "win", confidence: 0.42, status: "unclear" },
              { index: 2, expected: "returns", spoken: "returns", confidence: 0.94, status: "matched" },
            ],
            total_tokens: 3,
            evaluated_count: 2,
            matched_count: 2,
            wrong_count: 0,
            missing_count: 0,
            unclear_count: 1,
            accuracy: 1.0,
            stars: 5,
            manual_confirmed: false,
            needs_manual_confirm: true,
            audio_persisted: false,
            created_at: "2026-11-27T00:00:00Z",
          },
        ],
      });
    });

    renderWithProviders(<RecitationPanel courseId="c1" />);
    await flushUi();

    expect(container.querySelector('[data-testid="recitation-asr-guide"]')?.textContent).toContain("250 MB");
    const unclearEl = container.querySelector('[data-token-status="unclear"]');
    expect(unclearEl).not.toBeNull();
    expect(unclearEl?.getAttribute("data-counted-wrong")).toBe("false");
    expect(container.querySelector('[data-audio-persisted="false"]')).not.toBeNull();
  });

  it("reopens earlier recitations with their own transcript and token decisions", async () => {
    const latest = {
      id: "second", course_id: "c1", title: "Rereading", source_text: "early spring",
      transcript_text: "early spring", stars: 5, matched_count: 2, wrong_count: 0,
      missing_count: 0, unclear_count: 0, created_at: "2026-11-27T08:30:02Z",
      alignment: [
        { index: 0, expected: "early", status: "matched" },
        { index: 1, expected: "spring", status: "matched" },
      ],
    };
    const earlier = {
      ...latest, id: "first", title: "First reading", transcript_text: "ear", stars: 2,
      matched_count: 0, unclear_count: 1, missing_count: 1, created_at: "2026-11-27T08:28:00Z",
      alignment: [
        { index: 0, expected: "early", status: "unclear" },
        { index: 1, expected: "spring", status: "missing" },
      ],
    };
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) =>
      jsonResponse(String(input).endsWith("/recitation") ? { results: [latest, earlier] } : { ready: true }),
    );
    renderWithProviders(<RecitationPanel courseId="c1" />);
    await flushUi();
    const select = container.querySelector<HTMLSelectElement>("select");
    expect(select?.value).toBe(latest.id);
    const choose = (id: string) => act(() => {
      select!.value = id;
      select!.dispatchEvent(new Event("change", { bubbles: true }));
    });
    choose(earlier.id);
    expect(container.querySelector('[data-testid="recitation-transcript"]')?.textContent).toBe("ear");
    expect(container.querySelectorAll('[data-token-status="missing"]')).toHaveLength(1);
    act(() => container.querySelector<HTMLButtonElement>('[data-token-status="unclear"]')!.click());
    choose(latest.id);
    expect(container.querySelector('[data-testid="recitation-transcript"]')?.textContent).toBe("early spring");
    expect(container.querySelectorAll('[data-token-status="matched"]')).toHaveLength(2);
    choose(earlier.id);
    expect(container.querySelector('[data-token-status="unclear"]')).not.toBeNull();
  });

  it("enforces homework check no-spoiler UI and honest uncertain badge", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/homework-check/check")) {
        return jsonResponse({
          check_id: "chk-1",
          course_id: "c1",
          title: "Homework Check",
          summary: { total: 2, correct: 0, incorrect: 1, uncertain: 1 },
          items: [
            {
              item_no: "1",
              stem: "Solve x + 3 = 10",
              type: "numeric",
              student_answer: "5",
              status: "incorrect",
              is_correct: false,
              verifier_status: "verified",
              needs_revision: true,
              self_explanation_prompt: true,
              attempt_count: 0,
              answer_revealed: false,
            },
            {
              item_no: "2",
              stem: "Open-ended diagram problem",
              type: "short",
              student_answer: "abc",
              status: "uncertain",
              is_correct: null,
              verifier_status: "unverified",
              needs_revision: false,
              self_explanation_prompt: false,
              attempt_count: 0,
              answer_revealed: false,
              uncertain_reason: "Could not independently verify.",
            },
          ],
          checked_at: "2026-11-27T00:00:00Z",
        }, 201);
      }
      return jsonResponse({});
    });

    renderWithProviders(<HomeworkCheckPanel courseId="c1" />);
    await flushUi();

    const textarea = container.querySelector("textarea") as HTMLTextAreaElement;
    await act(async () => {
      const setter = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")!.set!;
      setter.call(textarea, "1. Solve x + 3 = 10 Answer: 5");
      textarea.dispatchEvent(new Event("input", { bubbles: true }));
    });

    const submitBtn = Array.from(container.querySelectorAll("button")).find((btn) =>
      btn.textContent?.includes("只标对错"),
    )!;
    await act(async () => {
      submitBtn.click();
    });
    await flushUi();

    const item1 = container.querySelector('[data-homework-item="1"]');
    expect(item1?.getAttribute("data-spoiler-free")).toBe("true");
    expect(item1?.querySelector('[data-worked-demo="true"]')).toBeNull();
    expect(container.querySelector('[data-homework-item="2"]')?.getAttribute("data-item-status")).toBe("uncertain");
  });

  it("renders printable error book with blank answer space, inline per-item QR SVG, and print CSS", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      jsonResponse({
        course_id: "c1",
        course_name: "General Course",
        generated_at: "2026-11-27T00:00:00Z",
        print_mode: "html_print_stylesheet",
        item_count: 1,
        items: [
          {
            number: 1,
            card_id: "card-1",
            item_id: "item-1",
            source_kind: "mistake_card",
            item_type: "short",
            kp_id: "kp-1",
            kp_name: "Linear Equations",
            stem: "Solve 2x = 14",
            options: null,
            blank_space: { lines: 5, min_height_mm: 40, layout: "lined" },
            deep_link: "http://127.0.0.1:8000/courses/c1/mistakes?item=item-1",
            qr_svg: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"></svg>',
            qr_modules: ["111", "101", "111"],
          },
        ],
        answer_key: [{ number: 1, item_id: "item-1", solution: "x = 7" }],
      }),
    );

    renderWithProviders(<ErrorBookPrintPanel courseId="c1" />);
    await flushUi();

    expect(container.querySelector('[data-blank-space="true"]')?.getAttribute("data-layout")).toBe("lined");
    expect(container.querySelector('[data-error-qr="true"] svg')).not.toBeNull();

    const printCss = readFileSync(resolve(import.meta.dirname, "../error-book-print.css"), "utf8");
    expect(printCss).toContain("@media print");
    expect(printCss).not.toMatch(/#[0-9a-fA-F]{3,8}\b/);
    expect(printCss).not.toContain("!important");
  });

  it("supports CBT practice exam navigator grid and flag-for-review toggle", async () => {
    renderWithProviders(
      <CbtExamPanel
        courseId="c1"
        durationMinutes={15}
        questions={[
          { id: "q1", no: "1", type: "choice", stem: "Question One", options: [{ key: "A", text: "Alpha" }] },
          { id: "q2", no: "2", type: "short", stem: "Question Two", options: [] },
        ]}
      />,
    );
    await flushUi();

    expect(container.querySelector('[data-testid="cbt-countdown"]')).not.toBeNull();
    expect(container.querySelectorAll('[data-testid="cbt-navigator"] button').length).toBe(2);

    const flagBtn = container.querySelector('button[data-flagged="false"]') as HTMLButtonElement;
    await act(async () => {
      flagBtn.click();
    });
    expect(container.querySelector('button[data-nav-index="0"]')?.getAttribute("data-flagged")).toBe("true");
  });

  it("fetches all course exam items for CBT and avoids dead material file URLs in listening drill", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/api/v2/courses/c1/exam-items")) {
        return jsonResponse([
          { id: "ex-1", no: "1", type: "choice", stem: "Mapped Item 1", options: { A: "1", B: "2" } },
        ]);
      }
      if (url.includes("/specialties/listening")) {
        return jsonResponse({
          drills: [
            {
              id: "d-1",
              course_id: "c1",
              title: "Unit Audio",
              audio_material_id: "mat-1",
              source: "material",
              speeds: [0.75, 1.0],
              current_speed: 1.0,
              shadowing_audio_persistence: "never",
              audio_persisted_from_mic: false,
              sentences: [{ index: 0, text: "Hello world.", start_ms: null, end_ms: null }],
              progress: {
                audio_material: {
                  material_id: "mat-1",
                  title: "Lecture 1 Audio",
                  filename: "lec1.mp3",
                  kind: "audio",
                  source: "material",
                },
              },
              completed_count: 0,
              total_sentences: 1,
              created_at: "2026-11-27T00:00:00Z",
              updated_at: "2026-11-27T00:00:00Z",
            },
          ],
        });
      }
      return jsonResponse([]);
    });

    renderWithProviders(<CbtExamPanel courseId="c1" />);
    await flushUi();
    expect(fetchSpy).toHaveBeenCalledWith("/api/v2/courses/c1/exam-items", expect.anything());
    expect(container.textContent).toContain("Mapped Item 1");

    renderWithProviders(<ListeningDrillPanel courseId="c1" />);
    await flushUi();
    expect(container.querySelector('[data-testid="listening-linked-material"]')?.textContent).toContain("Lecture 1 Audio");
    expect(container.querySelector('audio[src*="/materials/"]')).toBeNull();
  });

  it("resolves specialty tabs dynamically from track.modules and contains ZERO G-I1 track terms", () => {
    expect(resolveSpecialtyTabs(null)).toEqual([...ALL_SPECIALTY_TABS]);
    const subset = resolveSpecialtyTabs({
      source_cloze: { verbatim_check: true },
      case_template: { steps: ["a", "b"] },
    });
    expect(subset).toContain("source_cloze");
    expect(subset).toContain("case_template");
    expect(subset).toContain("error_book_print");
    expect(subset).not.toContain("oral_exam");

    const repoRoot = resolve(import.meta.dirname, "../../../../../..");
    const tracksDir = join(repoRoot, "content/tracks");
    const forbidden: string[] = [];
    for (const dir of readdirSync(tracksDir)) {
      const trackFile = join(tracksDir, dir, "track.json");
      try {
        const data = JSON.parse(readFileSync(trackFile, "utf8")) as {
          id?: string;
          reserved_terms?: string[];
        };
        if (data.id) forbidden.push(data.id);
        for (const term of data.reserved_terms ?? []) forbidden.push(term);
      } catch {
        // skip non-track directories
      }
    }
    expect(forbidden.length).toBeGreaterThan(0);

    const featureDirs = [
      resolve(import.meta.dirname, ".."),
      resolve(import.meta.dirname, "../../compete"),
    ];
    for (const dir of featureDirs) {
      for (const file of collectProductFiles(dir)) {
        const content = readFileSync(file, "utf8");
        for (const term of forbidden) {
          if (/^[A-Za-z0-9_-]+$/.test(term)) {
            const re = new RegExp(`(?<![A-Za-z0-9])${term.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}(?![A-Za-z0-9])`, "i");
            expect(re.test(content), `${file} contains G-I1 track term ${term}`).toBe(false);
          } else {
            expect(content.includes(term), `${file} contains G-I1 reserved term ${term}`).toBe(false);
          }
        }
      }
    }
  });
});
