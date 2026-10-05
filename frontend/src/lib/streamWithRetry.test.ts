import { describe, expect, it, vi } from "vitest";
import { detailServeur, streamWithRetry } from "./streamWithRetry";

type Ev = { type: "chunk"; text: string } | { type: "done"; extra?: number } | { type: "error"; message: string };

const sans_attente = () => Promise.resolve();

function lancer(scripts: ((emit: (e: Ev) => void, signal: AbortSignal) => Promise<void> | void)[], extra: Record<string, unknown> = {}) {
  const chunks: string[] = [];
  const done = vi.fn();
  const retry = vi.fn();
  const ctrl = new AbortController();
  let n = 0;
  const promesse = streamWithRetry<Ev>({
    signal: ctrl.signal,
    open: async (onEvent, signal) => {
      const s = scripts[Math.min(n++, scripts.length - 1)];
      await s(onEvent, signal);
    },
    onChunk: (t) => chunks.push(t),
    onDone: done,
    onRetry: retry,
    attendre: sans_attente,
    ...extra,
  });
  return { promesse, chunks, done, retry, ctrl, appels: () => n };
}

describe("streamWithRetry", () => {
  it("succès : regroupe les fragments et appelle onDone une fois", async () => {
    const r = lancer([(emit) => { emit({ type: "chunk", text: "Bon" }); emit({ type: "chunk", text: "jour" }); emit({ type: "done", extra: 1 }); }]);
    expect(await r.promesse).toEqual({ status: "done" });
    expect(r.chunks.join("")).toBe("Bonjour");
    expect(r.done).toHaveBeenCalledTimes(1);
    expect(r.done.mock.calls[0][0]).toMatchObject({ type: "done", extra: 1 });
    expect(r.retry).not.toHaveBeenCalled();
  });

  it("flux coupé sans done : relance, puis réussit", async () => {
    const r = lancer([() => {}, (emit) => emit({ type: "done" })]);
    expect(await r.promesse).toEqual({ status: "done" });
    expect(r.appels()).toBe(2);
    expect(r.retry).toHaveBeenCalledWith(2);
  });

  it("3 coupures : abandonne avec un message", async () => {
    const r = lancer([() => {}]);
    const out = await r.promesse;
    expect(out.status).toBe("error");
    expect(r.appels()).toBe(3);
  });

  it("erreur applicative du flux : pas de relance, message du serveur", async () => {
    const r = lancer([(emit) => emit({ type: "error", message: "Quota atteint" })]);
    expect(await r.promesse).toEqual({ status: "error", message: "Quota atteint" });
    expect(r.appels()).toBe(1);
  });

  it("4xx : pas de relance, le detail du serveur est renvoyé", async () => {
    const r = lancer([() => { throw Object.assign(new Error("Forbidden"), { status: 403, detail: "Épreuve retirée" }); }]);
    expect(await r.promesse).toEqual({ status: "error", message: "Épreuve retirée" });
    expect(r.appels()).toBe(1);
  });

  it("panne réseau (TypeError) puis succès : relance", async () => {
    const r = lancer([() => { throw new TypeError("fetch failed"); }, (emit) => emit({ type: "done" })]);
    expect(await r.promesse).toEqual({ status: "done" });
    expect(r.appels()).toBe(2);
  });

  it("annulation : statut aborted, aucune relance, aucun fragment tardif", async () => {
    const r = lancer([(emit, signal) => { emit({ type: "chunk", text: "x" }); r.ctrl.abort(); throw Object.assign(new Error("a"), { name: "AbortError" }); void signal; }]);
    expect(await r.promesse).toEqual({ status: "aborted" });
    expect(r.appels()).toBe(1);
    await new Promise((res) => setTimeout(res, 40));
    expect(r.chunks).toEqual([]);
  });

  it("prepare.fatal arrête sans ouvrir le flux ; prepare.transient laisse tenter", async () => {
    const fatal = lancer([(emit) => emit({ type: "done" })], { prepare: async () => ({ fatal: "Session expirée" }) });
    expect(await fatal.promesse).toEqual({ status: "error", message: "Session expirée" });
    expect(fatal.appels()).toBe(0);
    const trans = lancer([(emit) => emit({ type: "done" })], { prepare: async () => ({ transient: "Synchro impossible" }) });
    expect(await trans.promesse).toEqual({ status: "done" });
  });

  it("réponse partielle de la dernière tentative conservée", async () => {
    const r = lancer([(emit) => emit({ type: "chunk", text: "début" })]);
    await r.promesse;
    expect(r.chunks.join("")).toContain("début");
  });
});

describe("detailServeur", () => {
  it("lit detail direct, imbriqué, ou renvoie null", () => {
    expect(detailServeur({ detail: "Refusé" })).toBe("Refusé");
    expect(detailServeur({ detail: { detail: "Imbriqué" } })).toBe("Imbriqué");
    expect(detailServeur({ detail: [{ msg: "422" }] })).toBeNull();
    expect(detailServeur(new Error("x"))).toBeNull();
  });
});
