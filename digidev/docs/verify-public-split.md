# Public verification split

Historical disposition for the installed-gate lookup in `digidev/lib/verify.py`.

## Disposition

The public library does not discover an installed gate by walking parent directories. `installed_gate` reads `DIGIDEV_GATE`. An unset, empty, or missing value means there is no installed gate, and verification uses the kit gate.

The matched path text from the old lookup is withheld.

## Evidence

- Witness `381d590a8cb6716e3f6ec28f5c027496c7c088e3` has the parent walk in `digidev/lib/verify.py`. An AST check of `installed_gate` at that commit finds a `parent` name, a `parent` attribute, and a dotted workspace constant. That check fails.
- Removal `b4b38c2d172ae372219e210e54b1e82a1e43fef3`, message `fix(digidev): take the installed gate from DIGIDEV_GATE`, is an ancestor of this branch. The same AST check passes on this tree. `digidev/lib/verify.py` has no dotted workspace constant.
- One regression test still plants a private-layout directory above a fixture repo and expects `installed_gate` to return `None`. That fixture is the negative test, not a resolver. This note does not repeat its path.
- No auth, NDA, or live-trading paths were edited.

## Outside this repository

An overlay that wants its own gate sets `DIGIDEV_GATE` to that file. The path is not recorded here.
