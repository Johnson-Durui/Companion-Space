import clsx from "clsx";
import { Button } from "../../ui/button";
import { Eye, EyeOff, Shield } from "../../ui/icons";
import type { CameraPresenceErrorCode } from "./camera-presence";
import type { CameraPresenceState } from "./types";

export interface CameraPresenceLabels {
  onBadge: string;
  offBadge: string;
  turnOn: string;
  turnOff: string;
  statePresent: string;
  stateLookingAway: string;
  stateEyesClosed: string;
  localOnlyTag: string;
  errorConsent: string;
  errorUnsupported: string;
  errorDenied: string;
}

export interface CameraPresenceBarProps {
  enabled: boolean;
  consentGranted: boolean;
  presenceState?: CameraPresenceState;
  errorCode?: CameraPresenceErrorCode | null;
  statusNote?: string;
  labels?: Partial<CameraPresenceLabels>;
  onToggle: (nextEnabled: boolean) => void;
  onGrantConsent?: () => void;
  className?: string;
}

const DEFAULT_LABELS: CameraPresenceLabels = {
  onBadge: "检测中",
  offBadge: "已关闭",
  turnOn: "开启",
  turnOff: "关闭",
  statePresent: "在座",
  stateLookingAway: "偏头",
  stateEyesClosed: "闭眼",
  localOnlyTag: "本地",
  errorConsent: "待授权",
  errorUnsupported: "不支持",
  errorDenied: "无权限",
};

function presenceLabel(state: CameraPresenceState, labels: CameraPresenceLabels): string {
  switch (state) {
    case "looking_away":
      return labels.stateLookingAway;
    case "eyes_closed":
      return labels.stateEyesClosed;
    default:
      return labels.statePresent;
  }
}

function errorLabel(
  code: CameraPresenceErrorCode | null | undefined,
  labels: CameraPresenceLabels,
): string | null {
  if (!code) return null;
  if (code === "consent_required") return labels.errorConsent;
  if (code === "camera_unsupported") return labels.errorUnsupported;
  return labels.errorDenied;
}

export function CameraPresenceBar({
  enabled,
  consentGranted,
  presenceState = "present",
  errorCode,
  statusNote,
  labels,
  onToggle,
  onGrantConsent,
  className,
}: CameraPresenceBarProps) {
  const merged = { ...DEFAULT_LABELS, ...labels };
  const errText = errorLabel(errorCode, merged);

  if (enabled) {
    return (
      <div
        role="status"
        aria-live="polite"
        data-camera-active="true"
        data-presence-state={presenceState}
        className={clsx(
          "inline-flex flex-wrap items-center gap-2.5 rounded-full border border-ok bg-ok-soft px-3.5 py-1.5 text-caption font-medium text-ok-text shadow-1",
          className,
        )}
      >
        <span
          aria-hidden="true"
          className="h-2.5 w-2.5 rounded-full bg-ok motion-safe:animate-pulse"
        />
        <Eye className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
        <span>
          {merged.onBadge} · {presenceLabel(presenceState, merged)}
        </span>
        <span className="inline-flex items-center gap-1 rounded-full bg-surface-card px-2 py-0.5 text-caption text-fg-secondary">
          <Shield className="h-3 w-3" aria-hidden="true" />
          {merged.localOnlyTag}
        </span>
        <Button
          variant="secondary"
          size="sm"
          onClick={() => onToggle(false)}
          className="h-7 min-h-7 px-2.5"
        >
          {merged.turnOff}
        </Button>
      </div>
    );
  }

  return (
    <div
      data-camera-active="false"
      className={clsx(
        "flex flex-wrap items-center justify-between gap-3 rounded-lg border border-line-subtle bg-surface-card px-3.5 py-2.5 shadow-1",
        className,
      )}
    >
      <div className="flex min-w-0 items-center gap-2.5">
        <EyeOff className="h-4 w-4 shrink-0 text-fg-tertiary" aria-hidden="true" />
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-ui font-medium text-fg-primary">{merged.offBadge}</span>
            {errText ? (
              <span className="rounded-sm bg-warn-soft px-1.5 py-0.5 text-caption font-medium text-warn-text">
                {errText}
              </span>
            ) : null}
          </div>
          {statusNote ? (
            <p className="text-caption text-fg-secondary">{statusNote}</p>
          ) : null}
        </div>
      </div>

      <Button
        variant="secondary"
        size="sm"
        onClick={() => {
          if (!consentGranted) {
            onGrantConsent?.();
          }
          onToggle(true);
        }}
      >
        {merged.turnOn}
      </Button>
    </div>
  );
}
