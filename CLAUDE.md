# CLAUDE.md

Guidance for agent sessions working in a CEM scaffolded from this template.

## Code standard

Follow [STYLE.md](STYLE.md) at the repo root for all code, comments, tests,
and docs. It is the org standard and wins over habit. Pull request
descriptions follow
[.github/PULL_REQUEST_TEMPLATE.md](.github/PULL_REQUEST_TEMPLATE.md).

Two standards, and they answer different questions. `STYLE.md` governs **how**
to write: naming, docstrings, typing, tests, and the writing rules, including
no em dashes. The docs hub's
[documentation standard](https://github.com/EmergentMatter/emergent-matter-sdm/blob/main/docs/documentation-standard.md)
governs **where** a piece of documentation belongs, and what should not be
written down at all: no manual file indexes, no counts, no plans, no history
inside a document, and no explanation kept in two places. Check both before
adding a doc, a section, or a comment that explains something rather than
does it. When in doubt, check the standard before inventing a pattern.

That second one earns its keep here more than in most repos. This template is
copied into every new CEM, so a paragraph that goes stale here goes stale in
every one of them, and nothing fails when it does.

Read [docs/building-a-cem.md](docs/building-a-cem.md) first: it is the rules,
and this file is the working practice on top of them.

Some files here are delivered by the shared
[`actions`](https://github.com/EmergentMatter/actions) templates and kept
current by its sync tooling: `LICENSE`, `NOTICE`, `STYLE.md`,
`CONTRIBUTING.md`, `SECURITY.md`, `SUPPORT.md`, `CODE_OF_CONDUCT.md`,
`ruff-base.toml`, `scripts/changeset.py`, and most of `.github/`. Never edit
one here, not even for a typo: a local change is indistinguishable from
staleness to a three-way sync, which has to arbitrate the difference. Change
the template instead.

## Building a part

Every part in this repo is built through the CEM.

- Every dimension a person may want to change is a parameter: a field on
  `WidgetParameters` in `src/widget_sdf/parameters.py` and a matching
  `[cem.params.<name>]` entry in `cem.toml`. A number that appears only inside
  a tree builder is not adjustable, and the viewer shows no parameters for it.
- The part lives in this project's own package, the only directory under
  `src/`: `src/widget_sdf/`. Edit the parameters and the tree builders under
  `src/widget_sdf/sdm/`. Never create a second package under `src/`, and never
  write a build script beside them: the build command and Regenerate both use
  this package.
- Build with the package's CLI, into `output/`:
  `uv run python -m widget_sdf.sdm.cli --out output/part.sdm --set <name>=<value>`.
  Use the module form, not the `widget-build` console script: the module runs
  wherever the package is importable, and the script exists only after a local
  `uv sync`, so it is missing in a workspace that shares one environment.
- If `uv` is not on the machine, the dependencies are already installed. Run
  the same CLI directly:
  `PYTHONPATH=src python -m widget_sdf.sdm.cli --out output/part.sdm --set <name>=<value>`
  (drop the `PYTHONPATH=src` prefix where the environment already sets it).
  Never install or upgrade the project's Python dependencies, and never fetch
  `uv`: no `pip install`. When the person asks for a program, such as
  Blender, install it outside the project folder.
- Where there is no `uv`, the work is saved for you each turn: do not run
  `git add`, `git commit` or `git config`. On a local machine, commit only when
  asked.
- `sdm-sidecar` and the viewer are never needed to build or test: the package
  CLI and pytest are the whole loop.
- Every parameter a person may change ships in the `.sdm` with `free=True`
  (see `PARAM_FIELDS` in `src/widget_sdf/sdm/assembly.py`), or the Scene panel
  shows nothing for it. Only a param `cem.toml` gives the role `tool` or
  `derived`, or no role, may ship fixed.
- After a build, open the part with the `open_part` MCP tool where that tool is
  available, so the person sees it; otherwise tell them its path,
  `output/part.sdm`, and to open that file.
- Never write a `.sdm` by hand or from a script of your own, and never build
  geometry in a standalone script or notebook with fixed values. Only the
  package's CLI makes a `.sdm`. If a build fails, stop and report the failure
  with its output.
- After a change, run the fast tests, `uv run pytest -m "not slow"`
  (`python -m pytest -m "not slow"` where there is no `uv`). In a workspace the
  engine runs them on every rebuild and the full suite when your turn ends:
  read the `tests` field of the `rebuild` result and do not run pytest
  yourself. A new parameter follows the checklist under "Adding a parameter"
  below.

## What a CEM is, and what it is not

A **computational engineering model** (CEM) turns **parameters into
geometry**. It owns the design: the numbers, the relationships between them,
and the rules about what combinations are valid. See the
[glossary](https://github.com/EmergentMatter/emergent-matter-sdm/blob/main/docs/glossary.md)
for this and every other ecosystem term, and
[concepts](https://github.com/EmergentMatter/emergent-matter-sdm/blob/main/docs/concepts.md)
for where a CEM sits in the wider pipeline.

It is **not** a renderer, a mesher, a solver, or an optimizer. Those consume a
CEM's output. If you are about to add one here, you are in the wrong repo:
`sdm-core` evaluates and emits, the SDM web viewer renders, the MCP server exposes the
geometry to an agent.

## The order of operations, and why it is not negotiable

1. `parameters.py`: declare, derive, validate
2. `cem.toml`: declare the same surface, machine-readably
3. `sdm/trees_*.py`: parameters to **signed distance field** (SDF) trees
4. `tests/test_build.py`: evaluate the field at points you can check by hand

Doing 3 before 1 produces geometry with the numbers inline, and then the
parameters get "extracted" later by reading the tree: at which point the
derived relationships are already lost, because a tree records `9.0`, not
`min(length, width, height) / 2`.

## Never store a derived value

`d_half_min_side` is `@property`. So is anything computed from declared fields.

The "Derived values are `@property`. Never a field." section of
[docs/building-a-cem.md](docs/building-a-cem.md) has the full story, the
hexafoil bug; the rule it forces is: **a wrong CEM does not crash, it
produces a plausible part**, because nothing errors when a derived value
quietly disagrees with the inputs it's supposed to track.

Two tests hold the line, and both matter:
`test_derived_values_are_not_declared_as_params` (not in `cem.toml`, not a free
param in the `.sdm`; one the tree reads ships as an expression in `DERIVED`) and
the manifest/dataclass drift checks in `test_manifest.py`.

## Verify by evaluating, never by validating

`verify()` returning `schema_ok: True` means the JSON is shaped right. It
says nothing about whether the geometry is what you meant. Every trap in
[`docs/traps.md`](docs/traps.md) validated cleanly while writing this
template.

So: after any change to a tree builder, **evaluate the field** at points whose
sign you know. `tests/test_build.py` is the pattern. It is cheap (JAX traces
once per module) and it is the only thing that distinguishes "it built" from
"it built the right thing".

## Adding a parameter: the full checklist

`examples/bushing_sdf/` is a full worked CEM to copy from, with an annotated
`cem.toml`.

Miss any step and the failure is silent:

1. Field on the dataclass, prefixed by type (`d_` float, `n_` int, `b_` bool,
   `s_` str, `a_` array), with a docstring.
2. `[cem.params.<name>]` in `cem.toml`: type matching the prefix, default
   matching the field, `unit`, `role`, bounds if they are real.
3. `PARAM_FIELDS` in `sdm/assembly.py` **if** it should ship in the `.sdm`,
   with a unit from sdm-core's schema enum (`mm`, `count`, `rad`, `deg`,
   `ratio`, `N`, `MPa`, ...). An empty string is REFUSED, and the error reads
   as an unrelated validation dump.
4. A rule in `validate()` if any combination involving it is invalid, plus a
   `[[cem.constraints]]` entry with a `why` and a `Constraint` in
   `CONSTRAINTS` in `sdm/assembly.py`, so the `.sdm` records it too.
5. Read it in the tree as `ref("<emitted name>")`, or through a derived param in
   `DERIVED`, never as its value: see "Every number a param decides is a `$ref`
   in the tree" in [docs/building-a-cem.md](docs/building-a-cem.md).
6. A field assertion in `test_build.py` if it changes the shape.

`test_manifest.py` catches 1-vs-2 in both directions. Nothing catches a missing
step 4 except you.

## Units

The `.sdm` is millimetres. `parameters.py` should be too, and say so in every
docstring. `d_` means *float*, not *millimetre*: angles are `d_` as well,
which is why `PARAM_FIELDS` carries an explicit unit per field instead of
inferring one from the prefix.

## Tests

```bash
uv run pytest -m "not slow"   # the fast set, seconds
uv run pytest                 # everything, before a pull request
```

Without `uv`: `python -m pytest`. The tests that build a document or run a
script (`test_cli.py`, `test_check_contract.py`, `test_rename_checklist.py` and the example tests) are
marked `@pytest.mark.slow`; mark a test you add the same way when it takes
more than a second. The CLI tests share one built document (the `built`
fixture): build again only when the test needs different values.

No visible windows, no GPU, no network. A CEM's tests should run in under a
second plus the JAX import.

## This repository's own additions

A CEM scaffolded from this template may add instructions of its own under
this heading, after the template's text, so that the template's text stays as
it was scaffolded and a comparison with the template sees only what this
repository added. Keep each addition short and point to the file that holds
its detail.

An addition that depends on how a workspace is set up (a memory store several
repositories share and its recovery reading, say) applies only where that
workspace has adopted the arrangement in its own authoritative instructions:
state the condition in the addition itself. Using this template, or installing
a diagnostic tool, adopts no such arrangement.
