# SPDX-License-Identifier: Apache-2.0
"""Tests for the upstream sync, on real repositories in a temporary directory.

Run from the repository root:
    python -m pytest -q .github/amd/tests
"""

# Standard
from pathlib import Path
import os
import subprocess

# Third Party
import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "amd_sync_upstream.sh"
SYNC = "amd-sync/upstream-dev"


class Repos:
    """An upstream, a fork of it with a fork branch, and a clone of the fork."""

    def __init__(self, root: Path) -> None:
        self.upstream = root / "upstream.git"
        self.fork = root / "fork.git"
        self.work = root / "work"
        self._author = root / "author"
        config = root / "gitconfig"
        config.write_text("[user]\n\tname = Test\n\temail = test@example.com\n")
        self._env = {
            **os.environ,
            "GIT_CONFIG_GLOBAL": str(config),
            "GIT_CONFIG_SYSTEM": os.devnull,
        }
        self.git(root, "init", "--quiet", "--bare", "-b", "dev", str(self.upstream))
        self.git(root, "clone", "--quiet", str(self.upstream), str(self._author))
        self.git(self._author, "checkout", "--quiet", "-b", "dev")
        self.upstream_commit("base")
        self.git(root, "clone", "--quiet", "--bare", str(self.upstream), str(self.fork))
        self.git(root, "clone", "--quiet", str(self.fork), str(self.work))
        # The fork branch: upstream plus one file of the fork's own.
        self.git(self.work, "checkout", "--quiet", "-b", "dev-amd", "origin/dev")
        self.commit(self.work, "fork-file", "the fork's CI")
        self.git(self.work, "push", "--quiet", "origin", "dev-amd")

    def git(self, cwd: Path, *args: str) -> str:
        done = subprocess.run(
            ["git", *args],
            cwd=cwd,
            env=self._env,
            check=True,
            capture_output=True,
            text=True,
        )
        return done.stdout.strip()

    def commit(self, cwd: Path, name: str, message: str) -> str:
        (cwd / name).write_text(message)
        self.git(cwd, "add", name)
        self.git(cwd, "commit", "--quiet", "-m", message)
        return self.git(cwd, "rev-parse", "HEAD")

    def upstream_commit(self, name: str) -> str:
        """Add a commit to upstream's dev and return it."""
        sha = self.commit(self._author, name, f"upstream {name}")
        self.git(self._author, "push", "--quiet", "origin", "dev")
        return sha

    def fork_ref(self, branch: str) -> str:
        """Return the commit of a fork branch, or "" when it does not exist."""
        listed = self.git(
            self.fork, "for-each-ref", "--format=%(objectname)", f"refs/heads/{branch}"
        )
        return listed

    def sync(self) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["bash", str(SCRIPT)],
            cwd=self.work,
            env={
                **self._env,
                "UPSTREAM_URL": str(self.upstream),
                "UPSTREAM_BRANCH": "dev",
                "MIRROR_BRANCH": "dev",
                "FORK_BRANCH": "dev-amd",
                "SYNC_BRANCH": SYNC,
            },
            capture_output=True,
            text=True,
        )

    def merge_into_fork_branch(self, branch: str) -> None:
        """Merge a fork branch into dev-amd, as a maintainer does by pull request."""
        self.git(self.work, "fetch", "--quiet", "origin")
        self.git(self.work, "checkout", "--quiet", "-B", "dev-amd", "origin/dev-amd")
        self.git(
            self.work,
            "merge",
            "--quiet",
            "--no-ff",
            "-m",
            f"merge {branch}",
            f"origin/{branch}",
        )
        self.git(self.work, "push", "--quiet", "origin", "dev-amd")


@pytest.fixture
def repos(tmp_path: Path) -> Repos:
    return Repos(tmp_path)


def test_new_upstream_commits_reach_the_mirror_and_the_sync_branch(
    repos: Repos,
) -> None:
    """The mirror follows upstream; the sync branch offers it to the fork branch."""
    fork_branch = repos.fork_ref("dev-amd")
    tip = repos.upstream_commit("one")

    done = repos.sync()

    assert done.returncode == 0, done.stderr
    assert done.stdout.splitlines()[-1] == "behind=true"
    assert repos.fork_ref("dev") == tip
    assert repos.fork_ref(SYNC) == tip
    assert repos.fork_ref("dev-amd") == fork_branch


def test_nothing_to_do_when_the_fork_branch_has_upstream(repos: Repos) -> None:
    """No sync branch, so no pull request, while nothing is missing."""
    done = repos.sync()

    assert done.returncode == 0, done.stderr
    assert done.stdout.splitlines()[-1] == "behind=false"
    assert repos.fork_ref(SYNC) == ""


def test_mirror_with_a_commit_of_its_own_stops_the_sync(repos: Repos) -> None:
    """A mirror that diverged is repaired by hand, never overwritten."""
    repos.git(repos.work, "checkout", "--quiet", "-B", "dev", "origin/dev")
    stray = repos.commit(repos.work, "stray", "an AMD commit on the mirror")
    repos.git(repos.work, "push", "--quiet", "origin", "dev")
    repos.upstream_commit("one")

    done = repos.sync()

    assert done.returncode != 0
    assert "dev" in done.stderr and "upstream lacks" in done.stderr
    assert repos.fork_ref("dev") == stray
    assert repos.fork_ref(SYNC) == ""


def test_sync_branch_follows_upstream_until_it_is_merged(repos: Repos) -> None:
    """An open pull request picks up the upstream commits of later nights."""
    repos.upstream_commit("one")
    assert repos.sync().returncode == 0
    tip = repos.upstream_commit("two")

    done = repos.sync()

    assert done.returncode == 0, done.stderr
    assert repos.fork_ref(SYNC) == tip


def test_conflict_being_resolved_on_the_sync_branch_is_left_alone(
    repos: Repos,
) -> None:
    """A maintainer's merge on the sync branch survives the next night."""
    repos.upstream_commit("one")
    assert repos.sync().returncode == 0
    repos.git(repos.work, "fetch", "--quiet", "origin")
    repos.git(repos.work, "checkout", "--quiet", "-B", SYNC, f"origin/{SYNC}")
    repos.git(
        repos.work, "merge", "--quiet", "--no-ff", "-m", "resolve", "origin/dev-amd"
    )
    resolved = repos.git(repos.work, "rev-parse", "HEAD")
    repos.git(repos.work, "push", "--quiet", "origin", SYNC)
    tip = repos.upstream_commit("two")

    done = repos.sync()

    assert done.returncode == 0, done.stderr
    assert done.stdout.splitlines()[-1] == "behind=true"
    assert repos.fork_ref("dev") == tip
    assert repos.fork_ref(SYNC) == resolved
    assert "::warning::" in done.stderr


def test_merged_sync_branch_starts_again_from_upstream(repos: Repos) -> None:
    """Once its merge is in the fork branch, the sync branch is upstream again."""
    repos.upstream_commit("one")
    assert repos.sync().returncode == 0
    repos.git(repos.work, "fetch", "--quiet", "origin")
    repos.git(repos.work, "checkout", "--quiet", "-B", SYNC, f"origin/{SYNC}")
    repos.git(
        repos.work, "merge", "--quiet", "--no-ff", "-m", "resolve", "origin/dev-amd"
    )
    repos.git(repos.work, "push", "--quiet", "origin", SYNC)
    repos.merge_into_fork_branch(SYNC)
    tip = repos.upstream_commit("two")

    done = repos.sync()

    assert done.returncode == 0, done.stderr
    assert done.stdout.splitlines()[-1] == "behind=true"
    assert repos.fork_ref(SYNC) == tip
