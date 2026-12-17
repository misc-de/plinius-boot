#!/bin/bash
# Builds the Flatpak for x86_64 and aarch64, and offers it as a release on GitHub. Every version of the
# app gets one.
#
#   tools/flatpak.sh                  builds build/flatpak/eu.pocketarch.Installer-<arch>.flatpak for both
#   tools/flatpak.sh --arch x86_64    only this architecture
#   tools/flatpak.sh --release        also publishes them as the release of the current version, together
#                                     with the archives of tools/archive.sh (for use without Flatpak), and
#                                     in the signed Flatpak repository on GitHub Pages (tools/pages.sh);
#                                     refuses unless everything is committed and pushed
#
# The repository is signed with the key in ~/.local/share/pocketarch-installer-flatpak (POCKETARCH_FLATPAK_GPGHOME),
# whose public half is eu.pocketarch.Installer.gpg and the GPGKey of eu.pocketarch.Installer.flatpakrepo.
#
# The first build takes a while (protobuf and android-tools from source), later ones reuse them. aarch64
# runs under qemu-user (package qemu-user-static-binfmt) and is much slower. The rescue ramdisk goes into
# the Flatpak, so it must be built first (rescue/mkrescue.sh).
set -euo pipefail

root=$(cd "$(dirname "$0")/.." && pwd)
cd "$root"

id=eu.pocketarch.Installer
out=build/flatpak
arches=(x86_64 aarch64)

die() { echo "Error: $*" >&2; exit 1; }
msg() { echo "==> $*" >&2; }

release=
while (($#)); do
	case $1 in
		--release) release=1 ;;
		--arch)
			[[ ${2:-} == x86_64 || ${2:-} == aarch64 ]] || die "--arch takes x86_64 or aarch64"
			arches=("$2")
			shift
			;;
		-h|--help) sed -n '2,17p' "$0" | sed 's/^# \?//'; exit 0 ;;
		*) die "unknown option $1, see --help" ;;
	esac
	shift
done

version=$(sed -n 's/^VERSION = "\(.*\)"$/\1/p' pocketarch-installer)
[[ -n $version ]] || die "no VERSION in the app"
# One version everywhere, or the release would contradict itself
[[ $(sed -n 's/^pkgver=//p' PKGBUILD) == "$version" ]] || die "PKGBUILD has another version than the app ($version)"
grep -q "<release version=\"$version\"" "$id.metainfo.xml" || die "no release $version in $id.metainfo.xml"

[[ -f build/rescue/plinius-rescue-aarch64.cpio.lz4 ]] ||
	die "no rescue ramdisk, run tools/chroot-init.sh and rescue/mkrescue.sh first"
[[ -f build/rescue/plinius-rescue-tools-aarch64.tar.gz ]] ||
	die "no rescue tools archive, run rescue/mkrescue.sh again"

for arch in "${arches[@]}"; do
	[[ $arch == "$(flatpak --default-arch)" ]] || [[ -r /proc/sys/fs/binfmt_misc/qemu-$arch ]] ||
		die "building for $arch here needs qemu-$arch binfmt (package qemu-user-static-binfmt)"
done

gpghome=${POCKETARCH_FLATPAK_GPGHOME:-$HOME/.local/share/pocketarch-installer-flatpak}
if [[ -n $release ]]; then
	key=$(gpg --homedir "$gpghome" --list-secret-keys --with-colons 2>/dev/null | awk -F: '/^fpr/{print $10; exit}')
	[[ -n $key ]] || die "no signing key in $gpghome"
	# The key that signs must be the one users trust
	[[ $(gpg --homedir "$gpghome" --export "$key" | base64 -w0) == "$(sed -n 's/^GPGKey=//p' "$id.flatpakrepo")" ]] ||
		die "the key in $gpghome is not the GPGKey of $id.flatpakrepo"
	cmp -s <(gpg --homedir "$gpghome" --export "$key") "$id.gpg" || die "the key in $gpghome is not $id.gpg"
	[[ -z $(git status --porcelain) ]] || die "uncommitted changes, a release must match its commit"
	git fetch -q origin
	[[ $(git rev-parse HEAD) == "$(git rev-parse origin/main)" ]] || die "HEAD is not what is on origin/main"
fi

mkdir -p "$out"
bundles=()
for arch in "${arches[@]}"; do
	msg "Building $id $version for $arch"
	flatpak-builder --force-clean --user --install-deps-from=flathub --disable-updates --arch="$arch" \
		--state-dir="$out/state" --repo="$out/repo" "$out/app-$arch" "$id.yaml"
	bundle=$out/$id-$arch.flatpak
	msg "Packing $bundle"
	flatpak build-bundle --arch="$arch" --runtime-repo=https://dl.flathub.org/repo/flathub.flatpakrepo \
		"$out/repo" "$bundle" "$id"
	msg "Done: $bundle ($(du -h "$bundle" | cut -f1))"
	bundles+=("$bundle")
done

if [[ -n $release ]]; then
	# The signed repository holds the app only, not its Debug extension. It is kept between releases: the
	# version before stays in it for a while (--prune-depth)
	public=$out/public
	[[ -d $public/objects ]] || ostree init --repo="$public" --mode=archive-z2
	gpgargs=(--gpg-sign="$key" --gpg-homedir="$gpghome")
	for arch in "${arches[@]}"; do
		msg "Signing $id $version for $arch into $public"
		ostree --repo="$public" pull-local "$out/repo" "app/$id/$arch/master"
		flatpak build-sign "$public" "$id" master --arch="$arch" "${gpgargs[@]}"
	done
	# A static delta built before the signature would carry the unsigned commit, and the install would
	# fail with "no signatures found"; build-update-repo makes only the missing ones
	rm -rf "$public/deltas" "$public/delta-indexes"
	flatpak build-update-repo --generate-static-deltas --prune --prune-depth=2 "${gpgargs[@]}" "$public"
	# The AppStream commits are rewritten, and so signed, only when their content changed
	for ref in $(ostree --repo="$public" refs); do
		ostree --repo="$public" show "$ref" | grep -q "Found 1 signature" && continue
		msg "Signing $ref"
		ostree --repo="$public" gpg-sign --gpg-homedir="$gpghome" "$(ostree --repo="$public" rev-parse "$ref")" "$key"
	done
	flatpak build-update-repo "${gpgargs[@]}" "$public"

	# Not through <(...): a failure there would not stop the release
	packed=$(tools/archive.sh)
	mapfile -t archives <<< "$packed"
	tag=v$version
	if gh release view "$tag" >/dev/null 2>&1; then
		msg "Replacing the Flatpaks and archives of release $tag"
		gh release upload "$tag" "${bundles[@]}" "${archives[@]}" --clobber
	else
		msg "Creating release $tag"
		gh release create "$tag" "${bundles[@]}" "${archives[@]}" --target "$(git rev-parse HEAD)" \
			--title "PocketArch Installer $version" --notes "Flatpak: from the repository, see https://misc-de.github.io/pocketarch-installer/, or install the
file for your architecture with
flatpak install --user $id-<arch>.flatpak

Without Flatpak: unpack pocketarch-installer.tar.gz or .zip, then start ./pocketarch-installer in its folder, or
install it for your user with ./install.sh. It names whatever is missing on your system."
	fi
	tools/pages.sh --push
fi
