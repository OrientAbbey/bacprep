import { Sparkles, Undo2 } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { fr } from "../i18n/fr";
import { useT } from "../i18n/I18nProvider";
import { genererExercices, verifierFormules, type ControleAtelier, type DemandeAtelier, type EvenementAtelier } from "../lib/atelier";
import { useModalFocus } from "../lib/useModalFocus";
import { MarkdownContent } from "./MarkdownContent";
import { Spinner } from "./Spinner";

type Phase = "saisie" | "encours" | "resultat" | "erreur";
type Etape = Extract<EvenementAtelier, { type: "etape" }>;
type Resultat = Extract<EvenementAtelier, { type: "resultat" }>;

/**
 * Atelier d'exercices : génère un BROUILLON de sujet + corrigé (voir docs/GENERATION_EXERCICES_GRATUITE.md). Rien n'est enregistré ni publié ici :
 * « Insérer dans l'éditeur » écrit dans le formulaire (annulable) et l'épreuve ne change que par « Enregistrer ». Refusé pour une épreuve publiée.
 */
export function AtelierExercicesModal({
  meta,
  epreuveId,
  publiee,
  onInserer,
  onAnnuler,
  onClose,
}: {
  meta: DemandeAtelier["meta"];
  epreuveId?: string;
  publiee: boolean;
  /** Écrit dans l'éditeur ; rend l'identifiant d'annulation, ou null si rien n'a changé. */
  onInserer: (sujet: string, corrige: string) => string | null;
  onAnnuler: (id: string) => "ok" | "modifie" | "inconnu";
  onClose: () => void;
}) {
  const t = useT();
  const abort = useRef<AbortController | null>(null);
  const fermer = () => {
    abort.current?.abort();
    onClose();
  };
  const dialogRef = useModalFocus<HTMLDivElement>({ open: true, onClose: fermer });
  const [theme, setTheme] = useState("");
  const [nb, setNb] = useState(3);
  const [consignes, setConsignes] = useState("");
  const [phase, setPhase] = useState<Phase>("saisie");
  const [etape, setEtape] = useState<Etape | null>(null);
  const [resultat, setResultat] = useState<Resultat | null>(null);
  const [erreur, setErreur] = useState<string | null>(null);
  const [vue, setVue] = useState<"sujet" | "corrige">("sujet");
  const [idInsertion, setIdInsertion] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  useEffect(() => () => abort.current?.abort(), []);

  // Contrôles du serveur + contrôle strict des formules par KaTeX (disponible seulement ici, dans le navigateur).
  const controles = useMemo<ControleAtelier[]>(
    () => (resultat ? [...resultat.controles, ...verifierFormules(resultat.sujet, "sujet"), ...verifierFormules(resultat.corrige, "corrige")] : []),
    [resultat]
  );

  function libelleEtape(e: Etape): string {
    return t(`atelier.etape_${e.code}` as never, { k: e.k ?? "" });
  }

  function libelleControle(c: ControleAtelier): string {
    const p: Record<string, string> = Object.fromEntries(Object.entries(c.params).map(([k, v]) => [k, Array.isArray(v) ? v.join(", ") : String(v)]));
    if (c.code === "formule_invalide") p.ou = t(p.ou === "corrige" ? "atelier.ou_corrige" : "atelier.ou_sujet");
    const cle = `atelier.ctrl.${c.code}`;
    return cle in fr ? t(cle as never, p) : c.code;
  }

  async function lancer() {
    abort.current?.abort();
    const ctl = new AbortController();
    abort.current = ctl;
    setPhase("encours");
    setErreur(null);
    setResultat(null);
    setIdInsertion(null);
    setMessage(null);
    setEtape(null);
    let termine = false;
    try {
      await genererExercices(
        { theme: theme.trim(), nb_exercices: nb, consignes: consignes.trim(), epreuve_id: epreuveId, meta },
        (e) => {
          if (ctl.signal.aborted) return;
          if (e.type === "etape") setEtape(e);
          else if (e.type === "resultat") {
            termine = true;
            setResultat(e);
            setVue("sujet");
            setPhase("resultat");
          } else {
            termine = true;
            setErreur(t(e.code === "indisponible" ? "atelier.err_indisponible" : "atelier.err_interne", { etape: e.etape }));
            setPhase("erreur");
          }
        },
        ctl.signal
      );
      if (!termine && !ctl.signal.aborted) {
        setErreur(t("atelier.err_reseau"));
        setPhase("erreur");
      }
    } catch (err) {
      if (ctl.signal.aborted) return;
      const { status, detail } = err as { status?: number; detail?: unknown };
      const texte = typeof detail === "string" ? detail : typeof (detail as { detail?: unknown })?.detail === "string" ? ((detail as { detail: string }).detail) : "";
      setErreur(status ? t("atelier.err_http", { detail: texte || String(status) }) : t("atelier.err_reseau"));
      setPhase("erreur");
    }
  }

  function arreter() {
    abort.current?.abort();
    setPhase("saisie");
    setEtape(null);
  }

  function inserer() {
    if (!resultat) return;
    setIdInsertion(onInserer(resultat.sujet, resultat.corrige));
    setMessage(t("atelier.insere"));
  }

  function annuler() {
    if (!idInsertion) return;
    const r = onAnnuler(idInsertion);
    if (r === "modifie") setMessage(t("atelier.annulation_impossible"));
    else {
      setIdInsertion(null);
      setMessage(t("atelier.annulee"));
    }
  }

  const champ = "mt-1 w-full rounded-[2px] border border-ink-soft/25 bg-paper p-3 text-sm";
  const etiquette = "mt-3 block font-mono-tag text-[10px] text-ink-soft";
  const bouton = "flex min-h-[44px] items-center gap-2 rounded-full px-4 text-sm font-medium disabled:opacity-60";
  const enCours = phase === "encours";
  const aErreurs = controles.some((c) => c.niveau === "erreur");

  return (
    <div className="fixed inset-0 z-[60] flex items-center justify-center bg-ink/50 p-4 backdrop-blur-sm" onClick={fermer}>
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="atelier-titre"
        tabIndex={-1}
        onClick={(e) => e.stopPropagation()}
        className="max-h-[92vh] w-full max-w-2xl overflow-y-auto rounded-lg border border-ink-soft/15 bg-paper-raised p-5 shadow-xl"
      >
        <h2 id="atelier-titre" className="font-serif-brand text-lg">
          {t("atelier.titre")}
        </h2>
        <p className="mt-2 text-sm text-ink-soft">{t("atelier.intro")}</p>
        <p className="mt-2 rounded border border-correction/40 p-2 text-sm text-correction">{t("atelier.avertissement_ia")}</p>
        {publiee && <p className="mt-2 rounded border border-ink-soft/30 p-2 text-sm">{t("atelier.publiee")}</p>}

        <label htmlFor="atelier-theme" className={etiquette}>
          {t("atelier.theme")}
        </label>
        <input id="atelier-theme" value={theme} onChange={(e) => setTheme(e.target.value)} maxLength={300} placeholder={t("atelier.theme_exemple")} disabled={enCours} className={champ} />

        <label htmlFor="atelier-nb" className={etiquette}>
          {t("atelier.nb")}
        </label>
        <select id="atelier-nb" value={nb} onChange={(e) => setNb(Number(e.target.value))} disabled={enCours} className={champ}>
          {[1, 2, 3, 4, 5].map((n) => (
            <option key={n} value={n}>
              {n}
            </option>
          ))}
        </select>

        <label htmlFor="atelier-consignes" className={etiquette}>
          {t("atelier.consignes")}
        </label>
        <textarea id="atelier-consignes" value={consignes} onChange={(e) => setConsignes(e.target.value)} maxLength={500} rows={2} placeholder={t("atelier.consignes_exemple")} disabled={enCours} className={champ} />

        <div className="mt-4 flex flex-wrap items-center gap-2">
          {enCours ? (
            <button type="button" onClick={arreter} className={`${bouton} border border-ink-soft/25`}>
              {t("atelier.arreter")}
            </button>
          ) : (
            <button type="button" onClick={lancer} disabled={publiee || theme.trim().length < 3} className={`${bouton} bg-ink text-paper`}>
              <Sparkles size={16} strokeWidth={1.75} aria-hidden="true" />
              {t("atelier.generer")}
            </button>
          )}
          <button type="button" onClick={fermer} className={`${bouton} border border-ink-soft/25`}>
            {t("atelier.fermer")}
          </button>
        </div>

        <div role="status" aria-live="polite" className="mt-3 text-sm">
          {enCours && etape && (
            <p className="flex items-center gap-2">
              <Spinner />
              {t("atelier.progression", { n: etape.n, total: etape.total, libelle: libelleEtape(etape) })}
            </p>
          )}
        </div>
        {phase === "erreur" && erreur && (
          <p role="alert" className="mt-2 rounded border border-correction/40 p-2 text-sm text-correction">
            {erreur}
          </p>
        )}

        {phase === "resultat" && resultat && (
          <section className="mt-4 border-t border-ink-soft/10 pt-4" aria-labelledby="atelier-resultat">
            <h3 id="atelier-resultat" className="font-serif-brand text-base">
              {t("atelier.resultat")}
            </h3>

            <h4 className="mt-3 font-mono-tag text-[10px] text-ink-soft">{t("atelier.controles")}</h4>
            {controles.length === 0 ? (
              <p className="mt-1 text-sm">{t("atelier.controles_ok")}</p>
            ) : (
              <ul className="mt-1 space-y-1 text-sm">
                {controles.map((c, i) => (
                  <li key={`${c.code}-${i}`} className="flex gap-2">
                    <span className={`shrink-0 font-medium ${c.niveau === "erreur" ? "text-correction" : "text-ink"}`}>
                      {t(c.niveau === "erreur" ? "atelier.niveau_erreur" : "atelier.niveau_avertissement")} :
                    </span>
                    <span>{libelleControle(c)}</span>
                  </li>
                ))}
              </ul>
            )}

            <div className="mt-4 flex gap-2" role="group" aria-label={t("atelier.resultat")}>
              {(["sujet", "corrige"] as const).map((v) => (
                <button
                  key={v}
                  type="button"
                  aria-pressed={vue === v}
                  onClick={() => setVue(v)}
                  className={`min-h-[44px] rounded-full border px-4 text-sm ${vue === v ? "border-ink bg-ink text-paper" : "border-ink-soft/25"}`}
                >
                  {t(v === "sujet" ? "atelier.vue_sujet" : "atelier.vue_corrige")}
                </button>
              ))}
            </div>
            <div
              role="region"
              tabIndex={0}
              aria-label={t(vue === "sujet" ? "atelier.vue_sujet" : "atelier.vue_corrige")}
              className="prose-exam mt-2 max-h-72 overflow-y-auto rounded border border-ink-soft/15 bg-paper p-3 text-sm"
            >
              <MarkdownContent content={vue === "sujet" ? resultat.sujet : resultat.corrige} variant="epreuve" />
            </div>

            <p className="mt-3 text-xs text-ink-soft">{t("atelier.inserer_aide")}</p>
            <div className="mt-2 flex flex-wrap items-center gap-2">
              <button type="button" onClick={inserer} disabled={idInsertion !== null} className={`${bouton} bg-ink text-paper ${aErreurs ? "ring-2 ring-correction/60" : ""}`}>
                {t("atelier.inserer")}
              </button>
              {idInsertion !== null && (
                <button type="button" onClick={annuler} className={`${bouton} border border-ink-soft/25`}>
                  <Undo2 size={16} strokeWidth={1.75} aria-hidden="true" />
                  {t("atelier.annuler_insertion")}
                </button>
              )}
            </div>
            <p role="status" aria-live="polite" className="mt-2 text-sm">
              {message}
            </p>
          </section>
        )}
      </div>
    </div>
  );
}
