# matplotlib 3.11.1 — licence disposition evidence

Source: no necessity leaf exists (`.agent-tmp/necessity/matplotlib/` was not produced for digithings#149); this file records the measured facts supplied for the gate on 2026-11-18/19.

## Disposition

- **NOT SHIPPED for #149** — matplotlib is not in the digisearch closure.
- The only consumers are the digigraph and digiquant **visualization extras**, plus images excluded from this release's published closure.
- Not a published-image component: no action, no NOTICE entry and no acceptance decision is required for the digisearch release.
- If a future release ships it (digigraph or digiquant promoted into a published image), it needs its own necessity leaf and its own disposition before it can be accepted.

## Licence facts

- Version: **3.11.1**, from PyPI.
- Licence: a **non-SPDX prose licence** — "License agreement for matplotlib versions 1.3.0 and later", held by the Matplotlib Development Team, PSF-style.
- Because the licence is prose rather than an SPDX expression, it cannot be represented as an SPDX identifier; it is a `LicenseRef`-style entry, not a Tier A identifier.
- Upstream source: https://github.com/matplotlib/matplotlib
- Wheel sha256: `ba8f811b8ddfac493734d6af0b2dff96919d0c28ca0d641858dab4262777c6ea`.

## Bundled components

- **DejaVu fonts** — Bitstream Vera licence, with Arev licence portions.
- **STIX fonts** — SIL OFL-1.1.
- Both font families ship inside the matplotlib package data; their licences differ from the package's own prose licence, so they carry their own attribution obligations.

## Conditions / obligations (conditional — only if ever shipped)

- The prose licence must be reproduced and attributed to the Matplotlib Development Team; it cannot be reduced to an SPDX identifier in a NOTICE.
- The DejaVu fonts require the Bitstream Vera and Arev licence notices to travel with the distribution.
- The STIX fonts require SIL OFL-1.1 compliance: the OFL notice and copyright statement must accompany the fonts.
- Font licences are an attribution tier not currently represented by the licence policy's SPDX tiers, which is a policy gap to close before any release that ships fonts.

## Open items / caveats

- No necessity leaf was run for this package, so reachability was not traced through the lock: the "not in the digisearch closure, only digigraph/digiquant visualization extras and excluded images" statement is the measured fact supplied, not a reproduced dependency trace.
- No inventory row, `notice_status`, member count or wheel member listing is recorded here, because none was measured.
- The exact split of DejaVu coverage between Bitstream Vera and Arev, and the precise OFL-1.1 obligations for the STIX build shipped in this wheel, were not analysed.
- No confirmation of which extras or images would select matplotlib in a future release.

## What this does not cover

- No reachability trace, no closure membership check and no gate run for this package.
- No bundled-component enumeration beyond the two font families named above; any other vendored data in the wheel is unassessed.
- No legal review of the prose licence's interaction with the bundled font licences.
