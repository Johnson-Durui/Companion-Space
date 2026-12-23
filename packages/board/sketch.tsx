import { useId, useMemo } from "react";
import styles from "./board.module.css";
import { drawSketch, parseSketch, SKETCH_LETTER, sketchNotes } from "./sketch-draw";

const STEP_MS = 900;
const STROKE_MS = 170;

type Timing = { step: number; order: number };

export function SketchBlock({
  id, source, pointedStep, animate = false, compact = false, errorLabel, viewSourceLabel, locateLabel, onLocate,
}: {
  id: string;
  source: string;
  pointedStep?: number;
  animate?: boolean;
  compact?: boolean;
  errorLabel: string;
  viewSourceLabel: string;
  locateLabel: string;
  onLocate?: (target: string) => void;
}) {
  const name = useId();
  const spec = useMemo(() => parseSketch(source), [source]);
  const drawing = useMemo(() => (spec ? drawSketch(spec) : null), [spec]);
  if (!spec || !drawing) {
    return (
      <div className={styles.fallback} role="note">
        <p className={styles.fallbackTitle}>{errorLabel}</p>
        <details className={styles.fallbackDetails}>
          <summary>{viewSourceLabel}</summary>
          <pre><code>{source}</code></pre>
        </details>
      </div>
    );
  }
  const notes = sketchNotes(spec);
  const firstOf = new Map<number, number>();
  for (const { step, order } of [...drawing.fills, ...drawing.paths, ...drawing.dots, ...drawing.labels]) {
    firstOf.set(step, Math.min(order, firstOf.get(step) ?? order));
  }
  const when = ({ step, order }: Timing, late = 0) => (animate
    ? { animationDelay: `${(step - 1) * STEP_MS + (order - (firstOf.get(step) ?? 0)) * STROKE_MS + late}ms` }
    : undefined);
  const lit = (step: number) => (pointedStep ? (pointedStep === step ? "yes" : "no") : undefined);

  return (
    <div className={styles.sketch} data-animate={animate || undefined} data-compact={compact || undefined}>
      <svg
        viewBox={drawing.view.join(" ")}
        role="img"
        aria-labelledby={name}
        className={styles.sketchCanvas}
        data-testid={`sketch-${id}`}
      >
        <title id={name}>{spec.alt || notes.join("; ")}</title>
        {drawing.fills.map((fill) => (
          <path key={`f${fill.order}`} d={fill.d} className={styles.sketchFill} data-color={fill.color} data-lit={lit(fill.step)} style={when(fill)} />
        ))}
        {drawing.paths.map((path, index) => (
          <path
            key={`p${index}`} d={path.d} className={styles.sketchPath} data-color={path.color} data-lit={lit(path.step)}
            data-dashed={path.dashed || undefined} pathLength={path.dashed ? undefined : 1} style={when(path)}
          />
        ))}
        {drawing.dots.map((dot) => (
          <circle
            key={`d${dot.order}`} cx={dot.at[0]} cy={dot.at[1]} r={1.05} className={styles.sketchDot}
            data-color={dot.color} data-lit={lit(dot.step)} style={when(dot)}
          />
        ))}
        {drawing.labels.map((label) => (
          <text
            key={`t${label.order}`} x={label.at[0]} y={label.at[1]} textAnchor={label.anchor} fontSize={SKETCH_LETTER}
            className={styles.sketchLabel} data-color={label.color} data-lit={lit(label.step)} style={when(label, 220)}
          >
            {label.text}
          </text>
        ))}
      </svg>
      <ol className={styles.sketchNotes}>
        {notes.map((note, index) => {
          const number = index + 1;
          const pointed = pointedStep === number;
          return (
            <li
              key={number}
              data-board-line={`${id}.${number}`}
              data-pointed={pointed ? "true" : undefined}
              style={animate ? { animationDelay: `${index * STEP_MS}ms` } : undefined}
            >
              <span>{note}</span>
              {onLocate ? (
                <button
                  type="button" className={styles.locateBtn} data-testid={`locate-${id}-${number}`}
                  onClick={() => onLocate(`${id}.${number}`)}
                >
                  {locateLabel}
                </button>
              ) : null}
            </li>
          );
        })}
      </ol>
    </div>
  );
}
