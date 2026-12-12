import { chooseLanguage, isLanguage, LANGUAGE_STORAGE_KEY, translateText, type Language } from './translate';

type TextState = { source: string; rendered: string };
const textSources = new WeakMap<Text, TextState>();
const attributeSources = new WeakMap<Element, Map<string, TextState>>();
const ignored = 'script, style, noscript, [data-language-option], [data-i18n-ignore]';

function savedLanguage(): Language {
    try {
        const saved = localStorage.getItem(LANGUAGE_STORAGE_KEY);
        if (isLanguage(saved)) return saved;
    } catch { /* Language selection still works when storage is blocked. */ }
    return 'ja';
}

let activeLanguage = chooseLanguage(new URL(location.href), savedLanguage());

export function localizePage(page: Document, language: Language) {
    page.documentElement.lang = language;
    const walker = page.createTreeWalker(page.documentElement, NodeFilter.SHOW_TEXT);
    let node: Node | null;
    while ((node = walker.nextNode())) {
        const text = node as Text;
        if (!text.data.trim() || text.parentElement?.closest(ignored)) continue;
        let state = textSources.get(text);
        if (!state || text.data !== state.rendered) state = { source: text.data, rendered: text.data };
        state.rendered = translateText(state.source, language);
        text.data = state.rendered;
        textSources.set(text, state);
    }
    for (const element of page.querySelectorAll('[alt], [aria-label], [title], meta[name="description"]')) {
        if (element.closest(ignored)) continue;
        const sources = attributeSources.get(element) || new Map<string, TextState>();
        for (const attribute of ['alt', 'aria-label', 'title', ...(element.matches('meta[name="description"]') ? ['content'] : [])]) {
            const value = element.getAttribute(attribute);
            if (value === null) continue;
            let state = sources.get(attribute);
            if (!state || value !== state.rendered) state = { source: value, rendered: value };
            state.rendered = translateText(state.source, language);
            element.setAttribute(attribute, state.rendered);
            sources.set(attribute, state);
        }
        attributeSources.set(element, sources);
    }
    // Carry English into internal URLs as well as storage, including full reloads and shared links.
    for (const link of page.querySelectorAll<HTMLAnchorElement>('a[href^="/"]')) {
        const sources = attributeSources.get(link) || new Map<string, TextState>();
        const value = link.getAttribute('href')!;
        let state = sources.get('href');
        if (!state || value !== state.rendered) state = { source: value, rendered: value };
        if (language === 'en') {
            const url = new URL(state.source, location.origin);
            if (url.origin !== location.origin) continue;
            url.searchParams.set('lang', 'en');
            state.rendered = `${url.pathname}${url.search}${url.hash}`;
        } else state.rendered = state.source;
        link.setAttribute('href', state.rendered);
        sources.set('href', state);
        attributeSources.set(link, sources);
    }
    page.querySelectorAll<HTMLButtonElement>('[data-language-option]').forEach(button => {
        button.setAttribute('aria-pressed', String(button.dataset.languageOption === language));
    });
}

function applyLanguage(language: Language, updateUrl = false) {
    activeLanguage = language;
    localizePage(document, language);
    if (updateUrl) {
        const url = new URL(location.href);
        url.searchParams.set('lang', language);
        history.replaceState(history.state, '', url);
        try { localStorage.setItem(LANGUAGE_STORAGE_KEY, language); } catch { /* Use the current language for this session. */ }
    }
    document.dispatchEvent(new CustomEvent('portfolio:language-change', { detail: language }));
}

document.addEventListener('click', event => {
    const button = event.target instanceof Element ? event.target.closest<HTMLButtonElement>('[data-language-option]') : null;
    const language = button?.dataset.languageOption;
    if (isLanguage(language)) applyLanguage(language, true);
});

// Translate the incoming document before Astro swaps it into view.
document.addEventListener('astro:before-swap', event => {
    const transition = event as Event & { newDocument: Document; to: URL };
    activeLanguage = chooseLanguage(transition.to, activeLanguage);
    localizePage(transition.newDocument, activeLanguage);
});
document.addEventListener('astro:page-load', () => applyLanguage(chooseLanguage(new URL(location.href), activeLanguage)));
window.addEventListener('popstate', () => applyLanguage(chooseLanguage(new URL(location.href), activeLanguage)));
applyLanguage(activeLanguage);
