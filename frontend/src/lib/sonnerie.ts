/** Sonnerie de fin de chrono, générée par WebAudio (aucun fichier audio à charger). À zéro, le motif de trois bips se répète
 *  (`demarrerSonnerie`) jusqu'à un arrêt manuel (`arreterSonnerie`) ou, au plus tard, `DUREE_SONNERIE_MAX_MS` plus tard.
 *  Les navigateurs interdisent de jouer un son sans geste de l'utilisateur : le contexte audio est donc créé et
 *  « réveillé » dès le clic sur Démarrer (`preparerAudio`), puis réutilisé quand le temps est écoulé. */

/** Trois bips : début (s), durée (s), fréquence (Hz). */
export const PLAN_SONNERIE = [
  { debut: 0, duree: 0.28, frequence: 880 },
  { debut: 0.45, duree: 0.28, frequence: 880 },
  { debut: 0.9, duree: 0.5, frequence: 1175 },
] as const;

/** Le motif se répète toutes les 2,2 s (1,4 s de bips + une pause) ; arrêt automatique au bout d'une minute. */
export const PERIODE_SONNERIE_MS = 2200;
export const DUREE_SONNERIE_MAX_MS = 60_000;

const CLE_SON = "chronoSon";

let contexte: AudioContext | null = null;
let boucle: ReturnType<typeof setInterval> | null = null;
let arretAuto: ReturnType<typeof setTimeout> | null = null;
const actifs = new Set<OscillatorNode>(); // bips planifiés : coupés net par arreterSonnerie

function constructeur(): typeof AudioContext | null {
  if (typeof window === "undefined") return null;
  const w = window as unknown as { AudioContext?: typeof AudioContext; webkitAudioContext?: typeof AudioContext };
  return w.AudioContext ?? w.webkitAudioContext ?? null;
}

/** À appeler lors d'un CLIC : crée / réveille le contexte audio (politique d'autoplay). */
export function preparerAudio(): void {
  try {
    const AC = constructeur();
    if (!AC) return;
    contexte ??= new AC();
    if (contexte.state === "suspended") void contexte.resume();
  } catch {
    /* audio indisponible : le chrono fonctionne sans son */
  }
}

const VIBRATION = [200, 100, 200, 100, 400];

/** Joue UNE fois le motif de trois bips. Silencieux si l'audio est indisponible. */
function jouerMotif(): void {
  try {
    const AC = constructeur();
    if (!AC) return;
    contexte ??= new AC();
    if (contexte.state === "suspended") void contexte.resume();
    const t0 = contexte.currentTime;
    for (const { debut, duree, frequence } of PLAN_SONNERIE) {
      const osc = contexte.createOscillator();
      const gain = contexte.createGain();
      osc.type = "sine";
      osc.frequency.value = frequence;
      // enveloppe courte : évite le « clic » de début/fin de son
      gain.gain.setValueAtTime(0.0001, t0 + debut);
      gain.gain.exponentialRampToValueAtTime(0.25, t0 + debut + 0.02);
      gain.gain.exponentialRampToValueAtTime(0.0001, t0 + debut + duree);
      osc.connect(gain).connect(contexte.destination);
      actifs.add(osc);
      osc.onended = () => actifs.delete(osc);
      osc.start(t0 + debut);
      osc.stop(t0 + debut + duree + 0.05);
    }
  } catch {
    /* sans conséquence */
  }
}

/** Joue le motif une seule fois (aperçu quand on réactive le son) et fait vibrer l'appareil s'il le peut. */
export function sonnerie(): void {
  try {
    if (typeof navigator !== "undefined") navigator.vibrate?.(VIBRATION);
  } catch {
    /* sans conséquence */
  }
  jouerMotif();
}

export const sonnerieEnCours = (): boolean => boucle !== null;

/** Sonnerie de fin de chrono : le motif se répète jusqu'à `arreterSonnerie()` ou `DUREE_SONNERIE_MAX_MS`.
 *  `surFin` est appelé à l'arrêt AUTOMATIQUE (pour que l'interface retire son bouton « Arrêter »). */
export function demarrerSonnerie(surFin?: () => void): void {
  arreterSonnerie();
  sonnerie();
  boucle = setInterval(jouerMotif, PERIODE_SONNERIE_MS);
  arretAuto = setTimeout(() => {
    arreterSonnerie();
    surFin?.();
  }, DUREE_SONNERIE_MAX_MS);
}

/** Arrête la sonnerie tout de suite : plus de répétition, bips déjà planifiés coupés, vibration annulée. */
export function arreterSonnerie(): void {
  if (boucle !== null) clearInterval(boucle);
  if (arretAuto !== null) clearTimeout(arretAuto);
  boucle = null;
  arretAuto = null;
  for (const osc of actifs) {
    try {
      osc.stop();
    } catch {
      /* déjà arrêté */
    }
  }
  actifs.clear();
  try {
    if (typeof navigator !== "undefined") navigator.vibrate?.(0);
  } catch {
    /* sans conséquence */
  }
}

export function lireSon(stockage: Pick<Storage, "getItem"> | null = typeof localStorage === "undefined" ? null : localStorage): boolean {
  try {
    return stockage?.getItem(CLE_SON) !== "off"; // activé par défaut
  } catch {
    return true;
  }
}

export function ecrireSon(actif: boolean, stockage: Pick<Storage, "setItem"> | null = typeof localStorage === "undefined" ? null : localStorage) {
  try {
    stockage?.setItem(CLE_SON, actif ? "on" : "off");
  } catch {
    /* préférence non mémorisée */
  }
}
