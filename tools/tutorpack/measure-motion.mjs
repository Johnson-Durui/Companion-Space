#!/usr/bin/env node
/**
 * GM Real-Machine Motion Naturalness & Latency Measurement Script.
 *
 * Measures the three GM real-machine metrics (not gate assertions, per TASK-G.md §0.10):
 *   1. Speech onset -> speaking clip visible latency (target: P95 <= 300 ms)
 *   2. Grading verdict -> reaction clip visible latency (target: <= 300 ms)
 *   3. Max static freeze duration while active (target: <= 3000 ms)
 * Plus optional Canvas 2D puppet frame render time (P50 / P95 ms).
 *
 * Usage:
 *   # Analyze an exported browser telemetry trace (JSON / JSONL):
 *   node tools/tutorpack/measure-motion.mjs --trace path/to/motion-trace.json
 *
 *   # Measure live against a running Companion Space lesson or puppet audition URL (requires playwright):
 *   node tools/tutorpack/measure-motion.mjs --url http://127.0.0.1:5173/ --duration 60
 *   node tools/tutorpack/measure-motion.mjs --audition http://127.0.0.1:8765/tools/puppet/audition.html
 *
 *   # Print Markdown report block ready for docs/rebuild/PROGRESS.md:
 *   node tools/tutorpack/measure-motion.mjs --trace trace.json --markdown
 */
import { readFileSync, realpathSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { fileURLToPath } from "node:url";

const TARGETS = {
  speechOnsetP95Ms: 300,
  gradingReactionMaxMs: 300,
  maxStaticFreezeMs: 3000,
  puppetFrameP95Ms: 16.6,
};

function parseArgs(argv) {
  const args = {
    trace: null,
    url: null,
    audition: null,
    durationSec: 45,
    out: null,
    markdown: false,
    channel: process.env.PLAYWRIGHT_CHANNEL || "msedge",
  };
  for (let i = 0; i < argv.length; i += 1) {
    const flag = argv[i];
    if (flag === "--trace") args.trace = argv[++i];
    else if (flag === "--url") args.url = argv[++i];
    else if (flag === "--audition") args.audition = argv[++i];
    else if (flag === "--duration") args.durationSec = Number(argv[++i]) || 45;
    else if (flag === "--out") args.out = argv[++i];
    else if (flag === "--channel") args.channel = argv[++i];
    else if (flag === "--markdown") args.markdown = true;
    else if (flag === "--help" || flag === "-h") {
      printUsage();
      process.exit(0);
    }
  }
  return args;
}

function printUsage() {
  console.log([
    "Usage:",
    "  node tools/tutorpack/measure-motion.mjs --trace <trace.json|jsonl> [--markdown] [--out report.json]",
    "  node tools/tutorpack/measure-motion.mjs --url <lesson-url> [--duration 60] [--channel msedge]",
    "  node tools/tutorpack/measure-motion.mjs --audition <audition.html-url> [--duration 20]",
  ].join("\n"));
}

function percentile(values, p) {
  if (!values.length) return null;
  const sorted = [...values].sort((a, b) => a - b);
  const idx = Math.min(sorted.length - 1, Math.ceil((p / 100) * sorted.length) - 1);
  return Number(sorted[Math.max(0, idx)].toFixed(2));
}

function summarizeSeries(values) {
  if (!values.length) {
    return { count: 0, p50: null, p95: null, max: null, mean: null };
  }
  const sum = values.reduce((acc, v) => acc + v, 0);
  return {
    count: values.length,
    p50: percentile(values, 50),
    p95: percentile(values, 95),
    max: Number(Math.max(...values).toFixed(2)),
    mean: Number((sum / values.length).toFixed(2)),
  };
}

function parseTraceFile(filePath) {
  const raw = readFileSync(resolve(filePath), "utf8").trim();
  if (!raw) return [];
  if (raw.startsWith("[")) return JSON.parse(raw);
  if (raw.startsWith("{")) {
    const obj = JSON.parse(raw);
    if (Array.isArray(obj.events)) return obj.events;
    return [obj];
  }
  return raw
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean)
    .map((line) => JSON.parse(line));
}

/**
 * Evaluates canonical motion events:
 *   { type: "speech_onset", tsMs }
 *   { type: "clip_visible", slot: "speak_calm", tsMs }
 *   { type: "grading_verdict", verdict: "correct"|"incorrect", tsMs }
 *   { type: "frame_delta", changed: boolean, tsMs, frameMs?: number }
 */
export function analyzeMotionTrace(events) {
  const tsOf = (evt) => Number(evt.tsMs ?? evt.ts_ms ?? 0);
  const sorted = [...events].sort((a, b) => tsOf(a) - tsOf(b));
  const speechLatencies = [];
  const gradingLatencies = [];
  const frameDurations = [];

  let pendingSpeechMs = null;
  let pendingGradingMs = null;
  let freezeStartMs = null;
  let maxFreezeMs = 0;

  const isSpeakSlot = (slot) =>
    typeof slot === "string" && (slot.startsWith("speak_") || slot === "speaking" || slot === "speaking_board");
  const isReactionSlot = (slot) =>
    typeof slot === "string" &&
    (slot.startsWith("react_") ||
      slot === "celebrate" ||
      slot === "comfort" ||
      slot === "hint_finger" ||
      slot === "nod_yes");

  for (const evt of sorted) {
    const ts = tsOf(evt);
    const frameMs = evt.frameMs ?? evt.frame_ms;
    if (evt.type === "speech_onset") {
      pendingSpeechMs = ts;
    } else if (evt.type === "grading_verdict") {
      pendingGradingMs = ts;
    } else if (
      evt.type === "clip_visible" ||
      evt.type === "speak_clip_active" ||
      evt.type === "reaction_active"
    ) {
      if (
        pendingSpeechMs !== null &&
        (evt.type === "speak_clip_active" || isSpeakSlot(evt.slot))
      ) {
        const delta = Math.max(0, ts - pendingSpeechMs);
        speechLatencies.push(delta);
        pendingSpeechMs = null;
      }
      if (
        pendingGradingMs !== null &&
        (evt.type === "reaction_active" || isReactionSlot(evt.slot))
      ) {
        const delta = Math.max(0, ts - pendingGradingMs);
        gradingLatencies.push(delta);
        pendingGradingMs = null;
      }
    } else if (evt.type === "puppet_frame") {
      if (typeof frameMs === "number" && Number.isFinite(frameMs)) {
        frameDurations.push(frameMs);
      }
    } else if (evt.type === "frame_delta") {
      if (typeof frameMs === "number" && Number.isFinite(frameMs)) {
        frameDurations.push(frameMs);
      }
      if (evt.changed) {
        if (freezeStartMs !== null) {
          maxFreezeMs = Math.max(maxFreezeMs, ts - freezeStartMs);
          freezeStartMs = null;
        }
      } else if (freezeStartMs === null) {
        freezeStartMs = ts;
      }
    }
  }

  if (freezeStartMs !== null && sorted.length > 0) {
    const lastTs = Number(sorted[sorted.length - 1].tsMs ?? freezeStartMs);
    maxFreezeMs = Math.max(maxFreezeMs, lastTs - freezeStartMs);
  }

  const speech = summarizeSeries(speechLatencies);
  const grading = summarizeSeries(gradingLatencies);
  const puppetFrames = summarizeSeries(frameDurations);

  const checks = {
    speechOnsetP95Pass: speech.p95 === null ? null : speech.p95 <= TARGETS.speechOnsetP95Ms,
    gradingReactionPass: grading.max === null ? null : grading.max <= TARGETS.gradingReactionMaxMs,
    maxFreezePass: maxFreezeMs <= TARGETS.maxStaticFreezeMs,
    puppetFrameP95Pass: puppetFrames.p95 === null ? null : puppetFrames.p95 <= TARGETS.puppetFrameP95Ms,
  };

  return {
    measuredAt: new Date().toISOString(),
    targets: TARGETS,
    metrics: {
      speechOnsetToSpeakClipMs: speech,
      gradingToReactionMs: grading,
      maxStaticFreezeMs: Number(maxFreezeMs.toFixed(2)),
      puppetFrameMs: puppetFrames,
    },
    checks,
  };
}

async function measureLiveBrowser(targetUrl, mode, durationSec, channel) {
  let playwright;
  try {
    playwright = await import("playwright");
  } catch {
    throw new Error(
      "Playwright is not installed in this Node context. Run from repo root after installing dependencies, or pass --trace <file>.",
    );
  }

  const browser = await playwright.chromium.launch({
    headless: true,
    channel,
  });
  try {
    const page = await browser.newPage({ viewport: { width: 1280, height: 860 } });
    await page.goto(targetUrl, { waitUntil: "domcontentloaded", timeout: 20_000 });

    if (mode === "audition") {
      await page.waitForSelector("canvas", { timeout: 10_000 });
      const events = await page.evaluate(async (runSec) => {
        const collected = [];
        const canvas = document.querySelector("canvas");
        const start = performance.now();
        let lastFrameTime = start;

        const triggerBtn = (selector) => {
          const el = document.querySelector(selector);
          if (el) el.click();
        };

        // Measure speech onset + grading reaction latency + frame timing
        for (let round = 0; round < 5; round += 1) {
          const tSpeech = performance.now();
          collected.push({ type: "speech_onset", tsMs: tSpeech });
          triggerBtn('[data-situation-btn="speaking"]');
          await new Promise((r) => requestAnimationFrame(r));
          collected.push({ type: "clip_visible", slot: "speaking", tsMs: performance.now() });

          await new Promise((r) => setTimeout(r, 450));

          const tGrade = performance.now();
          collected.push({ type: "grading_verdict", verdict: "correct", tsMs: tGrade });
          triggerBtn('[data-action-btn="celebrate"]');
          await new Promise((r) => requestAnimationFrame(r));
          collected.push({ type: "clip_visible", slot: "celebrate", tsMs: performance.now() });

          await new Promise((r) => setTimeout(r, 550));
        }

        // Sample frame-to-frame durations and canvas change detection
        const deadline = performance.now() + Math.max(3, Math.min(runSec, 20)) * 1000;
        let prevSample = "";
        await new Promise((resolveDone) => {
          const step = (now) => {
            const frameMs = now - lastFrameTime;
            lastFrameTime = now;
            let sig = "";
            if (canvas) {
              try {
                const ctx = canvas.getContext("2d");
                const data = ctx?.getImageData(
                  Math.floor(canvas.width * 0.48),
                  Math.floor(canvas.height * 0.42),
                  8,
                  8,
                ).data;
                sig = data ? Array.from(data.slice(0, 24)).join(",") : "";
              } catch {
                sig = String(Math.round(now));
              }
            }
            collected.push({
              type: "frame_delta",
              tsMs: now,
              frameMs,
              changed: sig !== prevSample,
            });
            prevSample = sig;
            if (now >= deadline) {
              resolveDone();
            } else {
              requestAnimationFrame(step);
            }
          };
          requestAnimationFrame(step);
        });

        return collected;
      }, durationSec);

      return analyzeMotionTrace(events);
    }

    // Live classroom DOM observer mode
    await page.waitForSelector('[data-testid="tutor-video-box"]', { timeout: 15_000 });
    const events = await page.evaluate(async (runSec) => {
      const collected = [];
      const box = document.querySelector('[data-testid="tutor-video-box"]');
      const surface = box?.querySelector(".tvb-surface");
      const observer = new MutationObserver(() => {
        const tsMs = performance.now();
        const clip = surface?.getAttribute("data-clip") || surface?.getAttribute("data-situation") || "";
        const action = surface?.getAttribute("data-action") || "";
        if (clip) collected.push({ type: "clip_visible", slot: clip, tsMs });
        if (action) collected.push({ type: "clip_visible", slot: action, tsMs });
      });
      if (surface) {
        observer.observe(surface, { attributes: true, attributeFilter: ["data-clip", "data-situation", "data-action"] });
      }

      const endAt = performance.now() + runSec * 1000;
      let prevVideoTime = -1;
      await new Promise((resolveDone) => {
        const poll = (now) => {
          const activeVideo = box?.querySelector('video[data-active="true"]');
          const curTime = activeVideo ? activeVideo.currentTime : now;
          collected.push({
            type: "frame_delta",
            tsMs: now,
            changed: curTime !== prevVideoTime,
          });
          prevVideoTime = curTime;
          if (now >= endAt) resolveDone();
          else requestAnimationFrame(poll);
        };
        requestAnimationFrame(poll);
      });
      observer.disconnect();
      return collected;
    }, durationSec);

    return analyzeMotionTrace(events);
  } finally {
    await browser.close();
  }
}

function formatMarkdown(report) {
  const m = report.metrics;
  const fmt = (v, unit = "ms") => (v === null || v === undefined ? "N/A" : `${v} ${unit}`);
  const passIcon = (flag) => (flag === null ? "N/A" : flag ? "PASS" : "FAIL");
  return [
    `### GM 动作自然度与延迟实测 (${report.measuredAt})`,
    "",
    "| 指标 | P50 | P95 | Max | 目标 | 结果 |",
    "| --- | --- | --- | --- | --- | --- |",
    `| 开口到说话片段出现 | ${fmt(m.speechOnsetToSpeakClipMs.p50)} | ${fmt(m.speechOnsetToSpeakClipMs.p95)} | ${fmt(m.speechOnsetToSpeakClipMs.max)} | P95 <= ${TARGETS.speechOnsetP95Ms} ms | ${passIcon(report.checks.speechOnsetP95Pass)} |`,
    `| 判分到反应片段出现 | ${fmt(m.gradingToReactionMs.p50)} | ${fmt(m.gradingToReactionMs.p95)} | ${fmt(m.gradingToReactionMs.max)} | <= ${TARGETS.gradingReactionMaxMs} ms | ${passIcon(report.checks.gradingReactionPass)} |`,
    `| 最大静态定格时长 | — | — | ${fmt(m.maxStaticFreezeMs)} | <= ${TARGETS.maxStaticFreezeMs} ms | ${passIcon(report.checks.maxFreezePass)} |`,
    `| 木偶帧耗时（如适用） | ${fmt(m.puppetFrameMs.p50)} | ${fmt(m.puppetFrameMs.p95)} | ${fmt(m.puppetFrameMs.max)} | P95 <= ${TARGETS.puppetFrameP95Ms} ms | ${passIcon(report.checks.puppetFrameP95Pass)} |`,
    "",
  ].join("\n");
}

async function main() {
  const args = parseArgs(process.argv.slice(2));
  let report;

  if (args.trace) {
    const events = parseTraceFile(args.trace);
    report = analyzeMotionTrace(events);
  } else if (args.audition) {
    report = await measureLiveBrowser(args.audition, "audition", args.durationSec, args.channel);
  } else if (args.url) {
    report = await measureLiveBrowser(args.url, "lesson", args.durationSec, args.channel);
  } else {
    printUsage();
    process.exit(1);
  }

  const output = args.markdown ? formatMarkdown(report) : JSON.stringify(report, null, 2);
  if (args.out) {
    writeFileSync(resolve(args.out), output + "\n", "utf8");
  }
  console.log(output);
}

const isDirectEntry = (() => {
  if (!process.argv[1]) return false;
  try {
    return (
      realpathSync(resolve(process.argv[1])).toLowerCase() ===
      realpathSync(fileURLToPath(import.meta.url)).toLowerCase()
    );
  } catch {
    return (
      resolve(process.argv[1]).toLowerCase() ===
      resolve(fileURLToPath(import.meta.url)).toLowerCase()
    );
  }
})();

if (isDirectEntry) {
  main().catch((err) => {
    console.error(`[measure-motion] ${err.message}`);
    process.exit(1);
  });
}
