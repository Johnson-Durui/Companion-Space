import { useCallback, useEffect, useRef, useState } from "react";
import { copyText } from "@companion-space/board/clipboard";
import t from "../locales/zh-CN.json";
import { toast } from "./toast";

/**
 * A copy button that never claims a success it did not have. `copied` names what is on the clipboard
 * for two seconds; when the browser refuses, a message says so and nothing else changes.
 */
export function useCopy(visibleMs = 2000) {
  const [copied, setCopied] = useState<string | null>(null);
  const timer = useRef<number | null>(null);

  const forget = useCallback(() => {
    if (timer.current !== null) window.clearTimeout(timer.current);
    timer.current = null;
  }, []);
  useEffect(() => forget, [forget]);

  const copy = useCallback(async (text: string, id: string = text) => {
    forget();
    if (!(await copyText(text))) {
      setCopied(null);
      toast.error(t.common.copyFailed);
      return false;
    }
    setCopied(id);
    timer.current = window.setTimeout(() => setCopied(null), visibleMs);
    return true;
  }, [forget, visibleMs]);

  return { copied, copy };
}
