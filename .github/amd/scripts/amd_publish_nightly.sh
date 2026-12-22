#!/bin/bash
# Put one night's wheels on the nightly pre-release of their variant.
#
# The release is named nightly-<local>, after the local version label the
# wheels carry. The first night creates it. Every later night uploads its
# wheels, rewrites the title and the notes, and only then removes the wheels
# of earlier nights, so the release is never without wheels and a failure
# part-way leaves the previous night's in place.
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

if ! gh release view "${tag}" "${repo[@]}" > /dev/null 2>&1; then
  gh release create "${tag}" "${repo[@]}" --title "${title}" \
    --notes-file "${notes}" --prerelease "${wheels[@]}"
  exit 0
fi

# Tonight's wheels first: a failure from here on leaves last night's in place.
gh release upload "${tag}" "${wheels[@]}" --clobber "${repo[@]}"
gh release edit "${tag}" "${repo[@]}" --title "${title}" --notes-file "${notes}"
gh release view "${tag}" "${repo[@]}" --json assets --jq '.assets[].name' |
  while IFS= read -r name; do
    if [ ! -e "${wheel_dir}/${name}" ]; then
      gh release delete-asset "${tag}" "${name}" --yes "${repo[@]}" < /dev/null
    fi
  done
