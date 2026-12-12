import { useState, type ReactNode } from "react";
import { LessonText } from "./math";
import type { Block, BoardMark } from "./types";
import { parseSlideSpec } from "./validation";
import styles from "./board.module.css";

export interface SlideBlockLabels {
  locate: string;
  renderError: string;
  viewSource: string;
  imageAlt: string;
  slideBadge: string;
  slideTakeaway: string;
  slidePitfall: string;
  slidePreviewImage: string;
  slideCardView: string;
  zoomImage?: string;
}

function findLatestLineMark(marks: readonly BoardMark[] | undefined, line: number): BoardMark | undefined {
  if (!marks?.length) return undefined;
  let match: BoardMark | undefined;
  for (const mark of marks) {
    if (mark.line === line) match = mark;
  }
  return match;
}

export function SlideBlock({
  block,
  locate,
  labels,
  compact = false,
  hidePosition = false,
  hideDeckName = false,
  zoomIcon,
  initialMode = "card",
  onZoomImage,
}: {
  block: Block;
  locate?: (target: string) => void;
  labels: SlideBlockLabels;
  compact?: boolean;
  hidePosition?: boolean;
  hideDeckName?: boolean;
  zoomIcon?: ReactNode;
  initialMode?: "card" | "image";
  onZoomImage?: (src: string) => void;
}) {
  const spec = parseSlideSpec(block.content);
  const [mode, setMode] = useState<"card" | "image">(initialMode);

  if (!spec) {
    return (
      <div className={styles.fallback} role="note">
        <p className={styles.fallbackTitle}>{labels.renderError}</p>
        <details className={styles.fallbackDetails}>
          <summary>{labels.viewSource}</summary>
          <pre><code>{block.content}</code></pre>
        </details>
      </div>
    );
  }

  const imageSrc =
    spec.image_url
      ? spec.image_url
      : spec.has_image && spec.material_id && spec.page_no
        ? `/api/v2/materials/${encodeURIComponent(spec.material_id)}/pages/${spec.page_no}/image`
        : null;

  const activeBullet = block.pointLine ?? spec.active_bullet;
  const progressPct = Math.min(100, Math.max(4, Math.round((spec.slide_no / Math.max(1, spec.total_slides)) * 100)));
  const showSideVisual =
    mode === "card" &&
    Boolean(imageSrc) &&
    (spec.layout_kind === "visual" || spec.layout_kind === "two_column") &&
    !compact;

  const zoomButton = imageSrc && onZoomImage && labels.zoomImage ? (
    <button
      type="button"
      className={styles.slideImageZoom}
      data-testid="slide-image-zoom-btn"
      aria-label={labels.zoomImage}
      title={labels.zoomImage}
      onClick={() => onZoomImage(imageSrc)}
    >
      {zoomIcon ?? <span aria-hidden="true">{labels.zoomImage}</span>}
    </button>
  ) : null;

  return (
    <div
      className={styles.slideCard}
      data-compact={compact || undefined}
      data-slide-view={mode === "image" && imageSrc ? "image" : "card"}
      data-testid={`slide-block-${block.id}`}
      data-block-id={block.id}
      data-slide-no={spec.slide_no}
      data-layout-kind={spec.layout_kind}
    >
      <div className={styles.slideTopBar} data-slide-toolbar>
        {!hideDeckName ? (
          <div className={styles.slideMetaGroup}>
            <span className={styles.slideBadge}>{labels.slideBadge}</span>
            {spec.deck_title ? <span className={styles.slideDeckName}>{spec.deck_title}</span> : null}
          </div>
        ) : null}
        <div className={styles.slideControls}>
          {imageSrc ? (
            <div className={styles.slideViewSwitch} role="group">
              <button
                type="button"
                className={styles.slideSwitchBtn}
                data-active={mode === "card" ? "true" : undefined}
                aria-pressed={mode === "card"}
                onClick={() => setMode("card")}
              >
                {labels.slideCardView}
              </button>
              <button
                type="button"
                className={styles.slideSwitchBtn}
                data-active={mode === "image" ? "true" : undefined}
                aria-pressed={mode === "image"}
                onClick={() => setMode("image")}
              >
                {labels.slidePreviewImage}
              </button>
            </div>
          ) : null}
          {zoomButton}
          {!hidePosition ? (
            <span className={styles.slideCounter}>{spec.slide_no} / {spec.total_slides}</span>
          ) : null}
        </div>
      </div>

      <div className={styles.slideProgressTrack} data-slide-progress aria-hidden="true">
        <span className={styles.slideProgressFill} style={{ width: `${progressPct}%` }} />
      </div>

      {mode === "image" && imageSrc ? (
        <figure className={styles.slideVisualFigure} data-slide-image>
          <img src={imageSrc} alt={labels.imageAlt} loading="lazy" />
          {spec.spotlight_bbox ? (
            <span
              className={styles.slideSpotlightBox}
              data-testid="slide-spotlight-bbox"
              aria-hidden="true"
              style={{
                left: `${spec.spotlight_bbox[0] * 100}%`,
                top: `${spec.spotlight_bbox[1] * 100}%`,
                width: `${(spec.spotlight_bbox[2] - spec.spotlight_bbox[0]) * 100}%`,
                height: `${(spec.spotlight_bbox[3] - spec.spotlight_bbox[1]) * 100}%`,
              }}
            />
          ) : null}
        </figure>
      ) : (
        <div className={showSideVisual ? styles.slideBodySplit : styles.slideBodyStack}>
          <div className={styles.slideMainCol}>
            <div className={styles.slideHeaderBlock}>
              <h4 className={styles.slideHeading}>{spec.title}</h4>
              {spec.subtitle ? <p className={styles.slideSubtitle}>{spec.subtitle}</p> : null}
            </div>

            {spec.bullets.length > 0 ? (
              <div className={styles.slideBulletList}>
                {spec.bullets.map((bullet, idx) => {
                  const lineNo = idx + 1;
                  const mark = findLatestLineMark(block.marks, lineNo);
                  const isSpotlit = activeBullet === lineNo;
                  return (
                    <div
                      key={lineNo}
                      className={styles.slideBulletRow}
                      data-board-line={`${block.id}.${lineNo}`}
                      data-pointed={isSpotlit ? "true" : undefined}
                      data-marked={mark ? "true" : undefined}
                      style={bullet.level > 0 ? { paddingInlineStart: `${0.6 + bullet.level * 1.1}rem` } : undefined}
                    >
                      {isSpotlit ? (
                        <span key={`${String(block.point ?? "s")}-${lineNo}`} className={styles.linePointer} aria-hidden="true" />
                      ) : (
                        <span className={styles.slideBulletDot} aria-hidden="true" />
                      )}
                      <div className={styles.lineBody}>
                        <LessonText source={bullet.text} />
                      </div>
                      {locate ? (
                        <button
                          type="button"
                          className={styles.locateBtn}
                          data-testid={`locate-${block.id}-${lineNo}`}
                          onClick={() => locate(`${block.id}.${lineNo}`)}
                          aria-label={labels.locate}
                          title={labels.locate}
                        >
                          <span aria-hidden="true">?</span>
                        </button>
                      ) : null}
                    </div>
                  );
                })}
              </div>
            ) : null}

            {spec.tables.map((tbl, tIdx) => (
              <div key={tIdx} className={styles.slideTableWrap}>
                <LessonText source={tbl} />
              </div>
            ))}

            {spec.takeaways.length > 0 || spec.misconceptions.length > 0 ? (
              <div className={styles.slideCallouts}>
                {spec.takeaways.map((tk, kIdx) => (
                  <div key={`tk-${kIdx}`} className={styles.slideTakeawayBox}>
                    <span className={styles.slideCalloutTag}>{labels.slideTakeaway}</span>
                    <div className={styles.lineBody}>
                      <LessonText source={tk} />
                    </div>
                  </div>
                ))}
                {spec.misconceptions.map((mc, mIdx) => (
                  <div key={`mc-${mIdx}`} className={styles.slidePitfallBox}>
                    <span className={styles.slidePitfallTag}>{labels.slidePitfall}</span>
                    <div className={styles.lineBody}>
                      <LessonText source={mc} />
                    </div>
                  </div>
                ))}
              </div>
            ) : null}
          </div>

          {showSideVisual && imageSrc ? (
            <figure className={styles.slideSideFigure}>
              <img src={imageSrc} alt={labels.imageAlt} loading="lazy" />
              {spec.spotlight_bbox ? (
                <span
                  className={styles.slideSpotlightBox}
                  aria-hidden="true"
                  style={{
                    left: `${spec.spotlight_bbox[0] * 100}%`,
                    top: `${spec.spotlight_bbox[1] * 100}%`,
                    width: `${(spec.spotlight_bbox[2] - spec.spotlight_bbox[0]) * 100}%`,
                    height: `${(spec.spotlight_bbox[3] - spec.spotlight_bbox[1]) * 100}%`,
                  }}
                />
              ) : null}
            </figure>
          ) : null}
        </div>
      )}
    </div>
  );
}
