import { describe, expect, it } from "vitest";
import { agrandir, borner, ecrireTaille, lireTaille, pourcentage, reduire, TAILLE_MAX, TAILLE_MIN } from "./tailleTexte";

const faux = (init: Record<string, string> = {}) => {
  const m = { ...init };
  return { getItem: (k: string) => m[k] ?? null, setItem: (k: string, v: string) => void (m[k] = v), m };
};

describe("tailleTexte", () => {
  it("pas de 10 % sans erreur d'arrondi", () => {
    let t = 1;
    for (let i = 0; i < 3; i++) t = agrandir(t);
    expect(t).toBe(1.3);
    expect(pourcentage(t)).toBe(130);
    expect(reduire(1.3)).toBe(1.2);
  });
  it("bornes respectées dans les deux sens", () => {
    let t = 1;
    for (let i = 0; i < 20; i++) t = agrandir(t);
    expect(t).toBe(TAILLE_MAX);
    for (let i = 0; i < 40; i++) t = reduire(t);
    expect(t).toBe(TAILLE_MIN);
  });
  it("A− descend jusqu'à 40 % (six pas depuis 100 %), pas en dessous", () => {
    expect(TAILLE_MIN).toBe(0.4);
    let t = 1;
    let pas = 0;
    while (reduire(t) !== t) {
      t = reduire(t);
      pas++;
    }
    expect([t, pas]).toEqual([0.4, 6]);
    expect(lireTaille(faux({ tailleTexteEpreuve: "0.5" }))).toBe(0.5); // valide depuis l'élargissement de la plage
    expect(lireTaille(faux({ tailleTexteEpreuve: "0.1" }))).toBe(0.4);
  });
  it("valeurs invalides → taille par défaut", () => {
    expect(borner(Number.NaN)).toBe(1);
    expect(lireTaille(faux({ tailleTexteEpreuve: "abc" }))).toBe(1);
    expect(lireTaille(faux({ tailleTexteEpreuve: "9" }))).toBe(TAILLE_MAX);
  });
  it("mémorisation", () => {
    const s = faux();
    ecrireTaille(1.4, s);
    expect(lireTaille(s)).toBe(1.4);
    expect(lireTaille(null)).toBe(1);
  });
  it("stockage qui lève une exception : aucune erreur", () => {
    const casse = { getItem: () => { throw new Error("x"); }, setItem: () => { throw new Error("x"); } };
    expect(lireTaille(casse)).toBe(1);
    expect(() => ecrireTaille(1.2, casse)).not.toThrow();
  });
});
