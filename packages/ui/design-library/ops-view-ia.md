# Ops view — information architecture notes

The sidebar and session model for the digidev / ops view (agents, their sessions, and what
needs a human). Borrowed from pine 0.67's information architecture — verdict on #122 reply
#353, job #409. **IA only: the look is ours and does not change** (digimono = OpenMono, Geist
Sans body, square corners, hairlines, one accent). MIT, no install, nothing copied.

Content ordering on the main pane is separately fixed by approvals-first in
[`CURRENT_UI_LANGUAGE.md` §10.1](../../../docs/design/CURRENT_UI_LANGUAGE.md): approvals
queue first, one row per decision with an owner and one next action. This page is about how
you move between agents and sessions, not what the rows say.

## What pine does that we want

pine runs one agent at a time and shows the others as an activity rail. Switching agents
carries the whole working context (tabs, theme, settings) with it, and the app reflects the
daemon's real state rather than inventing one.

## The five borrowings

1. **The agent switcher is the primary sidebar control.** Not a settings page, not a
   dropdown in a corner. The current agent is the first thing the sidebar says.
2. **Grouping is one view; filters and lenses are another.** Do not build a second tree.
   Grouping (by project, by state) lives in the sidebar; filtering and saved lenses are a
   separate surface over the same list.
3. **One focused agent plus a live "other agents" strip.** The focused agent owns the main
   pane; the others stay visible as a compact strip with their current activity. No
   side-by-side equal split.
4. **Agent-first / folders-first is a mode flip, not two products.** The same data in the
   other order, remembered per user.
5. **A session switch carries chrome state.** Tabs, pane sizes, filters and scroll position
   move with the session, so returning to an agent returns you to the view you left.

## Deferred on purpose

- **Multi-select and drag-and-drop.** Wait until the ops view actually holds many threads or
  files; the affordance costs more than it returns before then.
- **Per-agent theming.** One locked look. Agent identity is carried by the switcher and the
  status chip, never by colour.
- **Live agent-to-agent lanes / kanban.** Not requested; the board plus the roster is the
  view.

## Rules this must not break

- One accent per view, reserved for the state that needs a human (`CURRENT_UI_LANGUAGE.md`
  §10.2) — the strip and the roster use ink weight, not colour, to rank.
- A status chip states the state in words (`working` / `needs you` / `done`), one chip per
  row; no dot-only status.
- Grouping headers are hairlines with a label, not filled bands (§7).
- The Now line on a timeline is required wherever time is shown (§10.1).

## Sources

- #122 reply #353 — pine sidebar verdict (IA borrowings, look stays).
- #122 reply #263 — Atrium verdict, approvals-first ordering (content, not chrome).
- Job #409 — the checklist acceptance this page satisfies.
