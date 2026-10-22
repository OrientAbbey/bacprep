import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, ApiTimeoutError } from "../api/client";
import { categoriser, messageErreur, messageErreurAvecLimite } from "./erreurs";

const t = (k: string) => `T:${k}`;

afterEach(() => vi.unstubAllGlobals());

describe("categoriser", () => {
  it("panne réseau = TypeError de fetch", () => {
    expect(categoriser(new TypeError("Failed to fetch"))).toBe("hors_ligne");
  });
  it("navigateur hors ligne, quelle que soit l'erreur", () => {
    vi.stubGlobal("navigator", { onLine: false });
    expect(categoriser(new ApiError(401, { detail: "x" }))).toBe("hors_ligne");
  });
  it("délai dépassé", () => {
    expect(categoriser(new ApiTimeoutError(30000))).toBe("delai");
  });
  it("codes HTTP", () => {
    expect(categoriser(new ApiError(429, null))).toBe("limite");
    expect(categoriser(new ApiError(401, null))).toBe("refuse");
    expect(categoriser(new ApiError(403, null))).toBe("refuse");
    expect(categoriser(new ApiError(500, null))).toBe("serveur");
    expect(categoriser(new ApiError(503, null))).toBe("serveur");
  });
  it("inconnue sinon", () => {
    expect(categoriser(new Error("boum"))).toBe("inconnue");
  });
});

describe("messageErreur", () => {
  it("la panne réseau ne dit JAMAIS « refusé »", () => {
    expect(messageErreur(new TypeError("x"), t as never)).toBe("T:net.err_offline");
  });
  it("refus : raison du serveur, sinon repli", () => {
    expect(messageErreur(new ApiError(401, { detail: "Jeton invalide" }), t as never)).toBe("Jeton invalide");
    expect(messageErreur(new ApiError(401, null), t as never)).toBe("T:net.err_refused");
    expect(messageErreur(new ApiError(401, null), t as never, "adm.connexion_refusee_verifie_le_jeton")).toBe("T:adm.connexion_refusee_verifie_le_jeton");
  });
  it("429 et 5xx ont leur message", () => {
    expect(messageErreur(new ApiError(429, null), t as never)).toBe("T:net.err_limit");
    expect(messageErreur(new ApiError(502, null), t as never)).toBe("T:net.err_server");
  });
});

describe("messageErreurAvecLimite", () => {
  it("429 : la raison précise du serveur, sinon le message générique de limite", () => {
    expect(messageErreurAvecLimite(new ApiError(429, { detail: "Trop d'envois de photo — réessaie dans une heure" }), t)).toBe("Trop d'envois de photo — réessaie dans une heure");
    expect(messageErreurAvecLimite(new ApiError(429, {}), t)).toBe("T:net.err_limit");
  });
  it("les autres erreurs se comportent comme messageErreur", () => {
    expect(messageErreurAvecLimite(new ApiError(415, { detail: "Format non pris en charge" }), t)).toBe("Format non pris en charge");
    expect(messageErreurAvecLimite(new ApiError(503, { detail: "x" }), t)).toBe("T:net.err_server");
    expect(messageErreurAvecLimite(new TypeError("Failed to fetch"), t)).toBe("T:net.err_offline");
  });
});
