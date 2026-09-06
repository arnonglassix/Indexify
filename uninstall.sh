#!/usr/bin/env bash

# =========================================================================
#  🐮 HOLYCOW INDEX 2.0 - Linux Server Uninstaller
# =========================================================================

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

echo "========================================================================="
echo "   🐮 HOLYCOW INDEX 2.0 - Linux Uninstaller"
echo "========================================================================="
echo ""

# Remove systemd service if running as root
if [ "$EUID" -eq 0 ] && [ -f "/etc/systemd/system/holycow.service" ]; then
    echo "➜ Stopping and disabling systemd service..."
    systemctl stop holycow.service || true
    systemctl disable holycow.service || true
    rm -f /etc/systemd/system/holycow.service
    systemctl daemon-reload
    echo "  • Removed holycow.service."
fi

PYTHON_CMD="python3"
if ! command -v "$PYTHON_CMD" &> /dev/null; then
    PYTHON_CMD="python"
fi

PURGE=""
if [ "$1" == "--purge-data" ]; then
    PURGE="--purge-data"
fi

"$PYTHON_CMD" setup_holycow.py uninstall $PURGE

echo "========================================================================="
echo "✅ HOLYCOW INDEX 2.0 Removed Cleanly!"
echo "========================================================================="
