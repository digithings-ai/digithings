# Changelog

## Unreleased — profile setup

- Record the chosen profile setup (`--setup=a|b|both`, else `DIGIDEV_SETUP`, else a prompt on a
  terminal, else the non-interactive default "a") as the profile's recorded setup answer.
- Rerunning the setup keeps prior explicit answers and the recorded choice. An explicit
  `--mode` is honored. A different `--setup` needs `--force`. `--force` rebuilds template-origin
  answers from the new template and keeps other explicit confirmed answers. An unchanged rerun
  writes nothing.
- An explicit setup choice (flag, `DIGIDEV_SETUP`, or the prompt) prints the dry-run action line
  (`answer profile_setup = {...}`) on stderr, then records `profile_setup`. The non-interactive
  default does not record.
- Product defaults: plan mode lists blockers, credentials and decisions, then runs to the stated stop point after one approval, and always stops before credentials, deploys or destructive actions. Blocking owner decisions go on a question card. Non-blocking questions go on the open items list. A lane splits work into leaves of one or two files; a leaf does not delegate further. A scout is read-only. The lane definition is in `AGENT_GUIDE.md`.
- Ship `CONVENTION.md`: generic homes for worktrees, scratch, records, archive and quarantine. The weekly sweep proposes removal after 7 days (3 for tool-managed). Removal, merge or purge needs an explicit per-item OK from the project owner. No force-push.
- Record the public verify split: the installed gate comes from `DIGIDEV_GATE`, and the library does not walk parent directories. See `docs/verify-public-split.md`.
- Make review independence a preference scaled to risk: prefer a different model, harness and
  fresh context, and fall back to the best available reviewer rather than block.
- Add adaptive entry mode, sourced proposals, section acceptance and mode switching.
- Add revision-aware run state and HTML/text progress snapshots, persisted through apply/undo.
- Show setup as a timeline of sections and steps, and gate each turn on continue / ask / blocked /
  verified completion.
- Follow digidev's own moves during verify, accept probe findings only on files digidev does not
  own, and run the planted-fault check against the installed workspace gate when one exists.
- Keep later board tasks in place when a task only records status or evidence.
- Publish the kit as `@digithings-ai/digidev`. `digidev --playbook` prints the playbook path.
- Establish workspace ownership before drafts; review composed plans and pilot before rollout;
  keep cleanup independent and route blockers back to their owner.

Acceptance fixes: render approved custom summaries and actionable option instructions; omit
unspecified choices; support multi-select, live next-best fallback, evidence-based handbacks,
optional description cards and bulk recommendation provenance. Existing v1 profile states remain readable.

- Add Quick/Guided/Detailed interview profiles, conditional customization, freeform interpretation,
  scenario validation, and resumable accepted profile answers.
- Preserve private role/model/effort preferences while portable instructions use capability tiers.
- Profile interview commands print JSON and do not write. An explicit `profile start` setup choice
  shows the dry-run action line, then records `profile_setup`. Installation still uses dry-run/apply
  consent and verification.

All notable changes to digidev. Versions are `MAJOR.MINOR.PATCH`. Until 1.0 this is a beta
kit for dogfood and invited testers, not a finished product.

## 0.1.0 — 13 November 2026

Beta tag of the v1 rebuild for invited testing. Same shape as the former `1.0.0` draft
label (seven commands, git store, conversation consent), plus the merge-readiness fixes:
trailing-slash refuse, verify baselines in `~/.digidev`, `GIT_DIR` scrub, Python 3.11+
floor, stronger credential probes, positional `verify`/`audit`, and digidev tests in
Public CI.

Also in 0.1.0: playbook **question cards** for every Ask and next step; a **How you talk**
section (recap → issues → next card); optional **`objectives/remote.md`** for Tailscale so
phone-driven sessions can reach this machine's localhost apps; digidev session as **orchestrator**
with a printed setup board (checkmarks) and subagents for exploration/drafting; **cards-only**
until finished; ~**30-minute** parallel pace; harness **budget gate** (usage/tiers) before heavy
work.

### Was labeled 1.0.0 — 11 November 2026

The v1 rebuild: seven commands, a git store, and consent that lives in the conversation.
That draft used the `1.0.0` version string too early; shipping testers now get `0.1.0`.

### Added

- `digidev log [RUN] [--limit N]` — every run digidev made, the paths it touched, and when.
- `digidev undo --all` and `digidev undo --path PATH` — reverse every run newest first, or take
  back a single path from the newest run that touched it.
- `lib/store.py`: `~/.digidev` is a git repository. Each run is two commits, `pre <run>` and
  `run <run>`, with `Mode:`, `Move:`, `Inode:` and `Created-dir:` trailers; `undo <run>` is a
  third. Moves are recorded as trailers and their bytes go to `archive/`, because a repo with
  `.git` and `node_modules` does not belong in git.
- `--version` on the CLI.

### Changed

- `apply` replaces `propose` + `do`. `apply PLAN --dry-run` prints one line per file and stamps
  the plan with what is on disk; `apply PLAN` performs exactly that plan and refuses a plan whose
  dry run was not recorded, or a target that changed since.
- Consent is the conversation. No cards and no hashes in chat: the dry-run diffstat the agent put
  in its last message is the consent record.
- `facts` absorbs `forge`, `connectors`, `identity` and `secrets`, with `--only` to narrow it.
- `audit` absorbs `owners`; it reports which instruction files another generator owns.
- `verify` absorbs `report`: one command, counts and per-file states, never a verdict.
- The review gate is an ordinary `write` in the plan instead of a command.

### Removed

- `render`, `research check`, `ledger backfill`, and `gate` as a command.
- `lib/journal.py`, `lib/ledger.py`, `lib/report.py`, `lib/reference.py`, `lib/research.py`, and
  the per-fact modules folded into `facts.py`.
- The consent hash, single-use bookkeeping, backups and the write journal.
- 80 tests covering the removed mechanics. The suite is not padded.

### Safety

- A write whose bytes are flagged as a credential is refused before it can be mirrored.
- A write over 256 KB is refused.
- `undo` never clobbers: a file that changed after the run is reported blocked.
