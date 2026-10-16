/** Copie `texte` dans le presse-papiers TEL QUEL (espaces, indentations, sauts de ligne conservés).
 *  API moderne d'abord ; repli par un `<textarea>` temporaire quand elle est indisponible (HTTP non sécurisé,
 *  permission refusée, vieux navigateur). Renvoie `true` si la copie a réussi. */
export async function copierTexte(texte: string): Promise<boolean> {
  try {
    if (typeof navigator !== "undefined" && navigator.clipboard?.writeText && typeof window !== "undefined" && window.isSecureContext) {
      await navigator.clipboard.writeText(texte);
      return true;
    }
  } catch {
    /* on tente le repli */
  }
  try {
    if (typeof document === "undefined") return false;
    const zone = document.createElement("textarea");
    zone.value = texte;
    zone.setAttribute("readonly", "");
    zone.style.cssText = "position:fixed;top:0;left:0;opacity:0;pointer-events:none";
    document.body.appendChild(zone);
    zone.select();
    const ok = document.execCommand("copy");
    zone.remove();
    return ok;
  } catch {
    return false;
  }
}
