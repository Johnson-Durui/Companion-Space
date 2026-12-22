import katex from "katex";
import "katex/dist/katex.min.css";
import Markdown from "react-markdown";
import rehypeKatex from "rehype-katex";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import { useMemo } from "react";
import { dollarFormulas } from "./lines";
import styles from "./board.module.css";

export function MathBlock({ expression, display = true }: { expression: string; display?: boolean }) {
  const rendered = useMemo(() => {
    try {
      return { html: katex.renderToString(expression.slice(0, 4000), {
        displayMode: display, throwOnError: true, trust: false, maxExpand: 128, maxSize: 20, strict: "ignore",
      }) };
    } catch { return { html: "", error: true }; }
  }, [display, expression]);
  if (rendered.error) return <code className={styles.formulaSource}>{expression}</code>;
  return <span className={display ? styles.math : undefined} dangerouslySetInnerHTML={{ __html: rendered.html }} />;
}

// A picture address in the text comes from a model or a document. Loading it would tell a stranger who reads here.
function Picture({ src, alt }: { src?: unknown; alt?: string }) {
  return typeof src === "string" && /^\/(?!\/)/.test(src) ? <img src={src} alt={alt ?? ""} loading="lazy" /> : alt;
}

export function LessonText({ source }: { source: string }) {
  return <Markdown components={{ img: Picture }} remarkPlugins={[remarkGfm, remarkMath]} rehypePlugins={[[rehypeKatex, {
    throwOnError: false, trust: false, strict: "ignore", maxExpand: 128, maxSize: 20,
  }]]}>{dollarFormulas(source)}</Markdown>;
}
