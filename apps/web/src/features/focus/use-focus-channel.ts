import { useCallback, useEffect, useRef, useState } from "react";
import {
  CameraPresenceDetector,
  type CameraPresenceErrorCode,
} from "./camera-presence";
import { FocusMonitor } from "./focus-monitor";
import type {
  CameraPresenceState,
  FocusAggregates,
  FocusSource,
  FocusState,
  FocusWirePayload,
  IdleDetectionStatus,
  SupervisionIntensity,
} from "./types";

export interface UseFocusChannelOptions {
  enabled: boolean;
  intensity?: SupervisionIntensity;
  cameraEnabled?: boolean;
  cameraConsentGranted?: boolean;
  cameraSampleFps?: number;
  sendFocusState?: (payload: FocusWirePayload) => void;
}

export interface FocusChannelHandle {
  state: FocusState;
  aggregates: FocusAggregates;
  idleStatus: IdleDetectionStatus;
  cameraActive: boolean;
  cameraState: CameraPresenceState;
  cameraError: CameraPresenceErrorCode | null;
  stopCamera: () => void;
  markPromptShown: () => void;
  markAnswerSubmitted: () => void;
}

const EMPTY_AGGREGATES: FocusAggregates = {
  awayCount: 0,
  awaySeconds: 0,
  driftCount: 0,
};

function toWirePayload(
  state: FocusState,
  source: FocusSource,
  awayMs: number,
  intensity: SupervisionIntensity,
  aggregates: FocusAggregates,
  cameraState?: CameraPresenceState,
): FocusWirePayload {
  return {
    state,
    source,
    away_ms: awayMs,
    intensity,
    ...(cameraState ? { camera_state: cameraState } : {}),
    aggregates: {
      away_count: aggregates.awayCount,
      away_seconds: aggregates.awaySeconds,
      drift_count: aggregates.driftCount,
    },
  };
}

export function useFocusChannel(options: UseFocusChannelOptions): FocusChannelHandle {
  const {
    enabled,
    intensity = "standard",
    cameraEnabled = false,
    cameraConsentGranted = false,
    cameraSampleFps = 3,
    sendFocusState,
  } = options;

  const [state, setState] = useState<FocusState>("present");
  const [aggregates, setAggregates] = useState<FocusAggregates>(EMPTY_AGGREGATES);
  const [idleStatus, setIdleStatus] = useState<IdleDetectionStatus>("unsupported");
  const [cameraActive, setCameraActive] = useState(false);
  const [cameraState, setCameraState] = useState<CameraPresenceState>("present");
  const [cameraError, setCameraError] = useState<CameraPresenceErrorCode | null>(null);

  const sendRef = useRef(sendFocusState);
  const intensityRef = useRef(intensity);
  const monitorRef = useRef<FocusMonitor | null>(null);
  const detectorRef = useRef<CameraPresenceDetector | null>(null);

  useEffect(() => {
    sendRef.current = sendFocusState;
    intensityRef.current = intensity;
    monitorRef.current?.setIntensity(intensity);
  }, [intensity, sendFocusState]);

  useEffect(() => {
    if (!enabled) {
      monitorRef.current?.stop();
      monitorRef.current = null;
      return;
    }

    const monitor = new FocusMonitor({
      intensity: intensityRef.current,
      onIdleStatusChange: (status) => setIdleStatus(status),
      onStateChange: (event) => {
        setState(event.state);
        setAggregates(event.aggregates);
        sendRef.current?.(
          toWirePayload(
            event.state,
            event.source,
            event.awayMs,
            intensityRef.current,
            event.aggregates,
          ),
        );
      },
    });
    monitorRef.current = monitor;
    monitor.start();

    return () => {
      monitor.stop();
      if (monitorRef.current === monitor) {
        monitorRef.current = null;
      }
    };
  }, [enabled]);

  const stopCamera = useCallback(() => {
    detectorRef.current?.stop();
    detectorRef.current = null;
    setCameraActive(false);
  }, []);

  useEffect(() => {
    if (!enabled || !cameraEnabled) {
      detectorRef.current?.stop();
      detectorRef.current = null;
      return;
    }

    let cancelled = false;
    const detector = new CameraPresenceDetector({
      onStateChange: (nextCamState) => {
        if (cancelled) return;
        setCameraState(nextCamState);
        const mapped: FocusState = nextCamState === "present" ? "present" : "drifting";
        const currentAgg = monitorRef.current?.getAggregates() ?? EMPTY_AGGREGATES;
        setAggregates(currentAgg);
        sendRef.current?.(
          toWirePayload(
            mapped,
            "camera",
            0,
            intensityRef.current,
            currentAgg,
            nextCamState,
          ),
        );
      },
      onError: (code) => {
        if (cancelled) return;
        setCameraError(code);
        setCameraActive(false);
      },
    });
    detectorRef.current = detector;

    void detector
      .start({
        consentGranted: cameraConsentGranted,
        sampleFps: cameraSampleFps,
      })
      .then((started) => {
        if (cancelled) {
          detector.stop();
          return;
        }
        if (started) {
          setCameraError(null);
        }
        setCameraActive(started);
      });

    return () => {
      cancelled = true;
      detector.stop();
      if (detectorRef.current === detector) {
        detectorRef.current = null;
      }
    };
  }, [cameraConsentGranted, cameraEnabled, cameraSampleFps, enabled]);

  const markPromptShown = useCallback(() => {
    monitorRef.current?.markPromptShown();
  }, []);

  const markAnswerSubmitted = useCallback(() => {
    monitorRef.current?.markAnswerSubmitted();
  }, []);

  return {
    state: enabled ? state : "present",
    aggregates,
    idleStatus,
    cameraActive: enabled && cameraEnabled && cameraActive,
    cameraState,
    cameraError: enabled && cameraEnabled ? cameraError : null,
    stopCamera,
    markPromptShown,
    markAnswerSubmitted,
  };
}
