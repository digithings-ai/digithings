# digidev

Sets up a developer's agentic workspace, and keeps it set up.

Point an agent at this kit and tell it to set you up. It surveys your machine, finds every
repository and leftover, explores the code, asks you questions, and gives you the setup an
experienced engineer would have built: instructions worth following, a review process that
actually fails when it should, and session behavior matched to your preferences.

You answer. It does the work.

## What it is not

Not a script that decides for you. The kit supplies objectives, questions, safe operations
and receipts. The judgement is the agent's, and yours when you disagree.

## What it will never do

- Delete anything. Removed files are archived under `~/.digidev/archive/<run>/` and can be
  restored with `digidev undo`.
- Change anything before showing you the dry run: `digidev apply PLAN --dry-run` prints one line
  per file, and that diffstat is what you agree to.
- Push, commit, or open a pull request on your behalf.

## Getting started

Install it once. Python 3.11 or newer must be available as `python3`.

```bash
npm install -g @digithings-ai/digidev
digidev --version
digidev --playbook
```

Then, in any agent session:

> Read the file `digidev --playbook` prints, and set up this workspace.

The playbook is the product. `bin/digidev` is a Python script with no dependencies beyond
the standard library. The npm package is the installer: it puts that script on your PATH.

## The pieces

| Path | What it is |
|---|---|
| `PLAYBOOK.md` | The conversation the agent follows |
| `CONVENTION.md` | Where agents write files, and what the weekly sweeper keeps |
| `objectives/` | One file per objective |
| `lib/` | The tools: survey, audit, facts, actions, store, probes, gate, verify |
| `reference/` | Example files, so you approve concrete text instead of an abstraction |
| `bin/digidev` | The CLI the agent calls |

## Eight core commands, plus workspace commands

| Command | Changes files | What it does |
|---|---|---|
| `digidev profile catalogue` | no | Versioned templates and conditional interview questions |
| `digidev survey [ROOT]` | no | Repos, duplicates, orphan worktrees, scratch |
| `digidev audit [REPO]` | no | Instruction files, their size and who owns them |
| `digidev facts [REPO] [--only ...]` | no | Source control, authors, MCP servers, env files |
| `digidev apply PLAN [--dry-run]` | **yes** | `--dry-run` prints the diffstat; without it, performs that plan |
| `digidev undo [RUN] [--all] [--path]` | **yes** | Reverses a run from the store |
| `digidev verify [REPO] [--mutation]` | no | Re-checks what digidev wrote, probes the repo |
| `digidev log [RUN]` | no | What changed, where, when |

The other seven top-level commands are `pm`, `mode`, `compact`, `tune`, `check`, `doctor` and
`update` — workspace and maintenance operations; `digidev --help` lists all fifteen.

Every command takes `--json` except `apply`. `--dry-run` is the consent: one line per file,
`write path  +N -M` or `move a -> b`.

## What it covers

| Domain | Objective | Facts from |
|---|---|---|
| Workspace layout | `tidy` | `digidev survey` |
| Instructions | `found`, `fix` | `digidev audit`, `digidev verify` |
| Plugins, connectors and skills | `connectors` | `digidev facts --only connectors` |
| Machine vs project level | `connectors`, `fix` | `digidev facts --only connectors`, `digidev audit` |
| Source control and review gate | `source-control` | `digidev facts --only forge`, `digidev verify` |
| Secrets and environment | `secrets` | `digidev facts --only secrets` |
| Workflow preferences | `profiles` (Quick, Guided, Detailed) | `digidev profile catalogue` |
| Model selection and effort | `models` (portable tiers, private preferences) | `digidev audit` |
| Per-agent commit identity | `identity` | `digidev facts --only identity` |

Every read-only command takes `--json`. None of them touch the network or read a credential value.

## Profile setup

Choose Quick to accept a recommended starter, Guided to customize section profiles, or Detailed
for every applicable subquestion. Each section supports recommendations, customization, freeform
voice/text descriptions, keeping existing values, and leaving choices unspecified. The agent
validates your intent with concrete workflow scenarios before proposing instruction changes.

Profile commands print JSON and do not edit settings. `next`, `answer` and `render` do not write.
`profile start` with an explicit setup choice (`--setup`, `DIGIDEV_SETUP`, or the prompt) prints
the dry-run action line on stderr (`answer profile_setup = {...}`), then records `profile_setup`.
A silent non-interactive default does not record:

```bash
digidev profile catalogue
digidev profile start --mode detailed --template project_orchestrator
digidev profile next STATE
digidev profile answer STATE --question ID --value JSON
digidev profile render STATE
```

`STATE` is a JSON state file prepared by the setup agent. Accepted state is saved through the
existing apply/undo receipt as an answer named `profile_setup`. Detailed questions and unused
options stay in the catalogue; generated instructions contain selected behavior only. Concrete
model preferences remain private, with runtime availability and supported effort checked before use.

## Safety

`~/.digidev` is a git repository and the receipt for everything the agent changes there. Each
run is two commits — the bytes before and the bytes after — so `digidev undo` restores a file,
`digidev undo --path` takes back one path, and `digidev log` says what changed, where and when.
A file edited after the run is reported blocked, never overwritten.

Deleting is never an action: the only way something leaves your machine is by being moved into
`~/.digidev/archive/<run>/`. Nothing that looks like a credential is ever copied into the store,
and nothing over 256 KB.

## Licence

MIT.

### Profile acceptance fixes

Confirmed section descriptions contain approved instruction summaries and are rendered. Keep raw
transcripts and evidence excerpts outside those fields. Unconfirmed summaries remain proposals.
`profile next` offers optional description cards in expanded sections; answer with `{"skip": true}`
to decline. `profile accept-recommendations STATE` accepts remaining defaults with `recommended`
provenance, preserves explicit choices, and leaves final playback confirmation pending.
Multi-select questions accept either legacy scalar IDs or a JSON list of option IDs. Runtime
`next_best` fallback resolves a capable alternative live within authorized provider and spending
boundaries. The profile chooses no concrete model implicitly.

### Adaptive setup and progress

Start without `--mode` to offer an optional workflow description and the recommended/section/detailed
choice. Explicit `--mode` and existing interviews keep their selected depth. Proposals carry source,
rationale and uncertainty; confirmation is separate from inference. See [setup flow](docs/setup-flow.md).

`profile run-start --workspace ROOT` prints a proposed run state. `profile run-update STATE --task JSON`
and `profile run-revise STATE --reason TEXT` print updated state without writes.
`profile run-render STATE --format html` prints a self-contained timeline snapshot; `--format text`
uses the same state for other harnesses. `profile run-gate STATE` prints whether to continue, ask,
stop on a blocker, or finish. Store state via an `answer` action named `run_state`. All apply
approvals remain native question cards following the exact dry-run preview.
