import { Link } from "react-router-dom";
import { useT } from "../i18n/I18nProvider";
import type { TranslationKey } from "../i18n/fr";

const BLOCS: { id: string; titre: TranslationKey; items: TranslationKey[] }[] = [
  { id: "objectif", titre: "about.mission_title", items: ["about.mission_1", "about.mission_2"] },
  { id: "contenu", titre: "about.content_title", items: ["about.content_1", "about.content_2", "about.content_3", "about.content_4"] },
  { id: "donnees", titre: "about.data_title", items: ["about.data_1", "about.data_2"] },
  { id: "retour", titre: "about.feedback_title", items: ["about.feedback_1", "about.feedback_2"] },
];

/** « À propos » : mission, contenu et rappel des données personnelles ; renvoie vers l'aide. */
export function AboutPage() {
  const t = useT();
  return (
    <article className="mx-auto max-w-3xl space-y-6">
      <header>
        <h1 className="font-serif-brand text-2xl">{t("about.title")}</h1>
        <p className="mt-2 text-sm leading-relaxed text-ink-soft">{t("about.lead")}</p>
      </header>
      {BLOCS.map((b) => (
        <section key={b.id} aria-labelledby={`apropos-${b.id}`}>
          <h2 id={`apropos-${b.id}`} className="font-serif-brand text-lg">{t(b.titre)}</h2>
          <ul className="mt-2 list-disc space-y-1.5 pl-5 text-sm leading-relaxed text-ink">
            {b.items.map((k) => (
              <li key={k}>{t(k)}</li>
            ))}
          </ul>
        </section>
      ))}
      <p className="flex flex-wrap gap-x-4 gap-y-1 text-sm">
        <Link to="/aide" className="underline">{t("about.help_cta")}</Link>
        <Link to="/confidentialite" className="underline">{t("footer.privacy")}</Link>
        <Link to="/conditions" className="underline">{t("footer.terms")}</Link>
      </p>
    </article>
  );
}
