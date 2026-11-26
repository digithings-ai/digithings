/**
 * The stream error text the Foundry adapter writes when the assistant or one
 * of its tools cannot be reached. Shared so a trial chat can recognise it and
 * show the maintenance state instead of a bare error.
 */
export const ASSISTANT_UNAVAILABLE_TEXT =
  "The assistant is unavailable right now. Please try again shortly.";
