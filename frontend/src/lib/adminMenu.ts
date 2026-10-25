/** Menu des onglets du back-office : déplié (barre latérale permanente) ou replié (le contenu récupère sa largeur, le menu
 *  s'ouvre en volet flottant à la demande). Préférence mémorisée dans le navigateur ; déplié par défaut. */
const CLE = "adminMenuReplie";

export function lireMenuReplie(stockage: Pick<Storage, "getItem"> | null = typeof localStorage === "undefined" ? null : localStorage): boolean {
  try {
    return stockage?.getItem(CLE) === "1";
  } catch {
    return false; // stockage indisponible (navigation privée…) : menu déplié
  }
}

export function ecrireMenuReplie(replie: boolean, stockage: Pick<Storage, "setItem"> | null = typeof localStorage === "undefined" ? null : localStorage) {
  try {
    stockage?.setItem(CLE, replie ? "1" : "0");
  } catch {
    /* préférence non mémorisée : sans conséquence */
  }
}
