import { describe, expect, it } from "vitest";
import { mapWarning } from "../src/features/courses/map-warnings";

describe("what a reading of the files had to leave out", () => {
  it("names the pages that could not be read, neighbours together", () => {
    const text = mapWarning("pages_not_read", {
      pages_not_read: [
        { material_id: "a", title: "Mechanics", pages: [14, 12, 13, 20] },
        { material_id: "b", title: "Notes", pages: [3] },
      ],
    });
    expect(text).toContain("Mechanics");
    expect(text).toContain("12–14、20");
    expect(text).toContain("Notes");
  });

  it("names the papers and stays short if no place is known", () => {
    const named = mapWarning("papers_not_read", { papers_not_read: [{ material_id: "a", title: "Final 2025" }] });
    const unnamed = mapWarning("papers_not_read", null);
    expect(named).toBe(`${unnamed}${named.slice(unnamed.length)}`);
    expect(named).toContain("Final 2025");
    expect(unnamed).not.toContain("{places}");
  });

  it("shows an unknown code as it is", () => {
    expect(mapWarning("something_new", null)).toBe("something_new");
  });
});
