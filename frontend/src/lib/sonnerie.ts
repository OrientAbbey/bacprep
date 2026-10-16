/** Sonnerie de fin de chrono, générée par WebAudio (aucun fichier audio à charger).
 *  Les navigateurs interdisent de jouer un son sans geste de l'utilisateur : le contexte audio est donc créé et
 *  « réveillé » dès le clic sur Démarrer (`preparerAudio`), puis réutilisé quand le temps est écoulé. */

/** Trois bips : début (s), durée (s), fréquence (Hz). */
export const PLAN_SONNERIE = [
  { debut: 0, duree: 0.28, frequence: 880 },
  { debut: 0.45, duree: 0.28, frequence: 880 },
  { debut: 0.9, duree: 0.5, frequence: 1175 },
] as const;

const CLE_SON = "chronoSon";

let contexte: AudioContext | null = null;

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

/** Joue la sonnerie (et fait vibrer l'appareil s'il le peut). Silencieux si l'audio est indisponible. */
export function sonnerie(): void {
  try {
    if (typeof navigator !== "undefined") navigator.vibrate?.([200, 100, 200, 100, 400]);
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
      osc.start(t0 + debut);
      osc.stop(t0 + debut + duree + 0.05);
    }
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
