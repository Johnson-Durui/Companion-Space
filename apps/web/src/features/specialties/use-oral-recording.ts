import { useEffect, useRef, useState } from "react";
import { MicrophoneCapture } from "../../audio/microphone";
import { transcribeOralExam } from "./api";

const FRAMES_PER_SECOND = 50;
const TRANSCRIPTION_FRAMES = 30 * FRAMES_PER_SECOND;

function encodePcm(frames: ArrayBuffer[]) {
  return btoa(frames.map((frame) => String.fromCharCode(...new Uint8Array(frame))).join(""));
}

export function useOralRecording(courseId: string, onTranscript: (text: string) => void) {
  const capture = useRef<MicrophoneCapture | null>(null);
  const frames = useRef<ArrayBuffer[]>([]);
  const acceptFrames = useRef(false);
  const revision = useRef(0);
  const [state, setState] = useState<"idle" | "starting" | "recording" | "transcribing">("idle");
  const [error, setError] = useState<"microphone" | "transcribe" | "empty" | null>(null);

  useEffect(() => () => {
    revision.current += 1;
    frames.current = [];
    void capture.current?.dispose();
  }, []);

  async function start(recordNow: boolean, talkSeconds: number) {
    const generation = ++revision.current;
    setError(null);
    setState("starting");
    frames.current = [];
    acceptFrames.current = recordNow;
    const frameLimit = Math.min(talkSeconds, 3600) * FRAMES_PER_SECOND;
    capture.current ??= new MicrophoneCapture();
    try {
      await capture.current.start(({ pcm16 }) => {
        if (generation === revision.current && acceptFrames.current && frames.current.length < frameLimit) {
          frames.current.push(pcm16);
        }
      });
      if (generation !== revision.current) return false;
      setState("recording");
      return true;
    } catch {
      if (generation !== revision.current) return false;
      setState("idle");
      setError("microphone");
      return false;
    }
  }

  function startTalk() {
    acceptFrames.current = true;
  }

  async function transcribe() {
    const generation = revision.current;
    setError(null);
    setState("transcribing");
    acceptFrames.current = false;
    await capture.current?.stop();
    if (generation !== revision.current) return;
    try {
      if (!frames.current.length) {
        setError("empty");
        return;
      }
      const segments: string[] = [];
      for (let offset = 0; offset < frames.current.length; offset += TRANSCRIPTION_FRAMES) {
        const audio = frames.current.slice(offset, offset + TRANSCRIPTION_FRAMES);
        const result = await transcribeOralExam(courseId, encodePcm(audio));
        if (generation !== revision.current) return;
        if (result.transcript_text) segments.push(result.transcript_text);
      }
      frames.current = [];
      if (segments.length) onTranscript(segments.join(" "));
      else setError("empty");
    } catch {
      if (generation === revision.current) setError("transcribe");
    } finally {
      if (generation === revision.current) setState("idle");
    }
  }

  function cancel() {
    revision.current += 1;
    frames.current = [];
    acceptFrames.current = false;
    setError(null);
    setState("idle");
    void capture.current?.stop();
  }

  return { state, error, start, startTalk, transcribe, cancel };
}
