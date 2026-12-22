/** One line of the board as the tutor counts it. */
export type BoardLine = {
  /** Counted from 1 over the lines that are not blank. */
  number: number;
  /** A formula written over several lines is one unit: the number of its last line. */
  last: number;
  text: string;
  /** How far a list item is set in. */
  indent: number;
};

const MOST_LINES_IN_ONE_FORMULA = 40;

function count(text: string, pattern: RegExp): number {
  return text.match(pattern)?.length ?? 0;
}

function formulaStillOpen(text: string): boolean {
  return count(text, /\\begin\{/g) > count(text, /\\end\{/g)
    || count(text, /\\\[/g) > count(text, /\\\]/g)
    || count(text, /(?<!\\)\$\$/g) % 2 === 1;
}

/** Split board text into lines without cutting through a formula that spans several of them. */
export function boardLines(content: string): BoardLine[] {
  const source = content.split("\n").filter((line) => line.trim().length > 0);
  const lines: BoardLine[] = [];
  for (let start = 0; start < source.length; start += 1) {
    let end = start;
    let text = source[start]!;
    while (formulaStillOpen(text) && end + 1 < source.length && end - start < MOST_LINES_IN_ONE_FORMULA) {
      end += 1;
      text += `\n${source[end]!}`;
    }
    // A delimiter that is never closed must not swallow the rest of the block.
    if (formulaStillOpen(text)) {
      end = start;
      text = source[start]!;
    }
    const lead = /^[ \t]*/.exec(text)![0].replaceAll("\t", "    ").length;
    lines.push({ number: start + 1, last: end + 1, text: text.trim(), indent: Math.min(4, Math.floor(lead / 2)) });
    start = end;
  }
  return lines;
}

/** Formulas in backslash brackets, written with the dollar signs that the Markdown reader knows. */
export function dollarFormulas(text: string): string {
  return text
    .replace(/\\\[([\s\S]*?)\\\]/g, (_, formula: string) => `$$${formula.trim()}$$`)
    .replace(/\\\(([\s\S]*?)\\\)/g, (_, formula: string) => `$${formula.trim()}$`);
}

/** The formula of a line, or null when the line is words with formulas in them. */
export function wholeFormula(text: string): string | null {
  const line = dollarFormulas(text).trim();
  const inner = /^\$\$([\s\S]*)\$\$$/.exec(line)?.[1] ?? /^\$([\s\S]*)\$$/.exec(line)?.[1] ?? line;
  return /(?<!\\)\$/.test(inner) ? null : inner.trim();
}
