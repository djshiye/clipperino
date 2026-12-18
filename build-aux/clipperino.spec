%global uuid clipperino@djshiye.github.io
%global schema org.gnome.shell.extensions.clipperino

Name:           clipperino
Version:        2.0.3
Release:        1%{?dist}
Summary:        Clipboard history built into GNOME Shell

License:        MIT
URL:            https://github.com/djshiye/Clipperino
Source0:        %{url}/releases/download/v%{version}/%{name}-%{version}.tar.gz
# The public package signing key; CI exports it from the signing secret.
Source1:        RPM-GPG-KEY-djshiye

BuildArch:      noarch
BuildRequires:  glib2
BuildRequires:  nodejs

Requires:       gnome-shell >= 50
# Clipperino 1.x was a standalone GTK app that needed this for its tray icon.
# The extension draws its own panel icon.
Obsoletes:      clipped < 1.1.0
Provides:       clipped = %{version}-%{release}

%description
Clipperino keeps a history of the text, links, images and files you copy and
pastes any of them back into the app you are using. It is a GNOME Shell
extension: it lives in the top bar, opens with Super+Shift+V, and reads the
clipboard from inside the shell, so there is no permission dialog, no
"screen is being shared" indicator and no background app.

After installing, log out and back in once, then turn it on in the
Extensions app or with: gnome-extensions enable %{uuid}

%prep
%autosetup -n %{name}-%{version}

%build
# Nothing to build: the extension is JavaScript loaded by GNOME Shell.

%install
install -d %{buildroot}%{_datadir}/gnome-shell/extensions/%{uuid}
cp -pr extension/metadata.json extension/extension.js extension/prefs.js \
       extension/stylesheet.css extension/lib extension/icons \
       %{buildroot}%{_datadir}/gnome-shell/extensions/%{uuid}/
install -Dpm 0644 extension/schemas/%{schema}.gschema.xml \
       %{buildroot}%{_datadir}/glib-2.0/schemas/%{schema}.gschema.xml
# The DNF repository definition and its signing key, so the repository keeps itself configured.
install -Dpm 0644 build-aux/%{name}.repo %{buildroot}%{_sysconfdir}/yum.repos.d/%{name}.repo
install -Dpm 0644 %{SOURCE1} %{buildroot}%{_sysconfdir}/pki/rpm-gpg/RPM-GPG-KEY-djshiye-%{name}

%check
glib-compile-schemas --strict --dry-run extension/schemas
node --test tests/*.test.mjs

%files
%license LICENSE
%doc README.md CHANGELOG.md
%{_datadir}/gnome-shell/extensions/%{uuid}/
%{_datadir}/glib-2.0/schemas/%{schema}.gschema.xml
# Plain %%config, not noreplace: an upgrade replaces an older hand-added copy
# (saved as .rpmorig/.rpmsave), which is how users of the old per-Fedora
# repository move to the signed one.
%config %{_sysconfdir}/yum.repos.d/%{name}.repo
%{_sysconfdir}/pki/rpm-gpg/RPM-GPG-KEY-djshiye-%{name}

%changelog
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
