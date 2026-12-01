// Clipboard history: the list in memory, written through to private files.
//
// Layout under ~/.local/share/clipperino/extension/ (directory 0700):
//   history.json   every entry, newest first (file 0600)
//   images/        one PNG per image entry, named by content hash (files 0600)
//
// Clipboard content is never logged. Writes are batched (half a second) and
// flushed when the extension is disabled.

import GLib from 'gi://GLib';
import Gio from 'gi://Gio';
import GObject from 'gi://GObject';

import {classify, firstLines, preview, parseUriList, fileName} from './classify.js';

const FORMAT_VERSION = 1;
const SAVE_DELAY_MS = 500;
export const UNDO_SECONDS = 6;

export const ClipStore = GObject.registerClass({
    Signals: {'changed': {}},
}, class ClipStore extends GObject.Object {
    constructor(settings) {
        super();
        this._settings = settings;
        this._dir = GLib.build_filenamev([GLib.get_user_data_dir(), 'clipperino', 'extension']);
        this._imagesDir = GLib.build_filenamev([this._dir, 'images']);
        GLib.mkdir_with_parents(this._imagesDir, 0o700);
        // Tighten permissions even if the directories already existed.
        for (const d of [GLib.build_filenamev([GLib.get_user_data_dir(), 'clipperino']), this._dir, this._imagesDir])
            GLib.chmod(d, 0o700);
        this._file = Gio.File.new_for_path(GLib.build_filenamev([this._dir, 'history.json']));
        this._items = [];
        this._nextId = 1;
        this._saveId = 0;
        this._trash = null;
        this._load();
        this._prune();
    }

    get items() {
        return this._items;
    }

    imagePath(item) {
        return item.image ? GLib.build_filenamev([this._imagesDir, item.image]) : null;
    }

    /** Add text, files or an image; an equal entry moves to the top instead. */
    addText(text) {
        this._add({kind: 'text', text, hash: sha256(text)});
    }

    addFiles(uris) {
        const text = uris.join('\n');
        this._add({kind: 'files', text, hash: sha256(`files:${text}`)});
    }

    addImage(bytes, width, height) {
        const hash = GLib.compute_checksum_for_bytes(GLib.ChecksumType.SHA256, bytes);
        const existing = this._items.find(i => i.hash === hash);
        if (!existing) {
            const name = `${hash}.png`;
            const file = Gio.File.new_for_path(GLib.build_filenamev([this._imagesDir, name]));
            file.replace_contents_bytes_async(bytes, null, false,
                Gio.FileCreateFlags.PRIVATE | Gio.FileCreateFlags.REPLACE_DESTINATION, null,
                (f, res) => {
                    try {
                        f.replace_contents_finish(res);
                    } catch (e) {
                        console.warn(`Clipperino: an image could not be saved (${e.message})`);
                    }
                });
            this._add({kind: 'image', image: name, width, height, hash});
        } else {
            this._add({kind: 'image', hash});
        }
    }

    _add(entry) {
        const existing = this._items.find(i => i.hash === entry.hash);
        if (existing) {
            existing.time = Date.now();
            this._items = [existing, ...this._items.filter(i => i !== existing)];
        } else {
            const item = {id: this._nextId++, time: Date.now(), pinned: false, ...entry};
            decorate(item);
            this._items.unshift(item);
        }
        this._prune();
        this._changed();
    }

    togglePin(item) {
        item.pinned = !item.pinned;
        this._prune();
        this._changed();
    }

    /** Removes entries; they can be brought back with undo() for a few seconds. */
    remove(item) {
        this._trashItems([item]);
    }

    /** Removes every unpinned entry; pinned ones stay. Undoable like remove(). */
    clearUnpinned() {
        this._trashItems(this._items.filter(i => !i.pinned));
    }

    get canUndo() {
        return this._trash !== null;
    }

    /** How many entries undo() would bring back. */
    get undoCount() {
        return this._trash?.items.length ?? 0;
    }

    /** Puts the last removed entries back where they were. */
    undo() {
        if (!this._trash)
            return;
        const {items, timeoutId} = this._trash;
        GLib.source_remove(timeoutId);
        this._trash = null;
        const known = new Set(this._items.map(i => i.hash));
        this._items.push(...items.filter(i => !known.has(i.hash)));
        this._items.sort((a, b) => b.time - a.time);
        this._changed();
    }

    _trashItems(items) {
        if (items.length === 0)
            return;
        this._commitTrash();
        const gone = new Set(items);
        this._items = this._items.filter(i => !gone.has(i));
        // Image files stay on disk until the undo window closes.
        const timeoutId = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, UNDO_SECONDS, () => {
            this._trash.timeoutId = 0;
            this._commitTrash();
            this.emit('changed');
            return GLib.SOURCE_REMOVE;
        });
        this._trash = {items, timeoutId};
        this._changed();
    }

    _commitTrash() {
        if (!this._trash)
            return;
        const {items, timeoutId} = this._trash;
        if (timeoutId)
            GLib.source_remove(timeoutId);
        this._trash = null;
        items.forEach(i => this._deleteImageIfUnused(i));
    }

    /** Drops expired and over-limit unpinned entries. */
    _prune() {
        const max = this._settings.get_uint('max-history');
        const days = this._settings.get_uint('expire-days');
        const cutoff = days > 0 ? Date.now() - days * 24 * 3600 * 1000 : 0;
        let unpinned = 0;
        const keep = [];
        const gone = [];
        for (const item of this._items) {
            if (item.pinned) {
                keep.push(item);
            } else if (item.time >= cutoff && unpinned < max) {
                unpinned++;
                keep.push(item);
            } else {
                gone.push(item);
            }
        }
        if (gone.length === 0)
            return false;
        this._items = keep;
        gone.forEach(i => this._deleteImageIfUnused(i));
        return true;
    }

    /** Called hourly and when the limits change. */
    prune() {
        if (this._prune())
            this._changed();
    }

    _deleteImageIfUnused(item) {
        if (!item.image || this._items.some(i => i.image === item.image))
            return;
        try {
            Gio.File.new_for_path(this.imagePath(item)).delete(null);
        } catch {
            // Already gone.
        }
    }

    _changed() {
        this.emit('changed');
        if (!this._saveId) {
            this._saveId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, SAVE_DELAY_MS, () => {
                this._saveId = 0;
                this._save();
                return GLib.SOURCE_REMOVE;
            });
        }
    }

    _load() {
        let data;
        try {
            const [, contents] = this._file.load_contents(null);
            data = JSON.parse(new TextDecoder().decode(contents));
        } catch (e) {
            if (!e.matches?.(Gio.IOErrorEnum, Gio.IOErrorEnum.NOT_FOUND))
                console.warn(`Clipperino: history could not be read, starting empty (${e.message})`);
            return;
        }
        if (data?.version !== FORMAT_VERSION || !Array.isArray(data.items))
            return;
        for (const raw of data.items) {
            const item = sanitize(raw);
            if (!item)
                continue;
            if (item.kind === 'image' && !GLib.file_test(this.imagePath(item), GLib.FileTest.EXISTS))
                continue;
            item.id = this._nextId++;
            decorate(item);
            this._items.push(item);
        }
    }

    _save(sync = false) {
        const items = this._items.map(({kind, text, image, width, height, hash, time, pinned}) =>
            ({kind, text, image, width, height, hash, time, pinned}));
        const json = new TextEncoder().encode(JSON.stringify({version: FORMAT_VERSION, items}));
        const flags = Gio.FileCreateFlags.PRIVATE | Gio.FileCreateFlags.REPLACE_DESTINATION;
        const fail = e => console.warn(`Clipperino: history could not be saved (${e.message})`);
        if (sync) {
            try {
                this._file.replace_contents(json, null, false, flags, null);
            } catch (e) {
                fail(e);
            }
            return;
        }
        this._file.replace_contents_bytes_async(new GLib.Bytes(json), null, false, flags, null,
            (f, res) => {
                try {
                    f.replace_contents_finish(res);
                } catch (e) {
                    fail(e);
                }
            });
    }

    destroy() {
        this._commitTrash();
        if (this._saveId) {
            GLib.source_remove(this._saveId);
            this._saveId = 0;
            this._save(true);
        }
        this._items = [];
    }
});

function sha256(text) {
    return GLib.compute_checksum_for_string(GLib.ChecksumType.SHA256, text, -1);
}

/** Accepts only well-formed entries from disk. */
function sanitize(raw) {
    if (!raw || typeof raw !== 'object' || typeof raw.hash !== 'string')
        return null;
    const time = Number.isFinite(raw.time) ? raw.time : Date.now();
    const pinned = raw.pinned === true;
    if ((raw.kind === 'text' || raw.kind === 'files') && typeof raw.text === 'string')
        return {kind: raw.kind, text: raw.text, hash: raw.hash, time, pinned};
    if (raw.kind === 'image' && typeof raw.image === 'string' && /^[0-9a-f]{64}\.png$/.test(raw.image)) {
        return {kind: 'image', image: raw.image, hash: raw.hash, time, pinned,
            width: raw.width | 0, height: raw.height | 0};
    }
    return null;
}

/** Display fields, derived and never saved. */
function decorate(item) {
    if (item.kind === 'text') {
        Object.assign(item, classify(item.text));
        [item.title, item.snippet] = firstLines(item.text);
        item.search = item.text;
    } else if (item.kind === 'files') {
        const names = parseUriList(item.text).map(fileName);
        item.flavor = 'files';
        item.count = names.length;
        item.title = preview(names.join(', '));
        item.search = names.join(' ');
    } else {
        item.flavor = 'image';
        item.title = '';
        item.search = '';
    }
}
