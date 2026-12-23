import t from "../locales/zh-CN.json";

const copy = t.answerReading;

/** Why an answer could not be marked, and what the question asks for. The server sends codes, never sentences. */
export interface AnswerReading {
  reason?: string | null;
  expected?: { kind?: string; unit?: string | null } | null;
}

function text(table: Record<string, string>, key?: string | null): string {
  return key && Object.hasOwn(table, key) ? table[key]! : "";
}

/** The hint that stands next to an answer, or nothing when the answer could be read. */
export function explainReading(reading?: AnswerReading | null): string {
  if (!reading?.reason) return "";
  const unit = reading.expected?.unit;
  const expected =
    reading.reason === "unjudged"
      ? ""
      : unit
        ? copy.expected.numberWithUnit.replace("{unit}", unit)
        : text(copy.expected, reading.expected?.kind);
  return `${text(copy.reasons, reading.reason) || copy.reasons.not_readable}${expected}`;
}
