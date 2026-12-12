import { useMemo, useRef, useState, type TouchEvent } from "react";
import clsx from "clsx";
import { SlideBlock, type Block } from "@companion-space/board";
import t from "../../locales/zh-CN.json";
import {
  Button,
  ChevronLeft,
  ChevronRight,
  Dialog,
  Layers,
  Lightbulb,
  Maximize2,
  MessageSquareText,
  Orbit,
  Sparkles,
  Zap,
} from "../../ui";
import type { SlideDeckDetail, SlidePageView } from "../decks/api";
import type { BoardPointTarget } from "./lesson-state";

const copy = t.classroom;

export type ClassroomDeckSurfaceMode = "deck" | "split" | "board";

export interface SlideDeckStageProps {
  deck: SlideDeckDetail;
  teacherSlideNo: number;
  browsedSlideNo: number | null;
  surfaceMode: ClassroomDeckSurfaceMode;
  activePoint?: BoardPointTarget;
  ready: boolean;
  initialView?: "card" | "image";
  flagshipPresentation?: boolean;
  onChangeBrowsedSlide: (slideNo: number | null) => void;
  onChangeSurfaceMode: (mode: ClassroomDeckSurfaceMode) => void;
  onExplainSlide: (slideNo: number) => void;
  onAskOnSlide: (slide: SlidePageView) => void;
  onLocateBullet: (target: string) => void;
  onOpenDeckDrawer?: () => void;
  onLaunchSlideMinigame?: (slideNo: number) => void;
  onLaunchSlidePlayableWorld?: (slide: SlidePageView) => void;
}

export function SlideDeckStage({
  deck,
  teacherSlideNo,
  browsedSlideNo,
  surfaceMode,
  activePoint,
  ready,
  initialView,
  flagshipPresentation = false,
  onChangeBrowsedSlide,
  onChangeSurfaceMode,
  onExplainSlide,
  onAskOnSlide,
  onLocateBullet,
  onOpenDeckDrawer,
  onLaunchSlideMinigame,
  onLaunchSlidePlayableWorld,
}: SlideDeckStageProps) {
  const [guideOpen, setGuideOpen] = useState(false);
  const [zoomImage, setZoomImage] = useState<{ src: string; title: string } | null>(null);
  const [magnified, setMagnified] = useState(false);
  const touchStart = useRef<{ x: number; y: number } | null>(null);

  const slides = deck.slides;
  const totalSlides = slides.length;
  const clampedTeacherNo = useMemo(() => {
    if (totalSlides === 0) return 1;
    const matched = slides.find((s) => s.slide_no === teacherSlideNo);
    return matched ? matched.slide_no : slides[0]!.slide_no;
  }, [slides, teacherSlideNo, totalSlides]);

  const effectiveSlideNo = browsedSlideNo ?? clampedTeacherNo;
  const currentIndex = Math.max(
    0,
    slides.findIndex((s) => s.slide_no === effectiveSlideNo),
  );
  const activeSlide = slides[currentIndex] ?? slides[0];
  const isFollowingTeacher = browsedSlideNo === null || browsedSlideNo === clampedTeacherNo;

  const syntheticBlock: Block | null = useMemo(() => {
    if (!activeSlide) return null;
    const isTeacherSlide = activeSlide.slide_no === clampedTeacherNo;
    const pointedLine =
      isTeacherSlide && activePoint?.blockId === "slide_main" ? activePoint.line : undefined;
    const source = activeSlide.slide_block_spec;
    const spotlight = pointedLine
      ? source.bullets[pointedLine - 1]?.bbox
        ?? (source.active_bullet === pointedLine ? source.spotlight_bbox : undefined)
      : undefined;
    const spec = {
      ...source,
      ...(activeSlide.image_url && !activeSlide.slide_block_spec.image_url
        ? { image_url: activeSlide.image_url, has_image: true }
        : {}),
      ...(pointedLine ? { active_bullet: pointedLine, spotlight_bbox: spotlight } : {}),
    };
    return {
      id: "slide_main",
      type: "slide",
      title: activeSlide.title,
      content: JSON.stringify(spec),
      point: isTeacherSlide ? activePoint?.seq : undefined,
      pointLine: pointedLine,
    };
  }, [activePoint, activeSlide, clampedTeacherNo]);

  if (!activeSlide || !syntheticBlock) return null;

  const selectByIndex = (nextIdx: number) => {
    if (totalSlides === 0) return;
    const bounded = Math.max(0, Math.min(totalSlides - 1, nextIdx));
    const chosenNo = slides[bounded]!.slide_no;
    onChangeBrowsedSlide(chosenNo === clampedTeacherNo ? null : chosenNo);
  };

  const onTouchStart = (event: TouchEvent<HTMLDivElement>) => {
    const touch = event.touches.length === 1 ? event.touches[0] : undefined;
    touchStart.current = touch ? { x: touch.clientX, y: touch.clientY } : null;
  };

  const onTouchEnd = (event: TouchEvent<HTMLDivElement>) => {
    const start = touchStart.current;
    const end = event.changedTouches[0];
    touchStart.current = null;
    if (!start || !end) return;
    const deltaX = end.clientX - start.x;
    const deltaY = end.clientY - start.y;
    if (Math.abs(deltaX) >= 48 && Math.abs(deltaX) > Math.abs(deltaY) * 1.4) {
      if (deltaX < 0 && currentIndex < totalSlides - 1) selectByIndex(currentIndex + 1);
      if (deltaX > 0 && currentIndex > 0) selectByIndex(currentIndex - 1);
    }
  };

  const narrationPoints = activeSlide.ai_script?.narration_points ?? [];

  return (
    <section
      data-testid="classroom-slide-deck-stage"
      data-active-slide={activeSlide.slide_no}
      data-slide-surface={surfaceMode}
      data-following-teacher={isFollowingTeacher ? "true" : "false"}
      className="cs-deck-stage"
    >
      {/* Top control bar: mode switch, sync status, prev/next */}
      <div className="cs-deck-toolbar flex flex-wrap items-center justify-between gap-1.5">
        <div className="cs-deck-modes flex min-w-0 flex-wrap items-center gap-1.5">
          <div
            role="group"
            className="inline-flex items-center rounded-md border border-line-subtle bg-surface-sunken p-0.5"
          >
            {(["deck", "split", "board"] as const).map((modeKey) => {
              const label =
                modeKey === "deck"
                  ? copy.slideViewDeck
                  : modeKey === "split"
                    ? copy.slideViewSplit
                    : copy.slideViewBoard;
              const active = surfaceMode === modeKey;
              return (
                <button
                  key={modeKey}
                  type="button"
                  data-testid={`slide-surface-${modeKey}`}
                  aria-pressed={active}
                  onClick={() => onChangeSurfaceMode(modeKey)}
                  className={clsx(
                    "min-h-9 rounded-sm px-2.5 text-caption font-medium transition-colors duration-fast ease-out sm:min-h-7",
                    active
                      ? "bg-surface-card text-accent-strong shadow-1"
                      : "text-fg-secondary hover:text-fg-primary",
                  )}
                >
                  {label}
                </button>
              );
            })}
          </div>

          <span
            className={clsx(
              "cs-deck-sync inline-flex items-center gap-1.5 px-1 text-caption font-medium tabular-nums",
              isFollowingTeacher ? "text-accent-strong" : "text-warn-text",
            )}
          >
            <span
              aria-hidden="true"
              className={clsx(
                "h-1.5 w-1.5 shrink-0 rounded-full",
                isFollowingTeacher ? "bg-accent" : "bg-warn",
              )}
            />
            <span>
              {isFollowingTeacher
                ? copy.slideFollowTeacher.replace("{no}", String(clampedTeacherNo))
                : copy.slideFreeBrowse.replace("{no}", String(activeSlide.slide_no))}
            </span>
          </span>

          {onOpenDeckDrawer ? (
            <button
              type="button"
              data-testid="slide-switch-deck-btn"
              onClick={onOpenDeckDrawer}
              className="inline-flex min-h-9 items-center gap-1 rounded-md border border-line-subtle bg-surface-page px-2.5 text-caption font-medium text-fg-secondary hover:text-fg-primary sm:min-h-7"
            >
              <Layers size={13} aria-hidden="true" />
              <span className="max-w-[14ch] truncate">{deck.title}</span>
            </button>
          ) : null}
        </div>

        <div className="cs-deck-page-picker flex shrink-0 items-center gap-1">
          <button
            type="button"
            disabled={currentIndex <= 0}
            aria-label={copy.slidePrev}
            data-testid="slide-prev-btn"
            onClick={() => selectByIndex(currentIndex - 1)}
            className="inline-flex min-h-11 min-w-11 items-center justify-center rounded-md border border-line-subtle bg-surface-page text-fg-secondary hover:bg-surface-sunken hover:text-fg-primary disabled:opacity-35 sm:min-h-8 sm:min-w-8"
          >
            <ChevronLeft size={16} aria-hidden="true" />
          </button>
          <span className="px-1.5 text-caption font-semibold tabular-nums text-fg-primary">
            {activeSlide.slide_no} / {totalSlides}
          </span>
          <button
            type="button"
            disabled={currentIndex >= totalSlides - 1}
            aria-label={copy.slideNext}
            data-testid="slide-next-btn"
            onClick={() => selectByIndex(currentIndex + 1)}
            className="inline-flex min-h-11 min-w-11 items-center justify-center rounded-md border border-line-subtle bg-surface-page text-fg-secondary hover:bg-surface-sunken hover:text-fg-primary disabled:opacity-35 sm:min-h-8 sm:min-w-8"
          >
            <ChevronRight size={16} aria-hidden="true" />
          </button>
        </div>
      </div>

      {surfaceMode !== "board" ? (
        <>
          {/* Main interactive slide canvas */}
          <div
            onTouchStart={onTouchStart}
            onTouchEnd={onTouchEnd}
            onTouchCancel={() => { touchStart.current = null; }}
            className="cs-deck-screen min-w-0"
          >
            <SlideBlock
              hidePosition
              hideDeckName={flagshipPresentation}
              zoomIcon={<Maximize2 size={16} aria-hidden="true" />}
              initialMode={initialView}
              onZoomImage={(src) => setZoomImage({ src, title: activeSlide.title })}
              block={syntheticBlock}
              locate={ready ? onLocateBullet : undefined}
              labels={{
                locate: copy.locate,
                renderError: copy.boardRenderError,
                viewSource: copy.boardViewSource,
                imageAlt: copy.boardImageAlt,
                slideBadge: copy.boardSlideBadge,
                slideTakeaway: copy.boardSlideTakeaway,
                slidePitfall: copy.boardSlidePitfall,
                slidePreviewImage: copy.boardSlidePreviewImage,
                slideCardView: copy.boardSlideCardView,
                zoomImage: copy.boardZoom,
              }}
            />
          </div>

          {/* Interactive actions on current slide: Explain this slide / Ask on slide / Back to teacher */}
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-1.5">
              <Button
                type="button"
                variant={isFollowingTeacher ? "secondary" : "primary"}
                size="sm"
                disabled={!ready}
                leftIcon={flagshipPresentation ? (
                  <svg width="15" height="15" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
                    <path d="M11 1c1.1 5.2 4.8 8.9 10 10-5.2 1.1-8.9 4.8-10 10-1.1-5.2-4.8-8.9-10-10C6.2 9.9 9.9 6.2 11 1Z" />
                    <path d="M19 0c.4 2.2 1.8 3.6 4 4-2.2.4-3.6 1.8-4 4-.4-2.2-1.8-3.6-4-4 2.2-.4 3.6-1.8 4-4Z" />
                  </svg>
                ) : <Sparkles size={14} aria-hidden="true" />}
                data-testid="explain-this-slide-btn"
                onClick={() => {
                  onExplainSlide(activeSlide.slide_no);
                  onChangeBrowsedSlide(null);
                }}
                className="min-h-11 sm:min-h-8"
              >
                {copy.slideExplainThis}
              </Button>
              <Button
                type="button"
                variant="secondary"
                size="sm"
                disabled={!ready}
                leftIcon={<MessageSquareText size={14} aria-hidden="true" />}
                data-testid="ask-on-slide-btn"
                onClick={() => onAskOnSlide(activeSlide)}
                className="min-h-11 sm:min-h-8"
              >
                {copy.slideAskThis}
              </Button>
              {onLaunchSlidePlayableWorld ? (
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  disabled={!ready}
                  leftIcon={<Orbit size={14} aria-hidden="true" />}
                  data-testid="slide-playable-world-btn"
                  onClick={() => onLaunchSlidePlayableWorld(activeSlide)}
                  className="min-h-11 border-accent/40 bg-accent-soft text-accent-strong hover:border-accent sm:min-h-8"
                >
                  {copy.slidePlayableWorldThis}
                </Button>
              ) : null}
              {onLaunchSlideMinigame ? (
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  disabled={!ready}
                  leftIcon={<Zap size={14} aria-hidden="true" />}
                  data-testid="slide-minigame-btn"
                  onClick={() => onLaunchSlideMinigame(activeSlide.slide_no)}
                  className="min-h-11 sm:min-h-8"
                >
                  {copy.slideMinigameThis}
                </Button>
              ) : null}
              {!isFollowingTeacher ? (
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  data-testid="sync-back-teacher-slide-btn"
                  onClick={() => onChangeBrowsedSlide(null)}
                  className="min-h-11 sm:min-h-8"
                >
                  {copy.slideBackToTeacher.replace("{no}", String(clampedTeacherNo))}
                </Button>
              ) : null}
            </div>

            {narrationPoints.length > 0 ? (
              <button
                type="button"
                data-testid="toggle-slide-guide-btn"
                onClick={() => setGuideOpen((prev) => !prev)}
                aria-expanded={guideOpen}
                aria-controls={guideOpen ? "slide-deck-guide" : undefined}
                className="inline-flex min-h-11 items-center gap-1 rounded-md px-2.5 text-caption font-medium text-accent-strong hover:bg-accent-soft sm:min-h-8"
              >
                <Lightbulb size={14} aria-hidden="true" />
                <span>{copy.slideGuideToggle}</span>
              </button>
            ) : null}
          </div>

          {guideOpen && narrationPoints.length > 0 ? (
            <div
              data-testid="slide-ai-guide"
              id="slide-deck-guide"
              className="grid gap-1 rounded-md border border-line-subtle bg-surface-sunken/70 px-3 py-2 text-caption text-fg-secondary"
            >
              {narrationPoints.map((pt, idx) => (
                <p key={idx} className="m-0 leading-relaxed">
                  {idx + 1}. {pt}
                </p>
              ))}
            </div>
          ) : null}

          {/* Horizontal scrollable slide thumbnail filmstrip */}
          {totalSlides > 1 ? (
            <nav
              aria-label={copy.slideThumbs}
              data-testid="slide-thumbnail-strip"
              className="cs-deck-thumbnails"
            >
              {slides.map((slide, idx) => {
                const isSelected = slide.slide_no === activeSlide.slide_no;
                const isTeacherHere = slide.slide_no === clampedTeacherNo;
                const thumbSrc =
                  slide.image_url ||
                  slide.slide_block_spec.image_url ||
                  (slide.slide_block_spec.has_image &&
                  slide.slide_block_spec.material_id &&
                  slide.slide_block_spec.page_no
                    ? `/api/v2/materials/${encodeURIComponent(slide.slide_block_spec.material_id)}/pages/${slide.slide_block_spec.page_no}/image`
                    : null);
                return (
                  <button
                    key={slide.slide_no}
                    type="button"
                    data-testid={`slide-thumb-${slide.slide_no}`}
                    aria-current={isSelected ? "step" : undefined}
                    onClick={() => selectByIndex(idx)}
                    className={clsx(
                      "group relative flex min-h-11 w-[114px] shrink-0 flex-col items-start justify-between overflow-hidden rounded-md border text-left transition-[border-color,background-color,transform] duration-fast ease-out",
                      isSelected
                        ? "border-accent bg-accent-soft/65 text-accent-strong shadow-1"
                        : "border-line-subtle bg-surface-page text-fg-secondary hover:border-line-control hover:text-fg-primary",
                    )}
                  >
                    {thumbSrc ? (
                      <div className="relative aspect-[16/9] w-full overflow-hidden border-b border-line-subtle bg-surface-sunken">
                        <img
                          src={thumbSrc}
                          alt=""
                          loading="lazy"
                          decoding="async"
                          className="h-full w-full object-cover"
                        />
                        <span className="absolute top-1 left-1 rounded-xs bg-surface-card px-1.5 py-0.5 text-[10px] font-semibold tabular-nums text-fg-primary">
                          {slide.slide_no}
                        </span>
                      </div>
                    ) : null}
                    <div data-slide-thumb-caption className="flex w-full items-center justify-between gap-1.5 px-2 py-1.5">
                      {!thumbSrc ? (
                        <span className="shrink-0 text-caption font-semibold tabular-nums">
                          {slide.slide_no}
                        </span>
                      ) : null}
                      <span className="min-w-0 flex-1 truncate text-caption font-medium">
                        {slide.title}
                      </span>
                      {isTeacherHere ? (
                        <span
                          className="h-2 w-2 shrink-0 rounded-full bg-accent"
                          title={copy.slideFollowTeacher.replace("{no}", String(clampedTeacherNo))}
                          aria-hidden="true"
                        />
                      ) : null}
                    </div>
                    {isTeacherHere ? (
                      <span
                        aria-hidden="true"
                        className="absolute inset-x-0 bottom-0 h-0.5 bg-accent"
                      />
                    ) : null}
                  </button>
                );
              })}
            </nav>
          ) : null}
        </>
      ) : null}
      {zoomImage ? (
        <Dialog
          open
          onOpenChange={(open) => {
            if (!open) {
              setZoomImage(null);
              setMagnified(false);
            }
          }}
          title={zoomImage.title}
          closeLabel={copy.close}
          size="lg"
        >
          <div className="cs-deck-lightbox" data-testid="slide-deck-lightbox">
            <div
              className="cs-deck-lightbox-photo"
              data-magnified={magnified}
              tabIndex={magnified ? 0 : undefined}
              role={magnified ? "region" : undefined}
              aria-label={magnified ? zoomImage.title : undefined}
            >
              <img src={zoomImage.src} alt={copy.boardImageAlt} />
            </div>
            <button
              type="button"
              className="cs-deck-lightbox-scale"
              aria-label={copy.boardZoom}
              aria-pressed={magnified}
              onClick={() => setMagnified((prev) => !prev)}
            >
              2×
            </button>
          </div>
        </Dialog>
      ) : null}
    </section>
  );
}
