%global uuid clipperino@djshiye.github.io
%global schema org.gnome.shell.extensions.clipperino
%global extdir %{_datadir}/gnome-shell/extensions/%{uuid}
# Oldest GNOME Shell the package is installable on. Keep in step with "shell-version" in metadata.json.
%global min_shell 51

# The one source of truth for the version is "version-name" in the extension's metadata.json. It is read
# here when the spec is parsed (rpmbuild and rpmspec run from the repository root, as the Release workflow
# does); `--define "clipperino_version X"` overrides it. %%check refuses a package whose metadata.json differs.
%{!?clipperino_version:%global clipperino_version %{lua:
local f = assert(io.open("extension/metadata.json"), "run rpmbuild from the repository root")
local v = f:read("*a"):match('"version%-name"%s*:%s*"([0-9.]+)"')
f:close()
assert(v, "no version-name in metadata.json")
print(v)}}

Name:           clipperino
Version:        %{clipperino_version}
Release:        1%{?dist}
Summary:        Clipboard history built into GNOME Shell

License:        MIT
URL:            https://github.com/djshiye/clipperino
# git archive of the repository, with the prefix clipperino-<version>/
Source0:        %{name}-%{version}.tar.gz

BuildArch:      noarch
# glib-compile-schemas, for the schema check in %%check
BuildRequires:  glib2

Requires:       gnome-shell >= %{min_shell}
# glib2's file trigger compiles the schema installed below into gschemas.compiled
Requires:       glib2
# The package puts the app icon in hicolor
Requires:       hicolor-icon-theme
# Clipperino 1.x was a standalone GTK app that needed this for its tray icon.
# The extension draws its own panel icon.
Obsoletes:      clipped < 1.1.0
Provides:       clipped = %{version}-%{release}
# Elite below 0.2.0 carried its own copy of Clipperino's files; from 0.2.0 on it depends on this
# package instead. Without this, dnf would stop with a file conflict.
Conflicts:      elite < 0.2.0

%description
Clipperino keeps a history of the text, links, images and files you copy and
pastes any of them back into the app you are using. It is a GNOME Shell
extension: it lives in the top bar, opens with Super+Shift+V, and reads the
clipboard from inside the shell, so there is no permission dialog, no
"screen is being shared" indicator and no background app.

After installing, log out and back in once, then turn it on in the
Extensions app or with: gnome-extensions enable %{uuid}

The package also installs /etc/yum.repos.d/clipperino.repo and the key its packages are signed
with, so `dnf upgrade` brings new versions.

%prep
%autosetup -n %{name}-%{version}

%build
# Nothing to build: the extension is JavaScript loaded by GNOME Shell.

%install
sh packaging/install-tree.sh "$PWD" %{buildroot}
# Where `dnf upgrade` finds new versions, and the public key its packages are signed with.
# The key keeps the file name earlier versions of this package gave it.
install -Dpm 0644 packaging/%{name}.repo %{buildroot}%{_sysconfdir}/yum.repos.d/%{name}.repo
install -Dpm 0644 packaging/RPM-GPG-KEY-%{name} %{buildroot}%{_sysconfdir}/pki/rpm-gpg/RPM-GPG-KEY-djshiye-%{name}

%check
cd %{buildroot}%{extdir}
for f in extension.js prefs.js metadata.json stylesheet.css; do test -f "$f"; done
grep -q '"uuid": "%{uuid}"' metadata.json
grep -q '"version-name": "%{version}"' metadata.json
# the schema is installed system-wide, not inside the extension
test ! -e schemas
glib-compile-schemas --strict --dry-run %{buildroot}%{_datadir}/glib-2.0/schemas

%files
%license LICENSE
%doc README.md CHANGELOG.md
%{extdir}/
%{_datadir}/glib-2.0/schemas/%{schema}.gschema.xml
%{_datadir}/icons/hicolor/scalable/apps/io.github.djshiye.Clipperino.svg
# Plain %%config, not noreplace: an upgrade replaces an older hand-added copy
# (saved as .rpmorig/.rpmsave), which is how users of the old per-Fedora
# repository move to the signed one.
%config %{_sysconfdir}/yum.repos.d/%{name}.repo
%{_sysconfdir}/pki/rpm-gpg/RPM-GPG-KEY-djshiye-%{name}

%changelog
* Sat Dec 19 2026 Dino Klisura <115914552+djshiye@users.noreply.github.com> - 2.1.0-1
- Also built for Ubuntu (.deb) and Arch Linux, and signed on the owner's own PC
- Needs GNOME Shell 51 or later (GNOME 50 is no longer supported)
- Installs the app icon, and Elite 0.2.0 and later uses this package instead of its own copy

* Fri Dec 18 2026 Dino Klisura <115914552+djshiye@users.noreply.github.com> - 2.0.3-1
- Fix the history menu lagging when it opens

* Fri Dec 04 2026 Dino Klisura <115914552+djshiye@users.noreply.github.com> - 2.0.2-1
- Open the history menu much faster

* Wed Dec 02 2026 Dino Klisura <115914552+djshiye@users.noreply.github.com> - 2.0.1-1
- Fix the extension failing to start on GNOME 51

* Tue Dec 01 2026 Dino Klisura <115914552+djshiye@users.noreply.github.com> - 2.0.0-1
- Rebuilt as a GNOME Shell extension: no permission dialog, no sharing
  indicator, no background app, native panel icon and menu
- Settings in the Extensions app; history kept in private files

* Wed Nov 04 2026 Dino Klisura <115914552+djshiye@users.noreply.github.com> - 1.4.0-1
- Signed packages and dnf repository; one package for every Fedora release
- The package installs its own repository file and signing key
- Recommend the AppIndicator extension, which shows the status icon on GNOME

* Tue Sep 29 2026 djshiye <dreamfantom16@gmail.com> - 1.3.2-1
- Reconnect clipboard access after GNOME ends the permission session
- Flatpak manifest and store screenshots

* Tue Sep 29 2026 djshiye <dreamfantom16@gmail.com> - 1.3.1-1
- Tidier status icon menu: fewer rows, shorter labels, fewer icons
- Square-cropped image thumbnails in the status icon menu

* Tue Sep 29 2026 djshiye <dreamfantom16@gmail.com> - 1.3.0-1
- Images gallery, filter chips and media cards for image clips
- Day sections, type icons, colour swatches and hover previews
- Sharp full-size image previews; transparency shown as a checkerboard

* Tue Sep 29 2026 djshiye <dreamfantom16@gmail.com> - 1.2.0-1
- Pause recording and automatic deletion of old unpinned clips
- Paste copied files as files; search the full text of clips
- Fix row menu actions after the list changes; wire the status icon switch
- Reconnect or ask again when the clipboard permission session ends

* Tue Sep 29 2026 djshiye <dreamfantom16@gmail.com> - 1.1.0-1
- Rename from Clipped to Clipperino
- Open the tray menu immediately on click

* Mon Sep 28 2026 djshiye <dreamfantom16@gmail.com> - 1.0.0-1
- Rewrite in Rust with GTK 4 and libadwaita for GNOME on Wayland
