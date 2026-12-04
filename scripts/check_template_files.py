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
import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LISTING = "template-files.toml"
#: The package name the template's own tree uses where the listing says `@PKG@`.
TEMPLATE_PKG = "widget_sdf"
UPGRADE_FRAGMENT = ".upgrade.md"

#: The only places an upgrade may write, as the CEM import library enforces them: a template's own
#: `scripts/` files and the CEM package's `sdm/` folder. Not `.github/`, `.claude/`, `CLAUDE.md`,
#: `AGENTS.md` or `.mcp.json`: those change what runs with a repository's secrets or what its agent
#: obeys, so no upgrade may carry them.
_PART = r"[A-Za-z0-9_][A-Za-z0-9_.-]*"
ALLOWED = re.compile(rf"(scripts/{_PART}|src/@PKG@/sdm/{_PART})\Z")
RESERVED = {
    "con",
    "prn",
    "aux",
    "nul",
    *(f"com{i}" for i in range(1, 10)),
    *(f"lpt{i}" for i in range(1, 10)),
}


def entries(text: str | None) -> dict[str, dict[str, str]]:
    """`{path in this tree: entry}` for a listing, with `@PKG@` filled in; none without one."""
    if text is None:
        return {}
    found = tomllib.loads(text).get("file", [])
    return {e["path"].replace("@PKG@", TEMPLATE_PKG): e for e in found}


def _writable(path: object) -> bool:
    if not isinstance(path, str) or not ALLOWED.match(path):
        return False
    parts = path.split("/")
    return not (
        ".." in parts
        or any(p.split(".", 1)[0].lower() in RESERVED or p.endswith((".", " ")) for p in parts)
    )


def syntax_problems(text: str) -> list[str]:
    """What the CEM import library would refuse in this listing, whatever the base: invalid TOML,
    an entry that is not a table, a policy other than managed/seed-once, a path or a `renamed_from`
    outside the places an upgrade may write, and a path listed twice. The library's own parser
    refuses exactly these, so a listing that passes here cannot make every update fail."""
    try:
        raw = tomllib.loads(text).get("file", [])
    except tomllib.TOMLDecodeError as exc:
        return [f"{LISTING} is not valid TOML: {exc}"]
    if not isinstance(raw, list):
        return [f"{LISTING}: `file` must be a list of tables"]
    found: list[str] = []
    seen: set[object] = set()
    for i, item in enumerate(raw, 1):
        if not isinstance(item, dict):
            found.append(f"{LISTING} entry {i}: not a table")
            continue
        path, old = item.get("path"), item.get("renamed_from")
        if item.get("policy") not in ("managed", "seed-once"):
            found.append(f"{LISTING} entry {i}: policy must be managed or seed-once")
        if not _writable(path):
            found.append(f"{LISTING} entry {i}: {path!r} is not a file an upgrade may write")
        if old is not None and not _writable(old):
            found.append(
                f"{LISTING} entry {i}: renamed_from {old!r} is not a file an upgrade may write"
            )
        if path in seen:
            found.append(f"{LISTING}: {path!r} is listed twice")
        seen.add(path)
    return found


def listing_problems(base: dict[str, dict[str, str]], head: dict[str, dict[str, str]]) -> list[str]:
    """What is wrong with the listing change from `base` to `head`.

    An entry's `renamed_from` stays in the listing for good, so the rule that it moves a file the
    previous listing held under the same policy is applied only to an entry that is new or whose
    policy or `renamed_from` changed; an unchanged one was checked when it was added. Every entry,
    changed or not, may not rename itself or another entry of this listing."""
    found: list[str] = []
    previous = {(e["path"].replace(TEMPLATE_PKG, "@PKG@"), e.get("policy")) for e in base.values()}
    paths = {e["path"] for e in head.values()}
    for key, entry in head.items():
        path = entry["path"]
        if not _writable(path):
            found.append(
                f"{path}: an upgrade may only write scripts/<file> and src/@PKG@/sdm/<file>"
            )
        old = entry.get("renamed_from")
        if old is None:
            continue
        before = base.get(key)
        unchanged = (
            before is not None
            and before.get("renamed_from") == old
            and before.get("policy") == entry.get("policy")
        )
        if old == path or old in paths:
            found.append(
                f"{path}: renamed_from {old!r} names this entry or another one of the listing"
            )
        elif not unchanged and (old, entry.get("policy")) not in previous:
            found.append(
                f"{path}: renamed_from {old!r} is not a file the last listing held, "
                "with the same policy"
            )
    return found


def problems(
    base: dict[str, dict[str, str]],
    head: dict[str, dict[str, str]],
    changes: list[tuple[str, str, str | None]],
    fragments: list[str],
) -> list[str]:
    """What is wrong with `changes`: `(status, path, new path)` for each rename (`R`) or delete
    (`D`) in the diff, against the listing before and after and the fragments the change adds."""
    found: list[str] = listing_problems(base, head)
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


def git(root: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True, check=True, timeout=120
    )
    return done.stdout


def show(root: Path, ref: str, path: str) -> str | None:
    done = subprocess.run(
        ["git", "-C", str(root), "show", f"{ref}:{path}"], capture_output=True, text=True
    )
    return done.stdout if done.returncode == 0 else None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument(
        "--base",
        default=os.environ.get("BASE_REF", ""),
        help="the ref the change is compared with (default: $BASE_REF)",
    )
    ap.add_argument("--root", default=str(ROOT), help="the checkout to check")
    args = ap.parse_args(argv)
    root = Path(args.root).resolve()
    if not args.base:
        print("no base ref: nothing to compare")
        return 0
    base = git(root, "merge-base", args.base, "HEAD").strip()
    changes: list[tuple[str, str, str | None]] = []
    fragments: list[str] = []
    for line in git(root, "diff", "--name-status", "-M", f"{base}...HEAD").splitlines():
        status, *paths = line.split("\t")
        if status.startswith("R"):
            changes.append(("R", paths[0], paths[1]))
        elif status == "D":
            changes.append(("D", paths[0], None))
        if status in ("A", "M") or status.startswith("R"):
            fragments.append(paths[-1])
    head_text = show(root, "HEAD", LISTING)
    broken = syntax_problems(head_text) if head_text is not None else []
    for line in broken:
        print(f"error: {line}", file=sys.stderr)
    if broken:
        return 1
    before, after = entries(show(root, base, LISTING)), entries(head_text)
    wrong = problems(before, after, changes, fragments)
    for line in wrong:
        print(f"error: {line}", file=sys.stderr)
    return 1 if wrong else 0


if __name__ == "__main__":
    raise SystemExit(main())
