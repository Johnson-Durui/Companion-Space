export {
  BargeInController,
  PreRollRingBuffer,
  computeFrameRms,
  type BargeInCallbacks,
  type BargeInCaptureCompleteMeta,
  type BargeInCaptureStartMeta,
  type BargeInConfig,
  type BargeInInterruptEvent,
  type BargeInState,
  type InterruptSource,
  type MicFrameOptions,
  type MicFrameOutcome,
  type TutorPlaybackStatus,
} from "./barge-in-controller";
export {
  useBargeInController,
  type UseBargeInControllerReturn,
} from "./use-barge-in";
export {
  playBrowserSpeech,
  playEncodedSpeech,
  prepareTutorSpeech,
  requestTutorSpeech,
  useTutorSpeech,
  type PlayEncodedSpeechOptions,
  type SpeakCallbacks,
  type SpeakParams,
  type SpeakResult,
  type UseTutorSpeechReturn,
} from "./use-tutor-speech";
export {
  SILENT_VISEME_WEIGHTS,
  SILENT_VOICE_LIPSYNC_FRAME,
  VoiceLipSyncAnalyser,
  WebAudioLipSyncSession,
  createSilentLipSyncFrame,
  type AnalyzeFrameContext,
  type LipSyncTapParams,
  type VoiceLipSyncOptions,
} from "./voice-lip-sync-analyser";
