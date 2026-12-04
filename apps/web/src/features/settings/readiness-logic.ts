export interface ReadinessState {
  canTeach: boolean;
  canAnalyze: boolean;
  checkerSource: "assigned" | "analysis_fallback" | "missing";
  canSeeImages: boolean;
  canUseVoice: boolean;
  /** Role assignments needed for the lesson entry point. */
  readyForLessons: boolean;
  missingCore: Array<"live" | "analysis">;
}

export function deriveReadiness(
  roles?: Record<string, unknown> | null,
  sttConfigured?: boolean,
): ReadinessState {
  const canTeach = Boolean(roles?.live);
  const canAnalyze = Boolean(roles?.analysis);
  const checkerSource = roles?.checker ? "assigned" : canAnalyze ? "analysis_fallback" : "missing";
  const canSeeImages = Boolean(roles?.vision);
  const canUseVoice = Boolean(sttConfigured);
  const missingCore: Array<"live" | "analysis"> = [];
  if (!canTeach) missingCore.push("live");
  if (!canAnalyze) missingCore.push("analysis");
  return {
    canTeach,
    canAnalyze,
    checkerSource,
    canSeeImages,
    canUseVoice,
    readyForLessons: canTeach && canAnalyze,
    missingCore,
  };
}
