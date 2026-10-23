import type { AdminAskPayload } from "./streaming";

/** Instantané du formulaire d'édition envoyé à l'assistant admin
 * (`AdminAskPayload.epreuve`) : le sous-ensemble des champs pertinents du
 * formulaire d'édition, sans `assets`/`documents`. `statut` est dérivé
 * dans EpreuvesPanel (brouillon/a_reviser/publie). Le sujet principal est
 * l'index 0 ; les sujets supplémentaires suivent (chacun avec son corrigé
 * optionnel). */
export interface AdminSujetContenu {
  index: number;
  contenu_markdown: string;
  corrige_markdown: string;
}

export interface AdminEpreuveSnapshot {
  niveau: string;
  classe: string;
  evaluation: string;
  matiere: string;
  annee: string;
  duree: string;
  coefficient: string;
  gratuit: boolean;
  statut: string;
  filieres: string[];
  /** Tous les sujets de l'épreuve (au moins un). */
  sujets: AdminSujetContenu[];
  /** `index` du sujet affiché dans l'éditeur (celui que vise une demande sans précision). */
  sujetActif?: number;
}

/** Sujet principal (index 0) de l'épreuve — ce que le prompt de l'assistant
 * connaît comme « sujet » / « corrigé » plats. */
function sujetPrincipal(form: AdminEpreuveSnapshot): AdminSujetContenu | undefined {
  return form.sujets.find((s) => s.index === 0) ?? form.sujets[0];
}

/** Messages de l'historique renvoyé avec chaque question : une réponse
 * d'assistant encore VIDE (bulle pré-créée pendant le streaming) ou un
 * message réduit à des espaces n'ont rien à apprendre au modèle — ils
 * sont écartés. */
export function nettoyerHistorique(
  messages: { role: string; content: string }[]
): { role: string; content: string }[] {
  return messages.filter((m) => m.content.trim().length > 0);
}

/** Charge utile de l'assistant admin : `epreuve_id` optionnel — présent
 * (épreuve EN SAUVEGARDE), la conversation est persistée côté serveur et
 * `done.conversation` la restitue ; absent (épreuve pas encore enregistrée),
 * l'échange reste éphémère. Chaque envoi embarque un instantané FRAIS du
 * formulaire d'édition, lu à l'appel de `send()` (pas de prop figée). */
export function buildAdminAskPayload(
  form: AdminEpreuveSnapshot,
  historique: { role: string; content: string }[],
  question: string,
  epreuve_id?: string,
  conversation_id?: string
): AdminAskPayload {
  const principal = sujetPrincipal(form);
  return {
    question,
    historique: nettoyerHistorique(historique),
    // `epreuve_id` n'est présent DANS LE JSON que si l'épreuve est en
    // sauvegarde (JSON.stringify omet les membres undefined, mais on évite
    // aussi de créer la clé dans l'objet pour un coup d'œil sans ambiguïté).
    ...(epreuve_id ? { epreuve_id } : {}),
    ...(conversation_id ? { conversation_id } : {}),
    epreuve: {
      niveau: form.niveau,
      classe: form.classe,
      evaluation: form.evaluation,
      matiere: form.matiere,
      annee: form.annee,
      duree: form.duree,
      coefficient: form.coefficient,
      gratuit: form.gratuit,
      statut: form.statut,
      filieres: form.filieres,
      // Champs à plat (sujet principal) : repli pour un serveur plus ancien. Le prompt lit `sujets` : TOUS les
      // sujets, dans l'ordre d'affichage (le rang d'un sujet = sa position + 1), et `sujet_actif` = le rang du
      // sujet affiché dans l'éditeur.
      contenu_markdown: principal?.contenu_markdown ?? "",
      corrige_markdown: principal?.corrige_markdown ?? "",
      sujets: form.sujets,
      sujet_actif: Math.max(1, form.sujets.findIndex((s) => s.index === form.sujetActif) + 1),
    },
  };
}

/** Libellé court de l'épreuve affiché dans le bandeau « Contexte : épreuve
 * en cours » du tiroir (ex. « Mathématiques · 2024 · Terminale · BAC »),
 * avec repli générique si aucun champ n'est rempli. */
export function resumeEpreuveName(form: AdminEpreuveSnapshot, repli = "épreuve en cours"): string {
  const bits = [form.matiere, form.annee, form.classe, form.evaluation].filter((b) => b.trim());
  return bits.join(" · ") || repli;
}

/** Champs du formulaire d'édition que l'assistant peut proposer de corriger
 * via son bloc `modification-form` (métadonnées + réglages, PAS les contenus
 * sujet/corrigé ni la liste des sujets). Valeurs prêtes à être affectées à
 * `AdminEpreuveSnapshot` (types convertis par `appliquerModifications`). */
export interface ModificationFormulaire {
  niveau?: string;
  classe?: string;
  evaluation?: string;
  matiere?: string;
  annee?: string;
  duree?: string;
  coefficient?: string;
  gratuit?: boolean;
  statut?: string;
  filieres?: string[];
}

/** Modifications proposées par l'assistant admin, extraites des blocs fencés
 * spéciaux de sa réponse — « ```modification-sujet … ``` » (sujet principal),
 * « ```modification-corrige … ``` » (corrigé principal) et
 * « ```modification-form … ``` » (objet JSON de métadonnées) — que le prompt
 * backend lui demande de produire quand l'admin lui demande de réécrire un
 * contenu ou de corriger les réglages. */
export interface ModificationsEpreuve {
  sujet?: string;
  corrige?: string;
  form?: ModificationFormulaire;
}

const BLOC_MODIFICATION_RE = /```modification-(sujet|corrige|form)\s*\n([\s\S]*?)(?:```|$)/g;

/** Extrait les blocs de modification d'une réponse d'assistant : renvoie
 * un objet `{ sujet?, corrige?, form? }` avec le Markdown complet révisé
 * (lignes de fin excédentaires retirées), sans les marqueurs. Le bloc
 * `form` est une chaîne JSON d'abord validée puis parsée (toute syntaxe
 * invalide est ignorée : on n'applique jamais de métadonnées corrompues).
 * Une réponse sans bloc renvoie `{}` (rien à appliquer). */
export function extraireModifications(markdown: string): ModificationsEpreuve {
  const out: ModificationsEpreuve = {};
  let m: RegExpExecArray | null;
  BLOC_MODIFICATION_RE.lastIndex = 0;
  while ((m = BLOC_MODIFICATION_RE.exec(markdown)) !== null) {
    const contenu = m[2].replace(/\s+$/, "");
    if (m[1] === "sujet") out.sujet = contenu;
    else if (m[1] === "corrige") out.corrige = contenu;
    else {
      try {
        const json = JSON.parse(contenu);
        if (json && typeof json === "object" && !Array.isArray(json)) {
          out.form = json as ModificationFormulaire;
        }
      } catch {
        // JSON invalide : bloc ignoré.
      }
    }
  }
  return out;
}

// ---------------------------------------------------------------- mémoire des conversations

/** Identifiant de conversation tiré par le client (32 caractères hexadécimaux) : la création côté serveur est ainsi
 *  idempotente — une relance après coupure réseau ne crée pas de doublon. */
export function nouvelIdConversation(): string {
  const octets = new Uint8Array(16);
  crypto.getRandomValues(octets);
  return Array.from(octets, (o) => o.toString(16).padStart(2, "0")).join("");
}

const CLE_BROUILLON = "assistantAdminBrouillon";
const BROUILLON_RE = /^brouillon-[0-9a-f]{32}$/;

/** Identifiant RÉSERVÉ du brouillon : une épreuve pas encore enregistrée n'a pas d'identifiant, ses conversations
 *  sont rangées sous celui-ci (mémorisé : il survit à un rechargement) puis transférées à la première sauvegarde. */
export function lireBrouillon(stockage: Pick<Storage, "getItem" | "setItem"> | null = typeof localStorage === "undefined" ? null : localStorage): string {
  try {
    const v = stockage?.getItem(CLE_BROUILLON);
    if (v && BROUILLON_RE.test(v)) return v;
  } catch {
    /* stockage indisponible : identifiant non mémorisé */
  }
  const neuf = `brouillon-${nouvelIdConversation()}`;
  try {
    stockage?.setItem(CLE_BROUILLON, neuf);
  } catch {
    /* idem */
  }
  return neuf;
}

/** Cet identifiant de contexte est-il celui d'un brouillon (épreuve pas encore enregistrée) ? */
export const estBrouillon = (contexteId: string) => BROUILLON_RE.test(contexteId);

/** Brouillon déjà créé (sans en créer un), ou null. */
export function brouillonExistant(stockage: Pick<Storage, "getItem"> | null = typeof localStorage === "undefined" ? null : localStorage): string | null {
  try {
    const v = stockage?.getItem(CLE_BROUILLON);
    return v && BROUILLON_RE.test(v) ? v : null;
  } catch {
    return null;
  }
}

/** Après transfert vers l'épreuve enregistrée : le prochain brouillon aura un identifiant neuf. */
export function oublierBrouillon(stockage: Pick<Storage, "removeItem"> | null = typeof localStorage === "undefined" ? null : localStorage) {
  try {
    stockage?.removeItem(CLE_BROUILLON);
  } catch {
    /* idem */
  }
}

/** Une conversation dans la liste (sans ses messages). */
export interface ConversationResume {
  id: string;
  epreuve_id: string;
  label: string;
  nb_messages: number;
  created_at: string | null;
  updated_at: string | null;
}

/** Au-delà, le serveur refuse (409) : on invite à commencer une nouvelle conversation AVANT d'envoyer. */
export const MAX_MESSAGES_CONVERSATION = 200;
export const conversationPleine = (nbMessages: number) => nbMessages + 2 > MAX_MESSAGES_CONVERSATION;
