// The panel icon and its menu: search, filters, the history list and a
// footer. Built from GNOME Shell's own popup menu pieces so it looks and
// behaves like the system menus next to it.

import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import GObject from 'gi://GObject';
import Pango from 'gi://Pango';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as PanelMenu from 'resource:///org/gnome/shell/ui/panelMenu.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';
import {ensureActorVisibleInScrollView} from 'resource:///org/gnome/shell/misc/animationUtils.js';
import {gettext as _, ngettext} from 'resource:///org/gnome/shell/extensions/extension.js';

import {daySection, matches, timeAgo} from './classify.js';

const MAX_ROWS = 120;
// Every row on show costs time in each frame of the opening animation, even
// the ones scrolled out of view, so the menu opens with a page of rows and
// adds the next page as you scroll near the end. Rows are kept from one
// change to the next: a copy makes one new row instead of a new list.
const PAGE_ROWS = 20;
// Start adding the next page this far (in pixels) before the end.
const PAGE_AHEAD_PX = 600;
// History changes while the menu is closed are rebuilt shortly afterwards,
// so the menu is ready before it is opened.
const PRERENDER_DELAY_MS = 400;
const CONFIRM_MS = 4000;
// Wait for the menu to close and focus to return before pasting.
const PASTE_DELAY_MS = 120;

const FILTERS = [
    {id: 'all', label: () => _('All')},
    {id: 'text', label: () => _('Text')},
    {id: 'image', label: () => _('Images')},
    {id: 'files', label: () => _('Files')},
];

const SECTION_TITLES = {
    pinned: () => _('Pinned'),
    today: () => _('Today'),
    yesterday: () => _('Yesterday'),
    week: () => _('This Week'),
    earlier: () => _('Earlier'),
};

const FLAVOR_ICONS = {
    plain: 'text-x-generic-symbolic',
    link: 'web-browser-symbolic',
    email: 'mail-unread-symbolic',
    code: 'utilities-terminal-symbolic',
    files: 'folder-symbolic',
};

function dateTime(time) {
    return GLib.DateTime.new_from_unix_local(Math.floor(time / 1000));
}

/** "Just now", "5 min ago", "Yesterday, 14:32", "Mon, 09:10", "23 Nov". */
function whenLabel(time) {
    const ago = timeAgo(time);
    if (ago?.unit === 'now')
        return _('Just now');
    if (ago?.unit === 'min')
        return ngettext('%d min ago', '%d min ago', ago.n).format(ago.n);
    const section = daySection(time);
    const dt = dateTime(time);
    if (section === 'today')
        return dt.format('%R');
    if (section === 'yesterday')
        return _('Yesterday, %s').format(dt.format('%R'));
    if (section === 'week')
        return dt.format('%a, %R');
    return dt.format('%e %b').trim();
}

/** Whether whenLabel() gives a time that changes by the minute. */
function isRelative(time) {
    const unit = timeAgo(time)?.unit;
    return unit === 'now' || unit === 'min';
}

/** Changes at midnight, when "Today" and "Yesterday" headers move. */
function dayKey() {
    return GLib.DateTime.new_now_local().format('%F');
}

function caption(item) {
    const parts = [];
    switch (item.flavor) {
    case 'link': parts.push(item.domain); break;
    case 'email': parts.push(_('Email')); break;
    case 'color': parts.push(_('Colour')); break;
    case 'code': parts.push(_('Code')); break;
    case 'files':
        parts.push(ngettext('%d file', '%d files', item.count).format(item.count));
        break;
    case 'image':
        parts.push(item.width && item.height ? `${item.width} × ${item.height}` : _('Image'));
        break;
    }
    parts.push(whenLabel(item.time));
    return parts.join('  ·  ');
}

function label(text, styleClass, props = {}) {
    const l = new St.Label({text, style_class: styleClass, ...props});
    l.clutter_text.ellipsize = Pango.EllipsizeMode.END;
    return l;
}

const ClipRow = GObject.registerClass(
class ClipRow extends PopupMenu.PopupBaseMenuItem {
    _init(item, store, callbacks) {
        super._init({style_class: `clipperino-row clipperino-row-${item.kind}`});
        this.item = item;
        this._store = store;
        this._callbacks = callbacks;
        this._pinned = item.pinned;
        this._time = item.time;
        this._previewPath = null;
        this.accessible_name = item.kind === 'image' ? _('Image') : item.title;

        this._pin = this._makeButton('view-pin-symbolic',
            item.pinned ? _('Unpin') : _('Pin'), () => callbacks.pin(item));
        if (item.pinned)
            this._pin.add_style_class_name('pinned');
        this._delete = this._makeButton('window-close-symbolic', _('Delete'), () => callbacks.remove(item));

        if (item.kind === 'image')
            this._buildImage(item, store);
        else
            this._buildText(item);

        // A click on the pin or delete button must not also choose the row.
        this._clickGesture?.connect('may-recognize', () => {
            const {x, y} = this._clickGesture.get_coords_abs();
            const target = global.stage.get_actor_at_pos(Clutter.PickMode.REACTIVE, x, y);
            return ![this._pin, this._delete].some(b => b.visible && b.contains(target));
        });

        this.connect('notify::hover', () => this._syncButtons());
        this.connect('notify::active', () => this._syncButtons());
        this._syncButtons();
    }

    _buildText(item) {
        this.add_child(this._makeTile(item));

        const text = new St.BoxLayout({
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
            y_align: Clutter.ActorAlign.CENTER,
            style_class: 'clipperino-row-text',
        });
        const mono = item.flavor === 'code' ? ' clipperino-mono' : '';
        text.add_child(label(item.title, `clipperino-title${mono}`));
        if (item.snippet)
            text.add_child(label(item.snippet, `clipperino-snippet${mono}`));
        text.add_child(this._caption = label('', 'clipperino-caption'));
        this.refreshCaption();
        this.add_child(text);
        this.add_child(this._buttonBox());
    }

    /** Images get a wide preview card with the details underneath. */
    _buildImage(item, store) {
        const box = new St.BoxLayout({
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
            style_class: 'clipperino-image-box',
        });
        box.add_child(this._card = new St.Bin({
            style_class: 'clipperino-image-card',
            x_expand: true,
        }));
        this._syncCard();
        const meta = new St.BoxLayout({style_class: 'clipperino-image-meta', x_expand: true});
        meta.add_child(new St.Icon({icon_name: 'image-x-generic-symbolic', style_class: 'clipperino-meta-icon'}));
        meta.add_child(this._caption = label('', 'clipperino-caption', {
            x_expand: true, y_align: Clutter.ActorAlign.CENTER,
        }));
        this.refreshCaption();
        meta.add_child(this._buttonBox());
        box.add_child(meta);
        this.add_child(box);
    }

    _syncCard() {
        const path = this._store.previewPath(this.item);
        if (path === this._previewPath)
            return;
        this._previewPath = path;
        this._card.style = `background-image: url("${GLib.filename_to_uri(path, null)}");`;
    }

    /** Catches up with a pin, a new copy time or a finished preview. */
    update() {
        const item = this.item;
        if (item.pinned !== this._pinned) {
            this._pinned = item.pinned;
            this._pin.accessible_name = item.pinned ? _('Unpin') : _('Pin');
            if (item.pinned)
                this._pin.add_style_class_name('pinned');
            else
                this._pin.remove_style_class_name('pinned');
            this._syncButtons();
        }
        if (item.time !== this._time) {
            this._time = item.time;
            this.refreshCaption();
        }
        if (this._card)
            this._syncCard();
    }

    /** True while the caption counts minutes ("5 min ago") and goes stale. */
    get relative() {
        return this._relative;
    }

    /** Refreshes "5 min ago" without rebuilding the row. */
    refreshCaption() {
        const text = caption(this.item);
        this._relative = isRelative(this.item.time);
        if (this._caption.text !== text)
            this._caption.text = text;
    }

    _makeTile(item) {
        if (item.flavor === 'color') {
            return new St.Bin({
                style_class: 'clipperino-tile clipperino-swatch',
                style: `background-color: ${item.color};`,
                y_align: Clutter.ActorAlign.CENTER,
            });
        }
        return new St.Bin({
            style_class: `clipperino-tile clipperino-tile-${item.flavor}`,
            y_align: Clutter.ActorAlign.CENTER,
            child: new St.Icon({icon_name: FLAVOR_ICONS[item.flavor], style_class: 'clipperino-tile-icon'}),
        });
    }

    _buttonBox() {
        const box = new St.BoxLayout({style_class: 'clipperino-row-buttons', y_align: Clutter.ActorAlign.CENTER});
        box.add_child(this._pin);
        box.add_child(this._delete);
        return box;
    }

    _makeButton(iconName, accessibleName, onClick) {
        const button = new St.Button({
            style_class: 'clipperino-row-button',
            child: new St.Icon({icon_name: iconName}),
            accessible_name: accessibleName,
            can_focus: false,
            y_align: Clutter.ActorAlign.CENTER,
        });
        button.connect('clicked', () => {
            onClick();
            return Clutter.EVENT_STOP;
        });
        return button;
    }

    _syncButtons() {
        const show = this.hover || this.active;
        this._delete.visible = show;
        this._pin.visible = show || this.item.pinned;
    }

    vfunc_key_focus_in() {
        super.vfunc_key_focus_in();
        this._callbacks.focus(this);
    }

    vfunc_key_press_event(event) {
        const symbol = event.get_key_symbol();
        const state = event.get_state();
        const ctrl = (state & Clutter.ModifierType.CONTROL_MASK) !== 0;
        if (symbol === Clutter.KEY_Delete || symbol === Clutter.KEY_KP_Delete) {
            this._callbacks.remove(this.item);
            return Clutter.EVENT_STOP;
        }
        if (ctrl && (symbol === Clutter.KEY_p || symbol === Clutter.KEY_P)) {
            this._callbacks.pin(this.item);
            return Clutter.EVENT_STOP;
        }
        // The base class ignores Return with a modifier; Shift+Return copies only.
        if ((symbol === Clutter.KEY_Return || symbol === Clutter.KEY_KP_Enter) &&
            (state & Clutter.ModifierType.SHIFT_MASK)) {
            this.activate(event);
            return Clutter.EVENT_STOP;
        }
        const ch = String.fromCodePoint(Clutter.keysym_to_unicode(symbol) || 0);
        if (!ctrl && ch > ' ' && ch !== '\x7f') {
            this._callbacks.type(ch);
            return Clutter.EVENT_STOP;
        }
        if (symbol === Clutter.KEY_BackSpace) {
            this._callbacks.type('\b');
            return Clutter.EVENT_STOP;
        }
        return super.vfunc_key_press_event(event);
    }
});

/** A small rounded key, as in "↵ Paste". */
function keycap(text) {
    return new St.Label({text, style_class: 'clipperino-keycap', y_align: Clutter.ActorAlign.CENTER});
}

function iconButton(iconName, accessibleName, extraClass = '') {
    return new St.Button({
        style_class: `clipperino-icon-button ${extraClass}`.trim(),
        can_focus: true,
        accessible_name: accessibleName,
        child: new St.BoxLayout({style_class: 'clipperino-icon-button-box'}),
        y_align: Clutter.ActorAlign.CENTER,
    });
}

export const ClipIndicator = GObject.registerClass(
class ClipIndicator extends PanelMenu.Button {
    _init(extension, store, paster) {
        super._init(0.5, _('Clipboard History'));
        this._ext = extension;
        this._settings = extension.getSettings();
        this._store = store;
        this._paster = paster;
        this._filter = 'all';
        this._pendingPaste = false;
        this._confirmId = 0;
        this._focusLaterId = 0;
        this._items = [];
        this._shown = 0;
        this._rows = new Map();
        this._headers = new Map();
        this._rowCallbacks = {
            pin: item => this._store.togglePin(item),
            remove: item => this._removeAndRefocus(item),
            type: ch => this._typeIntoSearch(ch),
            focus: row => ensureActorVisibleInScrollView(this._scroll, row),
        };
        this._prerenderId = 0;
        this._keepItem = null;
        this._quiet = false;
        this._renderedDay = '';
        this._dirty = true;

        this._icon = new St.Icon({style_class: 'system-status-icon clipperino-panel-icon'});
        this.add_child(this._icon);
        this._iconOn = Gio.icon_new_for_string(`${extension.path}/icons/clipperino-symbolic.svg`);
        this._iconPaused = Gio.icon_new_for_string(`${extension.path}/icons/clipperino-paused-symbolic.svg`);

        // Left click opens the menu; middle click pauses or resumes recording.
        this._clickGesture?.set_required_button?.(Clutter.BUTTON_PRIMARY);
        const middle = new Clutter.ClickGesture({required_button: Clutter.BUTTON_MIDDLE});
        middle.connect('recognize', () => this._togglePause());
        this.add_action(middle);

        this.menu.actor.add_style_class_name('clipperino-menu');
        this._buildHeader();
        this._buildList();
        this._buildFooter();

        this.menu.connect('open-state-changed', (_m, open) => this._onOpenChanged(open));
        this.menu.actor.connect('key-press-event', (_a, event) => this._onMenuKey(event));

        store.connectObject(
            'changed', () => this._invalidate(),
            'preview-ready', () => this._invalidate(),
            this);
        this._settings.connectObject(
            'changed::pause-recording', () => this._syncPause(),
            'changed::paste-on-select', () => this._syncHints(),
            this);
        this._syncPause(); // also builds the list in the background
        this._syncHints();
    }

    // ── Building ───────────────────────────────────────────────────────

    _buildHeader() {
        const header = new PopupMenu.PopupBaseMenuItem({
            reactive: false, can_focus: false, style_class: 'clipperino-header',
        });
        const box = new St.BoxLayout({orientation: Clutter.Orientation.VERTICAL, x_expand: true});
        header.add_child(box);

        this._search = new St.Entry({
            style_class: 'clipperino-search',
            hint_text: _('Search clipboard'),
            can_focus: true,
            x_expand: true,
            primary_icon: new St.Icon({icon_name: 'edit-find-symbolic', style_class: 'clipperino-search-icon'}),
        });
        this._clearSearchIcon = new St.Icon({icon_name: 'edit-clear-symbolic', style_class: 'clipperino-search-icon'});
        this._search.connect('secondary-icon-clicked', () => this._search.set_text(''));
        this._search.clutter_text.connect('text-changed', () => {
            this._search.set_secondary_icon(this._search.get_text() ? this._clearSearchIcon : null);
            if (!this._quiet)
                this._render();
        });
        this._search.clutter_text.connect('key-press-event', (_a, event) => this._onSearchKey(event));
        box.add_child(this._search);

        const chips = new St.BoxLayout({style_class: 'clipperino-chips', x_expand: true});
        this._chips = new Map();
        FILTERS.forEach(({id, label: text}, i) => {
            const content = new St.BoxLayout({style_class: 'clipperino-chip-box'});
            const name = new St.Label({text: text(), y_align: Clutter.ActorAlign.CENTER});
            const count = new St.Label({style_class: 'clipperino-chip-count', y_align: Clutter.ActorAlign.CENTER});
            content.add_child(name);
            content.add_child(count);
            const chip = new St.Button({
                style_class: 'clipperino-chip',
                child: content,
                toggle_mode: true,
                can_focus: true,
                accessible_name: `${text()} (Alt+${i + 1})`,
            });
            chip.connect('clicked', () => this._setFilter(id));
            this._chips.set(id, {chip, count});
            chips.add_child(chip);
        });
        box.add_child(chips);

        // Shown while recording is paused.
        this._pausedBanner = new St.BoxLayout({style_class: 'clipperino-banner', x_expand: true, visible: false});
        this._pausedBanner.add_child(new St.Icon({
            icon_name: 'media-playback-pause-symbolic', style_class: 'clipperino-banner-icon',
            y_align: Clutter.ActorAlign.CENTER,
        }));
        this._pausedBanner.add_child(new St.Label({
            text: _('Recording is paused'), x_expand: true, y_align: Clutter.ActorAlign.CENTER,
        }));
        const resume = new St.Button({style_class: 'clipperino-banner-button', label: _('Resume'), can_focus: true});
        resume.connect('clicked', () => this._settings.set_boolean('pause-recording', false));
        this._pausedBanner.add_child(resume);
        box.add_child(this._pausedBanner);

        this._syncChips();
        this.menu.addMenuItem(header);
    }

    _buildList() {
        this._section = new PopupMenu.PopupMenuSection();
        this._scroll = new St.ScrollView({
            style_class: 'clipperino-scroll',
            hscrollbar_policy: St.PolicyType.NEVER,
            vscrollbar_policy: St.PolicyType.AUTOMATIC,
            overlay_scrollbars: true,
            child: this._section.actor,
        });
        this._scroll.vadjustment.connect('notify::value', () => this._maybeShowMore());
        const holder = new PopupMenu.PopupMenuSection();
        holder.actor.add_child(this._scroll);
        this.menu.addMenuItem(holder);

        this._empty = new St.BoxLayout({
            orientation: Clutter.Orientation.VERTICAL,
            style_class: 'clipperino-empty',
            x_expand: true,
            visible: false,
        });
        this._emptyIconBin = new St.Bin({
            style_class: 'clipperino-empty-badge',
            x_align: Clutter.ActorAlign.CENTER,
            child: this._emptyIcon = new St.Icon({style_class: 'clipperino-empty-icon'}),
        });
        this._emptyTitle = new St.Label({style_class: 'clipperino-empty-title', x_align: Clutter.ActorAlign.CENTER});
        this._emptyText = new St.Label({style_class: 'clipperino-empty-text', x_align: Clutter.ActorAlign.CENTER});
        this._emptyText.clutter_text.line_wrap = true;
        this._emptyText.clutter_text.ellipsize = Pango.EllipsizeMode.NONE;
        this._emptyText.clutter_text.line_alignment = Pango.Alignment.CENTER;
        this._empty.add_child(this._emptyIconBin);
        this._empty.add_child(this._emptyTitle);
        this._empty.add_child(this._emptyText);
        holder.actor.add_child(this._empty);
    }

    _buildFooter() {
        this.menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());
        const footer = new PopupMenu.PopupBaseMenuItem({
            reactive: false, can_focus: false, style_class: 'clipperino-footer',
        });

        // Left: keyboard hints, or "Deleted · Undo" right after a delete.
        this._hints = new St.BoxLayout({style_class: 'clipperino-hints', y_align: Clutter.ActorAlign.CENTER});
        this._hintPrimary = new St.Label({y_align: Clutter.ActorAlign.CENTER});
        this._hintSecondary = new St.Label({y_align: Clutter.ActorAlign.CENTER});
        this._hints.add_child(keycap('↵'));
        this._hints.add_child(this._hintPrimary);
        this._hints.add_child(new St.Widget({style_class: 'clipperino-hint-gap'}));
        this._hints.add_child(keycap('⇧↵'));
        this._hints.add_child(this._hintSecondary);
        footer.add_child(this._hints);

        this._undoBox = new St.BoxLayout({style_class: 'clipperino-undo', visible: false, y_align: Clutter.ActorAlign.CENTER});
        this._undoLabel = new St.Label({y_align: Clutter.ActorAlign.CENTER});
        const undo = new St.Button({style_class: 'clipperino-undo-button', label: _('Undo'), can_focus: true});
        undo.connect('clicked', () => this._undo());
        this._undoBox.add_child(this._undoLabel);
        this._undoBox.add_child(undo);
        footer.add_child(this._undoBox);

        footer.add_child(new St.Widget({x_expand: true}));

        this._pauseButton = iconButton('', _('Pause Recording'));
        this._pauseIcon = new St.Icon({style_class: 'clipperino-icon-button-icon'});
        this._pauseButton.child.add_child(this._pauseIcon);
        this._pauseButton.connect('clicked', () => this._togglePause());
        footer.add_child(this._pauseButton);

        this._clearButton = iconButton('', _('Clear History'), 'clipperino-clear');
        this._clearButton.child.add_child(new St.Icon({
            icon_name: 'user-trash-symbolic', style_class: 'clipperino-icon-button-icon',
        }));
        this._clearLabel = new St.Label({text: _('Clear?'), y_align: Clutter.ActorAlign.CENTER, visible: false});
        this._clearButton.child.add_child(this._clearLabel);
        this._clearButton.connect('clicked', () => this._onClearClicked());
        footer.add_child(this._clearButton);

        const settingsButton = iconButton('', _('Settings'));
        settingsButton.child.add_child(new St.Icon({
            icon_name: 'emblem-system-symbolic', style_class: 'clipperino-icon-button-icon',
        }));
        settingsButton.connect('clicked', () => {
            this.menu.close();
            this._ext.openPreferences();
        });
        footer.add_child(settingsButton);
        this.menu.addMenuItem(footer);
    }

    // ── State ──────────────────────────────────────────────────────────

    _setFilter(id) {
        this._filter = id;
        this._syncChips();
        this._render();
    }

    _syncChips() {
        for (const [id, {chip}] of this._chips) {
            chip.checked = id === this._filter;
            if (chip.checked)
                chip.add_style_pseudo_class('checked');
            else
                chip.remove_style_pseudo_class('checked');
        }
    }

    _syncCounts() {
        const items = this._store.items;
        const counts = {all: items.length, text: 0, image: 0, files: 0};
        for (const item of items)
            counts[item.kind]++;
        for (const [id, {count}] of this._chips) {
            count.text = counts[id] > 0 ? String(counts[id]) : '';
            count.visible = counts[id] > 0;
        }
    }

    _togglePause() {
        this._settings.set_boolean('pause-recording', !this._settings.get_boolean('pause-recording'));
    }

    _syncPause() {
        const paused = this._settings.get_boolean('pause-recording');
        this._icon.gicon = paused ? this._iconPaused : this._iconOn;
        this._pauseIcon.icon_name = paused ? 'media-playback-start-symbolic' : 'media-playback-pause-symbolic';
        this._pauseButton.accessible_name = paused ? _('Resume Recording') : _('Pause Recording');
        if (paused)
            this._pauseButton.add_style_pseudo_class('checked');
        else
            this._pauseButton.remove_style_pseudo_class('checked');
        this._pausedBanner.visible = paused;
        this._invalidate();
    }

    /** The list is out of date: redraw now if open, or soon in the background. */
    _invalidate() {
        this._dirty = true;
        if (this.menu.isOpen) {
            this._render();
            return;
        }
        if (this._prerenderId)
            return;
        this._prerenderId = GLib.timeout_add(GLib.PRIORITY_LOW, PRERENDER_DELAY_MS, () => {
            this._prerenderId = 0;
            if (this._dirty && !this.menu.isOpen)
                this._render();
            return GLib.SOURCE_REMOVE;
        });
    }

    _syncHints() {
        const paste = this._settings.get_boolean('paste-on-select');
        this._hintPrimary.text = paste ? _('Paste') : _('Copy');
        this._hintSecondary.text = paste ? _('Copy only') : _('Paste');
    }

    _syncUndo() {
        const trash = this._store.undoCount;
        this._undoBox.visible = trash > 0;
        this._hints.visible = trash === 0;
        if (trash > 0)
            this._undoLabel.text = ngettext('%d entry deleted', '%d entries deleted', trash).format(trash);
    }

    _undo() {
        this._store.undo();
        this._search.grab_key_focus();
    }

    _onClearClicked() {
        if (!this._confirmId) {
            this._clearButton.add_style_pseudo_class('confirm');
            this._clearLabel.show();
            this._confirmId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, CONFIRM_MS, () => {
                this._confirmId = 0;
                this._resetClear();
                return GLib.SOURCE_REMOVE;
            });
            return;
        }
        this._resetClear();
        this._store.clearUnpinned();
    }

    _resetClear() {
        if (this._confirmId) {
            GLib.source_remove(this._confirmId);
            this._confirmId = 0;
        }
        this._clearButton.remove_style_pseudo_class('confirm');
        this._clearLabel.hide();
    }

    // ── Rendering ──────────────────────────────────────────────────────

    _visibleItems() {
        const query = this._search.get_text();
        const items = this._store.items.filter(item =>
            (this._filter === 'all' || item.kind === this._filter) &&
            (!query || matches(item.search, query)));
        // Pinned first; each group stays newest first.
        return [...items.filter(i => i.pinned), ...items.filter(i => !i.pinned)];
    }

    _render() {
        this._dirty = false;
        const day = dayKey();
        const newDay = day !== this._renderedDay;
        this._renderedDay = day;
        this._syncCounts();
        this._syncUndo();
        const hadFocus = global.stage.get_key_focus();
        const focusedItem = hadFocus instanceof ClipRow ? hadFocus.item : null;
        const keepItem = this._keepItem;
        this._keepItem = null;

        // Rows of deleted entries go; every other row is kept and caught up.
        const alive = new Set(this._store.items);
        for (const [item, row] of this._rows) {
            if (!alive.has(item)) {
                this._rows.delete(item);
                row.destroy();
            } else {
                row.update();
                if (newDay)
                    row.refreshCaption();
            }
        }

        this._items = this._visibleItems().slice(0, MAX_ROWS);
        // Show at least up to the row that has (or will get) focus.
        this._shown = Math.max(PAGE_ROWS,
            this._items.indexOf(focusedItem) + 1, this._items.indexOf(keepItem) + 1);
        this._place();
        this._scroll.visible = this._items.length > 0;
        this._showEmpty(this._items.length === 0);
        if (!this.menu.isOpen) {
            // Style and lay out new rows now, so opening does not have to.
            this._measure();
            return;
        }
        // While opening, the shell records the current focus to restore on
        // close; focusing our entry then would trap the keyboard afterwards.
        if (this._focusLaterId)
            return;
        const refocus = this._rows.get(focusedItem);
        if (refocus?.visible)
            refocus.grab_key_focus();
        else if (focusedItem || !hadFocus || !this.menu.actor.contains(hadFocus))
            this._search.grab_key_focus();
    }

    _ensureRow(item) {
        let row = this._rows.get(item);
        if (row)
            return row;
        row = new ClipRow(item, this._store, this._rowCallbacks);
        row.connect('activate', (_row, event) => {
            const shift = event && (event.get_state() & Clutter.ModifierType.SHIFT_MASK) !== 0;
            this._choose(item, shift);
            this.menu.close();
        });
        row.hide();
        this._section.addMenuItem(row);
        this._rows.set(item, row);
        return row;
    }

    _header(section) {
        let header = this._headers.get(section);
        if (!header) {
            header = new PopupMenu.PopupBaseMenuItem({
                reactive: false, can_focus: false, style_class: 'clipperino-section',
            });
            header.add_child(new St.Label({text: SECTION_TITLES[section]()}));
            this._section.addMenuItem(header);
            this._headers.set(section, header);
        }
        return header;
    }

    /** Shows the first `_shown` rows in order under their day headers; hides the rest. */
    _place() {
        const box = this._section.box;
        const now = Date.now();
        let pos = 0;
        let lastSection = null;
        const put = actor => {
            if (box.get_child_at_index(pos) !== actor)
                box.set_child_at_index(actor, pos);
            actor.show();
            pos++;
        };
        for (const item of this._items.slice(0, this._shown)) {
            const section = item.pinned ? 'pinned' : daySection(item.time, now);
            if (section !== lastSection) {
                put(this._header(section).actor);
                lastSection = section;
            }
            put(this._ensureRow(item).actor);
        }
        const children = box.get_children();
        for (let i = pos; i < children.length; i++)
            children[i].hide();
    }

    /** Adds the next page of rows when the list is scrolled near its end. */
    _maybeShowMore() {
        const adj = this._scroll.vadjustment;
        if (this._shown >= this._items.length ||
            adj.value + adj.page_size < adj.upper - PAGE_AHEAD_PX)
            return;
        this._shown += PAGE_ROWS;
        this._place();
    }

    /** Asks the closed menu for its size, which styles and lays out new rows. */
    _measure() {
        const box = this.menu.box;
        const [, width] = box.get_preferred_width(-1);
        box.get_preferred_height(width);
    }

    _showEmpty(empty) {
        this._empty.visible = empty;
        if (!empty)
            return;
        const paused = this._settings.get_boolean('pause-recording');
        if (this._store.items.length === 0) {
            this._emptyIcon.icon_name = paused ? 'media-playback-pause-symbolic' : 'edit-paste-symbolic';
            this._emptyTitle.text = paused ? _('Recording Is Paused') : _('Nothing Copied Yet');
            this._emptyText.text = paused
                ? _('Resume recording to keep what you copy.')
                : _('Copy text, links, images or files to see them here.');
        } else {
            this._emptyIcon.icon_name = 'edit-find-symbolic';
            this._emptyTitle.text = _('No Results');
            this._emptyText.text = this._filter === 'all'
                ? _('Try a different search.')
                : _('Try a different search or filter.');
        }
    }

    _removeAndRefocus(item) {
        const rows = this._shownRows();
        const index = rows.findIndex(r => r.item === item);
        const next = rows[index + 1]?.item ?? rows[index - 1]?.item ?? null;
        this._keepItem = next;
        this._store.remove(item);
        this._keepItem = null;
        const row = this._rows.get(next);
        if (row?.visible)
            row.grab_key_focus();
        else
            this._search.grab_key_focus();
    }

    // ── Keyboard ───────────────────────────────────────────────────────

    _typeIntoSearch(ch) {
        const text = this._search.get_text();
        this._search.set_text(ch === '\b' ? text.slice(0, -1) : text + ch);
        this._search.grab_key_focus();
        this._search.clutter_text.set_cursor_position(-1);
        this._search.clutter_text.set_selection_bound(-1);
    }

    /** The rows on show, top to bottom. */
    _shownRows() {
        return this._section._getMenuItems().filter(r => r instanceof ClipRow && r.visible);
    }

    _firstRow() {
        return this._shownRows()[0] ?? null;
    }

    _onSearchKey(event) {
        // Alt+1–4, Ctrl+1–9 and Ctrl+Z work while typing too.
        if (event.get_state() & (Clutter.ModifierType.MOD1_MASK | Clutter.ModifierType.CONTROL_MASK) &&
            this._onMenuKey(event) === Clutter.EVENT_STOP)
            return Clutter.EVENT_STOP;
        const symbol = event.get_key_symbol();
        if (symbol === Clutter.KEY_Down || symbol === Clutter.KEY_Tab) {
            const row = this._firstRow();
            if (row) {
                row.grab_key_focus();
                return Clutter.EVENT_STOP;
            }
        }
        if (symbol === Clutter.KEY_Return || symbol === Clutter.KEY_KP_Enter) {
            const row = this._firstRow();
            if (row)
                row.activate(event);
            return Clutter.EVENT_STOP;
        }
        return Clutter.EVENT_PROPAGATE;
    }

    _onMenuKey(event) {
        const state = event.get_state();
        const symbol = event.get_key_symbol();
        const digit = symbol - Clutter.KEY_1;
        if ((state & Clutter.ModifierType.MOD1_MASK) && digit >= 0 && digit < FILTERS.length) {
            this._setFilter(FILTERS[digit].id);
            return Clutter.EVENT_STOP;
        }
        if ((state & Clutter.ModifierType.CONTROL_MASK) && digit >= 0 && digit < 9) {
            const row = this._shownRows()[digit];
            if (row)
                row.activate(event);
            return Clutter.EVENT_STOP;
        }
        if ((state & Clutter.ModifierType.CONTROL_MASK) && (symbol === Clutter.KEY_z || symbol === Clutter.KEY_Z) &&
            this._store.canUndo) {
            this._undo();
            return Clutter.EVENT_STOP;
        }
        // Typing anywhere in the menu goes to the search field.
        const mods = Clutter.ModifierType.CONTROL_MASK | Clutter.ModifierType.MOD1_MASK |
            Clutter.ModifierType.SUPER_MASK;
        const ch = String.fromCodePoint(Clutter.keysym_to_unicode(symbol) || 0);
        if (!(state & mods) && ch > ' ' && ch !== '\x7f' &&
            global.stage.get_key_focus() !== this._search.clutter_text) {
            this._typeIntoSearch(ch);
            return Clutter.EVENT_STOP;
        }
        return Clutter.EVENT_PROPAGATE;
    }

    // ── Opening, choosing, pasting ─────────────────────────────────────

    toggle() {
        this.menu.toggle();
    }

    _onOpenChanged(open) {
        if (open) {
            // Set first so _render() leaves focus alone until the menu has its grab.
            this._focusLaterId = GLib.idle_add(GLib.PRIORITY_DEFAULT, () => {
                this._focusLaterId = 0;
                if (this.menu.isOpen)
                    this._search.grab_key_focus();
                return GLib.SOURCE_REMOVE;
            });
            const searched = this._search.get_text() !== '';
            this._quiet = true;
            this._search.set_text('');
            this._quiet = false;
            if (this._filter !== 'all') {
                this._setFilter('all');
            } else if (this._dirty || searched || this._renderedDay !== dayKey()) {
                this._render();
            } else {
                // The list is ready: only refresh captions like "5 min ago".
                this._syncUndo();
                for (const row of this._rows.values()) {
                    if (row.relative)
                        row.refreshCaption();
                }
                // Open with one page again if the list was scrolled further.
                if (this._shown > PAGE_ROWS) {
                    this._shown = PAGE_ROWS;
                    this._place();
                }
            }
            this._scroll.vadjustment.value = 0;
            return;
        }
        this._resetClear();
        if (this._pendingPaste) {
            this._pendingPaste = false;
            this._paster.after(PASTE_DELAY_MS, () => this._paster.pasteIntoFocusedWindow());
        }
    }

    /** Copies `item`; pastes it too unless `invert` flips the setting. */
    _choose(item, invert = false) {
        if (!this._paster.copy(item)) {
            this._store.remove(item);
            return;
        }
        const paste = this._settings.get_boolean('paste-on-select') !== invert;
        this._pendingPaste = paste;
        if (!paste) {
            Main.osdWindowManager.showOne(global.display.get_current_monitor(),
                Gio.ThemedIcon.new('edit-copy-symbolic'), _('Copied'), null, null);
        }
    }

    destroy() {
        if (this._focusLaterId)
            GLib.source_remove(this._focusLaterId);
        if (this._prerenderId)
            GLib.source_remove(this._prerenderId);
        this._resetClear();
        super.destroy();
    }
});
