"""Drawing surface-finish leaders must qualify their part-owned model face."""

from __future__ import annotations

from dataclasses import dataclass
import math
import re
from typing import Any

import pytest
import solidworks_mcp.adapters

import _drawing_attachment
import _drawing_edge_dimensions
import _drawing_finish
import _drawing_gdt
import _drawing_leader_notes
import _drawing_selection
from _gtol_cone import ConeFace
from _gtol_cylinder import CylinderFace
from _gtol_face import FaceGeometry
import _gtol_face_resolve
from _gtol_frame import gtol_frame_xml
from _gtol_planar import PlanarFace
from _gtol_sphere import SphereFace
from _gtol_torus import TorusFace
from _surface_finish import SurfaceFinishControl


@dataclass
class _Entity:
    faces: tuple[Any, ...] = ()
    face: Any | None = None

    def GetTwoAdjacentFaces2(self) -> tuple[Any, ...]:
        return self.faces

    def GetFace(self) -> Any | None:
        return self.face


def _control() -> SurfaceFinishControl:
    return SurfaceFinishControl("bore", 1.6, CylinderFace(10.0))


def _geometry(face: Any, diameter_mm: float) -> FaceGeometry:
    return FaceGeometry(
        face=face,
        identity=4002,
        parameters=(0.0, 0.0, 0.0, 0.0, 0.0, 1.0, diameter_mm / 2000.0),
        outward_normal=None,
        box=(),
    )


@pytest.mark.parametrize("entity_type", ("EDGE", "SILHOUETTE", "FACE"))
def test_surface_finish_accepts_controlled_face_for_every_entity_path(
    monkeypatch: pytest.MonkeyPatch, entity_type: str
) -> None:
    controlled_face = object()
    other_face = object()
    entity = _Entity(faces=(other_face, controlled_face), face=controlled_face)
    selected = controlled_face if entity_type == "FACE" else entity
    geometries = {
        id(controlled_face): _geometry(controlled_face, 10.0),
        id(other_face): _geometry(other_face, 6.0),
    }
    monkeypatch.setattr(_drawing_finish, "_early_bound", lambda value, _kind: value)
    monkeypatch.setattr(
        "_gtol_face_read.face_geometry", lambda face: geometries[id(face)]
    )

    signatures = _drawing_finish._validate_surface_finish_control_face(
        selected, entity_type=entity_type, control=_control(), label="bearing finish"
    )

    assert any(item["geometry"].face is controlled_face for item in signatures)


@pytest.mark.parametrize("entity_type", ("EDGE", "SILHOUETTE", "FACE"))
def test_surface_finish_rejects_entity_without_controlled_face(
    monkeypatch: pytest.MonkeyPatch, entity_type: str
) -> None:
    wrong_face = object()
    entity = _Entity(faces=(wrong_face,), face=wrong_face)
    selected = wrong_face if entity_type == "FACE" else entity
    monkeypatch.setattr(_drawing_finish, "_early_bound", lambda value, _kind: value)
    monkeypatch.setattr(
        "_gtol_face_read.face_geometry", lambda face: _geometry(face, 6.0)
    )

    with pytest.raises(
        RuntimeError,
        match="selected .* does not touch controlled surface-finish face",
    ):
        _drawing_finish._validate_surface_finish_control_face(
            selected,
            entity_type=entity_type,
            control=_control(),
            label="bearing finish",
        )


def test_surface_finish_rejects_unverifiable_entity_type() -> None:
    with pytest.raises(ValueError, match="expected EDGE, SILHOUETTE, or FACE"):
        _drawing_finish._surface_finish_entity_faces(
            object(), entity_type="VERTEX", label="bearing finish"
        )


def test_add_surface_finish_validates_part_control_without_audit_opt_in(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    selected = object()
    monkeypatch.delenv("HARMONIC_SURFACE_AUDIT", raising=False)
    monkeypatch.setattr(
        _drawing_finish,
        "_select_annotation_entity",
        lambda *_args, **_kwargs: selected,
    )

    def reject(
        entity: Any,
        *,
        entity_type: str,
        control: SurfaceFinishControl,
        label: str,
    ) -> tuple[dict[str, Any], ...]:
        assert entity is selected
        assert entity_type == "EDGE"
        assert control is finish
        assert label == "bearing finish"
        raise RuntimeError("wrong controlled face")

    monkeypatch.setattr(
        _drawing_finish, "_validate_surface_finish_control_face", reject
    )
    finish = _control()

    with pytest.raises(RuntimeError, match="wrong controlled face"):
        _drawing_finish.add_surface_finish(
            object(),
            object(),
            edge_xy=(0.1, 0.1),
            symbol_xy=(0.2, 0.2),
            control=finish,
            label="bearing finish",
        )


class _Annotation:
    """The ``IAnnotation`` readbacks the attachment guard sends."""

    def __init__(
        self,
        entities: tuple[Any, ...],
        types: tuple[int, ...],
        *,
        count: int | None = None,
        leaders: int = 1,
        dangling: bool = False,
        leader_points: tuple[float, ...] = (),
    ) -> None:
        self.entities, self.types = entities, types
        self.count = len(entities) if count is None else count
        self.leaders, self.dangling, self.leader_points = leaders, dangling, leader_points

    def GetAttachedEntities3(self) -> tuple[Any, ...]:  # noqa: N802
        return self.entities

    def GetAttachedEntityCount3(self) -> int:  # noqa: N802
        return self.count

    def GetAttachedEntityTypes(self) -> tuple[int, ...]:  # noqa: N802
        return self.types

    def GetLeaderCount(self) -> int:  # noqa: N802
        return self.leaders

    def IsDangling(self) -> bool:  # noqa: N802
        return self.dangling

    def GetLeaderPointsAtIndex(self, index: int) -> tuple[float, ...]:  # noqa: N802
        assert index == 0
        return self.leader_points


class _Silhouette:
    """An ``ISilhouetteEdge``: identified only through its owning face."""

    def __init__(self, face: Any) -> None:
        self.face = face

    def GetFace(self) -> Any:  # noqa: N802
        return self.face


class _App:
    def IsSame(self, left: Any, right: Any) -> int:  # noqa: N802
        return int(left is right)


class _Adapter:
    swApp = _App()


@pytest.fixture(autouse=True)
def _plain_early_binding(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(_drawing_attachment, "_early_bound", lambda value, _kind: value)
    monkeypatch.setattr(_drawing_edge_dimensions, "_early_bound", lambda value, _kind: value)
    monkeypatch.setattr(_drawing_finish, "_early_bound", lambda value, _kind: value)
    monkeypatch.setattr(_drawing_gdt, "_early_bound", lambda value, _kind: value)
    monkeypatch.setattr(_drawing_leader_notes, "_early_bound", lambda value, _kind: value)
    monkeypatch.setattr(_drawing_selection, "_early_bound", lambda value, _kind: value)


def _guard(annotation: _Annotation, entity: Any, entity_type: str) -> None:
    _drawing_attachment._assert_attached_to(
        _Adapter(), annotation, entity, entity_type=entity_type,
        what="surface-finish symbol", label="bore",
    )


@pytest.mark.parametrize(
    ("entity_type", "code"), (("EDGE", 1), ("FACE", 2), ("SILHOUETTE", 46))
)
def test_attachment_guard_accepts_the_inserted_entity(entity_type: str, code: int) -> None:
    face = object()
    entity = _Silhouette(face) if entity_type == "SILHOUETTE" else object()
    # Another silhouette of the same face (the other flank) is the same
    # attachment as far as identity goes; the leader landing tells them apart.
    attached = _Silhouette(face) if entity_type == "SILHOUETTE" else entity
    _guard(_Annotation((attached,), (code,)), entity, entity_type)


@pytest.mark.parametrize(
    ("entities", "types", "count", "expected"),
    (
        # A moved leader on the sfprobe leaves: IsAttached True, no entity.
        ((), (), 0, "entities=0"),
        # A landing that resolved to the neighbouring edge.
        (("other",), (1,), 1, "same_entity=False"),
        # The count, type and entity readbacks disagree.
        (("edge",), (1,), 0, "count=0"),
        (("edge",), (), 1, "types=()"),
        (("edge",), (2,), 1, "types=(2,)"),
        (("edge", "edge"), (1, 1), 2, "entities=2"),
        ((None,), (0,), 1, "same_entity=False"),
    ),
    ids=(
        "detached", "neighbour", "count-disagrees", "type-missing",
        "type-is-face", "two-entities", "null-entity",
    ),
)
def test_attachment_guard_rejects_a_symbol_off_its_edge(
    entities: tuple[Any, ...], types: tuple[int, ...], count: int, expected: str
) -> None:
    edge, other = object(), object()
    resolved = tuple({"edge": edge, "other": other, None: None}[e] for e in entities)
    with pytest.raises(RuntimeError, match=r"lost its edge attachment \(bore\)") as info:
        _guard(_Annotation(resolved, types, count=count), edge, "EDGE")
    assert expected in str(info.value)


@pytest.mark.parametrize(
    ("leaders", "dangling"), ((0, False), (2, False), (1, True)), ids=("none", "two", "dangling")
)
def test_attachment_guard_requires_one_live_leader(leaders: int, dangling: bool) -> None:
    edge = object()
    with pytest.raises(RuntimeError, match=r"lost its edge attachment \(bore\)"):
        _guard(_Annotation((edge,), (1,), leaders=leaders, dangling=dangling), edge, "EDGE")


@pytest.mark.parametrize(
    ("attached", "types", "expected"),
    (
        # IsSame reads 0 for every silhouette, so the owning faces decide:
        # a silhouette of another face is the neighbouring feature.
        (_Silhouette(object()), (46,), "same_entity=False"),
        # A silhouette that has lost its face cannot be identified.
        (_Silhouette(None), (46,), "same_entity=False"),
        # The type readback says edge, however the entity reads.
        (None, (1,), "types=(1,)"),
    ),
    ids=("other-face", "faceless", "type-is-edge"),
)
def test_silhouette_guard_requires_the_selected_silhouettes_face(
    attached: Any, types: tuple[int, ...], expected: str
) -> None:
    selected = _Silhouette(object())
    attached = selected if attached is None else attached
    with pytest.raises(RuntimeError, match=r"lost its silhouette attachment \(bore\)") as info:
        _guard(_Annotation((attached,), types), selected, "SILHOUETTE")
    assert expected in str(info.value)


def test_face_guard_rejects_a_face_that_is_not_the_selected_one() -> None:
    # The former surface/normal/box fallback accepted any face with the
    # selected face's signature; identity is now IsSame or nothing.
    with pytest.raises(RuntimeError, match=r"lost its face attachment \(bore\)"):
        _guard(_Annotation((object(),), (2,)), object(), "FACE")


def _finish_guard(annotation: _Annotation, picked_face: Any) -> None:
    _drawing_attachment._assert_attached_to(
        _Adapter(),
        annotation,
        None,
        entity_type="SILHOUETTE",
        what="surface-finish symbol",
        label="bore",
        picked_face=picked_face,
    )


def test_finish_guard_survives_a_picked_silhouette_handle_that_re_points() -> None:
    """MHA-DT-13 at a 176.4538 mm arbor (#3478): the picked handle read the
    cylinder at pick time and the north dome after the insertion, while the
    symbol stayed on the cylinder's silhouette."""
    cylinder, dome = object(), object()
    picked = _Silhouette(cylinder)
    picked_face = _drawing_attachment._silhouette_face(picked, label="bore")
    picked.face = dome  # the handle re-points once the symbol is inserted
    annotation = _Annotation((_Silhouette(cylinder),), (46,))
    _drawing_attachment._assert_attached_to(
        _Adapter(),
        annotation,
        picked,
        entity_type="SILHOUETTE",
        what="surface-finish symbol",
        label="bore",
        picked_face=picked_face,
    )


def test_add_surface_finish_survives_silhouette_handle_re_pointing_after_insertion(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """#3481: add_surface_finish captures the picked silhouette's owning face
    before InsertSurfaceFinishSymbol3, so a transient handle that re-points
    during insertion still verifies against the cylinder face."""
    cylinder, dome = object(), object()
    picked = _Silhouette(cylinder)
    annotation = _Annotation((_Silhouette(cylinder),), (46,))
    annotation.SetLeader3 = lambda *_args: 0
    annotation.SetPosition2 = lambda *_args: True

    class _Symbol:
        def __init__(self) -> None:
            self.texts: dict[int, str] = {}

        def SetText(self, idx: int, value: str) -> bool:  # noqa: N802
            self.texts[idx] = value
            return True

        def GetText(self, idx: int) -> str:  # noqa: N802
            return self.texts.get(idx, "")

        def GetSymbol(self) -> int:  # noqa: N802
            return 1

        def GetAnnotation(self) -> _Annotation:  # noqa: N802
            return annotation

    class _Extension:
        def InsertSurfaceFinishSymbol3(self, *_args: Any) -> _Symbol:  # noqa: N802
            picked.face = dome  # re-point the picked handle during insertion
            return _Symbol()

    class _Draw:
        Extension = _Extension()

        def ClearSelection2(self, _all: bool) -> None:  # noqa: N802
            pass

    adapter = type("_Adapter", (), {"swApp": _App(), "currentModel": _Draw()})()
    monkeypatch.setattr(
        solidworks_mcp.adapters.sw_type_info, "early_bound_or_flag", lambda obj, *_: obj
    )
    monkeypatch.setattr(
        _drawing_finish, "_select_annotation_entity", lambda *_args, **_kwargs: picked
    )
    monkeypatch.setattr(_drawing_finish, "rebuild_drawing", lambda *_args, **_kwargs: None)

    symbol = _drawing_finish.add_surface_finish(
        adapter,
        object(),
        edge_xy=(0.1, 0.2),
        symbol_xy=(0.15, 0.25),
        roughness_ra="1.6",
        label="arbor diameter",
        entity_type="SILHOUETTE",
    )
    assert symbol.GetText(8) == "Ra 1.6"


def test_add_surface_finish_rejects_faceless_silhouette_pick(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    inserted = False

    class _Extension:
        def InsertSurfaceFinishSymbol3(self, *_args: Any) -> Any:  # noqa: N802
            nonlocal inserted
            inserted = True
            return None

    class _Draw:
        Extension = _Extension()

    adapter = type("_Adapter", (), {"swApp": _App(), "currentModel": _Draw()})()
    monkeypatch.setattr(
        _drawing_finish,
        "_select_annotation_entity",
        lambda *_args, **_kwargs: _Silhouette(None),
    )

    with pytest.raises(RuntimeError, match=r"picked silhouette has no owning face \(bore\)"):
        _drawing_finish.add_surface_finish(
            adapter,
            object(),
            edge_xy=(0.1, 0.2),
            symbol_xy=(0.15, 0.25),
            roughness_ra="1.6",
            label="bore",
            entity_type="SILHOUETTE",
        )
    assert not inserted


def test_gdt_notes_and_dimensions_survive_silhouette_handle_re_pointing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """#3481: datum tags, feature-control frames, attached notes and measured
    dimensions all capture the picked silhouette's face before insertion."""
    cylinder, dome = object(), object()
    monkeypatch.setattr(
        solidworks_mcp.adapters.sw_type_info, "early_bound_or_flag", lambda obj, *_: obj
    )

    # 1. Datum tag
    picked_datum = _Silhouette(cylinder)
    datum_ann = _Annotation((_Silhouette(cylinder),), (46,), leaders=0)
    datum_ann.SetPosition2 = lambda *_args: True
    datum_ann.GetPosition = lambda: (0.15, 0.25, 0.0)

    class _Tag:
        ForcedShoulder = False
        label = ""

        def SetLabel(self, text: str) -> bool:  # noqa: N802
            self.label = text
            return True

        def GetLabel(self) -> str:  # noqa: N802
            return self.label

        def GetAnnotation(self) -> _Annotation:  # noqa: N802
            return datum_ann

    class _DatumDraw:
        def InsertDatumTag2(self) -> _Tag:  # noqa: N802
            picked_datum.face = dome
            return _Tag()

        def ClearSelection2(self, _all: bool) -> None:  # noqa: N802
            pass

    monkeypatch.setattr(
        _drawing_gdt, "_select_annotation_entity", lambda *_args, **_kwargs: picked_datum
    )
    monkeypatch.setattr(_drawing_gdt, "rebuild_drawing", lambda *_args, **_kwargs: None)
    _drawing_gdt.add_datum_feature(
        type("_Adapter", (), {"swApp": _App(), "currentModel": _DatumDraw()})(),
        object(),
        edge_xy=(0.1, 0.2),
        symbol_xy=(0.15, 0.25),
        datum="A",
        label="arbor datum",
        entity_type="SILHOUETTE",
    )

    # 2. Feature-control frame
    picked_fcf = _Silhouette(cylinder)
    fcf_ann = _Annotation((_Silhouette(cylinder),), (46,), leaders=1)
    fcf_ann.SetLeader3 = lambda *_args: 0
    fcf_ann.SetPosition2 = lambda *_args: True

    class _XmlFrame:
        xml = ""

        def SetSymbolXml(self, xml: str) -> bool:  # noqa: N802
            self.xml = xml
            return True

        def GetSymbolXml(self) -> str:  # noqa: N802
            return self.xml

    frame = _XmlFrame()

    class _Gtol:
        def GetFrameCount(self) -> int:  # noqa: N802
            return 1

        def GetFrame(self, _idx: int) -> _XmlFrame:  # noqa: N802
            return frame

        def GetFormat(self) -> int:  # noqa: N802
            return 2

        def GetAnnotation(self) -> _Annotation:  # noqa: N802
            return fcf_ann

    class _FcfDraw:
        def InsertGtol(self) -> _Gtol:  # noqa: N802
            picked_fcf.face = dome
            return _Gtol()

        def ClearSelection2(self, _all: bool) -> None:  # noqa: N802
            pass

    monkeypatch.setattr(
        _drawing_gdt, "_select_annotation_entity", lambda *_args, **_kwargs: picked_fcf
    )
    _drawing_gdt.add_feature_control_frame(
        type("_Adapter", (), {"swApp": _App(), "currentModel": _FcfDraw()})(),
        object(),
        edge_xy=(0.1, 0.2),
        frame_xy=(0.15, 0.25),
        characteristic="perpendicularity",
        tolerance="0.01",
        datums=("A",),
        label="arbor runout",
        entity_type="SILHOUETTE",
    )

    # 3. Attached note
    picked_note = _Silhouette(cylinder)
    note_ann = _Annotation((_Silhouette(cylinder),), (46,), leaders=1)
    note_ann.SetLeader3 = lambda *_args: 0
    note_ann.SetPosition2 = lambda *_args: True

    class _Note:
        def GetAnnotation(self) -> _Annotation:  # noqa: N802
            return note_ann

    class _NoteDraw:
        def InsertNote(self, _text: str) -> _Note:  # noqa: N802
            picked_note.face = dome
            return _Note()

        def ClearSelection2(self, _all: bool) -> None:  # noqa: N802
            pass

    monkeypatch.setattr(
        _drawing_leader_notes, "_select_view_entity", lambda *_args, **_kwargs: picked_note
    )
    monkeypatch.setattr(
        _drawing_leader_notes, "rebuild_drawing", lambda *_args, **_kwargs: None
    )
    _drawing_leader_notes.add_attached_note(
        type("_Adapter", (), {"swApp": _App(), "currentModel": _NoteDraw()})(),
        object(),
        text="GROUND",
        entity_xy=(0.1, 0.2),
        note_xy=(0.15, 0.25),
        label="arbor note",
        entity_type="SILHOUETTE",
        attached_to=picked_note,
    )

    # 4. Measured dimension with picked_faces captured before insertion
    face_a, face_b = object(), object()
    end_a, end_b = _Silhouette(face_a), _Silhouette(face_b)
    picked_faces = (
        _drawing_attachment._silhouette_face(end_a, label="overall"),
        _drawing_attachment._silhouette_face(end_b, label="overall"),
    )
    end_a.face = dome
    end_b.face = dome
    dim_ann = _Annotation((_Silhouette(face_a), _Silhouette(face_b)), (46, 46))
    dim_model = type("_Dim", (), {"SystemValue": 0.025})()
    dim_display = type(
        "_DisplayDim",
        (),
        {
            "GetAnnotation": lambda self: dim_ann,
            "GetDimension2": lambda self, _idx: dim_model,
        },
    )()
    measured = _drawing_edge_dimensions.assert_dimension_measures(
        _Adapter(),
        dim_display,
        expected_mm=25.0,
        label="overall",
        entities=(end_a, end_b),
        entity_types=("SILHOUETTE", "SILHOUETTE"),
        picked_faces=picked_faces,
    )
    assert measured == pytest.approx(25.0)


@pytest.mark.parametrize(
    ("attached_face", "types", "count", "leaders", "dangling", "expected"),
    (
        ("dome", (46,), 1, 1, False, "same_entity=False"),
        (None, (46,), 1, 1, False, "same_entity=False"),
        ("cylinder", (1,), 1, 1, False, "types=(1,)"),
        ("cylinder", (46,), 0, 1, False, "count=0"),
        ("cylinder", (46,), 1, 0, False, "leaders=0"),
        ("cylinder", (46,), 1, 2, False, "leaders=2"),
        ("cylinder", (46,), 1, 1, True, "dangling=True"),
    ),
    ids=(
        "other-face", "faceless", "type-is-edge", "count-disagrees",
        "no-leader", "two-leaders", "dangling",
    ),
)
def test_finish_guard_still_refuses_a_symbol_off_the_picked_face(
    attached_face: str | None,
    types: tuple[int, ...],
    count: int,
    leaders: int,
    dangling: bool,
    expected: str,
) -> None:
    faces = {"cylinder": object(), "dome": object(), None: None}
    annotation = _Annotation(
        (_Silhouette(faces[attached_face]),), types,
        count=count, leaders=leaders, dangling=dangling,
    )
    with pytest.raises(RuntimeError, match=r"lost its silhouette attachment \(bore\)") as info:
        _finish_guard(annotation, faces["cylinder"])
    assert expected in str(info.value)


def test_finish_guard_refuses_a_detached_or_doubled_symbol() -> None:
    cylinder = object()
    for entities, types in (((), ()), ((_Silhouette(cylinder),) * 2, (46, 46))):
        with pytest.raises(RuntimeError, match="same_entity=False"):
            _finish_guard(_Annotation(entities, types, count=len(entities)), cylinder)


def test_attachment_guard_refuses_a_kind_it_cannot_prove() -> None:
    with pytest.raises(ValueError, match="cannot verify a DIMENSION attachment"):
        _guard(_Annotation((object(),), (14,)), object(), "DIMENSION")


def test_feature_control_frame_refuses_a_dimension_attachment() -> None:
    class _Adapter:
        currentModel = None

    with pytest.raises(ValueError, match="cannot attach to a DIMENSION"):
        _drawing_gdt.add_feature_control_frame(
            _Adapter(), None, edge_xy=(0.0, 0.0), frame_xy=(0.0, 0.0),
            characteristic="perpendicularity", tolerance="0.01", label="runout",
            entity_type="DIMENSION",
        )


class _FrameXml:
    def __init__(self, datums: tuple[str, ...]) -> None:
        self.xml = gtol_frame_xml("position", "0.10", datums=datums, diameter=True)

    def GetSymbolXml(self) -> str:
        return self.xml


class _NamedAnnotation:
    """A frame's or tag's annotation: its name, selection, attachment and print."""

    def __init__(self, name: str, *, selects: bool = True) -> None:
        self.name = name
        self.selects = selects
        self.position = (0.0, 0.0)
        self.attached: tuple[Any, ...] = ()
        self.types: tuple[int, ...] = ()
        self.prints: list[tuple[str, tuple[float, float]]] = []

    def GetName(self) -> str:
        return self.name

    def Select2(self, _append: bool, _mark: int) -> bool:
        return self.selects

    def SetPosition2(self, x: float, y: float, _z: float) -> bool:
        self.position = (x, y)
        return True

    def GetPosition(self) -> tuple[float, float, float]:
        return (*self.position, 0.0)

    def GetAttachedEntities3(self) -> tuple[Any, ...]:
        return self.attached

    def GetAttachedEntityCount3(self) -> int:
        return len(self.attached)

    def GetAttachedEntityTypes(self) -> tuple[int, ...]:
        return self.types

    def GetDisplayData(self) -> Any:
        prints = self.prints

        class _Data:
            def GetTextCount(self) -> int:
                return len(prints)

            def GetTextAtIndex(self, index: int) -> str:
                return prints[index][0]

            def GetTextPositionAtIndex(self, index: int) -> tuple[float, float, float]:
                return (*prints[index][1], 0.0)

        return _Data()


class _FrameGtol:
    def __init__(self, name: str, datums: tuple[str, ...] = ("A",)) -> None:
        self.annotation = _NamedAnnotation(name)
        self.annotation.position = (0.1466, 0.219)
        self.frames = [_FrameXml(datums)]

    def GetAnnotation(self) -> _NamedAnnotation:
        return self.annotation

    def GetFrameCount(self) -> int:
        return len(self.frames)

    def GetFrame(self, index: int) -> _FrameXml:
        return self.frames[index - 1]


class _DatumTag:
    def __init__(self, label: str = "", name: str = "DetailItem900") -> None:
        self.label = label
        self.annotation = _NamedAnnotation(name)

    def SetLabel(self, label: str) -> bool:
        self.label = label
        return True

    def GetLabel(self) -> str:
        return self.label

    def GetAnnotation(self) -> _NamedAnnotation:
        return self.annotation


class _View:
    def __init__(self, tags: tuple[str, ...], frames: tuple[_FrameGtol, ...]) -> None:
        self.tags = [_DatumTag(label) for label in tags]
        self.frames = frames

    def GetDatumTags(self) -> tuple[_DatumTag, ...]:
        return tuple(self.tags)

    def GetGTols(self) -> tuple[_FrameGtol, ...]:
        return self.frames


_DATUM_B_XY = (0.1613, 0.200)


def _frame_relative_print(anchor_y: float) -> Any:
    """The tag's print as farm runs 20261009T182549169Z/185542819Z saw it:
    the letter held at the frame's mid-width (x 0.15997), ``anchor_y`` plus
    the set y plus its 0.72 mm rise; GetPosition reads back (0.0, set y)."""

    def prints(label: str, position: tuple[float, float]) -> list[tuple[str, tuple[float, float]]]:
        return [(label, (0.15997, anchor_y + position[1] + 0.00072))]

    return prints


def _frame_datum(
    monkeypatch: pytest.MonkeyPatch,
    frame: _FrameGtol,
    *,
    attaches_to: Any = "frame",
    selected: tuple[int, Any] | None = None,
    prints: Any = None,
) -> tuple[_DatumTag, list[tuple[float, float]]]:
    """Run add_frame_datum_feature on a fake seat.

    ``attaches_to`` is what the inserted tag is attached to after the rebuild
    ("frame", another object, or None for nothing).  ``selected`` is what the
    selection manager reports (type, object; default the frame).  ``prints``
    maps (letter, set position) to the tag's printed text (default: as the
    farm printed it, y from the frame's bottom edge 0.212).  Returns the tag
    and every position set on it.
    """
    view = _View(("A",), (frame,))
    kind, picked = selected if selected is not None else (13, frame)
    inserted: list[_DatumTag] = []
    placed: list[tuple[float, float]] = []
    printer = _frame_relative_print(0.212) if prints is None else prints

    class _SelectionManager:
        def GetSelectedObjectCount2(self, _mark: int) -> int:
            return 1

        def GetSelectedObjectType3(self, _index: int, _mark: int) -> int:
            return kind

        def GetSelectedObject6(self, _index: int, _mark: int) -> Any:
            return picked

    class _Draw:
        SelectionManager = _SelectionManager()

        def ActivateView(self, _name: str) -> bool:
            return True

        def ClearSelection2(self, _all: bool) -> None:
            pass

        def InsertDatumTag2(self) -> _DatumTag:
            tag = _DatumTag()
            view.tags.append(tag)
            inserted.append(tag)
            return tag

    def rebuild(_adapter: Any, *, label: str) -> None:
        annotation = inserted[-1].annotation
        target = frame if attaches_to == "frame" else attaches_to
        if target is not None:
            annotation.attached = (target,)
            annotation.types = (13,)
        placed.append(annotation.position)
        annotation.prints = printer(inserted[-1].label, annotation.position)
        annotation.position = (0.0, annotation.position[1])

    monkeypatch.setattr(_drawing_gdt, "_early_bound", lambda value, _kind: value)
    monkeypatch.setattr(
        solidworks_mcp.adapters.sw_type_info, "early_bound_or_flag", lambda obj, *_: obj
    )
    monkeypatch.setattr(_drawing_gdt, "view_name", lambda *_: "Drawing View3")
    monkeypatch.setattr(_drawing_gdt, "rebuild_drawing", rebuild)
    tag = _drawing_gdt.add_frame_datum_feature(
        type("_Adapter", (), {"currentModel": _Draw()})(), view, frame, datum="B",
        symbol_xy=_DATUM_B_XY, label="dowel hole pattern datum B",
    )
    return tag, placed


def test_frame_datum_symbol_goes_on_the_frame_it_names(monkeypatch) -> None:
    # Farm run 20261009T182549169Z: Select2 on DetailItem354 attached datum B
    # to it (one entity, type 13, named DetailItem354).
    frame = _FrameGtol("DetailItem354")
    tag, _ = _frame_datum(monkeypatch, frame)
    assert tag.label == "B"
    assert tag.annotation.attached == (frame,)


def test_frame_datum_is_set_from_the_frame_bottom_edge(monkeypatch) -> None:
    # Runs 20261009T182549169Z / 185542819Z: SetPosition2(0.1613, 0.2)
    # printed the letter at (0.15997, 0.41272), 0.2 m above the frame's
    # bottom edge (0.212).  The first position is that offset, and the
    # letter then prints at its place with no correction.
    frame = _FrameGtol("DetailItem354")
    printer = _frame_relative_print(0.212)
    assert printer("B", (0.0, 0.2)) == [("B", (0.15997, pytest.approx(0.41272)))]
    tag, placed = _frame_datum(monkeypatch, frame)
    assert placed == [pytest.approx((0.0, 0.200 - 0.212))]
    (letter, (x, y)), = tag.annotation.prints
    assert (x, y) == pytest.approx((_DATUM_B_XY[0] - 0.00173, _DATUM_B_XY[1] + 0.00072), abs=0.0005)


def test_frame_datum_moves_by_its_printed_miss(monkeypatch) -> None:
    # Were the offset measured from the frame's TOP edge instead, the first
    # print lands 7 mm high and one correction, in the space GetPosition
    # reports, brings the letter to its place.
    tag, placed = _frame_datum(
        monkeypatch, _FrameGtol("DetailItem354"), prints=_frame_relative_print(0.219)
    )
    assert len(placed) == 2
    assert placed[1][1] == pytest.approx(0.200 - 0.212 - 0.007, abs=1e-6)
    (_, (_, y)), = tag.annotation.prints
    assert y == pytest.approx(_DATUM_B_XY[1] + 0.00072, abs=1e-6)


@pytest.mark.parametrize(
    ("case", "match"),
    (
        ("not selectable", r"failed to select the frame DetailItem354"),
        ("other frame", r"selected 1 object\(s\), type 13, name 'DetailItem355'"),
        ("a dimension", r"selected 1 object\(s\), type 14, name ''"),
        ("attached to nothing", r"not attached to its frame DetailItem354 .*count=0"),
        ("attached elsewhere", r"not attached .*attached='DetailItem355'"),
        # The farm's print, wherever the tag is set: the letter never moves.
        ("printed elsewhere", r"datum B does not print where it was placed .*\(0\.15997, 0\.41272\)"),
        ("not printed", r"datum B does not print where it was placed .*printed \[\]"),
    ),
)
def test_frame_datum_symbol_fails_closed_off_its_frame(
    monkeypatch, case: str, match: str
) -> None:
    frame = _FrameGtol("DetailItem354")
    other = _FrameGtol("DetailItem355")
    kwargs: dict[str, Any] = {}
    if case == "not selectable":
        frame.annotation.selects = False
    elif case == "other frame":
        kwargs["selected"] = (13, other)
    elif case == "a dimension":
        kwargs["selected"] = (14, object())
    elif case == "attached to nothing":
        kwargs["attaches_to"] = None
    elif case == "attached elsewhere":
        kwargs["attaches_to"] = other
    elif case == "printed elsewhere":
        kwargs["prints"] = lambda label, _position: [(label, (0.15997, 0.41272))]
    elif case == "not printed":
        kwargs["prints"] = lambda _label, _position: []
    with pytest.raises(RuntimeError, match=match):
        _frame_datum(monkeypatch, frame, **kwargs)


class _DisplayData:
    def __init__(self, texts: list[str]) -> None:
        self.texts = texts

    def GetTextCount(self) -> int:
        return len(self.texts)

    def GetTextAtIndex(self, index: int) -> str:
        return self.texts[index]


def _unescaped(xml: str) -> str:
    # Farm run 20261009T200747541Z: GetSymbolXml reads a letter's symbol code
    # back unescaped, "<DatumLetter>B<MOD-TRANS2></DatumLetter>".
    return xml.replace("&lt;", "<").replace("&gt;", ">")


def _translated_frame(
    monkeypatch: pytest.MonkeyPatch,
    prints: Any,
    *,
    accepts: Any = lambda _xml: True,
    reads_back: Any = _unescaped,
    characteristic: str = "position",
    tolerance: str = "0.05",
    translated: tuple[str, ...] = ("B",),
    outside_disposition: str | None = None,
    migrated: bool = False,
) -> tuple[Any, list[str]]:
    """add_feature_control_frame on a fake seat for the slot frame C|B▷.

    ``prints(xml)`` is the frame's printed text for its current XML;
    ``accepts(xml)`` is SetSymbolXml's answer; ``reads_back(xml)`` is what
    GetSymbolXml returns for it.  Returns the gtol and every XML SOLIDWORKS
    was handed.
    """
    handed: list[str] = []

    class _XmlFrame:
        xml = ""

        def SetSymbolXml(self, xml: str) -> bool:
            handed.append(xml)
            if accepts(xml):
                self.xml = xml
                return True
            return False

        def GetSymbolXml(self) -> str:
            return reads_back(self.xml)

    frame = _XmlFrame()

    class _Annotation:
        def GetAttachedEntityCount3(self) -> int:
            return 1

        def SetLeader3(self, *_args: Any) -> int:
            return 0

        def SetPosition2(self, *_args: Any) -> bool:
            return True

        def GetDisplayData(self) -> _DisplayData:
            return _DisplayData(prints(frame.xml))

    class _Gtol:
        converted = not migrated

        def SetFrameSymbols2(self, *_args: Any) -> None:
            pass

        def SetFrameValues2(
            self, _index: int, value: str, _second: str, *datums: str
        ) -> bool:
            frame.xml = gtol_frame_xml(
                characteristic, value, datums=tuple(d for d in datums if d)
            )
            return True

        def CanConvertFormat(self) -> bool:
            return True

        def ConvertFormat(self) -> int:
            self.converted = True
            return 0

        def GetFrameCount(self) -> int:
            return 1

        def GetFrame(self, _index: int) -> _XmlFrame | None:
            return frame if self.converted else None

        def GetFormat(self) -> int:
            return 2

        def GetAnnotation(self) -> _Annotation:
            return _Annotation()

    gtol = _Gtol()

    class _Draw:
        def InsertGtol(self) -> _Gtol:
            return gtol

        def ClearSelection2(self, _all: bool) -> None:
            pass

    monkeypatch.setattr(
        solidworks_mcp.adapters.sw_type_info, "early_bound_or_flag", lambda obj, *_: obj
    )
    monkeypatch.setattr(_drawing_gdt, "_select_annotation_entity", lambda *_, **__: "rim")
    monkeypatch.setattr(_drawing_gdt, "rebuild_drawing", lambda *_, **__: None)
    monkeypatch.setattr(_drawing_gdt, "_assert_attached_to", lambda *_, **__: None)
    _drawing_gdt.add_feature_control_frame(
        type("_Adapter", (), {"currentModel": _Draw()})(), None,
        edge_xy=(0.1, 0.2), frame_xy=(0.078, 0.218), characteristic=characteristic,
        tolerance=tolerance, datums=("C", "B"), translated=translated,
        outside_disposition=outside_disposition,
        label="knife-hanger rear dowel slot position",
    )
    return gtol, handed


# Farm run 20261009T204136744Z, rear slot frame DetailItem507.
_PRINTED = ["<GTOL-POSI>", "0.05", "C", "B", "<MOD-TRANS2>"]


def test_translated_frame_prints_its_glyph_after_the_letter(monkeypatch) -> None:
    gtol, handed = _translated_frame(monkeypatch, lambda _xml: _PRINTED)
    assert len(handed) == 1
    assert "<DatumLetter>B&lt;MOD-TRANS2&gt;</DatumLetter>" in handed[0]
    assert "Translation" not in handed[0]
    # SOLIDWORKS reads the symbol code back unescaped (run 20261009T200747541Z).
    assert "<DatumLetter>B<MOD-TRANS2></DatumLetter>" in gtol.GetFrame(1).GetSymbolXml()


@pytest.mark.parametrize(
    ("accepts", "prints", "reads_back", "match"),
    (
        (lambda _xml: False, _PRINTED, _unescaped, r"rejected feature-control frame XML"),
        (
            lambda _xml: True,
            _PRINTED,
            lambda xml: xml.replace("&lt;MOD-TRANS2&gt;", ""),
            r"lost its translation modifier",
        ),
        (
            lambda _xml: True,
            [*_PRINTED, "[0,0,0]"],
            _unescaped,
            r"misprints .*prints a translation vector \['\[0,0,0\]'\]",
        ),
        (
            lambda _xml: True,
            ["<GTOL-POSI>", "0.05", "C", "B"],
            _unescaped,
            r"misprints .*prints 0 translation modifier",
        ),
    ),
    ids=("refused", "dropped", "vector", "glyph-less"),
)
def test_translated_frame_fails_closed_unless_it_prints_the_glyph_alone(
    monkeypatch, accepts: Any, prints: list[str], reads_back: Any, match: str
) -> None:
    with pytest.raises(RuntimeError, match=match):
        _translated_frame(
            monkeypatch, lambda _xml: prints, accepts=accepts, reads_back=reads_back
        )



@pytest.mark.parametrize("migrated", (False, True))
@pytest.mark.parametrize("outside", (None, "0", "0.5"))
def test_profile_frame_applies_native_u_including_after_migration(
    monkeypatch, migrated: bool, outside: str | None
) -> None:
    gtol, handed = _translated_frame(
        monkeypatch, lambda _xml: [], characteristic="profile_surface",
        tolerance="0.5", translated=(), outside_disposition=outside,
        migrated=migrated,
    )
    expected = gtol_frame_xml(
        "profile_surface", "0.5", datums=("C", "B"), outside_disposition=outside
    )
    assert handed == ([] if migrated and outside is None else [expected])
    assert _drawing_gdt._gtol_frame_persisted(gtol.GetFrame(1).GetSymbolXml(), expected)


@pytest.mark.parametrize("migrated", (False, True))
@pytest.mark.parametrize("outside", ("0", "0.5"))
@pytest.mark.parametrize("corruption", ("lost", "changed", "duplicate", "invalid"))
def test_profile_frame_fails_closed_when_u_readback_changes(
    monkeypatch, migrated: bool, outside: str, corruption: str
) -> None:
    node = f"<OutsideDisposition>{outside}</OutsideDisposition>"

    def readback(xml: str) -> str:
        replacement = {
            "lost": "",
            "changed": "<OutsideDisposition>0.25</OutsideDisposition>",
            "duplicate": node + node,
            "invalid": "<OutsideDisposition>NaN</OutsideDisposition>",
        }[corruption]
        return xml.replace(node, replacement)

    with pytest.raises(RuntimeError, match="feature-control frame did not persist"):
        _translated_frame(
            monkeypatch, lambda _xml: [], characteristic="profile_surface",
            tolerance="0.5", translated=(), outside_disposition=outside,
            migrated=migrated, reads_back=readback,
        )


@pytest.mark.parametrize("migrated", (False, True))
@pytest.mark.parametrize("outside", ("0", "0.5"))
def test_profile_frame_checks_native_xml_rejection(monkeypatch, migrated, outside) -> None:
    with pytest.raises(RuntimeError, match="rejected feature-control frame XML"):
        _translated_frame(
            monkeypatch, lambda _xml: [], characteristic="profile_surface",
            tolerance="0.5", translated=(), outside_disposition=outside,
            migrated=migrated, accepts=lambda _xml: False,
        )


def test_profile_modifier_is_validated_before_native_side_effects() -> None:
    with pytest.raises(ValueError, match="non-diametral profile"):
        _drawing_gdt.add_feature_control_frame(
            None, None, frame_xy=(0.1, 0.2), characteristic="position",
            tolerance="0.5", outside_disposition="0", label="invalid profile",
        )


def _stacked_frame(
    monkeypatch: pytest.MonkeyPatch,
    lower_reads_back: Any,
    upper_reads_back: Any = lambda xml: xml,
    *,
    composite: bool = False,
    joins: bool = True,
) -> list[str]:
    """add_feature_control_frame on a fake seat for the knife bore's
    ⌖Ø0.20|A|B over a stacked ⊥Ø0.05|B, or with ``composite`` its composite
    ⌖Ø0.20|A|B|C over Ø0.05|A|B|C (``joins``: whether SetCompositeFrame2
    takes); ``upper_reads_back(xml)`` and ``lower_reads_back(xml)`` are what
    each frame's GetSymbolXml returns.  Returns the frames' handed XML.
    """
    handed: list[str] = []
    joined: list[bool] = []

    class _XmlFrame:
        def __init__(self, reads_back: Any) -> None:
            self.xml = ""
            self.reads_back = reads_back

        def SetSymbolXml(self, xml: str) -> bool:
            handed.append(xml)
            self.xml = xml
            return True

        def GetSymbolXml(self) -> str:
            return self.reads_back(self.xml)

    class _Annotation:
        def GetAttachedEntityCount3(self) -> int:
            return 1

        def SetLeader3(self, *_args: Any) -> int:
            return 0

        def SetPosition2(self, *_args: Any) -> bool:
            return True

    class _Gtol:
        def __init__(self) -> None:
            self.frames = [_XmlFrame(upper_reads_back)]

        def GetFrameCount(self) -> int:
            return len(self.frames)

        def AddFrame(self) -> bool:
            self.frames.append(_XmlFrame(lower_reads_back))
            return True

        def GetFrame(self, index: int) -> _XmlFrame:
            return self.frames[index - 1]

        def GetCompositeFrame2(self, _index: int) -> bool:
            return bool(joined)

        def SetCompositeFrame2(self, value: bool, index: int) -> None:
            assert (value, index) == (True, 1)
            if joins:
                joined.append(True)

        def GetFormat(self) -> int:
            return 2

        def GetAnnotation(self) -> _Annotation:
            return _Annotation()

    class _Draw:
        def InsertGtol(self) -> _Gtol:
            return _Gtol()

        def ClearSelection2(self, _all: bool) -> None:
            pass

    monkeypatch.setattr(
        solidworks_mcp.adapters.sw_type_info, "early_bound_or_flag", lambda obj, *_: obj
    )
    monkeypatch.setattr(
        _drawing_gdt, "_select_annotation_entity", lambda *_, **__: "rim"
    )
    monkeypatch.setattr(_drawing_gdt, "rebuild_drawing", lambda *_, **__: None)
    monkeypatch.setattr(_drawing_gdt, "_assert_attached_to", lambda *_, **__: None)
    _drawing_gdt.add_feature_control_frame(
        type("_Adapter", (), {"currentModel": _Draw()})(),
        None,
        edge_xy=(0.1, 0.2),
        frame_xy=(0.15, 0.19),
        characteristic="position",
        tolerance="0.20",
        datums=("A", "B", "C") if composite else ("A", "B"),
        diameter=True,
        lower_frame=(
            ("position", "0.05", ("A", "B", "C"))
            if composite
            else ("perpendicularity", "0.05", ("B",))
        ),
        composite=composite,
        label="knife-bore position",
    )
    return handed


def test_stacked_lower_frame_reads_back_its_exact_signature(monkeypatch) -> None:
    handed = _stacked_frame(monkeypatch, _unescaped)
    assert handed[1] == gtol_frame_xml(
        "perpendicularity", "0.05", datums=("B",), diameter=True
    )


def _shared_symbol_cell(xml: str) -> str:
    # Farm run 20261009T200747541Z: a composite frame's lower segment read
    # back one empty <ToleranceSymbol>; the segments share the symbol cell.
    return re.sub(
        r"<ToleranceSymbol>[^<]*</ToleranceSymbol>", "<ToleranceSymbol />", _unescaped(xml)
    )


def test_composite_frame_joins_and_reads_back_each_segment(monkeypatch) -> None:
    # Owner ruling 2026-10-27 (#2016): the knife bore's composite position.
    handed = _stacked_frame(monkeypatch, _shared_symbol_cell, composite=True)
    assert handed[1] == gtol_frame_xml(
        "position", "0.05", datums=("A", "B", "C"), diameter=True
    )


def test_composite_frame_must_read_back_composite(monkeypatch) -> None:
    with pytest.raises(RuntimeError, match=r"feature-control frame is not composite"):
        _stacked_frame(monkeypatch, _shared_symbol_cell, composite=True, joins=False)


@pytest.mark.parametrize("frame", ("upper", "lower"))
def test_composite_segments_fail_unless_their_signature_persists(
    monkeypatch, frame: str
) -> None:
    lost = _FRAME_CORRUPTIONS["lost-last-datum"]
    reads = []

    def upper_lost_once_joined(xml: str) -> str:
        # The upper segment reads back whole before the join, then loses C.
        reads.append(xml)
        return lost(xml) if len(reads) > 1 else xml

    with pytest.raises(RuntimeError, match=rf"composite {frame} segment did not persist"):
        if frame == "upper":
            _stacked_frame(
                monkeypatch,
                _shared_symbol_cell,
                upper_reads_back=upper_lost_once_joined,
                composite=True,
            )
        else:
            _stacked_frame(
                monkeypatch, lambda xml: _shared_symbol_cell(lost(xml)), composite=True
            )


def test_stacked_frames_still_refuse_an_empty_symbol_cell(monkeypatch) -> None:
    # The default (not composite) keeps the full signature: an empty cell is
    # a lost symbol.
    with pytest.raises(RuntimeError, match=r"stacked lower frame did not persist"):
        _stacked_frame(monkeypatch, _shared_symbol_cell)


def test_composite_needs_a_lower_segment_of_its_characteristic() -> None:
    with pytest.raises(ValueError, match=r"same characteristic"):
        _drawing_gdt.add_feature_control_frame(
            None, None, frame_xy=(0.1, 0.2), characteristic="position",
            tolerance="0.20", lower_frame=("perpendicularity", "0.05", ("A",)),
            composite=True, label="composite",
        )


_FRAME_CORRUPTIONS = {
    # The last datum compartment: the lower frame's B, the upper's B of A|B.
    "lost-last-datum": lambda xml: re.sub(
        r"<DatumCompartment>(?!.*<DatumCompartment>).*</DatumCompartment>", "", xml
    ),
    "tolerance-inside-a-longer-value": lambda xml: re.sub(
        r">(0\.\d+)</PrimaryToleranceValue>", r">\g<1>5</PrimaryToleranceValue>", xml
    ),
    "lost-diameter": lambda xml: xml.replace(
        "<PrimaryRangeSymbol>phi</PrimaryRangeSymbol>", ""
    ),
    "wrong-symbol": lambda xml: re.sub(
        r"<ToleranceSymbol>[^<]*</ToleranceSymbol>",
        "<ToleranceSymbol>GTOL-PARA</ToleranceSymbol>",
        xml,
    ),
    "unparsable": lambda xml: re.sub(
        r"<ToleranceSymbol>[^<]*</ToleranceSymbol>", "", xml
    ),
}


@pytest.mark.parametrize("frame", ("upper", "lower"))
@pytest.mark.parametrize("corruption", tuple(_FRAME_CORRUPTIONS))
def test_frames_fail_unless_their_signature_persists(
    monkeypatch, frame: str, corruption: str
) -> None:
    # CodeRabbit PRRT_kwDOPHDy386rADCQ: a substring readback passed a frame
    # that lost a datum, or whose 0.05 sat inside another value (0.055).
    corrupt = _FRAME_CORRUPTIONS[corruption]
    exact = lambda xml: xml  # noqa: E731
    match = {
        "upper": r"feature-control frame did not persist",
        "lower": r"stacked lower frame did not persist",
    }[frame]
    with pytest.raises(RuntimeError, match=match):
        if frame == "upper":
            _stacked_frame(monkeypatch, exact, upper_reads_back=corrupt)
        else:
            _stacked_frame(monkeypatch, corrupt)


def test_every_frame_datum_must_be_printed_on_the_sheet(monkeypatch) -> None:
    # Farm run 20261009T171439353Z: the knife mount printed the tap and bore
    # frames to A|B with no B on the sheet (only the frame's unprinted datum
    # identifier named it).
    monkeypatch.setattr(_drawing_gdt, "_early_bound", lambda value, _kind: value)
    monkeypatch.setattr(
        solidworks_mcp.adapters.sw_type_info, "early_bound_or_flag", lambda obj, *_: obj
    )
    front = _View(("A",), (_FrameGtol("DetailItem355", ("A", "B")),))
    top = _View((), (_FrameGtol("DetailItem356", ("A",)), _FrameGtol("DetailItem358", ("A", "B"))))
    # Farm run 20261009T200747541Z: a composite frame's lower tier read back
    # with one empty <ToleranceSymbol> (the tiers share the symbol cell); its
    # datums still count.
    composite = _FrameGtol("DetailItem357", ("A",))
    lower = _FrameXml(("A", "C"))
    lower.xml = re.sub(
        r"<ToleranceSymbol>[^<]*</ToleranceSymbol>", "<ToleranceSymbol />", lower.xml
    )
    composite.frames.append(lower)
    top.frames = (*top.frames, composite)
    with pytest.raises(
        RuntimeError,
        match=r"reference datum\(s\) no tag prints: B by \['DetailItem355', 'DetailItem358'\], "
        r"C by \['DetailItem357'\]; tags print \['A'\]",
    ):
        _drawing_gdt.assert_frame_datums_defined((front, top), label="knife mount")
    top.tags = [_DatumTag("B"), _DatumTag("C")]
    _drawing_gdt.assert_frame_datums_defined((front, top), label="knife mount")


@pytest.mark.parametrize(
    ("offset_m", "accepted"),
    (
        # The pinion-bracket pivot-bore finish re-solved 0.61 mm along its edge.
        (0.00061, True),
        # A landing on a neighbouring edge 1.5 mm away passed the old 5 mm bound.
        (0.0015, False),
    ),
    ids=("edge-resolve", "neighbouring-edge"),
)
def test_leader_landing_tolerance_is_one_millimetre(offset_m: float, accepted: bool) -> None:
    requested = (0.2055, 0.1175)
    points = (0.136, 0.106, 0.0, requested[0] + offset_m, requested[1], 0.0)
    check = lambda: _drawing_attachment._assert_leader_lands(  # noqa: E731
        _Annotation((object(),), (1,), leader_points=points), requested,
        what="surface-finish symbol", label="bore",
    )
    if accepted:
        check()
    else:
        with pytest.raises(RuntimeError, match=r"leader attachment moved \(bore\)"):
            check()


# _gtol_face_resolve.resolve_faces: the one raw walk the surface-finish faces come from.
#
# The doubles are raw dispatches, as SolidWorks hands them to the walk: they
# answer ``InvokeTypes`` only and assert the whole (dispid, lcid, flags,
# return type, argument types) header of the SolidWorks 2026 type library
# (flags 1 = method, 2 = property get; 3 = int, 9 = IDispatch, 11 = bool,
# 12 = VARIANT).  A read of a member the walk should not send fails.

GET_FIRST_FACE = (1, 0, 1, (9, 0), ())
GET_NEXT_FACE = (2, 0, 1, (9, 0), ())
GET_SURFACE = (3, 0, 1, (9, 0), ())
GET_BOX = (55, 0, 1, (12, 0), ())
FACE_IN_SURFACE_SENSE = (10, 0, 1, (11, 0), ())
IDENTITY = (9, 0, 1, (3, 0), ())
PARAMETERS = {
    4001: (1, 0, 2, (12, 0), ()),  # PlaneParams
    4002: (2, 0, 2, (12, 0), ()),  # CylinderParams
    4003: (82, 0, 2, (12, 0), ()),  # ConeParams2
    4004: (4, 0, 2, (12, 0), ()),  # SphereParams
    4005: (5, 0, 2, (12, 0), ()),  # TorusParams
}


class _RawDispatch:
    """A bare ``PyIDispatch`` stand-in keyed by dispid; any other header fails."""

    def __init__(self, answers) -> None:
        self.answers = answers
        self.calls: list[tuple[Any, ...]] = []

    def InvokeTypes(self, dispid, lcid, flags, ret_type, arg_types, *args):  # noqa: N802
        header = (dispid, lcid, flags, ret_type, arg_types)
        self.calls.append(header)
        assert dispid in self.answers, f"unexpected dispid {dispid}"
        expected, answer = self.answers[dispid]
        assert header == expected
        return answer(*args) if callable(answer) else answer


_BOX = (-0.01, -0.01, -0.01, 0.01, 0.01, 0.01)


def _raw_face(identity: int, parameters, *, flipped: bool = False) -> _RawDispatch:
    surface = _RawDispatch(
        {
            IDENTITY[0]: (IDENTITY, identity),
            PARAMETERS[identity][0]: (PARAMETERS[identity], parameters),
        }
    )
    face = _RawDispatch(
        {
            GET_SURFACE[0]: (GET_SURFACE, surface),
            GET_BOX[0]: (GET_BOX, _BOX),
            FACE_IN_SURFACE_SENSE[0]: (FACE_IN_SURFACE_SENSE, flipped),
            GET_NEXT_FACE[0]: (GET_NEXT_FACE, lambda: face.following),
        }
    )
    face.surface = surface
    face.identity, face.parameters, face.flipped = identity, parameters, flipped
    face.following = None
    return face


class _Part:
    """The ``IPartDoc`` whose one body's raw face list the walk steps through."""

    def __init__(self, *faces: _RawDispatch) -> None:
        # A returned face is bound through the checked-in makepy wrapper.
        pytest.importorskip("win32com.client")
        for face, following in zip(faces, faces[1:]):
            face.following = following
        self.body = _RawDispatch({GET_FIRST_FACE[0]: (GET_FIRST_FACE, faces[0])})

    def GetBodies2(self, *_args):  # noqa: N802
        return [self.body]


def _faces() -> dict[str, _RawDispatch]:
    return {
        "bore": _raw_face(4002, (0, 0, 0, 0, 0, 1, 0.004)),
        "taper": _raw_face(4003, (0, 0, 0, 1, 0, 0, 0.005, math.radians(30.0), 0, 1, 0)),
        # PlaneParams: normal xyz, root point xyz.  The deck's surface sense
        # is flipped, so its OUTWARD normal is -Z and it sits at -10 mm on it.
        "deck": _raw_face(4001, (0, 0, 1, 0, 0, 0.01), flipped=True),
        "top": _raw_face(4001, (0, 0, 1, 0, 0, 0.02)),
        "rim": _raw_face(4001, (0, 0, 1, 0, 0, 0.02)),
        "ball": _raw_face(4004, (0, 0, 0, 0.003)),
        "torus": _raw_face(4005, (0, 0, 0, 0, 0, 1, 0.01, 0.002)),
    }


_SPECS = {
    "bore": CylinderFace(8.0),
    "taper": ConeFace(30.0),
    "deck": PlanarFace((0.0, 0.0, -1.0), -10.0),
    "ball": SphereFace(6.0),
    "torus": TorusFace(10.0, 2.0),
}


@pytest.mark.parametrize("label", sorted(_SPECS))
def test_each_spec_type_resolves_its_one_raw_face(label: str) -> None:
    faces = _faces()
    resolved = _gtol_face_resolve.resolve_faces(_Part(*faces.values()), {label: _SPECS[label]})
    assert resolved[label]._oleobj_ is faces[label]
    # A face of a surface type the spec does not name stops at its identity.
    for name, face in faces.items():
        if face.identity != faces[label].identity:
            assert face.surface.calls == [IDENTITY], name
            assert GET_BOX not in face.calls, name


def test_mixed_spec_types_resolve_in_one_walk() -> None:
    faces = _faces()
    part = _Part(*faces.values())
    resolved = _gtol_face_resolve.resolve_faces(part, dict(_SPECS))
    assert {label: face._oleobj_ for label, face in resolved.items()} == {
        label: faces[label] for label in _SPECS
    }
    assert part.body.calls == [GET_FIRST_FACE]
    assert all(face.calls.count(GET_SURFACE) == 1 for face in faces.values())


@pytest.mark.parametrize("label", sorted(_SPECS))
def test_a_twin_face_fails_the_exactly_one_contract(label: str) -> None:
    faces = _faces()
    face = faces[label]
    twin = _raw_face(face.identity, face.parameters, flipped=face.flipped)
    part = _Part(*faces.values(), twin)
    with pytest.raises(RuntimeError, match=f"^{label}: face spec .* matched 2 faces"):
        _gtol_face_resolve.resolve_faces(part, {label: _SPECS[label]})


def test_coplanar_faces_still_fail_the_exactly_one_contract() -> None:
    with pytest.raises(RuntimeError, match="matched 2 faces"):
        _gtol_face_resolve.resolve_faces(
            _Part(*_faces().values()), {"face": PlanarFace((0.0, 0.0, 1.0), 20.0)}
        )


def test_a_spec_no_face_matches_fails_the_exactly_one_contract() -> None:
    with pytest.raises(RuntimeError, match="matched 0 faces"):
        _gtol_face_resolve.resolve_faces(_Part(*_faces().values()), {"bore": CylinderFace(9.0)})
