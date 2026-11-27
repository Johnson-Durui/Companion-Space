import clsx from "clsx";
import { Button } from "../../ui/button";
import { X } from "../../ui/icons";
import { usePrefersReducedMotion } from "./reduced-motion";
import "./visuals.css";

export type SidekickPetState = "idle" | "nudge" | "celebrate" | "transform" | "sleepy";
export type SidekickPetArchetype = "plush" | "bunny" | "hero" | "robot";

export interface SidekickPetProps {
  name?: string;
  archetype?: SidekickPetArchetype;
  state: SidekickPetState;
  message?: string;
  badge?: string;
  actionLabel?: string;
  dismissLabel?: string;
  gamificationEnabled?: boolean;
  reducedMotion?: boolean;
  onAction?: () => void;
  onDismissNudge?: () => void;
  className?: string;
}

function PetMascotSvg({
  archetype,
  state,
}: {
  archetype: SidekickPetArchetype;
  state: SidekickPetState;
}) {
  const isSleepy = state === "sleepy";
  const isTransform = state === "transform";
  const isCelebrate = state === "celebrate";

  if (archetype === "robot") {
    return (
      <svg viewBox="0 0 64 64" className="h-12 w-12" aria-hidden="true">
        <line x1="32" y1="7" x2="32" y2="16" stroke="var(--accent)" strokeWidth="2.5" strokeLinecap="round" />
        <circle cx="32" cy="6" r="3" fill={isTransform ? "var(--warn)" : "var(--accent)"} />
        <rect
          x="12"
          y="16"
          width="40"
          height="34"
          rx="11"
          fill="var(--surface-sunken)"
          stroke="var(--accent)"
          strokeWidth="2.5"
        />
        <rect x="18" y="23" width="28" height="19" rx="6" fill="var(--text-primary)" />
        {isSleepy ? (
          <g stroke="var(--accent-on-dark)" strokeWidth="2.2" strokeLinecap="round">
            <line x1="23" y1="33" x2="29" y2="33" />
            <line x1="35" y1="33" x2="41" y2="33" />
          </g>
        ) : (
          <g fill={isCelebrate ? "var(--warn)" : "var(--accent-on-dark)"}>
            <circle cx="26" cy="31" r="2.8" />
            <circle cx="38" cy="31" r="2.8" />
            <path
              d="M27 37 Q32 40 37 37"
              fill="none"
              stroke="var(--accent-on-dark)"
              strokeWidth="2"
              strokeLinecap="round"
            />
          </g>
        )}
      </svg>
    );
  }

  if (archetype === "hero") {
    return (
      <svg viewBox="0 0 64 64" className="h-12 w-12" aria-hidden="true">
        {isTransform ? (
          <polygon
            points="32,3 57,17 57,47 32,61 7,47 7,17"
            fill="var(--warn-soft)"
            stroke="var(--warn)"
            strokeWidth="2"
          />
        ) : null}
        <polygon
          points="32,10 50,20 50,44 32,54 14,44 14,20"
          fill="var(--accent)"
          stroke="var(--accent-strong)"
          strokeWidth="2"
        />
        <rect x="20" y="26" width="24" height="10" rx="5" fill="var(--surface-card)" />
        <circle cx="27" cy="31" r="2.4" fill="var(--accent-strong)" />
        <circle cx="37" cy="31" r="2.4" fill="var(--accent-strong)" />
        <polygon points="32,40 36,46 28,46" fill="var(--warn)" />
      </svg>
    );
  }

  // Original stitched plush / bunny companion
  return (
    <svg viewBox="0 0 64 64" className="h-12 w-12" aria-hidden="true">
      {archetype === "bunny" ? (
        <>
          <ellipse
            cx="22"
            cy="16"
            rx="6"
            ry="13"
            fill="var(--surface-card)"
            stroke="var(--border-control)"
            strokeWidth="2"
            transform="rotate(-10 22 16)"
          />
          <ellipse
            cx="42"
            cy="16"
            rx="6"
            ry="13"
            fill="var(--surface-card)"
            stroke="var(--border-control)"
            strokeWidth="2"
            transform="rotate(10 42 16)"
          />
        </>
      ) : (
        <>
          <circle cx="18" cy="20" r="8" fill="var(--text-primary)" />
          <circle cx="46" cy="20" r="8" fill="var(--text-primary)" />
        </>
      )}
      <circle
        cx="32"
        cy="37"
        r="17"
        fill="var(--surface-card)"
        stroke="var(--border-control)"
        strokeWidth="2"
      />
      {isSleepy ? (
        <g stroke="var(--text-primary)" strokeWidth="2.1" strokeLinecap="round">
          <path d="M23 36 Q26 38 29 36" fill="none" />
          <path d="M35 36 Q38 38 41 36" fill="none" />
        </g>
      ) : (
        <g fill="var(--text-primary)">
          <circle cx="26" cy="35" r="2.3" />
          <circle cx="38" cy="35" r="2.3" />
          <path
            d="M28 41 Q32 45 36 41"
            fill="none"
            stroke="var(--text-primary)"
            strokeWidth="2"
            strokeLinecap="round"
          />
        </g>
      )}
      <ellipse cx="21" cy="40" rx="3" ry="1.8" fill="var(--accent-soft)" />
      <ellipse cx="43" cy="40" rx="3" ry="1.8" fill="var(--accent-soft)" />
      <path d="M19 51 Q32 57 45 51 L43 57 Q32 61 21 57 Z" fill="var(--ok)" opacity="0.82" />
    </svg>
  );
}

export function SidekickPet({
  name = "伴宠",
  archetype = "bunny",
  state,
  message,
  badge,
  actionLabel,
  dismissLabel = "关闭",
  gamificationEnabled = true,
  reducedMotion,
  onAction,
  onDismissNudge,
  className,
}: SidekickPetProps) {
  const isReducedMotion = usePrefersReducedMotion(reducedMotion);

  if (!gamificationEnabled) {
    return null;
  }

  const animClass = isReducedMotion
    ? ""
    : state === "celebrate"
      ? "vis-pet-anim-celebrate"
      : state === "transform"
        ? "vis-pet-anim-transform"
        : state === "idle"
          ? "vis-pet-anim-idle"
          : "";

  const showBubble = Boolean(message) || state === "nudge" || state === "sleepy" || state === "transform";

  return (
    <div
      data-sidekick-state={state}
      data-sidekick-archetype={archetype}
      data-nudge-level={state === "nudge" ? "L2" : undefined}
      data-special-action={
        state === "transform" || state === "sleepy" ? state : undefined
      }
      data-reduced-motion={isReducedMotion ? "true" : "false"}
      className={clsx("inline-flex items-end gap-2.5 max-w-full", className)}
    >
      <div
        className={clsx(
          "inline-grid h-14 w-14 shrink-0 place-items-center rounded-xl border bg-surface-card shadow-2",
          state === "transform"
            ? "border-warn ring-2 ring-warn-soft"
            : state === "celebrate"
              ? "border-ok ring-2 ring-ok-soft"
              : "border-line-subtle",
          animClass,
        )}
      >
        <PetMascotSvg archetype={archetype} state={state} />
      </div>

      {showBubble ? (
        <div
          role="status"
          aria-live="polite"
          className="min-w-0 flex-1 rounded-lg rounded-bl-sm border border-line-subtle bg-surface-overlay px-3.5 py-2.5 shadow-2"
        >
          <div className="flex items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="text-caption font-semibold text-accent-strong">{name}</span>
              {badge ? (
                <span className="rounded-sm bg-surface-sunken px-1.5 py-0.5 text-caption font-medium text-fg-tertiary">
                  {badge}
                </span>
              ) : null}
            </div>
            {onDismissNudge ? (
              <button
                type="button"
                aria-label={dismissLabel}
                onClick={onDismissNudge}
                className="inline-grid h-6 w-6 place-items-center rounded-sm text-fg-tertiary hover:bg-surface-sunken hover:text-fg-primary"
              >
                <X className="h-3.5 w-3.5" aria-hidden="true" />
              </button>
            ) : null}
          </div>

          {message ? (
            <p className="mt-1 text-ui text-fg-primary leading-snug">{message}</p>
          ) : null}

          {onAction && actionLabel ? (
            <div className="mt-2">
              <Button variant="secondary" size="sm" onClick={onAction}>
                {actionLabel}
              </Button>
            </div>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
