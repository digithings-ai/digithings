# Motion rules


Sources: emil-design-eng skill, the profile tokens (`--ease`, `--duration-*`), and the 2026-11 film polish pass.

## Curves and timing
- Entrances: strong ease-out `cubic-bezier(.23, 1, .32, 1)`. Moves on screen: ease-in-out `cubic-bezier(.77, 0, .175, 1)`. UI default: `--ease` `cubic-bezier(.22, 1, .36, 1)`.
- UI: hover 0.18 s, reveal 0.6 s, build 1.4 s (tokens). Nothing in UI longer than 0.6 s unless it is a build.
- Film: a readable hold after every reveal (≥ 1.0 s for a caption, ≥ 0.6 s for a diagram state).

## Choreography
- One entrance per container. A container enters once; its children do not stagger in on their own.
- Non-uniform staggers when several peers must appear (logo rows, puzzle pieces), never a metronome.
- Roles per beat: one lead, one support, the rest decoration. Decoration never moves faster than the lead.
- Flashes get at least a 3-frame attack at 30 fps; no one-frame luma jumps.
- Build from a single point: shapes grow from the shared hot point and return to it.

## Density
- Film: at most one diagram and one logo row per beat; captions ≥ 30 units on 1280×720; labels 18–22 units.
- Only labels that carry the story. No "optional", "live", "beta", "default" tags in marketing.

## Accessibility
- Every effect honours `prefers-reduced-motion` (static end state, no loops).
- Motion answers a person's action or draws attention once; no ambient loops behind reading text.

---

# Film system

One master, cut into everything else. Never cut a teaser or module film before the master is approved.

## Grammar
- Silent unless the brief says otherwise. 1600×900 export from a 1280×720 authoring canvas on an 8-unit grid, 96-unit shared left margin. 30 fps, H.264 High, yuv420p, no audio stream.
- **Hot point**: the centre point is the first frame of the locked close. Every segment starts on it and ends on it, so any segment followed by the close is a clean cut.
- Shared open and shared close. The close is locked once approved; re-render it only with the original renderer and verify by checksum and frame diff.

## Structure (digithings master)
opening → reveal → one segment per module → combine ending → locked close.

## Cuts
- Teaser: opening + reveal + close.
- Module films: one module segment + close.
- Ranges come from the master's cut list (frames, end-exclusive). Recompute when timings change.

## Evidence for every master
Contact sheet, labelled storyboard, QA report (flicker, luma steps, hot-point edges, logo bounds and heights), banned-term grep, logo terms per mark, asset provenance with SHA256, MP4 SHA256, an honest per-segment score.
