# python.env.sh
# shellcheck shell=bash
# This file is sourced to populate environment variables
# It is updated by .github/workflows/test_update_python_runtime.yml


export PYTHON_REPO_OWNER="astral-sh"
export PYTHON_REPO_NAME="python-build-standalone"
export PYTHON_SOURCE="https://github.com/${PYTHON_REPO_OWNER}/${PYTHON_REPO_NAME}/releases/download"
export PYTHON_VERSION_SHORT="3.14"
export PYTHON_VERSION="3.14.11"
export RELEASE_DATE="20261215"
export PYTHON_ARCHIVE_CHECKSUM_AMD64="a4077fcbc4043af06bde0e6739bacc660dcbacb52d39d0f69287031f6113d018"
export PYTHON_ARCHIVE_CHECKSUM_ARM64="5426f31ae33f3ace9fed4fea4a381ba8d2592792778933de9e44ca20e2a1805c"
