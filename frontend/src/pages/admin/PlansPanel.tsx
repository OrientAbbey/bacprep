import { useEffect, useState } from "react";
import { Plus, Trash2, X } from "lucide-react";
import { api, ApiError } from "../../api/client";
import { ConfirmDialog } from "../../components/ConfirmDialog";
import { Skeleton } from "../../components/Skeleton";
import { useToast } from "../../components/Toast";
import { authHeaders, Field, purgerSessionExpiree } from "./shared";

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
const SCOPES: { value: string; label: string }[] = [
  { value: "epreuve", label: "Épreuve précise" },
  { value: "matiere_annee", label: "Matière, année précise" },
  { value: "matiere", label: "Matière (toutes années)" },
  { value: "annee", label: "Année (toutes matières)" },
  { value: "filiere", label: "Série complète" },
];
const SCOPE_LABEL = Object.fromEntries(SCOPES.map((s) => [s.value, s.label])) as Record<string, string>;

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
      showToast("Nom, prix (≥ 1) et durée (≥ 1 jour) sont obligatoires.", "error");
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
      showToast(edition.id === null ? "Formule créée." : "Formule mise à jour.", "success");
      setEdition(null);
      load();
    } catch (err) {
      if (!purgerSessionExpiree(err)) showToast(err instanceof ApiError ? "Formule refusée par le serveur." : "Échec de l'enregistrement.", "error");
    }
  }

  async function basculer(p: PlanAdmin) {
    try {
      await api.put(`/api/admin/plans/${p.id}`, { actif: !p.actif }, authHeaders(token));
      load();
    } catch (err) {
      if (!purgerSessionExpiree(err)) showToast("Échec du changement d'état.", "error");
    }
  }

  async function supprimer(p: PlanAdmin) {
    try {
      const r = await api.del<{ archived: boolean }>(`/api/admin/plans/${p.id}`, authHeaders(token));
      showToast(r?.archived ? "Formule archivée (déjà achetée)." : "Formule supprimée.", "success");
      setASupprimer(null);
      load();
    } catch (err) {
      if (!purgerSessionExpiree(err)) showToast("Échec de la suppression.", "error");
    }
  }

  if (erreur)
    return (
      <div role="alert" className="rounded-lg border border-correction/30 bg-correction-soft p-5 text-sm text-correction">
        <p>Les formules n'ont pas pu être chargées.</p>
        <button type="button" onClick={load} className="mt-2 underline">
          Réessayer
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
        <h2 className="font-serif-brand text-lg">Formules d'abonnement</h2>
        <button
          type="button"
          onClick={() => setEdition(edition === null ? { id: null, form: VIDE } : null)}
          className="flex min-h-[40px] items-center gap-1.5 rounded-full border border-ink-soft/25 px-4 text-sm"
        >
          {edition === null ? <Plus size={15} strokeWidth={1.75} aria-hidden="true" /> : <X size={15} strokeWidth={1.75} aria-hidden="true" />}
          {edition === null ? "Nouvelle formule" : "Annuler"}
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
              Portée {edition.id !== null && "(non modifiable)"}
            </label>
            <select
              id="plan-scope"
              value={edition.form.scope}
              disabled={edition.id !== null}
              onChange={(e) => set({ scope: e.target.value })}
              className="min-h-[44px] w-full rounded-[2px] border border-ink-soft/25 bg-paper-raised px-3 text-sm disabled:opacity-60"
            >
              {SCOPES.map((s) => (
                <option key={s.value} value={s.value}>
                  {s.label}
                </option>
              ))}
            </select>
          </div>
          <Field label="Prix (FCFA)" value={edition.form.prix} onChange={(v) => set({ prix: v.replace(/\D/g, "") })} obligatoire />
          <Field label="Nom (français)" value={edition.form.nom_fr} onChange={(v) => set({ nom_fr: v })} obligatoire />
          <Field label="Nom (anglais)" value={edition.form.nom_en} onChange={(v) => set({ nom_en: v })} placeholder="Repli : nom français" />
          <Field label="Description (français)" value={edition.form.description_fr} onChange={(v) => set({ description_fr: v })} />
          <Field label="Description (anglais)" value={edition.form.description_en} onChange={(v) => set({ description_en: v })} />
          <Field label="Durée (jours)" value={edition.form.duree_jours} onChange={(v) => set({ duree_jours: v.replace(/\D/g, "") })} obligatoire />
          <Field label="Ordre d'affichage" value={edition.form.ordre} onChange={(v) => set({ ordre: v.replace(/\D/g, "") })} />
          <label className="flex items-center gap-2 text-sm sm:col-span-2">
            <input type="checkbox" checked={edition.form.actif} onChange={(e) => set({ actif: e.target.checked })} />
            Visible par les élèves
          </label>
          <div className="sm:col-span-2">
            <button type="submit" className="min-h-[44px] rounded-full bg-ink px-6 text-sm font-medium text-paper">
              {edition.id === null ? "Créer la formule" : "Enregistrer"}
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
                  {p.nom_fr} <span className="font-mono-tag text-xs text-slate">· {SCOPE_LABEL[p.scope] ?? p.scope}</span>
                </p>
                <p className="mt-0.5 font-mono-tag text-sm">
                  {p.prix} FCFA <span className="text-[10px] text-slate">/ {p.duree_jours} j</span>
                </p>
                {p.description_fr && <p className="mt-1 text-xs text-ink-soft">{p.description_fr}</p>}
                <p className="mt-1 text-[11px] text-slate">
                  {p.nb_abonnements} abonnement(s) · {p.actif ? "visible" : "masquée"}
                  {!p.nom_en && " · pas de traduction anglaise"}
                </p>
              </div>
              <div className="flex shrink-0 items-center gap-2">
                <button type="button" onClick={() => setEdition({ id: p.id, form: versFormulaire(p) })} className="min-h-[36px] rounded-full border border-ink-soft/25 px-3 text-xs">
                  Modifier
                </button>
                <button type="button" onClick={() => void basculer(p)} className="min-h-[36px] rounded-full border border-ink-soft/25 px-3 text-xs">
                  {p.actif ? "Masquer" : "Afficher"}
                </button>
                <button
                  type="button"
                  onClick={() => setASupprimer(p)}
                  aria-label={`Supprimer la formule ${p.nom_fr}`}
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
          title="Supprimer la formule ?"
          message={
            aSupprimer.nb_abonnements > 0
              ? `« ${aSupprimer.nom_fr} » a déjà été achetée ${aSupprimer.nb_abonnements} fois : elle sera archivée (masquée), pas supprimée.`
              : `« ${aSupprimer.nom_fr} » sera définitivement supprimée.`
          }
          confirmLabel={aSupprimer.nb_abonnements > 0 ? "Archiver" : "Supprimer"}
          tone="danger"
          onConfirm={() => supprimer(aSupprimer)}
          onClose={() => setASupprimer(null)}
        />
      )}
    </div>
  );
}
