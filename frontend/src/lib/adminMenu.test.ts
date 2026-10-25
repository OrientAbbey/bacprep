import { describe, expect, it } from "vitest";
import { ecrireMenuReplie, lireMenuReplie } from "./adminMenu";

function stockage(initial: Record<string, string> = {}) {
  const d = { ...initial };
  return { d, getItem: (k: string) => d[k] ?? null, setItem: (k: string, v: string) => void (d[k] = v) };
}

describe("menu des onglets admin replié", () => {
  it("déplié par défaut ; relit ce qui a été écrit", () => {
    const s = stockage();
    expect(lireMenuReplie(s)).toBe(false);
    ecrireMenuReplie(true, s);
    expect(lireMenuReplie(s)).toBe(true);
    ecrireMenuReplie(false, s);
    expect(lireMenuReplie(s)).toBe(false);
  });
  it("une valeur corrompue retombe sur « déplié »", () => {
    for (const v of ["", "true", "oui", "2", "replie"]) expect(lireMenuReplie(stockage({ adminMenuReplie: v }))).toBe(false);
  });
  it("stockage cassé ou absent : aucune erreur", () => {
    const casse = { getItem: () => { throw new Error("x"); }, setItem: () => { throw new Error("x"); } };
    expect(lireMenuReplie(casse)).toBe(false);
    expect(() => ecrireMenuReplie(true, casse)).not.toThrow();
    expect(lireMenuReplie(null)).toBe(false);
    expect(() => ecrireMenuReplie(true, null)).not.toThrow();
  });
});
