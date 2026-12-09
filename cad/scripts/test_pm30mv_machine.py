"""``pm-30mv.fcm``, the FreeCAD machine definition every CAM Job posts through,
held to the shop records it repeats and to the settings HA's posted NC rests
on. Plain JSON, no FreeCAD."""

from __future__ import annotations

import json

import _cam_programs
import _process_plans
import _shop_equipment
import cam_nc

_FCM = json.loads(_cam_programs.MACHINE_PATH.read_text(encoding="utf-8"))
_CONTROLLER = _shop_equipment.merge([_cam_programs.CNC_EQUIPMENT_PATH])["cnc"]["pm-30mv-controller"]
_TRAVEL = _process_plans.load_shop()["machines"]["pm-30mv"]["travel_mm"]


def test_axes_are_the_controllers_travel_and_rates(tmp_path):
    # The machine FreeCAD posts through homes every axis toward + to machine
    # 0 and travels to minus the shop's travel record.
    staged = json.loads(cam_nc.stage_machine(tmp_path).read_text(encoding="utf-8"))
    axes = staged["machine"]["axes"]
    assert sorted(axes) == ["X", "Y", "Z"]
    for name, axis in axes.items():
        key = name.lower()
        assert axis["limits"] == {"min": -_TRAVEL[key], "max": 0.0}, name
        assert axis["max_velocity"] == _CONTROLLER["max_rate_mm_per_min"][key], name
    assert {k: v for k, v in staged.items() if k != "machine"} == {k: v for k, v in _FCM.items() if k != "machine"}


def test_spindle_range_is_the_mills():
    (toolhead,) = _FCM["machine"]["toolheads"]
    (rpm_range,) = _process_plans.load_shop()["machines"]["pm-30mv"]["rpm_ranges"]
    assert toolhead["toolhead_type"] == "rotary"
    assert [toolhead["min_rpm"], toolhead["max_rpm"]] == rpm_range


def test_post_settings_the_posted_nc_rests_on():
    output, processing = _FCM["output"], _FCM["processing"]
    # Inches to 4 places (_gcode.INCH_PLACES), no dated header, no G43 H.
    assert output["units"] == "imperial"
    assert output["precision"]["axis"] == output["precision"]["feed"] == 4
    assert output["header"]["output_header"] is False
    assert output["output_tool_length_offset"] is False
    # The runtime writes every M6 itself: FreeCAD's own would be a second,
    # executable tool change. No canned cycles on the controller; G0 stays G0.
    assert processing["tool_change_format"] == "no_tool_change"
    assert processing["translate_drill_cycles"] is True
    assert processing["translate_rapid_moves"] is False
    # The runtime joins sections at these markers.
    properties = _FCM["postprocessor"]["properties"]
    assert properties["postamble"].splitlines()[0] == "(Begin postamble)"
    assert properties["preamble"].splitlines()[0] == "(Begin preamble)"
