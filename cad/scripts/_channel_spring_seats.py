"""Channel-spring pose, force and calibrated native seat lookup.

Split out of ``settled_spring_seats`` and ``spring_mount_geom`` (#3235) so
``ch_vn_channel_spring_installed_spec`` (and therefore
``part:ch_vn_channel_spring_installed`` and its drawing) reads only channel-
spring data and never pulls the counter-spring / gooseneck modules
(``sm_gooseneck_geom``, ``sm_vn_gooseneck_shoulder_screw_spec``,
``sm_gooseneck_spring_joint``, ``sm_vn_counter_spring_stock_geom``) into its
rebuild closure.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from numbers import Real
from typing import Literal

import _config
import channel_kinematics
import ch_channel_lever_spec
import ch_vn_channel_spring_stock_geom as channel_stock
import sm_summing_lever_interface as lever
from _hole_spec import blind_cut_dia_mm
from stock_anchor_geom import ANCHOR_9489T111
from top_frame_plane import KNIFE_Y

KNIFE = (-15.0, KNIFE_Y)
KNIFE_CONTACT_Y = KNIFE[1] + lever.HEX_H / 2.0
# The coefficient slab is centred on the knife/trunnion axis (#2129).
# The spring-anchor seats follow its authored faces.
PLATE_TOP_Y = KNIFE[1] + lever.COEFFICIENT_TOP_Y
PLATE_BOTTOM_Y = KNIFE[1] + lever.COEFFICIENT_BOTTOM_Y
CHANNEL_ANCHOR_XY = (
    KNIFE[0] + lever.HOLE_X,
    PLATE_TOP_Y - ANCHOR_9489T111.thread_start_y_mm,
)

_channel = _config.parts("ch-vn-channel-spring-installed")
CHANNEL_RATE_N_PER_MM = float(_channel["spring_rate_n_per_mm"])
CHANNEL_INITIAL_TENSION_N = float(_channel["initial_tension_n"])

_CHANNEL_INNER_R = channel_stock.COIL_ID_MM / 2.0
_CHANNEL_LOWER_OFFSET = ANCHOR_9489T111.eye_id_mm / 2.0 + _CHANNEL_INNER_R
_CHANNEL_UPPER_DROP = (
    math.sqrt(_CHANNEL_INNER_R**2 - (ch_channel_lever_spec.LEVER_THICKNESS / 2.0) ** 2)
    + blind_cut_dia_mm(ch_channel_lever_spec.SPRING_EYE_HOLE_SPEC) / 2.0
)

_UNIT_AXIS_ABS_TOL = 1e-12
_CENTRE_ABS_TOL_MM = 1e-9
_VALID_CLOCKINGS = ("standard", "half_turn")


@dataclass(frozen=True, slots=True)
class SpringPose:
    length_mm: float
    lower_eye_xy: tuple[float, float]
    upper_eye_xy: tuple[float, float]
    axis_xy: tuple[float, float]
    centre_xy: tuple[float, float]
    clocking: Literal["standard", "half_turn"] = "standard"

    @property
    def moment_arm_mm(self) -> float:
        """Signed perpendicular arm about the actual knife contact line."""
        x, y = self.lower_eye_xy
        ux, uy = self.axis_xy
        return (x - KNIFE[0]) * uy - (y - KNIFE_CONTACT_Y) * ux

    @property
    def rotation_rows(self) -> list[list[float]]:
        """Map the vendor coil frame, including the selected end clocking."""
        ux, uy = self.axis_xy
        sign = -1.0 if self.clocking == "half_turn" else 1.0
        return [[ux, uy, 0.0], [0.0, 0.0, sign], [sign * uy, -sign * ux, 0.0]]


def _pose(
    length: float,
    lower: tuple[float, float],
    upper: tuple[float, float],
    axis: tuple[float, float],
    *,
    clocking: Literal["standard", "half_turn"] = "standard",
) -> SpringPose:
    return SpringPose(
        length,
        lower,
        upper,
        axis,
        ((lower[0] + upper[0]) / 2.0, (lower[1] + upper[1]) / 2.0),
        clocking,
    )


def channel_pose(amplitude: float = 0.0) -> SpringPose:
    """Catalog-nominal seed; assembly builders resolve the native end surfaces."""
    hx, hy = channel_kinematics.spring_hole_xy(amplitude)
    ax, ay = CHANNEL_ANCHOR_XY
    dx, dy = hx - ax, hy - ay
    span = math.hypot(dx, dy)
    ux, uy = dx / span, dy / span
    lower = (ax + ux * _CHANNEL_LOWER_OFFSET, ay + uy * _CHANNEL_LOWER_OFFSET)
    upper = (hx - ux * _CHANNEL_UPPER_DROP, hy - uy * _CHANNEL_UPPER_DROP)
    length = channel_stock.check_length_mm(
        span - _CHANNEL_LOWER_OFFSET - _CHANNEL_UPPER_DROP + channel_stock.COIL_ID_MM
    )
    return _pose(length, lower, upper, (ux, uy))


def channel_force_n(
    length_mm: float,
    *,
    rate_n_per_mm: float = CHANNEL_RATE_N_PER_MM,
    initial_tension_n: float = CHANNEL_INITIAL_TENSION_N,
) -> float:
    """Catalog extension branch; at free length its endpoint is initial tension."""
    length = channel_stock.check_length_mm(length_mm)
    return initial_tension_n + rate_n_per_mm * (
        length - channel_stock.FREE_LENGTH_MM
    )


CHANNEL_NOMINAL_POSE = channel_pose()


def _pose_number(value: object, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, Real):
        raise ValueError(f"Calibrated native spring {label} must be a finite number")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"Calibrated native spring {label} must be a finite number")
    return number


def _pose_xy(value: object, label: str) -> tuple[float, float]:
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise ValueError(
            f"Calibrated native spring {label} must contain exactly two finite numbers"
        )
    if any(
        isinstance(component, bool) or not isinstance(component, Real)
        for component in value
    ):
        raise ValueError(
            f"Calibrated native spring {label} must contain exactly two finite numbers"
        )
    xy = (float(value[0]), float(value[1]))
    if not all(math.isfinite(component) for component in xy):
        raise ValueError(
            f"Calibrated native spring {label} must contain exactly two finite numbers"
        )
    return xy


def _spring_pose(values: dict, *, expected_clocking: str) -> SpringPose:
    length_mm = _pose_number(values["length_mm"], "length")
    if length_mm <= 0.0:
        raise ValueError("Calibrated native spring length must be positive")
    lower_eye_xy = _pose_xy(values["lower_eye_xy"], "lower_eye_xy")
    upper_eye_xy = _pose_xy(values["upper_eye_xy"], "upper_eye_xy")
    axis_xy = _pose_xy(values["axis_xy"], "axis_xy")
    centre_xy = _pose_xy(values["centre_xy"], "centre_xy")
    if not math.isclose(
        math.hypot(*axis_xy), 1.0, rel_tol=0.0, abs_tol=_UNIT_AXIS_ABS_TOL
    ):
        raise ValueError("Calibrated native spring axis_xy must be unit length")
    midpoint_xy = (
        (lower_eye_xy[0] + upper_eye_xy[0]) / 2.0,
        (lower_eye_xy[1] + upper_eye_xy[1]) / 2.0,
    )
    if any(
        not math.isclose(actual, expected, rel_tol=0.0, abs_tol=_CENTRE_ABS_TOL_MM)
        for actual, expected in zip(centre_xy, midpoint_xy, strict=True)
    ):
        raise ValueError(
            "Calibrated native spring centre_xy must match the eye-point midpoint"
        )
    eye_delta_xy = (
        upper_eye_xy[0] - lower_eye_xy[0],
        upper_eye_xy[1] - lower_eye_xy[1],
    )
    eye_span_mm = math.hypot(*eye_delta_xy)
    cross = axis_xy[0] * eye_delta_xy[1] - axis_xy[1] * eye_delta_xy[0]
    dot = axis_xy[0] * eye_delta_xy[0] + axis_xy[1] * eye_delta_xy[1]
    if (
        eye_span_mm == 0.0
        or not math.isclose(
            cross,
            0.0,
            rel_tol=0.0,
            abs_tol=_UNIT_AXIS_ABS_TOL * eye_span_mm,
        )
        or dot <= 0.0
    ):
        raise ValueError(
            "Calibrated native spring axis_xy must be parallel and co-directed "
            "with the eye-point vector"
        )
    clocking = values["clocking"]
    if clocking not in _VALID_CLOCKINGS:
        raise ValueError(
            "Calibrated native spring clocking must be 'standard' or 'half_turn'"
        )
    if clocking != expected_clocking:
        raise ValueError(
            f"Calibrated native spring clocking must be {expected_clocking!r}"
        )
    return SpringPose(
        length_mm=length_mm,
        lower_eye_xy=lower_eye_xy,
        upper_eye_xy=upper_eye_xy,
        axis_xy=axis_xy,
        centre_xy=centre_xy,
        clocking=clocking,
    )


@dataclass(frozen=True, slots=True)
class SettledSpring:
    pose: SpringPose
    lower_maximum_distance_mm: float
    upper_maximum_distance_mm: float


def _active_preset() -> dict:
    name = _config.machine("amplitude", "preset")
    presets = _config.machine("springs", "presets")
    if name not in presets:
        raise ValueError(f"No native spring calibration for preset {name!r}")
    preset = presets[name]
    if _config.amplitudes() != preset["amplitudes_mm"]:
        raise ValueError(
            f"Preset {name!r} does not match its calibrated amplitude vector; "
            "use the exact stations in machine/springs.yaml. "
            "Uncalibrated amplitudes are not fitted or interpolated."
        )
    return preset


def _maximum_distance(measured_mm: float) -> float:
    measured_mm = float(measured_mm)
    if not math.isfinite(measured_mm) or measured_mm < 0.0:
        raise ValueError(
            "Calibrated native contact distance must be finite and nonnegative"
        )
    guard = float(_config.machine("springs", "native_distance_guard_mm"))
    resolution = float(_config.machine("springs", "calibration_resolution_mm"))
    if not math.isfinite(guard) or guard <= 0.0:
        raise ValueError("Native contact distance guard must be finite and positive")
    if not math.isfinite(resolution) or resolution <= 0.0:
        raise ValueError(
            "Native contact calibration resolution must be finite and positive"
        )
    # These bound readback uncertainty; they never offset a component placement.
    return max(guard, measured_mm + resolution)


def _spring(record: dict, *, expected_clocking: str) -> SettledSpring:
    pose = _spring_pose(record["pose"], expected_clocking=expected_clocking)
    distances = record["final_distance_mm"]
    return SettledSpring(
        pose,
        _maximum_distance(distances["lower"]),
        _maximum_distance(distances["upper"]),
    )


def channel_seat(amplitude_mm: float) -> SettledSpring:
    """Return the measured placement for an exact calibrated channel station."""
    _active_preset()
    for record in _config.machine("springs", "channel_seats"):
        if amplitude_mm == record["amplitude_mm"]:
            return _spring(record, expected_clocking="standard")
    raise ValueError(f"No native spring calibration for amplitude {amplitude_mm!r} mm")
