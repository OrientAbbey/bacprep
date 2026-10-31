/** Remplace le texte alternatif des balises `![alt](/api/files/<id>…)` d'une image par une description proposée.
 *  On ne remplace QUE un alt vide ou le mot « légende » inséré par défaut : une description déjà rédigée par un humain n'est jamais
 *  écrasée. */
const PLACEHOLDERS = new Set(["", "légende", "legende", "caption"]);

export interface ResultatDescription {
  markdown: string;
  remplacees: number;
  conservees: number;
}

const echapper = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

export function appliquerDescription(markdown: string, fileId: string, description: string): ResultatDescription {
  const re = new RegExp(`!\\[([^\\]]*)\\]\\((/api/files/${echapper(fileId)}(?:[?#][^)\\s]*)?)\\)`, "g");
  let remplacees = 0;
  let conservees = 0;
  const propre = description.replace(/[\][]/g, " ").replace(/\s+/g, " ").trim(); // sécurité en plus du nettoyage serveur : jamais de crochet dans un alt
  const sortie = markdown.replace(re, (tout, alt: string, url: string) => {
    if (!PLACEHOLDERS.has(alt.trim().toLowerCase())) {
      conservees++;
      return tout;
    }
    remplacees++;
    return `![${propre}](${url})`;
  });
  return { markdown: sortie, remplacees, conservees };
}
