import { tStatic, currentLocale, useT } from "../../i18n/I18nProvider";
import { useState } from "react";
import { ScrollText } from "lucide-react";
import { AdminEvent } from "../../api/types";
import { formatRelativeTime } from "../../lib/time";
import { BarreFiltres, FiltreSelect, ListeSqueleton, PiedListe, useListePaginee, ZoneDefilante } from "./listes";

/** Journal d'audit : chronologie des actions admin (login/logout, CRUD,
 *  imports, signalements résolus…). L'id d'épreuve est CLIQUABLE (ouvre
 *  l'épreuve dans la section Épreuves) et chaque entrée porte son détail
 *  lisible (champs modifiés, fichier supprimé, résumé d'épreuve…). */
export function JournalPanel({
  token,
  onOuvrirEpreuve,
}: {
  token: string;
  onOuvrirEpreuve: (id: string) => void;
}) {
  const t = useT();
  const [q, setQ] = useState("");
  const [periode, setPeriode] = useState("");
  const liste = useListePaginee<AdminEvent>({
    chemin: "/api/admin/events",
    params: { q: q.trim(), jours: periode || undefined },
    token,
  });
  const events = liste.items;
  const filtre = q.trim() !== "" || periode !== "";

  return (
    <div className="space-y-3 rounded-lg border border-ink-soft/15 bg-paper-raised p-5">
      <div className="flex items-center gap-2">
        <ScrollText size={18} strokeWidth={1.75} aria-hidden="true" className="text-highlight-text" />
        <h2 className="font-serif-brand text-lg">{t("adm_journal.journal_d_audit")}</h2>
      </div>
      <BarreFiltres
        q={q}
        onQ={setQ}
        etiquette={t("adm_journal.search")}
        resume={events ? t("adm_list.shown", { n: events.length }) : undefined}
      >
        <FiltreSelect
          etiquette={t("adm_journal.period")}
          valeur={periode}
          onChange={setPeriode}
          options={[
            { value: "", label: t("adm_journal.p_all") },
            { value: "1", label: t("adm_journal.p_24h") },
            { value: "7", label: t("adm_journal.p_7d") },
            { value: "30", label: t("adm_journal.p_30d") },
          ]}
        />
      </BarreFiltres>

      {liste.erreur && (
        <div role="alert" className="rounded-lg border border-correction/30 bg-correction-soft p-5 text-sm text-correction">
          <p>{t("adm_journal.le_journal_n_a_pas")}</p>
          <button type="button" onClick={() => void liste.recharger()} className="mt-2 underline">
            {t("common.retry")}
          </button>
        </div>
      )}
      {!events && !liste.erreur && <ListeSqueleton />}
      {events && events.length === 0 && (
        <p className="py-4 text-sm text-slate">{filtre ? t("adm_list.none_filtered") : t("adm_journal.aucun_evenement_enregistre_pour_l")}</p>
      )}
      {events && events.length > 0 && (
        <ZoneDefilante etiquette={t("adm_journal.journal_d_audit")}>
          <ul className="divide-y divide-ink-soft/10 text-sm">
            {events.map((e) => {
              const details = detailsLisibles(e);
              return (
                <li key={e.id} className="flex flex-wrap items-center gap-x-3 gap-y-0.5 py-2">
                  <span className="font-mono-tag text-[10px] text-slate">{libelleAction(e.action)}</span>
                  <span className="min-w-0 flex-1 truncate">
                    {e.email || t("adm_journal.systeme")}
                    {e.epreuve_id && (
                      <>
                        {" — "}
                        <button
                          type="button"
                          onClick={() => onOuvrirEpreuve(e.epreuve_id!)}
                          title={e.epreuve_resume || t("adm_journal.ouvrir_l_epreuve_epreuve_id", { epreuve_id: e.epreuve_id })}
                          className="font-mono-tag text-[11px] text-ink underline decoration-dotted underline-offset-2 hover:text-ink-soft"
                        >
                          {t("adm_journal.epreuve_epreuve_id", { epreuve_id: e.epreuve_id })}
                        </button>
                        {e.epreuve_resume ? <span className="text-xs text-ink-soft"> ({tronquer(e.epreuve_resume)})</span> : null}
                      </>
                    )}
                    {details ? <span className="text-xs text-slate"> — {tronquer(details)}</span> : null}
                  </span>
                  <span className="font-mono-tag text-[10px] text-slate" title={new Date(e.created_at).toLocaleString(currentLocale())}>
                    {formatRelativeTime(e.created_at)}
                  </span>
                </li>
              );
            })}
          </ul>
          <PiedListe aSuite={liste.aSuite} enCours={liste.enCours} onPlus={() => void liste.chargerPlus()} />
        </ZoneDefilante>
      )}
    </div>
  );
}

/** Longueur maximale d'une entrée de journal (résumé d'épreuve, détails) —
 * au-delà, le texte est tronqué sur un mot et signalé par « … » : les
 * lignes du journal restent lisibles sans étirer toute la colonne. */
const INTREE_MAX_CHARS = 140;

function tronquer(texte: string, max: number = INTREE_MAX_CHARS): string {
  const plat = texte.replace(/\s+/g, " ").trim();
  if (plat.length <= max) return plat;
  const coupe = plat.slice(0, max);
  return `${coupe.replace(/\s+\S*$/, "")}…`;
}

/** Détails d'un évènement d'audit traduits en phrase lisible (au lieu du
 * JSON brut) selon le type d'action : champs modifiés, fichier supprimé,
 * motif de bannissement, etc. */
function detailsLisibles(e: AdminEvent): string {
  const d = e.details ?? {};
  const parts: string[] = [];
  if (Array.isArray(d.champs) && d.champs.length > 0) {
    parts.push(tStatic("adm_journal.d_fields", { liste: (d.champs as string[]).join(", ") }));
  }
  if (typeof d.filename === "string" && d.filename) parts.push(tStatic("adm_journal.d_file", { nom: d.filename }));
  if (typeof d.matiere === "string" && d.matiere) parts.push(`${d.matiere}${d.classe ? ` — ${d.classe}` : ""}${d.annee ? ` (${d.annee})` : ""}`);
  if (typeof d.motif === "string" && d.motif) parts.push(tStatic("adm_journal.d_reason", { motif: d.motif }));
  if (typeof d.email_cible === "string" && d.email_cible) parts.push(d.email_cible);
  if (typeof d.statut === "string" && d.statut) parts.push(`→ ${d.statut}`);
  return parts.join(" · ");
}

function libelleAction(action: string): string {
  const noms: Record<string, string> = {
    admin_login: tStatic("adm_journal.act_admin_login"),
    admin_logout: tStatic("adm_journal.act_admin_logout"),
    created: tStatic("adm_journal.act_created"),
    updated: tStatic("adm_journal.act_updated"),
    published: tStatic("adm_journal.act_published"),
    unpublished: tStatic("adm_journal.act_unpublished"),
    deleted: tStatic("adm_journal.act_deleted"),
    signalement_resolu: tStatic("adm_journal.act_signalement_resolu"),
    utilisateur_banni: tStatic("adm_journal.act_utilisateur_banni"),
    utilisateur_debanni: tStatic("adm_journal.act_utilisateur_debanni"),
    utilisateur_supprime: tStatic("adm_journal.act_utilisateur_supprime"),
  };
  if (noms[action]) return noms[action];
  if (action.startsWith("image_uploaded")) return tStatic("adm_journal.act_image_added", { n: action.split("_").pop() ?? "" });
  if (action.startsWith("document_uploaded")) return tStatic("adm_journal.act_doc_replaced", { n: action.split("_").pop() ?? "" });
  if (action.startsWith("file_deleted")) return tStatic("adm_journal.act_file_deleted");
  if (action.startsWith("import")) return tStatic("adm_journal.act_import");
  return action.toUpperCase();
}