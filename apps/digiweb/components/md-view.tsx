"use client";

import { usePathname } from "next/navigation";
import { useSyncExternalStore } from "react";
import { markdownFor } from "@/lib/markdown";
import {
  getMarkdownView,
  getMarkdownViewServer,
  subscribeMarkdownView,
} from "@/components/md-store";

/**
 * The slider's `md` state: the current page rendered as its markdown twin,
 * read-only mono text in a surface frame. The page below stays mounted and
 * hidden so flipping back costs nothing.
 */
export function MarkdownPane() {
  const view = useSyncExternalStore(subscribeMarkdownView, getMarkdownView, getMarkdownViewServer);
  const pathname = usePathname();
  const doc = markdownFor(pathname);

  if (view !== "md" || !doc) return null;

  const name = doc.file.replace(/^\//, "");
  const bytes = new TextEncoder().encode(doc.body).length;

  return (
    <main className="md-page" id="md-page">
      <p className="kicker">{"// markdown twin"}</p>
      <div className="md-frame">
        <div className="md-head">
          <span>
            {name} · {(bytes / 1000).toFixed(1)} kB
          </span>
          <a href={doc.file}>raw ↗</a>
        </div>
        <pre>{doc.body}</pre>
      </div>
    </main>
  );
}
