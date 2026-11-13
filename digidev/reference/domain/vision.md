<!-- EXAMPLE — one domain page. Copy to <repo>/docs/agents/vision.md. -->
# Vision and fit

Where the project's direction lives, and how to judge whether a change belongs.

{{VISION_FILES}}

If those files do not exist, say so. Do not invent a vision, a roadmap or a priority order: an
agent that invents direction is worse than one that asks for it.

## The fit test

1. **Which stated priority does this serve?** Cite it by name or number. If you cannot cite one,
   this is not a priority, it is an idea.
2. **Does it violate a stated non-goal?** Then it is a conflict: do not build it, and name the
   non-goal it contradicts.
3. **Is it in the current posture?** If not, it is a horizon item: record it, build nothing.

Stop at the first no. A change description answers question one in a line — `Fit: <priority>` — or,
when it conflicts, `Conflict: <non-goal> — not built`.

## When something does not fit

Say so plainly, once, with the reason, then stop: no flag, no small version of it, no filing it under
"future work" to avoid the conversation. A quiet exception is how a vision dies.

A usable vision lists what the project is **not**, which can be checked; numbers its priorities so a
change can cite one; dates its current posture, so "not now" differs from "never"; and says what
happens when a request conflicts with it. Adjectives are not a vision; exclusions are.
