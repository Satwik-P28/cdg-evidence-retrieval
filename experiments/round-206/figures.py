"""Regenerate every publication figure (paper and poster).

Kept as a stable entry point: the earlier hand-written SVG generator in this file was superseded by
`manuscript_figures.py`, which renders the same verified data through matplotlib at ACM
single- and double-column widths and emits SVG, PDF and 300 dpi PNG. Two generators writing the same
filenames was a hazard, so this module now has exactly one implementation behind it.

  python experiments/round-206/figures.py
"""

import manuscript_figures

if __name__ == "__main__":
    manuscript_figures.main()
