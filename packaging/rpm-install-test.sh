#!/bin/bash
# Installs, upgrades and removes the built Fedora package the way dnf does, on a Fedora
# system (the Release workflow runs it in a Fedora container):
#
#   packaging/rpm-install-test.sh OUT_DIR VERSION REPOSITORY      (GH_TOKEN set, gh installed)
#
# 1. a repository file that is already there (the one added by hand for the old per-Fedora
#    address) is taken over by the package, and the file is kept as .rpmorig;
# 2. the new package on a clean system, a check of what it installed, then remove;
# 3. the previous release's package, then the upgrade to the new one. This is the way every
#    existing user gets the new version, and the old package's repository file must give way to
#    the new one.
# The older package is taken from the signed dnf-repo.tar.gz of the latest earlier release
# (published, not a prerelease, version below this one). Releases from before packages were
# signed on the owner's PC have none: their RPM was signed in CI with the same key, and is used
# instead. Either way it is installed only after rpmkeys verifies its signature against
# packaging/RPM-GPG-KEY-clipperino in a private rpm root. The upgrade step is skipped, and
# says so, when there is no earlier signed release; an RPM that can't be fetched or a signature
# that doesn't verify fails.
set -euo pipefail
out="$(realpath "$1")" ver="$2" repo="$3"
case "$ver" in *[!0-9.]*|'') echo "bad version: $ver" >&2; exit 1 ;; esac
new="$(ls "$out"/clipperino-"$ver"-*.noarch.rpm)"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
uuid=clipperino@djshiye.github.io
keyfile=/etc/pki/rpm-gpg/RPM-GPG-KEY-djshiye-clipperino
say() { printf '\n== %s\n' "$*"; }

# The package's own repository file is switched off: these checks are about the files in
# $out and the old release, not about what the website serves. dnf refuses an option for a
# repository it doesn't know, and on a clean PC there is none until the package brings its file.
repo_off() { if grep -qs '^\[clipperino\]' /etc/yum.repos.d/*.repo; then echo --setopt=clipperino.enabled=0; fi; }
# shellcheck disable=SC2046  # repo_off prints one option or nothing
dnf_install() { dnf install -y -q --setopt=install_weak_deps=False $(repo_off) "$@" >/dev/null; }
# shellcheck disable=SC2046
dnf_remove() { dnf remove -y -q $(repo_off) "$@" >/dev/null; }

installed_ok() {
    local f
    for f in /usr/share/gnome-shell/extensions/$uuid/{extension.js,prefs.js,metadata.json,stylesheet.css,lib/store.js,icons/clipperino-symbolic.svg} \
             /usr/share/glib-2.0/schemas/org.gnome.shell.extensions.clipperino.gschema.xml \
             /usr/share/icons/hicolor/scalable/apps/io.github.djshiye.Clipperino.svg \
             /etc/yum.repos.d/clipperino.repo "$keyfile"; do
        [ -e "$f" ] || { echo "missing: $f" >&2; return 1; }
    done
    [ ! -e /usr/share/gnome-shell/extensions/$uuid/schemas ] || { echo "schemas/ must not be in the extension" >&2; return 1; }
    grep -q "\"version-name\": \"$ver\"" /usr/share/gnome-shell/extensions/$uuid/metadata.json
    # The package's own repository file: the key comes from the file the package installed.
    grep -qx 'baseurl=https://djshiye.github.io/clipperino/rpm/' /etc/yum.repos.d/clipperino.repo
    grep -qx "gpgkey=file://$keyfile" /etc/yum.repos.d/clipperino.repo
    grep -qx 'repo_gpgcheck=1' /etc/yum.repos.d/clipperino.repo
    # glib's file trigger compiled the schema into the system cache: it must be readable from there.
    [ "$(GSETTINGS_BACKEND=memory gsettings get org.gnome.shell.extensions.clipperino toggle-history 2>/dev/null)" = "['<Super><Shift>v']" ] \
        || { echo "the settings schema is not in the system schema cache" >&2; return 1; }
}

gone() {
    [ ! -e /usr/share/gnome-shell/extensions/$uuid ] && [ ! -e /etc/yum.repos.d/clipperino.repo ] &&
    [ ! -e "$keyfile" ] && [ ! -e /usr/share/icons/hicolor/scalable/apps/io.github.djshiye.Clipperino.svg ]
}

# What the package promises about Elite and Clipperino 1.x.
grep -qx 'elite < 0.2.0' <<<"$(rpm -qp --conflicts "$new")"
grep -qx 'clipped < 1.1.0' <<<"$(rpm -qp --obsoletes "$new")"
grep -q '^clipped = ' <<<"$(rpm -qp --provides "$new")"

say "an existing repository file for the old per-Fedora address is taken over"
cat > /etc/yum.repos.d/clipperino.repo <<'REPO'
[clipperino]
name=clipperino
baseurl=https://djshiye.github.io/clipperino/fedora/$releasever/$basearch/
enabled=1
gpgcheck=0
metadata_expire=1h
REPO
dnf_install "$new"
installed_ok
[ -f /etc/yum.repos.d/clipperino.repo.rpmorig ] || [ -f /etc/yum.repos.d/clipperino.repo.rpmsave ] \
    || { echo "the old repository file was not kept" >&2; exit 1; }
dnf_remove clipperino
rm -f /etc/yum.repos.d/clipperino.repo.rpm*
gone

say "clean install of $new"
dnf_install "$new"
installed_ok
say "remove"
dnf_remove clipperino
gone

say "upgrade from the previous release"
# The old package is only trusted after its signature is checked. It comes from the signed
# dnf-repo.tar.gz of an earlier published release, or else is the RPM the old workflow signed
# in CI, and is checked against the key in this checkout, in a private rpm root that trusts
# nothing else (the loose release assets can be swapped by anyone with write access, but not
# signed with a key they don't have).
older() { [ "$1" != "$ver" ] && [ "$(printf '%s\n%s\n' "$1" "$ver" | sort -V | head -1)" = "$1" ]; }
tags="$(gh api "repos/$repo/releases?per_page=100" --jq '.[] | select(.draft == false and .prerelease == false) | .tag_name')"
old=""
mkdir "$work/x" "$work/rpmroot"
for t in $(printf '%s\n' "$tags" | grep -E '^v[0-9]+(\.[0-9]+)*$' | sort -rV); do
    older "${t#v}" || continue
    assets="$(gh api "repos/$repo/releases/tags/$t" --jq '.assets[].name')"
    if grep -qx dnf-repo.tar.gz <<<"$assets"; then
        mkdir "$work/prev"
        gh release download "$t" --repo "$repo" -p dnf-repo.tar.gz -D "$work/prev"
        bundle="$work/prev/dnf-repo.tar.gz"
        names="$(tar -tzf "$bundle")"
        # Only plain files and folders with plain names (as repo.yml checks).
        ! printf '%s\n' "$names" | grep -Evx 'rpm/?|rpm/repodata/?|rpm/[A-Za-z0-9._+~^-]+\.rpm|rpm/repodata/[A-Za-z0-9._-]+|apt/?|apt/[A-Za-z0-9._+~-]+|arch/?|arch/[A-Za-z0-9._+~-]+|fedora/?|fedora/[0-9]+/?|fedora/[0-9]+/x86_64/?|fedora/[0-9]+/x86_64/repodata/?|fedora/[0-9]+/x86_64/repodata/[A-Za-z0-9._-]+' >/dev/null \
            || { echo "$t's signed repository has unexpected files in it" >&2; exit 1; }
        tar -xzf "$bundle" -C "$work/x" --no-same-owner --no-same-permissions rpm
        old="$(ls "$work"/x/rpm/clipperino-"${t#v}"-*.noarch.rpm 2>/dev/null | head -1 || true)"
        [ -n "$old" ] || { echo "$t's signed repository has no clipperino ${t#v} package" >&2; exit 1; }
    elif grep -Eqx 'clipperino-[0-9][0-9.]*-[0-9A-Za-z._]+\.noarch\.rpm' <<<"$assets"; then
        name="$(grep -Ex 'clipperino-[0-9][0-9.]*-[0-9A-Za-z._]+\.noarch\.rpm' <<<"$assets" | head -1)"
        gh release download "$t" --repo "$repo" -p "$name" -D "$work/x"
        old="$work/x/$name"
    else
        continue
    fi
    prev="$t"
    break
done
if [ -z "$old" ]; then
    echo "no earlier signed release: upgrade step skipped (this is the first release)"
else
    key="$(dirname "$(realpath "$0")")/RPM-GPG-KEY-clipperino"
    rpmkeys --root "$work/rpmroot" --import "$key"
    rpmkeys --root "$work/rpmroot" --define '_pkgverify_level all' --checksig "$old" \
        || { echo "$prev package is not signed by the Clipperino key: stopping" >&2; exit 1; }
    [ "$(rpm -qp --nosignature --qf '%{name} %{version}' "$old")" = "clipperino ${prev#v}" ] \
        || { echo "$prev package is not clipperino ${prev#v}" >&2; exit 1; }
    cp "$old" "$work/old.noarch.rpm"
    dnf_install "$work/old.noarch.rpm"
    # What an existing user has now.
    [ "$(rpm -q --qf '%{version}' clipperino)" = "${prev#v}" ]
    [ -e /etc/yum.repos.d/clipperino.repo ]
    dnf_install "$new"
    installed_ok
    [ "$(rpm -q --qf '%{version}' clipperino)" = "$ver" ]
    # Nothing left over from the old package.
    ! ls /etc/yum.repos.d/clipperino.repo.rpmnew >/dev/null 2>&1
    dnf_remove clipperino
    gone
fi
say "ok"
