#!/usr/bin/env python3
"""Fail a change that moves or removes a managed file without telling the CEMs that have it.

    python3 scripts/check_template_files.py --base origin/main

`template-files.toml` lists the files an upgrade merges into a CEM. When a change renames one, the
new path needs a `renamed_from` entry, so an upgrade can move the CEM's copy, and an `upgrade`
fragment in `changelog.d/`, so the release notes say it moved. A managed file that is deleted needs
the fragment too. Standard library only; it runs in CI on pull requests and exits 0 when there is
no base to compare with.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LISTING = "template-files.toml"
#: The package name the template's own tree uses where the listing says `@PKG@`.
TEMPLATE_PKG = "widget_sdf"
UPGRADE_FRAGMENT = ".upgrade.md"


def entries(text: str | None) -> dict[str, dict[str, str]]:
    """`{path in this tree: entry}` for a listing, with `@PKG@` filled in; none without one."""
    if text is None:
        return {}
    found = tomllib.loads(text).get("file", [])
    return {e["path"].replace("@PKG@", TEMPLATE_PKG): e for e in found}


def problems(
    base: dict[str, dict[str, str]],
    head: dict[str, dict[str, str]],
    changes: list[tuple[str, str, str | None]],
    fragments: list[str],
) -> list[str]:
    """What is wrong with `changes`: `(status, path, new path)` for each rename (`R`) or delete
    (`D`) in the diff, against the listing before and after and the fragments the change adds."""
    found: list[str] = []
    has_note = any(f.endswith(UPGRADE_FRAGMENT) for f in fragments)
    for status, old, new in changes:
        if old not in base or base[old].get("policy") != "managed":
            continue
        if status == "R":
            assert new is not None
            if head.get(new, {}).get("renamed_from", "").replace("@PKG@", TEMPLATE_PKG) != old:
                found.append(
                    f'{old} moved to {new}: add `renamed_from = "{old}"` to the entry for {new} '
                    f"in {LISTING}"
                )
        if not has_note:
            what = f"moved to {new}" if status == "R" else "was deleted"
            found.append(
                f"{old} {what}: add a changelog.d/<name>{UPGRADE_FRAGMENT} fragment that says what "
                "a CEM has to do about it"
            )
    return found


def git(*args: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(ROOT), *args], capture_output=True, text=True, check=True, timeout=120
    )
    return done.stdout


def show(ref: str, path: str) -> str | None:
    done = subprocess.run(
        ["git", "-C", str(ROOT), "show", f"{ref}:{path}"], capture_output=True, text=True
    )
    return done.stdout if done.returncode == 0 else None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--base", default="", help="the ref the change is compared with")
    args = ap.parse_args(argv)
    if not args.base:
        print("no base ref: nothing to compare")
        return 0
    base = git("merge-base", args.base, "HEAD").strip()
    changes: list[tuple[str, str, str | None]] = []
    fragments: list[str] = []
    for line in git("diff", "--name-status", "-M", f"{base}...HEAD").splitlines():
        status, *paths = line.split("\t")
        if status.startswith("R"):
            changes.append(("R", paths[0], paths[1]))
        elif status == "D":
            changes.append(("D", paths[0], None))
        if status in ("A", "M") or status.startswith("R"):
            fragments.append(paths[-1])
    before, after = entries(show(base, LISTING)), entries(show("HEAD", LISTING))
    wrong = problems(before, after, changes, fragments)
    for line in wrong:
        print(f"error: {line}", file=sys.stderr)
    return 1 if wrong else 0


if __name__ == "__main__":
    raise SystemExit(main())
