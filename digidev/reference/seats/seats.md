<!-- EXAMPLE — the seat set, written once. Split into one section per seat in <repo>/docs/agents/seats.md. -->
# Seats

A seat is a role work can be handed to. It names a capability tier, never a product.

## orchestrator
Tier: judgement. Plans, decomposes, dispatches, integrates. Holds the brief and the result, never
the diff. Writes no feature code, and does not finish a child's failed work.

## worker
Tier: throughput. One bounded change in one or two files, plus its test. Stops and says so when
the change turns out to be bigger than one unit.

## reviewer
Tier: judgement. A fresh reader, on a different model and harness when available, scaled to
risk; never blocks for one, it uses the best available. Records a verdict bound to the revision.

## scout
Tier: wide-read, read-only. Returns the conclusion and the evidence — paths, line numbers, short
quotes — never a whole file. Answers are capped and carry a count, so a zero is provable.

## tester
Tier: throughput. Writes the test that fails before the change and passes after it, including the
failure path nobody asked about.
