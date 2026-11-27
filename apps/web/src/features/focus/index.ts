export type {
  CameraPresenceState,
  FocusAggregates,
  FocusSource,
  FocusState,
  FocusTransitionEvent,
  FocusWirePayload,
  IdleDetectionStatus,
  SupervisionIntensity,
} from "./types";
export { FocusMonitor, type FocusMonitorOptions } from "./focus-monitor";
export {
  CameraPresenceDetector,
  clampSampleFps,
  classifyLocalPresence,
  type CameraPresenceCallbacks,
  type CameraPresenceErrorCode,
  type CameraPresenceStartOptions,
  type FrameLumaSample,
} from "./camera-presence";
export {
  CameraPresenceBar,
  type CameraPresenceBarProps,
  type CameraPresenceLabels,
} from "./CameraPresenceBar";
export {
  OverheadCamCapture,
  supportsLiveOverheadStream,
  type OverheadCamCaptureProps,
  type OverheadCamLabels,
} from "./OverheadCamCapture";
export {
  useFocusChannel,
  type FocusChannelHandle,
  type UseFocusChannelOptions,
} from "./use-focus-channel";
