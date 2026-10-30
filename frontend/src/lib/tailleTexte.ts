/** Taille du texte des épreuves (boutons A− / A+), en facteur multiplicatif de la taille de base. */
export const TAILLE_MIN = 0.4;
export const TAILLE_MAX = 1.8;
export const TAILLE_PAS = 0.1;
export const TAILLE_DEFAUT = 1;
const CLE = "tailleTexteEpreuve";

/** Ramène une valeur dans [min, max] et au dixième (évite 1.1 + 0.1 = 1.2000000000000002). */
export function borner(valeur: number): number {
  if (!Number.isFinite(valeur)) return TAILLE_DEFAUT;
  return Math.min(TAILLE_MAX, Math.max(TAILLE_MIN, Math.round(valeur * 10) / 10));
}

export const agrandir = (t: number) => borner(t + TAILLE_PAS);
export const reduire = (t: number) => borner(t - TAILLE_PAS);
export const pourcentage = (t: number) => Math.round(t * 100);

export function lireTaille(stockage: Pick<Storage, "getItem"> | null = typeof localStorage === "undefined" ? null : localStorage): number {
  try {
    const brut = stockage?.getItem(CLE);
    return brut == null ? TAILLE_DEFAUT : borner(Number(brut));
  } catch {
    return TAILLE_DEFAUT; // stockage indisponible (navigation privée…)
  }
}

export function ecrireTaille(t: number, stockage: Pick<Storage, "setItem"> | null = typeof localStorage === "undefined" ? null : localStorage) {
  try {
    stockage?.setItem(CLE, String(borner(t)));
  } catch {
    /* préférence non mémorisée : sans conséquence */
  }
}
