import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { parse } from 'parse5';
import { translateText } from '../src/i18n/translate.ts';

const root = fileURLToPath(new URL('../', import.meta.url));
const publications = JSON.parse(readFileSync(join(root, 'src/data/publications.json'), 'utf8'));
const profile = JSON.parse(readFileSync(join(root, 'src/data/profile.json'), 'utf8'));
const normalize = value => value.trim().replace(/\s+/g, ' ');
const preservedNames = new Set([profile.name, ...publications.map(item => item.authors).filter(Boolean)].map(normalize));
const japanese = /[\p{Script=Hiragana}\p{Script=Katakana}\p{Script=Han}]/u;

function htmlFiles(directory) {
    return readdirSync(directory, { withFileTypes: true }).flatMap(entry => {
        const path = join(directory, entry.name);
        return entry.isDirectory() ? htmlFiles(path) : path.endsWith('.html') ? [path] : [];
    });
}

function untranslatedText(document) {
    const missing = new Set();
    const check = value => {
        const source = normalize(value);
        if (source && !preservedNames.has(source) && japanese.test(translateText(source, 'en'))) missing.add(source);
    };
    const visit = node => {
        const attributes = new Map((node.attrs ?? []).map(attribute => [attribute.name, attribute.value]));
        // Match the language client's exclusions; author names stay in their original spelling.
        if (['script', 'style', 'noscript'].includes(node.tagName) || attributes.has('data-language-option') || attributes.has('data-i18n-ignore')) return;
        if (node.nodeName === '#text') check(node.value);
        for (const name of ['alt', 'aria-label', 'title']) if (attributes.has(name)) check(attributes.get(name));
        if (node.tagName === 'meta' && attributes.get('name') === 'description') check(attributes.get('content') ?? '');
        for (const child of node.childNodes ?? []) visit(child);
    };
    visit(document);
    return [...missing];
}

const pages = htmlFiles(join(root, 'dist'));
assert.ok(pages.length > 0, 'Build the site before checking rendered translations');
for (const path of pages) {
    test(`English coverage: ${path.slice(root.length)}`, () => {
        const document = parse(readFileSync(path, 'utf8'));
        assert.deepEqual(untranslatedText(document), [], 'Visible text, metadata, and accessibility labels need English translations');
    });
}
