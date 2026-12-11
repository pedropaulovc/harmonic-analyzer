"""Reamed slide fit class, separate so retunes re-key only this class's users."""

# Fit classes: (upper, lower) offsets in mm, added to the nominal.
# Reamed slide/running fit for a ground rod or arbor over its shared fraction
# nominal: +.0015 / +.0010 in, cut by the over reamer (.2510, .3135, .3760;
# Shars 404-7303 set and tools.reamer-0376 in tools-reamers-taps.toml).
REAM_SLIDE = (0.0381, 0.0254)
