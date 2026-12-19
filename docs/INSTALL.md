# Install Clipperino

Pick your Linux. Each one installs the same extension, and from then on your normal system update
brings new versions. Clipperino needs **GNOME Shell 51 or newer** (Fedora 45, Ubuntu 26.10, current
Arch Linux).

## Fedora

```sh
k=$(mktemp) && curl -fsSLo "$k" https://djshiye.github.io/clipperino/RPM-GPG-KEY-clipperino &&
{ [ "$(gpg --show-keys --with-colons "$k" | awk -F: '$1 == "pub" { getline; print $10 }')" = D49A308168257FDBF9D5AE14BD1AC1C6F56A7252 ] || { echo "Stopped: not the Clipperino key."; false; }; } &&
sudo install -Dm644 "$k" /etc/pki/rpm-gpg/RPM-GPG-KEY-djshiye-clipperino && sudo rpm --import "$k" &&
printf '[clipperino-setup]\nname=Clipperino\nbaseurl=https://djshiye.github.io/clipperino/rpm/\nincludepkgs=clipperino\ngpgcheck=1\nrepo_gpgcheck=1\ngpgkey=file:///etc/pki/rpm-gpg/RPM-GPG-KEY-djshiye-clipperino\nmetadata_expire=1h\n' | sudo tee /etc/yum.repos.d/clipperino-setup.repo >/dev/null &&
sudo dnf install clipperino
sudo rm -f /etc/yum.repos.d/clipperino-setup.repo
```

The shorter way still works too: `sudo dnf config-manager addrepo --from-repofile=https://djshiye.github.io/clipperino/clipperino.repo`
then `sudo dnf install clipperino`. dnf then asks you to trust the signing key: check that it shows the
fingerprint below and answer `y`. The package replaces that repository file with its own, which uses the
key file it installs.

## Ubuntu and Debian

```sh
k=$(mktemp) && wget -qO "$k" https://djshiye.github.io/clipperino/RPM-GPG-KEY-clipperino &&
{ [ "$(gpg --show-keys --with-colons "$k" | awk -F: '$1 == "pub" { getline; print $10 }')" = D49A308168257FDBF9D5AE14BD1AC1C6F56A7252 ] || { echo "Stopped: not the Clipperino key."; false; }; } &&
sudo install -Dm644 "$k" /usr/share/keyrings/clipperino.asc &&
printf 'Types: deb\nURIs: https://djshiye.github.io/clipperino/apt/\nSuites: ./\nSigned-By: /usr/share/keyrings/clipperino.asc\n' | sudo tee /etc/apt/sources.list.d/clipperino-setup.sources >/dev/null &&
sudo apt update && sudo apt install clipperino
sudo rm -f /etc/apt/sources.list.d/clipperino-setup.sources
```

## Arch Linux

```sh
k=$(mktemp) && curl -fsSLo "$k" https://djshiye.github.io/clipperino/RPM-GPG-KEY-clipperino &&
{ [ "$(gpg --show-keys --with-colons "$k" | awk -F: '$1 == "pub" { getline; print $10 }')" = D49A308168257FDBF9D5AE14BD1AC1C6F56A7252 ] || { echo "Stopped: not the Clipperino key."; false; }; } &&
sudo pacman-key --add "$k" &&
sudo pacman-key --lsign-key D49A308168257FDBF9D5AE14BD1AC1C6F56A7252 &&
{ grep -q '^\[clipperino\]' /etc/pacman.conf || printf '\n[clipperino]\nSigLevel = Required DatabaseRequired\nServer = https://djshiye.github.io/clipperino/arch\n' | sudo tee -a /etc/pacman.conf >/dev/null; } &&
sudo pacman -Syu clipperino
```

## Other distributions with GNOME 51

Download `clipperino@djshiye.github.io.shell-extension.zip` from the
[latest release](https://github.com/djshiye/clipperino/releases/latest) and run
`gnome-extensions install clipperino@djshiye.github.io.shell-extension.zip`. This copy is not updated by
your system and is not signed: the packages above are.

## Then

Log out and back in once, and switch Clipperino on in the **Extensions** app (or run
`gnome-extensions enable clipperino@djshiye.github.io`). A system extension that was just installed
is unknown to the running GNOME Shell until the next login.

If you also use Elite, you do not need these steps: Elite installs this same `clipperino` package
from the same repository.

## Update

Updates come with the rest of your system:

| Linux           | Command                               |
| --------------- | ------------------------------------- |
| Fedora          | `sudo dnf upgrade --refresh`          |
| Ubuntu / Debian | `sudo apt update && sudo apt upgrade` |
| Arch            | `sudo pacman -Syu`                    |

Log out and back in once after an update, so GNOME Shell loads the new version.

Everything is served from GitHub Pages, and every package and repository index is signed with the
maintainer's own OpenPGP key ([how the signing works](SIGNING.md)). The blocks above trust only the key
with the fingerprint `D49A 3081 6825 7FDB F9D5 AE14 BD1A C1C6 F56A 7252` (dnf writes it without
spaces: `D49A308168257FDBF9D5AE14BD1AC1C6F56A7252`), so a swapped key file is refused.

If you installed Clipperino from the old Fedora repository (`.../clipperino/fedora/<release>/x86_64/`),
it keeps working, and the next `sudo dnf upgrade` replaces that repository file with the current one.

## Uninstall

| Linux           | Command                            |
| --------------- | ---------------------------------- |
| Fedora          | `sudo dnf remove clipperino`       |
| Ubuntu / Debian | `sudo apt remove clipperino`       |
| Arch            | `sudo pacman -R clipperino`        |

Removing the package also removes its update source: `/etc/yum.repos.d/clipperino.repo` on Fedora, the
`clipperino.sources` file in `/etc/apt/sources.list.d` on Ubuntu and Debian. Your history stays in
`~/.local/share/clipperino/`; delete that folder to clear it. On Arch, the `[clipperino]` entry the
install added to `/etc/pacman.conf` stays: delete those lines as root if you do not want it.
