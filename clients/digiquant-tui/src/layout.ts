/**
 * Narrow-terminal layout choice for the desk.
 *
 * The rail's smallest step is 24 columns and a desk pane needs roughly 40 to
 * show a body, so below 64 columns rail + desk + panes cannot all be legible.
 * The 40-column braille mark has the same problem in the header: it crowds out
 * the desk name and the path. Below the threshold both degrade on purpose —
 * a text brand in the header and a one-line page selector instead of the rail —
 * so the panes get the whole width rather than about seven columns.
 */

export const NARROW_WIDTH = 64;

/** True when the terminal is too narrow for the wide rail and braille mark. */
export function narrowLayout(width: number): boolean {
  return Number.isFinite(width) && width > 0 && width < NARROW_WIDTH;
}
