#!/usr/bin/env python3
"""
MacX - a small native (Tkinter) GUI for changing a network
interface's MAC address on Linux.

Run:   python3 macx.py
Needs: python3-tk  (Debian/Ubuntu: sudo apt install python3-tk)
       iproute2 (`ip`), and root - either run with sudo, or the app
       will ask for your password through pkexec when you hit Apply.
"""

import json
import os
import random
import re
import shutil
import subprocess
from pathlib import Path

SYS_NET = Path("/sys/class/net")
MAC_RE = re.compile(r"^([0-9a-f]{2}:){5}[0-9a-f]{2}$")
# Remembers each interface's MAC the first time this app sees it,
# so "Restore" works even if the NIC doesn't expose a permanent address.
def _real_user_home():
    """Your home folder even when started with sudo (so sudo and non-sudo runs share one file)."""
    sudo_user = os.environ.get("SUDO_USER")
    if sudo_user and sudo_user != "root":
        import pwd
        try:
            return Path(pwd.getpwnam(sudo_user).pw_dir)
        except KeyError:
            pass
    return Path.home()


STATE_FILE = _real_user_home() / ".config" / "macx" / "original_macs.json"

# Startup (boot) service. The boot copy of this script lives in a root-owned
# folder so nothing running as your user can change what runs as root at boot.
SYS_INSTALL_DIR = Path("/usr/local/lib/macx")
SYS_SCRIPT = SYS_INSTALL_DIR / "macx.py"
SYS_CONF = Path("/etc/macx.json")
SYS_ORIGINALS = Path("/var/lib/macx/original_macs.json")  # real MACs, saved at boot
INIT_SCRIPT = Path("/etc/init.d/macx")
RUNLEVEL_LINK = Path("/etc/runlevels/default/macx")

# Names used before the app was called MacX - still read, and cleaned up on toggle.
LEGACY_STATE_FILE = _real_user_home() / ".config" / "mac_spoofer" / "original_macs.json"
LEGACY_SYS_ORIGINALS = Path("/var/lib/mac-spoofer/original_macs.json")
LEGACY_RUNLEVEL_LINK = Path("/etc/runlevels/default/mac-spoofer")
LEGACY_SYS_FILES = [Path("/etc/init.d/mac-spoofer"), Path("/etc/mac-spoofer.json"),
                    Path("/usr/local/lib/mac-spoofer"), Path("/var/lib/mac-spoofer")]
INIT_SCRIPT_TEXT = """#!/sbin/openrc-run
# Installed by MacX. Turn off with the app's "Spoof all on startup" box.
description="Randomize MAC addresses before the network starts"

depend() {
    after udev kmod
    before network-manager networking net
}

start() {
    ebegin "Spoofing MAC addresses"
    /usr/bin/python3 -I /usr/local/lib/macx/macx.py --boot
    eend $?
}
"""

# A few real vendor prefixes (OUIs) so a random MAC can look like a normal card.
VENDOR_OUIS = {
    "Random (locally administered)": None,
    "Intel": ["00:1b:21", "3c:a9:f4", "a4:4e:31", "f8:16:54"],
    "Realtek": ["00:e0:4c", "48:5d:60"],
    "Apple": ["a4:83:e7", "f0:18:98", "3c:22:fb"],
    "Samsung": ["8c:77:12", "5c:0a:5b", "f4:7b:5e"],
    "TP-Link": ["50:c7:bf", "c0:4a:00", "ec:08:6b"],
    "Broadcom": ["00:10:18", "00:90:4c"],
}


# ----------------------------------------------------------------- logic ---

def list_interfaces():
    """Physical-ish interfaces that have a changeable MAC (skips lo, veth, bridges, tunnels)."""
    out = []
    if not SYS_NET.exists():
        return out
    for dev in sorted(SYS_NET.iterdir()):
        name = dev.name
        if name == "lo" or name.startswith(("veth", "br-", "docker", "virbr")):
            continue
        mac = read_mac(name)
        if not mac or mac == "00:00:00:00:00:00":  # tunnels like wg0 have no MAC
            continue
        out.append(name)
    return out


def read_mac(iface):
    try:
        return (SYS_NET / iface / "address").read_text().strip().lower()
    except OSError:
        return ""


def read_permanent_mac(iface):
    """Burned-in MAC via ethtool if available, else the one we saved earlier."""
    if shutil.which("ethtool"):
        try:
            r = subprocess.run(["ethtool", "-P", iface], capture_output=True, text=True, timeout=3)
            m = re.search(r"(([0-9a-f]{2}:){5}[0-9a-f]{2})", r.stdout.lower())
            if m and m.group(1) != "00:00:00:00:00:00":
                return m.group(1)
        except (OSError, subprocess.SubprocessError):
            pass
    return load_saved().get(iface, "")


def _read_json(path):
    try:
        data = json.loads(Path(path).read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def load_saved():
    """Saved original MACs. The boot service's record wins: it reads them straight off the hardware."""
    saved = {}
    for f in (LEGACY_STATE_FILE, STATE_FILE, LEGACY_SYS_ORIGINALS, SYS_ORIGINALS):
        saved.update({k: v for k, v in _read_json(f).items() if v})
    return saved


def is_hardware_mac(iface):
    """True if the kernel says the current MAC is the card's own (not set by software)."""
    try:
        return (SYS_NET / iface / "addr_assign_type").read_text().strip() == "0"
    except OSError:
        return False


def is_up(iface):
    try:
        return int((SYS_NET / iface / "flags").read_text().strip(), 16) & 0x1 == 1
    except (OSError, ValueError):
        return True


def remember_original(iface):
    """Save the current MAC as 'original' the first time we see this interface."""
    saved = load_saved()
    if iface not in saved:
        saved[iface] = read_mac(iface)
        STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        STATE_FILE.write_text(json.dumps(saved, indent=2))
        # Under sudo, hand the file back to the real user so normal runs can still update it.
        uid, gid = os.environ.get("SUDO_UID"), os.environ.get("SUDO_GID")
        if os.geteuid() == 0 and uid and gid:
            for p in (STATE_FILE.parent, STATE_FILE):
                try:
                    os.chown(p, int(uid), int(gid))
                except OSError:
                    pass


def default_interface(ifaces):
    """The interface your internet actually goes through (default route), else the first one."""
    try:
        r = subprocess.run(["ip", "route", "show", "default"], capture_output=True, text=True, timeout=3)
        m = re.search(r"\bdev (\S+)", r.stdout)
        if m and m.group(1) in ifaces:
            return m.group(1)
    except (OSError, subprocess.SubprocessError):
        pass
    return ifaces[0] if ifaces else ""


def normalize_mac(text):
    t = text.strip().lower().replace("-", ":").replace(".", "")
    if re.fullmatch(r"[0-9a-f]{12}", t):
        t = ":".join(t[i:i + 2] for i in range(0, 12, 2))
    return t


def validate_mac(mac):
    """Return an error string, or None if the MAC is usable."""
    if not MAC_RE.match(mac):
        return "Format must be like 02:1a:2b:3c:4d:5e"
    first = int(mac[:2], 16)
    if first & 0x01:
        return "First byte is odd = multicast address; interfaces won't accept it."
    if mac == "00:00:00:00:00:00":
        return "All-zero MAC is not allowed."
    return None


def random_mac(vendor="Random (locally administered)"):
    ouis = VENDOR_OUIS.get(vendor)
    if ouis:
        prefix = random.choice(ouis)
        tail = [random.randint(0, 255) for _ in range(3)]
        return prefix + ":" + ":".join(f"{b:02x}" for b in tail)
    # Locally administered (bit 1 set), unicast (bit 0 clear).
    first = (random.randint(0, 255) & 0xFC) | 0x02
    rest = [random.randint(0, 255) for _ in range(5)]
    return ":".join(f"{b:02x}" for b in [first] + rest)


def set_mac(iface, mac):
    set_macs({iface: mac})


def set_macs(changes):
    """Set several MACs at once ({iface: mac}) with a single password prompt.
    Each interface: down -> set address -> up. One failing doesn't stop the rest."""
    if not changes:
        return
    ip = shutil.which("ip") or "/usr/sbin/ip"
    parts = ["rc=0"]
    for iface, mac in changes.items():
        if not re.fullmatch(r"[A-Za-z0-9_.\-]+", iface):
            raise ValueError(f"Bad interface name: {iface}")
        if validate_mac(mac):
            raise ValueError(f"{iface}: {validate_mac(mac)}")
        step = (
            f"{ip} link set dev {iface} down; "
            f"{ip} link set dev {iface} address {mac} || {{ echo 'failed on {iface}' >&2; rc=1; }}"
        )
        if is_up(iface):  # leave cards that were down (e.g. at boot) down
            step += f"; {ip} link set dev {iface} up"
        parts.append(step)
    parts.append("exit $rc")
    cmd = ["sh", "-c", "; ".join(parts)]
    if os.geteuid() != 0:
        if not shutil.which("pkexec"):
            raise PermissionError("Need root. Re-run with: sudo python3 macx.py")
        cmd = ["pkexec"] + cmd
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode == 126:
        raise PermissionError("Authentication cancelled.")
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout or "ip command failed").strip())


# ------------------------------------------------------- startup service ---

def _link_exists(p):
    return p.exists() or p.is_symlink()


def boot_enabled():
    return _link_exists(RUNLEVEL_LINK) or _link_exists(LEGACY_RUNLEVEL_LINK)


def _remove_legacy_service():
    """Switch off and delete the service installed under the old 'mac-spoofer' name."""
    if _link_exists(LEGACY_RUNLEVEL_LINK):
        subprocess.run(["/sbin/rc-update", "del", "mac-spoofer", "default"], check=False)
    for p in LEGACY_SYS_FILES:
        if p.is_dir() and not p.is_symlink():
            shutil.rmtree(p, ignore_errors=True)
        elif _link_exists(p):
            p.unlink()


def _write_root_file(path, text, mode):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text)
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def record_hardware_macs(ifaces):
    """Save the real MAC of every card that's still on its factory address."""
    saved = _read_json(SYS_ORIGINALS)
    for i in ifaces:
        if is_hardware_mac(i):
            saved[i] = read_mac(i)
    _write_root_file(SYS_ORIGINALS, json.dumps(saved, indent=2), 0o644)


def cmd_boot():
    """Run by the startup service (as root, before NetworkManager)."""
    import time
    ifaces = list_interfaces()
    for _ in range(10):  # Wi-Fi firmware can appear a moment late
        if any(i.startswith(("wl", "en", "eth")) for i in ifaces):
            break
        time.sleep(0.5)
        ifaces = list_interfaces()
    vendor = _read_json(SYS_CONF).get("vendor")
    if vendor not in VENDOR_OUIS:
        vendor = "Random (locally administered)"
    record_hardware_macs(ifaces)
    changes = {i: random_mac(vendor) for i in ifaces}
    set_macs(changes)
    for i, m in changes.items():
        print(f"macx: {i} -> {read_mac(i)}")
    return 0


def cmd_enable_boot(vendor):
    """Install the root-owned boot copy + OpenRC service and switch it on (run as root)."""
    if vendor not in VENDOR_OUIS:
        raise SystemExit(f"Unknown vendor style: {vendor}")
    SYS_INSTALL_DIR.mkdir(parents=True, exist_ok=True)
    os.chmod(SYS_INSTALL_DIR, 0o755)
    _write_root_file(SYS_SCRIPT, Path(__file__).read_text(), 0o755)
    _write_root_file(SYS_CONF, json.dumps({"vendor": vendor}, indent=2), 0o644)
    _write_root_file(INIT_SCRIPT, INIT_SCRIPT_TEXT, 0o755)
    record_hardware_macs(list_interfaces())
    legacy = _read_json(LEGACY_SYS_ORIGINALS)  # keep real MACs the old service saved
    if legacy:
        merged = {**legacy, **_read_json(SYS_ORIGINALS)}
        _write_root_file(SYS_ORIGINALS, json.dumps(merged, indent=2), 0o644)
    subprocess.run(["/sbin/rc-update", "add", "macx", "default"], check=True)
    _remove_legacy_service()
    return 0


def cmd_disable_boot():
    if _link_exists(RUNLEVEL_LINK):
        subprocess.run(["/sbin/rc-update", "del", "macx", "default"], check=True)
    if _link_exists(LEGACY_RUNLEVEL_LINK):
        subprocess.run(["/sbin/rc-update", "del", "mac-spoofer", "default"], check=True)
    return 0


def toggle_boot(enable, vendor):
    """Called from the GUI: re-runs this script as root (one password prompt)."""
    me = str(Path(__file__).resolve())
    args = ["--enable-boot", vendor] if enable else ["--disable-boot"]
    cmd = ["/usr/bin/python3", "-I", me] + args
    if os.geteuid() != 0:
        cmd = ["pkexec"] + cmd
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode == 126:
        raise PermissionError("Authentication cancelled.")
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout or "failed").strip())


# ------------------------------------------------------------------- GUI ---

def run_gui():
    import tkinter as tk
    from tkinter import ttk, messagebox

    root = tk.Tk()
    root.title("MacX")
    root.resizable(False, False)
    pad = {"padx": 8, "pady": 4}

    frm = ttk.Frame(root, padding=12)
    frm.grid()

    iface_var = tk.StringVar()
    cur_var = tk.StringVar(value="-")
    orig_var = tk.StringVar(value="-")
    new_var = tk.StringVar()
    vendor_var = tk.StringVar(value="Random (locally administered)")
    status_var = tk.StringVar(value="Pick an interface.")

    ttk.Label(frm, text="Interface:").grid(row=0, column=0, sticky="w", **pad)
    iface_box = ttk.Combobox(frm, textvariable=iface_var, state="readonly", width=20)
    iface_box.grid(row=0, column=1, sticky="w", **pad)
    ttk.Button(frm, text="Refresh", command=lambda: refresh_list()).grid(row=0, column=2, **pad)

    ttk.Label(frm, text="Current MAC:").grid(row=1, column=0, sticky="w", **pad)
    ttk.Label(frm, textvariable=cur_var, font=("TkFixedFont", 11, "bold")).grid(
        row=1, column=1, columnspan=2, sticky="w", **pad)

    ttk.Label(frm, text="Original MAC:").grid(row=2, column=0, sticky="w", **pad)
    ttk.Label(frm, textvariable=orig_var, font=("TkFixedFont", 11)).grid(
        row=2, column=1, columnspan=2, sticky="w", **pad)

    ttk.Separator(frm).grid(row=3, column=0, columnspan=3, sticky="ew", pady=8)

    ttk.Label(frm, text="New MAC:").grid(row=4, column=0, sticky="w", **pad)
    ttk.Entry(frm, textvariable=new_var, width=22, font=("TkFixedFont", 11)).grid(
        row=4, column=1, sticky="w", **pad)
    ttk.Button(frm, text="Randomize", command=lambda: new_var.set(random_mac(vendor_var.get()))).grid(
        row=4, column=2, **pad)

    ttk.Label(frm, text="Vendor style:").grid(row=5, column=0, sticky="w", **pad)
    ttk.Combobox(frm, textvariable=vendor_var, values=list(VENDOR_OUIS), state="readonly", width=28).grid(
        row=5, column=1, columnspan=2, sticky="w", **pad)

    btns = ttk.Frame(frm)
    btns.grid(row=6, column=0, columnspan=3, pady=(10, 4))
    ttk.Button(btns, text="Apply", command=lambda: apply(new_var.get())).grid(row=0, column=0, padx=6)
    ttk.Button(btns, text="Restore Original", command=lambda: apply(orig_var.get())).grid(row=0, column=1, padx=6)

    ttk.Separator(frm).grid(row=7, column=0, columnspan=3, sticky="ew", pady=8)

    all_btns = ttk.Frame(frm)
    all_btns.grid(row=8, column=0, columnspan=3, pady=(0, 4))
    ttk.Button(all_btns, text="Spoof ALL Interfaces", command=lambda: spoof_all()).grid(row=0, column=0, padx=6)
    ttk.Button(all_btns, text="Restore ALL", command=lambda: restore_all()).grid(row=0, column=1, padx=6)

    boot_var = tk.BooleanVar(value=boot_enabled())
    ttk.Checkbutton(all_btns, text="Spoof all on startup (uses the vendor style above)",
                    variable=boot_var, command=lambda: on_boot_toggle()).grid(
        row=1, column=0, columnspan=2, sticky="w", pady=(8, 0))

    def on_boot_toggle():
        want = boot_var.get()
        status_var.set("Turning startup spoofing " + ("on..." if want else "off..."))
        root.update_idletasks()
        try:
            toggle_boot(want, vendor_var.get())
        except Exception as e:
            messagebox.showerror("MacX", str(e))
        boot_var.set(boot_enabled())
        if boot_var.get() == want:
            status_var.set(f"Startup spoofing is {'ON' if want else 'OFF'}"
                           + (f" ({vendor_var.get()})." if want else "."))
        else:
            status_var.set("Startup spoofing unchanged.")

    overview_var = tk.StringVar()
    ttk.Label(frm, textvariable=overview_var, font=("TkFixedFont", 10), justify="left").grid(
        row=9, column=0, columnspan=3, sticky="w", **pad)

    ttk.Label(frm, textvariable=status_var, foreground="#555", wraplength=380).grid(
        row=10, column=0, columnspan=3, sticky="w", **pad)

    def refresh_overview():
        lines = []
        for i in iface_box["values"]:
            cur, orig = read_mac(i), read_permanent_mac(i)
            tag = "SPOOFED" if orig and cur != orig else "original"
            lines.append(f"{i:<8} {cur}  {tag}")
        overview_var.set("\n".join(lines))

    def run_bulk(changes, what):
        if not changes:
            status_var.set(f"Nothing to {what}.")
            return
        status_var.set(f"Working on {', '.join(changes)}... (Wi-Fi will blip)")
        root.update_idletasks()
        try:
            set_macs(changes)
        except Exception as e:
            messagebox.showerror("MacX", str(e))
        refresh_info()
        ok = [i for i, m in changes.items() if read_mac(i) == m]
        bad = [i for i in changes if i not in ok]
        msg = f"Done: {', '.join(ok)}." if ok else "Nothing changed."
        if bad:
            msg += f" Didn't take: {', '.join(bad)}."
        status_var.set(msg)

    def spoof_all():
        ifaces = list(iface_box["values"])
        run_bulk({i: random_mac(vendor_var.get()) for i in ifaces}, "spoof")

    def restore_all():
        changes = {}
        for i in iface_box["values"]:
            orig = read_permanent_mac(i)
            if orig and read_mac(i) != orig:
                changes[i] = orig
        run_bulk(changes, "restore (everything is already original)")

    def refresh_info(*_):
        for i in iface_box["values"]:
            remember_original(i)  # so Restore ALL knows every card's real MAC
        refresh_overview()
        iface = iface_var.get()
        if not iface:
            return
        cur_var.set(read_mac(iface) or "-")
        orig_var.set(read_permanent_mac(iface) or "-")
        changed = cur_var.get() != orig_var.get() and orig_var.get() != "-"
        status_var.set("Spoofed." if changed else "Using original MAC.")

    def refresh_list():
        ifaces = list_interfaces()
        iface_box["values"] = ifaces
        if ifaces and iface_var.get() not in ifaces:
            iface_var.set(default_interface(ifaces))
        if not ifaces:
            status_var.set("No interfaces with a MAC address found.")
        refresh_info()

    def apply(mac_text):
        iface = iface_var.get()
        if not iface:
            messagebox.showwarning("MacX", "Pick an interface first.")
            return
        mac = normalize_mac(mac_text)
        err = validate_mac(mac)
        if err:
            messagebox.showerror("Invalid MAC", err)
            return
        status_var.set(f"Setting {iface} to {mac}...")
        root.update_idletasks()
        try:
            set_mac(iface, mac)
        except Exception as e:
            status_var.set("Failed.")
            messagebox.showerror("MacX", str(e))
            return
        refresh_info()
        if read_mac(iface) == mac:
            status_var.set(f"Done: {iface} is now {mac}")
        else:
            status_var.set("Command ran but MAC didn't change (driver may not allow it).")

    iface_box.bind("<<ComboboxSelected>>", refresh_info)
    new_var.set(random_mac())
    refresh_list()
    root.mainloop()


def main(argv):
    if argv[:1] in (["--boot"], ["--enable-boot"], ["--disable-boot"]):
        if os.geteuid() != 0:
            raise SystemExit("This option needs root.")
        if argv[0] == "--boot":
            return cmd_boot()
        if argv[0] == "--enable-boot":
            return cmd_enable_boot(argv[1] if len(argv) > 1 else "Random (locally administered)")
        return cmd_disable_boot()
    try:
        run_gui()
    except ImportError:
        raise SystemExit("Tkinter missing. Install it:  sudo apt install python3-tk")
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main(sys.argv[1:]))
