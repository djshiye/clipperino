// Unit tests for the parts of Clipperino that need no GNOME Shell.
// Run with: node --test tests/*.test.mjs
import {test} from 'node:test';
import assert from 'node:assert/strict';

import {
    chooseFormat, classify, daySection, fileName, firstLines, isTerminal, matches,
    parseUriList, preview, timeAgo,
} from '../extension/lib/classify.js';

test('classifies common clips', () => {
    assert.deepEqual(classify('https://www.Example.com:8080/a?b=c'), {flavor: 'link', domain: 'example.com'});
    assert.deepEqual(classify('https://user:pw@host.org/x'), {flavor: 'link', domain: 'host.org'});
    assert.deepEqual(classify('me@example.org'), {flavor: 'email'});
    assert.deepEqual(classify('#3584E4'), {flavor: 'color', color: '#3584e4'});
    assert.equal(classify('#fff').flavor, 'color');
    assert.equal(classify('fn a() { b(); c(); }').flavor, 'code');
    assert.equal(classify('hello there').flavor, 'plain');
    assert.equal(classify('#hashtag').flavor, 'plain');
    assert.equal(classify('see https://a.b later').flavor, 'plain');
    assert.equal(classify('#!/bin/sh\necho hi').flavor, 'code');
});

test('previews are one line and cut by characters, not bytes', () => {
    assert.equal(preview('  a\n\tb  c '), 'a b c');
    const long = 'é'.repeat(300);
    const p = preview(long, 10);
    assert.equal(Array.from(p).length, 10);
    assert.ok(p.endsWith('…'));
    assert.equal(preview('👍'.repeat(5), 3), '👍👍…');
});

test('file lists', () => {
    assert.deepEqual(parseUriList('copy\nfile:///a/b%20c.txt\r\nfile:///d/\n# comment\n'),
        ['file:///a/b%20c.txt', 'file:///d/']);
    assert.equal(fileName('file:///a/b%20c.txt'), 'b c.txt');
    assert.equal(fileName('file:///home/me/Folder/'), 'Folder');
});

test('search ignores case and accents and matches every word', () => {
    assert.ok(matches('Crème Brûlée recipe', 'creme RECIPE'));
    assert.ok(!matches('Crème Brûlée recipe', 'creme cake'));
    assert.ok(matches('anything', '  '));
});

test('day sections', () => {
    const now = new Date(2026, 11, 1, 15, 0).getTime();
    assert.equal(daySection(new Date(2026, 11, 1, 0, 1).getTime(), now), 'today');
    assert.equal(daySection(new Date(2026, 10, 30, 23, 59).getTime(), now), 'yesterday');
    assert.equal(daySection(new Date(2026, 10, 26, 9, 0).getTime(), now), 'week');
    assert.equal(daySection(new Date(2026, 9, 1).getTime(), now), 'earlier');
});

test('terminals get Ctrl+Shift+V', () => {
    for (const c of ['org.gnome.Ptyxis', 'gnome-terminal-server', 'kitty', 'Alacritty', 'org.gnome.Console'])
        assert.ok(isTerminal(c), c);
    for (const c of ['org.gnome.TextEditor', 'firefox', '', null])
        assert.ok(!isTerminal(c), String(c));
});

test('password-manager copies are never read', () => {
    assert.equal(chooseFormat(['text/plain;charset=utf-8', 'x-kde-passwordManagerHint'], true), null);
    assert.equal(chooseFormat(['UTF8_STRING', 'application/x-nspasteboard-concealed-type'], true), null);
    assert.equal(chooseFormat([], true), null);
});

test('format preference: files, then text, then images', () => {
    assert.deepEqual(chooseFormat(['text/plain', 'x-special/gnome-copied-files', 'text/uri-list'], true),
        {kind: 'files', mime: 'x-special/gnome-copied-files'});
    assert.deepEqual(chooseFormat(['image/png', 'text/html', 'text/plain;charset=utf-8', 'text/plain'], true),
        {kind: 'text', mime: 'text/plain;charset=utf-8'});
    assert.deepEqual(chooseFormat(['image/png', 'image/jpeg'], true), {kind: 'image', mime: 'image/png'});
    assert.equal(chooseFormat(['image/png'], false), null);
    assert.equal(chooseFormat(['application/octet-stream'], true), null);
});

test('relative times for the last day', () => {
    const now = 1_000_000_000_000;
    assert.deepEqual(timeAgo(now - 20_000, now), {unit: 'now', n: 0});
    assert.deepEqual(timeAgo(now - 5 * 60_000, now), {unit: 'min', n: 5});
    assert.deepEqual(timeAgo(now - 3 * 3600_000, now), {unit: 'hour', n: 3});
    assert.equal(timeAgo(now - 25 * 3600_000, now), null);
    assert.deepEqual(timeAgo(now + 5000, now), {unit: 'now', n: 0});
});

test('two-line previews skip blank lines', () => {
    assert.deepEqual(firstLines('Kind regards,\n\n  Dino  \nmore'), ['Kind regards,', 'Dino']);
    assert.deepEqual(firstLines('one line'), ['one line', '']);
    assert.deepEqual(firstLines('\n\n  x\t y '), ['x y', '']);
});
