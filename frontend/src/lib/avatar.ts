/** Pré-contrôle d'une photo de profil AVANT l'envoi (retour immédiat, sans réseau). Le serveur reste l'autorité : il
 *  valide le contenu réel, recadre en carré 256×256 et supprime les métadonnées. */
export const AVATAR_MAX_OCTETS = 2 * 1024 * 1024;
export const AVATAR_TYPES = ["image/jpeg", "image/png", "image/webp"] as const;

export type ProblemeAvatar = "type" | "poids";

/** `null` si le fichier peut être envoyé ; sinon la raison du refus. */
export function controlerAvatar(fichier: { type: string; size: number }): ProblemeAvatar | null {
  if (!(AVATAR_TYPES as readonly string[]).includes(fichier.type)) return "type";
  if (fichier.size > AVATAR_MAX_OCTETS) return "poids";
  return null;
}
