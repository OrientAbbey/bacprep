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

  describe("sonnerie continue", () => {
    beforeEach(() => vi.useFakeTimers());
    afterEach(() => vi.useRealTimers());

    it("le motif se répète à chaque période, sans fin tant qu'on ne l'arrête pas (dans la limite d'une minute)", async () => {
      const { FauxContexte, oscillateurs } = fauxAudio();
      vi.stubGlobal("window", { AudioContext: FauxContexte });
      vi.stubGlobal("navigator", { vibrate: vi.fn() });
      const { demarrerSonnerie, arreterSonnerie, sonnerieEnCours, PERIODE_SONNERIE_MS } = await import("./sonnerie");
      demarrerSonnerie();
      expect(oscillateurs).toHaveLength(3);
      expect(sonnerieEnCours()).toBe(true);
      vi.advanceTimersByTime(PERIODE_SONNERIE_MS * 3);
      expect(oscillateurs).toHaveLength(12); // 1 motif immédiat + 3 répétitions
      arreterSonnerie();
    });

    it("arrêt manuel : plus aucun motif, bips planifiés coupés", async () => {
      const { FauxContexte, oscillateurs } = fauxAudio();
      vi.stubGlobal("window", { AudioContext: FauxContexte });
      const vibrate = vi.fn();
      vi.stubGlobal("navigator", { vibrate });
      const { demarrerSonnerie, arreterSonnerie, sonnerieEnCours, PERIODE_SONNERIE_MS } = await import("./sonnerie");
      demarrerSonnerie();
      vi.advanceTimersByTime(PERIODE_SONNERIE_MS);
      const avant = oscillateurs.length;
      arreterSonnerie();
      expect(sonnerieEnCours()).toBe(false);
      expect(oscillateurs.every((o) => o.stop.mock.calls.length >= 2)).toBe(true); // planifié (1er appel) puis coupé net
      expect(vibrate).toHaveBeenLastCalledWith(0);
      vi.advanceTimersByTime(PERIODE_SONNERIE_MS * 10);
      expect(oscillateurs).toHaveLength(avant);
    });

    it("arrêt automatique au bout d'une minute (appelle surFin) ; pas avant", async () => {
      const { FauxContexte, oscillateurs } = fauxAudio();
      vi.stubGlobal("window", { AudioContext: FauxContexte });
      vi.stubGlobal("navigator", {});
      const { demarrerSonnerie, sonnerieEnCours, DUREE_SONNERIE_MAX_MS } = await import("./sonnerie");
      const surFin = vi.fn();
      demarrerSonnerie(surFin);
      expect(DUREE_SONNERIE_MAX_MS).toBeGreaterThanOrEqual(60_000);
      vi.advanceTimersByTime(DUREE_SONNERIE_MAX_MS - 1);
      expect(sonnerieEnCours()).toBe(true);
      expect(surFin).not.toHaveBeenCalled();
      vi.advanceTimersByTime(1);
      expect(sonnerieEnCours()).toBe(false);
      expect(surFin).toHaveBeenCalledTimes(1);
      const n = oscillateurs.length;
      vi.advanceTimersByTime(60_000);
      expect(oscillateurs).toHaveLength(n);
    });

    it("redémarrer ne cumule pas les répétitions ; arrêt sans sonnerie ni WebAudio : aucune exception", async () => {
      const { FauxContexte, oscillateurs } = fauxAudio();
      vi.stubGlobal("window", { AudioContext: FauxContexte });
      vi.stubGlobal("navigator", {});
      const { demarrerSonnerie, arreterSonnerie, PERIODE_SONNERIE_MS } = await import("./sonnerie");
      demarrerSonnerie();
      demarrerSonnerie();
      const n = oscillateurs.length; // deux démarrages = deux motifs immédiats
      vi.advanceTimersByTime(PERIODE_SONNERIE_MS);
      expect(oscillateurs.length - n).toBe(3); // une seule boucle active
      arreterSonnerie();
      vi.stubGlobal("window", {});
      expect(() => arreterSonnerie()).not.toThrow();
    });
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
