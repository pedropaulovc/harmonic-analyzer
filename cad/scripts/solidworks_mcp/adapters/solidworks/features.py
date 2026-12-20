"""Feature-domain mixin for PyWin32 SolidWorks operations."""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime
from types import SimpleNamespace
from typing import Any, NamedTuple, cast

import _com

from .. import sw_type_info as _sw_type_info
from ..base import (
    AdapterResult,
    AdapterResultStatus,
    CircularPatternParameters,
    DraftParameters,
    ExtrusionParameters,
    LinearPatternParameters,
    LoftParameters,
    MirrorFeatureParameters,
    RevolveParameters,
    ShellParameters,
    SolidWorksFeature,
    SweepParameters,
)
from ..com_variant import empty_double_array, null_callout

logger = logging.getLogger(__name__)


class SolidWorksFeaturesMixin:
    """Expose SolidWorks feature methods via mixin-local implementation helpers."""

    def create_extrusion(
        self, params: ExtrusionParameters
    ) -> AdapterResult[SolidWorksFeature]:
        return _create_extrusion_impl(self, params)

    def create_revolve(
        self, params: RevolveParameters
    ) -> AdapterResult[SolidWorksFeature]:
        return _create_revolve_impl(self, params)

    def create_sweep(
        self, params: SweepParameters
    ) -> AdapterResult[SolidWorksFeature]:
        return _create_sweep_impl(self, params)

    def create_loft(
        self, params: LoftParameters
    ) -> AdapterResult[SolidWorksFeature]:
        return _create_loft_impl(self, params)

    def create_cut_extrude(
        self, params: ExtrusionParameters
    ) -> AdapterResult[SolidWorksFeature]:
        return _create_cut_extrude_impl(self, params)

    def add_fillet(
        self,
        radius: float,
        edge_points: list[list[float]],
        propagate: bool = True,
    ) -> AdapterResult[SolidWorksFeature]:
        return _add_fillet_impl(self, radius, edge_points, propagate)

    def add_chamfer(
        self,
        distance: float,
        edge_points: list[list[float]],
        face_points: list[list[float]] | None = None,
        tangent_propagation: bool = False,
    ) -> AdapterResult[SolidWorksFeature]:
        return _add_chamfer_impl(
            self, distance, edge_points, face_points, tangent_propagation
        )

    def mirror_feature(
        self, params: MirrorFeatureParameters
    ) -> AdapterResult[SolidWorksFeature]:
        return _mirror_feature_impl(self, params)

    def circular_pattern_feature(
        self, params: CircularPatternParameters
    ) -> AdapterResult[SolidWorksFeature]:
        return _circular_pattern_impl(self, params)

    def linear_pattern_feature(
        self, params: LinearPatternParameters
    ) -> AdapterResult[SolidWorksFeature]:
        return _linear_pattern_impl(self, params)

    def shell(self, params: ShellParameters) -> AdapterResult[SolidWorksFeature]:
        return _shell_impl(self, params)

    def draft(self, params: DraftParameters) -> AdapterResult[SolidWorksFeature]:
        return _draft_impl(self, params)


def _create_extrusion_impl(
    adapter: Any, params: ExtrusionParameters
) -> AdapterResult[SolidWorksFeature]:
    """Create a boss-extrude feature from the active sketch profile.

    Tries ``FeatureExtrusion3`` first, falling back to ``FeatureExtrusion2``
    (or ``FeatureExtrusionThin2`` / ``FeatureExtruThin2`` when
    ``params.thin_feature`` is set). Depth, thickness, and corner fillet radii
    are mm (converted to m); draft angle is degrees. Returns
    ``SolidWorksFeature`` with ``type == "Extrusion"``.
    """
    if not adapter.currentModel:
        return AdapterResult(status=AdapterResultStatus.ERROR, error="No active model")

    def _extrusion_operation() -> SolidWorksFeature:
        """Inner COM closure that builds and returns the extrusion feature.

        Normalises ``params`` into a ``SimpleNamespace`` so every attribute
        access is guaranteed safe regardless of the dataclass version.  Picks
        the thin-wall or solid branch, then tries the modern API first before
        falling back to the legacy one.

        Returns:
            SolidWorksFeature: Populated feature descriptor on success.

        Raises:
            Exception: If both API variants return ``None``.
        """
        normalized = SimpleNamespace(
            depth=float(getattr(params, "depth", 0.0)),
            draft_angle=float(getattr(params, "draft_angle", 0.0)),
            reverse_direction=bool(getattr(params, "reverse_direction", False)),
            thin_feature=bool(getattr(params, "thin_feature", False)),
            thin_thickness=getattr(params, "thin_thickness", None),
            merge_result=bool(getattr(params, "merge_result", True)),
            both_directions=bool(getattr(params, "both_directions", False)),
            auto_fillet_corners=bool(getattr(params, "auto_fillet_corners", False)),
            fillet_corners_radius=float(getattr(params, "fillet_corners_radius", 0.0)),
        )
        feature_manager = adapter.currentModel.FeatureManager

        if normalized.thin_feature and normalized.thin_thickness:
            t0 = adapter.constants.get("swStartSketchPlane", 0)
            t1 = (
                adapter.constants["swEndCondMidPlane"]
                if normalized.both_directions
                else adapter.constants["swEndCondBlind"]
            )
            try:
                feature = feature_manager.FeatureExtrusionThin2(
                    True,
                    False,
                    normalized.reverse_direction,
                    t1,
                    adapter.constants["swEndCondBlind"],
                    normalized.depth / 1000.0,
                    0.0,
                    False,
                    False,
                    False,
                    False,
                    normalized.draft_angle * 3.14159 / 180.0,
                    0.0,
                    False,
                    False,
                    False,
                    False,
                    normalized.merge_result,
                    normalized.thin_thickness / 1000.0,
                    normalized.thin_thickness / 1000.0,
                    0.0,
                    0,
                    0,
                    normalized.auto_fillet_corners,
                    normalized.fillet_corners_radius / 1000.0,
                    False,
                    True,
                    t0,
                    0.0,
                    False,
                )
            except Exception:
                feature = feature_manager.FeatureExtruThin2(
                    normalized.depth / 1000.0,
                    0.0,
                    False,
                    normalized.draft_angle * 3.14159 / 180.0,
                    0.0,
                    False,
                    False,
                    normalized.merge_result,
                    False,
                    True,
                    normalized.thin_thickness / 1000.0,
                    normalized.thin_thickness / 1000.0,
                    False,
                    False,
                    False,
                    adapter.constants["swEndCondBlind"],
                    adapter.constants["swEndCondBlind"],
                )
        else:
            t0 = adapter.constants.get("swStartSketchPlane", 0)
            # Mid-plane extrusion: T1 carries the end condition; depth stays
            # the TOTAL depth (SolidWorks splits it across both sides).
            t1 = (
                adapter.constants["swEndCondMidPlane"]
                if normalized.both_directions
                else adapter.constants["swEndCondBlind"]
            )
            try:
                feature = feature_manager.FeatureExtrusion3(
                    True,
                    False,
                    normalized.reverse_direction,
                    t1,
                    adapter.constants["swEndCondBlind"],
                    normalized.depth / 1000.0,
                    0.0,
                    False,
                    False,
                    False,
                    False,
                    normalized.draft_angle * 3.14159 / 180.0,
                    0.0,
                    False,
                    False,
                    False,
                    False,
                    normalized.merge_result,
                    False,
                    True,
                    t0,
                    0.0,
                    False,
                )
            except Exception:
                feature = feature_manager.FeatureExtrusion2(
                    True,
                    False,
                    normalized.reverse_direction,
                    t1,
                    adapter.constants["swEndCondBlind"],
                    normalized.depth / 1000.0,
                    0.0,
                    False,
                    False,
                    False,
                    False,
                    normalized.draft_angle * 3.14159 / 180.0,
                    0.0,
                    False,
                    False,
                    False,
                    False,
                    normalized.merge_result,
                    False,
                    True,
                    t0,
                    0.0,
                    False,
                )

        if not feature:
            raise Exception("Failed to create extrusion feature")

        return SolidWorksFeature(
            name=feature.Name,
            type="Extrusion",
            id=adapter._get_feature_id(feature),
            parameters={
                "depth": normalized.depth,
                "draft_angle": normalized.draft_angle,
                "reverse_direction": normalized.reverse_direction,
                "thin_feature": normalized.thin_feature,
                "thin_thickness": normalized.thin_thickness,
            },
            properties={"created": datetime.now().isoformat()},
        )

    return cast(
        AdapterResult[SolidWorksFeature],
        adapter._handle_com_operation("create_extrusion", _extrusion_operation),
    )


def _create_revolve_impl(
    adapter: Any, params: RevolveParameters
) -> AdapterResult[SolidWorksFeature]:
    """Create a revolve feature from the active sketch via ``FeatureRevolve2``.

    Requires a centreline in the sketch as the rotation axis. ``params.angle``
    is degrees (360 for full revolution); ``thin_thickness`` is mm. Returns
    ``SolidWorksFeature`` with ``type == "Revolve"``.
    """
    if not adapter.currentModel:
        return AdapterResult(status=AdapterResultStatus.ERROR, error="No active model")

    def _revolve_operation() -> SolidWorksFeature:
        """Inner COM closure that builds and returns the revolve feature.

        Converts the degree angle to radians and invokes ``FeatureRevolve2``.

        Returns:
            SolidWorksFeature: Populated feature descriptor on success.

        Raises:
            Exception: If ``FeatureRevolve2`` returns ``None``.
        """
        # Detect SW major version for FeatureRevolve2 API choice
        revolve_sw_major = 0
        if getattr(adapter, "swApp", None):
            rev = adapter._attempt(
                lambda: adapter._get_attr_or_call(adapter.swApp, "RevisionNumber"),
                default="0",
            )
            try:
                revolve_sw_major = int(str(rev).split(".")[0])
            except (ValueError, IndexError):
                revolve_sw_major = 0

        import math

        if revolve_sw_major == 33:
            # IFeatureManager.FeatureRevolve2 (20 params) per gen_py SW 2025
            # SingleDir, IsSolid, IsThin, IsCut, ReverseDir, BothDirUpToSame,
            # Dir1Type, Dir2Type, Dir1Angle(rad), Dir2Angle(rad),
            # OffsetRev1/2, OffsetDist1/2, Merge, ThinThick1/2(m), AutoSelect, Propagate
            feature_manager = adapter.currentModel.FeatureManager
            feature = feature_manager.FeatureRevolve2(
                True,  # SingleDir
                True,  # IsSolid
                False,  # IsThin
                params.is_cut,  # IsCut
                params.reverse_direction,  # ReverseDir
                params.both_directions,  # BothDirUpToSame
                0,
                0,  # Dir1Type, Dir2Type
                params.angle * math.pi / 180.0,  # Dir1Angle (rad)
                (params.angle * math.pi / 180.0)
                if params.both_directions
                else 0.0,  # Dir2Angle
                False,
                False,  # OffsetRev1/2
                0.0,
                0.0,  # OffsetDist1/2
                params.merge_result,  # Merge
                (params.thin_thickness or 0.0) / 1000.0,
                0.0,  # ThinThick1/2
                True,  # AutoSelect
                False,  # Propagate
            )
        else:
            feature_manager = adapter.currentModel.FeatureManager
            feature = feature_manager.FeatureRevolve2(
                not params.both_directions,
                True,
                params.thin_feature,
                params.is_cut,
                params.reverse_direction,
                False,
                adapter.constants["swEndCondBlind"],
                adapter.constants["swEndCondBlind"],
                params.angle * math.pi / 180.0,
                (params.angle * math.pi / 180.0) if params.both_directions else 0.0,
                False,
                False,
                0.0,
                0.0,
                0,
                (params.thin_thickness or 0.0) / 1000.0,
                0.0,
                params.merge_result,
                False,
                True,
            )

        # IModelDoc2.FeatureRevolve2 returns None (void) on SW 2025
        if not feature and revolve_sw_major != 33:
            raise Exception("Failed to create revolve feature")

        return SolidWorksFeature(
            name=feature.Name if feature else "Revolve-Auto",
            type="Revolve",
            id=adapter._get_feature_id(feature) if feature else "revolve_auto",
            parameters={
                "angle": params.angle,
                "reverse_direction": params.reverse_direction,
                "both_directions": params.both_directions,
                "thin_feature": params.thin_feature,
                "thin_thickness": params.thin_thickness,
            },
            properties={"created": datetime.now().isoformat()},
        )

    return cast(
        AdapterResult[SolidWorksFeature],
        adapter._handle_com_operation("create_revolve", _revolve_operation),
    )


def _select_named_feature(
    adapter: Any,
    name: str,
    mark: int,
    append: bool,
) -> bool:
    """Select a named feature via ``FeatureByName`` + ``IFeature::Select2(append, mark)``.

    Strips any ``@document`` qualifier from ``name``. Used for named entities
    (sketches, planes, axes, helices) with marks like 1=profile, 2=guide curve,
    4=sweep path; unnamed faces/edges/vertices use :func:`_select_by_point`.
    Returns ``True`` when found and selected.
    """
    bare = name.split("@", 1)[0]
    feature = adapter._attempt(
        lambda: _sw_type_info.early_bound_doc(adapter.currentModel).FeatureByName(bare),
        default=None,
    )
    if not feature:
        return False
    return bool(adapter._attempt(lambda: feature.Select2(append, mark), default=False))


def _select_by_point(
    adapter: Any,
    entity_type: str,
    point_mm: list[float],
    mark: int,
    append: bool,
) -> bool:
    """Select the part's ``"EDGE"``/``"FACE"``/``"VERTEX"`` at ``point_mm`` (mm).

    Selection is by geometry, never through the graphics view: the body entity
    nearest the point within 0.5 mm is selected with
    ``IEntity.Select2(append, mark)`` and read back from the selection manager
    (:func:`_select_points_geometric`). ``SelectByID2`` with an empty name casts
    the point through the view, so its entity depended on the seat's window,
    zoom and orientation, and a hit on the wrong entity was never caught (#1059).
    Returns ``False`` when no entity lies within reach of the point, or the
    active document is not a part.
    """
    return _select_points_geometric(adapter, entity_type, [point_mm], mark, append) is None


def _load_telemetry() -> Any | None:
    """The repo's recipe-inert ``_telemetry`` module, or ``None`` outside ``cad/scripts``."""
    try:
        import _telemetry
    except ImportError:
        return None
    return _telemetry


def _flag_feature_methods(obj: Any, interface: str, *fallback_methods: str) -> Any:
    """Bind ``obj`` to a generated COM wrapper for ``interface``, or flag ``fallback_methods``.

    If makepy data is unavailable, flags only ``fallback_methods`` (or the full
    interface when omitted). Plain test doubles pass through unchanged.
    """
    try:
        from solidworks_mcp.adapters import sw_type_info

        methods = fallback_methods or tuple(
            sw_type_info.interface_method_names(interface)
        )
        return sw_type_info.early_bound_or_flag(obj, interface, *methods)
    except Exception:
        return obj


def _read_member(obj: Any, name: str) -> Any:
    """Read a COM member that pywin32 may expose as either a property or a method.

    Because a COM object returned by a property is also callable (raising
    ``Member not found`` on default dispatch), this tries calling the member
    and falls back to the raw attribute on error. Returns ``None`` if absent.
    """
    member = getattr(obj, name, None)
    if not callable(member):
        return member
    try:
        return member()
    except Exception:
        return member


_TREE_WALK_LIMIT = 5000

# Which strategy each feature-tree lookup took, for a host that records
# telemetry (``set_tree_path_observer``). The adapter never depends on it.
_tree_path_observer: Callable[[str, str], None] | None = None


def set_tree_path_observer(observer: Callable[[str, str], None] | None) -> None:
    """Install ``observer(lookup, path)``, called once per feature-tree lookup
    with the strategy it took: ``("diff", "positional" | "walk")`` from
    :func:`_added_features` and ``("last_profile", "newest_first" | "walk")``
    from :func:`_last_profile_feature_name`. ``None`` removes it. An observer
    that raises is ignored."""
    global _tree_path_observer
    _tree_path_observer = observer


def _report_tree_path(lookup: str, path: str) -> None:
    observer = _tree_path_observer
    if observer is not None:
        try:
            observer(lookup, path)
        except Exception:
            pass


def _iter_features(adapter: Any):
    """Yield the active doc's top-level features in tree order as bare ``PyIDispatch``.

    Walks ``FirstFeature`` -> ``GetNextFeature`` via :func:`_com._com_invoke`
    (1 round trip/step vs 4 for wrapped walks; ~1.2-1.9 s saved per
    ``create_plane`` on a 40-feature part). Bind any kept feature with
    :func:`_com._bind`. Raises if the walk fails or exceeds ``_TREE_WALK_LIMIT``.
    """
    feat = _com._com_invoke(adapter.currentModel, "IModelDoc2", "FirstFeature")
    for _ in range(_TREE_WALK_LIMIT):
        if not feat:
            return
        yield feat
        feat = _com._com_invoke(feat, "IFeature", "GetNextFeature")
    if feat:
        raise RuntimeError(f"feature tree walk exceeded {_TREE_WALK_LIMIT} features")


def _iter_features_newest_first(adapter: Any):
    """Yield top-level features newest first as bare dispatches, stopping if unsupported.

    ``IModelDoc2.FeatureByPositionReverse(n)`` is 0-based from the end of the
    feature tree (``0`` is newest), taking one round trip per step so recent
    features resolve without walking the full tree.
    """
    model = adapter.currentModel
    for position in range(5000):
        try:
            feat = _com._com_invoke(model, "IModelDoc2", "FeatureByPositionReverse", position)
        except Exception:
            return
        if not feat:
            return
        yield feat


def _is_profile(feat: Any) -> bool:
    """Whether a raw feature is a sketch (``GetTypeName2 == "ProfileFeature"``)."""
    return _com._com_invoke(feat, "IFeature", "GetTypeName2") == "ProfileFeature"


def _profile_feature_names(adapter: Any) -> list[str]:
    """Return ``ProfileFeature`` sketch names in feature-tree order (earliest first).

    Walks :func:`_iter_features` reading ``GetTypeName2`` and ``Name`` by
    dispid so neither resolves as a bound method. Returns ``[]`` if unreadable.
    """
    names: list[str] = []
    try:
        for feat in _iter_features(adapter):
            try:
                if _is_profile(feat):
                    names.append(str(_com._com_invoke(feat, "IFeature", "Name")))
            except Exception:
                pass
    except Exception:
        pass
    return names


def _last_profile_feature_name(adapter: Any) -> str | None:
    """The last top-level sketch in tree order: ``_profile_feature_names()[-1]``
    found newest first, which stops at the first sketch from the end instead
    of reading every feature's type. Falls back to the forward walk when the
    newest-first search finds none."""
    try:
        for feat in _iter_features_newest_first(adapter):
            if _is_profile(feat):
                name = str(_com._com_invoke(feat, "IFeature", "Name"))
                _report_tree_path("last_profile", "newest_first")
                return name
    except Exception:
        pass
    _report_tree_path("last_profile", "walk")
    names = _profile_feature_names(adapter)
    return names[-1] if names else None


def _create_sweep_impl(
    adapter: Any, params: SweepParameters
) -> AdapterResult[SolidWorksFeature]:
    """Create a swept boss via ``IFeatureManager::InsertProtrusionSwept4``.

    Selects ``params.path`` under mark 4 and infers the closed profile as the
    first other ``ProfileFeature`` in the tree (mark 1). ``twist_angle`` is in
    degrees (when ``twist_along_path`` is set). Returns ``type == "Sweep"``.
    """
    if not adapter.currentModel:
        return AdapterResult(status=AdapterResultStatus.ERROR, error="No active model")

    if not getattr(params, "path", None):
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="Sweep requires a 'path' sketch name",
        )

    def _sweep_operation() -> SolidWorksFeature:
        """Inner COM closure that selects profile + path and runs the sweep.

        Returns:
            SolidWorksFeature: Populated feature descriptor on success.

        Raises:
            Exception: When selections fail or ``InsertProtrusionSwept4``
                returns ``None``.
        """
        import math

        feature_manager = adapter.currentModel.FeatureManager

        # Resolve the path name against the actual tree sketches so the
        # profile/path comparison is on bare names, then pick the first
        # non-path sketch as the profile.
        sketch_names = _profile_feature_names(adapter)
        path_name = params.path
        for name in sketch_names:
            if name == params.path or name.lower() == params.path.lower():
                path_name = name
                break

        # Profile = the most recently created sketch that isn't the path.
        # Preferring the latest sketch handles both a sketch path (profile is
        # drawn first, so it's the only non-path sketch) and a helix/curve
        # path (the helix's base-circle sketch precedes the profile in the
        # tree, so "first non-path" would wrongly pick the base circle).
        profile_name = None
        last = getattr(adapter, "_last_sketch_name", None)
        if last and last != path_name and last in sketch_names:
            profile_name = last
        if profile_name is None:
            profile_name = next(
                (name for name in reversed(sketch_names) if name != path_name), None
            )
        if profile_name is None:
            raise Exception(
                "Sweep needs a profile sketch distinct from the path "
                f"'{params.path}'. Sketches found: {sketch_names or 'none'}"
            )

        adapter._attempt(
            lambda: adapter.currentModel.ClearSelection2(True), default=None
        )

        if not _select_named_feature(adapter, profile_name, 1, False):
            raise Exception(f"Failed to select sweep profile sketch: {profile_name}")
        if not _select_named_feature(adapter, path_name, 4, True):
            raise Exception(f"Failed to select sweep path: {path_name}")

        twist = bool(getattr(params, "twist_along_path", False))
        twist_angle_deg = float(getattr(params, "twist_angle", 0.0))
        # swTwistControlType_e: 0 = follow path, 8 = constant twist along path.
        twist_ctrl = 8 if twist else 0
        twist_angle_rad = math.radians(twist_angle_deg) if twist else 0.0

        feature = feature_manager.InsertProtrusionSwept4(
            False,  # Propagate to next tangent edge
            False,  # Alignment (go through end faces)
            twist_ctrl,  # TwistCtrlOption (swTwistControlType_e)
            False,  # KeepTangency
            False,  # BAdvancedSmoothing
            0,  # StartMatchingType (swTangencyType_e)
            0,  # EndMatchingType
            False,  # IsThinBody
            0.0,  # Thickness1
            0.0,  # Thickness2
            0,  # ThinType (swThinWallType_e)
            0,  # PathAlign
            bool(getattr(params, "merge_result", True)),  # Merge
            True,  # UseFeatScope
            True,  # UseAutoSelect
            twist_angle_rad,  # TwistAngle (radians)
            True,  # BMergeSmoothFaces
            False,  # CircularProfile
            0.0,  # CircularProfileDiameter
            0,  # Direction
        )

        if not feature:
            raise Exception("Failed to create sweep feature")

        return SolidWorksFeature(
            name=feature.Name,
            type="Sweep",
            id=adapter._get_feature_id(feature),
            parameters={
                "profile": profile_name,
                "path": path_name,
                "twist_along_path": twist,
                "twist_angle": twist_angle_deg,
                "merge_result": bool(getattr(params, "merge_result", True)),
            },
            properties={"created": datetime.now().isoformat()},
        )

    return cast(
        AdapterResult[SolidWorksFeature],
        adapter._handle_com_operation("create_sweep", _sweep_operation),
    )


def _create_loft_impl(
    adapter: Any, params: LoftParameters
) -> AdapterResult[SolidWorksFeature]:
    """Create a lofted boss via ``IFeatureManager::InsertProtrusionBlend2``.

    Selects ``params.profiles`` (>= 2 closed sketches, in loft order) under
    mark 1 and optional ``guide_curves`` under mark 2. ``start_tangent`` /
    ``end_tangent`` accept ``"normal"`` (anything else means no tangency).
    Returns ``SolidWorksFeature`` with ``type == "Loft"``.
    """
    if not adapter.currentModel:
        return AdapterResult(status=AdapterResultStatus.ERROR, error="No active model")

    profiles = list(getattr(params, "profiles", None) or [])
    if len(profiles) < 2:
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="Loft requires at least 2 profile sketches",
        )

    def _loft_operation() -> SolidWorksFeature:
        """Inner COM closure that selects profiles/guides and runs the loft.

        Returns:
            SolidWorksFeature: Populated feature descriptor on success.

        Raises:
            Exception: When a profile selection fails or
                ``InsertProtrusionBlend2`` returns ``None``.
        """
        guide_curves = list(getattr(params, "guide_curves", None) or [])

        adapter._attempt(
            lambda: adapter.currentModel.ClearSelection2(True), default=None
        )

        # Profiles under mark 1, in order. First replaces the selection set,
        # the rest append so SW sees them as an ordered profile group.
        for index, profile in enumerate(profiles):
            if not _select_named_feature(adapter, profile, 1, append=index > 0):
                raise Exception(f"Failed to select loft profile sketch: {profile}")

        # Optional guide curves under mark 2 (a sketch or a reference curve).
        for guide in guide_curves:
            if not _select_named_feature(adapter, guide, 2, append=True):
                raise Exception(f"Failed to select loft guide curve: {guide}")

        # swTangencyType_e: 0 = none, 1 = tangent to profile normal.
        def _tangency(value: str | None) -> int:
            return 1 if str(value or "").strip().lower() == "normal" else 0

        start_match = _tangency(getattr(params, "start_tangent", None))
        end_match = _tangency(getattr(params, "end_tangent", None))

        feature_manager = adapter.currentModel.FeatureManager
        feature = feature_manager.InsertProtrusionBlend2(
            False,  # Closed loft
            True,  # KeepTangency
            False,  # ForceNonRational
            1.0,  # TessToleranceFactor
            start_match,  # StartMatchingType (swTangencyType_e)
            end_match,  # EndMatchingType
            1.0,  # StartTangentLength
            1.0,  # EndTangentLength
            True,  # StartTangentDir
            True,  # EndTangentDir
            False,  # IsThinBody
            0.0,  # Thickness1
            0.0,  # Thickness2
            0,  # ThinType
            bool(getattr(params, "merge_result", True)),  # Merge
            True,  # UseFeatScope
            True,  # UseAutoSelect
            2,  # GuideCurveInfluence (swGuideCurveInfluenceNextEdge)
        )

        if not feature:
            raise Exception("Failed to create loft feature")

        return SolidWorksFeature(
            name=feature.Name,
            type="Loft",
            id=adapter._get_feature_id(feature),
            parameters={
                "profiles": profiles,
                "guide_curves": guide_curves or None,
                "start_tangent": getattr(params, "start_tangent", None),
                "end_tangent": getattr(params, "end_tangent", None),
                "merge_result": bool(getattr(params, "merge_result", True)),
            },
            properties={"created": datetime.now().isoformat()},
        )

    return cast(
        AdapterResult[SolidWorksFeature],
        adapter._handle_com_operation("create_loft", _loft_operation),
    )


def _create_cut_extrude_impl(
    adapter: Any, params: ExtrusionParameters
) -> AdapterResult[SolidWorksFeature]:
    """Create a cut-extrude feature from the active or latest sketch profile.

    Selects the newest ``ProfileFeature`` (falling back to ``_last_sketch_name``
    and ``Sketch<N>``), then tries ``FeatureCut4`` (SW 2015+), ``FeatureCut3``
    modern (SW 2010-2014), and ``FeatureCut3`` legacy in order. ``depth`` is in
    mm (converted to m); ``draft_angle`` in degrees; ``end_condition`` is
    ``"Blind"`` or ``"ThroughAll"`` / ``"through_all"``. Returns
    ``SolidWorksFeature`` with ``type == "Cut-Extrude"``.
    """
    if not adapter.currentModel:
        return AdapterResult(status=AdapterResultStatus.ERROR, error="No active model")

    def _cut_operation() -> SolidWorksFeature:
        """Inner COM closure that locates the active sketch and performs the cut.

        Normalises ``params``, resolves the end-condition constant, selects the
        sketch profile, then cascades through three ``FeatureCut`` overloads.

        Returns:
            SolidWorksFeature: Populated feature descriptor on success.

        Raises:
            Exception: When all COM cut variants return ``None``.
        """
        normalized = SimpleNamespace(
            depth=float(getattr(params, "depth", 0.0)),
            draft_angle=float(getattr(params, "draft_angle", 0.0)),
            reverse_direction=bool(getattr(params, "reverse_direction", False)),
            end_condition=str(getattr(params, "end_condition", "Blind")),
            feature_scope=bool(getattr(params, "feature_scope", False)),
            auto_select=bool(getattr(params, "auto_select", True)),
            both_directions=bool(getattr(params, "both_directions", False)),
            start_offset=float(getattr(params, "start_offset", 0.0)),
            flip_start_offset=bool(getattr(params, "flip_start_offset", False)),
        )
        feature_manager = adapter.currentModel.FeatureManager

        end_condition = (normalized.end_condition or "Blind").strip().lower()
        depth_m = normalized.depth / 1000.0
        # T1 carries the end condition. ThroughAll wins over both_directions
        # (combined as ThroughAllBoth where the install defines it); a blind
        # cut with both_directions becomes mid-plane, where depth stays the
        # TOTAL depth (SolidWorks splits it across both sides).
        if end_condition in {"throughall", "through all", "through_all"}:
            t1 = adapter.constants["swEndCondThroughAll"]
            if normalized.both_directions:
                t1 = adapter.constants.get("swEndCondThroughAllBoth", t1)
        elif normalized.both_directions:
            t1 = adapter.constants["swEndCondMidPlane"]
        else:
            t1 = adapter.constants["swEndCondBlind"]

        if normalized.start_offset:
            t0 = adapter.constants.get("swStartOffset", 3)
            start_offset_m = normalized.start_offset / 1000.0
        else:
            t0 = adapter.constants.get("swStartSketchPlane", 0)
            start_offset_m = 0.0
        flip_start = normalized.flip_start_offset
        adapter._attempt(
            lambda: adapter.currentModel.ClearSelection2(True), default=None
        )
        sketch_selected = False

        # Select the profile to cut: the newest unconsumed top-level
        # ``ProfileFeature`` by its live name (:func:`_last_profile_feature_name`),
        # so renamed sketches still resolve (``_last_sketch_name`` goes stale).
        target = _last_profile_feature_name(adapter)
        if target is not None:
            sketch_selected = bool(
                adapter._attempt(
                    lambda t=target: adapter.currentModel.Extension.SelectByID2(
                        t, "SKETCH", 0.0, 0.0, 0.0, False, 0, null_callout(), 0
                    ),
                    default=False,
                )
            )
            if sketch_selected:
                adapter._last_sketch_name = target

        if not sketch_selected:
            for candidate in (
                [adapter._last_sketch_name] if adapter._last_sketch_name else []
            ) + [f"Sketch{n}" for n in range(adapter._sketch_count, 0, -1)]:
                sel_result = adapter._attempt(
                    lambda c=candidate: adapter.currentModel.Extension.SelectByID2(
                        c, "SKETCH", 0.0, 0.0, 0.0, False, 0, null_callout(), 0
                    ),
                    default=False,
                )
                sketch_selected = bool(sel_result)
                if sketch_selected:
                    adapter._last_sketch_name = candidate
                    break

        feature = None
        fallback_errors: list[str] = []
        is_through = end_condition in {"throughall", "through all", "through_all"}

        # Detect SW major version for FeatureCut4 parameter count
        # SW 2025 (major=33) verified with 27 params; other versions use 28.
        sw_major = 0
        if getattr(adapter, "swApp", None):
            rev = adapter._attempt(
                lambda: adapter._get_attr_or_call(adapter.swApp, "RevisionNumber"),
                default="0",
            )
            try:
                sw_major = int(str(rev).split(".")[0])
            except (ValueError, IndexError):
                sw_major = 0

        # 1. FeatureCut4 (SW 2015+)
        # Note: SW 2025 (major=33) verified with 27 params by VBA macro.
        # Other versions use 28 params (original code).
        if sw_major == 33:
            feature, cut4_error = adapter._attempt_with_error(
                lambda: feature_manager.FeatureCut4(
                    is_through,  # Sd
                    False,  # Flip
                    normalized.reverse_direction,  # Dir
                    t1,  # T1
                    adapter.constants["swEndCondBlind"],  # T2
                    depth_m,  # D1
                    0.0,  # D2
                    False,
                    False,
                    False,
                    False,  # Dchk1/2, Ddir1/2
                    normalized.draft_angle * 3.14159 / 180.0,  # Dang1
                    0.0,  # Dang2
                    False,
                    False,
                    False,
                    False,  # OffsetRev1/2, TranslateSurf1/2
                    False,  # NormalCut
                    normalized.feature_scope,  # UseFeatScope
                    normalized.auto_select,  # UseAutoSelect
                    False,  # AssemblyFeatureScope
                    False,  # AutoSelectComponents
                    False,  # PropagateFeatureToParts
                    t0,  # T0
                    start_offset_m,  # StartOffset
                    flip_start,  # FlipStartOffset
                )
            )
        else:
            feature, cut4_error = adapter._attempt_with_error(
                lambda: feature_manager.FeatureCut4(
                    True,
                    False,
                    normalized.reverse_direction,
                    t1,
                    adapter.constants["swEndCondBlind"],
                    depth_m,
                    0.0,
                    False,
                    False,
                    False,
                    False,
                    normalized.draft_angle * 3.14159 / 180.0,
                    0.0,
                    False,
                    False,
                    False,
                    False,
                    False,
                    normalized.feature_scope,
                    normalized.auto_select,
                    False,
                    False,
                    False,
                    t0,
                    start_offset_m,
                    flip_start,
                    False,
                )
            )
        if cut4_error is not None:
            fallback_errors.append(f"FeatureCut4: {cut4_error}")

        if not feature:
            # 2. FeatureCut3 modern (SW 2010+, 26 params, corrected for SW 2022)
            # Signature: Sd, Flip, Dir, T1, T2, D1, D2, Dchk1, Dchk2, Ddir1, Ddir2,
            #   Dang1, Dang2, OffsetReverse1, OffsetReverse2, TranslateSurface1,
            #   TranslateSurface2, NormalCut, UseFeatScope, UseAutoSelect,
            #   AssemblyFeatureScope, AutoSelectComponents, PropagateFeatureToParts,
            #   T0, StartOffset, FlipStartOffset
            feature, cut3_modern_error = adapter._attempt_with_error(
                lambda: feature_manager.FeatureCut3(
                    is_through,
                    normalized.reverse_direction,
                    False,
                    t1,
                    0,
                    normalized.depth / 1000.0,
                    normalized.depth / 1000.0,
                    False,
                    False,
                    False,
                    False,
                    normalized.draft_angle * 3.14159 / 180.0,
                    0.0,
                    False,
                    False,
                    False,
                    False,
                    False,
                    normalized.feature_scope,
                    normalized.auto_select,
                    False,
                    False,
                    False,
                    t0,
                    0.0,
                    False,
                )
            )
            if cut3_modern_error is not None:
                fallback_errors.append(f"FeatureCut3 modern: {cut3_modern_error}")

        if not feature:
            # 3. FeatureCut3 legacy (older installs, alternate arg order)
            feature, cut3_legacy_error = adapter._attempt_with_error(
                lambda: feature_manager.FeatureCut3(
                    True,
                    False,
                    normalized.reverse_direction,
                    t1,
                    adapter.constants["swEndCondBlind"],
                    False,
                    False,
                    False,
                    False,
                    normalized.draft_angle * 3.14159 / 180.0,
                    0.0,
                    False,
                    False,
                    False,
                    False,
                    False,
                    normalized.feature_scope,
                    normalized.auto_select,
                    normalized.depth / 1000.0,
                    0.0,
                )
            )
            if cut3_legacy_error is not None:
                fallback_errors.append(f"FeatureCut3 legacy: {cut3_legacy_error}")

        if not feature:
            if fallback_errors:
                raise Exception(
                    "Failed to create cut extrude feature. "
                    + " | ".join(fallback_errors)
                )
            raise Exception("Failed to create cut extrude feature")

        return SolidWorksFeature(
            name=feature.Name,
            type="Cut-Extrude",
            id=adapter._get_feature_id(feature),
            parameters={
                "depth": normalized.depth,
                "draft_angle": normalized.draft_angle,
                "reverse_direction": normalized.reverse_direction,
            },
            properties={"created": datetime.now().isoformat()},
        )

    return cast(
        AdapterResult[SolidWorksFeature],
        adapter._handle_com_operation("create_cut_extrude", _cut_operation),
    )


# ``IFeature.GetTypeName2`` of the feature each creation call makes: when the
# call does not return the feature, :func:`_resolve_feature` takes the one added
# feature of this type, never an auxiliary feature added alongside it.
_FILLET_TYPES = frozenset({"Fillet"})
_CHAMFER_TYPES = frozenset({"Chamfer"})
_MIRROR_TYPES = frozenset({"MirrorPattern"})
_CIRCULAR_PATTERN_TYPES = frozenset({"CirPattern"})
_LINEAR_PATTERN_TYPES = frozenset({"LPattern"})
_SHELL_TYPES = frozenset({"Shell"})
_DRAFT_TYPES = frozenset({"Draft"})


class _TreeSnapshot(NamedTuple):
    """The top-level feature tree as it stood before a creation call.

    Attributes:
        names: Every feature's ``Name``.
        count: How many top-level features the walk visited.
        positional: ``FeatureByPositionReverse`` enumerates exactly ``count``
            features too, so the features a creation adds can be counted and
            found from the end of the tree (:func:`_added_features`).
        error: Why the walk is incomplete, or ``None``. An incomplete snapshot
            can never stand in as the before-set: :func:`_resolve_feature`
            refuses it instead of diffing against it.
    """

    names: frozenset[str]
    count: int
    positional: bool
    error: str | None


def _feature_at_reverse(adapter: Any, position: int) -> Any:
    """Return ``FeatureByPositionReverse(position)`` as an unwrapped dispatch (``None`` past start)."""
    return _com._com_invoke(adapter.currentModel, "IModelDoc2", "FeatureByPositionReverse", position)


def _tree_snapshot(adapter: Any) -> _TreeSnapshot:
    """Snapshot top-level feature names before a creation call for :func:`_resolve_feature`.

    Marks ``error`` if the walk fails or a name is unreadable so callers never
    diff against a truncated snapshot. Probes ``FeatureByPositionReverse`` at
    ``count - 1`` and ``count`` to verify reverse indexing matches the tree.
    """
    names: set[str] = set()
    count = 0
    try:
        for feat in _iter_features(adapter):
            count += 1
            name = _com._com_invoke(feat, "IFeature", "Name")
            if not name:
                raise RuntimeError(f"feature {count} has no readable Name")
            names.add(str(name))
    except Exception as exc:
        return _TreeSnapshot(
            frozenset(names), count, False, f"{type(exc).__name__}: {exc}"
        )
    try:
        positional = (count == 0 or bool(_feature_at_reverse(adapter, count - 1))) and (
            not _feature_at_reverse(adapter, count)
        )
    except Exception:
        positional = False
    return _TreeSnapshot(frozenset(names), count, positional, None)


def _added_features(adapter: Any, before: _TreeSnapshot) -> list[tuple[str, Any]]:
    """Return ``(name, bare_feature)`` for top-level features added since ``before`` (newest last).

    When ``before`` has positional indexing, probes ``FeatureByPositionReverse``
    from ``before.count`` to count added features and collects them newest first
    instead of walking the whole tree; falls back to a full forward walk if
    inconsistent, raising on incomplete walks.
    """
    if before.positional:
        try:
            if before.count and not _feature_at_reverse(adapter, before.count - 1):
                raise RuntimeError("the feature tree shrank")
            total = before.count
            while _feature_at_reverse(adapter, total):
                total += 1
                if total - before.count > _TREE_WALK_LIMIT:
                    raise RuntimeError("feature count probe did not terminate")
            added: list[tuple[str, Any]] = []
            position = 0
            while len(added) < total - before.count:
                feat = _feature_at_reverse(adapter, position)
                if not feat:
                    raise RuntimeError("tree ended before every added feature")
                name = _com._com_invoke(feat, "IFeature", "Name")
                name = str(name) if name else ""
                if name not in before.names:
                    added.append((name, feat))
                position += 1
            added.reverse()
            _report_tree_path("diff", "positional")
            return added
        except Exception:
            pass
    added = []
    for feat in _iter_features(adapter):
        name = _com._com_invoke(feat, "IFeature", "Name")
        name = str(name) if name else ""
        if name not in before.names:
            added.append((name, feat))
    _report_tree_path("diff", "walk")
    return added


def _resolve_feature(
    adapter: Any,
    returned: Any,
    before: _TreeSnapshot,
    feature_types: frozenset[str],
    *,
    expect_many: bool = False,
) -> Any:
    """Return a usable ``IFeature`` for a newly created feature, or ``None`` if none added.

    Prefers ``returned`` when it exposes a readable ``Name``. When a COM call
    returns a non-feature (``FeatureFillet3`` returns an ``int``,
    ``InsertRefPlane`` an ``IRefPlane``) or ``None`` (``InsertFeatureShell``),
    diffs against ``before`` and matches ``GetTypeName2`` against
    ``feature_types``. Raises ``RuntimeError`` on an incomplete snapshot, no
    matching type, or multiple matches unless ``expect_many`` is true (newest
    returned).
    """
    if returned and _read_member(returned, "Name") is not None:
        return returned
    if before.error is not None:
        raise RuntimeError(
            "cannot identify the created feature: the feature tree read before "
            f"creating it is incomplete ({before.error})"
        )
    added = _added_features(adapter, before)
    if not added:
        return None
    typed = [
        (name, str(_com._com_invoke(feat, "IFeature", "GetTypeName2")), feat)
        for name, feat in added
        if name
    ]
    matches = [feat for _, type_name, feat in typed if type_name in feature_types]
    if len(matches) == 1 or (expect_many and matches):
        return _com._bind(matches[-1], "IFeature")
    wanted = "/".join(sorted(feature_types))
    found = ", ".join(f"{name} ({type_name})" for name, type_name, _ in typed)
    found = found or "unnamed features only"
    if not matches:
        raise RuntimeError(
            f"no {wanted} feature among the {len(added)} added features: {found}"
        )
    raise RuntimeError(f"ambiguous: {len(matches)} added {wanted} features: {found}")


def _body_entities(adapter: Any, member: str) -> list[Any]:
    """Return all ``IBody2.<member>`` entities (``GetEdges``/``GetFaces``) as unwrapped dispatches.

    Fetched via :func:`_com._com_invoke` to avoid per-element ``GetTypeInfo``
    and ``QueryInterface`` round trips; only the winning entity is bound to
    ``IEntity`` for ``Select2``.
    """
    model = _sw_type_info.early_bound(adapter.currentModel, "IPartDoc")  # GetBodies2
    bodies = adapter._attempt(lambda: model.GetBodies2(0, True), default=None) or []
    entities: list[Any] = []
    for body in bodies:
        entities.extend(
            adapter._attempt(
                lambda b=body: _com._com_invoke(b, "IBody2", member), default=None
            )
            or []
        )
    return entities


def _all_body_edges(adapter: Any) -> list[Any]:
    """Return all solid-body edges in the active model as unwrapped dispatches."""
    return _body_entities(adapter, "GetEdges")


def _all_body_faces(adapter: Any) -> list[Any]:
    """Return all solid-body faces in the active model as unwrapped dispatches."""
    return _body_entities(adapter, "GetFaces")


# ``SelectByID2`` entity type -> (``IBody2`` member listing it, its interface,
# its ``swSelectType_e`` code as the selection manager reports it).
_BODY_ENTITY_KINDS = {
    "EDGE": ("GetEdges", "IEdge", 1),
    "FACE": ("GetFaces", "IFace2", 2),
    "VERTEX": ("GetVertices", "IVertex", 3),
}
_SW_DOC_PART = 1  # swDocumentTypes_e
# Two candidates whose distances from a pick point differ by less than this are
# equally near: the point names neither of them.
_PICK_TIE_M = 1e-6


def _entity_distance(
    adapter: Any, entity: Any, interface: str, point_m: tuple[float, float, float]
) -> float | None:
    """Distance (m) from ``point_m`` to a raw body entity, or ``None`` when unreadable.

    Edges and faces answer ``GetClosestPointOn``; a vertex is its ``GetPoint``.
    """
    px, py, pz = point_m
    if interface == "IVertex":
        args: tuple[Any, ...] = ("GetPoint",)
    else:
        args = ("GetClosestPointOn", px, py, pz)
    cp = adapter._attempt(
        lambda: list(_com._com_invoke(entity, interface, *args) or ()), default=None
    )
    if not cp or len(cp) < 3:
        return None
    return ((cp[0] - px) ** 2 + (cp[1] - py) ** 2 + (cp[2] - pz) ** 2) ** 0.5


def _nearest_entity(
    adapter: Any,
    entities: list[Any],
    interface: str,
    point_m: tuple[float, float, float],
    tol_m: float,
) -> tuple[int, float, float | None] | None:
    """Rank ``entities`` by distance from ``point_m`` and name the nearest.

    Returns ``(index, distance_m, runner_up_m)`` for the nearest entity closer
    than ``tol_m`` (``runner_up_m`` is the next entity's distance, ``None`` when
    there is none), or ``None`` when no entity is that close. Raises
    ``RuntimeError`` when the runner-up is as near as the nearest (within
    :data:`_PICK_TIE_M`): the point lies on both, so it names neither.
    """
    ranked = sorted(
        (distance, index)
        for index, entity in enumerate(entities)
        if (distance := _entity_distance(adapter, entity, interface, point_m)) is not None
    )
    if not ranked or ranked[0][0] >= tol_m:
        return None
    distance, index = ranked[0]
    runner_up = ranked[1][0] if len(ranked) > 1 else None
    if runner_up is not None and runner_up - distance < _PICK_TIE_M:
        ties = sum(1 for d, _ in ranked if d - distance < _PICK_TIE_M)
        point_mm = [round(c * 1000.0, 4) for c in point_m]
        raise RuntimeError(
            f"ambiguous pick at {point_mm} mm: {ties} {interface} entities lie "
            f"{distance * 1000.0:.4f} mm from it; move the point onto one of them"
        )
    return index, distance, runner_up


def _confirm_selected(
    adapter: Any,
    manager: Any,
    entity: Any,
    type_code: int,
    mark: int,
    expected_count: int,
    what: str,
) -> None:
    """Read the newest selection back and raise unless it is ``entity`` under ``mark``.

    ``IEntity.Select2`` returning ``True`` does not say WHAT got selected; the
    selection manager (``manager``, an ``ISelectionMgr``) does: its last object
    must be ``entity`` (``ISldWorks.IsSame``), of ``swSelectType_e``
    ``type_code``, under ``mark``, and the list must hold ``expected_count``
    objects.
    """
    count = int(manager.GetSelectedObjectCount2(-1))
    if count != expected_count:
        raise RuntimeError(
            f"{what}: the selection holds {count} objects after the pick, "
            f"expected {expected_count}"
        )
    kind = int(manager.GetSelectedObjectType3(count, -1))
    marked = int(manager.GetSelectedObjectMark(count))
    same = int(adapter.swApp.IsSame(manager.GetSelectedObject6(count, -1), entity))
    if (kind, marked, same) != (type_code, mark, 1):
        raise RuntimeError(
            f"{what}: the selection read back as swSelectType_e {kind} under mark "
            f"{marked} (IsSame {same}), not the picked entity "
            f"(type {type_code}, mark {mark})"
        )


def _select_points_geometric(
    adapter: Any,
    entity_type: str,
    points_mm: list[list[float]],
    mark: int,
    append: bool,
    tol_mm: float = 0.5,
) -> list[float] | None:
    """Select the part's body entity at each of ``points_mm`` (mm), by geometry.

    Each point selects the ``"EDGE"``/``"FACE"``/``"VERTEX"`` nearest it within
    ``tol_mm`` (``GetClosestPointOn``; a vertex's ``GetPoint``) through
    ``IEntity.Select2`` under ``mark``: the first with ``append``, the rest
    appended, a repeat of an entity already picked here selected once. Every
    selection is read back (:func:`_confirm_selected`), and a point that lies
    as near two entities raises (:func:`_nearest_entity`). Each pick records
    its distance and the next entity's on a ``select.geometric`` debug log.

    Parts only (``IPartDoc.GetBodies2``): another document type logs a warning
    and returns its first point. Returns the first point no entity lies within
    ``tol_mm`` of (selection may then hold the earlier points' entities), or
    ``None`` when every point selected.
    """
    kind = _BODY_ENTITY_KINDS.get(entity_type.upper())
    if kind is None:
        raise ValueError(f"no geometric selection for entity type {entity_type!r}")
    member, interface, type_code = kind
    doc_type = adapter._attempt(lambda: adapter.currentModel.GetType(), default=None)
    if doc_type != _SW_DOC_PART:
        logger.warning(
            "no geometric %s selection at %s mm: the active document "
            "(swDocumentTypes_e %r) is not a part, and only a part's bodies "
            "are enumerated",
            entity_type,
            points_mm[0] if points_mm else points_mm,
            doc_type,
        )
        return points_mm[0] if points_mm else []
    entities = adapter._attempt(lambda: _body_entities(adapter, member), default=None) or []
    manager = _sw_type_info.early_bound(adapter.currentModel.SelectionManager, "ISelectionMgr")
    count = int(manager.GetSelectedObjectCount2(-1)) if append else 0
    telemetry = _load_telemetry()
    picked: set[int] = set()
    for point in points_mm:
        if len(point) != 3:
            raise ValueError(f"{entity_type} pick point {point!r} is not [x, y, z] mm")
        point_m = (float(point[0]) / 1000.0, float(point[1]) / 1000.0, float(point[2]) / 1000.0)
        nearest = _nearest_entity(adapter, entities, interface, point_m, tol_mm / 1000.0)
        if nearest is None:
            return point
        index, distance, runner_up = nearest
        if telemetry is not None:
            next_mm = "none" if runner_up is None else f"{runner_up * 1000.0:.4f} mm"
            telemetry.debug(
                f"select.geometric {entity_type} at {point} mm: nearest "
                f"{distance * 1000.0:.4f} mm, next {next_mm}",
                entity_type=entity_type,
                point_mm=str(point),
                distance_mm=distance * 1000.0,
                runner_up_mm=-1.0 if runner_up is None else runner_up * 1000.0,
            )
        if index in picked:
            continue
        entity = _com._bind(entities[index], "IEntity")
        keep = append or bool(picked)
        if not adapter._attempt(lambda e=entity, k=keep: e.Select2(k, mark), default=False):
            raise RuntimeError(f"IEntity.Select2 refused the {entity_type} at {point} mm")
        picked.add(index)
        count = count + 1 if keep else 1
        _confirm_selected(
            adapter, manager, entity, type_code, mark, count,
            f"{entity_type} pick at {point} mm",
        )
    return None


def _select_direction_edge(
    adapter: Any, point_mm: list[float], direction_vector: list[float], mark: int
) -> bool:
    """Select a straight body edge parallel to ``direction_vector`` nearest ``point_mm`` (mm).

    View-independent direction pick for linear patterns (avoids ``SelectByID2``
    screen-projection misses). Queries unwrapped edges from
    :func:`_all_body_edges` via :func:`_com._com_invoke` (``ICurve.IsLine``,
    ``GetClosestPointOn``, ``GetCurveParams2``) and binds only the winner to
    ``IEntity`` for ``Select2(mark)``.

    Returns ``FlipDir1`` (``True`` if the edge's start->end sense opposes
    ``direction_vector``). Raises if inputs are invalid or no matching edge
    selects.
    """
    if len(point_mm) != 3 or len(direction_vector) != 3:
        raise Exception(
            f"direction_point {point_mm} and direction_vector {direction_vector} "
            "must both be [x, y, z]"
        )
    norm = sum(float(c) ** 2 for c in direction_vector) ** 0.5
    if norm == 0.0:
        raise Exception("direction_vector must be non-zero")
    unit = [float(c) / norm for c in direction_vector]
    px, py, pz = (float(c) / 1000.0 for c in point_mm)

    def _distance(a: list[float], b: list[float]) -> float:
        return sum((a[i] - b[i]) ** 2 for i in range(3)) ** 0.5

    best: tuple[float, Any, bool] | None = None
    for edge in _all_body_edges(adapter):
        # GetCurveParams2 requires GetCurve first (SolidWorks keeps no curve).
        curve = adapter._attempt(
            lambda e=edge: _com._com_invoke(e, "IEdge", "GetCurve"), default=None
        )
        if curve is None or not adapter._attempt(
            lambda c=curve: bool(_com._com_invoke(c, "ICurve", "IsLine")), default=False
        ):
            continue  # only a straight edge defines a linear direction
        params = adapter._attempt(
            lambda e=edge: list(_com._com_invoke(e, "IEdge", "GetCurveParams2") or ()),
            default=[],
        )
        if len(params) < 6:
            continue
        start = [float(c) for c in params[0:3]]
        end = [float(c) for c in params[3:6]]
        chord = [end[i] - start[i] for i in range(3)]
        length = _distance(start, end)
        if length < 1e-9:
            continue  # closed curve (circle): no direction
        along = sum(chord[i] * unit[i] for i in range(3)) / length
        if abs(along) < 1.0 - 1e-6:
            continue  # chord not parallel to the requested direction (~0.08 deg)
        cp = adapter._attempt(
            lambda e=edge: list(
                _com._com_invoke(e, "IEdge", "GetClosestPointOn", px, py, pz)
            ),
            default=None,
        )
        if not cp or len(cp) < 3:
            continue
        gap = _distance([float(c) for c in cp[:3]], [px, py, pz])
        if best is None or gap < best[0]:
            best = (gap, edge, along < 0.0)
    if best is None:
        raise Exception(
            f"No straight body edge runs along direction_vector {direction_vector}"
        )
    picked = _com._bind(best[1], "IEntity")
    if not adapter._attempt(lambda: picked.Select2(True, mark), default=False):
        raise Exception(
            f"Failed to select the direction edge nearest {point_mm} (mm) along "
            f"{direction_vector}"
        )
    return best[2]


def _select_edge_points(adapter: Any, edge_points: list[list[float]]) -> None:
    """Clear the selection and select the body edge at each of ``edge_points`` (mm).

    By geometry (:func:`_select_points_geometric`, 0.5 mm reach, mark 0).
    Raises naming the first point no edge lies on.
    """
    adapter._attempt(lambda: adapter.currentModel.ClearSelection2(True), default=None)
    missed = _select_points_geometric(adapter, "EDGE", edge_points, 0, True)
    if missed is not None:
        raise Exception(f"Failed to select edge at point {missed} (mm): no body edge within 0.5 mm")


def _select_faces_geometric(
    adapter: Any, face_points: list[list[float]], append: bool, tol_mm: float = 5.0
) -> bool:
    """Select the body face nearest each of ``face_points`` (mm) within ``tol_mm``, mark 0.

    By geometry (:func:`_select_points_geometric`); ``append=True`` stacks onto
    prior selections. Selecting a face for chamfer/fillet breaks all edges of
    that face. Returns ``True`` only if every point selects.
    """
    return _select_points_geometric(adapter, "FACE", face_points, 0, append, tol_mm) is None


def _add_fillet_impl(
    adapter: Any,
    radius: float,
    edge_points: list[list[float]],
    propagate: bool = True,
) -> AdapterResult[SolidWorksFeature]:
    """Create a constant-radius fillet via ``FeatureFillet3`` on edges at ``edge_points`` (mm).

    ``radius`` is in mm (converted to m). Set ``propagate=False`` and list all
    edges explicitly on closed tangent-continuous loops (e.g. rounded-triangle
    rims): tangent propagation fails and returns null on SW 2026 (verified on
    McMaster 91247A720 logo-ring rims). Returns ``type == "Fillet"``.
    """
    if not adapter.currentModel:
        return AdapterResult(status=AdapterResultStatus.ERROR, error="No active model")
    if not edge_points:
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="Fillet requires at least one edge point",
        )

    def _fillet_operation() -> SolidWorksFeature:
        before = _tree_snapshot(adapter)
        _select_edge_points(adapter, edge_points)

        # IModelDoc2.FeatureFillet3 constant-radius form (9 args), verified on
        # SW 2025 and 2026.  NRadii=0 applies R1 (metres) to every selected
        # edge.  (The old IFeatureManager 16-arg branch had the wrong arity and
        # the old SelectByID2-by-name path could never select an edge live.)
        feature = adapter.currentModel.FeatureFillet3(
            radius / 1000.0,  # R1 (metres)
            propagate,  # Propagate to tangent faces (False for closed tangent loops)
            0,  # Ftyp (0 = constant-size round)
            False,  # VarRadTyp
            0,  # OverflowType (default)
            0,  # NRadii
            empty_double_array(),  # Radii (empty array; unused when NRadii == 0)
            False,  # UseHelpPoint
            False,  # UseTangentHoldLine
        )
        feature = _resolve_feature(adapter, feature, before, _FILLET_TYPES)
        if not feature:
            raise Exception("Failed to create fillet")

        return SolidWorksFeature(
            name=str(_read_member(feature, "Name")),
            type="Fillet",
            id=adapter._get_feature_id(feature),
            parameters={
                "radius": radius,
                "edge_points": edge_points,
                "propagate": propagate,
            },
            properties={"created": datetime.now().isoformat()},
        )

    return cast(
        AdapterResult[SolidWorksFeature],
        adapter._handle_com_operation("add_fillet", _fillet_operation),
    )


def _add_chamfer_impl(
    adapter: Any,
    distance: float,
    edge_points: list[list[float]],
    face_points: list[list[float]] | None = None,
    tangent_propagation: bool = False,
) -> AdapterResult[SolidWorksFeature]:
    """Create a 45° equal-leg chamfer via ``InsertFeatureChamfer``.

    ``distance`` (leg length) and ``edge_points`` / ``face_points`` are in mm.
    Faces selected via :func:`_select_faces_geometric` chamfer all of their
    edges; ``tangent_propagation`` sets ``swFeatureChamferTangentPropagation``
    (0x4) (3-arg ``FeatureChamfer`` lacks face and propagation support).
    Returns ``SolidWorksFeature`` with ``type == "Chamfer"``.
    """
    import math

    if not adapter.currentModel:
        return AdapterResult(status=AdapterResultStatus.ERROR, error="No active model")
    if not edge_points and not face_points:
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="Chamfer requires at least one edge or face point",
        )

    def _chamfer_operation() -> SolidWorksFeature:
        before = _tree_snapshot(adapter)
        if edge_points:
            _select_edge_points(adapter, edge_points)
        else:
            adapter._attempt(
                lambda: adapter.currentModel.ClearSelection2(True), default=None
            )
        if face_points and not _select_faces_geometric(
            adapter, face_points, append=bool(edge_points)
        ):
            raise Exception(f"Failed to select chamfer faces {face_points} (mm)")

        # IFeatureManager.InsertFeatureChamfer: Options bitmask (0x4 = tangent
        # propagation), ChamferType 1 = swChamferAngleDistance, then Width
        # (metres) + Angle (radians); 45° => equal legs == Width. Remaining
        # distance args are unused for the angle-distance type.
        options = 0x4 if tangent_propagation else 0
        feature = adapter.currentModel.FeatureManager.InsertFeatureChamfer(
            options,
            1,  # swChamferAngleDistance
            distance / 1000.0,  # Width (metres)
            math.radians(45.0),  # Angle (radians)
            0.0,  # OtherDist (equal-distance only)
            0.0,
            0.0,
            0.0,  # Vertex distances (vertex chamfer only)
        )
        feature = _resolve_feature(adapter, feature, before, _CHAMFER_TYPES)
        if not feature:
            raise Exception("Failed to create chamfer")

        return SolidWorksFeature(
            name=str(_read_member(feature, "Name")),
            type="Chamfer",
            id=adapter._get_feature_id(feature),
            parameters={
                "distance": distance,
                "edge_points": edge_points,
                "face_points": face_points or [],
                "tangent_propagation": tangent_propagation,
            },
            properties={"created": datetime.now().isoformat()},
        )

    return cast(
        AdapterResult[SolidWorksFeature],
        adapter._handle_com_operation("add_chamfer", _chamfer_operation),
    )


def _select_reference_point(adapter: Any, point_mm: list[float], mark: int) -> str | None:
    """Select a part's axis reference at ``point_mm`` (mm) under ``mark``, by geometry.

    The body edge the point lies on (within 1 µm: a linear edge along the axis,
    or a circular edge about it), else the face nearest it within 0.5 mm (a
    cylindrical face about the axis), so an edge merely near a face point never
    preempts the face. Returns the selected entity type, or ``None`` when
    neither lies there. A reference-axis feature has a name: select it by name
    instead.
    """
    if _select_points_geometric(adapter, "EDGE", [point_mm], mark, True, 0.001) is None:
        return "EDGE"
    if _select_by_point(adapter, "FACE", point_mm, mark, True):
        return "FACE"
    return None


def _selected_direction(adapter: Any, mark: int) -> str:
    """Describe the entity actually selected under ``mark``, read back.

    Names what a pattern direction resolved to, so a pattern whose instances
    all missed says which entity it marched along.

    Returns:
        str: ``EDGE (x,y,z)->(x,y,z) mm`` in parameter order, ``FACE normal
        (x,y,z)``, the bare selection type, or ``unread`` when the selection
        manager cannot be read.
    """
    manager = adapter._attempt(
        lambda: _flag_feature_methods(
            adapter.currentModel.SelectionManager,
            "ISelectionMgr",
            "GetSelectedObjectType3",
            "GetSelectedObject6",
        ),
        default=None,
    )
    kind = adapter._attempt(lambda: int(manager.GetSelectedObjectType3(1, mark)), default=None)
    picked = adapter._attempt(lambda: manager.GetSelectedObject6(1, mark), default=None)
    if kind is None or picked is None:
        return "unread"

    def _fmt(values: Any, scale: float) -> str:
        return "(" + ",".join(f"{float(v) * scale:.3f}" for v in values) + ")"

    if kind == 1:  # swSelEDGES
        edge = _flag_feature_methods(picked, "IEdge", "GetCurve", "GetCurveParams2")
        # GetCurveParams2 requires GetCurve first (SolidWorks keeps no curve).
        adapter._attempt(lambda: edge.GetCurve(), default=None)
        params = adapter._attempt(lambda: list(edge.GetCurveParams2() or ()), default=[])
        if len(params) >= 6:
            return f"EDGE {_fmt(params[0:3], 1000.0)}->{_fmt(params[3:6], 1000.0)} mm"
        return "EDGE"
    if kind == 2:  # swSelFACES
        face = _flag_feature_methods(picked, "IFace2", "Normal")
        normal = adapter._attempt(lambda: list(_read_member(face, "Normal") or ()), default=[])
        return f"FACE normal {_fmt(normal[:3], 1.0)}" if len(normal) >= 3 else "FACE"
    return f"selection type {kind}"



def _mirror_feature_impl(
    adapter: Any, params: MirrorFeatureParameters
) -> AdapterResult[SolidWorksFeature]:
    """Mirror named features about a plane via ``InsertMirrorFeature2``.

    Selects features by name under mark 1 and the mirror plane under mark 2.
    Returns ``SolidWorksFeature`` with ``type == "Mirror"``.
    """
    if not adapter.currentModel:
        return AdapterResult(status=AdapterResultStatus.ERROR, error="No active model")
    if not params.features:
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="Mirror requires at least one feature to mirror",
        )
    if not params.plane:
        return AdapterResult(
            status=AdapterResultStatus.ERROR, error="Mirror requires a 'plane' name"
        )

    def _mirror_operation() -> SolidWorksFeature:
        adapter._attempt(
            lambda: adapter.currentModel.ClearSelection2(True), default=None
        )
        for name in params.features:
            if not _select_named_feature(adapter, name, 1, True):
                raise Exception(f"Failed to select feature to mirror: {name}")
        if not _select_named_feature(adapter, params.plane, 2, True):
            raise Exception(f"Failed to select mirror plane: {params.plane}")

        feature_manager = adapter.currentModel.FeatureManager
        feature_manager = _flag_feature_methods(
            feature_manager, "IFeatureManager", "InsertMirrorFeature2"
        )
        before = _tree_snapshot(adapter)
        feature = feature_manager.InsertMirrorFeature2(
            False,  # BMirrorBody (mirror features, not bodies)
            bool(params.geometry_pattern),  # BGeometryPattern
            bool(params.merge),  # BMerge
            False,  # BKnit (surfaces only)
            0,  # ScopeOptions = swFeatureScope_AllBodies
        )
        feature = _resolve_feature(adapter, feature, before, _MIRROR_TYPES)
        if not feature:
            raise Exception("Failed to create mirror feature")

        return SolidWorksFeature(
            name=str(_read_member(feature, "Name")),
            type="Mirror",
            id=adapter._get_feature_id(feature),
            parameters={
                "plane": params.plane,
                "features": params.features,
                "merge": bool(params.merge),
                "geometry_pattern": bool(params.geometry_pattern),
            },
            properties={"created": datetime.now().isoformat()},
        )

    return cast(
        AdapterResult[SolidWorksFeature],
        adapter._handle_com_operation("mirror_feature", _mirror_operation),
    )


def _circular_pattern_impl(
    adapter: Any, params: CircularPatternParameters
) -> AdapterResult[SolidWorksFeature]:
    """Circular-pattern named features via ``FeatureCircularPattern5``.

    Selects the axis under mark 1 (``params.axis_name`` by name, else the edge
    or cylindrical face at ``params.axis_point`` by geometry) and seed features under mark 4. Returns
    ``SolidWorksFeature`` with ``type == "CircularPattern"``.
    """
    import math

    if not adapter.currentModel:
        return AdapterResult(status=AdapterResultStatus.ERROR, error="No active model")
    if not params.features:
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="Circular pattern requires at least one feature",
        )
    if params.count < 1:
        return AdapterResult(
            status=AdapterResultStatus.ERROR, error="count must be >= 1"
        )
    if not params.axis_name and not params.axis_point:
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="Circular pattern requires axis_name or axis_point",
        )

    def _circular_operation() -> SolidWorksFeature:
        adapter._attempt(
            lambda: adapter.currentModel.ClearSelection2(True), default=None
        )
        if params.axis_name:
            if not _select_named_feature(adapter, params.axis_name, 1, False):
                raise Exception(
                    f"Failed to select rotation axis by name: {params.axis_name!r}"
                )
            axis_type = "AXIS"
        else:
            axis_type = _select_reference_point(adapter, params.axis_point, 1)
            if axis_type is None:
                raise Exception(
                    f"Failed to select rotation axis at point {params.axis_point} "
                    "(mm); point at a cylindrical face or a linear edge"
                )
        for name in params.features:
            if not _select_named_feature(adapter, name, 4, True):
                raise Exception(f"Failed to select feature to pattern: {name}")

        spacing_rad = math.radians(float(params.angle))
        feature_manager = adapter.currentModel.FeatureManager
        feature_manager = _flag_feature_methods(
            feature_manager, "IFeatureManager", "FeatureCircularPattern5"
        )
        before = _tree_snapshot(adapter)
        feature = feature_manager.FeatureCircularPattern5(
            int(params.count),  # Number (incl. seed)
            spacing_rad,  # Spacing (radians; total angle when EqualSpacing)
            False,  # FlipDirection
            "NULL",  # DName
            bool(params.geometry_pattern),  # GeometryPattern
            bool(params.equal_spacing),  # EqualSpacing
            False,  # VaryInstance
            False,  # SyncSubAssemblies
            False,  # BDir2
            False,  # BSymmetric
            0,  # Number2
            0.0,  # Spacing2
            "NULL",  # DName2
            False,  # EqualSpacing2
        )
        feature = _resolve_feature(adapter, feature, before, _CIRCULAR_PATTERN_TYPES)
        if not feature:
            raise Exception("Failed to create circular pattern")

        return SolidWorksFeature(
            name=str(_read_member(feature, "Name")),
            type="CircularPattern",
            id=adapter._get_feature_id(feature),
            parameters={
                "axis_point": params.axis_point,
                "axis_name": params.axis_name,
                "axis_entity": axis_type,
                "features": params.features,
                "count": int(params.count),
                "angle": float(params.angle),
                "equal_spacing": bool(params.equal_spacing),
                "geometry_pattern": bool(params.geometry_pattern),
            },
            properties={"created": datetime.now().isoformat()},
        )

    return cast(
        AdapterResult[SolidWorksFeature],
        adapter._handle_com_operation("circular_pattern_feature", _circular_operation),
    )


def _linear_pattern_impl(
    adapter: Any, params: LinearPatternParameters
) -> AdapterResult[SolidWorksFeature]:
    """Linear-pattern named features via ``FeatureLinearPattern5``.

    Selects the direction edge geometrically (:func:`_select_direction_edge`,
    mark 1) with ``FlipDir1`` aligned to ``params.direction_vector``, and seed
    features by name under mark 4. Raises if a multi-instance pattern owns no
    faces. Returns ``SolidWorksFeature`` with ``type == "LinearPattern"``.
    """
    if not adapter.currentModel:
        return AdapterResult(status=AdapterResultStatus.ERROR, error="No active model")
    if not params.features:
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="Linear pattern requires at least one feature",
        )
    if params.count < 1:
        return AdapterResult(
            status=AdapterResultStatus.ERROR, error="count must be >= 1"
        )

    def _linear_operation() -> SolidWorksFeature:
        adapter._attempt(
            lambda: adapter.currentModel.ClearSelection2(True), default=None
        )
        flip = _select_direction_edge(
            adapter, params.direction_point, params.direction_vector, 1
        )
        direction = _selected_direction(adapter, 1)
        for name in params.features:
            if not _select_named_feature(adapter, name, 4, True):
                raise Exception(f"Failed to select feature to pattern: {name}")

        feature_manager = adapter.currentModel.FeatureManager
        feature_manager = _flag_feature_methods(
            feature_manager, "IFeatureManager", "FeatureLinearPattern5"
        )
        before = _tree_snapshot(adapter)
        feature = feature_manager.FeatureLinearPattern5(
            int(params.count),  # Num1 (incl. seed)
            float(params.spacing) / 1000.0,  # Spacing1 (metres)
            1,  # Num2 (direction 2 unused)
            0.0,  # Spacing2
            flip,  # FlipDir1
            False,  # FlipDir2
            "",  # DName1
            "",  # DName2
            False,  # GeometryPattern
            False,  # VaryInstance
            False,  # HasOffset1
            False,  # HasOffset2
            True,  # CtrlByNum1
            True,  # CtrlByNum2
            False,  # FromCentroid1
            False,  # FromCentroid2
            False,  # RevOffset1
            False,  # RevOffset2
            0.0,  # Offset1
            0.0,  # Offset2
            False,  # D2PatternSeedOnly
            False,  # SyncSubAssemblies
        )
        feature = _resolve_feature(adapter, feature, before, _LINEAR_PATTERN_TYPES)
        if not feature:
            raise Exception("Failed to create linear pattern")

        pattern_name = str(_read_member(feature, "Name"))
        # SolidWorks returns the feature even when every instance lands off the
        # body or inside the seed's own cut; such a pattern owns no faces, and
        # the only other symptom is a volume mismatch a step later.
        faces = adapter._attempt(
            lambda: _flag_feature_methods(feature, "IFeature", "GetFaces").GetFaces(),
            default=False,
        )
        instance_faces = None if faces is False else len(faces or ())
        if int(params.count) > 1 and instance_faces == 0:
            # Take the dead pattern back out so a failed call leaves the model
            # as it found it (a retry must not stack void patterns).
            model = adapter.currentModel
            adapter._attempt(lambda: model.ClearSelection2(True), default=None)
            selected = adapter._attempt(
                lambda: _flag_feature_methods(feature, "IFeature", "Select2").Select2(
                    False, 0
                ),
                default=False,
            )
            deleted = bool(selected) and bool(
                adapter._attempt(
                    lambda: model.Extension.DeleteSelection2(0), default=False
                )
            )
            raise Exception(
                f"{pattern_name}: none of the {int(params.count) - 1} instances produced "
                f"geometry (the pattern owns 0 faces); direction edge nearest "
                f"{params.direction_point} mm along {params.direction_vector} "
                f"resolved to {direction}, FlipDir1={flip}; "
                + (
                    "the pattern was deleted"
                    if deleted
                    else "deleting the pattern FAILED, so it is still in the model"
                )
            )

        return SolidWorksFeature(
            name=pattern_name,
            type="LinearPattern",
            id=adapter._get_feature_id(feature),
            parameters={
                "direction_point": params.direction_point,
                "direction_vector": params.direction_vector,
                "direction": direction,
                "flip_direction": flip,
                "features": params.features,
                "count": int(params.count),
                "spacing": float(params.spacing),
                "instance_faces": instance_faces,
            },
            properties={"created": datetime.now().isoformat()},
        )

    return cast(
        AdapterResult[SolidWorksFeature],
        adapter._handle_com_operation("linear_pattern_feature", _linear_operation),
    )


def _shell_impl(
    adapter: Any, params: ShellParameters
) -> AdapterResult[SolidWorksFeature]:
    """Hollow the solid body via ``IModelDoc2::InsertFeatureShell``.

    Selects faces to remove under mark 1 (empty ``face_points`` creates a
    closed shell). ``InsertFeatureShell`` returns void, so the ``Shell``
    feature is recovered by tree diff.
    """
    if not adapter.currentModel:
        return AdapterResult(status=AdapterResultStatus.ERROR, error="No active model")
    if params.thickness <= 0:
        return AdapterResult(
            status=AdapterResultStatus.ERROR, error="thickness must be positive"
        )

    def _shell_operation() -> SolidWorksFeature:
        adapter._attempt(
            lambda: adapter.currentModel.ClearSelection2(True), default=None
        )
        for point in params.face_points:
            if not _select_by_point(adapter, "FACE", point, 1, True):
                raise Exception(f"Failed to select face at point {point} (mm)")

        # InsertFeatureShell(Thickness metres, Outward) returns void.
        before = _tree_snapshot(adapter)
        adapter.currentModel.InsertFeatureShell(
            float(params.thickness) / 1000.0, bool(params.outward)
        )
        feature = _resolve_feature(adapter, None, before, _SHELL_TYPES)
        if not feature:
            raise Exception("Failed to create shell")

        return SolidWorksFeature(
            name=str(_read_member(feature, "Name")),
            type="Shell",
            id=adapter._get_feature_id(feature),
            parameters={
                "thickness": float(params.thickness),
                "face_points": params.face_points,
                "outward": bool(params.outward),
            },
            properties={"created": datetime.now().isoformat()},
        )

    return cast(
        AdapterResult[SolidWorksFeature],
        adapter._handle_com_operation("shell", _shell_operation),
    )


def _draft_impl(
    adapter: Any, params: DraftParameters
) -> AdapterResult[SolidWorksFeature]:
    """Apply a neutral-plane draft via ``IFeatureManager::InsertMultiFaceDraft``.

    Selects the neutral plane by name under mark 1 and faces to draft by point
    under mark 2. Returns ``SolidWorksFeature`` with ``type == "Draft"``.
    """
    import math

    if not adapter.currentModel:
        return AdapterResult(status=AdapterResultStatus.ERROR, error="No active model")
    if not params.neutral_plane:
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="Draft requires a 'neutral_plane' name",
        )
    if not params.face_points:
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="Draft requires at least one face point",
        )

    def _draft_operation() -> SolidWorksFeature:
        adapter._attempt(
            lambda: adapter.currentModel.ClearSelection2(True), default=None
        )
        if not _select_named_feature(adapter, params.neutral_plane, 1, True):
            raise Exception(f"Failed to select neutral plane: {params.neutral_plane}")
        for point in params.face_points:
            if not _select_by_point(adapter, "FACE", point, 2, True):
                raise Exception(f"Failed to select face at point {point} (mm)")

        feature_manager = adapter.currentModel.FeatureManager
        feature_manager = _flag_feature_methods(
            feature_manager, "IFeatureManager", "InsertMultiFaceDraft"
        )
        before = _tree_snapshot(adapter)
        feature = feature_manager.InsertMultiFaceDraft(
            math.radians(float(params.angle)),  # Angle (radians)
            bool(params.flip),  # FlipDir
            False,  # EdgeDraft (face draft)
            0,  # PropType (no propagation)
            False,  # IsStepDraft
            False,  # IsBodyDraft
        )
        feature = _resolve_feature(adapter, feature, before, _DRAFT_TYPES)
        if not feature:
            raise Exception("Failed to create draft")

        return SolidWorksFeature(
            name=str(_read_member(feature, "Name")),
            type="Draft",
            id=adapter._get_feature_id(feature),
            parameters={
                "angle": float(params.angle),
                "neutral_plane": params.neutral_plane,
                "face_points": params.face_points,
                "flip": bool(params.flip),
            },
            properties={"created": datetime.now().isoformat()},
        )

    return cast(
        AdapterResult[SolidWorksFeature],
        adapter._handle_com_operation("draft", _draft_operation),
    )
