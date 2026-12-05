import type { Block, Board, BoardEvent, BoardMark } from "./types";

function target(value: unknown) {
  if (typeof value !== "string") return { blockId: "", line: undefined };
  const [blockId, rawLine] = value.split(".", 2);
  const line = rawLine && /^\d+$/.test(rawLine) ? Number(rawLine) : undefined;
  return { blockId, line };
}

export function applyVisibleBoardEvent(blocks: readonly Block[], event: BoardEvent): readonly Block[] {
  const { data } = event;
  if (event.type === "point") {
    const { blockId, line } = target(data.target);
    if (!blockId) return blocks;
    return blocks.map((block) => {
      if (block.id === blockId) {
        return {
          ...block,
          point: event.seq ?? String(data.target),
          pointLine: line,
          pointSeq: event.seq,
        };
      }
      if (block.point !== undefined || block.pointLine !== undefined) {
        return { ...block, point: undefined, pointLine: undefined, pointSeq: undefined };
      }
      return block;
    });
  }
  if (event.type === "mark") {
    const { blockId, line } = target(data.target);
    if (!blockId) return blocks;
    const mark: BoardMark = {
      target: String(data.target),
      line,
      style: typeof data.style === "string" ? data.style : undefined,
      color: typeof data.color === "string" ? data.color : undefined,
      seq: event.seq,
    };
    return blocks.map((block) => block.id === blockId
      ? { ...block, mark: true, marks: [...(block.marks ?? []), mark] }
      : block);
  }
  if (event.type === "board_param") {
    const { blockId } = target(data.target);
    const name = typeof data.name === "string" ? data.name : "";
    const numeric = typeof data.value === "number" ? data.value : Number(data.value);
    if (!blockId || !name || !Number.isFinite(numeric)) return blocks;
    return blocks.map((block) => block.id === blockId
      ? {
          ...block,
          paramValues: { ...(block.paramValues ?? {}), [name]: numeric },
          paramSeq: event.seq ?? (block.paramSeq ?? 0) + 1,
        }
      : block);
  }
  if (event.type === "slide_step") {
    const slideNo = typeof data.slide === "number" ? data.slide : Number(data.slide);
    if (!Number.isInteger(slideNo) || slideNo < 1) return blocks;
    const bullet = typeof data.bullet === "number" && Number.isInteger(data.bullet) && data.bullet >= 1
      ? data.bullet
      : undefined;
    const rawBbox = Array.isArray(data.bbox) && data.bbox.length === 4 ? data.bbox.map(Number) : undefined;
    const bbox = rawBbox && rawBbox.every((v) => Number.isFinite(v)) ? rawBbox : undefined;
    const requestedTarget = typeof data.target === "string" && data.target ? target(data.target).blockId : "";
    let targetBlockId = requestedTarget;
    if (!targetBlockId || !blocks.some((b) => b.id === targetBlockId && b.type === "slide")) {
      for (let i = blocks.length - 1; i >= 0; i -= 1) {
        if (blocks[i]!.type === "slide") {
          targetBlockId = blocks[i]!.id;
          break;
        }
      }
    }
    if (!targetBlockId) return blocks;
    return blocks.map((block) => {
      if (block.id !== targetBlockId) {
        if (block.point !== undefined || block.pointLine !== undefined) {
          return { ...block, point: undefined, pointLine: undefined, pointSeq: undefined };
        }
        return block;
      }
      let nextContent = block.content;
      try {
        const parsed = JSON.parse(block.content) as Record<string, unknown>;
        if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
          parsed.slide_no = slideNo;
          if (bullet !== undefined) parsed.active_bullet = bullet;
          else delete parsed.active_bullet;
          if (bbox !== undefined) parsed.spotlight_bbox = bbox;
          else delete parsed.spotlight_bbox;
          nextContent = JSON.stringify(parsed);
        }
      } catch {
        // Keep existing content when unparseable
      }
      return {
        ...block,
        content: nextContent,
        point: event.seq ?? `${targetBlockId}.${bullet ?? 1}`,
        pointLine: bullet,
        pointSeq: event.seq,
        ...(event.seq !== undefined ? { updatedSeq: event.seq } : {}),
      };
    });
  }
  if (event.type !== "board") return blocks;
  if (data.op === "clear") return [];
  const content = typeof data.content === "string" ? data.content : "";
  if (data.op === "add" && typeof data.id === "string" && typeof data.type === "string") {
    if (blocks.some((block) => block.id === data.id)) return blocks;
    return [...blocks, {
      id: data.id,
      type: data.type,
      content,
      title: typeof data.title === "string" ? data.title : undefined,
      variant: typeof data.variant === "string" ? data.variant : undefined,
      marks: [],
      ...(event.seq !== undefined ? { updatedSeq: event.seq } : {}),
    }];
  }
  if (data.op !== "append" && data.op !== "update") return blocks;
  return blocks.map((block) => block.id !== data.target ? block : {
    ...block,
    content: data.op === "append" ? `${block.content}\n${content}` : content,
    ...(typeof data.title === "string" ? { title: data.title } : {}),
    ...(event.seq !== undefined ? { updatedSeq: event.seq } : {}),
  });
}

export function applyBoardEvent(board: Board, event: BoardEvent): Board {
  const current = board.pages.at(-1) ?? { id: "page-1", blocks: [] };
  if (event.type === "board" && event.data.op === "clear") {
    if (!current.blocks.length && board.pages.length > 0) return board;
    return { pages: [...board.pages, { id: `page-${board.pages.length + 1}`, blocks: [] }] };
  }
  const blocks = applyVisibleBoardEvent(current.blocks, event);
  if (blocks === current.blocks) return board;
  if (!board.pages.length) return { pages: [{ ...current, blocks }] };
  return { pages: [...board.pages.slice(0, -1), { ...current, blocks }] };
}
