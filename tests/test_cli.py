"""The CLI contract the viewer actually depends on.

`--out` and `--set` are necessary but NOT sufficient, and this file exists
because that was found the hard way: with both flags present and working, the
viewer still failed every parameter change with a 500.

Two mismatches did it, and neither is visible from inside the CEM. Both were
caught only by driving a real viewer against a real part.
"""

from __future__ import annotations

import json
import tomllib
from pathlib import Path, PureWindowsPath

import pytest
from manifest_checks import design_param

from widget_sdf.parameters import WidgetParameters
from widget_sdf.sdm.cli import MODULE, _coerce, main

ROOT = Path(__file__).resolve().parents[1]
#: One param a person may change, taken from `cem.toml`: these tests must hold for any CEM, so they
#: never name the example's own `length`.
FIELD, EMITTED, DEFAULT = design_param(tomllib.loads((ROOT / "cem.toml").read_text())["cem"])
SET = f"{FIELD}={DEFAULT}"

pytestmark = pytest.mark.slow

LAUNCH = ["uv", "run", "--frozen", "python", "-m", MODULE]


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    """One document, built once, for the tests that only read what a build wrote."""
    out = tmp_path_factory.mktemp("built") / "output" / "p.sdm"
    assert main(["--out", str(out), "--set", SET]) == 0
    return out, json.loads(out.read_text())


def test_out_and_set_are_both_accepted(built):
    """The re-emit contract. A CEM with only --set fails inside a subprocess
    where the error surfaces nowhere useful."""
    out, _ = built
    assert out.exists()


def test_set_accepts_the_name_the_sdm_EMITS(tmp_path):
    """A field like `d_length` ships in the .sdm as `length`, and the viewer hands the
    emitted name back on re-emit. A CLI that only knows the field name
    refuses every re-emit with `unknown parameter 'length'`."""
    out = tmp_path / "p.sdm"
    assert main(["--out", str(out), "--set", f"{EMITTED}={DEFAULT}"]) == 0
    assert json.loads(out.read_text())["params"][EMITTED]["value"] == DEFAULT


def test_set_still_accepts_the_field_name(tmp_path):
    """Both spellings, so a human typing the field name is not punished."""
    out = tmp_path / "p.sdm"
    assert main(["--out", str(out), "--set", f"{FIELD}={DEFAULT}"]) == 0
    assert json.loads(out.read_text())["params"][EMITTED]["value"] == DEFAULT


def test_an_int_param_accepts_a_float_encoded_whole_number():
    """The .sdm stores every param as a JSON number, so an int round-trips as
    `6.0`. The viewer reads that and passes it straight back, and a plain
    int("6.0") raises with a message about a whole number that IS a whole
    number, which sends you looking in the wrong place.

    This template's part has no int param, so the coercion is exercised
    directly; the bushing example carries an int field of its own."""
    assert _coerce("n_count", "8.0") == 8
    assert isinstance(_coerce("n_count", "8.0"), int)
    assert _coerce("n_count", "8") == 8


def test_a_genuinely_non_integral_value_is_still_refused():
    """Accepting 6.0 must not mean accepting 6.5."""
    with pytest.raises(ValueError):
        _coerce("n_count", "8.5")


def test_the_prefix_picks_the_type():
    assert _coerce("d_length", "50") == 50.0
    assert _coerce("b_flag", "yes") is True
    assert _coerce("b_flag", "no") is False
    assert _coerce("s_label", "abc") == "abc"


def test_no_two_fields_emit_the_same_name():
    """The alias map would silently shadow one of them."""
    import dataclasses

    seen: dict[str, str] = {}
    for f in dataclasses.fields(WidgetParameters):
        alias = f.name.split("_", 1)[1]
        assert alias not in seen, f"{f.name} and {seen[alias]} both emit {alias!r}"
        seen[alias] = f.name


def test_a_typo_names_the_near_miss(tmp_path, capsys):
    """Turns a typo into a one-line fix instead of a silently ignored
    override that changes nothing."""
    with pytest.raises(SystemExit):
        main(["--out", str(tmp_path / "p.sdm"), "--set", f"x_{EMITTED}={DEFAULT}"])
    assert f"did you mean {FIELD!r}" in capsys.readouterr().err


def test_an_unknown_name_with_no_near_miss_is_still_refused(tmp_path, capsys):
    with pytest.raises(SystemExit):
        main(["--out", str(tmp_path / "p.sdm"), "--set", "nothing_like_it=1"])
    assert "unknown parameter" in capsys.readouterr().err


def test_invalid_parameters_exit_2_with_a_named_cause(tmp_path, capsys, monkeypatch):
    """A subprocess caller reads STDERR to explain a failure. Printing the
    reason to stdout is why the viewer showed 'authoring failed:' with
    nothing after it."""
    import dataclasses

    from widget_sdf import parameters

    params_cls = next(
        c
        for c in vars(parameters).values()
        if dataclasses.is_dataclass(c) and c.__module__ == parameters.__name__
    )
    monkeypatch.setattr(params_cls, "validate", lambda self: ["a_rule: forced to fail"])
    code = main(["--out", str(tmp_path / "p.sdm"), "--set", SET])
    assert code == 2
    assert "a_rule" in capsys.readouterr().err


def test_the_generator_records_a_command_that_can_be_re_run(built):
    """The viewer re-executes exactly this on re-emit. If it does not name a
    real entry point, the part is a dead end."""
    out, doc = built
    gen = doc["metadata"]["generator"]
    # `cwd` is relative to the .sdm's folder, the way the viewer resolves it.
    assert gen["argv"] and (out.parent / gen["cwd"]).is_dir()


def test_the_recorded_generator_is_idempotent(built):
    """A viewer re-runs the recorded command on every parameter change and
    compares the result against what it asked for. A command that re-SOLVES
    rather than re-renders answers differently every time, the viewer reads
    that as a change, and it loops. Measured on a sibling CEM: 1,820 requests
    at 1.6/second until the server was saturated.

    This template has nothing non-replayable to strip. The test exists so the
    day someone adds an optimisation step, it fails here instead of in a
    browser.
    """
    from widget_sdf.sdm.harness import NON_REPLAYABLE_FLAGS

    argv = built[1]["metadata"]["generator"]["argv"]
    assert not (set(argv) & NON_REPLAYABLE_FLAGS), argv
    assert argv[:6] == LAUNCH, "the command must still be re-runnable"


def test_rebuilding_from_the_recorded_command_reproduces_the_document(tmp_path):
    """The property that actually matters: replay it, get the same geometry."""
    first = tmp_path / "a.sdm"
    main(["--out", str(first), "--set", SET, "--set", f"{EMITTED}={DEFAULT}"])
    doc = json.loads(first.read_text())
    before = {k: v["value"] for k, v in doc["params"].items()}

    argv = doc["metadata"]["generator"]["argv"]
    second = tmp_path / "b.sdm"
    # What a re-emit does: the recorded command with its own --out appended.
    assert main([*argv[6:], "--out", str(second)]) == 0

    after = json.loads(second.read_text())["params"]
    for k, d_v in before.items():
        assert after[k]["value"] == pytest.approx(d_v, rel=1e-12), (
            f"{k} changed on replay: a viewer would see this as an edit and "
            "request another rebuild, forever"
        )


def _generator(tmp_path: Path, *args: str) -> dict:
    out = tmp_path / "output" / "p.sdm"
    assert main(["--out", str(out), *args]) == 0
    return json.loads(out.read_text())["metadata"]["generator"]


def test_the_recorded_generator_names_no_absolute_path(built):
    """A committed .sdm is opened on other machines and in sandboxes. A path
    into the builder's venv fails there with 'authoring command not found',
    and the engine appends its own --out, so the recorded one is dropped."""
    out, doc = built
    gen = doc["metadata"]["generator"]
    assert gen["argv"] == [*LAUNCH, "--set", SET]
    for arg in gen["argv"]:
        assert not Path(arg).is_absolute()
        assert not PureWindowsPath(arg).is_absolute()
    # out is <mktemp root>/output/p.sdm; check the root, so a leaked build root is caught too.
    assert str(out.parent.parent) not in json.dumps(gen)


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """A stand-in project root, so a build can land inside it without
    writing into this checkout."""
    from widget_sdf.sdm import harness

    root = tmp_path / "repo"
    root.mkdir()
    monkeypatch.setattr(harness, "PROJECT_ROOT", root)
    return root


def test_the_recorded_cwd_is_relative_to_the_sdm(repo):
    """The engine resolves `cwd` against the .sdm, so it must lead from the
    file back to this repo, not name where the repo happens to be."""
    gen = _generator(repo)
    assert gen["cwd"] == ".."
    assert (repo / "output" / gen["cwd"]).resolve() == repo.resolve()


def test_the_recorded_cwd_is_the_project_not_the_process_directory(repo, monkeypatch):
    """`uv run --project <repo> python -m widget_sdf.sdm.cli` starts anywhere.
    Recording that directory makes the re-emit fail with `Failed to spawn`."""
    elsewhere = repo.parent / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    out = repo / "output" / "nested" / "p.sdm"
    assert main(["--out", str(out)]) == 0
    gen = json.loads(out.read_text())["metadata"]["generator"]
    assert gen["cwd"] == "../.."
    assert (out.parent / gen["cwd"]).resolve() == repo.resolve()


def test_an_sdm_outside_the_project_records_the_absolute_root_and_warns(repo, capsys):
    """A relative path climbing out of the project names the machine just the
    same, so say it plainly and tell the builder."""
    gen = _generator(repo.parent / "away")
    assert gen["cwd"] == repo.resolve().as_posix()
    assert "only re-emit on this machine" in capsys.readouterr().err


def test_no_relative_path_to_the_sdm_records_the_absolute_root(repo, monkeypatch, capsys):
    """On Windows an --out on another drive has no relative path at all, and
    `os.path.relpath` raises. That must not crash the build."""
    from widget_sdf.sdm import harness

    def no_relpath(*_):
        raise ValueError("path is on mount 'D:', start on mount 'C:'")

    monkeypatch.setattr(harness.os.path, "relpath", no_relpath)
    gen = _generator(repo)
    assert gen["cwd"] == repo.resolve().as_posix()
    assert "only re-emit on this machine" in capsys.readouterr().err


def test_an_equals_form_out_is_dropped_too(tmp_path):
    out = tmp_path / "p.sdm"
    assert main([f"--out={out}"]) == 0
    gen = json.loads(out.read_text())["metadata"]["generator"]
    assert gen["argv"] == LAUNCH


def test_a_script_name_from_an_older_cli_maps_to_the_module():
    """An older `cli.py` passes the console-script name (or its path) as argv[0]."""
    from widget_sdf.sdm.harness import portable_generator_argv

    assert portable_generator_argv(["/x/venv/bin/widget-build", "--set", "a=1"]) == [
        *LAUNCH,
        "--set",
        "a=1",
    ]
    assert portable_generator_argv(["widget-build"]) == LAUNCH
    assert portable_generator_argv([MODULE, "--out", "o.sdm"]) == LAUNCH
    # a name no script maps keeps the older script form rather than inventing a module
    assert portable_generator_argv(["unknown-build"])[:4] == [
        "uv",
        "run",
        "--frozen",
        "unknown-build",
    ]
