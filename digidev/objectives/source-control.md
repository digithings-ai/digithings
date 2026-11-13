# Objective: source-control

**Goal:** every repo has one deliberate shape for how work travels, a decision on what is public, and a
review gate wired where that shape can enforce it.

## Evidence

- `digidev facts --repo REPO --only forge`: each remote and where it lives (`github.com`, `local network`, `local
  path`, `other host`), the branch and default branch, PR templates and CI directories present, hooks,
  whether the gate is vendored and has a `review-gate` target, and the forge CLIs on PATH.
- Visibility is not in that report. A URL does not say whether a repo is public, and finding out is an
  authenticated call to the host. Ask, or run the host's own CLI with the developer watching.
- A `local network` remote can be a Forgejo, a NAS or a bare SSH box, and the report cannot tell which.

## The shapes

| Shape | How a change travels | Where the gate runs | PR template |
|---|---|---|---|
| Hosted only | branch, PR on the host, CI, gate, merge | CI job and `make review-gate` | `.github/PULL_REQUEST_TEMPLATE.md` |
| Local forge plus remote | branch, Forgejo PR, local CI, gate, merge; publish deliberately | local CI and make | `.forgejo/PULL_REQUEST_TEMPLATE.md` |
| Local git only | branch, gate, merge locally | `make review-gate`, optionally a hook | none; the review record is the history |
| None | nothing is versioned | nowhere | none |

GitLab reads `.gitlab/merge_request_templates/`. A hook only reaches a clone when it is tracked and
`core.hooksPath` points at it, so a hook in `.git/hooks` protects one checkout and no other.

## Ask

- Which shape for this repo? Default: the shape `forge` already reports; changing it is the developer's
  call, never a cleanup.
- Which repos are public? Default: none. A repo is private until the developer names it public.
- With a local forge plus a remote, what gets published, and when? Default: only the default branch, by
  the developer, after the gate has passed locally.
- Where should the gate run? Default: `make review-gate` in every shape, plus a CI job where there is CI.
- A repo with no git: start one? Default: no. Print `git init` and leave it to the developer.

## May write

`write` actions only: the PR template at the path the chosen forge reads; `docs/agents/source-control.md`
with the real default branch; one `review-gate` target appended to an existing Makefile, as a diff; and
`.digidev/gate.py` vendored as an ordinary write — there is no `gate` command any more. Copy the shape
from `reference/` and adapt it. Every remote, hook path or forge command is printed for the developer
to run.

## Refuses

- Changing a repo's visibility, creating a remote repository, adding or removing a remote, or pushing.
- Sending a repo the developer has not named public to any public host.
- Writing into `.git/`, where nothing is tracked and a clone never sees it.
- A second PR template that disagrees with one the forge already reads.
- Calling a shape wrong. `forge` reports facts; the shape belongs to the developer.

## Consent

One dry-run diffstat per repo covering every file written, plus every command printed for the
developer to run. That diffstat in your message is the consent.

## Done when

- `digidev facts --repo REPO --only forge` shows the template and gate the chosen shape needs, and the public repos
  the developer named are listed in the run report.
- `digidev verify REPO --mutation` exits 0: the gate fails a planted `high` and passes once it is gone.
