# Setup flow and progress

Use this guide when starting, resuming, planning or reporting a Digidev run. The board and the
interview are projections of saved state; avoid maintaining separate checklist prose as truth.

## Entry and recommendations

Start with a lightweight survey: workspace boundary, ownership, existing configuration, harness
capabilities and install obstacles. Deep cleanup and rescue run separately unless they block a
specific installation path. Ask whether substantial cleanup belongs in scope; do not let it swallow
instruction setup.

Offer an optional invitation to describe a normal task end to end. Accept dictation or text in the
harness-supported input channel. Selecting “I'll describe it” navigates to that input; it is not an
answer. Keep raw transcripts/excerpts private. Record proposed instruction summaries instead.

`profile start` starts with an entry choice; explicit `--mode` honors the user's prior choice,
including on a rerun. A different `--setup` on a recorded profile needs `--force`. `--force`
rebuilds template-origin answers from the new template and keeps explicit confirmed answers.
Propose a complete setup with named exceptions, then offer:

- Use recommended setup: accept the versioned proposal together; ask only unresolved material gaps.
- Review sections: accept or customize each profile, expand selected sections only.
- Full detail: all applicable child questions, with per-section skips and accept-remaining available.

Recommendation reflects uncertainty and consequences. A unique workspace may need detailed client
or release questions while communication defaults are already clear. Full detail can be recommended
when unresolved questions span most sections. Explain the reason in one sentence, and preserve the
user's choice. Never force detail solely because many repos exist.

`profile propose STATE --proposals JSON` accepts candidates with question_id, value, source,
rationale, uncertainty and optional material flag. These are unconfirmed inferences. Explicit
choices win. Recommendations never authorize spending, external actions or credential access.
`profile set-mode STATE --mode MODE` changes depth without starting over.
`profile accept-section STATE --section ID` and `accept-recommendations` accept remaining proposals
and defaults; keep provenance and explicit choices. A final playback confirms the resulting behavior.

## Question cards

One coherent decision per card: topic, proposed behavior, recommended option and reason, concrete
consequence, alternatives and an escape to customize or accept remaining recommendations. Batch only
independent related choices. Separate choosing settings from confirming a scenario based on those
settings. Avoid internal role IDs, vague risk labels and false either/or choices. Prefer multiple
selection where both options can coexist.

Do not ask the user to choose routine next operational steps. Ask about uncertain intent, scope,
material tradeoffs and concrete approvals. Confirm examples when ambiguity warrants it; one final
end-to-end playback is required. Render selected output incrementally so a broken renderer is
caught before the user answers an entire interview.

## Run state and handoff

`profile run-start --workspace ROOT` proposes discovery, profile, architecture, plan, pilot,
installation and verification tasks plus deferred optional cleanup. Update with
`profile run-update STATE --task JSON`; persist the resulting JSON string as an existing apply
`answer` named `run_state`. Read the saved record on resume. These commands write no state themselves.

Each task has a stable id, phase, title, owner, dependency IDs, plan revision, status, evidence and
next action. Each section also has steps (`waiting`, `active`, `done`). A step patch may send
just id and status. Verifying a section marks its steps done. A revision or a scope change returns
those steps to waiting. Blockers name reason, owner and resume_target; record the fixing revision when known.
A verified task has evidence for the current revision and satisfied dependencies. Deferred cleanup
does not count as completed setup or block unrelated required work.

Use `profile run-revise STATE --reason TEXT` after material architecture/scope changes. Prior
results become stale; reuse only evidence shown to remain applicable. Cancel obsolete delegates
through the harness, preserve useful artifacts, and reroute work from the accepted plan. When a
verified fix unblocks another session, send its owner the revision, checks, migration steps and
resume target under the user's existing authorization. A defect file alone is not a closed handoff.

The run record tracks orchestration, not authorization. Real files and actual command outcomes
remain the evidence. A status field is never proof a test ran.

## Plan and installation sequence

Confirm ownership and included/excluded repos, workspace/project layering and tracked-file policy
before generating repo drafts. Let independent research run in parallel. Check composed plans for
path collisions with `profile check-plans PLAN...` (read-only combined validation),
check conflicting shared policy, and obtain a fresh review before the pilot. Verify a
representative complete pilot before rollout. Do not reuse verification from an obsolete layout.
Record the actual tested command's exit status, not a pipeline's final display command.

Accept configuration first; then render exact proposed files, dry-run, show the final diffstat,
request native approval and apply the same bytes. Changed plans require another shown preview and
approval. Optional cleanup can have its own consent and undo without delaying unrelated setup.

## Board presentation

`profile run-render STATE --format html` prints a complete, self-contained snapshot. In T3 Code,
pass that HTML to html_preview then html_render. Other harnesses use their supported presentation
primitive; when HTML is unavailable, render `--format text`. Read-only HTML never sends approval.

The snapshot is a vertical timeline. Each section is a dot on the rail: checkmark when verified,
filled while in progress, empty while waiting. Steps stay visible under the section. Evidence
stays in a disclosure. Text uses `[x]`, `[~]` and `[ ]` for the same states.

`profile run-gate STATE` prints `continue`, `awaiting_input`, `blocked`, or `complete`, plus the
done count, current section and current step. On `continue`, do that step before the turn ends.
Stop for one card, a named blocker, or verified setup. Deferred cleanup is not unfinished setup.
Read the gate on every turn, including after a resume. A harness goal may watch the same stops;
it does not replace the gate.

Show whether input is needed, the next step, blockers, and stage statuses. Keep
proposed/running/awaiting_input/blocked/applied/verified/deferred/stale/cancelled in the details.
Show the snapshot timestamp and revision; no live-refresh claim or guessed percentage. Re-render
on meaningful transitions. Use one line for unchanged progress. The latest persisted record is the
source of truth, not an old rendered view.
