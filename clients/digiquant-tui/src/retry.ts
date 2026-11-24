/**
 * The `r` retry gate for the desk. Pure so the guards can be tested without a
 * terminal: a text field, the path palette and the open desk picker own their
 * keys and must never trigger a reload.
 */

export type RetryContext = {
  /** The chat composer's input is focused. */
  typing: boolean;
  /** The path palette owns an input whenever this is not "desk". */
  mode: "desk" | "path";
  /** The desk picker owns the arrow keys while it is open. */
  deskOpen: boolean;
};

export function shouldRetry(key: { name?: string; sequence?: string }, context: RetryContext): boolean {
  return key.name === "r" && !context.typing && context.mode === "desk" && !context.deskOpen;
}
