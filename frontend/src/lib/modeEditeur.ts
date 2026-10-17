/** Mode d'affichage de l'éditeur de contenu (console admin) : texte seul, rendu seul, ou les deux ensemble. */
export type ModeEditeur = "texte" | "rendu" | "cote";
export const MODES_EDITEUR: readonly ModeEditeur[] = ["texte", "rendu", "cote"];
const CLE = "modeEditeurContenu";

/** Toute valeur inconnue (ou absente) retombe sur le mode texte. */
export function normaliserMode(valeur: unknown): ModeEditeur {
  return MODES_EDITEUR.includes(valeur as ModeEditeur) ? (valeur as ModeEditeur) : "texte";
}

export function lireMode(stockage: Pick<Storage, "getItem"> | null = typeof localStorage === "undefined" ? null : localStorage): ModeEditeur {
  try {
    return normaliserMode(stockage?.getItem(CLE));
  } catch {
    return "texte"; // stockage indisponible (navigation privée…)
  }
}

export function ecrireMode(mode: ModeEditeur, stockage: Pick<Storage, "setItem"> | null = typeof localStorage === "undefined" ? null : localStorage) {
  try {
    stockage?.setItem(CLE, normaliserMode(mode));
  } catch {
    /* préférence non mémorisée : sans conséquence */
  }
}
