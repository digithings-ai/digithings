<!-- EXAMPLE — hub sections for per-project-thread mode. Append to <repo>/AGENTS.md under the body from hub/body.md. -->
## Working mode: threads

Each session owns one task end to end: it plans, implements, tests and opens the change. There
is no orchestrator seat, so this hub carries more project context and less routing.

## Claim

Shared state is a claim list at `docs/agents/claims.md`: path, holder, since when. Claim a file before
you change it, and re-read the list before touching anything it names.

## Hand back

Release every claim when the change is open for review, and leave the one line the next session
needs: the PR, its head, the check state, and what you left undone. A session that ends holding a
claim is a session that blocked the next one.

## The project this is

`{{PROJECT_CONTEXT}}` — three lines a newcomer cannot get from the tree: what this repository is
for, how it reaches production, and what breaks when it is edited carelessly.

## Cold read

A session given only this file should answer: how would you know nobody else is editing this
file? If it cannot, the hub is not finished.
