"""`template-files.toml` names real files, and the check that guards it can fail."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import subprocess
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
    assert (
        checker.problems(BASE, {}, [("D", "scripts/a.py", None)], ["changelog.d/+x.upgrade.md"])
        == []
    )


def test_moving_a_file_the_listing_does_not_own_is_not_checked() -> None:
    assert checker.problems(BASE, HEAD, [("R", "docs/a.md", "docs/b.md")], []) == []


SEED = {"scripts/a.py": {"path": "scripts/a.py", "policy": "seed-once"}}


def test_a_seed_once_move_needs_its_renamed_from_but_no_note() -> None:
    seed_head = {"scripts/b.py": {**HEAD["scripts/b.py"], "policy": "seed-once"}}
    assert checker.problems(SEED, seed_head, MOVED, []) == []
    bare = {"scripts/b.py": {"path": "scripts/b.py", "policy": "seed-once"}}
    found = checker.problems(SEED, bare, MOVED, [])
    assert len(found) == 1 and "renamed_from" in found[0]


def test_an_upgrade_note_outside_the_towncrier_directory_is_not_a_note() -> None:
    for name in ["docs/move.upgrade.md", "changelog.d/sub/x.upgrade.md", "changelog.d/x.minor.md"]:
        assert checker.problems(BASE, HEAD, MOVED, [name]) != []
    assert checker.problems(BASE, HEAD, MOVED, ["news/+x.upgrade.md"], "news") == []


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
CASES_SHA256 = "9b86ec8400f29e9b33bb4cba02cfe6b956b1098f9364894401d4a6694f9d7f0c"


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


def _git(root: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-C", str(root), *args],
        check=True,
        capture_output=True,
    )


def _moved_repo(tmp_path: Path, notes: str) -> Path:
    """A repository whose `main` lists scripts/a.py and whose HEAD moves it to scripts/b.py with
    the listing entry, and adds `notes` as the only upgrade note."""
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts/a.py").write_text("print('a' * 40)\n" * 5, encoding="utf-8")
    (tmp_path / "pyproject.toml").write_text('[tool.towncrier]\ndirectory = "news"\n', "utf-8")
    (tmp_path / LISTING_NAME).write_text(
        '[[file]]\npath = "scripts/a.py"\npolicy = "managed"\n', encoding="utf-8"
    )
    _git(tmp_path, "init", "-b", "main")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-m", "base")
    _git(tmp_path, "checkout", "-b", "move")
    _git(tmp_path, "mv", "scripts/a.py", "scripts/b.py")
    (tmp_path / LISTING_NAME).write_text(
        '[[file]]\npath = "scripts/b.py"\npolicy = "managed"\nrenamed_from = "scripts/a.py"\n',
        encoding="utf-8",
    )
    (tmp_path / notes).parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / notes).write_text("Moved.\n", encoding="utf-8")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-m", "move")
    return tmp_path


LISTING_NAME = "template-files.toml"


def _dir(base: Path, name: str) -> Path:
    (base / name).mkdir()
    return base / name


def test_an_upgrade_note_must_be_in_the_directory_towncrier_is_configured_for(
    tmp_path: Path,
) -> None:
    elsewhere = _moved_repo(_dir(tmp_path, "elsewhere"), "docs/move.upgrade.md")
    assert checker.main(["--base", "main", "--root", str(elsewhere)]) == 1
    configured = _moved_repo(_dir(tmp_path, "configured"), "news/+move.upgrade.md")
    assert checker.main(["--base", "main", "--root", str(configured)]) == 0
