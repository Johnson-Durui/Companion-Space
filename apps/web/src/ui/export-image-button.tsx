import { useCallback, useEffect, useRef, useState, type RefObject } from "react";
import clsx from "clsx";
import { Button, type ButtonSize, type ButtonVariant } from "./button";
import { Check, Copy, Download } from "./icons";

export interface ExportImageLabels {
  download: string;
  copy: string;
  copied: string;
  downloaded: string;
  fallbackDownloaded: string;
  failed: string;
}

export interface ExportImageButtonProps {
  targetRef: RefObject<HTMLElement | null>;
  filename?: string;
  scale?: number;
  variant?: ButtonVariant;
  size?: ButtonSize;
  allowCopy?: boolean;
  label?: string;
  copyLabel?: string;
  labels?: Partial<ExportImageLabels>;
  disabled?: boolean;
  className?: string;
  renderToBlob?: (element: HTMLElement, options: { scale: number }) => Promise<Blob>;
  onExported?: (blob: Blob, action: "download" | "copy") => void;
  onError?: (error: Error) => void;
}

const DEFAULT_LABELS: ExportImageLabels = {
  download: "保存图片",
  copy: "复制图片",
  copied: "已复制",
  downloaded: "已保存",
  fallbackDownloaded: "已改存PNG",
  failed: "导出失败",
};

const INLINED_STYLE_KEYS = [
  "display",
  "position",
  "inset",
  "top",
  "right",
  "bottom",
  "left",
  "zIndex",
  "boxSizing",
  "width",
  "minWidth",
  "maxWidth",
  "height",
  "minHeight",
  "maxHeight",
  "margin",
  "padding",
  "overflow",
  "flex",
  "flexDirection",
  "flexWrap",
  "alignItems",
  "justifyContent",
  "justifySelf",
  "alignSelf",
  "gap",
  "rowGap",
  "columnGap",
  "gridTemplateColumns",
  "gridTemplateRows",
  "gridColumn",
  "gridRow",
  "fontFamily",
  "fontSize",
  "fontWeight",
  "fontStyle",
  "fontVariantNumeric",
  "lineHeight",
  "letterSpacing",
  "textAlign",
  "textDecoration",
  "whiteSpace",
  "wordBreak",
  "color",
  "backgroundColor",
  "backgroundImage",
  "backgroundSize",
  "backgroundPosition",
  "backgroundRepeat",
  "border",
  "borderTop",
  "borderRight",
  "borderBottom",
  "borderLeft",
  "borderRadius",
  "boxShadow",
  "opacity",
  "transform",
  "objectFit",
  "objectPosition",
  "fill",
  "stroke",
  "strokeWidth",
  "strokeDasharray",
  "strokeLinecap",
  "strokeLinejoin",
] as const;

function sanitizeFilename(raw: string): string {
  const cleaned = raw.trim().replace(/[\\/:*?"<>|]+/g, "-") || "companion-export";
  return cleaned.toLowerCase().endsWith(".png") ? cleaned : `${cleaned}.png`;
}

function copyComputedStyles(source: Element, target: Element): void {
  const computed = window.getComputedStyle(source);
  const targetStyle = (target as HTMLElement | SVGElement).style;
  if (targetStyle) {
    for (const key of INLINED_STYLE_KEYS) {
      const value = computed[key];
      if (value && value !== "none" && value !== "normal" && value !== "auto") {
        targetStyle[key] = value;
      } else if (key === "backgroundColor" || key === "color" || key === "display") {
        targetStyle[key] = value;
      }
    }
  }
  const sourceChildren = source.children;
  const targetChildren = target.children;
  const count = Math.min(sourceChildren.length, targetChildren.length);
  for (let i = 0; i < count; i += 1) {
    copyComputedStyles(sourceChildren[i], targetChildren[i]);
  }
}

async function inlineCloneImages(root: HTMLElement): Promise<void> {
  const images = Array.from(root.querySelectorAll("img"));
  await Promise.all(
    images.map(async (img) => {
      const src = img.getAttribute("src");
      if (!src || src.startsWith("data:")) return;
      try {
        const loaded = await new Promise<HTMLImageElement>((resolve, reject) => {
          const probe = new Image();
          probe.crossOrigin = "anonymous";
          probe.onload = () => resolve(probe);
          probe.onerror = () => reject(new Error("image_load_failed"));
          probe.src = src;
        });
        const w = loaded.naturalWidth || img.width || 1;
        const h = loaded.naturalHeight || img.height || 1;
        const canvas = document.createElement("canvas");
        canvas.width = w;
        canvas.height = h;
        const ctx = canvas.getContext("2d");
        if (!ctx) return;
        ctx.drawImage(loaded, 0, 0, w, h);
        img.setAttribute("src", canvas.toDataURL("image/png"));
      } catch {
        // Keep original src if cross-origin or unavailable in headless environments.
      }
    }),
  );
}

export async function serializeElementToSvgMarkup(element: HTMLElement): Promise<{
  svgMarkup: string;
  width: number;
  height: number;
  backgroundColor: string;
}> {
  const rect = element.getBoundingClientRect();
  const width = Math.max(1, Math.ceil(rect.width || element.scrollWidth || 640));
  const height = Math.max(1, Math.ceil(rect.height || element.scrollHeight || 360));
  const clone = element.cloneNode(true) as HTMLElement;
  copyComputedStyles(element, clone);
  await inlineCloneImages(clone);

  clone.style.margin = "0";
  clone.style.width = `${width}px`;
  clone.style.height = `${height}px`;
  clone.setAttribute("xmlns", "http://www.w3.org/1999/xhtml");

  const computedBg = window.getComputedStyle(element).backgroundColor;
  const pageBg = window.getComputedStyle(document.documentElement).backgroundColor;
  const backgroundColor =
    computedBg && computedBg !== "rgba(0, 0, 0, 0)" && computedBg !== "transparent"
      ? computedBg
      : pageBg || "rgb(255 255 255)";

  const serializedHtml = new XMLSerializer().serializeToString(clone);
  const svgMarkup = [
    `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}">`,
    `<foreignObject x="0" y="0" width="100%" height="100%">`,
    serializedHtml,
    `</foreignObject>`,
    `</svg>`,
  ].join("");

  return { svgMarkup, width, height, backgroundColor };
}

export async function renderElementToPngBlob(
  element: HTMLElement,
  options: { scale?: number } = {},
): Promise<Blob> {
  const scale = Math.max(1, Math.min(3, options.scale ?? 2));
  const { svgMarkup, width, height, backgroundColor } = await serializeElementToSvgMarkup(element);

  const svgBlob = new Blob([svgMarkup], { type: "image/svg+xml;charset=utf-8" });
  const svgUrl = URL.createObjectURL(svgBlob);

  try {
    const img = await new Promise<HTMLImageElement>((resolve, reject) => {
      const node = new Image();
      node.onload = () => resolve(node);
      node.onerror = () => reject(new Error("svg_raster_failed"));
      node.src = svgUrl;
    });

    const canvas = document.createElement("canvas");
    canvas.width = Math.round(width * scale);
    canvas.height = Math.round(height * scale);
    const ctx = canvas.getContext("2d");
    if (!ctx) {
      throw new Error("canvas_context_unavailable");
    }
    ctx.scale(scale, scale);
    ctx.fillStyle = backgroundColor;
    ctx.fillRect(0, 0, width, height);
    ctx.drawImage(img, 0, 0, width, height);

    const pngBlob = await new Promise<Blob | null>((resolve) => {
      canvas.toBlob((blob) => resolve(blob), "image/png");
    });
    if (!pngBlob) {
      throw new Error("png_encode_failed");
    }
    return pngBlob;
  } finally {
    URL.revokeObjectURL(svgUrl);
  }
}

function triggerBlobDownload(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = sanitizeFilename(filename);
  anchor.rel = "noopener";
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

async function copyBlobToClipboard(blob: Blob): Promise<boolean> {
  const clipboard = navigator.clipboard;
  const ClipboardItemCtor = (globalThis as { ClipboardItem?: typeof ClipboardItem }).ClipboardItem;
  if (!clipboard || typeof clipboard.write !== "function" || !ClipboardItemCtor) {
    return false;
  }
  try {
    await clipboard.write([new ClipboardItemCtor({ "image/png": blob })]);
    return true;
  } catch {
    return false;
  }
}

export function ExportImageButton({
  targetRef,
  filename = "study-poster.png",
  scale = 2,
  variant = "secondary",
  size = "md",
  allowCopy = false,
  label,
  copyLabel,
  labels,
  disabled = false,
  className,
  renderToBlob = renderElementToPngBlob,
  onExported,
  onError,
}: ExportImageButtonProps) {
  const merged = { ...DEFAULT_LABELS, ...labels };
  const [busyAction, setBusyAction] = useState<"download" | "copy" | null>(null);
  const [statusMessage, setStatusMessage] = useState<string>("");
  const [statusKind, setStatusKind] = useState<"ok" | "error" | null>(null);
  const resetTimerRef = useRef<number | null>(null);

  useEffect(() => {
    return () => {
      if (resetTimerRef.current !== null) {
        window.clearTimeout(resetTimerRef.current);
      }
    };
  }, []);

  const flashStatus = useCallback((message: string, kind: "ok" | "error") => {
    setStatusMessage(message);
    setStatusKind(kind);
    if (resetTimerRef.current !== null) {
      window.clearTimeout(resetTimerRef.current);
    }
    resetTimerRef.current = window.setTimeout(() => {
      setStatusMessage("");
      setStatusKind(null);
      resetTimerRef.current = null;
    }, 3200);
  }, []);

  const handleAction = useCallback(
    async (action: "download" | "copy") => {
      const target = targetRef.current;
      if (!target || busyAction) return;
      setBusyAction(action);
      try {
        const blob = await renderToBlob(target, { scale });
        if (action === "copy") {
          const copied = await copyBlobToClipboard(blob);
          if (copied) {
            flashStatus(merged.copied, "ok");
            onExported?.(blob, "copy");
          } else {
            triggerBlobDownload(blob, filename);
            flashStatus(merged.fallbackDownloaded, "ok");
            onExported?.(blob, "download");
          }
        } else {
          triggerBlobDownload(blob, filename);
          flashStatus(merged.downloaded, "ok");
          onExported?.(blob, "download");
        }
      } catch (err) {
        const error = err instanceof Error ? err : new Error(String(err));
        flashStatus(merged.failed, "error");
        onError?.(error);
      } finally {
        setBusyAction(null);
      }
    },
    [
      busyAction,
      filename,
      flashStatus,
      merged.copied,
      merged.downloaded,
      merged.failed,
      merged.fallbackDownloaded,
      onError,
      onExported,
      renderToBlob,
      scale,
      targetRef,
    ],
  );

  const downloadText = label ?? merged.download;
  const copyText = copyLabel ?? merged.copy;

  return (
    <span className={clsx("inline-flex flex-wrap items-center gap-2", className)}>
      <Button
        variant={variant}
        size={size}
        disabled={disabled || busyAction !== null}
        pending={busyAction === "download"}
        leftIcon={
          statusKind === "ok" && statusMessage === merged.downloaded ? (
            <Check className="h-4 w-4 text-ok-text" aria-hidden="true" />
          ) : (
            <Download className="h-4 w-4" aria-hidden="true" />
          )
        }
        onClick={() => void handleAction("download")}
      >
        {downloadText}
      </Button>

      {allowCopy ? (
        <Button
          variant="secondary"
          size={size}
          disabled={disabled || busyAction !== null}
          pending={busyAction === "copy"}
          leftIcon={
            statusKind === "ok" && statusMessage === merged.copied ? (
              <Check className="h-4 w-4 text-ok-text" aria-hidden="true" />
            ) : (
              <Copy className="h-4 w-4" aria-hidden="true" />
            )
          }
          onClick={() => void handleAction("copy")}
        >
          {copyText}
        </Button>
      ) : null}

      {statusMessage ? (
        <span
          role={statusKind === "error" ? "alert" : "status"}
          aria-live="polite"
          className={clsx(
            "text-caption font-medium",
            statusKind === "error" ? "text-danger-text" : "text-ok-text",
          )}
        >
          {statusMessage}
        </span>
      ) : null}
    </span>
  );
}
