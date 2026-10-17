/** Lecture « page par page » : une page = une colonne CSS de la largeur de la fenêtre de lecture.
 *  Ce module ne contient que la logique pure (testable sans navigateur) ; le DOM est dans PagedContent. */

export type Affichage = "defilement" | "pages";
const CLE = "affichageEpreuve";

/** Écart entre deux colonnes : jamais visible (la fenêtre n'en montre qu'une), mais le pas d'une page en dépend. */
export const ECART_PAGES = 48;

/** Toute valeur inconnue (ou absente) retombe sur le défilement continu, comportement historique. */
export function normaliserAffichage(valeur: unknown): Affichage {
  return valeur === "pages" ? "pages" : "defilement";
}

export function lireAffichage(stockage: Pick<Storage, "getItem"> | null = typeof localStorage === "undefined" ? null : localStorage): Affichage {
  try {
    return normaliserAffichage(stockage?.getItem(CLE));
  } catch {
    return "defilement"; // stockage indisponible (navigation privée…)
  }
}

export function ecrireAffichage(a: Affichage, stockage: Pick<Storage, "setItem"> | null = typeof localStorage === "undefined" ? null : localStorage) {
  try {
    stockage?.setItem(CLE, normaliserAffichage(a));
  } catch {
    /* préférence non mémorisée : sans conséquence */
  }
}

/** Nombre de colonnes (pages) à partir de la largeur défilable : n colonnes mesurent n·largeur + (n−1)·écart. */
export function nombrePages(largeurDefilable: number, largeur: number, ecart = ECART_PAGES): number {
  if (!(largeur > 0) || !Number.isFinite(largeurDefilable)) return 1;
  return Math.max(1, Math.round((largeurDefilable + ecart) / (largeur + ecart)));
}

/** Ramène un numéro de page (0-based) dans [0, total − 1]. */
export function bornerPage(page: number, total: number): number {
  if (!Number.isFinite(page)) return 0;
  return Math.min(Math.max(0, Math.round(page)), Math.max(0, total - 1));
}

/** Un bloc du Markdown (offset source `start`) et la page où il commence. */
export type ElementPage = { start: number; page: number };

/** Ancre d'une page : de quoi la retrouver après un changement de mise en page (A−/A+, redimensionnement…).
 *  = le premier bloc (dans le texte) qui commence sur la page ; à défaut (page occupée par la suite d'un long
 *  paragraphe), le dernier bloc commencé sur la page précédente la plus proche. `null` si aucun bloc. */
export function ancrePourPage(items: readonly ElementPage[], page: number): number | null {
  const ici = items.filter((e) => e.page === page);
  if (ici.length) return Math.min(...ici.map((e) => e.start));
  const avant = items.filter((e) => e.page < page);
  if (!avant.length) return items.length ? Math.min(...items.map((e) => e.start)) : null;
  const derniere = Math.max(...avant.map((e) => e.page));
  return Math.max(...avant.filter((e) => e.page === derniere).map((e) => e.start));
}

/** Page (0-based) où se trouve maintenant le bloc d'ancre `ancre` ; si ce bloc n'existe plus, celui qui le précède. */
export function pagePourAncre(items: readonly ElementPage[], ancre: number): number {
  const exact = items.filter((e) => e.start === ancre);
  if (exact.length) return Math.min(...exact.map((e) => e.page));
  const avant = items.filter((e) => e.start < ancre);
  if (!avant.length) return 0;
  const proche = Math.max(...avant.map((e) => e.start));
  return Math.min(...avant.filter((e) => e.start === proche).map((e) => e.page));
}

/** Balayage tactile : +1 = page suivante (doigt vers la gauche), −1 = précédente, 0 = trop court ou trop vertical. */
export function directionBalayage(dx: number, dy: number, seuil = 50): -1 | 0 | 1 {
  if (Math.abs(dx) < seuil || Math.abs(dx) < 1.5 * Math.abs(dy)) return 0;
  return dx < 0 ? 1 : -1;
}

export type ActionPage = "suivante" | "precedente" | "premiere" | "derniere";

/** Touche → action. Maj/Ctrl/Alt/Méta sont laissés au navigateur (Maj+flèches = sélection au clavier). */
export function actionClavier(e: { key: string; shiftKey?: boolean; ctrlKey?: boolean; metaKey?: boolean; altKey?: boolean }): ActionPage | null {
  if (e.shiftKey || e.ctrlKey || e.metaKey || e.altKey) return null;
  switch (e.key) {
    case "ArrowRight":
    case "PageDown":
      return "suivante";
    case "ArrowLeft":
    case "PageUp":
      return "precedente";
    case "Home":
      return "premiere";
    case "End":
      return "derniere";
    default:
      return null;
  }
}
