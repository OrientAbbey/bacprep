import { describe, expect, it } from "vitest";
import { en } from "./en";
import { fr } from "./fr";
import { interpolate, translate } from "./I18nProvider";

describe("dictionnaires", () => {
  it("toutes les clés FR existent en EN, et inversement", () => {
    expect(Object.keys(en).sort()).toEqual(Object.keys(fr).sort());
  });

  it("aucune valeur vide", () => {
    for (const [k, v] of [...Object.entries(fr), ...Object.entries(en)]) expect(v.trim(), k).not.toBe("");
  });

  it("les variables {x} sont identiques dans les deux langues", () => {
    const vars = (s: string) => (s.match(/\{\w+\}/g) ?? []).sort().join();
    for (const k of Object.keys(fr) as (keyof typeof fr)[]) expect(vars(en[k]), k).toBe(vars(fr[k]));
  });
});

describe("translate", () => {
  it("interpole les variables et laisse les inconnues", () => {
    expect(interpolate("Bonjour {nom}", { nom: "Ada" })).toBe("Bonjour Ada");
    expect(interpolate("Bonjour {nom}", {})).toBe("Bonjour {nom}");
  });

  it("choisit le pluriel via n quand les clés _one/_other existent", () => {
    const d = { ...fr, "x.items_one": "{n} item", "x.items_other": "{n} items" } as never;
    expect(translate(d, "x.items" as never, { n: 1 }, "en-GB")).toBe("1 item");
    expect(translate(d, "x.items" as never, { n: 3 }, "en-GB")).toBe("3 items");
  });

  it("retombe sur le français puis sur la clé", () => {
    expect(translate({} as never, "common.retry", undefined, "fr-FR")).toBe("Réessayer");
    expect(translate({} as never, "inconnue" as never, undefined, "fr-FR")).toBe("inconnue");
  });
});
