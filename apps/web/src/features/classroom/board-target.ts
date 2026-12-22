import type { BoardTargetDirective, BoardTargetMode } from "@companion-space/avatar-engine/types";
import { boardLines, parseSlideSpec } from "@companion-space/board";
import type { Page } from "./board";

export type ResponsiveLayoutKind = "split" | "board-first" | "mobile";

export interface SelectedBoardLine {
  target: string;
  block_id: string;
  line?: number;
  text: string;
  source: "student" | "tutor";
}

export interface SelectedTargetWirePayload {
  target: string;
  block_id: string;
  line?: number;
  text: string;
}

export interface RectLike {
  left: number;
  top: number;
  width: number;
  height: number;
}

/** Their content is a description for the program, not something to read out. */
const DRAWN_BLOCKS = new Set(["plot", "diagram", "image", "minigame", "sketch"]);

function clamp(v: number, lo: number, hi: number): number {
  return Math.max(lo, Math.min(hi, v));
}

function escapeCssToken(value: string): string {
  if (typeof CSS !== "undefined" && typeof CSS.escape === "function") {
    return CSS.escape(value);
  }
  return value.replace(/["\\]/g, "\\$&");
}

export function parseBoardTargetRef(target: string): { blockId: string; line?: number } {
  const cleaned = target.trim();
  if (!cleaned) return { blockId: "" };
  const dot = cleaned.lastIndexOf(".");
  if (dot > 0) {
    const tail = cleaned.slice(dot + 1);
    if (/^\d+$/.test(tail)) {
      return { blockId: cleaned.slice(0, dot), line: Number(tail) };
    }
  }
  return { blockId: cleaned };
}

/**
 * Look up the exact selected whiteboard block or 1-based line across classroom board pages
 * so student questions and barge-ins bind directly to that step (DeepTutor-style context binding).
 */
export function extractSelectedBoardLine(
  pages: readonly Page[],
  target: string,
  source: "student" | "tutor",
): SelectedBoardLine | null {
  const parsed = parseBoardTargetRef(target);
  if (!parsed.blockId) return null;

  for (let p = pages.length - 1; p >= 0; p -= 1) {
    const blocks = pages[p]?.blocks ?? [];
    for (let b = blocks.length - 1; b >= 0; b -= 1) {
      const block = blocks[b];
      if (!block || block.id !== parsed.blockId) continue;
      if (block.type === "slide") {
        const spec = parseSlideSpec(block.content);
        let slideText = "";
        if (spec) {
          if (parsed.line !== undefined && parsed.line >= 1 && parsed.line <= spec.bullets.length) {
            slideText = spec.bullets[parsed.line - 1]?.text ?? "";
          } else {
            slideText = spec.title || spec.bullets[0]?.text || "";
          }
        } else if (block.title) {
          slideText = block.title.trim();
        }
        return {
          target: parsed.line !== undefined ? `${parsed.blockId}.${parsed.line}` : parsed.blockId,
          block_id: parsed.blockId,
          line: parsed.line,
          text: slideText.slice(0, 300),
          source,
        };
      }
      const lines = DRAWN_BLOCKS.has(block.type) ? [] : boardLines(block.content);
      const lineText = (
        lines.find(({ number, last }) => parsed.line !== undefined && parsed.line >= number && parsed.line <= last)
        ?? (parsed.line === undefined && block.title ? undefined : lines[0])
      )?.text ?? block.title?.trim() ?? "";
      return {
        target: parsed.line !== undefined ? `${parsed.blockId}.${parsed.line}` : parsed.blockId,
        block_id: parsed.blockId,
        line: parsed.line,
        text: lineText.slice(0, 300),
        source,
      };
    }
  }

  return {
    target: parsed.line !== undefined ? `${parsed.blockId}.${parsed.line}` : parsed.blockId,
    block_id: parsed.blockId,
    line: parsed.line,
    text: "",
    source,
  };
}

export function toSelectedTargetWirePayload(
  selected: SelectedBoardLine | null | undefined,
): SelectedTargetWirePayload | undefined {
  if (!selected?.block_id) return undefined;
  return {
    target: selected.target,
    block_id: selected.block_id,
    line: selected.line,
    text: selected.text,
  };
}

/**
 * Resolve the live DOM node for a whiteboard line (`[data-board-line]`) or block (`[data-block-id]`).
 */
export function resolveBoardTargetElement(
  boardRoot: ParentNode | null,
  targetId: string | null | undefined,
): HTMLElement | null {
  if (!boardRoot || !targetId) return null;
  const parsed = parseBoardTargetRef(targetId);
  if (!parsed.blockId) return null;

  if (parsed.line !== undefined) {
    const lineSelector = `[data-board-line="${escapeCssToken(`${parsed.blockId}.${parsed.line}`)}"]`;
    const exactLine = boardRoot.querySelector<HTMLElement>(lineSelector);
    if (exactLine) return exactLine;
  }
  const blockSelector = `[data-block-id="${escapeCssToken(parsed.blockId)}"]`;
  return boardRoot.querySelector<HTMLElement>(blockSelector);
}

/**
 * Compute normalized relative direction `[-1, 1]` from the avatar's eye-line to a highlighted
 * whiteboard element using real DOM bounding rectangles across desktop split, board-first PiP,
 * and mobile layouts.
 */
export function computeBoardTargetVector(
  avatarRect: RectLike | null | undefined,
  targetRect: RectLike | null | undefined,
  layout: ResponsiveLayoutKind,
  mode: BoardTargetMode = "point",
  targetId?: string,
  gen?: number,
): BoardTargetDirective {
  const hasAvatarRect = Boolean(avatarRect && avatarRect.width > 4 && avatarRect.height > 4);
  const hasTargetRect = Boolean(targetRect && targetRect.width > 4 && targetRect.height > 4);

  if (hasAvatarRect && hasTargetRect && avatarRect && targetRect) {
    const avatarEyeX = avatarRect.left + avatarRect.width * 0.5;
    const avatarEyeY = avatarRect.top + avatarRect.height * 0.36;
    const targetCenterX = targetRect.left + targetRect.width * 0.5;
    const targetCenterY = targetRect.top + targetRect.height * 0.5;

    const spanX = Math.max(240, avatarRect.width * 1.45, targetRect.width * 0.65);
    const spanY = Math.max(200, avatarRect.height * 0.85);
    const dx = targetCenterX - avatarEyeX;
    const dy = targetCenterY - avatarEyeY;

    const x = clamp(dx / spanX, -1, 1);
    const y = clamp(dy / spanY, -1, 1);

    return {
      active: true,
      x: Number(x.toFixed(3)),
      y: Number(y.toFixed(3)),
      mode,
      targetId,
      layout,
      gen,
    };
  }

  // Fallback geometry when layout rectangles are unavailable (e.g. headless DOM tests)
  if (layout === "mobile") {
    return {
      active: true,
      x: 0.08,
      y: 0.68,
      mode,
      targetId,
      layout,
      gen,
    };
  }
  if (layout === "board-first") {
    return {
      active: true,
      x: 0.72,
      y: 0.24,
      mode,
      targetId,
      layout,
      gen,
    };
  }
  return {
    active: true,
    x: 0.78,
    y: 0.06,
    mode,
    targetId,
    layout,
    gen,
  };
}
