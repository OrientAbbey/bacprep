import { describe, expect, it } from "vitest";
import { MOTIFS, motifLabel } from "./motifs";

describe("motifs de signalement", () => {
  const t = (cle: string) => `[${cle}]`;
  it("chaque motif a une clé de traduction et un libellé dérivé de cette clé", () => {
    expect(MOTIFS.length).toBeGreaterThanOrEqual(5);
    for (const m of MOTIFS) expect(motifLabel(m.value, t)).toBe(`[${m.cle}]`);
    expect(new Set(MOTIFS.map((m) => m.cle)).size).toBe(MOTIFS.length);
  });
  it("un motif inconnu (ancienne donnée) est affiché tel quel", () => {
    expect(motifLabel("ancien_motif", t)).toBe("ancien_motif");
  });
});
