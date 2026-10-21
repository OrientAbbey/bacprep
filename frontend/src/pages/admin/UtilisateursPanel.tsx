import { useEffect, useState } from "react";
import { Ban, ShieldCheck } from "lucide-react";
import { ApiError, api } from "../../api/client";
import { AdminUtilisateur } from "../../api/types";
import { ConfirmDialog } from "../../components/ConfirmDialog";
import { Skeleton } from "../../components/Skeleton";
import { UserAvatar } from "../../components/UserAvatar";
import { useToast } from "../../components/Toast";
import { classeLabel } from "../../lib/referentiel";
import { formatRelativeTime } from "../../lib/time";
import { authHeaders, purgerSessionExpiree } from "./shared";
import { useT, currentLocale } from "../../i18n/I18nProvider";

/** Table « Utilisateurs » : une ligne par compte (élèves ET admins — les
 * comptes admin portent le badge Admin/racine et échappent à la modération
 * bannir/supprimer), identité déclarée + consentements + compteurs d'usage,
 * et les actions de modération (bannir/débannir/supprimer) + gouvernance
 * (promouvoir/révoquer, réservé côté serveur à l'admin root). Volontairement
 * SANS donnée sensible : rien de secret n'est stocké dans le produit
 * (connexion Google/mock, paiement par référence d'agrégateur), et la table
 * ne présente que ce que l'utilisateur a accepté de partager. */
export function UtilisateursPanel({ token }: { token: string }) {
  const t = useT();
  const { showToast } = useToast();
  const [rows, setRows] = useState<AdminUtilisateur[] | null>(null);
  const [erreur, setErreur] = useState(false);
  // Suppression définitive d'un compte : action irréversible, confirmation
  // explicite via la boîte de dialogue accessible (remplace window.confirm).
  const [aSupprimer, setASupprimer] = useState<AdminUtilisateur | null>(null);

  function load() {
    setErreur(false);
    api
      .get<AdminUtilisateur[]>("/api/admin/utilisateurs", authHeaders(token))
      .then(setRows)
      .catch((err) => {
        if (!purgerSessionExpiree(err)) setErreur(true);
      });
  }

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token]);

  /** Message d'erreur renvoyé par le serveur (ex. 403 « Seul l'admin root
   * peut promouvoir… ») ou libellé de repli local. */
  function messageErreur(err: unknown, defaut: string): string {
    if (err instanceof ApiError) {
      const d = err.detail as string | { detail?: string } | null;
      if (typeof d === "string") return d;
      if (d?.detail) return d.detail;
    }
    return defaut;
  }

  async function bannir(u: AdminUtilisateur) {
    const motif = window.prompt(t("adm_users.motif_bannissement", { email: u.email })) ?? "";
    try {
      await api.post(`/api/admin/utilisateurs/${u.id}/bannir`, { motif }, authHeaders(token));
      showToast(t("adm_users.email_banni_sa_session_est", { email: u.email }), "success");
      load();
    } catch (err) {
      if (!purgerSessionExpiree(err)) showToast(t("adm_users.le_bannissement_a_echoue_reessaie"), "error");
    }
  }

  async function debannir(u: AdminUtilisateur) {
    try {
      await api.post(`/api/admin/utilisateurs/${u.id}/debannir`, undefined, authHeaders(token));
      showToast(`${u.email} peut se reconnecter.`, "success");
      load();
    } catch (err) {
      if (!purgerSessionExpiree(err)) showToast(t("adm_users.le_debannissement_a_echoue_reessaie"), "error");
    }
  }

  async function supprimer(u: AdminUtilisateur) {
    setASupprimer(u);
  }

  async function confirmerSuppression() {
    if (!aSupprimer) return;
    try {
      await api.del(`/api/admin/utilisateurs/${aSupprimer.id}`, authHeaders(token));
      showToast(t("adm_users.email_et_ses_donnees_ont", { email: aSupprimer.email }), "info");
      setASupprimer(null);
      load();
    } catch (err) {
      if (!purgerSessionExpiree(err)) showToast(t("adm_exams.la_suppression_a_echoue_reessaie"), "error");
    }
  }

  // Promotion/révocation d'admin délégué : réservées AU SERVEUR à l'admin
  // root (403 sinon). Le libellé du refus est affiché tel quel dans le toast.
  async function promouvoir(u: AdminUtilisateur) {
    try {
      await api.post(`/api/admin/utilisateurs/${u.id}/promouvoir`, undefined, authHeaders(token));
      showToast(t("adm_users.email_est_maintenant_administrateur_delegue", { email: u.email }), "success");
      load();
    } catch (err) {
      if (!purgerSessionExpiree(err))
        showToast(messageErreur(err, t("adm_users.la_promotion_a_echoue_reessaie")), "error");
    }
  }

  async function demouvoir(u: AdminUtilisateur) {
    try {
      await api.post(`/api/admin/utilisateurs/${u.id}/demouvoir`, undefined, authHeaders(token));
      showToast(t("adm_users.email_a_recupere_un_role", { email: u.email }), "info");
      load();
    } catch (err) {
      if (!purgerSessionExpiree(err))
        showToast(messageErreur(err, t("adm_users.la_revocation_a_echoue_reessaie")), "error");
    }
  }

  if (erreur)
    return (
      <div
        role="alert"
        className="rounded-lg border border-correction/30 bg-correction-soft p-5 text-sm text-correction"
      >
        <p>{t("adm_users.la_liste_des_utilisateurs_n")}</p>
        <button type="button" onClick={load} className="mt-2 underline">
          {t("common.retry")}
        </button>
      </div>
    );
  if (!rows)
    return (
      <div className="space-y-2 rounded-lg border border-ink-soft/15 bg-paper-raised p-5">
        {Array.from({ length: 5 }).map((_, i) => (
          <Skeleton key={i} className={`h-4 ${i % 2 === 0 ? "w-full" : "w-2/3"}`} />
        ))}
      </div>
    );
  if (rows.length === 0)
    return (
      <div className="rounded-lg border border-ink-soft/15 bg-paper-raised p-5 text-sm text-slate">
        {t("adm_users.aucun_utilisateur_inscrit_pour_l")}
      </div>
    );

  return (
    <div className="rounded-lg border border-ink-soft/15 bg-paper-raised p-5">
      <div className="mb-3 flex items-center gap-2">
        <ShieldCheck size={18} strokeWidth={1.75} aria-hidden="true" className="text-highlight-text" />
        <h2 className="font-serif-brand text-lg">{t("adm_users.utilisateurs")}</h2>
        <span className="font-mono-tag text-[10px] text-slate">
          {t("adm_users.informations_de_compte_et_compteurs")}
        </span>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[860px] text-left text-sm">
          <thead>
            <tr className="border-b border-ink-soft/20 font-mono-tag text-[10px] text-ink-soft">
              <th className="py-2 pr-3">{t("adm_users.utilisateur")}</th>
              <th className="py-2 pr-3">{t("adm_users.profil")}</th>
              <th className="py-2 pr-3">{t("adm_users.consentements")}</th>
              <th className="py-2 pr-3 text-right">{t("adm_users.notes")}</th>
              <th className="py-2 pr-3 text-right">{t("adm_users.discut_ia")}</th>
              <th className="py-2 pr-3 text-right">{t("adm_users.consult")}</th>
              <th className="py-2 pr-3 text-right">{t("adm_users.abo_actifs")}</th>
              <th className="py-2 pr-3 text-right">{t("adm_users.depense_fcfa")}</th>
              <th className="py-2 pr-3">{t("adm_users.derniere_connexion")}</th>
              <th className="py-2">{t("adm_users.actions")}</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-ink-soft/10">
            {rows.map((u) => (
              <tr key={u.id} className={u.banni ? "bg-correction-soft/40" : undefined}>
                <td className="py-2 pr-3">
                  <div className="flex items-center gap-2.5">
                    <UserAvatar nom={u.nom} url={u.avatar_url} className="h-8 w-8 text-[10px]" />
                    <div className="min-w-0">
                      <p className="font-medium">{u.nom || "—"}</p>
                      <p className="font-mono-tag text-[10px] text-slate">{u.email}</p>
                    </div>
                  </div>
                  {u.is_admin && (
                    <span
                      className={`mt-0.5 inline-flex items-center gap-1 rounded-full px-2 py-0.5 font-mono-tag text-[10px] ${
                        u.racine ? "bg-correction-soft text-correction" : "bg-highlight-soft text-highlight-text"
                      }`}
                    >
                      <ShieldCheck size={10} strokeWidth={2} aria-hidden="true" />
                      {u.racine ? t("adm_users.admin_racine") : t("adm_users.admin_delegue")}
                    </span>
                  )}
                  {u.banni && (
                    <p className="mt-0.5 font-mono-tag text-[10px] text-correction">
                      {t("adm_users.banni")}{u.banni_motif ? ` — ${u.banni_motif}` : ""}
                    </p>
                  )}
                </td>
                <td className="py-2 pr-3 text-xs text-ink-soft">
                  {u.niveau || u.classe || u.etablissement ? (
                    <>
                      {u.niveau || ""}
                      {u.classe ? `${u.niveau ? " · " : ""}${classeLabel(u.classe)}` : ""}
                      {u.etablissement ? (
                        <>
                          <br />
                          {u.etablissement}
                        </>
                      ) : null}
                    </>
                  ) : (
                    <span className="text-slate">{t("adm_users.non_renseigne")}</span>
                  )}
                </td>
                <td className="py-2 pr-3 text-xs">
                  <span className={u.consent_ia === false ? "text-correction" : "text-valide"}>
                    {t("adm_users.consent_ia", { etat: u.consent_ia === null ? "?" : u.consent_ia ? t("common.yes") : t("common.no") })}
                  </span>
                  {" · "}
                  <span className={u.consent_notes === false ? "text-correction" : "text-valide"}>
                    {t("adm_users.consent_notes", { etat: u.consent_notes === null ? "?" : u.consent_notes ? t("common.yes") : t("common.no") })}
                  </span>
                </td>
                <td className="py-2 pr-3 text-right">{u.notes}</td>
                <td className="py-2 pr-3 text-right">{u.discussions_ia}</td>
                <td className="py-2 pr-3 text-right">{u.consultations}</td>
                <td className="py-2 pr-3 text-right">{u.abonnements_actifs}</td>
                <td className="py-2 pr-3 text-right">{u.total_depense_fcfa.toLocaleString(currentLocale())}</td>
                <td className="py-2 pr-3 font-mono-tag text-[10px] text-slate">
                  {u.derniere_connexion ? formatRelativeTime(u.derniere_connexion) : "—"}
                </td>
                <td className="py-2">
                  <div className="flex flex-wrap gap-1.5">
                    {/* Admins : pas de modération bannir/supprimer. Le racine
                        n'est ni révocable ni listé en action ; le délégué peut
                        être révoqué (le serveur n'accepte que si l'admin
                        courant est ROOT). */}
                    {u.is_admin ? (
                      u.racine ? (
                        <span className="font-mono-tag text-[10px] text-slate">{t("adm_users.compte_racine_non_modifiable")}</span>
                      ) : (
                        <button
                          type="button"
                          onClick={() => demouvoir(u)}
                          title={t("adm_users.revocation_reservee_a_l_admin")}
                          className="min-h-[44px] rounded-full border border-correction/40 px-3 text-xs font-medium text-correction hover:bg-correction-soft/40"
                        >
                          {t("adm_users.demouvoir")}
                        </button>
                      )
                    ) : (
                      <>
                        {u.banni ? (
                          <button
                            type="button"
                            onClick={() => debannir(u)}
                            className="flex min-h-[44px] items-center gap-1 rounded-full border border-valide/40 px-3 text-xs font-medium text-valide hover:bg-valide-soft/40"
                          >
                            <ShieldCheck size={12} strokeWidth={2} aria-hidden="true" />
                            {t("adm_users.debannir")}
                          </button>
                        ) : (
                          <button
                            type="button"
                            onClick={() => bannir(u)}
                            className="flex min-h-[44px] items-center gap-1 rounded-full border border-ink-soft/25 px-3 text-xs font-medium text-ink-soft hover:border-correction/50 hover:text-correction"
                          >
                            <Ban size={12} strokeWidth={2} aria-hidden="true" />
                            {t("adm_users.bannir")}
                          </button>
                        )}
                        <button
                          type="button"
                          onClick={() => supprimer(u)}
                          className="min-h-[44px] rounded-full border border-correction/40 px-3 text-xs font-medium text-correction hover:bg-correction-soft/40"
                        >
                          {t("profile.supprimer")}
                        </button>
                        <button
                          type="button"
                          onClick={() => promouvoir(u)}
                          title={t("adm_users.promotion_reservee_a_l_admin")}
                          className="min-h-[44px] rounded-full border border-ink-soft/25 px-3 text-xs font-medium text-ink-soft hover:border-highlight/50 hover:text-highlight-text"
                        >
                          {t("adm_users.promouvoir")}
                        </button>
                      </>
                    )}
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {aSupprimer && (
        <ConfirmDialog
          tone="danger"
          title={t("adm_users.supprimer_ce_compte_utilisateur")}
          message={t("adm_users.supprimer_definitivement_email_et_toutes", { email: aSupprimer.email })}
          onConfirm={confirmerSuppression}
          onClose={() => setASupprimer(null)}
        />
      )}
    </div>
  );
}