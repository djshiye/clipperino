#!/bin/sh
# Builds the extension bundle for extensions.gnome.org or a manual install:
#   build-aux/pack.sh            -> dist/clipperino@djshiye.github.io.shell-extension.zip
#   build-aux/pack.sh --install  -> also installs it for the current user
# Needs gnome-extensions (part of GNOME Shell) and glib-compile-schemas.
set -eu
cd "$(dirname "$0")/.."
mkdir -p dist
gnome-extensions pack extension \
    --force --out-dir dist \
    --extra-source=lib \
    --extra-source=icons \
    --schema=schemas/org.gnome.shell.extensions.clipperino.gschema.xml
echo "Built dist/clipperino@djshiye.github.io.shell-extension.zip"
if [ "${1:-}" = "--install" ]; then
    gnome-extensions install --force dist/clipperino@djshiye.github.io.shell-extension.zip
    echo "Installed. Log out and back in, then run:"
    echo "  gnome-extensions enable clipperino@djshiye.github.io"
fi
