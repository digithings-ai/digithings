/**
 * Header layout choice for the devkit TUI.
 *
 * The braille wordmark is 35 columns wide. Once a terminal is too narrow to
 * show it beside the `devkit` label, service URL and status, those three run
 * together into an unreadable stripe (the status disappears entirely). The
 * renderer paints cells only — it has no accessibility-label API — so the
 * plain-text brand here is also the brand's screen-reader / text-dump
 * alternative: "digichat" is spelled out, not encoded as braille.
 */

export const BRAND_TEXT = "digichat devkit";
const SHORT_BRAND = "devkit";

/**
 * Whether the wide lockup (mark + label + URL + status) fits on one line.
 * Columns: mark, its 1-left/2-right padding, label, two gaps, URL, two gaps,
 * the status itself and the caret that follows it while it types out. The
 * status is measured, not assumed — `configs unreachable at …` is far wider
 * than `configs 404`, and a fixed estimate collides in exactly the band of
 * widths this fallback exists for.
 */
export function headerFits(width: number, api: string, markCols: number, status: string): boolean {
  return width >= markCols + 3 + SHORT_BRAND.length + 2 + api.length + 2 + status.length + 1;
}

export type NarrowHeader = { brand: string; detail: string };

function clip(text: string, width: number): string {
  if (text.length <= width) return text;
  if (width <= 1) return "…";
  return `${text.slice(0, width - 1)}…`;
}

/**
 * Two rows for the degraded header, within the same height as the mark: the
 * brand, then URL + status. The URL is clipped first so the status — the one
 * live signal — is never pushed off the edge. `width` includes a 1-column left
 * pad supplied by the caller.
 */
export function narrowHeader(api: string, status: string, width: number): NarrowHeader {
  const room = Math.max(0, width - 1);
  const statusRoom = Math.min(status.length, room);
  const urlRoom = Math.max(0, room - statusRoom - (statusRoom ? 2 : 0));
  const url = clip(api, urlRoom);
  return {
    brand: clip(BRAND_TEXT, room),
    detail: `${url}${url && statusRoom ? "  " : ""}${status.slice(0, statusRoom)}`,
  };
}
