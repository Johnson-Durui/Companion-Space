// @vitest-environment happy-dom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import t from "../src/locales/zh-CN.json";
import { Toaster } from "../src/ui";
import { useCopy } from "../src/ui/use-copy";

function CopyButton() {
  const { copied, copy } = useCopy();
  return <button type="button" onClick={() => void copy("k = 3")}>{copied === "k = 3" ? "copied" : "copy"}</button>;
}

describe("copy buttons", () => {
  let host: HTMLDivElement;
  let root: Root;
  const button = () => host.querySelector("button")!;
  const press = async () => act(async () => { button().click(); });

  beforeEach(async () => {
    (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
    vi.useFakeTimers();
    host = document.body.appendChild(document.createElement("div"));
    root = createRoot(host);
    await act(async () => root.render(<><CopyButton /><Toaster /></>));
  });

  afterEach(async () => {
    await act(async () => root.unmount());
    host.remove();
    vi.useRealTimers();
    Reflect.deleteProperty(navigator, "clipboard");
    Reflect.deleteProperty(document, "execCommand");
  });

  it("says copied for two seconds when the text is on the clipboard", async () => {
    const writeText = vi.fn(async () => undefined);
    Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText } });
    await press();
    expect(writeText).toHaveBeenCalledWith("k = 3");
    expect(button().textContent).toBe("copied");
    await act(async () => { vi.advanceTimersByTime(2000); });
    expect(button().textContent).toBe("copy");
  });

  it("uses the older way on a phone that reads the app over plain http", async () => {
    Object.defineProperty(navigator, "clipboard", { configurable: true, value: undefined });
    const execCommand = vi.fn(() => true);
    Object.defineProperty(document, "execCommand", { configurable: true, value: execCommand });
    await press();
    expect(execCommand).toHaveBeenCalledWith("copy");
    expect(button().textContent).toBe("copied");
  });

  it("claims nothing and says what to do when the browser refuses", async () => {
    Object.defineProperty(navigator, "clipboard", { configurable: true, value: undefined });
    await press();
    expect(button().textContent).toBe("copy");
    expect(document.body.textContent).toContain(t.common.copyFailed);
  });
});
