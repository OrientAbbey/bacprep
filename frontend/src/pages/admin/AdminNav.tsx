import type React from "react";
import { useT } from "../../i18n/I18nProvider";
import type { TranslationKey } from "../../i18n/fr";

export type OngletAdmin =
  | "epreuves"
  | "import"
  | "sauvegardes"
  | "utilisateurs"
  | "parametres"
  | "journal"
  | "signalements"
  | "notifications"
  | "formules";

/** Sections du back-office regroupées par métier : 9 onglets à plat devenaient illisibles. */
export const GROUPES: { titre: TranslationKey; onglets: OngletAdmin[] }[] = [
  { titre: "adm.group_catalogue", onglets: ["epreuves", "import", "formules", "parametres"] },
  { titre: "adm.group_community", onglets: ["utilisateurs", "signalements", "notifications"] },
  { titre: "adm.group_system", onglets: ["sauvegardes", "journal"] },
];

/** Ordre d'affichage (source unique : URL `?tab=`, navigation clavier). */
export const ONGLETS: readonly OngletAdmin[] = GROUPES.flatMap((g) => g.onglets);

/** Navigation du back-office : barre latérale groupée sur grand écran (`tablist` verticale par groupe, un seul
 *  panneau commun) ; menu déroulant à groupes sur petit écran, sans défilement horizontal. */
export function AdminNav({
  tab,
  onSelect,
  libelle,
  onKeyDown,
}: {
  tab: OngletAdmin;
  onSelect: (o: OngletAdmin) => void;
  libelle: (o: OngletAdmin) => string;
  onKeyDown: (e: React.KeyboardEvent, o: OngletAdmin) => void;
}) {
  const t = useT();
  return (
    <nav aria-label={t("adm.sections_du_back_office")} className="lg:sticky lg:top-4 lg:self-start">
      {/* Petit écran : menu déroulant (optgroup = les mêmes groupes) */}
      <select
        value={tab}
        onChange={(e) => onSelect(e.target.value as OngletAdmin)}
        aria-label={t("adm.section_select")}
        className="min-h-[44px] w-full rounded-[2px] border border-ink-soft/25 bg-paper-raised px-3 text-sm lg:hidden"
      >
        {GROUPES.map((g) => (
          <optgroup key={g.titre} label={t(g.titre)}>
            {g.onglets.map((o) => (
              <option key={o} value={o}>
                {libelle(o)}
              </option>
            ))}
          </optgroup>
        ))}
      </select>

      {/* Grand écran : barre latérale */}
      <div className="hidden space-y-4 lg:block">
        {GROUPES.map((g) => (
          <div key={g.titre} role="tablist" aria-orientation="vertical" aria-label={t(g.titre)} className="space-y-0.5">
            <p aria-hidden="true" className="px-3 pb-1 font-mono-tag text-[10px] uppercase tracking-wide text-slate">
              {t(g.titre)}
            </p>
            {g.onglets.map((o) => (
              <button
                key={o}
                role="tab"
                id={`admin-tab-${o}`}
                aria-selected={tab === o}
                aria-controls="admin-panel"
                tabIndex={tab === o ? 0 : -1}
                onClick={() => onSelect(o)}
                onKeyDown={(e) => onKeyDown(e, o)}
                className={`flex min-h-[40px] w-full items-center rounded-md px-3 py-1.5 text-left text-sm ${
                  tab === o ? "bg-ink font-medium text-paper" : "text-ink-soft hover:bg-highlight-soft"
                }`}
              >
                {libelle(o)}
              </button>
            ))}
          </div>
        ))}
      </div>
    </nav>
  );
}
