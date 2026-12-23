// @vitest-environment happy-dom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "../src/app/api";
import { ConnectWizard } from "../src/features/settings/connect-wizard";
import { localAiCopy } from "../src/features/settings/local-ai-copy";
import { LocalAiDetector } from "../src/features/settings/local-ai-detector";
import t from "../src/locales/zh-CN.json";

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
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  document.cookie = "companion_csrf=; Max-Age=0; path=/";
});

describe("Local Subscription AI & Zero-API-Key Wizard", () => {
  it("scans local CLIs & Ollama runtimes and one-click connects all roles including independent checker", async () => {
    const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.includes("/api/v2/providers/local-scan")) {
        return Promise.resolve(
          Response.json({
            offline_mode: false,
            independent_checker_ready: true,
            cli_subscriptions: [
              {
                cli_id: "antigravity",
                preset_id: "antigravity",
                adapter: "antigravity-acp",
                label: "Antigravity 本机订阅",
                installed: true,
                executable_path: "C:\\Users\\demo\\AppData\\Local\\agy\\bin\\agy.exe",
                custom_path: null,
                env_var: "AGY_CLI_PATH",
                version: "agy 1.2.0",
                auth_state: "logged_in",
                available_in_current_mode: true,
                status_code: "ready",
                models: ["gemini-4-hydrogen-low", "gemini-4-hydrogen-medium"],
                recommended_models: {
                  live: "gemini-4-hydrogen-low",
                  analysis: "gemini-4-hydrogen-medium",
                  vision: "gemini-4-hydrogen-low",
                },
                login_command: "agy",
                install_command: "agy install",
                install_url: "https://antigravity.google/docs/cli/reference.md",
              },
              {
                cli_id: "claude-code",
                preset_id: "claude-code",
                adapter: "claude-cli",
                label: "Claude Code 本机订阅",
                installed: true,
                executable_path: "D:\\tools\\claude.exe",
                custom_path: null,
                env_var: "CLAUDE_CLI_PATH",
                version: "2.1.0",
                auth_state: "logged_out",
                available_in_current_mode: true,
                status_code: "cli_not_logged_in",
                models: ["sonnet", "opus"],
                recommended_models: { live: "sonnet", analysis: "sonnet", vision: "sonnet" },
                login_command: "claude auth login",
                install_command: "npm install -g @anthropic-ai/claude-code",
                install_url: "https://docs.anthropic.com/en/docs/claude-code/cli-reference",
              },
            ],
            local_runtimes: [
              {
                runtime_id: "ollama",
                preset_id: "ollama",
                adapter: "ollama",
                label: "Ollama",
                base_url: "http://127.0.0.1:11434/v1",
                reachable: true,
                models: [
                  { id: "qwen2.5vl:7b", capabilities: ["chat", "vision"] },
                  { id: "bge-m3", capabilities: ["embedding"] },
                ],
                recommended_models: {
                  live: "qwen2.5vl:7b",
                  analysis: "qwen2.5vl:7b",
                  vision: "qwen2.5vl:7b",
                  embedding: "bge-m3",
                },
                install_url: "https://ollama.com/download",
              },
            ],
            recommended_plan: {
              live: {
                source_kind: "cli",
                preset_id: "antigravity",
                adapter: "antigravity-acp",
                label: "Antigravity 本机订阅",
                base_url: null,
                model: "gemini-4-hydrogen-low",
              },
              analysis: {
                source_kind: "cli",
                preset_id: "antigravity",
                adapter: "antigravity-acp",
                label: "Antigravity 本机订阅",
                base_url: null,
                model: "gemini-4-hydrogen-medium",
              },
              vision: {
                source_kind: "cli",
                preset_id: "antigravity",
                adapter: "antigravity-acp",
                label: "Antigravity 本机订阅",
                base_url: null,
                model: "gemini-4-hydrogen-low",
              },
              checker: {
                source_kind: "runtime",
                preset_id: "ollama",
                adapter: "ollama",
                label: "Ollama",
                base_url: "http://127.0.0.1:11434/v1",
                model: "qwen2.5vl:7b",
              },
            },
          }),
        );
      }
      if (url.includes("/api/v2/providers/local-quick-connect") && init?.method === "POST") {
        return Promise.resolve(
          Response.json({
            connections: [{ id: "c-agy", provider: "antigravity-acp", label: "Antigravity", base_url: null, capabilities: [] }],
            roles: {},
            test_results: [
              { role: "live", ok: true, latency_ms: 120 },
              { role: "analysis", ok: true, latency_ms: 150 },
              { role: "vision", ok: true, latency_ms: 140 },
              { role: "checker", ok: true, latency_ms: 90 },
            ],
          }),
        );
      }
      return Promise.resolve(Response.json({}));
    });
    vi.stubGlobal("fetch", fetchMock);

    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const onApplied = vi.fn();
    const host = mount(
      <QueryClientProvider client={client}>
        <LocalAiDetector onApplied={onApplied} />
      </QueryClientProvider>,
    );

    const scanBtn = host.querySelector<HTMLButtonElement>('[data-testid="scan-local-ai-btn"]');
    expect(scanBtn).toBeTruthy();
    await act(async () => scanBtn!.click());

    await vi.waitFor(() =>
      expect(host.querySelector('[data-testid="local-ai-recommended-banner"]')).toBeTruthy(),
    );
    expect(host.textContent).toContain(localAiCopy.independentCheckerBadge);
    expect(host.textContent).toContain("claude auth login");
    expect(host.textContent).toContain("qwen2.5vl:7b");

    const applyBtn = host.querySelector<HTMLButtonElement>('[data-testid="quick-connect-recommended-btn"]');
    expect(applyBtn).toBeTruthy();
    await act(async () => applyBtn!.click());

    await vi.waitFor(() => expect(onApplied).toHaveBeenCalledOnce());
    expect(host.querySelector('[data-testid="local-quick-test-results"]')?.textContent).toContain("120 ms");
  });

  it("lets Ollama connect without API key by probing local models and binding role_models", async () => {
    vi.spyOn(api, "GET").mockImplementation((path: string) => {
      if (path === "/api/v2/providers/presets") {
        return Promise.resolve({
          data: [
            {
              id: "ollama",
              label: "Ollama",
              adapter: "ollama",
              base_url: "http://127.0.0.1:11434/v1",
              free_tier_note: "在你的电脑上运行",
              requires_api_key: false,
              requires_base_url: true,
              models: {},
              key_guide: ["启动 Ollama"],
            },
          ],
          response: { ok: true, status: 200 },
        }) as never;
      }
      if (path === "/api/v2/settings/model-roles") {
        const m = { connection_id: "c-ollama", model: "qwen2.5vl:7b", params: {} };
        return Promise.resolve({
          data: { live: m, analysis: m, vision: m },
          response: { ok: true, status: 200 },
        }) as never;
      }
      return Promise.resolve({ data: { stt_configured: false }, response: { ok: true, status: 200 } }) as never;
    });

    vi.stubGlobal(
      "fetch",
      vi.fn(() =>
        Promise.resolve(
          Response.json({
            models: ["qwen2.5vl:7b", "bge-m3"],
            capabilities: { "qwen2.5vl:7b": ["chat", "vision"], "bge-m3": ["embedding"] },
            recommended_models: {
              live: "qwen2.5vl:7b",
              analysis: "qwen2.5vl:7b",
              vision: "qwen2.5vl:7b",
              embedding: "bge-m3",
            },
          }),
        ),
      ),
    );

    const postSpy = vi
      .spyOn(api, "POST")
      .mockResolvedValueOnce({ data: { id: "c-ollama" }, response: { ok: true, status: 201 } } as never)
      .mockResolvedValueOnce({
        data: [
          { role: "live", ok: true },
          { role: "analysis", ok: true },
          { role: "vision", ok: true },
        ],
        response: { ok: true, status: 200 },
      } as never);

    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const host = mount(
      <QueryClientProvider client={client}>
        <ConnectWizard />
      </QueryClientProvider>,
    );

    await vi.waitFor(() => expect(host.querySelector('[data-testid="preset-card-ollama"]')).toBeTruthy());
    await act(async () => host.querySelector<HTMLElement>('[data-testid="preset-card-ollama"]')!.click());

    // Primary mandatory API key field must NOT appear for Ollama
    expect(host.querySelector('input[name="api_key"]')).toBeNull();
    expect(host.querySelector('input[name="base_url"]')).toBeTruthy();

    const probeBtn = host.querySelector<HTMLButtonElement>('[data-testid="wizard-probe-models-btn"]');
    expect(probeBtn).toBeTruthy();
    await act(async () => probeBtn!.click());

    const modelInput = host.querySelector<HTMLInputElement>('input[name="model_id"]');
    await vi.waitFor(() => expect(modelInput?.value).toBe("qwen2.5vl:7b"));

    const saveBtn = Array.from(host.querySelectorAll("button")).find(
      (b) => b.textContent === t.connectWizard.saveAndTest,
    );
    await act(async () => saveBtn!.click());

    await vi.waitFor(() => expect(host.textContent).toContain(t.connectWizard.readyTitle));
    expect(postSpy).toHaveBeenNthCalledWith(
      1,
      "/api/v2/providers/connections",
      expect.objectContaining({
        body: expect.objectContaining({
          preset_id: "ollama",
          api_key: "",
          role_models: {
            live: "qwen2.5vl:7b",
            analysis: "qwen2.5vl:7b",
            vision: "qwen2.5vl:7b",
            embedding: "bge-m3",
          },
        }),
      }),
    );
  });

  it("asks what a second service is for and gives it only that work", async () => {
    const first = { connection_id: "first", model: "model-of-the-first", params: {} };
    vi.spyOn(api, "GET").mockImplementation((path: string) => {
      const answers: Record<string, unknown> = {
        "/api/v2/providers/presets": [{
          id: "second", label: "Second", adapter: "openai-compatible", base_url: "https://second.example/v1",
          free_tier_note: "", requires_api_key: true, requires_base_url: true,
          models: { live: "fast", analysis: "thorough" }, key_guide: [],
        }],
        "/api/v2/settings/model-roles": { live: first, analysis: first, vision: first },
        "/api/v2/providers/connections": [{ id: "first", label: "First", provider: "openai-compatible" }],
      };
      return Promise.resolve({ data: answers[path] ?? {}, response: { ok: true, status: 200 } }) as never;
    });
    const postSpy = vi.spyOn(api, "POST")
      .mockResolvedValueOnce({ data: { id: "c-second" }, response: { ok: true, status: 201 } } as never)
      .mockResolvedValueOnce({ data: [], response: { ok: true, status: 200 } } as never);
    const host = mount(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <ConnectWizard />
      </QueryClientProvider>,
    );
    await vi.waitFor(() => expect(host.querySelector('[data-testid="preset-card-second"]')).toBeTruthy());
    await act(async () => host.querySelector<HTMLElement>('[data-testid="preset-card-second"]')!.click());

    const work = (name: string) => host.querySelector<HTMLInputElement>(`input[name="use_for_${name}"]`);
    await vi.waitFor(() => expect(host.textContent).toContain("First · model-of-the-first"));
    expect([work("live")!.checked, work("analysis")!.checked, work("checker")!.checked]).toEqual([false, false, true]);
    expect(work("vision")).toBeNull();
    await act(async () => work("analysis")!.click());

    const key = host.querySelector<HTMLInputElement>('input[name="api_key"]')!;
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(key, "isolated-test-key");
      key.dispatchEvent(new Event("input", { bubbles: true }));
    });
    const save = Array.from(host.querySelectorAll("button")).find((b) => b.textContent === t.connectWizard.saveAndTest);
    await act(async () => save!.click());
    await vi.waitFor(() => expect(postSpy).toHaveBeenCalledTimes(2));
    const { body } = postSpy.mock.calls[0]![1] as unknown as { body: { use_for: string[] } };
    expect(body.use_for).toEqual(["analysis", "checker"]);
  });

  it("surfaces actionable terminal login command when a local CLI probe reports provider_cli_not_logged_in", async () => {
    vi.spyOn(api, "GET").mockImplementation((path: string) => {
      if (path === "/api/v2/providers/presets") {
        return Promise.resolve({
          data: [
            {
              id: "claude-code",
              label: "Claude Code 本机订阅",
              adapter: "claude-cli",
              free_tier_note: "免密钥",
              requires_api_key: false,
              requires_base_url: false,
              models: { live: "sonnet", analysis: "sonnet", vision: "sonnet" },
              key_guide: [],
            },
          ],
          response: { ok: true, status: 200 },
        }) as never;
      }
      return Promise.resolve({ data: {}, response: { ok: true, status: 200 } }) as never;
    });

    vi.spyOn(api, "POST")
      .mockResolvedValueOnce({ data: { id: "c-claude" }, response: { ok: true, status: 201 } } as never)
      .mockResolvedValueOnce({
        data: [{ role: "live", ok: false, code: "provider_cli_not_logged_in" }],
        response: { ok: true, status: 200 },
      } as never);

    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const host = mount(
      <QueryClientProvider client={client}>
        <ConnectWizard />
      </QueryClientProvider>,
    );

    await vi.waitFor(() => expect(host.querySelector('[data-testid="preset-card-claude-code"]')).toBeTruthy());
    await act(async () => host.querySelector<HTMLElement>('[data-testid="preset-card-claude-code"]')!.click());

    const saveBtn = Array.from(host.querySelectorAll("button")).find(
      (b) => b.textContent === t.connectWizard.saveAndTest,
    );
    await act(async () => saveBtn!.click());

    await vi.waitFor(() => expect(host.querySelector('[data-testid="cli-error-fix-notice"]')).toBeTruthy());
    expect(host.textContent).toContain("claude auth login");
  });
});
