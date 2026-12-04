// @vitest-environment happy-dom
import { act, createRef } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";
import { VideoDriverManager } from "@companion-space/avatar-engine/driver-manager";
import type { BoardTargetDirective, VideoAvatarRuntimeConfig } from "@companion-space/avatar-engine/types";
import {
  TutorVideoBox,
  type TutorVideoBoxHandle,
  type TutorVideoBoxLabels,
} from "@companion-space/avatar-engine/video-box";
import type { Block, Page } from "../board";
import { BoardPanel } from "../board-panel";
import {
  computeBoardTargetVector,
  extractSelectedBoardLine,
  resolveBoardTargetElement,
  toSelectedTargetWirePayload,
} from "../board-target";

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

afterEach(() => {
  if (root) {
    act(() => root!.unmount());
    root = null;
  }
  container?.remove();
  container = null;
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("Whiteboard Target Binding (DeepTutor-inspired line selection & responsive DOM geometry)", () => {
  it("computes real DOM relative vectors across desktop split, board-first draggable PiP, and mobile layouts", () => {
    // Desktop split: avatar on left, geometry proof line 2 on right
    const splitVec = computeBoardTargetVector(
      { left: 16, top: 60, width: 340, height: 600 },
      { left: 420, top: 240, width: 580, height: 42 },
      "split",
      "point",
      "proof.2",
      4,
    );
    expect(splitVec.active).toBe(true);
    expect(splitVec.x).toBeGreaterThan(0.5);
    expect(splitVec.x).toBeLessThanOrEqual(1);
    expect(Math.abs(splitVec.y)).toBeLessThan(0.3);
    expect(splitVec.targetId).toBe("proof.2");
    expect(splitVec.layout).toBe("split");

    // Board-first PiP dragged to the RIGHT of the highlighted line -> avatar turns LEFT (x < 0)
    const pipRightVec = computeBoardTargetVector(
      { left: 900, top: 80, width: 160, height: 284 },
      { left: 260, top: 260, width: 420, height: 36 },
      "board-first",
      "point",
      "proof.2",
    );
    expect(pipRightVec.x).toBeLessThan(-0.5);
    expect(pipRightVec.y).toBeGreaterThan(0.2);

    // Mobile vertical stack: avatar above whiteboard -> avatar gazes downward (y > 0.5, |x| small)
    const mobileVec = computeBoardTargetVector(
      { left: 100, top: 56, width: 190, height: 320 },
      { left: 24, top: 440, width: 340, height: 44 },
      "mobile",
      "point",
      "proof.2",
    );
    expect(Math.abs(mobileVec.x)).toBeLessThan(0.15);
    expect(mobileVec.y).toBeGreaterThan(0.6);
  });

  it("extracts exact selected whiteboard line text and wire payload for tutor turns", () => {
    const pages: Page[] = [
      {
        id: "page-1",
        blocks: [
          {
            id: "proof-1",
            type: "steps",
            title: "Proof Steps",
            content: "Step 1: AB = AC\nStep 2: angle B = angle C\nStep 3: triangle ABD congruent to ACD",
          },
        ],
      },
    ];
    const selected = extractSelectedBoardLine(pages, "proof-1.2", "student");
    expect(selected).not.toBeNull();
    expect(selected?.block_id).toBe("proof-1");
    expect(selected?.line).toBe(2);
    expect(selected?.text).toContain("Step 2");

    const wire = toSelectedTargetWirePayload(selected);
    expect(wire).toEqual({
      target: "proof-1.2",
      block_id: "proof-1",
      line: 2,
      text: "Step 2: angle B = angle C",
    });
  });

  it("highlights a clicked board line, exposes the selected-line context bar, and resolves its DOM node", () => {
    const blocks: Block[] = [
      {
        id: "proof-1",
        type: "steps",
        title: "Derivation",
        content: "x + 1 = 3\nx = 2\n2x = 4",
      },
    ];
    const selectedTargets: string[] = [];
    const askedTargets: string[] = [];
    let cleared = false;

    const selectedLine = extractSelectedBoardLine(
      [{ id: "page-1", blocks }],
      "proof-1.2",
      "student",
    );

    const host = mount(
      <BoardPanel
        title="Classroom"
        stage="teaching"
        board={blocks}
        dividers={[]}
        answeredCards={[]}
        selectedLine={selectedLine}
        ready
        reducedMotion
        trayKey="closed"
        onLocate={() => {}}
        onSelectLine={(target) => selectedTargets.push(target)}
        onClearSelectedLine={() => {
          cleared = true;
        }}
        onAskSelectedLine={(sel) => askedTargets.push(sel.target)}
      />,
    );

    const line2 = resolveBoardTargetElement(host, "proof-1.2");
    expect(line2).not.toBeNull();
    expect(line2?.getAttribute("data-selected-line")).toBe("true");

    const bar = host.querySelector('[data-testid="board-selected-line-bar"]');
    expect(bar).not.toBeNull();
    expect(bar?.getAttribute("data-selected-target")).toBe("proof-1.2");

    // Clicking line 3 triggers onSelectLine("proof-1.3")
    const line3 = resolveBoardTargetElement(host, "proof-1.3")!;
    act(() => {
      line3.click();
    });
    expect(selectedTargets).toEqual(["proof-1.3"]);

    // Clicking ask-selected-line and clear-selected-line fire their callbacks cleanly
    const askBtn = host.querySelector<HTMLButtonElement>('[data-testid="ask-selected-line"]')!;
    const clearBtn = host.querySelector<HTMLButtonElement>('[data-testid="clear-selected-line"]')!;
    act(() => {
      askBtn.click();
      clearBtn.click();
    });
    expect(askedTargets).toEqual(["proof-1.2"]);
    expect(cleared).toBe(true);
  });

  it("preserves imperative TutorVideoBox.setBoardTarget across gen increments when boardTarget prop is omitted (Defect 3 regression)", () => {
    const setTargetSpy = vi.spyOn(VideoDriverManager.prototype, "setBoardTarget");
    const mountSpy = vi.spyOn(VideoDriverManager.prototype, "mount").mockResolvedValue();
    const unmountSpy = vi.spyOn(VideoDriverManager.prototype, "unmount").mockResolvedValue();

    const ref = createRef<TutorVideoBoxHandle>();
    const config: VideoAvatarRuntimeConfig = {
      characterId: "tutor-xuechuan",
      name: "Xuechuan",
      aspectRatio: "9:16",
      preferredTier: "static",
      anchorImage: "/static/avatars/packs/tutor-xuechuan/anchor.webp",
      loopPack: {
        crossfadeMs: 180,
        clips: {},
        stills: {},
      },
    };
    const labels: TutorVideoBoxLabels = {
      tiers: {
        static: "Static",
        puppet: "2.5D",
        loop_pack: "Video",
        local_sidecar: "Local",
        cloud_live: "Cloud",
      },
      toggleCaption: "Caption",
      switchToFree: "Free",
      degradedPrefix: "Notice",
      dismissNotice: "Dismiss",
    };

    mount(
      <TutorVideoBox
        ref={ref}
        config={config}
        pose="idle_companion"
        emotion="warm"
        gen={1}
        statusLabel="Ready"
        labels={labels}
      />,
    );

    // Uncontrolled mount must NOT clear imperative board targets with null
    expect(setTargetSpy).not.toHaveBeenCalled();

    const directive: BoardTargetDirective = {
      active: true,
      x: 0.82,
      y: -0.1,
      mode: "point",
      targetId: "proof-1.2",
      layout: "split",
      gen: 1,
    };
    act(() => {
      ref.current?.setBoardTarget?.(directive, 1);
    });
    expect(setTargetSpy).toHaveBeenCalledTimes(1);
    expect(setTargetSpy).toHaveBeenLastCalledWith(directive, 1);

    // Re-rendering with a new gen while still omitting boardTarget must NOT wipe the imperative target
    act(() => {
      root!.render(
        <TutorVideoBox
          ref={ref}
          config={config}
          pose="lecturing"
          emotion="focused"
          gen={2}
          statusLabel="Speaking"
          labels={labels}
        />,
      );
    });
    expect(setTargetSpy).toHaveBeenCalledTimes(1);

    // Passing an explicit controlled boardTarget={null} DOES propagate clear
    act(() => {
      root!.render(
        <TutorVideoBox
          ref={ref}
          config={config}
          pose="idle_companion"
          emotion="warm"
          boardTarget={null}
          gen={3}
          statusLabel="Ready"
          labels={labels}
        />,
      );
    });
    expect(setTargetSpy).toHaveBeenCalledTimes(2);
    expect(setTargetSpy).toHaveBeenLastCalledWith(null, 3);

    setTargetSpy.mockRestore();
    mountSpy.mockRestore();
    unmountSpy.mockRestore();
  });
});
