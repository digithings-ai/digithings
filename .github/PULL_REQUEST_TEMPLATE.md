## Linked issue

<!--
Name the issue this pull request closes, for example: Closes #123
-->

Closes #

---

## Component

<!-- Check all that apply -->
- [ ] digigraph
- [ ] digiquant
- [ ] digisearch
- [ ] digitrace
- [ ] digibot
- [ ] digibase
- [ ] digikey
- [ ] digichat
- [ ] website / root docs
- [ ] config / infra

## Change type

- [ ] feat — new capability
- [ ] fix — bug fix
- [ ] refactor — restructure without behavior change
- [ ] docs — documentation only
- [ ] test — tests only
- [ ] chore — build, CI, deps

## Summary

<!-- What changed, and why. A few sentences. -->

---

## Testing

<!--
Paste the commands you ran and the result.
Baseline and unit tests do not need an API key and do not make paid model calls:

    uv python install 3.12
    uv run --all-packages --all-extras --frozen pytest -m baseline --tb=short -q
-->

```
```

---

## Review

A reviewer should be able to run the same commands. Say what you did not run.

---

## Human review

Check a box when the change needs a person to look at it before merge.

- [ ] Live-trading path (broker adapters, order submission, execution gates)
- [ ] Auth or cryptography (signing, JWT, scope enforcement)
- [ ] New credential scope on a protected route
- [ ] Code-execution gate
- [ ] New network exposure (a public bind or a new published port)
- [ ] New external service
- [ ] `SECURITY.md` changed
- [ ] New architecture that no `ARCHITECTURE.md` describes yet

**Is human review required?** Yes / No
