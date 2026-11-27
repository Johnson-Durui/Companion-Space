import type { ReactNode } from "react";
import clsx from "clsx";
import "./visuals.css";

export type RoomTimeOfDay = "morning" | "afternoon" | "evening" | "night";

export type RoomDecorItem =
  | "bookshelf"
  | "desk_lamp"
  | "plant"
  | "star_globe"
  | "window_curtain";

export interface TutorRoomBackdropProps {
  timeOfDay?: RoomTimeOfDay;
  sceneUrl?: string | null;
  unlockedDecor?: RoomDecorItem[];
  intensity?: "subtle" | "ambient";
  className?: string;
  children?: ReactNode;
}

export function resolveTimeOfDay(date: Date = new Date()): RoomTimeOfDay {
  const hour = date.getHours();
  if (hour >= 5 && hour < 12) return "morning";
  if (hour >= 12 && hour < 17) return "afternoon";
  if (hour >= 17 && hour < 21) return "evening";
  return "night";
}

const DEFAULT_DECOR: RoomDecorItem[] = ["bookshelf", "desk_lamp"];

export function TutorRoomBackdrop({
  timeOfDay,
  sceneUrl,
  unlockedDecor = DEFAULT_DECOR,
  intensity = "ambient",
  className,
  children,
}: TutorRoomBackdropProps) {
  const tod = timeOfDay ?? resolveTimeOfDay();
  const decorSet = new Set<RoomDecorItem>(unlockedDecor);
  const isNight = tod === "night";

  return (
    <div
      data-tod={tod}
      data-intensity={intensity}
      data-scene-mode={sceneUrl ? "custom" : "illustrated"}
      className={clsx("vis-room", className)}
    >
      <div className="vis-room-scene" aria-hidden="true">
        {sceneUrl ? (
          <>
            <img
              src={sceneUrl}
              alt=""
              decoding="async"
              loading="lazy"
              className="vis-room-photo"
            />
            <div className="vis-room-scrim" />
          </>
        ) : (
          <svg
            viewBox="0 0 1200 720"
            preserveAspectRatio="xMidYMid slice"
            className="h-full w-full"
          >
            <defs>
              <radialGradient id="visRoomGlow" cx="0.82" cy="0.16" r="0.58">
                <stop offset="0%" stopColor="var(--vis-room-glow)" />
                <stop offset="100%" stopColor="var(--surface-page)" stopOpacity="0" />
              </radialGradient>
              <radialGradient id="visLampWarm" cx="0.18" cy="0.72" r="0.45">
                <stop offset="0%" stopColor="var(--vis-room-warm)" />
                <stop offset="100%" stopColor="var(--surface-page)" stopOpacity="0" />
              </radialGradient>
            </defs>

            <rect width="1200" height="720" fill="url(#visRoomGlow)" />
            <rect width="1200" height="720" fill="url(#visLampWarm)" />

            {/* Arched room window */}
            <g opacity="0.52">
              <path
                d="M860 360 V150 A135 135 0 0 1 1130 150 V360 Z"
                fill="var(--vis-room-sky)"
              />
              <path
                d="M860 360 V150 A135 135 0 0 1 1130 150 V360 Z"
                fill="none"
                stroke="var(--vis-room-wood)"
                strokeWidth="7"
              />
              <line
                x1="995"
                y1="18"
                x2="995"
                y2="360"
                stroke="var(--vis-room-wood)"
                strokeWidth="5"
              />
              <line
                x1="860"
                y1="210"
                x2="1130"
                y2="210"
                stroke="var(--vis-room-wood)"
                strokeWidth="5"
              />
              {isNight ? (
                <g fill="var(--accent-on-dark)" opacity="0.8">
                  <circle cx="930" cy="112" r="3" />
                  <circle cx="1055" cy="96" r="2.5" />
                  <circle cx="1078" cy="166" r="2" />
                </g>
              ) : null}
            </g>

            {/* Optional Window Curtain */}
            {decorSet.has("window_curtain") ? (
              <path
                data-decor="window_curtain"
                d="M848 16 Q890 150 860 370 H838 V16 Z"
                fill="var(--accent-soft)"
                opacity="0.48"
              />
            ) : null}

            {/* Progressive Decor: Bookshelf */}
            {decorSet.has("bookshelf") ? (
              <g data-decor="bookshelf" fill="var(--vis-room-wood)" opacity="0.22">
                <rect x="34" y="132" width="166" height="12" rx="6" />
                <rect x="48" y="88" width="20" height="44" rx="4" />
                <rect x="74" y="76" width="24" height="56" rx="4" />
                <rect x="104" y="96" width="18" height="36" rx="4" />
                <rect x="34" y="246" width="166" height="12" rx="6" />
              </g>
            ) : null}

            {/* Progressive Decor: Warm Desk Lamp */}
            {decorSet.has("desk_lamp") ? (
              <g data-decor="desk_lamp" opacity="0.34">
                <circle cx="152" cy="540" r="96" fill="var(--vis-room-warm)" />
                <rect x="104" y="592" width="54" height="9" rx="4.5" fill="var(--vis-room-wood)" />
                <path
                  d="M131 592 L116 534 L152 518"
                  fill="none"
                  stroke="var(--vis-room-wood)"
                  strokeWidth="6"
                  strokeLinecap="round"
                />
                <path d="M136 508 L174 526 L146 544 Z" fill="var(--warn)" opacity="0.7" />
              </g>
            ) : null}

            {/* Progressive Decor: Window Plant */}
            {decorSet.has("plant") ? (
              <g data-decor="plant" opacity="0.36">
                <path
                  d="M1044 612 C1018 594 1006 566 1024 554 C1038 564 1044 584 1044 612 Z"
                  fill="var(--vis-room-leaf)"
                />
                <path
                  d="M1048 612 C1074 592 1088 568 1070 554 C1054 564 1048 584 1048 612 Z"
                  fill="var(--ok)"
                />
                <path d="M1018 608 H1074 L1066 648 H1026 Z" fill="var(--retry)" opacity="0.6" />
              </g>
            ) : null}

            {/* Progressive Decor: Star Globe */}
            {decorSet.has("star_globe") ? (
              <g data-decor="star_globe" opacity="0.34">
                <circle
                  cx="942"
                  cy="584"
                  r="34"
                  fill="none"
                  stroke="var(--accent)"
                  strokeWidth="3"
                />
                <ellipse
                  cx="942"
                  cy="584"
                  rx="48"
                  ry="14"
                  fill="none"
                  stroke="var(--warn)"
                  strokeWidth="2.5"
                  transform="rotate(-22 942 584)"
                />
                <circle cx="942" cy="584" r="8" fill="var(--accent)" />
              </g>
            ) : null}
          </svg>
        )}
      </div>

      {children ? <div className="vis-room-content">{children}</div> : null}
    </div>
  );
}
