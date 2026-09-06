#!/usr/bin/env bash
set -e

# =========================================================================
#  🐮 HOLYCOW INDEX 2.0 - Linux / Server Automated Installer
# =========================================================================

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

echo "========================================================================="
echo "   🐮 HOLYCOW INDEX 2.0 - Linux Server Deployment Script"
echo "========================================================================="
echo ""

# Check Python 3
PYTHON_CMD="python3"
if ! command -v "$PYTHON_CMD" &> /dev/null; then
    echo "❌ Error: Python 3 is required but not installed."
    exit 1
fi

# Run setup wizard
"$PYTHON_CMD" setup_holycow.py install

# Optional: Systemd Service Installation (if running as root / sudo)
if [ "$EUID" -eq 0 ]; then
    echo ""
    echo "⚙️ Setting up Systemd Service (holycow.service)..."
    SERVICE_FILE="/etc/systemd/system/holycow.service"
    cat <<EOF > "$SERVICE_FILE"
[Unit]
Description=HOLYCOW INDEX 2.0 Backend & Glassix MCP Server
After=network.target docker.service

[Service]
Type=simple
User=$(logname || echo "root")
WorkingDirectory=$SCRIPT_DIR
ExecStart=$PYTHON_CMD $SCRIPT_DIR/holycow_index.py serve
Restart=always
RestartSec=5
Environment=PORT=8777
Environment=HOST=0.0.0.0

[Install]
WantedBy=multi-user.target
EOF

    systemctl daemon-reload
    systemctl enable holycow.service
    echo "  ✅ Installed and enabled systemd service: holycow.service"
    echo "  • Start with: systemctl start holycow.service"
    echo "  • Status with: systemctl status holycow.service"
fi

echo ""
echo "========================================================================="
echo "🎉 Linux Installation Finished!"
echo "========================================================================="
