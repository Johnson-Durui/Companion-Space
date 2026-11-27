import { useEffect, useState } from "react";
import type { ChallengeBundle, GhostReplay, GhostReplayEvent } from "./api";

const EMAIL_RE = /[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/;
const PHONE_RE = /\b(?:\+?\d[\d\s-]{7,15}\d)\b/;
const IPV4_RE = /\b(?:\d{1,3}\.){3}\d{1,3}\b/;
const PII_FIELD_KEYS = new Set([
  "email",
  "phone",
  "mobile",
  "ip",
  "ip_address",
  "device_id",
  "real_name",
  "user_id",
  "address",
]);

export function formatDurationMs(ms: number): string {
  const safe = Math.max(0, Math.round(ms));
  const totalSec = Math.floor(safe / 1000);
  const mins = Math.floor(totalSec / 60);
  const secs = totalSec % 60;
  const tenths = Math.floor((safe % 1000) / 100);
  if (mins > 0) {
    return `${mins}:${String(secs).padStart(2, "0")}`;
  }
  return `${secs}.${tenths}s`;
}

export function formatPercent(ratio: number): string {
  return `${Math.round(Math.max(0, Math.min(1, ratio)) * 100)}%`;
}

export function formatSignedDeltaPercent(delta: number): string {
  const pct = Math.round(delta * 1000) / 10;
  return pct > 0 ? `+${pct.toFixed(1)}%` : `${pct.toFixed(1)}%`;
}

export interface GhostProgressSnapshot {
  completedCount: number;
  correctCount: number;
  totalCount: number;
  progressRatio: number;
  activeEvent: GhostReplayEvent | null;
  finished: boolean;
}

export function computeGhostProgress(
  replay: GhostReplay | null | undefined,
  elapsedMs: number,
): GhostProgressSnapshot {
  if (!replay || replay.events.length === 0) {
    return {
      completedCount: 0,
      correctCount: 0,
      totalCount: 0,
      progressRatio: 0,
      activeEvent: null,
      finished: false,
    };
  }

  let completedCount = 0;
  let correctCount = 0;
  let activeEvent: GhostReplayEvent | null = null;
  for (const event of replay.events) {
    if (elapsedMs >= event.offset_ms) {
      completedCount += 1;
      correctCount = event.cumulative_correct;
      activeEvent = event;
    } else {
      break;
    }
  }

  const totalMs = Math.max(1, replay.total_ms);
  const progressRatio = Math.min(1, Math.max(0, elapsedMs / totalMs));
  return {
    completedCount,
    correctCount,
    totalCount: replay.total_count,
    progressRatio,
    activeEvent,
    finished: completedCount >= replay.events.length || elapsedMs >= replay.total_ms,
  };
}

export function containsPiiText(value: string): boolean {
  return EMAIL_RE.test(value) || PHONE_RE.test(value) || IPV4_RE.test(value);
}

/**
 * Inspect an exported challenge payload object to confirm ZERO PII keys or values leak.
 */
export function auditChallengeBundleZeroPii(bundle: ChallengeBundle): {
  clean: boolean;
  issues: string[];
} {
  const issues: string[] = [];
  const walk = (node: unknown, path: string) => {
    if (typeof node === "string") {
      if (containsPiiText(node)) {
        issues.push(`${path}:pii_pattern`);
      }
      return;
    }
    if (Array.isArray(node)) {
      node.forEach((entry, idx) => walk(entry, `${path}[${idx}]`));
      return;
    }
    if (node && typeof node === "object") {
      for (const [key, val] of Object.entries(node)) {
        if (PII_FIELD_KEYS.has(key.toLowerCase())) {
          issues.push(`${path}.${key}:pii_key`);
        }
        walk(val, `${path}.${key}`);
      }
    }
  };
  walk(bundle, "$");
  return { clean: issues.length === 0, issues };
}

export function triggerJsonDownload(filename: string, data: unknown): void {
  const serialized = JSON.stringify(data, null, 2);
  const blob = new Blob([serialized], { type: "application/json;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

export function usePrefersReducedMotion(): boolean {
  const [reduced, setReduced] = useState<boolean>(() => {
    if (typeof window === "undefined" || typeof window.matchMedia !== "function") {
      return false;
    }
    return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  });

  useEffect(() => {
    if (typeof window === "undefined" || typeof window.matchMedia !== "function") {
      return;
    }
    const mq = window.matchMedia("(prefers-reduced-motion: reduce)");
    const sync = () => setReduced(mq.matches);
    sync();
    if (typeof mq.addEventListener === "function") {
      mq.addEventListener("change", sync);
      return () => mq.removeEventListener("change", sync);
    }
    mq.addListener(sync);
    return () => mq.removeListener(sync);
  }, []);

  return reduced;
}

export function normalizePromptOptions(
  options: Array<Record<string, string>> | Record<string, string> | null | undefined,
): Array<{ key: string; text: string }> {
  if (!options) return [];
  if (Array.isArray(options)) {
    return options
      .map((entry, idx) => ({
        key: String(entry.key ?? entry.id ?? String.fromCharCode(65 + idx)),
        text: String(entry.text ?? entry.label ?? entry.value ?? ""),
      }))
      .filter((entry) => entry.text.length > 0);
  }
  return Object.entries(options).map(([key, text]) => ({ key, text: String(text) }));
}

export function parseLanQrUri(uri: string): { roomId: string; joinCode: string } | null {
  const trimmed = uri.trim();
  const match = /^companion:room:v1:([^:\s]+):([A-Za-z0-9-]{6,12})$/i.exec(trimmed);
  if (!match) return null;
  return { roomId: match[1], joinCode: match[2].toUpperCase() };
}
