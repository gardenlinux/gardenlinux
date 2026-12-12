# python.env.sh
# shellcheck shell=bash
# This file is sourced to populate environment variables
# It is updated by .github/workflows/test_update_python_runtime.yml


export PYTHON_REPO_OWNER="astral-sh"
export PYTHON_REPO_NAME="python-build-standalone"
export PYTHON_SOURCE="https://github.com/${PYTHON_REPO_OWNER}/${PYTHON_REPO_NAME}/releases/download"
export PYTHON_VERSION_SHORT="3.14"
export PYTHON_VERSION="3.14.11"
export RELEASE_DATE="20261211"
export PYTHON_ARCHIVE_CHECKSUM_AMD64="f6950575f0de7fd0ef59a93842fbaa104d1261b72c5264e03ca36bd5ffb08b09"
export PYTHON_ARCHIVE_CHECKSUM_ARM64="5416bb5c6e1cb853ef869b20773c46a42ae5b89c32b3d5290b2b897d908311b1"
