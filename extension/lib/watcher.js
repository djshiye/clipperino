// Watches the clipboard from inside GNOME Shell. The shell owns the
// clipboard, so no portal, permission dialog or "screen is being shared"
// indicator is involved.

import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';

import {chooseFormat, parseUriList} from './classify.js';

const CLIPBOARD = Meta.SelectionType.SELECTION_CLIPBOARD;

const MAX_TEXT_BYTES = 1024 * 1024;
const MAX_IMAGE_BYTES = 25 * 1024 * 1024;
// GNOME emits several owner changes per copy; read once they settle.
const SETTLE_MS = 80;

export class ClipboardWatcher {
    constructor(settings, store) {
        this._settings = settings;
        this._store = store;
        this._selection = global.display.get_selection();
        this._cancellable = new Gio.Cancellable();
        this._timeoutId = 0;
        this._ownerId = this._selection.connect('owner-changed', (_sel, type) => {
            if (type === CLIPBOARD)
                this._schedule();
        });
    }

    _schedule() {
        if (this._timeoutId)
            GLib.source_remove(this._timeoutId);
        this._timeoutId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, SETTLE_MS, () => {
            this._timeoutId = 0;
            this._read().catch(e => {
                if (!e.matches?.(Gio.IOErrorEnum, Gio.IOErrorEnum.CANCELLED))
                    console.warn(`Clipperino: could not read the clipboard (${e.message})`);
            });
            return GLib.SOURCE_REMOVE;
        });
    }

    async _read() {
        if (this._settings.get_boolean('pause-recording'))
            return;
        const mimes = this._selection.get_mimetypes(CLIPBOARD);
        const images = this._settings.get_boolean('record-images');
        let format = chooseFormat(mimes, images);
        if (format?.kind === 'files') {
            const bytes = await this._transfer(format.mime, MAX_TEXT_BYTES);
            const uris = bytes ? parseUriList(decode(bytes)) : [];
            if (uris.length > 0 && uris.every(u => u.startsWith('file://'))) {
                this._store.addFiles(uris);
                return;
            }
            // A browser's "Copy Link" can offer a URI list too: keep it as text.
            const notFiles = mimes.filter(m => m !== 'text/uri-list' && m !== 'x-special/gnome-copied-files');
            format = chooseFormat(notFiles, images);
        }
        if (!format || format.kind === 'files')
            return;

        if (format.kind === 'text') {
            const bytes = await this._transfer(format.mime, MAX_TEXT_BYTES);
            const text = bytes ? decode(bytes) : '';
            if (text.trim())
                this._store.addText(text);
        } else {
            const bytes = await this._transfer(format.mime, MAX_IMAGE_BYTES);
            const size = bytes && pngSize(bytes);
            if (size)
                this._store.addImage(bytes, size.width, size.height);
        }
    }

    /** Reads one MIME type of the clipboard; null if empty or over `limit`. */
    _transfer(mime, limit) {
        return new Promise((resolve, reject) => {
            const stream = Gio.MemoryOutputStream.new_resizable();
            this._selection.transfer_async(CLIPBOARD, mime, -1, stream, this._cancellable,
                (sel, res) => {
                    try {
                        sel.transfer_finish(res);
                        stream.close(null);
                    } catch (e) {
                        reject(e);
                        return;
                    }
                    const bytes = stream.steal_as_bytes();
                    const n = bytes.get_size();
                    resolve(n > 0 && n <= limit ? bytes : null);
                });
        });
    }

    destroy() {
        this._cancellable.cancel();
        if (this._timeoutId)
            GLib.source_remove(this._timeoutId);
        this._selection.disconnect(this._ownerId);
        this._selection = null;
    }
}

function decode(bytes) {
    return new TextDecoder('utf-8', {fatal: false}).decode(bytes.toArray()).replace(/\0+$/, '');
}

/** Width and height from a PNG header, or null if it is not a PNG. */
function pngSize(bytes) {
    const b = bytes.toArray();
    const sig = [0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a];
    if (b.length < 24 || sig.some((v, i) => b[i] !== v))
        return null;
    const view = new DataView(b.buffer, b.byteOffset, b.byteLength);
    return {width: view.getUint32(16), height: view.getUint32(20)};
}
