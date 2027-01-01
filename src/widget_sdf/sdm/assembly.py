"""Compose the trees into one `Part`. This is the CEM's entry point.

`cem.toml` names `widget_sdf.sdm.assembly:build_widget_part` as `entry_point`,
so this signature is a contract: params in (or None for defaults), `Part` out.
"""

from __future__ import annotations

import dataclasses
import tomllib
from collections.abc import Callable
from pathlib import Path

from software_defined_matter import Constraint, MaterialRegion, Param, Part

from widget_sdf.parameters import WidgetParameters
from widget_sdf.sdm.trees_body import body_tree

__all__ = [
    "CONSTRAINTS",
    "DERIVED",
    "MATERIAL_ID",
    "MATERIAL_NAME",
    "PARAM_FIELDS",
    "build_widget_part",
]

MATERIAL_ID = 1
MATERIAL_NAME = "nylon12_sls"

#: The fields that ship in the `.sdm` as params. Derived values are NOT here:
#: they are recomputed from these, and shipping them as free params is what
#: severs a derived value from its inputs (the hexafoil bug:
#: schema 0.2 cannot express a param expression, so a derived param written as
#: a free one desyncs the moment a slider moves).
#:
#: Every declared param ships `free=True`: the viewer builds its Scene controls
#: from free params only, so one shipped `free=False` has no control at all and
#: the Scene is empty while every test passes. A change still reaches the
#: geometry by re-emitting through the CLI, which is what `role` records.
#: field -> unit, and the units must come from sdm-core's schema enum
#: ("mm", "count", "rad", "deg", "ratio", "N", "MPa", ...). An empty string is
#: REFUSED by the schema, which is easy to hit and reads as an unrelated
#: validation dump. Written out per field rather than inferred from the prefix
#: because `d_` is a float, not a millimetre: an angle is `d_` too.
#: field -> (unit, (lo, hi)). Mirrors `cem.toml`; a test asserts they agree.
#:
#: BOUNDS ARE NOT OPTIONAL, and omitting them is a silent failure that only
#: shows up in a tool. A viewer builds its control from what the DOCUMENT says,
#: not from `cem.toml`, so a param emitted with `bounds: null` has no range to
#: slide between and renders as a control nothing can move. Declaring a range
#: in the manifest and leaving it out here means the manifest describes a
#: control nothing can offer.
PARAM_FIELDS = {
    "d_length": ("mm", (5.0, 200.0)),
    "d_width": ("mm", (5.0, 200.0)),
    "d_height": ("mm", (5.0, 200.0)),
    "d_edge_radius": ("mm", (0.0, 20.0)),
}


def _p(name: str) -> dict:
    return {"type": "param", "name": name}


def _bin(op: str, lhs: dict, rhs: dict) -> dict:
    return {"type": "binop", "op": op, "lhs": lhs, "rhs": rhs}


def _half(name: str) -> dict:
    return _bin("/", _p(name), {"type": "num", "value": 2.0})


#: The derived params the tree reads, each an EXPRESSION of the declared ones,
#: shipped `free=False`. Written as expressions, not values: a derived param
#: shipped as a plain number keeps the value it was built with when a declared
#: param moves (the hexafoil bug), while an expression is worked out again by
#: whatever reads the `.sdm` (the evaluator, a shader, the validity audit).
#: name -> (unit, expression, why it is there)
DERIVED = {
    "half_length": ("mm", _half("length"), "Half the length: round_box takes half-extents."),
    "half_width": ("mm", _half("width"), "Half the width: round_box takes half-extents."),
    "half_height": (
        "mm",
        _half("height"),
        "Half the height: round_box takes half-extents, and the block stands on z = 0.",
    ),
    "half_min_side": (
        "mm",
        _bin("min", _p("half_length"), _bin("min", _p("half_width"), _p("half_height"))),
        "Half the smallest side: the most the edge radius can take.",
    ),
}

#: The manifest at the repo's root. Its `doc` for each declared param is the reason the `.sdm`
#: records for it (`metadata.sources.params`), so the design's validity audit can say why each
#: param is there without a second copy of the words. A package used without its repo records
#: reasons for its derived params only.
MANIFEST = Path(__file__).resolve().parents[3] / "cem.toml"

#: The design rules, recorded in the `.sdm` so that whatever changes a param
#: without running this CEM (a viewer's fast set) can check them and refuse a
#: value that breaks one. `validate()` keeps the same rules for a build; a rule
#: only `validate()` knows is invisible to the `.sdm`, and a value set straight
#: into the document could break it with nothing saying so.
CONSTRAINTS = [
    Constraint(
        name="edge_radius_below_half_smallest_side",
        expr=_bin("-", _p("edge_radius"), _p("half_min_side")),
        op="<",
        rhs=0.0,
    ),
]


def _params_block(p: WidgetParameters) -> dict:
    """`.sdm` params: the declared ones, free, then the derived ones as
    expressions. Names lose the type prefix: `cem.toml` records that mapping
    under `emits`, so a consumer can join the two without guessing."""
    values = {f.split("_", 1)[1]: float(getattr(p, f)) for f in PARAM_FIELDS}
    declared = {
        f.split("_", 1)[1]: Param(
            name=f.split("_", 1)[1],
            value=values[f.split("_", 1)[1]],
            free=True,
            bounds=bounds,
            unit=unit,
        )
        for f, (unit, bounds) in PARAM_FIELDS.items()
    }
    derived = {}
    for name, (unit, expr, _) in DERIVED.items():  # in order: each may read the ones before it
        values[name] = _evaluate(expr, values)
        derived[name] = Param(name=name, value=values[name], unit=unit, expr=expr)
    return declared | derived


_OPS: dict[str, Callable[[float, float], float]] = {
    "+": lambda a, b: a + b,
    "-": lambda a, b: a - b,
    "*": lambda a, b: a * b,
    "/": lambda a, b: a / b,
    "min": min,
    "max": max,
}


def _evaluate(expr: dict, values: dict[str, float]) -> float:
    """A derived param's value from its own expression, so the value shipped and the expression
    shipped cannot disagree."""
    if expr["type"] == "num":
        return float(expr["value"])
    if expr["type"] == "param":
        return values[expr["name"]]
    return _OPS[expr["op"]](_evaluate(expr["lhs"], values), _evaluate(expr["rhs"], values))


def _sources() -> dict[str, dict[str, str]]:
    """Why each param is there, as `metadata.sources.params` records it."""
    try:
        manifest = tomllib.loads(MANIFEST.read_text(encoding="utf-8"))["cem"]["params"]
    except (OSError, KeyError, ValueError):
        manifest = {}
    out = {
        f.split("_", 1)[1]: {"kind": "design", "note": str(manifest[f]["doc"])}
        for f in PARAM_FIELDS
        if isinstance(manifest.get(f), dict) and manifest[f].get("doc")
    }
    return out | {name: {"kind": "derived", "note": why} for name, (_, _, why) in DERIVED.items()}


def _live_envelope(p: WidgetParameters) -> list[list[float]]:
    """The box the part can grow to while a viewer moves its live params without running this CEM:
    the block at every declared extent's upper bound, and never smaller than the block as built.
    A renderer clips its rays to the part's box, so with only `bbox` a block set longer than it
    was built is cut off at the old size until the next build."""
    lo, hi = p.bbox()
    top = {f: bounds[1] for f, (_, bounds) in PARAM_FIELDS.items()}
    big_lo, big_hi = dataclasses.replace(
        p, d_length=top["d_length"], d_width=top["d_width"], d_height=top["d_height"]
    ).bbox()
    return [
        [min(a, b) for a, b in zip(lo, big_lo, strict=True)],
        [max(a, b) for a, b in zip(hi, big_hi, strict=True)],
    ]


def build_widget_part(params: WidgetParameters | None = None, *, name: str = "widget") -> Part:
    """Build the block as a single-material `Part`.

    Validates FIRST and raises on failure. A CEM that emits geometry from
    invalid parameters produces a plausible-looking part that violates its own
    design rules, and nothing downstream can tell.
    """
    params = params or WidgetParameters()
    errors = params.validate()
    if errors:
        raise ValueError("invalid widget parameters:\n  " + "\n  ".join(errors))

    lo, hi = params.bbox()
    return Part(
        name=name,
        params=_params_block(params),
        constraints=list(CONSTRAINTS),
        materials=[
            MaterialRegion(
                material_id=MATERIAL_ID,
                name=MATERIAL_NAME,
                sdf_tree=body_tree(),
            )
        ],
        metadata={
            "bbox": [lo, hi],
            "live_envelope_bbox": _live_envelope(params),
            "sources": {"params": _sources()},
            "units": "mm",
        },
    )
