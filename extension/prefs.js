// Clipperino settings, shown by GNOME's Extensions app.

import Adw from 'gi://Adw';
import Gdk from 'gi://Gdk';
import Gio from 'gi://Gio';
import GObject from 'gi://GObject';
import Gtk from 'gi://Gtk';

import {ExtensionPreferences, gettext as _} from 'resource:///org/gnome/Shell/Extensions/js/extensions/prefs.js';

const EXPIRY = [
    {days: 0, label: () => _('Never')},
    {days: 1, label: () => _('After 1 Day')},
    {days: 7, label: () => _('After 7 Days')},
    {days: 30, label: () => _('After 30 Days')},
    {days: 90, label: () => _('After 90 Days')},
];

export default class ClipperinoPreferences extends ExtensionPreferences {
    fillPreferencesWindow(window) {
        const settings = this.getSettings();
        window.set_default_size(560, 680);
        window.search_enabled = false;

        const page = new Adw.PreferencesPage({
            title: _('Clipperino'),
            icon_name: 'edit-paste-symbolic',
        });
        window.add(page);

        // Shortcut
        const shortcutGroup = new Adw.PreferencesGroup({title: _('Shortcut')});
        shortcutGroup.add(new ShortcutRow(settings, 'toggle-history', _('Open Clipboard History')));
        page.add(shortcutGroup);

        // Pasting
        const pasteGroup = new Adw.PreferencesGroup({title: _('Pasting')});
        const pasteRow = new Adw.SwitchRow({
            title: _('Paste When Chosen'),
            subtitle: _('Pastes into the app you were using. When off, the entry is only copied.'),
        });
        settings.bind('paste-on-select', pasteRow, 'active', Gio.SettingsBindFlags.DEFAULT);
        pasteGroup.add(pasteRow);
        page.add(pasteGroup);

        // History
        const historyGroup = new Adw.PreferencesGroup({title: _('History')});
        const limitRow = new Adw.SpinRow({
            title: _('Entries to Keep'),
            subtitle: _('Pinned entries are always kept'),
            adjustment: new Gtk.Adjustment({lower: 10, upper: 1000, step_increment: 10, page_increment: 50}),
        });
        settings.bind('max-history', limitRow, 'value', Gio.SettingsBindFlags.DEFAULT);
        historyGroup.add(limitRow);

        const expiryRow = new Adw.ComboRow({
            title: _('Delete Unpinned Entries'),
            model: Gtk.StringList.new(EXPIRY.map(e => e.label())),
        });
        const syncExpiry = () => {
            const days = settings.get_uint('expire-days');
            const index = EXPIRY.findIndex(e => e.days === days);
            expiryRow.selected = index >= 0 ? index : 0;
        };
        syncExpiry();
        expiryRow.connect('notify::selected', () => {
            const days = EXPIRY[expiryRow.selected]?.days ?? 0;
            if (settings.get_uint('expire-days') !== days)
                settings.set_uint('expire-days', days);
        });
        settings.connect('changed::expire-days', syncExpiry);
        historyGroup.add(expiryRow);

        const imagesRow = new Adw.SwitchRow({
            title: _('Keep Copied Images'),
            subtitle: _('Screenshots and pictures you copy'),
        });
        settings.bind('record-images', imagesRow, 'active', Gio.SettingsBindFlags.DEFAULT);
        historyGroup.add(imagesRow);
        page.add(historyGroup);

        // Privacy
        const privacyGroup = new Adw.PreferencesGroup({
            title: _('Privacy'),
            description: _('History is stored only on this computer, readable only by you. ' +
                'Passwords copied from password managers are never saved.'),
        });
        const pauseRow = new Adw.SwitchRow({
            title: _('Pause Recording'),
            subtitle: _('Nothing you copy is saved while paused'),
        });
        settings.bind('pause-recording', pauseRow, 'active', Gio.SettingsBindFlags.DEFAULT);
        privacyGroup.add(pauseRow);
        page.add(privacyGroup);
    }
}

/** A row that shows a keyboard shortcut and lets the user record a new one. */
const ShortcutRow = GObject.registerClass(
class ShortcutRow extends Adw.ActionRow {
    _init(settings, key, title) {
        super._init({title, activatable: true});
        this._settings = settings;
        this._key = key;

        this._label = new Gtk.ShortcutLabel({
            disabled_text: _('Disabled'),
            valign: Gtk.Align.CENTER,
        });
        this.add_suffix(this._label);
        this.add_suffix(new Gtk.Image({icon_name: 'go-next-symbolic'}));
        this.connect('activated', () => this._edit());
        settings.connect(`changed::${key}`, () => this._sync());
        this._sync();
    }

    _sync() {
        this._label.accelerator = this._settings.get_strv(this._key)[0] ?? '';
    }

    _edit() {
        const dialog = new Adw.AlertDialog({
            heading: _('Set Shortcut'),
            body: _('Press the new shortcut, Escape to cancel, or Backspace to turn it off.'),
        });
        dialog.add_response('cancel', _('Cancel'));
        dialog.add_response('reset', _('Reset'));
        dialog.set_close_response('cancel');
        dialog.set_extra_child(new Gtk.Image({
            icon_name: 'preferences-desktop-keyboard-shortcuts-symbolic',
            pixel_size: 64,
            css_classes: ['dim-label'],
        }));

        const controller = new Gtk.EventControllerKey();
        controller.connect('key-pressed', (_c, keyval, keycode, state) => {
            let mask = state & Gtk.accelerator_get_default_mod_mask();
            mask &= ~Gdk.ModifierType.LOCK_MASK;
            if (mask === 0 && keyval === Gdk.KEY_Escape) {
                dialog.close();
                return Gdk.EVENT_STOP;
            }
            if (mask === 0 && keyval === Gdk.KEY_BackSpace) {
                this._settings.set_strv(this._key, []);
                dialog.close();
                return Gdk.EVENT_STOP;
            }
            if (!Gtk.accelerator_valid(keyval, mask) || mask === 0)
                return Gdk.EVENT_STOP;
            this._settings.set_strv(this._key, [Gtk.accelerator_name_with_keycode(null, keyval, keycode, mask)]);
            dialog.close();
            return Gdk.EVENT_STOP;
        });
        dialog.add_controller(controller);
        dialog.connect('response', (_d, response) => {
            if (response === 'reset')
                this._settings.reset(this._key);
        });
        dialog.present(this.get_root());
    }
});
