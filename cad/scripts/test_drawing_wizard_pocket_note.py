"""The Hole Wizard pocket band note follows the callouts a sheet carries (#4643)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

import _drawing_wizard_pocket_note as pocket_note
from _wizard_pocket_band import WIZARD_POCKET_BAND_MM
import _title_block_units


def _variable(name: str, *, places: int = 3, tolerance: int = 0) -> SimpleNamespace:
    return SimpleNamespace(VariableName=name, Precision=places, ToleranceType=tolerance)


def _callout(definition: str, *variables: SimpleNamespace) -> SimpleNamespace:
    return SimpleNamespace(
        IsHoleCallout=lambda: True,
        GetText=lambda part: definition if part == 5 else "",
        GetHoleCalloutVariables=lambda: variables,
    )


def _view(name: str, *displays: SimpleNamespace) -> SimpleNamespace:
    return SimpleNamespace(Name=name, GetDisplayDimensions=lambda: displays)


@pytest.fixture(autouse=True)
def _plain_objects(monkeypatch):
    monkeypatch.setattr(pocket_note, "_early_bound", lambda obj, *_a: obj)
    monkeypatch.setattr(pocket_note, "_callout_variable", lambda raw: raw)


_CBORE = "<MOD-DIAM> <hw-thruholedia> THRU\n<HOLE-SPOT><MOD-DIAM> <hw-cbdia> <HOLE-DEPTH> <hw-cbdepth>"


def test_only_a_three_place_pocket_with_no_band_of_its_own_needs_the_note():
    plain_dimension = SimpleNamespace(IsHoleCallout=lambda: False)
    views = [
        _view(
            "top",
            plain_dimension,
            _callout(_CBORE, _variable("hw-thruholedia"), _variable("hw-cbdia"),
                     _variable("hw-cbdepth", tolerance=4)),  # depth prints its own band
        ),
        _view("two place", _callout(_CBORE, _variable("hw-cbdia", places=2),
                                    _variable("hw-cbdepth", places=2))),
        # A pocket variable the callout text no longer prints is not on the sheet.
        _view("drill row only", _callout("<MOD-DIAM> <hw-thruholedia> THRU",
                                         _variable("hw-cbdia"), _variable("hw-cbdepth"))),
        _view("sink", _callout("<HOLE-SINK><MOD-DIAM> <hw-cskdia> X <hw-cskang>",
                               _variable("hw-cskdia"), _variable("hw-cskang"))),
    ]
    assert pocket_note.unbanded_wizard_pockets(views) == [
        ("top", "hw-cbdia"),
        ("sink", "hw-cskdia"),
    ]


def test_the_note_names_the_sizes_left_to_the_band_and_the_band_the_guards_read():
    # The sheet's .XX row, which finalize_drawing hands over as printed, is the
    # band the pocket guards read (rulings 2026-11-25).
    band = _title_block_units.linear_band_display(2, unit="in")
    assert band == "±" + f"{WIZARD_POCKET_BAND_MM / 25.4:.2f}".lstrip("0") == "±.01"

    def text(variables):
        return pocket_note.wizard_pocket_note_text(variables, band)

    assert text(["hw-cbdia", "hw-cbdepth", "hw-cbdia"]) == "CBORE DIA AND DEPTH ±.01"
    # A depth that prints its own band is not restated (MHA-DT-21's post).
    assert text(["hw-cbdia"]) == "CBORE DIA ±.01"
    assert text(["hw-cskdia"]) == "CSK DIA ±.01"
    assert text(["hw-cskdia", "hw-cbdia"]) == "CBORE / CSK DIA ±.01"
    assert text(["hw-cskdia", "hw-cbdia", "hw-cbdepth"]) == "CBORE DIA AND DEPTH, CSK DIA ±.01"


def test_a_place_for_the_note_on_a_sheet_that_needs_none_is_refused():
    with pytest.raises(RuntimeError, match="no\\s+counterbore or countersink callout"):
        pocket_note.note_wizard_pocket_band(
            SimpleNamespace(), [_view("top")], sheet_name="Sheet1", band="±.01",
            note_xy=(0.02, 0.05),
        )


class _Sheet:
    """A drawing whose note insertion records where the note belongs."""

    def __init__(self, *, leaves_view: bool = True, position_takes: bool = True):
        self.ActiveDrawingView = object()
        self._leaves_view, self._position_takes = leaves_view, position_takes
        self.inserted: list[tuple[str, bool]] = []
        self.position = (0.0, 0.0, 0.0)

    def ActivateView(self, name):
        if name == "" and self._leaves_view:
            self.ActiveDrawingView = None
        return True

    def ClearSelection2(self, _all):
        return True

    def InsertNote(self, text):
        self.inserted.append((text, self.ActiveDrawingView is None))
        return SimpleNamespace(GetAnnotation=lambda: self)

    def SetPosition(self, x, y, z):
        if self._position_takes:
            self.position = (x, y, z)
        return self._position_takes

    def GetPosition(self):
        return self.position


def _note_on(sheet: _Sheet, monkeypatch):
    monkeypatch.setattr(
        pocket_note.add_note.__globals__["_sw_type_info"],
        "early_bound_or_flag",
        lambda obj, *_a: obj,
    )
    adapter = SimpleNamespace(
        currentModel=sheet, _attempt=lambda call, default=None: call()
    )
    views = [_view("top", _callout(_CBORE, _variable("hw-cbdia"), _variable("hw-cbdepth")))]
    return pocket_note.note_wizard_pocket_band(
        adapter, views, sheet_name="Sheet1", band="±.01", note_xy=(0.02, 0.05)
    )


def test_the_note_is_the_sheets_own_and_lands_where_the_recipe_put_it(monkeypatch):
    """Codjiflo on #4679: a recipe that left a view active would hand the
    note to that view, and a position that did not take was only a warning."""
    sheet = _Sheet()
    _note_on(sheet, monkeypatch)
    assert sheet.inserted == [("CBORE DIA AND DEPTH ±.01", True)]
    assert sheet.position[:2] == (0.02, 0.05)

    with pytest.raises(RuntimeError, match="cannot leave view context"):
        _note_on(_Sheet(leaves_view=False), monkeypatch)
    with pytest.raises(RuntimeError, match="not \\(0.02, 0.05\\)"):
        _note_on(_Sheet(position_takes=False), monkeypatch)


def test_a_hand_written_callout_is_not_asked_for_wizard_variables():
    """MHA-DT-11's reamed bore: ``GetHoleCalloutVariables`` raises on a callout
    that carries no wizard variables, and it has no pocket to band."""

    def refuses():
        raise RuntimeError("Bad variable type.")

    reamed = SimpleNamespace(
        IsHoleCallout=lambda: True,
        GetText=lambda part: "2X <MOD-DIAM>\n REAM THRU" if part == 5 else "",
        GetHoleCalloutVariables=refuses,
    )
    assert pocket_note.unbanded_wizard_pockets([_view("front", reamed)]) == []


def test_an_unbanded_pocket_on_a_sheet_with_no_place_for_the_note_is_refused():
    views = [_view("top", _callout(_CBORE, _variable("hw-cbdia"), _variable("hw-cbdepth")))]
    with pytest.raises(RuntimeError, match="CBORE DIA AND DEPTH ±.01.*wizard_pocket_note_xy"):
        pocket_note.note_wizard_pocket_band(
            SimpleNamespace(), views, sheet_name="Sheet1", band="±.01", note_xy=None
        )
