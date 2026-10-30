import { describe, expect, it } from "vitest";
import { distance, taillePincee } from "./pincement";
import { TAILLE_MAX, TAILLE_MIN } from "./tailleTexte";

describe("pincement", () => {
  it("distance entre deux doigts", () => {
    expect(distance({ clientX: 0, clientY: 0 }, { clientX: 3, clientY: 4 })).toBe(5);
  });
  it("écarter les doigts agrandit, les rapprocher réduit, proportionnellement et au dixième", () => {
    expect(taillePincee(1, 100, 150)).toBe(1.5);
    expect(taillePincee(1, 100, 50)).toBe(0.5);
    expect(taillePincee(1.2, 100, 100)).toBe(1.2);
    expect(taillePincee(1, 100, 123)).toBe(1.2);
  });
  it("reste dans les bornes", () => {
    expect(taillePincee(1, 100, 1000)).toBe(TAILLE_MAX);
    expect(taillePincee(1, 100, 1)).toBe(TAILLE_MIN);
  });
  it("distance de départ nulle ou valeur invalide : la taille ne bouge pas", () => {
    expect(taillePincee(1.3, 0, 80)).toBe(1.3);
    expect(taillePincee(1.3, 100, Number.NaN)).toBe(1.3);
  });
});
