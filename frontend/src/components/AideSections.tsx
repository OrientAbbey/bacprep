import { useT } from "../i18n/I18nProvider";
import type { SectionAide } from "../lib/aide";

/** Sommaire (ancres) + sections d'aide : un titre et une liste de points par section. */
export function AideSections({ sections }: { sections: SectionAide[] }) {
  const t = useT();
  return (
    <>
      <nav aria-label={t("help.toc")} className="rounded-lg border border-ink-soft/15 bg-paper-raised p-4">
        <p className="font-mono-tag text-[10px] text-ink-soft">{t("help.toc")}</p>
        <ul className="mt-2 grid gap-x-6 gap-y-1 sm:grid-cols-2">
          {sections.map((s) => (
            <li key={s.id}>
              <a href={`#aide-${s.id}`} className="inline-block py-1 text-sm text-ink underline-offset-2 hover:underline">
                {t(s.titre)}
              </a>
            </li>
          ))}
        </ul>
      </nav>
      {sections.map((s) => (
        <section key={s.id} id={`aide-${s.id}`} aria-labelledby={`aide-${s.id}-titre`} className="scroll-mt-[calc(var(--header-h,4.5rem)+1rem)]">
          <h2 id={`aide-${s.id}-titre`} className="font-serif-brand text-lg">
            {t(s.titre)}
          </h2>
          <ul className="mt-2 list-disc space-y-1.5 pl-5 text-sm leading-relaxed text-ink">
            {s.items.map((cle) => (
              <li key={cle}>{t(cle)}</li>
            ))}
          </ul>
        </section>
      ))}
    </>
  );
}
