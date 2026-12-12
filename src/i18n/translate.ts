import messages from './translations.json' with { type: 'json' };

export type Language = 'ja' | 'en';
const english: Record<string, string> = messages;
export const LANGUAGE_STORAGE_KEY = 'portfolio-language';

export function isLanguage(value: unknown): value is Language {
    return value === 'ja' || value === 'en';
}

export function chooseLanguage(url: URL, fallback: Language = 'ja'): Language {
    const requested = url.searchParams.get('lang');
    return isLanguage(requested) ? requested : fallback;
}

/** Exact translations preserve names, source citations, and the Japanese source data. */
export function translateText(source: string, language: Language): string {
    if (language === 'ja') return source;
    const value = source.trim().replace(/\s+/g, ' ');
    let translated = english[value];
    const datedName = value.match(/^(.+?)\s*(\d{4})$/);
    if (!translated && datedName) {
        const name = english[datedName[1].trim()];
        if (name) translated = `${name} ${datedName[2]}`;
    }
    if (!translated && /^\d+件$/.test(value)) translated = `${value.slice(0, -1)} entries`;
    if (!translated && /^研究情報の確認日\s/.test(value)) translated = value.replace(/^研究情報の確認日\s*/, 'Research information verified: ');
    if (!translated && /^\d{4}\.\d{2} – 現在$/.test(value)) translated = value.replace('現在', 'present');
    if (!translated && value.endsWith(' 制作物')) translated = `${value.slice(0, -4)} — finished work`;
    if (!translated && value.includes(' | ')) translated = value.split(' | ').map(part => part === '開發 学人' ? 'Gakuto Kaihotsu' : translateText(part, language)).join(' | ');
    if (!translated && value.includes(' / ')) translated = value.split(' / ').map(part => translateText(part, language)).join(' / ');
    if (!translated && /^".*"$/.test(value)) translated = `"${translateText(value.slice(1, -1).trim(), language)}"`;
    const filterResult = value.match(/^(.*)：(\d+)件のプロジェクトを表示$/);
    if (!translated && filterResult) translated = `${translateText(filterResult[1], language)}: ${filterResult[2]} projects shown`;
    if (!translated) return source;
    return source.replace(source.trim(), translated);
}
