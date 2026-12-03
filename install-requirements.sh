#!/bin/sh
set -e

have_tk() { python3 -c "import tkinter" >/dev/null 2>&1; }
have_ip() { command -v ip >/dev/null 2>&1 || [ -x /sbin/ip ] || [ -x /usr/sbin/ip ]; }
have_pkexec() { command -v pkexec >/dev/null 2>&1; }

if have_tk && have_ip && have_pkexec; then
    echo "All MacX requirements are already installed."
    exit 0
fi

if [ "$(id -u)" -eq 0 ]; then
    SUDO=""
elif command -v sudo >/dev/null 2>&1; then
    SUDO="sudo"
elif command -v doas >/dev/null 2>&1; then
    SUDO="doas"
else
    echo "Run this as root, or install sudo or doas." >&2
    exit 1
fi

if command -v apt-get >/dev/null 2>&1; then
    $SUDO apt-get update
    $SUDO apt-get install -y python3 python3-tk iproute2
    have_pkexec || $SUDO apt-get install -y pkexec || $SUDO apt-get install -y policykit-1
elif command -v dnf >/dev/null 2>&1; then
    $SUDO dnf install -y python3 python3-tkinter iproute polkit
elif command -v yum >/dev/null 2>&1; then
    $SUDO yum install -y python3 python3-tkinter iproute polkit
elif command -v pacman >/dev/null 2>&1; then
    $SUDO pacman -S --needed --noconfirm python tk iproute2 polkit
elif command -v zypper >/dev/null 2>&1; then
    $SUDO zypper --non-interactive install python3 python3-tk iproute2 polkit
elif command -v xbps-install >/dev/null 2>&1; then
    $SUDO xbps-install -Sy python3 python3-tkinter iproute2 polkit
elif command -v apk >/dev/null 2>&1; then
    $SUDO apk add python3 py3-tkinter iproute2 polkit
elif command -v emerge >/dev/null 2>&1; then
    echo "Gentoo: enable the 'tk' USE flag for dev-lang/python, then run:" >&2
    echo "  emerge --ask sys-apps/iproute2 sys-auth/polkit dev-lang/python" >&2
    exit 1
else
    echo "Couldn't find a supported package manager." >&2
    echo "Install these yourself: Python 3 with Tkinter, iproute2 (ip), polkit (pkexec)." >&2
    exit 1
fi

missing=""
have_tk || missing="$missing python3-tkinter"
have_ip || missing="$missing iproute2"
have_pkexec || missing="$missing polkit/pkexec"
if [ -n "$missing" ]; then
    echo "Still missing:$missing" >&2
    exit 1
fi
echo "All MacX requirements are installed."
