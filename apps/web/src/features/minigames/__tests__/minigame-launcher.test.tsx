// @vitest-environment happy-dom
import { act, createRef } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MinigameLauncher, type MinigameLauncherHandle } from "../minigame-launcher";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let root: Root;
let container: HTMLDivElement;
const requests: Array<{ url: string; payload: Record<string, unknown> }> = [];
const launcher = createRef<MinigameLauncherHandle>();

beforeEach(() => {
  requests.length = 0;
  vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit) => {
    requests.push({ url, payload: JSON.parse(String(init.body)) });
    return new Response(null, { status: 409 });
  }));
  container = document.body.appendChild(document.createElement("div"));
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
  vi.unstubAllGlobals();
});

function renderLauncher({ deckId, slideNo }: { deckId?: string; slideNo?: number } = {}) {
  act(() => root.render(
    <MinigameLauncher
      ref={launcher}
      courseId="course"
      lessonId="lesson"
      kpId="teacher-topic"
      deckId={deckId}
      slideNo={slideNo}
      open
      hideTrigger
    />,
  ));
}

async function pickConceptMatch() {
  const button = document.querySelector<HTMLButtonElement>('[data-testid="minigame-pick-concept_match"]');
  expect(button).not.toBeNull();
  await act(async () => button!.click());
  expect(requests).toHaveLength(1);
  return requests[0];
}

describe("classroom minigame launch target", () => {
  it("lets the server resolve the selected slide's topic for a quick game", async () => {
    renderLauncher({ deckId: "classroom-deck", slideNo: 2 });

    const { url, payload } = await pickConceptMatch();
    expect(url).toBe("/api/v2/lessons/lesson/minigames/launch");
    expect(payload).toMatchObject({ mechanic: "concept_match", deck_id: "classroom-deck", slide_no: 2 });
    expect(payload).not.toHaveProperty("kp_id");
  });

  it("uses the directly launched world slide even before the classroom updates its props", async () => {
    renderLauncher({ deckId: "classroom-deck", slideNo: 1 });

    await act(async () => launcher.current!.launchPlayableWorld({ slideNo: 2, emitToBoard: true }));
    expect(requests).toHaveLength(1);
    expect(requests[0].payload).toMatchObject({
      mechanic: "playable_world",
      deck_id: "classroom-deck",
      slide_no: 2,
      emit_to_board: true,
    });
    expect(requests[0].payload).not.toHaveProperty("kp_id");
  });

  it("keeps the current lesson topic when no slide was selected", async () => {
    renderLauncher({ deckId: "classroom-deck" });

    const { payload } = await pickConceptMatch();
    expect(payload.kp_id).toBe("teacher-topic");
    expect(payload).not.toHaveProperty("slide_no");
  });
});
