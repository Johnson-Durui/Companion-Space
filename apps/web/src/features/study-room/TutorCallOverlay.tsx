import { useEffect } from "react";
import clsx from "clsx";
import type { Character } from "../../app/api";
import { Button } from "../../ui/button";
import { Calendar, Clock, Play, Volume2, X } from "../../ui/icons";
import { TutorAvatar } from "../../ui/tutor-avatar";
import { TeacherPreview } from "../characters/teacher-preview";
import { usePrefersReducedMotion } from "../visuals";

export interface TutorCallOverlayProps {
  open: boolean;
  courseId: string;
  courseName: string;
  tutorName: string;
  tutorAvatarUrl?: string | null;
  character?: Character | null;
  preferredTime?: string;
  greetingText?: string;
  reducedMotion?: boolean;
  onStartLesson: () => void;
  onSnooze: (minutes: number) => void;
  onDismiss: () => void;
}

export function TutorCallOverlay({
  open,
  courseId,
  courseName,
  tutorName,
  tutorAvatarUrl,
  character,
  preferredTime,
  greetingText,
  reducedMotion,
  onStartLesson,
  onSnooze,
  onDismiss,
}: TutorCallOverlayProps) {
  const isReducedMotion = usePrefersReducedMotion(reducedMotion);

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") onDismiss();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [onDismiss, open]);

  if (!open) return null;

  const icsHref = `/api/v2/courses/${encodeURIComponent(courseId)}/calendar.ics`;

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={`${tutorName}老师来电`}
      data-reduced-motion={isReducedMotion ? "true" : "false"}
      className="fixed inset-0 z-modal flex items-center justify-center bg-scrim p-4"
    >
      <div className="w-full max-w-md rounded-xl border border-line-subtle bg-surface-overlay p-6 text-center shadow-3 space-y-5">
        <div className="flex items-center justify-between">
          <span className="inline-flex items-center gap-1.5 rounded-full bg-accent-soft px-3 py-1 text-caption font-semibold text-accent-strong">
            <Volume2
              className={clsx("h-3.5 w-3.5", !isReducedMotion && "animate-pulse")}
              aria-hidden="true"
            />
            约定的上课时间到了{preferredTime ? ` · ${preferredTime}` : ""}
          </span>
          <button
            type="button"
            aria-label="关闭来电提醒"
            onClick={onDismiss}
            className="inline-grid h-8 w-8 place-items-center rounded-md text-fg-tertiary hover:bg-surface-sunken hover:text-fg-primary"
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>

        <div className="flex flex-col items-center gap-3">
          {character ? (
            <div className="h-36 w-24 overflow-hidden rounded-xl border-2 border-accent bg-surface-sunken shadow-2">
              <TeacherPreview
                character={character}
                pose="greeting"
                situation="idle"
                emotion="cheerful"
                disableIdleScheduler={false}
              />
            </div>
          ) : tutorAvatarUrl ? (
            <div className="h-32 w-28 overflow-hidden rounded-xl border-2 border-accent bg-surface-sunken shadow-2">
              <img
                src={tutorAvatarUrl}
                alt={tutorName}
                className="h-full w-full object-cover object-[50%_20%]"
              />
            </div>
          ) : (
            <TutorAvatar name={tutorName} size="xl" ring />
          )}

          <div className="space-y-1">
            <h2 className="text-title font-semibold text-fg-primary">{tutorName}老师来电</h2>
            <p className="text-caption font-medium text-fg-tertiary">{courseName}</p>
            <p className="mt-2 rounded-lg bg-surface-sunken px-4 py-2.5 text-ui text-fg-primary">
              {greetingText ?? "准备好了吗？今天我们按约定的时间，轻松开始一小步吧。"}
            </p>
          </div>
        </div>

        <div className="flex flex-col gap-2.5 sm:flex-row">
          <Button
            variant="primary"
            size="lg"
            leftIcon={<Play className="h-4 w-4" aria-hidden="true" />}
            onClick={onStartLesson}
            className="flex-1"
          >
            开始上课
          </Button>
          <Button
            variant="secondary"
            size="lg"
            leftIcon={<Clock className="h-4 w-4" aria-hidden="true" />}
            onClick={() => onSnooze(5)}
            className="flex-1"
          >
            稍后 5 分钟
          </Button>
        </div>

        <div className="pt-1 border-t border-line-subtle">
          <a
            href={icsHref}
            download={`${courseId}-schedule.ics`}
            className="inline-flex items-center gap-1.5 text-caption font-medium text-accent-strong hover:underline"
          >
            <Calendar className="h-3.5 w-3.5" aria-hidden="true" />
            导出上课日程到手机日历 (.ics)
          </a>
        </div>
      </div>
    </div>
  );
}
