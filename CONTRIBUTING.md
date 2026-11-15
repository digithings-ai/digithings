# Contributing to digithings

Thanks for contributing to digithings.

## Before you start

1. [README.md](README.md) for the quick start.
2. [SECURITY.md](SECURITY.md) for the security rules.
3. [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md).
4. The `ARCHITECTURE.md` in the module you are changing.

Python 3.12 and [uv](https://docs.astral.sh/uv/) are the supported toolchain. Install them, then from a fresh clone:

```bash
uv python install 3.12
make test-baseline
```

That installs the workspace from `uv.lock` and runs the baseline tests. It does not need an API key and it does not make paid model calls. `make test-unit` is the wider unit run. `make test-e2e` needs the stack from `make up`.

## Changes

- Match the surrounding code. Python uses strict type hints. ruff line length is 100, target `py312`.
- LLM outputs use Pydantic v2 models.
- Update the module's `ARCHITECTURE.md` when you change a public interface.
- Do not commit secrets, credentials, or unpublished client material.
- Tests exercise the real behavior. Do not add a test that only asserts true, and do not mock away the path you claim to cover.

## Pull requests

Branch from `develop`:

- `feat/<short-description>`
- `fix/<short-description>`
- `docs/<short-description>`

Open the pull request against `develop`. The title is a [Conventional Commit](https://www.conventionalcommits.org/) with a scope, for example `fix(digillm): retry a timed-out call`. The body follows [.github/PULL_REQUEST_TEMPLATE.md](.github/PULL_REQUEST_TEMPLATE.md). Name the issue it closes, say what changed, and paste the test command and result.

A maintainer reviews the change before it merges. Pull requests are squash-merged.

## Develop merge rule (the maintainer, 15 Oct 2026)

DCO sign-off is dropped entirely. Do not add `Signed-off-by` lines, do not ask for them, and never gate on them.

A pull request is ready to merge into `develop` when:

- The description follows `.github/PULL_REQUEST_TEMPLATE.md`.
- The tests for the change pass.
- Review comments are addressed.

## Questions

Open a GitHub issue and point at the `ARCHITECTURE.md` section you are unsure about. Prefer the more conservative and safer option when the docs disagree.

The license is MIT for copyright. [TRADEMARKS.md](TRADEMARKS.md) says what you may not reuse.
