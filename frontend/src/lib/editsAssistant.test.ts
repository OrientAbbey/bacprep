import { describe, expect, it } from "vitest";
import { afficherEdits, appliquerEdits, appliquerHunks, decouper, ecrireAuto, extraireEdits, lireAuto, statsLignes } from "./editsAssistant";

const hunk = (s: string, r: string) => `<<<<<<< SEARCH\n${s}\n=======\n${r}\n>>>>>>> REPLACE`;

describe("extraireEdits : lecture des blocs", () => {
  it("un bloc avec rang, un sans rang, corrigé avec ou sans accent, casse libre", () => {
    const md = `Voilà :\n\`\`\`edit sujet 2\n${hunk("a", "b")}\n\`\`\`\nPuis :\n\`\`\`EDIT Corrigé\n${hunk("c", "d")}\n\`\`\`\n\`\`\`edit corrige 3\n${hunk("e", "f")}\n\`\`\``;
    const blocs = extraireEdits(md);
    expect(blocs.map((b) => [b.cible, b.rang, b.incomplet, b.hunks.length])).toEqual([
      ["sujet", 2, false, 1],
      ["corrige", null, false, 1],
      ["corrige", 3, false, 1],
    ]);
    expect(blocs[0].hunks[0]).toEqual({ search: "a", replace: "b" });
  });

  it("plusieurs hunks, contenu multi-lignes, REPLACE vide, SEARCH vide", () => {
    const md = `\`\`\`edit sujet 1\n${hunk("l1\nl2", "L1\nL2\nL3")}\n\n${hunk("x", "")}\n<<<<<<< SEARCH\n=======\ntout\n>>>>>>> REPLACE\n\`\`\``;
    const [b] = extraireEdits(md);
    expect(b.hunks).toEqual([
      { search: "l1\nl2", replace: "L1\nL2\nL3" },
      { search: "x", replace: "" },
      { search: "", replace: "tout" },
    ]);
  });

  it("une clôture plus longue permet des ``` dans le contenu ; le tilde fonctionne aussi", () => {
    const md = "````edit sujet 1\n" + hunk("```python\nx\n```", "```python\ny\n```") + "\n````\n~~~edit corrige 1\n" + hunk("a", "b") + "\n~~~";
    const blocs = extraireEdits(md);
    expect(blocs).toHaveLength(2);
    expect(blocs[0].incomplet).toBe(false);
    expect(blocs[0].hunks[0]).toEqual({ search: "```python\nx\n```", replace: "```python\ny\n```" });
    expect(blocs[1].hunks).toHaveLength(1);
  });

  it("réponse en flux : bloc non refermé ou hunk inachevé = incomplet, jamais appliqué", () => {
    const [a] = extraireEdits(`\`\`\`edit sujet 1\n${hunk("a", "b")}\n<<<<<<< SEARCH\nsuite\n=======\nen cou`);
    expect(a.incomplet).toBe(true);
    expect(a.hunks).toHaveLength(1);
    expect(a.partiel).toEqual({ search: "suite", replace: "en cou" });
    const [b] = extraireEdits(`\`\`\`edit sujet 1\n${hunk("a", "b")}\n`);
    expect(b.incomplet).toBe(true);
    const [c] = extraireEdits(`\`\`\`edit sujet 1\n<<<<<<< SEARCH\na\n=======\nb\n\`\`\``); // clôture mais REPLACE manquant
    expect(c.incomplet).toBe(true);
    expect(c.hunks).toHaveLength(0);
    const plan = appliquerEdits([{ index: 0, contenu_markdown: "a", corrige_markdown: "" }], 0, [a, b, c]);
    expect(plan.edits).toHaveLength(0);
    expect(plan.ignores.map((i) => i.motif)).toEqual(["incomplet", "incomplet", "incomplet"]);
  });

  it("ignore les blocs ordinaires et d'autres langages ; conserve le texte autour", () => {
    const md = "Avant\n```js\nconst a = 1;\n```\n```edit sujet 1\n" + hunk("a", "b") + "\n```\nAprès";
    const seg = decouper(md);
    expect(seg.map((s) => s.kind)).toEqual(["texte", "edit", "texte"]);
    expect(seg[0].kind === "texte" && seg[0].texte).toContain("const a = 1;");
    expect(seg[2].kind === "texte" && seg[2].texte).toBe("Après");
  });

  it("tolère les fins de ligne CRLF de la réponse", () => {
    const [b] = extraireEdits(`\`\`\`edit sujet 1\r\n${hunk("a", "b").replace(/\n/g, "\r\n")}\r\n\`\`\``);
    expect(b.hunks).toEqual([{ search: "a", replace: "b" }]);
  });

  it("ne confond pas les anciens blocs modification-* avec des éditions", () => {
    expect(extraireEdits("```modification-sujet\nTout le texte\n```")).toEqual([]);
  });
});

describe("appliquerHunks : correspondance exacte et unique", () => {
  it("remplace une occurrence unique, au milieu d'une ligne", () => {
    const r = appliquerHunks("La fonctoin f est continue.", [{ search: "fonctoin", replace: "fonction" }]);
    expect(r.texte).toBe("La fonction f est continue.");
    expect(r.resultats).toEqual([{ ok: true }]);
  });

  it("introuvable et ambigu sont signalés par hunk, sans bloquer les suivants", () => {
    const r = appliquerHunks("un deux un trois", [
      { search: "quatre", replace: "4" },
      { search: "un", replace: "1" },
      { search: "trois", replace: "3" },
    ]);
    expect(r.texte).toBe("un deux un 3");
    expect(r.resultats).toEqual([{ ok: false, erreur: "introuvable" }, { ok: false, erreur: "ambigu", occurrences: 2 }, { ok: true }]);
  });

  it("l'ambiguïté compte aussi les occurrences qui se chevauchent", () => {
    expect(appliquerHunks("aaa", [{ search: "aa", replace: "b" }]).resultats[0]).toEqual({ ok: false, erreur: "ambigu", occurrences: 2 });
  });

  it("correspondance EXACTE : la casse et les espaces comptent", () => {
    expect(appliquerHunks("Texte  double", [{ search: "texte  double", replace: "x" }]).resultats[0].erreur).toBe("introuvable");
    expect(appliquerHunks("Texte  double", [{ search: "Texte double", replace: "x" }]).resultats[0].erreur).toBe("introuvable");
  });

  it("les hunks s'enchaînent : le second voit le résultat du premier", () => {
    const r = appliquerHunks("a", [{ search: "a", replace: "b" }, { search: "b", replace: "c" }]);
    expect(r.texte).toBe("c");
  });

  it("caractères spéciaux : $&, $1, regex et accolades LaTeX sont littéraux", () => {
    const r = appliquerHunks("prix (x+1)* = $f(x)$", [{ search: "$f(x)$", replace: "$&$1 $$ \\frac{a}{b}" }]);
    expect(r.texte).toBe("prix (x+1)* = $&$1 $$ \\frac{a}{b}");
  });

  it("SEARCH vide : crée le contenu d'un texte vide, refusé sinon", () => {
    expect(appliquerHunks("  \n", [{ search: "", replace: "# Titre" }])).toEqual({ texte: "# Titre", resultats: [{ ok: true }] });
    expect(appliquerHunks("déjà", [{ search: "", replace: "x" }])).toEqual({ texte: "déjà", resultats: [{ ok: false, erreur: "search_vide" }] });
  });

  it("supprimer des lignes entières retire aussi le saut de ligne ; un bout de ligne laisse la ligne", () => {
    expect(appliquerHunks("a\nb\nc", [{ search: "b", replace: "" }]).texte).toBe("a\nc");
    expect(appliquerHunks("a\nb\nc", [{ search: "c", replace: "" }]).texte).toBe("a\nb");
    expect(appliquerHunks("a\nb\nc", [{ search: "a", replace: "" }]).texte).toBe("b\nc");
    expect(appliquerHunks("a\nb\nc", [{ search: "a\nb", replace: "" }]).texte).toBe("c");
    expect(appliquerHunks("un deux trois", [{ search: " deux", replace: "" }]).texte).toBe("un trois");
    expect(appliquerHunks("abc\ndef", [{ search: "bc", replace: "" }]).texte).toBe("a\ndef");
    expect(appliquerHunks("seul", [{ search: "seul", replace: "" }]).texte).toBe("");
  });

  it("conserve les fins de ligne CRLF d'un texte importé", () => {
    const r = appliquerHunks("a\r\nb\r\nc", [{ search: "b", replace: "B1\nB2" }]);
    expect(r.texte).toBe("a\r\nB1\r\nB2\r\nc");
  });
});

describe("statsLignes", () => {
  it("ajout, retrait, remplacement, identique, vide", () => {
    expect(statsLignes("a\nb", "a\nb\nc")).toEqual({ plus: 1, moins: 0 });
    expect(statsLignes("a\nb\nc", "a\nc")).toEqual({ plus: 0, moins: 1 });
    expect(statsLignes("a\nb\nc", "a\nB\nc")).toEqual({ plus: 1, moins: 1 });
    expect(statsLignes("a\nb", "a\nb")).toEqual({ plus: 0, moins: 0 });
    expect(statsLignes("", "x\ny\nz")).toEqual({ plus: 3, moins: 0 });
    expect(statsLignes("x\ny", "")).toEqual({ plus: 0, moins: 2 });
  });
  it("ne compte pas comme modifiées les lignes communes d'un bloc déplacé en son milieu", () => {
    expect(statsLignes("1\n2\n3\n4\n5", "1\nX\n3\nY\n5")).toEqual({ plus: 2, moins: 2 });
  });
});

describe("appliquerEdits : sujets, rangs et résumés", () => {
  // Rangs 1, 2, 3 ↔ index 0, 5, 7 : le rang est une POSITION, jamais l'index.
  const sujets = () => [
    { index: 0, contenu_markdown: "S1 faute", corrige_markdown: "C1" },
    { index: 5, contenu_markdown: "S2 faute", corrige_markdown: "" },
    { index: 7, contenu_markdown: "S3 faute", corrige_markdown: "C3 faute" },
  ];
  const bloc = (cible: "sujet" | "corrige", rang: number | null, ...h: [string, string][]) => ({
    cible, rang, incomplet: false, partiel: null, hunks: h.map(([search, replace]) => ({ search, replace })),
  });

  it("le rang vise la bonne position même si les index ne sont pas contigus", () => {
    const p = appliquerEdits(sujets(), 0, [bloc("sujet", 2, ["faute", "erreur"]), bloc("corrige", 3, ["faute", "OK"])]);
    expect(p.sujets.map((s) => s.contenu_markdown)).toEqual(["S1 faute", "S2 erreur", "S3 faute"]);
    expect(p.sujets[2].corrige_markdown).toBe("C3 OK");
    expect(p.edits.map((e) => [e.cible, e.rang, e.index])).toEqual([["sujet", 2, 5], ["corrige", 3, 7]]);
  });

  it("sans rang : le sujet affiché (par index), pas le premier", () => {
    const p = appliquerEdits(sujets(), 7, [bloc("sujet", null, ["faute", "ok"])]);
    expect(p.sujets.map((s) => s.contenu_markdown)).toEqual(["S1 faute", "S2 faute", "S3 ok"]);
    expect(p.edits[0].rang).toBe(3);
  });

  it("rang inexistant ignoré et signalé ; l'original n'est pas modifié", () => {
    const orig = sujets();
    const p = appliquerEdits(orig, 0, [bloc("sujet", 9, ["faute", "x"]), bloc("sujet", 0, ["faute", "x"])]);
    expect(p.edits).toEqual([]);
    expect(p.ignores).toEqual([{ cible: "sujet", rang: 9, motif: "rang_inconnu" }, { cible: "sujet", rang: 0, motif: "rang_inconnu" }]);
    expect(orig[0].contenu_markdown).toBe("S1 faute");
  });

  it("deux blocs sur le même texte s'enchaînent ; « avant » = texte d'avant le premier ; échecs numérotés", () => {
    const p = appliquerEdits(sujets(), 0, [bloc("sujet", 1, ["S1", "Sujet un"]), bloc("sujet", 1, ["absent", "x"], ["faute", "erreur"])]);
    const e = p.edits[0];
    expect(p.edits).toHaveLength(1);
    expect([e.avant, e.apres]).toEqual(["S1 faute", "Sujet un erreur"]);
    expect([e.hunksOk, e.hunksTotal]).toEqual([2, 3]);
    expect(e.echecs).toEqual([{ hunk: 2, erreur: "introuvable", occurrences: undefined }]);
    expect([e.plus, e.moins]).toEqual([1, 1]);
  });

  it("statistiques d'un contenu créé de zéro", () => {
    const p = appliquerEdits([{ index: 0, contenu_markdown: "", corrige_markdown: "" }], 0, [bloc("corrige", 1, ["", "# Corrigé\n\nQ1. 4"])]);
    expect([p.edits[0].plus, p.edits[0].moins]).toEqual([3, 0]);
  });
});

describe("afficherEdits", () => {
  const titre = (c: string, r: number | null, n: number, inc: boolean) => `${c} ${r ?? "affiché"} (${n})${inc ? " …" : ""}`;
  it("remplace les marqueurs par un diff lisible sans les lignes communes", () => {
    const md = `Je corrige.\n\`\`\`edit sujet 2\n${hunk("ligne a\nfaute\nligne c", "ligne a\nerreur\nligne c")}\n\`\`\`\nFini.`;
    const out = afficherEdits(md, titre);
    expect(out).toContain("**sujet 2 (1)**");
    expect(out).toContain("````diff\n- faute\n+ erreur\n````");
    expect(out).not.toContain("SEARCH");
    expect(out).toContain("Je corrige.");
    expect(out).toContain("Fini.");
  });
  it("affiche un hunk en cours d'écriture (flux)", () => {
    const out = afficherEdits("```edit corrige\n<<<<<<< SEARCH\nvieux\n=======\nnouv", titre);
    expect(out).toContain("corrige affiché (0) …");
    expect(out).toContain("- vieux\n+ nouv");
  });
  it("sans bloc d'édition, le texte est inchangé", () => {
    expect(afficherEdits("Bonjour\n\n- a\n- b", titre)).toBe("Bonjour\n\n- a\n- b");
  });
});

describe("réglage d'application automatique", () => {
  it("activé par défaut, mémorise « 0 », tolère un stockage cassé", () => {
    const d: Record<string, string> = {};
    const s = { getItem: (k: string) => d[k] ?? null, setItem: (k: string, v: string) => void (d[k] = v) };
    expect(lireAuto(s)).toBe(true);
    ecrireAuto(false, s);
    expect(lireAuto(s)).toBe(false);
    ecrireAuto(true, s);
    expect(lireAuto(s)).toBe(true);
    const casse = { getItem: () => { throw new Error("x"); }, setItem: () => { throw new Error("x"); } };
    expect(lireAuto(casse)).toBe(true);
    expect(() => ecrireAuto(false, casse)).not.toThrow();
    expect(lireAuto(null)).toBe(true);
  });
});
