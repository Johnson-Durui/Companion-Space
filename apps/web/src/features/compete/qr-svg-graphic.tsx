import { encodeSvgToDataUrl, isSafeQrSvg } from "../specialties/specialties-helpers";

export interface QrSvgGraphicProps {
  modules?: string[] | null;
  svg?: string | null;
  label: string;
  sizePx?: number;
  className?: string;
  "data-testid"?: string;
}

/**
 * Pure React SVG QR code renderer (zero dangerouslySetInnerHTML, zero external QR deps).
 * Renders crisp `<svg><rect .../></svg>` directly from ISO/IEC 18004 module strings,
 * with a safe data-URL `<img>` fallback if only raw SVG markup is provided.
 */
export function QrSvgGraphic({
  modules,
  svg,
  label,
  sizePx = 148,
  className,
  "data-testid": testId,
}: QrSvgGraphicProps) {
  if (modules && modules.length > 0) {
    const quiet = 2;
    const grid = modules.length;
    const viewSize = grid + quiet * 2;
    const rects: Array<{ x: number; y: number; key: string }> = [];
    for (let r = 0; r < grid; r += 1) {
      const row = modules[r];
      for (let c = 0; c < row.length; c += 1) {
        if (row[c] === "1") {
          rects.push({ x: c + quiet, y: r + quiet, key: `${r}-${c}` });
        }
      }
    }
    return (
      <span className={className} data-testid={testId}>
        <svg
          xmlns="http://www.w3.org/2000/svg"
          viewBox={`0 0 ${viewSize} ${viewSize}`}
          width={sizePx}
          height={sizePx}
          role="img"
          aria-label={label}
          shapeRendering="crispEdges"
        >
          <rect width={viewSize} height={viewSize} fill="var(--surface-card)" />
          {rects.map((cell) => (
            <rect
              key={cell.key}
              x={cell.x}
              y={cell.y}
              width={1}
              height={1}
              fill="var(--text-primary)"
            />
          ))}
        </svg>
      </span>
    );
  }

  if (isSafeQrSvg(svg)) {
    return (
      <span className={className} data-testid={testId}>
        <img
          src={encodeSvgToDataUrl(svg!)}
          alt={label}
          width={sizePx}
          height={sizePx}
        />
      </span>
    );
  }

  return null;
}
