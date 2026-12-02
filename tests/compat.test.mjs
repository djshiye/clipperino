// Guards against shell APIs that newer GNOME versions have removed.
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readdirSync, readFileSync} from 'node:fs';
import {join} from 'node:path';

const REMOVED = [
    // Gone in GNOME 51: use global.stage.context.get_backend().
    /Clutter\.get_default_backend\s*\(/,
];

function* jsFiles(dir) {
    for (const entry of readdirSync(dir, {withFileTypes: true})) {
        const path = join(dir, entry.name);
        if (entry.isDirectory())
            yield* jsFiles(path);
        else if (entry.name.endsWith('.js'))
            yield path;
    }
}

test('extension uses no shell APIs removed in supported GNOME versions', () => {
    const root = new URL('../extension/', import.meta.url).pathname;
    for (const file of jsFiles(root)) {
        const source = readFileSync(file, 'utf8');
        for (const pattern of REMOVED)
            assert.doesNotMatch(source, pattern, `${file} uses ${pattern}`);
    }
});
