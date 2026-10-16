import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

function fauxAudio() {
  const oscillateurs: { frequency: { value: number }; start: ReturnType<typeof vi.fn>; stop: ReturnType<typeof vi.fn> }[] = [];
  const resume = vi.fn();
  class FauxContexte {
    state = "suspended";
    currentTime = 10;
    destination = {};
    resume = resume;
    createOscillator() {
      const o = { type: "", frequency: { value: 0 }, connect: (x: unknown) => x, start: vi.fn(), stop: vi.fn() };
      oscillateurs.push(o);
      return o;
    }
    createGain() {
      return { gain: { setValueAtTime: vi.fn(), exponentialRampToValueAtTime: vi.fn() }, connect: (x: unknown) => x };
    }
  }
  return { FauxContexte, oscillateurs, resume };
}

beforeEach(() => vi.resetModules());
afterEach(() => vi.unstubAllGlobals());

describe("sonnerie", () => {
  it("joue 3 bips planifiés à partir de l'horloge audio", async () => {
    const { FauxContexte, oscillateurs } = fauxAudio();
    const vibrate = vi.fn();
    vi.stubGlobal("window", { AudioContext: FauxContexte });
    vi.stubGlobal("navigator", { vibrate });
    const { sonnerie, PLAN_SONNERIE } = await import("./sonnerie");
    sonnerie();
    expect(oscillateurs).toHaveLength(PLAN_SONNERIE.length);
    expect(oscillateurs.map((o) => o.frequency.value)).toEqual([880, 880, 1175]);
    expect(oscillateurs[1].start).toHaveBeenCalledWith(10 + 0.45);
    expect(vibrate).toHaveBeenCalled();
  });

  it("preparerAudio crée et réveille le contexte (geste utilisateur) ; il est réutilisé ensuite", async () => {
    const { FauxContexte, oscillateurs, resume } = fauxAudio();
    let creations = 0;
    class Compte extends FauxContexte {
      constructor() {
        super();
        creations++;
      }
    }
    vi.stubGlobal("window", { AudioContext: Compte });
    vi.stubGlobal("navigator", {});
    const { preparerAudio, sonnerie } = await import("./sonnerie");
    preparerAudio();
    sonnerie();
    expect(creations).toBe(1);
    expect(resume).toHaveBeenCalled();
    expect(oscillateurs.length).toBe(3);
  });

  it("sans WebAudio ni vibration : aucune exception", async () => {
    vi.stubGlobal("window", {});
    vi.stubGlobal("navigator", {});
    const { sonnerie, preparerAudio } = await import("./sonnerie");
    expect(() => {
      preparerAudio();
      sonnerie();
    }).not.toThrow();
  });

  it("préférence : activé par défaut, mémorisable, tolérant aux erreurs de stockage", async () => {
    const { lireSon, ecrireSon } = await import("./sonnerie");
    const m: Record<string, string> = {};
    const stock = { getItem: (k: string) => m[k] ?? null, setItem: (k: string, v: string) => void (m[k] = v) };
    expect(lireSon(stock)).toBe(true);
    ecrireSon(false, stock);
    expect(lireSon(stock)).toBe(false);
    ecrireSon(true, stock);
    expect(lireSon(stock)).toBe(true);
    const casse = { getItem: () => { throw new Error("x"); }, setItem: () => { throw new Error("x"); } };
    expect(lireSon(casse)).toBe(true);
    expect(() => ecrireSon(false, casse)).not.toThrow();
  });
});
