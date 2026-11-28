import { useEffect, useMemo, useState, type Ref } from "react";
import type { LessonPhase, Situation, TutorEmotion, TutorPose } from "@companion-space/avatar-engine/types";
import { TutorVideoBox, type TutorVideoBoxHandle } from "@companion-space/avatar-engine/video-box";
import type { Character } from "../../app/api";
import t from "../../locales/zh-CN.json";
import { toVideoAvatarConfig, videoBoxLabels } from "./video-config";
import { createSidecarConnector } from "./sidecar-connector";
import "@companion-space/avatar-engine/video-box.css";

function usePrefersReducedMotion(): boolean {
  const [reduced, setReduced] = useState(false);
  useEffect(() => {
    if (typeof window === "undefined" || typeof window.matchMedia !== "function") return;
    const query = window.matchMedia("(prefers-reduced-motion: reduce)");
    const update = () => setReduced(query.matches);
    update();
    query.addEventListener("change", update);
    return () => query.removeEventListener("change", update);
  }, []);
  return reduced;
}

export function TeacherPreview({
  character,
  pose = "idle_companion",
  situation,
  sentenceSeq,
  phase,
  emotion = "warm",
  gen = 1,
  statusLabel = t.classroom.waiting,
  disableIdleScheduler = true,
  videoRef,
}: {
  character: Character;
  pose?: TutorPose;
  situation?: Situation;
  sentenceSeq?: number;
  phase?: LessonPhase;
  emotion?: TutorEmotion;
  gen?: number;
  statusLabel?: string;
  disableIdleScheduler?: boolean;
  videoRef?: Ref<TutorVideoBoxHandle>;
}) {
  const reducedMotion = usePrefersReducedMotion();
  const config = useMemo(
    () => toVideoAvatarConfig(character, reducedMotion, { disableIdleScheduler }),
    [character, reducedMotion, disableIdleScheduler],
  );
  const labels = useMemo(() => videoBoxLabels(), []);
  const sidecarConnector = useMemo(() => createSidecarConnector(), []);
  return (
    <TutorVideoBox
      ref={videoRef}
      config={config}
      pose={pose}
      situation={situation}
      sentenceSeq={sentenceSeq}
      phase={phase}
      emotion={emotion}
      gen={gen}
      statusLabel={statusLabel}
      showOverlay={false}
      compact
      labels={labels}
      sidecarConnector={sidecarConnector}
    />
  );
}
