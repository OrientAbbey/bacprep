import { useEffect, useSyncExternalStore } from "react";
import { BASE_URL, setNetworkFailureHandler } from "../api/client";

export type Connexion = "online" | "offline";

export interface ConnectivityDeps {
  /** Sonde réseau : `true` = joignable, `false` = échec réseau, `null` = indéterminé (ex. délai dépassé). */
  probe: () => Promise<boolean | null>;
  /** Avis du navigateur (`navigator.onLine`) — fiable pour « hors ligne », pas pour « en ligne ». */
  onLine: () => boolean;
}

const DELAI_EN_LIGNE = 30_000; // contrôle de routine
const DELAI_HORS_LIGNE = 8_000; // on cherche à détecter le retour plus vite

/** État « connecté à Internet ? » : l'événement `offline` du navigateur ne suffit pas (un Wi-Fi sans Internet
 *  reste « online »), on contrôle donc régulièrement par une vraie requête. Un délai dépassé est
 *  INDÉTERMINÉ (serveur gratuit en cours de réveil) et ne change pas l'état. */
export function createConnectivity(deps: ConnectivityDeps) {
  let etat: Connexion = deps.onLine() ? "online" : "offline";
  const abonnes = new Set<() => void>();
  let timer: ReturnType<typeof setTimeout> | null = null;
  let actifs = 0;
  let enCours = false;

  const set = (e: Connexion) => {
    if (e === etat) return;
    etat = e;
    abonnes.forEach((f) => f());
  };

  async function verifier() {
    if (enCours) return;
    enCours = true;
    try {
      if (!deps.onLine()) return set("offline");
      const joignable = await deps.probe();
      if (joignable !== null) set(joignable ? "online" : "offline");
    } finally {
      enCours = false;
    }
  }

  function planifier() {
    if (timer) clearTimeout(timer);
    timer = null;
    if (!actifs) return;
    timer = setTimeout(async () => {
      await verifier();
      planifier();
    }, etat === "online" ? DELAI_EN_LIGNE : DELAI_HORS_LIGNE);
  }

  return {
    get: () => etat,
    subscribe: (fn: () => void) => {
      abonnes.add(fn);
      return () => abonnes.delete(fn);
    },
    /** Démarre le contrôle périodique (comptage de références : plusieurs composants peuvent l'utiliser). */
    start() {
      if (actifs++ === 0) void verifier().then(planifier);
    },
    stop() {
      actifs = Math.max(0, actifs - 1);
      if (!actifs && timer) {
        clearTimeout(timer);
        timer = null;
      }
    },
    verifier,
    /** Un appel API vient d'échouer sur le réseau : rouge tout de suite, puis vérification réelle. */
    signalerEchecReseau() {
      set("offline");
      void verifier();
    },
    /** Événements `online` / `offline` du navigateur. */
    surEvenementNavigateur(enLigne: boolean) {
      if (!enLigne) set("offline");
      else void verifier().then(planifier);
    },
  };
}

async function sonde(): Promise<boolean | null> {
  const ctrl = new AbortController();
  const id = setTimeout(() => ctrl.abort(), 5000);
  try {
    // Toute RÉPONSE HTTP (même 502/503 d'un serveur qui se réveille) prouve que le réseau fonctionne.
    await fetch(`${BASE_URL}/api/health`, { cache: "no-store", credentials: "omit", signal: ctrl.signal });
    return true;
  } catch (err) {
    return (err as Error)?.name === "AbortError" ? null : false;
  } finally {
    clearTimeout(id);
  }
}

let instance: ReturnType<typeof createConnectivity> | null = null;

/** Instance unique de l'application, branchée sur les événements du navigateur et sur le client API. */
export function connectivite() {
  if (instance) return instance;
  const c = createConnectivity({ probe: sonde, onLine: () => (typeof navigator === "undefined" ? true : navigator.onLine) });
  if (typeof window !== "undefined") {
    window.addEventListener("online", () => c.surEvenementNavigateur(true));
    window.addEventListener("offline", () => c.surEvenementNavigateur(false));
    document.addEventListener("visibilitychange", () => {
      if (document.visibilityState === "visible") void c.verifier();
    });
  }
  setNetworkFailureHandler(() => c.signalerEchecReseau());
  instance = c;
  return c;
}

export function useConnectivity(): Connexion {
  const c = connectivite();
  useEffect(() => {
    c.start();
    return () => c.stop();
  }, [c]);
  return useSyncExternalStore(c.subscribe, c.get, () => "online" as Connexion);
}
