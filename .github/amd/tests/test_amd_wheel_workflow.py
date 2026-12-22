# SPDX-License-Identifier: Apache-2.0
"""Tests for the shell of AMD ROCm Wheels, run against a stand-in ``docker``.

Run from the repository root:
    python -m pytest -q .github/amd/tests
"""

# Standard
from pathlib import Path
import json
import os
import subprocess

# Third Party
import pytest
import yaml

WORKFLOW = Path(__file__).resolve().parents[2] / "workflows" / "amd-rocm-wheels.yml"

ECR = "public.ecr.aws/docker/library/ubuntu:24.04"
GCR = "mirror.gcr.io/library/ubuntu:24.04"
HUB = "docker.io/library/ubuntu:24.04"

# Records each call as one line. A pull fails when its image holds one of the
# space-separated words in DOCKER_REFUSES.
DOCKER = r"""#!/bin/bash
echo "$*" >> "$DOCKER_LOG"
if [ "$1" = pull ]; then
  for word in ${DOCKER_REFUSES:-}; do
    case "$2" in *"$word"*) echo "toomanyrequests: Rate exceeded" >&2; exit 1 ;; esac
  done
fi
"""


def _step(job: str, name: str) -> str:
    """Return the shell of one step of the workflow."""
    jobs = yaml.safe_load(WORKFLOW.read_text())["jobs"]
    return next(step["run"] for step in jobs[job]["steps"] if step.get("name") == name)


class Pull:
    """One run of the build job's pull step, and what it asked docker to do."""

    def __init__(self, root: Path, image: str, refuses: str) -> None:
        bin_dir = root / "bin"
        bin_dir.mkdir()
        docker = bin_dir / "docker"
        docker.write_text(DOCKER)
        docker.chmod(0o755)
        log = root / "docker.log"
        self._env_file = root / "github_env"
        self._env_file.touch()
        self.done = subprocess.run(
            [
                "bash",
                "--noprofile",
                "--norc",
                "-eo",
                "pipefail",
                "-c",
                _step("build", "Pull the build image"),
            ],
            env={
                **os.environ,
                "PATH": f"{bin_dir}:{os.environ['PATH']}",
                "DOCKER_LOG": str(log),
                "DOCKER_REFUSES": refuses,
                "PINS": json.dumps({"BUILD_IMAGE": image, "LC_ALL": "C"}),
                "GITHUB_ENV": str(self._env_file),
                "PULL_RETRY_SECONDS": "0",
            },
            capture_output=True,
            text=True,
        )
        self.calls = log.read_text().splitlines() if log.exists() else []

    @property
    def build_image(self) -> str:
        """Return the image the later steps are told to run, or ""."""
        lines = self._env_file.read_text().splitlines()
        return dict(line.split("=", 1) for line in lines).get("BUILD_IMAGE", "")


def test_official_image_comes_from_the_first_registry_that_answers(
    tmp_path: Path,
) -> None:
    """One pull when the first source answers; the steps then run that image."""
    pull = Pull(tmp_path, "ubuntu:24.04", refuses="")

    assert pull.done.returncode == 0, pull.done.stderr
    assert pull.calls == [f"pull {GCR}"]
    assert pull.build_image == GCR


def test_refused_pull_moves_on_to_the_next_registry(tmp_path: Path) -> None:
    """A registry that throttles anonymous pulls does not fail the build."""
    pull = Pull(tmp_path, "ubuntu:24.04", refuses="mirror.gcr.io public.ecr.aws")

    assert pull.done.returncode == 0, pull.done.stderr
    assert pull.calls == [f"pull {GCR}", f"pull {ECR}", f"pull {HUB}"]
    assert pull.build_image == HUB


def test_build_stops_when_no_registry_answers(tmp_path: Path) -> None:
    """Every source is tried three times, then the step fails and says why."""
    pull = Pull(tmp_path, "ubuntu:24.04", refuses="ubuntu")

    assert pull.done.returncode != 0
    assert pull.calls == [f"pull {GCR}", f"pull {ECR}", f"pull {HUB}"] * 3
    assert pull.build_image == ""
    assert "::error::" in pull.done.stdout + pull.done.stderr


@pytest.mark.parametrize("image", ["ghcr.io/amd/base:1", "rocm/dev-ubuntu-24.04:7.2"])
def test_image_that_is_not_an_official_one_is_pulled_as_named(
    tmp_path: Path, image: str
) -> None:
    """Only an official image has the copies; any other name is used as is."""
    pull = Pull(tmp_path, image, refuses="")

    assert pull.done.returncode == 0, pull.done.stderr
    assert pull.calls == [f"pull {image}"]
    assert pull.build_image == image
