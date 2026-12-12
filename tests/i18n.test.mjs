import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { chooseLanguage, translateText } from '../src/i18n/translate.ts';

const data = name => JSON.parse(readFileSync(new URL(`../src/data/${name}.json`, import.meta.url), 'utf8'));
const japanese = /[ぁ-んァ-ヶ一-龥]/;

test('explicit URL language overrides the saved preference; unsupported values use the preference', () => {
    assert.equal(chooseLanguage(new URL('https://example.test/personal?lang=en#private-projects'), 'ja'), 'en');
    assert.equal(chooseLanguage(new URL('https://example.test/?lang=ja'), 'en'), 'ja');
    assert.equal(chooseLanguage(new URL('https://example.test/?lang=fr'), 'en'), 'en');
    assert.equal(chooseLanguage(new URL('https://example.test/')), 'ja');
});

test('all current project and achievement content has English translations', () => {
    const records = [...data('projects'), ...data('personal'), ...data('publications')];
    for (const record of records) {
        for (const field of ['title', 'shortTitle', 'description', 'imageAlt', 'venue', 'year', 'role', 'category', 'tags']) {
            if (!record[field]) continue;
            for (const value of [record[field]].flat()) {
                assert.equal(japanese.test(translateText(value, 'en')), false, `${record.slug || record.id}: ${field}`);
                assert.equal(translateText(value, 'ja'), value, 'Japanese source must be preserved');
            }
        }
    }
    for (const record of data('education')) {
        for (const field of ['period', 'school', 'dept']) {
            assert.equal(japanese.test(translateText(record[field], 'en')), false, field);
        }
    }
});

test('profile keywords and every photo caption, location, and comment translate', () => {
    const profile = data('profile');
    const values = [profile.affiliation, profile.department, profile.role, ...profile.keywords];
    for (const photo of data('life').photos) values.push(photo.caption, photo.location, photo.comment);
    for (const value of values) {
        assert.equal(japanese.test(translateText(value, 'en')), false, value);
        assert.equal(translateText(value, 'ja'), value, 'Japanese source must be preserved');
    }
});

test('a known event name still translates when a year is appended with or without a space', () => {
    const name = '全国脊髄損傷者連合会兵庫県支部講演会';
    for (const source of [`${name}2026`, `${name} 2027`]) {
        assert.equal(japanese.test(translateText(source, 'en')), false, source);
        assert.ok(translateText(source, 'en').endsWith(source.slice(-4)));
        assert.equal(translateText(source, 'ja'), source);
    }
    assert.equal(translateText('未登録の会議2026', 'en'), '未登録の会議2026');
});

test('formatted text, metadata, dates, counts, and filter announcements translate as complete phrases', () => {
    assert.equal(translateText('研究開発課 / 特別研究員', 'en'), 'Department of Research and Development / Research Fellow');
    assert.equal(translateText(' 個人制作のアーカイブ | PRIVATE GARAGE ', 'en'), ' Personal Project Archive | PRIVATE GARAGE ');
    assert.equal(translateText('2026.04 – 現在', 'en'), '2026.04 – present');
    assert.equal(translateText('13件', 'en'), '13 entries');
    assert.equal(translateText('動作解析：2件のプロジェクトを表示', 'en'), 'Motion Analysis: 2 projects shown');
    assert.equal(translateText('研究情報の確認日 2026.12.06', 'en'), 'Research information verified: 2026.12.06');
    assert.equal(translateText('"明洞の夜"', 'en'), '"A night in Myeongdong"');
});

test('author spellings, identifiers, links, and unknown names are never guessed or rewritten', () => {
    for (const record of data('publications')) {
        assert.equal(translateText(record.authors, 'en'), record.authors);
        assert.equal(translateText(record.url, 'en'), record.url);
    }
    for (const value of ['24K15063', 'HAPPI PRINT', '開發 学人', 'Gakuto Kaihotsu']) {
        assert.equal(translateText(value, 'en'), value);
    }
});
