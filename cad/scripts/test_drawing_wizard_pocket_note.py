"""The Hole Wizard pocket band note follows the callouts a sheet carries (#4643)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

import _drawing_wizard_pocket_note as pocket_note
from _wizard_pocket_band import WIZARD_POCKET_BAND_MM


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
    band = f"{WIZARD_POCKET_BAND_MM / 25.4:.2f}".lstrip("0")
    assert band == ".01"  # the title block's inch .XX row (rulings 2026-11-25)
    text = pocket_note.wizard_pocket_note_text
    assert text(["hw-cbdia", "hw-cbdepth", "hw-cbdia"]) == "CBORE DIA AND DEPTH ±.01"
    # A depth that prints its own band is not restated (MHA-DT-21's post).
    assert text(["hw-cbdia"]) == "CBORE DIA ±.01"
    assert text(["hw-cskdia"]) == "CSK DIA ±.01"
    assert text(["hw-cskdia", "hw-cbdia"]) == "CBORE / CSK DIA ±.01"
    assert text(["hw-cskdia", "hw-cbdia", "hw-cbdepth"]) == "CBORE DIA AND DEPTH, CSK DIA ±.01"


def test_a_place_for_the_note_on_a_sheet_that_needs_none_is_refused():
    with pytest.raises(RuntimeError, match="no\\s+counterbore or countersink callout"):
        pocket_note.note_wizard_pocket_band(
            SimpleNamespace(), [_view("top")], sheet_name="Sheet1", note_xy=(0.02, 0.05)
        )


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
            SimpleNamespace(), views, sheet_name="Sheet1", note_xy=None
        )
