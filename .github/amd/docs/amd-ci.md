# AMD CI on the ROCm fork

This is for maintainers of AMD's fork of LMCache, `AMD-Ecosystem/LMCache`. It
covers the branches, the `AMD ROCm Wheels` workflow
([`amd-rocm-wheels.yml`](../../workflows/amd-rocm-wheels.yml)), the
`AMD Nightly` workflow ([`amd-nightly.yml`](../../workflows/amd-nightly.yml))
that runs it on every branch, and the repository settings the fork needs. The
fork's front page is [`.github/README.md`](../../README.md).

## Branches

| Branch | Holds | Changes by |
| --- | --- | --- |
| `dev` | An exact copy of upstream `LMCache/LMCache` `dev`. No AMD commits, ever. | The nightly fast-forwards it. |
| `dev-amd` | Upstream `dev` plus the fork's own files: the workflows, their scripts and these documents. No change to LMCache itself. | Pull requests only. Nothing pushes to it, neither a person nor a workflow. |
| `for-upstream/<name>` | A change to LMCache itself, based on `dev`, until upstream takes it. | Whoever prepares the change for upstream. |
| `amd-sync/upstream-dev` | The head of the pull request that brings new upstream commits into `dev-amd`. | The nightly, and a maintainer who has a conflict to resolve. |

The fork's own files are `.github/README.md`, everything under `.github/amd/`
and the workflows named `.github/workflows/amd-*.yml`. Keep new ones at paths
upstream does not use: a file upstream also has will conflict on every merge
of upstream that touches it.

Upstream's own workflows and scripts are not fork files, even when the change
to them is AMD's. A new ROCm wheel build in `.github/workflows/` is a change
to LMCache: it goes on a `for-upstream/` branch and reaches `dev-amd` only
through upstream.

Merge every pull request into `dev-amd` with a merge commit. After a squash
or a rebase of the sync pull request `dev-amd` still lacks upstream's commits,
and the next night opens the same pull request again.

### The wheels branch

[`.github/amd/wheels-branch.txt`](../wheels-branch.txt) names one branch,
today `for-upstream/ci/rocm-emulated-gpu-test`. It is the branch:

- whose nightly wheels are published, when it passed;
- that the nightly always builds;
- that `AMD ROCm Wheels` builds when it is given no ref, which is what a pull
  request into `dev-amd` does.

It has to be able to build ROCm wheels: a run that finds it cannot fails
instead of skipping it, whether the run was given no ref or this branch by
name.

To change it, put the other branch's name in the file by pull request into
`dev-amd`. The name becomes `dev` once upstream has both changes this branch
holds: the ROCm 10.2 wheel build and the emulated-GPU test. The nightly
wheels are then built from upstream's `dev` of that night.

Only one branch is published. A second `for-upstream/` branch is built and
tested by the nightly on its own, so its wheels do not contain the wheels
branch's change and are not published. To publish two changes together, put
both on the wheels branch.

## Setting the fork up

Once, in this order:

1. Create `dev-amd` at the commit of upstream `dev`.
2. Push the wheel build, which is meant for upstream, as the `for-upstream/`
   branch that `wheels-branch.txt` names. It is not merged into `dev-amd`.
3. Merge the pull requests that add the fork's files into `dev-amd`.
4. Make `dev-amd` the default branch and protect it: require a pull request,
   do not require linear history.
5. Apply the rest of the settings below: enable Actions, set the variable and
   the secret, and disable the upstream workflows that cannot work here.
6. Start `AMD Nightly` once by hand.

## What `AMD ROCm Wheels` does

It builds LMCache's ROCm wheels from one branch and tests them. Its jobs:

1. **Plan.** Checks the branch out and reads its
   `.github/workflows/build_rocm_torch215_artifacts.yml`, the workflow
   upstream runs for this wheel: the top-level `env` gives the pins (ROCm,
   PyTorch, GPU targets, build image) and the build job's matrix gives the
   CPython versions. Nothing is pinned a second time in the fork.
2. **Build (`<abi>`).** One job per CPython version. It runs the branch's own
   `build_rocm_torch215_wheel.sh` in the build image, then installs the wheel
   into a second container that holds only PyTorch and runs the branch's
   `validate_rocm_torch_wheel.py` there, which imports the native extensions
   and checks the ABI. The wheel is the artifact
   `amd-rocm-wheels+<branch>+<abi>`, with each `/` of the branch as `+`.
3. **Emulated gfx1250.** Boots a QEMU guest with
   [qemu-tool-action](https://github.com/sbates130272/qemu-tool-action), whose
   rocjitsu device presents an emulated gfx1250 to the guest's `amdgpu`
   driver, and runs the branch's `test_rocm_wheel_on_gpu.sh` there: the
   wheel's kernels copy a KV block to host memory and back. The guest image
   ships CPython 3.14, so this is the cp314 wheel. The emulation is
   functional and says nothing about speed.

The source and the scripts are the branch's. The workflow file, the plan
script and the guest definition are those of the commit the run is started
at.

A branch that lacks one of the files the build runs cannot build ROCm wheels.
It is skipped with a notice that names the files, and the run succeeds. The
wheels branch is the exception: the run fails. The files are `BUILD_FILES` in
[`amd_wheel_plan.py`](../scripts/amd_wheel_plan.py). One of them,
`rocm_wheel_smoke_requirements.txt`, is not part of upstream's wheel-build
change: it arrives with the emulated-GPU change. A branch that holds the
wheel build alone is therefore skipped as well.

A branch that has every build file but not `test_rocm_wheel_on_gpu.sh`, or
that builds no cp314 wheel, is built and import-tested, and the guest is not
booted.

A branch name has to be plain to be built: parts of letters, digits, `.`, `_`
and `-`, each starting with a letter or a digit, joined by `/`. The name
becomes part of artifact names and of shell commands, and a run given any
other name fails in its first job.

A pin has to be a string in YAML, as every pin of the wheels branch is: a
number, a flag or an empty value has to be quoted. GitHub Actions and the
plan script render the other YAML types differently, so the plan refuses
them instead of handing the build a value its own runs would not get.

The wheels are versioned `X.Y.(Z+1).devN+<local>`. `X.Y.Z` is upstream's
newest stable release tag, read from `LMCache/LMCache` when the run starts,
so a fork build sorts after that release and before the next one. `N` is `0`
unless the run is given a `version-suffix`. `<local>` is the label the
branch's workflow gives the wheel, today `rocm10.2.0.torch2.15`.

The build image is the one the branch's workflow names, `ubuntu:24.04` today.
The fork has no registry login, and each registry that serves that image
turns away anonymous pulls from hosted runners at times: Docker Hub did on
2026-12-16 and Amazon ECR Public on 2026-12-22. So the build tries Google's
mirror of Docker Hub, Docker's copy on ECR Public and Docker Hub itself in
turn, for three rounds at most, and runs the first copy it gets. The three
serve the same image. The guest job still makes one anonymous pull from
Docker Hub that has no such fallback: qemu-tool builds a small helper image
from `alpine` on the runner.

Every branch this workflow builds is trusted as much as `dev-amd`: the build
runs the branch's own scripts. It has no secret and a read-only token, but
only start a run on a branch whose contents you would merge.

## What the nightly does

`AMD Nightly` runs once a night, at 09:17 UTC, and from the "Run workflow"
button. Its jobs:

1. **Sync with upstream.** Fast-forwards `dev` to upstream `dev`. When `dev`
   then has commits that `dev-amd` lacks, it moves `amd-sync/upstream-dev` to
   the tip of `dev` and makes sure one pull request from that branch into
   `dev-amd` is open. It never merges, approves or auto-merges that pull
   request, and never pushes to `dev-amd`.
2. **Select the branches.** Reads
   [`.github/amd/nightly-branches.txt`](../nightly-branches.txt) and
   `wheels-branch.txt` from the default branch and resolves them against the
   repository's branches.
3. **Wheels branch.** One call of `AMD ROCm Wheels` on the wheels branch.
4. **`<branch>`.** One call of `AMD ROCm Wheels` on each other branch the list
   selects.
5. **Publish the nightly wheels.** On a scheduled run in which the wheels
   branch passed, puts that night's wheels on the
   [nightly pre-release](#the-nightly-wheels) and removes the previous
   night's.

Every branch is built as it is that night. The nightly does not rebase a
branch or merge `dev` into it, so a wheel holds upstream's `dev` as of the
branch's own base, plus the branch's change. Nothing merges two branches into
one build. The builds do not wait for the sync, and run whether or not it
worked and whether or not the sync pull request has been merged.

All wheels of one night carry one version, `X.Y.(Z+1).dev<YYYYMMDD>+<local>`,
with the UTC date the run started.

The run fails when the sync fails, when the wheels branch does not pass, or
when another branch that can build ROCm wheels does not pass. A branch that cannot build them is
skipped with a notice and does not fail the run. That is `dev` today:
upstream has neither the ROCm 10.2 wheel build nor the emulated-GPU test, and
the plan needs a file from each. The skip ends by itself once upstream has
both.

### The nightly wheels

The wheels branch's wheels go out as a GitHub pre-release, not to PyPI. The
release is named after the wheel variant, `nightly-<local>`, today
[`nightly-rocm10.2.0.torch2.15`](https://github.com/AMD-Ecosystem/LMCache/releases/tag/nightly-rocm10.2.0.torch2.15).
Upstream publishes its own nightly variants the same way: one pre-release per
variant, installed with `--find-links` from its assets. The release notes
give the two commands that install a wheel: AMD's PyTorch from AMD's index,
then the wheel by its exact version.

[`amd_publish_nightly.sh`](../scripts/amd_publish_nightly.sh) does the
publishing. The first night creates the release. Each later night uploads its
wheels, rewrites the title and the notes, and only then removes the wheels of
earlier nights. A wheel is uploaded once and never replaced. The release is
therefore never without wheels, it holds one night once a publication has
finished, and a publication that fails part-way leaves the previous night's
wheels in place. The script refuses a wheel that is not of the night's
version.

A version is published once. Publishing the same version again, which a
second run with `-f publish=true` on one UTC day does, replaces none of its
wheels, whatever commit that run built. It only completes a publication that
was cut short: it uploads a wheel that is missing and removes the wheels of
earlier nights. To publish other wheels under that day's version, delete its
wheels from the release by hand first.

The title and the notes are written whenever a wheel is uploaded, and also
when every wheel is there but the notes do not name the version; notes that
name it are otherwise left as they are. Notes describe the run that wrote
them. If the wheels branch moved between two runs on one day, they can
therefore name a later commit than the one the wheels on the release were
built from.

A night in which the wheels branch does not pass publishes nothing, and the
previous night's wheels stay. A run started by hand publishes only with
`-f publish=true`. A wheels branch whose workflow gives the wheel another
local version label publishes under a release of that name; the old release
stays until someone deletes it.

The release's tag is only its handle. It stays on the commit of `dev-amd` at
which the release was first created, not on the commit the wheels were built
from, which the notes name. The workflow's token cannot put it there: GitHub
lets no workflow token create a tag on a commit whose workflow files differ
from the default branch's, and the wheels branch carries its own.

### The sync pull request

- Merge it with a merge commit, like every pull request into `dev-amd`.
- To resolve a conflict, merge `dev-amd` into `amd-sync/upstream-dev` and
  push. `dev` is not touched. The nightly then leaves the branch alone, with
  a warning, until the pull request is merged; upstream commits that arrive
  in the meantime come with the next pull request.
- After the merge the nightly moves `amd-sync/upstream-dev` back to the tip
  of `dev` the next time `dev-amd` is behind.
- The sync fails, and pushes nothing, when `dev` has a commit that upstream
  lacks. Reset `dev` to upstream by hand to repair it.
- The pull request's author is the owner of `AMD_SYNC_TOKEN`. If `dev-amd`
  requires an approving review, that person cannot be the one who approves.
- Pull-request workflows run on it as on any other pull request, because the
  token is not the workflow's own.

### Adding a branch

Add its name on a line of `nightly-branches.txt` on `dev-amd`. A name has to
be plain, as for any branch the wheel workflow builds; a line that is not
fails the run. A listed branch that does not exist is skipped with a warning.

A line ending in `/*` stands for every branch under that prefix. The list has
`for-upstream/*`, so a branch pushed as `for-upstream/<name>` is built and
tested the same night with no change to the list. Anyone who can push a
branch under a listed prefix can therefore have it built; see the note on
trust above. A branch under a prefix whose name is not plain is left out with
a warning. At most twelve branches are built in one run besides the wheels
branch, and the run fails when the list selects more.

## Repository settings

| Setting | Value | Why |
| --- | --- | --- |
| Default branch | `dev-amd` | GitHub runs scheduled workflows from the default branch only, shows its `.github/README.md` on the front page, and offers it as the base of a new pull request. |
| Branch protection on `dev-amd` | Pull request required, linear history not required | See [Branches](#branches). |
| Actions | Enabled, and the `AMD Nightly` schedule enabled | Workflows are off in a fork until an administrator enables them on the Actions tab. GitHub also switches a schedule off after 60 days without activity in the repository. |
| Variable `AMD_NIGHTLY_ENABLED` | `true` | The nightly checks it on a scheduled run. A fork of this fork has the same default branch and would otherwise run the schedule too. A run started by hand does not need it. |
| Secret `AMD_SYNC_TOKEN` | See below | The sync job's pushes and its pull request. |

`AMD_SYNC_TOKEN` is a fine-grained personal access token whose resource owner
is the organisation, limited to this repository, with:

- **Contents: read and write**, to push `dev` and `amd-sync/upstream-dev`.
- **Workflows: read and write**, because upstream's commits change files
  under `.github/workflows`, and GitHub refuses such a push without it. This
  is why the workflow's own token cannot do the sync: it can never have this
  permission.
- **Pull requests: read and write**, to open the sync pull request.

Without the secret the sync job warns and does nothing, and everything else
still runs. The token expires; the sync then fails until the secret is
replaced. The sync job is the only user of the secret. Everything else runs
with the workflow's own token, which is read-only except in the publish job:
that one has `contents: write`, to create the pre-release and to change it.

An upstream workflow with a schedule runs from the default branch of any
repository in which it is enabled, and most have no check for the repository
they run in. GitHub may leave a schedule off in a fork until someone enables
it; the Actions tab shows each workflow's state. Three need secrets the fork
does not have and fail on every run. They are disabled here:

| Workflow | Name on the Actions tab | In a fork |
| --- | --- | --- |
| `nightly_build.yml` | Build nightly container image of latest code | Fails each night in several jobs that need upstream's secrets or its artifacts. The image build alone runs for about two hours before it fails at the Docker Hub push. |
| `operator_nightly.yml` | Operator: Nightly | Fails each night at the Docker Hub login. |
| `translate_doc_zh.yml` | Update Chinese Documentation Translations | Fails each week at its translation step, which needs upstream's API key. |

To disable a workflow, open it on the Actions tab and choose "Disable
workflow" from the menu at the top right, or run
`gh workflow disable <file>`.

Three others run without failing and are left on. Each acts on the fork:

- `stale_bot.yml` (Close stale issues and PRs) labels an issue or a pull
  request of the fork stale after 60 days without activity and closes it 30
  days later.
- `sync_torch_version.yml` (Sync Torch Version) can open a pull request into
  `dev`. Do not merge it: `dev` only ever takes upstream's commits.
- `scorecard.yml` (Scorecard supply-chain security) publishes an OpenSSF
  Scorecard result for the fork.

`codeql.yml` needs no secret either. `weekly_full_build.yml` checks the
repository itself and does nothing outside upstream.

A push made with `AMD_SYNC_TOKEN` starts workflows like any other push, so
the upstream workflows that run on a push to `dev` start in this fork each
time the mirror moves. Disable the two that cannot work here:

```bash
gh workflow disable publish.yml    # builds every wheel; only upstream may publish them
gh workflow disable build_doc.yml  # pushes the documentation site, needs upstream's token
```

Most of upstream's pull-request workflows start only for a pull request into
`dev` or a `release-` branch, so they do not run on one into `dev-amd`.
`code_quality_checks.yml` starts for any base branch and does run: a pull
request into `dev-amd` has to pass the same `pre-commit` hooks as one to
upstream.

## Pull requests into `dev-amd`

A pull request that changes anything under `.github/amd/` or a workflow named
`amd-*.yml` starts `AMD CI Tests`
([`amd-ci-tests.yml`](../../workflows/amd-ci-tests.yml)): the unit tests under
`.github/amd/tests` and `actionlint` over the fork's workflows. It builds no
wheel.

A pull request that changes `amd-rocm-wheels.yml`, the plan script or
`wheels-branch.txt` also starts `AMD ROCm Wheels`. The pull request holds no
wheel build of its own, so the workflow builds the wheels branch and tests it
with the pull request's workflow file, plan script and guest definition. A
change to the CI is tried end to end this way before it is merged.

A change to LMCache itself does not start `AMD ROCm Wheels`: the workflow is
on `dev-amd` only, so neither a push to a `for-upstream/` branch nor a pull
request into one runs it.

## Running one branch by hand

For the wheel workflow alone:

```bash
gh workflow run amd-rocm-wheels.yml -f ref=<branch with the change>
```

Both inputs are optional. Without `ref` the workflow builds the wheels
branch; `version-suffix`, as `.devN`, replaces the `.dev0` of the version.

For the nightly on chosen branches:

```bash
gh workflow run amd-nightly.yml -f branches="for-upstream/<name> dev"
```

`branches` is a list separated by spaces and replaces `nightly-branches.txt`
for that run. The wheels branch is built as well, whatever the list holds.
Add `-f skip-sync=true` to leave upstream alone, and `-f publish=true` to
publish the wheels branch's wheels as a scheduled run does.

GitHub offers a workflow this way once its file is on the default branch.
