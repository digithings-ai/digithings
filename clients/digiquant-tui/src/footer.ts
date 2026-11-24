/**
 * The desk's bottom hint row.
 *
 * The row carries two things: a rule and, on the next line, the key hints plus
 * some live detail (the current path, a selection's geometry, a transient note).
 * The detail is redundant — the header already names the page — and the tail of
 * the hint list is less useful than its head, so width pressure drops whole
 * segments from the right. `q quit` is pinned: once a hint row exists, quitting
 * must still be discoverable at every size.
 */

export const FOOTER_SEP = "   ";

/**
 * One row of at most `width` cells. Segments keep their order; the rightmost
 * unpinned segment is dropped until the row fits. A row of pinned segments that
 * still cannot fit is clipped from the right as a last resort.
 */
export function fitFooter(
  width: number,
  segments: readonly string[],
  pinned: readonly string[] = [],
): string {
  const room = Math.max(0, Math.floor(width));
  const keep = new Set(pinned);
  let chosen = segments.map((_, index) => index);

  while (chosen.length) {
    const line = chosen.map((index) => segments[index]).join(FOOTER_SEP);
    if (line.length <= room) return line;
    const droppable = chosen.filter((index) => !keep.has(segments[index]!));
    if (!droppable.length) break;
    chosen = chosen.filter((index) => index !== droppable[droppable.length - 1]);
  }

  const survivors = chosen.map((index) => segments[index]!).join(FOOTER_SEP);
  if (survivors.length <= room) return survivors;
  const last = segments[segments.length - 1] ?? "";
  return last.slice(0, room);
}
