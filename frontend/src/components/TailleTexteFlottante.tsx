import type { ReactNode } from "react";
import { useT } from "../i18n/I18nProvider";
import { agrandir, pourcentage, reduire, TAILLE_DEFAUT, TAILLE_MAX, TAILLE_MIN } from "../lib/tailleTexte";

/** Boutons A− / A+ FLOTTANTS : posés au-dessus de la zone qui défile (jamais dedans), ils restent visibles
 *  sur toute la longueur de l'épreuve. Un clic sur le pourcentage revient à 100 %. */
export function TailleTexteFlottante({ taille, onChange, extra }: { taille: number; onChange: (t: number) => void; extra?: ReactNode }) {
  const t = useT();
  const bouton =
    "flex h-9 min-w-9 items-center justify-center rounded-full px-2 text-sm font-semibold text-ink hover:bg-highlight-soft disabled:opacity-35 disabled:hover:bg-transparent";
  return (
    // Contrôles FLOTTANTS : posés en haut à droite du lecteur, ils se figent sous l'en-tête quand la page défile
    // (sticky, hauteur nulle : ils ne poussent rien) — toujours visibles et cliquables, sans masquer la barre d'outils.
    <div className="pointer-events-none sticky z-20 h-0" style={{ top: "var(--header-h, 4.5rem)" }}>
    <div className="pointer-events-auto absolute right-6 top-3 flex items-center gap-2">
    {extra}
    <div
      role="group"
      aria-label={t("textsize.label")}
      className="flex items-center gap-0.5 rounded-full border border-ink-soft/20 bg-paper-raised/90 p-0.5 shadow-md backdrop-blur"
    >
      <button type="button" onClick={() => onChange(reduire(taille))} disabled={taille <= TAILLE_MIN} aria-label={`A−, ${t("textsize.smaller")}`} title={t("textsize.smaller")} className={bouton}>
        <span aria-hidden="true" className="text-xs">A</span>
        <span aria-hidden="true">−</span>
      </button>
      <button
        type="button"
        onClick={() => onChange(TAILLE_DEFAUT)}
        aria-label={t("textsize.reset", { pct: pourcentage(taille) })}
        title={t("textsize.reset", { pct: pourcentage(taille) })}
        className="min-w-[3.25rem] rounded-full px-1 font-mono-tag text-[11px] text-ink-soft hover:bg-highlight-soft"
      >
        {pourcentage(taille)} %
      </button>
      <button type="button" onClick={() => onChange(agrandir(taille))} disabled={taille >= TAILLE_MAX} aria-label={`A+, ${t("textsize.larger")}`} title={t("textsize.larger")} className={bouton}>
        <span aria-hidden="true" className="text-base">A</span>
        <span aria-hidden="true">+</span>
      </button>
    </div>
    </div>
    </div>
  );
}
