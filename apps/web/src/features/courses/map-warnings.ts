import t from "../../locales/zh-CN.json";
import type { CourseBrief } from "./types";

function pageRanges(pages: number[]): string {
  const ranges: Array<[number, number]> = [];
  for (const page of [...pages].sort((left, right) => left - right)) {
    const last = ranges[ranges.length - 1];
    if (last && page <= last[1] + 1) last[1] = page;
    else ranges.push([page, page]);
  }
  return ranges.map(([first, last]) => (first === last ? String(first) : `${first}–${last}`)).join("、");
}

/** What a reading of the files had to leave out, with the places if they are known. */
export function mapWarning(code: string, brief: CourseBrief | null | undefined): string {
  const text = t.courses.warnings[code as keyof typeof t.courses.warnings] ?? code;
  const places =
    code === "pages_not_read"
      ? brief?.pages_not_read?.map((place) =>
          t.courses.warningPages.replace("{title}", place.title ?? "").replace("{pages}", pageRanges(place.pages)),
        )
      : code === "papers_not_read"
        ? brief?.papers_not_read?.flatMap((paper) => paper.title ?? [])
        : undefined;
  return places?.length ? `${text}${t.courses.warningPlaces.replace("{places}", places.join("；"))}` : text;
}
