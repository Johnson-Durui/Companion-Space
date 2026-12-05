import { useState } from "react";
import type { OneShotKind } from "@companion-space/avatar-engine/types";
import { MinigameBlock, type MinigameClientSubmitPayload } from "@companion-space/board";
import type { SoundCueName } from "../../audio/sound-cues";
import { Badge, Button, Dialog, Sparkles, Spinner } from "../../ui";
import {
  launchCourseMinigame,
  launchLessonMinigame,
  submitMinigame,
  type MinigameGradeResult,
  type MinigameRequestMechanic,
  type MinigameSessionView,
} from "./minigame-api";
import { minigameCopy } from "./minigame-copy";

const MODE_KEYS: readonly MinigameRequestMechanic[] = [
  "auto",
  "speed_blitz",
  "concept_match",
  "sequence_order",
  "bucket_sort",
  "spot_error",
];

export interface MinigameLauncherProps {
  courseId: string;
  lessonId?: string;
  kpId?: string | null;
  deckId?: string | null;
  slideNo?: number | null;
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
  onActivity?: () => void;
}

export function MinigameLauncher({
  courseId,
  lessonId,
  kpId = null,
  deckId = null,
  slideNo = null,
  disabled = false,
  emitToBoard = false,
  reducedMotion = false,
  compactTrigger = false,
  hideTrigger = false,
  open: controlledOpen,
  onOpenChange,
  onAvatarOneShot,
  onSoundCue,
  onComboBurst,
  onSessionLaunched,
  onActivity,
}: MinigameLauncherProps) {
  const [internalOpen, setInternalOpen] = useState(false);
  const open = controlledOpen !== undefined ? controlledOpen : internalOpen;
  const setOpen = (next: boolean) => {
    if (controlledOpen === undefined) setInternalOpen(next);
    onOpenChange?.(next);
  };
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [session, setSession] = useState<MinigameSessionView | null>(null);
  const [latestGrade, setLatestGrade] = useState<MinigameGradeResult | null>(null);

  const activeSession =
    session && (slideNo === null || session.slide_no === slideNo) ? session : null;
  const activeGrade = activeSession ? latestGrade : null;

  const handleLaunch = async (mechanic: MinigameRequestMechanic) => {
    onActivity?.();
    setLoading(true);
    setError(null);
    setLatestGrade(null);
    try {
      const view = lessonId
        ? await launchLessonMinigame(lessonId, {
            mechanic,
            kp_id: kpId ?? undefined,
            deck_id: deckId ?? undefined,
            slide_no: slideNo ?? undefined,
            emit_to_board: emitToBoard,
          })
        : await launchCourseMinigame(courseId, {
            kp_id: kpId ?? undefined,
            mechanic,
            deck_id: deckId ?? undefined,
            slide_no: slideNo ?? undefined,
            emit_to_board: false,
          });
      setSession(view);
      onSessionLaunched?.(view);
      onSoundCue?.("your_turn");
    } catch (err) {
      setError(err instanceof Error && err.message ? err.message : minigameCopy.launchFailed);
    } finally {
      setLoading(false);
    }
  };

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
          }
        }}
        title={minigameCopy.dialogTitle}
        description={minigameCopy.dialogSubtitle}
        size="lg"
        closeLabel={minigameCopy.close}
      >
        <div className="grid min-w-0 gap-3 overflow-x-clip">
          {loading ? (
            <div
              data-testid="minigame-loading-state"
              className="flex flex-col items-center justify-center gap-3 py-8 text-center"
            >
              <Spinner size={26} />
              <p className="text-ui font-medium text-fg-secondary">{minigameCopy.generating}</p>
            </div>
          ) : activeSession ? (
            <div className="grid min-w-0 gap-3">
              {activeSession.kp_name ? (
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <Badge tone="accent">{activeSession.kp_name}</Badge>
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    data-testid="minigame-switch-mode-btn"
                    onClick={() => {
                      setSession(null);
                      setLatestGrade(null);
                    }}
                  >
                    {minigameCopy.playAnother}
                  </Button>
                </div>
              ) : null}

              <MinigameBlock
                spec={activeSession.public_spec}
                labels={minigameCopy.boardLabels}
                reducedMotion={reducedMotion}
                externalOutcome={activeGrade}
                onActivity={onActivity}
                onSubmit={handleSubmit}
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
            <div className="grid gap-3">
              {error ? (
                <p
                  role="alert"
                  data-testid="minigame-launch-error"
                  className="rounded-md border border-danger/30 bg-danger-soft px-3 py-2 text-caption text-danger-text"
                >
                  {error}
                </p>
              ) : null}
              <p className="text-caption font-semibold text-fg-secondary">
                {minigameCopy.modesHeading}
              </p>
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                {MODE_KEYS.map((mode) => {
                  const info = minigameCopy.modes[mode];
                  return (
                    <button
                      key={mode}
                      type="button"
                      data-testid={`minigame-pick-${mode}`}
                      onClick={() => void handleLaunch(mode)}
                      className="flex min-h-14 flex-col items-start justify-center gap-0.5 rounded-md border border-line-default bg-surface-page px-3.5 py-2.5 text-left transition-[background-color,border-color,transform] duration-fast ease-out hover:border-accent hover:bg-accent-soft active:scale-[0.985]"
                    >
                      <span className="text-ui font-semibold text-fg-primary">{info.label}</span>
                      <span className="text-caption text-fg-secondary">{info.desc}</span>
                    </button>
                  );
                })}
              </div>
            </div>
          )}
        </div>
      </Dialog>
    </>
  );
}
