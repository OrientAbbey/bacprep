import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createConnectivity } from "./connectivity";

function creer(initial = true) {
  const sonde = { resultat: true as boolean | null };
  const nav = { enLigne: initial };
  const probe = vi.fn(async () => sonde.resultat);
  const c = createConnectivity({ probe, onLine: () => nav.enLigne });
  return { c, sonde, nav, probe };
}

beforeEach(() => vi.useFakeTimers());
afterEach(() => vi.useRealTimers());

describe("createConnectivity", () => {
  it("part de l'avis du navigateur", () => {
    expect(creer(true).c.get()).toBe("online");
    expect(creer(false).c.get()).toBe("offline");
  });

  it("événement offline : rouge immédiatement, sans sonde", () => {
    const { c, probe } = creer();
    c.surEvenementNavigateur(false);
    expect(c.get()).toBe("offline");
    expect(probe).not.toHaveBeenCalled();
  });

  it("événement online : vérifie réellement avant de repasser au vert", async () => {
    const { c, nav, sonde } = creer(false);
    nav.enLigne = true;
    sonde.resultat = false; // Wi-Fi sans Internet : le navigateur dit « online », la sonde échoue
    c.surEvenementNavigateur(true);
    await vi.advanceTimersByTimeAsync(0);
    expect(c.get()).toBe("offline");
    sonde.resultat = true;
    await c.verifier();
    expect(c.get()).toBe("online");
  });

  it("délai dépassé = indéterminé : l'état ne change pas (serveur gratuit en réveil)", async () => {
    const { c, sonde } = creer();
    sonde.resultat = null;
    await c.verifier();
    expect(c.get()).toBe("online");
  });

  it("un échec réseau d'un appel API passe au rouge, puis la sonde corrige un faux positif", async () => {
    const { c, sonde } = creer();
    sonde.resultat = true;
    c.signalerEchecReseau();
    expect(c.get()).toBe("offline");
    await vi.advanceTimersByTimeAsync(0);
    expect(c.get()).toBe("online");
  });

  it("contrôle périodique : 30 s en ligne, 8 s hors ligne, arrêt propre", async () => {
    const { c, sonde, probe } = creer();
    c.start();
    await vi.advanceTimersByTimeAsync(0);
    expect(probe).toHaveBeenCalledTimes(1);
    await vi.advanceTimersByTimeAsync(30_000);
    expect(probe).toHaveBeenCalledTimes(2);
    sonde.resultat = false;
    await vi.advanceTimersByTimeAsync(30_000);
    expect(c.get()).toBe("offline");
    const n = probe.mock.calls.length;
    await vi.advanceTimersByTimeAsync(8_000);
    expect(probe.mock.calls.length).toBe(n + 1); // cadence rapide hors ligne
    c.stop();
    await vi.advanceTimersByTimeAsync(60_000);
    expect(probe.mock.calls.length).toBe(n + 1); // plus aucune sonde
  });

  it("notifie les abonnés uniquement aux changements", async () => {
    const { c } = creer();
    const f = vi.fn();
    const off = c.subscribe(f);
    c.surEvenementNavigateur(false);
    c.surEvenementNavigateur(false);
    expect(f).toHaveBeenCalledTimes(1);
    off();
    c.signalerEchecReseau();
    expect(f).toHaveBeenCalledTimes(1);
  });
});
