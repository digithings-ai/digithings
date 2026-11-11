<!-- EXAMPLE — one domain page. Copy to <repo>/docs/agents/source-control.md. -->
# Source control

How a change travels from a working tree to `{{MAIN_BRANCH}}`: branch, commit, push, check,
review, merge.

Each step has one gate, and none is skipped because the change is small: small changes are the ones
that merge unreviewed. Branch from the current `{{MAIN_BRANCH}}`, not from whatever the working copy
happens to be on, and name the branch after the change rather than the person. One change per
branch — if the diff touches files you never opened, you are on the wrong base.

One commit per reviewable step, because a commit that does two things cannot be reverted cleanly;
the message says why, the diff already says what. Never commit scratch files, secrets or generated
output, and never rewrite history that has been pushed and reviewed.

## Checks

The gate is the check, not your confidence. When it cannot run, run the equivalent locally and record
the exact command and its result in the change description: an unavailable gate is reported, never
assumed green. Never disable, skip or loosen a check to make a change pass; that is the owner's call.

## Merging

Never merge to `{{MAIN_BRANCH}}` unless the owner asked you to, and never approve your own change,
because a self-approval is not a review. Merge when every finding is addressed: blocker and high
fixed, the rest carrying a recorded disposition. Keep individual commits when the history is
meaningful and squash when it is noise, but never force-push a shared branch or amend history
someone else has built on.
