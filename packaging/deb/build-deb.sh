#!/bin/sh
# Builds the Ubuntu/Debian package: packaging/deb/build-deb.sh VERSION OUT_DIR
# Needs dpkg-deb and python3 only. Run from the source folder.
set -eu
ver="$1"
out="$2"
case "$ver" in *[!0-9.]*|'') echo "bad version: $ver" >&2; exit 1 ;; esac
src="$(pwd)"
root="$(mktemp -d)"
chmod 755 "$root"
trap 'rm -rf "$root"' EXIT
sh packaging/install-tree.sh "$src" "$root"
# Docs and the licence live in /usr/share/doc on Debian.
install -d "$root/usr/share/doc/clipperino"
for f in README.md CHANGELOG.md docs/SIGNING.md; do
    if [ -f "$f" ]; then install -m644 "$f" "$root/usr/share/doc/clipperino/"; fi
done
install -m644 LICENSE "$root/usr/share/doc/clipperino/LICENSE"
# Debian keeps licence texts in copyright.
{
    echo "Clipperino is licensed under the MIT licence:"
    echo
    cat LICENSE
} > "$root/usr/share/doc/clipperino/copyright"
# The repository it updates from, its key and the pin that lets only clipperino through.
# The source and the pin are not conffiles: postinst puts them in /etc/apt from here and
# postrm takes them out again, so `apt remove` never leaves a source whose key is gone.
install -Dm644 packaging/deb/clipperino.sources "$root/usr/share/clipperino/apt/clipperino.sources"
install -Dm644 packaging/deb/clipperino.pref "$root/usr/share/clipperino/apt/clipperino.pref"
install -Dm644 packaging/RPM-GPG-KEY-clipperino "$root/usr/share/keyrings/clipperino.asc"

install -d "$root/DEBIAN"
size="$(du -sk --exclude=DEBIAN "$root" | cut -f1)"
sed -e "s/@VERSION@/$ver-1/" -e "s/@SIZE@/$size/" packaging/deb/control.in > "$root/DEBIAN/control"
install -m755 packaging/deb/postinst "$root/DEBIAN/"
# postrm knows our source and pin by their entries (comments aside), as postinst does.
entries_sum() { sed -e 's/[[:space:]]*$//' -e '/^#/d' -e '/^$/d' "$1" | sha256sum | cut -d' ' -f1; }
sed -e "s/@SOURCES_SUM@/$(entries_sum packaging/deb/clipperino.sources)/" \
    -e "s/@PREF_SUM@/$(entries_sum packaging/deb/clipperino.pref)/" packaging/deb/postrm > "$root/DEBIAN/postrm"
chmod 755 "$root/DEBIAN/postrm"
(cd "$root" && find . -path ./DEBIAN -prune -o -type f -printf '%P\n' | LC_ALL=C sort | xargs -d '\n' md5sum) > "$root/DEBIAN/md5sums"
mkdir -p "$out"
# xz for both members, so the signing script can read the control file with Python alone.
SOURCE_DATE_EPOCH="${SOURCE_DATE_EPOCH:-$(git log -1 --format=%ct 2>/dev/null || date +%s)}" \
    dpkg-deb --root-owner-group -Zxz --build "$root" "$out/clipperino_${ver}-1_all.deb" >/dev/null
echo "$out/clipperino_${ver}-1_all.deb"
