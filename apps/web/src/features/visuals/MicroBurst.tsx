import { useEffect } from "react";
import clsx from "clsx";
import { Button } from "../../ui/button";
import { Sparkles, Star } from "../../ui/icons";
import { TutorAvatar } from "../../ui/tutor-avatar";
import { usePrefersReducedMotion } from "./reduced-motion";
import "./visuals.css";

export interface MicroBurstProps {
  active: boolean;
  kind?: "correct" | "combo" | "milestone";
  comboCount?: number;
  label?: string;
  gamificationEnabled?: boolean;
  reducedMotion?: boolean;
  className?: string;
}

export function MicroBurst({
  active,
  kind = "correct",
  comboCount,
  label,
  gamificationEnabled = true,
  reducedMotion,
  className,
}: MicroBurstProps) {
  const isReducedMotion = usePrefersReducedMotion(reducedMotion);

  if (!active || !gamificationEnabled) {
    return null;
  }

  const displayText =
    label ??
    (kind === "combo" && typeof comboCount === "number"
      ? `×${comboCount}`
      : kind === "milestone"
        ? "达成"
        : "答对");

  return (
    <span
      aria-hidden="true"
      data-burst-kind={kind}
      data-reduced-motion={isReducedMotion ? "true" : "false"}
      className={clsx(
        "relative inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-caption font-semibold",
        kind === "milestone"
          ? "border-warn bg-warn-soft text-warn-text"
          : kind === "combo"
            ? "border-accent bg-accent-soft text-accent-strong"
            : "border-ok bg-ok-soft text-ok-text",
        !isReducedMotion && "vis-burst-enter",
        className,
      )}
    >
      {kind === "milestone" ? (
        <Star className="h-3.5 w-3.5" aria-hidden="true" />
      ) : (
        <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
      )}
      <span>{displayText}</span>

      {!isReducedMotion ? (
        <svg
          viewBox="0 0 48 32"
          aria-hidden="true"
          data-burst-sparks="true"
          className="pointer-events-none absolute -top-2.5 -right-3 h-7 w-10"
        >
          <line
            x1="24"
            y1="12"
            x2="28"
            y2="3"
            stroke="var(--warn)"
            strokeWidth="2"
            strokeLinecap="round"
          />
          <line
            x1="33"
            y1="14"
            x2="43"
            y2="8"
            stroke="var(--ok)"
            strokeWidth="2"
            strokeLinecap="round"
          />
          <circle cx="40" cy="20" r="2.2" fill="var(--accent)" />
          <circle cx="18" cy="6" r="2" fill="var(--accent)" />
        </svg>
      ) : null}
    </span>
  );
}

export interface LevelUpCelebrationProps {
  open: boolean;
  level: number;
  title?: string;
  subtitle?: string;
  tutorName?: string;
  tutorAvatarUrl?: string | null;
  gamificationEnabled?: boolean;
  reducedMotion?: boolean;
  closeLabel?: string;
  onClose: () => void;
}

export function LevelUpCelebration({
  open,
  level,
  title,
  subtitle,
  tutorName,
  tutorAvatarUrl,
  gamificationEnabled = true,
  reducedMotion,
  closeLabel = "继续",
  onClose,
}: LevelUpCelebrationProps) {
  const isReducedMotion = usePrefersReducedMotion(reducedMotion);

  useEffect(() => {
    if (!open || !gamificationEnabled) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        onClose();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [gamificationEnabled, onClose, open]);

  if (!open || !gamificationEnabled) {
    return null;
  }

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={title ?? `Lv.${level}`}
      data-reduced-motion={isReducedMotion ? "true" : "false"}
      className="fixed inset-0 z-modal flex items-center justify-center bg-scrim p-4"
    >
      <div
        className={clsx(
          "w-full max-w-sm rounded-xl border border-line-subtle bg-surface-overlay p-6 text-center shadow-3",
          !isReducedMotion && "vis-burst-enter",
        )}
      >
        <div className="mx-auto mb-3 flex flex-col items-center gap-2">
          {tutorName ? (
            <TutorAvatar src={tutorAvatarUrl} name={tutorName} size="xl" ring />
          ) : (
            <span className="inline-grid h-14 w-14 place-items-center rounded-full bg-warn-soft text-warn-text">
              <Star className="h-7 w-7" aria-hidden="true" />
            </span>
          )}
          <span className="inline-flex items-center gap-1 rounded-full bg-accent-soft px-3 py-0.5 text-caption font-bold text-accent-strong">
            Lv.{level}
          </span>
        </div>

        <h2 className="text-title font-semibold text-fg-primary">{title ?? `Lv.${level}`}</h2>
        {subtitle ? (
          <p className="mt-2 text-ui text-fg-secondary">{subtitle}</p>
        ) : null}

        <div className="mt-5">
          <Button variant="primary" size="md" onClick={onClose} className="w-full">
            {closeLabel}
          </Button>
        </div>
      </div>
    </div>
  );
}
