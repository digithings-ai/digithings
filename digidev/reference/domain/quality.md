<!-- EXAMPLE — one domain page. Copy to <repo>/docs/agents/quality.md. -->
# Quality

What "done" means, and which shortcuts are not allowed here.

- It does what the description says, and nothing else.
- A test fails before the change and passes after it.
- The full suite passes — the suite, not "the relevant tests".
- Lint and type checks pass, if the project has them.
- No stub, no leftover `TODO`, no commented-out code, no debug print.
- The change description says what was verified, and how.

When one of these is false, say which and why; shipping it quietly is the failure.

## Never

Skipping or loosening a test to make a change pass. Catching an exception to hide a failure. A
function returning a fake value "for now". Commenting code out instead of deleting it. Calling
work complete because the tests you ran passed. A shortcut written down and accepted is a
trade-off; the same shortcut taken silently is a defect.

## Shape

One unit, one purpose: if describing a file needs "and", it does two things. Depend on an
interface, not the internals behind it. A module that is hard to test is badly bounded, not
under-tested. Prefer small duplication over an abstraction that knows both callers. Refactor in
its own change, never in the same commit as a behaviour change.

## Tests

Test behaviour, not implementation. Every bug fix gets a test that reproduces the bug. Prefer a
real dependency to a mock, because a mock proves the mock works. A flaky test is a failing test.
