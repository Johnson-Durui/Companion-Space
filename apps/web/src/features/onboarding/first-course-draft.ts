// Only keep an unfinished form in this tab. Lesson materials and credentials never enter it.
export type FirstCourseDraft = {
  id: string;
  track: string;
  subject: string;
  date: string;
  name: string;
  goal: string;
  task: "materials" | "solve";
};

const key = "companion.first-course-draft";

export function readFirstCourseDraft(): FirstCourseDraft | null {
  try {
    const draft = JSON.parse(sessionStorage.getItem(key) ?? "null");
    if (!draft || !/^[\da-f]{8}(?:-[\da-f]{4}){3}-[\da-f]{12}$/i.test(draft.id)) return null;
    if (!["track", "subject", "date", "name", "goal"].every((field) => typeof draft[field] === "string")) return null;
    return draft.task === "materials" || draft.task === "solve" ? draft : null;
  } catch {
    return null;
  }
}

export function persistFirstCourseDraft(draft: FirstCourseDraft | null) {
  try {
    if (draft) sessionStorage.setItem(key, JSON.stringify(draft));
    else sessionStorage.removeItem(key);
  } catch {
    // Tab storage is optional. The mounted form still keeps the retry token in memory.
  }
}

export function newDraftId(): string {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  const hex = Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
  return [hex.slice(0, 8), hex.slice(8, 12), hex.slice(12, 16), hex.slice(16, 20), hex.slice(20)].join("-");
}
