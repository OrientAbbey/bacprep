import { afterEach, describe, expect, it, vi } from "vitest";
import { copierTexte } from "./clipboard";

afterEach(() => vi.unstubAllGlobals());

const TEXTE = "Ligne 1\n\n  - élément indenté\n\tTabulation\nLigne finale  ";

describe("copierTexte", () => {
  it("API moderne : le texte est transmis tel quel", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal("navigator", { clipboard: { writeText } });
    vi.stubGlobal("window", { isSecureContext: true });
    expect(await copierTexte(TEXTE)).toBe(true);
    expect(writeText).toHaveBeenCalledWith(TEXTE);
  });

  it("repli textarea quand l'API échoue : valeur identique, élément retiré", async () => {
    vi.stubGlobal("navigator", { clipboard: { writeText: vi.fn().mockRejectedValue(new Error("denied")) } });
    vi.stubGlobal("window", { isSecureContext: true });
    const zone = { value: "", style: {} as Record<string, string>, setAttribute: vi.fn(), select: vi.fn(), remove: vi.fn() };
    const execCommand = vi.fn().mockReturnValue(true);
    vi.stubGlobal("document", { createElement: () => zone, body: { appendChild: vi.fn() }, execCommand });
    expect(await copierTexte(TEXTE)).toBe(true);
    expect(zone.value).toBe(TEXTE);
    expect(execCommand).toHaveBeenCalledWith("copy");
    expect(zone.remove).toHaveBeenCalled();
  });

  it("contexte non sécurisé : passe directement au repli", async () => {
    const writeText = vi.fn();
    vi.stubGlobal("navigator", { clipboard: { writeText } });
    vi.stubGlobal("window", { isSecureContext: false });
    const zone = { value: "", style: {}, setAttribute: vi.fn(), select: vi.fn(), remove: vi.fn() };
    vi.stubGlobal("document", { createElement: () => zone, body: { appendChild: vi.fn() }, execCommand: () => true });
    expect(await copierTexte("x")).toBe(true);
    expect(writeText).not.toHaveBeenCalled();
  });

  it("échec complet : false, sans exception", async () => {
    vi.stubGlobal("navigator", {});
    vi.stubGlobal("window", { isSecureContext: false });
    vi.stubGlobal("document", { createElement: () => { throw new Error("x"); } });
    expect(await copierTexte("x")).toBe(false);
  });
});
