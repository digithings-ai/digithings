/**
 * html | md view state for the top-bar slider.
 *
 * The same pattern as `livery-store`: a module-level store read through
 * `useSyncExternalStore`, so the slider, the markdown pane and the page shell
 * agree without a provider. The server snapshot is always `html` — markdown is
 * a client-side flip, and every page still ships its `.md` file for agents.
 */

export type MarkdownView = "html" | "md";

let view: MarkdownView = "html";

const listeners = new Set<() => void>();

export function subscribeMarkdownView(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

export function getMarkdownView(): MarkdownView {
  return view;
}

export function getMarkdownViewServer(): MarkdownView {
  return "html";
}

export function setMarkdownView(next: MarkdownView): void {
  if (view === next) return;
  view = next;
  for (const listener of listeners) listener();
}
