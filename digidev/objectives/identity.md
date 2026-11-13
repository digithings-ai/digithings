# Objective: identity

**Goal:** `git log` says which tool did what, and the developer is still the one accountable for it.

## Evidence

- `digidev facts --repo REPO --only identity`: the repo and global `user.name` and `user.email`, plus authors,
  committers and `Co-authored-by` trailers over the last 200 commits. It also lists any
  `GIT_AUTHOR_*` or `GIT_COMMITTER_*` key a harness sets in the repo's settings.
- The count of commits with a trailer is the baseline. If it is zero, history cannot say which agent
  did anything.

## Ask

- Which mechanism? Default: a `Co-authored-by: <tool> <address>` trailer on every agent commit, with
  the developer as author. It needs no config and survives every harness. The alternative is a
  per-agent author set in that harness's own env, with the developer as committer.
- What address does each agent use? Default: a `noreply` address per tool, never the developer's own.
- Should signing change? Default: no. An agent never signs with the developer's key.

## May write

One line in the hub naming the trailer each agent adds, as a `write` with `expect:<sha>`. If the
developer chose per-agent authors, also write the `env` keys in that harness's project settings file.
Machine-level git config is printed and never written.

## Refuses

- Rewriting history to re-attribute past commits.
- Setting a global `user.name` or `user.email`, or signing agent commits with the developer's key.
- An agent identity that names a real person.

## Consent

One dry-run diffstat line per file, ending with the exact trailer or author string that will appear
in history. That diffstat in your message is the consent.

## Done when

- After the next commit an agent makes, `digidev facts --repo REPO --only identity` shows the trailer or author
  count one higher, under the identity the developer chose.
- `digidev verify REPO` exits 0.
