import { boardLines, dollarFormulas, wholeFormula } from "./lines";
import { parseMinigameSpec } from "./minigame-validation";
import { parseSketch, sketchNotes } from "./sketch-draw";
import type { Block } from "./types";
import { parseSlideSpec } from "./validation";

export function boardMarkdown(blocks: readonly Block[]): string {
  const fence = (content: string, language = "") => {
    const longest = Math.max(2, ...Array.from(content.matchAll(/`+/g), (match) => match[0].length));
    const ticks = "`".repeat(longest + 1);
    return `${ticks}${language}\n${content.trimEnd()}\n${ticks}`;
  };
  return blocks.map(({ type, content, title }) => {
    if (type === "minigame") {
      const mg = parseMinigameSpec(content);
      if (mg) {
        return [`### [Interactive] ${mg.title}`, mg.prompt].filter(Boolean).join("\n\n");
      }
    }
    if (type === "slide") {
      const spec = parseSlideSpec(content);
      if (spec) {
        const lines = [`### [${spec.slide_no}/${spec.total_slides}] ${spec.title}`];
        if (spec.subtitle) lines.push(`_${spec.subtitle}_`);
        for (const bullet of spec.bullets) {
          lines.push(`${"  ".repeat(bullet.level)}- ${bullet.text}`);
        }
        for (const tbl of spec.tables) lines.push(tbl);
        for (const tk of spec.takeaways) lines.push(`> **Key**: ${tk}`);
        return lines.join("\n\n");
      }
    }
    const before = title ? `### ${title}\n\n` : "";
    if (type === "sketch") {
      const spec = parseSketch(content);
      if (spec) return [`${before}${spec.alt}`.trim(), ...sketchNotes(spec).map((note, index) => `${index + 1}. ${note}`)].filter(Boolean).join("\n");
    }
    if (["code", "plot", "image", "diagram"].includes(type)) {
      const language = type === "diagram" ? "mermaid" : ["plot", "image"].includes(type) ? "json" : "";
      return before + fence(content, language);
    }
    if (type === "math" || type === "steps") {
      return before + boardLines(content).map(({ text }) => {
        const formula = wholeFormula(text);
        return formula === null ? dollarFormulas(text) : `$$\n${formula}\n$$`;
      }).join("\n\n");
    }
    return before + content;
  }).join("\n\n") + "\n";
}
