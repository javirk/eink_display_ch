#!/usr/bin/env bash
set -euo pipefail

SERVICE_NAME="eink-dashboard"

usage() {
    cat <<EOF
Stop, disable, and remove the e-Ink Dashboard systemd service.

Usage:
  $(basename "$0") [options]

Options:
  -n, --service-name NAME Systemd service name (default: eink-dashboard)
  -h, --help              Show this help message
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        -n|--service-name)
            if [[ $# -lt 2 ]]; then
                echo "Error: $1 requires a value." >&2
                exit 1
            fi
            SERVICE_NAME="$2"
            shift 2
            ;;
        --service-name=*)
            SERVICE_NAME="${1#*=}"
            shift
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        --)
            shift
            if [[ $# -gt 0 ]]; then
                echo "Error: Unexpected argument: $1" >&2
                usage >&2
                exit 1
            fi
            break
            ;;
        *)
            echo "Error: Unknown option: $1" >&2
            usage >&2
            exit 1
            ;;
    esac
done

SERVICE_NAME="${SERVICE_NAME%.service}"
if [[ -z "$SERVICE_NAME" || ! "$SERVICE_NAME" =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]]; then
    echo "Error: Invalid service name: '$SERVICE_NAME' (use letters, digits, '.', '_', '-')" >&2
    exit 1
fi
SERVICE_PATH="/etc/systemd/system/${SERVICE_NAME}.service"

if ! command -v systemctl >/dev/null 2>&1; then
    echo "Error: systemctl not found. Run this script on your Raspberry Pi." >&2
    exit 1
fi

if [[ "$(id -u)" -eq 0 ]]; then
    SUDO=""
else
    if ! command -v sudo >/dev/null 2>&1; then
        echo "Error: Root privileges are required (run as root or install sudo)." >&2
        exit 1
    fi
    SUDO="sudo"
fi

$SUDO systemctl disable --now -- "$SERVICE_NAME" 2>/dev/null || true

if [[ -e "$SERVICE_PATH" || -L "$SERVICE_PATH" ]]; then
    $SUDO rm -f -- "$SERVICE_PATH"
    $SUDO systemctl daemon-reload
    $SUDO systemctl reset-failed -- "$SERVICE_NAME" 2>/dev/null || true
    echo "Service '$SERVICE_NAME' has been uninstalled."
else
    $SUDO systemctl daemon-reload
    $SUDO systemctl reset-failed -- "$SERVICE_NAME" 2>/dev/null || true
    echo "Service unit $SERVICE_PATH was not found."
fi
