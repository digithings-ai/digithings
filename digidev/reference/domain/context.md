<!-- EXAMPLE — one domain page. Copy to <repo>/docs/agents/context.md. -->
# Context and instruction files

Read before adding or editing a file an agent loads. The cost is not the file, it is how many
turns it sits in context for.

A file with no gate is in context permanently: every line of `AGENTS.md` is paid for on every
turn, while a page that loads only when the topic comes up is nearly free. The hub therefore
holds what is needed on *every* task, and everything else is a page.

## What earns a line

Keep: commands including the single-test form; traps, meaning what looks right here and is
wrong; settled decisions, with where the reasoning lives; anything the owner has corrected twice.

Cut: a directory tree or a tour of the codebase, because listing files is faster than reading a
map; tech-stack prose; personas; a style guide the linter already enforces; anything a tool
already checks, because two copies drift apart.

## Budgets

| File | Limit |
|---|---|
| `AGENTS.md` | 150 lines |
| any `docs/agents/*.md` | 100 lines |

Limits, not targets. The smallest harness cap truncates a file at 10,000 characters with only a
warning, so a budget is a correctness rule as well as a cost one.

Extend the page that already covers a topic before adding another. Depth is two —
`docs/agents/<topic>.md`, never a nested directory — and the hub gets one pointer line, not a
table of contents, because a hand-written index drifts the moment a file is renamed.
