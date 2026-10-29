/** Mode IMMERSION : masque le « chrome » du site (en-tête, pied de page, et ce que chaque page marque `data-chrome`) pour
 *  rendre le maximum de place à la lecture ou à l'édition. L'état est un attribut de <html> (`data-immersif="1"`) : la règle
 *  CSS de `index.css` fait le reste, sans re-rendu de l'arbre. `useImmersif` permet aux composants de s'y adapter. */
import { useSyncExternalStore } from "react";

const EVENEMENT = "bacprep:immersif";
type Racine = { dataset: Record<string, string | undefined> };

const racineDocument = (): Racine | null => (typeof document === "undefined" ? null : (document.documentElement as unknown as Racine));

export function lireImmersif(racine: Racine | null = racineDocument()): boolean {
  return racine?.dataset.immersif === "1";
}

export function definirImmersif(actif: boolean, racine: Racine | null = racineDocument()) {
  if (!racine) return;
  if (actif) racine.dataset.immersif = "1";
  else delete racine.dataset.immersif;
  if (typeof window !== "undefined") window.dispatchEvent(new Event(EVENEMENT));
}

const abonner = (rappel: () => void) => {
  window.addEventListener(EVENEMENT, rappel);
  return () => window.removeEventListener(EVENEMENT, rappel);
};

/** [actif, définir] — se re-rend quand le mode change (depuis n'importe quel composant). */
export function useImmersif(): [boolean, (actif: boolean) => void] {
  const actif = useSyncExternalStore(abonner, () => lireImmersif(), () => false);
  return [actif, definirImmersif];
}

/** Touche Échap : faut-il quitter l'immersion ? Non si on tape dans un champ ou si une boîte de dialogue est ouverte. */
export function echapQuitteImmersion(cible: { tagName?: string; isContentEditable?: boolean; closest?: (s: string) => unknown } | null): boolean {
  if (!cible) return true;
  if (cible.isContentEditable) return false;
  if (["INPUT", "TEXTAREA", "SELECT"].includes((cible.tagName ?? "").toUpperCase())) return false;
  if (cible.closest?.("[role=dialog], [role=alertdialog], [role=toolbar]")) return false;
  return true;
}
