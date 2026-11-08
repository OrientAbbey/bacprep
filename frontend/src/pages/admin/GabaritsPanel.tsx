import { AlertTriangle, Check, Clock } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { api } from "../../api/client";
import { MarkdownContent } from "../../components/MarkdownContent";
import { Spinner } from "../../components/Spinner";
import { useToast } from "../../components/Toast";
import { useI18n, useT } from "../../i18n/I18nProvider";
import { messageErreur } from "../../lib/erreurs";
import {
  type ApercuVariante,
  type LigneGabarit,
  type SignalementGabarit,
  type StatutGabarit,
  formaterPoints,
  graineAleatoire,
} from "../../lib/entrainement";
import { classeLabel } from "../../lib/referentiel";
import { formatRelativeTime } from "../../lib/time";
import { authHeaders } from "./shared";

/** Exercices types (gabarits paramétrés de la page Entraînement) : l'enseignant relit des variantes AVEC correction, regarde le contrôle automatique, puis valide ;
 *  seul ce geste rend un exercice visible des élèves. Traite aussi les signalements des élèves (variante exacte retrouvée par sa graine). */
export function GabaritsPanel({ token }: { token: string }) {
  const t = useT();
  const { lang } = useI18n();
  const { showToast } = useToast();
  const [lignes, setLignes] = useState<LigneGabarit[] | null>(null);
  const [invalides, setInvalides] = useState<Record<string, string>>({});
  const [signalements, setSignalements] = useState<SignalementGabarit[]>([]);
  const [erreur, setErreur] = useState(false);
  const [apercu, setApercu] = useState<{ id: string; variante: ApercuVariante | null; erreur: boolean } | null>(null);
  const [occupe, setOccupe] = useState<string | null>(null);

  const charger = useCallback(async () => {
    try {
      const [liste, sig] = await Promise.all([
        api.get<{ gabarits: LigneGabarit[]; fichiers_invalides: Record<string, string> }>("/api/admin/gabarits", authHeaders(token)),
        api.get<SignalementGabarit[]>("/api/admin/gabarits/signalements", authHeaders(token)),
      ]);
      setLignes(liste.gabarits);
      setInvalides(liste.fichiers_invalides);
      setSignalements(sig);
      setErreur(false);
    } catch {
      setErreur(true);
    }
  }, [token]);

  useEffect(() => {
    void charger();
  }, [charger]);

  async function voir(id: string, graine: number = graineAleatoire()) {
    setApercu({ id, variante: null, erreur: false });
    try {
      const variante = await api.get<ApercuVariante>(`/api/admin/gabarits/${encodeURIComponent(id)}/apercu?graine=${graine}`, authHeaders(token));
      setApercu({ id, variante, erreur: false });
    } catch {
      setApercu({ id, variante: null, erreur: true });
    }
  }

  async function agir(id: string, action: "valider" | "retirer") {
    setOccupe(id);
    try {
      if (action === "valider") await api.post(`/api/admin/gabarits/${encodeURIComponent(id)}/validation`, undefined, authHeaders(token));
      else await api.del(`/api/admin/gabarits/${encodeURIComponent(id)}/validation`, authHeaders(token));
      showToast(t(action === "valider" ? "adm_gab.valide_ok" : "adm_gab.retire_ok"), "success");
      await charger();
    } catch (err) {
      showToast(messageErreur(err, t), "error");
    } finally {
      setOccupe(null);
    }
  }

  async function resoudre(id: string) {
    try {
      await api.post(`/api/admin/gabarits/signalements/${id}/resoudre`, undefined, authHeaders(token));
      showToast(t("adm_gab.resolu_ok"), "success");
      await charger();
    } catch (err) {
      showToast(messageErreur(err, t), "error");
    }
  }

  const bouton = "inline-flex min-h-[44px] items-center gap-2 rounded-full border border-ink-soft/25 px-4 text-sm font-medium hover:bg-highlight-soft disabled:opacity-60";
  const Statut = ({ s }: { s: StatutGabarit }) => {
    const [Icone, cle, classes] =
      s === "valide"
        ? [Check, "adm_gab.statut_valide", "bg-valide-soft text-valide"]
        : s === "modifie"
          ? [AlertTriangle, "adm_gab.statut_modifie", "bg-correction-soft text-correction"]
          : [Clock, "adm_gab.statut_a_valider", "bg-highlight-soft text-ink"];
    return (
      <span className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 font-mono-tag text-[10px] ${classes}`}>
        <Icone size={12} strokeWidth={2} aria-hidden="true" />
        {t(cle as never)}
      </span>
    );
  };

  return (
    <div className="space-y-4">
      <div>
        <h2 className="font-serif-brand text-lg">{t("adm_gab.titre")}</h2>
        <p className="mt-1 text-sm text-ink-soft">{t("adm_gab.intro")}</p>
      </div>

      {erreur && (
        <div role="alert" className="rounded-lg border border-correction/30 bg-correction-soft p-5 text-sm text-correction">
          <p>{t("adm_gab.erreur")}</p>
          <button type="button" onClick={() => void charger()} className="mt-2 min-h-[44px] underline">
            {t("common.retry")}
          </button>
        </div>
      )}
      {!lignes && !erreur && (
        <p role="status" className="flex items-center gap-2 text-sm text-ink-soft">
          <Spinner /> {t("adm_gab.chargement")}
        </p>
      )}
      {Object.keys(invalides).length > 0 && (
        <p role="alert" className="rounded-lg border border-correction/30 p-3 text-sm text-correction">
          {t("adm_gab.invalides", { liste: Object.entries(invalides).map(([f, m]) => `${f} (${m})`).join(" ; ") })}
        </p>
      )}
      {lignes && lignes.length === 0 && <p className="rounded-lg border border-ink-soft/15 bg-paper-raised p-5 text-sm">{t("adm_gab.vide")}</p>}

      <ul className="space-y-3">
        {lignes?.map((g) => (
          <li key={g.id} className="rounded-lg border border-ink-soft/15 bg-paper-raised p-4">
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="font-medium">{g.titre}</h3>
              <span className="ml-auto">
                <Statut s={g.statut} />
              </span>
            </div>
            <p className="mt-1 text-xs text-ink-soft">
              {g.matiere} · {g.chapitre} · {g.classes.map(classeLabel).join(", ")} · {t("train.difficulte", { n: g.difficulte })} ·{" "}
              {t("train.total", { n: formaterPoints(g.total_points, lang) })}
            </p>
            {g.valide_par && g.statut !== "a_valider" && (
              <p className="mt-1 text-xs text-ink-soft">{t("adm_gab.valide_par", { email: g.valide_par, quand: g.valide_le ? formatRelativeTime(g.valide_le) : "" })}</p>
            )}
            <p className={`mt-2 text-sm ${g.rapport.ok ? "" : "text-correction"}`}>
              {g.rapport.ok
                ? t("adm_gab.rapport_ok", { n: g.rapport.n, distincts: g.rapport.enonces_distincts })
                : t("adm_gab.rapport_ko", { n: g.rapport.n, echecs: g.rapport.echecs, defauts: g.rapport.defauts, exemple: g.rapport.exemple_erreur ?? "" })}
            </p>
            {g.rapport.ok && g.rapport.enonces_distincts < 10 && <p className="text-sm text-correction">{t("adm_gab.peu_de_variete", { distincts: g.rapport.enonces_distincts })}</p>}
            {g.signalements_ouverts > 0 && <p className="mt-1 text-sm text-correction">{t("adm_gab.signalements_ouverts", { n: g.signalements_ouverts })}</p>}

            <div className="mt-3 flex flex-wrap gap-2">
              <button type="button" onClick={() => void voir(g.id)} className={bouton}>
                {t("adm_gab.apercu")}
                <span className="sr-only"> : {g.titre}</span>
              </button>
              {g.statut !== "valide" && (
                <button type="button" onClick={() => void agir(g.id, "valider")} disabled={!g.rapport.ok || occupe === g.id} className={`${bouton} bg-ink text-paper hover:bg-ink`}>
                  {occupe === g.id && <Spinner />}
                  {t(g.statut === "modifie" ? "adm_gab.revalider" : "adm_gab.valider")}
                  <span className="sr-only"> : {g.titre}</span>
                </button>
              )}
              {g.statut !== "a_valider" && (
                <button type="button" onClick={() => void agir(g.id, "retirer")} disabled={occupe === g.id} className={bouton}>
                  {t("adm_gab.retirer")}
                  <span className="sr-only"> : {g.titre}</span>
                </button>
              )}
            </div>

            {apercu?.id === g.id && (
              <div className="mt-4 space-y-3 border-t border-ink-soft/10 pt-3" aria-live="polite">
                {!apercu.variante && !apercu.erreur && (
                  <p role="status" className="flex items-center gap-2 text-sm">
                    <Spinner /> {t("adm_gab.chargement")}
                  </p>
                )}
                {apercu.erreur && (
                  <p role="alert" className="text-sm text-correction">
                    {t("adm_gab.apercu_erreur")}
                  </p>
                )}
                {apercu.variante && <Apercu variante={apercu.variante} lang={lang} />}
                <div className="flex flex-wrap gap-2">
                  <button type="button" onClick={() => void voir(g.id)} className={bouton}>
                    {t("adm_gab.autre_variante")}
                  </button>
                  <button type="button" onClick={() => setApercu(null)} className={bouton}>
                    {t("adm_gab.fermer_apercu")}
                  </button>
                </div>
              </div>
            )}
          </li>
        ))}
      </ul>

      <section aria-labelledby="gab-signalements" className="space-y-2">
        <h2 id="gab-signalements" className="font-serif-brand text-lg">
          {t("adm_gab.signalements_titre")}
        </h2>
        {signalements.length === 0 && <p className="text-sm text-ink-soft">{t("adm_gab.aucun_signalement")}</p>}
        <ul className="space-y-2">
          {signalements.map((s) => (
            <li key={s.id} className="rounded-lg border border-correction/30 bg-paper-raised p-3">
              <p className="font-medium">{t("adm_gab.signalement_ligne", { titre: s.titre, graine: s.graine })}</p>
              <p className="mt-1 text-sm text-ink-soft">{s.message ? `${t("typo.open_quote")}${s.message}${t("typo.close_quote")}` : t("adm_gab.sans_message")}</p>
              <p className="mt-1 font-mono-tag text-[10px] text-slate">
                {s.email} · {formatRelativeTime(s.created_at)}
              </p>
              <div className="mt-2 flex flex-wrap gap-2">
                <button type="button" onClick={() => void voir(s.gabarit_id, s.graine)} className={bouton}>
                  {t("adm_gab.voir_variante")}
                  <span className="sr-only"> : {s.titre}</span>
                </button>
                <button type="button" onClick={() => void resoudre(s.id)} className={bouton}>
                  {t("adm_gab.resoudre")}
                  <span className="sr-only"> : {s.titre}</span>
                </button>
              </div>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}

function Apercu({ variante, lang }: { variante: ApercuVariante; lang: string }) {
  const t = useT();
  return (
    <div className="space-y-3">
      <p className="font-mono-tag text-[10px] text-slate">{t("train.graine", { graine: variante.graine })}</p>
      <div className="prose-exam rounded border border-ink-soft/15 bg-paper p-3 text-sm">
        <MarkdownContent content={variante.enonce} variant="epreuve" />
      </div>
      <ol className="space-y-3">
        {variante.questions.map((q, i) => (
          <li key={i} className="rounded border border-ink-soft/15 bg-paper p-3 text-sm">
            <p className="font-mono-tag text-[10px] text-slate">
              {t("train.question", { n: i + 1 })} · {t("train.points", { n: formaterPoints(q.points, lang) })}
            </p>
            <div className="prose-exam">
              <MarkdownContent content={q.enonce} variant="epreuve" />
            </div>
            <p className="mt-2 font-mono-tag text-[10px] text-valide">{t("train.reponse")}</p>
            <div className="prose-exam">
              <MarkdownContent content={variante.corrections[i].reponse} variant="epreuve" />
            </div>
            <p className="mt-2 font-mono-tag text-[10px] text-slate">{t("train.methode")}</p>
            <div className="prose-exam">
              <MarkdownContent content={variante.corrections[i].etapes} variant="epreuve" />
            </div>
          </li>
        ))}
      </ol>
    </div>
  );
}
