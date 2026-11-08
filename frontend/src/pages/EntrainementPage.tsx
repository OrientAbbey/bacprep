import { ArrowLeft, Check, Link2, RefreshCw } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../api/client";
import { useAuth } from "../auth/AuthProvider";
import { MarkdownContent } from "../components/MarkdownContent";
import { Spinner } from "../components/Spinner";
import { useToast } from "../components/Toast";
import { useI18n, useT } from "../i18n/I18nProvider";
import { copierTexte } from "../lib/clipboard";
import { messageErreur } from "../lib/erreurs";
import {
  type CorrectionVariante,
  type ResumeGabarit,
  type Variante,
  formaterPoints,
  graineAleatoire,
  graineDepuisUrl,
  regrouper,
} from "../lib/entrainement";
import { classeLabel } from "../lib/referentiel";

/** Entraînement : des exercices dont les valeurs changent à chaque fois, avec correction détaillée. `?g=<exercice>&graine=<n>` : la graine est dans l'adresse,
 *  donc la même adresse ramène exactement la même variante (partage, signalement). Aucun exercice n'apparaît ici sans avoir été validé par un enseignant. */
export function EntrainementPage() {
  const [params] = useSearchParams();
  const id = params.get("g");
  return id ? <Exercice key={id} id={id} /> : <Liste />;
}

function Liste() {
  const t = useT();
  const [liste, setListe] = useState<ResumeGabarit[] | null>(null);
  const [erreur, setErreur] = useState(false);
  const [essai, setEssai] = useState(0);

  useEffect(() => {
    const ctl = new AbortController();
    setListe(null);
    setErreur(false);
    api
      .get<ResumeGabarit[]>("/api/entrainement/gabarits", undefined, ctl.signal)
      .then(setListe)
      .catch(() => {
        if (!ctl.signal.aborted) setErreur(true);
      });
    return () => ctl.abort();
  }, [essai]);

  return (
    <section className="mx-auto max-w-3xl space-y-6">
      <header>
        <h1 className="font-serif-brand text-2xl">{t("train.titre")}</h1>
        <p className="mt-2 text-sm text-ink-soft">{t("train.intro")}</p>
      </header>

      {erreur && (
        <div role="alert" className="rounded-lg border border-correction/30 bg-correction-soft p-5 text-sm text-correction">
          <p>{t("train.erreur_liste")}</p>
          <button type="button" onClick={() => setEssai((n) => n + 1)} className="mt-2 min-h-[44px] underline">
            {t("train.reessayer")}
          </button>
        </div>
      )}
      {!liste && !erreur && (
        <p role="status" className="flex items-center gap-2 text-sm text-ink-soft">
          <Spinner /> {t("train.chargement")}
        </p>
      )}
      {liste && liste.length === 0 && <p className="rounded-lg border border-ink-soft/15 bg-paper-raised p-5 text-sm">{t("train.vide")}</p>}
      {liste &&
        regrouper(liste).map((m) => (
          <section key={m.matiere} aria-labelledby={`mat-${m.matiere}`} className="space-y-3">
            <h2 id={`mat-${m.matiere}`} className="font-serif-brand text-xl">
              {m.matiere}
            </h2>
            {m.chapitres.map((c) => (
              <div key={c.chapitre} className="space-y-2">
                <h3 className="font-mono-tag text-[11px] text-slate">{c.chapitre}</h3>
                <ul className="space-y-2">
                  {c.exercices.map((ex) => (
                    <li key={ex.id} className="rounded-lg border border-ink-soft/15 bg-paper-raised p-4">
                      <p className="font-medium">{ex.titre}</p>
                      <p className="mt-1 text-xs text-ink-soft">
                        {t("train.difficulte", { n: ex.difficulte })} · {t("train.classes", { liste: ex.classes.map(classeLabel).join(", ") })}
                      </p>
                      <Link
                        to={`/entrainement?g=${encodeURIComponent(ex.id)}`}
                        className="mt-3 inline-flex min-h-[44px] items-center rounded-full bg-ink px-5 text-sm font-medium text-paper"
                      >
                        {t("train.faire")}
                        <span className="sr-only"> : {ex.titre}</span>
                      </Link>
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </section>
        ))}
    </section>
  );
}

function Exercice({ id }: { id: string }) {
  const t = useT();
  const { lang } = useI18n();
  const { user } = useAuth();
  const { showToast } = useToast();
  const [params, setParams] = useSearchParams();
  const graineUrl = params.get("graine");
  const [variante, setVariante] = useState<Variante | null>(null);
  const [erreur, setErreur] = useState(false);
  const [correction, setCorrection] = useState<CorrectionVariante | null>(null);
  const [correctionAffichee, setCorrectionAffichee] = useState(false);
  const [correctionChargement, setCorrectionChargement] = useState(false);
  const [correctionErreur, setCorrectionErreur] = useState(false);
  const [signalerOuvert, setSignalerOuvert] = useState(false);
  const [message, setMessage] = useState("");
  const [envoi, setEnvoi] = useState(false);
  const [signalementEnvoye, setSignalementEnvoye] = useState(false);
  const [erreurSignalement, setErreurSignalement] = useState<string | null>(null);
  const titreRef = useRef<HTMLHeadingElement>(null);
  const derniereGraine = useRef<number | null>(null);
  const [essai, setEssai] = useState(0);

  // Charge la variante de l'adresse ; sans graine valide, le serveur en tire une, qu'on écrit dans l'adresse (sans empiler l'historique).
  useEffect(() => {
    const graine = graineDepuisUrl(graineUrl);
    if (graine !== null && derniereGraine.current === graine) return; // déjà affichée (cas de l'écriture de la graine dans l'adresse)
    const ctl = new AbortController();
    setVariante(null);
    setErreur(false);
    setCorrection(null);
    setCorrectionAffichee(false);
    setCorrectionErreur(false);
    setSignalerOuvert(false);
    setSignalementEnvoye(false);
    setErreurSignalement(null);
    setMessage("");
    const q = graine === null ? "" : `?graine=${graine}`;
    api
      .get<Variante>(`/api/entrainement/gabarits/${encodeURIComponent(id)}${q}`, undefined, ctl.signal)
      .then((v) => {
        derniereGraine.current = v.graine;
        setVariante(v);
        if (graine === null) setParams({ g: id, graine: String(v.graine) }, { replace: true });
      })
      .catch(() => {
        if (!ctl.signal.aborted) setErreur(true);
      });
    return () => ctl.abort();
  }, [id, graineUrl, essai, setParams]);

  // Une nouvelle variante : le titre reprend le focus (lecteurs d'écran et clavier repartent du haut).
  useEffect(() => {
    if (variante) titreRef.current?.focus();
  }, [variante?.graine]); // eslint-disable-line react-hooks/exhaustive-deps

  async function basculerCorrection() {
    if (correctionAffichee) {
      setCorrectionAffichee(false);
      return;
    }
    if (correction || !variante) {
      setCorrectionAffichee(true);
      return;
    }
    setCorrectionChargement(true);
    setCorrectionErreur(false);
    try {
      setCorrection(await api.get<CorrectionVariante>(`/api/entrainement/gabarits/${encodeURIComponent(id)}/correction?graine=${variante.graine}`));
      setCorrectionAffichee(true);
    } catch {
      setCorrectionErreur(true);
    } finally {
      setCorrectionChargement(false);
    }
  }

  async function copierLien() {
    showToast(t((await copierTexte(window.location.href)) ? "train.lien_copie" : "train.lien_echec"), "success");
  }

  async function envoyerSignalement() {
    if (!variante) return;
    setEnvoi(true);
    setErreurSignalement(null);
    try {
      await api.post(`/api/entrainement/gabarits/${encodeURIComponent(id)}/signalements`, { graine: variante.graine, message: message.trim() });
      setSignalementEnvoye(true);
      setSignalerOuvert(false);
    } catch (err) {
      setErreurSignalement(messageErreur(err, t));
    } finally {
      setEnvoi(false);
    }
  }

  const bouton = "inline-flex min-h-[44px] items-center gap-2 rounded-full border border-ink-soft/25 px-4 text-sm font-medium hover:bg-highlight-soft disabled:opacity-60";

  if (erreur) {
    return (
      <section className="mx-auto max-w-2xl space-y-3">
        <Link to="/entrainement" className="inline-flex min-h-[44px] items-center gap-1 text-sm underline">
          <ArrowLeft size={16} aria-hidden="true" /> {t("train.retour")}
        </Link>
        <div role="alert" className="rounded-lg border border-correction/30 bg-correction-soft p-5 text-sm text-correction">
          <p>{t("train.erreur_exercice")}</p>
          <button type="button" onClick={() => setEssai((n) => n + 1)} className="mt-2 min-h-[44px] underline">
            {t("train.reessayer")}
          </button>
        </div>
      </section>
    );
  }
  if (!variante) {
    return (
      <p role="status" className="mx-auto flex max-w-2xl items-center gap-2 text-sm text-ink-soft">
        <Spinner /> {t("train.chargement")}
      </p>
    );
  }

  return (
    <article className="mx-auto max-w-2xl space-y-5">
      <Link to="/entrainement" className="inline-flex min-h-[44px] items-center gap-1 text-sm underline">
        <ArrowLeft size={16} aria-hidden="true" /> {t("train.retour")}
      </Link>
      <header>
        <h1 ref={titreRef} tabIndex={-1} className="font-serif-brand text-2xl outline-none">
          {variante.titre}
        </h1>
        <p className="mt-1 font-mono-tag text-[10px] text-slate">
          {t("train.graine", { graine: variante.graine })} · {t("train.total", { n: formaterPoints(variante.total_points, lang) })}
        </p>
      </header>

      <div className="prose-exam rounded-lg border border-ink-soft/15 bg-paper-raised p-4">
        <MarkdownContent content={variante.enonce} variant="epreuve" />
      </div>

      <ol className="space-y-4">
        {variante.questions.map((q, i) => (
          <li key={i} className="rounded-lg border border-ink-soft/15 bg-paper-raised p-4">
            <h2 className="font-mono-tag text-[11px] text-slate">
              {t("train.question", { n: i + 1 })} · {t("train.points", { n: formaterPoints(q.points, lang) })}
            </h2>
            <div className="prose-exam mt-1">
              <MarkdownContent content={q.enonce} variant="epreuve" />
            </div>
            {correctionAffichee && correction?.corrections[i] && (
              <div className="mt-3 space-y-2 border-t border-ink-soft/10 pt-3">
                <h3 className="font-mono-tag text-[10px] text-valide">{t("train.reponse")}</h3>
                <div className="prose-exam">
                  <MarkdownContent content={correction.corrections[i].reponse} variant="epreuve" />
                </div>
                <h3 className="font-mono-tag text-[10px] text-slate">{t("train.methode")}</h3>
                <div className="prose-exam">
                  <MarkdownContent content={correction.corrections[i].etapes} variant="epreuve" />
                </div>
              </div>
            )}
          </li>
        ))}
      </ol>

      <div className="flex flex-wrap gap-2">
        <button type="button" onClick={() => void basculerCorrection()} aria-pressed={correctionAffichee} disabled={correctionChargement} className={`${bouton} bg-ink text-paper hover:bg-ink`}>
          {correctionChargement ? <Spinner /> : <Check size={16} strokeWidth={1.75} aria-hidden="true" />}
          {t(correctionAffichee ? "train.masquer" : "train.correction")}
        </button>
        <button type="button" onClick={() => setParams({ g: id, graine: String(graineAleatoire()) })} className={bouton}>
          <RefreshCw size={16} strokeWidth={1.75} aria-hidden="true" />
          {t("train.autre")}
        </button>
        <button type="button" onClick={() => void copierLien()} className={bouton}>
          <Link2 size={16} strokeWidth={1.75} aria-hidden="true" />
          {t("train.lien")}
        </button>
        <button type="button" onClick={() => setSignalerOuvert((o) => !o)} aria-expanded={signalerOuvert} className={bouton}>
          {t("train.signaler")}
        </button>
      </div>
      <p role="status" aria-live="polite" className="text-sm">
        {correctionChargement ? t("train.correction_chargement") : ""}
      </p>
      {correctionErreur && (
        <p role="alert" className="text-sm text-correction">
          {t("train.correction_erreur")}
        </p>
      )}
      {signalementEnvoye && (
        <p role="status" className="rounded-lg border border-valide/40 bg-valide-soft p-3 text-sm text-valide">
          {t("train.signaler_ok")}
        </p>
      )}

      {signalerOuvert &&
        (user ? (
          <form
            className="space-y-2 rounded-lg border border-ink-soft/15 bg-paper-raised p-4"
            onSubmit={(e) => {
              e.preventDefault();
              void envoyerSignalement();
            }}
          >
            <h2 className="font-serif-brand text-base">{t("train.signaler_titre")}</h2>
            <label htmlFor="signalement-message" className="block text-sm">
              {t("train.signaler_message")}
            </label>
            <textarea
              id="signalement-message"
              value={message}
              onChange={(e) => setMessage(e.target.value)}
              maxLength={1000}
              rows={3}
              className="w-full rounded-[2px] border border-ink-soft/25 bg-paper p-3 text-sm"
            />
            {erreurSignalement && (
              <p role="alert" className="text-sm text-correction">
                {erreurSignalement}
              </p>
            )}
            <div className="flex gap-2">
              <button type="submit" disabled={envoi} className={`${bouton} bg-ink text-paper hover:bg-ink`}>
                {envoi && <Spinner />}
                {t("train.signaler_envoyer")}
              </button>
              <button type="button" onClick={() => setSignalerOuvert(false)} className={bouton}>
                {t("train.signaler_annuler")}
              </button>
            </div>
          </form>
        ) : (
          <p className="rounded-lg border border-ink-soft/15 bg-paper-raised p-4 text-sm">
            {t("train.signaler_connexion")}{" "}
            <Link to="/connexion" className="underline">
              {t("train.se_connecter")}
            </Link>
          </p>
        ))}
    </article>
  );
}
