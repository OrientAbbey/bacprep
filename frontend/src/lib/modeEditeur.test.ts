import { describe, expect, it } from "vitest";
import { ecrireMode, lireMode, normaliserMode } from "./modeEditeur";

function stockage(initial: Record<string, string> = {}) {
  const d = { ...initial };
  return {
    d,
    getItem: (k: string) => d[k] ?? null,
    setItem: (k: string, v: string) => {
      d[k] = v;
    },
  };
}

describe("mode de l'éditeur de contenu", () => {
  it("accepte les trois modes et retombe sur « texte » sinon", () => {
    expect(normaliserMode("rendu")).toBe("rendu");
    expect(normaliserMode("cote")).toBe("cote");
    expect(normaliserMode("texte")).toBe("texte");
    for (const v of [null, undefined, "", "CÔTE", 3, {}]) expect(normaliserMode(v)).toBe("texte");
  });

  it("relit ce qui a été écrit, et ignore une valeur corrompue", () => {
    const s = stockage();
    expect(lireMode(s)).toBe("texte");
    ecrireMode("cote", s);
    expect(lireMode(s)).toBe("cote");
    expect(lireMode(stockage({ modeEditeurContenu: "n'importe quoi" }))).toBe("texte");
  });

  it("ne plante pas si le stockage est indisponible", () => {
    const casse = {
      getItem: () => {
        throw new Error("SecurityError");
      },
      setItem: () => {
        throw new Error("QuotaExceeded");
      },
    };
    expect(lireMode(casse)).toBe("texte");
    expect(() => ecrireMode("rendu", casse)).not.toThrow();
    expect(lireMode(null)).toBe("texte");
  });
});
