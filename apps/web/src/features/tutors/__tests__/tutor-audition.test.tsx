// @vitest-environment happy-dom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { avatarDriversKey, charactersKey, settingsKey } from "../../../app/api";
import TutorDetailPage from "../tutor-detail";

const idle = "data:video/mp4;base64,aWRsZQ==";
const greet = "data:video/mp4;base64,Z3JlZXQ=";
const poster = "data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7";
let root: Root;
let host: HTMLDivElement;
let queries: QueryClient;

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.stubGlobal("fetch", vi.fn(async () => new Response(null, { status: 204 })));
  vi.spyOn(HTMLMediaElement.prototype, "load").mockImplementation(() => {});
  vi.spyOn(HTMLMediaElement.prototype, "play").mockResolvedValue(undefined);
  vi.spyOn(HTMLMediaElement.prototype, "pause").mockImplementation(() => {});
  vi.spyOn(HTMLMediaElement.prototype, "readyState", "get").mockReturnValue(0);
  host = document.body.appendChild(document.createElement("div"));
  root = createRoot(host);
  queries = new QueryClient({ defaultOptions: { queries: { staleTime: Infinity } } });
  queries.setQueryData(settingsKey, { default_character_id: "tutor-test" });
  queries.setQueryData(avatarDriversKey, { local_sidecars: [] });
  queries.setQueryData(charactersKey, [{
    id: "tutor-test",
    name: "Tutor",
    appearance: { src: poster },
    video_avatar: {
      preferred_tier: "loop_pack",
      anchor_image: poster,
      loop_pack: { clips: { idle_breathe: idle, greet_wave: greet }, stills: { praise: poster } },
    },
  }]);
});

afterEach(() => {
  act(() => root.unmount());
  queries.clear();
  host.remove();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

function click(testId: string) {
  const button = host.querySelector<HTMLButtonElement>(`[data-testid="${testId}"]`)!;
  expect(button.disabled).toBe(false);
  act(() => button.click());
}

function decodeClip(src: string) {
  const video = host.querySelector<HTMLVideoElement>(`video[src="${src}"]`)!;
  act(() => { video.dispatchEvent(new Event("canplay")); });
  return video;
}

it("plays a selected audition clip after its media becomes ready and lets the user switch to a still", async () => {
  await act(async () => {
    root.render(
      <QueryClientProvider client={queries}>
        <MemoryRouter initialEntries={["/tutors/tutor-test?tab=assets"]}>
          <Routes><Route path="/tutors/:tutorId" element={<TutorDetailPage />} /></Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    );
  });
  decodeClip(idle);
  expect(host.querySelector("[data-clip]")?.getAttribute("data-clip")).toBe("idle_breathe");

  click("audition-clip-greet_wave");
  expect(host.querySelector("[data-clip]")?.getAttribute("data-clip")).toBe("greet_wave");
  const selected = decodeClip(greet);
  expect(selected.dataset.active).toBe("true");

  click("audition-still-praise");
  expect(host.querySelector("[data-still]")?.getAttribute("data-still")).toBe("praise");
});
