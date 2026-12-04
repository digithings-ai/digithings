# Keyboard navigation — spec and test checklist

The behaviour contract for keyboard-complete surfaces: the digiquant dashboard and the
paper-book tables first, then any grid or toolbar we ship.

Source: the ui-sdk behaviour docs (`ui-sdk.dev/docs/core/behaviors`), read as a **reference
only** — verdict on #122 reply #355, job #409. We do not install it: `@ui-sdk/core` is
`0.1.0-beta.23` (Apache-2.0) and `packages/ui` stays on base-ui + radix + cmdk. Revisit when
`@ui-sdk/core` reaches 1.0 (Radar watches it).

Read this before building a table, a grid, a toolbar or a command palette. Every box below
is meant to become an assertion in the component's test file, not a reviewer's opinion.

## 1. Grid focus

One cell is focusable at a time; the grid is one tab stop.

- [ ] **One tab stop.** `Tab` enters the grid on the last focused cell (or the first cell on
      first entry) and `Tab` again leaves it. No cell except the active one is in the tab
      order (roving `tabIndex`: `0` on the active cell, `-1` on the rest).
- [ ] **Arrows move one cell.** Up / Down / Left / Right move by one row or column and stop
      at the edges rather than wrapping.
- [ ] **Movement reaches unrendered cells.** In a virtualised table, moving past the rendered
      window scrolls the window and lands focus on the cell that becomes visible.
- [ ] **`Home` / `End`** go to the first / last cell of the current row.
- [ ] **`mod+Home` / `mod+End`** go to the first / last cell of the whole grid (`mod` is
      Cmd on macOS, Control elsewhere).
- [ ] **Minimal updates.** A move re-renders the cell left and the cell entered, nothing else.
- [ ] **Focus is visible and ours**: the 1px `--accent` outline we already use —
      `outline: 1px solid var(--accent); outline-offset: -1px`
      (`packages/ui/src/styles/chat-aui.css:78-83`), and
      `focus-visible:outline-1 outline-offset-2 outline-accent`
      (`packages/ui/src/components/chat/ChatPlayback.tsx:201`). Both are 1px; follow the
      surface's existing offset. No glow, no shadow, no 2px ring: the language has one
      hairline, and focus is a hairline.

## 2. Cell range selection

- [ ] **Drag** across cells selects a rectangle; **Shift + arrows** extend the selection from
      the anchor cell.
- [ ] **`Shift+Space`** selects the whole row; **`Control+Space`** the whole column;
      **`Control+A`** the whole grid.
- [ ] **`Escape`** clears the selection and keeps focus on the active cell.
- [ ] **The selection is announced**: the grid carries the right roles and
      `aria-selected` / `aria-multiselectable` state, so a screen reader reports it.
- [ ] **Copy is TSV.** Copying a selection puts tab-separated rows on the clipboard, matching
      what a spreadsheet paste expects. Numbers copy as tabular figures.
- [ ] Selection follows the active cell when the data changes underneath (a refetch that
      drops a row must not leave the selection pointing at a different instrument).

## 3. One page-wide shortcut registry

One registry per page. Components register keys; they do not attach their own document
listeners.

- [ ] **Single registry.** A page-level registry owns `keydown`; a component adds a binding
      and receives an unregister function it must call on unmount.
- [ ] **Chord syntax** like `mod+s`, `mod+shift+k`, `escape`, `?`.
- [ ] **`scope`** limits a binding to a named region (a dialog, an editor, a table). A
      binding outside its scope does not fire.
- [ ] **`allowInInput` defaults to false.** With no flag, shortcuts never fire while focus is
      in an input, textarea or contenteditable — typing must never be stolen.
- [ ] **`repeat` defaults to false.** Holding a key does not re-fire a command; arrow-key
      movement is handled by the grid, not by the registry.
- [ ] **One owner per key + scope.** Registering an already-claimed chord in the same scope
      is a test failure, not a silent winner.
- [ ] **Discoverability.** Every binding is listed in the surface's shortcut help (`?` or the
      command palette footer), with the same wording the palette uses.

## 4. What exists today (checked on develop, 4 Dec)

Recorded so the checklist is honest about the gap, not to excuse it.

| Primitive | State |
|---|---|
| Grid focus | No shared grid primitive yet. `NavShell` owns its own `keydown` handlers and roving `tabIndex` (`packages/ui/src/components/NavShell.tsx:216-232,239-290,699`); nothing extracts that into a reusable grid. |
| Cell range | Does not exist in `packages/ui`. |
| Shortcut registry | Does not exist. Keys are handled ad hoc: `NavShell.tsx:222` (document listener), `:683` (menu keys), and `NavShell.menu.client.test.tsx:49` asserts the Escape path. |
| Focus ring | Already ours: a 1px `--accent` outline on `:focus-visible` (`packages/ui/src/styles/chat-aui.css:78-82`, `packages/ui/src/components/chat/ChatPlayback.tsx:201`; `packages/ui/src/components/SocialRow.tsx:4` states the same rule). Keep it 1px; do not add a ring or glow. |

So the order of work is: registry first (it is the seam everything else registers into),
then grid focus, then range. Each lands with its own assertions from §1–§3; a grid shipped
without the arrows/Home/End rows is not keyboard-complete, it is clickable with extra steps.

## 5. Out of scope here

- Multi-select and drag-and-drop beyond a rectangular cell range (#409 defers both).
- Typeahead, popover and roving-focus helpers: already provided by base-ui / radix. Use
  theirs, do not reimplement.
- Any install of `@ui-sdk/core`. This page is the checklist; the library is not a dependency.
