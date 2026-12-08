# python.env.sh
# shellcheck shell=bash
# This file is sourced to populate environment variables
# It is updated by .github/workflows/test_update_python_runtime.yml


export PYTHON_REPO_OWNER="astral-sh"
export PYTHON_REPO_NAME="python-build-standalone"
export PYTHON_SOURCE="https://github.com/${PYTHON_REPO_OWNER}/${PYTHON_REPO_NAME}/releases/download"
export PYTHON_VERSION_SHORT="3.14"
export PYTHON_VERSION="3.14.10"
export RELEASE_DATE="20261201"
export PYTHON_ARCHIVE_CHECKSUM_AMD64="aba74de36483922c75f15c424def465a0024885e5b01bf53cb56e465329af83c"
export PYTHON_ARCHIVE_CHECKSUM_ARM64="f413a2ffa1d4eedac2e2a8bff20a9940fc1a7f8e7710a9519fee6268180de8ec"
