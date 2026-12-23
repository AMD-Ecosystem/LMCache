#!/bin/bash
# Put one night's wheels on the nightly pre-release of their variant.
#
# The release is named nightly-<local>, after the local version label the
# wheels carry. The first night creates it. Every later night uploads its
# wheels, rewrites the title and the notes, and only then removes the wheels
# of earlier nights.
#
# A wheel is uploaded once and never replaced. The release is therefore never
# without wheels, and a failure part-way leaves the previous night's in place.
# It also means a version is published once: publishing it again replaces
# none of its wheels. It only completes a publication that was cut short: it
# uploads a wheel that is missing and removes the wheels of earlier nights.
#
# The title and the notes are written whenever a wheel is uploaded, and also
# when every wheel is there but the notes do not name the version. They
# describe the run that writes them, which on a repeat can have built a later
# commit than the wheels already on the release.
#
# Usage: amd_publish_nightly.sh WHEEL_DIR
#
# Env:
#   GH_TOKEN           token for gh, with contents: write
#   GITHUB_REPOSITORY  repository that holds the release
#   VERSION            version of the wheels, X.Y.Z.devN+<local>
#   BRANCH, SHA        branch and commit the wheels were built from
#   TORCH_SPEC         the PyTorch requirement the wheels were built against
#   TORCH_INDEX        the index that PyTorch is on
#   GPU_TARGETS        GPU targets of the kernels, separated by ";"
#
# Exits non-zero, having changed nothing, when WHEEL_DIR holds no wheel or a
# wheel that is not of VERSION.
set -euo pipefail

wheel_dir=${1:?usage: amd_publish_nightly.sh WHEEL_DIR}
: "${GITHUB_REPOSITORY:?}" "${VERSION:?}" "${BRANCH:?}" "${SHA:?}"
: "${TORCH_SPEC:?}" "${TORCH_INDEX:?}" "${GPU_TARGETS:?}"

shopt -s nullglob
wheels=("${wheel_dir}"/*.whl)
if [ "${#wheels[@]}" -eq 0 ]; then
  echo "::error::${wheel_dir} holds no wheel" >&2
  exit 1
fi
for wheel in "${wheels[@]}"; do
  case "$(basename -- "${wheel}")" in
    "lmcache-${VERSION}-"*) ;;
    *)
      echo "::error::$(basename -- "${wheel}") is not a wheel of ${VERSION}" >&2
      exit 1
      ;;
  esac
done

local_label=${VERSION#*+}
tag="nightly-${local_label}"
today=$(date -u +%Y-%m-%d)
title="Nightly ${today} · ${local_label}"
repo=(--repo "${GITHUB_REPOSITORY}")

notes=$(mktemp)
cat > "${notes}" <<EOF
Nightly LMCache ROCm wheels, built on ${today} from \`${BRANCH}\` at ${SHA}. One wheel per CPython ABI, x86_64, with kernels for ${GPU_TARGETS//;/, }.

They are built against \`${TORCH_SPEC}\` and need exactly that PyTorch, which is on AMD's index:
\`\`\`
pip install --index-url ${TORCH_INDEX} "${TORCH_SPEC}"
\`\`\`

Then install the wheel; pip picks the one for its Python:
\`\`\`
pip install lmcache==${VERSION} --no-deps \\
  --find-links https://github.com/${GITHUB_REPOSITORY}/releases/expanded_assets/${tag}
\`\`\`
EOF

if ! listing=$(gh release view "${tag}" "${repo[@]}" --json assets \
  --jq '.assets[].name' 2> /dev/null); then
  gh release create "${tag}" "${repo[@]}" --title "${title}" \
    --notes-file "${notes}" --prerelease "${wheels[@]}"
  exit 0
fi

declare -A published=() tonight=()
while IFS= read -r name; do
  if [ -n "${name}" ]; then
    published["${name}"]=1
  fi
done <<< "${listing}"

missing=()
for wheel in "${wheels[@]}"; do
  name=$(basename -- "${wheel}")
  tonight["${name}"]=1
  if [ -z "${published[${name}]:-}" ]; then
    missing+=("${wheel}")
  fi
done

rewrite=false
if [ "${#missing[@]}" -gt 0 ]; then
  gh release upload "${tag}" "${missing[@]}" "${repo[@]}"
  rewrite=true
else
  # Every wheel is there. So are its notes, unless the publication that
  # uploaded the wheels was cut short before it wrote them.
  body=$(gh release view "${tag}" "${repo[@]}" --json body --jq '.body')
  case "${body}" in
    *"lmcache==${VERSION} "*) ;;
    *) rewrite=true ;;
  esac
fi

# --draft=false publishes a draft that an interrupted first night left behind
# and changes nothing on a release that is already public.
if [ "${rewrite}" = true ]; then
  gh release edit "${tag}" "${repo[@]}" --draft=false --title "${title}" \
    --notes-file "${notes}"
else
  echo "::notice::${VERSION} is already on ${tag}. A version is published" \
       "once: its wheels and the notes are left as they are."
  gh release edit "${tag}" "${repo[@]}" --draft=false
fi

for name in "${!published[@]}"; do
  if [ -z "${tonight[${name}]:-}" ]; then
    gh release delete-asset "${tag}" "${name}" --yes "${repo[@]}"
  fi
done
