// @vitest-environment happy-dom
import { act, type ReactNode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { charactersKey, settingsKey } from "../../../app/api";
import t from "../../../locales/zh-CN.json";
import { CourseHistoryPage, LessonHistoryPage } from "../history";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let root: Root | null = null;

function mount(path: string, page: ReactNode, route: string) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  client.setQueryData(settingsKey, { default_character_id: null });
  client.setQueryData(charactersKey, []);
  root = createRoot(host);
  act(() => {
    root!.render(
      <QueryClientProvider client={client}>
        <MemoryRouter initialEntries={[path]}>
          <Routes>
            <Route path={route} element={page} />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    );
  });
  return host;
}

async function settle() {
  await act(async () => {
    await new Promise((done) => setTimeout(done, 40));
  });
}

const button = (scope: ParentNode, text: string) =>
  Array.from(scope.querySelectorAll("button")).find((entry) => entry.textContent?.includes(text));

const json = (body: unknown) =>
  new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });

afterEach(() => {
  act(() => root?.unmount());
  root = null;
  document.body.innerHTML = "";
  vi.unstubAllGlobals();
});

describe("The record of a class", () => {
  it("is deleted only after a question, and the results of the class stay in the list", async () => {
    let recorded = true;
    const calls: string[] = [];
    vi.stubGlobal("fetch", async (input: Request | string, init?: RequestInit) => {
      const url = typeof input === "string" ? input : input.url;
      const method = typeof input === "string" ? (init?.method ?? "GET") : input.method;
      calls.push(`${method} ${new URL(url, "http://localhost").pathname}`);
      if (method === "DELETE") {
        recorded = false;
        return new Response(null, { status: 204 });
      }
      return json({
        title: "物理",
        legacy: [],
        lessons: [{
          id: "class-1", title: "力", updated_at: "2026-12-20T08:00:00Z", status: "done", active_ms: 600000,
          summary_first_line: "弄清了什么是力。", keypoints_done: 2, keypoints_total: 2, has_recording: recorded,
        }],
      });
    });
    const host = mount("/courses/c1/history", <CourseHistoryPage />, "/courses/:courseId/history");
    await settle();

    act(() => button(host, t.history.deleteRecording)!.click());
    await settle();
    const dialog = document.querySelector('[role="alertdialog"]')!;
    expect(dialog.textContent).toContain("「力」");
    expect(calls.some((call) => call.startsWith("DELETE"))).toBe(false);

    act(() => button(dialog, t.history.deleteRecording)!.click());
    await settle();
    expect(calls).toContain("DELETE /api/v2/courses/c1/history/class-1");
    expect(host.textContent).toContain(t.history.recordingDeleted);
    expect(host.textContent).toContain("弄清了什么是力。");
    expect(button(host, t.history.deleteRecording)).toBeUndefined();
    expect(host.querySelector('a[href="/lessons/class-1/history"]')).toBeNull();
  });

  it("says so when someone opens a replay whose record was deleted", async () => {
    vi.stubGlobal("fetch", async (input: Request | string) => {
      const url = typeof input === "string" ? input : input.url;
      return json(url.includes("/events") ? [] : { id: "class-1", course_id: "c1", title: "力", teacher: null });
    });
    const host = mount("/lessons/class-1/history", <LessonHistoryPage />, "/lessons/:lessonId/history");
    await settle();
    expect(host.textContent).toContain(t.history.recordingDeletedHint);
    expect(host.querySelector('a[href="/courses/c1/history"]')).not.toBeNull();
  });
});
