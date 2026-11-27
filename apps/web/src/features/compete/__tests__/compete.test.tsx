// @vitest-environment happy-dom
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { act, type ReactNode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AiSparringPanel } from "../ai-sparring-panel";
import { ChallengeCodesPanel } from "../challenge-codes-panel";
import { auditChallengeBundleZeroPii, computeGhostProgress } from "../compete-helpers";
import { CoopGoalsPanel } from "../coop-goals-panel";
import { GhostRacePanel } from "../ghost-race-panel";
import { LanRoomPanel } from "../lan-room-panel";
import type { ChallengeBundle, GhostReplay } from "../api";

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

describe("G6 Competition Hub (compete)", () => {
  it("renders visible G-I7 [data-ai-partner='true'] badges on AI sparring card and every AI league row", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/api/v2/compete/ai-league")) {
        return jsonResponse({
          space_id: "course-1",
          week_key: "2026-W48",
          ranking_basis: "mastery_improvement",
          ranks_by_study_time: false,
          bottom_rank_hidden: true,
          peer_board_hidden_by_default: false,
          entries: [
            {
              rank: 1,
              participant_id: "ai-league-1",
              display_name: "AI Sparring North",
              is_self: false,
              is_ai: true,
              ai_badge: "AI",
              mastery_before: 0.5,
              mastery_after: 0.62,
              mastery_improvement: 0.12,
              persona: "steady",
            },
            {
              rank: 2,
              participant_id: "self",
              display_name: "You",
              is_self: true,
              is_ai: false,
              ai_badge: null,
              mastery_before: 0.52,
              mastery_after: 0.61,
              mastery_improvement: 0.09,
              persona: null,
            },
            {
              rank: 3,
              participant_id: "ai-league-2",
              display_name: "AI Sparring East",
              is_self: false,
              is_ai: true,
              ai_badge: "AI",
              mastery_before: 0.45,
              mastery_after: 0.51,
              mastery_improvement: 0.06,
              persona: "daring",
            },
          ],
        });
      }
      if (url.includes("/api/v2/compete/ai-sparring/match")) {
        return jsonResponse({
          match_id: "m-1",
          space_id: "course-1",
          partner_id: "ai-steady-1",
          partner_name: "AI Pace Partner A",
          is_ai: true,
          ai_badge: "AI",
          persona: "steady",
          student_mastery: 0.6,
          target_accuracy: 0.67,
          seed: 42,
          turns: [
            { index: 0, item_id: "item-1", elapsed_ms: 9500, offset_ms: 9500, is_correct: true, cumulative_correct: 1 },
            { index: 1, item_id: "item-2", elapsed_ms: 11000, offset_ms: 20500, is_correct: true, cumulative_correct: 2 },
          ],
          correct_count: 2,
          total_count: 2,
          total_ms: 20500,
        });
      }
      return jsonResponse({});
    });

    renderWithProviders(<AiSparringPanel courseId="course-1" />);
    await flushUi();

    const aiRows = container.querySelectorAll('tr[data-league-row="ai"]');
    expect(aiRows.length).toBe(2);
    for (const row of aiRows) {
      expect(row.querySelector('[data-ai-partner="true"]')).not.toBeNull();
    }
    const selfRow = container.querySelector('tr[data-league-row="self"]');
    expect(selfRow?.querySelector('[data-ai-partner="true"]')).toBeNull();

    const basisBadge = container.querySelector('[data-ranking-basis="mastery_improvement"]');
    expect(basisBadge).not.toBeNull();

    const matchButton = Array.from(container.querySelectorAll("button")).find((btn) =>
      btn.textContent?.includes("匹配"),
    )!;
    await act(async () => {
      matchButton.click();
    });
    await flushUi();

    const sparringCard = container.querySelector('[data-testid="ai-sparring-card"]');
    expect(sparringCard).not.toBeNull();
    expect(sparringCard?.querySelector('[data-ai-partner="true"]')).not.toBeNull();
  });

  it("exports zero-PII challenge bundle with inline QR SVG and rejects PII nicknames", async () => {
    const cleanBundle: ChallengeBundle = {
      schema_version: 1,
      code: "CH-ABCD1234",
      nickname: "BrightCedar42",
      items: [
        {
          item_id: "item-1",
          type: "choice",
          stem: "2 + 2 = ?",
          options: { A: "3", B: "4" },
          answer: "B",
          verify_status: "verified",
        },
      ],
      timeline: [{ item_id: "item-1", elapsed_ms: 8000, is_correct: true }],
      total_ms: 8000,
      correct_count: 1,
      total_count: 1,
    };

    expect(auditChallengeBundleZeroPii(cleanBundle).clean).toBe(true);
    expect(
      auditChallengeBundleZeroPii({ ...cleanBundle, nickname: "student@example.com" }).clean,
    ).toBe(false);

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/api/v2/compete/challenges/export")) {
        return jsonResponse({
          id: "ch-1",
          code: "CH-ABCD1234",
          direction: "exported",
          nickname: "BrightCedar42",
          bundle: cleanBundle,
          qr_uri: "companion:challenge:v1:CH-ABCD1234",
          qr_modules: ["111", "101", "111"],
          qr_svg: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><rect width="10" height="10"/></svg>',
          created_at: "2026-11-27T00:00:00Z",
        }, 201);
      }
      return jsonResponse([]);
    });

    renderWithProviders(<ChallengeCodesPanel courseId="course-1" />);
    await flushUi();

    const inputs = container.querySelectorAll("input");
    const itemsInput = inputs[0] as HTMLInputElement;
    await act(async () => {
      const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!;
      setter.call(itemsInput, "item-1");
      itemsInput.dispatchEvent(new Event("input", { bubbles: true }));
    });

    const exportBtn = Array.from(container.querySelectorAll("button")).find((btn) =>
      btn.textContent?.includes("生成挑战码"),
    )!;
    await act(async () => {
      exportBtn.click();
    });
    await flushUi();

    const preview = container.querySelector('[data-testid="exported-challenge-preview"]');
    expect(preview?.getAttribute("data-zero-pii")).toBe("true");
    expect(container.querySelector('[data-testid="challenge-qr-svg"] svg')).not.toBeNull();
    const rawPreviewText = container.querySelector('[data-testid="challenge-json-preview"]')?.textContent ?? "";
    expect(rawPreviewText).not.toMatch(/@|192\.168|13800138000/);
  });

  it("displays ghost race timeline, Personal Best highlight, and honors prefers-reduced-motion (G-I12)", async () => {
    const sampleReplay: GhostReplay = {
      source_run_id: "run-1",
      space_id: "course-1",
      item_set_key: "set-alpha",
      label: "last_week",
      total_ms: 15000,
      correct_count: 2,
      total_count: 2,
      is_personal_best: true,
      created_at: "2026-11-20T00:00:00Z",
      events: [
        { index: 0, item_id: "q1", elapsed_ms: 7000, offset_ms: 7000, is_correct: true, cumulative_correct: 1 },
        { index: 1, item_id: "q2", elapsed_ms: 8000, offset_ms: 15000, is_correct: true, cumulative_correct: 2 },
      ],
    };

    const snap = computeGhostProgress(sampleReplay, 7500);
    expect(snap.completedCount).toBe(1);
    expect(snap.correctCount).toBe(1);
    expect(snap.finished).toBe(false);

    vi.spyOn(window, "matchMedia").mockImplementation((query: string) => ({
      matches: query.includes("prefers-reduced-motion"),
      media: query,
      onchange: null,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      addListener: vi.fn(),
      removeListener: vi.fn(),
      dispatchEvent: vi.fn(),
    }));

    vi.spyOn(globalThis, "fetch").mockResolvedValue(jsonResponse([]));

    renderWithProviders(<GhostRacePanel courseId="course-1" externalReplay={sampleReplay} />);
    await flushUi();

    const panel = container.querySelector('[data-testid="ghost-race-panel"]');
    expect(panel?.getAttribute("data-reduced-motion")).toBe("true");
    expect(container.querySelectorAll('[data-ghost-event="true"]').length).toBe(2);
    expect(container.querySelector('[data-personal-best="true"]')).not.toBeNull();

    const css = readFileSync(resolve(import.meta.dirname, "../compete.css"), "utf8");
    expect(css).toContain("@media (prefers-reduced-motion: reduce)");
    expect(css).toContain("transition: none");
    expect(css).toContain("animation: none");
  });

  it("supports LAN room host creation/close and guest join via guest token without owner cookie", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/api/v2/compete/rooms")) {
        return jsonResponse({
          room_id: "room-abc1",
          room_token: "rtok-1",
          join_code: "JOIN99",
          qr_uri: "companion:room:v1:room-abc1:JOIN99",
          qr_modules: ["111", "101", "111"],
          qr_svg: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"></svg>',
          expires_at: Date.now() / 1000 + 3600,
          state: {
            room_id: "room-abc1",
            space_id: "course-1",
            title: "Family Quiz",
            status: "lobby",
            current_index: 0,
            total_items: 2,
            current_item: null,
            participant_count: 1,
            scoreboard: {
              ranking_basis: "correct_count",
              ranks_by_study_time: false,
              bottom_rank_hidden: true,
              total_participants: 2,
              entries: [
                { rank: 1, participant_id: "p1", nickname: "SwiftFinch", correct_count: 2, answered_count: 2, total_ms: 8000 },
              ],
              self_progress: null,
            },
            created_at: "2026-11-27T00:00:00Z",
          },
        }, 201);
      }
      if (url.includes("/close")) {
        return jsonResponse({
          room_id: "room-abc1",
          closed: true,
          purged_participants: 1,
          revoked_tokens: 1,
        });
      }
      if (url.includes("/join")) {
        return jsonResponse({
          room_id: "room-abc1",
          role: "guest:room-abc1",
          participant_id: "guest-1",
          nickname: "QuietMaple",
          guest_token: "gtok-secret-1",
          state: {
            room_id: "room-abc1",
            space_id: "course-1",
            title: "Family Quiz",
            status: "active",
            current_index: 0,
            total_items: 2,
            current_item: {
              item_id: "item-1",
              index: 0,
              type: "choice",
              stem: "3 * 3 = ?",
              options: { A: "6", B: "9" },
            },
            participant_count: 2,
            scoreboard: {
              ranking_basis: "correct_count",
              ranks_by_study_time: false,
              bottom_rank_hidden: true,
              total_participants: 2,
              entries: [
                { rank: 1, participant_id: "p1", nickname: "SwiftFinch", correct_count: 1, answered_count: 1, total_ms: 4000 },
              ],
              self_progress: {
                participant_id: "guest-1",
                nickname: "QuietMaple",
                correct_count: 0,
                answered_count: 0,
                total_ms: 0,
              },
            },
            created_at: "2026-11-27T00:00:00Z",
          },
        });
      }
      if (url.includes("/state")) {
        return jsonResponse({
          room_id: "room-abc1",
          space_id: "course-1",
          title: "Family Quiz",
          status: "active",
          current_index: 0,
          total_items: 2,
          current_item: {
            item_id: "item-1",
            index: 0,
            type: "choice",
            stem: "3 * 3 = ?",
            options: { A: "6", B: "9" },
          },
          participant_count: 2,
          scoreboard: {
            ranking_basis: "correct_count",
            ranks_by_study_time: false,
            bottom_rank_hidden: true,
            total_participants: 2,
            entries: [],
            self_progress: {
              participant_id: "guest-1",
              nickname: "QuietMaple",
              correct_count: 0,
              answered_count: 0,
              total_ms: 0,
            },
          },
          created_at: "2026-11-27T00:00:00Z",
        });
      }
      return jsonResponse({});
    });

    // Host flow: create & close
    renderWithProviders(<LanRoomPanel courseId="course-1" initialMode="host" />);
    await flushUi();
    const createBtn = Array.from(container.querySelectorAll("button")).find((btn) =>
      btn.textContent?.includes("创建竞赛房"),
    )!;
    await act(async () => {
      createBtn.click();
    });
    await flushUi();

    expect(container.querySelector('[data-testid="lan-room-qr"] svg')).not.toBeNull();
    expect(container.querySelector('[data-testid="lan-scoreboard"]')?.getAttribute("data-no-last-place")).toBe("true");

    const closeBtn = Array.from(container.querySelectorAll("button")).find((btn) =>
      btn.textContent?.includes("关闭房间"),
    )!;
    await act(async () => {
      closeBtn.click();
    });
    await flushUi();
    expect(container.querySelector('[data-room-closed="true"]')).not.toBeNull();

    // Guest flow: join with credentials: "omit" (NO owner cookie!)
    renderWithProviders(
      <LanRoomPanel
        key="guest-flow"
        courseId="course-1"
        initialMode="guest"
        initialRoomId="room-abc1"
        initialJoinCode="JOIN99"
      />,
    );
    await flushUi();
    const joinBtn = Array.from(container.querySelectorAll("button")).find((btn) =>
      btn.textContent?.includes("加入竞赛房"),
    )!;
    await act(async () => {
      joinBtn.click();
    });
    await flushUi();

    expect(container.querySelector('[data-guest-role="guest:room-abc1"]')).not.toBeNull();
    const joinCall = fetchSpy.mock.calls.find((call) => String(call[0]).includes("/join"));
    expect((joinCall?.[1] as RequestInit | undefined)?.credentials).toBe("omit");
  });

  it("renders Co-op Goals panel cleanly", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      jsonResponse([
        {
          id: "g-1",
          space_id: "course-1",
          title: "Weekend 40 Items",
          target_count: 40,
          current_count: 20,
          status: "active",
          progress_ratio: 0.5,
          created_at: "2026-11-27T00:00:00Z",
          updated_at: "2026-11-27T00:00:00Z",
        },
      ]),
    );

    renderWithProviders(<CoopGoalsPanel courseId="course-1" />);
    await flushUi();

    expect(container.textContent).toContain("Weekend 40 Items");
    expect(container.querySelector('[role="progressbar"]')?.getAttribute("aria-valuenow")).toBe("50");
  });
});
