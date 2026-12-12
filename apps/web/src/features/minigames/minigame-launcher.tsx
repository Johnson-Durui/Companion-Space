import { useCallback, useImperativeHandle, useState, type Ref } from "react";
import clsx from "clsx";
import type { OneShotKind } from "@companion-space/avatar-engine/types";
import { MinigameBlock, type MinigameClientSubmitPayload } from "@companion-space/board";
import type { SoundCueName } from "../../audio/sound-cues";
import { Badge, Button, ChevronDown, Dialog, Orbit, Sparkles, Spinner, Switch, TextInput, Wand2 } from "../../ui";
import {
  launchCourseMinigame,
  launchLessonMinigame,
  remixMinigame,
  sendMinigameTelemetry,
  submitMinigame,
  type MinigameCoachingNudge,
  type MinigameGradeResult,
  type MinigameRemixRequestPayload,
  type MinigameRequestMechanic,
  type MinigameSessionView,
  type MinigameTelemetryPayload,
  type StylePackOption,
  type WorldArchetypeOption,
} from "./minigame-api";
import { minigameCopy } from "./minigame-copy";
import "../classroom/classroom-atelier.css";

const QUICK_MODE_KEYS: readonly Exclude<MinigameRequestMechanic, "playable_world">[] = [
  "auto",
  "speed_blitz",
  "concept_match",
  "sequence_order",
  "bucket_sort",
  "spot_error",
];

const ARCHETYPE_OPTIONS: readonly WorldArchetypeOption[] = [
  "auto",
  "system_balancer",
  "flow_router",
  "conveyor_triage",
  "spatial_forge",
  "trajectory_lab",
];

const STYLE_PACK_OPTIONS: readonly StylePackOption[] = [
  "auto",
  "flat-vector",
  "ink-and-paper",
  "neon-instrument",
  "cozy-pixel",
  "paper-cut-theatre",
];

export interface MinigameLauncherHandle {
  openStudio: (options?: {
    slideNo?: number | null;
    inspiration?: string | null;
  }) => void;
  launchPlayableWorld: (options?: {
    slideNo?: number | null;
    inspiration?: string | null;
    archetype?: WorldArchetypeOption;
    stylePack?: StylePackOption;
    difficultyTier?: number;
    emitToBoard?: boolean;
  }) => Promise<void>;
}

export interface MinigameLauncherProps {
  ref?: Ref<MinigameLauncherHandle>;
  courseId: string;
  lessonId?: string;
  kpId?: string | null;
  deckId?: string | null;
  slideNo?: number | null;
  slideTitle?: string | null;
  initialInspiration?: string | null;
  disabled?: boolean;
  emitToBoard?: boolean;
  reducedMotion?: boolean;
  compactTrigger?: boolean;
  hideTrigger?: boolean;
  open?: boolean;
  onOpenChange?: (open: boolean) => void;
  onAvatarOneShot?: (kind: OneShotKind) => void;
  onSoundCue?: (cue: SoundCueName) => void;
  onComboBurst?: (streak: number, verdict: string) => void;
  onSessionLaunched?: (session: MinigameSessionView) => void;
  onRemixed?: (session: MinigameSessionView) => void;
  onTelemetry?: (
    gameId: string,
    payload: MinigameTelemetryPayload,
  ) => Promise<MinigameCoachingNudge | null | void> | MinigameCoachingNudge | null | void;
  onActivity?: () => void;
}

export function MinigameLauncher({
  ref,
  courseId,
  lessonId,
  kpId = null,
  deckId = null,
  slideNo = null,
  slideTitle = null,
  initialInspiration = null,
  disabled = false,
  emitToBoard,
  reducedMotion = false,
  compactTrigger = false,
  hideTrigger = false,
  open: controlledOpen,
  onOpenChange,
  onAvatarOneShot,
  onSoundCue,
  onComboBurst,
  onSessionLaunched,
  onRemixed,
  onTelemetry,
  onActivity,
}: MinigameLauncherProps) {
  const [internalOpen, setInternalOpen] = useState(false);
  const open = controlledOpen !== undefined ? controlledOpen : internalOpen;
  const setOpen = useCallback(
    (next: boolean) => {
      if (controlledOpen === undefined) setInternalOpen(next);
      onOpenChange?.(next);
    },
    [controlledOpen, onOpenChange],
  );

  const [loading, setLoading] = useState(false);
  const [loadingWorld, setLoadingWorld] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [remixError, setRemixError] = useState<string | null>(null);
  const [session, setSession] = useState<MinigameSessionView | null>(null);
  const [latestGrade, setLatestGrade] = useState<MinigameGradeResult | null>(null);

  // Game-Anything Playable World studio controls
  const [studioExpanded, setStudioExpanded] = useState(true);
  const [inspirationDraft, setInspirationDraft] = useState<string | null>(null);
  const [archetype, setArchetype] = useState<WorldArchetypeOption>("auto");
  const [stylePack, setStylePack] = useState<StylePackOption>("auto");
  const [difficultyTier, setDifficultyTier] = useState<number>(1);
  const [emitToBoardState, setEmitToBoardState] = useState<boolean>(
    () => emitToBoard ?? Boolean(lessonId),
  );

  const inspirationValue = inspirationDraft ?? (initialInspiration ?? "");

  const activeSession =
    session &&
    (slideNo === null || session.slide_no == null || session.slide_no === slideNo)
      ? session
      : null;
  const activeGrade = activeSession ? latestGrade : null;

  const handleLaunch = useCallback(
    async (
      mechanic: MinigameRequestMechanic,
      overrides?: {
        slideNo?: number | null;
        inspiration?: string | null;
        archetype?: WorldArchetypeOption;
        stylePack?: StylePackOption;
        difficultyTier?: number;
        emitToBoard?: boolean;
      },
    ) => {
      onActivity?.();
      const isWorld = mechanic === "playable_world";
      setLoading(true);
      setLoadingWorld(isWorld);
      setError(null);
      setRemixError(null);
      setLatestGrade(null);

      const resolvedSlideNo =
        overrides?.slideNo !== undefined ? overrides.slideNo : slideNo;
      const resolvedSlideIndex =
        typeof resolvedSlideNo === "number" && resolvedSlideNo >= 1
          ? resolvedSlideNo - 1
          : undefined;
      // The server resolves the topic from the selected slide, with a lesson fallback.
      const requestedKpId = deckId && resolvedSlideIndex !== undefined ? undefined : kpId ?? undefined;
      const resolvedEmit = Boolean(
        lessonId && (overrides?.emitToBoard ?? emitToBoardState),
      );
      const rawInspiration =
        overrides?.inspiration !== undefined
          ? overrides.inspiration
          : inspirationValue;
      const trimmedInspiration = rawInspiration?.trim() || undefined;
      const resolvedArchetype = overrides?.archetype ?? archetype;
      const resolvedStylePack = overrides?.stylePack ?? stylePack;
      const resolvedDifficulty = overrides?.difficultyTier ?? difficultyTier;

      const worldParams = isWorld
        ? {
            inspiration: trimmedInspiration,
            archetype: resolvedArchetype === "auto" ? undefined : resolvedArchetype,
            style_pack: resolvedStylePack === "auto" ? undefined : resolvedStylePack,
            difficulty_tier: resolvedDifficulty,
          }
        : {};

      try {
        const view = lessonId
          ? await launchLessonMinigame(lessonId, {
              mechanic,
              kp_id: requestedKpId,
              deck_id: deckId ?? undefined,
              slide_no: resolvedSlideNo ?? undefined,
              slide_index: resolvedSlideIndex,
              emit_to_board: resolvedEmit,
              ...worldParams,
            })
          : await launchCourseMinigame(courseId, {
              kp_id: requestedKpId,
              mechanic,
              deck_id: deckId ?? undefined,
              slide_no: resolvedSlideNo ?? undefined,
              slide_index: resolvedSlideIndex,
              emit_to_board: false,
              ...worldParams,
            });
        setSession(view);
        onSessionLaunched?.(view);
        onSoundCue?.("your_turn");
      } catch (err) {
        setError(err instanceof Error && err.message ? err.message : minigameCopy.launchFailed);
      } finally {
        setLoading(false);
        setLoadingWorld(false);
      }
    },
    [
      archetype,
      courseId,
      deckId,
      difficultyTier,
      emitToBoardState,
      inspirationValue,
      kpId,
      lessonId,
      onActivity,
      onSessionLaunched,
      onSoundCue,
      slideNo,
      stylePack,
    ],
  );

  useImperativeHandle(
    ref,
    () => ({
      openStudio(options) {
        setStudioExpanded(true);
        setSession(null);
        setLatestGrade(null);
        setError(null);
        setRemixError(null);
        if (options?.inspiration !== undefined) {
          setInspirationDraft(options.inspiration ?? "");
        }
        setOpen(true);
      },
      async launchPlayableWorld(options) {
        setStudioExpanded(true);
        if (options?.inspiration !== undefined) {
          setInspirationDraft(options.inspiration ?? "");
        }
        if (options?.archetype) setArchetype(options.archetype);
        if (options?.stylePack) setStylePack(options.stylePack);
        if (typeof options?.difficultyTier === "number") {
          setDifficultyTier(options.difficultyTier);
        }
        if (typeof options?.emitToBoard === "boolean") {
          setEmitToBoardState(options.emitToBoard);
        }
        setOpen(true);
        await handleLaunch("playable_world", options);
      },
    }),
    [handleLaunch, setOpen],
  );

  const handleSubmit = async (payload: MinigameClientSubmitPayload): Promise<MinigameGradeResult> => {
    if (!activeSession) throw new Error("No active session");
    onActivity?.();
    const res = await submitMinigame(activeSession.id, {
      submission: payload.submission,
      round_index: payload.round_index,
      hint_request: payload.hint_request,
      dont_know: payload.dont_know,
      finalize: payload.finalize,
    });
    setLatestGrade(res);

    // Immediate <=150ms avatar micro-reaction + sound cue + combo burst
    onAvatarOneShot?.(res.avatar_oneshot);
    if (res.verdict === "correct") {
      if (res.status === "completed" && res.combo_max >= 3) {
        onSoundCue?.("fanfare");
      } else if (res.streak >= 2) {
        onSoundCue?.("combo");
      } else {
        onSoundCue?.("correct");
      }
      onComboBurst?.(Math.max(1, res.streak), "correct");
    } else if (res.verdict === "partial" || res.verdict === "incorrect" || res.verdict === "dont_know") {
      onSoundCue?.("retry");
      onComboBurst?.(0, res.verdict);
    }
    return res;
  };

  const handleRemix = async (
    gameId: string,
    req: MinigameRemixRequestPayload,
  ): Promise<void> => {
    onActivity?.();
    setLoading(true);
    setLoadingWorld(true);
    setRemixError(null);
    setLatestGrade(null);
    try {
      const remixed = await remixMinigame(gameId, {
        ...req,
        emit_to_board: req.emit_to_board ?? Boolean(lessonId && emitToBoardState),
      });
      setSession(remixed);
      if (onRemixed) {
        onRemixed(remixed);
      } else {
        onSessionLaunched?.(remixed);
      }
      onSoundCue?.("your_turn");
    } catch (err) {
      setRemixError(
        err instanceof Error && err.message ? err.message : minigameCopy.remixFailed,
      );
    } finally {
      setLoading(false);
      setLoadingWorld(false);
    }
  };

  const handleTelemetry = async (
    gameId: string,
    payload: MinigameTelemetryPayload,
  ): Promise<MinigameCoachingNudge | null> => {
    onActivity?.();
    if (onTelemetry) {
      const nudge = await onTelemetry(gameId, payload);
      return nudge ?? null;
    }
    try {
      const res = await sendMinigameTelemetry(gameId, payload);
      return res.coaching_nudge ?? null;
    } catch {
      return null;
    }
  };

  return (
    <>
      {!hideTrigger ? (
        <button
          type="button"
          disabled={disabled}
          data-testid="classroom-minigame-trigger"
          aria-label={minigameCopy.triggerLabel}
          title={minigameCopy.triggerTitle}
          onClick={() => {
            onActivity?.();
            setOpen(true);
          }}
          className={
            compactTrigger
              ? "inline-flex min-h-11 min-w-11 shrink-0 items-center justify-center gap-1.5 rounded-md border border-accent/40 bg-accent-soft px-2.5 text-caption font-semibold text-accent-strong transition-[background-color,border-color,transform] duration-fast ease-out hover:border-accent active:not-disabled:scale-[0.97] disabled:cursor-not-allowed disabled:opacity-45 sm:min-h-9"
              : "inline-flex min-h-11 shrink-0 items-center justify-center gap-1.5 rounded-md border border-accent/40 bg-accent-soft px-3 text-caption font-semibold text-accent-strong transition-[background-color,border-color,transform] duration-fast ease-out hover:border-accent active:not-disabled:scale-[0.97] disabled:cursor-not-allowed disabled:opacity-45"
          }
        >
          <Sparkles size={15} aria-hidden="true" />
          <span className={compactTrigger ? "hidden md:inline" : ""}>{minigameCopy.triggerLabel}</span>
        </button>
      ) : null}

      <Dialog
        open={open}
        onOpenChange={(next) => {
          setOpen(next);
          if (!next) {
            setError(null);
            setRemixError(null);
            setInspirationDraft(null);
          }
        }}
        title={minigameCopy.dialogTitle}
        description={minigameCopy.dialogSubtitle}
        size="lg"
        closeLabel={minigameCopy.close}
      >
        <div className="cs-classroom-activity grid min-w-0 gap-3 overflow-x-clip">
          {loading ? (
            <div
              data-testid="minigame-loading-state"
              className="flex flex-col items-center justify-center gap-3 py-8 text-center"
            >
              <Spinner size={26} />
              <p className="text-ui font-medium text-fg-secondary">
                {loadingWorld ? minigameCopy.generatingWorld : minigameCopy.generating}
              </p>
            </div>
          ) : activeSession ? (
            <div className="grid min-w-0 gap-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-1.5">
                  {activeSession.kp_name ? (
                    <Badge tone="accent">{activeSession.kp_name}</Badge>
                  ) : null}
                  {activeSession.board_event_seq ? (
                    <Badge tone="ok" data-testid="minigame-board-synced-badge">
                      {minigameCopy.worldStudio.boardSyncedBadge}
                    </Badge>
                  ) : null}
                </div>
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  data-testid="minigame-switch-mode-btn"
                  onClick={() => {
                    setSession(null);
                    setLatestGrade(null);
                    setRemixError(null);
                  }}
                >
                  {minigameCopy.playAnother}
                </Button>
              </div>

              {remixError ? (
                <p
                  role="alert"
                  data-testid="minigame-remix-error"
                  className="rounded-md border border-danger/30 bg-danger-soft px-3 py-2 text-caption text-danger-text"
                >
                  {remixError}
                </p>
              ) : null}

              <MinigameBlock
                key={activeSession.id}
                spec={activeSession.public_spec}
                labels={minigameCopy.boardLabels}
                reducedMotion={reducedMotion}
                externalOutcome={activeGrade}
                onActivity={onActivity}
                onSubmit={handleSubmit}
                onRemixMinigame={handleRemix}
                onMinigameTelemetry={handleTelemetry}
              />

              {activeGrade?.status === "completed" ? (
                <div className="flex flex-wrap justify-end gap-2 pt-1">
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    onClick={() => {
                      setSession(null);
                      setLatestGrade(null);
                      setRemixError(null);
                    }}
                  >
                    {minigameCopy.playAnother}
                  </Button>
                  <Button
                    type="button"
                    variant="primary"
                    size="sm"
                    onClick={() => setOpen(false)}
                  >
                    {minigameCopy.backToLesson}
                  </Button>
                </div>
              ) : null}
            </div>
          ) : (
            <div className="grid gap-3.5">
              {error ? (
                <p
                  role="alert"
                  data-testid="minigame-launch-error"
                  className="rounded-md border border-danger/30 bg-danger-soft px-3 py-2 text-caption text-danger-text"
                >
                  {error}
                </p>
              ) : null}

              {/* Flagship Game-Anything Playable World Studio Card */}
              <section
                data-testid="minigame-world-studio"
                className="grid gap-3 rounded-md border border-line-subtle border-l-2 border-l-accent bg-surface-sunken p-4"
              >
                <button
                  type="button"
                  data-testid="minigame-pick-playable_world"
                  aria-expanded={studioExpanded}
                  aria-controls={studioExpanded ? "world-studio-controls" : undefined}
                  onClick={() => setStudioExpanded((prev) => !prev)}
                  className="flex min-h-11 w-full items-start justify-between gap-3 text-left"
                >
                  <div className="grid gap-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="inline-flex items-center gap-2 font-serif text-title font-semibold text-fg-primary">
                        <Orbit size={17} aria-hidden="true" className="text-accent-strong" />
                        <span>{minigameCopy.modes.playable_world.label}</span>
                      </span>
                      <Badge tone="accent">{minigameCopy.modes.playable_world.badge}</Badge>
                      {slideNo !== null ? (
                        <Badge tone="neutral">
                          {minigameCopy.worldStudio.slideContextTag.replace("{no}", String(slideNo))}
                          {slideTitle ? ` · ${slideTitle}` : ""}
                        </Badge>
                      ) : null}
                    </div>
                    <p className="m-0 text-caption text-fg-secondary">
                      {minigameCopy.modes.playable_world.desc}
                    </p>
                  </div>
                  <ChevronDown size={17} aria-hidden="true" className={clsx("mt-1 shrink-0 text-accent-strong", studioExpanded && "rotate-180")} />
                </button>

                {studioExpanded ? (
                  <div id="world-studio-controls" className="grid gap-3 border-t border-line-subtle pt-3">
                    {/* Inspiration / concept focus prompt */}
                    <div className="grid gap-1.5">
                      <label
                        htmlFor="ga-world-inspiration"
                        className="text-caption font-semibold text-fg-primary"
                      >
                        {minigameCopy.worldStudio.inspirationLabel}
                      </label>
                      <TextInput
                        id="ga-world-inspiration"
                        data-testid="world-inspiration-input"
                        value={inspirationValue}
                        maxLength={240}
                        placeholder={minigameCopy.worldStudio.inspirationPlaceholder}
                        onChange={(event) => setInspirationDraft(event.target.value)}
                      />
                    </div>

                    {/* Archetype selector */}
                    <div className="grid gap-1.5">
                      <span className="text-caption font-semibold text-fg-primary">
                        {minigameCopy.worldStudio.archetypeLabel}
                      </span>
                      <div className="grid grid-cols-1 gap-1.5 sm:grid-cols-2">
                        {ARCHETYPE_OPTIONS.map((key) => {
                          const info = minigameCopy.worldStudio.archetypes[key];
                          const selected = archetype === key;
                          return (
                            <button
                              key={key}
                              type="button"
                              aria-pressed={selected}
                              data-testid={`world-archetype-${key}`}
                              onClick={() => setArchetype(key)}
                              className={clsx(
                                "flex min-h-11 flex-col items-start justify-center gap-0.5 rounded-md border px-3 py-2 text-left transition-[background-color,border-color] duration-fast ease-out",
                                selected
                                  ? "border-accent bg-surface-card text-fg-primary shadow-1"
                                  : "border-line-subtle bg-surface-page/80 text-fg-secondary hover:border-line-control hover:text-fg-primary",
                              )}
                            >
                              <span className="text-caption font-semibold text-fg-primary">
                                {info.label}
                              </span>
                              <span className="text-micro leading-snug text-fg-secondary">
                                {info.desc}
                              </span>
                            </button>
                          );
                        })}
                      </div>
                    </div>

                    {/* Style pack & Difficulty row */}
                    <div className="grid grid-cols-1 items-start gap-3 sm:grid-cols-2">
                      <div className="grid content-start gap-1.5">
                        <span className="text-caption font-semibold text-fg-primary">
                          {minigameCopy.worldStudio.stylePackLabel}
                        </span>
                        <div className="flex flex-wrap items-start gap-1.5">
                          {STYLE_PACK_OPTIONS.map((key) => {
                            const selected = stylePack === key;
                            return (
                              <button
                                key={key}
                                type="button"
                                aria-pressed={selected}
                                data-testid={`world-style-${key}`}
                                onClick={() => setStylePack(key)}
                                className={clsx(
                                  "min-h-9 rounded-full border px-3 text-caption font-medium transition-[background-color,border-color,color] duration-fast ease-out",
                                  selected
                                    ? "border-accent bg-accent text-on-accent"
                                    : "border-line-default bg-surface-page text-fg-secondary hover:border-accent hover:text-fg-primary",
                                )}
                              >
                                {minigameCopy.worldStudio.stylePacks[key].label}
                              </button>
                            );
                          })}
                        </div>
                      </div>

                      <div className="grid content-start gap-1.5">
                        <span className="text-caption font-semibold text-fg-primary">
                          {minigameCopy.worldStudio.difficultyLabel}
                        </span>
                        <div className="flex flex-wrap items-start gap-1.5">
                          {minigameCopy.worldStudio.difficultyTiers.map((tier) => {
                            const selected = difficultyTier === tier.value;
                            return (
                              <button
                                key={tier.value}
                                type="button"
                                aria-pressed={selected}
                                data-testid={`world-difficulty-${tier.value}`}
                                onClick={() => setDifficultyTier(tier.value)}
                                className={clsx(
                                  "min-h-9 rounded-full border px-3 text-caption font-medium transition-[background-color,border-color,color] duration-fast ease-out",
                                  selected
                                    ? "border-accent bg-accent text-on-accent"
                                    : "border-line-default bg-surface-page text-fg-secondary hover:border-accent hover:text-fg-primary",
                                )}
                              >
                                {tier.label}
                              </button>
                            );
                          })}
                        </div>
                      </div>
                    </div>

                    {/* Emit-to-board toggle & launch button */}
                    <div className="flex flex-wrap items-center justify-between gap-3 border-t border-accent/20 pt-2.5">
                      {lessonId ? (
                        <div data-testid="world-emit-board-toggle" className="min-w-0 flex-1">
                          <Switch
                            checked={emitToBoardState}
                            onCheckedChange={setEmitToBoardState}
                            label={minigameCopy.worldStudio.emitToBoardLabel}
                            description={minigameCopy.worldStudio.emitToBoardHint}
                          />
                        </div>
                      ) : (
                        <span />
                      )}
                      <Button
                        type="button"
                        variant="primary"
                        size="md"
                        disabled={disabled}
                        data-testid="world-launch-btn"
                        leftIcon={<Wand2 size={16} aria-hidden="true" />}
                        onClick={() => void handleLaunch("playable_world")}
                      >
                        {minigameCopy.worldStudio.launchBtn}
                      </Button>
                    </div>
                  </div>
                ) : null}
              </section>

              {/* Quick 5-mechanic + auto selector */}
              <div className="grid gap-2">
                <p className="m-0 text-caption font-semibold text-fg-secondary">
                  {minigameCopy.quickModesHeading}
                </p>
                <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                  {QUICK_MODE_KEYS.map((mode) => {
                    const info = minigameCopy.modes[mode];
                    return (
                      <button
                        key={mode}
                        type="button"
                        data-testid={`minigame-pick-${mode}`}
                        onClick={() => void handleLaunch(mode)}
                        className="flex min-h-14 flex-col items-start justify-center gap-0.5 rounded-sm border border-line-subtle bg-surface-page px-3.5 py-2.5 text-left transition-[background-color,border-color,transform] duration-fast ease-out hover:border-accent hover:bg-accent-soft active:scale-[0.985]"
                      >
                        <span className="text-ui font-semibold text-fg-primary">{info.label}</span>
                        <span className="text-caption text-fg-secondary">{info.desc}</span>
                      </button>
                    );
                  })}
                </div>
              </div>
            </div>
          )}
        </div>
      </Dialog>
    </>
  );
}
