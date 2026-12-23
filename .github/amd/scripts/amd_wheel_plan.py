# SPDX-License-Identifier: Apache-2.0
"""Plan a ROCm wheel build of one branch for the AMD fork's workflows.

The fork's workflows are on ``dev-amd``; the wheel build is LMCache's own and
lives on the branch being built. This script reads that branch's checkout and
says whether it can build ROCm wheels and, if so, with which pins, for which
CPython versions and under which version.

Usage:
    amd_wheel_plan.py slug BRANCH
    amd_wheel_plan.py plan --source DIR --latest-tag vX.Y.Z \
        [--version-suffix .devN]
    amd_wheel_plan.py select --list FILE --wheels-branch-file FILE \
        --heads FILE [--branches "NAME ..."]

Each command prints one ``name=value`` line per step output, for
GITHUB_OUTPUT. ``slug`` prints ``slug``, the branch name as artifact names
hold it. ``plan`` prints ``buildable``, ``missing``, ``env``, ``matrix``,
``gpu_abi`` and ``version``. ``select`` resolves a nightly's branch list
against ``git ls-remote --heads`` output and prints ``wheels_branch`` and
``branches``. A value the script refuses is reported as an ``::error::`` line
on stderr, with exit status 1; any other fault keeps its traceback.
"""

# Standard
from dataclasses import dataclass
from pathlib import Path
import argparse
import json
import re
import sys

# Third Party
import yaml

SCRIPTS = Path(".github/scripts")

# The workflow upstream runs for this wheel. Its top-level ``env`` holds the
# pins and its build job's matrix the CPython versions.
BUILD_WORKFLOW = Path(".github/workflows/build_rocm_torch215_artifacts.yml")
BUILD_JOB = "build-rocm-torch215-artifacts"

# What a build and its import test run, all from the branch being built.
BUILD_FILES = (
    BUILD_WORKFLOW,
    SCRIPTS / "build_rocm_torch215_wheel.sh",
    SCRIPTS / "setup_rocm_torch_env.sh",
    SCRIPTS / "validate_rocm_torch_wheel.py",
    SCRIPTS / "rocm_wheel_smoke_requirements.txt",
)

GPU_FILE = SCRIPTS / "test_rocm_wheel_on_gpu.sh"

# The CPython of the emulated-GPU guest, which decides the wheel it can run.
GPU_ABI = "cp314"

# A plain branch name: one that can be a shell word and, with each "/" as
# "+", part of an artifact name.
_BRANCH_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*(/[A-Za-z0-9][A-Za-z0-9._-]*)*")


class PlanError(ValueError):
    """A value this script refuses, with a message for the run's log."""


# Every plain scalar that the YAML 1.2 core schema, which GitHub Actions
# follows, reads as null, a boolean or a number (section 10.3.2 of the spec).
_CORE_SCHEMA_TYPED = re.compile(
    r"""(?:
      |~|null|Null|NULL
      |true|True|TRUE|false|False|FALSE
      |[-+]?[0-9]+|0o[0-7]+|0x[0-9a-fA-F]+
      |[-+]?(?:\.[0-9]+|[0-9]+(?:\.[0-9]*)?)(?:[eE][-+]?[0-9]+)?
      |[-+]?\.(?:inf|Inf|INF)|\.(?:nan|NaN|NAN)
    )""",
    re.VERBOSE,
)

_TYPED_TAG = "tag:amd-wheel-plan,2026:typed"


class _Typed:
    """A plain scalar that GitHub Actions does not read as a string."""

    def __init__(self, text: str) -> None:
        self._text = text

    def __repr__(self) -> str:
        return self._text


class _ActionsLoader(yaml.SafeLoader):
    """A safe loader for which a string is a string to GitHub Actions too.

    PyYAML follows YAML 1.1 and GitHub Actions the 1.2 core schema, so each
    reads some plain scalars as a number that the other reads as a string.
    This loader keeps PyYAML's own typing and gives a plain scalar that only
    the core schema types a value that is not a string either.
    """

    def resolve(self, kind: type, value: str, implicit: tuple[bool, bool]) -> str:
        """Return the tag of a node, as PyYAML's resolver does."""
        tag: str = super().resolve(kind, value, implicit)
        typed_by_actions = (
            kind is yaml.ScalarNode
            and implicit[0]
            and tag == "tag:yaml.org,2002:str"
            and _CORE_SCHEMA_TYPED.fullmatch(value) is not None
        )
        return _TYPED_TAG if typed_by_actions else tag


_ActionsLoader.add_constructor(_TYPED_TAG, lambda loader, node: _Typed(node.value))


@dataclass(frozen=True)
class WheelPlan:
    """How to build the ROCm wheels of one branch.

    Attributes:
        buildable: Whether the branch holds every file in ``BUILD_FILES``.
        missing: The files of ``BUILD_FILES`` the branch lacks.
        env: The pins, from the top-level ``env`` of the branch's workflow.
        matrix: One ``{"python": ..., "abi": ...}`` per wheel to build.
        gpu_abi: The CPython ABI of the wheel to run on the emulated GPU, or
            ``""`` when the branch has no such test or no such wheel.
        version: The version to build the wheels under.
    """

    buildable: bool
    missing: list[str]
    env: dict[str, str]
    matrix: list[dict[str, str]]
    gpu_abi: str
    version: str


def artifact_slug(branch: str) -> str:
    """Return a branch name as artifact names hold it.

    Args:
        branch: A plain branch name: parts of letters, digits, ``.``, ``_``
            and ``-``, each starting with a letter or a digit, joined by ``/``.

    Returns:
        The name with each ``/`` as ``+``. A plain name holds no ``+``, so two
        branches never share a slug, and no slug followed by ``+`` is the
        start of another.

    Raises:
        PlanError: If ``branch`` is not a plain branch name.
    """
    if _BRANCH_NAME.fullmatch(branch) is None:
        raise PlanError(f"not a branch name this workflow can build: {branch!r}")
    return branch.replace("/", "+")


def dev_version(latest_tag: str, suffix: str, local: str) -> str:
    """Return the version of a fork build that follows a release.

    Args:
        latest_tag: Upstream's newest stable release tag, ``vX.Y.Z``.
        suffix: The development suffix, ``.devN``.
        local: The local version label of the wheel variant.

    Returns:
        ``X.Y.(Z+1)<suffix>+<local>``.

    Raises:
        PlanError: If ``latest_tag`` or ``suffix`` has another form.
    """
    release = re.fullmatch(r"v(\d+)\.(\d+)\.(\d+)", latest_tag)
    if release is None:
        raise PlanError(f"not a stable release tag: {latest_tag!r}")
    if re.fullmatch(r"\.dev\d+", suffix) is None:
        raise PlanError(f"not a .devN suffix: {suffix!r}")
    major, minor, patch = (int(part) for part in release.groups())
    return f"{major}.{minor}.{patch + 1}{suffix}+{local}"


def plan_wheels(source: Path, latest_tag: str, suffix: str) -> WheelPlan:
    """Plan the ROCm wheel build of the branch checked out at ``source``.

    Args:
        source: A checkout of the branch to build.
        latest_tag: Upstream's newest stable release tag, ``vX.Y.Z``.
        suffix: The development suffix of the version, ``.devN``.

    Returns:
        The plan. For a branch that lacks a build file it is not buildable,
        names the missing files and holds nothing else.

    Raises:
        PlanError: If ``latest_tag`` or ``suffix`` is malformed, or if a pin
            or a matrix value of the branch's workflow is not a string in
            YAML.
    """
    missing = [str(path) for path in BUILD_FILES if not (source / path).is_file()]
    if missing:
        return WheelPlan(False, missing, {}, [], "", "")

    workflow = yaml.load((source / BUILD_WORKFLOW).read_text(), Loader=_ActionsLoader)
    env = _strings(workflow["env"], "pin")
    matrix = [
        _strings({"python": leg["python"], "abi": leg["abi"]}, "matrix value")
        for leg in workflow["jobs"][BUILD_JOB]["strategy"]["matrix"]["include"]
    ]
    has_gpu_wheel = any(leg["abi"] == GPU_ABI for leg in matrix)
    gpu_abi = GPU_ABI if has_gpu_wheel and (source / GPU_FILE).is_file() else ""
    version = dev_version(latest_tag, suffix, env["ROCM_TORCH215_LOCAL_VERSION"])
    return WheelPlan(True, [], env, matrix, gpu_abi, version)


# The most branches one nightly builds besides the wheels branch.
MAX_BRANCHES = 12


@dataclass(frozen=True)
class BranchSelection:
    """The branches a nightly builds besides the wheels branch.

    Attributes:
        branches: The branches to build, in the order they were listed.
        absent: Listed names that are not branches of the repository.
        refused: Branches a prefix matched whose names are not plain, and so
            cannot be built.
    """

    branches: list[str]
    absent: list[str]
    refused: list[str]


def select_branches(
    patterns: list[str], heads: list[str], wheels_branch: str
) -> BranchSelection:
    """Resolve a list of branch names and prefixes against the repository.

    Args:
        patterns: Branch names, or ``<prefix>/*`` for every branch under a
            prefix.
        heads: The names of the repository's branches.
        wheels_branch: The wheels branch, which is left out of the result
            because the nightly builds it in a job of its own.

    Returns:
        The branches to build, each once; the listed names that do not exist;
        and the branches a prefix matched that are left out because their
        names are not plain. A prefix that matches nothing is not reported.

    Raises:
        PlanError: If a pattern or the wheels branch is not a plain branch
            name, if the wheels branch does not exist, or if more than
            ``MAX_BRANCHES`` branches are selected.
    """
    artifact_slug(wheels_branch)
    if wheels_branch not in heads:
        raise PlanError(f"the wheels branch {wheels_branch!r} does not exist")

    branches: list[str] = []
    absent: list[str] = []
    refused: list[str] = []
    for pattern in patterns:
        prefix = pattern.removesuffix("/*")
        if _BRANCH_NAME.fullmatch(prefix) is None:
            raise PlanError(f"not a branch name: {pattern!r}")
        if pattern.endswith("/*"):
            matches = sorted(name for name in heads if name.startswith(prefix + "/"))
        elif pattern in heads:
            matches = [pattern]
        else:
            matches = []
            absent.append(pattern)
        for name in matches:
            if _BRANCH_NAME.fullmatch(name) is None:
                # Nobody listed this name, so it does not stop the night.
                if name not in refused:
                    refused.append(name)
            elif name != wheels_branch and name not in branches:
                branches.append(name)
    if len(branches) > MAX_BRANCHES:
        raise PlanError(
            f"{len(branches)} branches selected; one run builds at most "
            f"{MAX_BRANCHES} besides the wheels branch"
        )
    return BranchSelection(branches, absent, refused)


def _names(text: str) -> list[str]:
    """Return the entries of a list file: its lines, without comments."""
    lines = (line.strip() for line in text.splitlines())
    return [line for line in lines if line and not line.startswith("#")]


def _strings(values: dict[str, object], what: str) -> dict[str, str]:
    """Return ``values`` once every one of them is a string in YAML.

    GitHub Actions and Python render a YAML number, boolean or null
    differently, so only a string reaches the build as it does in the branch's
    own runs. Quoting the value makes it one.
    """
    strings: dict[str, str] = {}
    for name, value in values.items():
        if not isinstance(value, str):
            raise PlanError(
                f"the {what} {name} is not a string in YAML ({value!r}): "
                f"quote its value in {BUILD_WORKFLOW}"
            )
        strings[name] = value
    return strings


def main(argv: list[str]) -> int:
    """Run the command line in ``argv`` and return the exit status."""
    parser = argparse.ArgumentParser(
        description="Plan a ROCm wheel build for the AMD fork's workflows."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    slug = commands.add_parser("slug", help="name a branch for artifact names")
    slug.add_argument("branch")
    plan = commands.add_parser("plan", help="plan the wheel build of a checkout")
    plan.add_argument("--source", type=Path, required=True)
    plan.add_argument("--latest-tag", required=True)
    plan.add_argument("--version-suffix", default=".dev0")
    select = commands.add_parser("select", help="choose a nightly's branches")
    select.add_argument("--list", type=Path, required=True)
    select.add_argument("--wheels-branch-file", type=Path, required=True)
    select.add_argument("--heads", type=Path, required=True)
    select.add_argument("--branches", default="")
    args = parser.parse_args(argv)

    try:
        return _run(args)
    except PlanError as error:
        print(f"::error::{error}", file=sys.stderr)
        return 1


def _run(args: argparse.Namespace) -> int:
    """Run one parsed command and return the exit status."""
    if args.command == "slug":
        print(f"slug={artifact_slug(args.branch)}")
        return 0

    if args.command == "select":
        patterns = args.branches.split() or _names(args.list.read_text())
        # One branch per line, and only "\n" ends a line: git allows other
        # line-breaking characters in a name.
        heads = [
            line.split("refs/heads/", 1)[1]
            for line in args.heads.read_text().split("\n")
            if line
        ]
        named = _names(args.wheels_branch_file.read_text())
        if len(named) != 1:
            raise PlanError(
                f"{args.wheels_branch_file} has to name exactly one branch; "
                f"it names {len(named)}"
            )
        wheels_branch = named[0]
        chosen = select_branches(patterns, heads, wheels_branch)
        for name in chosen.absent:
            print(f"::warning::{name} is listed but is not a branch", file=sys.stderr)
        for name in chosen.refused:
            print(
                f"::warning::{name!r} is not a plain branch name and is not built",
                file=sys.stderr,
            )
        print(f"wheels_branch={wheels_branch}")
        print(f"branches={json.dumps(chosen.branches)}")
        return 0

    result = plan_wheels(args.source, args.latest_tag, args.version_suffix)
    print(f"buildable={str(result.buildable).lower()}")
    print(f"missing={' '.join(result.missing)}")
    print(f"env={json.dumps(result.env)}")
    print(f"matrix={json.dumps(result.matrix)}")
    print(f"gpu_abi={result.gpu_abi}")
    print(f"version={result.version}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
