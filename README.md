# MacX

A small desktop app for changing or randomizing your network cards' MAC addresses on **Linux** with **systemd** or **OpenRC**.

## Features

- Pick a network card, see its current and original MAC
- **Randomize** a MAC: fully random (locally administered) or with a vendor prefix (Intel, Apple, Realtek, Samsung, TP-Link, Broadcom)
- **Apply** / **Restore Original** for one card
- **Spoof ALL Interfaces** / **Restore ALL** for every card at once, with one password prompt
- **Spoof all on startup** checkbox: installs a small systemd or OpenRC service (picked automatically) that randomizes every card at boot, before the network starts
- Asks for your password with a normal pop-up (pkexec), or run it with `sudo`

## Requirements

- Linux with `ip` (iproute2)
- Python 3 with Tkinter
- `pkexec` (polkit) for the password pop-up
- The startup feature needs systemd or OpenRC. Everything else works on any init system.

`install-requirements.sh` installs all of these for you. It works with apt (Debian, Ubuntu, Mint), dnf/yum (Fedora, RHEL), pacman (Arch, Manjaro), zypper (openSUSE), xbps (Void) and apk (Alpine). It skips anything you already have.

## Install

### Debian, Ubuntu, Mint (.deb)

Download `macx_<version>_all_jzmrofficial.deb` from the [Releases](../../releases) page, then:

```sh
sudo apt install ./macx_1.1.0_all_jzmrofficial.deb
```

apt installs the requirements automatically. MacX shows up in your app menu, and `macx` runs it from a terminal. To uninstall: `sudo apt remove macx` (this also turns off startup spoofing), or `sudo apt purge macx` to delete its saved settings too.

### Any Linux (from source)

```sh
git clone <this repo> macx
cd macx
./install-requirements.sh
./install-launcher.sh
```

The first script installs the requirements (it asks for your password). The second adds MacX to your app menu and Desktop. You can also run it directly:

```sh
python3 macx.py
```

## How it works

- MACs are set with `ip link set dev <card> address <mac>`, taking the card down and back up while it does this.
- Changes last until you reboot (unless startup spoofing is on) or click Restore.
- Original MACs are saved the first time MacX sees each card (`~/.config/macx/`). The startup service also saves the factory MACs at boot (`/var/lib/macx/`).
- On systemd it installs `/etc/systemd/system/macx.service` (runs before `network-pre.target`, NetworkManager and systemd-networkd). On OpenRC it installs `/etc/init.d/macx` (runs before `network-manager`/`net`).
- The startup service runs a root-owned copy of the script from `/usr/local/lib/macx/`, so nothing running as your user can change what runs as root at boot. Untick the checkbox to turn it off.

## Notes

- Wi-Fi drops for a few seconds whenever a MAC changes.
- Some drivers don't allow MAC changes. MacX tells you if a change didn't take.
- Many networks (schools, workplaces) register devices by MAC. A new MAC can mean signing in again, and some networks' rules don't allow spoofing.
- This program only works on Linux.

## Building the .deb

```sh
./build-deb.sh 1.1.0
```

The package is written to `dist/macx_1.1.0_all_jzmrofficial.deb`.
