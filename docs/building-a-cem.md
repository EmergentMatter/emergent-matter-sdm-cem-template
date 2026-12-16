# Building a CEM

What to change after `scripts/rename.py`, in what order, and the rules a CEM
follows. [`traps.md`](traps.md) lists the mistakes this stack lets you make
that still build and validate; [`CLAUDE.md`](../CLAUDE.md) is the working
practice on top of both.

## What to change, in order

1. **Wire up release control for your CEM.** `.github/workflows/version.yml`
   needs no repo secret: `emergent-matter-sdm-core` resolves from the org's
   package index, not a private-sibling checkout. Adjust
   `.github/CODEOWNERS` if this CEM has different owners than the
   template's default.
2. **Rewrite `parameters.py`.** This is the design. Declared fields, derived
   `@property`, and `validate()`: see the rules below.
3. **Rewrite `sdm/trees_*.py`.** One function per feature.
4. **Update `cem.toml`** to match. `tests/test_manifest.py` fails until it does,
   in both directions.
5. **Rewrite `tests/test_build.py`'s field assertions** for your geometry. Keep
   the *style*: points whose answers you know by hand.

## The rules a CEM follows

### Derived values are `@property`. Never a field.

`d_half_min_side` is `min(d_length, d_width, d_height) / 2`. Write it down as a
field and it becomes a second source of truth that nothing keeps in sync:
which is exactly how a param edit produces geometry that violates the model
with nothing reporting a problem. This is not hypothetical: it is
the hexafoil bug,
where derived params were flattened into free params at authoring time and
the viewer faithfully rendered the inconsistent state.

Corollary, enforced by `test_derived_values_are_not_declared_as_params`: a
derived value must not ship in the `.sdm` as a free param either. One the tree
reads ships as a derived param with its expression (`DERIVED` in
`sdm/assembly.py`) and `free=False`, so whatever reads the `.sdm` works it out
again from the declared params. Declared params are the other half: they ship
with `free=True` and bounds, or the Scene has no control for them.

### `validate()` returns a list. It does not raise.

An optimizer or a coder agent should see every problem at once, not fix five
things in five round trips. `build_*_part()` is what raises.

### The interesting constraints are not bounds

Per-param bounds cannot express `d_edge_radius < d_half_min_side`, a limit
on a *derived* value. The bushing example adds an ordering like
`tube < bolt_circle < flange` and a floor on `d_flange_ligament` (which depends
on `n_bolt_holes`). Those go in
`validate()`, in `cem.toml`'s `[[cem.constraints]]` with a `why`, **and** in
the `.sdm` as a `Constraint` (`CONSTRAINTS` in `sdm/assembly.py`). A constraint
whose reason lives only in someone's head gets relaxed by the next person who
finds it inconvenient, and one only `validate()` knows is invisible to a
viewer that sets a value without running the CEM.

`test_every_declared_constraint_is_actually_enforced` is what stops the two
from drifting.

### Every number a param decides is a `$ref` in the tree

A tree slot holds `make_param_ref("length")`, or a derived param written as an
expression of declared ones (`half_length = length / 2`), never the param's
value. The viewer then draws a change by moving a shader uniform, and writes
the new value straight into the `.sdm` when the let go comes, without running
the CEM. A tree that holds `p.d_length / 2.0` changes only by a rebuild, and
the design's validity audit reports the param as reaching nothing.
`tests/test_native.py` holds the template to it, and where the engine is
installed (a workspace), `sdm-engine edits output/part.sdm` prints each free
param with what changing it takes: `set`, `builds` with the reasons, or
`reaches nothing`.

Two more things make a set without a build safe. The design rules are in the
`.sdm` (above), so the viewer checks them and builds instead of setting a
value that breaks one. And `metadata.live_envelope_bbox` is the box the part
can grow to while its live params move (the block at every declared extent's
upper bound), since a renderer clips its rays to the part's box.

A param the tree cannot read (a count that adds nodes, a value a solver turns
into a table) still changes by a rebuild: give it the role that says so.

### `cem.toml` is the machine-readable surface

Every param with its type, default, unit, coupling `role`, bounds, and the
name it `emits` as in the `.sdm`. It is read **without importing anything**:
`sdm-sidecar cem show` parses it and never resolves `entry_point`. Keep it
that way: the moment reading a manifest runs code, "list the CEMs I have"
becomes a supply-chain question.

What each `role` costs to change is documented once, in `cem.toml`'s own
header comment; this file doesn't repeat it.

### The CLI takes `--out` **and** `--set`, and the document says so

The viewer's `/reemit` contract requires both. A CEM with only `--set` fails
inside a subprocess, where the error is easy to lose entirely.

The document also **declares** them, as `metadata.generator.accepts`. A tool
cannot tell from the recorded argv which flags a CLI understands, and without
the declaration its only option is to write edited values into the `.sdm` and
hope the generator reads its own output. `harness.py` stamps the declaration
and `check_contract.py` fails without it.

`harness.py` stamps `metadata.generator` with the command that produced the
file, as `uv run --frozen python -m <module> ...` with a `cwd` relative to the `.sdm`, so
the file re-emits on any machine. Without it the `.sdm` can be rendered and never re-derived.
This describes a local machine, where `uv` is how the CEM runs. Where there is
no `uv` and the dependencies are already installed, run the package CLI with
`python -m`, as `CLAUDE.md` says; do not install `uv`.

**Read [`docs/traps.md`](docs/traps.md) before writing geometry.** It is the
list of mistakes this stack lets you make that produce a document that
builds, validates, and is wrong.
