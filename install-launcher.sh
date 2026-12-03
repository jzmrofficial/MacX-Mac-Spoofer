#!/bin/sh
# Adds MacX to your app menu and Desktop. No root needed.
set -e
DIR="$(cd "$(dirname "$0")" && pwd)"
chmod +x "$DIR/macx.py"

DESKTOP_DIR="$(xdg-user-dir DESKTOP 2>/dev/null || echo "$HOME/Desktop")"
APPS_DIR="$HOME/.local/share/applications"
mkdir -p "$APPS_DIR"

entry() {
cat <<EOF
[Desktop Entry]
Type=Application
Name=MacX
Comment=Change or randomize your network MAC addresses
Exec=python3 "$DIR/macx.py"
Path=$DIR
Icon=preferences-system-network
Terminal=false
Categories=Network;
Keywords=mac;spoof;address;network;privacy;
EOF
}

# Remove launchers from before the rename.
rm -f "$APPS_DIR/mac-spoofer.desktop" "$DESKTOP_DIR/mac-spoofer.desktop"

entry > "$APPS_DIR/macx.desktop"
chmod 755 "$APPS_DIR/macx.desktop"

if [ -d "$DESKTOP_DIR" ]; then
    entry > "$DESKTOP_DIR/macx.desktop"
    chmod 755 "$DESKTOP_DIR/macx.desktop"
    # Xfce: mark the desktop icon as trusted so it opens without a warning.
    if command -v gio >/dev/null 2>&1; then
        gio set "$DESKTOP_DIR/macx.desktop" metadata::xfce-exe-checksum \
            "$(sha256sum "$DESKTOP_DIR/macx.desktop" | cut -d' ' -f1)" 2>/dev/null || true
    fi
fi

command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "$APPS_DIR" 2>/dev/null || true
echo "MacX added to your app menu and Desktop."
