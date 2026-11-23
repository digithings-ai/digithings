"use client";

import type { ReactNode } from "react";
import { useSyncExternalStore } from "react";
import { MarkdownPane } from "@/components/md-view";
import {
  getMarkdownView,
  getMarkdownViewServer,
  subscribeMarkdownView,
} from "@/components/md-store";

/**
 * The page body plus its markdown twin. `html` is the normal rendering; in
 * `md` the page stays mounted but hidden and the pane takes the viewport.
 */
export function PageShell({ children }: { children: ReactNode }) {
  const view = useSyncExternalStore(subscribeMarkdownView, getMarkdownView, getMarkdownViewServer);
  const isMarkdown = view === "md";

  return (
    <>
      <div id="main" hidden={isMarkdown}>
        {children}
      </div>
      <MarkdownPane />
    </>
  );
}
