// @vitest-environment happy-dom
import { act, createRef } from "react";
import { createRoot, type Root } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { LoopPackVideoDriver } from "@companion-space/avatar-engine";
import {
  clampMobilePip,
  cornerToPipPosition,
  nearestPipCorner,
} from "../src/features/classroom/classroom";
import { ControlDock } from "../src/features/classroom/control-dock";
import NotesPage from "../src/features/notes/notes-page";
import ReaderPage from "../src/features/notes/reader-page";
import { ReviewCardRunner } from "../src/features/review/review-card-runner";
import SolvePage from "../src/features/solve/solve-page";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let root: Root | null = null;
let container: HTMLDivElement | null = null;

function mount(node: React.ReactNode) {
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
  act(() => {
    root!.render(node);
  });
  return container;
}

function mountRouted(element: React.ReactElement, initialEntry: string, routePath: string) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return mount(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[initialEntry]}>
        <Routes>
          <Route path={routePath} element={element} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

afterEach(() => {
  if (root) {
    act(() => root!.unmount());
    root = null;
  }
  container?.remove();
  container = null;
  vi.unstubAllGlobals();
});

describe("mobile-study ergonomics and core workflows", () => {
  it("clamps and snaps mobile classroom PiP across 4 corners without overlapping topbar or dock", () => {
    const clamped = clampMobilePip(-50, 10, 390, 844);
    expect(clamped.x).toBe(10);
    expect(clamped.y).toBe(58);

    const clampedMax = clampMobilePip(999, 999, 390, 844);
    expect(clampedMax.x).toBe(390 - 86 - 10);
    expect(clampedMax.y).toBe(844 - 152 - 88);

    expect(nearestPipCorner(20, 70, 390, 844)).toBe("top-left");
    expect(nearestPipCorner(280, 70, 390, 844)).toBe("top-right");
    expect(nearestPipCorner(20, 600, 390, 844)).toBe("bottom-left");
    expect(nearestPipCorner(280, 600, 390, 844)).toBe("bottom-right");

    const topRight = cornerToPipPosition("top-right", 360, 780);
    expect(topRight).toEqual({ x: 360 - 86 - 10, y: 58 });
  });

  it("handles LAN HTTP insecure mic gracefully, shows hold-to-speak hint, and exposes mobile interrupt", () => {
    const onMicInsecureNotice = vi.fn();
    const onInterrupt = vi.fn();
    const composerRef = createRef<HTMLInputElement>();

    const host = mount(
      <MemoryRouter>
        <ControlDock
          ready
          audioMode
          sttConfigured={false}
          micInsecure
          recording={false}
          micLevel={0}
          handsFree={false}
          handsFreeLoading={false}
          canInterrupt
          text=""
          composerRef={composerRef}
          showCaption
          transcriptOpen={false}
          volume={1}
          muted={false}
          soundCuesEnabled
          soundCuesVolume={0.6}
          currentStyle="guided"
          onTextChange={() => {}}
          onSubmitText={(e) => e.preventDefault()}
          onMicPointerDown={() => {}}
          onMicPointerUp={() => {}}
          onMicKey={() => {}}
          onMicInsecureNotice={onMicInsecureNotice}
          onToggleHandsFree={() => {}}
          onInterrupt={onInterrupt}
          onQuickAction={() => {}}
          onToggleCaption={() => {}}
          onToggleTranscript={() => {}}
          onVolumeChange={() => {}}
          onToggleMute={() => {}}
          onSoundCuesEnabledChange={() => {}}
          onSoundCuesVolumeChange={() => {}}
          onStyleChange={() => {}}
          onPause={() => {}}
          onRequestEnd={() => {}}
        />
      </MemoryRouter>,
    );

    const micBtn = host.querySelector<HTMLButtonElement>('[data-testid="dock-mic-button"]');
    expect(micBtn).not.toBeNull();
    expect(micBtn!.disabled).toBe(false);
    act(() => {
      micBtn!.click();
    });
    expect(onMicInsecureNotice).toHaveBeenCalledTimes(1);

    const ctxEvent = new MouseEvent("contextmenu", { bubbles: true, cancelable: true });
    micBtn!.dispatchEvent(ctxEvent);
    expect(ctxEvent.defaultPrevented).toBe(true);

    const mobileInterrupt = host.querySelector<HTMLButtonElement>('[data-testid="dock-mobile-interrupt"]');
    expect(mobileInterrupt).not.toBeNull();
    act(() => {
      mobileInterrupt!.click();
    });
    expect(onInterrupt).toHaveBeenCalledTimes(1);

    act(() => {
      root!.render(
        <MemoryRouter>
          <ControlDock
            ready
            audioMode
            sttConfigured
            micInsecure={false}
            recording
            micLevel={0.4}
            handsFree={false}
            handsFreeLoading={false}
            canInterrupt={false}
            text=""
            composerRef={composerRef}
            showCaption
            transcriptOpen={false}
            volume={1}
            muted={false}
            soundCuesEnabled
            soundCuesVolume={0.6}
            currentStyle="guided"
            onTextChange={() => {}}
            onSubmitText={(e) => e.preventDefault()}
            onMicPointerDown={() => {}}
            onMicPointerUp={() => {}}
            onMicKey={() => {}}
            onToggleHandsFree={() => {}}
            onInterrupt={() => {}}
            onQuickAction={() => {}}
            onToggleCaption={() => {}}
            onToggleTranscript={() => {}}
            onVolumeChange={() => {}}
            onToggleMute={() => {}}
            onSoundCuesEnabledChange={() => {}}
            onSoundCuesVolumeChange={() => {}}
            onStyleChange={() => {}}
            onPause={() => {}}
            onRequestEnd={() => {}}
          />
        </MemoryRouter>,
      );
    });
    expect(host.querySelector('[data-testid="dock-mic-holding-hint"]')).not.toBeNull();
  });

  it("renders dual camera (capture=environment) and album inputs on SolvePage", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => Promise.resolve(new Response(JSON.stringify([]), { status: 200 }))),
    );

    const host = mountRouted(<SolvePage />, "/courses/course-1/solve", "/courses/:courseId/solve");
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 30));
    });

    const camInput = host.querySelector<HTMLInputElement>('[data-testid="solve-camera-input"]');
    const albumInput = host.querySelector<HTMLInputElement>('[data-testid="solve-album-input"]');
    expect(camInput).not.toBeNull();
    expect(camInput?.getAttribute("capture")).toBe("environment");
    expect(camInput?.getAttribute("accept")).toBe("image/*");
    expect(albumInput).not.toBeNull();
    expect(albumInput?.getAttribute("capture")).toBeNull();
    expect(host.querySelector('[data-testid="solve-camera-btn"]')).not.toBeNull();
    expect(host.querySelector('[data-testid="solve-album-btn"]')).not.toBeNull();
  });

  it("renders mobile 3-tab switcher on ReaderPage and mobile notebook switcher on NotesPage", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith("/reader") && !url.includes("/pages/")) {
          return Promise.resolve(
            new Response(
              JSON.stringify({
                course_id: "c1",
                material_id: "m1",
                title: "线性代数",
                role: "textbook",
                parse_status: "parsed",
                page_count: 2,
                sections: [{ id: "s1", title: "第一章 矩阵", page_start: 1, page_end: 2 }],
                pages: [{ page_no: 1, has_image: false, kps: [] }],
              }),
              { status: 200 },
            ),
          );
        }
        if (url.includes("/pages/1/reader")) {
          return Promise.resolve(
            new Response(
              JSON.stringify({
                course_id: "c1",
                material_id: "m1",
                material_title: "线性代数",
                page_no: 1,
                total_pages: 2,
                section_title: "第一章 矩阵",
                markdown: "矩阵乘法不满足交换律。",
                has_image: false,
                image_url: null,
                kps: [],
                quick_quiz: null,
              }),
              { status: 200 },
            ),
          );
        }
        if (url.endsWith("/api/v2/courses/c1/notes")) {
          return Promise.resolve(
            new Response(
              JSON.stringify([
                {
                  id: "n1",
                  course_id: "c1",
                  title: "矩阵笔记",
                  kp_id: null,
                  kp_name: "",
                  block_count: 1,
                  created_at: "2026-11-23T10:00:00Z",
                  updated_at: "2026-11-23T10:00:00Z",
                },
              ]),
              { status: 200 },
            ),
          );
        }
        if (url.endsWith("/api/v2/courses/c1/notes/n1")) {
          return Promise.resolve(
            new Response(
              JSON.stringify({
                id: "n1",
                course_id: "c1",
                title: "矩阵笔记",
                kp_id: null,
                kp_name: "",
                blocks: [],
                created_at: "2026-11-23T10:00:00Z",
                updated_at: "2026-11-23T10:00:00Z",
              }),
              { status: 200 },
            ),
          );
        }
        return Promise.resolve(new Response(JSON.stringify([]), { status: 200 }));
      }),
    );

    const readerHost = mountRouted(
      <ReaderPage />,
      "/courses/c1/materials/m1/read",
      "/courses/:courseId/materials/:materialId/read",
    );
    await vi.waitFor(async () => {
      await act(async () => {});
      expect(readerHost.querySelector('[data-testid="reader-mobile-tabs"]')).not.toBeNull();
      expect(readerHost.querySelector('[data-testid="reader-sections-trigger"]')).not.toBeNull();
    });

    act(() => root!.unmount());
    root = null;
    readerHost.remove();
    container = null;

    const notesHost = mountRouted(<NotesPage />, "/courses/c1/notes", "/courses/:courseId/notes");
    // The list can render before the selected note's detail and actions have loaded.
    await vi.waitFor(async () => {
      await act(async () => {});
      expect(notesHost.querySelector('[data-testid="note-block-add-btn"]')).not.toBeNull();
    });
    expect(notesHost.querySelector('[data-testid="notes-mobile-switcher"]')?.textContent).toContain("矩阵笔记");
    expect(notesHost.querySelector('[data-testid="notes-drawer-trigger"]')).not.toBeNull();
    const deleteBtn = Array.from(notesHost.querySelectorAll("button")).find((btn) =>
      btn.textContent?.includes("删除笔记"),
    );
    expect(deleteBtn).not.toBeUndefined();
    expect(deleteBtn?.parentElement?.className).toContain("hidden");
    expect(deleteBtn?.parentElement?.className).toContain("sm:inline-flex");
  });

  it("renders 2x2 large touch rating buttons on flashcard ReviewCardRunner", () => {
    const client = new QueryClient({
      defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
    });
    const host = mount(
      <QueryClientProvider client={client}>
        <ReviewCardRunner
          card={{
            id: "card-1",
            kind: "flashcard",
            front: "什么是导数？",
            back: "函数在某点的瞬时变化率。",
            kp_id: "kp-1",
            kp_name: "导数定义",
            due_at: "2026-11-25T00:00:00Z",
            state: "due",
          }}
          onAdvance={() => {}}
        />
      </QueryClientProvider>,
    );

    const revealBtn = host.querySelector<HTMLButtonElement>("button");
    expect(revealBtn).not.toBeNull();
    act(() => {
      revealBtn!.click();
    });
    const ratingButtons = Array.from(host.querySelectorAll<HTMLButtonElement>("button"));
    expect(ratingButtons).toHaveLength(4);
    for (const btn of ratingButtons) {
      expect(btn.className).toContain("min-h-12");
    }
  });

  it("configures inline and non-PiP playback attributes on LoopPackVideoDriver video elements", async () => {
    const stage = document.createElement("div");
    document.body.appendChild(stage);
    const driver = new LoopPackVideoDriver();
    await driver.mount(stage, {
      characterId: "test-tutor",
      name: "初棠",
      aspectRatio: "9:16",
      preferredTier: "loop_pack",
      anchorImage: "/anchor.png",
      reducedMotion: true,
      loopPack: {
        clips: { idle_breathe: "/idle.webm" },
        crossfadeMs: 180,
      },
    });
    const videos = Array.from(stage.querySelectorAll("video"));
    expect(videos).toHaveLength(2);
    for (const video of videos) {
      expect(video.getAttribute("playsinline")).toBe("true");
      expect(video.getAttribute("webkit-playsinline")).toBe("true");
      expect(video.disablePictureInPicture).toBe(true);
    }
    await driver.unmount();
    stage.remove();
  });
});
