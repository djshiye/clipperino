<p align="center">
  <img src="data/branding/banner.png" width="880" alt="Clipperino: clipboard history, built into GNOME Shell">
</p>

<p align="center">
  <a href="https://github.com/djshiye/clipperino/releases/latest"><img alt="Latest release" src="https://img.shields.io/github/v/release/djshiye/clipperino?style=flat-square&color=3584e4&label=release"></a>
  <img alt="GNOME 51" src="https://img.shields.io/badge/GNOME-51-4a86cf?style=flat-square&logo=gnome&logoColor=white">
  <img alt="Fedora" src="https://img.shields.io/badge/Fedora-45%2B-51a2da?style=flat-square&logo=fedora&logoColor=white">
  <img alt="Ubuntu" src="https://img.shields.io/badge/Ubuntu-26.10%2B-e95420?style=flat-square&logo=ubuntu&logoColor=white">
  <img alt="Arch Linux" src="https://img.shields.io/badge/Arch-Linux-1793d1?style=flat-square&logo=archlinux&logoColor=white">
  <img alt="MIT license" src="https://img.shields.io/badge/license-MIT-613583?style=flat-square">
</p>

<p align="center">
  <b>Copy anything. Press <kbd>Super</kbd> <kbd>Shift</kbd> <kbd>V</kbd>. Pick it. It lands in the app you were using.</b>
</p>

<p align="center">
  <img src="data/branding/showcase.png" width="880" alt="The Clipperino menu in dark and light mode">
</p>

## Why Clipperino

- **Feels like part of GNOME.** A panel icon and menu drawn by GNOME Shell itself, in your light or dark style and accent colour.
- **Nothing in the way.** No permission prompts, no "screen is being shared" indicator, no background app to start or keep alive.
- **Fast by keyboard.** Open, type to search, press <kbd>Enter</kbd>. Your pick is pasted straight into the window you came from.
- **Private by design.** History never leaves your computer, only you can read it, and password-manager copies are never saved.

## Features

| | |
|---|---|
| 🗂️ **Everything you copy** | Text, links, images and files, grouped into Pinned, Today, Yesterday, This Week and Earlier. |
| 🖼️ **Rich previews** | Wide image cards, two-line text previews, site names for links, swatches for colour codes, monospace for code. |
| 🔎 **Instant search** | Ignores case and accents and searches the full text. Filter by All, Text, Images or Files, with live counts. |
| 📌 **Pin, delete, undo** | Pinned entries are never trimmed. Delete or clear, then undo with <kbd>Ctrl</kbd> <kbd>Z</kbd> if you change your mind. |
| ⏸️ **Pause anytime** | Middle-click the panel icon, or use the menu. A clear banner shows while recording is paused. |
| 🧹 **Tidy by itself** | Keep 10 to 1,000 entries and optionally forget unpinned ones after 1, 7, 30 or 90 days. |

## Keyboard

| Keys | Action |
|---|---|
| <kbd>Super</kbd> <kbd>Shift</kbd> <kbd>V</kbd> | Open or close (change it in Settings) |
| Just type | Search |
| <kbd>↑</kbd> <kbd>↓</kbd> | Move through entries |
| <kbd>Enter</kbd> | Paste the selected entry |
| <kbd>Shift</kbd> <kbd>Enter</kbd> | Copy only, without pasting |
| <kbd>Ctrl</kbd> <kbd>1</kbd>…<kbd>9</kbd> | Paste one of the first nine |
| <kbd>Alt</kbd> <kbd>1</kbd>…<kbd>4</kbd> | All, Text, Images, Files |
| <kbd>Ctrl</kbd> <kbd>P</kbd> · <kbd>Delete</kbd> | Pin · Delete |
| <kbd>Ctrl</kbd> <kbd>Z</kbd> | Undo a delete or clear |

## Install

**Fedora**

```bash
sudo dnf config-manager addrepo --from-repofile=https://djshiye.github.io/clipperino/clipperino.repo
sudo dnf install clipperino
```

dnf asks once to trust the signing key: check that its fingerprint is `D49A 3081 6825 7FDB F9D5 AE14 BD1A C1C6 F56A 7252`.

**Ubuntu and Arch Linux**: [docs/INSTALL.md](docs/INSTALL.md) has the commands. They check the signing key's fingerprint before they trust it, and after that `apt upgrade` and `pacman -Syu` bring new versions. [How the signing works](docs/SIGNING.md).

**Any other distribution with GNOME 51:** download `clipperino@djshiye.github.io.shell-extension.zip` from the [latest release](https://github.com/djshiye/clipperino/releases/latest), then run:

```bash
gnome-extensions install clipperino@djshiye.github.io.shell-extension.zip
```

Then **log out and back in once** and switch Clipperino on in the **Extensions** app (or run `gnome-extensions enable clipperino@djshiye.github.io`).

<details>
<summary><b>Upgrading from Clipperino 1.x</b></summary>

`sudo dnf upgrade` replaces the old app with the extension. After enabling it, you can tidy up:

- remove the AppIndicator extension if nothing else needs it;
- delete `~/.config/autostart/io.github.djshiye.Clipperino.desktop` if it is still there;
- delete the old history: `~/.local/share/clipperino/history.db` and `~/.local/share/clipperino/images/`.

2.0 starts with an empty history.
</details>

## Settings

<p align="center">
  <img src="data/branding/settings.png" width="880" alt="Clipperino settings in GNOME's Extensions app">
</p>

Change the shortcut, choose between paste and copy-only, set how much history to keep, and pause recording, all from GNOME's **Extensions** app.

## Privacy

- History is stored only in `~/.local/share/clipperino/extension/`, readable only by you (folder `0700`, files `0600`).
- Copies marked secret by password managers are never read.
- Clipboard contents are never logged. Clipperino makes no network connections.
- Recording stops on the lock screen.

## Why an extension?

On GNOME with Wayland, a regular app can only watch the clipboard through the remote-desktop permission, which keeps GNOME's orange sharing indicator on screen the whole time. Clipperino 1.x worked that way. Clipperino 2.0 lives inside GNOME Shell, which already owns the clipboard, so it needs no permission and shows no indicator.

## Development

```
extension/        the extension: entry point, settings window, stylesheet, lib/
tests/            unit tests for the pure helpers (Node)
packaging/        RPM spec, .deb and Arch packaging, the repository signer
pages/            the project page (djshiye.github.io/clipperino)
build-aux/        zip packer for extensions.gnome.org
```

```bash
node --test tests/*.test.mjs                          # unit tests
build-aux/pack.sh --install                           # build the zip and install it for you
journalctl --user -f -o cat /usr/bin/gnome-shell      # watch for errors
```

Pushing a `v*` tag builds the RPM, the `.deb`, the Arch package and the extension zip on GitHub, and makes a draft release. GitHub never holds the signing key: the packages are signed afterwards on the maintainer's own PC with `packaging/clipperino-sign`, which publishes the release and the signed dnf, apt and pacman repositories. See [docs/SIGNING.md](docs/SIGNING.md).

## License

MIT © Dino Klisura. See [`LICENSE`](LICENSE).
