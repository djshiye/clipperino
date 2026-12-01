// The panel icon and its menu: search, filters, the history list and a
// small footer. Built from GNOME Shell's own popup menu pieces so it looks
// and behaves like the system menus next to it.

import Clutter from 'gi://Clutter';
import GLib from 'gi://GLib';
import GObject from 'gi://GObject';
import Pango from 'gi://Pango';
import St from 'gi://St';

import * as PanelMenu from 'resource:///org/gnome/shell/ui/panelMenu.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';
import {ensureActorVisibleInScrollView} from 'resource:///org/gnome/shell/misc/animationUtils.js';
import {gettext as _, ngettext} from 'resource:///org/gnome/shell/extensions/extension.js';

import {daySection, matches} from './classify.js';

const MAX_ROWS = 120;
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
    color: 'color-select-symbolic',
    code: 'utilities-terminal-symbolic',
    files: 'folder-symbolic',
    image: 'image-x-generic-symbolic',
};

function timeLabel(time) {
    return GLib.DateTime.new_from_unix_local(Math.floor(time / 1000)).format('%R');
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
        if (item.width && item.height)
            parts.push(`${item.width} × ${item.height}`);
        break;
    }
    const section = daySection(item.time);
    if (section === 'today' || section === 'yesterday')
        parts.push(timeLabel(item.time));
    else
        parts.push(GLib.DateTime.new_from_unix_local(Math.floor(item.time / 1000)).format('%e %b').trim());
    return parts.join(' · ');
}

const ClipRow = GObject.registerClass(
class ClipRow extends PopupMenu.PopupBaseMenuItem {
    _init(item, store, callbacks) {
        super._init({style_class: 'clipperino-row'});
        this.item = item;
        this._callbacks = callbacks;
        this.accessible_name = item.kind === 'image' ? _('Image') : item.title;

        this.add_child(this._makeLeading(item, store));

        const text = new St.BoxLayout({
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
            y_align: Clutter.ActorAlign.CENTER,
            style_class: 'clipperino-row-text',
        });
        const title = new St.Label({
            text: item.kind === 'image' ? _('Image') : item.title,
            style_class: item.flavor === 'code' ? 'clipperino-title clipperino-mono' : 'clipperino-title',
        });
        title.clutter_text.ellipsize = Pango.EllipsizeMode.END;
        const subtitle = new St.Label({text: caption(item), style_class: 'clipperino-caption'});
        subtitle.clutter_text.ellipsize = Pango.EllipsizeMode.END;
        text.add_child(title);
        text.add_child(subtitle);
        this.add_child(text);

        this._pin = this._makeButton('view-pin-symbolic',
            item.pinned ? _('Unpin') : _('Pin'), () => callbacks.pin(item));
        if (item.pinned)
            this._pin.add_style_class_name('pinned');
        this._delete = this._makeButton('edit-delete-symbolic', _('Delete'), () => callbacks.remove(item));
        this.add_child(this._pin);
        this.add_child(this._delete);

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

    _makeLeading(item, store) {
        if (item.kind === 'image') {
            const uri = GLib.filename_to_uri(store.imagePath(item), null);
            return new St.Bin({
                style_class: 'clipperino-thumb clipperino-thumb-image',
                style: `background-image: url("${uri}");`,
                y_align: Clutter.ActorAlign.CENTER,
            });
        }
        if (item.flavor === 'color') {
            return new St.Bin({
                style_class: 'clipperino-thumb clipperino-swatch',
                style: `background-color: ${item.color};`,
                y_align: Clutter.ActorAlign.CENTER,
            });
        }
        return new St.Bin({
            style_class: 'clipperino-thumb',
            y_align: Clutter.ActorAlign.CENTER,
            child: new St.Icon({icon_name: FLAVOR_ICONS[item.flavor], style_class: 'clipperino-thumb-icon'}),
        });
    }

    _makeButton(iconName, label, onClick) {
        const button = new St.Button({
            style_class: 'clipperino-row-button',
            child: new St.Icon({icon_name: iconName}),
            accessible_name: label,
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
        const ctrl = (event.get_state() & Clutter.ModifierType.CONTROL_MASK) !== 0;
        if (symbol === Clutter.KEY_Delete || symbol === Clutter.KEY_KP_Delete) {
            this._callbacks.remove(this.item);
            return Clutter.EVENT_STOP;
        }
        if (ctrl && (symbol === Clutter.KEY_p || symbol === Clutter.KEY_P)) {
            this._callbacks.pin(this.item);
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
        this._dirty = true;

        this._icon = new St.Icon({
            gicon: extension.icon,
            style_class: 'system-status-icon clipperino-panel-icon',
        });
        this.add_child(this._icon);

        this.menu.actor.add_style_class_name('clipperino-menu');
        this._buildHeader();
        this._buildList();
        this._buildFooter();

        this.menu.connect('open-state-changed', (_m, open) => this._onOpenChanged(open));
        this.menu.actor.connect('key-press-event', (_a, event) => this._onMenuKey(event));

        store.connectObject('changed', () => {
            this._dirty = true;
            if (this.menu.isOpen)
                this._render();
        }, this);
        this._settings.connectObject('changed::pause-recording', () => this._syncPause(), this);
        this._syncPause();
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
        this._clearIcon = new St.Icon({icon_name: 'edit-clear-symbolic', style_class: 'clipperino-search-icon'});
        this._search.connect('secondary-icon-clicked', () => this._search.set_text(''));
        this._search.clutter_text.connect('text-changed', () => {
            this._search.set_secondary_icon(this._search.get_text() ? this._clearIcon : null);
            this._render();
        });
        this._search.clutter_text.connect('key-press-event', (_a, event) => this._onSearchKey(event));
        box.add_child(this._search);

        const chips = new St.BoxLayout({style_class: 'clipperino-chips', x_expand: true});
        this._chips = new Map();
        FILTERS.forEach(({id, label}, i) => {
            const chip = new St.Button({
                style_class: 'clipperino-chip',
                label: label(),
                toggle_mode: true,
                can_focus: true,
                accessible_name: `${label()} (Alt+${i + 1})`,
            });
            chip.connect('clicked', () => this._setFilter(id));
            this._chips.set(id, chip);
            chips.add_child(chip);
        });
        box.add_child(chips);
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
        const holder = new PopupMenu.PopupMenuSection();
        holder.actor.add_child(this._scroll);
        this.menu.addMenuItem(holder);

        this._empty = new St.BoxLayout({
            orientation: Clutter.Orientation.VERTICAL,
            style_class: 'clipperino-empty',
            x_expand: true,
            visible: false,
        });
        this._emptyIcon = new St.Icon({icon_name: 'edit-paste-symbolic', style_class: 'clipperino-empty-icon'});
        this._emptyTitle = new St.Label({style_class: 'clipperino-empty-title', x_align: Clutter.ActorAlign.CENTER});
        this._emptyText = new St.Label({style_class: 'clipperino-empty-text', x_align: Clutter.ActorAlign.CENTER});
        this._emptyText.clutter_text.line_wrap = true;
        this._emptyText.clutter_text.ellipsize = Pango.EllipsizeMode.NONE;
        this._emptyText.clutter_text.line_alignment = Pango.Alignment.CENTER;
        this._empty.add_child(this._emptyIcon);
        this._empty.add_child(this._emptyTitle);
        this._empty.add_child(this._emptyText);
        holder.actor.add_child(this._empty);
    }

    _buildFooter() {
        this.menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());
        const footer = new PopupMenu.PopupBaseMenuItem({
            reactive: false, can_focus: false, style_class: 'clipperino-footer',
        });

        this._pauseButton = new St.Button({
            style_class: 'clipperino-pill',
            toggle_mode: true,
            can_focus: true,
            child: new St.BoxLayout({style_class: 'clipperino-pill-box'}),
        });
        this._pauseIcon = new St.Icon({icon_name: 'media-playback-pause-symbolic', style_class: 'clipperino-pill-icon'});
        this._pauseLabel = new St.Label({y_align: Clutter.ActorAlign.CENTER});
        this._pauseButton.child.add_child(this._pauseIcon);
        this._pauseButton.child.add_child(this._pauseLabel);
        this._pauseButton.connect('clicked', () =>
            this._settings.set_boolean('pause-recording', !this._settings.get_boolean('pause-recording')));
        footer.add_child(this._pauseButton);

        footer.add_child(new St.Widget({x_expand: true}));

        this._clearButton = new St.Button({
            style_class: 'clipperino-pill clipperino-clear',
            can_focus: true,
            accessible_name: _('Clear History'),
            child: new St.BoxLayout({style_class: 'clipperino-pill-box'}),
        });
        this._clearIcon2 = new St.Icon({icon_name: 'user-trash-symbolic', style_class: 'clipperino-pill-icon'});
        this._clearLabel = new St.Label({y_align: Clutter.ActorAlign.CENTER, visible: false});
        this._clearButton.child.add_child(this._clearIcon2);
        this._clearButton.child.add_child(this._clearLabel);
        this._clearButton.connect('clicked', () => this._onClearClicked());
        footer.add_child(this._clearButton);

        const settingsButton = new St.Button({
            style_class: 'clipperino-pill',
            can_focus: true,
            accessible_name: _('Settings'),
            child: new St.Icon({icon_name: 'emblem-system-symbolic', style_class: 'clipperino-pill-icon'}),
        });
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
        for (const [id, chip] of this._chips) {
            chip.checked = id === this._filter;
            if (chip.checked)
                chip.add_style_pseudo_class('checked');
            else
                chip.remove_style_pseudo_class('checked');
        }
    }

    _syncPause() {
        const paused = this._settings.get_boolean('pause-recording');
        this._pauseButton.checked = paused;
        this._pauseIcon.icon_name = paused ? 'media-playback-start-symbolic' : 'media-playback-pause-symbolic';
        this._pauseLabel.text = paused ? _('Resume Recording') : _('Pause Recording');
        if (paused)
            this._pauseButton.add_style_pseudo_class('checked');
        else
            this._pauseButton.remove_style_pseudo_class('checked');
        if (paused)
            this._icon.add_style_class_name('paused');
        else
            this._icon.remove_style_class_name('paused');
        this._dirty = true;
        if (this.menu.isOpen)
            this._render();
    }

    _onClearClicked() {
        if (!this._confirmId) {
            this._clearButton.add_style_pseudo_class('confirm');
            this._clearLabel.text = _('Clear unpinned?');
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
        const hadFocus = global.stage.get_key_focus();
        const focusedItem = hadFocus instanceof ClipRow ? hadFocus.item : null;
        this._section.removeAll();

        const items = this._visibleItems().slice(0, MAX_ROWS);
        const now = Date.now();
        const callbacks = {
            pin: item => this._store.togglePin(item),
            remove: item => this._removeAndRefocus(item),
            type: ch => this._typeIntoSearch(ch),
            focus: row => ensureActorVisibleInScrollView(this._scroll, row),
        };
        let lastSection = null;
        let refocus = null;
        for (const item of items) {
            const section = item.pinned ? 'pinned' : daySection(item.time, now);
            if (section !== lastSection) {
                const header = new PopupMenu.PopupBaseMenuItem({
                    reactive: false, can_focus: false, style_class: 'clipperino-section',
                });
                header.add_child(new St.Label({text: SECTION_TITLES[section]()}));
                this._section.addMenuItem(header);
                lastSection = section;
            }
            const row = new ClipRow(item, this._store, callbacks);
            row.connect('activate', () => {
                this._choose(item);
                this.menu.close();
            });
            this._section.addMenuItem(row);
            if (item === focusedItem)
                refocus = row;
        }
        this._scroll.visible = items.length > 0;
        this._showEmpty(items.length === 0);
        // While opening, the shell records the current focus to restore on
        // close; focusing our entry then would trap the keyboard afterwards.
        if (!this.menu.isOpen || this._focusLaterId)
            return;
        if (refocus)
            refocus.grab_key_focus();
        else if (focusedItem || !hadFocus || !this.menu.actor.contains(hadFocus))
            this._search.grab_key_focus();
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
                : _('Copy text, links, images or files and they will show up here.');
        } else {
            this._emptyIcon.icon_name = 'edit-find-symbolic';
            this._emptyTitle.text = _('No Results');
            this._emptyText.text = _('Try a different search or filter.');
        }
    }

    _removeAndRefocus(item) {
        const rows = this._section._getMenuItems().filter(r => r instanceof ClipRow);
        const index = rows.findIndex(r => r.item === item);
        const next = rows[index + 1]?.item ?? rows[index - 1]?.item ?? null;
        this._store.remove(item);
        const row = this._section._getMenuItems().find(r => r instanceof ClipRow && r.item === next);
        if (row)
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

    _firstRow() {
        return this._section._getMenuItems().find(r => r instanceof ClipRow) ?? null;
    }

    _onSearchKey(event) {
        // Alt+1–4 and Ctrl+1–9 work while typing too.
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
            const row = this._section._getMenuItems().filter(r => r instanceof ClipRow)[digit];
            if (row)
                row.activate(event);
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

    open() {
        if (!this.menu.isOpen)
            this.menu.open();
    }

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
            this._search.set_text('');
            if (this._filter !== 'all')
                this._setFilter('all');
            else if (this._dirty)
                this._render();
            this._scroll.vadjustment.value = 0;
            return;
        }
        this._resetClear();
        if (this._pendingPaste) {
            this._pendingPaste = false;
            this._paster.after(PASTE_DELAY_MS, () => this._paster.pasteIntoFocusedWindow());
        }
    }

    _choose(item) {
        if (!this._paster.copy(item)) {
            this._store.remove(item);
            return;
        }
        this._pendingPaste = this._settings.get_boolean('paste-on-select');
        // The menu closes itself after an item is activated.
    }

    destroy() {
        if (this._focusLaterId)
            GLib.source_remove(this._focusLaterId);
        this._resetClear();
        super.destroy();
    }
});
