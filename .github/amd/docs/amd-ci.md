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

Upstream's scheduled workflows have no check for the repository they run in.
Once Actions is enabled they run in the fork every night, where they either
need secrets the fork does not have or act on the fork itself: the stale bot
closes its issues and pull requests, and two others open pull requests.
Disable them:

```bash
gh workflow disable nightly_build.yml       # needs upstream's Docker Hub login
gh workflow disable operator_nightly.yml    # needs upstream's Docker Hub login
gh workflow disable scorecard.yml           # needs upstream's Scorecard token
gh workflow disable stale_bot.yml           # closes stale issues and pull requests
gh workflow disable sync_torch_version.yml  # opens a pull request
gh workflow disable translate_doc_zh.yml    # opens a pull request, needs an API key
```

`codeql.yml` needs no secret and can stay on. `weekly_full_build.yml` checks
the repository itself.

Most of upstream's pull-request workflows start only for a pull request into
`dev` or a `release-` branch, so they do not run on one into `dev-amd`.
`code_quality_checks.yml` starts for any base branch and does run: a pull
request into `dev-amd` has to pass the same `pre-commit` hooks as one to
upstream.
