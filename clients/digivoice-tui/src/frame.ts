/**
 * Recorded-frame helpers for the digivoice terminal client (REF-2698).
 *
 * ADR D7: TUI previews are not live sockets in 1.0. Each TUI exports recorded
 * frames with OpenTUI `captureCharFrame()`, and the dashboard renders them as
 * text in Geist Mono. The record itself is declared once, in
 * `packages/tui-frame`, and shared with the other clients and the dashboard.
 * This module adds what is specific to this client: its source label, the
 * terminal size it records at and the crop that takes the main setup pane out
 * of a captured frame. It is pure: the renderer harness lives in
 * `capture.tsx`, so the crop is testable without a terminal.
 *
 * The frame is data. It is cropped and carried, never interpreted.
 */
import type { CroppedFrame } from "../../../packages/tui-frame/src/record.ts";

/** Which TUI a recorded frame came from. */
export const TUI_SOURCE = "digivoice-tui";

/** Terminal size the exporter records at. */
export const DEFAULT_FRAME_WIDTH = 100;
export const DEFAULT_FRAME_HEIGHT = 30;

/**
 * Below this height the app drops the wordmark and the credit footer, because
 * they cost more rows than the body can spare (a real 40x15 terminal). The
 * renderer and the crop both read this, so a frame recorded at that size crops
 * the pane it actually painted instead of assuming the full chrome.
 */
export const COMPACT_HEIGHT = 18;

export function isCompact(height: number): boolean {
  return height < COMPACT_HEIGHT;
}

/**
 * Rows above the setup body: the wordmark (`WORDMARK_ROWS` = 5) plus the
 * status strip (1); at compact height just the status strip.
 * Rows below the setup body: the status line, the key-hint line and the
 * two-row credit footer; at compact height the two lines only.
 */
export function chromeRows(height: number): { header: number; footer: number } {
  const chrome = isCompact(height) ? { header: 1, footer: 2 } : { header: 5 + 1, footer: 1 + 1 + 2 };
  // A terminal shorter than its own chrome has no body left to paint. Hand out
  // the rows that actually exist (header first), so callers size the body from
  // what is on the screen rather than from a floor the box cannot honour.
  if (chrome.header + chrome.footer <= height) return chrome;
  const header = Math.min(chrome.header, height);
  return { header, footer: height - header };
}

export const HEADER_ROWS = chromeRows(DEFAULT_FRAME_HEIGHT).header;
export const FOOTER_ROWS = chromeRows(DEFAULT_FRAME_HEIGHT).footer;

/** Columns the left setup menu (rail) occupies. Mirrors app.tsx. */
export function railColumns(width: number): number {
  return Math.min(34, Math.max(22, Math.floor(width * 0.3)));
}

export type CropOptions = {
  railCols?: number;
  headerRows?: number;
  footerRows?: number;
  /** Terminal height the frame was captured at; selects the chrome rows. */
  height?: number;
};

/**
 * Take the main setup pane out of a captured frame: drop the header band, the
 * left menu rail and the footer rule, then trim trailing blanks.
 */
export function cropMainPane(captured: string, options: CropOptions = {}): CroppedFrame {
  const railCols = options.railCols ?? railColumns(DEFAULT_FRAME_WIDTH);
  const chrome = chromeRows(options.height ?? DEFAULT_FRAME_HEIGHT);
  const headerRows = options.headerRows ?? chrome.header;
  const footerRows = options.footerRows ?? chrome.footer;

  const lines = captured.split("\n");
  if (lines.length > 0 && lines[lines.length - 1] === "") lines.pop();
  const bodyEnd = Math.max(headerRows, lines.length - footerRows);
  const body = lines.slice(headerRows, bodyEnd);

  const cropped = body.map((line) => line.slice(railCols).replace(/[ \t]+$/, ""));
  while (cropped.length > 0 && cropped[cropped.length - 1] === "") cropped.pop();

  const width = cropped.reduce((widest, line) => Math.max(widest, line.length), 0);
  if (cropped.length === 0 || width === 0) {
    throw new Error(
      `the main setup pane crop is empty (${width}x${cropped.length} columns and rows)`,
    );
  }
  return { frame: cropped.join("\n"), width, height: cropped.length };
}