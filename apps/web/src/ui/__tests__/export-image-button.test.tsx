// @vitest-environment happy-dom
import { act, createRef } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ExportImageButton, serializeElementToSvgMarkup } from "../export-image-button";

let container: HTMLDivElement;
let root: Root;

beforeEach(() => {
  (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => {
    root.unmount();
  });
  container.remove();
  vi.restoreAllMocks();
});

function render(node: React.ReactNode) {
  act(() => {
    root.render(node);
  });
}

describe("ExportImageButton", () => {
  it("serializes a target card into valid SVG foreignObject markup", async () => {
    const card = document.createElement("section");
    card.textContent = "课后战报卡片";
    document.body.appendChild(card);

    const result = await serializeElementToSvgMarkup(card);
    expect(result.svgMarkup).toContain("<svg ");
    expect(result.svgMarkup).toContain("<foreignObject");
    expect(result.svgMarkup).toContain("课后战报卡片");
    expect(result.width).toBeGreaterThan(0);
    expect(result.height).toBeGreaterThan(0);

    card.remove();
  });

  it("downloads a high-DPI PNG blob and invokes onExported", async () => {
    const target = document.createElement("div");
    target.textContent = "Poster";
    document.body.appendChild(target);
    const targetRef = createRef<HTMLDivElement>();
    (targetRef as { current: HTMLDivElement | null }).current = target;

    const sampleBlob = new Blob(["png-bytes"], { type: "image/png" });
    const renderStub = vi.fn().mockResolvedValue(sampleBlob);
    const onExported = vi.fn();
    const createUrlSpy = vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:poster-1");
    const revokeUrlSpy = vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => {});
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});

    render(
      <ExportImageButton
        targetRef={targetRef}
        filename="lesson-recap"
        scale={2}
        renderToBlob={renderStub}
        onExported={onExported}
      />,
    );

    const button = container.querySelector("button")!;
    await act(async () => {
      button.click();
      await Promise.resolve();
    });

    expect(renderStub).toHaveBeenCalledWith(target, { scale: 2 });
    expect(createUrlSpy).toHaveBeenCalledWith(sampleBlob);
    expect(clickSpy).toHaveBeenCalledTimes(1);
    expect(onExported).toHaveBeenCalledWith(sampleBlob, "download");
    expect(container.querySelector('[role="status"]')?.textContent).toBe("已保存");
    expect(revokeUrlSpy).toBeDefined();

    target.remove();
  });

  it("gracefully falls back to PNG download when clipboard image write is unavailable", async () => {
    const target = document.createElement("div");
    document.body.appendChild(target);
    const targetRef = createRef<HTMLDivElement>();
    (targetRef as { current: HTMLDivElement | null }).current = target;

    const blob = new Blob(["png-data"], { type: "image/png" });
    const renderStub = vi.fn().mockResolvedValue(blob);
    const onExported = vi.fn();
    vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:fallback-1");
    vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => {});
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});

    Object.defineProperty(navigator, "clipboard", {
      value: undefined,
      configurable: true,
    });

    render(
      <ExportImageButton
        targetRef={targetRef}
        allowCopy
        renderToBlob={renderStub}
        onExported={onExported}
      />,
    );

    const buttons = container.querySelectorAll("button");
    expect(buttons.length).toBe(2);

    await act(async () => {
      buttons[1].click();
      await Promise.resolve();
    });

    expect(clickSpy).toHaveBeenCalledTimes(1);
    expect(onExported).toHaveBeenCalledWith(blob, "download");
    expect(container.querySelector('[role="status"]')?.textContent).toBe("已改存PNG");

    target.remove();
  });

  it("copies PNG directly when ClipboardItem and navigator.clipboard.write succeed", async () => {
    const target = document.createElement("div");
    document.body.appendChild(target);
    const targetRef = createRef<HTMLDivElement>();
    (targetRef as { current: HTMLDivElement | null }).current = target;

    const blob = new Blob(["png-copy"], { type: "image/png" });
    const renderStub = vi.fn().mockResolvedValue(blob);
    const onExported = vi.fn();
    const writeSpy = vi.fn().mockResolvedValue(undefined);

    class StubClipboardItem {
      items: Record<string, Blob>;
      constructor(items: Record<string, Blob>) {
        this.items = items;
      }
    }

    Object.defineProperty(navigator, "clipboard", {
      value: { write: writeSpy },
      configurable: true,
    });
    const prevItem = (globalThis as { ClipboardItem?: unknown }).ClipboardItem;
    (globalThis as { ClipboardItem?: unknown }).ClipboardItem = StubClipboardItem;

    try {
      render(
        <ExportImageButton
          targetRef={targetRef}
          allowCopy
          renderToBlob={renderStub}
          onExported={onExported}
        />,
      );

      const copyBtn = container.querySelectorAll("button")[1];
      await act(async () => {
        copyBtn.click();
        await Promise.resolve();
      });

      expect(writeSpy).toHaveBeenCalledTimes(1);
      expect(onExported).toHaveBeenCalledWith(blob, "copy");
      expect(container.querySelector('[role="status"]')?.textContent).toBe("已复制");
    } finally {
      (globalThis as { ClipboardItem?: unknown }).ClipboardItem = prevItem;
      target.remove();
    }
  });

  it("surfaces error state cleanly without crashing when export throws", async () => {
    const target = document.createElement("div");
    document.body.appendChild(target);
    const targetRef = createRef<HTMLDivElement>();
    (targetRef as { current: HTMLDivElement | null }).current = target;

    const renderStub = vi.fn().mockRejectedValue(new Error("canvas_failed"));
    const onError = vi.fn();

    render(
      <ExportImageButton
        targetRef={targetRef}
        renderToBlob={renderStub}
        onError={onError}
      />,
    );

    const btn = container.querySelector("button")!;
    await act(async () => {
      btn.click();
      await Promise.resolve();
    });

    expect(onError).toHaveBeenCalledTimes(1);
    expect(container.querySelector('[role="alert"]')?.textContent).toBe("导出失败");

    target.remove();
  });
});
