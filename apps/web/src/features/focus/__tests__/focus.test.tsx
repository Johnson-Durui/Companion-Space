// @vitest-environment happy-dom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  CameraPresenceBar,
  CameraPresenceDetector,
  FocusMonitor,
  OverheadCamCapture,
  clampSampleFps,
  classifyLocalPresence,
  useFocusChannel,
  type FocusChannelHandle,
  type FocusTransitionEvent,
  type FocusWirePayload,
} from "../index";

let container: HTMLDivElement;
let root: Root;

beforeEach(() => {
  (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
  localStorage.clear();
  sessionStorage.clear();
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

describe("features/focus (G3a signals + G8 camera & overhead cam + G-I6)", () => {
  it("FocusMonitor tracks visibility/blur transitions, strict thresholds, aggregates, and Idle Detection fallback", async () => {
    let clock = 1_000;
    const events: FocusTransitionEvent[] = [];
    const prevIdle = (globalThis as { IdleDetector?: unknown }).IdleDetector;
    delete (globalThis as { IdleDetector?: unknown }).IdleDetector;

    const monitor = new FocusMonitor({
      intensity: "standard",
      now: () => clock,
      tickIntervalMs: 5000,
      onStateChange: (ev) => events.push(ev),
    });

    try {
      monitor.start();
      expect(monitor.getIdleStatus()).toBe("unsupported");

      // Window blur -> drifting at 10s -> away at 30s -> back to present on focus
      window.dispatchEvent(new Event("blur"));
      clock += 10_000;
      monitor.evaluate();
      expect(monitor.getState()).toBe("drifting");

      clock += 20_000;
      monitor.evaluate();
      expect(monitor.getState()).toBe("away");

      clock += 15_000;
      window.dispatchEvent(new Event("focus"));
      expect(monitor.getState()).toBe("present");

      const agg = monitor.getAggregates();
      expect(agg.awayCount).toBe(1);
      expect(agg.awaySeconds).toBe(15);
      expect(agg.driftCount).toBe(1);
      // Aggregates ONLY — no raw event array or image fields (G-I6)
      expect(Object.keys(agg).sort()).toEqual(["awayCount", "awaySeconds", "driftCount"]);

      // Strict mode halves thresholds (5s drifting)
      monitor.setIntensity("strict");
      window.dispatchEvent(new Event("blur"));
      clock += 5_000;
      monitor.evaluate();
      expect(monitor.getState()).toBe("drifting");
      expect(events.some((e) => e.source === "blur" && e.state === "away")).toBe(true);
    } finally {
      monitor.stop();
      (globalThis as { IdleDetector?: unknown }).IdleDetector = prevIdle;
    }

    // Idle Detection permission denied degrades gracefully
    const deniedIdle = class {
      static requestPermission = vi.fn().mockResolvedValue("denied");
      addEventListener = vi.fn();
      removeEventListener = vi.fn();
      start = vi.fn();
    };
    (globalThis as { IdleDetector?: unknown }).IdleDetector = deniedIdle;
    const statusSpy = vi.fn();
    const monitor2 = new FocusMonitor({
      now: () => clock,
      onIdleStatusChange: statusSpy,
    });
    try {
      monitor2.start();
      await Promise.resolve();
      await Promise.resolve();
      expect(monitor2.getIdleStatus()).toBe("permission_denied");
      expect(statusSpy).toHaveBeenCalledWith("permission_denied");
    } finally {
      monitor2.stop();
      (globalThis as { IdleDetector?: unknown }).IdleDetector = prevIdle;
    }
  });

  it("CameraPresenceDetector defaults OFF, blocks without consent, releases tracks on stop, and stores zero image bytes (G-I6)", async () => {
    expect(clampSampleFps(1)).toBe(2);
    expect(clampSampleFps(3)).toBe(3);
    expect(clampSampleFps(10)).toBe(4);
    expect(classifyLocalPresence({ meanLuma: 90, centerVariance: 22, motionDelta: 4 }, 0, 0)).toBe(
      "present",
    );
    expect(classifyLocalPresence({ meanLuma: 8, centerVariance: 2, motionDelta: 0.2 }, 0, 5)).toBe(
      "looking_away",
    );
    expect(classifyLocalPresence({ meanLuma: 40, centerVariance: 15, motionDelta: 0.5 }, 10, 0)).toBe(
      "eyes_closed",
    );

    const stopTrack = vi.fn();
    const stubStream = { getTracks: () => [{ stop: stopTrack }] } as unknown as MediaStream;
    const getUserMediaSpy = vi.fn().mockResolvedValue(stubStream);
    Object.defineProperty(navigator, "mediaDevices", {
      value: { getUserMedia: getUserMediaSpy },
      configurable: true,
    });

    const onError = vi.fn();
    const onState = vi.fn();
    const detector = new CameraPresenceDetector({ onError, onStateChange: onState });

    // Default OFF
    expect(detector.isActive()).toBe(false);

    // Refuses to start without explicit opt-in consent
    const denied = await detector.start({ consentGranted: false });
    expect(denied).toBe(false);
    expect(onError).toHaveBeenCalledWith("consent_required");
    expect(getUserMediaSpy).not.toHaveBeenCalled();

    // Starts cleanly with explicit opt-in consent and emits ONLY allowed presence states
    const started = await detector.start({ consentGranted: true, sampleFps: 3 });
    expect(started).toBe(true);
    expect(detector.isActive()).toBe(true);
    expect(getUserMediaSpy).toHaveBeenCalledTimes(1);
    for (const [emitted] of onState.mock.calls) {
      expect(["present", "looking_away", "eyes_closed"]).toContain(emitted);
    }

    // One-click stop immediately releases all MediaStream tracks
    detector.stop();
    expect(detector.isActive()).toBe(false);
    expect(stopTrack).toHaveBeenCalledTimes(1);

    // G-I6: zero bytes persisted in browser storage
    expect(localStorage.length).toBe(0);
    expect(sessionStorage.length).toBe(0);
  });

  it("CameraPresenceBar shows persistent ON indicator with one-click turn off and opt-in toggle when OFF", () => {
    const onToggle = vi.fn();
    const onGrantConsent = vi.fn();

    render(
      <CameraPresenceBar
        enabled={false}
        consentGranted={false}
        onToggle={onToggle}
        onGrantConsent={onGrantConsent}
      />,
    );

    expect(container.querySelector('[data-camera-active="false"]')).not.toBeNull();
    act(() => {
      container.querySelector("button")!.click();
    });
    expect(onGrantConsent).toHaveBeenCalledTimes(1);
    expect(onToggle).toHaveBeenCalledWith(true);

    render(
      <CameraPresenceBar
        enabled
        consentGranted
        presenceState="looking_away"
        onToggle={onToggle}
      />,
    );

    const activeBar = container.querySelector('[data-camera-active="true"]')!;
    expect(activeBar.getAttribute("data-presence-state")).toBe("looking_away");
    expect(activeBar.getAttribute("role")).toBe("status");
    act(() => {
      activeBar.querySelector("button")!.click();
    });
    expect(onToggle).toHaveBeenCalledWith(false);
  });

  it("OverheadCamCapture degrades on HTTP to capture=environment and gates send behind explicit click", async () => {
    const prevSecure = Object.getOwnPropertyDescriptor(window, "isSecureContext");
    Object.defineProperty(window, "isSecureContext", { value: false, configurable: true });

    const onSend = vi.fn();
    const createUrlSpy = vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:desk-shot");
    const revokeUrlSpy = vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => {});

    try {
      render(<OverheadCamCapture onSendToTutor={onSend} />);

      const section = container.querySelector("section")!;
      expect(section.getAttribute("data-capture-mode")).toBe("file-fallback");
      const input = container.querySelector<HTMLInputElement>('input[type="file"]')!;
      expect(input.getAttribute("accept")).toBe("image/*");
      expect(input.getAttribute("capture")).toBe("environment");

      const photo = new File(["desk-photo"], "draft.jpg", { type: "image/jpeg" });
      Object.defineProperty(input, "files", { value: [photo], configurable: true });
      act(() => {
        input.dispatchEvent(new Event("change", { bubbles: true }));
      });

      // Selecting photo MUST NOT auto-send to tutor!
      expect(onSend).not.toHaveBeenCalled();
      expect(container.querySelector('[data-pending-capture="true"]')).not.toBeNull();
      expect(createUrlSpy).toHaveBeenCalledWith(photo);

      // Only clicking explicit send triggers onSendToTutor
      const sendBtn = container.querySelectorAll("button")[0];
      await act(async () => {
        sendBtn.click();
        await Promise.resolve();
      });

      expect(onSend).toHaveBeenCalledTimes(1);
      expect(onSend).toHaveBeenCalledWith(photo);
      expect(revokeUrlSpy).toHaveBeenCalled();
    } finally {
      if (prevSecure) {
        Object.defineProperty(window, "isSecureContext", prevSecure);
      }
    }
  });

  it("useFocusChannel sends aggregate-only payloads and stops camera tracks cleanly", async () => {
    const sent: FocusWirePayload[] = [];
    const stopTrack = vi.fn();
    Object.defineProperty(navigator, "mediaDevices", {
      value: {
        getUserMedia: vi.fn().mockResolvedValue({ getTracks: () => [{ stop: stopTrack }] }),
      },
      configurable: true,
    });

    let latestHandle: FocusChannelHandle | null = null;
    function Harness({ cameraEnabled }: { cameraEnabled: boolean }) {
      const handle = useFocusChannel({
        enabled: true,
        intensity: "standard",
        cameraEnabled,
        cameraConsentGranted: true,
        sendFocusState: (payload) => sent.push(payload),
      });
      latestHandle = handle;
      return <div data-state={handle.state} />;
    }

    await act(async () => {
      root.render(<Harness cameraEnabled />);
      await Promise.resolve();
      await Promise.resolve();
    });

    expect(latestHandle).not.toBeNull();
    expect((latestHandle as unknown as FocusChannelHandle).cameraActive).toBe(true);

    // Every emitted payload contains ONLY structured state + aggregates (zero image bytes)
    for (const payload of sent) {
      const serialized = JSON.stringify(payload);
      expect(serialized).not.toContain("data:image");
      expect(payload.aggregates).toHaveProperty("away_count");
      expect(payload.aggregates).toHaveProperty("away_seconds");
      expect(payload.aggregates).toHaveProperty("drift_count");
    }

    await act(async () => {
      root.render(<Harness cameraEnabled={false} />);
      await Promise.resolve();
    });
    expect(stopTrack).toHaveBeenCalled();
  });
});
