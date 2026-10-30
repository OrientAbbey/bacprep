/** Liens de partage du site (invitation) : WhatsApp, Facebook, Telegram, SMS, e-mail. Tout est construit côté client,
 *  sans SDK ni script tiers (aucun suivi, rien à charger) : ce sont de simples liens vers le service choisi. */
export type CanalInvitation = "whatsapp" | "facebook" | "telegram" | "sms" | "email";

export interface LienPartage {
  canal: CanalInvitation;
  href: string;
  /** Ouvre un site externe (nouvel onglet) ; `sms:` et `mailto:` ouvrent l'application de l'appareil. */
  externe: boolean;
}

/** Adresse partagée : toujours la page d'accueil du site (une épreuve précise peut être payante ou inaccessible à l'invité). */
export const lienSite = (origine: string): string => `${origine.replace(/\/+$/, "")}/`;

export const messageComplet = (texte: string, url: string): string => `${texte} ${url}`;

export function liensPartage(url: string, texte: string, sujet: string): LienPartage[] {
  const u = encodeURIComponent(url);
  const tx = encodeURIComponent(texte);
  const complet = encodeURIComponent(messageComplet(texte, url));
  return [
    { canal: "whatsapp", href: `https://wa.me/?text=${complet}`, externe: true },
    { canal: "facebook", href: `https://www.facebook.com/sharer/sharer.php?u=${u}&quote=${tx}`, externe: true },
    { canal: "telegram", href: `https://t.me/share/url?url=${u}&text=${tx}`, externe: true },
    { canal: "sms", href: `sms:?&body=${complet}`, externe: false },
    { canal: "email", href: `mailto:?subject=${encodeURIComponent(sujet)}&body=${complet}`, externe: false },
  ];
}
