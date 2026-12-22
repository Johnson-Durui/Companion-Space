import { useCallback, useEffect, useMemo, useRef, useState, type MouseEvent, type ReactNode } from "react";
import clsx from "clsx";
import "./classroom-atelier.css";
import {
  LessonText,
  type MinigameClientSubmitPayload,
  type MinigameCoachingNudge,
  type MinigameGradeOutcome,
  type MinigameRemixRequestPayload,
  type MinigameTelemetryPayload,
} from "@companion-space/board";
import t from "../../locales/zh-CN.json";
import {
  Badge,
  Button,
  CheckCircle2,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  Dialog,
  Sparkles,
  XCircle,
} from "../../ui";
import {
  buildBoardDeckSlides,
  maxBoardContentSeq,
  resolveActiveSlideIndex,
  resolveSlideBudgetPx,
  widthBucketOf,
  type Block,
  type Page,
  type SlidePinState,
  type ViewportMeasurement,
} from "./board";
import { BoardBlock } from "./board-block";
import {
  INITIAL_BOARD_FOLLOW,
  isNearBottom,
  jumpToLatestFollow,
  updateFollowOnContent,
  updateFollowOnScroll,
} from "./board-follow";
import type { AnsweredCard, BoardDivider, BoardPointTarget } from "./lesson-state";
import { parseBoardTargetRef, type SelectedBoardLine } from "./board-target";
import "./board-panel.css";

const copy = t.classroom;

export function formatDividerText(divider: BoardDivider): string {
  if (divider.kind === "stage") {
    const stageName = copy.stages[divider.stage as keyof typeof copy.stages] ?? divider.stage ?? "";
    return stageName;
  }
  if (divider.kind === "reexplain") {
    const styleName =
      (divider.style && copy.styles[divider.style as keyof typeof copy.styles]) ||
      divider.style ||
      copy.styles.guided;
    return copy.adaptReexplain.replace("{style}", styleName);
  }
  if (divider.kind === "prereq") {
    return copy.adaptPrereq.replace("{kp}", divider.kpName ?? "");
  }
  return copy.adaptReturn;
}

export interface BoardOutlinePoint {
  kp_id: string;
  kp_name: string;
  text: string;
  seg_idx: number;
  kp_idx: number;
}

export interface BoardPanelProps {
  title: string;
  stage: string;
  estMinutes?: number | null;
  outline?: readonly BoardOutlinePoint[];
  board: Block[];
  pages?: readonly Page[];
  dividers: BoardDivider[];
  answeredCards: AnsweredCard[];
  activeBlockId?: string;
  activePoint?: BoardPointTarget;
  selectedLine?: SelectedBoardLine | null;
  latestMarkSeq?: number;
  trayOpen?: boolean;
  ready: boolean;
  allowMinigameInteraction?: boolean;
  reducedMotion: boolean;
  trayKey: string;
  progressiveSteps?: boolean;
  showTools?: boolean;
  topBanner?: ReactNode;
  deckStage?: ReactNode;
  hideBoardStack?: boolean;
  compactCourseHeading?: boolean;
  onLocate: (target: string) => void;
  onSelectLine?: (target: string) => void;
  onClearSelectedLine?: () => void;
  onAskSelectedLine?: (selected: SelectedBoardLine) => void;
  onSaveToNote?: (block: Block) => void;
  onSavePlotParam?: (target: string, name: string, value: number) => void;
  onSubmitMinigame?: (
    block: Block,
    payload: MinigameClientSubmitPayload,
  ) => Promise<MinigameGradeOutcome | void> | MinigameGradeOutcome | void;
  onRemixMinigame?: (
    block: Block,
    gameId: string,
    req: MinigameRemixRequestPayload,
  ) => Promise<void> | void;
  onMinigameTelemetry?: (
    block: Block,
    gameId: string,
    payload: MinigameTelemetryPayload,
  ) => Promise<MinigameCoachingNudge | null | void> | MinigameCoachingNudge | null | void;
}

function readObservedHeight(entry: ResizeObserverEntry | undefined, el: HTMLElement): number {
  const boxSize = entry?.borderBoxSize?.[0]?.blockSize;
  if (typeof boxSize === "number" && boxSize > 0) return Math.round(boxSize);
  const rectH = entry?.contentRect?.height;
  if (typeof rectH === "number" && rectH > 0) return Math.round(rectH);
  return Math.round(el.offsetHeight || el.clientHeight || 0);
}

function readObservedWidth(entry: ResizeObserverEntry | undefined, el: HTMLElement): number {
  const boxSize = entry?.borderBoxSize?.[0]?.inlineSize;
  if (typeof boxSize === "number" && boxSize > 0) return Math.round(boxSize);
  const rectW = entry?.contentRect?.width;
  if (typeof rectW === "number" && rectW > 0) return Math.round(rectW);
  return Math.round(el.clientWidth || el.offsetWidth || 0);
}

function isKeyboardBlockedTarget(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  const tag = target.tagName.toLowerCase();
  if (tag === "input" || tag === "textarea" || tag === "select" || target.isContentEditable) {
    return true;
  }
  const role = target.getAttribute("role");
  return (
    role === "slider" ||
    role === "radio" ||
    role === "radiogroup" ||
    role === "combobox" ||
    role === "option" ||
    role === "menuitem" ||
    role === "tab"
  );
}

export function BoardPanel({
  title,
  stage,
  estMinutes,
  outline = [],
  board: sourceBoard,
  pages,
  dividers,
  answeredCards,
  activeBlockId,
  activePoint,
  selectedLine = null,
  latestMarkSeq,
  trayOpen = false,
  ready,
  allowMinigameInteraction = false,
  reducedMotion,
  trayKey,
  progressiveSteps = true,
  showTools = true,
  topBanner,
  deckStage,
  hideBoardStack = false,
  compactCourseHeading = false,
  onLocate,
  onSelectLine,
  onClearSelectedLine,
  onAskSelectedLine,
  onSaveToNote,
  onSavePlotParam,
  onSubmitMinigame,
  onRemixMinigame,
  onMinigameTelemetry,
}: BoardPanelProps) {
  const scrollRef = useRef<HTMLDivElement>(null);
  const headerRef = useRef<HTMLElement>(null);
  const slideStackRef = useRef<HTMLDivElement>(null);
  const programmaticScrollUntilRef = useRef(0);
  const lastClientHeightRef = useRef(0);
  const lastScrollTopRef = useRef(0);

  const [follow, setFollow] = useState(INITIAL_BOARD_FOLLOW);
  const [pin, setPin] = useState<SlidePinState>({ pinnedSlideIndex: null, pinnedAtPointSeq: -1 });
  const [zoomBlock, setZoomBlock] = useState<Block | null>(null);
  const [measuredViewport, setMeasuredViewport] = useState<ViewportMeasurement | null>(null);
  const [measuredHeights, setMeasuredHeights] = useState<Record<string, number>>({});
  const [windowHeight, setWindowHeight] = useState<number>(() =>
    typeof window !== "undefined" && window.innerHeight > 0 ? window.innerHeight : 768,
  );
  const [seenPages, setSeenPages] = useState<{ layout: string; starts: ReadonlySet<string> }>({
    layout: "",
    starts: new Set(),
  });

  useEffect(() => {
    if (typeof window === "undefined") return;
    const onResize = () => {
      if (window.innerHeight > 0) setWindowHeight(window.innerHeight);
    };
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, []);

  // A separate deck already renders the current slide in live lessons and replays.
  const standaloneDeck = Boolean(deckStage);
  const board = useMemo(
    () => standaloneDeck ? sourceBoard.filter((block) => block.id !== "slide_main") : sourceBoard,
    [sourceBoard, standaloneDeck],
  );
  const normalizedPages = useMemo<readonly Page[]>(() => {
    if (!pages?.length) return [{ id: "page-1", blocks: board }];
    if (!standaloneDeck) return pages;
    return pages.map((page) => ({
      ...page,
      blocks: page.blocks.filter((block) => block.id !== "slide_main"),
    }));
  }, [pages, board, standaloneDeck]);

  const latestPageIndex = Math.max(0, normalizedPages.length - 1);
  const effectiveContainerWidth =
    measuredViewport && measuredViewport.width > 0 ? measuredViewport.width : 680;
  const slideBudgetPx = useMemo(
    () =>
      resolveSlideBudgetPx({
        measured: measuredViewport,
        trayOpen,
        fallbackWindowHeight: windowHeight,
      }),
    [measuredViewport, trayOpen, windowHeight],
  );

  // Another width or height is another layout: its pages may begin elsewhere.
  const layout = `${widthBucketOf(effectiveContainerWidth)}:${Math.round(slideBudgetPx / 60)}`;
  const pageStarts = seenPages.layout === layout ? seenPages.starts : undefined;

  const slides = useMemo(
    () =>
      buildBoardDeckSlides({
        pages: normalizedPages,
        board,
        dividers,
        answeredCards,
        trayOpen,
        slideBudgetPx,
        containerWidth: effectiveContainerWidth,
        measuredHeights,
        pageStarts,
      }),
    [
      normalizedPages,
      board,
      dividers,
      answeredCards,
      trayOpen,
      slideBudgetPx,
      effectiveContainerWidth,
      measuredHeights,
      pageStarts,
    ],
  );

  const maxMutationSeq = useMemo(
    () => maxBoardContentSeq(normalizedPages, answeredCards),
    [normalizedPages, answeredCards],
  );

  const latestSlideIndex = Math.max(0, slides.length - 1);
  const activeSlideIndex = resolveActiveSlideIndex({
    slides,
    pin,
    activePoint,
    activeBlockId,
    maxMutationSeq,
  });
  const activeSlide = slides[activeSlideIndex] ?? slides[0]!;
  const activeSlideStart = activeSlide.items[0]?.key;
  const isHistoricalSlide = activeSlideIndex < latestSlideIndex;
  const isLatestLogicalPage = activeSlide.pageIndex === latestPageIndex;

  const totalDeckItems = useMemo(
    () => slides.reduce((sum, slide) => sum + slide.items.length, 0),
    [slides],
  );
  const effectiveFollow = updateFollowOnContent(follow, totalDeckItems);
  const autoFollowRef = useRef(effectiveFollow.autoFollow);
  const stageLabel = copy.stages[stage as keyof typeof copy.stages] ?? stage;

  useEffect(() => {
    autoFollowRef.current = effectiveFollow.autoFollow;
  }, [effectiveFollow.autoFollow]);

  // Heights are measured as pages are shown. What a page begins with must not change under the reader.
  useEffect(() => {
    if (hideBoardStack || !activeSlideStart) return;
    setSeenPages((seen) => {
      if (seen.layout !== layout) return { layout, starts: new Set([activeSlideStart]) };
      return seen.starts.has(activeSlideStart)
        ? seen
        : { layout, starts: new Set([...seen.starts, activeSlideStart]) };
    });
  }, [activeSlideStart, hideBoardStack, layout]);

  // Reset scroll offset to top only when container actually scrolled, guarding programmatic scroll
  useEffect(() => {
    const container = scrollRef.current;
    if (!container || container.scrollTop === 0) return;
    programmaticScrollUntilRef.current = performance.now() + 120;
    lastScrollTopRef.current = 0;
    if (typeof container.scrollTo === "function") {
      container.scrollTo({ top: 0, behavior: "instant" });
    } else {
      container.scrollTop = 0;
    }
  }, [activeSlide.id, hideBoardStack, trayKey]);

  // Measure board viewport, header, and rendered block items via ResizeObserver
  const currentWidthBucket = widthBucketOf(effectiveContainerWidth);
  useEffect(() => {
    const container = scrollRef.current;
    if (!container || typeof ResizeObserver === "undefined") return;
    const header = headerRef.current;
    const stack = slideStackRef.current;

    const ro = new ResizeObserver((entries) => {
      const entryMap = new Map<Element, ResizeObserverEntry>();
      for (const entry of entries) {
        entryMap.set(entry.target, entry);
      }

      const containerEntry = entryMap.get(container);
      const nextHeight = container.clientHeight || readObservedHeight(containerEntry, container);
      const nextWidth =
        (stack ? readObservedWidth(entryMap.get(stack), stack) : 0) ||
        container.clientWidth ||
        readObservedWidth(containerEntry, container);
      const nextHeaderH = header ? readObservedHeight(entryMap.get(header), header) : 0;

      let padY = 18;
      try {
        const computed = window.getComputedStyle(container);
        const parsedPad =
          (Number.parseFloat(computed.paddingTop) || 0) +
          (Number.parseFloat(computed.paddingBottom) || 0);
        if (parsedPad > 0) padY = Math.round(parsedPad);
      } catch {
        // Keep fallback padding in synthetic environments
      }

      if (nextHeight > 0 || nextWidth > 0) {
        lastClientHeightRef.current = nextHeight;
        setMeasuredViewport((prev) => {
          if (
            prev &&
            Math.abs(prev.height - nextHeight) < 2 &&
            Math.abs(prev.width - nextWidth) < 4 &&
            Math.abs(prev.headerHeight - nextHeaderH) < 2 &&
            Math.abs(prev.paddingY - padY) < 2 &&
            prev.trayOpen === trayOpen
          ) {
            return prev;
          }
          return {
            height: nextHeight,
            width: nextWidth,
            headerHeight: nextHeaderH,
            paddingY: padY,
            trayOpen,
          };
        });
      }

      if (stack) {
        const nodes = stack.querySelectorAll<HTMLElement>("[data-deck-measure-key]");
        if (nodes.length > 0) {
          const targetBucket = widthBucketOf(nextWidth > 0 ? nextWidth : effectiveContainerWidth);
          setMeasuredHeights((prev) => {
            let next: Record<string, number> | null = null;
            for (const node of nodes) {
              const rawKey = node.dataset.deckMeasureKey;
              if (!rawKey) continue;
              const key = rawKey.replace(/@w\d+$/, `@w${targetBucket}`);
              const h = readObservedHeight(entryMap.get(node), node);
              if (h <= 0) continue;
              const existing = prev[key];
              if (existing === undefined || Math.abs(existing - h) >= 4) {
                if (!next) next = { ...prev };
                next[key] = h;
              }
            }
            return next ?? prev;
          });
        }
      }
    });

    ro.observe(container);
    if (header) ro.observe(header);
    if (stack) {
      ro.observe(stack);
      for (const node of stack.querySelectorAll<HTMLElement>("[data-deck-measure-key]")) {
        ro.observe(node);
      }
    }

    return () => ro.disconnect();
  }, [activeSlide.id, activeSlide.items.length, currentWidthBucket, effectiveContainerWidth, hideBoardStack, trayOpen]);

  // Bring targeted line or block into view on the active slide when teacher points or marks a line
  useEffect(() => {
    if (!activePoint?.blockId) return;
    const container = scrollRef.current;
    if (!container) return;
    const escapeCss =
      typeof CSS !== "undefined" && typeof CSS.escape === "function"
        ? CSS.escape
        : (val: string) => val.replace(/["\\]/g, "\\$&");
    const selector =
      activePoint.line !== undefined
        ? `[data-board-line="${escapeCss(`${activePoint.blockId}.${activePoint.line}`)}"]`
        : `[data-block-id="${escapeCss(activePoint.blockId)}"]`;
    const targetEl = container.querySelector<HTMLElement>(selector);
    if (!targetEl || typeof targetEl.scrollIntoView !== "function") return;
    const raf = window.requestAnimationFrame(() => {
      targetEl.scrollIntoView({
        block: "nearest",
        behavior: reducedMotion ? "instant" : "smooth",
      });
    });
    return () => window.cancelAnimationFrame(raf);
  }, [activePoint, activeSlide.id, reducedMotion]);

  // Synchronize explicit student-selected whiteboard line highlight (`data-selected-line="true"`)
  useEffect(() => {
    const stack = slideStackRef.current;
    if (!stack) return;
    for (const prev of stack.querySelectorAll<HTMLElement>("[data-selected-line]")) {
      delete prev.dataset.selectedLine;
    }
    if (!selectedLine?.target) return;
    const escapeCss =
      typeof CSS !== "undefined" && typeof CSS.escape === "function"
        ? CSS.escape
        : (val: string) => val.replace(/["\\]/g, "\\$&");
    const parsed = parseBoardTargetRef(selectedLine.target);
    const selector =
      parsed.line !== undefined
        ? `[data-board-line="${escapeCss(`${parsed.blockId}.${parsed.line}`)}"]`
        : `[data-block-id="${escapeCss(parsed.blockId)}"]`;
    const match = stack.querySelector<HTMLElement>(selector);
    if (match) {
      match.dataset.selectedLine = "true";
    }
  }, [selectedLine, activeSlide.id]);

  const handleStackClick = useCallback(
    (event: MouseEvent<HTMLDivElement>) => {
      if (!ready || !isLatestLogicalPage || !onSelectLine) return;
      const targetEl = event.target as HTMLElement | null;
      if (!targetEl) return;
      if (targetEl.closest("button, a, input, textarea, select, summary, [role='slider']")) {
        return;
      }
      const line = targetEl.closest<HTMLElement>("[data-board-line]")?.dataset.boardLine;
      const target = line ?? targetEl.closest<HTMLElement>("[data-block-id]")?.dataset.blockId;
      if (target) onSelectLine(target);
    },
    [isLatestLogicalPage, onSelectLine, ready],
  );

  const goSlide = useCallback(
    (nextIndex: number) => {
      const clamped = Math.max(0, Math.min(latestSlideIndex, nextIndex));
      const nextPinned = clamped === latestSlideIndex ? null : clamped;
      setPin({
        pinnedSlideIndex: nextPinned,
        pinnedItemKey: nextPinned === null ? undefined : slides[nextPinned]?.items[0]?.key,
        pinnedAtPointSeq: activePoint?.seq ?? -1,
        latestAtMutationSeq: nextPinned === null ? maxMutationSeq : undefined,
      });
      if (nextPinned === null) {
        setFollow(jumpToLatestFollow(totalDeckItems));
      }
    },
    [activePoint?.seq, latestSlideIndex, maxMutationSeq, slides, totalDeckItems],
  );

  const handleJumpLatest = useCallback(() => {
    setPin({
      pinnedSlideIndex: null,
      pinnedAtPointSeq: activePoint?.seq ?? -1,
      latestAtMutationSeq: maxMutationSeq,
    });
    setFollow(jumpToLatestFollow(totalDeckItems));
    const container = scrollRef.current;
    if (container && typeof container.scrollTo === "function") {
      container.scrollTo({ top: container.scrollHeight, behavior: reducedMotion ? "instant" : "smooth" });
    }
  }, [activePoint?.seq, maxMutationSeq, reducedMotion, totalDeckItems]);

  // Keyboard slide navigation (ArrowLeft / ArrowRight / PageUp / PageDown) whenever deck has >= 2 slides
  useEffect(() => {
    if (hideBoardStack || slides.length < 2 || zoomBlock) return;
    const onKeyDown = (event: globalThis.KeyboardEvent) => {
      if (
        event.defaultPrevented ||
        event.altKey ||
        event.ctrlKey ||
        event.metaKey ||
        event.shiftKey
      ) {
        return;
      }
      if (isKeyboardBlockedTarget(event.target)) return;
      if (document.querySelector('[role="dialog"], [role="alertdialog"]')) return;

      if (event.key === "ArrowLeft" || event.key === "PageUp") {
        if (activeSlideIndex > 0) {
          event.preventDefault();
          goSlide(activeSlideIndex - 1);
        }
      } else if (event.key === "ArrowRight" || event.key === "PageDown") {
        if (activeSlideIndex < latestSlideIndex) {
          event.preventDefault();
          goSlide(activeSlideIndex + 1);
        }
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [activeSlideIndex, goSlide, hideBoardStack, latestSlideIndex, slides.length, zoomBlock]);

  const handleScroll = useCallback(() => {
    const container = scrollRef.current;
    if (!container) return;
    if (performance.now() < programmaticScrollUntilRef.current) {
      programmaticScrollUntilRef.current = 0;
      return;
    }
    const curHeight = container.clientHeight;
    const curTop = container.scrollTop;
    const prevTop = lastScrollTopRef.current;
    if (curHeight !== lastClientHeightRef.current && lastClientHeightRef.current > 0) {
      lastClientHeightRef.current = curHeight;
      return;
    }
    lastClientHeightRef.current = curHeight;

    // Switching from a tall slide deck to an exercise also emits a scroll to zero.
    // Only a standalone whiteboard uses that gesture to rewind its pages.
    if (
      !deckStage &&
      slides.length > 1 &&
      activeSlideIndex > 0 &&
      curTop === 0 &&
      container.scrollHeight <= curHeight + 4
    ) {
      lastScrollTopRef.current = 0;
      goSlide(0);
      return;
    }

    const near = isNearBottom(curTop, curHeight, container.scrollHeight);
    const scrolledUp = curTop < prevTop - 2;
    lastScrollTopRef.current = curTop;

    if (near) {
      setFollow((prev) => {
        const synced = updateFollowOnContent(prev, totalDeckItems);
        return updateFollowOnScroll(synced, true);
      });
      return;
    }

    if (scrolledUp) {
      setFollow((prev) => {
        const synced = updateFollowOnContent(prev, totalDeckItems);
        return updateFollowOnScroll(synced, false);
      });
    }
  }, [activeSlideIndex, deckStage, goSlide, slides.length, totalDeckItems]);

  const showOpeningCover =
    !deckStage && slides.length === 1 && activeSlide.items.length === 0 && normalizedPages.length === 1;

  return (
    <div className="relative flex min-h-0 flex-1 flex-col overflow-hidden">
      {topBanner}
      <div
        ref={scrollRef}
        onScroll={handleScroll}
        data-testid="lesson-board"
        data-slide-index={activeSlideIndex}
        data-slide-count={slides.length}
        aria-label={copy.board}
        className="cs-stage-board-scroll"
      >
        <div className="cs-board-lecture-content flex min-w-0 flex-col gap-2.5">
          {/* Opening cover before first block; compact single-bar slide header once blocks arrive */}
          <header
            ref={headerRef}
            data-testid="board-cover"
            className={clsx(
              "border-b border-line-subtle",
              deckStage && hideBoardStack ? "sr-only" : undefined,
              showOpeningCover ? "grid gap-2 py-4 sm:py-5" : "flex flex-wrap items-center justify-between gap-2 pb-1.5",
            )}
          >
            {showOpeningCover ? (
              <>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span className="text-caption font-medium text-fg-tertiary">{copy.board}</span>
                    {estMinutes ? (
                      <span className="text-caption tabular-nums text-fg-tertiary">
                        · {copy.estMinutes.replace("{min}", String(estMinutes))}
                      </span>
                    ) : null}
                  </div>
                  <Badge tone="neutral">{stageLabel}</Badge>
                </div>
                <h2 className="text-headline font-semibold leading-snug text-fg-primary sm:text-display">
                  {title}
                </h2>
                {outline.length > 0 ? (
                  <div className="mt-1 grid max-h-[min(42dvh,280px)] gap-1.5 overflow-y-auto rounded-md border border-line-subtle bg-surface-sunken/60 p-3.5">
                    <p className="text-caption font-semibold text-fg-secondary">{copy.outlineHeading}</p>
                    <ol className="m-0 grid gap-1 pl-4 text-ui text-fg-primary">
                      {outline.map((point, idx) => (
                        <li key={`${point.seg_idx}-${point.kp_idx}-${idx}`} className="leading-relaxed">
                          <span>{point.text}</span>
                          {point.kp_name && point.kp_name !== point.text ? (
                            <span className="ml-1.5 text-caption text-fg-tertiary">({point.kp_name})</span>
                          ) : null}
                        </li>
                      ))}
                    </ol>
                  </div>
                ) : (
                  <p className="text-ui text-fg-secondary">{copy.openingHint}</p>
                )}
              </>
            ) : (
              <>
                <div className="flex min-w-0 flex-1 items-center gap-2">
                  <Badge tone="neutral">{stageLabel}</Badge>
                  <h2 className={compactCourseHeading ? "sr-only" : "truncate text-body font-semibold leading-snug text-fg-primary sm:text-title"}>
                    {title}
                  </h2>
                  {estMinutes ? (
                    <span className="hidden shrink-0 text-caption tabular-nums text-fg-tertiary md:inline">
                      · {copy.estMinutes.replace("{min}", String(estMinutes))}
                    </span>
                  ) : null}
                </div>
                {!hideBoardStack && slides.length > 1 ? (
                  <nav
                    aria-label={copy.board}
                    data-testid="board-pagination"
                    className="inline-flex shrink-0 items-center gap-1 rounded-pill border border-line-subtle bg-surface-sunken px-1.5 py-0.5 text-caption"
                  >
                    <button
                      type="button"
                      disabled={activeSlideIndex <= 0}
                      aria-label={copy.boardPrevPage}
                      onClick={() => goSlide(activeSlideIndex - 1)}
                      className="inline-flex h-7 w-7 items-center justify-center rounded-full text-fg-secondary hover:bg-surface-card hover:text-fg-primary disabled:opacity-35"
                    >
                      <ChevronLeft size={14} aria-hidden="true" />
                    </button>
                    <span className="px-1.5 font-medium tabular-nums text-fg-primary">
                      {copy.boardPageOf
                        .replace("{current}", String(activeSlideIndex + 1))
                        .replace("{total}", String(slides.length))}
                    </span>
                    <button
                      type="button"
                      disabled={activeSlideIndex >= latestSlideIndex}
                      aria-label={copy.boardNextPage}
                      onClick={() => goSlide(activeSlideIndex + 1)}
                      className="inline-flex h-7 w-7 items-center justify-center rounded-full text-fg-secondary hover:bg-surface-card hover:text-fg-primary disabled:opacity-35"
                    >
                      <ChevronRight size={14} aria-hidden="true" />
                    </button>
                  </nav>
                ) : null}
              </>
            )}
          </header>

          {deckStage}

          {/* Selected board line context pill (DeepTutor-style line grounding) */}
          {selectedLine ? (
            <div
              data-testid="board-selected-line-bar"
              data-selected-target={selectedLine.target}
              className="sticky top-0 z-sticky flex flex-wrap items-center justify-between gap-2 rounded-md border border-accent/40 bg-accent-soft px-3 py-1.5 text-caption"
            >
              <div className="flex min-w-0 flex-1 items-center gap-2">
                <Badge tone="accent">
                  {selectedLine.line !== undefined
                    ? copy.selectedLineLabel.replace("{line}", String(selectedLine.line))
                    : copy.selectedBlockLabel}
                </Badge>
                {selectedLine.text ? (
                  <div className="truncate font-medium text-fg-primary max-sm:hidden [&_p]:m-0 [&_p]:truncate">
                    <LessonText source={selectedLine.text} />
                  </div>
                ) : null}
              </div>
              <div className="flex shrink-0 items-center gap-1.5">
                {onAskSelectedLine ? (
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    data-testid="ask-selected-line"
                    onClick={() => onAskSelectedLine(selectedLine)}
                  >
                    {copy.askSelectedLine}
                  </Button>
                ) : null}
                {onClearSelectedLine ? (
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    data-testid="clear-selected-line"
                    onClick={onClearSelectedLine}
                  >
                    {copy.clearSelectedLine}
                  </Button>
                ) : null}
              </div>
            </div>
          ) : null}

          {/* Active single-screen slide items */}
          {!hideBoardStack ? (
          <div
            ref={slideStackRef}
            onClick={handleStackClick}
            className="cs-board-slide-stack grid min-w-0 grid-cols-1 content-start gap-1 [&_[data-board-line]]:cursor-pointer [&_[data-selected-line='true']]:rounded-sm [&_[data-selected-line='true']]:bg-accent-soft [&_[data-selected-line='true']]:ring-2 [&_[data-selected-line='true']]:ring-accent/60"
          >
            {activeSlide.items.map((item) => {
              if (item.kind === "divider") {
                return (
                  <div key={item.key} data-deck-measure-key={item.measureKey}>
                    <DividerLine divider={item.divider} />
                  </div>
                );
              }

              if (item.kind === "answered") {
                const { card, isLatestCard } = item;
                const isOk = card.verdict === "correct";
                const verdictLabel =
                  copy.verdicts[card.verdict as keyof typeof copy.verdicts] ?? card.verdict;
                return (
                  <article
                    key={item.key}
                    data-testid="answered-card"
                    data-deck-measure-key={item.measureKey}
                    className="grid gap-1.5 rounded-md border border-line-default bg-surface-sunken/70 px-3 py-2.5"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-caption font-semibold text-fg-secondary">
                        {copy.question}
                      </span>
                      <Badge
                        tone={isOk ? "ok" : "retry"}
                        role={!isHistoricalSlide && isLatestCard ? "status" : undefined}
                      >
                        {isOk ? <CheckCircle2 size={13} /> : <XCircle size={13} />}
                        <span>{verdictLabel}</span>
                      </Badge>
                    </div>
                    <div className="line-clamp-2 text-ui text-fg-primary [&>p]:m-0">
                      <LessonText source={card.stem} />
                    </div>
                    {card.studentAnswer ? (
                      <p className="text-caption text-fg-secondary">
                        {copy.answeredPrefix}
                        <strong className="font-medium text-fg-primary">{card.studentAnswer}</strong>
                      </p>
                    ) : null}
                  </article>
                );
              }

              const isActive = isLatestLogicalPage && item.sourceBlock.id === activeBlockId;
              return (
                <div
                  key={item.key}
                  data-deck-measure-key={item.measureKey}
                  data-block-id={item.sourceBlock.id}
                  data-active-block={isActive || undefined}
                  className={clsx(
                    "min-w-0 max-w-full rounded-md px-2 py-0.5 transition-[background-color,border-color] duration-base ease-out",
                    isActive
                      ? "border-l-[3px] border-l-accent bg-board-focus"
                      : "border-l-[3px] border-l-transparent",
                  )}
                >
                  <BoardBlock
                    block={item.block}
                    locate={ready && isLatestLogicalPage ? onLocate : undefined}
                    latestMarkSeq={latestMarkSeq}
                    isActiveBlock={isActive}
                    progressiveSteps={progressiveSteps && !isHistoricalSlide}
                    reducedMotion={reducedMotion}
                    showTools={showTools}
                    lineStart={item.lineStart}
                    compact
                    room={slideBudgetPx - (item.sourceBlock.title ? 26 : 8)}
                    onZoom={() => setZoomBlock(item.sourceBlock)}
                    onSaveToNote={onSaveToNote ? () => onSaveToNote(item.sourceBlock) : undefined}
                    onSavePlotParam={ready && isLatestLogicalPage && onSavePlotParam
                      ? (name, value) => onSavePlotParam(item.sourceBlock.id, name, value)
                      : undefined}
                    onSubmitMinigame={(ready || allowMinigameInteraction) && isLatestLogicalPage && onSubmitMinigame
                      ? (payload) => onSubmitMinigame(item.sourceBlock, payload)
                      : undefined}
                    onRemixMinigame={ready && isLatestLogicalPage && onRemixMinigame
                      ? (gameId, req) => onRemixMinigame(item.sourceBlock, gameId, req)
                      : undefined}
                    onMinigameTelemetry={(ready || allowMinigameInteraction) && isLatestLogicalPage && onMinigameTelemetry
                      ? (gameId, payload) => onMinigameTelemetry(item.sourceBlock, gameId, payload)
                      : undefined}
                  />
                </div>
              );
            })}
          </div>
          ) : null}
        </div>
      </div>

      {/* Floating "Jump to latest page" (prior cleared page) or "Back to latest" (earlier virtual slide / scrolled up) pill */}
      {!hideBoardStack && isHistoricalSlide && !isLatestLogicalPage ? (
        <div className="pointer-events-none absolute inset-x-0 bottom-3 z-sticky flex justify-end px-4">
          <Button
            variant="primary"
            size="sm"
            data-testid="jump-latest-page"
            leftIcon={<ChevronRight size={15} />}
            onClick={handleJumpLatest}
            className="pointer-events-auto rounded-pill shadow-2"
          >
            {copy.boardJumpLatestPage}
          </Button>
        </div>
      ) : !hideBoardStack && (isHistoricalSlide || !effectiveFollow.autoFollow) ? (
        <div className="pointer-events-none absolute inset-x-0 bottom-3 z-sticky flex justify-end px-4">
          <Button
            variant="primary"
            size="sm"
            data-testid="back-to-latest"
            leftIcon={isHistoricalSlide ? <ChevronRight size={15} /> : <ChevronDown size={15} />}
            onClick={handleJumpLatest}
            className="pointer-events-auto rounded-pill shadow-2"
          >
            {isHistoricalSlide
              ? copy.boardJumpLatestPage
              : effectiveFollow.unreadCount > 0
                ? copy.backToLatestCount.replace("{count}", String(effectiveFollow.unreadCount))
                : copy.backToLatest}
          </Button>
        </div>
      ) : null}

      {/* Lightbox Dialog for zoomed plots, diagrams, and material images */}
      <Dialog
        open={Boolean(zoomBlock)}
        onOpenChange={(open) => {
          if (!open) setZoomBlock(null);
        }}
        title={zoomBlock?.title || copy.boardLightboxTitle}
        size="lg"
        closeLabel={copy.close}
      >
        {zoomBlock ? (
          <div data-testid="board-lightbox" data-surface="paper" className="rounded-md bg-surface-page p-4">
            <BoardBlock
              block={zoomBlock}
              reducedMotion={reducedMotion}
              progressiveSteps={false}
              showTools={false}
              compact={false}
            />
          </div>
        ) : null}
      </Dialog>
    </div>
  );
}

function DividerLine({ divider }: { divider: BoardDivider }) {
  const isAdapt = divider.kind !== "stage";
  const text = formatDividerText(divider);
  return (
    <div
      role="separator"
      data-divider-kind={divider.kind}
      className="flex items-center gap-3 py-0.5"
    >
      <span className="h-px flex-1 bg-line-subtle" />
      <span
        className={clsx(
          "inline-flex items-center gap-1.5 rounded-pill px-2.5 py-0.5 text-caption font-medium",
          isAdapt
            ? "border border-accent/25 bg-accent-soft text-accent-strong"
            : "bg-surface-sunken text-fg-secondary",
        )}
      >
        {isAdapt ? <Sparkles size={12} aria-hidden="true" /> : null}
        <span>{text}</span>
        {divider.repeat && divider.repeat > 1 ? (
          <span className="rounded-pill bg-surface-card px-1.5 py-0.5 text-micro text-fg-secondary">
            {copy.adaptRepeat.replace("{n}", String(divider.repeat))}
          </span>
        ) : null}
      </span>
      <span className="h-px flex-1 bg-line-subtle" />
    </div>
  );
}
