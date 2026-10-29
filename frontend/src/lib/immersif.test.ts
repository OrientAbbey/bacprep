import { describe, expect, it } from "vitest";
import { definirImmersif, echapQuitteImmersion, lireImmersif } from "./immersif";

describe("mode immersion", () => {
  it("s'active et se désactive par un attribut de la racine", () => {
    const racine = { dataset: {} as Record<string, string | undefined> };
    expect(lireImmersif(racine)).toBe(false);
    definirImmersif(true, racine);
    expect(racine.dataset.immersif).toBe("1");
    expect(lireImmersif(racine)).toBe(true);
    definirImmersif(false, racine);
    expect("immersif" in racine.dataset).toBe(false);
    expect(lireImmersif(racine)).toBe(false);
  });
  it("sans document (rendu serveur, tests) : aucune erreur, inactif", () => {
    expect(lireImmersif(null)).toBe(false);
    expect(() => definirImmersif(true, null)).not.toThrow();
  });
  it("Échap quitte l'immersion, sauf dans un champ de saisie, un éditable ou une boîte de dialogue", () => {
    expect(echapQuitteImmersion({ tagName: "DIV" })).toBe(true);
    expect(echapQuitteImmersion({ tagName: "BODY" })).toBe(true);
    expect(echapQuitteImmersion(null)).toBe(true);
    for (const tagName of ["TEXTAREA", "input", "SELECT"]) expect(echapQuitteImmersion({ tagName })).toBe(false);
    expect(echapQuitteImmersion({ tagName: "DIV", isContentEditable: true })).toBe(false);
    expect(echapQuitteImmersion({ tagName: "BUTTON", closest: () => ({}) })).toBe(false);
    expect(echapQuitteImmersion({ tagName: "BUTTON", closest: () => null })).toBe(true);
  });
});
