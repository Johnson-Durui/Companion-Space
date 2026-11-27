import clsx from "clsx";
import { Button } from "../../ui/button";
import { TutorAvatar } from "../../ui/tutor-avatar";
import "./visuals.css";

export interface TutorPeekProps {
  tutorName: string;
  avatarUrl?: string | null;
  message: string;
  variant?: "edge" | "inline" | "empty-state";
  badge?: string;
  actionLabel?: string;
  onAction?: () => void;
  className?: string;
}

export function TutorPeek({
  tutorName,
  avatarUrl,
  message,
  variant = "inline",
  badge,
  actionLabel,
  onAction,
  className,
}: TutorPeekProps) {
  if (variant === "edge") {
    return (
      <div
        data-peek-variant="edge"
        className={clsx("vis-peek-edge", className)}
      >
        <TutorAvatar src={avatarUrl} name={tutorName} size="sm" ring />
        <span className="truncate text-caption font-semibold text-accent-strong">
          {message}
        </span>
      </div>
    );
  }

  if (variant === "empty-state") {
    return (
      <section
        data-peek-variant="empty-state"
        className={clsx(
          "flex flex-col items-center gap-4 rounded-xl border border-line-subtle bg-surface-card px-6 py-8 text-center shadow-1",
          className,
        )}
      >
        <div className="relative">
          {avatarUrl ? (
            <div className="h-28 w-24 overflow-hidden rounded-xl border-2 border-accent-soft bg-surface-sunken shadow-2">
              <img
                src={avatarUrl}
                alt={tutorName}
                decoding="async"
                loading="lazy"
                className="h-full w-full object-cover object-[50%_20%]"
              />
            </div>
          ) : (
            <TutorAvatar name={tutorName} size="xl" ring />
          )}
          {badge ? (
            <span className="absolute -bottom-2 left-1/2 -translate-x-1/2 whitespace-nowrap rounded-full bg-accent-soft px-2.5 py-0.5 text-caption font-semibold text-accent-strong shadow-1">
              {badge}
            </span>
          ) : null}
        </div>

        <div className="max-w-md space-y-1.5 pt-1">
          <p className="text-caption font-semibold text-fg-tertiary">{tutorName}</p>
          <p className="text-body text-fg-primary">{message}</p>
        </div>

        {onAction && actionLabel ? (
          <Button variant="primary" size="md" onClick={onAction}>
            {actionLabel}
          </Button>
        ) : null}
      </section>
    );
  }

  return (
    <div
      data-peek-variant="inline"
      className={clsx(
        "flex items-center gap-3 rounded-lg border border-line-subtle bg-surface-card px-4 py-3 shadow-1",
        className,
      )}
    >
      <TutorAvatar src={avatarUrl} name={tutorName} size="md" ring />
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-caption font-semibold text-accent-strong">{tutorName}</span>
          {badge ? (
            <span className="rounded-sm bg-accent-soft px-1.5 py-0.5 text-caption font-medium text-accent-strong">
              {badge}
            </span>
          ) : null}
        </div>
        <p className="mt-0.5 text-ui text-fg-primary">{message}</p>
      </div>
      {onAction && actionLabel ? (
        <Button variant="secondary" size="sm" onClick={onAction} className="shrink-0">
          {actionLabel}
        </Button>
      ) : null}
    </div>
  );
}
