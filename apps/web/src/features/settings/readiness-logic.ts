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

type Role = { connection_id?: string } | null | undefined;

export function deriveReadiness(
  roles?: Record<string, unknown> | null,
  sttConfigured?: boolean,
  /** Connections whose saved key cannot be read on this computer any more. */
  lostConnections: readonly string[] = [],
): ReadinessState {
  const usable = (name: string) => {
    const role = roles?.[name] as Role;
    return Boolean(role) && !lostConnections.includes(role?.connection_id ?? "");
  };
  const canTeach = usable("live");
  const canAnalyze = usable("analysis");
  const checkerSource = usable("checker") ? "assigned" : canAnalyze ? "analysis_fallback" : "missing";
  const canSeeImages = usable("vision");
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
