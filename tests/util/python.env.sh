# python.env.sh
# shellcheck shell=bash
# This file is sourced to populate environment variables
# It is updated by .github/workflows/test_update_python_runtime.yml


export PYTHON_REPO_OWNER="astral-sh"
export PYTHON_REPO_NAME="python-build-standalone"
export PYTHON_SOURCE="https://github.com/${PYTHON_REPO_OWNER}/${PYTHON_REPO_NAME}/releases/download"
export PYTHON_VERSION_SHORT="3.14"
export PYTHON_VERSION="3.14.11"
export RELEASE_DATE="20261210"
export PYTHON_ARCHIVE_CHECKSUM_AMD64="0b9ef755f65422bcdeb65c026727c0ef06aa13106620799ba007358fd5097efb"
export PYTHON_ARCHIVE_CHECKSUM_ARM64="5c5f70981b2df9c5a76d496a085f5c4262b8539fc7008fdb1641e43fc005895c"
