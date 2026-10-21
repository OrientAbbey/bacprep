import { useState } from "react";
import { Flag } from "lucide-react";
import { Link } from "react-router-dom";
import { api } from "../../api/client";
import { Signalement } from "../../api/types";
import { useToast } from "../../components/Toast";
import { motifLabel } from "../../lib/motifs";
import { classeLabel } from "../../lib/referentiel";
import { formatRelativeTime } from "../../lib/time";
import { authHeaders } from "./shared";
import { BarreFiltres, FiltreSelect, ListeSqueleton, PiedListe, useListePaginee, ZoneDefilante } from "./listes";
import { useT } from "../../i18n/I18nProvider";

/** Signalements d'épreuves : liste avec auteur, motif, message, et action
 *  « marquer résolu ». */
export function SignalementsPanel({ token }: { token: string }) {
  const t = useT();
  const { showToast } = useToast();
  const [q, setQ] = useState("");
  const [statut, setStatut] = useState("ouvert"); // la file à traiter d'abord
  const liste = useListePaginee<Signalement>({
    chemin: "/api/admin/signalements",
    params: { q: q.trim(), statut: statut === "tous" ? undefined : statut },
    token,
  });

  async function resoudre(id: string) {
    try {
      await api.post(`/api/admin/signalements/${id}/resoudre`, undefined, authHeaders(token));
      showToast(t("adm_reports.signalement_marque_resolu"), "success");
      void liste.recharger();
    } catch {
      showToast(t("adm_reports.echec_de_la_mise_a"), "error");
    }
  }

  const filtre = q.trim() !== "" || statut !== "ouvert";
  const signalements = liste.items;

  return (
    <div className="space-y-3">
      <h2 className="sr-only">{t("adm_reports.signalements")}</h2>
      <BarreFiltres
        q={q}
        onQ={setQ}
        etiquette={t("adm_reports.search")}
        resume={signalements ? t("adm_list.shown", { n: signalements.length }) : undefined}
      >
        <FiltreSelect
          etiquette={t("adm_reports.f_status")}
          valeur={statut}
          onChange={setStatut}
          options={[
            { value: "ouvert", label: t("adm_reports.open") },
            { value: "resolu", label: t("adm_reports.resolved") },
            { value: "tous", label: t("catalogue.all") },
          ]}
        />
      </BarreFiltres>

      {liste.erreur && (
        <div role="alert" className="rounded-lg border border-correction/30 bg-correction-soft p-5 text-sm text-correction">
          <p>{t("adm_reports.les_signalements_n_ont_pas")}</p>
          <button type="button" onClick={() => void liste.recharger()} className="mt-2 underline">
            {t("common.retry")}
          </button>
        </div>
      )}
      {!signalements && !liste.erreur && <ListeSqueleton />}
      {signalements && signalements.length === 0 && (
        <div className="rounded-lg border border-ink-soft/15 bg-paper-raised p-5 text-sm text-slate">
          {filtre ? t("adm_list.none_filtered") : t("adm_reports.aucun_signalement_rien_a_traiter")}
        </div>
      )}
      {signalements && signalements.length > 0 && (
        <ZoneDefilante etiquette={t("adm_reports.signalements")}>
          {signalements.map((s) => (
            <div
              key={s.id}
              className={`rounded-lg border bg-paper-raised p-4 ${
                s.statut === "ouvert" ? "border-correction/30" : "border-ink-soft/15 opacity-70"
              }`}
            >
              <div className="flex flex-wrap items-center gap-2">
                <Flag size={15} strokeWidth={1.75} aria-hidden="true" className={s.statut === "ouvert" ? "text-correction" : "text-slate"} />
                <p className="font-medium">
                  {motifLabel(s.motif, t)} — {s.matiere} {s.annee} ({classeLabel(s.classe)})
                </p>
                <span
                  className={`ml-auto rounded-full px-2.5 py-0.5 font-mono-tag text-[10px] ${
                    s.statut === "ouvert" ? "bg-correction-soft text-correction" : "bg-valide-soft text-valide"
                  }`}
                >
                  {s.statut === "ouvert" ? t("adm_reports.open") : t("adm_reports.resolved")}
                </span>
              </div>
              {s.message && <p className="mt-2 text-sm text-ink-soft">{t("typo.open_quote")}{s.message}{t("typo.close_quote")}</p>}
              <p className="mt-2 font-mono-tag text-[10px] text-slate">
                {s.auteur_email} · {formatRelativeTime(s.created_at)} ·{" "}
                <Link to={`/epreuve/${s.epreuve_id}`} className="underline hover:text-ink">
                  {t("profile.ouvrir_l_epreuve")}
                </Link>
              </p>
              {s.statut === "ouvert" && (
                <button
                  type="button"
                  onClick={() => resoudre(s.id)}
                  className="mt-3 min-h-[44px] rounded-full border border-valide/40 px-4 text-xs font-medium text-valide hover:bg-valide-soft/40"
                >
                  {t("adm_reports.marquer_resolu")}
                </button>
              )}
            </div>
          ))}
          <PiedListe aSuite={liste.aSuite} enCours={liste.enCours} onPlus={() => void liste.chargerPlus()} />
        </ZoneDefilante>
      )}
    </div>
  );
}
