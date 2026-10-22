import { ApiError, ApiTimeoutError } from "../api/client";
import type { TranslationKey } from "../i18n/fr";
import { detailServeur } from "./streamWithRetry";

export type CategorieErreur = "hors_ligne" | "delai" | "limite" | "refuse" | "serveur" | "inconnue";

/** Classe une erreur d'appel API : panne réseau (fetch rejette en `TypeError`, ou navigateur hors ligne),
 *  délai dépassé, trop de tentatives (429), refus (4xx), erreur serveur (5xx). Sert à afficher un message
 *  qui dit la VRAIE cause — pas « identifiants refusés » quand c'est la connexion qui manque. */
export function categoriser(err: unknown): CategorieErreur {
  if (err instanceof ApiTimeoutError || (err as Error)?.name === "ApiTimeoutError") return "delai";
  if (typeof navigator !== "undefined" && navigator.onLine === false) return "hors_ligne";
  if (err instanceof TypeError) return "hors_ligne";
  const status = err instanceof ApiError ? err.status : (err as { status?: number })?.status;
  if (typeof status === "number") {
    if (status === 429) return "limite";
    if (status >= 500) return "serveur";
    if (status >= 400) return "refuse";
  }
  return "inconnue";
}

const CLES: Record<Exclude<CategorieErreur, "refuse">, TranslationKey> = {
  hors_ligne: "net.err_offline",
  delai: "net.err_timeout",
  limite: "net.err_limit",
  serveur: "net.err_server",
  inconnue: "net.err_unknown",
};

/** Message utilisateur pour un échec de connexion/d'appel. Pour un refus (4xx), on affiche la raison donnée
 *  par le serveur (déjà traduite) ou, à défaut, `repli`. */
export function messageErreur(err: unknown, t: (key: TranslationKey) => string, repli: TranslationKey = "net.err_refused"): string {
  const categorie = categoriser(err);
  if (categorie === "refuse") return detailServeur(err) ?? t(repli);
  return t(CLES[categorie]);
}

/** Comme `messageErreur`, mais pour une limite (429) on préfère la raison PRÉCISE du serveur (« Trop d'envois de photo —
 *  réessaie dans une heure ») au message générique pensé pour la connexion. Sans détail serveur : message générique. */
export function messageErreurAvecLimite(err: unknown, t: (key: TranslationKey) => string, repli: TranslationKey = "net.err_refused"): string {
  if (categoriser(err) === "limite") return detailServeur(err) ?? t(CLES.limite);
  return messageErreur(err, t, repli);
}
