// @vitest-environment happy-dom
import { describe, expect, it } from "vitest";
import { explainReading } from "../src/app/answer-reading";
import { publicMessage } from "../src/app/api";
import { isLessonItem } from "../src/features/plan/item-kind";
import t from "../src/locales/zh-CN.json";

describe("What the page says next to an answer", () => {
  it("names the problem and what the question asks for", () => {
    const hint = explainReading({ reason: "not_number", expected: { kind: "number", unit: "m/s" } });
    expect(hint).toContain(t.answerReading.reasons.not_number);
    expect(hint).toContain("m/s");
    expect(explainReading({ reason: "option", expected: { kind: "option" } })).toContain(t.answerReading.expected.option);
  });

  it("stays silent when the answer could be read", () => {
    expect(explainReading(null)).toBe("");
    expect(explainReading({ reason: null, expected: { kind: "number", unit: null } })).toBe("");
  });

  it("does not ask for another answer when nobody could judge this one", () => {
    expect(explainReading({ reason: "unjudged", expected: { kind: "text", unit: null } })).toBe(t.answerReading.reasons.unjudged);
  });

  it("uses the same words for an error of the server, and the general ones without details", () => {
    const error = { code: "invalid_answer", message: "x", reason: "calculation", expected: { kind: "number", unit: null } };
    expect(publicMessage(error)).toBe(explainReading(error));
    expect(publicMessage({ code: "invalid_answer", message: "x" })).toBe(t.errors.invalid_answer);
  });

  it("opens the short classes of the last days like every class", () => {
    expect(["lesson", "review"].every(isLessonItem)).toBe(true);
    expect(["practice", "mock"].some(isLessonItem)).toBe(false);
  });
});
