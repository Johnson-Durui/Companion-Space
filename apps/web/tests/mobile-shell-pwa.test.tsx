// @vitest-environment happy-dom
import { readFileSync, existsSync } from "node:fs";
import { resolve } from "node:path";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { applyTutorTheme, TUTOR_THEMES } from "../src/styles/tutor-themes";
import { MobileAccessCard, QrMatrixSvg } from "../src/features/settings/mobile-access-card";
import { UnlockSession } from "../src/features/settings/security";
import type { SessionStatus } from "../src/app/api";
import { Dialog, Toaster, UnsavedBar, toast } from "../src/ui";

const publicDir = resolve(__dirname, "../public");

let container: HTMLDivElement;
let root: Root;

function createTestQueryClient() {
  return new QueryClient({
    defaultOptions: {
      queries: { retry: false },
      mutations: { retry: false },
    },
  });
}

async function flush() {
  await act(async () => {
    await new Promise((r) => setTimeout(r, 20));
  });
}

beforeEach(() => {
  (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
  toast.clear();
});

afterEach(() => {
  act(() => {
    root.unmount();
  });
  container.remove();
  document.head.querySelectorAll('meta[name="theme-color"]').forEach((m) => m.remove());
  document.body.querySelectorAll('[data-surface="stage"]').forEach((el) => el.remove());
  vi.restoreAllMocks();
});

describe("PWA manifest, icons, service worker, and dynamic theme-color", () => {
  it("ships valid standalone manifest.webmanifest, icon assets, and API-safe sw.js", () => {
    const manifestPath = resolve(publicDir, "manifest.webmanifest");
    const swPath = resolve(publicDir, "sw.js");
    expect(existsSync(manifestPath)).toBe(true);
    expect(existsSync(swPath)).toBe(true);
    expect(existsSync(resolve(publicDir, "icons/icon-192.png"))).toBe(true);
    expect(existsSync(resolve(publicDir, "icons/icon-512.png"))).toBe(true);
    expect(existsSync(resolve(publicDir, "icons/icon-maskable-512.png"))).toBe(true);
    expect(existsSync(resolve(publicDir, "apple-touch-icon.png"))).toBe(true);

    const manifest = JSON.parse(readFileSync(manifestPath, "utf8")) as {
      short_name: string;
      display: string;
      icons: Array<{ src: string; sizes: string; purpose?: string }>;
    };
    expect(manifest.short_name).toBe("伴学空间");
    expect(manifest.display).toBe("standalone");
    expect(manifest.icons.some((icon) => icon.sizes === "192x192")).toBe(true);
    expect(manifest.icons.some((icon) => icon.sizes === "512x512")).toBe(true);
    expect(manifest.icons.some((icon) => icon.purpose === "maskable")).toBe(true);

    const sw = readFileSync(swPath, "utf8");
    expect(sw).toContain('url.pathname.startsWith("/api/")');
    expect(sw).toContain('request.mode === "navigate"');
  });

  it("syncs meta[name=theme-color] with tutor theme on desk and preserves stage dark color", () => {
    const meta = document.createElement("meta");
    meta.name = "theme-color";
    meta.content = "#F6F5F2";
    document.head.appendChild(meta);

    applyTutorTheme("chutang", "tutor-chutang");
    expect(meta.content).toBe(TUTOR_THEMES.chutang.themeColor);

    const stage = document.createElement("div");
    stage.setAttribute("data-surface", "stage");
    document.body.appendChild(stage);
    meta.content = "#0E1116";
    applyTutorTheme("xuechuan", "tutor-xuechuan");
    expect(meta.content).toBe("#0E1116");
  });
});

describe("mobile shell responsive primitives", () => {
  it("renders Dialog with mobile bottom-sheet scrollable body and 44px close button", () => {
    act(() => {
      root.render(
        <Dialog open onOpenChange={() => {}} title="连接 AI 服务" size="lg">
          <div data-testid="dialog-body-content">预设列表</div>
        </Dialog>,
      );
    });
    const body = document.body.querySelector('[data-testid="dialog-body-content"]');
    expect(body).not.toBeNull();
    expect(body?.parentElement?.className).toContain("overflow-y-auto");
    const closeBtn = document.body.querySelector('button[aria-label="关闭"]');
    expect(closeBtn?.className).toContain("h-11");
    expect(closeBtn?.className).toContain("w-11");
  });

  it("offsets Toaster and UnsavedBar above mobile bottom tab bar", () => {
    act(() => {
      toast.info("已保存");
      root.render(
        <>
          <UnsavedBar dirty onSave={() => {}} onDiscard={() => {}} warnOnUnload={false} />
          <Toaster mobileBottomOffset />
        </>,
      );
    });
    const unsaved = container.querySelector('[data-testid="unsaved-bar"]');
    expect(unsaved?.className).toContain("4.5rem");
    const region = container.querySelector('[aria-label="通知"]');
    expect(region?.className).toContain("4.75rem");
  });
});

describe("MobileAccessCard & QrMatrixSvg", () => {
  it("renders inline pure SVG QR matrix with quiet zone", () => {
    act(() => {
      root.render(<QrMatrixSvg modules={["101", "010", "111"]} label="扫码连接" />);
    });
    const svg = container.querySelector('[data-testid="mobile-qr-svg"]');
    expect(svg).not.toBeNull();
    expect(svg?.getAttribute("viewBox")).toBe("0 0 11 11");
    const path = svg?.querySelector("path");
    expect(path?.getAttribute("d")).toContain("M4,4h1v1h-1z");
  });

  it("renders disabled loopback launch commands and Add-to-Home-Screen guide", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          enabled: false,
          bind_host: "127.0.0.1",
          port: 8000,
          lan_ip: null,
          lan_candidates: [],
          base_url: null,
          pair_url: null,
          pair_pin: null,
          expires_in_seconds: 0,
          pairing_locked: false,
          qr_modules: [],
          active_mobile_sessions: 0,
          is_https: false,
          mic_requires_https_note: true,
          launch_commands: {
            windows: "start.bat --mobile",
            powershell: ".\\start.ps1 -Mobile",
            posix: "./start.sh --mobile",
          },
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      ),
    );

    const qc = createTestQueryClient();
    act(() => {
      root.render(
        <QueryClientProvider client={qc}>
          <MemoryRouter>
            <MobileAccessCard />
          </MemoryRouter>
        </QueryClientProvider>,
      );
    });
    await flush();
    expect(container.textContent).toContain(".\\start.ps1 -Mobile");
    expect(container.textContent).toContain("添加到主屏幕");
  });

  it("renders enabled QR + PIN + active session revoke controls and lock warning", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          enabled: true,
          bind_host: "0.0.0.0",
          port: 8000,
          lan_ip: "192.168.1.25",
          lan_candidates: ["192.168.1.25"],
          base_url: "http://192.168.1.25:8000",
          pair_url: "http://192.168.1.25:8000/?pair=tok123",
          pair_pin: "482910",
          expires_in_seconds: 540,
          pairing_locked: true,
          qr_modules: ["101", "010", "101"],
          active_mobile_sessions: 2,
          is_https: false,
          mic_requires_https_note: true,
          launch_commands: {
            windows: "start.bat --mobile",
            powershell: ".\\start.ps1 -Mobile",
            posix: "./start.sh --mobile",
          },
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      ),
    );

    const qc = createTestQueryClient();
    act(() => {
      root.render(
        <QueryClientProvider client={qc}>
          <MemoryRouter>
            <MobileAccessCard />
          </MemoryRouter>
        </QueryClientProvider>,
      );
    });
    await flush();
    expect(container.querySelector('[data-testid="mobile-qr-svg"]')).not.toBeNull();
    expect(container.querySelector('[data-testid="mobile-pair-pin"]')?.textContent).toBe("482 910");
    expect(container.textContent).toContain("已连接手机：2 台");
    expect(container.textContent).toContain("断开所有手机");
    expect(container.textContent).toContain("输错次数过多");
  });
});

describe("UnlockSession mobile pairing flow", () => {
  it("auto-consumes ?pair= token and strips it from browser URL", async () => {
    window.history.replaceState(null, "", "/?pair=secret-qr-token");
    const capturedBodies: unknown[] = [];
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const req = input instanceof Request ? input : new Request(input, init);
      const text = await req.clone().text();
      if (text) capturedBodies.push(JSON.parse(text));
      return new Response(
        JSON.stringify({
          state: "ready",
          password_enabled: false,
          key_storage: "credential_store",
          warning: null,
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    });

    const qc = createTestQueryClient();
    const session: SessionStatus = {
      state: "pairing_required",
      password_enabled: false,
      key_storage: "credential_store",
      warning: null,
    };

    act(() => {
      root.render(
        <QueryClientProvider client={qc}>
          <MemoryRouter>
            <UnlockSession session={session} />
          </MemoryRouter>
        </QueryClientProvider>,
      );
    });
    await flush();

    expect(window.location.search).toBe("");
    expect(fetchSpy).toHaveBeenCalledTimes(1);
    expect(capturedBodies).toEqual([{ token: "secret-qr-token" }]);
  });
});
