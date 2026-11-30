r"""CopyWithMates2 helpers for one-call replication of a mated component slice.

Validated by ``diagnostics/diag_copy_with_mates*.py`` (PR #220; contract in
``memory/v018-perf-review.md``). SolidWorks COM rules encoded here:
* Pass native-typed SAFEARRAYs with raw ``_oleobj_`` component pointers (plain
  lists marshal as ``VT_VARIANT`` and drop mates); ignore the return bool.
* ``Values``/flip slots cover external mates in tree order; match internal
  ``IMate2::Flipped`` explicitly since SolidWorks can reset it to False.
* ``FlipDimension`` works only on ``Repeat=False`` slots with ``NewEntityToMateTo``
  (mixed ``Repeat`` arrays work, 2026-07-10); ``FlipAlignment`` handles reversed
  normals. Free-DOF copies need transient drive mates to clear the solver attractor.
Kept outside ``_assembly.py`` so edits re-key only callers that import it.
"""

from __future__ import annotations

from typing import Any

import _telemetry
from _com import _early_bound, _flag_only

# Keep pywin32/COM imports function-local so SolidWorks-free checks can import
# build_ch_channel_assembly on non-Windows hosts where pywin32 is absent.


def mates_with_owners(adapter: Any, known_prefixes: set[str]) -> list[dict]:
    """List top-level mates in tree order with owner prefixes, instances, D1 (mm), and flip state.

    Entities whose component stem is not in ``known_prefixes`` (including root
    planes whose ``ReferenceComponent`` is the assembly document) map to ``"ROOT"``.
    """
    from solidworks_mcp.adapters.solidworks.assembly import (
        _mate_group_subfeatures,
        _read_member,
    )

    model = adapter.currentModel
    out: list[dict] = []
    for feat in _mate_group_subfeatures(adapter):
        tname = str(_read_member(feat, "GetTypeName2"))
        name = str(_read_member(feat, "Name"))
        mm = flip = None
        if tname == "MateDistanceDim":
            param = adapter._attempt(
                lambda n=name: model.Parameter(f"D1@{n}"), default=None)
            val = _read_member(param, "SystemValue") if param is not None else None
            mm = (val or 0.0) * 1000.0
            data = _read_member(feat, "GetDefinition")
            flip = bool(_read_member(data, "FlipDimension")) if data else None
        mate = _read_member(feat, "GetSpecificFeature2")
        owners: set[str] = set()
        instances: set[str] = set()
        for i in range(2):
            ent = adapter._attempt(
                lambda m=mate, k=i: m.MateEntity(k), default=None)
            owner = _read_member(ent, "ReferenceComponent") if ent else None
            nm = str(_read_member(owner, "Name2") or "") if owner else ""
            part = nm.rsplit("-", 1)[0] if nm else ""
            if part in known_prefixes:
                owners.add(part)
                instances.add(nm)
            else:
                owners.add("ROOT")
        out.append({"name": name, "type": tname, "mm": mm,
                    "owners": frozenset(owners), "instances": instances,
                    "flip": flip})
    return out


def _component(adapter: Any, name: str) -> Any:
    comp = _early_bound(adapter.currentModel, "IAssemblyDoc").GetComponentByName(name)
    if comp is None:
        raise RuntimeError(f"component not found: {name!r}")
    return comp


# Copied-mate error diagnostics: CopyWithMates2 bypasses _assembly._mate's
# hard-error check, so these helpers surface unsolved copied mates directly.

_ERR_NAMES: dict[int, str] = {
    1: "(folder/component rollup)",
    2: "swFeatureErrorRebuild",
    38: "swFeatureErrorMateInvalidEdge",
    39: "swFeatureErrorMateInvalidFace",
    40: "swFeatureErrorMateFailedCreatingSurface",
    41: "swFeatureErrorMateInvalidEntity",
    42: "swFeatureErrorMateUnknownTangent",
    43: "swFeatureErrorMateDanglingGeometry",
    44: "swFeatureErrorMateEntityNotLinear",
    45: "swFeatureErrorMateEntityFailed",
    46: "swFeatureErrorMateOverdefined",
    47: "swFeatureErrorMateIlldefined",
    48: "swFeatureErrorMateBroken",
}
_ALIGN: dict[int, str] = {0: "ALIGNED", 1: "ANTI_ALIGNED", 2: "CLOSEST"}


def whats_wrong_hard_errors(adapter: Any) -> dict[str, int] | None:
    """Return hard feature errors via ``GetWhatsWrong`` (~20 ms), or ``None`` if unreadable.

    Calls ``ext.GetWhatsWrong()`` with no arguments to consume the early-bound
    return tuple ``(retval, feats, codes, warns)``; byref VARIANTs stay unwritten.
    """
    from solidworks_mcp.adapters.solidworks.assembly import _read_member

    ext = _read_member(adapter.currentModel, "Extension")
    if ext is None:
        return None
    ext = _early_bound(ext, "IModelDocExtension")
    res = adapter._attempt(lambda: ext.GetWhatsWrong(), default=None)
    if not res or len(res) < 4:
        return None
    _retval, feats, codes, warns = res
    feats, codes, warns = list(feats or []), list(codes or []), list(warns or [])
    out: dict[str, int] = {}
    for i, feat in enumerate(feats):
        code = int(codes[i]) if i < len(codes) else -1
        warn = bool(warns[i]) if i < len(warns) else False
        if code <= 0 or warn or feat is None:
            continue
        out[str(_read_member(_early_bound(feat, "IFeature"), "Name"))] = code
    return out


def _feature_hard_error(feat: Any) -> int:
    """Return this mate feature's hard ``swFeatureError_e`` (0 when clean or warning-only)."""
    from solidworks_mcp.adapters.solidworks.assembly import _read_member

    code = _read_member(_early_bound(feat, "IFeature"), "GetErrorCode2")
    if code is None:
        return 0  # member absent (test double or non-feature object)
    # _read_member returns the bound callable when invoking it raised; fail closed.
    if callable(code):
        raise RuntimeError(
            "GetErrorCode2 could not be read for a mate feature -- the copied-"
            "mate check cannot prove the copy solved, so the build stops rather"
            " than passing an unverified copy")
    # Early-bound GetErrorCode2 returns (code, is_warning); the [out] param
    # rides the tuple, so int(result) would crash on it.
    if not isinstance(code, (list, tuple)):
        raise RuntimeError(
            f"GetErrorCode2 returned {type(code).__name__} {code!r}, expected the"
            " (code, is_warning) tuple -- the copied-mate check cannot be trusted")
    if not code[0] or code[1]:
        return 0
    return int(code[0])


def walk_hard_errors(adapter: Any) -> dict[str, int]:
    """Fallback hard-mate-error scan walking MateGroup (~5.6 s for 104 mates)."""
    from solidworks_mcp.adapters.solidworks.assembly import (
        _mate_group_subfeatures, _read_member,
    )

    found: dict[str, int] = {}
    for feat in _mate_group_subfeatures(adapter):
        code = _feature_hard_error(feat)
        if code:
            found[str(_read_member(feat, "Name"))] = code
    return found


def new_mate_errors(adapter: Any) -> dict[str, int]:
    """Return hard feature errors added since the previous call.

    Uses ``GetWhatsWrong`` (~20 ms) and falls back to :func:`walk_hard_errors`
    if unreadable (both matched identically across 37 live copies). Fails closed
    on unreadable errors.
    """
    found = whats_wrong_hard_errors(adapter)
    if found is None:
        _telemetry.warn(
            "GetWhatsWrong returned nothing usable -- falling back to the"
            " MateGroup walk so the copied-mate check cannot silently pass")
        found = walk_hard_errors(adapter)

    # Filter out pre-existing faults since both scans inspect the entire document.
    known: set[str] = getattr(adapter, "_cwm_known_errors", set())
    adapter._cwm_known_errors = known | set(found)
    return {n: c for n, c in found.items() if n not in known}


def prime_mate_baseline(adapter: Any) -> None:
    """Record current hard errors so the next check reports only new ones."""
    new_mate_errors(adapter)


def mate_error_prose(adapter: Any, names: list[str]) -> dict[str, str]:
    """Fetch SolidWorks UI error messages for ``names`` via drain -> ForceRebuild3 -> read.

    Failure-path only (~22 s rebuild). ``GetErrorMessages`` clears the last-20
    stack and concatenates problems without delimiters, so messages are split
    on feature names. Localized text is diagnostic only; branch on error codes.
    """
    app = getattr(adapter, "swApp", None)
    if app is None:
        return {}

    def _drain() -> list[str]:
        # Early-bound GetErrorMessages returns (count, Msgs, MsgIDs, MsgTypes).
        ret = app.GetErrorMessages()
        if isinstance(ret, (list, tuple)) and len(ret) >= 2:
            return list(ret[1] or [])
        return []

    _drain()  # so we read only what the rebuild below emits
    _early_bound(adapter.currentModel, "IModelDoc2").ForceRebuild3(False)
    blob = "\n".join(_drain())
    hits = sorted((blob.index(f"{n}: "), n) for n in names if f"{n}: " in blob)
    out: dict[str, str] = {}
    for k, (pos, name) in enumerate(hits):
        end = hits[k + 1][0] if k + 1 < len(hits) else len(blob)
        out[name] = " ".join(blob[pos + len(name) + 2:end].split())
    return out


def _mate_state(adapter: Any, name: str) -> str:
    """``IMate2`` alignment/flip state of a named mate feature, for the report."""
    from solidworks_mcp.adapters.solidworks.assembly import _read_member

    # FeatureByName is declared on IAssemblyDoc, not IModelDoc2 (same dispatch).
    doc = _early_bound(adapter.currentModel, "IAssemblyDoc")
    feat = adapter._attempt(lambda: doc.FeatureByName(name), default=None)
    if feat is None:
        return ""
    mate = _read_member(_early_bound(feat, "IFeature"), "GetSpecificFeature2")
    if mate is None:
        return ""
    align = _read_member(mate, "Alignment")
    align_txt = _ALIGN.get(int(align), str(align)) if align is not None else "?"
    return (f"IMate2: type={_read_member(mate, 'Type')}"
            f" alignment={align_txt}"
            f" flipped={_read_member(mate, 'Flipped')}"
            f" canBeFlipped={_read_member(mate, 'CanBeFlipped')}")


def _slot_report(
    n_mates: int,
    values_m: list[float],
    rep: list[bool],
    flip_dim: list[bool],
    flip_align: list[bool],
    ents_src: list[Any],
) -> str:
    """Every CopyWithMates2 slot argument this call actually passed."""
    def _at(seq: list, i: int) -> Any:
        return seq[i] if i < len(seq) else "?"

    lines = []
    for i in range(n_mates):
        val = _at(values_m, i)
        val_txt = f"{val * 1000.0:.4f} mm" if isinstance(val, (int, float)) else "-"
        lines.append(
            f"    slot {i}: repeat={str(_at(rep, i)):5}"
            f" value={val_txt:>14}"
            f" flip_dimension={str(_at(flip_dim, i)):5}"
            f" flip_alignment={str(_at(flip_align, i)):5}"
            f" new_entity={'set' if _at(ents_src, i) is not None else '-'}"
        )
    return "\n".join(lines)


def _assert_copy_solved(
    adapter: Any,
    comp_names: list[str],
    n_mates: int,
    values_m: list[float],
    rep: list[bool],
    flip_dim: list[bool],
    flip_align: list[bool],
    ents_src: list[Any],
) -> None:
    """Raise if the just-completed copy left any new mate errors."""
    new = new_mate_errors(adapter)
    if not new:
        return

    _telemetry.event(
        "cwm.copied_mate_error",
        components=",".join(comp_names),
        mates=n_mates,
        errors=",".join(f"{n}={c}" for n, c in sorted(new.items())),
    )

    # The prose costs a full ForceRebuild3, affordable only because we are
    # aborting anyway. Best-effort: a failure to read it must not swallow the
    # error that matters, so the report degrades to codes instead of raising
    # from inside the reporter.
    try:
        prose = mate_error_prose(adapter, sorted(new))
    except Exception as exc:  # noqa: BLE001
        prose = {}
        _telemetry.warn(f"could not read SolidWorks mate-error prose: {exc!r}")

    detail = []
    for name, code in sorted(new.items()):
        detail.append(f"  {name} -- {_ERR_NAMES.get(code, '?')}"
                      f" (swFeatureError_e {code})")
        text = prose.get(name)
        if text:
            detail.append(f"      SolidWorks: {text}")
        state = _mate_state(adapter, name)
        if state:
            detail.append(f"      {state}")

    raise RuntimeError(
        f"CopyWithMates2 left {len(new)} copied mate(s) UNSOLVED -- copying"
        f" {comp_names} across {n_mates} external-mate slot(s).\n"
        + "\n".join(detail)
        + "\n  slot arguments this call passed:\n"
        + _slot_report(n_mates, values_m, rep, flip_dim, flip_align, ents_src)
        + "\n  FlipAlignment is independent of FlipDimension."
        "  Read the message above before assuming a slot-order bug: an"
        " alignment complaint means the copy's mate is geometrically"
        " unsatisfiable with the passed slot state, NOT necessarily mis-slotted."
        " FlipDimension only picks which side of the dimension is measured;"
        " compare the reported flip_alignment value with the directed normal"
        " of each repeat=False NewEntityToMateTo reference."
    )


def component_mate_count(adapter: Any, name: str) -> int:
    """Count mates referencing ``name`` via ``IComponent2::GetMates`` (avoids ~20 s tree walk)."""
    comp = _component(adapter, name)
    _flag_only(comp, "GetMates")
    mates = adapter._attempt(lambda: comp.GetMates(), default=None)
    return len(mates or [])


def component_constrained_status(adapter: Any, name: str) -> int:
    """Return ``GetConstrainedStatus`` (2=under, 3=fully, 4=over, 5/6=no/invalid solution)."""
    comp = _component(adapter, name)
    _flag_only(comp, "GetConstrainedStatus")
    return int(adapter._attempt(lambda: comp.GetConstrainedStatus(), default=-1))


def external_mate_rows(rows: list[dict], slice_instances: set[str]) -> list[dict]:
    """Filter ``rows`` to external mates touching ``slice_instances`` in tree (slot) order.

    A mate is external if it references a slice instance plus either a root
    plane or an outside component (calibrated 2026-07-09 in
    ``diagnostics/diag_copy_with_mates_slice.py --calibrate``).
    """
    return [
        r for r in rows
        if (r["instances"] & slice_instances)
        and ("ROOT" in r["owners"] or (r["instances"] - slice_instances))
    ]


def component_mate_dump(adapter: Any, name: str) -> list[dict]:
    """Per-mate diagnostic read off ``IComponent2::GetMates``: swMateType_e
    ``type``, ``flipped`` side, ``alignment`` and the driving dim (mm, None
    for dimension-less mates). No names (IMate2 has no feature accessor),
    but positionally comparable between a seed chain and its copy (both
    authored/copied in the same mate order), which is what the copy-vs-seed
    divergence hunt needs."""
    from solidworks_mcp.adapters.solidworks.assembly import _read_member

    comp = _component(adapter, name)
    _flag_only(comp, "GetMates")
    out: list[dict] = []
    for mate in adapter._attempt(lambda: comp.GetMates(), default=None) or []:
        _flag_only(mate, "DisplayDimension2")
        mm = None
        dd = adapter._attempt(lambda m=mate: m.DisplayDimension2(0), default=None)
        if dd is not None:
            dim = _read_member(dd, "GetDimension")
            val = _read_member(dim, "SystemValue") if dim is not None else None
            mm = None if val is None else float(val) * 1000.0
        out.append({
            "type": int(_read_member(mate, "Type") or -1),
            "flipped": bool(_read_member(mate, "Flipped")),
            "alignment": int(_read_member(mate, "Alignment") or -1),
            "mm": mm,
        })
    return out


def put_component_pose(adapter: Any, name: str, array16: list[float]) -> None:
    """Set ``IComponent2.Transform2`` to ``array16`` without triggering a mate solve.

    Used before authoring transient drive mates so the solver picks the design
    branch instead of the copied slice's attractor branch (~1 mm J3 mirror error).
    """
    from solidworks_mcp.adapters.solidworks.assembly import _create_math_transform

    comp = _component(adapter, name)
    xform = _create_math_transform(adapter, list(array16))
    comp.Transform2 = xform


def resolve_entity(adapter: Any, ref: Any) -> Any:
    """Resolve a :func:`~_assembly.named_ref` / ``MateEntityRef`` to its live COM
    entity object, which is what a ``NewEntityToMateTo`` slot expects.

    Selects the ref (reusing the adapter's own per-mark selection logic) and
    harvests it back with ``ISelectionMgr::GetSelectedObject6``, exactly as the
    mate-creation path does. Clears the selection either side so the harvest is
    unambiguous. Raises loud if the ref does not select/resolve, because a silent
    ``None`` here would marshal as a null ``NewEntityToMateTo`` and drop the
    copy's mate reference."""
    from solidworks_mcp.adapters.solidworks.assembly import (
        _harvest_selected,
        _select_mate_entity,
    )

    model = adapter.currentModel
    _flag_only(model, "ClearSelection2")
    adapter._attempt(lambda: model.ClearSelection2(True), default=None)
    if not _select_mate_entity(adapter, ref, 0):
        raise RuntimeError(f"resolve_entity: select failed for {ref!r}")
    ent = _harvest_selected(adapter, model, 1)[0]
    adapter._attempt(lambda: model.ClearSelection2(True), default=None)
    return ent


def copy_with_mates(
    adapter: Any, comp_names: list[str], n_mates: int, values_m: list[float],
    flips: list[bool] | None = None,
    flip_alignments: list[bool] | None = None,
    repeat: list[bool] | None = None,
    new_entities: list[Any] | None = None,
    assert_solved: bool = True,
) -> None:
    """Invoke native-typed ``CopyWithMates2`` for ``comp_names``.

    ``values_m`` (metres) maps positionally onto external-mate slots
    (:func:`external_mate_rows`). ``repeat=True`` reuses the seed reference;
    ``repeat=False`` uses ``new_entities[slot]`` (mixed arrays supported,
    measured 2026-07-10) and honors ``flips`` (``FlipDimension``; ignored when
    ``repeat=True``). ``flip_alignments`` handles reversed reference normals.

    Ignores the unreliable COM return bool. With ``assert_solved=True`` (~40 ms
    via ``GetWhatsWrong``), raises on any new hard ``swFeatureError_e`` with
    SolidWorks prose and slot arguments.
    """
    import pythoncom
    from win32com.client import VARIANT

    model = _early_bound(adapter.currentModel, "IAssemblyDoc")  # IAssemblyDoc: GetComponentByName + CopyWithMates2 only
    raw = []
    for name in comp_names:
        c = model.GetComponentByName(name)
        if c is None:
            raise RuntimeError(f"copy_with_mates: component not found: {name!r}")
        raw.append(c._oleobj_)
    rep = list(repeat) if repeat is not None else [True] * n_mates
    ents_src = new_entities if new_entities is not None else [None] * n_mates
    ents = [e._oleobj_ if e is not None else None for e in ents_src]
    flip_dim = list(flips) if flips is not None else [False] * n_mates
    flip_align = (
        list(flip_alignments)
        if flip_alignments is not None else [False] * n_mates
    )
    args = (
        VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_DISPATCH, raw),
        VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_BOOL, rep),
        VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_DISPATCH, ents),
        VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, list(values_m)),
        VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_BOOL, flip_align),
        VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_BOOL, flip_dim),
        VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_BOOL, [False] * n_mates),
        VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_I4, [0] * n_mates),
    )
    # Span per the COM-operation invariant (AGENTS.md): the multi-second
    # copy+solve must not read as an unsegmented gap in the trace.
    with _telemetry.span("assembly.copy_with_mates",
                         components=len(raw), mates=n_mates):
        if assert_solved:
            prime_mate_baseline(adapter)  # pre-existing faults are not ours
        adapter._attempt(lambda: model.CopyWithMates2(*args), default=None)
        if not assert_solved:
            return
        _assert_copy_solved(
            adapter,
            comp_names,
            n_mates,
            list(values_m),
            rep,
            flip_dim,
            flip_align,
            ents_src,
        )
