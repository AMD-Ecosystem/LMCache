# AMD CI on the ROCm fork

This is for maintainers of AMD's fork of LMCache, `AMD-Ecosystem/LMCache`. It
covers the branches and the repository settings the fork needs. The fork's
front page is [`.github/README.md`](../../README.md).

## Branches

| Branch | Holds | Changes by |
| --- | --- | --- |
| `dev` | An exact copy of upstream `LMCache/LMCache` `dev`. No AMD commits, ever. | Fast-forward to upstream only. |
| `dev-amd` | Upstream `dev` plus the fork's own files: the workflows, their scripts and these documents. No change to LMCache itself. | Pull requests only. |
| `for-upstream/<name>` | A change to LMCache itself, based on `dev`, until upstream takes it. | Whoever prepares the change for upstream. |

The fork's own files are `.github/README.md`, everything under `.github/amd/`
and the workflows named `.github/workflows/amd-*.yml`. Keep new ones at paths
upstream does not use: a file upstream also has will conflict on every merge
of upstream that touches it.

Upstream's own workflows and scripts are not fork files, even when the change
to them is AMD's. A new ROCm wheel build in `.github/workflows/` is a change
to LMCache: it goes on a `for-upstream/` branch and reaches `dev-amd` only
through upstream.

Merge every pull request into `dev-amd` with a merge commit. A squash or a
rebase of a merge of upstream leaves `dev-amd` without upstream's commits, and
the same merge is then due again.

## Setting the fork up

Once, in this order:

1. Create `dev-amd` at the commit of upstream `dev`.
2. Merge the pull requests that add the fork's files into `dev-amd`.
3. Make `dev-amd` the default branch and protect it: require a pull request,
   do not require linear history.
4. Apply the rest of the settings below.

## Repository settings

| Setting | Value | Why |
| --- | --- | --- |
| Default branch | `dev-amd` | GitHub runs scheduled workflows from the default branch only, shows its `.github/README.md` on the front page, and offers it as the base of a new pull request. |
| Branch protection on `dev-amd` | Pull request required, linear history not required | See [Branches](#branches). |
| Actions | Enabled | Workflows are off in a fork until an administrator enables them on the Actions tab. |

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

Most of upstream's pull-request workflows start only for a pull request into
`dev` or a `release-` branch, so they do not run on one into `dev-amd`.
`code_quality_checks.yml` starts for any base branch and does run: a pull
request into `dev-amd` has to pass the same `pre-commit` hooks as one to
upstream.
