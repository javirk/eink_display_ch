#!/usr/bin/env bash
set -euo pipefail

SOURCE_PATH="${BASH_SOURCE[0]}"
if command -v readlink >/dev/null 2>&1; then
    RESOLVED_SOURCE="$(readlink -f "$SOURCE_PATH" 2>/dev/null || printf '%s' "$SOURCE_PATH")"
else
    RESOLVED_SOURCE="$SOURCE_PATH"
fi
SCRIPT_DIR="$(cd "$(dirname "$RESOLVED_SOURCE")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
TEMPLATE_PATH="$SCRIPT_DIR/eink-dashboard.service.template"

SERVICE_NAME="eink-dashboard"
SERVICE_USER=""
USER_SET=false
PRESET="presets/default.yaml"
PRESET_SET=false

usage() {
    cat <<EOF
Install and enable the e-Ink Dashboard systemd service.

Usage:
  $(basename "$0") [preset] [options]

Arguments:
  preset                  Preset name in presets/ or path to a YAML file
                          (default: presets/default.yaml)

Options:
  -u, --user USER         Linux user to run the service as
                          (default: current user / SUDO_USER)
  -n, --service-name NAME Systemd service name (default: eink-dashboard)
  -h, --help              Show this help message

Examples:
  ./systemd/install.sh
  ./systemd/install.sh default
  ./systemd/install.sh presets/my_city.yaml
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        -u|--user)
            if [[ $# -lt 2 ]]; then
                echo "Error: $1 requires a value." >&2
                exit 1
            fi
            SERVICE_USER="$2"
            USER_SET=true
            shift 2
            ;;
        --user=*)
            SERVICE_USER="${1#*=}"
            USER_SET=true
            shift
            ;;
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
            if [[ $# -gt 1 ]]; then
                echo "Error: Unexpected argument: $2" >&2
                usage >&2
                exit 1
            fi
            if [[ $# -eq 1 ]]; then
                if [[ "$PRESET_SET" == true ]]; then
                    echo "Error: Unexpected argument: $1" >&2
                    usage >&2
                    exit 1
                fi
                PRESET="$1"
                PRESET_SET=true
            fi
            break
            ;;
        -*)
            echo "Error: Unknown option: $1" >&2
            usage >&2
            exit 1
            ;;
        *)
            if [[ "$PRESET_SET" == true ]]; then
                echo "Error: Unexpected argument: $1" >&2
                usage >&2
                exit 1
            fi
            PRESET="$1"
            PRESET_SET=true
            shift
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

if [[ ! -f "$TEMPLATE_PATH" ]]; then
    echo "Error: Service template not found at $TEMPLATE_PATH" >&2
    exit 1
fi

PYTHON_BIN="$REPO_DIR/.venv/bin/python"
if [[ ! -x "$PYTHON_BIN" ]]; then
    echo "Error: Virtual environment not found at $PYTHON_BIN" >&2
    echo "Set up the environment first (see README.md):" >&2
    echo "  sudo apt install -y python3-numpy" >&2
    echo "  uv venv --system-site-packages" >&2
    echo "  uv pip install betterepd7in5 pillow pyyaml" >&2
    exit 1
fi

if ! "$PYTHON_BIN" -c "import betterepd7in5, PIL, yaml, numpy" >/dev/null 2>&1; then
    echo "Error: Required Python packages are missing from $PYTHON_BIN" >&2
    echo "Verify setup (see README.md):" >&2
    echo "  sudo apt install -y python3-numpy" >&2
    echo "  uv venv --system-site-packages" >&2
    echo "  uv pip install betterepd7in5 pillow pyyaml" >&2
    exit 1
fi

if [[ "$USER_SET" == true ]]; then
    if [[ -z "$SERVICE_USER" || ! "$SERVICE_USER" =~ ^[A-Za-z_][A-Za-z0-9_.-]*[$]?$ ]]; then
        echo "Error: Invalid username: '$SERVICE_USER'" >&2
        exit 1
    fi
else
    if [[ "$(id -u)" -ne 0 ]]; then
        SERVICE_USER="$(id -un)"
    elif [[ -n "${SUDO_USER:-}" && "$SUDO_USER" != "root" ]]; then
        SERVICE_USER="$SUDO_USER"
    else
        OWNER="$(stat -c '%U' "$REPO_DIR" 2>/dev/null || echo root)"
        if [[ -z "$OWNER" || "$OWNER" == "UNKNOWN" ]]; then
            SERVICE_USER="root"
        else
            SERVICE_USER="$OWNER"
        fi
    fi
fi

if ! id -- "$SERVICE_USER" >/dev/null 2>&1; then
    echo "Error: User '$SERVICE_USER' does not exist." >&2
    exit 1
fi
SERVICE_GROUP="$(id -gn -- "$SERVICE_USER")"

# Resolve preset matching caller CWD first, then repo presets/ (matching src/dashboard/presets.py)
RESOLVED_PRESET="$("$PYTHON_BIN" - "$REPO_DIR" "$PRESET" <<'EOF'
import sys
from pathlib import Path
import yaml

repo_dir = Path(sys.argv[1]).resolve()
raw_preset = sys.argv[2]

candidate = Path(raw_preset)
resolved = None

if candidate.is_file():
    resolved = candidate.resolve()
elif not candidate.is_absolute():
    search = [
        repo_dir / candidate,
        repo_dir / "presets" / candidate,
        repo_dir / "presets" / f"{raw_preset}.yaml",
        repo_dir / "presets" / f"{raw_preset}.yml",
    ]
    for path in search:
        if path.is_file():
            resolved = path.resolve()
            break

if resolved is None:
    print(f"Error: Preset not found: {raw_preset}", file=sys.stderr)
    sys.exit(1)

try:
    with resolved.open("r", encoding="utf-8") as f:
        data = yaml.safe_load(f)
    if not isinstance(data, dict):
        print(f"Error: Preset file must contain a YAML mapping: {resolved}", file=sys.stderr)
        sys.exit(1)
except Exception as exc:
    print(f"Error: Failed to parse preset {resolved}: {exc}", file=sys.stderr)
    sys.exit(1)

try:
    rel = resolved.relative_to(repo_dir)
    print(str(rel))
except ValueError:
    print(str(resolved))
EOF
)"

if [[ "$(id -u)" -eq 0 ]]; then
    SUDO=""
else
    if ! command -v sudo >/dev/null 2>&1; then
        echo "Error: Root privileges are required (run as root or install sudo)." >&2
        exit 1
    fi
    SUDO="sudo"
fi

run_as_service_user() {
    if [[ "$(id -un)" == "$SERVICE_USER" ]]; then
        "$@"
    elif command -v sudo >/dev/null 2>&1; then
        sudo -u "$SERVICE_USER" -- "$@"
    else
        su -s /bin/sh "$SERVICE_USER" -c 'exec "$@"' -- sh "$@"
    fi
}

# Check hardware/permission prerequisites and warn early if misconfigured
if [[ "$SERVICE_USER" != "root" ]]; then
    USER_GROUPS=" $(id -Gn -- "$SERVICE_USER") "
    for grp in spi gpio; do
        if [[ "$USER_GROUPS" != *" $grp "* ]]; then
            echo "Warning: User '$SERVICE_USER' is not in the '$grp' group (e-ink hardware access may fail)." >&2
        fi
    done
    if [[ ! -e /dev/spidev0.0 ]]; then
        echo "Warning: /dev/spidev0.0 not found. Ensure SPI is enabled via 'sudo raspi-config'." >&2
    fi
    PRESET_CHECK_PATH="$RESOLVED_PRESET"
    if [[ "$PRESET_CHECK_PATH" != /* ]]; then
        PRESET_CHECK_PATH="$REPO_DIR/$PRESET_CHECK_PATH"
    fi
    if ! run_as_service_user test -r "$PRESET_CHECK_PATH" 2>/dev/null; then
        echo "Error: User '$SERVICE_USER' cannot read preset file: $PRESET_CHECK_PATH" >&2
        exit 1
    fi
    if ! run_as_service_user test -w "$REPO_DIR" 2>/dev/null; then
        echo "Warning: User '$SERVICE_USER' cannot write to $REPO_DIR (lgpio creates .lgd-nfy* files in the working directory)." >&2
    fi
    for nfy in "$REPO_DIR"/.lgd-nfy*; do
        if [[ -e "$nfy" ]] && ! run_as_service_user test -w "$nfy" 2>/dev/null; then
            echo "Warning: Existing $nfy is not writable by '$SERVICE_USER' (remove it with sudo rm -f if startup fails)." >&2
        fi
    done
fi

TMP_FILE="$(mktemp)"
trap 'rm -f "$TMP_FILE"' EXIT

"$PYTHON_BIN" - "$TEMPLATE_PATH" "$TMP_FILE" "$SERVICE_USER" "$SERVICE_GROUP" "$REPO_DIR" "$PYTHON_BIN" "$RESOLVED_PRESET" <<'EOF'
import re
import sys

template_path, out_path, user, group, workdir, python_bin, preset = sys.argv[1:]

for name, value in (
    ("user", user),
    ("group", group),
    ("workdir", workdir),
    ("python", python_bin),
    ("preset", preset),
):
    if any(ch in value for ch in ("\n", "\r", "\x00")):
        print(f"Error: {name} contains unsupported control characters.", file=sys.stderr)
        sys.exit(1)

def escape_systemd_specifiers(value: str) -> str:
    return value.replace("%", "%%")

def escape_exec_arg(value: str) -> str:
    return (
        value.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("%", "%%")
        .replace("$", "$$")
    )

with open(template_path, "r", encoding="utf-8") as f:
    template = f.read()

replacements = {
    "@USER@": user,
    "@GROUP@": group,
    "@WORKDIR@": escape_systemd_specifiers(workdir),
    "@PYTHON@": escape_exec_arg(python_bin),
    "@EXEC_MAIN@": escape_exec_arg(f"{workdir}/main.py"),
    "@PRESET@": escape_exec_arg(preset),
}

pattern = re.compile("|".join(re.escape(key) for key in replacements))
rendered = pattern.sub(lambda match: replacements[match.group(0)], template)

with open(out_path, "w", encoding="utf-8") as f:
    f.write(rendered)
EOF

echo "Installing systemd service: $SERVICE_PATH"
echo "  User:    $SERVICE_USER:$SERVICE_GROUP"
echo "  Workdir: $REPO_DIR"
echo "  Preset:  $RESOLVED_PRESET"

$SUDO install -m 644 "$TMP_FILE" "$SERVICE_PATH"
$SUDO systemctl daemon-reload
$SUDO systemctl enable -- "$SERVICE_NAME"
$SUDO systemctl restart -- "$SERVICE_NAME"

sleep 2
if ! $SUDO systemctl is-active --quiet -- "$SERVICE_NAME"; then
    echo "" >&2
    echo "Error: Service '$SERVICE_NAME' failed to stay running. Recent logs:" >&2
    $SUDO journalctl -u "$SERVICE_NAME" -n 20 --no-pager >&2 || true
    exit 1
fi

UNINSTALL_CMD="\"$SCRIPT_DIR/uninstall.sh\""
if [[ "$SERVICE_NAME" != "eink-dashboard" ]]; then
    UNINSTALL_CMD="$UNINSTALL_CMD -n \"$SERVICE_NAME\""
fi

echo ""
echo "Service '$SERVICE_NAME' is enabled and running."
echo ""
echo "Useful commands:"
echo "  Status:    sudo systemctl status $SERVICE_NAME"
echo "  Logs:      sudo journalctl -u $SERVICE_NAME -f"
echo "  Restart:   sudo systemctl restart $SERVICE_NAME"
echo "  Stop:      sudo systemctl stop $SERVICE_NAME"
echo "  Uninstall: $UNINSTALL_CMD"
