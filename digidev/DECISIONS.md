# digidev v1 — decisions

Answers given by the owner, 11 Nov 2026. These are settled; the plan follows them.

## The five questions

1. **PR 176 — salvage.** Keep the receipt/undo, the vendored review gate and the doctor probes.
   Drop the decision model. Merging it would ship the wizard this version replaces.
2. **Unattended runs write nothing.** They survey and propose. No exceptions.
3. **Live research is budgeted** — up to five needs, three candidates each, every source recorded.
   Asking before each fetch makes it unusable; no cap makes it a crawler.
4. **The journal lives on the machine** (`~/.digidev/`). Tidy spans repos; per-repo state files
   would clutter each one with kit state.
5. **Delete means archive** — a dated folder with a manifest. Never `rm`. Undo is a move back.

## Riskier actions: consent, not prohibition

The owner's ruling: moving a live repo and restructuring the workspace **is allowed**, because the
agent asks first.

- Every action that changes the filesystem is presented on a **question card** — one card per
  proposed change, showing what moves, where to, and what it costs.
- The cost is stated, not implied. Moving a repo orphans the things keyed to its absolute path:
  harness project memory (`~/.claude/projects/-Users-…`), worktree links, IDE recents, T3 projects.
  That list is printed on the card.
- The owner may approve a full recommended layout, approve some, or reject and specify their own.
  **Rejection is not a failure** — the agent adapts to the chosen layout and does not re-argue.
- Consent is a hash over the exact action list. Change one action and the consent is void.

## Standing constraints

Lightweight. Judgement over configuration. Never destroy. Reversible. No model ids. Portable
across Claude, Cursor, Codex and Grok. A check that cannot fail is not a check.

## Definition of done

Not "the files were written". A fresh session given only `AGENTS.md` must answer five questions
about the project correctly. If it cannot, the setup is not finished.

## Second round — remaining half, owner answered "proceed with all recommended actions"

7. **Rename** `digidev-v1/` to `digidev/` at the end, replacing the old kit. One version only.
8. **The review gate is copied into each repo**, not called from the kit. Round 7 proved a
   clone must be able to run it with no kit installed.
9. **No `install` action.** `maintain` recommends a tool and prints the command; the user runs
   it. digidev does not install software on someone's machine.
10. **Every research claim cites a fetch made through the kit.** No claim without a fetch that
    the budget and network fence actually saw.
11. **The two old design docs are deleted** (`docs/design/2026-11-10-digidev-orchestration*.md`).
    Git history keeps them; the repo keeps one current spec.
12. **Local test repo.** The fixture repo has a Makefile, an `AGENTS.md` and a `CLAUDE.md`, so it
    exercises the hardest path — `fix` judging a file digidev did not write.

## Third round — the remaining domains, handed over 11 Nov 2026

The owner handed the last four domains to the design agent to build without a stop for approval.
These are the calls it made. Each one is reversible, and the owner can overrule any of them.

13. **Source control is asked, never inferred.** The default is the shape `digidev forge` already
    reports. Visibility is not inferred from a URL, and every repo is private until the developer
    names it public. The kit never creates a remote, changes visibility or pushes. It prints those
    commands for the developer to run.
14. **The gate runs as `make review-gate` in every shape**, and also in CI where there is CI. A hook
    is only offered as a tracked directory plus a printed `git config core.hooksPath`. A hook in
    `.git/hooks` reaches one checkout and never a clone.
15. **Connectors and levels are one objective.** Machine-level configs are never written; the snippet
    is printed. A plugin never has a gap, because plugin formats are per harness. Unification happens
    only for what the developer names, because every connector reaches their data.
16. **Models ships principles and no artifact.** There is no lib, no repo page and no setting. The
    objective only removes pins. A tier names a capability, and the harness resolves it.
17. **Identity defaults to a `Co-authored-by` trailer** with the developer as author. History says
    which tool did the work, and accountability stays with the person.
18. **Every objective page has a `## Consent` section**, enforced by `tests/test_playbook.py`.
19. **The first real install failed its own probes, so two probes were added.** The hub
    named six pages that did not exist and a make target that did not exist. `commands` fails a
    `make X` with no target, and `headings` reports two hubs glued together. `render` now drops a
    heading whose lines were all dropped, and refuses a JSON file it would break.

## Fourth round — after the acceptance run, 11 Nov 2026

20. **The reference line budget moved from 400 to 403.** The hub gained a `Do not touch` slot (the
    mirror-bot cold read scored 4/5 without one), and that pushed `reference/` 3 lines over. No
    paragraph could be reflowed shorter, and the only content left to cut was the hub's `Seats`
    section, which `tests/test_reference.py` requires and the cold read relies on. A budget that
    forces real content out is the wrong budget, so the constant moved and nothing else did.
    What stops the tree growing without limit is the **no-duplicate-paragraph rule**: every line
    in `reference/` has to say something no other file says, so growth costs a new idea, not a
    restatement. The per-file cap (60 lines) still holds each exemplar to an example, not a manual.
    The budget is a tripwire for review, not the limit; move it again only with an entry here.

## Fifth round — the v1 rebuild (`docs/design/v1-rebuild.md`), 11 Nov 2026

Rounds 1–3's consent-hash and question-card mechanics are superseded: consent is the dry-run
diffstat the agent showed, stamped into the plan (decision 22), not a hash or a card.

The record settles the shape. These are the gaps it left, each filled with the simplest choice.

21. **`$HOME` is the write boundary, and `--root` is gone.** The mirror is keyed by the path
    relative to `$HOME`, so nothing outside it can be mirrored, and `apply` refuses it.
22. **The dry run stamps the plan.** `apply --dry-run` writes each target's sha256 and a digest
    of the action list into the plan file. `apply` refuses a plan with no stamp, a plan edited
    since, or a target edited since. The hash stays in the file and never reaches the chat; it is
    how "the agent's last message showed this diffstat" is checked by code.
23. **Four action types:** `write`, `move`, `archive` (no destination; it goes to
    `~/.digidev/archive/<run>/`), and `answer`. `prune` folded into `archive`. Answers are an
    action, because `answer` is not one of the seven commands and `answers.json` is in the store.
24. **An `Inode:` trailer sits beside each `Move:`.** Undo checks the inode, and the record named
    no place to keep it.
25. **The pre commit carries `Write: <path> <sha>` and `Mode:` trailers too,** so a crashed run
    (a `pre` with no `run`) can be undone: a file holding the planned bytes is restored, anything
    else is reported blocked. `apply` refuses to start while a crashed run is open.
26. **A run that fails part way still gets its `run` commit,** with a `Stopped:` trailer, so what
    it did is undoable with inode checks rather than through the crash path.
27. **The credential check reads both sides.** The bytes on disk are mirrored into `pre`, so a
    target already holding a secret is refused as well as content that would add one. Prose
    (Markdown) is not scanned; config-shaped files (`.env*`, YAML, JSON, TOML, INI) are.
28. **Moves no longer prune the directories they empty.** An empty directory is harmless, and
    recreating it on undo was the code path the last review broke.
29. **A partial undo (`--path`, or anything blocked) leaves the run open;** `undo` again finishes
    it, skipping what is already restored.
30. **`actions.py` stayed larger than the record's ~220 lines (it is 544).** The record split
    apply/undo between a new `store.py` and a slimmed `actions.py`. Git plumbing went to
    `store.py` (216 lines); run and undo semantics stayed in `actions.py`, because undo needs both
    the store's commits and the move/write reversal in one place. Total code: 4,964 -> 3,417.
31. **`verify` absorbed `report` by keeping report's language rules, not its verdict line.**
    `verify.render` prints counts and per-file states, plus a `checks:` section; there is no
    `verdict:` line and no word like healthy, good or ready. The "never says the setup is good"
    tests moved onto `verify.render`.
32. **`undo --all` stops at the first blocked run** rather than skipping it and continuing. A
    blocked path means a human has to decide, so continuing would hide it behind later undos.
33. **`log` defaults to 20 runs and prints five paths per run;** `log RUN` prints all of them.
34. **Instructions are plain example files now.** `reference/` keeps its files as things the agent
    reads and adapts; nothing renders them, and the render tests went with the command.
35. **Tests: 559 before, 479 after.** `test_research.py` (research check) and
    `test_reference_render.py` (render) were deleted wholesale; `test_cli.py` and `test_verify.py`
    were rewritten against the store and the seven commands instead of the ledger and the cards.
    The count was not padded: 80 tests went with the mechanics they covered.

## Sixth round — voice, cards, remote (13 Nov 2026)

36. **Question cards are mandatory for asks and for next steps.** Apply consent stays the dry-run
    diffstat (decision 22); the card is how the developer answers approve/reject and every
    objective Ask. A numbered prose list is not a substitute when the harness has `AskQuestion`
    (or equivalent). One card per turn; one option labeled `(recommended)`.
37. **How you talk** is a playbook section: short recap, plain-language issues, then a next-step
    card. High level first; depth on request. The owner often did not write the code under discussion.
38. **Remote / Tailscale is a separate objective** (`objectives/remote.md`). Optional. Digidev
    records `remote_access` and prints commands; it does not store auth keys. Funnel/public exposure
    needs an explicit card. Phone sessions against this machine are the trigger, not a default.
39. **Reference line budget stays 403.** The hub "Act, or stop and ask" gained question-card wording
    by shortening elsewhere so the exemplar set does not grow.

## Seventh round — setup board and digidev-as-orchestrator (13 Nov 2026)

40. **The digidev session is an orchestrator.** It keeps a visible setup board with checkmarks,
    asks on cards, and dispatches subagents for exploration, deep reads, drafting and cold reads.
    In-session tool dumps that bury the setup objective are a playbook violation.
41. **The board is printed every turn** until the run ends. Rows are objectives (and per-repo
    Found/Fix when in scope). `[x]` only when Done when is met; skips stay listed with a why.

## Eighth round — pace, cards-only, budget gate (13 Nov 2026)

42. **Cards only until finished.** Until verify + cold-read (or an explicit end), every ask to the
    developer is a harness question card. No prose questions when the card tool exists. Board and
    one-line launch/result lines may appear; they do not ask.
43. **About 30 minutes wall clock.** Parallelize independent scouts/audits/drafts; batch dry-runs.
    Stall risks get an early card (skip / later / proceed), not a silent serial crawl.
44. **Budget gate before heavy work.** After survey: detect harness, query available tiers/models and
    remaining usage with native commands, estimate the rest of the run. Prefer wide-read/low for
    exploration, throughput for drafts, judgement/strongest for advisors — do not max usage. If
    usage looks short, card continue / wait for refresh / shrink scope before starting. Cannot
    query? Say so once; do not invent numbers. Still no model ids in files.

## Ninth round — timeline and turn gate (13 Nov 2026)

45. **The board is a timeline with nested steps.** A checkmark, a filled dot, and an empty dot
    show done, in progress, and waiting. Evidence stays in a disclosure. Approvals stay on cards.
46. **A turn gate keeps the session moving.** Before ending a turn the session reads `run-gate`.
    `continue` means do the named step now. It stops for a card, a named blocker, or verified
    setup. Deferred cleanup is not unfinished work. A harness goal may use the same stops; it
    does not replace the gate.


## Profile setup v1 — supersedes blanket preference bans

Approved design: `docs/design/digidev-profile-setup-v1.md` and companion catalogue. Quick accepts
section templates together; Guided offers section cards; Detailed expands applicable children.
Freeform descriptions produce proposals with provenance, confirmed against workflow scenarios.
A template or inference is not authorization. Existing enforced controls remain in force.

Portable instructions still use role tiers. Explicit preferred model/provider/effort settings may
be retained privately in profile state and routing output, validated live, without editing harness
settings. This supersedes earlier statements banning model ids or effort settings in every file.
The setup catalogue is extensive; installed instructions remain selected, compact, and within budgets.
Profile interview commands print JSON and do not write. An explicit `profile start` setup choice
shows the dry-run diffstat on stderr, then persists that state via the existing `profile_setup`
answer action, preserving dry-run/apply/undo. Detailed interview time is chosen by the user and
is additional to the normal half-hour setup-work target.
