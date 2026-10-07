import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { fr, type Dictionary, type TranslationKey } from "./fr";

export type Lang = "fr" | "en";
const STORAGE_KEY = "lang";

type Vars = Record<string, string | number>;

interface I18nValue {
  lang: Lang;
  setLang: (lang: Lang) => void;
  /** Traduit `key`. `{var}` remplacés ; si `vars.n` existe et que `key_one`
   *  / `key_other` existent, le pluriel est choisi via Intl.PluralRules. */
  t: (key: TranslationKey, vars?: Vars) => string;
  /** Code de locale pour Intl (dates, nombres, devises). */
  locale: string;
}

const I18nContext = createContext<I18nValue | null>(null);

function detectLang(): Lang {
  try {
    const stored = localStorage.getItem(STORAGE_KEY);
    if (stored === "fr" || stored === "en") return stored;
  } catch {
    /* stockage indisponible : on retombe sur la langue du navigateur */
  }
  return typeof navigator !== "undefined" && navigator.language?.toLowerCase().startsWith("en") ? "en" : "fr";
}

async function loadDictionary(lang: Lang): Promise<Dictionary> {
  if (lang === "fr") return fr;
  return (await import("./en")).en;
}

/** Remplace `{var}` ; fonction pure, testée à part. */
export function interpolate(template: string, vars?: Vars): string {
  if (!vars) return template;
  return template.replace(/\{(\w+)\}/g, (m, name) => (name in vars ? String(vars[name]) : m));
}

export function translate(dict: Dictionary, key: TranslationKey, vars: Vars | undefined, locale: string): string {
  let k: string = key;
  if (vars && typeof vars.n === "number") {
    const plural = `${key}_${new Intl.PluralRules(locale).select(vars.n) === "one" ? "one" : "other"}`;
    if (plural in dict) k = plural;
  }
  const raw = (dict as Record<string, string>)[k] ?? (fr as Record<string, string>)[k] ?? key;
  return interpolate(raw, vars);
}

// Dictionnaire actif, lisible hors composants React (ErrorBoundary est une classe).
let activeDict: Dictionary = fr;
let activeLocale = "fr-FR";

/** Locale Intl de la langue active (dates, nombres) — lisible hors composants React. */
export const currentLocale = () => activeLocale;

/** Traduction hors hooks : même résultat que `t()` dans la langue courante. */
export function tStatic(key: TranslationKey, vars?: Vars): string {
  return translate(activeDict, key, vars, activeLocale);
}

export function I18nProvider({ children }: { children: React.ReactNode }) {
  const [lang, setLangState] = useState<Lang>(detectLang);
  const [dict, setDict] = useState<Dictionary | null>(lang === "fr" ? fr : null);

  useEffect(() => {
    let cancelled = false;
    loadDictionary(lang).then((d) => {
      if (!cancelled) setDict(d);
    });
    document.documentElement.lang = lang;
    return () => {
      cancelled = true;
    };
  }, [lang]);

  const setLang = useCallback((next: Lang) => {
    try {
      localStorage.setItem(STORAGE_KEY, next);
    } catch {
      /* sans conséquence : la langue ne sera simplement pas mémorisée */
    }
    setLangState(next);
  }, []);

  const locale = lang === "en" ? "en-GB" : "fr-FR";
  activeDict = dict ?? fr;
  activeLocale = locale;
  const value = useMemo<I18nValue>(
    () => ({ lang, setLang, locale, t: (key, vars) => translate(dict ?? fr, key, vars, locale) }),
    [lang, setLang, locale, dict]
  );

  // Dictionnaire EN pas encore chargé : on n'affiche rien (quelques ms)
  // plutôt qu'un flash de français.
  if (!dict) return null;
  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>;
}

export function useI18n(): I18nValue {
  const ctx = useContext(I18nContext);
  if (!ctx) throw new Error("useI18n doit être utilisé dans <I18nProvider>");
  return ctx;
}

/** Raccourci : `const t = useT();` */
export function useT() {
  return useI18n().t;
}
