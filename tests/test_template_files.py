"""`template-files.toml` names real files, and the check that guards it can fail."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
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
    seed_head = {"scripts/b.py": {**HEAD["scripts/b.py"], "policy": "seed-once"}}
    assert checker.problems(seed, seed_head, MOVED, []) == []


def test_the_real_listing_passes_its_own_rules() -> None:
    entries = checker.entries((ROOT / "template-files.toml").read_text(encoding="utf-8"))
    assert checker.listing_problems(entries, entries) == []


@pytest.mark.parametrize(
    "path",
    [".github/workflows/x.yml", "CLAUDE.md", "AGENTS.md", ".mcp.json", ".claude/a.json",
     "scripts/con.py", "scripts/a/b.py", "scripts/.git", "pyproject.toml"],
)  # fmt: skip
def test_a_listing_may_not_name_a_file_outside_the_allowed_places(path: str) -> None:
    head = {path: {"path": path, "policy": "managed"}}
    assert any("may only write" in p for p in checker.listing_problems({}, head))


def test_renamed_from_must_name_a_file_the_last_listing_held_with_the_same_policy() -> None:
    seed_old = {"scripts/a.py": {"path": "scripts/a.py", "policy": "seed-once"}}
    assert checker.listing_problems(seed_old, HEAD) != []  # managed entry, seed-once original
    assert checker.listing_problems({}, HEAD) != []  # not in the last listing at all
    assert checker.listing_problems(BASE, HEAD) == []


def test_renamed_from_may_not_name_another_entry_still_in_the_listing() -> None:
    base = {"scripts/a.py": {"path": "scripts/a.py", "policy": "managed"}}
    head = {
        "scripts/a.py": {"path": "scripts/a.py", "policy": "managed"},
        "scripts/b.py": {
            "path": "scripts/b.py",
            "policy": "managed",
            "renamed_from": "scripts/a.py",
        },
    }
    assert checker.listing_problems(base, head) != []


CASES_FILE = ROOT / "tests" / "listing_cases.json"
#: Change this with the fixture, in both repositories.
CASES_SHA256 = "055e5889c84435d5df1618f4d149313b53cb00019605a9fb93076c1cf1249963"


@pytest.mark.parametrize(
    "case", json.loads(CASES_FILE.read_text(encoding="utf-8")), ids=lambda c: c["name"]
)
def check_accepts(case: dict[str, object]) -> bool:
    """The listing as a change from the last of the earlier listings (the base branch's)."""
    history = [str(text) for text in case["history"]]  # type: ignore[attr-defined]
    text = str(case["listing"])
    base = checker.entries(history[-1]) if history else {}
    return (
        checker.syntax_problems(text) == []
        and checker.listing_problems(base, checker.entries(text)) == []
    )


@pytest.mark.parametrize(
    "case", json.loads(CASES_FILE.read_text(encoding="utf-8")), ids=lambda c: c["name"]
)
def test_the_check_gives_the_same_answer_as_the_import_library(case: dict[str, object]) -> None:
    assert check_accepts(case) is case["accept"]


def test_the_cases_are_the_ones_the_import_library_runs() -> None:
    assert hashlib.sha256(CASES_FILE.read_bytes()).hexdigest() == CASES_SHA256
    other = os.environ.get("SDM_ENGINE_CHECKOUT")
    if other:
        copy = Path(other) / "tests/cem_import/listing_cases.json"
        assert copy.read_bytes() == CASES_FILE.read_bytes()


def test_the_real_listing_has_no_syntax_problems() -> None:
    assert checker.syntax_problems((ROOT / "template-files.toml").read_text("utf-8")) == []


def test_an_unchanged_rename_entry_passes_whatever_the_base_no_longer_lists() -> None:
    entry = {"path": "scripts/b.py", "policy": "managed", "renamed_from": "scripts/a.py"}
    base = {"scripts/b.py": entry}  # the old path left the listing when the rename shipped
    assert checker.listing_problems(base, {"scripts/b.py": dict(entry)}) == []
    assert checker.listing_problems({}, {"scripts/b.py": dict(entry)}) != []  # new: checked
