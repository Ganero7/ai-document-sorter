#!/usr/bin/env bash
set -Eeuo pipefail

APP_NAME="ai-document-sorter"
INSTALL_DIR="/opt/ai-document-sorter"
SERVICE_USER="ai-document-sorter"
SERVICE_GROUP="ai-document-sorter"
SKIP_CONFIG=false
FORCE_CONFIG=false

SOURCE_DIR="$(
    cd "$(dirname "${BASH_SOURCE[0]}")/.." &&
    pwd
)"

usage() {
    cat <<USAGE
Usage: sudo ./scripts/install.sh [options]

Options:
  --install-dir PATH    Installation directory
                       Default: /opt/ai-document-sorter
  --service-user USER   Systemd service user
                       Default: ai-document-sorter
  --skip-config         Do not run the interactive setup wizard
  --force-config        Replace existing generated configuration
  -h, --help            Show this help
USAGE
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --install-dir)
            INSTALL_DIR="${2:?Missing value for --install-dir}"
            shift 2
            ;;
        --service-user)
            SERVICE_USER="${2:?Missing value for --service-user}"
            SERVICE_GROUP="$SERVICE_USER"
            shift 2
            ;;
        --skip-config)
            SKIP_CONFIG=true
            shift
            ;;
        --force-config)
            FORCE_CONFIG=true
            shift
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        *)
            echo "Unknown option: $1" >&2
            usage >&2
            exit 2
            ;;
    esac
done

if [[ "${EUID}" -ne 0 ]]; then
    echo "Run this installer as root or with sudo." >&2
    exit 1
fi

if ! command -v apt-get >/dev/null 2>&1; then
    echo "This installer currently supports Debian and Ubuntu." >&2
    exit 1
fi

echo "Installing operating-system dependencies..."

apt-get update
DEBIAN_FRONTEND=noninteractive apt-get install -y \
    python3 \
    python3-venv \
    python3-pip \
    rclone \
    ca-certificates

if ! getent group "$SERVICE_GROUP" >/dev/null; then
    groupadd --system "$SERVICE_GROUP"
fi

if ! id "$SERVICE_USER" >/dev/null 2>&1; then
    useradd \
        --system \
        --gid "$SERVICE_GROUP" \
        --home-dir "$INSTALL_DIR" \
        --shell /usr/sbin/nologin \
        "$SERVICE_USER"
fi

echo "Installing application into: $INSTALL_DIR"

install -d -m 0755 "$INSTALL_DIR"
install -d -m 0755 \
    "$INSTALL_DIR/src" \
    "$INSTALL_DIR/systemd" \
    "$INSTALL_DIR/scripts" \
    "$INSTALL_DIR/config/examples"

rm -rf "$INSTALL_DIR/src/ai_document_sorter"

cp -a \
    "$SOURCE_DIR/src/ai_document_sorter" \
    "$INSTALL_DIR/src/"

cp \
    "$SOURCE_DIR/pyproject.toml" \
    "$SOURCE_DIR/requirements.txt" \
    "$SOURCE_DIR/.env.example" \
    "$INSTALL_DIR/"

cp \
    "$SOURCE_DIR/config/examples/"*.json \
    "$INSTALL_DIR/config/examples/"

cp \
    "$SOURCE_DIR/systemd/ai-document-sorter.service.template" \
    "$INSTALL_DIR/systemd/"

python3 -m venv "$INSTALL_DIR/.venv"

"$INSTALL_DIR/.venv/bin/python" -m pip install \
    --upgrade \
    pip \
    setuptools \
    wheel

"$INSTALL_DIR/.venv/bin/python" -m pip install \
    "$INSTALL_DIR"

install -d -m 0750 \
    "$INSTALL_DIR/config" \
    "$INSTALL_DIR/state" \
    "$INSTALL_DIR/runtime" \
    "$INSTALL_DIR/runtime/tmp"

if [[ "$SKIP_CONFIG" == false ]]; then
    CONFIG_ARGS=(
        --project-dir "$INSTALL_DIR"
    )

    if [[ "$FORCE_CONFIG" == true ]]; then
        CONFIG_ARGS+=(--force)
    fi

    echo
    echo "Starting interactive configuration..."
    "$INSTALL_DIR/.venv/bin/ai-document-sorter-configure" \
        "${CONFIG_ARGS[@]}"
fi

if [[ -f "$INSTALL_DIR/.env" ]]; then
    chown "$SERVICE_USER:$SERVICE_GROUP" \
        "$INSTALL_DIR/.env"

    chmod 0600 "$INSTALL_DIR/.env"
fi

chown -R "$SERVICE_USER:$SERVICE_GROUP" \
    "$INSTALL_DIR/config" \
    "$INSTALL_DIR/state" \
    "$INSTALL_DIR/runtime"

SERVICE_FILE="/etc/systemd/system/${APP_NAME}.service"

sed \
    -e "s|__APP_DIR__|$INSTALL_DIR|g" \
    -e "s|__SERVICE_USER__|$SERVICE_USER|g" \
    -e "s|__SERVICE_GROUP__|$SERVICE_GROUP|g" \
    "$INSTALL_DIR/systemd/ai-document-sorter.service.template" \
    > "$SERVICE_FILE"

chmod 0644 "$SERVICE_FILE"
systemctl daemon-reload

echo
echo "Installation completed."
echo
echo "The service was installed but not started."
echo
echo "Configure rclone with:"
echo "  sudo -u $SERVICE_USER rclone config \\"
echo "    --config $INSTALL_DIR/config/rclone.conf"
echo
echo "Then start the sorter with:"
echo "  sudo systemctl enable --now $APP_NAME"
echo
echo "View logs with:"
echo "  sudo journalctl -u $APP_NAME -f"
