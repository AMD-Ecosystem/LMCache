#!/bin/bash
# Keep the fork's copy of upstream current and stage the merge into the fork
# branch.
#
# Fast-forwards the mirror branch to upstream. When the fork branch then lacks
# upstream commits, points the sync branch at upstream's tip, to be the head
# of the pull request that brings them in. Never touches the fork branch.
#
# Run in a clone whose `origin` is the fork and may be pushed to.
#
# Usage: amd_sync_upstream.sh
#
# Env:
#   UPSTREAM_URL     upstream repository
#   UPSTREAM_BRANCH  its branch                               (e.g. dev)
#   MIRROR_BRANCH    the fork's exact copy of that branch     (e.g. dev)
#   FORK_BRANCH      the branch that takes upstream by merge  (e.g. dev-amd)
#   SYNC_BRANCH      the head of that merge's pull request
#
# Prints `behind=true` or `behind=false` for GITHUB_OUTPUT: whether the fork
# branch lacks upstream commits. Exits non-zero, having pushed nothing, when
# the mirror branch holds a commit upstream lacks.
set -euo pipefail

: "${UPSTREAM_URL:?}" "${UPSTREAM_BRANCH:?}" "${MIRROR_BRANCH:?}"
: "${FORK_BRANCH:?}" "${SYNC_BRANCH:?}"

# Is the second commit an ancestor of the first?
contains() { git merge-base --is-ancestor "$2" "$1"; }

git fetch --quiet --no-tags "${UPSTREAM_URL}" "refs/heads/${UPSTREAM_BRANCH}"
upstream=$(git rev-parse FETCH_HEAD)
git fetch --quiet --no-tags --prune origin '+refs/heads/*:refs/remotes/origin/*'
mirror=$(git rev-parse "refs/remotes/origin/${MIRROR_BRANCH}")
fork=$(git rev-parse "refs/remotes/origin/${FORK_BRANCH}")

if ! contains "${upstream}" "${mirror}"; then
  echo "::error::${MIRROR_BRANCH} holds a commit upstream lacks. Reset it to" \
       "upstream ${UPSTREAM_BRANCH} by hand; nothing was pushed." >&2
  exit 1
fi
if [ "${mirror}" != "${upstream}" ]; then
  git push --quiet origin "${upstream}:refs/heads/${MIRROR_BRANCH}"
  echo "${MIRROR_BRANCH} fast-forwarded to ${upstream}" >&2
fi

if contains "${fork}" "${upstream}"; then
  echo "behind=false"
  exit 0
fi

sync_ref="refs/remotes/origin/${SYNC_BRANCH}"
if ! sync=$(git rev-parse --verify --quiet "${sync_ref}"); then
  git push --quiet origin "${upstream}:refs/heads/${SYNC_BRANCH}"
elif contains "${upstream}" "${sync}"; then
  # Still a plain pointer into upstream: move it forward.
  if [ "${sync}" != "${upstream}" ]; then
    git push --quiet origin "${upstream}:refs/heads/${SYNC_BRANCH}"
  fi
elif contains "${fork}" "${sync}"; then
  # It held a maintainer's merge that is in the fork branch now, so it can
  # start again from upstream. The lease refuses the push if it moved since.
  git push --quiet --force-with-lease="${SYNC_BRANCH}:${sync}" origin \
    "${upstream}:refs/heads/${SYNC_BRANCH}"
else
  echo "::warning::${SYNC_BRANCH} is left alone: it holds commits that are in" \
       "neither upstream nor ${FORK_BRANCH}, as when a conflict is being" \
       "resolved on it. Upstream commits since then come with the next pull" \
       "request." >&2
fi
echo "behind=true"
