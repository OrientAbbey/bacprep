import { useEffect, useState } from "react";
import { Plus, Trash2, X } from "lucide-react";
import { api, ApiError } from "../../api/client";
import { ConfirmDialog } from "../../components/ConfirmDialog";
import { Skeleton } from "../../components/Skeleton";
import { useToast } from "../../components/Toast";
import { authHeaders, Field, purgerSessionExpiree } from "./shared";
import { tStatic, useT } from "../../i18n/I18nProvider";

export interface PlanAdmin {
  id: string;
  scope: string;
  nom_fr: string;
  nom_en: string;
  description_fr: string;
  description_en: string;
  prix: number;
  duree_jours: number;
  actif: boolean;
  ordre: number;
  nb_abonnements: number;
}

/** Portées possibles (non modifiables après création). */
const scopes = () => [
  { value: "epreuve", label: tStatic("adm_plans.scope_epreuve") },
  { value: "matiere_annee", label: tStatic("adm_plans.scope_matiere_annee") },
  { value: "matiere", label: tStatic("adm_plans.scope_matiere") },
  { value: "annee", label: tStatic("adm_plans.scope_annee") },
  { value: "filiere", label: tStatic("adm_plans.scope_filiere") },
];
const scopeLabel = (value: string) => scopes().find((s) => s.value === value)?.label ?? value;

interface Formulaire {
  scope: string;
  nom_fr: string;
  nom_en: string;
  description_fr: string;
  description_en: string;
  prix: string;
  duree_jours: string;
  ordre: string;
  actif: boolean;
}

const VIDE: Formulaire = {
  scope: "epreuve",
  nom_fr: "",
  nom_en: "",
  description_fr: "",
  description_en: "",
  prix: "",
  duree_jours: "365",
  ordre: "0",
  actif: true,
};

function versFormulaire(p: PlanAdmin): Formulaire {
  return { ...p, prix: String(p.prix), duree_jours: String(p.duree_jours), ordre: String(p.ordre) };
}

/** Onglet « Formules » : création, modification, activation et suppression
 *  des formules d'abonnement. Une formule déjà achetée est ARCHIVÉE (et non
 *  supprimée) pour conserver l'historique. Le prix et la durée sont copiés à
 *  l'achat : modifier une formule n'affecte pas les abonnements existants. */
export function PlansPanel({ token }: { token: string }) {
  const t = useT();
  const { showToast } = useToast();
  const [plans, setPlans] = useState<PlanAdmin[] | null>(null);
  const [erreur, setErreur] = useState(false);
  const [edition, setEdition] = useState<{ id: string | null; form: Formulaire } | null>(null);
  const [aSupprimer, setASupprimer] = useState<PlanAdmin | null>(null);

  function load() {
    setErreur(false);
    api
      .get<PlanAdmin[]>("/api/admin/plans", authHeaders(token))
      .then(setPlans)
      .catch((err) => {
        if (!purgerSessionExpiree(err)) setErreur(true);
      });
  }
  useEffect(load, [token]); // eslint-disable-line react-hooks/exhaustive-deps

  async function sauvegarder() {
    if (!edition) return;
    const f = edition.form;
    const prix = Number(f.prix);
    const duree = Number(f.duree_jours);
    if (!f.nom_fr.trim() || !Number.isInteger(prix) || prix < 1 || !Number.isInteger(duree) || duree < 1) {
      showToast(t("adm_plans.nom_prix_1_et_duree"), "error");
      return;
    }
    const corps = {
      nom_fr: f.nom_fr.trim(),
      nom_en: f.nom_en.trim(),
      description_fr: f.description_fr.trim(),
      description_en: f.description_en.trim(),
      prix,
      duree_jours: duree,
      ordre: Number(f.ordre) || 0,
      actif: f.actif,
    };
    try {
      if (edition.id === null) await api.post("/api/admin/plans", { ...corps, scope: f.scope }, authHeaders(token));
      else await api.put(`/api/admin/plans/${edition.id}`, corps, authHeaders(token));
      showToast(edition.id === null ? t("adm_plans.formule_creee") : t("adm_plans.formule_mise_a_jour"), "success");
      setEdition(null);
      load();
    } catch (err) {
      if (!purgerSessionExpiree(err)) showToast(err instanceof ApiError ? t("adm_plans.formule_refusee_par_le_serveur") : t("adm_plans.echec_de_l_enregistrement"), "error");
    }
  }

  async function basculer(p: PlanAdmin) {
    try {
      await api.put(`/api/admin/plans/${p.id}`, { actif: !p.actif }, authHeaders(token));
      load();
    } catch (err) {
      if (!purgerSessionExpiree(err)) showToast(t("adm_plans.echec_du_changement_d_etat"), "error");
    }
  }

  async function supprimer(p: PlanAdmin) {
    try {
      const r = await api.del<{ archived: boolean }>(`/api/admin/plans/${p.id}`, authHeaders(token));
      showToast(r?.archived ? t("adm_plans.formule_archivee_deja_achetee") : t("adm_plans.formule_supprimee"), "success");
      setASupprimer(null);
      load();
    } catch (err) {
      if (!purgerSessionExpiree(err)) showToast(t("adm_plans.echec_de_la_suppression"), "error");
    }
  }

  if (erreur)
    return (
      <div role="alert" className="rounded-lg border border-correction/30 bg-correction-soft p-5 text-sm text-correction">
        <p>{t("adm_plans.les_formules_n_ont_pas")}</p>
        <button type="button" onClick={load} className="mt-2 underline">
          {t("common.retry")}
        </button>
      </div>
    );
  if (!plans)
    return (
      <div className="space-y-2 rounded-lg border border-ink-soft/15 bg-paper-raised p-5">
        {Array.from({ length: 4 }).map((_, i) => (
          <Skeleton key={i} className={`h-4 ${i % 2 === 0 ? "w-full" : "w-2/3"}`} />
        ))}
      </div>
    );

  const set = (patch: Partial<Formulaire>) => edition && setEdition({ ...edition, form: { ...edition.form, ...patch } });

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-serif-brand text-lg">{t("adm_plans.formules_d_abonnement")}</h2>
        <button
          type="button"
          onClick={() => setEdition(edition === null ? { id: null, form: VIDE } : null)}
          className="flex min-h-[40px] items-center gap-1.5 rounded-full border border-ink-soft/25 px-4 text-sm"
        >
          {edition === null ? <Plus size={15} strokeWidth={1.75} aria-hidden="true" /> : <X size={15} strokeWidth={1.75} aria-hidden="true" />}
          {edition === null ? t("adm_plans.nouvelle_formule") : t("common.cancel")}
        </button>
      </div>

      {edition && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            void sauvegarder();
          }}
          className="grid gap-3 rounded-lg border border-ink-soft/15 bg-paper-raised p-4 sm:grid-cols-2"
        >
          <div>
            <label htmlFor="plan-scope" className="mb-1 block font-mono-tag text-[10px] text-ink-soft">
              {t("adm_plans.portee")} {edition.id !== null && t("adm_plans.non_modifiable")}
            </label>
            <select
              id="plan-scope"
              value={edition.form.scope}
              disabled={edition.id !== null}
              onChange={(e) => set({ scope: e.target.value })}
              className="min-h-[44px] w-full rounded-[2px] border border-ink-soft/25 bg-paper-raised px-3 text-sm disabled:opacity-60"
            >
              {scopes().map((s) => (
                <option key={s.value} value={s.value}>
                  {s.label}
                </option>
              ))}
            </select>
          </div>
          <Field label={t("adm_plans.prix_fcfa")} value={edition.form.prix} onChange={(v) => set({ prix: v.replace(/\D/g, "") })} obligatoire />
          <Field label={t("adm_plans.nom_francais")} value={edition.form.nom_fr} onChange={(v) => set({ nom_fr: v })} obligatoire />
          <Field label={t("adm_plans.nom_anglais")} value={edition.form.nom_en} onChange={(v) => set({ nom_en: v })} placeholder={t("adm_plans.repli_nom_francais")} />
          <Field label={t("adm_plans.description_francais")} value={edition.form.description_fr} onChange={(v) => set({ description_fr: v })} />
          <Field label={t("adm_plans.description_anglais")} value={edition.form.description_en} onChange={(v) => set({ description_en: v })} />
          <Field label={t("adm_plans.duree_jours")} value={edition.form.duree_jours} onChange={(v) => set({ duree_jours: v.replace(/\D/g, "") })} obligatoire />
          <Field label={t("adm_plans.ordre_d_affichage")} value={edition.form.ordre} onChange={(v) => set({ ordre: v.replace(/\D/g, "") })} />
          <label className="flex items-center gap-2 text-sm sm:col-span-2">
            <input type="checkbox" checked={edition.form.actif} onChange={(e) => set({ actif: e.target.checked })} />
            {t("adm_plans.visible_par_les_eleves")}
          </label>
          <div className="sm:col-span-2">
            <button type="submit" className="min-h-[44px] rounded-full bg-ink px-6 text-sm font-medium text-paper">
              {edition.id === null ? t("adm_plans.creer_la_formule") : t("common.save")}
            </button>
          </div>
        </form>
      )}

      <ul className="space-y-2">
        {plans.map((p) => (
          <li key={p.id} className={`rounded-lg border border-ink-soft/15 bg-paper-raised p-4 ${p.actif ? "" : "opacity-60"}`}>
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="min-w-0">
                <p className="font-serif-brand text-base">
                  {p.nom_fr} <span className="font-mono-tag text-xs text-slate">· {scopeLabel(p.scope)}</span>
                </p>
                <p className="mt-0.5 font-mono-tag text-sm">
                  {p.prix} FCFA <span className="text-[10px] text-slate">/ {p.duree_jours} j</span>
                </p>
                {p.description_fr && <p className="mt-1 text-xs text-ink-soft">{p.description_fr}</p>}
                <p className="mt-1 text-[11px] text-slate">
                  {t("adm_plans.nb_abonnements", { n: p.nb_abonnements })} · {p.actif ? t("adm_plans.visible") : t("adm_plans.masquee")}
                  {!p.nom_en && t("adm_plans.pas_de_traduction_anglaise")}
                </p>
              </div>
              <div className="flex shrink-0 items-center gap-2">
                <button type="button" onClick={() => setEdition({ id: p.id, form: versFormulaire(p) })} className="min-h-[36px] rounded-full border border-ink-soft/25 px-3 text-xs">
                  {t("profile.modifier")}
                </button>
                <button type="button" onClick={() => void basculer(p)} className="min-h-[36px] rounded-full border border-ink-soft/25 px-3 text-xs">
                  {p.actif ? t("adm_plans.hide") : t("adm_plans.show")}
                </button>
                <button
                  type="button"
                  onClick={() => setASupprimer(p)}
                  aria-label={t("adm_plans.supprimer_la_formule_nom_fr", { nom_fr: p.nom_fr })}
                  className="flex h-9 w-9 items-center justify-center rounded-full text-correction hover:bg-correction-soft"
                >
                  <Trash2 size={16} strokeWidth={1.75} aria-hidden="true" />
                </button>
              </div>
            </div>
          </li>
        ))}
      </ul>

      {aSupprimer && (
        <ConfirmDialog
          title={t("adm_plans.supprimer_la_formule")}
          message={
            aSupprimer.nb_abonnements > 0
              ? t("adm_plans.nom_fr_a_deja_ete", { nom_fr: aSupprimer.nom_fr, nb_abonnements: aSupprimer.nb_abonnements })
              : t("adm_plans.nom_fr_sera_definitivement_supprimee", { nom_fr: aSupprimer.nom_fr })
          }
          confirmLabel={aSupprimer.nb_abonnements > 0 ? t("adm_plans.archive") : t("profile.supprimer")}
          tone="danger"
          onConfirm={() => supprimer(aSupprimer)}
          onClose={() => setASupprimer(null)}
        />
      )}
    </div>
  );
}
