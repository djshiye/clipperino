#!/bin/sh
# Puts Clipperino's files into a package tree, for the Ubuntu (.deb) and Arch (.pkg.tar.xz)
# packages. The Fedora RPM (clipperino.spec) lays out the same files, and so does Elite
# (it installs the same paths for its own copy of Clipperino).
#
#   packaging/install-tree.sh SOURCE_DIR DEST_DIR
#
#   /usr/share/gnome-shell/extensions/clipperino@djshiye.github.io/   the extension, without schemas/
#   /usr/share/glib-2.0/schemas/                                      its settings schema (glib compiles it
#                                                                     when a package is installed: an rpm
#                                                                     file trigger, a dpkg trigger, a pacman hook)
#   /usr/share/icons/hicolor/scalable/apps/                           the app icon
set -eu
src="$1"
dest="$2"
uuid=clipperino@djshiye.github.io
ext="$dest/usr/share/gnome-shell/extensions/$uuid"

install -d "$ext"
cp -R "$src/extension/." "$ext/"
# The schema lives in the system schema folder, compiled there by glib. The extension finds it
# there when it has no schemas/ folder of its own (getSettings() falls back to the default
# source), and a leftover gschemas.compiled in the extension would be a second copy to go stale.
schema="$(ls "$ext"/schemas/*.gschema.xml)"
[ "$(echo "$schema" | wc -l)" -eq 1 ] || { echo "expected one schema in extension/schemas" >&2; exit 1; }
install -Dm644 "$schema" "$dest/usr/share/glib-2.0/schemas/$(basename "$schema")"
rm -r "$ext/schemas"
find "$ext" -type d -exec chmod 755 {} +
find "$ext" -type f -exec chmod 644 {} +

install -Dm644 "$src/data/icons/hicolor/scalable/apps/io.github.djshiye.Clipperino.svg" \
    "$dest/usr/share/icons/hicolor/scalable/apps/io.github.djshiye.Clipperino.svg"
