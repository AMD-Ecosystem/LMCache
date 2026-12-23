# LMCache on AMD: the ROCm fork

[![AMD Nightly](https://img.shields.io/github/actions/workflow/status/AMD-Ecosystem/LMCache/amd-nightly.yml?branch=dev-amd&label=nightly&style=flat-square)](https://github.com/AMD-Ecosystem/LMCache/actions/workflows/amd-nightly.yml)
[![Nightly wheels](https://img.shields.io/badge/nightly%20wheels-ROCm%2010.2%20%C2%B7%20torch%202.15-ED1C24?style=flat-square)](https://github.com/AMD-Ecosystem/LMCache/releases/tag/nightly-rocm10.2.0.torch2.15)
[![Last commit](https://img.shields.io/github/last-commit/AMD-Ecosystem/LMCache/dev-amd?label=last%20commit&style=flat-square)](https://github.com/AMD-Ecosystem/LMCache/commits/dev-amd)

This repository is AMD's fork of [LMCache](https://github.com/LMCache/LMCache).
You are reading the `dev-amd` branch, which is upstream LMCache's `dev` plus
the files AMD keeps in this fork. AMD's changes to LMCache itself are not on
this branch: each lives on a `for-upstream/` branch until upstream takes it.

LMCache itself is described in the [project README](../README.md): what it
is, how to install it and how to use it. This page covers only what differs in
the fork: how its branches are laid out, how it stays in step with upstream,
how to contribute to it, and the nightly ROCm wheels it publishes.

GitHub shows this file instead of the project README because it lives in
`.github/`. Upstream has no file at this path, so the two never conflict.

## Layout

| Branch | Holds |
| --- | --- |
| `dev` | An exact copy of upstream `LMCache/LMCache` `dev`. It never holds an AMD commit. |
| `dev-amd` | Upstream `dev` plus the fork's own files. It holds no change to LMCache itself. |
| `for-upstream/<name>` | A change to LMCache itself, based on `dev` and proposed to upstream from there. |
| `amd-sync/upstream-dev` | The head of the pull request that brings new upstream commits into `dev-amd`. |

AMD's work is kept in two places:

- **Changes meant for upstream** are on `for-upstream/` branches: ROCm support
  in LMCache itself, including the workflows and scripts under `.github/` that
  upstream runs. Each branch is based on `dev`, so it holds nothing but
  upstream and that one change.
- **Files that stay in the fork** are on `dev-amd`, and are all that `dev-amd`
  adds to upstream: this file, everything under `.github/amd/`, and the
  workflows named `.github/workflows/amd-*.yml`. They sit at paths upstream
  does not use, so that merging upstream does not conflict with them.

## Staying in step with upstream

Upstream changes arrive through `dev`, once a night:

1. The `AMD Nightly` workflow fast-forwards `dev` to upstream `dev`.
2. When `dev` then has commits that `dev-amd` lacks, the workflow moves
   `amd-sync/upstream-dev` to the tip of `dev` and makes sure one pull request
   from that branch into `dev-amd` is open.
3. A maintainer reviews and merges that pull request, with a merge commit.
   The workflow never merges it.

If upstream conflicts with one of the fork's files, merge `dev-amd` into
`amd-sync/upstream-dev`, resolve the conflict there and push. `dev` stays
untouched.

## Contributing

A change to the fork's own files is a pull request against `dev-amd`. A change
to LMCache itself goes on a `for-upstream/` branch based on `dev`, not into
`dev-amd`, and is proposed to `LMCache/LMCache` from that branch under
[upstream's contribution rules](../CONTRIBUTING.md). Do not commit to `dev`,
and do not push to `dev-amd`: it changes by pull request only.

Once upstream merges a change it comes back through the nightly sync, first
to `dev` and then to `dev-amd`, and the `for-upstream/` branch is no longer
needed.

## Nightly tests and wheels

Each night `AMD Nightly` builds LMCache's ROCm wheels from `dev` and from
every `for-upstream/` branch and tests them, first by importing them in a
clean container and then by running their kernels on an emulated AMD GPU in a
QEMU guest. A branch that cannot build ROCm wheels yet is skipped; that is
`dev` until upstream has both the ROCm 10.2 wheel build and its emulated-GPU
test.

One branch is published: the wheels branch, named in
[`amd/wheels-branch.txt`](amd/wheels-branch.txt). Its wheels from a night
that passed go on the pre-release
[`nightly-rocm10.2.0.torch2.15`](https://github.com/AMD-Ecosystem/LMCache/releases/tag/nightly-rocm10.2.0.torch2.15),
where they replace the previous night's. They are not on PyPI. They are built for ROCm 10.2 against AMD's PyTorch 2.15
and need exactly that PyTorch; the release page gives the commands that
install both.

To build and test a branch without waiting for the night:

```bash
gh workflow run amd-rocm-wheels.yml -f ref=<branch with the change>
```

More detail, for maintainers of the fork:
[AMD CI on the ROCm fork](amd/docs/amd-ci.md).
