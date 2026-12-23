import { useEffect, useRef, useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router";
import clsx from "clsx";
import { api, ApiError, bodyOf, settingsKey } from "../../app/api";
import { Button, Field, Textarea } from "../../ui";
import t from "../../locales/zh-CN.json";
import { FILE_TYPES, fetchSamplePages, linkTo, pageKeys, takeFile, takeSample, takeText, type PageSource } from "./api";
import "./onepage.css";

const copy = t.onepage;
const TEXT_ONLY_HELPS = new Set(["page_photo_heic", "material_text_unreadable", "material_pdf_locked", "material_damaged", "page_unreadable"]);

/** Whoever has put down a page has begun; the app does not ask them to set up anything first. */
export function useBegun() {
  const queries = useQueryClient();
  return async () => {
    const settings = queries.getQueryData<{ onboarding_completed_at?: string | null }>(settingsKey);
    if (settings?.onboarding_completed_at) return;
    queries.setQueryData(settingsKey, bodyOf(await api.PUT("/api/v2/settings", { body: { onboarding_completed: true } })));
  };
}

/** The one place for a page: drop it, choose it, photograph it or paste it. */
export function PageDrop({ compact = false, startWithText = false }: { compact?: boolean; startWithText?: boolean }) {
  const navigate = useNavigate();
  const begun = useBegun();
  const file = useRef<HTMLInputElement>(null);
  const camera = useRef<HTMLInputElement>(null);
  const [typing, setTyping] = useState(startWithText);
  const [text, setText] = useState("");
  const [over, setOver] = useState(false);
  const samples = useQuery({ queryKey: pageKeys.samples, queryFn: fetchSamplePages, enabled: !compact, staleTime: Infinity });

  const take = useMutation({
    mutationFn: async (work: () => Promise<PageSource>) => {
      const source = await work();
      await begun().catch(() => undefined);
      return source;
    },
    onSuccess: (source) => navigate(linkTo(source)),
  });
  const { mutate, isPending } = take;

  useEffect(() => {
    let depth = 0;
    const put = (files: FileList | null | undefined) => {
      const [first] = files ?? [];
      if (first && !isPending) mutate(() => takeFile(first));
      return Boolean(first);
    };
    const paste = (event: ClipboardEvent) => {
      const inField = event.target instanceof HTMLElement && event.target.closest("input, textarea, [contenteditable=true]");
      if (put(event.clipboardData?.files)) { event.preventDefault(); return; }
      const words = event.clipboardData?.getData("text/plain").trim();
      if (inField || !words) return;
      event.preventDefault();
      setText(words);
      setTyping(true);
    };
    const hasFiles = (event: DragEvent) => Boolean(event.dataTransfer?.types.includes("Files"));
    const enter = (event: DragEvent) => { if (hasFiles(event)) { event.preventDefault(); depth += 1; setOver(true); } };
    const move = (event: DragEvent) => { if (hasFiles(event)) event.preventDefault(); };
    const leave = (event: DragEvent) => { if (hasFiles(event) && (depth -= 1) <= 0) { depth = 0; setOver(false); } };
    const drop = (event: DragEvent) => {
      if (!hasFiles(event)) return;
      event.preventDefault();
      depth = 0;
      setOver(false);
      put(event.dataTransfer?.files);
    };
    const listeners = { paste, dragenter: enter, dragover: move, dragleave: leave, drop } as Record<string, (event: never) => void>;
    for (const [name, listener] of Object.entries(listeners)) window.addEventListener(name, listener as EventListener);
    return () => { for (const [name, listener] of Object.entries(listeners)) window.removeEventListener(name, listener as EventListener); };
  }, [mutate, isPending]);

  const chosen = (input: HTMLInputElement) => {
    const [first] = input.files ?? [];
    if (first) mutate(() => takeFile(first));
    input.value = "";
  };
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (text.trim()) mutate(() => takeText(text));
  };
  const code = take.error instanceof ApiError ? take.error.code : undefined;

  return (
    <div className={clsx("onepage-drop", compact && "is-compact")} data-over={over || undefined} data-testid="page-drop">
      <input ref={file} type="file" accept={FILE_TYPES} hidden data-testid="page-file" onChange={(event) => chosen(event.target)} />
      <input ref={camera} type="file" accept="image/jpeg,image/png,image/webp" capture="environment" hidden onChange={(event) => chosen(event.target)} />
      <div className="onepage-paper">
        {typing ? (
          <form onSubmit={submit}>
            <Field label={copy.textLabel}><Textarea
              value={text} maxLength={60_000} rows={compact ? 4 : 7} autoFocus
              data-testid="page-text" onChange={(event) => setText(event.target.value)}
            /></Field>
            <div className="onepage-row">
              <Button type="submit" variant="primary" size="lg" pending={isPending} disabled={!text.trim()}>{copy.textDone}</Button>
              <Button type="button" variant="ghost" onClick={() => { setTyping(false); take.reset(); }}>{copy.textBack}</Button>
            </div>
          </form>
        ) : (
          <>
            <p className="onepage-call" aria-live="polite">
              {isPending ? copy.taking : over ? copy.dropActive : (
                <><span className="onepage-by-mouse">{compact ? copy.dropShort : copy.drop}</span><span className="onepage-by-touch">{copy.dropTouch}</span></>
              )}
            </p>
            <p className="onepage-kinds">{copy.kinds}</p>
            <div className="onepage-row">
              <Button className="onepage-camera" variant="primary" size="lg" disabled={isPending} onClick={() => camera.current?.click()}>{copy.takePhoto}</Button>
              <Button className="onepage-choose" variant="primary" size="lg" pending={isPending} onClick={() => file.current?.click()}>{copy.choose}</Button>
              <Button variant="ghost" size="lg" disabled={isPending} onClick={() => { setTyping(true); take.reset(); }}>{copy.pasteText}</Button>
            </div>
          </>
        )}
        {take.isError ? (
          <p role="alert" className="onepage-problem">
            {take.error.message}
            {!typing && code && TEXT_ONLY_HELPS.has(code) ? (
              <button type="button" onClick={() => { setTyping(true); take.reset(); }}>{copy.pasteInstead}</button>
            ) : null}
          </p>
        ) : null}
      </div>
      {samples.data?.length ? (
        <div className="onepage-samples">
          <span>{copy.samplesLead}</span>
          {samples.data.map(({ name, subject, title }) => (
            <button key={name} type="button" disabled={isPending} data-testid={`sample-${name}`} onClick={() => mutate(() => takeSample(name))}>
              <small>{subject}</small>{title}
            </button>
          ))}
        </div>
      ) : null}
    </div>
  );
}
