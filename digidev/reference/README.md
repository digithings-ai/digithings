<!-- EXAMPLE — index of this reference set. Not copied into a repo; it maps every exemplar to its destination. -->
# reference/ — what good looks like

Every file here is an example: `found` composes from it and `fix` compares against it, adapting the
text to the destination rather than copying it.

| Example | Destination |
|---|---|
| `hub/body.md` | `<repo>/AGENTS.md`, first half — the mode-independent hub |
| `hub/orchestrator.md` | `<repo>/AGENTS.md`, after the body — plans and dispatches |
| `hub/threads.md` | `<repo>/AGENTS.md`, after the body — one thread per task |
| `harness/dispatch.md` | `<repo>/docs/agents/dispatch.md` |
| `seats/seats.md` | `<repo>/docs/agents/seats.md` |
| `domain/context.md` | `<repo>/docs/agents/context.md` |
| `domain/quality.md` | `<repo>/docs/agents/quality.md` |
| `domain/review.md` | `<repo>/docs/agents/review.md` |
| `domain/source-control.md` | `<repo>/docs/agents/source-control.md` |
| `domain/vision.md` | `<repo>/docs/agents/vision.md` |
| `gate/review-record.md` | `<repo>/.agent-tmp/digidev/review.json` |
| `github/PULL_REQUEST_TEMPLATE.md` | `<repo>/.github/PULL_REQUEST_TEMPLATE.md` |
| `component/AGENTS.md` | `<repo>/<component>/AGENTS.md` |
| `mcp/mcp.json` | `<repo>/.mcp.json` |

Two rules hold this tree together: it stays within 403 lines (decision 20), and no paragraph appears in two files.
`tests/test_reference.py` enforces both, because a duplicate here becomes drift later.
