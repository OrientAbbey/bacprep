import { describe, expect, it } from "vitest";
import {
  brouillonExistant,
  buildAdminAskPayload,
  conversationPleine,
  extraireModifications,
  lireBrouillon,
  MAX_MESSAGES_CONVERSATION,
  nettoyerHistorique,
  nouvelIdConversation,
  oublierBrouillon,
  resumeEpreuveName,
} from "./adminAssistant";

const FORM = {
  niveau: "SECONDAIRE",
  classe: "terminale",
  evaluation: "BAC",
  matiere: "Mathématiques",
  annee: "2024",
  duree: "4h",
  coefficient: "5",
  gratuit: true,
  statut: "brouillon",
  filieres: ["C", "D"],
  // Multi-sujets : le sujet principal est l'index 0 — saisi à plat par
  // l'assistant (`contenu_markdown`/`corrige_markdown`), sans information
  // sur les sujets supplémentaires.
  sujets: [
    { index: 0, contenu_markdown: "# Sujet", corrige_markdown: "# Corrigé" },
    { index: 1, contenu_markdown: "# Sujet 2", corrige_markdown: "" },
  ],
};

describe("buildAdminAskPayload", () => {
  it("n'envoie JAMAIS de conversation_id ; `epreuve_id` absent par défaut (échange éphémère)", () => {
    const payload = buildAdminAskPayload(FORM, [], "Une question");
    expect("conversation_id" in payload).toBe(false);
    expect("epreuve_id" in payload).toBe(false);
  });

  it("embarque `epreuve_id` quand fourni (échange persisté)", () => {
    const payload = buildAdminAskPayload(FORM, [], "Une question", "epr-123");
    expect(payload.epreuve_id).toBe("epr-123");
  });

  it("embarque l'instantané complet du formulaire (sujet principal à plat + sujets)", () => {
    const payload = buildAdminAskPayload(FORM, [], "Q");
    expect(payload.epreuve).toEqual({
      niveau: "SECONDAIRE",
      classe: "terminale",
      evaluation: "BAC",
      matiere: "Mathématiques",
      annee: "2024",
      duree: "4h",
      coefficient: "5",
      gratuit: true,
      statut: "brouillon",
      filieres: ["C", "D"],
      contenu_markdown: "# Sujet",
      corrige_markdown: "# Corrigé",
      sujets: FORM.sujets,
      sujet_actif: 1, // sans `sujetActif` : le premier sujet est « affiché »
    });
  });

  it("indique le RANG (position + 1) du sujet affiché, pas son index", () => {
    // FORM.sujets : index 0 (rang 1) et index 1 (rang 2) — on désigne l'index 1
    expect(buildAdminAskPayload({ ...FORM, sujetActif: FORM.sujets[1].index }, [], "Q").epreuve.sujet_actif).toBe(2);
    expect(buildAdminAskPayload({ ...FORM, sujetActif: FORM.sujets[0].index }, [], "Q").epreuve.sujet_actif).toBe(1);
    // index non contigus (0, 5, 7) : l'index 7 est le rang 3 ; un index inconnu retombe sur 1
    const trois = { ...FORM, sujets: [0, 5, 7].map((index) => ({ index, contenu_markdown: `S${index}`, corrige_markdown: "" })) };
    expect(buildAdminAskPayload({ ...trois, sujetActif: 7 }, [], "Q").epreuve.sujet_actif).toBe(3);
    expect(buildAdminAskPayload({ ...trois, sujetActif: 99 }, [], "Q").epreuve.sujet_actif).toBe(1);
  });

  it("expose le sujet principal à plat même quand l'index 0 est absent", () => {
    const payload = buildAdminAskPayload({ ...FORM, sujets: [FORM.sujets[1]] }, [], "Q");
    expect(payload.epreuve.contenu_markdown).toBe("# Sujet 2");
    expect(payload.epreuve.corrige_markdown).toBe("");
  });

  it("reporte la question de l'admin", () => {
    const payload = buildAdminAskPayload(FORM, [], "Reprends l'exercice 2.");
    expect(payload.question).toBe("Reprends l'exercice 2.");
  });

  it("purge l'historique des messages vides (bulle assistant en streaming)", () => {
    const historique = [
      { role: "user", content: "Q1" },
      { role: "assistant", content: "R1" },
      { role: "user", content: "Q2" },
      { role: "assistant", content: "" },
      { role: "assistant", content: "   " },
    ];
    const payload = buildAdminAskPayload(FORM, historique, "Q3");
    expect(payload.historique).toEqual([
      { role: "user", content: "Q1" },
      { role: "assistant", content: "R1" },
      { role: "user", content: "Q2" },
    ]);
  });
});

describe("nettoyerHistorique", () => {
  it("écarte les messages vides ou réduits à des espaces", () => {
    expect(
      nettoyerHistorique([
        { role: "user", content: "" },
        { role: "assistant", content: "  " },
        { role: "user", content: " ok " },
      ])
    ).toEqual([{ role: "user", content: " ok " }]);
  });

  it("laisse un historique vide intact", () => {
    expect(nettoyerHistorique([])).toEqual([]);
  });
});

describe("resumeEpreuveName", () => {
  it("assemble matière · année · classe · évaluation", () => {
    expect(resumeEpreuveName(FORM)).toBe("Mathématiques · 2024 · terminale · BAC");
  });

  it("ignore les champs manquants", () => {
    expect(
      resumeEpreuveName({ ...FORM, matiere: "", annee: "" })
    ).toBe("terminale · BAC");
  });

  it("retombe sur un libellé générique sans aucun champ rempli", () => {
    expect(
      resumeEpreuveName({ ...FORM, matiere: "", annee: "", classe: "", evaluation: "" })
    ).toBe("épreuve en cours");
  });
});

describe("extraireModifications", () => {
  it("extrait le bloc sujet seul", () => {
    const reponse = [
      "Voici le sujet réécrit :",
      "```modification-sujet",
      "# Sujet corrigé",
      "",
      "Texte complété.",
      "```",
    ].join("\n");
    expect(extraireModifications(reponse)).toEqual({ sujet: "# Sujet corrigé\n\nTexte complété." });
  });

  it("extrait le bloc corrigé seul", () => {
    const reponse =
      "```modification-corrige\nLe corrigé complet révisé.  \n```\n";
    expect(extraireModifications(reponse)).toEqual({ corrige: "Le corrigé complet révisé." });
  });

  it("extrait les deux blocs dans une même réponse", () => {
    const reponse = [
      "Je vous propose les deux versions révisées.",
      "```modification-sujet",
      "Sujet revu.",
      "```",
      "```modification-corrige",
      "Corrigé revu.",
      "```",
    ].join("\n");
    expect(extraireModifications(reponse)).toEqual({ sujet: "Sujet revu.", corrige: "Corrigé revu." });
  });

  it("renvoie un objet vide sans aucun bloc", () => {
    expect(extraireModifications("La question 2 est claire, rien à corriger.")).toEqual({});
    expect(extraireModifications("")).toEqual({});
  });

  it("tolère une clôture de bloc manquante (raccourci de stream)", () => {
    const reponse = "```modification-sujet\nContenu sans fermeture.";
    expect(extraireModifications(reponse)).toEqual({ sujet: "Contenu sans fermeture." });
  });

  it("ne confond pas un bloc de code Markdown ordinaire avec une modification", () => {
    const reponse = "```python\nprint('hello')\n```";
    expect(extraireModifications(reponse)).toEqual({});
  });

  it("extrait les métadonnées du bloc `modification-form` (JSON)", () => {
    const reponse = [
      "Voici les métadonnées à corriger :",
      "```modification-form",
      '{"matiere": "SVT", "annee": "2025", "duree": 180, "gratuit": false, "statut": "a_reviser", "filieres": ["C", "D"]}',
      "```",
    ].join("\n");
    expect(extraireModifications(reponse)).toEqual({
      form: { matiere: "SVT", annee: "2025", duree: 180, gratuit: false, statut: "a_reviser", filieres: ["C", "D"] },
    });
  });

  it("ignore un bloc `modification-form` au JSON invalide", () => {
    const reponse = "```modification-form\n{pas du json}\n```";
    expect(extraireModifications(reponse)).toEqual({});
  });

  it("combine sujet, corrigé et formulaire dans une même réponse", () => {
    const reponse = [
      "```modification-sujet",
      "Sujet revu.",
      "```",
      "```modification-corrige",
      "Corrigé revu.",
      "```",
      "```modification-form",
      '{"annee": "2023"}',
      "```",
    ].join("\n");
    expect(extraireModifications(reponse)).toEqual({
      sujet: "Sujet revu.",
      corrige: "Corrigé revu.",
      form: { annee: "2023" },
    });
  });
});

describe("mémoire des conversations", () => {
  const stockage = () => {
    const d: Record<string, string> = {};
    return { d, getItem: (k: string) => d[k] ?? null, setItem: (k: string, v: string) => void (d[k] = v), removeItem: (k: string) => void delete d[k] };
  };

  it("identifiant de conversation : 32 caractères hexadécimaux, différent à chaque appel", () => {
    const a = nouvelIdConversation();
    expect(a).toMatch(/^[0-9a-f]{32}$/);
    expect(nouvelIdConversation()).not.toBe(a);
  });

  it("le brouillon est créé une fois, mémorisé, puis oublié après transfert", () => {
    const s = stockage();
    expect(brouillonExistant(s)).toBeNull(); // rien créé tant qu'on ne le demande pas
    const b = lireBrouillon(s);
    expect(b).toMatch(/^brouillon-[0-9a-f]{32}$/);
    expect(lireBrouillon(s)).toBe(b); // stable d'un appel (ou d'un rechargement) à l'autre
    expect(brouillonExistant(s)).toBe(b);
    oublierBrouillon(s);
    expect(brouillonExistant(s)).toBeNull();
    expect(lireBrouillon(s)).not.toBe(b); // le brouillon suivant est neuf
  });

  it("une valeur mémorisée corrompue est remplacée ; stockage cassé ou absent sans erreur", () => {
    const s = stockage();
    s.d.assistantAdminBrouillon = "brouillon-pas-valide";
    expect(brouillonExistant(s)).toBeNull();
    expect(lireBrouillon(s)).toMatch(/^brouillon-[0-9a-f]{32}$/);
    const casse = { getItem: () => { throw new Error("x"); }, setItem: () => { throw new Error("x"); }, removeItem: () => { throw new Error("x"); } };
    expect(lireBrouillon(casse)).toMatch(/^brouillon-[0-9a-f]{32}$/);
    expect(brouillonExistant(casse)).toBeNull();
    expect(() => oublierBrouillon(casse)).not.toThrow();
    expect(lireBrouillon(null)).toMatch(/^brouillon-/);
  });

  it("conversation pleine : le serveur refuse dès que la question et sa réponse ne tiennent plus", () => {
    expect(conversationPleine(0)).toBe(false);
    expect(conversationPleine(MAX_MESSAGES_CONVERSATION - 2)).toBe(false); // 198 + question + réponse = 200 : tient
    expect(conversationPleine(MAX_MESSAGES_CONVERSATION - 1)).toBe(true); // 199 : refusé par le serveur (409)
  });

  it("le payload porte l'identifiant de conversation (et le contexte) quand on les fournit", () => {
    const id = nouvelIdConversation();
    const p = buildAdminAskPayload(FORM, [], "Q", "brouillon-" + "a".repeat(32), id);
    expect(p.conversation_id).toBe(id);
    expect(p.epreuve_id).toBe("brouillon-" + "a".repeat(32));
    expect("conversation_id" in buildAdminAskPayload(FORM, [], "Q", "e1")).toBe(false);
  });
});
