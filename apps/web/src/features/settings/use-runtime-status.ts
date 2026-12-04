import { useQuery } from "@tanstack/react-query";
import { browserApiFetch } from "@companion-space/api-client";
import { ensureOK } from "../../app/api";

export type RuntimeRole = "live" | "analysis" | "checker" | "vision" | "embedding" | "stt" | "tts";

export interface RuntimeCapability {
  state: "configured" | "ready" | "missing" | "blocked" | "analysis_fallback";
  label?: string | null;
  model?: string | null;
  local?: boolean | null;
  reason_code?: string | null;
}

interface RuntimeStatus {
  mode: "online" | "offline";
  capabilities: Partial<Record<RuntimeRole, RuntimeCapability>>;
}

export interface RuntimeTestResult {
  role: RuntimeRole;
  ok: boolean;
  latency_ms: number;
  code?: string | null;
}

export const runtimeStatusKey = ["runtime-status"] as const;

async function fetchRuntimeStatus(): Promise<RuntimeStatus> {
  const response = await browserApiFetch("/api/v2/settings/runtime");
  ensureOK(response, response.ok ? undefined : await response.json().catch(() => undefined));
  const status = await response.json();
  if ((status?.mode !== "online" && status?.mode !== "offline") ||
      !status.capabilities || typeof status.capabilities !== "object" || Array.isArray(status.capabilities)) {
    throw new Error("Invalid runtime status");
  }
  return status as RuntimeStatus;
}

export async function testRuntimeModels(): Promise<RuntimeTestResult[]> {
  const response = await browserApiFetch("/api/v2/settings/runtime/test", { method: "POST" });
  ensureOK(response, response.ok ? undefined : await response.json().catch(() => undefined));
  return (await response.json()) as RuntimeTestResult[];
}

export function useRuntimeStatus(enabled = true) {
  return useQuery({ queryKey: runtimeStatusKey, queryFn: fetchRuntimeStatus, enabled, staleTime: 30_000 });
}
