import { describe, expect, it } from "vitest";
import { en } from "../i18n/en";
import { fr } from "../i18n/fr";
import { ONGLETS } from "../pages/admin/AdminNav";
import { AIDE_ADMIN, AIDE_UTILISATEUR, type SectionAide } from "./aide";

const cles = (s: SectionAide[]): string[] => s.flatMap((x) => [x.titre, ...x.items]);
const dicoFr = fr as unknown as Record<string, string>;
const dicoEn = en as unknown as Record<string, string>;

describe("contenu des pages d'aide", () => {
  for (const [nom, sections] of [["utilisateur", AIDE_UTILISATEUR], ["administrateur", AIDE_ADMIN]] as const) {
    it(`${nom} : sections non vides, identifiants uniques`, () => {
      expect(sections.length).toBeGreaterThan(3);
      expect(new Set(sections.map((s) => s.id)).size).toBe(sections.length);
      for (const s of sections) expect(s.items.length, s.id).toBeGreaterThan(0);
    });
    it(`${nom} : chaque clé existe, non vide, en français ET en anglais`, () => {
      for (const c of cles(sections)) {
        expect(dicoFr[c]?.trim(), `fr ${c}`).toBeTruthy();
        expect(dicoEn[c]?.trim(), `en ${c}`).toBeTruthy();
      }
    });
  }
  it("chaque onglet de la console admin est documenté dans l'aide administrateur", () => {
    const documentes = new Set(AIDE_ADMIN.map((s) => s.onglet));
    for (const o of ONGLETS) expect(documentes.has(o), `onglet « ${o} » sans section d'aide`).toBe(true);
  });
  it("l'aide utilisateur ne parle pas de la console d'administration", () => {
    const texte = cles(AIDE_UTILISATEUR).map((c) => dicoFr[c]).join(" ").toLowerCase();
    expect(texte).not.toMatch(/console|back-office|jeton admin/);
  });
});
