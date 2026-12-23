import {
  applyBoardEvent as applyPaginatedBoardEvent,
  applyVisibleBoardEvent,
  boardLines,
  boardPlotSize,
  canSplitTextLines,
  type Block,
  type Board,
  type Page,
} from "@companion-space/board";
import type { AnsweredCard, BoardDivider, BoardPointTarget } from "./lesson-state";
import type { LessonEvent } from "./timeline";

export type { Block, Board, Page } from "@companion-space/board";
export { boardMarkdown } from "@companion-space/board";

export function applyBoardEvent(blocks: readonly Block[], event: LessonEvent): readonly Block[] {
  return applyVisibleBoardEvent(blocks, event);
}

export function applyBoardPagesEvent(pages: readonly Page[], event: LessonEvent): readonly Page[] {
  const next: Board = applyPaginatedBoardEvent({ pages }, event);
  return next.pages;
}

export type DeckItem =
  | {
      kind: "divider";
      key: string;
      measureKey: string;
      divider: BoardDivider;
    }
  | {
      kind: "block";
      key: string;
      measureKey: string;
      block: Block;
      sourceBlock: Block;
      lineStart: number;
      lineEnd: number;
      isContinuation: boolean;
    }
  | {
      kind: "answered";
      key: string;
      measureKey: string;
      card: AnsweredCard;
      isLatestCard: boolean;
    };

export interface BoardDeckSlide {
  id: string;
  pageIndex: number;
  pageId: string;
  slideInPage: number;
  items: readonly DeckItem[];
}

export interface ViewportMeasurement {
  height: number;
  width: number;
  headerHeight: number;
  paddingY: number;
  trayOpen: boolean;
}

export interface SlidePinState {
  pinnedSlideIndex: number | null;
  /** First item of the page the student went back to. Pages are numbered anew when heights become known. */
  pinnedItemKey?: string;
  pinnedAtPointSeq: number;
  latestAtMutationSeq?: number;
}

const DEFAULT_STAGE_CHROME_PX = 136; // 48px topbar + 76px dock + 12px main bottom padding
const DEFAULT_HEADER_PX = 30;
const DEFAULT_PADDING_Y_PX = 18;
const SLIDE_SAFETY_BUFFER_PX = 8;
const SLIDE_ITEM_GAP_PX = 4;
const MIN_SLIDE_BUDGET_PX = 120;

export function widthBucketOf(containerWidth: number): number {
  const safe = containerWidth > 0 ? containerWidth : 680;
  return Math.max(4, Math.round(safe / 48));
}

export function resolveSlideBudgetPx(input: {
  measured?: ViewportMeasurement | null;
  trayOpen: boolean;
  fallbackWindowHeight?: number;
}): number {
  const { measured, trayOpen, fallbackWindowHeight = 768 } = input;
  if (measured && measured.height > 0) {
    const effectiveViewportH =
      trayOpen && !measured.trayOpen
        ? Math.max(180, Math.round(measured.height * 0.56))
        : measured.height;
    const headerH = measured.headerHeight > 0 ? measured.headerHeight : DEFAULT_HEADER_PX;
    const padY = measured.paddingY > 0 ? measured.paddingY : DEFAULT_PADDING_Y_PX;
    return Math.max(
      MIN_SLIDE_BUDGET_PX,
      effectiveViewportH - padY - headerH - SLIDE_SAFETY_BUFFER_PX,
    );
  }

  const winH = fallbackWindowHeight > 0 ? fallbackWindowHeight : 768;
  const stageMainH = Math.max(240, winH - DEFAULT_STAGE_CHROME_PX);
  const trayReserve = trayOpen
    ? Math.min(Math.round(stageMainH * 0.45), Math.max(0, stageMainH - 180))
    : 0;
  const boardViewportH = Math.max(180, stageMainH - trayReserve);
  return Math.max(
    MIN_SLIDE_BUDGET_PX,
    boardViewportH - DEFAULT_PADDING_Y_PX - DEFAULT_HEADER_PX - SLIDE_SAFETY_BUFFER_PX,
  );
}

function splitNonEmptyLines(content: string): string[] {
  return content.split("\n").filter((line) => line.length > 0);
}

function estimateWrappedLineCount(content: string, charsPerLine: number): number {
  const rawLines = content.split("\n");
  let total = 0;
  for (const line of rawLines) {
    const trimmed = line.trim();
    if (!trimmed) {
      total += 0.5;
      continue;
    }
    total += Math.max(1, Math.ceil(trimmed.length / charsPerLine));
  }
  return Math.max(1, Math.ceil(total));
}

function estimateBlockChromePx(block: Block): number {
  return 8 + (block.title ? 18 : 0);
}

function lineUnitPxForBlock(block: Block): number {
  if (block.type === "steps" || block.type === "math") return 25;
  if (block.type === "code") return 20;
  return 22;
}

export function estimateDeckItemHeight(item: DeckItem, containerWidth = 680): number {
  if (item.kind === "divider") return 24;
  if (item.kind === "answered") {
    return item.card.studentAnswer ? 78 : 64;
  }

  const { block } = item;
  const safeWidth = containerWidth > 0 ? containerWidth : 680;
  const charsPerLine = Math.max(20, Math.floor((safeWidth - 48) / 16));
  const chrome = estimateBlockChromePx(block);

  switch (block.type) {
    case "title":
      return 38;
    case "math":
    case "steps": {
      const count = Math.max(1, splitNonEmptyLines(block.content).length);
      return chrome + count * 25;
    }
    case "code": {
      const count = Math.max(1, block.content.split("\n").length);
      return chrome + 8 + count * 20;
    }
    case "table": {
      const rows = Math.max(
        1,
        splitNonEmptyLines(block.content).filter((row) => !/^\s*\|[\s:-]+\|\s*$/.test(row)).length,
      );
      return chrome + 6 + rows * 22;
    }
    case "callout": {
      const wrapped = estimateWrappedLineCount(block.content, charsPerLine);
      return chrome + 10 + wrapped * 21;
    }
    case "plot": {
      const hasParams = /"params"\s*:\s*\[/.test(block.content);
      return chrome + 18 + boardPlotSize(safeWidth).height + (hasParams ? 36 : 0);
    }
    case "diagram":
      return chrome + 128;
    case "sketch": {
      const notes = (block.content.match(/"note"\s*:/g) ?? []).length;
      return safeWidth >= 560 ? chrome + Math.min(300, safeWidth * 0.39) : chrome + safeWidth * 0.6 + notes * 26;
    }
    case "image":
      return chrome + 164;
    case "slide":
      return chrome + 220;
    case "minigame": {
      const isPlayableWorld = /"mechanic"\s*:\s*"playable_world"/.test(block.content);
      return chrome + (isPlayableWorld ? 460 : 260);
    }
    default: {
      const wrapped = estimateWrappedLineCount(block.content, charsPerLine);
      return chrome + wrapped * 22;
    }
  }
}

type SplittableLine = { text: string; first: number; last: number };

function getSplittableLines(block: Block): SplittableLine[] | null {
  if (block.type === "code") {
    const lines = block.content.split("\n").map((text, index) => ({ text, first: index + 1, last: index + 1 }));
    return lines.length >= 4 ? lines : null;
  }
  if (block.type !== "steps" && !(block.type === "text" && canSplitTextLines(block.content))) return null;
  const lines = boardLines(block.content).map(({ text, indent, number, last }) => ({
    text: "  ".repeat(indent) + text,
    first: number,
    last,
  }));
  return lines.length >= (block.type === "steps" ? 3 : 4) ? lines : null;
}

function makeBlockDeckItem(
  sourceBlock: Block,
  slicedBlock: Block,
  lineStart: number,
  lineEnd: number,
  isContinuation: boolean,
  wBucket: number,
): DeckItem {
  const paramFlag = sourceBlock.paramValues ? 1 : 0;
  const key = isContinuation || lineStart > 1 ? `blk:${sourceBlock.id}:${lineStart}-${lineEnd}` : `blk:${sourceBlock.id}`;
  const measureKey = `${key}:len${slicedBlock.content.length}:p${paramFlag}@w${wBucket}`;
  return {
    kind: "block",
    key,
    measureKey,
    block: slicedBlock,
    sourceBlock,
    lineStart,
    lineEnd,
    isContinuation,
  };
}

export function buildBoardDeckSlides(input: {
  pages?: readonly Page[];
  board: readonly Block[];
  dividers: readonly BoardDivider[];
  answeredCards: readonly AnsweredCard[];
  trayOpen?: boolean;
  slideBudgetPx: number;
  containerWidth?: number;
  measuredHeights?: Readonly<Record<string, number>>;
  /** Items that begin a page the student has already seen. They go on doing so. */
  pageStarts?: ReadonlySet<string>;
}): readonly BoardDeckSlide[] {
  const {
    pages,
    board,
    dividers,
    answeredCards,
    trayOpen = false,
    slideBudgetPx,
    containerWidth = 680,
    measuredHeights = {},
    pageStarts,
  } = input;

  const normalizedPages: readonly Page[] =
    pages && pages.length > 0 ? pages : [{ id: "page-1", blocks: board }];
  const latestPageIndex = Math.max(0, normalizedPages.length - 1);
  const budget = Math.max(MIN_SLIDE_BUDGET_PX, slideBudgetPx);
  const wBucket = widthBucketOf(containerWidth);
  const latestGlobalCard = answeredCards[answeredCards.length - 1];

  const slides: BoardDeckSlide[] = [];

  for (let pageIndex = 0; pageIndex < normalizedPages.length; pageIndex += 1) {
    const page = normalizedPages[pageIndex]!;
    const blocks = page.blocks;
    const pageDividers = dividers.filter((d) => (d.pageIndex ?? latestPageIndex) === pageIndex);
    const pageCards = answeredCards.filter((c) => (c.pageIndex ?? latestPageIndex) === pageIndex);

    // Collect chronological stream for this logical page
    const rawStream: DeckItem[] = [];

    const pushAnchorsAt = (anchorCount: number, includeOverflow: boolean) => {
      for (const divider of pageDividers) {
        const targetAnchor = Math.max(0, divider.afterBlockCount);
        if (targetAnchor === anchorCount || (includeOverflow && targetAnchor > blocks.length)) {
          rawStream.push({
            kind: "divider",
            key: `div:${divider.id}`,
            measureKey: `div:${divider.id}@w${wBucket}`,
            divider,
          });
        }
      }
      for (const card of pageCards) {
        const isLatestCard = card === latestGlobalCard && pageIndex === latestPageIndex;
        // Hide the active question's answered card while its feedback tray is still open (§5.6.7)
        if (trayOpen && isLatestCard) continue;
        const targetAnchor = Math.max(0, card.afterBlockCount);
        if (targetAnchor === anchorCount || (includeOverflow && targetAnchor > blocks.length)) {
          rawStream.push({
            kind: "answered",
            key: `ans:${card.id}`,
            measureKey: `ans:${card.id}:len${card.stem.length}@w${wBucket}`,
            card,
            isLatestCard,
          });
        }
      }
    };

    pushAnchorsAt(0, blocks.length === 0);

    for (let bIdx = 0; bIdx < blocks.length; bIdx += 1) {
      const block = blocks[bIdx]!;
      const totalLines =
        block.type === "code"
          ? Math.max(1, block.content.split("\n").length)
          : Math.max(1, splitNonEmptyLines(block.content).length);
      rawStream.push(makeBlockDeckItem(block, block, 1, totalLines, false, wBucket));
      pushAnchorsAt(bIdx + 1, bIdx === blocks.length - 1);
    }

    if (rawStream.length === 0) {
      slides.push({
        id: `${page.id}:slide-0`,
        pageIndex,
        pageId: page.id,
        slideInPage: 0,
        items: [],
      });
      continue;
    }

    // Expand any single multi-line block whose height alone exceeds an entire fresh slide budget
    const expandedStream: DeckItem[] = [];
    for (const item of rawStream) {
      if (item.kind !== "block") {
        expandedStream.push(item);
        continue;
      }
      const wholeHeight =
        measuredHeights[item.measureKey] ?? estimateDeckItemHeight(item, containerWidth);
      const splittableLines = wholeHeight > budget ? getSplittableLines(item.sourceBlock) : null;
      if (!splittableLines) {
        expandedStream.push(item);
        continue;
      }

      const chrome = estimateBlockChromePx(item.sourceBlock);
      const perLinePx =
        measuredHeights[item.measureKey] !== undefined
          ? Math.max(20, Math.ceil((measuredHeights[item.measureKey]! - chrome) / splittableLines.length))
          : lineUnitPxForBlock(item.sourceBlock);
      const linesPerSlide = Math.max(2, Math.floor((budget - chrome) / perLinePx));

      if (linesPerSlide >= splittableLines.length) {
        expandedStream.push(item);
        continue;
      }

      for (let start = 0; start < splittableLines.length; start += linesPerSlide) {
        const chunk = splittableLines.slice(start, start + linesPerSlide);
        const lineStart = chunk[0]!.first;
        const lineEnd = chunk[chunk.length - 1]!.last;
        const slicedBlock: Block = {
          ...item.sourceBlock,
          content: chunk.map(({ text }) => text).join("\n"),
        };
        expandedStream.push(
          makeBlockDeckItem(
            item.sourceBlock,
            slicedBlock,
            lineStart,
            lineEnd,
            start > 0,
            wBucket,
          ),
        );
      }
    }

    // Greedily pack items into viewport-fitting single-screen slides
    let currentItems: DeckItem[] = [];
    let currentHeight = 0;
    let slideInPage = 0;

    const flushSlide = () => {
      if (currentItems.length === 0) return;
      slides.push({
        id: `${page.id}:slide-${slideInPage}`,
        pageIndex,
        pageId: page.id,
        slideInPage,
        items: currentItems,
      });
      slideInPage += 1;
      currentItems = [];
      currentHeight = 0;
    };

    for (let idx = 0; idx < expandedStream.length; idx += 1) {
      const item = expandedStream[idx]!;
      const itemH = measuredHeights[item.measureKey] ?? estimateDeckItemHeight(item, containerWidth);

      // Avoid stranding a lone stage/adaptation divider at the very bottom of a slide when the next block won't fit
      if (item.kind === "divider" && currentItems.length > 0 && idx + 1 < expandedStream.length) {
        const nextItem = expandedStream[idx + 1]!;
        const nextH =
          measuredHeights[nextItem.measureKey] ?? estimateDeckItemHeight(nextItem, containerWidth);
        if (currentHeight + SLIDE_ITEM_GAP_PX + itemH + SLIDE_ITEM_GAP_PX + nextH > budget) {
          flushSlide();
        }
      }

      const addedHeight = currentItems.length === 0 ? itemH : SLIDE_ITEM_GAP_PX + itemH;
      if (currentItems.length > 0 && (currentHeight + addedHeight > budget || pageStarts?.has(item.key))) {
        flushSlide();
        currentItems.push(item);
        currentHeight = itemH;
      } else {
        currentItems.push(item);
        currentHeight += addedHeight;
      }
    }

    flushSlide();
  }

  return slides.length > 0
    ? slides
    : [{ id: "page-1:slide-0", pageIndex: 0, pageId: "page-1", slideInPage: 0, items: [] }];
}

function parseTrailingSeq(id: string): number {
  const match = /:(\d+)$/.exec(id);
  return match ? Number(match[1]) : 0;
}

export function maxBoardContentSeq(
  pages: readonly Page[],
  answeredCards: readonly AnsweredCard[],
): number {
  let maxSeq = 0;
  for (const page of pages) {
    for (const block of page.blocks) {
      if (block.updatedSeq !== undefined && block.updatedSeq > maxSeq) {
        maxSeq = block.updatedSeq;
      }
      if (block.paramSeq !== undefined && block.paramSeq > maxSeq) {
        maxSeq = block.paramSeq;
      }
    }
  }
  for (const card of answeredCards) {
    const seq = parseTrailingSeq(card.id);
    if (seq > maxSeq) maxSeq = seq;
  }
  return maxSeq;
}

export function findSlideIndexForPoint(
  slides: readonly BoardDeckSlide[],
  point: BoardPointTarget | undefined,
): number {
  if (!point?.blockId) return -1;
  let fallbackIdx = -1;
  for (let sIdx = 0; sIdx < slides.length; sIdx += 1) {
    for (const item of slides[sIdx]!.items) {
      if (item.kind !== "block" || item.sourceBlock.id !== point.blockId) continue;
      fallbackIdx = sIdx;
      if (
        point.line === undefined ||
        (point.line >= item.lineStart && point.line <= item.lineEnd)
      ) {
        return sIdx;
      }
    }
  }
  return fallbackIdx;
}

export function findLastSlideIndexForBlock(
  slides: readonly BoardDeckSlide[],
  blockId: string | undefined,
): number {
  if (!blockId) return -1;
  let match = -1;
  for (let sIdx = 0; sIdx < slides.length; sIdx += 1) {
    if (slides[sIdx]!.items.some((item) => item.kind === "block" && item.sourceBlock.id === blockId)) {
      match = sIdx;
    }
  }
  return match;
}

export function resolveActiveSlideIndex(input: {
  slides: readonly BoardDeckSlide[];
  pin: SlidePinState;
  activePoint?: BoardPointTarget;
  activeBlockId?: string;
  maxMutationSeq: number;
}): number {
  const { slides, pin, activePoint, activeBlockId, maxMutationSeq } = input;
  const latestSlideIndex = Math.max(0, slides.length - 1);
  if (slides.length <= 1) return 0;

  const pointSeq = activePoint?.seq ?? -1;
  if (pin.latestAtMutationSeq !== undefined && maxMutationSeq <= pin.latestAtMutationSeq && pointSeq <= pin.pinnedAtPointSeq) {
    return latestSlideIndex;
  }

  // 1. Respect student's manual slide pin unless a newer teacher point/mark arrived after pinning
  if (pin.pinnedSlideIndex !== null && pointSeq <= pin.pinnedAtPointSeq) {
    const kept = slides.findIndex((slide) => slide.items.some(({ key }) => key === pin.pinnedItemKey));
    return kept >= 0 ? kept : Math.max(0, Math.min(latestSlideIndex, pin.pinnedSlideIndex));
  }

  // 2. Auto-switch to the slide containing activePoint when teacher points to or marks a block/line,
  //    until newer board content is written after that point/mark event.
  if (activePoint?.blockId) {
    const mutatedAfterPoint =
      maxMutationSeq > activePoint.seq ||
      (activeBlockId !== undefined && activeBlockId !== activePoint.blockId);
    if (!mutatedAfterPoint) {
      const pointedIdx = findSlideIndexForPoint(slides, activePoint);
      if (pointedIdx >= 0) return pointedIdx;
    }
  }

  // 3. Follow the active mutated block (e.g. <board op="append"> or <board_param>) or latest slide
  if (activeBlockId) {
    const activeIdx = findLastSlideIndexForBlock(slides, activeBlockId);
    if (activeIdx >= 0) return activeIdx;
  }

  return latestSlideIndex;
}
