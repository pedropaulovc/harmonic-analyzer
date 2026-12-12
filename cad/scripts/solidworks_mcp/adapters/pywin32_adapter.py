"""PyWin32 SolidWorks adapter for Windows COM integration.

This adapter uses pywin32 to communicate with SolidWorks via COM, providing real
SolidWorks automation capabilities on Windows platforms.
"""

import contextlib
import math
import os
import platform
import time
from collections.abc import Callable
from datetime import datetime
from types import SimpleNamespace
from typing import Any, TypeVar

from ..exceptions import SolidWorksMCPError
from . import sw_install, sw_type_info
from .base import (
    AdapterHealth,
    AdapterResult,
    AdapterResultStatus,
    SolidWorksAdapter,
)
from .com_variant import null_callout
from .solidworks import (
    SolidWorksAssemblyMixin,
    SolidWorksFeaturesMixin,
    SolidWorksIOMixin,
    SolidWorksManufacturingMixin,
    SolidWorksMeasureMixin,
    SolidWorksMotionMixin,
    SolidWorksParametricsMixin,
    SolidWorksReferenceGeometryMixin,
    SolidWorksSelectionMixin,
    SolidWorksSketchMixin,
)

try:
    import pythoncom
    import pywintypes
    import win32com.client

    PYWIN32_AVAILABLE = True
except ImportError:  # pragma: no cover
    # Keep names defined for tests that patch module attributes on non-Windows CI.
    pythoncom = SimpleNamespace()
    pywintypes = SimpleNamespace(com_error=Exception)
    win32com = SimpleNamespace(client=SimpleNamespace())
    PYWIN32_AVAILABLE = False


def _early_bound_application(arg: Any) -> Any:
    """Return the makepy-generated SolidWorks application wrapper.

    Wrap an existing ROT dispatch through its raw ``_oleobj_``; ``EnsureDispatch``
    cannot automate makepy for SolidWorks's ROT proxy (live error
    ``-2147319765 Element not found``).  A ProgID is dispatched first, then the
    same generated ``ISldWorks`` class is applied.  This uses known DISPIDs and
    typed return contracts without depending on ROT type-info discovery.
    """
    raw = win32com.client.Dispatch(arg) if isinstance(arg, str) else arg
    return sw_type_info.early_bound(raw, "ISldWorks")


from loguru import logger  # noqa: E402

T = TypeVar("T")

# Registry prefixes whose entity is a single sketch segment (not a group/list or
# a dimension/relation), eligible for derived-interface re-binding on register.
_SEGMENT_PREFIXES = frozenset(
    {"Line", "Arc", "Circle", "Spline", "Centerline", "Ellipse"}
)

# Derived sketch-segment makepy classes bound by register_entity -> concrete_sketch_segment.
# None declare Select/Select2/Select4, so selection rebinds them to ISketchSegment.
# (Sketch points use ISketchPoint, which declares Select* directly.)
_DERIVED_SKETCH_SEGMENT_INTERFACES = (
    "ISketchLine",
    "ISketchArc",
    "ISketchEllipse",
    "ISketchSpline",
)


def _load_pillow_image() -> Any:
    """Return ``PIL.Image`` when Pillow is installed, else ``None``.

    Pillow ships in the optional ``vision`` extra; screenshot capture uses it
    to convert ``SaveBMP`` output to the requested format. Module-level so
    tests can monkeypatch the import seam.
    """
    try:
        from PIL import Image

        return Image
    except ImportError:
        return None


def _parse_vb_module_name(macro_path: str) -> str:
    """Read ``Attribute VB_Name = "..."`` from a SolidWorks text macro file.

    Falls back to the file stem (e.g. ``paper_airplane`` for ``paper_airplane.swp``), then
    to ``"SolidWorksMacro"`` which is the name used by the macro recorder.

    Args:
        macro_path (str): The macro path value.

    Returns:
        str: The resulting text value.
    """
    try:
        with open(macro_path, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                line = line.strip()
                if line.lower().startswith("attribute vb_name"):
                    # Attribute VB_Name = "SolidWorksMacro"
                    _, _, rhs = line.partition("=")
                    return rhs.strip().strip('"').strip("'")
    except OSError:
        pass
    stem = os.path.splitext(os.path.basename(macro_path))[0]
    if stem and not stem.startswith(".") and stem.strip("."):
        return stem
    return "SolidWorksMacro"


# Default and env-var names for the COM attach polling window (#443).
_DEFAULT_ATTACH_TIMEOUT_S = 60
_ATTACH_TIMEOUT_ENV_VARS: tuple[str, ...] = (
    "HARMONIC_SW_ATTACH_TIMEOUT_S",
    "SOLIDWORKS_ATTACH_TIMEOUT_S",
)


def _parse_attach_timeout_attempts(raw: Any, *, source: str) -> int | None:
    """Parse a positive finite attach timeout (seconds) as 1-second poll attempts."""
    if isinstance(raw, bool):
        logger.warning("Ignoring boolean attach timeout from {}: {!r}", source, raw)
        return None
    try:
        value = float(raw)
    except (TypeError, ValueError):
        logger.warning("Ignoring invalid attach timeout from {}: {!r}", source, raw)
        return None
    if not math.isfinite(value) or value <= 0:
        logger.warning(
            "Ignoring non-positive/non-finite attach timeout from {}: {!r}",
            source,
            raw,
        )
        return None
    return max(1, math.ceil(value))


class _ComSessionCoordinator:
    """Manage COM apartment lifecycle and SolidWorks application connection.

    Owned by ``PyWin32Adapter`` as ``self._com_coordinator``: initializes the
    COM apartment, acquires ``SldWorks.Application`` with retries, waits for
    readiness, sets automation preferences, and tears down on disconnect.
    """

    def __init__(self, adapter: "PyWin32Adapter") -> None:
        """Store a back-reference to the owning adapter.

        Args:
            adapter: The ``PyWin32Adapter`` instance that created this
                coordinator.  Must remain alive for the full lifetime of the
                coordinator.
        """
        self._adapter = adapter

    def initialize_com_apartment(self) -> None:
        """Initialise the COM apartment via ``pythoncom.CoInitialize``.

        Safe to call multiple times; subsequent calls are no-ops if the
        apartment is already initialised (tracked via
        ``adapter._com_initialized``).

        Side Effects:
            Sets ``adapter._com_initialized`` to ``True`` on first call.
        """
        if self._adapter._com_initialized:
            return
        pythoncom.CoInitialize()
        self._adapter._com_initialized = True

    def uninitialize_com_apartment(self) -> None:
        """Release the COM apartment via ``pythoncom.CoUninitialize``.

        Only called when this coordinator was the one that initialised the
        apartment (``adapter._com_initialized`` is ``True``).  Resets the
        flag afterwards so reconnect attempts work correctly.

        Side Effects:
            Sets ``adapter._com_initialized`` to ``False``.
        """
        if not self._adapter._com_initialized:
            return
        pythoncom.CoUninitialize()
        self._adapter._com_initialized = False

    def acquire_solidworks_application(self) -> Any:
        """Acquire a live ``SldWorks.Application`` COM object and set ``adapter.swApp``.

        Tries attaching to a running instance first (works for all editions and
        avoids the 3DEXPERIENCE launch dialog). When nothing is running, uses
        :mod:`solidworks_mcp.adapters.sw_install` to pick the cold-start path:
        standard installs cold-start via makepy COM; 3DEXPERIENCE/Makers launches
        through the Platform desktop shortcut (bare COM launch pops the Platform
        dialog and exits) and then attaches; Makers without a shortcut raises
        ``SolidWorksMCPError``.
        """
        self._adapter.swApp = None

        app = self._attach_to_running_application()
        if app is not None:
            self._adapter.swApp = app
            return app

        # A SolidWorks process may already be running but not yet attachable
        # (still registering its Running Object Table entry, or parked on a
        # startup dialog). Launching another instance here pops the "Another
        # session of SOLIDWORKS may already be running" journal warning, so poll
        # for attach instead of starting a duplicate.
        if sw_install.is_solidworks_process_running():
            return self._await_running_application()

        # No instance is running; validate how this install must be started
        # before blindly cold-starting it.
        strategy, shortcut = sw_install.resolve_launch_strategy()

        if strategy is sw_install.LaunchStrategy.PLATFORM_REQUIRED:
            raise SolidWorksMCPError(
                "SolidWorks 'for Makers' (3DEXPERIENCE) edition is installed but no "
                "running instance was found and no 3DEXPERIENCE Platform launch "
                "shortcut could be located. Start SOLIDWORKS Design from the "
                "3DEXPERIENCE Platform (or its desktop shortcut), then retry — this "
                "edition cannot be launched directly via COM or sldworks.exe."
            )

        if strategy is sw_install.LaunchStrategy.PLATFORM_SHORTCUT:
            return self._launch_via_platform_and_attach(shortcut)

        return self._cold_start_application()

    def _attach_to_running_application(self) -> Any | None:
        """Bind to an already-running SolidWorks instance, if there is one.

        Uses ``GetActiveObject`` and wraps the returned ROT dispatch in the
        generated ``ISldWorks`` wrapper.

        Returns:
            Any | None: The early-bound COM object, or ``None`` when no instance
            is running (or the bind fails for any reason).
        """
        try:
            raw = win32com.client.GetActiveObject("SldWorks.Application")
        except Exception:
            return None
        return _early_bound_application(raw) if raw is not None else None

    def _cold_start_application(self) -> Any:
        """Cold-start a standard SolidWorks install via the COM class.

        Retries up to 8 times, sleeping 1 second between attempts so a slow
        launch has time to register its COM class.

        Returns:
            Any: The live ``SldWorks.Application`` COM object.

        Raises:
            SolidWorksMCPError: After all retries are exhausted.
        """
        last_error: Exception | None = None
        for _ in range(8):
            try:
                app = _early_bound_application("SldWorks.Application")
                if app is not None:
                    self._adapter.swApp = app
                    return app
            except pywintypes.com_error as dispatch_error:
                last_error = dispatch_error

            time.sleep(1.0)

        if last_error is not None:
            raise SolidWorksMCPError(str(last_error))
        raise SolidWorksMCPError("SolidWorks COM application instance is None")

    def _attach_timeout_attempts(self) -> int:
        """Resolve the COM attach window (1-second poll attempts) from config or env.

        Precedence: ``adapter.config['attach_timeout_s']`` ->
        ``HARMONIC_SW_ATTACH_TIMEOUT_S`` -> ``SOLIDWORKS_ATTACH_TIMEOUT_S`` ->
        :data:`_DEFAULT_ATTACH_TIMEOUT_S` (60s).
        """
        config = getattr(self._adapter, "config", None) or {}
        if "attach_timeout_s" in config and config["attach_timeout_s"] is not None:
            parsed = _parse_attach_timeout_attempts(
                config["attach_timeout_s"], source="config['attach_timeout_s']"
            )
            if parsed is not None:
                return parsed
        for env_name in _ATTACH_TIMEOUT_ENV_VARS:
            raw = os.environ.get(env_name)
            if raw is None or not raw.strip():
                continue
            parsed = _parse_attach_timeout_attempts(raw.strip(), source=env_name)
            if parsed is not None:
                return parsed
        return _DEFAULT_ATTACH_TIMEOUT_S

    def _launch_via_platform_and_attach(self, shortcut: Any) -> Any:
        """Launch the Makers edition via its Platform shortcut, then attach.

        Args:
            shortcut: The Platform launch shortcut path resolved by
                :func:`sw_install.find_platform_shortcut`.

        Returns:
            Any: The live ``SldWorks.Application`` COM object.

        Raises:
            SolidWorksMCPError: When the launch is fired but no licensed COM
                instance becomes attachable within the timeout.
        """
        sw_install.launch_via_platform_shortcut(shortcut)
        attempts = self._attach_timeout_attempts()
        app = self._poll_for_running_application(attempts=attempts)
        if app is not None:
            return app

        raise SolidWorksMCPError(
            "Launched SolidWorks via the 3DEXPERIENCE Platform shortcut "
            f"({shortcut}) but no COM instance became available within {attempts}s. "
            "Confirm the 3DEXPERIENCE session is signed in and dismiss any "
            "startup dialogs, then retry."
        )

    def _await_running_application(self) -> Any:
        """Attach to a SolidWorks process that is up but not yet COM-attachable.

        Polls without ever launching a second instance, so it cannot trigger the
        duplicate-session journal warning.

        Returns:
            Any: The live ``SldWorks.Application`` COM object.

        Raises:
            SolidWorksMCPError: When the running process never becomes
                COM-attachable within the timeout.
        """
        attempts = self._attach_timeout_attempts()
        app = self._poll_for_running_application(attempts=attempts)
        if app is not None:
            return app

        raise SolidWorksMCPError(
            "A SolidWorks process is running but did not become COM-attachable "
            f"within {attempts}s. Dismiss any startup dialogs (e.g. the journal-file "
            "warning or a 3DEXPERIENCE login prompt); if it persists, restart "
            "SolidWorks via the 3DEXPERIENCE Platform."
        )

    def _poll_for_running_application(self, attempts: int | None = None) -> Any | None:
        """Poll ``GetActiveObject`` until a running instance attaches.

        Defaults to :meth:`_attach_timeout_attempts` (60 seconds at a 1-second
        cadence unless configured via ``config['attach_timeout_s']`` or
        ``HARMONIC_SW_ATTACH_TIMEOUT_S`` / ``SOLIDWORKS_ATTACH_TIMEOUT_S``).

        Args:
            attempts: Optional explicit number of 1-second poll cycles before
                giving up. When ``None``, resolves via
                :meth:`_attach_timeout_attempts`.

        Returns:
            Any | None: The attached COM object, or ``None`` on timeout. Sets
            ``adapter.swApp`` on success.
        """
        total_attempts = (
            self._attach_timeout_attempts() if attempts is None else int(attempts)
        )
        for _ in range(total_attempts):
            time.sleep(1.0)
            app = self._attach_to_running_application()
            if app is not None:
                self._adapter.swApp = app
                return app
        return None

    def wait_for_server_ready(self, app: Any) -> None:
        """Poll ``app.RevisionNumber`` up to 10 times (0.5 s apart) until SolidWorks responds.

        Guards against startup races right after acquiring the COM object;
        raises ``SolidWorksMCPError`` after 5 seconds without a response.
        """
        if not hasattr(app, "RevisionNumber"):
            return

        for _ in range(10):
            revision = self._adapter._attempt(
                lambda: self._adapter._get_attr_or_call(app, "RevisionNumber"),
                default=None,
            )
            if revision is not None:
                return
            time.sleep(0.5)

        raise SolidWorksMCPError(
            "SolidWorks COM server did not become ready in time. "
            "Confirm SolidWorks is fully launched and dismiss any startup dialogs."
        )

    @staticmethod
    def set_automation_preferences(app: Any, *, interactive: bool) -> None:
        """Toggle SolidWorks popup and sketch-dimension input preferences.

        Sets user-preference toggles 150 and 149 (warning/question popups) plus
        the SW 2026 sketch-dimension toggles so dimensions do not open the modal
        Modify dialog: ``swInputDimValOnCreate`` (10),
        ``swSketchAcceptNumericInput`` (372),
        ``swSketchCreateDimensionOnlyWhenEntered`` (520), and
        ``swScaleSketchOnFirstDimension`` (642).

        Kept disabled for the whole session (``interactive=False`` on connect)
        instead of toggling per call, because extra COM cleanup chatter makes
        recovery from a modal approval flow less reliable.
        """
        app.SetUserPreferenceToggle(150, interactive)
        app.SetUserPreferenceToggle(149, interactive)
        if not interactive:
            app.SetUserPreferenceToggle(10, False)
            app.SetUserPreferenceToggle(372, False)
            app.SetUserPreferenceToggle(520, False)
            app.SetUserPreferenceToggle(642, False)

    def connect(self) -> None:
        """Connect to SolidWorks: init COM, acquire app, wait ready, show window, suppress dialogs.

        Cleans up ``adapter.swApp`` and uninitializes the COM apartment on
        failure before raising ``SolidWorksMCPError``.
        """
        try:
            self.initialize_com_apartment()
            app = self.acquire_solidworks_application()
            self.wait_for_server_ready(app)
            app.Visible = True
            self.set_automation_preferences(app, interactive=False)
        except Exception as exc:
            self._adapter.swApp = None
            self.uninitialize_com_apartment()
            raise SolidWorksMCPError(f"Failed to connect to SolidWorks: {exc}") from exc

    def disconnect(self) -> None:
        """Clear session references, sketch registry, and call ``CoUninitialize`` in ``finally``.

        Skips UI preference COM calls on disconnect because restoring toggles
        during shutdown triggers RPC teardown failures in live SolidWorks
        sessions; automation preferences stay as applied on connect.
        """
        try:
            self._adapter.currentModel = None
            self._adapter.currentSketch = None
            self._adapter.currentSketchManager = None
            self._adapter._reset_sketch_entity_registry()
            self._adapter.swApp = None
        finally:
            self.uninitialize_com_apartment()


class _SketchGeometryService:
    """Manage transient sketch-entity storage and provide geometry helpers.

    Maintains a per-sketch registry that maps stable string IDs (e.g.
    ``"Line_1"``, ``"Circle_3"``) to live SolidWorks COM entity objects.  The
    registry is reset each time a new sketch is opened or closed.

    Also provides geometry primitives used by the sketch-dimension pipeline:
    coordinate extraction, segment endpoint reading, shared-vertex detection,
    and smart-dimension placement-point calculation.

    Attributes:
        _adapter: Back-reference to the owning ``PyWin32Adapter`` instance.
    """

    def __init__(self, adapter: "PyWin32Adapter") -> None:
        """Store a back-reference to the owning adapter.

        Args:
            adapter: The ``PyWin32Adapter`` instance that created this
                service.  Provides access to ``_sketch_entities`` and
                ``_sketch_entity_counter``.
        """
        self._adapter = adapter

    def reset_registry(self) -> None:
        """Clear the sketch entity registry and reset the ID counter.

        Should be called at the start of every new sketch (via
        ``adapter._reset_sketch_entity_registry``) so that entity IDs from a
        previous sketch do not bleed into the current session.

        Side Effects:
            Clears ``adapter._sketch_entities``, drops the cached
            ``adapter._sketch_origin_point``, and sets
            ``adapter._sketch_entity_counter`` to ``0``.
        """
        self._adapter._sketch_entities.clear()
        self._adapter._sketch_entity_centers.clear()
        self._adapter._sketch_origin_point = None
        self._adapter._sketch_entity_counter = 0

    def register_entity(self, prefix: str, entity: Any) -> str:
        """Register a sketch COM entity under ``"<prefix>_<counter>"`` and return its ID."""
        self._adapter._sketch_entity_counter += 1
        entity_id = f"{prefix}_{self._adapter._sketch_entity_counter}"
        # Re-bind single segments to their derived interface up front, so every
        # downstream reader (point/dimension/constraint resolution) sees an
        # ISketchLine/ISketchArc/… with its point accessors as declared methods
        # instead of the base ISketchSegment makepy wraps the create-call return
        # in. Groups (rectangle/polygon -> list) and non-segments (dimension/
        # relation) are stored untouched.
        if prefix in _SEGMENT_PREFIXES and not isinstance(entity, (list, tuple)):
            entity = sw_type_info.concrete_sketch_segment(entity)
        self._adapter._sketch_entities[entity_id] = entity
        return entity_id

    def select_entity(self, entity: Any, append: bool) -> bool:
        """Select ``entity`` in SolidWorks, trying ``Select4``, ``Select2``, then ``Select``.

        Returns ``True`` on the first truthy call, ``False`` if all fail.
        ``append=False`` clears existing selections first.
        """
        # Bind to the interface declaring Select* so selection resolves by DISPID:
        # derived segment wrappers (ISketchArc/ISketchLine/...) lack Select* ->
        # rebind to ISketchSegment (Select4 DISPID 65562); ISketchPoint already
        # carries Select4 (DISPID 25). Do not rebind segments to IEntity: its
        # Select4 (65556) aliases ISketchSegment.Select2 on the dispinterface.
        target = entity
        if any(
            sw_type_info.is_early_bound(entity, iface)
            for iface in _DERIVED_SKETCH_SEGMENT_INTERFACES
        ):
            target = sw_type_info.early_bound(entity, "ISketchSegment")
        selected = self._adapter._attempt(
            lambda: bool(target.Select4(append, None)),
            default=False,
        )
        if selected:
            return True

        selected = self._adapter._attempt(
            lambda: bool(target.Select2(append, 0)),
            default=False,
        )
        if selected:
            return True

        return bool(
            self._adapter._attempt(
                lambda: bool(target.Select(append)),
                default=False,
            )
        )

    def set_display_dimension_value(self, display_dim: Any, value_mm: float) -> None:
        """Set a display dimension's value (mm, converted to metres).

        Tries ``GetDimension2(0).SetSystemValue3(v, 1, None)``,
        ``GetDimension().SetSystemValue2(v, 1)``, then direct ``SystemValue``
        assignment.
        """
        value_m = value_mm / 1000.0
        dimension_obj = self._adapter._attempt(
            lambda: display_dim.GetDimension2(0), default=None
        )
        if dimension_obj is None:
            dimension_obj = self._adapter._attempt(
                lambda: display_dim.GetDimension(), default=None
            )
        if dimension_obj is None:
            dimension_obj = display_dim

        if (
            self._adapter._attempt(
                lambda: dimension_obj.SetSystemValue3(value_m, 1, None), default=None
            )
            is not None
        ):
            return
        if (
            self._adapter._attempt(
                lambda: dimension_obj.SetSystemValue2(value_m, 1), default=None
            )
            is not None
        ):
            return

        if hasattr(dimension_obj, "SystemValue"):
            dimension_obj.SystemValue = value_m

    def point_xyz(self, point_obj: Any) -> tuple[float, float, float] | None:
        """Return ``(x, y, z)`` in metres from ``.X/.Y/.Z`` or ``GetCoords()``, or ``None``."""
        if point_obj is None:
            return None

        if (
            hasattr(point_obj, "X")
            and hasattr(point_obj, "Y")
            and hasattr(point_obj, "Z")
        ):
            x = self._adapter._attempt(lambda: float(point_obj.X), default=None)
            y = self._adapter._attempt(lambda: float(point_obj.Y), default=None)
            z = self._adapter._attempt(lambda: float(point_obj.Z), default=None)
            if x is not None and y is not None and z is not None:
                return (x, y, z)

        coords = self._adapter._attempt(lambda: point_obj.GetCoords(), default=None)
        if isinstance(coords, (list, tuple)) and len(coords) >= 3:
            return (float(coords[0]), float(coords[1]), float(coords[2]))

        return None

    def set_point_xyz(self, point_obj: Any, x: float, y: float, z: float) -> bool:
        """Set ``(x, y, z)`` in metres on a COM point via ``SetCoords`` or ``SetCoords2``."""
        if point_obj is None:
            return False
        if (
            self._adapter._attempt(lambda: point_obj.SetCoords(x, y, z), default=None)
            is not None
        ):
            return True
        if (
            self._adapter._attempt(lambda: point_obj.SetCoords2(x, y, z), default=None)
            is not None
        ):
            return True
        return False

    def read_segment_endpoints(
        self, entity: Any
    ) -> tuple[tuple[float, float, float], tuple[float, float, float]] | None:
        """Return ``((x1, y1, z1), (x2, y2, z2))`` in metres for a line or arc, or ``None``.

        Handles both property and method resolution for ``GetStartPoint`` /
        ``GetEndPoint``: unflagged dispatches expose them as properties, while
        flagged dispatches expose them as callable methods (SW 2026, issue #29).
        """

        def _coords(member: str) -> Any | None:
            value = self._adapter._attempt(
                lambda: getattr(entity, member)(), default=None
            )
            if value is not None:
                return value
            raw = self._adapter._attempt(lambda: getattr(entity, member), default=None)
            return None if callable(raw) else raw

        start = _coords("GetStartPoint")
        end = _coords("GetEndPoint")
        if (
            isinstance(start, tuple)
            and len(start) >= 3
            and isinstance(end, tuple)
            and len(end) >= 3
        ):
            return (
                (float(start[0]), float(start[1]), float(start[2])),
                (float(end[0]), float(end[1]), float(end[2])),
            )
        return None

    def segment_point_objects(self, entity: Any) -> tuple[Any | None, Any | None]:
        """Return the COM point objects at the start and end of a segment.

        Unlike :meth:`read_segment_endpoints`, this returns the raw COM
        objects (``ISketchPoint``) instead of coordinate tuples, so they can
        be used in selection calls for angular dimensioning.

        Args:
            entity: SolidWorks sketch segment COM object.

        Returns:
            tuple[Any | None, Any | None]: ``(start_point_obj, end_point_obj)``;
            either element may be ``None`` if the accessor is absent.
        """
        self._adapter._attempt(
            lambda: sw_type_info.flag_methods(
                entity, "ISketchArc", "ISketchLine", "ISketchSpline"
            ),
            default=0,
        )

        def _point(member: str) -> Any | None:
            # Flagged method call first (the resolution probed live on
            # SW 2026); bare property access kept as the legacy fallback
            # for unflagged dispatches.
            value = self._adapter._attempt(
                lambda: getattr(entity, member)(), default=None
            )
            if value is not None:
                return value
            raw = self._adapter._attempt(lambda: getattr(entity, member), default=None)
            return None if callable(raw) else raw

        return (_point("GetStartPoint2"), _point("GetEndPoint2"))

    def shared_segment_vertex(
        self, entity1: Any, entity2: Any
    ) -> tuple[Any, Any, Any] | None:
        """Find a vertex shared by two sketch segments (within 1e-6 m).

        Returns ``(shared_point, point1, point2)`` or ``None`` if no endpoints match.
        """
        points1 = self.segment_point_objects(entity1)
        points2 = self.segment_point_objects(entity2)
        tol = 1e-6
        for point1 in points1:
            xyz1 = self.point_xyz(point1)
            if xyz1 is None:
                continue
            for point2 in points2:
                xyz2 = self.point_xyz(point2)
                if xyz2 is None:
                    continue
                if (
                    abs(xyz1[0] - xyz2[0]) <= tol
                    and abs(xyz1[1] - xyz2[1]) <= tol
                    and abs(xyz1[2] - xyz2[2]) <= tol
                ):
                    return (point1, point1, point2)
        return None

    def smart_dimension_direction(self, dx: float, dy: float) -> int:
        """Map a 2-D vector ``(dx, dy)`` to the dominant ``swSmartDimensionDirection*`` constant."""
        if abs(dx) >= abs(dy):
            return (
                self._adapter.constants["swSmartDimensionDirectionRight"]
                if dx >= 0.0
                else self._adapter.constants["swSmartDimensionDirectionLeft"]
            )
        return (
            self._adapter.constants["swSmartDimensionDirectionUp"]
            if dy >= 0.0
            else self._adapter.constants["swSmartDimensionDirectionDown"]
        )

    def single_line_dimension_placement(
        self, entity: Any
    ) -> tuple[float, float, float, int] | None:
        """Compute ``(text_x, text_y, text_z, direction)`` in metres for a linear dimension.

        Offsets from the segment midpoint along the outward normal by 35% of
        segment length (clamped to 10-20 mm). Returns ``None`` if endpoints are missing.
        """
        endpoints = self.read_segment_endpoints(entity)
        if endpoints is None:
            return None

        (x1, y1, z1), (x2, y2, z2) = endpoints
        dx = x2 - x1
        dy = y2 - y1
        length = (dx * dx + dy * dy) ** 0.5
        if length <= 1e-9:
            return None

        mid_x = (x1 + x2) / 2.0
        mid_y = (y1 + y2) / 2.0
        mid_z = (z1 + z2) / 2.0

        normal_x = -dy / length
        normal_y = dx / length
        offset = max(0.01, min(0.02, length * 0.35))
        text_x = mid_x + normal_x * offset
        text_y = mid_y + normal_y * offset
        direction = self.smart_dimension_direction(normal_x, normal_y)
        return (text_x, text_y, mid_z, direction)

    def angular_dimension_placement(
        self, entity1: Any, entity2: Any
    ) -> tuple[float, float, float, int] | None:
        """Compute ``(text_x, text_y, text_z, direction)`` in metres for an angular dimension.

        Offsets 15-30 mm (clamped to 60% of the shorter leg) along the angle
        bisector from the shared vertex. Returns ``None`` if no shared vertex exists.
        """
        endpoints1 = self.read_segment_endpoints(entity1)
        endpoints2 = self.read_segment_endpoints(entity2)
        if endpoints1 is None or endpoints2 is None:
            return None

        pts1 = endpoints1
        pts2 = endpoints2
        tol = 1e-6
        vertex = None
        ray1 = None
        ray2 = None
        for p1 in pts1:
            for p2 in pts2:
                if (
                    abs(p1[0] - p2[0]) <= tol
                    and abs(p1[1] - p2[1]) <= tol
                    and abs(p1[2] - p2[2]) <= tol
                ):
                    vertex = p1
                    ray1 = pts1[1] if pts1[0] == p1 else pts1[0]
                    ray2 = pts2[1] if pts2[0] == p2 else pts2[0]
                    break
            if vertex is not None:
                break

        if vertex is None or ray1 is None or ray2 is None:
            return None

        v1x = ray1[0] - vertex[0]
        v1y = ray1[1] - vertex[1]
        v2x = ray2[0] - vertex[0]
        v2y = ray2[1] - vertex[1]
        l1 = (v1x * v1x + v1y * v1y) ** 0.5
        l2 = (v2x * v2x + v2y * v2y) ** 0.5
        if l1 <= 1e-9 or l2 <= 1e-9:
            return None

        b1x = v1x / l1
        b1y = v1y / l1
        b2x = v2x / l2
        b2y = v2y / l2
        bis_x = b1x + b2x
        bis_y = b1y + b2y
        if abs(bis_x) <= 1e-9 and abs(bis_y) <= 1e-9:
            bis_x = -b1y
            bis_y = b1x

        bis_len = (bis_x * bis_x + bis_y * bis_y) ** 0.5
        bis_x /= bis_len
        bis_y /= bis_len
        offset = max(0.015, min(0.03, min(l1, l2) * 0.6))
        text_x = vertex[0] + bis_x * offset
        text_y = vertex[1] + bis_y * offset
        direction = self.smart_dimension_direction(bis_x, bis_y)
        return (text_x, text_y, vertex[2], direction)


class _DocumentRoutingService:
    """Resolve document identity and select the export-target document.

    Provides two helpers that isolate the policy for identifying which COM
    document object to use during export operations.  The service prefers the
    SolidWorks ``ActiveDoc`` when it matches the adapter\'s current model, and
    falls back gracefully when path or title data is unavailable.

    Attributes:
        _adapter: Back-reference to the owning ``PyWin32Adapter`` instance.
    """

    def __init__(self, adapter: "PyWin32Adapter") -> None:
        """Store a back-reference to the owning adapter.

        Args:
            adapter: The ``PyWin32Adapter`` instance that created this
                service.
        """
        self._adapter = adapter

    def document_identity(self, document: Any) -> tuple[str | None, str | None]:
        """Return ``(abspath, title)`` for ``document``, handling method or property accessors."""
        if document is None:
            return None, None

        raw_path = self._adapter._attempt(lambda: document.GetPathName(), default=None)
        if raw_path is None:
            raw_path = self._adapter._attempt(
                lambda: getattr(document, "GetPathName", None), default=None
            )
        path_value = str(raw_path).strip() if raw_path else ""
        normalized_path = os.path.abspath(path_value) if path_value else None

        raw_title = self._adapter._attempt(lambda: document.GetTitle(), default=None)
        if raw_title is None:
            raw_title = self._adapter._attempt(
                lambda: getattr(document, "GetTitle", None), default=None
            )
        title_value = str(raw_title).strip() if raw_title else ""

        return normalized_path, title_value or None

    def resolve_export_target_doc(self) -> Any:
        """Pick the safest ``IModelDoc2`` to export between ``currentModel`` and ``ActiveDoc``.

        Prefers ``swApp.ActiveDoc`` when it matches ``currentModel`` by path or
        title (or when ``currentModel`` is ``None``); otherwise uses ``currentModel``.
        """
        active_doc = (
            getattr(self._adapter.swApp, "ActiveDoc", None)
            if self._adapter.swApp
            else None
        )
        if self._adapter.currentModel is None:
            return active_doc
        if active_doc is None:
            return self._adapter.currentModel

        current_path, current_title = self.document_identity(self._adapter.currentModel)
        active_path, active_title = self.document_identity(active_doc)

        if current_path and active_path:
            return (
                active_doc
                if current_path == active_path
                else self._adapter.currentModel
            )
        if current_title and active_title and current_title == active_title:
            return active_doc
        return self._adapter.currentModel


class _FeatureSelectionService:
    """Encapsulate feature-selection strategies and name-candidate expansion.

    SolidWorks allows features to be selected by bare name or by the
    ``<name>@<document>`` qualified syntax.  Several selection APIs also
    exist with different levels of support across SolidWorks versions.
    This service centralises all of that complexity so the main adapter
    methods stay thin.

    Attributes:
        _adapter: Back-reference to the owning ``PyWin32Adapter`` instance.
    """

    def __init__(self, adapter: "PyWin32Adapter") -> None:
        """Store a back-reference to the owning adapter.

        Args:
            adapter: The ``PyWin32Adapter`` instance that created this
                service.
        """
        self._adapter = adapter

    @staticmethod
    def normalize_feature_name(raw_name: str | None) -> str:
        """Strip whitespace/quotes and casefold a feature name for comparison."""
        return str(raw_name or "").strip().strip('"').casefold()

    def build_feature_candidate_names(
        self, feature_name: str, target_doc: Any
    ) -> list[str]:
        """Return ``[feature_name, ...]`` plus ``<name>@<doc>`` variants for ``SelectByID2``.

        Reads ``target_doc``'s title (ignoring errors) to append assembly-context
        qualified names alongside the bare ``feature_name``.
        """
        doc_title = ""
        doc_stem = ""
        try:
            raw_title = str(target_doc.GetTitle() or "").strip()
            if raw_title:
                doc_title = raw_title
                doc_stem = raw_title.rsplit(".", 1)[0]
        except Exception:
            pass

        candidates: list[str] = [feature_name]
        if doc_stem:
            candidates.append(f"{feature_name}@{doc_stem}")
        if doc_title and doc_title != doc_stem:
            candidates.append(f"{feature_name}@{doc_title}")
        return candidates

    def try_select_by_extension(
        self,
        target_doc: Any,
        candidate_names: list[str],
        feature_name: str,
    ) -> dict[str, Any] | None:
        """Try ``Extension.SelectByID2`` across ``candidate_names`` and common entity types.

        Tries ``BODYFEATURE``, ``COMPONENT``, ``SKETCH``, ``PLANE``, ``MATE``,
        and ``""`` in order; returns a selection dict on first hit or ``None``.
        """
        entity_types = ["BODYFEATURE", "COMPONENT", "SKETCH", "PLANE", "MATE", ""]
        for candidate in candidate_names:
            for entity_type in entity_types:
                try:
                    selected = target_doc.Extension.SelectByID2(
                        candidate, entity_type, 0, 0, 0, False, 0, null_callout(), 0
                    )
                    if selected:
                        return {
                            "selected": True,
                            "feature_name": feature_name,
                            "selected_name": candidate,
                            "entity_type": entity_type or "auto",
                        }
                except Exception:
                    continue
        return None

    def try_select_by_component(
        self,
        target_doc: Any,
        candidate_names: list[str],
        feature_name: str,
    ) -> dict[str, Any] | None:
        """Select an assembly component via ``GetComponentByName`` and ``Select4``/``Select``/``Select2``.

        Fallback for assembly components not reachable through ``SelectByID2``.
        Uses the prefix before ``@`` in ``candidate_names``; returns a selection
        dict or ``None``.
        """
        # ``GetComponentByName`` is an ``IAssemblyDoc`` member; ``target_doc`` may
        # be an ``IModelDoc2`` handle. Rebind to the concrete doc interface: an
        # assembly resolves to ``IAssemblyDoc`` (has it), a part to ``IPartDoc``
        # (does not), so the ``getattr(..., None)`` guard short-circuits for parts.
        typed_doc = sw_type_info.early_bound_doc(target_doc)
        get_component_by_name = getattr(typed_doc, "GetComponentByName", None)
        if not callable(get_component_by_name):
            return None

        for candidate in candidate_names:
            component_name = candidate.split("@", 1)[0]
            component = self._adapter._attempt(
                lambda name=component_name: get_component_by_name(name),
                default=None,
            )
            if component is None:
                continue
            for method_name, args in [
                ("Select4", (False, None, False)),
                ("Select", (False,)),
                ("Select2", (False, 0)),
            ]:
                selector = getattr(component, method_name, None)
                if not callable(selector):
                    continue
                try:
                    if bool(selector(*args)):
                        return {
                            "selected": True,
                            "feature_name": feature_name,
                            "selected_name": component_name,
                            "entity_type": f"component:{method_name}",
                        }
                except Exception:
                    continue
        return None

    def try_select_by_feature_tree(
        self,
        target_doc: Any,
        feature_name: str,
        candidate_names: list[str],
    ) -> dict[str, Any] | None:
        """Walk ``FirstFeature`` / ``GetNextFeature`` (max 10 000) to select a matching feature.

        Case-insensitive match (stripping ``@document``) against ``candidate_names``;
        last-resort fallback after ``SelectByID2`` and component lookup fail.
        Returns a selection dict with ``entity_type="feature-tree"`` or ``None``.
        """
        normalized_candidates = {
            self.normalize_feature_name(c)
            for c in candidate_names
            if self.normalize_feature_name(c)
        }
        normalized_bases = {c.split("@", 1)[0] for c in normalized_candidates if c}

        feature = self._adapter._attempt(lambda: target_doc.FirstFeature())
        guard = 0
        while feature and guard < 10000:
            guard += 1
            feature_ref = feature
            tree_name = self._adapter._attempt(
                lambda current_feature=feature_ref: str(current_feature.Name or ""),
                default="",
            )
            if self._matches_candidate_name(
                tree_name, normalized_candidates, normalized_bases
            ):
                try:
                    if feature.Select2(False, 0):
                        return {
                            "selected": True,
                            "feature_name": feature_name,
                            "selected_name": tree_name or feature_name,
                            "entity_type": "feature-tree",
                        }
                except Exception:
                    pass
            next_feature = self._adapter._attempt(
                lambda current_feature=feature_ref: current_feature.GetNextFeature()
            )
            if next_feature is None:
                break
            feature = next_feature
        return None

    @classmethod
    def _matches_candidate_name(
        cls,
        raw_name: str | None,
        normalized_candidates: set[str],
        normalized_bases: set[str],
    ) -> bool:
        """Check whether a raw feature name matches candidate name sets.

        Args:
            raw_name: Name read from the feature tree.
            normalized_candidates: Full normalized candidate names.
            normalized_bases: Candidate names with any ``@doc`` suffix removed.

        Returns:
            bool: ``True`` when name matches either full or base candidate sets.
        """
        normalized_name = cls.normalize_feature_name(raw_name)
        if not normalized_name:
            return False
        if normalized_name in normalized_candidates:
            return True
        return normalized_name.split("@", 1)[0] in normalized_bases

    def select_feature(self, feature_name: str) -> dict[str, Any]:
        """Run all feature-selection strategies and return best-effort payload.

        Args:
            feature_name: Feature name requested by caller.

        Returns:
            dict[str, Any]: Selection result payload.
        """
        target_doc = self._adapter.currentModel
        candidate_names = self.build_feature_candidate_names(feature_name, target_doc)

        result = self.try_select_by_extension(target_doc, candidate_names, feature_name)
        if result:
            return result

        result = self.try_select_by_component(target_doc, candidate_names, feature_name)
        if result:
            return result

        result = self.try_select_by_feature_tree(
            target_doc, feature_name, candidate_names
        )
        if result:
            return result

        return {
            "selected": False,
            "feature_name": feature_name,
            "selected_name": feature_name,
        }

    def list_features(self, include_suppressed: bool = False) -> list[dict[str, Any]]:
        """Enumerate model features using primary and fallback traversal paths.

        Args:
            include_suppressed: Include suppressed features when ``True``.

        Returns:
            list[dict[str, Any]]: Ordered feature descriptors.
        """
        features: list[dict[str, Any]] = []
        seen: set[tuple[str, str]] = set()

        feature = self._adapter._attempt(
            lambda: self._adapter._get_attr_or_call(
                self._adapter.currentModel, "FirstFeature"
            )
        )
        feature = sw_type_info.early_bound_or_flag(
            feature,
            "IFeature",
            "GetTypeName2",
            "IsSuppressed",
            "GetNextFeature",
        )
        pos = 0
        guard = 0
        while feature and guard < 10000:
            self._append_feature_to(features, seen, feature, pos, include_suppressed)
            pos += 1
            guard += 1
            next_feature = self._adapter._attempt(
                lambda current_feature=feature: self._adapter._get_attr_or_call(
                    current_feature, "GetNextFeature"
                )
            )
            if next_feature is None:
                break
            feature = sw_type_info.early_bound_or_flag(
                next_feature,
                "IFeature",
                "GetTypeName2",
                "IsSuppressed",
                "GetNextFeature",
            )

        if features:
            return features

        feature_manager = getattr(self._adapter.currentModel, "FeatureManager", None)
        count = self._adapter._attempt(
            lambda: int(feature_manager.GetFeatureCount(True) or 0), default=0
        )
        # FeatureByPositionReverse is zero-based: 0 is the last feature.
        for reverse_pos in range(count):
            feature = self._adapter._attempt(
                lambda pos=reverse_pos: (
                    self._adapter.currentModel.FeatureByPositionReverse(pos)
                )
            )
            if feature is None:
                continue
            feature = sw_type_info.early_bound_or_flag(
                feature, "IFeature", "GetTypeName2", "IsSuppressed"
            )
            self._append_feature_to(
                features,
                seen,
                feature,
                count - 1 - reverse_pos,
                include_suppressed,
            )

        return features

    def _append_feature_to(
        self,
        features: list[dict[str, Any]],
        seen: set[tuple[str, str]],
        feature: Any,
        position: int,
        include_suppressed: bool,
    ) -> None:
        """Append one feature descriptor when dedupe and suppression rules allow.

        Args:
            features: Output list being populated.
            seen: Dedupe set of ``(name, type)`` keys.
            feature: Feature COM object.
            position: Display position index.
            include_suppressed: Include suppressed entries when ``True``.
        """
        name = str(getattr(feature, "Name", ""))
        feature_type = str(
            self._adapter._attempt(
                lambda: self._adapter._get_attr_or_call(feature, "GetTypeName2"),
                default="Unknown",
            )
        )
        dedupe_key = (name, feature_type)
        if dedupe_key in seen:
            return
        seen.add(dedupe_key)

        suppressed = self._is_feature_suppressed(feature)
        if not include_suppressed and suppressed:
            return

        features.append(
            {
                "name": name,
                "type": feature_type,
                "suppressed": suppressed,
                "position": position,
            }
        )

    def _is_feature_suppressed(self, feature: Any) -> bool:
        """Determine feature suppression state across COM API variants.

        Args:
            feature: Feature COM object.

        Returns:
            bool: ``True`` when feature is suppressed.
        """
        suppressed_direct = self._adapter._attempt(
            lambda: self._adapter._get_attr_or_call(feature, "IsSuppressed"),
            default=None,
        )
        if suppressed_direct is not None:
            return bool(suppressed_direct)

        suppressed_result = self._adapter._attempt(
            lambda: feature.IsSuppressed2(0, []), default=None
        )
        if isinstance(suppressed_result, (tuple, list)):
            return bool(suppressed_result[0]) if suppressed_result else False
        return bool(suppressed_result) if suppressed_result is not None else False


class PyWin32Adapter(
    SolidWorksSketchMixin,
    SolidWorksAssemblyMixin,
    SolidWorksFeaturesMixin,
    SolidWorksReferenceGeometryMixin,
    SolidWorksParametricsMixin,
    SolidWorksMeasureMixin,
    SolidWorksMotionMixin,
    SolidWorksManufacturingMixin,
    SolidWorksIOMixin,
    SolidWorksSelectionMixin,
    SolidWorksAdapter,
):
    """SolidWorks adapter backed by pywin32 COM on Windows.

    Raises ``SolidWorksMCPError`` if instantiated off Windows.
    """

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        """Initialize the adapter on Windows with optional ``config`` settings."""
        if not PYWIN32_AVAILABLE:  # pragma: no cover
            raise SolidWorksMCPError(
                "pywin32 is not available. Install with: pip install pywin32"
            )

        if platform.system() != "Windows":  # pragma: no cover
            raise SolidWorksMCPError("PyWin32Adapter requires Windows platform")

        super().__init__(config)

        self.swApp: Any | None = None
        self.currentModel: Any | None = None
        self.currentSketch: Any | None = None
        self.currentSketchManager: Any | None = None
        self._last_sketch_name: str | None = None
        self._sketch_count: int = 0  # incremented each time a sketch is created
        self._sketch_entities: dict[str, Any] = {}
        # Cached (center_x_mm, center_y_mm) for entities whose center can't be
        # recovered via ``GetCenterPoint`` (currently polygons, which register
        # as a SAFEARRAY of segment handles with no single dispatch to read from).
        # ``sketch_circular_pattern`` reads this to derive the seed-to-axis
        # offset for polygon seeds.
        self._sketch_entity_centers: dict[str, tuple[float, float]] = {}
        # Cached origin EXTSKETCHPOINT dispatch for the active sketch,
        # resolved lazily by the "origin" entity ref (see
        # solidworks.sketch._resolve_origin_point). Per-sketch: cleared by
        # ``reset_registry``.
        self._sketch_origin_point: Any | None = None
        self._sketch_entity_counter = 0
        self._com_initialized = False

        # COM constants (equivalent to SolidWorks API constants)
        self.constants = {
            # Document types
            "swDocPART": 1,
            "swDocASSEMBLY": 2,
            "swDocDRAWING": 3,
            # Selection types
            "swSelFACES": 1,
            "swSelEDGES": 2,
            "swSelVERTICES": 3,
            "swSelSKETCHSEGS": 4,
            "swSelSKETCHPOINTS": 5,
            "swSelDATUMPLANES": 6,
            # Feature end conditions
            "swEndCondBlind": 0,
            "swEndCondThroughAll": 1,
            "swEndCondUpToNext": 2,
            "swEndCondUpToSurface": 3,
            "swEndCondOffset": 4,
            "swEndCondUpToVertex": 5,
            "swEndCondMidPlane": 6,
            "swEndCondThroughAllBoth": 9,
            # Dimension preferences / directions
            "swInputDimValOnCreate": 10,
            "swSketchAcceptNumericInput": 372,
            "swSketchCreateDimensionOnlyWhenEntered": 520,
            "swScaleSketchOnFirstDimension": 642,
            "swSmartDimensionDirectionRight": 0,
            "swSmartDimensionDirectionUp": 1,
            "swSmartDimensionDirectionLeft": 2,
            "swSmartDimensionDirectionDown": 3,
        }

        self._session_coordinator = _ComSessionCoordinator(self)
        self._sketch_geometry = _SketchGeometryService(self)
        self._document_routing = _DocumentRoutingService(self)
        self._feature_selector = _FeatureSelectionService(self)

    def _initialize_com_apartment(self) -> None:
        """Initialize COM apartment once per adapter lifetime until disconnect.

        This helper keeps COM initialization balanced and explicit so failure paths can
        deterministically release COM resources.
        """
        self._session_coordinator.initialize_com_apartment()

    def _uninitialize_com_apartment(self) -> None:
        """Uninitialize COM apartment when it was initialized by this adapter."""
        self._session_coordinator.uninitialize_com_apartment()

    def _acquire_solidworks_application(self) -> Any:
        """Acquire a running SolidWorks COM server or start one with retries.

        Returns:
            Any: SolidWorks application COM object.

        Raises:
            SolidWorksMCPError: If no application instance can be obtained.
        """
        return self._session_coordinator.acquire_solidworks_application()

    def _wait_for_server_ready(self, app: Any) -> None:
        """Wait until the SolidWorks COM server reports readiness.

        Args:
            app: SolidWorks application COM object.

        Raises:
            SolidWorksMCPError: If readiness probe times out.
        """
        self._session_coordinator.wait_for_server_ready(app)

    def _set_automation_preferences(self, app: Any, *, interactive: bool) -> None:
        """Toggle SolidWorks warning/question prompts for automation safety.

        Args:
            app: SolidWorks application COM object.
            interactive: ``True`` restores dialogs, ``False`` suppresses them.
        """
        self._session_coordinator.set_automation_preferences(
            app, interactive=interactive
        )

    def connect(self) -> None:
        """Connect to SolidWorks COM and prepare automation-safe session state.

        Raises:
            SolidWorksMCPError: If connection or readiness checks fail.
        """
        self._session_coordinator.connect()

    def disconnect(self) -> None:
        """Clear COM references and uninitialize the COM apartment without closing SolidWorks."""
        self._session_coordinator.disconnect()

    def is_connected(self) -> bool:
        """Check if connected to SolidWorks.

        Returns:
            bool: True if connected, otherwise False.

        Example:
                            ```python
                            if adapter.is_connected():
                                print("Ready to automate SolidWorks")
                            else:
                                adapter.connect()
                            ```
        """
        return self.swApp is not None

    def health_check(self) -> AdapterHealth:
        """Return connection status, operation metrics, and SolidWorks responsiveness."""
        healthy = self.is_connected()

        # Support both callable COM method and property-style RevisionNumber.
        sw_version: str | None = None
        if self.swApp:
            sw_version = self._attempt(
                lambda: self._get_attr_or_call(self.swApp, "RevisionNumber")
            )

        # Try a simple operation to verify connection
        if healthy:
            healthy = sw_version is not None

        return AdapterHealth(
            healthy=healthy,
            last_check=datetime.now(),
            error_count=int(self._metrics["errors_count"]),
            success_count=int(
                self._metrics["operations_count"] - self._metrics["errors_count"]
            ),
            average_response_time=self._metrics["average_response_time"],
            connection_status="connected" if healthy else "disconnected",
            metrics={
                "adapter_type": "pywin32",
                "sw_version": sw_version or "Unknown",
                "current_model": self.currentModel.GetTitle()
                if self.currentModel
                else None,
            },
        )

    def _handle_com_operation(
        self,
        operation_name: str,
        operation_func: Callable[..., T],
        *operation_args: Any,
        **operation_kwargs: Any,
    ) -> AdapterResult[T]:
        """Run a COM operation with timing, error handling, and ``AdapterResult`` wrapping."""
        start_time = time.time()

        try:
            result = operation_func(*operation_args, **operation_kwargs)
            execution_time = time.time() - start_time
            self.update_metrics(execution_time, True)
            return AdapterResult(
                status=AdapterResultStatus.SUCCESS,
                data=result,
                execution_time=execution_time,
            )
        except pywintypes.com_error as e:
            execution_time = time.time() - start_time
            self.update_metrics(execution_time, False)
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"COM error in {operation_name}: {e}",
                execution_time=execution_time,
            )
        except Exception as e:
            execution_time = time.time() - start_time
            self.update_metrics(execution_time, False)
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"Error in {operation_name}: {e}",
                execution_time=execution_time,
            )

    def _attempt(
        self, operation: Callable[[], T], default: T | None = None
    ) -> T | None:
        """Build internal attempt.

        Keep non-critical fallback handling in one place instead of scattering broad try/except
        blocks throughout operation code.

        Args:
            operation (Callable[[], T]): Callable object executed by the helper.
            default (T | None): Fallback value returned when the operation fails. Defaults to
                                None.

        Returns:
            T | None: The result produced by the operation.
        """
        try:
            return operation()
        except Exception:
            return default

    def _attempt_with_error(
        self, operation: Callable[[], T]
    ) -> tuple[T | None, Exception | None]:
        """Build internal attempt with error.

        Args:
            operation (Callable[[], T]): Callable object executed by the helper.

        Returns:
            tuple[T | None, Exception | None]: A tuple containing the resulting values.
        """
        try:
            return operation(), None
        except Exception as exc:
            return None, exc

    def _get_attr_or_call(self, obj: Any, attr_name: str) -> Any:
        """Read COM attribute exposed as a property or zero-arg method.

        Args:
            obj (Any): The obj value.
            attr_name (str): The attr name value.

        Returns:
            Any: The result produced by the operation.
        """
        attr = getattr(obj, attr_name, None)
        return attr() if callable(attr) else attr

    def _get_feature_id(self, feature: Any) -> str:
        """Extract a stable string feature ID from COM feature objects.

        Some SolidWorks COM bindings return an int-like value from GetID(), while others return
        a .NET object exposing ToString().

        Args:
            feature (Any): The feature value.

        Returns:
            str: The resulting text value.
        """
        feature_id_getter = getattr(feature, "GetID", None)
        feature_id_value = (
            feature_id_getter() if callable(feature_id_getter) else feature_id_getter
        )
        to_string = getattr(feature_id_value, "ToString", None)
        return str(to_string() if callable(to_string) else feature_id_value)

    def _reset_sketch_entity_registry(self) -> None:
        """Clear transient sketch entity handles tracked for dimensioning."""
        self._sketch_geometry.reset_registry()

    def _register_sketch_entity(self, prefix: str, entity: Any) -> str:
        """Store sketch entity COM handle and return a stable entity identifier."""
        return self._sketch_geometry.register_entity(prefix, entity)

    def _select_sketch_entity(self, entity: Any, append: bool) -> bool:
        """Select a sketch entity using compatible COM select methods."""
        return self._sketch_geometry.select_entity(entity, append)

    def _set_display_dimension_value(self, display_dim: Any, value_mm: float) -> None:
        """Set created display dimension to the requested value in meters."""
        self._sketch_geometry.set_display_dimension_value(display_dim, value_mm)

    def _set_view_orientation(
        self, target_doc: Any, orientation: str, view_const: int
    ) -> None:
        """Set SolidWorks view orientation with graceful fallback.

        ShowNamedView2 can fail for assemblies with lightweight components,
        but screenshot can still succeed with current view. Logs warning on failure.

        Args:
            target_doc: SolidWorks model document
            orientation: Orientation name (for logging)
            view_const: SolidWorks view constant (1-9)

        Returns:
            None (operation always succeeds or fails silently)
        """
        try:
            target_doc.ShowNamedView2("", view_const)
        except Exception as exc:
            logger.warning(
                "[pywin32.export_image] ShowNamedView2({}) failed ({}), "
                "continuing with current view",
                orientation,
                exc,
            )

    def _zoom_to_fit(self, target_doc: Any) -> None:
        """Zoom model to fit viewport with fallback.

        Tries IModelDoc2.ViewZoomToFit2() first; falls back to
        IModelView.ZoomToFit() on the active view. Logs warning if both fail.

        Args:
            target_doc: SolidWorks model document

        Returns:
            None (operation always succeeds or fails silently)
        """
        try:
            # makepy spells it ``ViewZoomtofit2`` (lowercase ``f``); the mixed-case
            # ``ViewZoomToFit2`` misses the declared DISPID method and would resolve
            # through the late-bound fallback.
            target_doc.ViewZoomtofit2()
        except Exception:
            try:
                active_view = target_doc.ActiveView
                if active_view is not None:
                    active_view.ZoomToFit()
            except Exception as exc:
                logger.warning(
                    "[pywin32.export_image] ZoomToFit failed ({}), "
                    "screenshot may be zoomed out",
                    exc,
                )

    def _activate_target_doc(self, target_doc: Any) -> Any:
        """Bring ``target_doc`` to the foreground before viewport capture.

        ``SaveBMP`` and ``SaveAs3`` both capture the active window; exporting a
        background document returns the foreground document's pixels instead.
        Returns the activated COM doc, or ``target_doc`` if activation cannot run.
        """
        import ntpath

        path, title = self._document_identity(target_doc)
        # SolidWorks paths are always Windows-style; ntpath keeps the
        # basename split correct when the mock suite runs on Linux CI.
        name = ntpath.basename(path) if path else title
        if not name:
            return target_doc
        # Early-bound ISldWorks::ActivateDoc3 returns (model, errors): pass literal
        # 0 for the [out] Errors and consume the tuple. The retval is a DYNAMIC
        # dispatch (no resultCLSID), so rebind it to IModelDoc2 before handing it to
        # SaveBMP/SaveAs3; a raw tuple here silently defeated the activation this
        # method exists for.
        result = self._attempt(
            # swRebuildOnActivation_e.swDontRebuildActiveDoc = 1
            lambda: self.swApp.ActivateDoc3(name, False, 1, 0),
            default=None,
        )
        if not result:
            return target_doc
        activated, _errors = result
        if activated is None:
            return target_doc
        return sw_type_info.early_bound(activated, "IModelDoc2")

    def _save_screenshot_with_savebmp(
        self, target_doc: Any, resolved_path: str, width: int, height: int
    ) -> bool:
        """Capture the current view at ``(width, height)`` via ``IModelDoc2::SaveBMP``.

        ``SaveBMP`` is the only screenshot API that honors pixel dimensions, but
        writes BMP only. Non-BMP targets go through a temp ``.bmp`` converted
        with Pillow; returns ``False`` if Pillow is absent so callers fall back
        to window-sized ``SaveAs3``.
        """
        ext = os.path.splitext(resolved_path)[1].lower()
        if ext == ".bmp":
            try:
                success = target_doc.SaveBMP(resolved_path, width, height)
                return bool(success) and os.path.exists(resolved_path)
            except Exception as exc:
                logger.debug(
                    "[pywin32.export_image] SaveBMP failed ({}), "
                    "trying SaveAs3 image export",
                    exc,
                )
                return False

        image_module = _load_pillow_image()
        if image_module is None:
            logger.debug(
                "[pywin32.export_image] Pillow unavailable; falling back to "
                "SaveAs3 (window-sized render, requested dimensions ignored)"
            )
            return False

        tmp_path = resolved_path + ".capture.bmp"
        try:
            success = target_doc.SaveBMP(tmp_path, width, height)
            if not bool(success) or not os.path.exists(tmp_path):
                return False
            with image_module.open(tmp_path) as img:
                img.save(resolved_path)
            return os.path.exists(resolved_path)
        except Exception as exc:
            logger.debug(
                "[pywin32.export_image] SaveBMP capture/convert failed ({}), "
                "trying SaveAs3 image export",
                exc,
            )
            return False
        finally:
            with contextlib.suppress(OSError):
                os.remove(tmp_path)

    def _save_screenshot_with_saveas3(
        self, target_doc: Any, resolved_path: str
    ) -> None:
        """Final fallback: SaveAs3 with image extension for screenshot.

        SolidWorks determines export format from file extension (.png, .jpg, .bmp, etc.).
        This path works on all SolidWorks versions without needing COM vtable access.

        Args:
            target_doc: SolidWorks model document
            resolved_path: Full path where to save image

        Raises:
            RuntimeError: If SaveAs3 fails or file is not created.
        """
        try:
            target_doc.SaveAs3(
                resolved_path, 0, 2
            )  # swSaveAsCurrentVersion=0, Silent=2
            if os.path.exists(resolved_path):
                return
        except Exception as exc:
            logger.debug(
                "[pywin32.export_image] SaveAs3 failed: {}",
                exc,
            )

        raise RuntimeError(f"All screenshot methods failed for {resolved_path}")

    def _document_identity(self, document: Any) -> tuple[str | None, str | None]:
        """Return normalized path and title for a SolidWorks document.

        Args:
            document: SolidWorks document COM object.

        Returns:
            Tuple of normalized absolute path and title, either may be ``None``.
        """
        return self._document_routing.document_identity(document)

    def _resolve_export_target_doc(self) -> Any:
        """Choose the document that export operations should target.

        Prefer the adapter's tracked model. Use ``ActiveDoc`` only when it is the same
        document, which preserves the typed COM surface without exporting a different
        SolidWorks window that happens to be active.
        """
        return self._document_routing.resolve_export_target_doc()

    @contextlib.contextmanager
    def _image_capture_defaults(self, target_doc: Any):
        """Disable image-only floor effects without changing the caller's session.

        Drawings have no configuration scene; parts and assemblies may have no
        scene assigned. Never persist these transient changes with scene.Modify
        or a native-document save. AO and appearances remain untouched.
        """
        app = sw_type_info.early_bound(self.swApp, "ISldWorks")
        doc = sw_type_info.early_bound(target_doc, "IModelDoc2")
        preferences = {
            name: sw_type_info.constant(name)
            for name in (
                "swDisplayShadowsInShadedMode",
                "swDisplayRealViewGraphics",
            )
        }
        original = {
            name: bool(app.GetUserPreferenceToggle(value))
            for name, value in preferences.items()
        }
        scene = None
        if doc.GetType() in (
            sw_type_info.constant("swDocPART"),
            sw_type_info.constant("swDocASSEMBLY"),
        ):
            manager = sw_type_info.early_bound(
                doc.ConfigurationManager, "IConfigurationManager"
            )
            configuration = manager.ActiveConfiguration
            if configuration is None:
                raise RuntimeError("Image target has no active configuration")
            configuration = sw_type_info.early_bound(configuration, "IConfiguration")
            scene = configuration.GetScene()
            if scene is not None:
                scene = sw_type_info.early_bound(scene, "ISwScene")
        reflections = bool(scene.FloorReflections) if scene is not None else None

        def set_preference(name: str, enabled: bool) -> None:
            # ISldWorks.SetUserPreferenceToggle returns void, not a success flag.
            app.SetUserPreferenceToggle(preferences[name], enabled)
            if bool(app.GetUserPreferenceToggle(preferences[name])) != enabled:
                raise RuntimeError(f"Failed to set {name} to {enabled}")

        def set_reflections(enabled: bool) -> None:
            scene.FloorReflections = enabled
            if bool(scene.FloorReflections) != enabled:
                raise RuntimeError(f"Failed to set scene FloorReflections to {enabled}")

        # Register before each mutation: a setter may change state then throw.
        # ExitStack attempts every restoration even if an earlier one fails.
        with contextlib.ExitStack() as restore:
            restore.callback(doc.GraphicsRedraw2)
            for name in preferences:
                restore.callback(set_preference, name, original[name])
                set_preference(name, False)
            if scene is not None:
                restore.callback(set_reflections, reflections)
                set_reflections(False)
            doc.GraphicsRedraw2()
            yield

    def export_image(self, payload: dict) -> AdapterResult[dict]:
        """Export a PNG/JPG screenshot of the current model.

        Payload keys (``ExportImageInput``): ``file_path``, ``format_type``
        (``"png"``/``"jpg"``, default ``"png"``), ``width`` (1280), ``height``
        (720), and ``view_orientation`` (``"front"`` | ``"top"`` | ``"right"`` |
        ``"isometric"`` | ``"current"``).
        """
        if not self.currentModel:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active model"
            )
        if not self.swApp:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="SolidWorks not connected"
            )

        orientation = str(payload.get("view_orientation", "current")).lower()
        file_path = payload.get("file_path", "")
        width = int(payload.get("width", 1280))
        height = int(payload.get("height", 720))

        # Map orientation names to SolidWorks swStandardViews_e constants
        _VIEW_CONSTANTS = {
            "front": 1,  # swFrontView
            "back": 2,  # swBackView
            "left": 3,  # swLeftView
            "right": 4,  # swRightView
            "top": 5,  # swTopView
            "bottom": 6,  # swBottomView
            "isometric": 7,  # swIsometricView
            "dimetric": 8,  # swDimetricView
            "trimetric": 9,  # swTriMetricView
        }

        def _screenshot_operation() -> dict:
            """Build internal screenshot operation.

            Returns:
                dict: A dictionary containing the resulting values.

            Raises:
                RuntimeError: If the operation cannot be completed.
            """

            import os as _os

            resolved = _os.path.abspath(file_path)
            _os.makedirs(_os.path.dirname(resolved), exist_ok=True)

            # Capture renders the ACTIVE window's viewport, so the target doc
            # must be in the foreground or another open document's (stale)
            # view gets exported instead.
            target_doc = self._activate_target_doc(self._resolve_export_target_doc())

            # Ensure SolidWorks window is focused so the viewport is rendered.
            # Required for both view changes and bitmap capture.
            self._attempt(lambda: self.swApp.Frame.SetFocus())

            # Set view orientation if requested. "current" captures the
            # viewport 1:1 (like SolidWorks' own image export) so a
            # caller-staged camera (orientation/scale/translation) survives.
            if orientation != "current" and orientation in _VIEW_CONSTANTS:
                view_const = _VIEW_CONSTANTS[orientation]
                self._set_view_orientation(target_doc, orientation, view_const)
                # Zoom to fit so the model fills the viewport before capture
                self._zoom_to_fit(target_doc)

            with self._image_capture_defaults(target_doc):
                # Try screenshot methods in order: SaveBMP (sized) → SaveAs3
                saved = self._save_screenshot_with_savebmp(
                    target_doc, resolved, width, height
                )
                if not saved:
                    self._save_screenshot_with_saveas3(target_doc, resolved)
                    saved = _os.path.exists(resolved)

                if not saved:
                    raise RuntimeError(
                        f"All screenshot methods produced no output for {resolved}"
                    )

            return {
                "file_path": resolved,
                "format": _os.path.splitext(resolved)[1].lstrip(".").upper() or "PNG",
                "dimensions": f"{width}x{height}",
                "view": orientation,
            }

        return self._handle_com_operation("export_image", _screenshot_operation)

    def _prepare_stl_export_data(self) -> Any | None:
        """Prepare ISTLExportData for STL export with merged bodies option.

        Attempts to get and configure STL export settings from swApp.
        Returns None if swApp is unavailable or if COM operation fails.

        Returns:
            ISTLExportData object or None if unavailable/failed.
        """
        if self.swApp is None:
            return None

        try:
            # swExportDataFileType_e.swExportSTL = 2
            stl_data = self.swApp.GetExportFileData(2)
            if stl_data is None:
                return None

            # Configure for merged single-file export (best for assemblies)
            self._attempt(lambda: setattr(stl_data, "Merge", True))
            # swExportBodiesAs = 0 → swExportAsOneFile
            self._attempt(lambda: setattr(stl_data, "ExportBodiesAs", 0))

            return stl_data
        except Exception:
            return None

    def _save_stl_with_extension(
        self, ext: Any, stl_data: Any | None, resolved_path: str
    ) -> bool:
        """Export STL via ``Extension.SaveAs2`` with optional ``ISTLExportData``.

        ``IModelDocExtension::SaveAs2`` takes 8 parameters: ``(Name, Version,
        Options, ExportData: IDispatch, ReferencePrefixOrSuffixText: str,
        AddTextAsPrefix: bool, byref Errors, byref Warnings)``. Under late
        binding, bare ``None`` marshals as ``VT_NULL`` and raises
        ``Type mismatch`` (issue #28). Tries ``stl_data`` first (enables body
        merging), then falls back to ``null_dispatch()``. Returns ``True`` if
        the file was created.
        """
        from .com_variant import null_dispatch

        def _save(export_data: Any) -> Any:
            # swSaveAsVersion_e.swSaveAsCurrentVersion = 0
            # swSaveAsOptions_e.swSaveAsOptions_Silent = 2
            # Early-bound IModelDocExtension::SaveAs2 returns its two [out] codes in
            # the tuple (ok, errors, warnings): pass literal 0 for those slots and
            # consume the tuple (the byref-VARIANT idiom left `ok` a truthy tuple, so
            # the failure warning could never fire).
            result = ext.SaveAs2(resolved_path, 0, 2, export_data, "", False, 0, 0)
            ok, errors, warnings = (
                result if isinstance(result, tuple) else (result, None, None)
            )
            if not ok:
                logger.warning(
                    "[pywin32.export_file] Extension.SaveAs2 returned False "
                    "(errors={}, warnings={})",
                    errors,
                    warnings,
                )
            return ok

        try:
            try:
                _save(stl_data if stl_data is not None else null_dispatch())
            except Exception:
                # Fallback: typed-null ExportData (ISTLExportData* may not
                # marshal through IDispatch::Invoke on some builds).
                _save(null_dispatch())

            return os.path.exists(resolved_path)
        except Exception as exc:
            logger.warning(
                "[pywin32.export_file] Extension.SaveAs2 failed: {}",
                str(exc),
            )
            return False

    def _save_stl_with_fallback(self, target_doc: Any, resolved_path: str) -> None:
        """Fallback STL export using SaveAs3 if SaveAs2 didn't create file.

        Args:
            target_doc: SolidWorks model document
            resolved_path: Full path to save file to

        Raises:
            Exception: If both SaveAs2 and SaveAs3 fail to produce file.
        """
        logger.warning(
            "[pywin32.export_file] SaveAs2 did not produce {}, falling back to SaveAs3",
            resolved_path,
        )
        try:
            target_doc.SaveAs3(
                resolved_path,
                0,  # swSaveAsCurrentVersion
                2,  # swSaveAsOptions_Silent
            )
        except Exception as exc:
            logger.warning(
                "[pywin32.export_file] SaveAs3 also failed: {}",
                str(exc),
            )

        if not os.path.exists(resolved_path):
            raise Exception(
                f"STL export failed for {resolved_path} "
                "(tried Extension.SaveAs2 and SaveAs3)"
            )

    def export_file(
        self, file_path: str, format_type: str
    ) -> AdapterResult[None]:
        """Export the current model to a file.

        Args:
            file_path (str): Path to the target file.
            format_type (str): The format type value.

        Returns:
            AdapterResult[None]: The result produced by the operation.

        Raises:
            Exception: If the operation cannot be completed.
            RuntimeError: No active SolidWorks document for export.
        """
        if not self.currentModel:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active model"
            )

        def _export_operation() -> None:
            """Build internal export operation.

            Returns:
                None: None.

            Raises:
                Exception: If the operation cannot be completed.
                RuntimeError: No active SolidWorks document for export.
            """
            format_map = {
                "step": 0,  # swSaveAsSTEP
                "iges": 1,  # swSaveAsIGS
                "stl": 2,  # swSaveAsSTL
                "pdf": 3,  # swSaveAsPDF
                "dwg": 4,  # swSaveAsDWG
                "jpg": 5,  # swSaveAsJPEG
                "glb": 41,  # swSaveAsGLTF (binary GLTF, SW 2023+)
                "gltf": 41,  # same enum value, text GLTF
            }

            format_lower = format_type.lower()
            if format_lower not in format_map:
                raise Exception(f"Unsupported export format: {format_type}")

            resolved_path = os.path.abspath(file_path)
            os.makedirs(os.path.dirname(resolved_path), exist_ok=True)

            if os.path.exists(resolved_path):
                self._attempt(lambda: os.remove(resolved_path))

            # Prefer swApp.ActiveDoc: more reliably typed than the late-bound
            # IDispatch reference stored in self.currentModel after OpenDoc6.
            # Use getattr so tests can pass a SimpleNamespace without ActiveDoc.
            target_doc = (
                getattr(self.swApp, "ActiveDoc", None) if self.swApp else None
            ) or self.currentModel

            # ----------------------------------------------------------------
            # STL export: use Extension.SaveAs2 + ISTLExportData
            # for both parts AND assemblies.  SaveAs3 with format=2 works for
            # parts but is unreliable for assemblies (only exports first body).
            # ----------------------------------------------------------------
            if format_lower == "stl":
                # For assemblies, resolve lightweight components first so all
                # geometry is available for the mesh export.
                self._attempt(lambda: target_doc.ResolveAllLightweightComponents(True))

                ext = getattr(target_doc, "Extension", None)
                if ext is None:
                    raise RuntimeError("No Extension object available for STL export")

                stl_data = self._prepare_stl_export_data()
                if not self._save_stl_with_extension(ext, stl_data, resolved_path):
                    # SaveAs2 didn't produce a file; try SaveAs3 fallback
                    self._save_stl_with_fallback(target_doc, resolved_path)

                return None

            # All other formats use SaveAs3(FileName, Version=0, Options).
            # Version=0 is swSaveAsCurrentVersion; SolidWorks infers the format
            # from the file extension (do not pass format_map's enum as Version).
            _ = format_map[format_lower]  # validate format is known; value unused
            logger.debug(
                "[pywin32.export_file] SaveAs3 {} (version=0, options=Silent)",
                resolved_path,
            )
            success = target_doc.SaveAs3(
                resolved_path,
                0,  # swSaveAsCurrentVersion (format inferred from file extension)
                2,  # swSaveAsOptions_Silent
            )

            if not success and not os.path.exists(resolved_path):
                raise Exception(
                    f"SaveAs3 returned False and no file produced: {resolved_path}"
                )

            return None

        return self._handle_com_operation("export_file", _export_operation)

    def _get_document_type(self) -> str:
        """Helper method to get document type.

        Returns:
            str: The resulting text value.
        """
        if not self.currentModel:
            return "Unknown"

        doc_type = self.currentModel.GetType()
        type_map = {1: "Part", 2: "Assembly", 3: "Drawing"}
        return type_map.get(doc_type, "Unknown")

    def _invoke_run_macro2(
        self, macro_path: str, module_name: str, proc_name: str
    ) -> dict[str, Any]:
        """Call swApp.RunMacro2 and parse the result into a result dict.

        Args:
            macro_path: Absolute path to the VBA macro file.
            module_name: VB module name (parsed from the file or stem fallback).
            proc_name: Entry-point procedure name, typically "main".

        Returns:
            dict[str, Any]: {"macro_path", "module_name", "errors"} on success.

        Raises:
            SolidWorksMCPError: If RunMacro2 reports failure.
        """
        result = self.swApp.RunMacro2(macro_path, module_name, proc_name, 0, 0)
        if isinstance(result, (list, tuple)):
            success, errors = result[0], result[1]
        else:
            success, errors = bool(result), 0
        if not success:
            raise SolidWorksMCPError(
                f"RunMacro2 failed for {macro_path}, module={module_name!r}, errors={errors}"
            )
        return {
            "macro_path": macro_path,
            "module_name": module_name,
            "errors": errors,
        }

    def execute_macro(
        self, params: dict[str, Any]
    ) -> AdapterResult[dict[str, Any]]:
        """Provide execute macro support for the py win32 adapter.

        Args:
            params (dict[str, Any]): The params value.

        Returns:
            AdapterResult[dict[str, Any]]: The result produced by the operation.

        Raises:
            SolidWorksMCPError: If the operation cannot be completed.
        """
        macro_path = params.get("macro_path") or params.get("macro_file") or ""
        if not macro_path:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No macro_path provided"
            )
        if not os.path.isfile(macro_path):
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"Macro file not found: {macro_path}",
            )

        def _run() -> dict[str, Any]:
            """Resolve module/proc names and delegate to _invoke_run_macro2.

            Returns:
                dict[str, Any]: A dictionary containing the resulting values.

            Raises:
                SolidWorksMCPError: If the operation cannot be completed.
            """
            module_name = _parse_vb_module_name(macro_path)
            proc_name = params.get("proc_name", "main")
            return self._invoke_run_macro2(macro_path, module_name, proc_name)

        return self._handle_com_operation("execute_macro", _run)
