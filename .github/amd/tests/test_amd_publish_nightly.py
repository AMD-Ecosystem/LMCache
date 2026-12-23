# SPDX-License-Identifier: Apache-2.0
"""Tests for the nightly publication, against a stand-in for ``gh``.

Run from the repository root:
    python -m pytest -q .github/amd/tests
"""

# Standard
from pathlib import Path
import os
import subprocess

# Third Party
import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "amd_publish_nightly.sh"

VERSION = "0.5.10.dev20261222+rocm10.2.0.torch2.15"
TAG = "nightly-rocm10.2.0.torch2.15"
TONIGHT = [
    f"lmcache-{VERSION}-cp312-cp312-manylinux_2_39_x86_64.whl",
    f"lmcache-{VERSION}-cp314-cp314-manylinux_2_39_x86_64.whl",
]
LAST_NIGHT = [name.replace("dev20261222", "dev20261221") for name in TONIGHT]
TORCH_SPEC = "torch==2.15.0+rocm10.2.0"
TORCH_INDEX = "https://stable.repo.amd.com/rocm/whl-next/"
ASSETS_URL = "https://github.com/AMD-Ecosystem/LMCache/releases/expanded_assets"

# Records each call as one line of tab-separated arguments. It answers
# `release view` from the file GH_ASSETS, whose absence means "no release",
# or from GH_BODY when asked for the notes, and fails `release upload` when
# GH_UPLOAD_FAILS is set.
GH = r"""#!/bin/bash
printf '%s' "$1" >> "$GH_LOG"; shift
for arg in "$@"; do printf '\t%s' "${arg//$'\n'/ }" >> "$GH_LOG"; done
printf '\n' >> "$GH_LOG"
case "$1" in
  view)
    [ -e "$GH_ASSETS" ] || exit 1
    case " $* " in
      *" --json body "*) [ ! -e "$GH_BODY" ] || cat "$GH_BODY" ;;
      *" --json assets "*) cat "$GH_ASSETS" ;;
    esac ;;
  upload)
    [ -z "${GH_UPLOAD_FAILS:-}" ] || exit 1 ;;
esac
"""


class Publication:
    """A wheel directory, a stand-in ``gh`` and what it was asked to do."""

    def __init__(self, root: Path) -> None:
        self.dist = root / "dist"
        self.dist.mkdir()
        self.assets = root / "assets.txt"
        self.body = root / "body.txt"
        self._log = root / "gh.log"
        self._bin = root / "bin"
        self._bin.mkdir()
        gh = self._bin / "gh"
        gh.write_text(GH)
        gh.chmod(0o755)

    def wheels(self, names: list[str]) -> None:
        for name in names:
            (self.dist / name).touch()

    def publish(self, **extra: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["bash", str(SCRIPT), str(self.dist)],
            env={
                **os.environ,
                "PATH": f"{self._bin}:{os.environ['PATH']}",
                "GH_LOG": str(self._log),
                "GH_ASSETS": str(self.assets),
                "GH_BODY": str(self.body),
                "GH_TOKEN": "unused",
                "GITHUB_REPOSITORY": "AMD-Ecosystem/LMCache",
                "VERSION": VERSION,
                "BRANCH": "for-upstream/ci/wheels",
                "SHA": "1b85b692b0",
                "TORCH_SPEC": TORCH_SPEC,
                "TORCH_INDEX": TORCH_INDEX,
                "GPU_TARGETS": "gfx942;gfx1250",
                **extra,
            },
            capture_output=True,
            text=True,
        )

    def calls(self) -> list[list[str]]:
        """Return each ``gh release`` call as its arguments after ``release``."""
        if not self._log.exists():
            return []
        return [line.split("\t")[1:] for line in self._log.read_text().splitlines()]

    def verbs(self) -> list[str]:
        return [call[0] for call in self.calls()]


@pytest.fixture
def publication(tmp_path: Path) -> Publication:
    return Publication(tmp_path)


def _option(call: list[str], name: str) -> str:
    return call[call.index(name) + 1]


def test_first_night_creates_the_pre_release_with_install_notes(
    publication: Publication,
) -> None:
    """The release is new, a pre-release, and says how to install a wheel."""
    publication.wheels(TONIGHT)

    done = publication.publish()

    assert done.returncode == 0, done.stderr
    create = next(call for call in publication.calls() if call[0] == "create")
    assert create[1] == TAG
    assert "--prerelease" in create
    assert sorted(Path(arg).name for arg in create if arg.endswith(".whl")) == TONIGHT
    notes = Path(_option(create, "--notes-file")).read_text()
    assert "for-upstream/ci/wheels" in notes and "1b85b692b0" in notes
    assert "gfx942, gfx1250" in notes
    assert f'pip install --index-url {TORCH_INDEX} "{TORCH_SPEC}"\n' in notes
    assert f"pip install lmcache=={VERSION} --no-deps \\\n" in notes
    assert f"  --find-links {ASSETS_URL}/{TAG}\n" in notes
    assert "delete-asset" not in publication.verbs()


def test_later_night_uploads_before_it_removes_last_night(
    publication: Publication,
) -> None:
    """Tonight's wheels are in place before any of last night's goes."""
    publication.wheels(TONIGHT)
    publication.assets.write_text("\n".join(LAST_NIGHT) + "\n")

    done = publication.publish()

    assert done.returncode == 0, done.stderr
    verbs = publication.verbs()
    assert "create" not in verbs
    upload = publication.calls()[verbs.index("upload")]
    assert sorted(Path(arg).name for arg in upload if arg.endswith(".whl")) == TONIGHT
    # Nothing is replaced in place: that would delete an asset first.
    assert "--clobber" not in upload
    removed = [call[2] for call in publication.calls() if call[0] == "delete-asset"]
    assert sorted(removed) == LAST_NIGHT
    assert verbs.index("upload") < verbs.index("delete-asset")
    edit = next(call for call in publication.calls() if call[0] == "edit")
    assert _option(edit, "--title").endswith("rocm10.2.0.torch2.15")
    assert VERSION in Path(_option(edit, "--notes-file")).read_text()
    # A draft that an interrupted first night left behind is published.
    assert "--draft=false" in edit


def test_version_is_published_once(publication: Publication) -> None:
    """A second publication of one version leaves its wheels and notes alone."""
    publication.wheels(TONIGHT)
    publication.assets.write_text("\n".join(TONIGHT) + "\n")
    publication.body.write_text(f"pip install lmcache=={VERSION} --no-deps \\\n")

    done = publication.publish()

    assert done.returncode == 0, done.stderr
    assert "::notice::" in done.stdout
    verbs = publication.verbs()
    assert "upload" not in verbs and "delete-asset" not in verbs
    edit = next(call for call in publication.calls() if call[0] == "edit")
    assert "--draft=false" in edit
    assert "--notes-file" not in edit and "--title" not in edit


def test_publication_cut_before_its_notes_gets_them(
    publication: Publication,
) -> None:
    """Wheels that went up without their notes are not left under last night's."""
    publication.wheels(TONIGHT)
    publication.assets.write_text("\n".join([*LAST_NIGHT, *TONIGHT]) + "\n")
    last_version = VERSION.replace("dev20261222", "dev20261221")
    publication.body.write_text(f"pip install lmcache=={last_version} --no-deps \\\n")

    done = publication.publish()

    assert done.returncode == 0, done.stderr
    verbs = publication.verbs()
    assert "upload" not in verbs
    edit = next(call for call in publication.calls() if call[0] == "edit")
    assert "--draft=false" in edit
    assert VERSION in Path(_option(edit, "--notes-file")).read_text()
    removed = [call[2] for call in publication.calls() if call[0] == "delete-asset"]
    assert sorted(removed) == LAST_NIGHT
    assert verbs.index("edit") < verbs.index("delete-asset")


def test_publication_that_was_cut_short_is_completed(
    publication: Publication,
) -> None:
    """Only the wheel that is missing goes up; the one in place is not touched."""
    publication.wheels(TONIGHT)
    publication.assets.write_text("\n".join([TONIGHT[0], *LAST_NIGHT]) + "\n")

    done = publication.publish()

    assert done.returncode == 0, done.stderr
    upload = next(call for call in publication.calls() if call[0] == "upload")
    assert [Path(arg).name for arg in upload if arg.endswith(".whl")] == [TONIGHT[1]]
    removed = [call[2] for call in publication.calls() if call[0] == "delete-asset"]
    assert sorted(removed) == LAST_NIGHT


def test_failed_upload_leaves_last_night_in_place(publication: Publication) -> None:
    """A night that cannot upload removes nothing and rewrites nothing."""
    publication.wheels(TONIGHT)
    publication.assets.write_text("\n".join(LAST_NIGHT) + "\n")

    done = publication.publish(GH_UPLOAD_FAILS="1")

    assert done.returncode != 0
    assert "delete-asset" not in publication.verbs()
    assert "edit" not in publication.verbs()


@pytest.mark.parametrize(
    "names",
    [[], [TONIGHT[0], LAST_NIGHT[1]], [TONIGHT[0], "lmcache-0.5.9-cp312-cp312-x.whl"]],
)
def test_nothing_is_published_unless_every_wheel_is_of_the_version(
    publication: Publication, names: list[str]
) -> None:
    """No wheel, or one of another build, stops the publication before gh."""
    publication.wheels(names)

    done = publication.publish()

    assert done.returncode != 0
    assert publication.calls() == []
