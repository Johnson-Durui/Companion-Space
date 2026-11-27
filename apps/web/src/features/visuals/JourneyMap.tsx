import clsx from "clsx";
import { Award, Check, Sparkles } from "../../ui/icons";
import "./visuals.css";

export type JourneyMasteryStatus = "unseen" | "weak" | "learning" | "fragile" | "mastered";

export interface JourneyStop {
  id: string;
  title: string;
  masteryStatus: JourneyMasteryStatus;
  masteryScore?: number;
  examWeight?: number;
  active?: boolean;
  subtitle?: string;
}

export interface JourneyStageGate {
  id: string;
  title: string;
  status: "passed" | "ready" | "locked";
  scoreLabel?: string;
  requirementText?: string;
}

export interface JourneyChapter {
  id: string;
  title: string;
  subtitle?: string;
  status?: "completed" | "active" | "upcoming";
  stops: JourneyStop[];
  gate?: JourneyStageGate;
}

export interface JourneyMapLabels {
  legendWeak: string;
  legendFragile: string;
  legendMastered: string;
  legendUnseen: string;
  legendGate: string;
  statusWeak: string;
  statusLearning: string;
  statusFragile: string;
  statusMastered: string;
  statusUnseen: string;
  gatePassed: string;
  gateReady: string;
  gateLocked: string;
}

export interface JourneyMapProps {
  chapters: JourneyChapter[];
  selectedStopId?: string | null;
  onSelectStop?: (stop: JourneyStop, chapter: JourneyChapter) => void;
  onSelectGate?: (gate: JourneyStageGate, chapter: JourneyChapter) => void;
  tutorAvatarUrl?: string | null;
  tutorName?: string;
  themeVariant?: "primary" | "teen" | "adult";
  showLegend?: boolean;
  labels?: Partial<JourneyMapLabels>;
  className?: string;
}

const DEFAULT_LABELS: JourneyMapLabels = {
  legendWeak: "待攻克",
  legendFragile: "还不稳",
  legendMastered: "已掌握",
  legendUnseen: "未开始",
  legendGate: "阶段关",
  statusWeak: "待攻克",
  statusLearning: "在学",
  statusFragile: "还不稳",
  statusMastered: "已掌握",
  statusUnseen: "未开始",
  gatePassed: "已通关",
  gateReady: "可挑战",
  gateLocked: "待解锁",
};

function masterySymbol(status: JourneyMasteryStatus): string {
  switch (status) {
    case "mastered":
      return "✓";
    case "weak":
      return "!";
    case "fragile":
      return "~";
    case "learning":
      return "•";
    default:
      return "○";
  }
}

function masteryLabel(status: JourneyMasteryStatus, labels: JourneyMapLabels): string {
  switch (status) {
    case "mastered":
      return labels.statusMastered;
    case "weak":
      return labels.statusWeak;
    case "fragile":
      return labels.statusFragile;
    case "learning":
      return labels.statusLearning;
    default:
      return labels.statusUnseen;
  }
}

function inferChapterStatus(chapter: JourneyChapter): "completed" | "active" | "upcoming" {
  if (chapter.status) return chapter.status;
  if (chapter.stops.length > 0 && chapter.stops.every((s) => s.masteryStatus === "mastered")) {
    return "completed";
  }
  if (chapter.stops.some((s) => s.active || s.masteryStatus !== "unseen")) {
    return "active";
  }
  return "upcoming";
}

export function JourneyMap({
  chapters,
  selectedStopId,
  onSelectStop,
  onSelectGate,
  tutorAvatarUrl,
  tutorName = "师",
  themeVariant = "teen",
  showLegend = true,
  labels,
  className,
}: JourneyMapProps) {
  const merged = { ...DEFAULT_LABELS, ...labels };

  return (
    <section
      data-journey-theme={themeVariant}
      className={clsx("vis-map", className)}
    >
      {showLegend ? (
        <div
          role="list"
          className="flex flex-wrap items-center gap-x-4 gap-y-2 rounded-lg border border-line-subtle bg-surface-card px-4 py-2.5 shadow-1"
        >
          <span role="listitem" className="inline-flex items-center gap-1.5 text-caption font-medium text-fg-secondary">
            <span
              aria-hidden="true"
              className="inline-grid h-5 w-5 place-items-center rounded-full bg-danger text-on-accent font-bold"
            >
              !
            </span>
            {merged.legendWeak}
          </span>
          <span role="listitem" className="inline-flex items-center gap-1.5 text-caption font-medium text-fg-secondary">
            <span
              aria-hidden="true"
              className="inline-grid h-5 w-5 place-items-center rounded-full bg-mastery-fragile text-on-accent font-bold"
            >
              ~
            </span>
            {merged.legendFragile}
          </span>
          <span role="listitem" className="inline-flex items-center gap-1.5 text-caption font-medium text-fg-secondary">
            <span
              aria-hidden="true"
              className="inline-grid h-5 w-5 place-items-center rounded-full bg-mastery-mastered text-on-accent font-bold"
            >
              ✓
            </span>
            {merged.legendMastered}
          </span>
          <span role="listitem" className="inline-flex items-center gap-1.5 text-caption font-medium text-fg-secondary">
            <span
              aria-hidden="true"
              className="inline-grid h-5 w-5 place-items-center rounded-full border-2 border-dashed border-mastery-unseen text-mastery-unseen"
            >
              ○
            </span>
            {merged.legendUnseen}
          </span>
          <span role="listitem" className="inline-flex items-center gap-1.5 text-caption font-medium text-fg-secondary">
            <span
              aria-hidden="true"
              className="inline-grid h-5 w-5 place-items-center rounded-sm bg-warn-soft text-warn-text"
            >
              <Award className="h-3.5 w-3.5" />
            </span>
            {merged.legendGate}
          </span>
        </div>
      ) : null}

      {chapters.map((chapter, chapterIndex) => {
        const chapterStatus = inferChapterStatus(chapter);
        return (
          <article
            key={chapter.id}
            data-chapter-id={chapter.id}
            data-status={chapterStatus}
            className="vis-map-island"
          >
            <header className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-2.5 min-w-0">
                <span
                  className={clsx(
                    "inline-flex shrink-0 items-center rounded-full px-2.5 py-0.5 text-caption font-semibold",
                    chapterStatus === "completed"
                      ? "bg-ok text-on-accent"
                      : chapterStatus === "active"
                        ? "bg-accent text-on-accent"
                        : "bg-surface-sunken text-fg-tertiary",
                  )}
                >
                  {String(chapterIndex + 1).padStart(2, "0")}
                </span>
                <h3 className="text-body font-semibold text-fg-primary truncate">{chapter.title}</h3>
              </div>
              {chapter.subtitle ? (
                <span className="text-caption font-medium text-fg-secondary">{chapter.subtitle}</span>
              ) : null}
            </header>

            <div className="vis-map-trail">
              {chapter.stops.map((stop) => {
                const isSelected = selectedStopId === stop.id;
                const statusText = masteryLabel(stop.masteryStatus, merged);
                const pctText =
                  typeof stop.masteryScore === "number"
                    ? `${Math.round(Math.max(0, Math.min(100, stop.masteryScore)))}%`
                    : null;

                return (
                  <button
                    key={stop.id}
                    type="button"
                    data-stop-id={stop.id}
                    data-mastery={stop.masteryStatus}
                    aria-pressed={isSelected}
                    aria-current={stop.active ? "step" : undefined}
                    onClick={() => onSelectStop?.(stop, chapter)}
                    className="vis-map-node"
                  >
                    <span className="vis-map-orb" data-mastery={stop.masteryStatus}>
                      {stop.masteryStatus === "mastered" ? (
                        <Check className="h-4 w-4" aria-hidden="true" />
                      ) : (
                        <span aria-hidden="true">{masterySymbol(stop.masteryStatus)}</span>
                      )}
                      {stop.active && tutorAvatarUrl ? (
                        <span
                          className="absolute -top-2.5 -right-2.5 h-7 w-7 overflow-hidden rounded-full border-2 border-surface-card shadow-1"
                          aria-hidden="true"
                        >
                          <img
                            src={tutorAvatarUrl}
                            alt={tutorName}
                            className="h-full w-full object-cover object-[50%_20%]"
                          />
                        </span>
                      ) : null}
                    </span>
                    <span className="min-w-0 flex flex-col gap-0.5">
                      <span className="text-ui font-semibold text-fg-primary leading-snug">
                        {stop.title}
                      </span>
                      <span className="text-caption text-fg-secondary">
                        {pctText ? `${pctText} · ${statusText}` : statusText}
                      </span>
                    </span>
                  </button>
                );
              })}

              {chapter.gate ? (
                <button
                  type="button"
                  data-gate-id={chapter.gate.id}
                  data-gate-status={chapter.gate.status}
                  onClick={() => chapter.gate && onSelectGate?.(chapter.gate, chapter)}
                  className="vis-map-gate"
                >
                  <span
                    aria-hidden="true"
                    className={clsx(
                      "inline-grid h-8 w-8 shrink-0 place-items-center rounded-md",
                      chapter.gate.status === "passed"
                        ? "bg-warn text-on-accent"
                        : chapter.gate.status === "ready"
                          ? "bg-accent text-on-accent"
                          : "bg-surface-sunken text-fg-tertiary",
                    )}
                  >
                    {chapter.gate.status === "ready" ? (
                      <Sparkles className="h-4 w-4" />
                    ) : (
                      <Award className="h-4 w-4" />
                    )}
                  </span>
                  <span className="min-w-0 flex flex-col gap-0.5">
                    <span className="text-ui font-semibold text-fg-primary">{chapter.gate.title}</span>
                    <span className="text-caption text-fg-secondary">
                      {chapter.gate.scoreLabel ??
                        chapter.gate.requirementText ??
                        (chapter.gate.status === "passed"
                          ? merged.gatePassed
                          : chapter.gate.status === "ready"
                            ? merged.gateReady
                            : merged.gateLocked)}
                    </span>
                  </span>
                </button>
              ) : null}
            </div>
          </article>
        );
      })}
    </section>
  );
}
