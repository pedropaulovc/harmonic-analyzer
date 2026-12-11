"""Small reamed H7 fit class, separate so retunes re-key only this class's users."""

# Fit classes: (upper, lower) offsets in mm, added to the nominal.
# A hole reamed on size with a chucking reamer: +.0005 / .0000 in.
# The nominal is the reamer's size; per-size ownership (on_hand vs to_order /
# not_received) lives in cad/config/shop-equipment/tools-reamers-taps.toml.
REAM_H7 = (0.0127, 0.0)
