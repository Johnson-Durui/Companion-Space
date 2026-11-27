import { useState } from "react";
import clsx from "clsx";
import { Button } from "../../ui/button";
import { Calendar, Sparkles, X } from "../../ui/icons";
import { usePrefersReducedMotion } from "./reduced-motion";
import "./visuals.css";

export interface FestivalEventData {
  id: string;
  kind?: "festival" | "seasonal" | "fresh_start" | "personal_optional" | "exam_blessing" | "weather" | string;
  name: string;
  ui_badge?: string;
  ambient_effect?: string;
  message?: string;
}

export interface FestivalBannerProps {
  event: FestivalEventData | null;
  dismissible?: boolean;
  dismissLabel?: string;
  actionLabel?: string;
  reducedMotion?: boolean;
  onAction?: () => void;
  onDismiss?: (eventId: string) => void;
  className?: string;
}

export function FestivalBanner({
  event,
  dismissible = true,
  dismissLabel = "关闭",
  actionLabel,
  reducedMotion,
  onAction,
  onDismiss,
  className,
}: FestivalBannerProps) {
  const [dismissedId, setDismissedId] = useState<string | null>(null);
  const isReducedMotion = usePrefersReducedMotion(reducedMotion);

  if (!event || dismissedId === event.id) {
    return null;
  }

  const isFreshStart = event.kind === "fresh_start" || event.kind === "exam_blessing";

  return (
    <aside
      role="status"
      aria-live="polite"
      data-event-id={event.id}
      data-event-kind={event.kind ?? "seasonal"}
      data-collectible="false"
      data-grants-xp="false"
      data-reduced-motion={isReducedMotion ? "true" : "false"}
      className={clsx(
        "flex flex-wrap items-center justify-between gap-3 rounded-lg border px-4 py-3 shadow-1",
        isFreshStart
          ? "border-accent-soft bg-accent-soft text-accent-strong"
          : "border-line-subtle bg-warn-soft text-warn-text",
        className,
      )}
    >
      <div className="flex min-w-0 items-center gap-3">
        <span
          aria-hidden="true"
          className={clsx(
            "inline-grid h-8 w-8 shrink-0 place-items-center rounded-md",
            isFreshStart ? "bg-accent text-on-accent" : "bg-warn text-on-accent",
          )}
        >
          {isFreshStart ? <Calendar className="h-4 w-4" /> : <Sparkles className="h-4 w-4" />}
        </span>
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <strong className="text-ui font-semibold text-fg-primary">{event.name}</strong>
            {event.ui_badge ? (
              <span className="rounded-full bg-surface-card px-2 py-0.5 text-caption font-semibold text-fg-secondary">
                {event.ui_badge}
              </span>
            ) : null}
          </div>
          {event.message ? (
            <p className="mt-0.5 text-caption text-fg-secondary">{event.message}</p>
          ) : null}
        </div>
      </div>

      <div className="flex items-center gap-2">
        {onAction && actionLabel ? (
          <Button variant="secondary" size="sm" onClick={onAction}>
            {actionLabel}
          </Button>
        ) : null}
        {dismissible ? (
          <button
            type="button"
            aria-label={dismissLabel}
            onClick={() => {
              setDismissedId(event.id);
              onDismiss?.(event.id);
            }}
            className="inline-grid h-8 w-8 place-items-center rounded-md text-fg-secondary hover:bg-surface-card hover:text-fg-primary"
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        ) : null}
      </div>
    </aside>
  );
}
