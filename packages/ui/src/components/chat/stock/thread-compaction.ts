"use client";

import { useCallback, useEffect, useRef, useState } from "react";

// Long enough for the progress step to be seen; the cut itself is instant.
const COMPACTION_PROGRESS_MS = 700;

/** Keep the on-screen transcript and send only turns after its latest divider. */
export function useThreadCompaction(enabled: boolean | undefined) {
  const committed = useRef<ReadonlySet<string>>(new Set());
  const [dividers, setDividers] = useState(committed.current);
  const [compactingAfter, setCompactingAfter] = useState<string>();
  const pending = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);

  useEffect(() => () => clearTimeout(pending.current), []);

  const compact = useCallback((getAnchor: () => string | undefined) => {
    if (!enabled || pending.current !== undefined) return;
    const anchor = getAnchor();
    if (!anchor || committed.current.has(anchor)) return;

    setCompactingAfter(anchor);
    pending.current = setTimeout(() => {
      pending.current = undefined;
      setCompactingAfter(undefined);
      if (getAnchor() !== anchor) return;
      const next = new Set(committed.current).add(anchor);
      committed.current = next;
      setDividers(next);
    }, COMPACTION_PROGRESS_MS);
  }, [enabled]);

  const requestMessages = useCallback(<T extends { id: string; role: string }>(messages: T[]): T[] => {
    if (!enabled || !committed.current.size) return messages;
    let divider = messages.length - 1;
    while (divider >= 0 && !committed.current.has(messages[divider]!.id)) divider--;
    if (divider < 0) return messages;
    // A regenerate or edit can leave only the old turn in this request.
    const next = messages.slice(divider + 1);
    return next[0]?.role === "user" ? next : messages;
  }, [enabled]);
  return { compact, compactingAfter, dividers, requestMessages };
}
