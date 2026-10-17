/** Édition directe par l'assistant admin : blocs ```edit sujet N / ```edit corrige N contenant des hunks
 *  <<<<<<< SEARCH / ======= / >>>>>>> REPLACE (comme l'IA d'un éditeur de code). Tout ce module est pur :
 *  il lit une réponse d'assistant, applique les hunks à des textes et dit ce qui a réussi ou échoué. */

export type CibleEdit = "sujet" | "corrige";
export interface Hunk {
  search: string;
  replace: string;
}
export interface BlocEdit {
  cible: CibleEdit;
  /** Rang du sujet (1 = premier), `null` = le sujet affiché dans l'éditeur. */
  rang: number | null;
  hunks: Hunk[];
  /** Hunk en cours d'écriture (réponse encore en flux) : affiché, jamais appliqué. */
  partiel: Hunk | null;
  /** Bloc non refermé : réponse interrompue ou en cours. Un bloc incomplet n'est jamais appliqué. */
  incomplet: boolean;
}
export type Segment = { kind: "texte"; texte: string } | { kind: "edit"; bloc: BlocEdit };

const OUVERTURE = /^ {0,3}(`{3,}|~{3,})[ \t]*edit[ \t]+(sujet|corrig[ée])(?:[ \t]+(\d+))?[ \t]*$/i;
const RE_SEARCH = /^<{5,9} SEARCH[ \t]*$/;
const RE_SEP = /^={5,9}[ \t]*$/;
const RE_REPLACE = /^>{5,9} REPLACE[ \t]*$/;

/** Découpe une réponse en segments de texte et blocs d'édition. La clôture d'un bloc doit être de même nature et au
 *  moins aussi longue que son ouverture (une clôture plus longue permet d'écrire des ``` dans le contenu). */
export function decouper(markdown: string): Segment[] {
  const lignes = markdown.split("\n").map((l) => l.replace(/\r$/, ""));
  const segments: Segment[] = [];
  let texte: string[] = [];
  const viderTexte = () => {
    if (texte.length) segments.push({ kind: "texte", texte: texte.join("\n") });
    texte = [];
  };
  for (let i = 0; i < lignes.length; i++) {
    const ouv = OUVERTURE.exec(lignes[i]);
    if (!ouv) {
      texte.push(lignes[i]);
      continue;
    }
    viderTexte();
    const marque = ouv[1];
    const fermeture = new RegExp(`^ {0,3}${marque[0] === "`" ? "`" : "~"}{${marque.length},}[ \\t]*$`);
    const bloc: BlocEdit = {
      cible: ouv[2].toLowerCase().startsWith("sujet") ? "sujet" : "corrige",
      rang: ouv[3] ? Number(ouv[3]) : null,
      hunks: [],
      partiel: null,
      incomplet: true,
    };
    let etat: "hors" | "search" | "replace" = "hors";
    let s: string[] = [];
    let r: string[] = [];
    i++;
    for (; i < lignes.length; i++) {
      const l = lignes[i];
      if (fermeture.test(l) && etat === "hors") {
        bloc.incomplet = false;
        break;
      }
      if (etat === "hors") {
        if (RE_SEARCH.test(l)) {
          etat = "search";
          s = [];
          r = [];
        }
      } else if (etat === "search") {
        if (RE_SEP.test(l)) etat = "replace";
        else s.push(l);
      } else if (RE_REPLACE.test(l)) {
        bloc.hunks.push({ search: s.join("\n"), replace: r.join("\n") });
        etat = "hors";
      } else {
        r.push(l);
      }
    }
    if (etat !== "hors") {
      bloc.partiel = { search: s.join("\n"), replace: r.join("\n") };
      bloc.incomplet = true; // un hunk non refermé : le bloc est incomplet même si la clôture est présente
    }
    segments.push({ kind: "edit", bloc });
  }
  viderTexte();
  return segments;
}

export function extraireEdits(markdown: string): BlocEdit[] {
  return decouper(markdown).flatMap((s) => (s.kind === "edit" ? [s.bloc] : []));
}

// ---------------------------------------------------------------- statistiques de lignes

const lignesDe = (t: string): string[] => (t === "" ? [] : t.split("\n"));

/** Lignes ajoutées / retirées entre deux textes (plus longue sous-suite commune ; repli préfixe/suffixe si énorme). */
export function statsLignes(avant: string, apres: string): { plus: number; moins: number } {
  const a = lignesDe(avant);
  const b = lignesDe(apres);
  let debut = 0;
  while (debut < a.length && debut < b.length && a[debut] === b[debut]) debut++;
  let fin = 0;
  while (fin < a.length - debut && fin < b.length - debut && a[a.length - 1 - fin] === b[b.length - 1 - fin]) fin++;
  const x = a.slice(debut, a.length - fin);
  const y = b.slice(debut, b.length - fin);
  if (x.length * y.length > 4_000_000) return { plus: y.length, moins: x.length };
  const dp: number[][] = Array.from({ length: x.length + 1 }, () => new Array<number>(y.length + 1).fill(0));
  for (let i = x.length - 1; i >= 0; i--) {
    for (let j = y.length - 1; j >= 0; j--) {
      dp[i][j] = x[i] === y[j] ? dp[i + 1][j + 1] + 1 : Math.max(dp[i + 1][j], dp[i][j + 1]);
    }
  }
  const commun = dp[0][0];
  return { plus: y.length - commun, moins: x.length - commun };
}

export function resumerStats(plus: number, moins: number): string {
  return `+${plus} −${moins}`;
}

// ---------------------------------------------------------------- application des hunks

export type ErreurHunk = "introuvable" | "ambigu" | "search_vide";
export interface ResultatHunk {
  ok: boolean;
  erreur?: ErreurHunk;
  occurrences?: number;
}

function occurrences(texte: string, motif: string): number {
  let n = 0;
  for (let i = texte.indexOf(motif); i !== -1; i = texte.indexOf(motif, i + 1)) n++;
  return n;
}

/** Applique les hunks dans l'ordre, chacun sur le texte déjà modifié par les précédents. Correspondance EXACTE et
 *  UNIQUE exigée ; un hunk en échec est signalé et n'empêche pas les suivants. SEARCH vide : accepté seulement si le
 *  texte est vide (création du contenu). Supprimer des lignes entières (REPLACE vide) retire aussi le saut de ligne. */
export function appliquerHunks(texteInitial: string, hunks: Hunk[]): { texte: string; resultats: ResultatHunk[] } {
  const crlf = texteInitial.includes("\r\n");
  let texte = crlf ? texteInitial.replace(/\r\n/g, "\n") : texteInitial;
  const resultats: ResultatHunk[] = [];
  for (const h of hunks) {
    if (h.search === "") {
      if (texte.trim() === "") {
        texte = h.replace;
        resultats.push({ ok: true });
      } else resultats.push({ ok: false, erreur: "search_vide" });
      continue;
    }
    const n = occurrences(texte, h.search);
    if (n === 0) {
      resultats.push({ ok: false, erreur: "introuvable" });
      continue;
    }
    if (n > 1) {
      resultats.push({ ok: false, erreur: "ambigu", occurrences: n });
      continue;
    }
    const i = texte.indexOf(h.search);
    let debut = i;
    let fin = i + h.search.length;
    if (h.replace === "") {
      const ligneEntiere = (i === 0 || texte[i - 1] === "\n") && (fin === texte.length || texte[fin] === "\n");
      if (ligneEntiere) {
        if (texte[fin] === "\n") fin++;
        else if (debut > 0) debut--;
      }
    }
    texte = texte.slice(0, debut) + h.replace + texte.slice(fin);
    resultats.push({ ok: true });
  }
  return { texte: crlf ? texte.replace(/\n/g, "\r\n") : texte, resultats };
}

// ---------------------------------------------------------------- application à une épreuve

export interface SujetTexte {
  index: number;
  contenu_markdown: string;
  corrige_markdown: string;
}
export interface EchecHunk {
  /** Numéro du hunk dans la réponse (1 = premier du bloc). */
  hunk: number;
  erreur: ErreurHunk;
  occurrences?: number;
}
export interface EditAppliquee {
  cible: CibleEdit;
  /** Rang du sujet (1 = premier). */
  rang: number;
  /** `index` du sujet dans le formulaire (identifiant stable, distinct du rang). */
  index: number;
  avant: string;
  apres: string;
  plus: number;
  moins: number;
  hunksOk: number;
  hunksTotal: number;
  echecs: EchecHunk[];
}
export interface PlanEdits {
  sujets: SujetTexte[];
  edits: EditAppliquee[];
  /** Blocs ignorés : rang inexistant ou bloc incomplet. */
  ignores: { cible: CibleEdit; rang: number | null; motif: "rang_inconnu" | "incomplet" }[];
}

/** Applique des blocs d'édition à la liste des sujets. `rang` d'un bloc = position + 1 dans `sujets` ; sans rang,
 *  le sujet d'index `indexActif`. Plusieurs blocs visant le même texte s'enchaînent ; le résultat tient en une
 *  entrée par (sujet, cible) avec le texte d'AVANT la première modification (pour annuler). */
export function appliquerEdits(sujets: SujetTexte[], indexActif: number, blocs: BlocEdit[]): PlanEdits {
  const plan: PlanEdits = { sujets: sujets.map((s) => ({ ...s })), edits: [], ignores: [] };
  const rangActif = Math.max(1, sujets.findIndex((s) => s.index === indexActif) + 1);
  for (const bloc of blocs) {
    if (bloc.incomplet) {
      plan.ignores.push({ cible: bloc.cible, rang: bloc.rang, motif: "incomplet" });
      continue;
    }
    const rang = bloc.rang ?? rangActif;
    const sujet = plan.sujets[rang - 1];
    if (!sujet) {
      plan.ignores.push({ cible: bloc.cible, rang: bloc.rang, motif: "rang_inconnu" });
      continue;
    }
    const champ = bloc.cible === "sujet" ? "contenu_markdown" : "corrige_markdown";
    let entree = plan.edits.find((e) => e.index === sujet.index && e.cible === bloc.cible);
    if (!entree) {
      entree = { cible: bloc.cible, rang, index: sujet.index, avant: sujet[champ], apres: sujet[champ], plus: 0, moins: 0, hunksOk: 0, hunksTotal: 0, echecs: [] };
      plan.edits.push(entree);
    }
    const decalage = entree.hunksTotal;
    const { texte, resultats } = appliquerHunks(sujet[champ], bloc.hunks);
    sujet[champ] = texte;
    entree.apres = texte;
    entree.hunksTotal += bloc.hunks.length;
    resultats.forEach((r, k) => {
      if (r.ok) entree!.hunksOk++;
      else entree!.echecs.push({ hunk: decalage + k + 1, erreur: r.erreur!, occurrences: r.occurrences });
    });
    const st = statsLignes(entree.avant, entree.apres);
    entree.plus = st.plus;
    entree.moins = st.moins;
  }
  return plan;
}

/** Ce qu'une application de l'assistant a fait (affiché sous le message ; `id` sert à l'annuler). */
export interface ResultatApplication {
  id: string;
  edits: EditAppliquee[];
  ignores: PlanEdits["ignores"];
  /** Noms des champs du formulaire réellement modifiés (« statut » compris). */
  champs: string[];
  /** Quelque chose a réellement changé : l'application peut être annulée. */
  modifie: boolean;
}

// ---------------------------------------------------------------- affichage

/** Remplace chaque bloc d'édition par un titre + un diff lisible (lignes retirées « - », ajoutées « + »), au lieu
 *  des marqueurs SEARCH/REPLACE bruts. Fonctionne sur une réponse partielle (flux en cours). */
export function afficherEdits(markdown: string, titre: (cible: CibleEdit, rang: number | null, hunks: number, incomplet: boolean) => string): string {
  const diff = (h: Hunk): string => {
    const a = lignesDe(h.search);
    const b = lignesDe(h.replace);
    let d = 0;
    while (d < a.length && d < b.length && a[d] === b[d]) d++;
    let f = 0;
    while (f < a.length - d && f < b.length - d && a[a.length - 1 - f] === b[b.length - 1 - f]) f++;
    return [...a.slice(d, a.length - f).map((l) => `- ${l}`), ...b.slice(d, b.length - f).map((l) => `+ ${l}`)].join("\n");
  };
  return decouper(markdown)
    .map((s) => {
      if (s.kind === "texte") return s.texte;
      const b = s.bloc;
      const hunks = b.partiel ? [...b.hunks, b.partiel] : b.hunks;
      const corps = hunks.map(diff).filter((x) => x !== "").join("\n@@\n");
      return `**${titre(b.cible, b.rang, b.hunks.length, b.incomplet)}**\n\n\`\`\`\`diff\n${corps}\n\`\`\`\``;
    })
    .join("\n");
}

// ---------------------------------------------------------------- réglage « application automatique »

const CLE_AUTO = "assistantAdminAuto";

/** Application automatique des modifications : activée par défaut ; « 0 » mémorisé = repli manuel. */
export function lireAuto(stockage: Pick<Storage, "getItem"> | null = typeof localStorage === "undefined" ? null : localStorage): boolean {
  try {
    return stockage?.getItem(CLE_AUTO) !== "0";
  } catch {
    return true;
  }
}

export function ecrireAuto(auto: boolean, stockage: Pick<Storage, "setItem"> | null = typeof localStorage === "undefined" ? null : localStorage) {
  try {
    stockage?.setItem(CLE_AUTO, auto ? "1" : "0");
  } catch {
    /* préférence non mémorisée */
  }
}
