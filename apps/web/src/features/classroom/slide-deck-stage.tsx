import { useMemo, useRef, useState, type TouchEvent } from "react";
import clsx from "clsx";
import { SlideBlock, type Block } from "@companion-space/board";
import t from "../../locales/zh-CN.json";
import {
  Badge,
  Button,
  ChevronLeft,
  ChevronRight,
  Layers,
  Lightbulb,
  MessageSquareText,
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
  onChangeBrowsedSlide: (slideNo: number | null) => void;
  onChangeSurfaceMode: (mode: ClassroomDeckSurfaceMode) => void;
  onExplainSlide: (slideNo: number) => void;
  onAskOnSlide: (slide: SlidePageView) => void;
  onLocateBullet: (target: string) => void;
  onOpenDeckDrawer?: () => void;
  onLaunchSlideMinigame?: (slideNo: number) => void;
}

export function SlideDeckStage({
  deck,
  teacherSlideNo,
  browsedSlideNo,
  surfaceMode,
  activePoint,
  ready,
  onChangeBrowsedSlide,
  onChangeSurfaceMode,
  onExplainSlide,
  onAskOnSlide,
  onLocateBullet,
  onOpenDeckDrawer,
  onLaunchSlideMinigame,
}: SlideDeckStageProps) {
  const [guideOpen, setGuideOpen] = useState(false);
  const touchStartX = useRef<number | null>(null);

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
    const spec = {
      ...activeSlide.slide_block_spec,
      ...(pointedLine ? { active_bullet: pointedLine } : {}),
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
    touchStartX.current = event.touches[0]?.clientX ?? null;
  };

  const onTouchEnd = (event: TouchEvent<HTMLDivElement>) => {
    if (touchStartX.current === null) return;
    const endX = event.changedTouches[0]?.clientX ?? touchStartX.current;
    const deltaX = endX - touchStartX.current;
    touchStartX.current = null;
    if (Math.abs(deltaX) >= 48) {
      if (deltaX < 0 && currentIndex < totalSlides - 1) selectByIndex(currentIndex + 1);
      if (deltaX > 0 && currentIndex > 0) selectByIndex(currentIndex - 1);
    }
  };

  const narrationPoints = activeSlide.ai_script?.narration_points ?? [];

  return (
    <section
      data-testid="classroom-slide-deck-stage"
      data-active-slide={activeSlide.slide_no}
      data-following-teacher={isFollowingTeacher ? "true" : "false"}
      onTouchStart={onTouchStart}
      onTouchEnd={onTouchEnd}
      className="grid min-w-0 gap-2 rounded-lg border border-line-default bg-surface-card p-2.5 shadow-1 sm:p-3"
    >
      {/* Top control bar: mode switch, sync status, prev/next */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex min-w-0 flex-wrap items-center gap-1.5">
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

          <Badge tone={isFollowingTeacher ? "accent" : "warn"}>
            {isFollowingTeacher
              ? copy.slideFollowTeacher.replace("{no}", String(clampedTeacherNo))
              : copy.slideFreeBrowse.replace("{no}", String(activeSlide.slide_no))}
          </Badge>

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

        <div className="flex shrink-0 items-center gap-1">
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
          <SlideBlock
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
            }}
          />

          {/* Interactive actions on current slide: Explain this slide / Ask on slide / Back to teacher */}
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-1.5">
              <Button
                type="button"
                variant={isFollowingTeacher ? "secondary" : "primary"}
                size="sm"
                disabled={!ready}
                leftIcon={<Sparkles size={14} aria-hidden="true" />}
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
              className="grid gap-1 rounded-md border border-line-subtle bg-surface-sunken/70 px-3 py-2 text-caption text-fg-secondary"
            >
              {narrationPoints.map((pt, idx) => (
                <p key={idx} className="m-0 leading-relaxed">
                  {idx + 1}. {pt}
                </p>
              ))}
            </div>
          ) : null}

          {/* Horizontal scrollable slide thumbnail strip */}
          {totalSlides > 1 ? (
            <nav
              aria-label={copy.slideThumbs}
              data-testid="slide-thumbnail-strip"
              className="flex gap-1.5 overflow-x-auto pb-1 [-webkit-overflow-scrolling:touch]"
            >
              {slides.map((slide, idx) => {
                const isSelected = slide.slide_no === activeSlide.slide_no;
                const isTeacherHere = slide.slide_no === clampedTeacherNo;
                return (
                  <button
                    key={slide.slide_no}
                    type="button"
                    data-testid={`slide-thumb-${slide.slide_no}`}
                    aria-current={isSelected ? "step" : undefined}
                    onClick={() => selectByIndex(idx)}
                    className={clsx(
                      "flex min-h-11 w-[124px] shrink-0 flex-col items-start justify-between rounded-md border px-2.5 py-1.5 text-left transition-colors duration-fast ease-out sm:min-h-10",
                      isSelected
                        ? "border-accent bg-accent-soft text-accent-strong"
                        : "border-line-subtle bg-surface-page text-fg-secondary hover:border-line-control hover:text-fg-primary",
                    )}
                  >
                    <div className="flex w-full items-center justify-between gap-1 text-micro font-semibold tabular-nums">
                      <span>#{slide.slide_no}</span>
                      {isTeacherHere ? (
                        <span className="inline-block h-2 w-2 rounded-full bg-accent" aria-hidden="true" />
                      ) : null}
                    </div>
                    <span className="w-full truncate text-caption font-medium">{slide.title}</span>
                  </button>
                );
              })}
            </nav>
          ) : null}
        </>
      ) : null}
    </section>
  );
}
