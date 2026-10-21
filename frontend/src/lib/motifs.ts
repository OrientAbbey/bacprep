/** Motifs de signalement — source unique partagée par la modale élève (SignalementModal) et le back-office
 * (SignalementsPanel). Les libellés sont des clés de traduction (`report.reason_*`), jamais du texte figé. */
import type { MotifSignalement } from "../api/types";
import type { TranslationKey } from "../i18n/fr";

export const MOTIFS: { value: MotifSignalement; cle: TranslationKey }[] = [
  { value: "contenu_illisible", cle: "report.reason_contenu_illisible" },
  { value: "erreur_enonce", cle: "report.reason_erreur_enonce" },
  { value: "corrige_manquant", cle: "report.reason_corrige_manquant" },
  { value: "image_cassee", cle: "report.reason_image_cassee" },
  { value: "autre", cle: "report.reason_autre" },
];

/** Libellé d'un motif dans la langue courante ; un motif inconnu (ancienne donnée) est affiché tel quel. */
export function motifLabel(motif: string, t: (key: TranslationKey) => string): string {
  const m = MOTIFS.find((x) => x.value === motif);
  return m ? t(m.cle) : motif;
}
