# PocketArch Installer

A GTK4/libadwaita app for the PC that installs PocketArch on a Volla Phone Plinius in one go: onto the
memory card next to Volla OS, or instead of Volla OS, and leads back to Volla OS or Ubuntu Touch. Under **Advanced** it detects a phone connected
over USB-C, backs up its partitions and flashes them, unlocks its bootloader and starts a rescue system on it. It supports the Volla Phone Plinius (Plus) and the FuriLabs FLX1/FLX1s, and under **Advanced** the
Motorola Edge 50 Ultra (see below); other phones with GPT partition names are handled as "unknown phone".

fastboot cannot read partitions, so the app can boot a small **rescue system** on the phone. It
reaches the phone over the USB network and mounts nothing, which makes a backup consistent and lets
`super`, `userdata` and the device data be restored as well. The bootloader puts the phone's vendor
ramdisk in front of it, and that may bring a system of its own (the Halium initramfs: `/bin/mount` and more,
linked against an older glibc, and an `/etc/ld.so.cache` pointing there). So the rescue ramdisk carries every
busybox applet as a link and an `ld.so.cache` of its own (`rescue/mkrescue.sh`), which replace them when the
kernel unpacks it.

> Writing partitions can leave a phone unable to start. Device data such as the IMEI and MAC
> addresses is in the backups: keep them private, and restore them only to the same phone. The app
> checks this, but the risk stays yours.

## Installing PocketArch

The app goes in four steps, shown as a bar at the top: **Connect, Check, Download, Install**. One button
per step; what is not needed right away is folded away. The download starts only on a click, which can
come while the phone is checked: the bar shows its progress under its step, and ticks it when it is done
before the check.

1. **Connect:** the start page asks for the cable and nothing else; how to turn on the developer options,
   "OEM unlocking" and "USB debugging" is folded under it. Meanwhile the app looks up the newest image from
   `https://dl.pocketarch.eu/images/latest.json` (name, https link on the same server, size, SHA-256), shown
   from step 2 on. A phone that turns up opens step 2 by itself. Connected phones are listed with what to do
   (a phone in the USB network whose system needs a login says so, with the button; a phone with PocketArch
   comes with the steps to its bootloader, where the app starts its rescue system). The phones known from
   earlier that are not connected are under **Earlier phones and backups…** in the menu.
2. **Check:** what is known about the phone so far (model, bootloader; the memory card is read only later),
   then one click, **Continue to the installation** once both are known. The app goes on by itself while the
   phone restarts: into the bootloader, unlocking it if it is still locked (this erases the phone's data and
   waits for a click on **Unlock and erase…** in the app; the phone then asks once more: Volume down moves
   through its menu, Power selects), into the rescue system, which reads the memory card. If
   "OEM unlocking" is still off, the app restarts the phone into Volla OS, shows the two taps there, and
   after "Continue" takes it back to the bootloader.
3. **Download:** into `~/.local/share/pocketarch-installer/images`, only when **Download** is clicked; **Choose an
   image file…** takes one from this computer instead. An image downloaded before is only checked. **Pause** keeps what came so far as `.part`, and **Resume** goes
   on from there, as does a download that stopped by itself or with the app; a damaged one is deleted.
   Starting, pausing, resuming and choosing a file also work during step 2, below what the page shows there. The folder keeps two images, the new one and the one before it; older ones and unfinished
   downloads of them leave. If nothing is published, an image file is chosen instead. The step shows only if
   the phone is ready before the image, and goes on by itself once the image is checked.
4. **Install:** first the question where PocketArch should go, with nothing chosen: **on the memory card**
   (recommended, the system inside the phone stays) or **inside the phone** (instead of that system). The
   button waits for the answer. The texts name what is inside the phone: in the rescue system the app looks
   into `userdata`, mounted read-only (`PHONE_SYSTEM_SCRIPT`), because `vbmeta` says Volla OS whatever was
   installed later: a `rootfs.img` is a Linux system, named by its `os-release` (a system this app installed
   is also known by its boot partition), `user-data`/`system-data` are Ubuntu Touch, Android's folders are
   Volla OS as `vbmeta` names it, anything else is "the current system". Below it the image and the language, with **Change** for another image file or language. Inside
   the phone, the page first asks for a backup of Volla OS on this computer, as the way back: one status, one
   button, and a page with only the storage location and the size. Which partitions that is (the boot
   partitions of the slot, `userdata` unless unlocking just erased it, `init_boot` with its original) is said
   on the Advanced pages only. With PocketArch inside already, no backup is asked for: one of PocketArch is no way
   back to Volla OS, and the switch "I have copied what I still need" is enough. Where it
   goes on the card is chosen by the app, the safest way first, and said without partition numbers:
   - **A card with a boot menu** (set up by the Volla Boot Manager or by this app): unused partitions, or
     free space for a new place, both shown as "into the free space", where nothing is lost. If neither is
     there, nothing is chosen: the user picks which system PocketArch replaces (naming the personal files of
     other systems that are lost with it), with one more confirmation. A card that holds a boot menu or
     systems is never set up anew here; that is left to the Advanced pages.
   - **A card without a boot menu**, as it comes from the shop: set up the way the Volla Boot Manager does it
     (`Android-Boot-Manager/App`, `DroidBootFlow.kt`), so all of it is erased: a new GPT, `abm_settings`
     (type 8301, a 41st of the card, 512 MiB to 4 GiB) with `db/db.conf` (`timeout 5`) and
     `db/entries/real.conf` for Volla OS, a system partition of up to 40 GiB (an empty one of 64 MiB for a
     system on its data partition, see below) and the rest for data.

   Images that ask for the PIN at their first start need nothing more. For older ones the page asks for a
   **PIN** for the lock screen, 4 to 12 digits. Only its SHA-512 crypt hash goes to the phone, into
   `/etc/shadow` of the system that was just written, for the user `plinius`. Images without `-P` have that
   password locked, and nobody would get past the lock screen.

   Inside the phone with a card in it, the card's entry for the phone's own storage becomes the one the menu
   starts by itself (`db/last_index`, see below), before the slot changes. At the end the phone waits: inside
   the phone in the rescue system, on the card in the bootloader once the original `init_boot` is back.
   **Done** on the last page restarts it (`restart_phone`), then the start page shows.

On the card PocketArch starts with its own kernel and ramdisk from `/usr/share/plinius-boot` in the image, copied
to `abm_settings/plinius/`, never with the kernel of another system. The entry is called **Arch Linux**, or
**Arch Linux (SD)** (then with a number) when another entry of the menu has that name. An image with
plinius-crypt gets the request `fresh` and the language of the prompt on its new data partition, as inside
the phone: the ramdisk asks once at the first start whether to encrypt it. If its kernel package also looks
after a system that names only its data partition (`usr/lib/plinius/kernel/card-data-system`), the system
goes there as `rootfs.img` with the Android image beside it, as inside the phone, so that the encryption
covers the whole system and not only the personal files; the entry names only `datapart=`, and the system
partition of the place stays empty and keeps only 64 MiB, which keeps the pair for `xpart`: on a new place
from the start, and on a free or replaced place whose two partitions lie next to each other the rest of the
system partition goes to the data partition before anything is written (`fit_place`). Its entry is
written last, then `db/last_index`, so that the menu starts PocketArch by itself. The bootloader counts the entries the way lwext4
goes through the directory as stored, and Linux lists a directory with a hash index in another order, so the
app reads the directory from the partition itself (`entry_order`). Then the original `init_boot` goes back and
the phone starts. Instead of Volla OS it is the way described under 7. below.

Which `init_boot` is the original depends on what is inside the phone (`expected_original`): `vbmeta` keeps
describing Volla OS whatever was installed later, so its checksum only counts for Android. For anything else
the app takes the `init_boot` it saw itself: read from the running system before it restarted that into the
bootloader (`remember_init_boot`, kept with `running-system` in its name), or the one it wrote when it put
PocketArch inside the phone, whichever is newer. Kernel updates change `boot`, so that is no sign of whose
system it is. PocketArch packs its ramdisk at its first start: all of it as one zstd archive in `vendor_boot`,
and in `init_boot`, behind the header of UT's `init_boot`, an empty cpio archive. So the `init_boot` the app
installed is no longer the one inside the phone. The rescue system leaves `vendor_boot` alone; when its ramdisk
begins with a zstd archive, the original is that header with the empty archive (`packed_expected`), built from
the `init_boot` the app kept of PocketArch. If the app never saw the `init_boot` of the system inside, the
rescue system stays, and the right one is written back from a file under Advanced.

**Restore the previous start:** while the rescue system sits in `init_boot`, the installation page has a button
that leaves it without installing (`restore_start`): it writes the original back as above, and, in the rescue
system, sets the boot menu as it was. Writing the rescue system keeps what the menu started by itself until then
(`rescue_in` → `menu_before`, from `boot_menu`); an installation that sets the menu meanwhile takes its place.
Leaving sets that entry again if it is a system. If that is not known (or it is gone, or it started a rescue
system itself), the entry the menu starts now stays if it is a system; otherwise it becomes the entry for the
phone's own storage, whose original goes back (`restore_boot_menu`). Every way
out of the rescue system through `write_original` does this, and writes nothing when the menu already starts that
entry.

The rescue system goes into the phone's own `init_boot`, so with a card in the phone only the boot menu's entry
for the phone's own storage starts it. No fastboot command of the bootloader chooses an entry, and the card
cannot be written from the bootloader, so the app cannot choose for the user. What it can do: every time it
reads the card in the rescue system it also reads `db/last_index` and the order of the entries
(`card_default_entry`) and keeps per phone whether there is a boot menu, whether it starts the phone's own
storage by itself and which entry it starts (`remember_boot_menu`, config `boot_menu`; kept up to date when an
installation sets `db/last_index`). On the way into the rescue system the page then says nothing about a menu when there is none,
that the phone starts the rescue system by itself when the menu does, and otherwise the one entry to choose
(`boot_menu_text`); while it does not know yet whether a menu comes, it names the entry only for the case that
the menu shows.

Not tried on a real phone yet: setting up a card from the shop, which only the bootloader of a Plinius can
confirm; installing into free space; the whole way through in one go.

## Back to Volla OS or Ubuntu Touch

The way back is a backup, and every backup goes back to where it was made: Volla OS only inside the phone,
Ubuntu Touch inside the phone or on the memory card. So there is nothing to choose but the backup.
**Back to Volla OS or Ubuntu Touch** shows on the page of the first step of the installation, and in its menu,
only when this computer holds such a backup of the connected phone (`return_backups`: signed manifest, same
serial number, complete). It lists one row per backup: the system, where it goes back to and the date.

- **Volla OS inside the phone:** a backup with `boot`, `vendor_boot` and `init_boot` of one slot whose systems
  name Android. In the rescue system its `init_boot` must match the checksum the phone's `vbmeta` has for it now
  (`volla_way_back`), so a backup of PocketArch itself never counts.
- **Ubuntu Touch inside the phone:** a backup made in the rescue system while Ubuntu Touch was inside (the
  manifest keeps what was inside, `"inside"`); its own `init_boot` counts by the checksum in the backup
  (`ubuntu_way_back`).
- **Ubuntu Touch on the memory card:** a backup holding the card's boot entries (`abm_settings`) and its
  partitions, listed as `card-p<number>` (`LIST_SCRIPT`), with Ubuntu Touch on one of them (`card_entries`).

The next page follows the phone the same way as changing systems: into the bootloader, then the rescue system.
It shows the date and the partitions with their sizes, and whether `userdata` is missing (erased when the
bootloader was unlocked); a switch "I have copied what I still need" and one more confirmation come before
anything is written. Inside the phone, `run_return_volla` writes `boot`, `vendor_boot` and `userdata` with the
restore of the Backups tab, checked before and after, while the phone still starts the rescue system; then it
forgets the system it had installed there and writes the `init_boot` of the backup as the original in place of
the rescue system, in the bootloader, formatting `userdata` first if the backup has none. On the card
(`CardRestorePage`) the card's partitions go back the same way, and then the phone leaves the rescue system.
Only the part in the rescue system has run in a virtual machine so far.

## Advanced: systems, boot menu and backups

**Advanced…** in the menu of the installation page leads to the phone's page from before. It leads through
the work step by step, in all its languages:

1. **Tools:** at every start it runs adb, fastboot, ssh, ssh-keygen and ip. What is missing or broken is
   listed with the command that provides it on Arch, Debian and Fedora and their relatives.
2. **Phone:** the start page lists the connected phone, its menu the phones known from earlier backups. A phone that
   is connected opens its page by itself. It has three tabs, **Systems**, **Boot menu** and **Backups**.
   Systems checks that this is a Plinius with an unlocked bootloader, and if not, it says how to unlock it;
   below are the ways to change systems and to the rescue system.
3. **Boot menu:** this tab lists the entries of the phone's boot menu in their order. Each one leads to the
   system it starts, its partitions with their use, its boot entry as the bootloader reads it, and how the
   memory card is divided, drawn as a bar with the entry's partitions standing out.
4. **Changing systems:** a page of its own leads into the bootloader and starts the rescue system, then
   shows the systems. It is a separate step, because only the rescue system can see all of it.
5. **On the memory card:** install a system from an image file on the place of another one, move a system to
   another place, or let two systems swap places. Several systems need a memory card, because the bootloader
   reads its boot menu from there. Volla OS stays on its two slots.
6. **Making room:** a partition that uses little of its space can become smaller, and the room can hold a new
   place. As an experiment, places can also be made in the phone's own storage. That takes room from `userdata`
   and erases all data of Volla OS. The partition table is saved first and can be put back from the app.
7. **On the phone itself:** a system from an image file can replace Volla OS. It then starts without a memory
   card, from much faster storage. All data of Volla OS is erased; the way back is a backup or the Volla OS package.
   The bootloader and the partition table stay as they are. So far this has only run in a virtual machine.

Before anything is overwritten, the app says what is lost, and that includes what it can tell about other
systems: for example a system that keeps its `/home` on the data of another one, because systemd mounts the
first partition of the type "Linux /home" by itself. It keeps a copy of what it overwrites on the PC if you
want, checks everything it writes, and changes the boot entry last, so that a stop in between leaves the menu
as it was. A swap that stops goes on where it stopped.

**Backups** shows only the backups of this phone, newest first, and the storage location. "Create backup…"
leads to the list of all partitions, where you choose what to save. Starting the rescue system, unlocking the
bootloader and writing an original back are on Systems, under "Rescue system and bootloader".

## Motorola Edge 50 Ultra

The Edge 50 Ultra (`ctwo`) is known under **Advanced**; the installation of PocketArch itself is not there yet.
The installation page names the phone and leads there, its Systems tab to "Rescue system and bootloader".
What its page does, as the phone behaved:

- **Unlocking:** its bootloader takes a code from Motorola. The page reads the unlock data from the
  bootloader (`fastboot oem get_unlock_data`, the lines joined) to copy, opens Motorola's website (its button
  may do nothing outside Google Chrome or Chromium), and takes the code from Motorola's mail for
  `fastboot oem unlock`. The phone asks once more and erases itself. Its bootloader knows no `unlocked`
  variable; the app reads `securestate` (`flashing_unlocked`, `oem_locked`).
- **Restoring:** its bootloader lists no partition sizes in `getvar all`; the app asks for those of the
  backup's partitions one by one. It refuses a boot partition that differs from its build ("Preflash
  validation failed"); the app then restarts it into fastbootd and writes from there.
- **Firmware:** an unpacked Motorola package (the folder with `flashfile.xml`) is written step by step as the
  factory does, after every file's MD5 matches. Only the steps such packages hold are run, never an older
  Android than the phone has (its boot chain refuses that), and if the phone drops off USB in between, the
  whole list runs once more from the start.
- **Backups** come from Android with root (Magisk) or from the rescue system. `fastboot boot` on this phone
  starts the kernel sent along with the ramdisk of its own `init_boot`, so the rescue system cannot run from
  memory: as on the Plinius Plus it goes into `init_boot` of the active slot. fastbootd starts with that
  ramdisk as well, so while the rescue system is there only the rescue system itself can write the original
  back: it does, reads it back, and the phone restarts through the bootloader. Before restarting Android with
  root into the bootloader the app reads its `init_boot` (with Magisk not the one `vbmeta` names) and writes
  exactly that back. The partition list leaves out the whole UFS units that Qualcomm lists by name (`sda` …
  `sdf`, one of them with `userdata`).

If the PC's kernel log shows the USB link failing during a backup, restore or firmware (a port shut down for
interference, "EMI"), the error names the cable and the port as the likely cause.

## Access paths

All of them work over USB only. The app shows the one that can read if a phone appears several times.

| State of the phone | Detected through | Back up | Restore |
|---|---|---|---|
| Linux (Ubuntu Touch, FuriOS, Droidian, Arch) | USB network `10.15.19.82`, SSH | yes (sudo) | yes, partitions not in use |
| Android / Volla OS | adb | with root only | with root only |
| Bootloader / fastbootd | fastboot | no | with an unlocked bootloader; can start the rescue system |
| Rescue system | USB network, SSH with the app's own key | everything | everything except preloader and GPT |
| MediaTek download mode | USB IDs | no | no |

A backup is a folder with `manifest.json` and one `<name>.img.zst` per partition. The SHA-256 checksum
covers the raw data and is compared before and after restoring.

## Renamed from `plinius-backup`

Up to version 0.7 the project was called `plinius-backup`. On its first start the app moves
`~/.config/plinius-backup` and `~/.local/share/plinius-backup` to the new name, and existing backups
keep working.

## Installing

All ways install the same app, and they share your keys, original images and backups. Use one of them.
Translations: de, es, fr, it, nl, pl, pt, ru.

### Flatpak

Brings everything along, including adb, fastboot and the rescue system. It is available for x86_64 and
aarch64 (64-bit ARM, such as a Raspberry Pi 5), from a signed Flatpak repository. Add Flathub, which
provides the GNOME 51 runtime, and the repository, then install the app:

```sh
flatpak remote-add --user --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo
flatpak remote-add --user --if-not-exists pocketarch-installer https://misc-de.github.io/pocketarch-installer/eu.pocketarch.Installer.flatpakrepo
flatpak install --user pocketarch-installer eu.pocketarch.Installer
flatpak run eu.pocketarch.Installer
```

The runtime is about 430 MB to download and 1.1 GB installed, unless you already have it. Updates come with
`flatpak update`. To remove the app, run `flatpak uninstall eu.pocketarch.Installer`, and
`flatpak uninstall --unused` for a runtime nothing else needs.

Each release also carries the app as a single file per architecture, `eu.pocketarch.Installer-x86_64.flatpak` and
`eu.pocketarch.Installer-aarch64.flatpak`, for `flatpak install --user eu.pocketarch.Installer-<arch>.flatpak`; that one is
not updated by `flatpak update`. If you installed it that way,
`flatpak install --user --reinstall pocketarch-installer eu.pocketarch.Installer` moves it over to the repository.

Until 0.43 the app was called Plinius Boot (`org.plinius.Boot`). Its Flatpak is a different app for
Flatpak: remove it with `flatpak uninstall org.plinius.Boot` and, if you added it, its repository with
`flatpak remote-delete plinius-boot`.

The sandbox is wide open by necessity: the app gets all devices (USB, for adb and fastboot), the
network (the phone's USB network, update packages) and your home folder (backups, keys, originals).
On the host, access to phones still depends on udev rules (Arch/Manjaro: package `android-udev`).

### Without Flatpak, from the archive

Every release also has `pocketarch-installer.tar.gz` and `pocketarch-installer.zip`, the same content in both: the app
with its rescue system, about 12 MB. Unpack one and start the app right in its folder, nothing is
installed then; or install it for your user, into `~/.local` with a menu entry:

```sh
curl -LO https://github.com/misc-de/pocketarch-installer/releases/latest/download/pocketarch-installer.tar.gz
tar -xzf pocketarch-installer.tar.gz
cd pocketarch-installer-*/
./pocketarch-installer     # starts it from here
./install.sh       # or installs it for your user, without root; the folder can go afterwards
```

The programs come from your system, `./install.sh` names whatever is missing, with its package:

| | Arch, Manjaro | Debian 13, Ubuntu 25.04 or later | Fedora 41 or later |
|---|---|---|---|
| Python 3.13 or later with GTK 4 and libadwaita 1.6 or later | `python-gobject gtk4 libadwaita` | `python3-gi gir1.2-adw-1` | `python3-gobject libadwaita` |
| zstd for Python, needed before Python 3.14 | (in Python 3.14) | `python3-zstandard` | `python3-zstandard` |
| ssh, adb, fastboot, ip, msgfmt | `openssh android-tools iproute2 gettext` | `openssh-client adb fastboot iproute2 gettext` | `openssh-clients android-tools iproute gettext` |
| USB access to phones (udev rules) | `android-udev` | `android-sdk-platform-tools-common` | see below |

Whether the phone is allowed through USB shows `adb devices` while it is connected: it must list the
phone without "no permissions". Ubuntu 24.04 has libadwaita 1.5, which is too old; the Flatpak works there. Instead of
python-zstandard the app also takes `backports.zstd`, which is the same as zstd in Python 3.14.

To update, unpack the new archive and run `./install.sh` again. `./uninstall.sh`, from the folder or
from `~/.local/share/pocketarch-installer`, removes the installation.

### For your user, from the repository

The same `install.sh` works in a clone of the repository, which has no rescue system in it:

```sh
./install.sh                  # into ~/.local; run it again to update
./install.sh --build-rescue   # builds the rescue system first
./uninstall.sh                # also works from share/pocketarch-installer in the prefix
```

`PREFIX=/some/dir` chooses another place. The repository can be deleted after installing.

### Arch package, or from the source tree

```sh
makepkg -si        # system-wide, needs the rescue ramdisk built first
./pocketarch-installer     # without installing, compiles the translations in po/ by itself
```

### What removing leaves behind

Your backups, `~/.config/pocketarch-installer` (the keys) and `~/.local/share/pocketarch-installer` (the original
images) always stay, and no uninstaller has an option to delete them. A phone may not start again
without its original, and a rescue system on a phone only lets in the key that made it. Delete them
by hand if you are sure. `uninstall.sh` refuses to run while the app is open.
At its first start the app moves these two folders over from its former names (`plinius-boot`, before
that `plinius-backup`), unless they already exist under the new one.

## Building the rescue system

The ramdisk is not in the repository, the Flatpak and the archives contain it. Without it, everything but the rescue system works. Building
needs no root, only user namespaces with subordinate IDs (`/etc/subuid`) and
`qemu-user-static-binfmt`, plus `curl`, `bsdtar`, `gpg` and `lz4`.

```sh
tools/chroot-init.sh    # aarch64 build chroot in build/, verified against the Arch Linux ARM key
rescue/mkrescue.sh      # build/rescue/plinius-rescue-aarch64.cpio.lz4, where the app looks for it
rescue/test-rescue.sh   # boots it in QEMU and tests it, needs qemu-system-aarch64, sfdisk and cryptsetup
```

`BUILD=/some/dir` puts the chroot and all build output elsewhere.

`mkrescue.sh` also builds `build/rescue/plinius-rescue-tools-aarch64.tar.gz` with `cryptsetup` and
`dmsetup`, for opening and checking an encrypted data partition in the rescue system. They do not fit
into its ramdisk: the bootloader of the Plinius loads at most 22,020,096 bytes of ramdisk, vendor
ramdisk included. The app unpacks the archive into the rescue system whenever it logs in there; the
rescue system runs from RAM, so it is gone after the next start. Without the app:

```sh
ssh -i ~/.config/pocketarch-installer/rescue_ed25519 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null \
	root@10.15.19.82 'tar -xzf - -C /' < build/rescue/plinius-rescue-tools-aarch64.tar.gz
```

Then, for example, `cryptsetup open /dev/disk/by-partlabel/userdata data` (in a terminal of its own with
`ssh -t`, for the passphrase), `e2fsck -f /dev/mapper/data` and `cryptsetup close data`.

## Building the Flatpak

Every version gets a Flatpak. It needs `flatpak-builder`, the rescue ramdisk from above, and for its
first build some time, since protobuf and android-tools are built from source. aarch64 is built under
qemu-user (`qemu-user-static-binfmt`) and is much slower.

```sh
tools/flatpak.sh                 # build/flatpak/eu.pocketarch.Installer-<arch>.flatpak, x86_64 and aarch64
tools/flatpak.sh --arch x86_64   # only this architecture
tools/flatpak.sh --remote HOST   # the other architecture on HOST over SSH, e.g. natively on an aarch64 phone
tools/flatpak.sh --release       # both, and publishes them as the release of the current version,
                                 # and signed in the Flatpak repository on GitHub Pages
tools/archive.sh                 # build/release/pocketarch-installer.tar.gz and .zip, for use without Flatpak
```

The repository is signed with a key of its own in `~/.local/share/pocketarch-installer-flatpak`; its public half is
`eu.pocketarch.Installer.gpg` and the `GPGKey` of `eu.pocketarch.Installer.flatpakrepo`, and `tools/flatpak.sh` refuses a
release when they differ. The signed repository is kept in `build/flatpak/public`, and `tools/pages.sh`
puts it into the branch `gh-pages`.

A release also carries the two archives of `tools/archive.sh`: the committed app with the rescue ramdisk
and its tools in `build/rescue/`, where the app and `install.sh` look for them.

## Testing

```sh
tests/test-install.sh   # installer and uninstaller, in throw-away folders
tests/test-guide.py     # the logic of the guided flow, the installation and the way back, without a phone
rescue/test-rescue.sh   # the rescue system, in QEMU
rescue/test-systems.sh  # installing, moving and swapping, setting up a card and the PIN, the way back to Volla OS, in QEMU with an emulated SD card
```

`tests/test-guide.py` builds the pages of the way back on a display of its own when `gtk4-broadwayd` (part of
GTK 4) is installed, and never shows them; without it those checks are skipped. `tests/test-install.sh` also
builds both archives and runs the app from them. The zstd fallback for Python
before 3.14 is tested by `tests/test-guide.py` when python-zstandard is installed; run it with Python 3.13 to
test the whole app on top of it.

## Repository layout

| Path | Contents |
|---|---|
| `pocketarch-installer` | the app, a single Python file |
| `eu.pocketarch.Installer.desktop`, `eu.pocketarch.Installer.svg` | the desktop entry and the icon |
| `po/` | translations |
| `rescue/` | the rescue system: `mkrescue.sh`, `/init` (`rescue-init`), `plinius-splash.c`, `plinius-reboot.c`, and the QEMU test |
| `tools/` | build chroot, shared script helpers, the Flatpak build and its repository on GitHub Pages, the archives |
| `install.sh`, `uninstall.sh` | per-user installation |
| `eu.pocketarch.Installer.yaml`, `eu.pocketarch.Installer.metainfo.xml` | Flatpak manifest and app metadata |
| `eu.pocketarch.Installer.flatpakrepo`, `eu.pocketarch.Installer.gpg` | the Flatpak repository and its public signing key |
| `PKGBUILD` | Arch package of this working tree |
| `tests/` | tests of the installer and the guided flow |

## License

The app and everything in this repository: MIT, see [LICENSE](LICENSE).

The Flatpak also contains android-tools (Apache-2.0 and others; adb, fastboot and their helpers) and
`ip` from iproute2 (GPL-2.0-or-later), and it runs on the GNOME runtime.

The rescue ramdisk, once built, also contains these Arch Linux ARM packages under their own licenses:

| Package | License |
|---|---|
| busybox | GPL-2.0-only |
| dropbear | MIT |
| e2fsprogs | GPL, LGPL, MIT |
| gptfdisk | GPL-2.0 |
| terminus-font (`ter-v16b`) | OFL |
| glibc | GPL-2.0-or-later, LGPL-2.1-or-later |
| libxcrypt | LGPL |
| zlib | Zlib |
| util-linux-libs (libblkid, libuuid) | several, see the package |
| popt | MIT-style (custom) |
| gcc-libs (libgcc_s, libstdc++) | GPL-3.0-or-later WITH GCC-exception-3.1 |

The tools archive (`plinius-rescue-tools-aarch64.tar.gz`) contains glibc, zlib, util-linux-libs and popt as
above, and:

| Package | License |
|---|---|
| cryptsetup | GPL-2.0-or-later, LGPL-2.1-or-later |
| device-mapper (dmsetup, libdevmapper) | GPL-2.0-only, LGPL-2.1-only |
| openssl (libcrypto) | Apache-2.0 |
| json-c | MIT |
| brotli | MIT |
| zstd | BSD-3-Clause or GPL-2.0-only |
