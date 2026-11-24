/**
 * The shipped digivoice TUI frame exporter (REF-2698).
 *
 * ADR D7 ("Dashboard previews"): the dashboard preview of a TUI is a recorded
 * frame, not a live socket. This renders the real client through the OpenTUI
 * test harness, captures the characters the client painted and records the
 * setup pane.
 *
 * The frame is recorded against the fixture CLI (src/fixture-cli.ts), never
 * against a live backend: a recorded frame must be the same on every run.
 *
 * The client resolves its CLI prefix when its module is evaluated (src/read.ts),
 * so `DIGIVOICE_BIN` has to be in the environment before that import.
 */
import { act } from "react";
import { testRender } from "@opentui/react/test-utils";

import { makeRecordedFrame, type RecordedFrame } from "../../../packages/tui-frame/src/record.ts";
import {
  cropMainPane,
  railColumns,
  DEFAULT_FRAME_HEIGHT,
  DEFAULT_FRAME_WIDTH,
  TUI_SOURCE,
} from "./frame";
import { FIXTURE_CLI } from "./fixture-api";

// A recorded frame must not depend on animation timing.
process.env.DIGI_REDUCED_MOTION = "1";

/** The pane the exporter records: the setup screen. */
export const DEFAULT_PATH = "/setup";

/** The header the setup pane paints; the crop proves it is the right screen. */
const PANE_MARK = "DigiVoice";

/**
 * Text the home card paints only after the fixture CLI has answered: the data
 * directory. The card prints `data: —` until `readSetup()` resolves, so this
 * mark cannot be satisfied by the placeholder.
 *
 * `PANE_MARK` alone cannot prove that: the card header paints `DigiVoice`
 * whether or not the CLI answered, so on its own it proves which screen was
 * cropped, not that the screen has data. That was the guard's defect — a
 * placeholder frame passed it.
 *
 * The mark is short on purpose. `cardLines` clips a body line to `pane - 4`
 * columns and ends an elided line with `…` (`chrome.ts:20-25`), and the main pane
 * at a 40-column terminal is 14 columns (`app.tsx:314-315`), so the body holds 10
 * columns and the line reads `data: /tm…`. A 10-column mark would be the limit
 * there; this one leaves room.
 */
export const LOADED_MARK = "data: /";

/** Columns the setup card has for a body line at this terminal width. */
function cardBodyColumns(width: number): number {
  const rail = railColumns(width);
  const pane = Math.max(8, width - rail - 4);
  return pane - 4;
}

/**
 * Narrowest terminal whose setup card can show both marks: below it the card
 * body clips the marks away and the capture would fail after the full poll with
 * a message blaming the fixture CLI, which is not what went wrong.
 */
export const MIN_FRAME_WIDTH = (() => {
  // Both marks open a longer line (`DigiVoice · local speech config`,
  // `data: /tmp/…`), and `clip` keeps `width - 1` characters before the `…`, so a
  // mark needs one column more than its own length.
  const need = Math.max(PANE_MARK.length, LOADED_MARK.length) + 1;
  let width = 1;
  while (cardBodyColumns(width) < need) width += 1;
  return width;
})();

/** How many settle passes to give the fixture CLI's answer before the capture gives up. */
const SETTLE_ATTEMPTS = 200;

/** How long to wait between settle passes. */
const SETTLE_DELAY_MS = 50;

type Setup = Awaited<ReturnType<typeof testRender>>;

/** A frame source the settle wait can poll. */
export type FrameSource = {
  /** The characters currently on the screen. */
  capture: () => string;
  /** Let the app take another pass and repaint. */
  refresh: () => Promise<void>;
};

/**
 * Wait for the fixture CLI's answer to reach the screen, then hand back the frame.
 *
 * The app paints a "not reachable" line while `setup` is still null, so a capture
 * taken too early records an error screen. The wait is a poll, not a fixed sleep:
 * a fixed 500 ms wait passed alone and recorded the error screen in the local-ci
 * pool, where six steps share the host and the CLI's answer lands later.
 *
 * The poll waits for `LOADED_MARK` rather than for that error line to disappear.
 * At a 40-column terminal the phrase is not on the screen to wait on: the
 * placeholder's only copy of it is inside the card's `settings:` line, which
 * `cardLines` clips to `pane - 4` (10 columns, so `settings:…`), and the chyron
 * clips to `pane` (14, so `  digivoice C…`). A predicate searching for the
 * phrase therefore returned on its first pass at exactly the size a narrow
 * preview records. The loaded mark is short enough to survive the same clip.
 *
 * The source is injected so the wait itself is testable without a child process.
 */
export async function waitForSetupFrame(
  source: FrameSource,
  options: { attempts?: number; delayMs?: number } = {},
): Promise<string> {
  const attempts = options.attempts ?? SETTLE_ATTEMPTS;
  const delayMs = options.delayMs ?? SETTLE_DELAY_MS;
  let frame = source.capture();
  for (let attempt = 0; attempt < attempts && !frame.includes(LOADED_MARK); attempt += 1) {
    await new Promise((resolve) => setTimeout(resolve, delayMs));
    await source.refresh();
    frame = source.capture();
  }
  if (!frame.includes(LOADED_MARK)) {
    throw new Error(
      `the digivoice setup did not load from the fixture CLI after ${attempts} settle passes`,
    );
  }
  return frame;
}

/** Poll a rendered app until its first read has landed. */
async function settledFrame(setup: Setup): Promise<string> {
  await setup.flush();
  return waitForSetupFrame({
    capture: () => setup.captureCharFrame(),
    refresh: () =>
      act(async () => {
        await setup.flush();
        await setup.renderOnce();
      }),
  });
}

/**
 * Render the client, wait for the fixture CLI to answer and record the setup
 * pane.
 */
export async function captureSetupPane(options?: {
  width?: number;
  height?: number;
  capturedAt?: string;
}): Promise<RecordedFrame> {
  const width = options?.width ?? DEFAULT_FRAME_WIDTH;
  const height = options?.height ?? DEFAULT_FRAME_HEIGHT;
  const capturedAt = options?.capturedAt ?? new Date().toISOString();
  // Fail before rendering: at a width whose card body cannot hold the marks the
  // capture would poll for 10 s and then blame the fixture CLI for a frame that
  // could never prove anything.
  const body = cardBodyColumns(width);
  if (body < Math.max(PANE_MARK.length, LOADED_MARK.length) + 1) {
    throw new Error(
      `a ${width}-column frame leaves ${body} columns for the setup card body, too few to ` +
        `show the pane and the CLI's answer; the narrowest recordable frame is ` +
        `${MIN_FRAME_WIDTH} columns`,
    );
  }
  const previousBin = process.env.DIGIVOICE_BIN;
  // The client resolves its CLI prefix when its module is evaluated, so the
  // fixture path is in the environment before the client module is loaded.
  process.env.DIGIVOICE_BIN = `${process.execPath} ${FIXTURE_CLI}`;
  let setup: Setup | null = null;
  try {
    const { App } = await import("./app");
    setup = await testRender(<App />, { width, height });
    const captured = await settledFrame(setup);
    const cropped = cropMainPane(captured, { railCols: railColumns(width), height });
    // A frame without the setup header recorded a loading or error screen, and
    // one without the loaded mark recorded the placeholder card: the header is
    // painted either way, so both marks are checked.
    if (!cropped.frame.includes(PANE_MARK)) {
      throw new Error("the captured frame does not show the digivoice setup");
    }
    if (!cropped.frame.includes(LOADED_MARK)) {
      throw new Error(
        "the captured setup pane does not show the fixture CLI's answer (data: —)",
      );
    }
    return makeRecordedFrame({
      source: TUI_SOURCE,
      path: DEFAULT_PATH,
      capturedAt,
      cropped,
    });
  } finally {
    setup?.renderer.destroy();
    if (previousBin === undefined) delete process.env.DIGIVOICE_BIN;
    else process.env.DIGIVOICE_BIN = previousBin;
  }
}
