import { GA_KERNEL_JS_SOURCE } from "./kernel-source";
import { GA_RENDERERS_JS_SOURCE } from "./renderers-source";
import { resolveStylePack, STYLE_PACKS } from "./style-packs";
import type { PlayableWorldPublicSpec, StylePackId } from "./types";

function escapeInlineJson(value: unknown): string {
  return JSON.stringify(value)
    .replace(/</g, "\\u003c")
    .replace(/>/g, "\\u003e")
    .replace(/&/g, "\\u0026")
    .replace(/\u2028/g, "\\u2028")
    .replace(/\u2029/g, "\\u2029");
}

function escapeHtmlAttr(value: string): string {
  return value
    .replace(/&/g, "&amp;")
    .replace(/"/g, "&quot;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;");
}

export interface BuildSandboxHtmlOptions {
  stylePack?: StylePackId;
  reducedMotion?: boolean;
  gameId?: string;
}

/**
 * Builds a zero-CDN, zero-external-request self-contained HTML5 document for
 * `<iframe sandbox="allow-scripts" srcDoc={...} />`.
 */
export function buildSandboxHtml(
  spec: PlayableWorldPublicSpec,
  options: BuildSandboxHtmlOptions = {},
): string {
  const effectivePack = resolveStylePack(options.stylePack ?? spec.style_pack);
  const specWithPack: PlayableWorldPublicSpec = {
    ...spec,
    style_pack: effectivePack.id,
  };
  const payloadJson = escapeInlineJson({
    spec: specWithPack,
    stylePacks: STYLE_PACKS,
    gameId: options.gameId ?? spec.game_id ?? "ga_world",
    reducedMotion: Boolean(options.reducedMotion),
  });
  const titleSafe = escapeHtmlAttr(spec.title);
  const p = effectivePack.palette;

  return `<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>${titleSafe}</title>
<style>
  *, *::before, *::after { box-sizing: border-box; }
  html, body {
    margin: 0;
    padding: 0;
    width: 100%;
    height: 100%;
    overflow: auto;
    background: ${p.sky};
    color: ${p.ink};
    font-family: ${effectivePack.fonts.body};
    -webkit-font-smoothing: antialiased;
  }
  #ga-root {
    --ga-sky: ${p.sky};
    --ga-surface: ${p.surface};
    --ga-ink: ${p.ink};
    --ga-accent: ${p.accent};
    --ga-danger: ${p.danger};
    --ga-success: ${p.success};
    --ga-warning: ${p.warning};
    --ga-mid: ${p.mid};
    --ga-ground: ${p.ground};
    --ga-font-display: ${effectivePack.fonts.display};
    --ga-font-body: ${effectivePack.fonts.body};
    --ga-font-mono: ${effectivePack.fonts.mono};
    --ga-radius-card: ${effectivePack.radii.card}px;
    --ga-radius-btn: ${effectivePack.radii.button}px;
    display: flex;
    flex-direction: column;
    width: 100%;
    height: 100%;
    background: var(--ga-sky);
    color: var(--ga-ink);
    font-family: var(--ga-font-body);
  }
  #ga-hud {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    padding: 6px 12px;
    min-height: 36px;
    background: var(--ga-ground);
    border-bottom: 1px solid color-mix(in srgb, var(--ga-ink) 16%, transparent);
    font-size: 12px;
    flex-shrink: 0;
  }
  .ga-hud-left, .ga-hud-right {
    display: flex;
    align-items: center;
    gap: 6px;
    min-width: 0;
  }
  .ga-beat-tag {
    display: inline-flex;
    align-items: center;
    padding: 2px 8px;
    border-radius: 999px;
    background: var(--ga-accent);
    color: var(--ga-surface);
    font-family: var(--ga-font-mono);
    font-weight: 700;
    font-size: 11px;
    flex-shrink: 0;
  }
  .ga-goal-hint {
    overflow-wrap: anywhere;
    font-weight: 600;
    color: var(--ga-ink);
  }
  .ga-pill {
    display: inline-flex;
    align-items: center;
    padding: 2px 7px;
    border-radius: 999px;
    color: var(--ga-ink);
    font-family: var(--ga-font-mono);
    font-size: 11px;
    font-weight: 700;
    flex-shrink: 0;
  }
  #ga-stage {
    position: relative;
    flex: 1 1 auto;
    min-height: 220px;
    width: 100%;
    overflow: hidden;
  }
  #ga-canvas {
    display: block;
    width: 100%;
    height: 100%;
    touch-action: manipulation;
  }
  #ga-cause {
    flex: none;
    padding: 6px 12px;
    background: color-mix(in srgb, var(--ga-danger) 6%, var(--ga-surface));
    border-inline-start: 3px solid var(--ga-danger);
    color: var(--ga-ink);
    font-size: 12px;
    line-height: 1.45;
    font-weight: 600;
    overflow-wrap: anywhere;
  }
  #ga-cause[data-tone="success"] {
    border-color: var(--ga-success);
    background: color-mix(in srgb, var(--ga-success) 6%, var(--ga-surface));
  }
  #ga-overlay {
    position: absolute;
    inset: 0;
    display: flex;
    align-items: center;
    justify-content: center;
    background: color-mix(in srgb, var(--ga-sky) 80%, var(--ga-ink) 20%);
    padding: 16px;
  }
  #ga-overlay[hidden], #ga-cause[hidden] { display: none; }
  .ga-overlay-card {
    display: grid;
    gap: 8px;
    text-align: center;
    padding: 18px 24px;
    min-width: 220px;
    max-width: 340px;
    border-radius: var(--ga-radius-card);
    background: var(--ga-surface);
    border: 2px solid var(--ga-accent);
    color: var(--ga-ink);
  }
  .ga-overlay-title {
    font-family: var(--ga-font-display);
    font-size: 18px;
    font-weight: 800;
  }
  .ga-overlay-sub {
    font-size: 12px;
    color: var(--ga-mid);
  }
  .ga-overlay-btn {
    min-height: 44px;
    padding: 0 18px;
    border-radius: var(--ga-radius-btn);
    border: 0;
    background: var(--ga-accent);
    color: var(--ga-surface);
    font-weight: 700;
    font-size: 13px;
    cursor: pointer;
  }
  #ga-preview {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 6px;
    padding: 5px 12px;
    align-content: safe center;
    block-size: 40px;
    overflow: auto;
    background: var(--ga-ground);
    border-top: 1px solid rgba(128, 128, 128, 0.2);
    font-size: 11px;
    flex-shrink: 0;
  }
  .ga-preview-idle {
    color: var(--ga-mid);
    font-weight: 600;
  }
  .ga-delta-chip {
    display: inline-flex;
    align-items: center;
    padding: 2px 8px;
    border-radius: 999px;
    background: var(--ga-surface);
    border: 1px solid var(--ga-mid);
    font-family: var(--ga-font-mono);
    font-weight: 700;
  }
  .ga-delta-chip[data-tone="good"] { border-color: var(--ga-success); color: var(--ga-success); }
  .ga-delta-chip[data-tone="bad"] { border-color: var(--ga-danger); color: var(--ga-danger); }
  #ga-dock {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 6px;
    padding: 8px 12px;
    background: var(--ga-surface);
    border-top: 1px solid rgba(128, 128, 128, 0.22);
    flex-shrink: 0;
  }
  .ga-action-btn {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 6px;
    min-height: 44px;
    min-width: 44px;
    flex: 1 1 92px;
    padding: 6px 10px;
    border-radius: var(--ga-radius-btn);
    border: 1px solid color-mix(in srgb, var(--ga-ink) 22%, transparent);
    background: var(--ga-ground);
    color: var(--ga-ink);
    font-family: var(--ga-font-body);
    font-size: 12px;
    font-weight: 700;
    overflow-wrap: anywhere;
    cursor: pointer;
    transition: transform 90ms ease-out, border-color 90ms ease-out, background-color 90ms ease-out;
  }
  .ga-action-btn[data-primary="true"] {
    background: var(--ga-accent);
    border-color: var(--ga-accent);
    color: var(--ga-surface);
  }
  .ga-action-btn[data-hovered="true"],
  .ga-action-btn:hover {
    border-color: var(--ga-accent);
  }
  .ga-action-btn[data-hinted="true"] {
    border-color: var(--ga-warning);
    box-shadow: 0 0 0 2px var(--ga-warning);
  }
  .ga-action-btn:focus-visible {
    outline: 2px solid var(--ga-accent);
    outline-offset: 2px;
  }
  .ga-action-btn:active { transform: scale(0.98); }
  .ga-key {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    min-width: 20px;
    height: 20px;
    padding: 0 4px;
    border-radius: 5px;
    background: color-mix(in srgb, var(--ga-ink) 12%, transparent);
    font-family: var(--ga-font-mono);
    font-size: 11px;
  }
  @media (max-width: 480px) {
    #ga-hud {
      flex-wrap: wrap;
      gap: 4px;
      padding: 7px 9px;
    }
    .ga-hud-left {
      align-items: flex-start;
      flex-basis: 100%;
      line-height: 1.4;
    }
    .ga-hud-right { flex-wrap: wrap; }
    .ga-pill { padding-inline: 3px; }
    #ga-preview {
      padding-inline: 9px;
      block-size: 62px;
    }
    #ga-dock { padding: 7px 9px; }
    .ga-action-btn { flex-basis: 112px; min-width: 0; padding-inline: 6px; }
    .ga-key { display: none; }
  }
  @media (prefers-reduced-motion: reduce) {
    .ga-action-btn { transition: none; }
    .ga-action-btn:active { transform: none; }
  }
</style>
</head>
<body>
  <div id="ga-root" data-style-pack="${escapeHtmlAttr(effectivePack.id)}">
    <header id="ga-hud" aria-live="polite"></header>
    <main id="ga-stage" data-ga-world="true">
      <canvas id="ga-canvas" role="img" aria-label="${titleSafe}"></canvas>
      <div id="ga-overlay" hidden></div>
    </main>
    <div id="ga-cause" data-ga-feedback="true" role="status" hidden></div>
    <div id="ga-preview" data-ga-preview="idle" aria-live="polite"></div>
    <nav id="ga-dock" aria-label="World Actions"></nav>
  </div>
  <script>${GA_KERNEL_JS_SOURCE}</script>
  <script>${GA_RENDERERS_JS_SOURCE}</script>
  <script>window.__GA_BOOTSTRAP__(${payloadJson});</script>
</body>
</html>`;
}
