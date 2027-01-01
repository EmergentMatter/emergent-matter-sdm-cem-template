# Changelog

<!-- towncrier release notes start -->

## 1.2.0 (2027-01-01)

### Minor

- The template lists the files an upgrade merges into a CEM in `template-files.toml`, with a policy for each and a `renamed_from` for a file that moved. Release notes gain an "Upgrade notes" section, written as `changelog.d/<name>.upgrade.md` fragments, and a check fails a pull request that moves or deletes a managed file without one.

### Patch

- An agent asked for a program, such as Blender, now installs it outside the project folder instead of refusing. `CLAUDE.md` still forbids installing the project's own Python dependencies and fetching `uv`.
- CLAUDE.md now closes with a section where a CEM made from this template adds its own instructions after the template's text, and says that an addition depending on how a workspace is set up applies only where that workspace has adopted it.

## 1.1.5 (2026-12-01)

### Patch

- The contract and CLI tests pick a design param from `cem.toml` instead of naming the example's `length`, so they hold for a CEM whose parameters differ. `tests/manifest_checks.py` gains `design_param`.

## 1.1.4 (2026-11-30)

### Patch

- New projects lock sdm-core 1.4.0 (was 1.0.0): saving a deeply nested part with numpy values takes well under a second instead of tens of seconds, and schema validation uses the compiled jsonschema-rs validator.
- Tests that build a document or run a script are marked slow, so `pytest -m "not slow"` is a quick set; the CLI tests share one built document. CLAUDE.md says to run the fast set, and to read the engine's test result in a workspace.

## 1.1.3 (2026-11-22)

### Patch

- The recorded generator and `scripts/check_contract.py` now run `uv run python -m <module>.sdm.cli` instead of the `<name>-build` console script, so a renamed project builds and passes the contract check in a workspace that has the package on its import path but no installed script. `cli.py`, `harness.py` and `check_contract.py` move together; the check still accepts the older script-form record, and the harness maps an older script name to its module.

## 1.1.2 (2026-11-04)

### Patch

- The starter part and the bushing example now emit their declared params with `free=True`, so the viewer's Scene panel shows a control for each; before, every project made from the template opened with an empty Scene. `scripts/check_contract.py` now fails on a param that is not free, and `CLAUDE.md` tells the agent to ship changeable params free and to open the built part. (params-ship-free)

## 1.1.1 (2026-11-04)

### Patch

- `CLAUDE.md` now tells the coding agent how to work where there is no `uv` and no network: run the package CLI and `pytest` directly and install nothing; build only in this project's own package, never a second one; never write a `.sdm` by hand; report a failed build with its output; and leave `git add`, `git commit` and `git config` to the environment when it saves the work. (agent-guidance-hosted)

## 1.1.0 (2026-11-03)

### Minor

- The template's own part is now a rounded block (`d_length`, `d_width`, `d_height`, `d_edge_radius`) instead of a flanged bushing, so a new project opens on a neutral shape. The bushing moved to `examples/bushing_sdf/` with its own annotated `cem.toml` and tests, and `scripts/rename.py` replaces `README.md` with a short project README. (neutral-starter-part)

### Patch

- `scripts/rename.py` now computes every rewrite and runs every check before writing anything, so a bad `[project].name` or `ci.yml` `package-name:` stops it with the tree untouched instead of leaving a half-renamed copy. (rename-all-or-nothing)
- The README's steps and rules moved to `docs/building-a-cem.md`, which survives `scripts/rename.py`, so `CLAUDE.md` and the generated README point at it. The rename now removes an example whose package name it would collide with, refuses names with a leading, trailing or doubled underscore, keeps a CRLF README's line endings, and prints the next steps. Manifest checks moved to `tests/manifest_checks.py` so the CEM's own `test_manifest.py` no longer depends on the examples. (rename-keeps-the-docs)
- `scripts/rename.py` now also renames the dataclass and part builder, sets `cem.toml`'s `[cem].name` and the CLI's default `--name` to `<thing>`, and takes `--offline` (no network, no `uv`; the lockfile is rewritten as text). `CLAUDE.md` tells the coding agent to build parts through the CEM's parameters and CLI. (rename-project-identity)
- Two rename tests no longer spell out the template's own version; they read it from `pyproject.toml`, so a release that bumps the version no longer breaks them. (rename-tests-read-the-version)
- A .sdm built inside the repo no longer records absolute paths in its generator, so it re-emits on any machine; one built outside the repo records the absolute project root and warns.
- `scripts/rename.py` now renames the root package in `uv.lock`, so a CEM made from the template passes `uv sync --locked` in its first CI run.

## 1.0.0 (2026-10-03)

### Major

- Open Source Launch
