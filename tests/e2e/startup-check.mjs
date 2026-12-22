// Starts the app the way a reader of the README does, on Windows, macOS and Linux:
// a busy port is refused, the app and the sample lesson open, a second start finds the first, it stops.
import assert from "node:assert/strict";
import { execFile, execFileSync, spawn } from "node:child_process";
import { existsSync, mkdtempSync, readFileSync, realpathSync, rmSync } from "node:fs";
import { createServer } from "node:net";
import { tmpdir } from "node:os";
import { basename, dirname, join } from "node:path";
import { setTimeout as delay } from "node:timers/promises";
import { promisify } from "node:util";

const windows = process.platform === "win32";
const batch = readFileSync("start.bat");
const launcher = readFileSync("start.ps1");
assert(launcher.every((byte) => byte < 128), "start.ps1 must be ASCII");
assert(batch.every((byte) => byte < 128), "start.bat must be ASCII");
assert(!batch.toString().replaceAll("\r\n", "").includes("\n"), "start.bat must use CRLF");

const start = (...options) => windows
  ? ["powershell.exe", ["-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "start.ps1", "-NoBrowser", ...options]]
  : ["sh", ["start.sh", "--no-browser", ...options]];
const onPort = (port) => start(windows ? "-Port" : "--port", String(port));

const probe = createServer();
await new Promise((resolve, reject) => {
  probe.once("error", reject).listen(0, "127.0.0.1", resolve);
});
const { port } = probe.address();
const closePortProbe = () => new Promise((resolve, reject) => probe.close((error) => error ? reject(error) : resolve()));

const tempRoot = realpathSync(tmpdir());
const testData = mkdtempSync(join(tempRoot, "companion-m1-start-"));
const env = { ...process.env, COMPANION_DATA_DIR: testData };
const url = "http://127.0.0.1:" + port;
const get = (path) => fetch(url + path, { signal: AbortSignal.timeout(10_000) });
let proc;
try {
  // The first start may still have to install packages and build the web app.
  await assert.rejects(promisify(execFile)(...onPort(port), { env, windowsHide: true, timeout: 600_000 }), { code: 1 });
  assert(!existsSync(join(testData, "companion.db")), "A busy port must be refused before the app touches any data");
  await closePortProbe();

  proc = spawn(...onPort(port), { env, stdio: ["ignore", "pipe", "pipe"], windowsHide: true });
  let output = "";
  let failure;
  proc.once("error", (error) => { failure = error; });
  proc.stdout.on("data", (data) => { output += data; });
  proc.stderr.on("data", (data) => { output += data; });
  const deadline = performance.now() + 120_000;
  let health;
  while (performance.now() < deadline && proc.exitCode === null && !failure) {
    try {
      const response = await fetch(url + "/healthz", { signal: AbortSignal.timeout(1000) });
      if (response.ok) { health = await response.json(); break; }
    } catch {
      await delay(250);
    }
  }
  if (failure) throw failure;
  assert.equal(health?.ok, true, output);
  assert.equal(health.app, "companion-space");

  const page = await get("/sample-lesson");
  assert.equal(page.status, 200);
  assert.match(await page.text(), /id="root"/);
  const lesson = await (await get("/api/v2/sample-lesson")).json();
  assert(lesson.events.length > 20, "The sample lesson has no content");

  const second = await promisify(execFile)(...start(), { env, windowsHide: true, timeout: 120_000 });
  assert.match(second.stdout, new RegExp(String(port)), "A second start must point to the running copy");

  if (!windows) {
    proc.kill("SIGINT");
    for (let i = 0; i < 80 && proc.exitCode === null && proc.signalCode === null; i += 1) await delay(250);
    await assert.rejects(get("/healthz"), "The app must be gone after Ctrl+C");
  }
  console.log(`Start check passed: busy port, sample lesson with ${lesson.events.length} events, second start.`);
} finally {
  try {
    if (probe.listening) await closePortProbe();
    if (proc?.pid && proc.exitCode === null && proc.signalCode === null) {
      if (windows) execFileSync("taskkill.exe", ["/pid", String(proc.pid), "/t", "/f"], { windowsHide: true, stdio: "ignore" });
      else proc.kill("SIGKILL");
    }
  } finally {
    const resolved = realpathSync(testData);
    assert.equal(dirname(resolved), tempRoot);
    assert(basename(resolved).startsWith("companion-m1-start-"));
    rmSync(resolved, { recursive: true, force: true, maxRetries: 5, retryDelay: 300 });
  }
}
