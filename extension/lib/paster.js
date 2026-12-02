// Puts an entry back on the clipboard and, if wanted, pastes it into the
// window that had focus, using the shell's own virtual keyboard.

import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import St from 'gi://St';

import {isTerminal, parseUriList} from './classify.js';

const KEY_GAP_MS = 12;

export class Paster {
    constructor(store) {
        this._store = store;
        // The stage's backend (the global default backend is gone in GNOME 51).
        this._keyboard = global.stage.context.get_backend().get_default_seat()
            .create_virtual_device(Clutter.InputDeviceType.KEYBOARD_DEVICE);
        this._timeouts = new Set();
    }

    /** Copies `item` to the clipboard. Returns false if its image is gone. */
    copy(item) {
        const clipboard = St.Clipboard.get_default();
        if (item.kind === 'text') {
            clipboard.set_text(St.ClipboardType.CLIPBOARD, item.text);
        } else if (item.kind === 'files') {
            const uris = parseUriList(item.text).join('\r\n');
            clipboard.set_content(St.ClipboardType.CLIPBOARD, 'text/uri-list',
                new GLib.Bytes(new TextEncoder().encode(`${uris}\r\n`)));
        } else {
            try {
                const [, data] = Gio.File.new_for_path(this._store.imagePath(item)).load_contents(null);
                clipboard.set_content(St.ClipboardType.CLIPBOARD, 'image/png', new GLib.Bytes(data));
            } catch {
                return false;
            }
        }
        return true;
    }

    /** Sends Ctrl+V (Ctrl+Shift+V in terminals) to the focused window. */
    pasteIntoFocusedWindow() {
        const wmClass = global.display.focus_window?.get_wm_class() ?? '';
        const keys = isTerminal(wmClass)
            ? [Clutter.KEY_Control_L, Clutter.KEY_Shift_L, Clutter.KEY_v]
            : [Clutter.KEY_Control_L, Clutter.KEY_v];
        const events = [
            ...keys.map(k => [k, Clutter.KeyState.PRESSED]),
            ...keys.slice().reverse().map(k => [k, Clutter.KeyState.RELEASED]),
        ];
        // Small gaps so every app sees the modifier before the letter.
        events.forEach(([key, state], i) => this._later(i * KEY_GAP_MS, () =>
            this._keyboard.notify_keyval(GLib.get_monotonic_time(), key, state)));
    }

    /** Runs `fn` after `ms`; cancelled if the extension is disabled first. */
    after(ms, fn) {
        this._later(ms, fn);
    }

    _later(ms, fn) {
        const id = GLib.timeout_add(GLib.PRIORITY_HIGH, ms, () => {
            this._timeouts.delete(id);
            fn();
            return GLib.SOURCE_REMOVE;
        });
        this._timeouts.add(id);
    }

    destroy() {
        const interrupted = this._timeouts.size > 0;
        this._timeouts.forEach(id => GLib.source_remove(id));
        this._timeouts.clear();
        // Never leave a modifier held down if disabled mid-paste.
        if (interrupted) {
            for (const key of [Clutter.KEY_v, Clutter.KEY_Shift_L, Clutter.KEY_Control_L])
                this._keyboard.notify_keyval(GLib.get_monotonic_time(), key, Clutter.KeyState.RELEASED);
        }
        this._keyboard = null;
    }
}
