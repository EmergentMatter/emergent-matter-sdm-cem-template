"""`template-files.toml` names real files, and the check that guards it can fail."""

from __future__ import annotations

import importlib.util
import tomllib
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _checker() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "check_template_files", ROOT / "scripts" / "check_template_files.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


checker = _checker()
FILES = tomllib.loads((ROOT / "template-files.toml").read_text(encoding="utf-8"))["file"]


@pytest.mark.parametrize("entry", FILES, ids=lambda e: e["path"])
def test_every_listed_file_exists(entry: dict[str, str]) -> None:
    assert (ROOT / entry["path"].replace("@PKG@", checker.TEMPLATE_PKG)).is_file()
    assert entry["policy"] in {"managed", "seed-once"}


def test_a_listed_path_is_relative_and_stays_inside_the_repository() -> None:
    for entry in FILES:
        path = Path(entry["path"])
        assert not path.is_absolute()
        assert ".." not in path.parts


BASE = {"scripts/a.py": {"path": "scripts/a.py", "policy": "managed"}}
MOVED = [("R", "scripts/a.py", "scripts/b.py")]
HEAD = {
    "scripts/b.py": {"path": "scripts/b.py", "policy": "managed", "renamed_from": "scripts/a.py"}
}


def test_a_move_with_its_entry_and_its_note_passes() -> None:
    assert checker.problems(BASE, HEAD, MOVED, ["changelog.d/+x.upgrade.md"]) == []


def test_a_move_without_a_renamed_from_entry_fails() -> None:
    no_entry = {"scripts/b.py": {"path": "scripts/b.py", "policy": "managed"}}
    found = checker.problems(BASE, no_entry, MOVED, ["changelog.d/+x.upgrade.md"])
    assert len(found) == 1 and "renamed_from" in found[0]


def test_a_move_without_an_upgrade_note_fails() -> None:
    found = checker.problems(BASE, HEAD, MOVED, ["changelog.d/+x.minor.md"])
    assert len(found) == 1 and "upgrade" in found[0]


def test_deleting_a_managed_file_needs_the_note_but_no_entry() -> None:
    assert checker.problems(BASE, {}, [("D", "scripts/a.py", None)], []) != []
    assert checker.problems(BASE, {}, [("D", "scripts/a.py", None)], ["+x.upgrade.md"]) == []


def test_moving_a_file_the_listing_does_not_own_is_not_checked() -> None:
    assert checker.problems(BASE, HEAD, [("R", "docs/a.md", "docs/b.md")], []) == []
    seed = {"scripts/a.py": {"path": "scripts/a.py", "policy": "seed-once"}}
    assert checker.problems(seed, HEAD, MOVED, []) == []
