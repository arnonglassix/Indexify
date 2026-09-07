import React, { useState, useEffect } from 'react';
import { I18nContext, TRANSLATIONS, type Language } from './i18n';

export const I18nProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
    const [lang, setLangState] = useState<Language>(() => {
        const saved = localStorage.getItem('holycow_lang');
        return (saved === 'en' || saved === 'he') ? saved : 'he';
    });

    const setLang = (newLang: Language) => {
        setLangState(newLang);
        localStorage.setItem('holycow_lang', newLang);
        document.documentElement.dir = newLang === 'he' ? 'rtl' : 'ltr';
        document.documentElement.lang = newLang;
    };

    useEffect(() => {
        document.documentElement.dir = lang === 'he' ? 'rtl' : 'ltr';
        document.documentElement.lang = lang;
    }, [lang]);

    const dir = lang === 'he' ? 'rtl' : 'ltr';
    const t = TRANSLATIONS[lang];

    return (
        <I18nContext.Provider value={{ lang, setLang, t, dir }}>
            {children}
        </I18nContext.Provider>
    );
};
