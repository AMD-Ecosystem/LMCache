# SPDX-License-Identifier: Apache-2.0
"""Tests for the plan of an AMD ROCm wheel build.

Run from the repository root:
    python -m pytest -q .github/amd/tests
"""

# Standard
from pathlib import Path
from types import ModuleType
import importlib.util
import json
import re
import subprocess
import sys

# Third Party
import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "amd_wheel_plan.py"

WORKFLOW = """\
name: Build ROCm Torch 2.15 Artifacts
on:
    workflow_call:
env:
    BUILD_IMAGE: ubuntu:24.04
    TORCH_ROCM_SPEC: torch==2.15.0+rocm10.2.0
    EXPECTED_CXX11_ABI: "1"
    PYTORCH_ROCM_ARCH: gfx942;gfx1250
    ROCM_TORCH215_LOCAL_VERSION: rocm10.2.0.torch2.15
jobs:
    build-rocm-torch215-artifacts:
        runs-on: ubuntu-24.04
        strategy:
            matrix:
                include:
                    - python: "3.12"
                      abi: cp312
                    - python: "3.14"
                      abi: cp314
        steps:
            - run: "true"
"""


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("amd_wheel_plan", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


plan = _load()


def _source(root: Path, workflow: str = WORKFLOW, without: str = "") -> Path:
    """Write a branch's files under ``root``, leaving ``without`` out."""
    for relative in (*plan.BUILD_FILES, plan.GPU_FILE):
        if str(relative) == without:
            continue
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(workflow if relative == plan.BUILD_WORKFLOW else "")
    return root


def test_branch_with_the_wheel_build_is_planned_from_its_own_workflow(
    tmp_path: Path,
) -> None:
    """The pins and the Python matrix are the branch's, not this script's."""
    result = plan.plan_wheels(_source(tmp_path), "v0.5.9", ".dev20261222")

    assert result.buildable
    assert result.missing == []
    assert result.env["TORCH_ROCM_SPEC"] == "torch==2.15.0+rocm10.2.0"
    assert result.env["EXPECTED_CXX11_ABI"] == "1"
    assert result.env["PYTORCH_ROCM_ARCH"] == "gfx942;gfx1250"
    assert result.matrix == [
        {"python": "3.12", "abi": "cp312"},
        {"python": "3.14", "abi": "cp314"},
    ]
    assert result.gpu_abi == "cp314"
    assert result.version == "0.5.10.dev20261222+rocm10.2.0.torch2.15"


def test_branch_without_a_build_file_is_not_buildable(tmp_path: Path) -> None:
    """A branch that lacks any file the build runs is reported, not built."""
    for relative in plan.BUILD_FILES:
        root = tmp_path / relative.name
        result = plan.plan_wheels(
            _source(root, without=str(relative)), "v0.5.9", ".dev0"
        )
        assert not result.buildable, relative
        assert result.missing == [str(relative)]
        assert result.gpu_abi == ""


def test_gpu_test_needs_the_script_and_a_wheel_for_the_guest(tmp_path: Path) -> None:
    """No GPU test without its script, or without the guest's CPython ABI."""
    no_script = plan.plan_wheels(
        _source(tmp_path / "a", without=str(plan.GPU_FILE)), "v0.5.9", ".dev0"
    )
    assert no_script.buildable and no_script.gpu_abi == ""

    cp312_only = WORKFLOW.replace(
        '                    - python: "3.14"\n                      abi: cp314\n', ""
    )
    no_abi = plan.plan_wheels(_source(tmp_path / "b", cp312_only), "v0.5.9", ".dev0")
    assert no_abi.buildable and no_abi.gpu_abi == ""


@pytest.mark.parametrize(
    ("tag", "suffix", "expected"),
    [
        ("v0.5.9", ".dev20261222", "0.5.10.dev20261222+rocm"),
        ("v0.5.9", ".dev0", "0.5.10.dev0+rocm"),
        ("v1.2.99", ".dev7", "1.2.100.dev7+rocm"),
    ],
)
def test_dev_version_is_ahead_of_the_last_release(
    tag: str, suffix: str, expected: str
) -> None:
    """A fork build sorts after the release it follows and before the next."""
    assert plan.dev_version(tag, suffix, "rocm") == expected


@pytest.mark.parametrize(
    ("tag", "suffix"),
    [("0.5.9", ".dev0"), ("v0.5", ".dev0"), ("v0.6.0rc2", ".dev0"), ("v0.5.9", "dev1")],
)
def test_dev_version_rejects_what_it_cannot_order(tag: str, suffix: str) -> None:
    """Only a stable release tag and a .devN suffix give a valid version."""
    with pytest.raises(ValueError):
        plan.dev_version(tag, suffix, "rocm")


def test_plan_command_writes_step_outputs(tmp_path: Path) -> None:
    """The workflow appends the command's output to GITHUB_OUTPUT as is."""
    done = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "plan",
            "--source",
            str(_source(tmp_path)),
            "--latest-tag",
            "v0.5.9",
            "--version-suffix",
            ".dev20261222",
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    outputs = dict(line.split("=", 1) for line in done.stdout.splitlines())

    assert outputs["buildable"] == "true"
    assert outputs["gpu_abi"] == "cp314"
    assert outputs["missing"] == ""
    assert outputs["version"] == "0.5.10.dev20261222+rocm10.2.0.torch2.15"
    assert json.loads(outputs["env"])["BUILD_IMAGE"] == "ubuntu:24.04"
    assert [leg["abi"] for leg in json.loads(outputs["matrix"])] == ["cp312", "cp314"]


HEADS = [
    "dev",
    "dev-amd",
    "feature/x",
    "for-upstream/a",
    "for-upstream/b/c",
    "for-upstream/wheels",
]


def test_select_takes_listed_names_and_prefixes_but_not_the_wheels_branch() -> None:
    """The wheels branch has a job of its own and is never built twice."""
    chosen = plan.select_branches(
        ["dev", "for-upstream/*"], HEADS, "for-upstream/wheels"
    )

    assert chosen.branches == ["dev", "for-upstream/a", "for-upstream/b/c"]
    assert chosen.absent == []


def test_select_reports_a_listed_branch_that_does_not_exist() -> None:
    """A stale name is reported and the rest is built; an empty prefix is fine."""
    chosen = plan.select_branches(
        ["gone", "dev", "nothing-here/*"], HEADS, "for-upstream/wheels"
    )

    assert chosen.branches == ["dev"]
    assert chosen.absent == ["gone"]


def test_select_builds_a_branch_once() -> None:
    """A branch named and also matched by a prefix is one build."""
    chosen = plan.select_branches(
        ["for-upstream/a", "for-upstream/*", "for-upstream/a"],
        HEADS,
        "for-upstream/wheels",
    )

    assert chosen.branches == ["for-upstream/a", "for-upstream/b/c"]


def test_select_refuses_more_branches_than_one_run_builds() -> None:
    """A prefix that grew past the limit fails the run instead of dropping some."""
    heads = ["wheels", *(f"for-upstream/{n}" for n in range(plan.MAX_BRANCHES + 1))]

    with pytest.raises(ValueError, match="at most"):
        plan.select_branches(["for-upstream/*"], heads, "wheels")


@pytest.mark.parametrize("name", ["two words", "a;b", "$(id)", "-flag", "a/../b"])
def test_select_refuses_a_name_that_is_not_a_plain_branch_name(name: str) -> None:
    """Names reach artifact names and shell words, so only plain ones pass."""
    with pytest.raises(ValueError, match="not a branch name"):
        plan.select_branches([name], HEADS, "for-upstream/wheels")


def test_select_needs_the_wheels_branch_to_exist() -> None:
    """The one branch that has to build cannot be missing."""
    with pytest.raises(ValueError, match="does not exist"):
        plan.select_branches(["dev"], HEADS, "for-upstream/renamed")


def test_select_command_reads_the_files_and_the_remote_listing(tmp_path: Path) -> None:
    """The nightly feeds it the two list files and `git ls-remote --heads`."""
    listing = tmp_path / "heads.txt"
    listing.write_text("".join(f"{'0' * 40}\trefs/heads/{name}\n" for name in HEADS))
    names = tmp_path / "nightly-branches.txt"
    names.write_text("# comment\n\ndev\nfor-upstream/*\n")
    wheels = tmp_path / "wheels-branch.txt"
    wheels.write_text("# comment\nfor-upstream/wheels\n")

    def run(*extra: str) -> dict[str, str]:
        done = subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                "select",
                "--list",
                str(names),
                "--wheels-branch-file",
                str(wheels),
                "--heads",
                str(listing),
                *extra,
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        return dict(line.split("=", 1) for line in done.stdout.splitlines())

    outputs = run()
    assert outputs["wheels_branch"] == "for-upstream/wheels"
    assert json.loads(outputs["branches"]) == [
        "dev",
        "for-upstream/a",
        "for-upstream/b/c",
    ]

    # A run started by hand can name the branches instead of the file.
    assert json.loads(run("--branches", "feature/x dev")["branches"]) == [
        "feature/x",
        "dev",
    ]


@pytest.mark.parametrize(
    "value",
    # From "1e3" on, each is a number to GitHub Actions and a string to PyYAML.
    [
        "true",
        "True",
        "NULL",
        "",
        "~",
        "010",
        "0x1F",
        "+1",
        "1.0",
        ".inf",
        "2026-12-22",
        "1e3",
        "1.5e3",
        "0o17",
        "08",
        "0089",
        "-.5",
        "+.5",
    ],
)
def test_pin_that_yaml_does_not_read_as_a_string_is_refused(
    tmp_path: Path, value: str
) -> None:
    """Such a pin would not reach the build as it does in the branch's own runs."""
    workflow = WORKFLOW.replace(
        '    EXPECTED_CXX11_ABI: "1"\n',
        f'    EXPECTED_CXX11_ABI: "1"\n    A_PIN: {value}\n',
    )

    with pytest.raises(ValueError, match="A_PIN.*quote"):
        plan.plan_wheels(_source(tmp_path, workflow), "v0.5.9", ".dev0")


def test_quoted_pin_is_passed_as_its_text(tmp_path: Path) -> None:
    """Quoting is how a branch pins a number, a flag or an empty value."""
    workflow = WORKFLOW.replace(
        '    EXPECTED_CXX11_ABI: "1"\n',
        '    EXPECTED_CXX11_ABI: "1"\n'
        '    A_FLAG: "true"\n'
        '    AN_EMPTY_PIN: ""\n'
        '    A_LEADING_ZERO: "010"\n'
        '    AN_EXPONENT: "1e3"\n'
        "    A_VERSION: 10.2.0\n"
        "    A_BUILD: 2.15.0+rocm10.2.0\n"
        "    AN_IMAGE: ubuntu:24.04\n",
    )

    result = plan.plan_wheels(_source(tmp_path, workflow), "v0.5.9", ".dev0")

    assert result.env["A_FLAG"] == "true"
    assert result.env["AN_EMPTY_PIN"] == ""
    assert result.env["A_LEADING_ZERO"] == "010"
    assert result.env["AN_EXPONENT"] == "1e3"
    # Plain values that no schema reads as anything but a string need no quotes.
    assert result.env["A_VERSION"] == "10.2.0"
    assert result.env["A_BUILD"] == "2.15.0+rocm10.2.0"
    assert result.env["AN_IMAGE"] == "ubuntu:24.04"


def test_only_a_refusal_becomes_an_error_line(tmp_path: Path) -> None:
    """A fault the script did not foresee keeps its traceback."""
    source = _source(tmp_path)
    (source / plan.BUILD_WORKFLOW).write_bytes(b"env: \xff\xfe\n")

    done = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "plan",
            "--source",
            str(source),
            "--latest-tag",
            "v0.5.9",
        ],
        capture_output=True,
        text=True,
    )

    assert done.returncode != 0
    assert done.stdout == ""
    assert "Traceback" in done.stderr and "::error::" not in done.stderr


def test_wheels_branch_file_names_one_plain_branch() -> None:
    """The workflows read the first name; a second would be silently ignored."""
    listing = SCRIPT.parents[1] / "wheels-branch.txt"
    names = [
        line.strip()
        for line in listing.read_text().splitlines()
        if line.strip() and not line.startswith("#")
    ]

    assert len(names) == 1
    assert plan.artifact_slug(names[0])


def test_slug_tells_any_two_branches_apart() -> None:
    """One branch's artifact name is never another's, nor the start of it."""
    assert plan.artifact_slug("for-upstream/ci/wheels") == "for-upstream+ci+wheels"
    assert plan.artifact_slug("a/b") != plan.artifact_slug("a-b")
    longer = plan.artifact_slug("for-upstream/ci/wheels-v2")
    assert not longer.startswith(plan.artifact_slug("for-upstream/ci/wheels") + "+")


@pytest.mark.parametrize(
    "name", ["two words", "a;b", "$(id)", "-flag", "a/../b", "a+b", "a|b", "a*", ""]
)
def test_slug_refuses_a_name_that_is_not_a_plain_branch_name(name: str) -> None:
    """Names reach artifact names and shell words, so only plain ones pass."""
    with pytest.raises(ValueError, match="not a branch name"):
        plan.artifact_slug(name)


def test_slug_command_writes_a_step_output_or_an_error() -> None:
    """The workflow appends the output as is, and stops on a refused name."""
    command = [sys.executable, str(SCRIPT), "slug"]
    good = subprocess.run(
        [*command, "for-upstream/ci/wheels"], capture_output=True, text=True
    )
    assert good.returncode == 0
    assert good.stdout == "slug=for-upstream+ci+wheels\n"

    bad = subprocess.run([*command, "a|b"], capture_output=True, text=True)
    assert bad.returncode != 0
    assert bad.stdout == ""
    assert "::error::" in bad.stderr and "not a branch name" in bad.stderr


def test_select_leaves_out_a_prefix_match_that_is_not_a_plain_name() -> None:
    """A name nobody listed is reported and skipped; the night goes on."""
    heads = [*HEADS, "for-upstream/a|b", "for-upstream/$(id)"]

    chosen = plan.select_branches(["for-upstream/*"], heads, "for-upstream/wheels")

    assert chosen.branches == ["for-upstream/a", "for-upstream/b/c"]
    assert chosen.refused == ["for-upstream/$(id)", "for-upstream/a|b"]


def test_select_needs_a_plain_wheels_branch() -> None:
    """The wheels branch is built and published, so its name has to pass too."""
    with pytest.raises(ValueError, match="not a branch name"):
        plan.select_branches(["dev"], [*HEADS, "wheels|x"], "wheels|x")


def test_select_command_reads_one_branch_per_line_of_the_listing(
    tmp_path: Path,
) -> None:
    """Only a newline ends a name; an odd name is one warning, not a crash."""
    odd = "for-upstream/a\u2028b"
    listing = tmp_path / "heads.txt"
    listing.write_text(
        "".join(f"{'0' * 40}\trefs/heads/{name}\n" for name in [*HEADS, odd])
    )
    names = tmp_path / "nightly-branches.txt"
    names.write_text("for-upstream/*\n")
    wheels = tmp_path / "wheels-branch.txt"
    wheels.write_text("for-upstream/wheels\n")

    done = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "select",
            "--list",
            str(names),
            "--wheels-branch-file",
            str(wheels),
            "--heads",
            str(listing),
        ],
        capture_output=True,
        text=True,
    )

    assert done.returncode == 0, done.stderr
    outputs = dict(line.split("=", 1) for line in done.stdout.splitlines())
    assert json.loads(outputs["branches"]) == ["for-upstream/a", "for-upstream/b/c"]
    assert done.stderr.count("::warning::") == 1
    assert "is not built" in done.stderr


def _select(
    tmp_path: Path, wheels_file: str, list_file: str
) -> "subprocess.CompletedProcess[str]":
    """Run the select command on two list files and the listing of HEADS."""
    listing = tmp_path / "heads.txt"
    listing.write_text("".join(f"{'0' * 40}\trefs/heads/{name}\n" for name in HEADS))
    names = tmp_path / "nightly-branches.txt"
    names.write_text(list_file)
    wheels = tmp_path / "wheels-branch.txt"
    wheels.write_text(wheels_file)
    return subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "select",
            "--list",
            str(names),
            "--wheels-branch-file",
            str(wheels),
            "--heads",
            str(listing),
        ],
        capture_output=True,
        text=True,
    )


@pytest.mark.parametrize(
    ("wheels_file", "list_file", "message"),
    [
        ("# none\n", "dev\n", "exactly one"),
        ("for-upstream/wheels\nfor-upstream/a\n", "dev\n", "exactly one"),
        ("for-upstream/renamed\n", "dev\n", "does not exist"),
        ("for-upstream/wheels\n", "two words\n", "not a branch name"),
    ],
)
def test_select_command_says_what_is_wrong_with_a_list_file(
    tmp_path: Path, wheels_file: str, list_file: str, message: str
) -> None:
    """A bad list stops the night with one line that names the fault."""
    done = _select(tmp_path, wheels_file, list_file)

    assert done.returncode != 0
    assert done.stdout == ""
    assert "::error::" in done.stderr and message in done.stderr
    assert "Traceback" not in done.stderr


def test_nightly_list_holds_plain_names_and_prefixes() -> None:
    """Every line of the shipped list is one the selection accepts."""
    listing = SCRIPT.parents[1] / "nightly-branches.txt"
    lines = [
        line.strip()
        for line in listing.read_text().splitlines()
        if line.strip() and not line.startswith("#")
    ]

    assert lines
    for line in lines:
        assert plan.artifact_slug(line.removesuffix("/*"))


WHEEL_WORKFLOW = SCRIPT.parents[2] / "workflows" / "amd-rocm-wheels.yml"


def test_wheel_workflow_runs_exactly_the_branch_files_the_plan_checks() -> None:
    """A branch is buildable if and only if it has what the jobs run from it."""
    # The fork's own scripts are under .github/amd/scripts and are not the
    # branch's; a container sees the branch's as /scripts.
    used = set(
        re.findall(r"(?<!amd/)scripts/(\w+\.(?:sh|py|txt))", WHEEL_WORKFLOW.read_text())
    )
    checked = {path.name for path in (*plan.BUILD_FILES, plan.GPU_FILE)}

    assert used == checked - {plan.BUILD_WORKFLOW.name}
