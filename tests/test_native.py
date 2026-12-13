"""The built part changes with its params without running this CEM again.

A viewer edits a design by writing a new value into the `.sdm` and drawing it from the shader's
uniforms; it runs the CEM only for what the document cannot express. That works only when every
number a param decides is in the tree as a `$ref` (or a derived param's expression), and the
design rules are in the document, where whatever sets a value can check them. These tests hold the
template to that, so a CEM copied from it starts out editable that way.
"""

from __future__ import annotations

import copy
from typing import Any

import pytest

from widget_sdf.parameters import WidgetParameters
from widget_sdf.sdm.assembly import CONSTRAINTS, DERIVED, PARAM_FIELDS, build_widget_part


@pytest.fixture(scope="module")
def part():
    return build_widget_part()


def _walk(node: Any):
    if isinstance(node, dict):
        yield node
        for v in node.values():
            yield from _walk(v)
    elif isinstance(node, list):
        for v in node:
            yield from _walk(v)


def _refs(tree: Any) -> set[str]:
    return {n["$ref"] for n in _walk(tree) if "$ref" in n}


def _numbers(node: Any) -> list[float]:
    if isinstance(node, bool):
        return []
    if isinstance(node, int | float):
        return [float(node)]
    if isinstance(node, dict):
        return [x for k, v in node.items() if k not in ("type", "op", "kind") for x in _numbers(v)]
    if isinstance(node, list):
        return [x for v in node for x in _numbers(v)]
    return []


def _reached(part, names: set[str]) -> set[str]:
    """`names` and every param a derived one among them is worked out from."""
    out = set(names)
    while True:
        more = {
            n["name"]
            for name in out
            if name in DERIVED
            for n in _walk(part.params[name].expr)
            if n.get("type") == "param"
        }
        if more <= out:
            return out
        out |= more


def test_every_declared_param_reaches_the_tree(part) -> None:
    reached = _reached(part, _refs(part.materials[0].sdf_tree))
    declared = {f.split("_", 1)[1] for f in PARAM_FIELDS}
    assert declared <= reached


def test_the_tree_holds_no_number_a_param_decides(part) -> None:
    """A number in the tree is a value baked in: a viewer cannot change it without a build."""
    assert set(_numbers(part.materials[0].sdf_tree)) <= {0.0}


def test_a_value_set_in_the_document_moves_the_field_without_a_build(part) -> None:
    import jax.numpy as jnp
    from software_defined_matter.sdf.compile import make_sdf_closure

    def at(p, x: float) -> float:
        fn = make_sdf_closure(p.materials[0].sdf_tree, p)
        return float(fn(jnp.asarray([[x, 0.0, 10.0]]), None)[0])

    longer = copy.deepcopy(part)
    longer.params["length"].value = 2 * part.params["length"].value  # half_length left as built
    x = 0.75 * part.params["length"].value
    assert at(part, x) > 0.0
    assert at(longer, x) < 0.0


def test_every_param_ships_with_why_it_is_there(part) -> None:
    sources = part.metadata["sources"]["params"]
    assert sorted(sources) == sorted(part.params)
    assert all(s["note"] for s in sources.values())


def test_each_derived_value_ships_as_the_dataclass_works_it_out(part) -> None:
    assert part.params["half_min_side"].value == WidgetParameters().d_half_min_side


def test_the_design_rules_are_in_the_document_as_the_manifest_names_them(part) -> None:
    import tomllib
    from pathlib import Path

    manifest = tomllib.loads((Path(__file__).parent.parent / "cem.toml").read_text())
    declared = [c["name"] for c in manifest["cem"].get("constraints", [])]
    assert [c.name for c in part.constraints] == [c.name for c in CONSTRAINTS] == declared
    named = {n["name"] for c in part.constraints for n in _walk(c.expr) if n.get("type") == "param"}
    assert named <= set(part.params)


def test_the_live_envelope_holds_the_block_at_every_declared_extent(part) -> None:
    (lo, hi), top = (
        part.metadata["live_envelope_bbox"],
        {f: b[1] for f, (_, b) in PARAM_FIELDS.items()},
    )
    assert hi[0] - lo[0] >= top["d_length"] and hi[1] - lo[1] >= top["d_width"]
    assert hi[2] >= top["d_height"] and lo[2] <= 0.0
