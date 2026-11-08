import { PanelLeftClose, PanelLeftOpen } from "lucide-react";
import type React from "react";
import { useCallback, useEffect, useRef, useState } from "react";
import { useClickOutside } from "../../lib/useClickOutside";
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
  | "formules"
  | "gabarits";

/** Sections du back-office regroupées par métier : 9 onglets à plat devenaient illisibles. */
export const GROUPES: { titre: TranslationKey; onglets: OngletAdmin[] }[] = [
  { titre: "adm.group_catalogue", onglets: ["epreuves", "import", "gabarits", "formules", "parametres"] },
  { titre: "adm.group_community", onglets: ["utilisateurs", "signalements", "notifications"] },
  { titre: "adm.group_system", onglets: ["sauvegardes", "journal"] },
];

/** Ordre d'affichage (source unique : URL `?tab=`, navigation clavier). */
export const ONGLETS: readonly OngletAdmin[] = GROUPES.flatMap((g) => g.onglets);

/** Navigation du back-office : barre latérale groupée sur grand écran (`tablist` verticale par groupe, un seul
 *  panneau commun) ; menu déroulant à groupes sur petit écran, sans défilement horizontal.
 *
 *  Sur grand écran la barre est REPLIABLE (`replie`, mémorisé par le parent) pour rendre sa largeur au contenu : replié,
 *  un bouton « Menu · section » ouvre la même liste en volet flottant (fermé par le choix d'un onglet, Échap ou un clic
 *  extérieur) et permet de la ré-épingler. Une seule série d'onglets est dans le DOM à la fois : les `id` restent uniques. */
export function AdminNav({
  tab,
  onSelect,
  libelle,
  onKeyDown,
  replie,
  onChangerReplie,
}: {
  tab: OngletAdmin;
  onSelect: (o: OngletAdmin) => void;
  libelle: (o: OngletAdmin) => string;
  onKeyDown: (e: React.KeyboardEvent, o: OngletAdmin) => void;
  replie: boolean;
  onChangerReplie: (replie: boolean) => void;
}) {
  const t = useT();
  const [ouvert, setOuvert] = useState(false); // volet flottant (menu replié)
  const racine = useRef<HTMLDivElement>(null);
  const bouton = useRef<HTMLButtonElement>(null);
  const fermer = useCallback(() => setOuvert(false), []);
  useClickOutside(racine, fermer, replie && ouvert);

  // Ouverture : le focus va sur l'onglet courant (navigation au clavier) ; fermeture à Échap : retour au bouton.
  useEffect(() => {
    if (replie && ouvert) document.getElementById(`admin-tab-${tab}`)?.focus();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ouvert, replie]);
  useEffect(() => {
    if (!replie) setOuvert(false);
  }, [replie]);

  const groupes = (
    <>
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
              onClick={() => {
                onSelect(o);
                if (replie) {
                  setOuvert(false);
                  bouton.current?.focus();
                }
              }}
              onKeyDown={(e) => {
                if (e.key === "Escape" && replie) {
                  e.stopPropagation();
                  setOuvert(false);
                  bouton.current?.focus();
                  return;
                }
                onKeyDown(e, o);
              }}
              className={`flex min-h-[40px] w-full items-center rounded-md px-3 py-1.5 text-left text-sm ${
                tab === o ? "bg-ink font-medium text-paper" : "text-ink-soft hover:bg-highlight-soft"
              }`}
            >
              {libelle(o)}
            </button>
          ))}
        </div>
      ))}
    </>
  );

  return (
    <nav data-chrome aria-label={t("adm.sections_du_back_office")} className="lg:sticky lg:top-[calc(var(--header-h,4.5rem)+1rem)] lg:z-20 lg:self-start">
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

      {/* Grand écran : barre latérale repliable */}
      <div className="hidden lg:block">
        {!replie ? (
          <div className="space-y-4">
            <button
              type="button"
              onClick={() => onChangerReplie(true)}
              aria-expanded={true}
              aria-controls="admin-menu"
              className="flex min-h-[40px] w-full items-center gap-2 rounded-md px-3 text-sm text-ink-soft hover:bg-highlight-soft"
            >
              <PanelLeftClose size={15} strokeWidth={1.75} aria-hidden="true" />
              {t("adm.menu_replier")}
            </button>
            <div id="admin-menu" className="space-y-4">
              {groupes}
            </div>
          </div>
        ) : (
          <div ref={racine} className="relative">
            <button
              ref={bouton}
              type="button"
              onClick={() => setOuvert((v) => !v)}
              onKeyDown={(e) => {
                if (e.key === "Escape") setOuvert(false);
              }}
              aria-expanded={ouvert}
              aria-controls="admin-menu"
              className="flex min-h-[40px] items-center gap-2 rounded-md border border-ink-soft/25 bg-paper-raised px-3 text-sm hover:bg-highlight-soft"
            >
              <PanelLeftOpen size={15} strokeWidth={1.75} aria-hidden="true" />
              {t("adm.menu_ouvrir", { section: libelle(tab) })}
            </button>
            {ouvert ? (
              // Hauteur plafonnée (défilement interne) : le volet ne descend jamais sous la zone du bouton flottant
              // « Assistant console » (fixé en bas à gauche), qui le recouvrirait. L'épinglage est en TÊTE pour la même raison.
              <div
                id="admin-menu"
                className="absolute left-0 top-full z-30 mt-1 max-h-[calc(100dvh-var(--header-h,4.5rem)-9rem)] w-60 space-y-3 overflow-y-auto rounded-lg border border-ink-soft/20 bg-paper-raised p-2 shadow-lg"
              >
                <button
                  type="button"
                  onClick={() => onChangerReplie(false)}
                  className="flex min-h-[40px] w-full items-center gap-2 rounded-md border-b border-ink-soft/15 px-3 pb-2 text-left text-xs text-ink-soft hover:bg-highlight-soft"
                >
                  <PanelLeftOpen size={14} strokeWidth={1.75} aria-hidden="true" />
                  {t("adm.menu_epingler")}
                </button>
                {groupes}
              </div>
            ) : (
              // Panneau fermé : l'onglet courant n'est pas dans le DOM ; ce repère garde l'étiquette du panneau valide.
              <span id={`admin-tab-${tab}`} className="sr-only">
                {libelle(tab)}
              </span>
            )}
          </div>
        )}
      </div>
    </nav>
  );
}
