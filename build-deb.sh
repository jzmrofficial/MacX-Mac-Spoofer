#!/bin/sh
set -e
umask 022
VERSION="${1:-1.1.0}"
DIR="$(cd "$(dirname "$0")" && pwd)"
OUT="$DIR/dist"
PKG="$OUT/macx_${VERSION}_all"

rm -rf "$PKG"
mkdir -p "$PKG/DEBIAN" "$PKG/usr/bin" "$PKG/usr/lib/macx" \
         "$PKG/usr/share/applications" "$PKG/usr/share/doc/macx"

install -m 755 "$DIR/macx.py" "$PKG/usr/lib/macx/macx.py"
install -m 644 "$DIR/README.md" "$PKG/usr/share/doc/macx/README.md"

cat > "$PKG/usr/bin/macx" <<'EOF'
#!/bin/sh
exec /usr/bin/python3 /usr/lib/macx/macx.py "$@"
EOF
chmod 755 "$PKG/usr/bin/macx"

cat > "$PKG/usr/share/applications/macx.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=MacX
Comment=Change or randomize your network MAC addresses
Exec=macx
Icon=preferences-system-network
Terminal=false
Categories=Network;
Keywords=mac;spoof;address;network;privacy;
EOF
chmod 644 "$PKG/usr/share/applications/macx.desktop"

cat > "$PKG/DEBIAN/prerm" <<'EOF'
#!/bin/sh
set -e
if [ "$1" = "remove" ] && [ -x /usr/bin/python3 ]; then
    /usr/bin/python3 -I /usr/lib/macx/macx.py --disable-boot || true
fi
EOF

cat > "$PKG/DEBIAN/postrm" <<'EOF'
#!/bin/sh
set -e
if [ "$1" = "purge" ]; then
    rm -rf /usr/local/lib/macx /var/lib/macx
    rm -f /etc/macx.json /etc/init.d/macx /etc/systemd/system/macx.service
fi
EOF
chmod 755 "$PKG/DEBIAN/prerm" "$PKG/DEBIAN/postrm"

SIZE="$(du -sk --exclude=DEBIAN "$PKG" | cut -f1)"
cat > "$PKG/DEBIAN/control" <<EOF
Package: macx
Version: $VERSION
Section: net
Priority: optional
Architecture: all
Depends: python3, python3-tk, iproute2, pkexec | policykit-1
Installed-Size: $SIZE
Maintainer: jzmrofficial <120747192+jzmrofficial@users.noreply.github.com>
Description: Desktop MAC address spoofer
 MacX is a small Tkinter app for viewing, randomizing, applying and
 restoring network interface MAC addresses, one card or all at once,
 with optional spoofing at startup (systemd or OpenRC).
EOF

dpkg-deb --root-owner-group --build "$PKG" "$OUT/macx_${VERSION}_all_jzmrofficial.deb" >/dev/null
rm -rf "$PKG"
echo "$OUT/macx_${VERSION}_all_jzmrofficial.deb"
