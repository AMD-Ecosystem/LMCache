# LMCache on AMD: the ROCm fork

This repository is AMD's fork of [LMCache](https://github.com/LMCache/LMCache).
You are reading the `dev-amd` branch, which is upstream LMCache's `dev` plus
the files AMD keeps in this fork. AMD's changes to LMCache itself are not on
this branch: each lives on a `for-upstream/` branch until upstream takes it.

LMCache itself is described in the [project README](../README.md): what it
is, how to install it and how to use it. This page covers only what differs in
the fork: how its branches are laid out and how to contribute to it.

GitHub shows this file instead of the project README because it lives in
`.github/`. Upstream has no file at this path, so the two never conflict.

## Layout

| Branch | Holds |
| --- | --- |
| `dev` | An exact copy of upstream `LMCache/LMCache` `dev`. It never holds an AMD commit. |
| `dev-amd` | Upstream `dev` plus the fork's own files. It holds no change to LMCache itself. |
| `for-upstream/<name>` | A change to LMCache itself, based on `dev` and proposed to upstream from there. |

AMD's work is kept in two places:

- **Changes meant for upstream** are on `for-upstream/` branches: ROCm support
  in LMCache itself, including the workflows and scripts under `.github/` that
  upstream runs. Each branch is based on `dev`, so it holds nothing but
  upstream and that one change.
- **Files that stay in the fork** are on `dev-amd`, and are all that `dev-amd`
  adds to upstream: this file, everything under `.github/amd/`, and the
  workflows named `.github/workflows/amd-*.yml`. They sit at paths upstream
  does not use, so that merging upstream does not conflict with them.

## Contributing

A change to the fork's own files is a pull request against `dev-amd`. A change
to LMCache itself goes on a `for-upstream/` branch based on `dev`, not into
`dev-amd`, and is proposed to `LMCache/LMCache` from that branch under
[upstream's contribution rules](../CONTRIBUTING.md). Do not commit to `dev`.

Once upstream merges a change it comes back through `dev`, and the
`for-upstream/` branch is no longer needed.

## ROCm wheels

The `AMD ROCm Wheels` workflow builds LMCache's ROCm wheels from a
`for-upstream/` branch and tests them, first by importing them in a clean
container and then by running their kernels on an emulated AMD GPU in a QEMU
guest. The `AMD Nightly` workflow runs it once a night on every
`for-upstream/` branch. To build and test a branch before then:

```bash
gh workflow run amd-rocm-wheels.yml -f ref=<branch with the change>
```

More detail, for maintainers of the fork:
[AMD CI on the ROCm fork](amd/docs/amd-ci.md).
