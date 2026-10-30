import { Pause, Play, RotateCcw, Timer, X, Volume2, VolumeX } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { dureeEnMinutes, formaterDurée } from "../lib/chronometre";
import { useToast } from "./Toast";
import { useT } from "../i18n/I18nProvider";
import { arreterSonnerie, demarrerSonnerie, ecrireSon, lireSon, preparerAudio, sonnerie } from "../lib/sonnerie";

/**
 * Chronomètre de traitement d'une épreuve, pliable dans l'en-tête du lecteur.
 * Activable/désactivable : l'élève définit la durée (pré-remplie par la durée
 * officielle de l'épreuve si dispo) puis lance un compte à rebours. À zéro :
 * signal visuel (rouge clignotant) + notification + sonnerie qui se répète
 * jusqu'à un arrêt manuel ou, au plus tard, une minute. La fenêtre est fermée à la
 * main ; le compte continue en arrière-plan tant qu'il est lancé.
 */
export function Chronometre({ dureeEpreuve }: { dureeEpreuve?: string | null }) {
  const t = useT();
  const { showToast } = useToast();
  const [panneauOuvert, setPanneauOuvert] = useState(false);
  const [minutes, setMinutes] = useState("");
  const [restant, setRestant] = useState<number | null>(null); // secondes
  const [tourne, setTourne] = useState(false);
  const [expire, setExpire] = useState(false);
  const [son, setSon] = useState(lireSon); // sonnerie de fin (mémorisée)
  const [sonne, setSonne] = useState(false); // la sonnerie est en train de retentir
  const intervalRef = useRef<number | null>(null);

  // Durée saisie : au premier agrandissement, on pré-remplit avec la durée de
  // l'épreuve si elle est lisible.
  useEffect(() => {
    if (panneauOuvert && !minutes && restant === null) {
      const depuisEpreuve = dureeEnMinutes(dureeEpreuve);
      if (depuisEpreuve !== null) setMinutes(String(depuisEpreuve));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [panneauOuvert]);

  const stopCount = useCallback(() => {
    if (intervalRef.current !== null) {
      window.clearInterval(intervalRef.current);
      intervalRef.current = null;
    }
  }, []);

  useEffect(() => stopCount, [stopCount]);

  // Fin du chrono : sonnerie répétée si elle est activée (le contexte audio a été préparé au clic sur Démarrer).
  useEffect(() => {
    if (expire && son) {
      setSonne(true);
      demarrerSonnerie(() => setSonne(false)); // arrêt automatique au bout d'une minute
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [expire]);

  // Quitter la page (ou démonter le chrono) coupe la sonnerie : jamais de son orphelin.
  useEffect(() => () => arreterSonnerie(), []);

  function arreterSon() {
    arreterSonnerie();
    setSonne(false);
  }

  function basculerSon() {
    const suivant = !son;
    setSon(suivant);
    ecrireSon(suivant);
    if (!suivant) arreterSon();
    if (suivant) {
      preparerAudio(); // geste utilisateur : débloque l'audio et confirme que le son fonctionne
      sonnerie();
    }
  }

  function demarrer() {
    preparerAudio(); // l'autoplay exige un geste : on prépare l'audio dès le clic sur Démarrer
    const m = Number(minutes);
    if (!Number.isFinite(m) || m <= 0) {
      showToast(t("chrono.saisis_un_temps_en_minutes"), "error");
      return;
    }
    stopCount();
    // Démarrage à NEUF (restant === null) : partir de la durée saisie.
    // REPRISE après pause : garder le `restant` courant — la version
    // précédente réinitialisait toujours le compte depuis le début, le
    // bouton « Reprendre » repartant à la durée initiale.
    if (restant === null) {
      setRestant(Math.round(m * 60));
    }
    setTourne(true);
    setExpire(false);
    intervalRef.current = window.setInterval(() => {
      setRestant((sec) => {
        if (sec === null || sec <= 1) {
          if (sec !== null) setExpire(true);
          setTourne(false);
          stopCount();
          return 0;
        }
        return sec - 1;
      });
    }, 1000);
  }

  useEffect(() => {
    if (expire) {
      const t = window.setTimeout(() => setExpire(false), 6000);
      return () => window.clearTimeout(t);
    }
  }, [expire]);

  function relancer() {
    arreterSon();
    stopCount();
    setTourne(false);
    setRestant(null);
    setExpire(false);
    setMinutes("");
  }

  function fermer() {
    arreterSon();
    setPanneauOuvert(false);
    stopCount();
    setTourne(false);
  }

  const minutesTotal = minutes === "" ? 0 : Number(minutes);
  const valide = Number.isFinite(minutesTotal) && minutesTotal > 0;

  return (
    <div className="relative shrink-0">
      <button
        type="button"
        onClick={() => {
          if (sonne) return arreterSon(); // pendant la sonnerie, la pastille du chrono sert d'abord à la couper
          setPanneauOuvert((o) => !o);
          if (tourne && restant !== null) setExpire(false);
        }}
        title={sonne ? t("chrono.stop_sound") : restant !== null ? t("chrono.remaining_title", { e: formaterDurée(restant) }) : t("chrono.chronometre_de_traitement")}
        aria-label={sonne ? t("chrono.stop_sound_aria") : restant !== null ? t("chrono.chronometre_temps_restant_e", { e: formaterDurée(restant) }) : undefined}
        aria-expanded={panneauOuvert}
        aria-haspopup="dialog"
        className={`flex min-h-[44px] items-center gap-1.5 rounded-full px-3 text-sm transition-colors ${
          restant !== null
            ? expire || sonne
              ? `bg-correction-soft text-correction ring-2 ring-correction ${sonne ? "animate-pulse" : ""}`
              : "bg-ink text-paper"
            : "border border-ink-soft/20 text-ink-soft hover:border-highlight/50 hover:bg-highlight-soft/40"
        }`}
      >
        <Timer size={15} strokeWidth={1.75} aria-hidden="true" />
        {sonne ? t("chrono.stop_short") : restant !== null ? formaterDurée(restant) : t("chrono.short")}
      </button>

      {panneauOuvert && (
        <div
          role="dialog"
          aria-label={t("chrono.chronometre_de_traitement")}
          className="absolute right-0 z-30 mt-2 w-64 rounded-lg border border-ink-soft/15 bg-paper-raised p-4 shadow-lg"
        >
          <div className="flex items-start justify-between gap-2">
            <p className="font-serif-brand text-sm">{t("chrono.chronometre")}</p>
            <button
              type="button"
              onClick={basculerSon}
              aria-pressed={son}
              aria-label={t("chrono.sound")}
              title={son ? t("chrono.sound_on") : t("chrono.sound_off")}
              className="ml-auto rounded p-1 text-slate hover:bg-highlight-soft/40 hover:text-ink"
            >
              {son ? <Volume2 size={14} strokeWidth={1.75} aria-hidden="true" /> : <VolumeX size={14} strokeWidth={1.75} aria-hidden="true" />}
            </button>
            <button
              type="button"
              onClick={fermer}
              aria-label={t("chrono.fermer_le_chronometre")}
              className="rounded p-1 text-slate hover:bg-highlight-soft/40 hover:text-ink"
            >
              <X size={14} strokeWidth={1.75} aria-hidden="true" />
            </button>
          </div>

          {restant === null ? (
            <>
              <label htmlFor="chrono-minutes" className="mt-3 block font-mono-tag text-[10px] text-ink-soft">
                {t("chrono.temps_pour_traiter_ce_sujet")}
              </label>
              <div className="mt-1 flex gap-2">
                <input
                  id="chrono-minutes"
                  type="number"
                  min={1}
                  max={24 * 60}
                  value={minutes}
                  onChange={(e) => setMinutes(e.target.value)}
                  placeholder={t("chrono.ex_180")}
                  className="min-h-[44px] w-full rounded-[2px] border border-ink-soft/25 bg-paper px-3 text-sm"
                />
                <button
                  type="button"
                  onClick={demarrer}
                  disabled={!valide}
                  title={t("chrono.lancer_le_compte_a_rebours")}
                  aria-label={t("chrono.lancer_le_compte_a_rebours")}
                  className="flex min-h-[44px] items-center gap-1.5 rounded-full bg-ink px-4 text-sm font-medium text-paper hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-40"
                >
                  <Play size={14} strokeWidth={1.75} aria-hidden="true" />
                  {t("chrono.demarrer")}
                </button>
              </div>
              <p className="mt-2 font-mono-tag text-[10px] text-slate">
                {t("chrono.a_zero_le_chrono_passe")}
              </p>
            </>
          ) : (
            <>
              <p
                role="status"
                aria-live="polite"
                className={`mt-3 text-center font-mono-tag text-3xl tracking-tight ${
                  expire ? "animate-pulse text-correction" : "text-ink"
                }`}
              >
                {formaterDurée(restant)}
              </p>
              {expire && <p className="mt-1 text-center text-sm text-correction">{t("chrono.temps_ecoule")}</p>}
              {sonne && (
                <div className="mt-2 flex flex-col items-center gap-1">
                  <button
                    type="button"
                    onClick={arreterSon}
                    className="flex min-h-[44px] items-center gap-1.5 rounded-full bg-correction px-4 text-sm font-medium text-paper hover:opacity-90"
                  >
                    <VolumeX size={14} strokeWidth={1.75} aria-hidden="true" />
                    {t("chrono.stop_sound")}
                  </button>
                  <p className="font-mono-tag text-[10px] text-slate">{t("chrono.sound_auto_stop")}</p>
                </div>
              )}
              <div className="mt-3 flex justify-center gap-2">
                {tourne ? (
                  <button
                    type="button"
                    onClick={() => {
                      stopCount();
                      setTourne(false);
                    }}
                    className="flex min-h-[44px] items-center gap-1.5 rounded-full border border-ink-soft/25 px-4 text-sm text-ink hover:bg-highlight-soft/40"
                  >
                    <Pause size={14} strokeWidth={1.75} aria-hidden="true" />
                    {t("chrono.pause")}
                  </button>
                ) : (
                  <button
                    type="button"
                    onClick={demarrer}
                    disabled={restant <= 0}
                    className="flex min-h-[44px] items-center gap-1.5 rounded-full bg-ink px-4 text-sm font-medium text-paper hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-40"
                  >
                    <Play size={14} strokeWidth={1.75} aria-hidden="true" />
                    {t("chrono.reprendre")}
                  </button>
                )}
                <button
                  type="button"
                  onClick={relancer}
                  className="flex min-h-[44px] items-center gap-1.5 rounded-full border border-ink-soft/25 px-4 text-sm text-ink hover:bg-highlight-soft/40"
                >
                  <RotateCcw size={14} strokeWidth={1.75} aria-hidden="true" />
                  {t("chrono.reinitialiser")}
                </button>
              </div>
            </>
          )}
        </div>
      )}
    </div>
  );
}