#!/bin/sh
# Installs <app>-<evr> in a clean Fedora container from the published repository, with
# signature checks on, the way a user would (repo.yml runs it after each deploy).
#
#   verify-install.sh new      <app> <site-url> <evr>
#       dnf config-manager addrepo --from-repofile=<site-url>/<app>.repo   (the README's way)
#   verify-install.sh existing <app> <site-url> <evr>
#       the repository file earlier versions of the package installed: <site-url>/rpm/, the
#       signing key fetched from <site-url>/RPM-GPG-KEY-djshiye
#   verify-install.sh legacy   <app> <site-url> <evr>
#       an old, hand-added .repo file for the old per-Fedora address <site-url>/fedora/$releasever/$basearch/
#       (no signature checks); the package must replace it with the current file.
set -eu
setup=$1 app=$2 url=$3 evr=$4
repo=/etc/yum.repos.d/$app.repo
keyfile=/etc/pki/rpm-gpg/RPM-GPG-KEY-djshiye-$app

# GitHub Pages can take a minute or two after a deploy to serve the new files.
install_pkg() {
    i=0
    until dnf -y --refresh --setopt=install_weak_deps=False install "$app-$evr"; do
        i=$((i + 1))
        [ "$i" -lt 20 ] || { echo "$app-$evr never became installable" >&2; exit 1; }
        echo "--- not there yet, retrying in 30 s ($i/20)"
        sleep 30
    done
}

dnf install -y dnf5-plugins   # config-manager and download
case $setup in
new)
    # Pages may serve the previous .repo file for a few minutes after a deploy.
    i=0
    while :; do
        rm -f "$repo"
        dnf config-manager addrepo --from-repofile="$url/$app.repo"
        grep -q "^baseurl=$url/rpm/\$" "$repo" && break
        i=$((i + 1))
        [ "$i" -lt 20 ] || { echo "$url/$app.repo is still the old file" >&2; exit 1; }
        echo "--- old .repo file still served, retrying in 30 s ($i/20)"
        sleep 30
    done
    cat "$repo"
    grep -qx 'gpgcheck=1' "$repo"
    grep -qx 'repo_gpgcheck=1' "$repo"
    install_pkg
    ;;
existing)
    # What Clipperino 1.4 to 2.0 installed in /etc/yum.repos.d.
    cat > "$repo" <<EOT
[$app]
name=Clipperino
baseurl=$url/rpm/
enabled=1
gpgcheck=1
repo_gpgcheck=1
gpgkey=$url/RPM-GPG-KEY-djshiye
metadata_expire=1h
skip_if_unavailable=True
EOT
    install_pkg
    ;;
legacy)
    # What `addrepo` wrote for the old per-Fedora repository.
    cat > "$repo" <<EOT
[$app]
name=$app
baseurl=$url/fedora/\$releasever/\$basearch/
enabled=1
gpgcheck=0
metadata_expire=1h
EOT
    install_pkg
    ;;
*)
    echo "usage: $0 new|existing|legacy app site-url evr" >&2; exit 2 ;;
esac

# From now on the package's own repository file and key file are used.
echo "--- repository file after the install:"
cat "$repo"
grep -q "^baseurl=$url/rpm/\$" "$repo" || { echo "the package did not take over $repo" >&2; exit 1; }
grep -qx "gpgkey=file://$keyfile" "$repo" || { echo "$repo does not use $keyfile" >&2; exit 1; }
test -s "$keyfile"
ls -l /etc/yum.repos.d/
dnf -y --refresh --setopt=install_weak_deps=False reinstall "$app-$evr"

# The installed package and the one in the repository are signed with our key.
rpm -q "$app-$evr"
rpm -q gpg-pubkey --qf '%{NAME}-%{VERSION}-%{RELEASE}\t%{SUMMARY}\n'
cd "$(mktemp -d)"
dnf download "$app-$evr"
rpm -K ./*.rpm
rpm -K ./*.rpm | grep -q 'digests signatures OK'
rpm -q --qf 'Signature: %{SIGPGP:pgpsig}\n' "$app"
echo "OK: $app-$evr installed from $url (setup: $setup) with gpgcheck and repo_gpgcheck on"
