#!/bin/sh
# Prints the package version: "version-name" in the extension's metadata.json, the one source of
# truth. The spec, the .deb, the Arch package and the release tag (v<version>) all follow it.
#   packaging/version.sh            (from anywhere; finds the repository by itself)
set -eu
root="$(cd "$(dirname "$0")/.." && pwd)"
ver="$(python3 -I -c 'import json, sys; print(json.load(open(sys.argv[1]))["version-name"])' "$root/extension/metadata.json")"
case "$ver" in ''|*[!0-9.]*) echo "bad version-name in metadata.json: $ver" >&2; exit 1 ;; esac
echo "$ver"
