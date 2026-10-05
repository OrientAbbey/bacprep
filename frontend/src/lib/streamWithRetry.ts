import { tStatic } from "../i18n/I18nProvider";
import { delaiReconnexion } from "./streaming";

/** Évènements SSE communs aux assistants élève et admin ; chaque flux peut
 *  enrichir `done` (ex. la conversation persistée). */
type FluxEvent = { type: "chunk"; text: string } | { type: "done" } | { type: "error"; message: string };

export type StreamOutcome =
  | { status: "done" }
  | { status: "aborted" } // annulation volontaire : ni erreur ni relance, l'appelant ne touche plus à l'état
  | { status: "error"; message: string };

/** Message explicite d'un HTTPException FastAPI (corps `{"detail": "..."}`), qu'il vienne de
 *  `ApiError.detail` (client.ts) ou de l'erreur enrichie par `streamEventSource` (streaming.ts).
 *  `null` si le corps ne porte pas de chaîne exploitable (ex. validation 422). */
export function detailServeur(err: unknown): string | null {
  const brut = (err as { detail?: unknown })?.detail;
  const detail =
    typeof brut === "string" ? brut : brut && typeof brut === "object" ? (brut as { detail?: unknown }).detail : undefined;
  return typeof detail === "string" && detail.trim() ? detail : null;
}

const frame: (cb: () => void) => number = (cb) =>
  typeof requestAnimationFrame === "function" ? requestAnimationFrame(cb) : (setTimeout(cb, 16) as unknown as number);
const annulerFrame = (id: number) => (typeof cancelAnimationFrame === "function" ? cancelAnimationFrame(id) : clearTimeout(id));

export interface StreamOptions<E extends FluxEvent> {
  signal: AbortSignal;
  /** Ouvre le flux et appelle `onEvent` pour chaque évènement. */
  open: (onEvent: (event: E) => void, signal: AbortSignal) => Promise<void>;
  /** Fragments de texte reçus, regroupés une fois par frame (évite un rendu par paquet réseau). */
  onChunk: (text: string) => void;
  /** Fin normale ; les fragments en attente sont déjà appliqués. */
  onDone: (event: Extract<E, { type: "done" }>) => void;
  /** Avant une nouvelle tentative (numéro ≥ 2) : l'appelant remet à zéro la réponse partielle. */
  onRetry?: (tentative: number) => void;
  /** Avant chaque tentative : `fatal` arrête tout, `transient` est mémorisé et la tentative a lieu. */
  prepare?: (tentative: number) => Promise<{ fatal?: string; transient?: string } | void>;
  maxTentatives?: number;
  /** Attente entre deux tentatives (injectable pour les tests). */
  attendre?: (tentative: number) => Promise<void>;
}

/** Lit un flux SSE avec reconnexion automatique. Si le flux s'interrompt SANS `done`, la même requête est
 *  relancée après un délai croissant (3 tentatives par défaut). Ne sont PAS relancés : les erreurs
 *  applicatives du flux, les 4xx (la raison du serveur est renvoyée telle quelle) et l'annulation. */
export async function streamWithRetry<E extends FluxEvent>(o: StreamOptions<E>): Promise<StreamOutcome> {
  const max = o.maxTentatives ?? 3;
  const attendre = o.attendre ?? ((t) => new Promise<void>((r) => setTimeout(r, delaiReconnexion(t))));
  let derniereErreur: string | null = null;

  for (let tentative = 1; tentative <= max; tentative++) {
    if (o.signal.aborted) return { status: "aborted" };

    let gotDone = false;
    let gotError = false;
    let enAttente = "";
    let rafId: number | null = null;
    const flush = () => {
      rafId = null;
      if (!enAttente) return;
      const texte = enAttente;
      enAttente = "";
      o.onChunk(texte);
    };
    const annuler = () => {
      if (rafId !== null) annulerFrame(rafId);
      rafId = null;
    };
    o.signal.addEventListener("abort", annuler, { once: true });

    if (tentative > 1) o.onRetry?.(tentative);
    const prep = await o.prepare?.(tentative);
    if (prep?.fatal) return { status: "error", message: prep.fatal };
    if (prep?.transient) derniereErreur = prep.transient;

    try {
      await o.open((event) => {
        if (event.type === "chunk") {
          enAttente += event.text;
          if (rafId === null) rafId = frame(flush);
        } else if (event.type === "done") {
          gotDone = true;
          annuler();
          flush(); // avant toute réconciliation serveur : un rAF tardif écraserait l'état reçu
          o.onDone(event as Extract<E, { type: "done" }>);
        } else if (event.type === "error") {
          gotError = true;
          derniereErreur = event.message;
        }
      }, o.signal);
    } catch (err) {
      if (o.signal.aborted || (err as Error)?.name === "AbortError") return { status: "aborted" };
      const status = (err as { status?: number })?.status;
      if (typeof status === "number" && status >= 400 && status < 500) {
        return { status: "error", message: detailServeur(err) ?? (err instanceof Error ? err.message : tStatic("stream.refused")) };
      }
      derniereErreur =
        err instanceof TypeError ? tStatic("stream.connection_lost") : err instanceof Error ? err.message : tStatic("stream.interrupted");
    } finally {
      o.signal.removeEventListener("abort", annuler);
      if (!o.signal.aborted) {
        annuler();
        flush(); // réponse partielle conservée si c'est la dernière tentative
      }
    }

    if (gotDone) return { status: "done" };
    if (gotError) break;
    if (tentative < max) await attendre(tentative);
  }
  return { status: "error", message: derniereErreur ?? tStatic("stream.not_received") };
}
