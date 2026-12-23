import { browserApiFetch } from "@companion-space/api-client";
import type { components } from "@companion-space/api-client/schema";
import { ApiError, errorCodeOf, publicMessage } from "../../app/api";
import t from "../../locales/zh-CN.json";

export type PageSource = components["schemas"]["PageSourceView"];
export type PageView = components["schemas"]["PageView"];
export type PageLesson = components["schemas"]["PageLessonView"];
export type PageDesk = components["schemas"]["PageDeskView"];
export type SamplePage = components["schemas"]["SamplePageView"];
export type Region = [number, number, number, number];

export const FILE_TYPES = ".pdf,.pptx,.docx,.md,.txt,.jpg,.jpeg,.png,.webp";

export const pageKeys = {
  desk: ["page-lessons"] as const,
  samples: ["page-samples"] as const,
  page: (materialId: string, pageNo: number) => ["page-lessons", "page", materialId, pageNo] as const,
};

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers);
  if (init?.body && !(init.body instanceof FormData)) headers.set("Content-Type", "application/json");
  const response = await browserApiFetch(`/api/v2${path}`, { ...init, headers });
  const body = response.status === 204 ? undefined : await response.json().catch(() => undefined);
  if (!response.ok) throw new ApiError(publicMessage(body) ?? t.common.error, response.status, errorCodeOf(body) ?? undefined);
  return body as T;
}

const post = <T>(path: string, body?: unknown) => request<T>(path, {
  method: "POST", body: body instanceof FormData ? body : JSON.stringify(body ?? {}),
});

export function takeFile(file: File) {
  const form = new FormData();
  form.append("file", file, file.name || "page.png");
  return post<PageSource>("/pages", form);
}
export const takeText = (text: string) => post<PageSource>("/pages/text", { text });
export const takeSample = (name: string) => post<PageSource>(`/pages/samples/${encodeURIComponent(name)}`);
export const fetchSamplePages = () => request<SamplePage[]>("/pages/samples");

export const fetchPage = (materialId: string, pageNo: number) => request<PageView>(`/pages/${encodeURIComponent(materialId)}/${pageNo}`);
export const pictureOf = (materialId: string, pageNo: number, size: "small" | "full") =>
  `/api/v2/pages/${encodeURIComponent(materialId)}/${pageNo}/picture?size=${size}`;

export const startPageLesson = (materialId: string, pageNo: number, wish: {
  question: string; passages: number[]; region: Region | null; character_id: string | null;
}) => post<PageLesson>(`/pages/${encodeURIComponent(materialId)}/${pageNo}/lesson`, wish);
export const fetchPageLesson = (id: string) => request<PageLesson>(`/page-lessons/${encodeURIComponent(id)}`);
export const fetchPageDesk = () => request<PageDesk>("/page-lessons");
export const courseFromPage = (id: string) => post<{ id: string }>(`/page-lessons/${encodeURIComponent(id)}/course`);

export const linkTo = (source: PageSource) => `/page/${source.material_id}${source.page_count > 1 ? "" : "/1"}`;
