import { describe, expect, it } from "vitest";
import { choisirBloc } from "./suiviRendu";

// « # Titre\n\nUn **gras** ici.\n\n- a\n- b »
const blocs = [
  { start: 0, end: 7 }, //  0 : h1
  { start: 9, end: 28 }, //  1 : paragraphe
  { start: 12, end: 20 }, // 2 : <strong> dans le paragraphe
  { start: 30, end: 37 }, // 3 : <ul>
  { start: 30, end: 33 }, // 4 : premier <li>
  { start: 34, end: 37 }, // 5 : second <li>
];

describe("choisirBloc", () => {
  it("prend le bloc le plus précis qui contient la position", () => {
    expect(choisirBloc(blocs, 3)).toBe(0);
    expect(choisirBloc(blocs, 10)).toBe(1);
    expect(choisirBloc(blocs, 15)).toBe(2);
    expect(choisirBloc(blocs, 35)).toBe(5);
  });

  it("entre deux blocs, retient le dernier commencé avant la position", () => {
    expect(choisirBloc(blocs, 8)).toBe(0); // ligne vide après le titre
    expect(choisirBloc(blocs, 29)).toBe(1); // ligne vide avant la liste
  });

  it("avant le premier bloc : le premier ; liste vide : -1", () => {
    expect(choisirBloc([{ start: 5, end: 9 }], 0)).toBe(0);
    expect(choisirBloc([{ start: 20, end: 30 }, { start: 5, end: 9 }], 0)).toBe(1);
    expect(choisirBloc([], 4)).toBe(-1);
  });

  it("au-delà de la fin : le bloc le plus englobant parmi les derniers", () => {
    expect(choisirBloc(blocs, 999)).toBe(3); // la liste, pas son dernier élément
  });
});
