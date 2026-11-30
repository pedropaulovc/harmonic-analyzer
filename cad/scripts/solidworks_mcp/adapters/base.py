"""Base adapter interface for SolidWorks integration.

Defines the common interface that all SolidWorks adapters must implement, following the
adapter pattern from the original TypeScript implementation.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import Any, Generic, TypeVar

from pydantic import BaseModel

T = TypeVar("T")


class AdapterHealth(BaseModel):
    """Health status information for adapters.

    Attributes:
        average_response_time (float): The average response time value.
        connection_status (str): The connection status value.
        error_count (int): The error count value.
        healthy (bool): The healthy value.
        last_check (datetime): The last check value.
        metrics (dict[str, Any] | None): The metrics value.
        success_count (int): The success count value.
    """

    healthy: bool
    last_check: datetime
    error_count: int
    success_count: int
    average_response_time: float
    connection_status: str
    metrics: dict[str, Any] | None = None

    def __getitem__(self, key: str) -> Any:
        """Build internal getitem.

        Args:
            key (str): The key value.

        Returns:
            Any: The result produced by the operation.
        """
        if key == "status":
            return "healthy" if self.healthy else "unhealthy"
        if key == "connected":
            return self.connection_status == "connected"
        if key == "adapter_type":
            return (self.metrics or {}).get("adapter_type")
        if key == "version":
            return (self.metrics or {}).get("version", "mock-1.0")
        if key == "uptime":
            return (self.metrics or {}).get("uptime", 0.0)
        return self.model_dump().get(key)

    def __contains__(self, key: str) -> bool:
        """Build internal contains.

        Args:
            key (str): The key value.

        Returns:
            bool: True if contains, otherwise False.
        """
        legacy_keys = {"status", "connected", "adapter_type", "version", "uptime"}
        if key in legacy_keys:
            return True
        return key in self.model_dump()


class AdapterResultStatus(StrEnum):
    """Result status for adapter operations.

    Attributes:
        ERROR (Any): The error value.
        SUCCESS (Any): The success value.
        TIMEOUT (Any): The timeout value.
        WARNING (Any): The warning value.
    """

    SUCCESS = "success"
    ERROR = "error"
    WARNING = "warning"
    TIMEOUT = "timeout"


@dataclass
class AdapterResult(Generic[T]):
    """Result wrapper for adapter operations.

    Attributes:
        data (T | None): The data value.
        error (str | None): The error value.
        execution_time (float | None): The execution time value.
        metadata (dict[str, Any] | None): The metadata value.
        status (AdapterResultStatus): The status value.
    """

    status: AdapterResultStatus
    data: T | None = None
    error: str | None = None
    execution_time: float | None = None
    metadata: dict[str, Any] | None = None

    @property
    def is_success(self) -> bool:
        """Check if operation was successful.

        Returns:
            bool: True if success, otherwise False.
        """
        return self.status == AdapterResultStatus.SUCCESS

    @property
    def is_error(self) -> bool:
        """Check if operation had an error.

        Returns:
            bool: True if error, otherwise False.
        """
        return self.status == AdapterResultStatus.ERROR


# SolidWorks data models
class SolidWorksModel(BaseModel):
    """SolidWorks model information.

    Attributes:
        configuration (str | None): The configuration value.
        is_active (bool): The is active value.
        name (str): The name value.
        path (str): The path value.
        properties (dict[str, Any] | None): The properties value.
        type (str): The type value.
    """

    path: str
    name: str
    type: str  # "Part", "Assembly", "Drawing"
    is_active: bool
    configuration: str | None = None
    properties: dict[str, Any] | None = None

    def __getitem__(self, key: str) -> Any:
        """Build internal getitem.

        Args:
            key (str): The key value.

        Returns:
            Any: The result produced by the operation.
        """
        if key == "title":
            return self.name
        if key == "units":
            return (self.properties or {}).get("units")
        return self.model_dump().get(key)


class SolidWorksFeature(BaseModel):
    """SolidWorks feature information.

    Attributes:
        id (str | None): The id value.
        name (str): The name value.
        parameters (dict[str, Any] | None): The parameters value.
        parent (str | None): The parent value.
        properties (dict[str, Any] | None): The properties value.
        type (str): The type value.
    """

    name: str
    type: str
    id: str | None = None
    parent: str | None = None
    properties: dict[str, Any] | None = None
    parameters: dict[str, Any] | None = None

    def __getitem__(self, key: str) -> Any:
        """Build internal getitem.

        Args:
            key (str): The key value.

        Returns:
            Any: The result produced by the operation.
        """
        if self.parameters and key in self.parameters:
            return self.parameters.get(key)
        return self.model_dump().get(key)


class ExtrusionParameters(BaseModel):
    """Parameters for extrusion operations.

    When ``both_directions`` is ``True`` (``swEndCondMidPlane``), ``depth`` is
    the total depth split ``depth / 2`` to each side of the sketch plane
    (verified live: a 10 mm mid-plane cut reaches 5 mm into a body on one side).
    """

    depth: float
    draft_angle: float = 0.0
    reverse_direction: bool = False
    both_directions: bool = False
    thin_feature: bool = False
    thin_thickness: float | None = None
    auto_fillet_corners: bool = False
    fillet_corners_radius: float = 0.0
    end_condition: str = "Blind"
    up_to_surface: str | None = None
    merge_result: bool = True
    feature_scope: bool = False
    auto_select: bool = True
    selected_contours: list[tuple[float, float, float]] | None = None
    """Model-space points (metres), one per sketch region to cut. When set, the
    cut selects those ``SKETCHREGION`` contours instead of the whole sketch --
    the way a hand-built feature cuts only the triangles bounded by a sketch's
    construction diagonals. ``None`` cuts the full profile (default)."""
    start_offset: float = 0.0
    """Offset (mm) of the cut's START plane from the sketch plane. Non-zero
    switches the start condition to ``swStartOffset``, so the cut begins this
    far from the sketch instead of at it -- e.g. a pocket that leaves a central
    web by starting the through-cut partway across the body."""
    flip_start_offset: bool = False
    """When ``start_offset`` is set, flip which side of the sketch plane the
    offset start is measured toward."""


class RevolveParameters(BaseModel):
    """Parameters for revolve operations.

    Set ``is_cut=True`` (``FeatureRevolve2``'s ``IsCut``) to remove material
    instead of creating a boss, e.g. oblique cylindrical bores without an angled
    reference plane (sketch a centreline along the bore axis plus a rectangle
    and revolve-cut 360°).
    """

    angle: float
    reverse_direction: bool = False
    both_directions: bool = False
    is_cut: bool = False
    thin_feature: bool = False
    thin_thickness: float | None = None
    merge_result: bool = True


class SweepParameters(BaseModel):
    """Parameters for sweep operations.

    Attributes:
        merge_result (bool): The merge result value.
        path (str): The path value.
        twist_along_path (bool): The twist along path value.
        twist_angle (float): The twist angle value.
    """

    path: str
    twist_along_path: bool = False
    twist_angle: float = 0.0
    merge_result: bool = True


class LoftParameters(BaseModel):
    """Parameters for loft operations.

    Attributes:
        end_tangent (str | None): The end tangent value.
        guide_curves (list[str] | None): The guide curves value.
        merge_result (bool): The merge result value.
        profiles (list[str]): The profiles value.
        start_tangent (str | None): The start tangent value.
    """

    profiles: list[str]
    guide_curves: list[str] | None = None
    start_tangent: str | None = None
    end_tangent: str | None = None
    merge_result: bool = True


class MirrorFeatureParameters(BaseModel):
    """Parameters for a 3D mirror-feature operation (unlike 2D ``sketch_mirror``).

    Attributes:
        plane: Mirror plane or planar face name (e.g. ``"Right Plane"``), mark 2.
        features: Feature names to mirror (e.g. ``["Boss-Extrude1"]``), mark 1.
        geometry_pattern: Mirror feature geometry only instead of re-solving.
        merge: Merge resulting bodies into a single solid.
    """

    plane: str
    features: list[str]
    geometry_pattern: bool = False
    merge: bool = True


class CircularPatternParameters(BaseModel):
    """Parameters for a circular feature-pattern operation.

    Attributes:
        axis_point: ``[x, y, z]`` mm on a cylindrical face or linear edge (mark 1;
            ignored if ``axis_name`` is set). View-projected, so axes buried inside
            solid material can hit a front face; prefer ``axis_name``.
        axis_name: Reference-axis feature name (e.g. ``"Axis1"``); takes precedence.
        features: Seed feature names (mark 4).
        count: Total instances including the seed.
        angle: Total span in degrees if ``equal_spacing``, else step spacing.
        geometry_pattern: Copy seed geometry directly; required for equation-driven
            spline profiles (re-solving per instance produces corrupt slivers on SW 2026).
    """

    axis_point: list[float] = []
    axis_name: str = ""
    features: list[str]
    count: int
    angle: float = 360.0
    equal_spacing: bool = True
    geometry_pattern: bool = False


class LinearPatternParameters(BaseModel):
    """Parameters for a linear feature-pattern operation.

    Attributes:
        direction_point: ``[x, y, z]`` mm near the direction edge; picks the
            nearest straight edge parallel to ``direction_vector`` (mark 1).
        direction_vector: Direction of march (e.g. ``[1, 0, 0]``, need not be
            unit); sets both edge choice and ``FlipDir1`` independent of view.
        features: Seed feature names (mark 4).
        count: Total instances including the seed.
        spacing: Instance spacing in mm.
    """

    direction_point: list[float]
    direction_vector: list[float]
    features: list[str]
    count: int
    spacing: float


class ShellParameters(BaseModel):
    """Parameters for a shell operation (hollow out a solid).

    Attributes:
        thickness (float): Wall thickness in millimetres.
        face_points (list[list[float]]): Points ``[x, y, z]`` in millimetres,
            one per face to remove (open the shell on). An empty list shells the
            body with no face removed (a closed hollow). Each is selected under
            mark 1.
        outward (bool): Add the thickness outward (grow the body) instead of
            inward.
    """

    thickness: float
    face_points: list[list[float]] = []
    outward: bool = False


class DraftParameters(BaseModel):
    """Parameters for a neutral-plane draft operation.

    Attributes:
        angle (float): Draft angle in degrees.
        neutral_plane (str): Name of the neutral plane or planar face that the
            draft pivots about (e.g. ``"Top Plane"``). Selected under mark 1.
        face_points (list[list[float]]): Points ``[x, y, z]`` in millimetres,
            one per face to draft. Each is selected under mark 2.
        flip (bool): Reverse the draft direction.
    """

    angle: float
    neutral_plane: str
    face_points: list[list[float]]
    flip: bool = False


class CreatePlaneParameters(BaseModel):
    """Parameters for a constraint-based reference-plane operation (one mode per call).

    Attributes:
        mode: ``"offset"``, ``"angle"``, ``"three_point"``, or ``"parallel_point"``.
        base_plane: Base plane or planar face name (``offset``/``angle``/``parallel_point``).
        offset: Signed offset in mm (``offset`` mode; sign chooses side).
        angle: Rotation in degrees (``angle`` mode).
        edge_point: ``[x, y, z]`` mm on the pivot edge (``angle`` mode). Screen-projected
            and view-dependent; prefer ``pivot_axis`` when available.
        pivot_axis: Named reference-axis feature (e.g. ``"Axis2"``) for ``angle`` mode;
            view-independent and takes precedence over ``edge_point``.
        points: Vertex ``[x, y, z]`` mm (three for ``three_point``, one for ``parallel_point``).
    """

    mode: str
    base_plane: str = ""
    offset: float = 0.0
    angle: float = 0.0
    edge_point: list[float] = []
    pivot_axis: str = ""
    points: list[list[float]] = []


class ImportDxfDwgParameters(BaseModel):
    """Parameters for importing a DXF/DWG file as a sketch via ``InsertDwgOrDxfFile2``.

    Uses ``swImportDxfDwg_ImportToExistingPart`` configured through
    ``IImportDxfDwgData``. Distances are mm; ``None`` for ``scale`` or
    ``position`` keeps SolidWorks's fit-to-data / file-origin defaults.
    ``merge_points`` / ``merge_distance`` close endpoints for cut profiles.
    ``import_dimensions``, ``import_hatch``, and ``add_constraints`` default to
    ``False`` (traced artwork carries no dimensions, hatch fills are not
    cuttable profiles, and inferred constraints add spurious H/V relations on
    near-collinear traced segments).
    """

    file_path: str
    plane: str = "Front"
    scale: float | None = None
    position: list[float] | None = None
    merge_points: bool = True
    merge_distance: float = 0.002
    import_dimensions: bool = False
    import_hatch: bool = False
    add_constraints: bool = False


class RenameFeatureParameters(BaseModel):
    """Parameters for renaming a feature in the active document's tree.

    ``create_plane``/``create_axis`` only auto-name their features
    (``Plane1``/``Axis2`` …); rename gives them a stable, human-readable name so
    assemblies can select them as ``"<new_name>@<component>"`` independent of
    feature-creation order.

    Attributes:
        old_name (str): Current feature name (any ``@document`` qualifier is
            stripped before lookup).
        new_name (str): Replacement feature name.
    """

    old_name: str
    new_name: str


class CreateAxisParameters(BaseModel):
    """Parameters for a reference-axis operation (one mode per call).

    Attributes:
        mode: ``"two_planes"``, ``"cylindrical_face"``, ``"two_points"``, or ``"edge"``.
        planes: Two plane names (``two_planes``).
        face_point: ``[x, y, z]`` mm on cylindrical/conical face (``cylindrical_face``).
        points: Two vertex ``[x, y, z]`` mm points (``two_points``).
        edge_point: ``[x, y, z]`` mm on linear edge (``edge``).
    """

    mode: str
    planes: list[str] = []
    face_point: list[float] = []
    points: list[list[float]] = []
    edge_point: list[float] = []


class CreateReferencePointParameters(BaseModel):
    """Parameters for a reference-point operation (one mode per call).

    Attributes:
        mode: ``"face_center"``, ``"arc_center"``, or ``"along_curve"``.
        face_point: ``[x, y, z]`` mm on the face (``face_center``).
        edge_point: ``[x, y, z]`` mm on the edge (``arc_center``/``along_curve``).
        along: ``along_curve`` distribution: ``"distance"`` (``distance`` mm from
            closer end), ``"percentage"`` (``percentage`` 0-100), or ``"evenly"``
            (``count`` points).
    """

    mode: str
    face_point: list[float] = []
    edge_point: list[float] = []
    along: str = "distance"
    distance: float = 0.0
    percentage: float = 0.0
    count: int = 1


class CreateCoordinateSystemParameters(BaseModel):
    """Parameters for a numerically positioned coordinate-system feature.

    Attributes:
        position (list[float]): Origin ``[x, y, z]`` in millimetres relative
            to the global origin.
        rotation (list[float]): Rotation ``[rx, ry, rz]`` in degrees about the
            global axes.
    """

    position: list[float] = [0.0, 0.0, 0.0]
    rotation: list[float] = [0.0, 0.0, 0.0]


class CreateEquationCurveParameters(BaseModel):
    """Parameters for an equation-driven sketch curve.

    Expressions evaluate in document units (not metres: on an IPS part, ``0.05``
    is 0.05 in, verified SW 2026) and trig uses radians (unlike the equation
    manager's degree parser). Globals are quoted, e.g. ``"Rb" * cos(t)``.

    Attributes:
        x_expression: ``x(t)`` for parametric, empty for explicit ``y = f(x)``.
        y_expression: ``y(t)`` or ``f(x)``; ``z_expression`` is ``z(t)`` for 3D.
        range_start: Start of ``t``/``x`` range as a string (e.g. ``"-pi/2"``).
        range_end: End of range; ``is_angle_range`` marks radian-angle ranges.
    """

    x_expression: str = ""
    y_expression: str
    z_expression: str = ""
    range_start: str
    range_end: str
    is_angle_range: bool = False
    lock_start: bool = True
    lock_end: bool = True


class SetGlobalVariableParameters(BaseModel):
    """Parameters for adding or updating an equation-manager global variable.

    Parser dialect (verified SW 2026): trig uses degrees (``cos(60) = 0.5``,
    ``atn(1) = 45``), ``sqr`` is square root (VBA-style), and lengths use
    document units. Unlike ``CreateEquationCurveParameters``, which uses radians.

    Attributes:
        name: Variable name without quotes (e.g. ``ToothCount``).
        expression: RHS expression; referenced globals use embedded double quotes.
        configuration: Target configuration name, or empty for all configurations.
    """

    name: str
    expression: str
    configuration: str = ""


class CreateEquationParameters(BaseModel):
    """Parameters for adding or updating a full driving equation.

    Attributes:
        equation (str): Complete equation with quoted names, e.g.
            ``'"D1@Boss-Extrude1" = "ToothCount" / "DiametralPitch"'``.
        configuration (str): Configuration the equation applies to; empty
            string applies it to all configurations.
    """

    equation: str
    configuration: str = ""


class CreateConfigurationParameters(BaseModel):
    """Parameters for creating a configuration.

    Attributes:
        name (str): New configuration name.
        comment (str): Comment shown in Configuration Properties.
        parent (str): Parent configuration name (derived configuration);
            empty for a top-level configuration.
        description (str): Configuration description text.
    """

    name: str
    comment: str = ""
    parent: str = ""
    description: str = ""


class MeasureEntityRef(BaseModel):
    """One entity in a measurement selection, located by ``name`` or ``point``.

    Named entities (planes, axes, sketches) use ``name``; faces, edges, and
    vertices use ``point`` (``[x, y, z]`` mm). ``entity_type`` is a
    ``SelectByID2`` type string (``"FACE"``, ``"EDGE"``, ``"VERTEX"``,
    ``"PLANE"``, ``"AXIS"``).
    """

    entity_type: str
    name: str = ""
    point: list[float] = []


class MeasureParameters(BaseModel):
    """Parameters for a measurement over one or more selected entities.

    Attributes:
        entities (list[MeasureEntityRef]): Entities to measure: one for
            intrinsic properties (edge length, face area, circle diameter),
            two or more for relational ones (distance, angle).
        arc_option (str): Distance anchor for arcs/circles: ``"center"``
            (center to center), ``"minimum"`` or ``"maximum"``.
    """

    entities: list[MeasureEntityRef]
    arc_option: str = "center"


class ApplyMaterialParameters(BaseModel):
    """Parameters for assigning a material to a part.

    Attributes:
        material (str): Material name exactly as it appears in the database,
            e.g. ``"Plain Carbon Steel"``, ``"Brass"``, ``"Gray Cast Iron"``.
        database (str): Material database; empty for the default SolidWorks
            materials database, otherwise a ``.sldmat`` file name or path.
        configuration (str): Configuration to assign the material in; empty
            for the active configuration.
    """

    material: str
    database: str = ""
    configuration: str = ""


class AddThreadParameters(BaseModel):
    """Parameters for a cosmetic thread on a circular edge.

    Attributes:
        edge_point: ``[x, y, z]`` mm on the circular edge to thread.
        standard: ``"none"``, ``"ansi_inch"``, ``"ansi_metric"``, ``"iso"``,
            ``"din"``, ``"jis"``, ``"bsi"``, ``"helicoil_inch"``, or ``"helicoil_metric"``.
        standard_type: Thread type in the standard (e.g. ``"Machine Threads"``).
        size: Thread size designation (e.g. ``"1/4-20"``, ``"M6x1.0"``).
        diameter: Minor/drill diameter in mm.
        end_type: ``"blind"``, ``"blind_upto_next"``, ``"through"``, or ``"blind_2dia"``.
        depth: Blind thread depth in mm; ``note`` sets the drawing callout text.
    """

    edge_point: list[float]
    standard: str = "ansi_inch"
    standard_type: str = ""
    size: str = ""
    diameter: float = 0.0
    end_type: str = "blind"
    depth: float = 0.0
    note: str = ""


class TappedHoleParameters(BaseModel):
    """Parameters for a Hole Wizard tapped hole (``HoleWzd``) placed on a face.

    Unlike a plain cut + cosmetic thread, a Hole Wizard feature carries the
    thread designation natively for drawing callouts (e.g. ``#5-40 UNC-2B THRU``).

    Attributes:
        face_point: ``[x, y, z]`` mm on the entry face (projected onto the face).
        size: Hole Wizard table token (e.g. ``"#5-40"``, ``"1/4-20"``).
        standard: Hole Wizard standard (currently ``"ansi_inch"``).
        fastener_type: Fastener type (currently ``"tapped_hole"``).
        end_type: ``"through_all"`` (only verified value); ``hole_type``: ``"tap"``.
    """

    face_point: list[float]
    size: str
    standard: str = "ansi_inch"
    fastener_type: str = "tapped_hole"
    end_type: str = "through_all"
    hole_type: str = "tap"


class CreateBomParameters(BaseModel):
    """Parameters for inserting a BOM table into the active document.

    Attributes:
        bom_type (str): ``"parts_only"``, ``"top_level"``, ``"indented"`` or
            ``"flattened"``.
        configuration (str): Configuration the BOM reflects; empty for the
            active configuration (SolidWorks has no implicit default).
        template (str): Path to a ``.sldbomtbt`` BOM template; empty to use
            the installed ``bom-standard`` template.
        file_path (str): CSV output path (``export_bom_csv`` only).
    """

    bom_type: str = "parts_only"
    configuration: str = ""
    template: str = ""
    file_path: str = ""


class InsertComponentParameters(BaseModel):
    """Parameters for inserting a component into the active assembly.

    Attributes:
        file_path: Path to ``.sldprt``/``.sldasm`` (preloaded via ``OpenDoc6``
            as required by ``AddComponent5``).
        position: ``[x, y, z]`` mm component-origin position, applied by exact
            transform (``AddComponent5`` placement is bounding-box approximate).
        rotation: ``[rx, ry, rz]`` degrees about assembly X, then Y, then Z.
        configuration: Child configuration name, or empty for active config.
    """

    file_path: str
    position: list[float] = [0.0, 0.0, 0.0]
    rotation: list[float] = [0.0, 0.0, 0.0]
    configuration: str = ""


class ComponentRefParameters(BaseModel):
    """Parameters referencing one component of the active assembly.

    Attributes:
        name (str): Component name with instance suffix, e.g. ``"shaft-1"``
            (``"sub-1/part-1"`` for a child of a subassembly). A trailing
            ``"@assembly"`` qualifier is accepted and added automatically
            when missing.
    """

    name: str


class ReplaceComponentParameters(BaseModel):
    """Parameters for replacing a component with another model.

    Attributes:
        name (str): Component to replace, e.g. ``"shaft-1"``. Must be a
            top-level component (API limitation of ``ReplaceComponents2``).
        file_path (str): Path to the replacement ``.sldprt``/``.sldasm``.
            Must not have the same file name as the replaced component.
        configuration (str): Configuration of the replacement to use; empty
            lets SolidWorks match configuration names.
        replace_all (bool): Replace every instance of the selected
            component's model (otherwise only the selected instance).
        reattach_mates (bool): Re-attach existing mates to the replacement.
    """

    name: str
    file_path: str
    configuration: str = ""
    replace_all: bool = False
    reattach_mates: bool = True


class MoveComponentParameters(BaseModel):
    """Parameters for moving a component to a position in assembly space.

    Attributes:
        name (str): Component name, e.g. ``"shaft-1"``.
        position (list[float]): ``[x, y, z]`` in millimetres: the target
            component-origin position (``relative`` false) or a translation
            delta (``relative`` true). The component's rotation is preserved.
        relative (bool): Interpret ``position`` as a delta from the current
            position instead of an absolute target.
    """

    name: str
    position: list[float]
    relative: bool = False


class RotateComponentParameters(BaseModel):
    """Parameters for rotating a component about an axis in assembly space.

    Attributes:
        name: Component name (e.g. ``"shaft-1"``).
        angle: Rotation angle in degrees (right-hand rule about ``axis_vector``).
        axis_vector: Axis direction in assembly space (need not be unit length).
        axis_point: ``[x, y, z]`` mm point on the rotation axis.
        mode: ``"exact"`` sets the transform directly (``SetTransformAndSolve3``;
            mates re-solve without propagating through gear/rack-pinion/screw
            mates). ``"kinematic"`` walks gear mates breadth-first and rotates
            coupled components by their inverse ratios.
    """

    name: str
    angle: float
    axis_vector: list[float] = [0.0, 0.0, 1.0]
    axis_point: list[float] = [0.0, 0.0, 0.0]
    mode: str = "exact"


class ComponentLinearPatternParameters(BaseModel):
    """Parameters for a local linear component pattern in an assembly.

    Selection marks are swapped vs part patterns: components = 1, direction = 2.

    Attributes:
        components: Seed component names (e.g. ``["gear-1"]``), mark 1.
        count: Total instances including seeds; ``spacing`` is in mm.
        direction_name: Reference feature name (mark 2; takes precedence).
        direction_point: ``[x, y, z]`` mm on direction edge or axis (mark 2).
        flip_direction: ``FlipDir1`` on ``FeatureLinearPattern5``. SolidWorks
            infers sign from the line reference, so verify transforms and retry
            flipped if copies land on the wrong side.
    """

    components: list[str]
    count: int
    spacing: float
    direction_name: str = ""
    direction_point: list[float] = []
    flip_direction: bool = False


class ComponentCircularPatternParameters(BaseModel):
    """Parameters for a local circular component pattern in an assembly.

    Attributes:
        components: Seed component names (mark 1; swapped vs part patterns).
        count: Total instances including seeds.
        angle: Total span in degrees if ``equal_spacing``, else step spacing.
        axis_name: Reference-axis feature name (mark 2; takes precedence).
        axis_point: ``[x, y, z]`` mm on cylindrical face, edge, or axis (mark 2).
    """

    components: list[str]
    count: int
    angle: float = 360.0
    equal_spacing: bool = True
    axis_name: str = ""
    axis_point: list[float] = []


class ComponentChainPatternParameters(BaseModel):
    """Parameters for a chain component pattern (``IFeatureManager::FeatureChainPattern``).

    ``path_segment`` must be a single connected sketch segment (e.g.
    ``"Spline1@Sketch1"``) selected as ``EXTSKETCHSEGMENT`` under mark 2;
    selecting the sketch feature itself produces an invalid definition.

    Selection marks: group 1 component=1, link1=256, link2=512 (for linkage
    methods), plane=16384; optional group 2 (connected linkage only) uses
    component=2048, link1=4096, link2=8192, plane=32768.
    ``pitch_method`` is ``"distance"`` | ``"distance_linkage"`` |
    ``"connected_linkage"``; ``spacing`` is in mm; ``align_method`` is
    ``"tangent"`` | ``"seed"``; ``options`` is ``"dynamic"`` | ``"static"``.
    """

    path_segment: str
    group1_component: str
    group1_link1: str
    group1_link2: str = ""
    group1_plane: str = ""
    group2_component: str = ""
    group2_link1: str = ""
    group2_link2: str = ""
    group2_plane: str = ""
    pitch_method: str = "connected_linkage"
    fill_path: bool = True
    count: int = 0
    spacing: float = 0.0
    align_method: str = "tangent"
    options: str = "dynamic"
    flip_direction: bool = False


class BeltChainParameters(BaseModel):
    """Parameters for a Belt/Chain assembly feature (``swFmBeltAndChain``).

    Couples two or more free pulleys via belt mates (when ``engage_belt=True``)
    and a belt-path sketch; visual chain links use ``ComponentChainPatternParameters``.
    ``pulley_diameters`` and ``belt_thickness`` are in mm; ``location_plane`` is
    normal to ``pulley_axis`` (``"x"``/``"y"``/``"z"``).

    Member entities must be cylindrical faces or datum axes, not components
    (components make ``CreateFeature`` return null). On toothed wheels, pass
    named datum axes in ``pulley_member_axes`` (e.g. ``"Axis1@sprocket-1"``):
    face members lock ``MateBeltDim`` to the tooth-tip cylinder and ignore
    ``pulley_diameters`` (verified 2026-07-06; axis members record radius = d/2).
    """

    pulley_components: list[str]
    pulley_diameters: list[float]
    location_plane: str = "Front Plane"
    pulley_axis: str = "z"
    pulley_member_axes: list[str] = []
    flip_sides: list[bool] = []
    engage_belt: bool = True
    create_belt_part: bool = False
    use_belt_thickness: bool = False
    belt_thickness: float = 0.0
    blank_sketch: bool = True


class MateEntityRef(BaseModel):
    """A reference to one entity to mate, located by ``name``, ``point``, or ``component``.

    Attributes:
        entity_type: ``SelectByID2`` type (``"FACE"``, ``"EDGE"``, ``"PLANE"``, ``"AXIS"``, ``"VERTEX"``).
        name: Entity name; ``"name@component"`` gets the assembly qualifier appended.
        point: ``[x, y, z]`` mm pick point (view-dependent); empty when named.
        mark: Explicit selection mark, or 0 for mate default (1 standard, 16 width, 8 cam).
        component: Slash path (e.g. ``"drive-train-1/cylinder-gear-1"``) to resolve in
            the part doc and map into assembly context via ``GetCorresponding`` (with
            ``name``, ~600x faster than face walks) or ``GetCorrespondingEntity`` (motor
            only, no ``name``). Avoids depth-two ``SelectByID2`` failures in flexible subs.
    """

    entity_type: str
    name: str = ""
    point: list[float] = []
    mark: int = 0
    component: str = ""


class AddMateParameters(BaseModel):
    """Parameters for adding a standard or mechanical mate.

    Standard ``mate_type``: ``"coincident"``, ``"concentric"``, ``"perpendicular"``,
    ``"parallel"``, ``"tangent"``, ``"distance"``, ``"angle"``, ``"lock"``,
    ``"width"`` (four entities: two width faces + two tab faces).
    Mechanical: ``"cam_follower"``, ``"gear"``, ``"rack_pinion"``, ``"screw"``.

    Distances are mm, angles are degrees; ``alignment`` is ``"aligned"``,
    ``"anti_aligned"``, or ``"closest"``. Limit mates use ``distance_limits`` /
    ``angle_limits`` ``[min, max]``. Mechanical parameters (``gear_ratio``,
    ``pinion_pitch_diameter``, ``rack_travel_per_revolution``,
    ``distance_per_revolution``) default to SolidWorks's geometry-derived value when 0/empty.
    """

    mate_type: str
    entities: list[MateEntityRef]
    alignment: str = "closest"
    flip: bool = False
    distance: float = 0.0
    distance_limits: list[float] = []
    angle: float = 0.0
    angle_limits: list[float] = []
    lock_rotation: bool = False
    gear_ratio: list[float] = []
    pinion_pitch_diameter: float = 0.0
    rack_travel_per_revolution: float = 0.0
    distance_per_revolution: float = 0.0


class MateRefParameters(BaseModel):
    """Parameters referencing one mate feature by name.

    Attributes:
        name (str): Mate feature name as shown in the tree, e.g.
            ``"Coincident1"`` or ``"Concentric2"``.
    """

    name: str


class SuppressMateParameters(BaseModel):
    """Parameters for suppressing or unsuppressing a mate.

    Attributes:
        name: Mate feature name (e.g. ``"Coincident1"``).
        suppress: ``True`` to suppress, ``False`` to unsuppress.
        component: Subassembly component (e.g. ``"drive-train-1"``) owning the
            mate. Suppresses inside the subassembly doc without saving it,
            freeing driving mates inside flexible subassemblies.
        configuration: Target configuration (``swSpecifyConfiguration``); empty
            uses ``swAllConfiguration``. Activates the named config for
            ``IsSuppressed`` readback and restores the prior config. Cannot be
            combined with ``component``.
    """

    name: str
    suppress: bool = True
    component: str = ""
    configuration: str = ""


class SetComponentSolvingParameters(BaseModel):
    """Parameters for setting a subassembly component's solve mode.

    Attributes:
        name (str): Component name with instance suffix, e.g.
            ``"drive-train-1"`` (``"sub-1/inner-1"`` for a nested child).
        solving (str): ``"flexible"`` solves the subassembly's internal mates
            simultaneously with the parent (its parts move within their DOF,
            which is required for a parent motor or cross-assembly mate to drive parts
            inside it); ``"rigid"`` treats the subassembly as a single solid.
            A fixed subassembly cannot be flexible; float it first.
    """

    name: str
    solving: str = "flexible"


class SetComponentConfigurationParameters(BaseModel):
    """Parameters for setting which child configuration a component references.

    Scoped to the assembly's active configuration so one component can point at
    different child configurations per assembly configuration.

    Attributes:
        name: Component name with instance suffix (``"sub-1/inner-1"`` if nested).
        configuration: Child configuration name, or empty for the component default.
    """

    name: str
    configuration: str = ""


class MotionStudyParameters(BaseModel):
    """Parameters for creating (or re-selecting) a motion study.

    Attributes:
        name (str): Study name. Empty creates a new study and uses the
            SolidWorks-assigned name (returned in the result).
        study_type (str): ``"animation"``, ``"physical_simulation"``
            (Basic Motion) or ``"motion_analysis"`` (SOLIDWORKS Motion,
            the only type that solves spring/force/gravity dynamics;
            requires the SOLIDWORKS Motion add-in).
        duration (float): Study duration in seconds.
        activate (bool): Activate the study after creating it (required
            before adding simulation features).
    """

    name: str = ""
    study_type: str = "motion_analysis"
    duration: float = 5.0
    activate: bool = True


class MotionStudyRefParameters(BaseModel):
    """Parameters referencing one motion study by name.

    Attributes:
        name (str): Study name; empty targets the active study.
    """

    name: str = ""


class MotionMotorParameters(BaseModel):
    """Parameters for adding a motor to a motion study.

    Attributes:
        motor_type: ``"rotary"`` or ``"linear"``.
        entity: Face/edge/axis setting location and direction.
        speed: Constant speed in RPM (rotary) or mm/s (linear); ``reverse`` flips it.
        component: Optional moving component (``RelativeComponent``); empty infers.
        study_name: Target study name, or empty for active study.
    """

    motor_type: str = "rotary"
    entity: MateEntityRef
    speed: float = 10.0
    reverse: bool = False
    component: str = ""
    study_name: str = ""
    motion_function: str = "constant"
    amplitude: float = 0.0
    frequency: float = 0.0


class MotionGravityParameters(BaseModel):
    """Parameters for adding gravity to a motion study.

    Attributes:
        axis (str): Gravity axis ``"x"``, ``"y"`` or ``"z"``.
        strength (float): Gravitational acceleration in metres per second
            squared (SI); defaults to standard gravity.
        reverse (bool): Reverse the gravity direction along the axis.
        study_name (str): Target study name; empty targets the active study.
    """

    axis: str = "y"
    strength: float = 9.80665
    reverse: bool = True
    study_name: str = ""


class MotionTimeParameters(BaseModel):
    """Parameters for positioning a motion study at a point in time.

    Attributes:
        time (float): Time in seconds along the (calculated) study.
        study_name (str): Target study name; empty targets the active study.
    """

    time: float
    study_name: str = ""


class MotionExportParameters(BaseModel):
    """Parameters for exporting a motion study animation to a video file.

    Attributes:
        file_path (str): Output video path; the suffix picks the container:
            ``.mp4`` (recommended), ``.mkv`` or ``.flv``. ``.avi`` is rejected
            (SOLIDWORKS only writes it via the interactive codec dialog).
        study_name (str): Target study name; empty targets the active study.
        frames_per_second (float): Animation frame rate written to the file.
    """

    file_path: str
    study_name: str = ""
    frames_per_second: float = 25.0


class MotionSpringParameters(BaseModel):
    """Parameters for a MotionAnalysis spring force element (``"linear"`` or ``"torsional"``).

    Attributes:
        endpoints: Two endpoint entities (faces, edges, or vertices).
        spring_constant: Stiffness in SI units (N/m linear, N·m/rad torsional).
        free_length: Linear rest length in mm (``None`` keeps modeled distance).
        free_angle: Torsional rest angle in degrees (``None`` keeps modeled angle).
        damping_constant: Damper coefficient in N·s/m (> 0 enables damper).
        coil_diameter: Optional cosmetic coil diameter (mm, > 0), with
            ``wire_diameter`` (mm) and ``number_of_coils``.
        study_name: Target study name, or empty for active study.
    """

    spring_type: str = "linear"
    endpoints: list[MateEntityRef]
    spring_constant: float
    free_length: float | None = None
    free_angle: float | None = None
    damping_constant: float = 0.0
    coil_diameter: float = 0.0
    wire_diameter: float = 0.0
    number_of_coils: float = 0.0
    reverse: bool = False
    study_name: str = ""


class MotionDamperParameters(BaseModel):
    """Parameters for adding a damper force element to a motion study.

    A damper applies a resistive force (linear) or torque (torsional)
    between two endpoints proportional to their relative velocity.

    Attributes:
        damper_type (str): ``"linear"`` or ``"torsional"``.
        endpoints (list[MateEntityRef]): The two endpoint entities, selected
            by name or pick point.
        damping_constant (float): Damping coefficient: N·s/m for a linear
            damper, N·m·s/rad for a torsional damper (SI, passed verbatim).
        study_name (str): Target study name; empty targets the active study.
    """

    damper_type: str = "linear"
    endpoints: list[MateEntityRef]
    damping_constant: float
    study_name: str = ""


class MotionForceParameters(BaseModel):
    """Parameters for a constant-magnitude force/torque in a motion study.

    Attributes:
        force_type: ``"linear_force"`` or ``"torque"``.
        action: Face/edge/vertex for action location (and axis for torque).
        magnitude: SI magnitude (N for force, N·m for torque).
        action_only: ``True`` for one component; ``False`` for action-reaction.
        study_name: Target study name, or empty for active study.
    """

    force_type: str = "linear_force"
    action: MateEntityRef
    magnitude: float
    action_only: bool = True
    reverse: bool = False
    study_name: str = ""


class MassProperties(BaseModel):
    """Mass properties information.

    Attributes:
        center_of_mass (list[float]): The center of mass value.
        mass (float): The mass value.
        moments_of_inertia (dict[str, float]): The moments of inertia value.
        principal_axes (dict[str, list[float]] | None): The principal axes value.
        surface_area (float): The surface area value.
        volume (float): The volume value.
    """

    volume: float
    surface_area: float
    mass: float
    center_of_mass: list[float]  # [x, y, z]
    moments_of_inertia: dict[str, float]
    principal_axes: dict[str, list[float]] | None = None


class SolidWorksAdapter(ABC):
    """Base adapter interface for SolidWorks integration.

    Args:
        config (object | None): Configuration values for the operation. Defaults to None.

    Attributes:
        _metrics (Any): The metrics value.
        config (Any): The config value.
        config_dict (Any): The config dict value.
    """

    def __init__(self, config: object | None = None):
        """Initialize adapter with configuration.

        Args:
            config (object | None): Configuration values for the operation. Defaults to None.
        """
        if config is None:
            normalized_config: dict[str, Any] = {}
        elif isinstance(config, Mapping):
            normalized_config = dict(config)
        elif hasattr(config, "model_dump"):
            normalized_config = dict(config.model_dump())
        else:
            normalized_config = {}

        # Preserve original config object for compatibility with tests and
        # call sites that compare object identity/equality.
        self.config = config
        # Keep a normalized mapping for adapter internals.
        self.config_dict = normalized_config
        self._metrics = {
            "operations_count": 0,
            "errors_count": 0,
            "average_response_time": 0.0,
        }
        # SolidWorks-as-Code session logging. Set soc_session_id to enable
        # automatic ToolCallRecord writes for every adapter operation.
        self.soc_session_id: str | None = None
        self.soc_db_path: Path | None = None

    # Connection Management
    @abstractmethod
    def connect(self) -> None:
        """Connect to SolidWorks application.

        Returns:
            None: None.
        """
        pass

    @abstractmethod
    def disconnect(self) -> None:
        """Disconnect from SolidWorks application.

        Returns:
            None: None.
        """
        pass

    @abstractmethod
    def is_connected(self) -> bool:
        """Check if connected to SolidWorks.

        Returns:
            bool: True if connected, otherwise False.
        """
        pass

    @abstractmethod
    def health_check(self) -> AdapterHealth:
        """Get adapter health status.

        Returns:
            AdapterHealth: The result produced by the operation.
        """
        pass

    # Model Operations
    @abstractmethod
    def open_model(self, file_path: str) -> AdapterResult[SolidWorksModel]:
        """Open a SolidWorks model (part, assembly, or drawing).

        Args:
            file_path (str): Path to the target file.

        Returns:
            AdapterResult[SolidWorksModel]: The result produced by the operation.
        """
        pass

    @abstractmethod
    def close_model(self, save: bool = False) -> AdapterResult[None]:
        """Close the current model.

        Args:
            save (bool): The save value. Defaults to False.

        Returns:
            AdapterResult[None]: The result produced by the operation.
        """
        pass

    def save_file(self, file_path: str | None = None) -> AdapterResult[Any]:
        """Save the active model to the existing path or the provided path.

        Args:
            file_path (str | None): Path to the target file. Defaults to None.

        Returns:
            AdapterResult[Any]: The result produced by the operation.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="save_file is not implemented by this adapter",
        )

    @abstractmethod
    def get_model_info(self) -> AdapterResult[dict[str, Any]]:
        """Get metadata for the active model.

        Returns:
            AdapterResult[dict[str, Any]]: The result produced by the operation.
        """
        pass

    @abstractmethod
    def list_features(
        self, include_suppressed: bool = False
    ) -> AdapterResult[list[dict[str, Any]]]:
        """List model features from the feature tree.

        Args:
            include_suppressed (bool): The include suppressed value. Defaults to False.

        Returns:
            AdapterResult[list[dict[str, Any]]]: The result produced by the operation.
        """
        pass

    @abstractmethod
    def list_configurations(self) -> AdapterResult[list[str]]:
        """List configuration names for the active model.

        Returns:
            AdapterResult[list[str]]: The result produced by the operation.
        """
        pass

    @abstractmethod
    def create_part(
        self, name: str | None = None, units: str | None = None
    ) -> AdapterResult[SolidWorksModel]:
        """Create a new part document.

        Args:
            name (str | None): The name value. Defaults to None.
            units (str | None): The units value. Defaults to None.

        Returns:
            AdapterResult[SolidWorksModel]: The result produced by the operation.
        """
        pass

    @abstractmethod
    def create_assembly(
        self, name: str | None = None
    ) -> AdapterResult[SolidWorksModel]:
        """Create a new assembly document.

        Args:
            name (str | None): The name value. Defaults to None.

        Returns:
            AdapterResult[SolidWorksModel]: The result produced by the operation.
        """
        pass

    @abstractmethod
    def create_drawing(
        self, name: str | None = None
    ) -> AdapterResult[SolidWorksModel]:
        """Create a new drawing document.

        Args:
            name (str | None): The name value. Defaults to None.

        Returns:
            AdapterResult[SolidWorksModel]: The result produced by the operation.
        """
        pass

    # Feature Operations
    @abstractmethod
    def create_extrusion(
        self, params: ExtrusionParameters
    ) -> AdapterResult[SolidWorksFeature]:
        """Create an extrusion feature.

        Args:
            params (ExtrusionParameters): The params value.

        Returns:
            AdapterResult[SolidWorksFeature]: The result produced by the operation.
        """
        pass

    @abstractmethod
    def create_revolve(
        self, params: RevolveParameters
    ) -> AdapterResult[SolidWorksFeature]:
        """Create a revolve feature.

        Args:
            params (RevolveParameters): The params value.

        Returns:
            AdapterResult[SolidWorksFeature]: The result produced by the operation.
        """
        pass

    @abstractmethod
    def create_sweep(
        self, params: SweepParameters
    ) -> AdapterResult[SolidWorksFeature]:
        """Create a sweep feature.

        Args:
            params (SweepParameters): The params value.

        Returns:
            AdapterResult[SolidWorksFeature]: The result produced by the operation.
        """
        pass

    @abstractmethod
    def create_loft(
        self, params: LoftParameters
    ) -> AdapterResult[SolidWorksFeature]:
        """Create a loft feature.

        Args:
            params (LoftParameters): The params value.

        Returns:
            AdapterResult[SolidWorksFeature]: The result produced by the operation.
        """
        pass

    # Sketch Operations
    @abstractmethod
    def create_sketch(self, plane: str) -> AdapterResult[str]:
        """Create a new sketch on the specified plane.

        Args:
            plane (str): The plane value.

        Returns:
            AdapterResult[str]: The result produced by the operation.
        """
        pass

    @abstractmethod
    def add_line(
        self, x1: float, y1: float, x2: float, y2: float
    ) -> AdapterResult[str]:
        """Add a line to the current sketch.

        Args:
            x1 (float): The x1 value.
            y1 (float): The y1 value.
            x2 (float): The x2 value.
            y2 (float): The y2 value.

        Returns:
            AdapterResult[str]: The result produced by the operation.
        """
        pass

    @abstractmethod
    def add_circle(
        self, center_x: float, center_y: float, radius: float
    ) -> AdapterResult[str]:
        """Add a circle to the current sketch.

        Args:
            center_x (float): The center x value.
            center_y (float): The center y value.
            radius (float): The radius value.

        Returns:
            AdapterResult[str]: The result produced by the operation.
        """
        pass

    @abstractmethod
    def add_rectangle(
        self, x1: float, y1: float, x2: float, y2: float
    ) -> AdapterResult[str]:
        """Add a rectangle to the current sketch.

        Args:
            x1 (float): The x1 value.
            y1 (float): The y1 value.
            x2 (float): The x2 value.
            y2 (float): The y2 value.

        Returns:
            AdapterResult[str]: The result produced by the operation.
        """
        pass

    def add_arc(
        self,
        center_x: float,
        center_y: float,
        start_x: float,
        start_y: float,
        end_x: float,
        end_y: float,
    ) -> AdapterResult[str]:
        """Add an arc to the current sketch.

        Args:
            center_x (float): The center x value.
            center_y (float): The center y value.
            start_x (float): The start x value.
            start_y (float): The start y value.
            end_x (float): The end x value.
            end_y (float): The end y value.

        Returns:
            AdapterResult[str]: The result produced by the operation.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="add_arc is not implemented by this adapter",
        )

    def add_spline(self, points: list[dict[str, float]]) -> AdapterResult[str]:
        """Add a spline through the provided points.

        Args:
            points (list[dict[str, float]]): The points value.

        Returns:
            AdapterResult[str]: The result produced by the operation.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="add_spline is not implemented by this adapter",
        )

    def add_centerline(
        self, x1: float, y1: float, x2: float, y2: float
    ) -> AdapterResult[str]:
        """Add a centerline to the current sketch.

        Args:
            x1 (float): The x1 value.
            y1 (float): The y1 value.
            x2 (float): The x2 value.
            y2 (float): The y2 value.

        Returns:
            AdapterResult[str]: The result produced by the operation.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="add_centerline is not implemented by this adapter",
        )

    def add_polygon(
        self, center_x: float, center_y: float, radius: float, sides: int
    ) -> AdapterResult[str]:
        """Add a regular polygon to the current sketch.

        Args:
            center_x (float): The center x value.
            center_y (float): The center y value.
            radius (float): The radius value.
            sides (int): The sides value.

        Returns:
            AdapterResult[str]: The result produced by the operation.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="add_polygon is not implemented by this adapter",
        )

    def add_ellipse(
        self,
        center_x: float,
        center_y: float,
        major_axis: float,
        minor_axis: float,
    ) -> AdapterResult[str]:
        """Add an ellipse to the current sketch.

        Args:
            center_x (float): The center x value.
            center_y (float): The center y value.
            major_axis (float): The major axis value.
            minor_axis (float): The minor axis value.

        Returns:
            AdapterResult[str]: The result produced by the operation.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="add_ellipse is not implemented by this adapter",
        )

    def add_sketch_constraint(
        self,
        entity1: str,
        entity2: str | None,
        relation_type: str,
        entity3: str | None = None,
    ) -> AdapterResult[str]:
        """Apply a geometric constraint between sketch entities.

        Args:
            entity1 (str): The entity1 value.
            entity2 (str | None): The entity2 value.
            relation_type (str): The relation type value.
            entity3 (str | None): Third entity ID, only used by the
                ``symmetric`` relation (the centerline of symmetry). All
                other relation types reject a non-null ``entity3``.

        Returns:
            AdapterResult[str]: The result produced by the operation.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="add_sketch_constraint is not implemented by this adapter",
        )

    def add_sketch_dimension(
        self,
        entity1: str,
        entity2: str | None,
        dimension_type: str,
        value: float,
    ) -> AdapterResult[str]:
        """Add a sketch dimension.

        Args:
            entity1 (str): The entity1 value.
            entity2 (str | None): The entity2 value.
            dimension_type (str): The dimension type value.
            value (float): The value value.

        Returns:
            AdapterResult[str]: The result produced by the operation.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="add_sketch_dimension is not implemented by this adapter",
        )

    def check_sketch_fully_defined(
        self, sketch_name: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Check whether a sketch is fully defined.

        Args:
            sketch_name (str | None): Optional sketch name to inspect. Defaults to None.

        Returns:
            AdapterResult[dict[str, Any]]: Definition status payload.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="check_sketch_fully_defined is not implemented by this adapter",
        )

    def get_over_defining_relations(self) -> AdapterResult[dict[str, Any]]:
        """List the over-defining relations of the active sketch.

        Returns:
            AdapterResult[dict[str, Any]]: ``{"count": int, "relations":
            [{"relation_type": int, "relation_name": str | None}, ...]}``.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="get_over_defining_relations is not implemented by this adapter",
        )

    def sketch_linear_pattern(
        self,
        entities: list[str],
        direction_x: float,
        direction_y: float,
        spacing: float,
        count: int,
    ) -> AdapterResult[str]:
        """Create a linear pattern of sketch entities.

        Args:
            entities (list[str]): The entities value.
            direction_x (float): The direction x value.
            direction_y (float): The direction y value.
            spacing (float): The spacing value.
            count (int): The count value.

        Returns:
            AdapterResult[str]: The result produced by the operation.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="sketch_linear_pattern is not implemented by this adapter",
        )

    def sketch_circular_pattern(
        self,
        entities: list[str],
        angle: float,
        count: int,
    ) -> AdapterResult[str]:
        """Create a circular pattern of sketch entities around the sketch origin.

        ``CreateCircularSketchStepAndRepeat`` has no centre parameter and always
        rotates about the sketch origin, so place the seed at the desired radius.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="sketch_circular_pattern is not implemented by this adapter",
        )

    def sketch_mirror(
        self, entities: list[str], mirror_line: str
    ) -> AdapterResult[str]:
        """Mirror sketch entities about a mirror line.

        Args:
            entities (list[str]): The entities value.
            mirror_line (str): The mirror line value.

        Returns:
            AdapterResult[str]: The result produced by the operation.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="sketch_mirror is not implemented by this adapter",
        )

    def sketch_offset(
        self,
        entities: list[str],
        offset_distance: float,
        reverse_direction: bool,
    ) -> AdapterResult[str]:
        """Offset sketch entities.

        Args:
            entities (list[str]): The entities value.
            offset_distance (float): The offset distance value.
            reverse_direction (bool): The reverse direction value.

        Returns:
            AdapterResult[str]: The result produced by the operation.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="sketch_offset is not implemented by this adapter",
        )

    def add_sketch_circle(
        self,
        center_x: float,
        center_y: float,
        radius: float,
        construction: bool = False,
    ) -> AdapterResult[str]:
        """Alias for add_circle used by some tool flows.

        Args:
            center_x (float): The center x value.
            center_y (float): The center y value.
            radius (float): The radius value.
            construction (bool): The construction value. Defaults to False.

        Returns:
            AdapterResult[str]: The result produced by the operation.
        """
        return self.add_circle(center_x, center_y, radius)

    def create_cut(self, sketch_name: str, depth: float) -> AdapterResult[str]:
        """Create a cut feature from an existing sketch.

        Args:
            sketch_name (str): The sketch name value.
            depth (float): The depth value.

        Returns:
            AdapterResult[str]: The result produced by the operation.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="create_cut is not implemented by this adapter",
        )

    def create_cut_extrude(
        self, params: ExtrusionParameters
    ) -> AdapterResult[Any]:
        """Create a cut-extrude feature from the active sketch.

        Cuts material from the current solid body using the active sketch profile.
        Equivalent to SolidWorks Insert > Cut > Extrude.

        Args:
            params (ExtrusionParameters): Depth and direction parameters.

        Returns:
            AdapterResult: Feature result or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="create_cut_extrude is not implemented by this adapter",
        )

    def add_fillet(
        self,
        radius: float,
        edge_points: list[list[float]],
        propagate: bool = True,
    ) -> AdapterResult[Any]:
        """Add a fillet of ``radius`` (mm) to edges located by ``edge_points`` (``[x, y, z]`` mm).

        When ``propagate=True``, the fillet follows tangent-continuous edges.
        Pass ``propagate=False`` and list every edge explicitly for a closed
        tangent-continuous loop, where ``FeatureFillet3`` returns null if
        propagation is enabled.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="add_fillet is not implemented by this adapter",
        )

    def add_chamfer(
        self,
        distance: float,
        edge_points: list[list[float]],
        face_points: list[list[float]] | None = None,
        tangent_propagation: bool = False,
    ) -> AdapterResult[Any]:
        """Add a 45° chamfer of ``distance`` (mm) to ``edge_points`` and optional ``face_points``.

        Points are ``[x, y, z]`` in mm; ``face_points`` chamfers all edges of
        each face. ``tangent_propagation`` follows tangent-connected edges.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="add_chamfer is not implemented by this adapter",
        )

    def mirror_feature(
        self, params: MirrorFeatureParameters
    ) -> AdapterResult[Any]:
        """Mirror existing features about a reference plane.

        Args:
            params (MirrorFeatureParameters): Mirror plane, features, options.

        Returns:
            AdapterResult: Feature result or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="mirror_feature is not implemented by this adapter",
        )

    def circular_pattern_feature(
        self, params: CircularPatternParameters
    ) -> AdapterResult[Any]:
        """Create a circular pattern of features about an axis.

        Args:
            params (CircularPatternParameters): Axis, features, count, angle.

        Returns:
            AdapterResult: Feature result or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="circular_pattern_feature is not implemented by this adapter",
        )

    def linear_pattern_feature(
        self, params: LinearPatternParameters
    ) -> AdapterResult[Any]:
        """Create a linear pattern of features along a direction.

        Args:
            params (LinearPatternParameters): Direction, features, count, spacing.

        Returns:
            AdapterResult: Feature result or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="linear_pattern_feature is not implemented by this adapter",
        )

    def shell(self, params: ShellParameters) -> AdapterResult[Any]:
        """Hollow out the solid body, optionally removing faces.

        Args:
            params (ShellParameters): Thickness, faces to remove, direction.

        Returns:
            AdapterResult: Feature result or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="shell is not implemented by this adapter",
        )

    def draft(self, params: DraftParameters) -> AdapterResult[Any]:
        """Apply a neutral-plane draft to selected faces.

        Args:
            params (DraftParameters): Angle, neutral plane, faces, direction.

        Returns:
            AdapterResult: Feature result or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="draft is not implemented by this adapter",
        )

    def create_plane(self, params: CreatePlaneParameters) -> AdapterResult[Any]:
        """Create a constraint-based reference plane.

        Args:
            params (CreatePlaneParameters): Mode, references, distance/angle.

        Returns:
            AdapterResult: Feature result or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="create_plane is not implemented by this adapter",
        )

    def create_axis(self, params: CreateAxisParameters) -> AdapterResult[Any]:
        """Create a reference axis.

        Args:
            params (CreateAxisParameters): Mode and references.

        Returns:
            AdapterResult: Feature result or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="create_axis is not implemented by this adapter",
        )

    def import_dxf_dwg(
        self, params: ImportDxfDwgParameters
    ) -> AdapterResult[Any]:
        """Import a DXF/DWG file into the active part as a sketch feature.

        Selects ``params.plane`` and inserts the file's 2D geometry on it via
        ``IFeatureManager::InsertDwgOrDxfFile2``.

        Args:
            params (ImportDxfDwgParameters): File path, plane, scale/position,
                and import options.

        Returns:
            AdapterResult: Feature result (the inserted DXF/DWG sketch feature)
            or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="import_dxf_dwg is not implemented by this adapter",
        )

    def rename_feature(
        self, params: RenameFeatureParameters
    ) -> AdapterResult[Any]:
        """Rename a feature in the active document's tree.

        Args:
            params (RenameFeatureParameters): Old and new feature names.

        Returns:
            AdapterResult: Feature result or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="rename_feature is not implemented by this adapter",
        )

    def create_reference_point(
        self, params: CreateReferencePointParameters
    ) -> AdapterResult[Any]:
        """Create one or more reference points.

        Args:
            params (CreateReferencePointParameters): Mode, references,
                distribution.

        Returns:
            AdapterResult: Feature result or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="create_reference_point is not implemented by this adapter",
        )

    def create_coordinate_system(
        self, params: CreateCoordinateSystemParameters
    ) -> AdapterResult[Any]:
        """Create a coordinate-system feature at a numeric position/rotation.

        Args:
            params (CreateCoordinateSystemParameters): Position and rotation.

        Returns:
            AdapterResult: Feature result or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="create_coordinate_system is not implemented by this adapter",
        )

    def create_equation_driven_curve(
        self, params: CreateEquationCurveParameters
    ) -> AdapterResult[str]:
        """Create an equation-driven curve in the active sketch.

        Args:
            params (CreateEquationCurveParameters): Expressions and range.

        Returns:
            AdapterResult[str]: Registered sketch-entity ID or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="create_equation_driven_curve is not implemented by this adapter",
        )

    def set_global_variable(
        self, params: SetGlobalVariableParameters
    ) -> AdapterResult[dict[str, Any]]:
        """Add or update a global variable in the equation manager.

        Args:
            params (SetGlobalVariableParameters): Name, expression, scope.

        Returns:
            AdapterResult[dict[str, Any]]: Equation index/text or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="set_global_variable is not implemented by this adapter",
        )

    def create_equation(
        self, params: CreateEquationParameters
    ) -> AdapterResult[dict[str, Any]]:
        """Add or update a driving equation in the equation manager.

        Args:
            params (CreateEquationParameters): Equation text and scope.

        Returns:
            AdapterResult[dict[str, Any]]: Equation index/text or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="create_equation is not implemented by this adapter",
        )

    def create_configuration(
        self, params: CreateConfigurationParameters
    ) -> AdapterResult[dict[str, Any]]:
        """Create a configuration on the active model.

        Args:
            params (CreateConfigurationParameters): Name and metadata.

        Returns:
            AdapterResult[dict[str, Any]]: Configuration name or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="create_configuration is not implemented by this adapter",
        )

    def set_active_configuration(
        self, name: str
    ) -> AdapterResult[dict[str, Any]]:
        """Activate a configuration by name and rebuild.

        Args:
            name (str): Configuration name to activate.

        Returns:
            AdapterResult[dict[str, Any]]: Activation details or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="set_active_configuration is not implemented by this adapter",
        )

    def measure(self, params: MeasureParameters) -> AdapterResult[dict[str, Any]]:
        """Measure the given entities (distances, lengths, areas, angles).

        Args:
            params (MeasureParameters): Entities and arc-distance option.

        Returns:
            AdapterResult[dict[str, Any]]: Measured values (millimetres,
            mm², degrees) or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="measure is not implemented by this adapter",
        )

    def apply_material(
        self, params: ApplyMaterialParameters
    ) -> AdapterResult[dict[str, Any]]:
        """Assign a material to the active part.

        Args:
            params (ApplyMaterialParameters): Material, database, scope.

        Returns:
            AdapterResult[dict[str, Any]]: Applied material details or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="apply_material is not implemented by this adapter",
        )

    def add_thread(
        self, params: AddThreadParameters
    ) -> AdapterResult[dict[str, Any]]:
        """Add a cosmetic thread to a circular edge.

        Args:
            params (AddThreadParameters): Edge location and thread spec.

        Returns:
            AdapterResult[dict[str, Any]]: Thread feature details or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="add_thread is not implemented by this adapter",
        )

    def create_bom(
        self, params: CreateBomParameters
    ) -> AdapterResult[dict[str, Any]]:
        """Insert a BOM table and return its contents.

        Args:
            params (CreateBomParameters): BOM type, configuration, template.

        Returns:
            AdapterResult[dict[str, Any]]: Table contents or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="create_bom is not implemented by this adapter",
        )

    def export_bom_csv(
        self, params: CreateBomParameters
    ) -> AdapterResult[dict[str, Any]]:
        """Insert a BOM table and write its contents to a CSV file.

        Args:
            params (CreateBomParameters): BOM options plus ``file_path``.

        Returns:
            AdapterResult[dict[str, Any]]: Export summary or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="export_bom_csv is not implemented by this adapter",
        )

    def insert_component(
        self, params: InsertComponentParameters
    ) -> AdapterResult[dict[str, Any]]:
        """Insert a component into the active assembly.

        Args:
            params (InsertComponentParameters): File, position, rotation,
                configuration.

        Returns:
            AdapterResult[dict[str, Any]]: Inserted component details or
            error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="insert_component is not implemented by this adapter",
        )

    def remove_component(
        self, params: ComponentRefParameters
    ) -> AdapterResult[dict[str, Any]]:
        """Delete a component from the active assembly.

        Args:
            params (ComponentRefParameters): Component name.

        Returns:
            AdapterResult[dict[str, Any]]: Removal confirmation or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="remove_component is not implemented by this adapter",
        )

    def replace_component(
        self, params: ReplaceComponentParameters
    ) -> AdapterResult[dict[str, Any]]:
        """Replace a component with another model.

        Args:
            params (ReplaceComponentParameters): Component, replacement file
                and options.

        Returns:
            AdapterResult[dict[str, Any]]: Replacement details or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="replace_component is not implemented by this adapter",
        )

    def move_component(
        self, params: MoveComponentParameters
    ) -> AdapterResult[dict[str, Any]]:
        """Move a component to a position in assembly space.

        Args:
            params (MoveComponentParameters): Component and target position.

        Returns:
            AdapterResult[dict[str, Any]]: Resulting position or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="move_component is not implemented by this adapter",
        )

    def rotate_component(
        self, params: RotateComponentParameters
    ) -> AdapterResult[dict[str, Any]]:
        """Rotate a component about an axis in assembly space.

        Args:
            params (RotateComponentParameters): Component, axis and angle.

        Returns:
            AdapterResult[dict[str, Any]]: Rotation confirmation or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="rotate_component is not implemented by this adapter",
        )

    def fix_component(
        self, params: ComponentRefParameters
    ) -> AdapterResult[dict[str, Any]]:
        """Fix a component (make it immovable).

        Args:
            params (ComponentRefParameters): Component name.

        Returns:
            AdapterResult[dict[str, Any]]: Fixed-state confirmation or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="fix_component is not implemented by this adapter",
        )

    def float_component(
        self, params: ComponentRefParameters
    ) -> AdapterResult[dict[str, Any]]:
        """Float a component (make it movable).

        Args:
            params (ComponentRefParameters): Component name.

        Returns:
            AdapterResult[dict[str, Any]]: Float-state confirmation or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="float_component is not implemented by this adapter",
        )

    def pattern_components_linear(
        self, params: ComponentLinearPatternParameters
    ) -> AdapterResult[SolidWorksFeature]:
        """Create a local linear component pattern in the active assembly.

        Args:
            params (ComponentLinearPatternParameters): Seeds, count, spacing
                and direction reference.

        Returns:
            AdapterResult[SolidWorksFeature]: Pattern feature or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="pattern_components_linear is not implemented by this adapter",
        )

    def pattern_components_circular(
        self, params: ComponentCircularPatternParameters
    ) -> AdapterResult[SolidWorksFeature]:
        """Create a local circular component pattern in the active assembly.

        Args:
            params (ComponentCircularPatternParameters): Seeds, count, angle
                and axis reference.

        Returns:
            AdapterResult[SolidWorksFeature]: Pattern feature or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="pattern_components_circular is not implemented by this adapter",
        )

    def pattern_components_chain(
        self, params: ComponentChainPatternParameters
    ) -> AdapterResult[SolidWorksFeature]:
        """Create a chain component pattern (roller chain, belt) in the active
        assembly along a sketch path.

        Args:
            params (ComponentChainPatternParameters): Path segment, one or two
                seed groups (component + path-links + alignment plane), pitch
                method, fill/count/spacing and options.

        Returns:
            AdapterResult[SolidWorksFeature]: Pattern feature or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="pattern_components_chain is not implemented by this adapter",
        )

    def insert_belt_chain(
        self, params: BeltChainParameters
    ) -> AdapterResult[SolidWorksFeature]:
        """Create a Belt/Chain assembly feature coupling pulley/sprocket
        components in the active assembly.

        Args:
            params (BeltChainParameters): Pulley components + pitch diameters,
                belt-location plane, engage/create-belt-part flags.

        Returns:
            AdapterResult[SolidWorksFeature]: Belt feature or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="insert_belt_chain is not implemented by this adapter",
        )

    def add_mate(
        self, params: AddMateParameters
    ) -> AdapterResult[dict[str, Any]]:
        """Add a standard mate between selected entities.

        Args:
            params (AddMateParameters): Mate type, entities and options.

        Returns:
            AdapterResult[dict[str, Any]]: Created mate details or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="add_mate is not implemented by this adapter",
        )

    def list_mates(self) -> AdapterResult[list[dict[str, Any]]]:
        """List the mates of the active assembly.

        Returns:
            AdapterResult[list[dict[str, Any]]]: One entry per mate (name,
            type, suppression state) or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="list_mates is not implemented by this adapter",
        )

    def delete_mate(
        self, params: MateRefParameters
    ) -> AdapterResult[dict[str, Any]]:
        """Delete a mate by feature name.

        Args:
            params (MateRefParameters): Mate feature name.

        Returns:
            AdapterResult[dict[str, Any]]: Deletion confirmation or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="delete_mate is not implemented by this adapter",
        )

    def suppress_mate(
        self, params: SuppressMateParameters
    ) -> AdapterResult[dict[str, Any]]:
        """Suppress or unsuppress a mate by feature name.

        Args:
            params (SuppressMateParameters): Mate name and target state.

        Returns:
            AdapterResult[dict[str, Any]]: Resulting state or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="suppress_mate is not implemented by this adapter",
        )

    def set_component_solving(
        self, params: SetComponentSolvingParameters
    ) -> AdapterResult[dict[str, Any]]:
        """Set a subassembly component's solve mode (rigid or flexible).

        Args:
            params (SetComponentSolvingParameters): Component name and mode.

        Returns:
            AdapterResult[dict[str, Any]]: Resulting solve mode or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="set_component_solving is not implemented by this adapter",
        )

    def set_component_configuration(
        self, params: SetComponentConfigurationParameters
    ) -> AdapterResult[dict[str, Any]]:
        """Set the child configuration referenced by a component in the active assembly config."""
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="set_component_configuration is not implemented by this adapter",
        )

    # Motion-study Operations
    def create_motion_study(
        self, params: MotionStudyParameters
    ) -> AdapterResult[dict[str, Any]]:
        """Create (or re-select) a motion study and set its analysis type.

        Args:
            params (MotionStudyParameters): Study name, type and duration.

        Returns:
            AdapterResult[dict[str, Any]]: Study name/type or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="create_motion_study is not implemented by this adapter",
        )

    def ensure_motion_addin(self) -> AdapterResult[dict[str, Any]]:
        """Ensure the SOLIDWORKS Motion add-in is loaded.

        Returns:
            AdapterResult[dict[str, Any]]: Add-in load state or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="ensure_motion_addin is not implemented by this adapter",
        )

    def add_motor(
        self, params: MotionMotorParameters
    ) -> AdapterResult[dict[str, Any]]:
        """Add a rotary or linear constant-speed motor to a motion study.

        Args:
            params (MotionMotorParameters): Motor type, entity, speed.

        Returns:
            AdapterResult[dict[str, Any]]: Created motor feature or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="add_motor is not implemented by this adapter",
        )

    def add_gravity(
        self, params: MotionGravityParameters
    ) -> AdapterResult[dict[str, Any]]:
        """Add gravity to a motion study.

        Args:
            params (MotionGravityParameters): Axis, strength, direction.

        Returns:
            AdapterResult[dict[str, Any]]: Created gravity feature or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="add_gravity is not implemented by this adapter",
        )

    def calculate_motion(
        self, params: MotionStudyRefParameters
    ) -> AdapterResult[dict[str, Any]]:
        """Solve a motion study.

        Args:
            params (MotionStudyRefParameters): Target study name.

        Returns:
            AdapterResult[dict[str, Any]]: Calculation result or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="calculate_motion is not implemented by this adapter",
        )

    def set_motion_time(
        self, params: MotionTimeParameters
    ) -> AdapterResult[dict[str, Any]]:
        """Position a calculated motion study at a point in time.

        Args:
            params (MotionTimeParameters): Time in seconds and study name.

        Returns:
            AdapterResult[dict[str, Any]]: Applied time or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="set_motion_time is not implemented by this adapter",
        )

    def export_motion_video(
        self, params: MotionExportParameters
    ) -> AdapterResult[dict[str, Any]]:
        """Export a motion study animation to a single-file H.264 video.

        The container is chosen by the output path suffix (``.mp4``/``.mkv``/
        ``.flv``); ``.avi`` is not available headlessly.

        Args:
            params (MotionExportParameters): Output path and study name.

        Returns:
            AdapterResult[dict[str, Any]]: Output path or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="export_motion_video is not implemented by this adapter",
        )

    def list_motion_studies(self) -> AdapterResult[list[dict[str, Any]]]:
        """List the motion studies of the active document.

        Returns:
            AdapterResult[list[dict[str, Any]]]: One entry per study or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="list_motion_studies is not implemented by this adapter",
        )

    def add_motion_spring(
        self, params: MotionSpringParameters
    ) -> AdapterResult[dict[str, Any]]:
        """Add a spring force element to a motion study.

        Args:
            params (MotionSpringParameters): Spring type, endpoints, k, L0.

        Returns:
            AdapterResult[dict[str, Any]]: Created spring feature or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="add_motion_spring is not implemented by this adapter",
        )

    def add_motion_damper(
        self, params: MotionDamperParameters
    ) -> AdapterResult[dict[str, Any]]:
        """Add a damper force element to a motion study.

        Args:
            params (MotionDamperParameters): Damper type, endpoints, c.

        Returns:
            AdapterResult[dict[str, Any]]: Created damper feature or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="add_motion_damper is not implemented by this adapter",
        )

    def add_motion_force(
        self, params: MotionForceParameters
    ) -> AdapterResult[dict[str, Any]]:
        """Add an applied force/torque to a motion study.

        Args:
            params (MotionForceParameters): Force type, location, magnitude.

        Returns:
            AdapterResult[dict[str, Any]]: Created force feature or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="add_motion_force is not implemented by this adapter",
        )

    @abstractmethod
    def exit_sketch(self) -> AdapterResult[None]:
        """Exit sketch editing mode.

        Returns:
            AdapterResult[None]: The result produced by the operation.
        """
        pass

    def blank_sketch(self, sketch: str) -> AdapterResult[None]:
        """Hide a named sketch (construction scaffolding that should not render).

        Args:
            sketch (str): The sketch feature name.

        Returns:
            AdapterResult[None]: SUCCESS once blanked, or an error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="blank_sketch is not implemented by this adapter",
        )

    # Analysis Operations
    @abstractmethod
    def get_mass_properties(self) -> AdapterResult[MassProperties]:
        """Get mass properties of the current model.

        Returns:
            AdapterResult[MassProperties]: The result produced by the operation.
        """
        pass

    # Export Operations
    @abstractmethod
    def export_image(self, payload: dict) -> AdapterResult[dict]:
        """Export a viewport screenshot (PNG/JPG) of the current model.

        Payload keys: file_path (str): Absolute output path. width (int): Image width in pixels.
        height (int): Image height in pixels. view_orientation (str): One of "isometric",
        "front", "top", "right", "back", "bottom", "current".

        Args:
            payload (dict): The payload value.

        Returns:
            AdapterResult[dict]: The result produced by the operation.
        """
        pass

    @abstractmethod
    def export_file(
        self, file_path: str, format_type: str
    ) -> AdapterResult[None]:
        """Export the current model to a file.

        Args:
            file_path (str): Path to the target file.
            format_type (str): The format type value.

        Returns:
            AdapterResult[None]: The result produced by the operation.
        """
        pass

    # Dimension Operations
    @abstractmethod
    def get_dimension(self, name: str) -> AdapterResult[float]:
        """Get the value of a dimension.

        Args:
            name (str): The name value.

        Returns:
            AdapterResult[float]: The result produced by the operation.
        """
        pass

    @abstractmethod
    def set_dimension(self, name: str, value: float) -> AdapterResult[None]:
        """Set the value of a dimension.

        Args:
            name (str): The name value.
            value (float): The value value.

        Returns:
            AdapterResult[None]: The result produced by the operation.
        """
        pass

    # Utility Methods
    def update_metrics(self, operation_time: float, success: bool) -> None:
        """Update adapter metrics.

        Args:
            operation_time (float): The operation time value.
            success (bool): The success value.

        Returns:
            None: None.
        """
        self._metrics["operations_count"] += 1
        if not success:
            self._metrics["errors_count"] += 1

        # Update average response time
        current_avg = self._metrics["average_response_time"]
        count = self._metrics["operations_count"]
        self._metrics["average_response_time"] = (
            current_avg * (count - 1) + operation_time
        ) / count

    def get_metrics(self) -> dict[str, Any]:
        """Get adapter metrics.

        Returns:
            dict[str, Any]: A dictionary containing the resulting values.
        """
        return self._metrics.copy()
