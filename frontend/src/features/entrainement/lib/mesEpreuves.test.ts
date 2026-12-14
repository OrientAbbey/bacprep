import { describe, expect, it } from "vitest";
import type { BanqueGenerationResume } from "../../../api/types";
import {
  FILTRES_VIDES,
  filtrerEpreuves,
  nbFiltresActifs,
  optionsFiltres,
} from "./mesEpreuves";

function epreuve(partiel: Partial<BanqueGenerationResume["parametres"]> = {}): BanqueGenerationResume {
  return {
    generation_id: Math.random().toString(36).slice(2),
    created_at: "2026-12-01T10:00:00Z",
    parametres: {
      matiere: "Mathématiques",
      classe: "terminale",
      serie: "C",
      sequence: 1,
      mode: "sequence",
      difficulte: "Moyen",
      nb_exercices: 4,
      ...partiel,
    },
  };
}

describe("mesEpreuves", () => {
  it("sans filtre, garde toutes les épreuves", () => {
    const liste = [epreuve(), epreuve({ matiere: "Physique-Chimie" })];
    expect(filtrerEpreuves(liste, FILTRES_VIDES)).toHaveLength(2);
  });

  it("cumule les filtres classe, série, matière et difficulté", () => {
    const cible = epreuve({ classe: "1ere", serie: "D", matiere: "Physique-Chimie", difficulte: "Difficile" });
    const liste = [
      epreuve(),
      cible,
      epreuve({ classe: "1ere", serie: "D", matiere: "Physique-Chimie", difficulte: "Facile" }),
    ];
    const resultat = filtrerEpreuves(liste, {
      classe: "1ere",
      serie: "D",
      matiere: "Physique-Chimie",
      difficulte: "Difficile",
    });
    expect(resultat).toEqual([cible]);
  });

  it("une épreuve sans spécialité n'apparaît que si le filtre série est vide", () => {
    const sansSerie = epreuve({ serie: null });
    expect(filtrerEpreuves([sansSerie], FILTRES_VIDES)).toHaveLength(1);
    expect(filtrerEpreuves([sansSerie], { ...FILTRES_VIDES, serie: "C" })).toHaveLength(0);
  });

  it("déduit des options distinctes et triées par dimension, sans valeur nulle", () => {
    const options = optionsFiltres([
      epreuve({ classe: "terminale", matiere: "Mathématiques" }),
      epreuve({ classe: "1ere", matiere: "Anglais" }),
      epreuve({ classe: "1ere", serie: null }),
    ]);
    expect(options.classe).toEqual(["1ere", "terminale"]);
    expect(options.matiere).toEqual(["Anglais", "Mathématiques"]);
    expect(options.serie).toEqual(["C"]);
    expect(options.difficulte).toEqual(["Moyen"]);
  });

  it("compte les filtres actifs", () => {
    expect(nbFiltresActifs(FILTRES_VIDES)).toBe(0);
    expect(nbFiltresActifs({ ...FILTRES_VIDES, classe: "1ere", serie: "D" })).toBe(2);
  });
});
