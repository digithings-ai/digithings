<!-- EXAMPLE — the findings record. Write it to <repo>/.agent-tmp/digidev/review.json for the revision you read. -->
# Findings record

`head` is the revision the reviewer actually read; a new commit makes the record stale and the gate
fails, which is the point. `id` is a short handle so a disposition can be argued about later.

```json
{
  "head": "{{HEAD_SHA}}",
  "findings": [
    { "id": "F1", "severity": "blocker", "file": "src/auth/session.py", "line": 42, "summary": "the session token is logged", "disposition": "fixed 4f2c1ab" },
    { "id": "F2", "severity": "nit", "file": "src/api/handlers.py", "line": 118, "summary": "the retry loop has no backoff", "disposition": "deferred #37" }
  ]
}
```

Severities are `blocker`, `high`, `medium`, `low` and `nit`. `blocker` and `high` must read
`fixed <sha>`; the rest may be `wont-fix`, `deferred #<issue>` or `not-applicable`, and every
finding carries one of those. `"findings": []` is a complete record for a clean review.
