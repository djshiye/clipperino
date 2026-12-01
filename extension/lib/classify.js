// Pure helpers with no GNOME imports, so they run under Node for tests.

/** What a text clip looks like: decides the icon, the caption and the font. */
export function classify(text) {
    const t = text.trim();
    if (!t.includes('\n') && !/\s/.test(t)) {
        const domain = linkDomain(t);
        if (domain)
            return {flavor: 'link', domain};
        if (isEmail(t))
            return {flavor: 'email'};
        const color = parseHexColor(t);
        if (color)
            return {flavor: 'color', color};
    }
    if (looksLikeCode(text))
        return {flavor: 'code'};
    return {flavor: 'plain'};
}

export function linkDomain(t) {
    const m = /^(?:https?|ftp):\/\/([^/?#]+)/i.exec(t);
    if (!m)
        return null;
    // Drop credentials and port; keep the name people recognise.
    let host = m[1].split('@').pop().split(':')[0].toLowerCase();
    if (host.startsWith('www.'))
        host = host.slice(4);
    return host || null;
}

export function isEmail(t) {
    if (t.startsWith('mailto:'))
        t = t.slice(7);
    const at = t.indexOf('@');
    if (at < 1)
        return false;
    const domain = t.slice(at + 1);
    return domain.includes('.') && !domain.startsWith('.') &&
        !domain.endsWith('.') && !domain.includes('@');
}

/** `#rgb`, `#rgba`, `#rrggbb` or `#rrggbbaa`, returned as a CSS colour. */
export function parseHexColor(t) {
    const m = /^#([0-9a-f]{3,4}|[0-9a-f]{6}|[0-9a-f]{8})$/i.exec(t);
    return m ? `#${m[1].toLowerCase()}` : null;
}

export function looksLikeCode(text) {
    const s = text.slice(0, 2000);
    const lines = s.split('\n');
    const braces = (s.match(/[{};]/g) || []).length;
    const tags = (s.match(/<\//g) || []).length;
    const indented = lines.filter(l => l.startsWith('    ') || l.startsWith('\t')).length;
    return s.startsWith('#!') || s.startsWith('$ ') || braces >= 3 || tags >= 2 ||
        (indented >= 2 && lines.length >= 3);
}

/** One line of at most `max` characters for a row title. */
export function preview(text, max = 160) {
    const line = text.replace(/\s+/g, ' ').trim();
    const chars = Array.from(line);
    return chars.length > max ? `${chars.slice(0, max - 1).join('')}…` : line;
}

/** File names from a text/uri-list or x-special/gnome-copied-files payload. */
export function parseUriList(payload) {
    return payload.split(/\r?\n/)
        .map(l => l.trim())
        .filter(l => l && !l.startsWith('#') && l !== 'copy' && l !== 'cut' && l.includes(':'));
}

export function fileName(uri) {
    const path = uri.replace(/[?#].*$/, '').replace(/\/+$/, '');
    try {
        return decodeURIComponent(path.slice(path.lastIndexOf('/') + 1)) || uri;
    } catch {
        return path.slice(path.lastIndexOf('/') + 1) || uri;
    }
}

/** Case- and accent-insensitive "every word appears" match. */
export function fold(s) {
    return s.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase();
}

export function matches(haystack, query) {
    const words = fold(query).split(/\s+/).filter(Boolean);
    if (words.length === 0)
        return true;
    const h = fold(haystack);
    return words.every(w => h.includes(w));
}

/** Day section for a timestamp (ms), relative to `now`. */
export function daySection(time, now = Date.now()) {
    const start = new Date(now);
    start.setHours(0, 0, 0, 0);
    const today = start.getTime();
    const day = 24 * 3600 * 1000;
    if (time >= today)
        return 'today';
    if (time >= today - day)
        return 'yesterday';
    if (time >= today - 6 * day)
        return 'week';
    return 'earlier';
}

/** Terminals paste with Ctrl+Shift+V; everything else with Ctrl+V. */
const TERMINALS = [
    'gnome-terminal', 'ptyxis', 'kgx', 'console', 'kitty', 'alacritty', 'konsole',
    'foot', 'wezterm', 'tilix', 'terminator', 'xterm', 'ghostty', 'blackbox',
    'com.raggesilver.blackbox', 'org.gnome.ptyxis', 'org.gnome.console',
];

export function isTerminal(wmClass) {
    if (!wmClass)
        return false;
    const c = wmClass.toLowerCase();
    return TERMINALS.some(t => c === t || c.endsWith(`.${t}`) || c.includes('terminal'));
}

// Password managers (KeePassXC, Bitwarden, 1Password, GNOME Secrets...) mark
// secrets with one of these. Such copies are never read.
const SECRET_HINTS = ['x-kde-passwordManagerHint', 'application/x-nspasteboard-concealed-type'];
const FILE_MIMES = ['x-special/gnome-copied-files', 'text/uri-list'];
const TEXT_MIMES = ['text/plain;charset=utf-8', 'UTF8_STRING', 'text/plain', 'STRING'];
const IMAGE_MIME = 'image/png';

/**
 * Which clipboard format to read, as {kind, mime}, or null to skip the copy.
 * Files beat text (a file manager offers both); text beats images (office
 * apps attach a picture of the selection to every text copy).
 */
export function chooseFormat(mimes, recordImages) {
    if (!mimes?.length || mimes.some(m => SECRET_HINTS.includes(m)))
        return null;
    const file = FILE_MIMES.find(m => mimes.includes(m));
    if (file)
        return {kind: 'files', mime: file};
    const text = TEXT_MIMES.find(m => mimes.includes(m));
    if (text)
        return {kind: 'text', mime: text};
    if (recordImages && mimes.includes(IMAGE_MIME))
        return {kind: 'image', mime: IMAGE_MIME};
    return null;
}

/** How long ago `time` was, for entries from the last 24 hours, else null. */
export function timeAgo(time, now = Date.now()) {
    const s = Math.max(0, Math.floor((now - time) / 1000));
    if (s < 60)
        return {unit: 'now', n: 0};
    if (s < 3600)
        return {unit: 'min', n: Math.floor(s / 60)};
    if (s < 24 * 3600)
        return {unit: 'hour', n: Math.floor(s / 3600)};
    return null;
}

/** The first two non-empty lines of a text, trimmed, for a two-line preview. */
export function firstLines(text, max = 160) {
    const lines = text.split(/\r?\n/).map(l => l.trim()).filter(Boolean);
    return [preview(lines[0] ?? '', max), lines.length > 1 ? preview(lines[1], max) : ''];
}
