// Apache-2.0 — React hook adapter for BargeInController (consumed by classroom.tsx / use-classroom.ts).
import { useCallback, useEffect, useRef, useState } from "react";
import type { AudioLipSyncFrame } from "@companion-space/avatar-engine/types";
import {
  BargeInController,
  type BargeInCallbacks,
  type BargeInConfig,
  type BargeInInterruptEvent,
  type BargeInState,
  type InterruptSource,
  type MicFrameOptions,
  type MicFrameOutcome,
  type TutorPlaybackStatus,
} from "./barge-in-controller";

export interface UseBargeInControllerReturn {
  controller: BargeInController;
  state: BargeInState;
  interruptEpoch: number;
  minValidGen: number;
  lastInterrupt: BargeInInterruptEvent | null;
  triggerInterrupt: (source: InterruptSource, explicitGen?: number) => BargeInInterruptEvent;
  updateTutorPlayback: (status: TutorPlaybackStatus) => void;
  processMicFrame: (samples: Float32Array, options?: MicFrameOptions) => MicFrameOutcome;
  isGenerationAllowed: (gen: number) => boolean;
  filterAudioTelemetry: (frame: AudioLipSyncFrame) => AudioLipSyncFrame | null;
  cancelCapture: () => void;
}

export function useBargeInController(
  callbacks: BargeInCallbacks,
  config?: BargeInConfig,
): UseBargeInControllerReturn {
  const callbacksRef = useRef(callbacks);
  callbacksRef.current = callbacks;

  const [state, setState] = useState<BargeInState>("idle");
  const [interruptEpoch, setInterruptEpoch] = useState(0);
  const [minValidGen, setMinValidGen] = useState(0);
  const [lastInterrupt, setLastInterrupt] = useState<BargeInInterruptEvent | null>(null);

  const controllerRef = useRef<BargeInController | null>(null);
  if (!controllerRef.current) {
    controllerRef.current = new BargeInController(
      {
        onStopTutorAudio: (gen, epoch) => callbacksRef.current.onStopTutorAudio?.(gen, epoch),
        onCancelPendingTts: (gen, epoch) => callbacksRef.current.onCancelPendingTts?.(gen, epoch),
        onAvatarInterrupt: (gen, frame, epoch) =>
          callbacksRef.current.onAvatarInterrupt?.(gen, frame, epoch),
        onDuckTutorAudio: (gain) => callbacksRef.current.onDuckTutorAudio?.(gain),
        onCaptureStart: (meta) => {
          setState("capturing");
          callbacksRef.current.onCaptureStart?.(meta);
        },
        onCaptureFrame: (samples, epoch) => callbacksRef.current.onCaptureFrame?.(samples, epoch),
        onCaptureComplete: (meta) => {
          setState("idle");
          callbacksRef.current.onCaptureComplete?.(meta);
        },
        onCaptureCancel: (epoch) => {
          setState("idle");
          callbacksRef.current.onCaptureCancel?.(epoch);
        },
        onInterruptEvent: (event) => {
          setInterruptEpoch(event.epoch);
          setMinValidGen(event.minValidGen);
          setLastInterrupt(event);
          callbacksRef.current.onInterruptEvent?.(event);
        },
      },
      config,
    );
  }
  const controller = controllerRef.current;

  useEffect(() => () => controller.reset(), [controller]);

  const triggerInterrupt = useCallback(
    (source: InterruptSource, explicitGen?: number) =>
      controller.triggerInterrupt(source, Date.now(), explicitGen),
    [controller],
  );

  const updateTutorPlayback = useCallback(
    (status: TutorPlaybackStatus) => controller.updateTutorPlayback(status),
    [controller],
  );

  const processMicFrame = useCallback(
    (samples: Float32Array, options?: MicFrameOptions) => {
      const outcome = controller.processMicFrame(samples, options);
      setState(outcome.state);
      return outcome;
    },
    [controller],
  );

  const isGenerationAllowed = useCallback(
    (gen: number) => controller.isGenerationAllowed(gen),
    [controller],
  );

  const filterAudioTelemetry = useCallback(
    (frame: AudioLipSyncFrame) => controller.filterAudioTelemetry(frame),
    [controller],
  );

  const cancelCapture = useCallback(() => {
    controller.cancelCapture();
    setState("idle");
  }, [controller]);

  return {
    controller,
    state,
    interruptEpoch,
    minValidGen,
    lastInterrupt,
    triggerInterrupt,
    updateTutorPlayback,
    processMicFrame,
    isGenerationAllowed,
    filterAudioTelemetry,
    cancelCapture,
  };
}
