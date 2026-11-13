# Objective: secrets

**Goal:** an agent can obtain a value without it entering the repo, a transcript or a commit.

## Evidence

Run `digidev audit --repo .` for the instruction files and `digidev facts --repo . --only secrets` for the
env files. The second reports every env file and whether git tracks it, which secret tools are
installed, and which mechanism it recommends. A tracked env file
is the finding that matters: the secret is already in history.

## Ask

- Shared across projects, per project, or fetched from a vault? Default: the vault already
  installed, in the order 1Password, Bitwarden, Keychain, sops; otherwise per-project env files.
- If more than one vault is installed, which one? Default: the first in that order.
- Is any tracked env file intentional? Default: no, and it gets removed from the index with a
  note that the values are still in history and must be rotated.

## May write

- `docs/agents/secrets.md` — how an agent obtains a value *in this repo*. It names the
  command, never the value.
- `.gitignore` entries for the env files the inventory found.
- `<name>.env.example` with the variable names and no values.

## Refuses

- Writing a secret into any file, including the generated doc.
- Reading a secret to check it works.
- Adding a tracked env file to `.gitignore` and calling the problem solved: it is still in
  history, and that has to be said out loud.

## Consent

Each file this objective writes is one `write` action, shown as a line of the dry-run diffstat.
Nothing is written until the developer answers.

## Done when

`digidev facts --repo . --only secrets` reports no tracked env file. Anything that was is
either removed from the index with a note about history, or confirmed as intentional. And no
file the agent wrote contains a literal credential.

## The rule

If an agent cannot obtain a value, it asks the developer. It is never handed one.
