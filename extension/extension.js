// Clipperino: clipboard history built into GNOME Shell.

import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';

import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {ClipStore} from './lib/store.js';
import {ClipboardWatcher} from './lib/watcher.js';
import {Paster} from './lib/paster.js';
import {ClipIndicator} from './lib/indicator.js';

const PRUNE_INTERVAL_S = 3600;

export default class ClipperinoExtension extends Extension {
    enable() {
        this._settings = this.getSettings();
        this.icon = Gio.icon_new_for_string(`${this.path}/icons/clipperino-symbolic.svg`);

        this._store = new ClipStore(this._settings);
        this._watcher = new ClipboardWatcher(this._settings, this._store);
        this._paster = new Paster(this._store);
        this._indicator = new ClipIndicator(this, this._store, this._paster);
        Main.panel.addToStatusArea(this.uuid, this._indicator);

        Main.wm.addKeybinding('toggle-history', this._settings,
            Meta.KeyBindingFlags.IGNORE_AUTOREPEAT,
            Shell.ActionMode.NORMAL | Shell.ActionMode.OVERVIEW | Shell.ActionMode.POPUP,
            () => this._indicator.toggle());

        this._settings.connectObject(
            'changed::max-history', () => this._store.prune(),
            'changed::expire-days', () => this._store.prune(),
            this);
        this._pruneId = GLib.timeout_add_seconds(GLib.PRIORITY_LOW, PRUNE_INTERVAL_S, () => {
            this._store.prune();
            return GLib.SOURCE_CONTINUE;
        });
    }

    disable() {
        // Also runs when the screen locks (session-modes is not set), so the
        // history is never shown or recorded on the lock screen.
        Main.wm.removeKeybinding('toggle-history');
        GLib.source_remove(this._pruneId);
        this._settings.disconnectObject(this);
        this._indicator.destroy();
        this._watcher.destroy();
        this._paster.destroy();
        this._store.destroy();
        this._indicator = this._watcher = this._paster = this._store = null;
        this._settings = null;
        this.icon = null;
    }
}
