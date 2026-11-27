import clsx from "clsx";
import { Button } from "../../ui/button";
import { usePrefersReducedMotion } from "./reduced-motion";
import "./visuals.css";

export interface FocusGrowthStage {
  stage: number;
  min_focus_blocks: number;
  label: string;
  visual_state?: string;
  caption?: string;
}

export interface FocusGrowthWidgetProps {
  title: string;
  tutorName?: string;
  visualKind?: string;
  focusBlocks: number;
  stage?: number;
  stages?: FocusGrowthStage[];
  gamificationEnabled?: boolean;
  reducedMotion?: boolean;
  compact?: boolean;
  actionLabel?: string;
  onAction?: () => void;
  className?: string;
}

const DEFAULT_STAGES: FocusGrowthStage[] = [
  { stage: 1, min_focus_blocks: 0, label: "阶段1" },
  { stage: 2, min_focus_blocks: 3, label: "阶段2" },
  { stage: 3, min_focus_blocks: 8, label: "阶段3" },
  { stage: 4, min_focus_blocks: 16, label: "阶段4" },
  { stage: 5, min_focus_blocks: 30, label: "阶段5" },
];

type GrowthArchetype = "orbit" | "blossom" | "lantern" | "crystal" | "matrix" | "bamboo";

function resolveArchetype(visualKind?: string): GrowthArchetype {
  const kind = (visualKind ?? "").toLowerCase();
  if (kind.includes("flower") || kind.includes("sunflower") || kind.includes("bouquet")) {
    return "blossom";
  }
  if (kind.includes("lantern") || kind.includes("hourglass")) {
    return "lantern";
  }
  if (kind.includes("shield") || kind.includes("crystal") || kind.includes("feather")) {
    return "crystal";
  }
  if (kind.includes("led") || kind.includes("pixel") || kind.includes("soundwave")) {
    return "matrix";
  }
  if (kind.includes("bamboo") || kind.includes("clover")) {
    return "bamboo";
  }
  return "orbit";
}

export function resolveGrowthStage(
  focusBlocks: number,
  stages: FocusGrowthStage[],
  explicitStage?: number,
): {
  current: FocusGrowthStage;
  next: FocusGrowthStage | null;
  progressPercent: number;
} {
  const sorted = [...stages].sort((a, b) => a.stage - b.stage);
  const clampedBlocks = Math.max(0, focusBlocks);

  let current = sorted[0] ?? DEFAULT_STAGES[0];
  if (typeof explicitStage === "number") {
    current =
      sorted.find((item) => item.stage === explicitStage) ??
      sorted[Math.max(0, Math.min(sorted.length - 1, explicitStage - 1))] ??
      current;
  } else {
    for (const item of sorted) {
      if (clampedBlocks >= item.min_focus_blocks) {
        current = item;
      }
    }
  }

  const currentIdx = sorted.findIndex((item) => item.stage === current.stage);
  const next = currentIdx >= 0 && currentIdx + 1 < sorted.length ? sorted[currentIdx + 1] : null;
  if (!next) {
    return { current, next: null, progressPercent: 100 };
  }
  const span = Math.max(1, next.min_focus_blocks - current.min_focus_blocks);
  const ratio = (clampedBlocks - current.min_focus_blocks) / span;
  const progressPercent = Math.round(Math.max(0, Math.min(1, ratio)) * 100);
  return { current, next, progressPercent };
}

function GrowthIllustration({
  archetype,
  stage,
}: {
  archetype: GrowthArchetype;
  stage: number;
}) {
  const level = Math.max(1, Math.min(5, stage));

  if (archetype === "blossom") {
    return (
      <svg viewBox="0 0 120 96" className="h-full w-full" aria-hidden="true">
        <path
          d="M14 78 Q52 68 82 44 T108 24"
          fill="none"
          stroke="var(--retry)"
          strokeWidth="4.5"
          strokeLinecap="round"
        />
        {level >= 2 ? (
          <path
            d="M52 64 Q64 46 72 30"
            fill="none"
            stroke="var(--retry)"
            strokeWidth="3"
            strokeLinecap="round"
          />
        ) : null}
        <circle cx="44" cy="64" r={level >= 3 ? 8 : 5} fill="var(--accent)" opacity="0.88" />
        {level >= 2 ? <circle cx="72" cy="30" r={level >= 4 ? 9 : 6} fill="var(--accent)" /> : null}
        {level >= 3 ? <circle cx="94" cy="34" r="7.5" fill="var(--accent-on-dark)" /> : null}
        {level >= 4 ? <ellipse cx="86" cy="54" rx="9" ry="4.5" fill="var(--ok)" transform="rotate(18 86 54)" /> : null}
        {level >= 5 ? (
          <circle cx="104" cy="22" r="8" fill="var(--warn)" className="vis-growth-glow" />
        ) : null}
      </svg>
    );
  }

  if (archetype === "lantern") {
    return (
      <svg viewBox="0 0 120 96" className="h-full w-full" aria-hidden="true">
        <line x1="60" y1="8" x2="60" y2="24" stroke="var(--border-control)" strokeWidth="2.5" />
        <rect
          x="38"
          y="24"
          width="44"
          height="52"
          rx="14"
          fill="var(--accent-soft)"
          stroke="var(--accent)"
          strokeWidth="2.5"
        />
        <circle
          cx="60"
          cy="50"
          r={6 + level * 2.5}
          fill="var(--warn)"
          opacity={0.35 + level * 0.12}
          className="vis-growth-glow"
        />
        <circle cx="60" cy="50" r="6" fill="var(--accent-strong)" />
        {level >= 3 ? (
          <path
            d="M36 44 Q24 54 32 72 M84 44 Q96 54 88 72"
            fill="none"
            stroke="var(--accent)"
            strokeWidth="2"
            strokeLinecap="round"
          />
        ) : null}
      </svg>
    );
  }

  if (archetype === "crystal") {
    return (
      <svg viewBox="0 0 120 96" className="h-full w-full" aria-hidden="true">
        <polygon
          points="60,12 92,32 92,66 60,84 28,66 28,32"
          fill="var(--accent-soft)"
          stroke="var(--accent)"
          strokeWidth="2.5"
        />
        {level >= 2 ? (
          <polygon
            points="60,22 82,36 82,62 60,74 38,62 38,36"
            fill="none"
            stroke="var(--info)"
            strokeWidth="2"
          />
        ) : null}
        <polygon
          points="60,32 74,48 60,64 46,48"
          fill={level >= 4 ? "var(--warn)" : "var(--accent)"}
          className="vis-growth-glow"
        />
      </svg>
    );
  }

  if (archetype === "matrix") {
    const litCells = level * 3;
    return (
      <svg viewBox="0 0 120 96" className="h-full w-full" aria-hidden="true">
        <rect
          x="18"
          y="14"
          width="84"
          height="68"
          rx="12"
          fill="var(--surface-sunken)"
          stroke="var(--border-default)"
          strokeWidth="2"
        />
        {Array.from({ length: 15 }, (_, index) => {
          const col = index % 5;
          const row = Math.floor(index / 5);
          const lit = index < litCells;
          return (
            <rect
              key={index}
              x={28 + col * 14}
              y={24 + row * 18}
              width="10"
              height="12"
              rx="3"
              fill={lit ? (index % 3 === 0 ? "var(--warn)" : "var(--accent)") : "var(--border-subtle)"}
            />
          );
        })}
      </svg>
    );
  }

  if (archetype === "bamboo") {
    return (
      <svg viewBox="0 0 120 96" className="h-full w-full" aria-hidden="true">
        <path d="M36 70 H84 L78 86 H42 Z" fill="var(--retry)" opacity="0.7" />
        <line x1="60" y1="70" x2="60" y2={70 - level * 11} stroke="var(--ok)" strokeWidth="6" strokeLinecap="round" />
        {level >= 2 ? (
          <ellipse cx="46" cy="52" rx="10" ry="4.5" fill="var(--ok)" transform="rotate(-24 46 52)" />
        ) : null}
        {level >= 3 ? (
          <ellipse cx="74" cy="42" rx="10" ry="4.5" fill="var(--ok)" transform="rotate(22 74 42)" />
        ) : null}
        {level >= 4 ? (
          <line x1="46" y1="70" x2="46" y2="36" stroke="var(--mastery-mastered)" strokeWidth="4.5" strokeLinecap="round" />
        ) : null}
        {level >= 5 ? (
          <circle cx="76" cy="24" r="6" fill="var(--warn)" className="vis-growth-glow" />
        ) : null}
      </svg>
    );
  }

  // Default: Star Orbit (e.g. Xuechuan's celestial orbit)
  return (
    <svg viewBox="0 0 120 96" className="h-full w-full" aria-hidden="true">
      <ellipse
        cx="60"
        cy="48"
        rx="46"
        ry="18"
        fill="none"
        stroke="var(--accent)"
        strokeWidth="2"
        opacity="0.7"
        transform="rotate(-18 60 48)"
      />
      {level >= 3 ? (
        <ellipse
          cx="60"
          cy="48"
          rx="34"
          ry="13"
          fill="none"
          stroke="var(--warn)"
          strokeWidth="1.8"
          opacity="0.8"
          transform="rotate(24 60 48)"
        />
      ) : null}
      <circle cx="60" cy="48" r="7" fill="var(--warn)" className="vis-growth-glow" />
      {level >= 2 ? <circle cx="24" cy="56" r="4.5" fill="var(--accent)" /> : null}
      {level >= 3 ? <circle cx="92" cy="34" r="4.5" fill="var(--accent-strong)" /> : null}
      {level >= 4 ? (
        <polyline
          points="24,56 60,48 92,34"
          fill="none"
          stroke="var(--accent)"
          strokeWidth="1.5"
          strokeDasharray="3 2"
        />
      ) : null}
      {level >= 5 ? <circle cx="96" cy="60" r="5" fill="var(--ok)" /> : null}
    </svg>
  );
}

export function FocusGrowthWidget({
  title,
  tutorName,
  visualKind,
  focusBlocks,
  stage,
  stages = DEFAULT_STAGES,
  gamificationEnabled = true,
  reducedMotion,
  compact = false,
  actionLabel,
  onAction,
  className,
}: FocusGrowthWidgetProps) {
  const isReducedMotion = usePrefersReducedMotion(reducedMotion);
  if (!gamificationEnabled) {
    return null;
  }

  const archetype = resolveArchetype(visualKind);
  const { current, next, progressPercent } = resolveGrowthStage(focusBlocks, stages, stage);

  return (
    <section
      data-growth-archetype={archetype}
      data-growth-stage={current.stage}
      data-reduced-motion={isReducedMotion ? "true" : "false"}
      className={clsx(
        "rounded-lg border border-line-subtle bg-surface-card shadow-1",
        compact ? "p-3.5" : "p-5",
        className,
      )}
    >
      <div className={clsx("flex items-center gap-4", compact ? "flex-row" : "flex-col sm:flex-row")}>
        <div
          className={clsx(
            "shrink-0 rounded-lg border border-line-subtle bg-surface-sunken p-2",
            compact ? "h-20 w-24" : "h-24 w-32",
          )}
        >
          <GrowthIllustration archetype={archetype} stage={current.stage} />
        </div>

        <div className="min-w-0 flex-1 space-y-1.5">
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center rounded-full bg-accent-soft px-2.5 py-0.5 text-caption font-semibold text-accent-strong">
              {current.stage} / {stages.length} · {current.label}
            </span>
            {tutorName ? (
              <span className="text-caption text-fg-tertiary">{tutorName}</span>
            ) : null}
          </div>

          <h3 className="text-body font-semibold text-fg-primary">{title}</h3>
          {current.caption ? (
            <p className="text-ui text-fg-secondary">{current.caption}</p>
          ) : null}

          <div className="pt-1">
            <div className="flex items-center justify-between text-caption text-fg-tertiary mb-1">
              <span>{next ? `${focusBlocks} / ${next.min_focus_blocks}` : `${focusBlocks}`}</span>
              <span>{progressPercent}%</span>
            </div>
            <div
              role="progressbar"
              aria-valuenow={progressPercent}
              aria-valuemin={0}
              aria-valuemax={100}
              aria-label={title}
              className="h-2 w-full overflow-hidden rounded-full bg-surface-sunken"
            >
              <div
                className="h-full rounded-full bg-accent"
                style={{ width: `${progressPercent}%` }}
              />
            </div>
          </div>
        </div>

        {onAction && actionLabel ? (
          <Button variant="secondary" size="sm" onClick={onAction} className="shrink-0">
            {actionLabel}
          </Button>
        ) : null}
      </div>
    </section>
  );
}
