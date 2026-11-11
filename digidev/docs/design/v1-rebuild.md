# digidev v1 rebuild — decisions

The advisory settled these. They are decisions, not options.

## Reversibility moves to git, for file writes only

`~/.digidev` becomes a git repo:

```
~/.digidev/                     git repo; .gitignore holds archive/ and lock
  files/<path relative to $HOME>   mirror of every managed file
  answers.json                     working mode, test command, cold-read answers
  archive/<run>/                   moved-out bytes, NOT in git
```

A run: take the lock → copy current bytes of every write target into `files/` and
commit `pre <run>` with the planned actions in the message → check each target
still matches the pre-snapshot → write → move → commit `run <run>` with trailers.

**Moves are not mirrored.** `tidy` moves whole repos containing `.git` and
`node_modules`; git cannot hold those. Moves, archives and prunes are recorded as
`Move: <from> -> <to>` in the commit message, and the bytes go to `archive/`.

Trailers: `Mode: <path> <octal>` (git only keeps 644/755), `Move: <from> -> <to>`,
`Created-dir: <path>`.

`undo [RUN]`: reverse moves in reverse order checking the inode; for each path that
differs between `pre` and `run`, restore if the disk still matches `run`, archive if
it did not exist before, otherwise report blocked. Commit `undo <run>`. A `pre` with
no matching `run` is a crashed run.

**Refuse to write anything the secrets or MCP probe flags** — mirroring it would copy
a credential into `~/.digidev`. **Refuse writes over 256 KB.** Never write through a
symlink. Run git as `git -c commit.gpgsign=false -c core.hooksPath=/dev/null` with a
local identity.

## Seven subcommands

| Command | Was |
|---|---|
| `survey` | survey |
| `audit` | audit (+ absorbs `owners`) |
| `facts` | `forge`, `connectors`, `identity`, `secrets` — one fact dump, `--only` |
| `apply PLAN [--dry-run]` | `propose` + `do` |
| `undo [RUN] [--all] [--path]` | `undo` |
| `verify` | `verify` + `report` |
| `log` | new — what changed, where, when |

Deleted: `ledger backfill`, `gate` as a command (becomes an ordinary write in the
plan), `render` (templates filled by code contradict judgement-over-configuration —
keep `reference/` as examples the agent reads), `research check`.

## Code to delete

`journal.py`, `ledger.py`, `report.py`, `reference.py`, `research.py` (530 lines).
`actions.py` keeps move/overlap validation and the write preconditions, and loses the
consent hash, single-use bookkeeping, backups and the write journal — roughly 611 →
220 lines. New `store.py` ≈ 150 lines. Fold `forge`/`connectors`/`identity`/`vault`
into `facts.py`; fold `owners` into `audit`.

Target: ~4,100 lines → ~2,300. About 40% of the tests go with the deleted mechanics.

## Consent is the conversation

No cards, no hashes in chat. The agent explains, recommends, asks. **The one rule:**
`apply --dry-run` prints a one-line-per-file diffstat, and if the agent's last message
did not show that diffstat, it has no consent. Unattended runs still never write.

## Order

1. `store.py` + rewrite `apply`/`undo` on git.
2. Collapse the commands; delete the modules.
3. Then install into **one repo**, not the whole Mac. Tidy is a separate, later session.
