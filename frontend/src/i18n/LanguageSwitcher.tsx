import { useI18n } from "./I18nProvider";

/** Bascule FR / EN : deux boutons, l'actif est marqué `aria-pressed`. */
export function LanguageSwitcher({ className = "" }: { className?: string }) {
  const { lang, setLang, t } = useI18n();
  return (
    <div role="group" aria-label={t("lang.label")} className={`flex items-center gap-1 font-mono-tag text-[11px] ${className}`}>
      {(["fr", "en"] as const).map((code) => (
        <button
          key={code}
          type="button"
          lang={code}
          onClick={() => setLang(code)}
          aria-pressed={lang === code}
          title={t(`lang.${code}`)}
          className={`min-h-[32px] rounded-full px-2 uppercase ${
            lang === code ? "bg-ink text-paper" : "text-ink-soft hover:bg-highlight-soft"
          }`}
        >
          {code}
        </button>
      ))}
    </div>
  );
}
