#!/bin/bash
# Run a built LMCache ROCm wheel on an AMD GPU.
#
# Creates a virtual environment with AMD's torch and the device package for
# this GPU, installs the wheel without its dependencies, and runs
# validate_rocm_torch_wheel.py with the GPU check on: the wheel's kernels copy
# a KV block to host memory and back. CI runs this in a guest with an emulated
# gfx1250; on a real card it is the manual on-device check.
#
# Usage: test_rocm_wheel_on_gpu.sh WHEEL_DIR
#
# Env:
#   ROCM_GPU_ARCH      this machine's GPU target        (e.g. gfx1250)
#   ROCM_WHEEL_INDEX   AMD wheel index
#   PYTORCH_ROCM_ARCH  the targets the wheel was built for
#   EXPECTED_*         ABI tuple checked by validate_rocm_torch_wheel.py
set -euxo pipefail

SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)

wheel_dir=$(cd -- "${1:?usage: test_rocm_wheel_on_gpu.sh WHEEL_DIR}" && pwd)
: "${ROCM_GPU_ARCH:?}" "${ROCM_WHEEL_INDEX:?}" "${PYTORCH_ROCM_ARCH:?}"
: "${EXPECTED_TORCH_VERSION:?}" "${EXPECTED_PYTHON_ABI:?}"

wheels=("${wheel_dir}"/*-"${EXPECTED_PYTHON_ABI}"-*.whl)
test -f "${wheels[0]}"
test "${#wheels[@]}" -eq 1

# Not under /tmp: current Ubuntu keeps it in RAM, and torch with its ROCm
# libraries is several gigabytes, installed and again while pip unpacks it.
work_dir=$(mktemp -d -p "${HOME}" lmcache-rocm-wheel.XXXXXX)
export TMPDIR="${work_dir}/tmp"
mkdir "${TMPDIR}"
py="${work_dir}/venv/bin/python"
"python3.${EXPECTED_PYTHON_ABI#cp3}" -m venv "${work_dir}/venv"
"${py}" -m pip install --no-cache-dir --index-url "${ROCM_WHEEL_INDEX}" \
    "torch[device-${ROCM_GPU_ARCH}]==${EXPECTED_TORCH_VERSION}"
"${py}" -m pip install --no-cache-dir \
    -r "${SCRIPT_DIR}/rocm_wheel_smoke_requirements.txt"
"${py}" -m pip install --no-cache-dir --no-deps "${wheels[0]}"

# Outside the checkout, so that the installed wheel is what gets imported.
cd "${work_dir}"
LMCACHE_ROCM_REQUIRE_GPU=1 "${py}" "${SCRIPT_DIR}/validate_rocm_torch_wheel.py"
