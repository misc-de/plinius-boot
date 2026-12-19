#!/usr/bin/env python3
"""Tests the logic of the guided flow without a phone and without a window: the tool check, what the
app makes of a phone, and how it reads the memory card. card-plinius.txt is the real output of
CARD_SCRIPT on a Plinius with Ubuntu Touch and Arch on its card. The pages of the way back to Volla OS
are built on a display of their own (gtk4-broadwayd), if it is installed, and never shown."""
import atexit
import hashlib
import importlib.machinery
import importlib.util
import io
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import time
import types
import urllib.error

sys.dont_write_bytecode = True
here = pathlib.Path(__file__).resolve().parent
tmp = pathlib.Path(tempfile.mkdtemp())
atexit.register(shutil.rmtree, tmp, ignore_errors=True)
for variable in ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME", "XDG_RUNTIME_DIR"):
    os.environ[variable] = str(tmp)
os.environ["LC_ALL"] = "C.UTF-8"
os.environ["LANGUAGE"] = "en"
# A display of its own for the pages, never the desktop's: GTK's broadway backend, if it is installed. GTK opens
# its display when the app is loaded
if shutil.which("gtk4-broadwayd"):
    number = 40 + os.getpid() % 200
    broadway = subprocess.Popen(["gtk4-broadwayd", "--address", "127.0.0.1", f":{number}"],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    atexit.register(broadway.kill)
    for _wait in range(50):
        if any(name.startswith("broadway") for name in os.listdir(tmp)):
            break
        time.sleep(0.1)
    os.environ["GDK_BACKEND"], os.environ["BROADWAY_DISPLAY"] = "broadway", f":{number}"

loader = importlib.machinery.SourceFileLoader("pocketarch_installer", str(here.parent / "pocketarch-installer"))
app = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
loader.exec_module(app)
# Nothing here may reach real data
assert app.CONFIG_HOME == str(tmp) and app.DATA_HOME == str(tmp), "not in the throw-away folder"


def check(name, condition):
    if not condition:
        sys.exit(f"FAILED: {name}")
    print(f"  ok: {name}")


# The memory card
card = app.parse_card((here / "card-plinius.txt").read_text())
check("the card and its size", card["disk"] == "mmcblk0" and card["size"] == 499744768 * 512)
check("five partitions in order", [p["number"] for p in card["parts"]] == [1, 2, 3, 4, 5])
check("a full card has no space worth using", card["largest_free"] < 4 << 20)
by_file = {e["file"]: e for e in card["entries"]}
check("Volla OS is the phone's own system", by_file["real.conf"]["own_system"] and not by_file["real.conf"]["system"])
check("the entry that starts the phone's own storage, only with a partition of boot entries",
      app.card_own_entry(card) is by_file["real.conf"] and app.card_own_entry(dict(card, settings=None)) is None
      and app.card_own_entry(None) is None
      and app.card_own_entry(dict(card, entries=[e for e in card["entries"] if not e["own_system"]])) is None)
ut, arch = by_file["rom0.conf"], by_file["rom1.conf"]
check("xpart gives system and data", (ut["system"]["number"], ut["data"]["number"]) == (2, 3)
      and (arch["system"]["number"], arch["data"]["number"]) == (4, 5))
check("Ubuntu Touch with its version", ut["system"]["system"]["name"] == "Ubuntu Touch"
      and ut["system"]["system"]["version"] == "24.04-2.x")
check("the running system is marked", arch["system"]["running"] and not ut["system"]["running"])
check("a data partition holds no system", not arch["data"]["system"])

check("the partition with the boot entries", card["settings"] == "mmcblk0p1")
check("GPT types", card["parts"][2]["type"] == app.GPT_HOME and card["parts"][3]["type"] != app.GPT_HOME)
check("the file systems", card["parts"][1]["fs"]["bytes"] == 1324955 * 4096 and "fs" not in card["parts"][0])
# As measured on the phone: Ubuntu Touch switches gpt-auto off, Arch does not, so /home is on p3
check("Arch keeps /home on the data of Ubuntu Touch", app.home_users(card) == {3: ["Arch Linux"]})
check("the warning is on the place of Ubuntu Touch", app.place_warnings(card, ut) and not app.place_warnings(card, arch))
check("a kernel folder in use by another system", app.uses_kernel_of(card, ut) == ["Arch Linux"] and not app.uses_kernel_of(card, arch))
off = dict(arch, options=arch["options"] + " systemd.gpt_auto=0")
check("systemd.gpt_auto=0 ends it", app.home_users(dict(card, entries=[ut, off])) == {})
check("two places, nothing free", [e["file"] for e in app.card_places(card)] == ["rom0.conf", "rom1.conf"]
      and app.free_pairs(card) == [])
big, small = {"number": 5, "size": 200 << 30, "fs": {"bytes": 192 << 30, "used": 4 << 30}}, {"number": 3, "size": 16 << 30}
check("a big empty file system is made smaller first", app.needs_shrinking(big, small))
check("it fits then", not app.copy_problem(big, small))
filled = dict(big, fs={"bytes": 192 << 30, "used": 100 << 30})
check("too much data does not", "does not fit" in app.copy_problem(filled, small))
check("what cannot be read goes only as a whole", app.copy_problem({"number": 5, "size": 200 << 30}, small)
      and not app.copy_problem({"number": 3, "size": 16 << 30}, dict(big)))
check("a full file system in the same size stays", not app.needs_shrinking(
    {"size": 16 << 30, "fs": {"bytes": 16 << 30, "used": 12 << 30}}, {"size": 17 << 30}))
text = app.entry_text(arch, title="New\nline", system={"number": 6, "name": "mmcblk0p6"}, data={"number": 7, "name": "mmcblk0p7"})
check("an entry keeps the rest of its lines", "rom0/zImage" in text and "xpart 6:7\n" in text
      and "systempart=/dev/mmcblk0p6 datapart=/dev/mmcblk0p7" in text and "bootopt=" in text)
check("a title cannot add a line", "title Newline\n" in text and text.count("\n") == len(arch["raw"]))
for name in ("mmcblk0p1;reboot", "../sda", "sda1", "mmcblk0"):
    try:
        app.part_path({"name": name})
        check(f"{name} is refused", False)
    except app.Failed:
        pass
check("only partitions of the card go into a command", app.part_path({"name": "mmcblk0p12"}) == "/dev/mmcblk0p12")

userdata = card["userdata"]
check("userdata as measured", (userdata["name"], userdata["disk"], userdata["sector_size"], userdata["count"]) == ("sdc76", "sdc", 4096, 78))
check("room for places, with a minimum for Volla OS", app.internal_room(card) == userdata["size"] - app.USERDATA_MIN)
check("no place in the phone's storage yet", not [p for p in card["parts"] if p.get("internal")])
inner = app.parse_card("D\tmmcblk0\t100000\nU\tsdc76\tsdc\t8\t80\t4096\t78\nI\tsdc79\tplinius_sys1\t100\t200\n"
                       "I\tsdc80\tuserdata\t100\t200\nI\tsda1\tplinius_sys2;reboot\t100\t200\n"
                       "E\tr.conf\ttitle R\nE\tr.conf\toptions a systempart=/dev/disk/by-partlabel/plinius_sys1 b\n")
check("in the phone's storage only the app's own names count", [p["name"] for p in inner["parts"]] == ["sdc79"])
check("an entry finds its system by that name", inner["entries"][0]["system"]["name"] == "sdc79")
check("a place in the phone can be written", app.part_path(inner["parts"][0]) == "/dev/sdc79")
check("it boots by name", app.boot_path(inner["parts"][0]) == "/dev/disk/by-partlabel/plinius_sys1")
check("on the card by device", app.boot_path({"name": "mmcblk0p4"}) == "/dev/mmcblk0p4")
check("partitions of different media are never a pair", app.free_pairs(dict(card, entries=[], settings="", parts=[
    {"name": "mmcblk0p6", "number": 6}, {"name": "sdc79", "number": 79, "internal": True}])) == [])
check("a shrink needs a readable file system", app.card_resize_problem({"number": 1, "size": 5}, 1))
check("a shrink needs to make it smaller", app.card_resize_problem(big, 300 << 30))
check("a shrink cannot go below what is used", "cannot become" in app.card_resize_problem(big, 3 << 30))
check("a shrink within reason", not app.card_resize_problem(big, 8 << 30))

check("no card", app.parse_card("") is None)
hostile = "\n".join((
    "D\t../../etc\t100",                     # a path as the disk
    "D\tmmcblk0\t100000",
    "P\tmmcblk0p1;reboot\t2048\t100",        # a command in the name
    "P\tmmcblk0p2\t2048\tmany",              # not a number
    "P\tmmcblk0p3\t2048\t1000",
    "O\tmmcblk0p9\tNAME=unknown",            # a partition that was not listed
    "E\t../../evil.conf\ttitle evil",        # a path as the file name
    "E\trom.conf\ttitle " + "x" * 500,       # far too long
    "E\trom.conf\txpart 3:99",               # a partition that does not exist
    "E\trom.conf\txtype UT",
))
bad = app.parse_card(hostile)
check("wrong lines are dropped", [p["number"] for p in bad["parts"]] == [3] and bad["disk"] == "mmcblk0")
check("wrong entries are dropped", [e["file"] for e in bad["entries"]] == ["rom.conf"])
check("long titles are cut", len(bad["entries"][0]["title"]) <= 60)
check("an unknown partition is no partition", bad["entries"][0]["data"] is None
      and bad["entries"][0]["system"]["number"] == 3)

# Free areas
check("an empty disk is free up to the backup GPT", app.free_areas(100000, []) == [(2048, 100000 - 2048 - 34)])
check("gaps in any order", app.free_areas(100000, [(50000, 1000), (2048, 1000)]) ==
      [(3048, 46952), (51000, 100000 - 51000 - 34)])
check("no gap", app.free_areas(10034, [(2048, 8000)]) == [])

# The boot menu and how the card is divided, as the phone page shows them
layout = {"android": [], "storage": [], "card": card, "complete": True}
check("the boot menu in the order of its files", [app.entry_title(e) for e in app.boot_entries(layout)]
      == ["VollaOS", "Ubuntu Touch", "Arch Linux"])
check("without a card only the phone's own system", app.boot_entries(dict(layout, card=None)) == [app.OWN_ENTRY]
      and app.entry_title(app.OWN_ENTRY) == "Volla OS")
# The entry the boot menu starts by itself: db/last_index, counted in the bootloader's order (see entry_order)
check("the card's last_index is read, a strange one is not", card["last_index"] is None
      and app.parse_card((here / "card-plinius.txt").read_text() + "X\t2\n")["last_index"] == 2
      and app.parse_card((here / "card-plinius.txt").read_text() + "X\t12345\n")["last_index"] is None)
menu_card = dict(card, last_index=1, order=["rom1.conf", "real.conf", "rom0.conf"])
check("the default entry in the bootloader's order, not in the order of the files",
      app.card_default_entry(menu_card)["file"] == "real.conf"
      and app.card_default_entry(dict(menu_card, last_index=0))["title"] == "Arch Linux"
      and app.card_default_entry(dict(menu_card, last_index=7)) is None and app.card_default_entry(card) is None)
menus = {}
app.remember_boot_menu(menus, "M1", menu_card)
app.remember_boot_menu(menus, "M2", dict(menu_card, last_index=0))
app.remember_boot_menu(menus, "M3", None)
app.remember_boot_menu(menus, "M4", dict(card, settings=""))
app.remember_boot_menu(menus, "M5", card)
check("kept per phone: no menu without a card or without boot entries, whether it starts the phone itself, and which "
      "entry it starts", menus["boot_menu"] == {
          "M1": {"menu": True, "default_own": True, "default": "real.conf"},
          "M2": {"menu": True, "default_own": False, "default": "rom1.conf"},
          "M3": {"menu": False}, "M4": {"menu": False}, "M5": {"menu": True, "default_own": None}})
# The card's partitions without a name: in the partition list as card-p<number>, in the group of the card
listed = app.parse_partitions("P\tcard-p2\t/dev/mmcblk0p2\t1048576\t-\tmmcblk0\tsd\t\n"
                              "P\tabm_settings\t/dev/mmcblk0p1\t4096\t-\tmmcblk0\tsd\t\n"
                              "P\tboot_a\t/dev/sdc12\t4096\t-\tsdc\tintern\t\n")
huge = app.parse_partitions("P\tuserdata\t/dev/block/sde33\t1951047680\t-\tsde\tintern\t\n")
check("sizes come in units of 512 bytes, so a terabyte never wraps in Android's 32-bit shell",
      huge[0].size == 1951047680 * 512 and listed[0].size == 1048576 * 512)
check("unnamed partitions of the card are backed up with it", [(p.name, p.group) for p in listed] == [
    ("card-p2", app.SDCARD), ("abm_settings", app.SDCARD), ("boot_a", app.BOOT)])
check("where an entry is", app.entry_internal(by_file["real.conf"]) and not app.entry_internal(ut)
      and app.entry_summary(layout, arch) == "Arch Linux ARM · Memory card")
segments = app.card_segments(card)
check("the card from start to end", [s[2]["number"] for s in segments if s[2]] == [1, 2, 3, 4, 5]
      and [s[0] for s in segments] == sorted(s[0] for s in segments))
check("alignment gaps are no free space", all(s[1] * app.SECTOR >= app.FREE_MIN for s in segments if not s[2]))
parts = {p["number"]: p for p in card["parts"]}
check("what each partition is for", app.part_role(card, parts[1]) == ("settings", None)
      and app.part_role(card, parts[4]) == ("system", arch) and app.part_role(card, parts[3]) == ("data", ut))
check("the facts of a partition", app.part_text(parts[3]).startswith("mmcblk0p3 · ") and "/home" in app.part_text(parts[3])
      and "running now" in app.part_text(parts[4]))
mine = app.Backup("/nowhere", {"device": {"serial": "A1", "name": "Volla Phone Plinius"}})
other = app.Backup("/nowhere", {"device": {"serial": "B2", "name": "Volla Phone Plinius"}})
phone = app.Device("ssh:x", "ssh", info={"serial": "A1"})
check("only the backups of this phone", app.belongs_to(mine, phone) and not app.belongs_to(other, phone))
known = app.offline_device("A1", "Some phone", {"known": {"A1": "volla-plinius"}})
check("a known phone keeps its profile", known.profile.id == "volla-plinius" and known.mode_text() == "Not connected"
      and not known.can_read)
check("an unknown one its name", app.offline_device("C3", "Pixel", {}).title() == "Pixel")

# The tool check, with programs that behave as told
bin_dir = tmp / "bin"
bin_dir.mkdir()


def fake(name, body):
    path = bin_dir / name
    path.write_text(f"#!/bin/sh\n{body}\n")
    path.chmod(0o755)


old_path = os.environ["PATH"]
os.environ["PATH"] = str(bin_dir)
for tool in ("adb", "fastboot", "ssh", "ip"):
    fake(tool, "exit 0")
fake("ssh-keygen", "exit 1")     # answers its help with an error, which is fine
check("all tools work", not any(problem for _n, _p, problem in app.check_tools()))
(bin_dir / "adb").unlink()
fake("fastboot", 'echo "libfoo.so missing" >&2; exit 1')
(bin_dir / "ip").write_text("#!/bin/sh\n")
(bin_dir / "ip").chmod(0o644)    # there, but may not be run
tools = {name: problem for name, _purpose, problem in app.check_tools()}
check("a missing program is named", tools["adb"] == "Not installed.")
check("a broken program says why", "libfoo.so missing" in tools["fastboot"])
check("a program that may not be run is named", tools["ip"] in ("Cannot be run.", "Not installed."))
check("the others are fine", not tools["ssh"] and not tools["ssh-keygen"])
os.environ["PATH"] = old_path

# What to install
release = tmp / "os-release"
for content, family in (('ID=manjaro\nID_LIKE=arch\n', "arch"), ('ID=arch\n', "arch"),
                        ('ID=ubuntu\nID_LIKE="debian"\n', "debian"), ('ID="rocky"\nID_LIKE="rhel centos fedora"\n', "fedora"),
                        ('ID=plan9\n', "")):
    release.write_text(content)
    check(f"{content.split()[0]} is {family or 'not known'}", app.system_family(str(release)) == family)
check("no file", app.system_family(str(tmp / "missing")) == "")
check("packages only once", app.install_hint(["adb", "fastboot", "ip"], "arch") == "sudo pacman -S android-tools iproute2")
check("no hint for an unknown system", app.install_hint(["adb"], "") == "")

# A phone this user may not open
sysfs, dev = tmp / "sys", tmp / "dev"
(sysfs / "real/1-2/1-2:1.0").mkdir(parents=True)
for name, value in (("bInterfaceClass", "ff"), ("bInterfaceSubClass", "42"), ("bInterfaceProtocol", "03")):
    (sysfs / "real/1-2/1-2:1.0" / name).write_text(value + "\n")
(sysfs / "real/1-2/busnum").write_text("1\n")
(sysfs / "real/1-2/devnum").write_text("7\n")
(sysfs / "bus").mkdir()
(sysfs / "bus/1-2:1.0").symlink_to(sysfs / "real/1-2/1-2:1.0")
(dev / "001").mkdir(parents=True)
node = dev / "001/007"
node.write_text("")
node.chmod(0o600)
check("a phone the user may open", not app.usb_blocked(str(sysfs / "bus"), str(dev)))
node.chmod(0o000)
if os.getuid() != 0:
    check("a phone the user may not open", app.usb_blocked(str(sysfs / "bus"), str(dev)))
(sysfs / "real/1-2/1-2:1.0/bInterfaceProtocol").write_text("00\n")
check("another device does not count", not app.usb_blocked(str(sysfs / "bus"), str(dev)))


# What the app makes of a phone
def device(mode, info=None, profile=None, vars=None, access=True):
    plinius = next(p for p in app.PROFILES if p.id == profile) if profile else None
    return types.SimpleNamespace(mode=mode, info=info or {}, profile=plinius, rescue=(info or {}).get("os_id") == app.RESCUE_ID,
                                 access=types.SimpleNamespace(vars=vars or {}) if access else None)


check("Plinius Plus is a Plinius", app.is_plinius(device("ssh", profile="volla-plinius-plus")) is True)
check("Plinius is a Plinius", app.is_plinius(device("adb", profile="volla-plinius")) is True)
check("FLX1 is not", app.is_plinius(device("ssh", profile="furilabs-flx1")) is False)
check("an unknown phone in its system is not", app.is_plinius(device("adb", {"model": "Pixel"})) is False)
check("in fastboot it may be not known yet", app.is_plinius(device("fastboot")) is None)
check("fastboot says unlocked", app.bootloader_open(device("fastboot", vars={"unlocked": "yes"})) is True)
check("fastboot says locked", app.bootloader_open(device("fastboot", vars={"unlocked": "no"})) is False)
check("fastboot says nothing", app.bootloader_open(device("fastboot")) is None)
check("orange is unlocked", app.bootloader_open(device("ssh", {"verified_boot": "orange"})) is True)
check("green is locked", app.bootloader_open(device("adb", {"verified_boot": "green"})) is False)
check("yellow is locked", app.bootloader_open(device("adb", {"verified_boot": "yellow"})) is False)
check("the property helps out", app.bootloader_open(device("adb", {"flash_locked": "0"})) is True
      and app.bootloader_open(device("adb", {"flash_locked": "1"})) is False)
check("nothing known", app.bootloader_open(device("ssh")) is None)
check("the rescue system needs an open bootloader", app.bootloader_open(device("ssh", {"os_id": app.RESCUE_ID})) is True)
# Unlocking is confirmed in the bootloader's menu: Volume down selects, Power confirms; Volume up does nothing there
said, real_run = [], app.run
app.run = lambda cmd, timeout=None: (0, "", "")
app.unlock_bootloader(types.SimpleNamespace(access=types.SimpleNamespace(fb=lambda *a: list(a), unlocked=lambda: True)),
                      said.append)
app.run = real_run
check("unlocking asks for Volume down and Power on the phone", "Volume down" in said[0] and "Power" in said[0]
      and not any("Volume up" in s for s in said + list(app.unlock_steps())))

# Plus and Plinius are one phone to the software: Ubuntu Touch and Arch report a Plus as "Plinius"
plus, plain = (next(p for p in app.PROFILES if p.id == i) for i in ("volla-plinius-plus", "volla-plinius"))
check("both start the rescue system the same way", plain.rescue_partition == plus.rescue_partition == "init_boot"
      and plain.ota_index == plus.ota_index)
check("a Plus reads as Plus, under Arch as Plinius", app.find_profile({"model": "Volla Phone Plinius Plus"}) is plus
      and app.find_profile({"model": "Volla Phone Plinius"}) is plain)
check("a backup of the Plus fits, whatever the system says", app.same_profile("volla-plinius-plus", "volla-plinius")
      and app.same_profile("volla-plinius", "volla-plinius-plus") and app.same_profile("furilabs-flx1", "furilabs-flx1"))
check("another phone does not fit", not app.same_profile("volla-plinius", "furilabs-flx1")
      and not app.same_profile("furilabs-flx1", "furilabs-flx1s"))

config = {}
scanner = app.Scanner(config, lambda: None)
seen = types.SimpleNamespace(profile=plus, serial="S1", info={})
scanner.remember(seen)
check("the Plus is remembered", config["known"]["S1"] == "volla-plinius-plus")
under_arch = types.SimpleNamespace(profile=plain, serial="S1", info={})
scanner.remember(under_arch)
check("Arch does not make it a plain Plinius", config["known"]["S1"] == "volla-plinius-plus" and under_arch.profile is plus)
in_fastboot = types.SimpleNamespace(profile=None, serial="S1", info={})
scanner.remember(in_fastboot)
check("in fastboot it is known by its serial number", in_fastboot.profile is plus)
config["known"]["S2"] = "volla-plinius"
upgraded = types.SimpleNamespace(profile=plus, serial="S2", info={})
scanner.remember(upgraded)
check("Volla OS can correct a plain Plinius", config["known"]["S2"] == "volla-plinius-plus")

# A system that lets in SSH keys only (our Arch image): no password dialog, the way in is the rescue system
check("ssh names the ways in that are left", app.auth_methods("root@10.15.19.82: Permission denied (publickey).")
      == {"publickey"} and app.auth_methods("x: Permission denied (publickey,password).") == {"publickey", "password"})
check("a message without them says nothing", app.auth_methods("Connection closed by 10.15.19.82") is None)
check("password or keyboard-interactive take a password", app.takes_password({"publickey", "keyboard-interactive"})
      and app.takes_password({"password"}) and not app.takes_password({"publickey"}) and app.takes_password(None))


def scan_refused(err):
    """One round of scan_ssh over the USB network, every user refused with ssh's message err."""
    real = app.run, app.usbnet_link, app.dev_ssh_target
    app.run = lambda cmd, **_k: (255, "", err)
    app.usbnet_link = lambda: "usb-1"
    app.dev_ssh_target = lambda: None
    try:
        sc = app.Scanner({}, lambda: None)
        new = {}
        sc.scan_ssh({}, new)
        return new
    finally:
        app.run, app.usbnet_link, app.dev_ssh_target = real


found = scan_refused("root@10.15.19.82: Permission denied (publickey).")
d = found.get(f"ssh:{app.USBNET_HOST}:22")
check("keys only: no login, the rescue system instead", d and d.keys_only and d.login is None
      and "bootloader" in d.problem and "SSH" not in d.problem and not d.access)
found = scan_refused("root@10.15.19.82: Permission denied (publickey,password).")
d = found.get(f"ssh:{app.USBNET_HOST}:22")
check("a system that takes a password keeps the login", d and not d.keys_only and d.login
      and d.problem == "Log in to read the partitions.")
check("one that does not answer is not listed", scan_refused("ssh: connect to host 10.15.19.82: No route") == {})

# The steps of an installation: listed, the bar from one to the next, a time left only while bytes move
plan = app.StepPlan([("Writing", 1000), ("Fitting", 0), ("PIN", 0), ("Kernel", 100)])
check("before the first report nothing counts", plan.update(0, "Preparing", 0.0) == (-1, 0.0, None))
check("a step with bytes moves within its share", plan.update(0, "Writing", 1.0)[:2] == (0, 0.0)
      and plan.update(500, "Writing", 2.0)[:2] == (0, 0.125) and plan.update(1000, "Writing", 3.0)[:2] == (0, 0.25))
plan2 = app.StepPlan([("Writing", 1000), ("Fitting", 0)])
plan2.update(0, "Writing", 0.0)
idx, frac, eta = plan2.update(400, "Writing", 10.0)
check("its rate and time left", idx == 0 and abs(frac - 0.2) < 1e-9 and eta and abs(eta[0] - 40) < 1e-9
      and abs(eta[1] - 15) < 1e-9)
early = app.StepPlan([("W", 10)])
early.update(0, "W", 0.0)
check("no time left in the first seconds", early.update(5, "W", 2.0)[2] is None and early.update(5, "W", 4.0)[2])
idx, frac, eta = plan.update(1000, "Fitting", 3.0)
check("a step without bytes: its share, no rate, not 100 %", (idx, frac, eta) == (1, 0.25, None))
check("a part of a step keeps the step", plan.update(1000, "Resizing the file system", 4.0)[:2] == (1, 0.25))
check("the plan never goes back", plan.update(1000, "Writing", 5.0)[0] == 1)
check("the next step and the last one with bytes", plan.update(1000, "PIN", 6.0)[:2] == (2, 0.5)
      and plan.update(1000, "Kernel", 7.0)[:2] == (3, 0.75) and plan.update(1100, "Kernel", 8.0)[:2] == (3, 1.0))
plan.finish()
check("finished: every step done", plan.current == 4)

real_kernel_size = app.kernel_size
app.kernel_size = lambda _image: 30
img = types.SimpleNamespace(size=2000, vendor=None, in_data=False, android_size=0)
steps = app.card_steps("replace", img, True, "hash", "de_DE")
check("instead of a system: write, check, fit, empty, PIN, language, kernel, entries", [t for t, _s in steps] == [
    "Writing PocketArch to the memory card", "Checking PocketArch on the memory card",
    "Fitting the file system to the partition", "Emptying the data partition", "Setting the PIN", "Setting the language", "Copying the kernel", "Writing the boot entries"]
      and dict(steps)["Writing PocketArch to the memory card"] == 2000 and dict(steps)["Copying the kernel"] == 30)
steps = app.card_steps("fresh", types.SimpleNamespace(size=1, vendor=["vendor"], in_data=False), False, None, None)
check("a card set up anew starts with that, the drivers when they come along", [t for t, _s in steps] == [
    "Setting up the memory card", "Writing PocketArch to the memory card", "Checking PocketArch on the memory card", "Fitting the file system to the partition",
    "Copying the drivers of Volla OS", "Copying the kernel", "Writing the boot entries"])
check("a new place starts with the partition table",
      app.card_steps("add", img, False, None, None)[0][0] == "Changing the partition table")
inside = types.SimpleNamespace(size=2000, vendor=["vendor"], in_data=True, android_size=300)
steps = app.card_steps("replace", inside, True, "hash", "de_DE")
check("the system on the data partition: empty, Android image, system, fit, PIN, language, drivers, kernel, entries",
      [t for t, _s in steps] == [
          "Emptying the data partition", "Writing the Android image", "Checking the Android image",
          "Writing the system", "Checking the system", "Fitting the file system to the partition", "Setting the PIN", "Setting the language",
          "Copying the drivers of Volla OS", "Copying the kernel", "Writing the boot entries"]
      and dict(steps)["Writing the Android image"] == 300 and dict(steps)["Writing the system"] == 2000
      and dict(steps)["Checking the Android image"] == 300 and dict(steps)["Checking the system"] == 2000)
check("the same steps on a card set up anew, after setting it up",
      [t for t, _s in app.card_steps("fresh", inside, False, None, None)] == [
          "Setting up the memory card", "Emptying the data partition", "Writing the Android image",
          "Checking the Android image", "Writing the system", "Checking the system", "Fitting the file system to the partition", "Copying the drivers of Volla OS",
          "Copying the kernel", "Writing the boot entries"])
check("a free or replaced place shaped anew for it starts with the partition table",
      [t for t, _s in app.card_steps("replace", inside, True, None, None, True)][:2] == [
          "Changing the partition table", "Emptying the data partition"]
      and [t for t, _s in app.card_steps("free", inside, True, None, None, True)].count("Changing the partition table") == 1)
check("all bytes of it: system, Android image and kernel", app.card_total(inside) == 2000 + 300 + 30
      and app.card_total(img) == 2000 + 30)
app.kernel_size = real_kernel_size
check("leaving the rescue system adds its steps", app.leave_steps(types.SimpleNamespace(serial="S9"), {}) == []
      and [t for t, _s in app.leave_steps(types.SimpleNamespace(serial="S9"),
                                          {"rescue_in": {"S9": {"partition": "init_boot_a"}}})]
      == ["Restarting into the bootloader…", "Starting the phone…"])
check("without starting the phone, that step is left out", [t for t, _s in app.leave_steps(
    types.SimpleNamespace(serial="S9"), {"rescue_in": {"S9": {"partition": "init_boot_a"}}}, start=False)]
      == ["Restarting into the bootloader…"])

# What was written is read back on the phone, a step of its own that moves the bar
class LocalAccess(app.ShellAccess):
    """The shell of this computer in place of the phone's."""

    root = ""

    def root_shell(self):
        return subprocess.Popen(["sh"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)

    def run_root(self, _script, timeout=60):
        return 0, "", ""

    def writer(self, path):
        return subprocess.Popen(["sh", "-c", 'cat > "$1"', "sh", path], stdin=subprocess.PIPE, stderr=subprocess.PIPE)


class BarPage:
    def __init__(self):
        self.reports = []

    def progress(self, done, total, text):
        self.reports.append((done, total, text))

    def set_plan(self, _steps):
        pass

    def add_line(self, _text):
        pass


def bar_job(steps=()):
    page = BarPage()
    made = app.Job(page)
    if steps:
        made.plan(steps)
    return made, page.reports


real_part, app.CHECK_PART = app.CHECK_PART, 64 << 10
real_idle, app.GLib.idle_add = app.GLib.idle_add, lambda function, *args: function(*args)
with tempfile.TemporaryDirectory() as folder:
    local, data = LocalAccess(), os.urandom((64 << 10) * 3 + 100)
    path = os.path.join(folder, "file")
    with open(path, "wb") as f:
        f.write(data)
    told = []
    check("the checksum of a file, its progress told after every part",
          local.checksum(path, len(data), moved=told.append) == hashlib.sha256(data).hexdigest()
          and told == [64 << 10, 128 << 10, 192 << 10, len(data)])
    check("only of as many bytes as asked for, as on a larger partition",
          all(local.checksum(path, n) == hashlib.sha256(data[:n]).hexdigest() for n in (0, 1, 64 << 10, 100_000)))
    check("a file that is missing or too short has another checksum",
          local.checksum(os.path.join(folder, "none"), len(data)) != hashlib.sha256(data).hexdigest()
          and local.checksum(path, len(data) + 5) != hashlib.sha256(data + b"\0" * 5).hexdigest())
    target = os.path.join(folder, "target")
    bar, reports = bar_job([("Writing the system", len(data)), ("Checking the system", len(data))])
    result = app.send_phone_file(bar, local, io.BytesIO(data).read, target, len(data), 50, 900_000,
                                 "Writing the system", "Checking the system")
    checking = [d for d, _t, text in reports if text == "Checking the system"]
    check("the planned check follows the writing and moves from its start to its end",
          result == (50 + len(data), hashlib.sha256(data).hexdigest())
          and list(dict.fromkeys(t for _d, _t, t in reports)) == [
              "Writing the system", "Waiting for the phone to finish writing", "Checking the system"]
          and checking[0] == result[0] and checking[-1] == result[0] + len(data) and len(checking) > 4)
    bar, reports = bar_job()
    app.send_phone_file(bar, local, io.BytesIO(data).read, target, len(data), 0, len(data), "Copying the kernel")
    check("a check that is no step of its own does not count its bytes", {d for d, _t, text in reports
          if text.startswith("Verifying")} == {len(data)} and max(d for d, _t, _x in reports) == len(data))
    bar, _reports = bar_job()
    bar.cancelled = True
    try:
        bar.checksum(local, path, len(data), 0, 0, "Checking the system")
        check("cancelling ends the check", False)
    except app.Cancelled:
        check("cancelling ends the check", True)
app.CHECK_PART, app.GLib.idle_add = real_part, real_idle

# Formatting userdata on the way out of the rescue system, only when the table was changed
calls = []
real_run, real_save = app.run, app.save_config
app.save_config = lambda _c: None
fb = types.SimpleNamespace(fb=lambda *a: ["fastboot", *a])
app.run = lambda cmd, **_k: (calls.append(cmd) or (0, "", ""))
app.format_userdata_if_needed(fb, {"format_userdata": {"S2": True}}, "S1", lambda _t: None)
check("another phone is not formatted", calls == [])
config = {"format_userdata": {"S1": True}}
app.format_userdata_if_needed(fb, config, "S1", lambda _t: None)
check("the changed one is, once", calls == [["fastboot", "-w"]] and "S1" not in config["format_userdata"])
app.run = lambda cmd, **_k: (1, "", "no")
config = {"format_userdata": {"S1": True}}
try:
    app.format_userdata_if_needed(fb, config, "S1", lambda _t: None)
    check("a failure is reported", False)
except app.Failed:
    check("a failure is reported and remembered", config["format_userdata"]["S1"])
app.run, app.save_config = real_run, real_save

info = app.parse_info("cmdline=x androidboot.verifiedbootstate=orange\nbootconfig=\nflashlocked=0\nos=Arch\nosid=arch\n")
check("the cmdline tells the Verified Boot state", info["verified_boot"] == "orange" and info["flash_locked"] == "0")
info = app.parse_info("cmdline=x\nbootconfig=androidboot.flash.locked=1\nverifiedboot=green\n")
check("the property and bootconfig tell it too", info["verified_boot"] == "green" and info["flash_locked"] == "1")
check("the start of the system is told apart", app.parse_info("bootid=0f3c\n")["boot_id"] == "0f3c"
      and app.parse_info("")["boot_id"] == "")

# Installing on the phone itself waits for a backup of what it overwrites, made in this run of the rescue system
store = tmp / "backups"


def make_backup(stamp, partitions, serial="S1", boot_id="run-1", sign=True):
    folder = store / f"Plinius_{serial}" / stamp
    folder.mkdir(parents=True)
    entries = []
    for name, extra in partitions.items():
        (folder / f"{name}.img.zst").write_bytes(b"x")
        entries.append({"name": name, "size": 1, "sha256": "0" * 64, **extra})
    data = {"format": 1, "created": f"2026-11-21T{stamp}:00+01:00", "complete": True, "partitions": entries,
            "device": {"serial": serial, "boot_id": boot_id, "os_id": app.RESCUE_ID}}
    if sign:
        app.sign_manifest(data)
    (folder / app.MANIFEST).write_text(json.dumps(data))
    return folder


names = app.phone_changes("_b")
check("what an install on the phone overwrites", names == ["boot_b", "vendor_boot_b", "init_boot_b", "userdata"])
phone = types.SimpleNamespace(rescue=True, serial="S1", info={"serial": "S1", "boot_id": "run-1", "os_id": app.RESCUE_ID})
missing = lambda device=phone, empty=(): app.missing_backup(app.list_backups(str(store)), device, names, empty)
check("without a backup everything is missing", missing() == names)
make_backup("08:00", {"boot_b": {}, "vendor_boot_b": {}, "init_boot_b": {"replaced": "update server"}})
check("a backup of some partitions leaves the rest", missing() == ["userdata"])
check("userdata erased by unlocking needs none", missing(empty=["userdata"]) == [])
make_backup("08:10", {"userdata": {}}, boot_id="run-0")
check("a backup from an earlier start does not count", missing() == ["userdata"])
make_backup("08:20", {"userdata": {}}, serial="S9")
check("nor one of another phone", missing() == ["userdata"])
forged = make_backup("08:30", {"userdata": {}}, sign=False)
check("nor one this computer did not make", missing() == ["userdata"])
signed = make_backup("08:40", {"userdata": {}})
check("several backups add up", missing() == [])
(signed / "userdata.img.zst").unlink()
check("an image that is gone does not count", missing() == ["userdata"])
make_backup("08:50", {"userdata": {}, "init_boot_a": {}, "super": {}})
check("a backup of the whole phone counts", missing() == [])
in_system = types.SimpleNamespace(rescue=False, serial="S1", info={"serial": "S1", "boot_id": "run-1"})
check("outside the rescue system nothing counts", missing(in_system) == names)
later = types.SimpleNamespace(rescue=True, serial="S1", info={"serial": "S1", "boot_id": "run-2", "os_id": app.RESCUE_ID})
check("after the next start nothing counts", missing(later) == names)
unknown = types.SimpleNamespace(rescue=True, serial="S1", info={"serial": "S1", "os_id": app.RESCUE_ID})
check("without knowing the start nothing counts", missing(unknown) == names)
shutil.rmtree(store)
make_backup("09:00", {"boot_b": {}, "vendor_boot_b": {}, "init_boot_b": {"rescue": True}, "userdata": {}})
check("the rescue system in init_boot is no backup of it", missing() == ["init_boot_b"])
check("making places needs userdata only", app.missing_backup(app.list_backups(str(store)), phone,
                                                              app.INTERNAL_CHANGES) == [])
check("the language of the PC, if Plinius speaks it", app.default_language(["de_AT.UTF-8", "de_AT", "de", "C"]) == "de"
      and app.default_language(["pt_BR.UTF-8"]) == "pt" and app.default_language(["sr@latin", "C"]) == "en")
check("every language has its keyboard", all(len(e) == 5 and e[2].endswith(".UTF-8") for e in app.SYSTEM_LANGUAGES)
      and len({e[0] for e in app.SYSTEM_LANGUAGES}) == 9)
check("the prompt's keyboard as look-files writes it", app.unl0kr_keyboard("de-latin1") ==
      "[keyboard]\nlayout=de\n\n[hardware keyboard]\nlayout=de\n"
      and "layout=us,ru\noptions=grp:alt_shift_toggle" in app.unl0kr_keyboard("ru")
      and app.unl0kr_keyboard("pl2") == "" and app.unl0kr_keyboard("us") == "")
scripts = []
writer = types.SimpleNamespace(run_root=lambda script, timeout=0: (scripts.append(script) or (0, "", "")))
for bad in (("xx", "/dev/sda1", ""), ("de", "/dev/sda1;reboot", ""), ("de", "/dev/sda1", "/run/x y")):
    try:
        app.set_language(writer, bad[1], bad[0], beside=bad[2])
        check(f"refused: {bad}", False)
    except app.Failed:
        pass
check("an unknown language or a strange path is refused, nothing runs", scripts == [])
app.set_language(writer, "/dev/sda1", "en", beside="/run/plinius-phone")
check("English: the files, no keyboard for the prompt", "LANG=en_US.UTF-8" in scripts[0]
      and ".plinius-crypt-keyboard" not in scripts[0] and "l10n/en" in scripts[0])
app.set_language(writer, "/dev/sda1", "fr")
check("without a request nothing beside it", "LANG=fr_FR.UTF-8" in scripts[1] and ".plinius-crypt" not in scripts[1])
check("the message names what is missing", "init_boot_b, userdata" in app.backup_first(["init_boot_b", "userdata"]))
check("a backup is the way back for any system inside but Plinius, and for one not known yet",
      not app.backup_needed(types.SimpleNamespace(layout={"phone": {"kind": "plinius", "name": "Plinius"}}))
      and all(app.backup_needed(types.SimpleNamespace(layout={"phone": {"kind": k}}))
              for k in ("android", "ubuntu", "linux", "unknown"))
      and app.backup_needed(types.SimpleNamespace(layout=None)) and app.backup_needed(types.SimpleNamespace()))
shutil.rmtree(store)

# The guided installation: choices on the card, sizes, the download and the order of the boot entries
class Img:
    def __init__(self, size, in_data=False, android_size=0):
        self.size, self.problem, self.in_data, self.android_size = size, "", in_data, android_size

    def place_problem(self, part):
        return "" if part["size"] >= self.size else "too small"

    card_place_problem = app.SystemImage.card_place_problem


image8 = Img(8 << 30)
check("a 16 GB card is enough for an image of 8 GiB", app.card_size_hint(app.card_need(image8)) == "16 GB")
card = app.parse_card((here / "card-plinius.txt").read_text())
kinds = [(c["kind"], c.get("place", {}).get("file")) for c in app.card_choices(card, image8)]
check("a full card with a boot menu: instead of a system, or anew", kinds == [
    ("replace", "rom0.conf"), ("replace", "rom1.conf"), ("fresh", None)])
choices = app.card_choices(card, image8)
check("the warning goes with the place of Ubuntu Touch", choices[0]["warnings"] and not choices[1]["warnings"])
check("anew: abm_settings at most 4 GiB, the system 40 GiB",
      choices[2]["settings"] == 4 << 30 and choices[2]["system"] == 40 << 30)
check("an image larger than a place is not offered there",
      [c["kind"] for c in app.card_choices(card, Img(12 << 30))] == ["replace", "fresh"])


def blank(sectors):
    return dict(card, settings="", entries=[], parts=[], sectors=sectors, size=sectors * 512,
                free=sectors * 512, largest_free=sectors * 512)


small = app.card_choices(blank(15_931_539_456 // 512), image8)
check("a 16 GB card from the shop: set up anew, abm_settings 512 MiB, the system the image and 2 GiB",
      [c["kind"] for c in small] == ["fresh"] and small[0]["settings"] == 512 << 20 and small[0]["system"] == 10 << 30)
check("an 8 GB card is too small", app.card_choices(blank(7_948_206_080 // 512), image8) == [])
roomy = dict(card, largest_free=100 << 30)
first = app.card_choices(roomy, image8)[0]
check("free space on a card with a boot menu comes first, nothing is lost there",
      first["kind"] == "add" and first["system"] == 40 << 30 and first["system"] + first["data"] == (100 << 30) - (1 << 20))
check("a kernel folder of its own", app.kernel_folder(card) == "plinius"
      and app.kernel_folder(dict(card, entries=card["entries"] + [{"file": "plinius.conf", "kernel": "plinius"}])) == "plinius2")
by_file = {e["file"]: e for e in card["entries"]}
text = app.card_entry_text("Plinius\nlinux evil", "plinius", by_file["rom0.conf"]["system"], by_file["rom0.conf"]["data"])
check("the entry: own kernel, the manager's options, no line from the title", text.splitlines() == [
    "title Pliniuslinux evil", "linux plinius/zImage", "initrd plinius/initrd.cpio.gz", "dtb plinius/dtb.dtb",
    "options " + app.ENTRY_OPTIONS + " systempart=/dev/mmcblk0p2 datapart=/dev/mmcblk0p3", "xtype UT", "xpart 2:3"])
check("an entry without a title is named after what it starts",
      app.card_entry_text("", "plinius", by_file["rom0.conf"]["system"], by_file["rom0.conf"]["data"])
      .startswith("title Arch Linux\n"))
inside = Img(10 << 30, in_data=True)
check("on its data partition a system fits places whose system partition is too small for it",
      [(c["kind"], c.get("place", {}).get("file")) for c in app.card_choices(card, inside)]
      == [("replace", "rom0.conf"), ("replace", "rom1.conf"), ("fresh", None)]
      and [c["kind"] for c in app.card_choices(card, Img(10 << 30))] == ["replace", "fresh"])
# rom0: p2 ends 1286 sectors before p3 starts, so the two lie next to each other
stub = app.CARD_SYSTEM_STUB // 512
fitted = (stub, 8392704 + stub, 28645376 + 33554432 - 8392704 - stub)
check("a place for it: the system partition shrinks to the stub, the data partition takes the rest up to its end",
      app.card_place_fit(by_file["rom0.conf"], card["parts"]) == fitted
      and app.card_place_fit(by_file["rom0.conf"]) == fitted and (8392704 + stub) % app.ALIGN == 0)
part = lambda name, start, sectors, **more: dict(name=name, number=int(name[8:]), start=start, sectors=sectors,
                                                 size=sectors * 512, **more)
p2, p3 = part("mmcblk0p2", 4096, 1 << 22), part("mmcblk0p3", 4096 + (1 << 22), 1 << 23)
check("an unaligned system partition: the data partition starts at the next MiB",
      app.card_place_fit({"system": part("mmcblk0p2", 4097, (1 << 22) - 1), "data": p3})[1] == 4096 + stub + app.ALIGN)
check("nothing to gain, a gap, something in between, another disk or the phone's own storage: the place stays",
      app.card_place_fit({"system": part("mmcblk0p2", 4096, stub), "data": part("mmcblk0p3", 4096 + stub, 1 << 23)}) is None
      and app.card_place_fit({"system": p2, "data": dict(p3, start=p3["start"] + app.ALIGN)}) is None
      and app.card_place_fit({"system": p2, "data": dict(p3, start=p3["start"] - 1)}) is None
      and app.card_place_fit({"system": p2, "data": p3}, [p2, part("mmcblk0p9", p3["start"] - 8, 8), p3]) is None
      and app.card_place_fit({"system": p2, "data": dict(p3, name="mmcblk1p3")}) is None
      and app.card_place_fit({"system": dict(p2, internal=True), "data": p3}) is None
      and app.card_place_fit({"system": p2, "data": p2}) is None and app.card_place_fit({"system": None, "data": p3}) is None
      and app.card_place_fit({"system": p2, "data": p3}, [p2, p3, part("mmcblk0p9", p3["start"] + (1 << 23), 8)])
      == (stub, 4096 + stub, (1 << 22) + (1 << 23) - stub))
check("the data partition must hold it with the Android image beside it, the system partition counts but its stub",
      [c.get("place", {}).get("file") for c in app.card_choices(card, Img(10 << 30, True, 1 << 30))]
      == ["rom0.conf", "rom1.conf", None]
      and [c.get("place", {}).get("file") for c in app.card_choices(card, Img(20 << 30, True, 1 << 30))] == ["rom1.conf", None])
problem = Img(20 << 30, True, 1 << 30).card_place_problem(by_file["rom0.conf"], card["parts"])
check("a place too small for it names its data partition and what it would hold", "partition 3" in problem
      and app.size_text((20 << 30) + (1 << 30) + app.CARD_SYSTEM_ROOM + app.CARD_DATA_MIN) in problem
      and app.size_text(fitted[2] * 512) in problem)
problem = Img(10 << 30, True, 1 << 30).card_place_problem(
    dict(by_file["rom0.conf"], data=dict(by_file["rom0.conf"]["data"], start=by_file["rom0.conf"]["data"]["start"] + 4096)))
check("not next to each other: only the data partition counts", "partition 3" in problem
      and app.size_text(by_file["rom0.conf"]["data"]["size"]) in problem)


def fit_access(geometry=None, block="512"):
    """A phone for fit_place: the card as card-plinius.txt, every command recorded."""
    log, guids = [], {2: "11111111-2222-3333-4444-555555555552", 3: "11111111-2222-3333-4444-555555555553"}
    shape = {}

    def run_root(script, timeout=0):
        log.append(script)
        if "logical_block_size" in script:
            return 0, block + "\n", ""
        m = re.match(r"sgdisk -i (\d+) ", script)
        if m:
            n = int(m[1])
            return 0, (f"Partition GUID code: {'B921B045-1DF0-41C3-AF44-4C6F280D3FAE' if n == 2 else '0FC63DAF-8483-4772-8E79-3D69D8477DE4'} (x)\n"
                       f"Partition unique GUID: {guids[n]}\nPartition name: '{'' if n == 2 else 'data'}'\n"), ""
        for n, first, last in re.findall(r"-n (\d+):(\d+):(\d+)", script):
            shape[f"mmcblk0p{n}"] = (int(first), int(last) - int(first) + 1)
        m = re.match(r"cat /sys/class/block/(\w+)/start", script)
        if m:
            start, size = (geometry or shape)[m[1]]
            return 0, f"{start}\n{size}\n", ""
        return 0, "", ""
    return types.SimpleNamespace(run_root=run_root), log


reports = []
fit_job = types.SimpleNamespace(report=lambda done, total, text: reports.append(text))
access_, log = fit_access()
app.fit_place(fit_job, access_, card, by_file["rom0.conf"], fitted)
table = next(line for line in log if "-d 2 -d 3" in line)
check("fit_place: both partitions anew in one write, number, type, identity and name kept, nothing else touched",
      table.startswith("sgdisk -a 1 -d 2 -d 3 ") and table.endswith(" /dev/mmcblk0 2>&1")
      and f"-n 2:8392704:{8392704 + stub - 1}" in table and "-t 2:B921B045-1DF0-41C3-AF44-4C6F280D3FAE" in table
      and "-u 2:11111111-2222-3333-4444-555555555552" in table and "-c 2:" not in table
      and f"-n 3:{fitted[1]}:{28645376 + 33554432 - 1}" in table and "-u 3:11111111-2222-3333-4444-555555555553" in table
      and "-c 3:data" in table and "-t 3:0FC63DAF-8483-4772-8E79-3D69D8477DE4" in table
      and not re.search(r"-[dn] [14]", table) and reports == ["Changing the partition table"])
check("fit_place: the table read again, the start of both new partitions emptied",
      any("blockdev --rereadpt /dev/mmcblk0" in line for line in log)
      and "dd if=/dev/zero of=/dev/mmcblk0p2 bs=1M count=1" in log[-1]
      and "dd if=/dev/zero of=/dev/mmcblk0p3 bs=1M count=1" in log[-1] and log[-1].endswith("; sync"))
for label, access_ in (("another sector size", fit_access(block="4096")[0]),
                       ("the kernel shows another table", fit_access({"mmcblk0p2": (8392704, stub),
                                                                      "mmcblk0p3": (fitted[1], 1)})[0])):
    try:
        app.fit_place(fit_job, access_, card, by_file["rom0.conf"], fitted)
        check(f"fit_place refuses: {label}", False)
    except app.Failed:
        check(f"fit_place refuses: {label}", True)
access_, log = fit_access()
for bad in (dict(card, disk="sda"), dict(card, disk="mmcblk0;reboot")):
    try:
        app.fit_place(fit_job, access_, bad, by_file["rom0.conf"], fitted)
        check("fit_place: a strange disk", False)
    except app.Failed:
        pass
check("fit_place: a strange disk is refused before anything runs", log == [])
check("set up anew for it: the system partition only a small empty one, all the rest data",
      app.card_choices(card, inside)[-1]["system"] == app.CARD_SYSTEM_STUB)
add_inside = app.card_choices(roomy, inside)[0]
check("a new place for it: the same", add_inside["kind"] == "add" and add_inside["system"] == app.CARD_SYSTEM_STUB
      and add_inside["data"] == (100 << 30) - (1 << 20) - app.CARD_SYSTEM_STUB)
check("rootfs.img grows with the data partition, at most as inside the phone",
      app.card_rootfs_size(inside, 200 << 30) == app.PHONE_SYSTEM_DEFAULT
      and app.card_rootfs_size(inside, 16 << 30) == 12 << 30 and app.card_rootfs_size(inside, 15 << 30) == 0)
check("the smallest card for it counts the small system partition and the Android image",
      app.card_need(Img(8 << 30, True, 1 << 30)) == app.card_need(image8) + app.CARD_SYSTEM_STUB + (1 << 30))
check("too large for a card at all, then nothing is offered", app.card_choices(blank(15_931_539_456 // 512), inside) == [])
text = app.card_entry_text("", "plinius", by_file["rom0.conf"]["system"], by_file["rom0.conf"]["data"], in_data=True)
check("its entry names only the data partition, and keeps the pair", "options " + app.ENTRY_OPTIONS
      + " datapart=/dev/mmcblk0p3\n" in text and "systempart=" not in text and "xpart 2:3\n" in text)
listing = (here / "card-plinius.txt").read_text().replace("R\tmmcblk0p4\n", "R\tmmcblk0p3\n")
listing = re.sub(r"(E\trom0\.conf\toptions .*) systempart=/dev/mmcblk0p2", r"\1", listing)
listing = re.sub(r"(E\trom1\.conf\toptions .*) systempart=/dev/mmcblk0p4", r"\1", listing)
listing = "\n".join(l for l in listing.splitlines() if not l.startswith("O\tmmcblk0p2\t")) + \
    "\nO\tmmcblk0p3\tNAME=Plinius\nO\tmmcblk0p3\tVERSION_ID=2026.11.26\nL\tmmcblk0p5\n"
inner = {e["file"]: e for e in app.parse_card(listing)["entries"]}
check("an entry naming only its data partition: the system there, the pair from xpart",
      inner["rom0.conf"]["in_data"] and inner["rom0.conf"]["system"]["number"] == 2
      and inner["rom0.conf"]["data"]["number"] == 3 and not by_file["rom0.conf"]["in_data"])
check("its system is read from rootfs.img on the data partition", app.entry_system_text(inner["rom0.conf"]) ==
      "Plinius 2026.11.26")
check("an encrypted one is said to be encrypted", inner["rom1.conf"]["data"]["luks"]
      and app.entry_system_text(inner["rom1.conf"]) == "Encrypted (LUKS)")
check("an entry with a system partition keeps its own system", app.entry_system_text(by_file["rom0.conf"])
      == app.system_text(by_file["rom0.conf"]["system"]["system"]))
check("running from its data partition counts as running", app.entry_running(None, inner["rom0.conf"])
      and not app.entry_running(None, inner["rom1.conf"]) and app.entry_running(None, by_file["rom1.conf"]))
variants = (here / "card-plinius.txt").read_text() + "".join(
    f"E\trom1-kernel-{kind}.conf\t{line}\n" for kind in ("previous", "trial") for line in (
        "title Arch Linux (previous kernel 6.1.192)", "linux rom1-kernel-previous/zImage", "initrd rom0/initrd.cpio.gz",
        "options bootopt=64S3,32N2,64N2 androidboot.selinux=permissive systempart=/dev/mmcblk0p4 "
        "datapart=/dev/mmcblk0p5 plinius.kernel=previous", "xtype UT", "xpart 4:5")) + "".join(
    f"E\trom0-kernel-previous.conf\t{line}\n" for line in ("title Not a copy", "linux x/zImage", "xpart 4:5"))
with_variants = app.parse_card(variants)
by_variant = {e["file"]: e for e in with_variants["entries"]}
check("the kernel trial and fallback of a card system belong to its entry",
      by_variant["rom1-kernel-previous.conf"]["variant_of"] == "rom1.conf"
      and by_variant["rom1-kernel-trial.conf"]["variant_of"] == "rom1.conf"
      and [v["file"] for v in app.entry_variants(with_variants, by_variant["rom1.conf"])]
      == ["rom1-kernel-previous.conf", "rom1-kernel-trial.conf"])
check("a name like theirs on other partitions is no copy", "variant_of" not in by_variant["rom0-kernel-previous.conf"])
check("they are no place of their own", [e["file"] for e in app.card_places(with_variants)]
      == ["rom0-kernel-previous.conf", "rom0.conf", "rom1.conf"]
      and [c.get("place", {}).get("file") for c in app.card_choices(with_variants, image8)]
      == ["rom0-kernel-previous.conf", "rom0.conf", "rom1.conf", None])
check("a free place has no copies", app.entry_variants(with_variants, {"file": ""}) == [])
check("the boot menu's entry for the phone's own storage is named as on the card",
      app.own_menu_title(types.SimpleNamespace(layout={"card": card})) == "VollaOS"
      and app.own_menu_title(types.SimpleNamespace(layout=None)) == ""
      and app.own_menu_title(types.SimpleNamespace(layout={"card": None})) == "")
# Before the rescue system the card cannot be read: the name it had the last time, else none at all
real_save, saved, remembered = app.save_config, [], {}
app.save_config = saved.append
app.remember_menu_title(remembered, "S1", "Arch Linux")
app.remember_menu_title(remembered, "S1", "Arch Linux")
app.remember_menu_title(remembered, "", "Ubuntu Touch")
app.remember_menu_title(None, "S1", "Ubuntu Touch")
app.remember_menu_title(remembered, "S1", "")
check("the entry's name is kept per phone, and saved only when it changes",
      remembered == {"menu_title": {"S1": "Arch Linux"}} and len(saved) == 1)
check("until the card is read again the kept name counts; the card read wins; another phone has none",
      app.own_menu_title(types.SimpleNamespace(layout=None, serial="S1"), remembered) == "Arch Linux"
      and app.own_menu_title(types.SimpleNamespace(layout={"card": card}, serial="S1"), remembered) == "VollaOS"
      and app.own_menu_title(types.SimpleNamespace(layout=None, serial="S2"), remembered) == "")
reading = types.SimpleNamespace(serial="S3", rescue=False, can_read=True, mode="ssh", info={}, load_parts=lambda: [],
                                access=types.SimpleNamespace(card=lambda: card))
read = app.read_layout(reading, remembered)
check("reading the card keeps the name of its entry for the phone itself",
      read["card"] is card and remembered["menu_title"]["S3"] == "VollaOS")
app.save_config = real_save
ran, real_run, real_exists = [], app.subprocess.run, app.os.path.exists
app.subprocess.run = lambda cmd, **kw: ran.append(cmd)
try:
    app.os.path.exists = lambda path: path != "/.flatpak-info"
    app.stop_own_adb()
    outside = list(ran)
    app.os.path.exists = lambda path: path == "/.flatpak-info" or real_exists(path)
    app.stop_own_adb()
finally:
    app.subprocess.run, app.os.path.exists = real_run, real_exists
check("in the Flatpak the app's own adb server stops with it, outside the system's stays",
      outside == [] and ran == [["adb", "kill-server"]])
new_place = {"file": ""}
menu = lambda *titles: {"entries": [{"file": f"rom{i}.conf", "title": t} for i, t in enumerate(titles)]}
check("a new system on the card: Arch Linux", app.card_title(menu("VollaOS", "Ubuntu Touch"), new_place) == "Arch Linux")
check("next to another Arch Linux: (SD), then a number, whatever the case",
      app.card_title(menu("VollaOS", "arch linux"), new_place) == "Arch Linux (SD)"
      and app.card_title(menu("Arch Linux", "Arch Linux (SD)"), new_place) == "Arch Linux (SD 2)")
check("the entry it replaces does not count",
      app.card_title(menu("VollaOS", "Arch Linux"), {"file": "rom1.conf"}) == "Arch Linux"
      and app.card_title(menu("VollaOS", "Plinius"), {"file": "rom1.conf"}) == "Arch Linux")

check("SHA-512 crypt gives Drepper's test vector", app.sha512_crypt("Hello world!", "saltstring") ==
      "$6$saltstring$svn8UoSVapNtMuq1ukKS4tPQd8iKwSMHWjl/O817G3uBnIFNjnQJuesI68u4OTLiBFdcbYEdFCoEOfaS35inz1")
check("SHA-512 crypt with a longer salt and PIN", app.sha512_crypt("0" * 70, "XyZ./0123456789A") ==
      "$6$XyZ./0123456789A$VhCAK1vhMiMnE0ucXDda5dJuwjp9WS31fJC/PvNxPkv1SjpxCRgwkImP4CCoBxJK4JCr0rX8QS7uyl0voEkUQ0")
fresh = app.sha512_crypt("2580")
check("a new salt each time", fresh != app.sha512_crypt("2580") and fresh == app.sha512_crypt("2580", fresh.split("$")[2]))
check("PINs", not app.pin_problem("2580", "2580") and app.pin_problem("25 80", "25 80") and app.pin_problem("258", "258")
      and app.pin_problem("2580", "2581") and app.pin_problem("1" * 13, "1" * 13))


class FakeResponse(io.BytesIO):
    def __init__(self, data, status=200):
        super().__init__(data)
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *_a):
        return False


served = {"json": b"", "data": b"", "range": True, "requests": []}


def fake_urlopen(request, timeout=0):
    url = request if isinstance(request, str) else request.full_url
    headers = {} if isinstance(request, str) else dict(request.header_items())
    served["requests"].append((url, headers.get("Range")))
    if url.endswith(".json"):
        if served["json"] is None:
            raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
        return FakeResponse(served["json"])
    data = served["data"]
    if headers.get("Range") and served["range"]:
        start = int(headers["Range"][6:-1])
        return FakeResponse(data[start:], 206)
    return FakeResponse(data)


real_urlopen = app.urllib.request.urlopen
app.urllib.request.urlopen = fake_urlopen
index = "https://plinius.example/images/latest.json"
good = {"version": "2026.11.20", "url": "https://plinius.example/images/plinius-1.img.zst", "size": 3, "sha256": "0" * 64}
served["json"] = json.dumps(good).encode()
check("the newest image on the server", app.latest_image(index)["name"] == "plinius-1.img.zst")
for bad in ({"url": "http://plinius.example/images/plinius-1.img.zst"}, {"url": "https://elsewhere/plinius-1.img.zst"},
            {"url": "https://plinius.example/images/..img"}, {"url": "https://plinius.example/x/evil.sh"},
            {"size": "3"}, {"size": 0}, {"sha256": "ABC"}):
    served["json"] = json.dumps(dict(good, **bad)).encode()
    try:
        app.latest_image(index)
        check(f"refused: {bad}", False)
    except app.Failed:
        pass
check("another server, plain http, a strange name, size or checksum: all refused", True)
served["json"] = None
check("nothing published yet", app.latest_image(index) is None)


class Quiet:
    def progress(self, *_a):
        pass

    def add_line(self, *_a):
        pass


app.GLib.idle_add = lambda *_a: None
folder = tmp / "images"
payload = os.urandom(9 << 20)
info = {"name": "plinius-1.img.zst", "url": "https://plinius.example/images/plinius-1.img.zst",
        "size": len(payload), "sha256": hashlib.sha256(payload).hexdigest()}
served["data"], served["requests"] = payload, []
path = app.download_image(app.Job(Quiet()), info, str(folder))
check("downloaded and checked", open(path, "rb").read() == payload and not os.path.exists(path + ".part")
      and oct(os.stat(path).st_mode & 0o777) == "0o600")
served["requests"] = []
check("the second time from the disk", app.download_image(app.Job(Quiet()), info, str(folder)) == path
      and served["requests"] == [])
os.remove(path)
with open(path + ".part", "wb") as f:
    f.write(payload[:5 << 20])
served["requests"] = []
app.download_image(app.Job(Quiet()), info, str(folder))
check("a stopped download goes on where it stopped", served["requests"][0][1] == f"bytes={5 << 20}-"
      and open(path, "rb").read() == payload)
os.remove(path)
with open(path + ".part", "wb") as f:
    f.write(payload[:5 << 20])
served["range"] = False
app.download_image(app.Job(Quiet()), info, str(folder))
check("a server without ranges sends it all again", open(path, "rb").read() == payload)
os.remove(path)
# Always another last byte: payload is random, so a fixed one could be the same
served["data"] = payload[:-1] + bytes([payload[-1] ^ 0xFF])
try:
    app.download_image(app.Job(Quiet()), info, str(folder))
    check("a damaged download is refused", False)
except app.Failed:
    check("a damaged download is refused and deleted", not os.listdir(folder))
check("only complete images count", app.downloaded_images(str(folder)) == [])

# A new image a day: the folder keeps the new one and the one before it, nothing the app did not download
served["data"], served["range"] = payload, True
for n, name in enumerate(["plinius-old1.img.zst", "plinius-old2.img.zst", "plinius-old3.img.zst"]):
    (folder / name).write_bytes(b"old")
    os.utime(folder / name, (1_000_000 + n, 1_000_000 + n))
(folder / "plinius-gone.img.zst.part").write_bytes(b"half")
(folder / "notes.txt").write_text("mine")
(tmp / "elsewhere.img").write_bytes(b"chosen")
(folder / "linked.img").symlink_to(tmp / "elsewhere.img")
path = app.download_image(app.Job(Quiet()), info, str(folder))
check("after a download two images are kept: the new one and the newest before it",
      sorted(os.listdir(folder)) == ["linked.img", "notes.txt", "plinius-1.img.zst", "plinius-old3.img.zst"])
check("what the app did not download stays", (tmp / "elsewhere.img").read_bytes() == b"chosen")
(folder / "plinius-old0.img.zst").write_bytes(b"old")
os.utime(folder / "plinius-old0.img.zst", (900_000, 900_000))
app.download_image(app.Job(Quiet()), info, str(folder))
check("also when the image was there already", not (folder / "plinius-old0.img.zst").exists()
      and (folder / "plinius-old3.img.zst").exists() and os.path.exists(path))
app.prune_images(str(folder / "plinius-1.img.zst"), str(tmp / "no-such-folder"))
check("a missing folder is no error", True)
app.urllib.request.urlopen = real_urlopen

# The drivers of Volla OS: vendor and vendor_dlkm from super of the phone into the written system. super here is a
# file with metadata as liblp writes it; the copy script runs in a shell on the PC, only mount is left out.
import struct  # noqa: E402


def lp_metadata(partitions):
    """One copy of liblp metadata (header 256 bytes, then the tables) for [(name, [(sectors, kind, target)])]."""
    ptable, extents = b"", []
    for name, pieces in partitions:
        ptable += struct.pack("<36sIIII", name.encode(), 0, len(extents), len(pieces), 0)
        extents += pieces
    etable = b"".join(struct.pack("<QIQI", sectors, kind, target, 0) for sectors, kind, target in extents)
    groups = struct.pack("<36sIQ", b"default", 0, 0)
    devices = struct.pack("<QIIQ36sI", 2048, 4096, 0, 64 << 20, b"super", 0)
    tables = ptable + etable + groups + devices
    descriptors = struct.pack("<12I", 0, len(partitions), 52, len(ptable), len(extents), 24,
                              len(ptable) + len(etable), 1, 48, len(ptable) + len(etable) + 48, 1, len(devices))
    def header(checksum):
        return (struct.pack("<IHHI32sI32s", app.LP_HEADER_MAGIC, 10, 2, 256, checksum, len(tables),
                            hashlib.sha256(tables).digest()) + descriptors + bytes(128))
    return header(hashlib.sha256(header(bytes(32))).digest()) + tables


def lp_super(path, slots, data, max_size=65536):
    """A super file: geometry twice, one metadata copy per slot ([partitions] per slot), data from 1 MiB on."""
    def geometry(checksum):
        return struct.pack("<II32sIII", app.LP_GEOMETRY_MAGIC, 52, checksum, max_size, len(slots), 4096)
    geo = geometry(hashlib.sha256(geometry(bytes(32))).digest()).ljust(4096, b"\0")
    meta = b"".join(lp_metadata(parts).ljust(max_size, b"\0") for parts in slots)
    head = (bytes(4096) + geo + geo + meta).ljust(1 << 20, b"\0")
    path.write_bytes(head + data)


super_file, system_dir = tmp / "super.img", tmp / "written-system"
body = os.urandom(3 << 20)
sector = lambda offset: (1 << 20) // 512 + offset // 512
# vendor_a: 512 KiB, 4 KiB of zeros, then 256 KiB that start off any 4 KiB border; vendor_dlkm_a: 1 MiB
vendor_a = [(1024, 0, sector(0)), (8, 1, 0), (512, 0, sector(1 << 20) + 3)]
dlkm_a = [(2048, 0, sector(2 << 20) - 2048)]
want_vendor = body[:512 << 10] + bytes(4096) + body[(1 << 20) + 1536:(1 << 20) + 1536 + (256 << 10)]
want_dlkm = body[1 << 20:2 << 20]
slot_a = [("system_a", [(8, 0, sector(0))]), ("vendor_a", vendor_a), ("vendor_dlkm_a", dlkm_a)]
# Each copy of the metadata names the partitions of both slots; this phone lacks vendor_dlkm_b
slot_b = [("vendor_b", [(16, 0, sector(0))]), ("vendor_dlkm_a", dlkm_a)]
lp_super(super_file, [slot_a, slot_b], body)
raw = super_file.read_bytes()
parts = app.lp_partitions(raw, 0)
check("the partitions of slot a with their pieces, zeros left out", parts["vendor_a"] == {
    "size": (1024 + 8 + 512) * 512,
    "pieces": [(0, 1 << 20, 512 << 10), ((1024 + 8) * 512, (1 << 20) + (1 << 20) + 1536, 256 << 10)]}
    and set(parts) == {"system_a", "vendor_a", "vendor_dlkm_a"})
check("slot b has its own metadata", set(app.lp_partitions(raw, 1)) == {"vendor_b", "vendor_dlkm_a"})
for what, damaged in (("geometry", 4096 + 50), ("header", 4096 * 3 + 60), ("tables", 4096 * 3 + 256 + 10)):
    bad = bytearray(raw)
    bad[damaged] ^= 1
    try:
        app.lp_partitions(bytes(bad), 0)
        check(f"damaged {what} refused", False)
    except ValueError:
        pass
check("damaged geometry, header or tables are refused", True)
check("dd's block: as large as every value allows", app.dd_block(1 << 20, 2 << 20, 3 << 20) == 1 << 20
      and app.dd_block(4096, 1536, 8192) == 512 and app.dd_block(512) == 512)


class Phone:
    """The phone for take_vendor: reads super from the file, runs scripts in a local shell into system_dir."""
    def __init__(self):
        self.scripts = []

    def reader(self, path, size):
        assert path == app.SUPER
        return subprocess.Popen(["head", "-c", str(size), str(super_file)], stdout=subprocess.PIPE)

    def run_root(self, script, timeout=60):
        self.scripts.append(script)
        if script == "plinius-partlinks":
            return 0, "", ""
        script = re.sub(r"m=\$\(mktemp[^\n]*", f"m={system_dir}", script)
        script = re.sub(r"\nmount -t ext4 [^\n]*", "", script)
        script = script.replace("""umount "$m"; rmdir "$m\"""", ":").replace(app.SUPER, str(super_file))
        r = subprocess.run(["sh"], input=script, capture_output=True, text=True)
        return r.returncode, r.stdout, r.stderr


def take(pins, slot="a"):
    shutil.rmtree(system_dir, ignore_errors=True)
    system_dir.mkdir()
    phone = Phone()
    job = app.Job(Quiet())
    notes = app.take_vendor(job, types.SimpleNamespace(access=phone, info={"slot": slot}), "/dev/mmcblk0p2", pins)
    return notes, phone


android = system_dir / app.VENDOR_DIR
sha = lambda data: hashlib.sha256(data).hexdigest()
pins = {"vendor": (len(want_vendor), sha(want_vendor)), "vendor_dlkm": (len(want_dlkm), sha(want_dlkm))}
notes, phone = take(pins)
check("vendor and vendor_dlkm of slot a are copied piece by piece, and match", notes == []
      and (android / "vendor.img").read_bytes() == want_vendor and (android / "vendor_dlkm.img").read_bytes() == want_dlkm
      and not list(android.glob("*.new")))
check("the copy reads only super and writes only into the system", all(
    "if=/dev/disk/by-partlabel/super" in line and 'of="$d/' in line for line in phone.scripts[1].splitlines()
    if line.startswith("dd ")) and "mount -t ext4 /dev/mmcblk0p2" in phone.scripts[1])
notes, _phone = take(dict(pins, vendor=(len(want_vendor), "0" * 64)))
check("another vendor is taken all the same, with a note", len(notes) == 1 and notes[0].startswith("vendor of Volla OS")
      and (android / "vendor.img").read_bytes() == want_vendor)
notes, _phone = take({"vendor": pins["vendor"]}, slot="b")
check("slot b: its own vendor", notes and (android / "vendor.img").stat().st_size == 16 * 512)
notes, phone = take({"vendor_dlkm": pins["vendor_dlkm"]}, slot="b")
check("missing in its slot: the other slot's", notes == [] and (android / "vendor_dlkm.img").read_bytes() == want_dlkm)
lp_super(super_file, [slot_a + [("vendor_a-cow", [(8, 0, sector(0))])]], body)
notes, _phone = take(pins)
check("an update Volla OS has not merged, but the drivers are the tested ones: no note",
      notes == [] and (android / "vendor.img").read_bytes() == want_vendor)
notes, _phone = take(dict(pins, vendor=(len(want_vendor), "0" * 64)))
check("an update Volla OS has not merged and the drivers differ: one note that says so",
      len(notes) == 1 and "not finished an update" in notes[0] and (android / "vendor.img").read_bytes() == want_vendor)
lp_super(super_file, [[("system_a", [(8, 0, sector(0))])]], body)
notes, phone = take(pins)
check("not on the phone: a note for each, nothing copied, nothing stops",
      len(notes) == 2 and all("was not found" in n for n in notes) and not android.exists() and len(phone.scripts) == 1)
super_file.write_bytes(bytes(1 << 20))
notes, phone = take(pins)
check("super without metadata: one note, nothing copied", len(notes) == 1 and "could not be read" in notes[0]
      and not android.exists())
check("an image that brings its drivers wants nothing from the phone", app.take_vendor(None, None, "/x", {}) == [])
lp_super(super_file, [slot_a], body)
failing = Phone()
failing.run_root = lambda script, timeout=60: (0, "", "") if script == "plinius-partlinks" else (1, "", "No space left")
notes = app.take_vendor(app.Job(Quiet()), types.SimpleNamespace(access=failing, info={}), "/dev/mmcblk0p2", pins)
check("a copy that fails is a note, not a stop", len(notes) == 1 and "No space left" in notes[0])
try:
    app.vendor_script("/dev/sda1;reboot", False, {})
    check("a strange path is refused", False)
except app.Failed:
    check("a strange path or name is refused", True)

if shutil.which("mkfs.ext4"):
    for brings, want in ((False, {"vendor": (12, "a" * 64)}), (True, {})):
        tree = tmp / ("pins-tree-%d" % brings)
        (tree / app.VENDOR_DIR).mkdir(parents=True, exist_ok=True)
        (tree / app.VENDOR_PINS).parent.mkdir(parents=True, exist_ok=True)
        (tree / app.VENDOR_PINS).write_text(f"{'a' * 64} 12 vendor\nbroken line\n{'b' * 64} x vendor_dlkm\n")
        if brings:
            (tree / app.VENDOR_DIR / "vendor.img").write_bytes(b"x" * 12)
        img = tmp / ("pins-%d.img" % brings)
        subprocess.run(["mkfs.ext4", "-q", "-F", "-d", str(tree), str(img), "8M"], check=True)
        with open(img, "rb") as f:
            got = app.vendor_pins(app.Ext4Reader(f))
        check("the image names what it wants" if not brings else "an image with vendor.img wants nothing", got == want)

# The order of the boot entries as lwext4 counts them, against debugfs, which reads directories as stored.
# With many entries the directory gets a hash index, and Linux would list it in another order.
if shutil.which("mkfs.ext4") and shutil.which("debugfs"):
    tree = tmp / "settings"
    (tree / "db" / "entries").mkdir(parents=True)
    for i in range(300):
        (tree / "db" / "entries" / f"rom{i}.conf").write_text("title x\n")
    (tree / "db" / "entries" / "sub").mkdir()
    settings_img = tmp / "settings.img"
    subprocess.run(["mkfs.ext4", "-q", "-F", "-b", "4096", "-d", str(tree), str(settings_img), "16M"], check=True)
    # e2fsck -D gives the directory its hash index, and stores the entries in hash order
    subprocess.run(["e2fsck", "-fyD", str(settings_img)], capture_output=True)

    class LocalShell:
        def run_root(self, script, timeout=60):
            script = script.replace("/dev/mmcblk0p1", str(settings_img))
            r = subprocess.run(["sh"], input=script, capture_output=True, text=True)
            return r.returncode, r.stdout, r.stderr

    listing = subprocess.run(["debugfs", "-R", "ls -p /db/entries", str(settings_img)], capture_output=True,
                             text=True, check=True).stdout
    stored = [f[5] for f in (line.split("/") for line in listing.splitlines()) if len(f) > 6 and f[2].startswith("100")]
    flags = re.search(r"Flags: (0x[0-9a-f]+)", subprocess.run(["debugfs", "-R", "stat /db/entries", str(settings_img)],
                                                              capture_output=True, text=True).stdout)
    # EXT4_INDEX_FL
    hashed = bool(flags) and bool(int(flags[1], 16) & 0x1000)
    order = app.entry_order(LocalShell(), "mmcblk0p1")
    check("the entries in the order the bootloader counts them, also with a hash index",
          order == stored and len(order) == 300 and hashed and order != sorted(order))

# Python before 3.14 has no compression.zstd: the app then works through python-zstandard
# (zstandard_compat). Checked against compression.zstd where it exists, else against python-zstandard.
try:
    import zstandard
except ImportError:
    zstandard = None
    print("  skipped: python-zstandard is not installed, so the zstd fallback for Python before 3.14 is untested")
if zstandard:
    z = app.zstandard_compat(zstandard)
    try:
        from compression import zstd as reference
    except ImportError:
        reference = None
    check("without compression.zstd the app runs on the fallback", reference is not None or isinstance(app.zstd, type(z)))

    def ref_compress(data, checksum=False):
        if reference:
            return reference.compress(data, options={reference.CompressionParameter.checksum_flag: checksum})
        return zstandard.ZstdCompressor(write_checksum=checksum).compress(data)

    def ref_stream(data):
        """Compressed without the content size in its header, as a stream is"""
        out = io.BytesIO()
        with zstandard.ZstdCompressor().stream_writer(out, closefd=False) as w:
            w.write(data)
        return out.getvalue()

    def ref_decompress(blob):
        if reference:
            return reference.decompress(blob)
        return zstandard.ZstdDecompressor().stream_reader(io.BytesIO(blob), read_across_frames=True).read()

    # Random data (raw blocks), zeros (RLE blocks) and text (compressed blocks)
    sample = os.urandom(300_000) + bytes(4 << 20) + b"text " * 60_000
    packed = tmp / "fallback.zst"
    level, workers = z.CompressionParameter.compression_level, z.CompressionParameter.nb_workers
    with z.open(packed, "wb", options={level: 3, workers: 4}) as w:
        for i in range(0, len(sample), 1 << 20):
            w.write(sample[i:i + (1 << 20)])
    check("what the fallback writes, with workers, unpacks elsewhere", ref_decompress(packed.read_bytes()) == sample)
    with z.open(str(packed), "rb") as f:
        pieces = list(iter(lambda: f.read(65536), b""))
    check("and the fallback reads it back piece by piece", b"".join(pieces) == sample and len(pieces) > 1)

    # Every kind of frame header: content size of 1, 2, 4 bytes or none, with and without checksum,
    # several frames in a row and a skippable frame between them
    skippable = (0x184D2A53).to_bytes(4, "little") + (3).to_bytes(4, "little") + b"abc"
    parts = [b"x" * 10, b"y" * 1000, os.urandom(70_000)]
    blob = ref_compress(parts[0]) + skippable + ref_compress(parts[1], checksum=True) + ref_stream(parts[2])
    check("several frames, skippable ones and every header", z.decompress(blob) == b"".join(parts))
    raw = io.BytesIO(blob)
    with z.open(raw, "rb") as f:
        whole = f.read()
    check("an open file stays open, it belongs to the caller", whole == b"".join(parts) and not raw.closed)

    def refused(blob, error):
        try:
            z.decompress(blob)
        except error:
            return True
        except Exception:  # noqa: BLE001
            return False
        return False

    full = ref_compress(sample, checksum=True)
    check("a cut-off stream is an error, wherever it was cut",
          all(refused(full[:cut], (EOFError, z.ZstdError)) for cut in (1, 4, 5, 9, 200, len(full) // 2, len(full) - 1)))
    check("an empty file is no stream", refused(b"", EOFError) and refused(skippable, EOFError))
    check("data after the last frame is an error", refused(full + b"garbage!", z.ZstdError))
    # Magic number, frame header without content size, window, then a block of the reserved type 3
    reserved = (0xFD2FB528).to_bytes(4, "little") + b"\x00\x00" + (3 << 1 | 1).to_bytes(3, "little")
    frames = app.ZstdFrames()
    frames.feed(reserved)
    check("a block of the reserved type is no stream", frames.bad and not frames.complete())
    try:
        z.open(packed, "ab")
        check("only reading and writing", False)
    except ValueError:
        check("only reading and writing", True)

# The image of the guided installation (ImageSource): named from the start, downloaded only on a click
class Listener:
    def __init__(self):
        self.changes = self.progress = 0

    def image_changed(self):
        self.changes += 1

    def image_progress(self):
        self.progress += 1


def sync(work, done):
    """in_thread without a thread: the work, then done() at once."""
    try:
        result, error = work(), None
    except Exception as e:  # noqa: BLE001
        result, error = None, str(e)
    done(result, error)


real = (app.in_thread, app.download_image, app.SystemImage, app.alert)
app.in_thread = sync
downloads, checked = [], []
app.download_image = lambda job, info: downloads.append(info["name"]) or os.path.join(app.IMAGES, info["name"])


class FakeSystemImage:
    def __init__(self, path):
        self.path, self.size, self.problem, self.name, self.first_start = path, 5, "", "Arch Linux ARM", True
        self.in_data, self.android_size = False, 0

    def check(self):
        checked.append(self.path)

    def phone_problem(self):
        return ""

    def close(self):
        pass


app.SystemImage = FakeSystemImage
real_card_problem, app.card_image_problem = app.card_image_problem, lambda image: ""
offer = {"version": "2026.11.25", "name": "plinius-arch-25112026.img.zst", "size": 7, "sha256": "0" * 64,
         "url": "https://dl.pocketarch.eu/images/plinius-arch-25112026.img.zst"}
source, listener = app.ImageSource(None), Listener()
source.listeners["page"] = listener
source.show_offer(offer, None)
check("at the start the newest image is only named, nothing is downloaded", not downloads and not source.looking
      and listener.changes == 1 and source.title() == "PocketArch 2026.11.25" and not source.image and not source.job)
source.start_download()
check("a click downloads the newest image, then checks it", downloads == [offer["name"]]
      and checked == [os.path.join(app.IMAGES, offer["name"])] and source.image and not source.job)
os.makedirs(app.IMAGES, exist_ok=True)
with open(os.path.join(app.IMAGES, offer["name"]), "wb") as f:
    f.write(b"x" * offer["size"])
here_already = app.ImageSource(None)
here_already.show_offer(offer, None)
check("an image downloaded before is checked without asking", downloads == [offer["name"]] * 2
      and here_already.image)
os.remove(os.path.join(app.IMAGES, offer["name"]))
check("the image from the server is named by its version", source.title() == "PocketArch 2026.11.25")
source.download_progress(3, 7)
check("progress reaches the pages without drawing them anew", source.downloaded == (3, 7) and listener.progress == 1)
source.image.path = "/home/user/own.img"
check("an image of one's own by its file name", source.title() == "own.img")


# Pausing: what came so far stays as .part, and the next start goes on from there
paused = app.ImageSource(None)
paused.show_offer(offer, None)
check("nothing paused without a part", not paused.paused() and paused.part_size() == 0)
with open(os.path.join(app.IMAGES, offer["name"]) + ".part", "wb") as f:
    f.write(b"x" * 3)
check("a stopped download is paused, with how much is here", paused.paused() and paused.part_size() == 3)
stopped = []
paused.job = types.SimpleNamespace(cancel=lambda: stopped.append(True))
check("a running download is not paused", not paused.paused())
paused.pause()
check("pausing stops the running download", stopped == [True])
paused.job = None
paused.start_download()
check("resuming goes on with a paused download", downloads[-1] == offer["name"] and paused.image)
os.remove(os.path.join(app.IMAGES, offer["name"]) + ".part")


def failing(job, info):
    raise RuntimeError("connection lost")


app.download_image = failing

source = app.ImageSource(None)
source.offer = offer
source.start_download()
check("a download that fails says why and can start again", source.download_error == "connection lost"
      and not source.job and not source.image)
app.in_thread, app.download_image, app.SystemImage, app.alert = real
app.card_image_problem = real_card_problem

# The details of an operation: each new step once, with the time
class Page:
    def __init__(self):
        self.lines, self.job = [], None

    def progress(self, done, total, text):
        return False

    def add_line(self, text):
        self.lines.append(text)
        return False


real_idle = app.GLib.idle_add
app.GLib.idle_add = lambda function, *args: function(*args)
page = Page()
job = app.Job(page)
for done, text in ((0, "Setting up the memory card"), (1, "Setting up the memory card"), (2, "Writing PocketArch"),
                   (3, "Writing PocketArch"), (4, "")):
    job.report(done, 4, text)
app.GLib.idle_add = real_idle
check("each new step goes into the details once, with the time",
      [line.split("  ", 1)[1] for line in page.lines] == ["Setting up the memory card", "Writing PocketArch"]
      and all(re.fullmatch(r"\d\d:\d\d:\d\d", line.split("  ", 1)[0]) for line in page.lines))

# What runs inside the phone: PHONE_SYSTEM_SCRIPT in a local shell, mount replaced by copying a prepared tree
def phone_script(tree=None, head=b""):
    base = pathlib.Path(tempfile.mkdtemp(dir=tmp))
    disk = base / "userdata"
    disk.write_bytes(head or b"\0" * 16)
    if tree is not None:
        shutil.copytree(tree, str(disk) + ".tree")
    fake = ("mount() { while [ $# -gt 2 ]; do shift; done; [ -d \"$1.tree\" ] || return 1; cp -r \"$1.tree/.\" \"$2\"; }\n"
            "umount() { :; }\n")
    script = app.PHONE_SYSTEM_SCRIPT.replace("/dev/disk/by-partlabel/userdata", str(disk)).replace('[ -b "$d" ]', '[ -e "$d" ]')
    script = script.replace('rmdir "$m"', 'rm -rf "$m"').replace('rmdir "$i"', 'rm -rf "$i"')
    r = subprocess.run(["sh"], input=fake + script, capture_output=True, text=True,
                       env={"PATH": old_path, "TMPDIR": str(base)})
    shutil.rmtree(base)
    return r.stdout


def tree(*paths, os_release=None):
    root = pathlib.Path(tempfile.mkdtemp(dir=tmp))
    for p in paths:
        (root / p).mkdir(parents=True)
    if os_release is not None:
        (root / "rootfs.img").write_bytes(b"")
        (root / "rootfs.img.tree" / "etc").mkdir(parents=True)
        (root / "rootfs.img.tree" / "etc" / "os-release").write_text(os_release)
    return root


volla = [{"name": "Volla OS 3.0", "slot": "b"}]
arch = phone_script(tree(os_release='NAME="Arch Linux ARM"\nPRETTY_NAME="Arch Linux ARM"\nID=archarm\n'))
check("a Linux system in rootfs.img by its os-release", app.phone_system(arch, volla)
      == {"kind": "linux", "name": "Arch Linux ARM"})
check("one this app installed is Plinius, with its name", app.phone_system(arch, volla, own=True)
      == {"kind": "plinius", "name": "Arch Linux ARM"})
check("Ubuntu Touch by its folders", app.phone_system(phone_script(tree("user-data", "system-data")), volla)["kind"]
      == "ubuntu")
check("Volla OS by Android's folders, named by vbmeta", app.phone_system(phone_script(tree("data", "media", "misc")),
                                                                         volla) == {"kind": "android", "name": "Volla OS 3.0"})
check("empty data: Android starts anew", app.phone_system(phone_script(tree()), []) == {"kind": "android", "name": "Android"})
check("encrypted and not of this app: a Linux system, never Android",
      app.phone_system(phone_script(head=b"LUKS\xba\xbe" + b"\0" * 10), volla) == {"kind": "linux", "name": ""})
check("installed by this app once, Volla OS restored since: Android",
      app.phone_system(phone_script(tree("data", "media", "misc")), volla, own=True)["kind"] == "android")
check("encrypted, of this app: Plinius", app.phone_system(phone_script(head=b"LUKS\xba\xbe" + b"\0" * 10), volla,
                                                          own=True) == {"kind": "plinius", "name": "PocketArch"})
check("unreadable: unknown", app.phone_system(phone_script(), volla) == {"kind": "unknown", "name": ""})

# The guided installation never offers to set up a card anew that holds a boot menu or systems
fresh, add = {"kind": "fresh"}, {"kind": "add"}
check("a card with a boot menu: not set up anew here",
      app.wizard_card_choices({"settings": "mmcblk0p1", "parts": []}, [add, fresh]) == [add])
check("a card with systems but no boot menu: not set up anew here",
      app.wizard_card_choices({"settings": None, "parts": [{"system": {"name": "Arch"}}]}, [fresh]) == [])
check("a blank card may be set up", app.wizard_card_choices({"settings": None, "parts": [{}]}, [fresh]) == [fresh])

# The init_boot to write back when leaving the rescue system: never Volla OS's for another system
seen = {"slot": "b", "time": 200, "init_boot": [8, "sha256", "", "seen"]}
installed = {"init_boot": [8, "sha256", "", "installed"], "time": 100}
cfg = {"init_boot_seen": {"S1": seen}, "phone_system": {"S1": installed}}
check("what the app saw last counts", app.known_init_boot(cfg, "S1", "b", "plinius")[3] == "seen")
check("an install after that counts instead", app.known_init_boot(
    {"init_boot_seen": {"S1": seen}, "phone_system": {"S1": dict(installed, time=300)}}, "S1", "b", "plinius")[3] == "installed")
check("an install from before the time stamps is the older one", app.known_init_boot(
    {"init_boot_seen": {"S1": seen}, "phone_system": {"S1": {"init_boot": installed["init_boot"]}}}, "S1", "b",
    "plinius")[3] == "seen")
check("seen in the other slot does not count", app.known_init_boot(cfg, "S1", "a", "linux") is None)
check("the installed one only for a system of this app", app.known_init_boot({"phone_system": {"S1": installed}},
                                                                             "S1", "b", "ubuntu") is None)
check("Android needs none of them", app.known_init_boot(cfg, "S1", "b", "android") is None)
seen_android = {"init_boot_seen": {"S1": dict(seen, android=True)}}
check("one the app read from Android counts for Android and an unreadable system, never for Linux",
      app.known_init_boot(seen_android, "S1", "b", "android")[3] == "seen"
      and app.known_init_boot(seen_android, "S1", "b", "unknown")[3] == "seen"
      and app.known_init_boot(seen_android, "S1", "b", "linux") is None)


class RescueAccess:
    """The rescue system as expected_original reads it: vendor_boot of slot b is the file vendor (none: empty)."""

    def __init__(self, vendor=b"", links=0):
        self.vars, self.links, self.ran = {}, links, []
        self.vendor = tmp / f"vendor_boot-{len(list(tmp.glob('vendor_boot-*')))}"
        self.vendor.write_bytes(vendor)

    def run_root(self, script, timeout=60):
        self.ran.append(script)
        return (self.links, "", "no links") if script == "plinius-partlinks" else (1, "", "unexpected")

    def reader(self, path, size):
        assert path == "/dev/disk/by-partlabel/vendor_boot_b"
        return subprocess.Popen(["head", "-c", str(size), str(self.vendor)], stdout=subprocess.PIPE)


def rescue_device(serial="S1", vendor=b""):
    return types.SimpleNamespace(rescue=True, serial=serial, access=RescueAccess(vendor), info={"slot": "b"},
                                 load_parts=lambda: [types.SimpleNamespace(name="vbmeta_b", head=b"vbmeta")])


def vendor_head(magic, page=4096, header_size=2128):
    """The start of a vendor_boot (header version 4) whose ramdisk begins with magic."""
    head = bytearray(8192)
    head[:8] = b"VNDRBOOT"
    struct.pack_into("<II", head, 8, 4, page)
    struct.pack_into("<I", head, 2096, header_size)
    start = (header_size + page - 1) // page * page if page else 4096
    head[start:start + len(magic)] = magic
    return bytes(head)


def init_boot_image(ramdisk, length=16384, version=4, kernel=0):
    """An init_boot image as UT's: header page, ramdisk, zeros up to length."""
    head = bytearray(4096)
    head[:8] = b"ANDROID!"
    struct.pack_into("<II", head, 8, kernel, len(ramdisk))
    struct.pack_into("<I", head, 16, 0x1ab)
    struct.pack_into("<I", head, 40, version)
    data = bytes(head) + ramdisk
    return data + bytes(length - len(data))


PACKED, LZ4 = vendor_head(app.ZSTD_MAGIC), vendor_head(b"\x02\x21\x4c\x18")
# init_boot's ramdisk on a Plinius whose PocketArch packed it, as read from the phone
check("the empty archive of a packed init_boot, byte for byte as pocketarch-crypt writes it", app.EMPTY_CPIO ==
      b"07070100000000000000000000000000000000000000010000000000000000000000000000000000000000000000000000000B00000000"
      b"TRAILER!!!\0\0\0\0" and len(app.EMPTY_CPIO) == 124)
check("a packed vendor_boot: its ramdisk is one zstd archive", app.packed_vendor_boot(RescueAccess(PACKED), "_b")
      and app.packed_vendor_boot(RescueAccess(LZ4), "_b") is False
      and app.packed_vendor_boot(RescueAccess(vendor_head(app.ZSTD_MAGIC, page=2048, header_size=2112)), "_b"))
check("no vendor_boot, a short one, one without page size, or no partition names: not known",
      app.packed_vendor_boot(RescueAccess(b"ANDROID!" + PACKED[8:]), "_b") is None
      and app.packed_vendor_boot(RescueAccess(PACKED[:2000]), "_b") is None
      and app.packed_vendor_boot(RescueAccess(vendor_head(app.ZSTD_MAGIC, page=0)), "_b") is None
      and app.packed_vendor_boot(RescueAccess(PACKED, links=1), "_b") is None)
linked = RescueAccess(PACKED)
app.packed_vendor_boot(linked, "_b")
check("the rescue system names its partitions first", linked.ran == ["plinius-partlinks"])
check("no init_boot of PocketArch kept: none to build", app.packed_init_boot("P1") is None)
ut_init = init_boot_image(b"\x02\x21\x4c\x18 UT's ramdisk and the hook " * 50)
stamp = time.time() - 1000
for source, data in (("installed-system", ut_init), ("volla-16.0-ota.zip", init_boot_image(b"Volla OS " * 9)),
                     ("running-system", init_boot_image(b"rescue " + app.RESCUE_MARK)),
                     ("running-system", init_boot_image(b"x", kernel=1)), ("running-system", init_boot_image(b"x", version=2)),
                     ("running-system", init_boot_image(b"x")[:6000])):
    app.keep_candidate("P1", "init_boot", source, data)
    stamp += 10
    os.utime(app.candidates("P1", "init_boot")[0][1], (stamp, stamp))
packed_init = app.packed_init_boot("P1")
check("the packed init_boot: the header of PocketArch's own, the empty archive, zeros up to its length",
      len(packed_init) == len(ut_init) and packed_init[:12] == ut_init[:12] and packed_init[16:4096] == ut_init[16:4096]
      and struct.unpack_from("<I", packed_init, 12)[0] == 124 and packed_init[4096:4220] == app.EMPTY_CPIO
      and not any(packed_init[4220:]))
real_read, real_avb, real_save = app.read_phone_system, app.avb_hashes, app.save_config
app.avb_hashes = lambda head: {"init_boot": [8, "sha256", "", "volla"]}
app.save_config = lambda config: None


def expected_for(kind, config, vendor=b"", serial="S1", digest=True):
    app.read_phone_system = lambda device, config=None, android=(): {"kind": kind, "name": "Arch Linux ARM"}
    config = dict(config, rescue_in={serial: {"partition": "init_boot_b"}})
    expected = app.expected_original(rescue_device(serial, vendor), config, config["rescue_in"][serial])[1]
    return expected[3] if digest else expected


check("Volla OS inside: the init_boot its vbmeta names", expected_for("android", {}) == "volla")
check("Plinius inside, kernel updated since: its own init_boot, not Volla OS's", expected_for("plinius", cfg) == "seen")
check("unreadable and nothing known: as before, by vbmeta", expected_for("unknown", {}) == "volla")
try:
    expected_for("linux", {})
    check("another Linux the app never saw: the rescue system stays", False)
except app.Failed as e:
    check("another Linux the app never saw: the rescue system stays", "never saw" in str(e))
packed_descriptor = [8192, "sha256", "", hashlib.sha256(packed_init[:8192]).hexdigest()]
cfg_p1 = {"init_boot_seen": {"P1": seen}, "phone_system": {"P1": installed}}
check("PocketArch packed its ramdisk: the init_boot that belongs to it, not the one the app installed",
      expected_for("plinius", cfg_p1, PACKED, "P1", False) == packed_descriptor
      and expected_for("unknown", {}, PACKED, "P1", False) == packed_descriptor
      and app.find_original("P1", "init_boot", packed_descriptor)[0] == packed_init)
check("the earlier layout, or Volla OS inside: as before", expected_for("plinius", cfg_p1, LZ4, "P1") == "seen"
      and expected_for("android", cfg_p1, PACKED, "P1") == "volla")
check("a packed vendor_boot but no init_boot of PocketArch kept: as before", expected_for("plinius", cfg, PACKED) == "seen")
app.read_phone_system, app.avb_hashes = real_read, real_avb


# Before restarting into the bootloader the app keeps the init_boot of a running Linux system
class LinuxAccess:
    root = "sudo "

    cmdline = "console=tty0 bootopt=64S3,32N2,64N2\n"
    image = "ANDROID!12345678"

    def run_root(self, script, timeout=60):
        if script == "cat /proc/cmdline":
            return 0, self.cmdline, ""
        return (0, f"{len(self.image)}\n", "") if script.startswith("blockdev --getsize64 /dev/disk/by-partlabel/init_boot_b") \
            else (1, "", "unexpected")

    def reader(self, path, size):
        assert path == "/dev/disk/by-partlabel/init_boot_b" and size == len(self.image)
        return subprocess.Popen(["printf", "%s", self.image], stdout=subprocess.PIPE)


linux = types.SimpleNamespace(mode="ssh", rescue=False, serial="S9", info={"slot": "b"}, access=LinuxAccess())
cfg = {}
descriptor = app.remember_init_boot(linux, cfg)
check("the init_boot of the running system is kept with its checksum",
      descriptor == [16, "sha256", "", hashlib.sha256(b"ANDROID!12345678").hexdigest()]
      and cfg["init_boot_seen"]["S9"]["slot"] == "b" and cfg["init_boot_seen"]["S9"]["init_boot"] == descriptor
      and any(source == "running-system" for source, _path in app.candidates("S9", "init_boot")))
check("read from Linux: marked as not Android", cfg["init_boot_seen"]["S9"]["android"] is False)
check("the rescue system needs nothing", app.remember_init_boot(
    types.SimpleNamespace(linux.__dict__ | {"rescue": True}), {}) is None)


class AndroidRootAccess(LinuxAccess):
    """Android with Magisk: its partitions are under /dev/block/by-name."""
    root = "su -c "

    def run_root(self, script, timeout=60):
        return super().run_root(script.replace("/dev/block/by-name/", "/dev/disk/by-partlabel/"), timeout)

    def reader(self, path, size):
        assert path == "/dev/block/by-name/init_boot_b"
        return super().reader("/dev/disk/by-partlabel/init_boot_b", size)


cfg_android = {}
check("Android with root: its (patched) init_boot is kept too, marked as Android's", app.remember_init_boot(
    types.SimpleNamespace(linux.__dict__ | {"mode": "adb", "access": AndroidRootAccess()}), cfg_android) == descriptor
      and cfg_android["init_boot_seen"]["S9"]["android"] is True)
check("Android without root: nothing", app.remember_init_boot(
    types.SimpleNamespace(linux.__dict__ | {"mode": "adb", "access": types.SimpleNamespace(root=None)}), {}) is None)
check("without root nothing is read", app.remember_init_boot(
    types.SimpleNamespace(linux.__dict__ | {"access": types.SimpleNamespace(root=None)}), {}) is None)
check("nothing while the rescue system sits in init_boot",
      app.remember_init_boot(linux, {"rescue_in": {"S9": {"partition": "init_boot_b"}}}) is None)
card = LinuxAccess()
card.cmdline = "bootopt=64S3,32N2,64N2 systempart=/dev/mmcblk0p2 datapart=/dev/mmcblk0p3\n"
check("nothing from a system started from the memory card, which does not use init_boot",
      app.remember_init_boot(types.SimpleNamespace(linux.__dict__ | {"access": card}), {}) is None)
marked = LinuxAccess()
marked.image = "ANDROID!" + app.RESCUE_MARK.decode() + "1234"
check("the rescue system is never kept as the running system's init_boot",
      app.remember_init_boot(types.SimpleNamespace(linux.__dict__ | {"access": marked}), {}) is None)
rescue_image = b"ANDROID!" + app.RESCUE_MARK
pending = {"rescue_in": {"S9": {"partition": "init_boot_b",
                                "expected": [len(rescue_image), "sha256", "", hashlib.sha256(rescue_image).hexdigest()]}}}
try:
    app.write_original(types.SimpleNamespace(serial="S9", mode="fastboot"), pending, (rescue_image, "x"), lambda t: None)
    check("the rescue system is never written back as the original", False)
except app.Failed as e:
    check("the rescue system is never written back as the original", "rescue system" in str(e))


class WaitingBootloader:
    """The phone in the bootloader, as write_original uses it."""

    def __init__(self):
        self.vars, self.sizes = {"current-slot": "b", "unlocked": "yes"}, {"init_boot_b": 1 << 20}
        self.flashed, self.rebooted = [], []

    def load(self):
        pass

    def ask_sizes(self, names):
        pass

    def flash(self, name, path):
        self.flashed.append(name)
        return types.SimpleNamespace(communicate=lambda timeout=0: (b"", b""), returncode=0)

    def reboot(self, target=""):
        self.rebooted.append(target)


own_init = b"ANDROID!" + b"the phone's own init_boot " * 8
for start in (True, False):
    waiting, said = WaitingBootloader(), []
    kept = {"rescue_in": {"S9": {"partition": "init_boot_b",
                                 "expected": [len(own_init), "sha256", "", hashlib.sha256(own_init).hexdigest()]}}}
    app.write_original(types.SimpleNamespace(serial="S9", mode="fastboot", access=waiting), kept, (own_init, "x"),
                       said.append, start=start)
    if start:
        check("the original goes back, then the phone starts", waiting.flashed == ["init_boot_b"]
              and "S9" not in kept["rescue_in"] and waiting.rebooted == [""] and "Starting the phone…" in said)
    else:
        check("the original goes back, the phone waits in the bootloader", waiting.flashed == ["init_boot_b"]
              and not waiting.rebooted and "Starting the phone…" not in said)


# Leaving from the rescue system: the boot menu first, while the card can be written, then the bootloader
class LeavingRescue:
    def __init__(self):
        self.rebooted = []

    def reboot(self, target=""):
        self.rebooted.append(target)


real_fastboot, real_fastboot_access, real_restore_menu = app.fastboot_devices, app.FastbootAccess, app.restore_boot_menu
app.fastboot_devices = lambda: ["S9"]
for failing in (False, True):
    waiting, said, order = WaitingBootloader(), [], []
    app.FastbootAccess = lambda serial: order.append("bootloader") or waiting

    def menu(device, config, pending, step, failing=failing):
        order.append("menu")
        if failing:
            raise app.Failed("the card is gone")

    app.restore_boot_menu = menu
    kept = {"rescue_in": {"S9": {"partition": "init_boot_b",
                                 "expected": [len(own_init), "sha256", "", hashlib.sha256(own_init).hexdigest()]}}}
    leaving = types.SimpleNamespace(serial="S9", mode="ssh", rescue=True, access=LeavingRescue())
    app.write_original(leaving, kept, (own_init, "x"), said.append)
    if failing:
        check("a card that cannot be written keeps its menu; the original goes back all the same",
              "The boot menu stays as it is: the card is gone" in said and waiting.flashed == ["init_boot_b"])
    else:
        check("from the rescue system: the boot menu as it was, then the bootloader and the original",
              order == ["menu", "bootloader"] and leaving.access.rebooted == ["bootloader"]
              and waiting.flashed == ["init_boot_b"] and waiting.rebooted == [""])
app.fastboot_devices, app.FastbootAccess, app.restore_boot_menu = real_fastboot, real_fastboot_access, real_restore_menu


# The boot menu as it was before the rescue system went in
class MenuAccess:
    def __init__(self, card):
        self.menu, self.written = card, []

    def card(self):
        return self.menu


real_order, real_set_index = app.entry_order, app.set_last_index
app.set_last_index = lambda access, settings, name: access.written.append((settings, name))
rescue_entry = {"file": "rescue.conf", "title": "Arch Linux Rescuesystem", "own_system": False, "system": None,
                "data": None, "raw": [], "options": "root=/dev/ram"}
menu_order = ["real.conf", "rom0.conf", "rom1.conf", "rescue.conf"]
app.entry_order = lambda access, settings: menu_order


plinius_card = app.parse_card((here / "card-plinius.txt").read_text())


def restored(before, index=3, card_change=None, **device):
    menu = dict(plinius_card, entries=plinius_card["entries"] + [rescue_entry], last_index=index, settings="mmcblk0p1")
    menu.update(card_change or {})
    phone = types.SimpleNamespace(**({"rescue": True, "can_write": True, "serial": "R1", "access": MenuAccess(menu)}
                                     | device))
    config, said = {}, []
    result = app.restore_boot_menu(phone, config, {"partition": "init_boot_b", "menu_before": before}, said.append)
    return result, phone.access.written, config.get("boot_menu", {}).get("R1"), said


result, written_menu, remembered, said = restored({"menu": True, "default_own": False, "default": "rom1.conf"})
check("the menu started a system on the card: that one again, and the app knows it",
      result == "rom1.conf" and written_menu == [("mmcblk0p1", "rom1.conf")]
      and remembered == {"menu": True, "default_own": False, "default": "rom1.conf"}
      and said == ["Setting the boot menu as it was…"])
check("it started the rescue system's own entry, an entry that is gone, or nothing known: the phone's own storage",
      all(restored(before)[:2] == ("real.conf", [("mmcblk0p1", "real.conf")]) for before in (
          {"menu": True, "default_own": False, "default": "rescue.conf"},
          {"menu": True, "default_own": False, "default": "gone.conf"}, {}, None)))
result, written_menu, remembered, said = restored({"menu": True, "default_own": True, "default": "real.conf"}, index=0)
check("the menu starts that entry already: nothing written", result == "real.conf" and not written_menu and not said
      and remembered == {"menu": True, "default_own": True, "default": "real.conf"})
check("a strange last_index is set anew", restored({}, index=9)[1] == [("mmcblk0p1", "real.conf")]
      and restored({}, index=None)[1] == [("mmcblk0p1", "real.conf")])
check("not known what it started before, and it starts a system now: that stays",
      restored({}, index=2)[:2] == ("rom1.conf", [])
      and restored({"menu": True, "default_own": False, "default": "rescue.conf"}, index=1)[:2] == ("rom0.conf", []))
check("outside the rescue system, without root, without a menu or without an entry for the phone: nothing",
      restored({}, rescue=False)[:2] == (None, []) and restored({}, can_write=False)[:2] == (None, [])
      and restored({}, card_change={"settings": ""})[:2] == (None, [])
      and restored({}, card_change={"entries": [rescue_entry]})[:2] == (None, []))
app.entry_order, app.set_last_index = real_order, real_set_index

# Writing the rescue system remembers what the menu started; a menu the app sets meanwhile takes its place
class FlashAccess(WaitingBootloader):
    pass


real_ramdisk = app.rescue_ramdisk_data
app.rescue_ramdisk_data = lambda serial="", accent="": b"the rescue system " + app.RESCUE_MARK
flashing = types.SimpleNamespace(access=FlashAccess(), serial="P1", info={},
                                 profile=types.SimpleNamespace(rescue_partition="init_boot", ota_index="",
                                                               back_from_rescue=False))
menu_cfg = {"boot_menu": {"P1": {"menu": True, "default_own": False, "default": "rom1.conf"}}}
app.flash_rescue(flashing, menu_cfg, lambda text: None)
check("writing the rescue system keeps what the boot menu started", flashing.access.flashed == ["init_boot_b"]
      and menu_cfg["rescue_in"]["P1"] == {"partition": "init_boot_b", "menu_before": {
          "menu": True, "default_own": False, "default": "rom1.conf"}})
app.boot_default_changed(menu_cfg, "P1", False, "plinius.conf")
check("the app sets the menu while the rescue system is in: that is what leaving it keeps",
      menu_cfg["rescue_in"]["P1"]["menu_before"] == menu_cfg["boot_menu"]["P1"]
      == {"menu": True, "default_own": False, "default": "plinius.conf"})
app.boot_default_changed(menu_cfg, "", True)
check("without a serial number nothing is kept", menu_cfg["boot_menu"]["P1"]["default"] == "plinius.conf")
app.rescue_ramdisk_data = real_ramdisk
app.save_config = real_save

# Starting the phone at the end of the guided installation: from the bootloader, or from the rescue system
real_fastboot, real_fastboot_access = app.fastboot_devices, app.FastbootAccess
started = []
app.FastbootAccess = lambda serial: types.SimpleNamespace(reboot=lambda target="": started.append(("fastboot", serial)))
in_rescue = types.SimpleNamespace(serial="S9", access=types.SimpleNamespace(reboot=lambda: started.append("rescue")))
app.fastboot_devices = lambda: ["S9"]
app.restart_phone(in_rescue)
app.fastboot_devices = lambda: []
app.restart_phone(in_rescue)
check("the phone starts from where it waits: the bootloader, else the rescue system",
      started == [("fastboot", "S9"), "rescue"])
app.fastboot_devices, app.FastbootAccess = real_fastboot, real_fastboot_access

# The way back to Volla OS: the backup made before Plinius went inside the phone, found by the vbmeta of the phone
store = tmp / "way-back"
volla_init = b"ANDROID!" + b"init_boot of Volla OS " * 40
plinius_init = b"ANDROID!" + b"init_boot of Plinius " * 40
volla_descriptor = [len(volla_init), "sha256", "", hashlib.sha256(volla_init).hexdigest()]
images = {"boot_b": b"ANDROID!" + b"Volla boot " * 300, "vendor_boot_b": b"VNDRBOOT" + b"Volla vendor " * 200,
          "init_boot_b": volla_init, "userdata": b"\0" * 4096 + b"Volla data " * 500}


def image_backup(stamp, images, serial="S1", sign=True, extra=None, damaged=(), more=None):
    folder = store / f"Plinius_{serial}" / stamp.replace(":", "")
    folder.mkdir(parents=True)
    entries = []
    for name, data in images.items():
        with app.zstd_writer(str(folder / f"{name}.img.zst")) as f:
            f.write(data[:-1] + b"?" if name in damaged else data)
        entries.append({"name": name, "size": len(data), "sha256": hashlib.sha256(data).hexdigest(),
                        **(extra or {}).get(name, {})})
    manifest = {"format": 1, "created": f"2026-11-20T{stamp}:00+01:00", "complete": True, "partitions": entries,
                "device": {"serial": serial, "os_id": app.RESCUE_ID, "profile": "volla-plinius", "name": "Plinius"},
                **(more or {})}
    if sign:
        app.sign_manifest(manifest)
    (folder / app.MANIFEST).write_text(json.dumps(manifest))
    return folder


targets = tmp / "phone-partitions"
targets.mkdir()


class WayBackAccess:
    """A phone in the rescue system whose partitions are files here."""
    mode = "ssh"

    def info(self):
        return {"serial": "S1"}

    def writer(self, path):
        return subprocess.Popen(["sh", "-c", 'cat > "$1"', "sh", path], stdin=subprocess.PIPE, stderr=subprocess.PIPE)

    def checksum(self, path, size, job=None, moved=None):
        with open(path, "rb") as f:
            return hashlib.sha256(f.read(size)).hexdigest()


parts = [app.Partition(name, str(targets / name), len(data)) for name, data in images.items()]
parts.append(app.Partition("vbmeta_b", str(targets / "vbmeta_b"), 4096, head=b"AVB0" + b"\0" * 252))
way_phone = types.SimpleNamespace(rescue=True, serial="S1", profile=plain, mode="ssh", access=WayBackAccess(),
                                  info={"serial": "S1", "slot": "b", "os_id": app.RESCUE_ID},
                                  load_parts=lambda reload=False: parts, title=lambda: "Volla Phone Plinius")
real_avb, real_save, real_write, real_idle = app.avb_hashes, app.save_config, app.write_original, app.GLib.idle_add
app.avb_hashes = lambda head: {"init_boot": volla_descriptor} if head.startswith(b"AVB0") else {}
app.save_config = lambda config: None
app.GLib.idle_add = lambda function, *args: function(*args)
volla_os = {"systems": [{"name": "Volla OS", "version": "16.0", "slot": "b", "active": True}]}
newest = image_backup("10:00", dict(images, init_boot_b=plinius_init),                # a backup of Plinius itself
                      more=dict(volla_os, inside={"kind": "plinius", "name": "PocketArch"}))
volla = image_backup("09:00", images, extra={"init_boot_b": {"replaced": "update server"}}, more=volla_os)
image_backup("08:50", images, sign=False)
image_backup("08:40", images, serial="S2")
image_backup("08:30", dict(images, init_boot_b=b"ANDROID!" + app.RESCUE_MARK), extra={"init_boot_b": {"rescue": True}})
image_backup("08:20", {n: d for n, d in images.items() if n != "vendor_boot_b"})
image_backup("08:10", {n.replace("_b", "_a"): d for n, d in images.items()})
image_backup("08:05", images, damaged=("init_boot_b",))
erased = image_backup("08:00", {n: d for n, d in images.items() if n != "userdata"}, more=volla_os)
ubuntu_init = b"ANDROID!" + b"init_boot of Ubuntu Touch " * 40
ubuntu = image_backup("07:00", dict(images, init_boot_b=ubuntu_init),
                      more={"inside": {"kind": "ubuntu", "name": "Ubuntu Touch"}})
on_card = image_backup("06:00", {"abm_settings": b"entries " * 64, "card-p2": b"Ubuntu Touch on the card " * 99},
                       more={"systems": [{"name": "Ubuntu Touch", "version": "24.04", "partition": "card-p2"}]})
image_backup("05:00", images, more={"inside": {"kind": "linux", "name": "postmarketOS"}, **volla_os})
backups = app.list_backups(str(store))
by_folder = {b.path: b for b in backups}
offered = app.return_backups(backups, "S1")
check("the way back: only backups of this phone from this computer that bring back Volla OS or Ubuntu Touch, "
      "each to where it was made, newest first",
      [(f["backup"].path, f["kind"], f["where"]) for f in offered]
      == [(str(volla), "android", "phone"), (str(erased), "android", "phone"), (str(ubuntu), "ubuntu", "phone"),
          (str(on_card), "ubuntu", "card")]
      and offered[0]["system"].startswith("Volla OS 16.0") and offered[3]["system"] == "Ubuntu Touch 24.04"
      and app.return_backups(backups, "S3") == [] and app.return_backups(backups, "") == [])
check("of the card only its boot entries and partitions go back",
      [e["name"] for e in app.card_entries(by_folder[str(on_card)])] == ["abm_settings", "card-p2"])
check("without knowing the rescue partition there is no way back",
      "which partition" in app.return_problem(way_phone, {}))
config = {"rescue_in": {"S1": {"partition": "init_boot_b"}}}
check("what goes back: the boot partitions of the slot and userdata, in this order",
      [e["name"] for e in app.volla_way_back(by_folder[str(volla)], way_phone, config)[0]]
      == ["boot_b", "vendor_boot_b", "init_boot_b", "userdata"]
      and [e["name"] for e in app.volla_way_back(by_folder[str(erased)], way_phone, config)[0]]
      == ["boot_b", "vendor_boot_b", "init_boot_b"])
ut_entries, ut_original, ut_expected = app.ubuntu_way_back(by_folder[str(ubuntu)], way_phone, config)
check("Ubuntu Touch inside the phone: the same partitions, its own init_boot as the original, by its checksum",
      [e["name"] for e in ut_entries] == ["boot_b", "vendor_boot_b", "init_boot_b", "userdata"]
      and ut_original == ubuntu_init and ut_expected[3] == hashlib.sha256(ubuntu_init).hexdigest())


def ubuntu_refusal(folder, config=config):
    try:
        app.ubuntu_way_back(by_folder[str(folder)], way_phone, config)
    except app.Failed as e:
        return str(e)
    return ""


check("a backup of Volla OS is no way back to Ubuntu Touch", "not one of Ubuntu Touch" in ubuntu_refusal(volla)
      and "which partition" in ubuntu_refusal(ubuntu, {}))


def refusal(stamp, config=config):
    try:
        app.volla_way_back(by_folder[str(store / "Plinius_S1" / stamp)], way_phone, config)
    except app.Failed as e:
        return str(e)
    return ""


check("a backup of Plinius is not Volla OS", "not the one of Volla OS" in refusal("1000"))
check("one this computer did not make is refused", "not made of this phone" in refusal("0850"))
check("the rescue system is never Volla OS's init_boot", "not the one of Volla OS" in refusal("0830"))
check("a missing partition is named", refusal("0820") == "This backup does not hold vendor_boot_b.")
check("another slot does not fit", "boot_b, vendor_boot_b, init_boot_b" in refusal("0810"))
check("a damaged image is refused", "damaged" in refusal("0805"))
app.avb_hashes = lambda head: {}
check("without a checksum in vbmeta nothing is a way back", "no checksum for init_boot" in refusal("0900"))
app.avb_hashes = lambda head: {"init_boot": volla_descriptor} if head.startswith(b"AVB0") else {}
check("the way back runs in the rescue system of a Plinius only",
      "rescue system" in app.return_problem(types.SimpleNamespace(way_phone.__dict__ | {"rescue": False}), config)
      and "Plinius" in app.return_problem(types.SimpleNamespace(way_phone.__dict__ | {"profile": None}), config)
      and app.return_problem(way_phone, config) == "")


class PlanPage(Page):
    def __init__(self):
        super().__init__()
        self.plan, self.texts = [], []

    def set_plan(self, steps):
        self.plan = steps

    def progress(self, done, total, text):
        self.texts.append(text)


written = []
app.write_original = lambda device, config, original, step: written.append((original[0], json.loads(json.dumps(config))))
config = {"rescue_in": {"S1": {"partition": "init_boot_b"}},
          "phone_system": {"S1": {"init_boot": [1, "sha256", "", "x"]}, "S2": {}},
          "init_boot_seen": {"S1": {"slot": "b"}}, "format_userdata": {"S1": True}}
try:
    app.run_return_volla(app.Job(PlanPage()), types.SimpleNamespace(way_phone.__dict__ | {"rescue": False}), config,
                         by_folder[str(volla)])
    check("outside the rescue system nothing is written", False)
except app.Failed:
    check("outside the rescue system nothing is written", not written and not any(targets.iterdir()))
smaller = [app.Partition(p.name, p.path, p.size - 1 if p.name == "userdata" else p.size, head=p.head) for p in parts]
try:
    app.run_return_volla(app.Job(PlanPage()), types.SimpleNamespace(way_phone.__dict__ | {
        "load_parts": lambda reload=False: smaller}), config, by_folder[str(volla)])
    check("a partition of another size: nothing is written", False)
except app.Failed as e:
    check("a partition of another size: nothing is written, nothing forgotten", "different size" in str(e)
          and not written and not any(targets.iterdir()) and "S1" in config["phone_system"])
plan_page = PlanPage()
app.run_return_volla(app.Job(plan_page), way_phone, config, by_folder[str(volla)])
on_phone = {p.name: (targets / p.name).read_bytes() for p in parts if (targets / p.name).exists()}
check("boot, vendor_boot and userdata are written in the rescue system, init_boot is not",
      on_phone == {n: images[n] for n in ("boot_b", "vendor_boot_b", "userdata")})
check("then Volla OS's init_boot goes in place of the rescue system", len(written) == 1 and written[0][0] == volla_init)
before = written[0][1]
check("by then the app expects Volla OS's init_boot and forgets the system it installed",
      before["rescue_in"]["S1"]["expected"] == volla_descriptor and "S1" not in before["phone_system"]
      and "S2" in before["phone_system"] and "S1" not in before["init_boot_seen"])
check("userdata from the backup is not formatted afterwards", "S1" not in before["format_userdata"])
check("the original stays on this computer, should writing it fail",
      app.find_original("S1", "init_boot", volla_descriptor) == (volla_init, "backup-0900"))
steps = [text for text, _size in plan_page.plan]
check("the plan names the steps as they are reported", steps[:9] == [
    text for i, name in enumerate(("boot_b", "vendor_boot_b", "userdata"), 1)
    for text in (f"Checking {name} ({i} of 3)", f"Writing {name} ({i} of 3)", f"Verifying {name} on the phone")]
      and all(s in plan_page.texts for s in steps[:9])
      and steps[9:] == ["Restarting into the bootloader…", "Writing the original init_boot_b…", "Starting the phone…"])
for p in parts:
    (targets / p.name).unlink(missing_ok=True)
written.clear()
app.run_return_volla(app.Job(PlanPage()), way_phone, config, by_folder[str(erased)], leave=False)
check("without userdata in the backup it is formatted on the way out, as after unlocking",
      config["format_userdata"]["S1"] and not (targets / "userdata").exists() and not written)
check("that step is planned", "Formatting the data partition…" in [t for t, _s in app.return_steps([], "init_boot_b", True)])
# The pages of the way back, on the display of their own (see the start); nothing is presented
if app.Gdk.Display.get_default() is not None and os.environ.get("GDK_BACKEND") == "broadway":
    app.Adw.init()

    def widgets(widget):
        found, child = [widget], widget.get_first_child()
        while child:
            found += widgets(child)
            child = child.get_next_sibling()
        return found

    def texts(widget):
        out = set()
        for w in widgets(widget):
            for getter in ("get_title", "get_subtitle", "get_description", "get_label"):
                value = getattr(w, getter, lambda: None)()
                if isinstance(value, str) and value:
                    out.add(value)
        return out

    def find(widget, kind, title):
        return next(w for w in widgets(widget) if isinstance(w, kind) and w.get_title() == title)

    WayBackAccess.can_read = WayBackAccess.can_write = True
    WayBackAccess.partitions = lambda self: parts
    phone = app.Device("ssh:way-back", "ssh", WayBackAccess(), {"serial": "S1", "os_id": app.RESCUE_ID, "slot": "b",
                                                                 "codename": "ansuz"})
    phone.layout = {"android": [], "storage": [], "card": None, "complete": True,
                    "phone": {"kind": "plinius", "name": "Arch Linux ARM"}}
    pages = []
    nav = types.SimpleNamespace(push=pages.append, pop_to_page=lambda page: None, pop_to_tag=lambda tag: None)
    scanner = types.SimpleNamespace(visible=lambda: [phone], busy=set(), rescan=lambda: None, devices={phone.key: phone})
    ui_config = {"rescue_in": {"S1": {"partition": "init_boot_b"}}, "phone_system": {"S1": {}}}
    win = types.SimpleNamespace(config=ui_config, scanner=scanner, backups=app.list_backups(str(store)), push=pages.append,
                                nav=nav, choose_dir=lambda then=None: None)
    real_thread, app.in_thread = app.in_thread, sync
    in_volla = app.Device("adb:way-back", "adb", WayBackAccess(), {"serial": "S1", "codename": "ansuz"})
    win.images = app.ImageSource(None)
    install = app.InstallPage(win, in_volla)
    find(install, app.Adw.ActionRow, "Back to Volla OS or Ubuntu Touch").emit("activated")
    check("the first step of the installation leads there too", isinstance(pages.pop(), app.ReturnPage))
    saved, win.backups = win.backups, [by_folder[str(newest)]]
    check("without a backup that leads back: no way back offered", app.return_row(win, in_volla) is None
          and "Back to Volla OS or Ubuntu Touch" not in texts(app.InstallPage(win, in_volla)))
    win.backups = saved
    shown = texts(install)
    check("checking a phone not known yet: the model and the bootloader, never the memory card",
          "Check the phone" in shown and "Memory card" not in shown and not any("memory card" in t for t in shown))
    unlocked = app.Device("adb:unlocked", "adb", WayBackAccess(), {"serial": "S1", "codename": "ansuz",
                                                                    "verified_boot": "orange"})
    shown = texts(app.InstallPage(win, unlocked))
    check("a Plinius with its bootloader open: on to the installation, the memory card not named",
          {"Volla Phone Plinius", "Bootloader unlocked", "Continue to the installation"} <= shown
          and "Check the memory card" not in shown and not any("emory card" in t for t in shown))
    app.return_row(win, phone).emit("activated")
    back = pages.pop()
    check("the way back opens from the installation", isinstance(back, app.ReturnPage))
    # The start page asks for the phone and nothing else: no image, no earlier phones, no way back
    start = types.SimpleNamespace(scanner=types.SimpleNamespace(visible=lambda: [], usb_blocked=False),
                                  check_tools_now=lambda: None)
    start.waiting_box = lambda: app.Window.waiting_box(start)
    start_box = app.Window.build_devices(start)
    app.Window.update_phone_list(start)
    shown = texts(start_box)
    check("the start page without a phone: how to connect it, and that the app waits",
          {"Connect the phone", "Is USB debugging on?", "Waiting for the phone…"} <= shown
          and "Earlier phones and backups" not in shown and "Back to Volla OS or Ubuntu Touch" not in shown
          and not any("to download" in t for t in shown))
    # A phone with PocketArch lets in keys only: the steps to its bootloader right on the page, no button
    plinius = app.Device("ssh:keys", "ssh", problem="keys only", keys_only=True)
    start.scanner.visible = lambda: [plinius]
    start.phone_row = lambda d: app.Window.phone_row(start, d)
    start.bootloader_steps = app.Window.bootloader_steps
    app.Window.update_phone_list(start)
    shown = texts(start_box)
    check("a phone with PocketArch: how to start its bootloader, and that the app waits for it",
          {"A phone with PocketArch", "Start the bootloader", "Turn the phone off completely.",
           "Waiting for the bootloader…"} <= shown and "Waiting for the phone…" not in shown
          and not any(isinstance(w, app.Gtk.Button) for w in widgets(start.connected_holder)))
    # Earlier phones: from the menu, without the connected one
    win.known_phones = lambda: [("K2", "Volla Phone Plinius"), ("S1", "Volla Phone Plinius")]
    earlier = app.EarlierPage(win)
    shown = texts(earlier)
    check("earlier phones: the ones not connected, with their serial number",
          "Not connected · K2" in shown and not any("S1" in t for t in shown))
    earlier.on_devices([])
    check("a phone that goes away joins them", any("S1" in t for t in texts(earlier)))
    win.known_phones = lambda: []
    earlier.on_devices([phone])
    check("no earlier phones: says so", "No earlier phones" in texts(earlier))
    shown = texts(back)
    check("the way back: one row per backup, with where it goes back to, nothing else to choose",
          any(t.startswith("Volla OS 16.0") for t in shown) and "Ubuntu Touch 24.04" in shown
          and any(t.startswith("Inside the phone · backup of") for t in shown)
          and any(t.startswith("On the memory card · backup of") for t in shown)
          and not any("tried" in t or "Plinius" in t for t in shown)
          and not any(isinstance(w, (app.Gtk.CheckButton, app.Adw.SwitchRow)) for w in widgets(back)))
    back.open(offered[3])
    card_page = pages.pop()
    check("a backup of the card goes back to the card", isinstance(card_page, app.CardRestorePage)
          and card_page.system == "Ubuntu Touch 24.04")
    phone.layout = dict(phone.layout, card=None)
    card_page.render()
    check("without a card: says so", "No memory card in the phone" in texts(card_page))
    phone.layout = dict(phone.layout, card={"size": 64 << 30, "entries": []})
    card_page.render()
    check("with the card: its partitions from the backup, the button behind the switch",
          {"abm_settings", "card-p2", "Write Ubuntu Touch 24.04 back"} <= texts(card_page)
          and not find(card_page, app.Adw.ButtonRow, "Write Ubuntu Touch 24.04 back").get_sensitive())
    restored = []
    real_restore, app.run_restore = app.run_restore, lambda job, backup, entries, d: restored.append(
        [e["name"] for e in entries])
    card_page.run(app.card_entries(by_folder[str(on_card)]))
    shown = texts(pages.pop())
    check("written back to the card: then out of the rescue system", restored == [["abm_settings", "card-p2"]]
          and "Ubuntu Touch 24.04 is back on the memory card" in shown and "Leave the rescue system" in shown
          and not scanner.busy)
    app.run_restore = real_restore
    phone.layout = dict(phone.layout, card=None)
    back.open(offered[2])
    ut_page = pages.pop()
    back.open(offered[0])
    volla_page = pages.pop()
    check("a backup inside the phone goes back inside the phone, Volla OS or Ubuntu Touch",
          isinstance(ut_page, app.VollaReturnPage) and ut_page.ubuntu and ut_page.system == "Ubuntu Touch"
          and isinstance(volla_page, app.VollaReturnPage) and not volla_page.ubuntu)
    following = app.FollowingPage(win, types.SimpleNamespace(layout=None, serial="S7", key="ssh:S7"), "Phone")
    following.starting = True
    prefs = following.new_prefs()
    following.add_waiting(prefs)
    shown = " ".join(texts(prefs))
    check("on the way into the rescue system, the card not read yet: the entry described, no name taken as given",
          "choose the entry for the system inside the phone" in shown and "choose “" not in shown)
    ui_config["menu_title"] = {"S7": "Arch Linux"}
    prefs = following.new_prefs()
    following.add_waiting(prefs)
    shown = " ".join(texts(prefs))
    check("with the name kept from the last time, not knowing whether a menu comes: that name, only if it does",
          "If the phone shows its boot menu, choose “Arch Linux” within five seconds" in shown
          and "which is now the rescue system" in shown and "whatever" not in shown)
    # What the boot menu does is known from the last read of the card
    ui_config["boot_menu"] = {"S7": {"menu": False}}
    prefs = following.new_prefs()
    following.add_waiting(prefs)
    shown = " ".join(texts(prefs))
    check("no card, or one without a menu: not a word about a boot menu",
          "boot menu" not in shown and "Waiting for the phone" in shown)
    ui_config["boot_menu"] = {"S7": {"menu": True, "default_own": True}}
    prefs = following.new_prefs()
    following.add_waiting(prefs)
    shown = " ".join(texts(prefs))
    check("a menu that starts the phone's own storage by itself: nothing to choose",
          "starts the rescue system by itself" in shown and "choose" not in shown)
    ui_config["boot_menu"] = {"S7": {"menu": True, "default_own": False}}
    prefs = following.new_prefs()
    following.add_waiting(prefs)
    shown = " ".join(texts(prefs))
    check("a menu that starts another entry by itself: the one to choose",
          "In the boot menu, choose “Arch Linux” within five seconds" in shown and "If the phone shows" not in shown)
    app.boot_default_changed(ui_config, "S7", True)
    check("the app made the menu start the phone's own storage: kept",
          ui_config["boot_menu"]["S7"] == {"menu": True, "default_own": True})
    del ui_config["menu_title"], ui_config["boot_menu"]
    returning = app.VollaReturnPage(win, phone, by_folder[str(volla)])
    shown = texts(returning)
    check("in the rescue system: the backup of Volla OS and what it writes",
          "Write Volla OS back" in shown and "The backup of Volla OS" in shown
          and {"boot_b", "vendor_boot_b", "init_boot_b", "userdata"} <= shown)
    button = find(returning, app.Adw.ButtonRow, "Erase Arch Linux ARM and write Volla OS back")
    sure = find(returning, app.Adw.SwitchRow, "I have copied what I still need")
    check("the button waits for the switch", not button.get_sensitive())
    sure.set_active(True)
    check("then it can be used", button.get_sensitive())
    app.write_original = lambda device, config, original, step: written.append(original[0])
    written.clear()
    returning.run_return(by_folder[str(volla)])
    operation = pages.pop()
    check("the way back runs and says so", isinstance(operation, app.OperationPage) and written == [volla_init]
          and "Volla OS is back" in texts(operation) and not scanner.busy)

    def no_bootloader(device, config, original, step):
        raise app.Failed("The phone did not appear in the bootloader.")

    app.write_original = no_bootloader
    returning.run_return(by_folder[str(volla)])
    shown = " ".join(texts(pages.pop()))
    check("a failure says the rescue system is still there", "Volla OS was not written back" in shown
          and "still holds the rescue system" in shown)
    refused = texts(app.VollaReturnPage(win, phone, by_folder[str(newest)]))
    check("a backup that is no way back: why, and nothing to write", "This backup cannot go back" in refused
          and any("not the one of Volla OS" in t for t in refused) and "I have copied what I still need" not in refused)
    app.write_original = lambda device, config, original, step: written.append(original[0])
    written.clear()
    ut_page.render()
    shown = texts(ut_page)
    check("Ubuntu Touch inside the phone: its backup and its button",
          {"Write Ubuntu Touch back", "The backup of Ubuntu Touch", "Erase Arch Linux ARM and write Ubuntu Touch back"}
          <= shown)
    ut_page.run_return(by_folder[str(ubuntu)])
    check("Ubuntu Touch goes back with its own init_boot", written == [ubuntu_init]
          and "Ubuntu Touch is back" in texts(pages.pop()))
    # In the rescue system while the card is still read: the download shows meanwhile, then once under its step
    reading = []
    app.in_thread = lambda work, done: reading.append(done)
    win.images = app.ImageSource(None)
    win.images.looking, win.images.job = False, object()
    fresh = app.Device("ssh:fresh", "ssh", WayBackAccess(), {"serial": "S1", "os_id": app.RESCUE_ID, "slot": "b",
                                                             "codename": "ansuz"})
    install = app.InstallPage(win, fresh)

    def download_rows():
        return [w for w in widgets(install) if isinstance(w, app.Adw.ActionRow)
                and w.get_title() == "Downloading PocketArch"]

    def groups():
        return [w.get_title() for w in widgets(install) if isinstance(w, app.Adw.PreferencesGroup)]

    check("the card still being read: the download shows meanwhile",
          len(reading) == 1 and "Download" in groups() and len(download_rows()) == 1)
    reading.pop()(dict(phone.layout), None)
    check("the card read: the download once, under its own step",
          "Download PocketArch" in groups() and "Download" not in groups() and len(download_rows()) == 1
          and install.download_row is download_rows()[0])
    # Nothing is downloaded by itself: while the phone is checked, the download waits for a click, or a file
    offered = app.ImageSource(None)
    offered.show_offer(offer, None)
    win.images, fresh.layout = offered, None
    checking = app.InstallPage(win, fresh)
    checking.start()
    labels = {w.get_label() for w in widgets(checking) if isinstance(w, app.Gtk.Button)}
    titles = {w.get_title() for w in widgets(checking) if isinstance(w, app.Adw.PreferencesRow)}
    check("checking the phone downloads nothing; the download and a file of one's own are offered meanwhile",
          not offered.job and not offered.image and "Download" in labels and "Choose an image file…" in titles)
    offered.listeners.pop(checking)
    reading.clear()
    fresh.layout = dict(phone.layout)
    # Inside the phone: with Plinius there the switch is enough, with Volla OS its backup comes first
    real_problem, app.phone_install_problem = app.phone_install_problem, lambda *a: ""
    win.backups, install.target = [], "phone"
    install.source.image = types.SimpleNamespace(size=1, first_start=True)
    for kind, name, needed in (("plinius", "Arch Linux ARM", False), ("android", "Volla OS", True)):
        fresh.layout = dict(phone.layout, phone={"kind": kind, "name": name})
        prefs = install.new_prefs()
        install.add_phone_plan(prefs)
        install.update_install()
        before = install.go_button.get_sensitive()
        find(prefs, app.Adw.SwitchRow, "I have copied what I still need").set_active(True)
        shown = {w.get_title() for w in widgets(prefs) if isinstance(w, app.Adw.PreferencesGroup)}
        check(f"{name} inside: " + ("its backup first, the switch alone is not enough" if needed else
                                    "no backup asked for, the switch is enough"),
              not before and install.go_button.get_sensitive() is not needed
              and (f"Back up {name} first" in shown) is needed)
    app.phone_install_problem, install.source.image = real_problem, None
    # The end of the installation: the phone waits until the user is done, then restarts once
    restarted, alerts, mains = [], [], []
    real_restart, real_alert = app.restart_phone, app.alert
    app.restart_phone, app.alert = restarted.append, lambda *a, **k: alerts.append(a[2])
    real_pop = win.nav.pop_to_tag
    win.nav.pop_to_tag = mains.append
    app.in_thread = sync
    install.finished = False
    install.run(lambda job: True)
    end = pages.pop()
    buttons = [w for w in widgets(end) if isinstance(w, app.Gtk.Button) and w.get_label()]
    check("installed: one button, Done; nothing restarts by itself; without a boot menu nothing to choose",
          [b.get_label() for b in buttons] == ["Done"] and not restarted
          and any(t.startswith("Done restarts the phone, and PocketArch starts") for t in texts(end))
          and not any("choose" in t or "memory card" in t for t in texts(end)))
    # With the card in the phone the menu starts the phone's own entry by itself (see run_install_phone)
    without_card = fresh.layout
    fresh.layout = dict(fresh.layout, card=app.parse_card((here / "card-plinius.txt").read_text()))
    install.finished = False
    install.run(lambda job: True)
    check("with the card in the phone: its entry starts Plinius by itself",
          any("its boot menu starts “VollaOS” by itself" in t for t in texts(pages.pop())))
    fresh.layout = without_card
    button = buttons[0]

    def gone(device):
        raise app.Failed("The phone is not connected.")

    app.restart_phone = gone
    button.emit("clicked")
    check("Done that cannot restart the phone says why, stays on the page and can be tried again",
          alerts == ["The phone is not connected."] and not mains and button.get_sensitive()
          and button.get_label() == "Done")
    app.restart_phone = restarted.append
    button.emit("clicked")
    check("Done restarts the phone, then the start page shows",
          restarted == [fresh] and mains == ["main"] and not button.get_sensitive()
          and button.get_label() == "The phone is restarting")
    # Not installing after all: the rescue system waits in init_boot, a button restores the previous start
    install.finished, mains[:], alerts[:] = False, [], []
    install.render()
    restore = find(install, app.Adw.ButtonRow, "Restore the previous start…")
    check("the rescue system in the phone: a way back to the previous start, without installing",
          "Start as before" in groups() and restore.get_sensitive())
    asked = []
    app.alert = lambda *a, **k: asked.append(a)
    restore.emit("activated")
    check("it asks first", asked and asked[0][1] == "Restore the previous start?")
    real_leave, left = app.leave_rescue, []
    for outcome, title in ((True, "The phone starts as before"), (False, "The rescue system is still there"),
                           (app.Failed("The phone did not appear in the bootloader."),
                            "The previous start was not restored")):
        def leave(job, device, config, start=True, outcome=outcome):
            left.append((device, start))
            if isinstance(outcome, Exception):
                raise outcome
            return outcome

        app.leave_rescue = leave
        asked[0][4]("restore")
        end = pages.pop()
        check(f"restoring: {title}", isinstance(end, app.OperationPage) and title in texts(end)
              and left[-1] == (fresh, True) and not install.restoring and not scanner.busy)
    done = [w for w in widgets(end) if isinstance(w, app.Gtk.Button) and w.get_label() == "Back"]
    check("after a failure the way back leads to the page again", len(done) == 1)
    asked[0][4]("cancel")
    check("Cancel does nothing", len(left) == 3)
    ui_config["rescue_in"], kept_rescue = {}, ui_config["rescue_in"]
    install.render()
    check("without the rescue system in the phone: no such button", "Start as before" not in groups())
    ui_config["rescue_in"] = kept_rescue
    app.leave_rescue, app.alert = real_leave, lambda *a, **k: alerts.append(a[2])
    install.restoring = True
    install.render()
    check("while it is restored the page says so", any("Restoring the previous start" in t for t in texts(install)))
    install.restoring = False
    win.nav.pop_to_tag = real_pop
    app.restart_phone, app.alert = real_restart, real_alert
    app.in_thread = real_thread
else:
    print("  skipped: the pages of the way back (no gtk4-broadwayd)")
app.avb_hashes, app.save_config, app.write_original, app.GLib.idle_add = real_avb, real_save, real_write, real_idle
shutil.rmtree(store)
shutil.rmtree(targets)


# The app's former names: keys, originals and images move over at the start, nothing is overwritten
moving = pathlib.Path(tempfile.mkdtemp(dir=tmp))
real_homes = app.CONFIG_HOME, app.DATA_HOME
app.CONFIG_HOME, app.DATA_HOME = str(moving / "config"), str(moving / "data")
for base, name, file in (("config", "plinius-boot", "rescue_ed25519"), ("data", "plinius-boot", "originals/SER/boot.img"),
                         ("config", "plinius-backup", "older"), ("data", "plinius-backup", "older")):
    (moving / base / name / file).parent.mkdir(parents=True, exist_ok=True)
    (moving / base / name / file).write_text(f"{name} {file}")
app.migrate_old_dirs()
check("Plinius Boot's keys and originals move to the new name",
      (moving / "config/pocketarch-installer/rescue_ed25519").read_text() == "plinius-boot rescue_ed25519"
      and (moving / "data/pocketarch-installer/originals/SER/boot.img").read_text() == "plinius-boot originals/SER/boot.img"
      and not (moving / "config/plinius-boot").exists() and not (moving / "data/plinius-boot").exists())
check("an older name only when there is nothing newer: it stays where it is",
      (moving / "config/plinius-backup/older").exists() and (moving / "data/plinius-backup/older").exists())
shutil.rmtree(moving / "config/pocketarch-installer")
app.migrate_old_dirs()
check("without the newer name the oldest one moves", (moving / "config/pocketarch-installer/older").exists()
      and not (moving / "config/plinius-backup").exists() and (moving / "data/plinius-backup/older").exists())
(moving / "data/plinius-boot").mkdir()
(moving / "data/plinius-boot/new").write_text("x")
app.migrate_old_dirs()
check("a folder under the new name is never overwritten",
      (moving / "data/plinius-boot/new").exists() and not (moving / "data/pocketarch-installer/new").exists())
app.CONFIG_HOME, app.DATA_HOME = real_homes
shutil.rmtree(moving)

# The Motorola Edge 50 Ultra (ctwo): what its Android, bootloader and fastbootd say, taken from the phone
ctwo = next(p for p in app.PROFILES if p.id == "motorola-ctwo")
check("the Ultra by its model, its device name and in the bootloader",
      app.find_profile({"model": "motorola edge 50 ultra"}) is ctwo and app.find_profile({"codename": "ctwo"}) is ctwo
      and app.find_profile({"model": "motorola edge 50"}) is None and ctwo.unlock == "motorola"
      and ctwo.rescue_partition == "init_boot" and not ctwo.ota_index)
check("the others are unlocked the usual way", all(p.unlock == "" for p in app.PROFILES if p is not ctwo))
# "fastboot boot" on the Ultra starts the kernel sent along with the ramdisk of init_boot: Android, not the rescue system
check("the rescue system from memory: not on the Ultra, on the others and on unknown phones",
      not app.memory_rescue(types.SimpleNamespace(profile=ctwo))
      and app.memory_rescue(types.SimpleNamespace(profile=next(p for p in app.PROFILES if p.id == "furilabs-flx1")))
      and app.memory_rescue(types.SimpleNamespace(profile=None)))
try:
    app.start_rescue(types.SimpleNamespace(profile=ctwo), {}, ("/boot.img", None, None))
    check("the Ultra never gets it sent", False)
except app.Failed as e:
    check("the Ultra never gets it sent", str(e) == app.NO_MEMORY_RESCUE)
check("securestate says it on a Motorola", app.unlocked_from("flashing_unlocked") == "yes"
      and app.unlocked_from("oem_locked") == "no" and app.unlocked_from("flashing_locked") == "no"
      and app.unlocked_from("") == "" and app.unlocked_from("unknown") == "")

real_run = app.run


def fastboot_answers(answers):
    """app.run answering fastboot commands from answers: {args after the serial: (rc, out, err)}."""
    asked = []

    def fake_run(cmd, input=None, timeout=30, env=None):
        asked.append(tuple(cmd[3:]))
        return answers.get(tuple(cmd[3:]), (1, "", "FAILED (remote: 'unknown command')"))
    app.run = fake_run
    return asked


getvar_all = ("(bootloader) product: ctwo\n(bootloader) securestate: {state}\n(bootloader) current-slot: a\n"
              "(bootloader) is-userspace: no\n(bootloader) ro.build.fingerprint[0]: motorola/ctwo_geuw/ctwo:17/A17\n"
              "(bootloader) ro.build.fingerprint[1]: 1SUVH.42-20-1/36e2a-a4560:user/r\n"
              "(bootloader) partition-size:boot_a: 0x6000000\nall: Done!\n")
for state, unlocked in (("flashing_unlocked", "yes"), ("oem_locked", "no")):
    fastboot_answers({("getvar", "all"): (0, "", getvar_all.format(state=state))})
    fb = app.FastbootAccess("ZY1")
    fb.load()
    check(f"fastboot: {state} is unlocked {unlocked}", fb.vars["unlocked"] == unlocked
          and fb.can_write == (unlocked == "yes") and not fb.userspace and fb.sizes == {"boot_a": 0x6000000})
check("in the bootloader the Ultra is known by its product", app.find_profile(fb.info()) is ctwo)
fastboot_answers({("getvar", "all"): (0, "", "(bootloader) unlocked: yes\n(bootloader) securestate: oem_locked\n")})
fb.load()
check("a bootloader's own word on unlocked comes first", fb.vars["unlocked"] == "yes")
fastboot_answers({("getvar", "securestate"): (0, "", "securestate: flashing_unlocked\nFinished.\n"),
                  ("getvar", "product"): (0, "", "product: ctwo\n")})
fb.load()
check("without getvar all, securestate on its own", fb.vars["unlocked"] == "yes" and fb.vars["product"] == "ctwo")
asked = fastboot_answers({("getvar", "unlocked"): (1, "", "getvar:unlocked FAILED (remote: '(bootloader) unlocked: not found')\n"),
                          ("getvar", "securestate"): (0, "", "securestate: flashing_unlocked\n")})
check("asked again: “unlocked: not found”, then securestate", fb.unlocked()
      and asked == [("getvar", "unlocked"), ("getvar", "securestate")])
fastboot_answers({("getvar", "unlocked"): (0, "", "unlocked: no\n")})
check("an explicit no stays no", not fb.unlocked())
fastboot_answers({})
check("no answer at all is not unlocked", not fb.unlocked())

# The unlock data as the bootloader gives it out (these values are made up): five lines after the header
unlock_out = ("(bootloader) Unlock data:\n(bootloader) 3A25450800000000#5A59323200000000\n"
              "(bootloader) 0000000000000000000000000#7E4A\n(bootloader) 0000000000000000000000000000000\n"
              "(bootloader) 00000000000000000000000000000#0\n(bootloader) 1234567890ABCDEF0000000000000000\n"
              "OKAY [  0.051s]\nFinished. Total time: 0.051s\n")
data = app.parse_unlock_data(unlock_out)
check("the unlock data: the lines joined, without prefix", data.startswith("3A25450800000000#5A5932")
      and data.endswith("#01234567890ABCDEF0000000000000000") and "(" not in data and data.count("#") == 3)
check("an answer without the data gives none", app.parse_unlock_data("(bootloader) use \"oem get_unlock_data\"\n") == ""
      and app.parse_unlock_data("(bootloader) Unlock data:\n(bootloader) only text, no fields\n") == "")
fb = app.FastbootAccess("ZY1")
asked = fastboot_answers({("oem", "get_unlock_data"): (0, "", unlock_out)})
check("read from the bootloader", app.motorola_unlock_data(fb) == data and asked == [("oem", "get_unlock_data")])
fastboot_answers({})
try:
    app.motorola_unlock_data(fb)
    check("no data is an error", False)
except app.Failed as e:
    check("no data is an error", "unlock data" in str(e))
check("a code as pasted from the mail", app.clean_unlock_code(" ABCD1234EFGH\n5678IJKL ") == "ABCD1234EFGH5678IJKL"
      and app.clean_unlock_code("too short") == "" and app.clean_unlock_code("ABCD-1234-EFGH-5678") == ""
      and app.clean_unlock_code(None) == "")
said = []
asked = fastboot_answers({("oem", "unlock", "ABCD1234EFGH5678IJKL"): (0, "", "OKAY\n"),
                          ("getvar", "securestate"): (0, "", "securestate: flashing_unlocked\n")})
app.motorola_unlock(types.SimpleNamespace(access=fb), "ABCD1234EFGH5678IJKL ", said.append)
check("unlocking with the code: the question on the phone, then the bootloader asked; no fastboot -w",
      "UNLOCK THE BOOTLOADER" in said[0] and ("oem", "unlock", "ABCD1234EFGH5678IJKL") in asked
      and ("-w",) not in asked and not any("Volume down and confirm" in s for s in said))
for code, answers, words in (("nonsense", {}, "not a code"),
                             ("ABCD1234EFGH5678IJKL", {("oem", "unlock", "ABCD1234EFGH5678IJKL"):
                                                       (1, "", "(bootloader) Invalid unlock code\nFAILED\n")}, "Invalid")):
    fastboot_answers(answers)
    try:
        app.motorola_unlock(types.SimpleNamespace(access=fb), code, said.append)
        check(f"refused: {words}", False)
    except app.Failed as e:
        check(f"refused: {words}", words in str(e))
real_sleep, real_monotonic = app.time.sleep, app.time.monotonic
clock = [0.0]
app.time.sleep = lambda s: clock.__setitem__(0, clock[0] + s)
app.time.monotonic = lambda: clock[0]
fastboot_answers({("oem", "unlock", "ABCD1234EFGH5678IJKL"): (0, "", "OKAY\n"),
                  ("getvar", "securestate"): (0, "", "securestate: oem_locked\n")})
try:
    app.motorola_unlock(types.SimpleNamespace(access=fb), "ABCD1234EFGH5678IJKL", said.append)
    check("declined on the phone: the app stops waiting", False)
except app.Failed as e:
    check("declined on the phone: the app stops waiting", "declined" in str(e) and clock[0] >= 180)

# Motorola's "getvar all" lists no partition sizes; the app asks for the ones it needs, on every load again
fb = app.FastbootAccess("ZY1")
asked = fastboot_answers({
    ("getvar", "all"): (0, "", "(bootloader) product: ctwo\n(bootloader) securestate: flashing_unlocked\n"
                               "all: listed above\n"),
    ("getvar", "partition-size:init_boot_a"): (0, "", "partition-size:init_boot_a: 0x0000000000800000\n"),
    ("getvar", "partition-size:boot_a"): (0, "", "(bootloader) partition-size:boot_a: 0x6000000\nOKAY\n")})
fb.load()
fb.ask_sizes(["init_boot_a", "boot_a", "gone", "../x", "init_boot_a"])
check("sizes asked one by one, names that are no partition names never",
      fb.sizes == {"init_boot_a": 8 << 20, "boot_a": 0x6000000} and fb.asked == {"init_boot_a", "boot_a", "gone"}
      and ("getvar", "partition-size:../x") not in asked)
asked.clear()
fb.load()
check("asked again on the next load", fb.sizes == {"init_boot_a": 8 << 20, "boot_a": 0x6000000}
      and ("getvar", "partition-size:gone") in asked and fb.can_write)
check("a listed size is not asked again", app.FastbootAccess.asked == frozenset())

# fastbootd: Motorola's bootloader refuses a changed boot partition, fastbootd takes it
fb = app.FastbootAccess("ZY1")
fb.vars, fb.sizes = {"is-userspace": "no"}, {"init_boot_a": 8 << 20}
flashed = []


def fake_flash(results):
    def flash(name, path):
        ok, text = results.pop(0)
        flashed.append((name, fb.userspace))
        return subprocess.Popen(["sh", "-c", f"printf '%s\\n' \"$1\"; exit {0 if ok else 1}", "sh", text],
                                stdout=subprocess.PIPE)
    fb.flash = flash


def to_fastbootd(timeout=180):
    fb.vars, fb.sizes = {"is-userspace": "yes"}, {"init_boot_a": 8 << 20}


fake_flash([(False, "(bootloader) Preflash validation failed\nFAILED (remote: '')"), (True, "OKAY")])
fb.wait_userspace = to_fastbootd
steps, job = [], app.Job(Quiet())
app.fastboot_write(job, fb, "init_boot_a", "/x.img", 8 << 20, steps.append)
check("refused by the bootloader: written again from fastbootd", flashed == [("init_boot_a", False), ("init_boot_a", True)]
      and steps == ["Restarting into fastbootd…", "Writing init_boot_a"])
flashed.clear()
fake_flash([(True, "OKAY")])
app.fastboot_write(job, fb, "init_boot_a", "/x.img", 8 << 20, steps.append)
check("in fastbootd it is written right away", flashed == [("init_boot_a", True)])
for results, size, words in (([(False, "Preflash validation failed")], 8 << 20, "could not write"),
                             ([(False, "Preflash validation failed")], 4 << 20, "differently"),
                             ([(False, "FAILED (remote: 'partition not found')")], 8 << 20, "could not write")):
    fb.vars = {"is-userspace": "no"}
    fake_flash(results + [(False, "Preflash validation failed")])
    try:
        app.fastboot_write(job, fb, "init_boot_a", "/x.img", size, steps.append)
        check(f"stops: {words}", False)
    except app.Failed as e:
        check(f"stops: {words}", words in str(e))
real_devices = app.fastboot_devices
seen = iter([[], ["ZY1"], ["ZY1"]])
app.fastboot_devices = lambda: next(seen)
loads = iter([{"is-userspace": "no"}, {"is-userspace": "yes"}])
fb = app.FastbootAccess("ZY1")
fb.load = lambda: setattr(fb, "vars", next(loads))
asked = fastboot_answers({("reboot", "fastboot"): (0, "", "")})
fb.wait_userspace()
check("to fastbootd: restart, then wait until it answers as fastbootd", asked == [("reboot", "fastboot")]
      and fb.userspace)
app.fastboot_devices = lambda: []
clock[0] = 0.0
try:
    fb.wait_userspace()
    check("fastbootd that never comes", False)
except app.Failed as e:
    check("fastbootd that never comes", "fastbootd" in str(e) and clock[0] >= 180)
app.fastboot_devices = real_devices


# The Ultra: the rescue system goes into init_boot and the original back, both through fastbootd
class MotoBootloader:
    """Motorola's bootloader: refuses changed boot partitions, fastbootd takes them."""

    def __init__(self, fastbootd_size=8 << 20):
        self.vars, self.sizes = {"current-slot": "a", "unlocked": "yes"}, {"init_boot_a": 8 << 20}
        self.userspace, self.fastbootd_size, self.flashed, self.rebooted = False, fastbootd_size, [], []

    def load(self):
        pass

    def ask_sizes(self, names):
        pass

    def wait_userspace(self, timeout=180):
        self.userspace, self.sizes = True, {"init_boot_a": self.fastbootd_size}

    def flash(self, name, path):
        self.flashed.append((name, self.userspace))
        text = b"OKAY" if self.userspace else b"(bootloader) Preflash validation failed\nFAILED (remote: '')"
        return types.SimpleNamespace(communicate=lambda timeout=0: (text, b""), returncode=0 if self.userspace else 1)

    def reboot(self, target=""):
        self.rebooted.append(target)


moto, said = MotoBootloader(), []
check("fastboot_flash: refused by the bootloader, written from fastbootd",
      app.fastboot_flash(moto, "init_boot_a", "/x.img", said.append) == (True, "OKAY")
      and moto.flashed == [("init_boot_a", False), ("init_boot_a", True)] and said == ["Restarting into fastbootd…"])
moto.flashed.clear()
moto.flash = lambda name, path: types.SimpleNamespace(
    communicate=lambda timeout=0: (b"Preflash validation failed", b""), returncode=1)
check("refused in fastbootd too: no second restart", app.fastboot_flash(moto, "init_boot_a", "/x.img", said.append)[0]
      is False and said == ["Restarting into fastbootd…"])
try:
    app.fastboot_flash(MotoBootloader(fastbootd_size=4 << 20), "init_boot_a", "/x.img", said.append)
    check("fastbootd shows another size: nothing written", False)
except app.Failed as e:
    check("fastbootd shows another size: nothing written", "differently" in str(e))

real_ramdisk = app.rescue_ramdisk_data
app.rescue_ramdisk_data = lambda serial="", accent="": b"the rescue system " + app.RESCUE_MARK
template = bytearray(4096)
template[:8] = b"ANDROID!"
struct.pack_into("<I", template, 40, 4)
app.keep_candidate("M1", "init_boot", "running-system", bytes(template) + b"magisk ramdisk")
ultra = types.SimpleNamespace(access=MotoBootloader(), serial="M1", info={},
                              profile=next(p for p in app.PROFILES if p.id == "motorola-ctwo"))
cfg_ultra = {}
app.flash_rescue(ultra, cfg_ultra, lambda text: None)
check("the Ultra: the rescue system into init_boot of the active slot (from fastbootd if refused), then a restart",
      ultra.access.flashed == [("init_boot_a", False), ("init_boot_a", True)] and ultra.access.rebooted == [""]
      and cfg_ultra["rescue_in"]["M1"]["partition"] == "init_boot_a"
      and cfg_ultra["rescue_in"]["M1"]["back_from_rescue"] is True)
check("the Plinius keeps its way back through the bootloader", "back_from_rescue" not in menu_cfg["rescue_in"]["P1"])
app.rescue_ramdisk_data = real_ramdisk
magisk = bytes(template) + b"magisk ramdisk"
cfg_ultra["rescue_in"]["M1"]["expected"] = [len(magisk), "sha256", "", hashlib.sha256(magisk).hexdigest()]
back = MotoBootloader()
try:
    app.write_original(types.SimpleNamespace(serial="M1", mode="fastboot", access=back), cfg_ultra, (magisk, "x"),
                       lambda text: None)
    check("the Ultra in the bootloader: the original is not written there", False)
except app.Failed as e:
    check("the Ultra in the bootloader: the original is not written there", "Start the phone" in str(e)
          and not back.flashed and "M1" in cfg_ultra["rescue_in"])


class UltraRescue:
    """The rescue system on the Ultra: writes partitions itself, then restarts into the bootloader."""

    def __init__(self, read_back=None):
        self.written, self.rebooted, self.read_back = {}, [], read_back

    def writer(self, path):
        written = self.written

        class Writer:
            returncode = 0

            def communicate(self, data, timeout=0):
                written[path] = data
                return b"", b""
        return Writer()

    def run_root(self, script, timeout=60):
        path = script.split()[-3]
        data = self.read_back if self.read_back is not None else self.written.get(path, b"")
        return 0, hashlib.sha256(data).hexdigest() + "  -\n", ""

    def reboot(self, target=""):
        self.rebooted.append(target)


real_fastboot, real_fastboot_access, real_restore_menu = app.fastboot_devices, app.FastbootAccess, app.restore_boot_menu
app.fastboot_devices, app.restore_boot_menu = lambda: ["M1"], lambda device, config, pending, step: None
back = MotoBootloader()
app.FastbootAccess = lambda serial: back
inside, said = UltraRescue(), []
app.write_original(types.SimpleNamespace(serial="M1", mode="ssh", rescue=True, access=inside), cfg_ultra,
                   (magisk, "x"), said.append)
check("the Ultra: the original goes back from the rescue system, read back, then the bootloader starts the phone",
      inside.written == {"/dev/disk/by-partlabel/init_boot_a": magisk} and inside.rebooted == ["bootloader"]
      and not back.flashed and back.rebooted == [""] and "M1" not in cfg_ultra["rescue_in"]
      and said[0] == "Writing the original init_boot_a…")
for inside, words in ((UltraRescue(read_back=b"something else"), "reads back differently"), (None, "timeout")):
    cfg_ultra["rescue_in"]["M1"] = {"partition": "init_boot_a", "back_from_rescue": True, "expected": [
        len(magisk), "sha256", "", hashlib.sha256(magisk).hexdigest()]}
    if inside is None:
        inside = UltraRescue()

        class Stuck:
            returncode = None

            def communicate(self, data=None, timeout=0):
                if data is not None:
                    raise subprocess.TimeoutExpired("ssh", timeout)
                self.returncode = -9
                return b"", b""

            def kill(self):
                pass
        inside.writer = lambda path: Stuck()
    try:
        app.write_original(types.SimpleNamespace(serial="M1", mode="ssh", rescue=True, access=inside), cfg_ultra,
                           (magisk, "x"), said.append)
        check(f"the Ultra: {words}, the rescue system stays", False)
    except app.Failed as e:
        check(f"the Ultra: {words}, the rescue system stays", words in str(e) and not inside.rebooted
              and "M1" in cfg_ultra["rescue_in"])
app.fastboot_devices, app.FastbootAccess, app.restore_boot_menu = real_fastboot, real_fastboot_access, real_restore_menu
back = MotoBootloader()
cfg_ultra["rescue_in"]["M1"] = {"partition": "init_boot_a", "expected": [len(magisk), "sha256", "",
                                                                         hashlib.sha256(magisk).hexdigest()]}
app.write_original(types.SimpleNamespace(serial="M1", mode="fastboot", access=back), cfg_ultra, (magisk, "x"),
                   lambda text: None)
check("an original the bootloader refuses goes back from fastbootd, then the phone starts",
      back.flashed == [("init_boot_a", False), ("init_boot_a", True)] and back.rebooted == [""]
      and "M1" not in cfg_ultra["rescue_in"])
back = MotoBootloader()
back.flash = lambda name, path: types.SimpleNamespace(communicate=lambda timeout=0: (b"FAILED (remote: 'no')", b""),
                                                      returncode=1)
cfg_ultra["rescue_in"]["M1"] = {"partition": "init_boot_a", "expected": [len(magisk), "sha256", "",
                                                                         hashlib.sha256(magisk).hexdigest()]}
try:
    app.write_original(types.SimpleNamespace(serial="M1", mode="fastboot", access=back), cfg_ultra, (magisk, "x"),
                       lambda text: None)
    check("the original refused: the rescue system stays remembered", False)
except app.Failed as e:
    check("the original refused: the rescue system stays remembered", "no" in str(e) and "M1" in cfg_ultra["rescue_in"]
          and not os.path.exists(os.path.join(app.cache_dir(), "original.img")))

# Partitions of a Qualcomm phone
check("the modem's file system and Motorola's factory data are device identity",
      all(app.group_of(n) == app.UNIQUE for n in ("modemst1", "modemst2", "fsg_a", "fsc", "persist", "prodpersist",
                                                   "utags", "utagsBackup", "hw", "devinfo")))
check("the boot chain needs a confirmation, devinfo too (it holds the unlock state)",
      all(app.is_critical(n) for n in ("xbl_a", "xbl_config_b", "abl_a", "tz_b", "hyp_a", "keymaster_a",
                                       "devinfo", "uefisecapp_b")) and not app.is_critical("boot_a")
      and not app.is_critical("modem_a"))
check("the partition list skips whole UFS units", "/sys/class/block/$dev/partition" in app.LIST_SCRIPT)

# Motorola firmware: flashfile.xml as in the package for Android 17 (steps shortened)
fw_dir = tmp / "firmware"
fw_dir.mkdir()
files = {"gpt.bin": b"gpt", "bootloader.img": b"bootloader", "boot.img": b"ANDROID!boot",
         "super.img_sparsechunk.0": b"super 0", "super.img_sparsechunk.1": b"super 1"}
for name, content in files.items():
    (fw_dir / name).write_bytes(content)


def flashfile(steps, model="ctwo_g", version="ctwo_g-user 17 A171SUVH.42-20-1 36e2a-a4560 release-keys MW-534M"):
    md5 = {n: hashlib.md5(c).hexdigest() for n, c in files.items()}
    lines = "".join(f'    <step operation="{op}" ' + " ".join(f'{k}="{v}"' for k, v in a.items()) +
                    (f' filename="{a2}" MD5="{md5.get(a2, "0" * 32)}"' if a2 else "") + "/>\n"
                    for op, a, a2 in steps)
    (fw_dir / "flashfile.xml").write_text(
        f'<?xml version="1.0" ?>\n<flashing>\n  <header>\n    <phone_model model="{model}"/>\n'
        f'    <software_version version="{version}"/>\n  </header>\n  <steps interface="AP">\n{lines}  </steps>\n'
        '</flashing>\n')


package_steps = [("getvar", {"var": "max-sparse-size"}, ""), ("oem", {"var": "fb_mode_set"}, ""),
                 ("flash", {"partition": "partition"}, "gpt.bin"), ("flash", {"partition": "bootloader"}, "bootloader.img"),
                 ("flash", {"partition": "boot"}, "boot.img"), ("flash", {"partition": "super"}, "super.img_sparsechunk.0"),
                 ("flash", {"partition": "super"}, "super.img_sparsechunk.1"), ("erase", {"partition": "userdata"}, ""),
                 ("oem", {"var": "fb_mode_clear"}, ""), ("oem", {"var": "config unset cmdl"}, "")]
flashfile(package_steps)
firmware = app.read_flashfile(str(fw_dir))
check("the package: model, Android, steps without getvar", firmware.model == "ctwo_g" and firmware.android == 17
      and len(firmware.steps) == 9 and firmware.steps[0] == ("oem", "", ["fb_mode_set"], "", "")
      and firmware.steps[-1] == ("oem", "", ["config", "unset", "cmdl"], "", "") and firmware.erases_data
      and firmware.size == sum(len(c) for c in files.values()) and "A171SUVH" in firmware.version)
for steps, words in (([("oem", {"var": "unlock 1234"}, "")] + package_steps, "does not run"),
                     ([("flash", {"partition": "boot"}, "../boot.img")], "does not run"),
                     ([("flash", {"partition": "boot"}, "missing.img")], "missing"),
                     ([("format", {"partition": "userdata"}, "")], "does not run"),
                     ([("erase", {"partition": "userdata"}, "")], "writes nothing")):
    flashfile(steps)
    try:
        app.read_flashfile(str(fw_dir))
        check(f"refused: {steps[0][0]} {words}", False)
    except app.Failed as e:
        check(f"refused: {steps[0][0]} {words}", words in str(e))
for model, version, words in (("ctwo_g", "something else", "does not name"), ("../x", None, "does not name")):
    flashfile(package_steps, model, version or "ctwo_g-user 17 X")
    try:
        app.read_flashfile(str(fw_dir))
        check(f"refused: {words}", False)
    except app.Failed as e:
        check(f"refused: {words}", words in str(e))
(fw_dir / "flashfile.xml").write_text("<flashing><header>")
try:
    app.read_flashfile(str(fw_dir))
    check("a broken flashfile.xml", False)
except app.Failed as e:
    check("a broken flashfile.xml", "no Motorola firmware" in str(e))
try:
    app.read_flashfile(str(tmp / "nowhere"))
    check("a folder without it", False)
except app.Failed as e:
    check("a folder without it", "no Motorola firmware" in str(e))
flashfile(package_steps)

check("Android of the phone from the bootloader's fingerprint",
      app.phone_android({"ro.build.fingerprint[1]": "H.61-25-5/7fd1bb", "ro.build.fingerprint[0]": "motorola/ctwo_geuw/ctwo:16/W1UVS36"}) == 16
      and app.phone_android({"ro.build.fingerprint": "motorola/ctwo_geuw/ctwo:17/A"}) == 17
      and app.phone_android({}) is None)
phone = app.FastbootAccess("ZY1")
phone_vars = {"product": "ctwo", "unlocked": "yes", "is-userspace": "no",
              "ro.build.fingerprint[0]": "motorola/ctwo_geuw/ctwo:17/A171SUVH"}
for change, words in (({}, ""), ({"product": "ctwo_plus"}, "is for ctwo_g"), ({"product": ""}, "is for"),
                      ({"unlocked": "no"}, "locked"), ({"is-userspace": "yes"}, "fastbootd"),
                      ({"ro.build.fingerprint[0]": "motorola/ctwo_geuw/ctwo:18/B"}, "Going back is not possible"),
                      ({"ro.build.fingerprint[0]": "garbled"}, "cannot rule out")):
    phone.vars = dict(phone_vars, **change)
    problem = app.firmware_problem(firmware, phone)
    check(f"firmware onto the phone: {words or 'fine'}", (words in problem) if words else problem == "")
phone.vars = dict(phone_vars, **{"ro.build.fingerprint[0]": "motorola/ctwo_geuw/ctwo:16/W1UVS36"})
check("from 16 to 17 is fine", app.firmware_problem(firmware, phone) == "")


class FirmwarePhone(app.FastbootAccess):
    """A bootloader that writes nothing: fastboot is a shell script that answers from a list of steps."""
    def __init__(self, failures):
        super().__init__("ZY1")
        self.failures, self.ran, self.rebooted = failures, [], []

    def load(self):
        self.vars = dict(phone_vars)

    def fb(self, *args):
        self.ran.append(args[0] if args[0] != "flash" else f"flash {args[1]} {os.path.basename(args[2])}")
        text = self.failures.pop(self.ran[-1], None)
        return ["sh", "-c", f"printf '%s\\n' \"$1\"; exit {1 if text else 0}", "sh", text or "OKAY"]

    def reboot(self, target=""):
        self.rebooted.append(target)


fw_phone = FirmwarePhone({})
app.fastboot_devices = lambda: ["ZY1"]
app.run_firmware(app.Job(Quiet()), types.SimpleNamespace(access=fw_phone), firmware)
check("the package in order, then the phone starts", fw_phone.ran == [
    "oem", "flash partition gpt.bin", "flash bootloader bootloader.img", "flash boot boot.img",
    "flash super super.img_sparsechunk.0", "flash super super.img_sparsechunk.1", "erase", "oem", "oem"]
      and fw_phone.rebooted == [""])
fw_phone = FirmwarePhone({"flash super super.img_sparsechunk.0": "ERROR: usb_write failed with status e00002ed\n"
                                                                  "submit_urb(0) failed: No such device"})
app.run_firmware(app.Job(Quiet()), types.SimpleNamespace(access=fw_phone), firmware)
check("dropped off USB in super: once more from the start", fw_phone.ran.count("flash partition gpt.bin") == 2
      and fw_phone.ran[-1] == "oem" and len(fw_phone.ran) == 5 + 9 and fw_phone.rebooted == [""])
for failures, words in (({"flash bootloader bootloader.img": "(bootloader) Preflash validation failed"}, "older"),
                        ({"erase": "FAILED (remote: 'not allowed')"}, "stopped at “erase userdata”"),
                        ({"flash boot boot.img": "No such device", "flash partition gpt.bin": "No such device"},
                         "stopped at “flash boot”")):
    fw_phone = FirmwarePhone(failures)
    try:
        app.run_firmware(app.Job(Quiet()), types.SimpleNamespace(access=fw_phone), firmware)
        check(f"firmware stops: {words}", False)
    except app.Failed as e:
        check(f"firmware stops: {words}", words in str(e) and fw_phone.rebooted == [])
fw_phone = FirmwarePhone({"flash boot boot.img": "No such device"})
app.fastboot_devices = lambda: []
clock[0] = 0.0
try:
    app.run_firmware(app.Job(Quiet()), types.SimpleNamespace(access=fw_phone), firmware)
    check("a phone that does not come back", False)
except app.Failed as e:
    check("a phone that does not come back", "did not come back" in str(e))
app.fastboot_devices = real_devices
(fw_dir / "boot.img").write_bytes(b"ANDROID!changed")
fw_phone = FirmwarePhone({})
try:
    app.run_firmware(app.Job(Quiet()), types.SimpleNamespace(access=fw_phone), firmware)
    check("a changed file stops it before anything is written", False)
except app.Failed as e:
    check("a changed file stops it before anything is written", "boot.img does not match" in str(e) and fw_phone.ran == [])
fw_phone.load = lambda: setattr(fw_phone, "vars", dict(phone_vars, unlocked="no"))
try:
    app.run_firmware(app.Job(Quiet()), types.SimpleNamespace(access=fw_phone), firmware)
    check("locked: nothing written", False)
except app.Failed as e:
    check("locked: nothing written", "Nothing was written" in str(e) and fw_phone.ran == [])

# A USB link that fails: the PC's kernel log names it, and the error then names cable and port
log = {"text": ""}
app.run = lambda cmd, input=None, timeout=30, env=None: (0, log["text"], "") if cmd[0] == "journalctl" else (1, "", "")
log["text"] = "usb 2-1: new SuperSpeed Plus Gen 2x1 USB device\nusb3-port2: disabled by hub (EMI?), re-enabling...\n"
check("interference in the log", app.usb_trouble(0) and app.usb_trouble(0, disconnects=False))
log["text"] = "usb 2-1: USB disconnect, device number 14\n"
check("a disconnect counts only where the app does not restart the phone itself",
      app.usb_trouble(0) and not app.usb_trouble(0, disconnects=False))
log["text"] = ""
check("a quiet log", not app.usb_trouble(0))
app.run = lambda cmd, input=None, timeout=30, env=None: (1, "", "No journal files were opened")
check("a log that cannot be read says nothing", not app.usb_trouble(0))


@app.usb_watched(disconnects=True)
def broken_transfer():
    """Reads."""
    raise app.Failed("Reading abl_b failed: the data is incomplete")


log["text"] = "usb 2-1: USB disconnect, device number 14\n"
app.run = lambda cmd, input=None, timeout=30, env=None: (0, log["text"], "")
try:
    broken_transfer()
except app.Failed as e:
    check("the error names cable and port", str(e).startswith("Reading abl_b") and app.CABLE_HINT in str(e)
          and broken_transfer.__name__ == "broken_transfer" and broken_transfer.__doc__ == "Reads.")
log["text"] = ""
try:
    broken_transfer()
except app.Failed as e:
    check("without trouble in the log it stays as it is", str(e) == "Reading abl_b failed: the data is incomplete")
app.run = real_run
app.time.sleep, app.time.monotonic = real_sleep, real_monotonic

# The Ultra's pages, on the display of their own (see the way back above)
if app.Gdk.Display.get_default() is not None and os.environ.get("GDK_BACKEND") == "broadway":
    real_thread, app.in_thread = app.in_thread, sync
    # The Motorola in its bootloader: the unlock data, Motorola's website and the code; unlocked, its firmware
    class MotoAccess(app.FastbootAccess):
        def __init__(self, unlocked):
            super().__init__("ZY1")
            self.vars = {"product": "ctwo", "unlocked": unlocked, "is-userspace": "no"}

        def oem(self, *args, timeout=30):
            return 0, unlock_out

    moto_win = types.SimpleNamespace(config={"backup_dir": str(store)}, scanner=scanner, nav=nav)
    locked = app.Device("fastboot:ZY1", "fastboot", MotoAccess("no"), {"codename": "ctwo", "serial": "ZY1"})
    moto_page = app.RescuePage(moto_win, locked)
    shown = texts(moto_page)
    check("a locked Ultra: the unlock data, Motorola's website, the code; no firmware yet",
          {"Unlock data", data, "Open Motorola's website", "Code from Motorola's mail"} <= shown
          and "Motorola firmware" not in shown and not any("Volume down and confirm with Power" in t for t in shown)
          and locked.key not in scanner.busy)
    unlock_button = find(moto_page, app.Adw.ButtonRow, "Unlock bootloader…")
    check("unlocking waits for the code", not unlock_button.get_sensitive())
    moto_page.unlock_code.set_text(" ABCD1234EFGH5678IJKL")
    check("with a code it can start", unlock_button.get_sensitive())
    moto_page.unlock_code.set_text("ABCD")
    check("not with half of it", not unlock_button.get_sensitive())
    shown = texts(app.RescuePage(moto_win, app.Device("fastboot:ZY1", "fastboot", MotoAccess("yes"),
                                                      {"codename": "ctwo", "serial": "ZY1", "slot": "a"})))
    check("an unlocked Ultra: its firmware, the rescue system in init_boot_a, nothing to unlock",
          {"Motorola firmware", "Choose firmware folder…", "Start rescue system"} <= shown
          and any("read from the running system" in t and "init_boot_a" in t for t in shown)
          and not any("update server" in t for t in shown)
          and app.NO_MEMORY_RESCUE not in shown and "Unlock data" not in shown)
    # The guided installation and the phone's page: the Ultra by its name, the way to what works for it
    in_android = app.Device("adb:ultra", "adb", WayBackAccess(), {"serial": "ZY1", "model": "motorola edge 50 ultra",
                                                                  "codename": "ctwo", "verified_boot": "orange"})
    shown = texts(app.InstallPage(win, in_android))
    check("the installation names the Ultra and leads to Advanced, no Plinius words",
          {"Motorola Edge 50 Ultra", "Advanced…"} <= shown and "This is not a Volla Phone Plinius" not in shown
          and any("cannot be installed on this phone yet" in t for t in shown))
    pages.clear()
    find(app.InstallPage(win, in_android), app.Adw.ButtonRow, "Advanced…").emit("activated")
    check("its button opens the phone's page", isinstance(pages.pop(), app.PhonePage))
    shown = texts(app.PhonePage(win, in_android))
    check("the phone's page: the Ultra, its unlocked bootloader, the way to unlocking and firmware",
          {"Motorola Edge 50 Ultra", "The bootloader is unlocked", "Rescue system and bootloader"} <= shown
          and "This is not a Volla Phone Plinius" not in shown
          and any("Motorola firmware" in t for t in shown))
    flx = app.Device("adb:flx", "adb", WayBackAccess(), {"serial": "F1", "compatible": "furilabs,flx1"})
    check("another phone keeps the old words", "This is not a Volla Phone Plinius" in texts(app.InstallPage(win, flx)))
    app.in_thread = real_thread
else:
    print("  skipped: the pages of the Ultra (no gtk4-broadwayd)")


print("All guide checks passed")
