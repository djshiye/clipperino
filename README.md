# Clipperino

**Clipboard history built into GNOME Shell.**

Copy anything. Press **Super+Shift+V** or click the clipboard icon in the top
bar. Pick an entry and it lands in the app you were using.

<p>
  <img src="data/screenshots/history.png" width="300" alt="Clipboard history in dark mode">
  <img src="data/screenshots/history-light.png" width="300" alt="Clipboard history in light mode">
</p>

## Why 2.0 is an extension

Clipperino 1.x was a standalone GTK app. On GNOME with Wayland, a normal app
can only watch the clipboard through the *remote desktop* permission, so
GNOME asked for screen-sharing access on first run and then showed its orange
sharing indicator in the top bar for as long as Clipperino ran. Its tray icon
also needed the AppIndicator extension to appear at all.

Clipperino 2.0 runs inside GNOME Shell instead. The shell owns the clipboard,
so there is:

- **no permission dialog** and **no sharing indicator**;
- **no background app** to start at login or keep alive;
- a **native panel icon and menu**, styled by the shell itself, that follow
  light and dark mode and your accent colour;
- **settings in GNOME's Extensions app**.

## Features

- **History** of text, links, images and copied files, grouped into Pinned,
  Today, Yesterday, This Week and Earlier, with friendly times ("5 min ago").
- **Rich previews**: images as wide preview cards with their size; multi-line
  text shows its first two lines; links show the site, colour codes a swatch,
  code a monospace font; each kind has its own tinted icon.
- **Search** as you type, ignoring case and accents, across the full text of
  every entry. Filters with live counts: All, Text, Images, Files.
- **Paste on choose**: the entry goes back on the clipboard and is pasted
  into the window you were using (Ctrl+Shift+V in terminals). Shift+Enter
  does the opposite of your setting, so you can copy only (GNOME shows
  "Copied") or paste just this once.
- **Pin** entries so they are never trimmed; **delete** single entries;
  **Clear** removes everything unpinned after a second click. Both can be
  undone for a few seconds (Undo button or Ctrl+Z).
- **Pause Recording** from the menu, settings, or by middle-clicking the
  panel icon. The icon changes and the menu shows a banner while paused.
- **Limits**: keep 10 to 1,000 entries, and optionally delete unpinned
  entries after 1, 7, 30 or 90 days.

### Keyboard

| Key | Action |
|---|---|
| Super+Shift+V | Open or close the history (change it in settings) |
| Type | Search |
| ↓ / ↑ | Move through entries |
| Enter | Paste the selected entry (from the search field: the first one) |
| Shift+Enter | Copy only (or paste, if pasting is turned off) |
| Ctrl+1 … Ctrl+9 | Paste one of the first nine entries |
| Alt+1 … Alt+4 | All, Text, Images, Files |
| Ctrl+P | Pin or unpin the selected entry |
| Delete | Delete the selected entry |
| Ctrl+Z | Undo the last delete or clear |
| Esc | Close |
| Middle-click the icon | Pause or resume recording |

<img src="data/screenshots/preferences.png" width="400" alt="Settings in the Extensions app">

## Privacy and security

- History stays on this computer in `~/.local/share/clipperino/extension/`.
  The folder is readable only by you (0700) and every file in it is 0600.
- Copies that password managers mark as secret (`x-kde-passwordManagerHint`)
  are never read, let alone stored.
- Clipboard contents are never logged, and the extension makes no network
  connections.
- The history is hidden and recording stops on the lock screen: GNOME turns
  user extensions off while the screen is locked.
- Text over 1 MB and images over 25 MB are skipped.

## Install

### Fedora (dnf repository)

```bash
sudo dnf config-manager addrepo --from-repofile=https://djshiye.github.io/clipperino/clipperino.repo
sudo dnf install clipperino
```

Then **log out and back in once** (GNOME on Wayland only discovers new
extensions at login) and turn it on in the **Extensions** app, or run:

```bash
gnome-extensions enable clipperino@djshiye.github.io
```

Packages and repository metadata are signed; dnf asks once to trust the key
([RPM-GPG-KEY-djshiye](https://djshiye.github.io/clipperino/RPM-GPG-KEY-djshiye)).

### Upgrading from 1.x

`sudo dnf upgrade` replaces the old app with the extension. Then enable the
extension as above. You can also:

- remove the AppIndicator extension if nothing else needs it;
- delete `~/.config/autostart/io.github.djshiye.Clipperino.desktop` if it is
  still there (1.x used it to start at login);
- delete the old history (`~/.local/share/clipperino/history.db` and
  `~/.local/share/clipperino/images/`). 2.0 starts with an empty history.

### Any distribution (manual)

Download `clipperino@djshiye.github.io.shell-extension.zip` from the
[latest release](https://github.com/djshiye/Clipperino/releases/latest), then:

```bash
gnome-extensions install clipperino@djshiye.github.io.shell-extension.zip
```

Log out and back in, then enable it as above.

### Requirements

GNOME Shell 50 (Fedora 44 and later). It is tested on GNOME 50.

## Develop

```
extension/
  extension.js     enable/disable: wires everything together
  prefs.js         settings window (libadwaita)
  stylesheet.css   menu styling on top of the shell theme
  lib/store.js     history in memory, written to private files
  lib/watcher.js   reads new clipboard contents from the shell
  lib/paster.js    puts entries back and sends the paste keystroke
  lib/indicator.js panel icon and menu
  lib/classify.js  pure helpers (no GNOME imports), unit tested
tests/             unit tests, run with Node
build-aux/         RPM spec, zip packer, dnf repository tooling
```

```bash
node --test tests/*.test.mjs           # unit tests
build-aux/pack.sh --install            # build the zip and install it for you
journalctl --user -f -o cat /usr/bin/gnome-shell   # see extension errors
```

On Wayland, reload the extension by logging out and in. For quicker loops,
run a nested shell with `dbus-run-session gnome-shell --devkit --wayland`.

Pushing a `v*` tag builds the noarch RPM and the extension zip on Fedora 44,
signs the RPM, publishes a GitHub release and refreshes the signed dnf
repository. The zip is the file to upload to extensions.gnome.org.

## License

MIT. See `LICENSE`.
