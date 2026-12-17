#!/bin/bash
# Puts the signed Flatpak repository build/flatpak/public into the branch gh-pages, from where GitHub Pages
# serves it at https://misc-de.github.io/pocketarch-installer/. tools/flatpak.sh --release calls it.
#
#   tools/pages.sh           commit gh-pages locally
#   tools/pages.sh --push    and push it, and switch GitHub Pages on for that branch if it is not yet
#
# The branch is rewritten on every run (one commit, no history): an OSTree repository is a cache, not a
# version history. The working tree of the current branch is left alone, gh-pages is put together in a
# worktree of its own.
set -euo pipefail

root=$(cd "$(dirname "$0")/.." && pwd)
cd "$root"

id=eu.pocketarch.Installer
public=build/flatpak/public
branch=gh-pages
slug=misc-de/pocketarch-installer

die() { echo "Error: $*" >&2; exit 1; }
msg() { echo "==> $*" >&2; }

push=
case ${1:-} in
	'') ;;
	--push) push=1 ;;
	-h|--help) sed -n '2,10p' "$0" | sed 's/^# \?//'; exit 0 ;;
	*) die "unknown option $1, see --help" ;;
esac

[[ -f $public/summary ]] || die "no signed repository in $public, build it with tools/flatpak.sh --release"
[[ -f $public/summary.sig ]] || die "the summary of $public is not signed"
refs=$(ostree --repo="$public" refs | grep "^app/$id/" || true)
[[ -n $refs ]] || die "$public holds no app"
version=$(sed -n 's/^VERSION = "\(.*\)"$/\1/p' pocketarch-installer)

worktree=$(mktemp -d)
trap 'git worktree remove --force "$worktree" 2>/dev/null || true; rm -rf "$worktree"' EXIT
if git show-ref --verify --quiet "refs/heads/$branch"; then
	git worktree add --force "$worktree" "$branch" >/dev/null
	git -C "$worktree" rm -rq --ignore-unmatch .
else
	git worktree add --force --detach "$worktree" >/dev/null
	git -C "$worktree" checkout -q --orphan "$branch"
	git -C "$worktree" rm -rq --cached --ignore-unmatch .
fi
find "$worktree" -mindepth 1 -maxdepth 1 -not -name .git -exec rm -rf {} +

# Jekyll would leave out directories that start with an underscore
touch "$worktree/.nojekyll"
cp -r "$public" "$worktree/repo"
cp "$id.flatpakrepo" "$id.gpg" "$worktree/"
# The icon of the .flatpakrepo, from the AppStream data of the repository
arch=$(sed -n "s|^app/$id/\([^/]*\)/.*|\1|p" <<< "$refs" | head -n1)
ostree --repo="$public" cat "appstream2/$arch" "/icons/128x128/$id.png" > "$worktree/$id.png"
# The architectures the repository holds, for the page: "<b>aarch64</b> and <b>x86_64</b>"
arches=$(sed -n "s|^app/$id/\([^/]*\)/.*|\1|p" <<< "$refs" | sort -u |
	awk '{ a[NR] = "<b>" $0 "</b>" } END { for (i = 1; i <= NR; i++) printf "%s%s", a[i], (i < NR - 1 ? ", " : i == NR - 1 ? " and " : "") }')

cat > "$worktree/index.html" <<'HTML'
<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>PocketArch Installer – Flatpak repository</title>
<style>body{font-family:system-ui,sans-serif;max-width:46rem;margin:3rem auto;padding:0 1rem;line-height:1.5}
code,pre{background:#f4f4f4;border-radius:4px}pre{padding:1rem;overflow:auto}code{padding:.1rem .3rem}
@media(prefers-color-scheme:dark){body{background:#1c1c1c;color:#e6e6e6}code,pre{background:#2b2b2b}a{color:#8ab4f8}}</style>
</head><body>
<h1>PocketArch Installer</h1>
<p>The PC app that installs <a href="https://plinius.cais.de/">Plinius</a> on the Volla Phone Plinius.
Signed Flatpak repository for @ARCHES@.</p>
<h2>Install</h2>
<pre>flatpak remote-add --user --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo
flatpak remote-add --user --if-not-exists pocketarch-installer https://misc-de.github.io/pocketarch-installer/eu.pocketarch.Installer.flatpakrepo
flatpak install --user pocketarch-installer eu.pocketarch.Installer
flatpak run eu.pocketarch.Installer</pre>
<p>Flathub provides the GNOME runtime the app runs on. Updates from then on with <code>flatpak update</code>.</p>
<p>Source: <a href="https://github.com/misc-de/pocketarch-installer">github.com/misc-de/pocketarch-installer</a>.</p>
</body></html>
HTML
sed -i "s|@ARCHES@|$arches|" "$worktree/index.html"

git -C "$worktree" add -A
if git -C "$worktree" diff --cached --quiet; then
	msg "gh-pages is up to date"
else
	git -C "$worktree" commit -q -m "Flatpak repository of PocketArch Installer $version"
	msg "gh-pages committed"
fi

if [[ -n $push ]]; then
	git push -f origin "$branch"
	# GitHub usually switches Pages on by itself for a new gh-pages, then the POST answers 409
	if ! gh api "repos/$slug/pages" >/dev/null 2>&1; then
		msg "Switching GitHub Pages on for $branch"
		gh api -X POST "repos/$slug/pages" -f 'source[branch]'="$branch" -f 'source[path]=/' >/dev/null 2>&1 ||
			gh api "repos/$slug/pages" >/dev/null || die "GitHub Pages could not be switched on"
	fi
	msg "Pushed, served at https://misc-de.github.io/pocketarch-installer/ within a few minutes"
else
	msg "Not pushed. If everything looks right: tools/pages.sh --push"
fi
