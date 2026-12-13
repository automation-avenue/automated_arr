#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# Must live on a user share: Unraid's root filesystem is RAM and is wiped on reboot.
STACK_DIR="/mnt/user/appdata/arr-stack"
VENV_DIR="${STACK_DIR}/.venv"

if [[ "${EUID}" -ne 0 ]]; then
    echo "This installer needs root privileges for apt, Docker, and mount management."
    echo "Re-running with sudo..."
    exec sudo -E bash "$0" "$@"
fi

echo "==> Checking Python 3 and venv/ensurepip support..."
if ! command -v python3 >/dev/null 2>&1 || ! python3 -c "import venv, ensurepip" >/dev/null 2>&1; then
    echo "==> Installing python3 and python3-venv..."
    export DEBIAN_FRONTEND=noninteractive
    apt-get update -qq
    apt-get install -y -qq python3 python3-venv python3-pip
fi

mkdir -p "${STACK_DIR}"

if [[ ! -x "${VENV_DIR}/bin/pip" ]]; then
    rm -rf "${VENV_DIR}"
    echo "==> Creating isolated virtual environment at ${VENV_DIR}..."
    python3 -m venv "${VENV_DIR}"
fi

echo "==> Installing arr-installer dependencies..."
"${VENV_DIR}/bin/pip" install --quiet --upgrade pip
"${VENV_DIR}/bin/pip" install --quiet --editable "${SCRIPT_DIR}"

echo "==> Launching interactive *arr stack installer..."
exec "${VENV_DIR}/bin/arr-installer" "$@"
