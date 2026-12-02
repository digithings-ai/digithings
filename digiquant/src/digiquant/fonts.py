"""The one place the client-facing tearsheet names its monospace face (REF-2375).

The tearsheet is generated HTML, not a Next.js app, so it has no ``next/font``
config. The mono face is ``digimono``: OpenMono v1.001 (SIL OFL 1.1, Anomaly),
vendored unmodified in ``packages/digifonts``. OpenMono is not on Google Fonts,
so :data:`MONO_FONT_FACE_CSS` embeds the woff2 files as data URIs when the repo
copy is present; without it the stack falls back to the system mono. Every mono surface here — the page CSS and the Plotly
layouts — reads :data:`MONO_FONT_STACK` from this module.

Swap the tearsheet mono face by editing :data:`MONO_FONT_FAMILY` on one line.
``MONO_FONT_STACK`` and ``MONO_FONT_FACE_CSS`` follow it. The web apps do the
same through ``apps/<app>/app/fonts.ts``; see "Fonts per surface" in
``packages/ui/design/README.md``.

OpenMono covers U+25B8, U+25BE and U+2318, but the chain after the face stays a
real one for machines that never load the web font — it is the same fallback
list ``packages/ui/design/tokens.css`` uses.
"""

from __future__ import annotations

import base64
from pathlib import Path

#: The one line to edit when the tearsheet's mono face changes.
MONO_FONT_FAMILY = "OpenMono"

#: CSS/Plotly font stack. First family wins when it loads; the rest cover the
#: glyphs :data:`MONO_FONT_FAMILY` lacks and machines that never fetch the web
#: font. Keep in step with ``--font-stack-mono`` in ``packages/ui/design/tokens.css``.
MONO_FONT_STACK = (
    f"'{MONO_FONT_FAMILY}', ui-monospace, 'SF Mono', Menlo, Consolas, "
    "'DejaVu Sans Mono', 'Segoe UI Symbol', monospace"
)

#: Google Fonts request for the tearsheet's sans face only. ``IBM Plex Sans``
#: stays: the sans face did not change in REF-2375. The mono face is embedded.
GOOGLE_FONTS_HREF = (
    "https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:wght@300;400;500;600&display=swap"
)

#: The vendored digimono woff2 files (repo checkout only; a wheel has none).
_DIGIMONO_DIR = (
    Path(__file__).resolve().parents[3] / "packages" / "digifonts" / "fonts" / "openmono" / "woff2"
)
_DIGIMONO_WEIGHTS = {400: "Regular", 500: "Medium", 600: "SemiBold"}


def _font_face_css() -> str:
    rules = []
    for weight, name in _DIGIMONO_WEIGHTS.items():
        path = _DIGIMONO_DIR / f"OpenMono-{name}.woff2"
        if not path.is_file():
            return ""
        data = base64.b64encode(path.read_bytes()).decode("ascii")
        rules.append(
            f"@font-face{{font-family:'{MONO_FONT_FAMILY}';"
            f"src:url(data:font/woff2;base64,{data}) format('woff2');"
            f"font-weight:{weight};font-style:normal;font-display:swap}}"
        )
    return "\n".join(rules)


#: ``@font-face`` rules for :data:`MONO_FONT_FAMILY`, or "" when the files are absent.
MONO_FONT_FACE_CSS = _font_face_css()
