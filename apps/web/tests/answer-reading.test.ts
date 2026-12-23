// @vitest-environment happy-dom
import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import { describe, expect, it, vi } from "vitest";
import { explainReading } from "../src/app/answer-reading";
import { classroomErrorMessage, publicMessage } from "../src/app/api";
import { AnswerTray } from "../src/features/classroom/answer-tray";
import { isLessonItem, planItemDisplayTitle } from "../src/features/plan/item-kind";
import t from "../src/locales/zh-CN.json";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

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
    const hint = explainReading({ reason: "unjudged", expected: { kind: "text", unit: null } });
    expect(hint).toBe(t.answerReading.reasons.unjudged);
    expect(hint).not.toContain(t.answerReading.expected.text);
  });

  it("uses the same words for an error of the server, including classroom socket invalid_answer", () => {
    const error = { code: "invalid_answer", message: "x", reason: "calculation", expected: { kind: "number", unit: "m/s" } };
    expect(publicMessage(error)).toBe(explainReading(error));
    expect(classroomErrorMessage(error)).toBe(explainReading(error));
    const unjudged = { code: "invalid_answer", recoverable: true, reason: "unjudged", expected: { kind: "text", unit: null } };
    expect(classroomErrorMessage(unjudged)).toBe(t.answerReading.reasons.unjudged);
    expect(publicMessage({ code: "invalid_answer", message: "x" })).toBe(t.errors.invalid_answer);
    expect(classroomErrorMessage({ code: "invalid_answer", message: "x" })).toBe(t.errors.invalid_answer);
  });

  it("shows explainReading inside the classroom AnswerTray while keeping the question open", () => {
    const host = document.createElement("div");
    document.body.appendChild(host);
    const root = createRoot(host);
    const hint = explainReading({ reason: "unjudged", expected: { kind: "text", unit: null } });
    try {
      act(() => {
        root.render(
          createElement(AnswerTray, {
            ask: {
              kind: "item",
              purpose: "check",
              item_id: "q1",
              widget: { type: "short", stem: "Which organelle releases energy?", options: [] },
            },
            phase: "awaiting",
            readingHint: hint,
            onActivity: vi.fn(),
            onSubmit: vi.fn(),
            onAck: vi.fn(),
            onQuick: vi.fn(),
            onFocusComposer: vi.fn(),
          }),
        );
      });
      expect(host.querySelector('[data-testid="answer-reading-hint"]')?.textContent).toBe(
        t.answerReading.reasons.unjudged,
      );
      expect(host.querySelector("textarea")?.hasAttribute("disabled")).toBe(false);
    } finally {
      act(() => root.unmount());
      host.remove();
    }
  });

  it("opens the short classes of the last days like every class and translates Practice exam", () => {
    expect(["lesson", "review"].every(isLessonItem)).toBe(true);
    expect(["practice", "mock"].some(isLessonItem)).toBe(false);
    expect(planItemDisplayTitle({ kind: "practice", title: "Practice" })).toBe(t.practice.practice);
    expect(planItemDisplayTitle({ kind: "mock", title: "Mock exam" })).toBe(t.practice.mock);
    expect(planItemDisplayTitle({ kind: "mock", title: "Practice exam" })).toBe(t.practice.mock);
    expect(planItemDisplayTitle({ kind: "mock", title: "2025 真题卷" })).toBe("2025 真题卷");
  });
});
