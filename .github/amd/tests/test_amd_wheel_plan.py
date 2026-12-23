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
