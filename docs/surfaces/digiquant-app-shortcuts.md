# digiquant keyboard shortcuts

The map in this tree is `clients/digiquant-tui/src/shortcuts.ts`.
`apps/digiquant-web/components/desk/shortcuts.ts` and `apps/digiquant-app`
are not in this tree.

Keys match the digiquant TUI (`clients/digiquant-tui/src/app.tsx`) where the
TUI has the same action.

| Keys | Action | TUI |
|---|---|---|
| `/` or `⌘K` | Go to any page (command line) | `/` |
| `↑ ↓ Enter` | Move / open in the command list | same |
| `d` | Switch desk (locked desks show what unlocks them) | `d` |
| `n` | Focus the page rail (opens the drawer on a phone) | — |
| rail `↑ ↓` / `j k` | Walk the page tree; `Enter` loads the page | `↑ ↓` / `j k` |
| rail `→ ←` / `l h` | Open / close a folder, step in or back to the parent | `→ ←` / `l h` |
| `Home` / `End` | First / last page in the rail | — |
| `[` `]` | Narrower / wider page rail | `[` `]` |
| `Esc` | Close menu, list, drawer or this help | `Esc` |
| `?` | Show / hide shortcuts | — |

Not carried over (owner ruling 2026-10-12): the old app's `e` layout-edit
mode, its drag-to-resize sidebar, and `[`/`]` pin-and-unpin — the desk has
no editable layout, and `[` `]` now narrows and widens the page rail. There
is no `Tab` row: the desk advertises only keys it binds. `q` (quit) is TUI-only.
