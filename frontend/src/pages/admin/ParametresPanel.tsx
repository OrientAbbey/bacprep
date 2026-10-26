import { useCallback, useEffect, useState } from "react";
import { Check, Pencil, Plus, Settings2, Trash2, X } from "lucide-react";
import { ApiError, api } from "../../api/client";
import { ReferentielOption, ReferentielOptions, ReferentielScope } from "../../api/types";
import { ConfirmDialog } from "../../components/ConfirmDialog";
import { Skeleton } from "../../components/Skeleton";
import { useToast } from "../../components/Toast";
import { authHeaders, purgerSessionExpiree } from "./shared";
import { tStatic, useT } from "../../i18n/I18nProvider";

/** Métadonnées d'affichage par liste du référentiel (ordre du panneau). */
const scopesMeta = (): { scope: ReferentielScope; titre: string; description: string; codePh: string; labelPh: string }[] => [
  { scope: "niveau", titre: tStatic("adm_params.niveau_title"), description: tStatic("adm_params.niveau_desc"), codePh: tStatic("adm_params.niveau_code_ph"), labelPh: tStatic("adm_params.niveau_label_ph") },
  { scope: "classe", titre: tStatic("adm_params.classe_title"), description: tStatic("adm_params.classe_desc"), codePh: tStatic("adm_params.classe_code_ph"), labelPh: tStatic("adm_exams.ex_terminale") },
  { scope: "evaluation", titre: tStatic("adm_params.evaluation_title"), description: tStatic("adm_params.evaluation_desc"), codePh: tStatic("adm_params.evaluation_code_ph"), labelPh: tStatic("adm_exams.ex_baccalaureat") },
  { scope: "matiere", titre: tStatic("adm_params.matiere_title"), description: tStatic("adm_params.matiere_desc"), codePh: tStatic("adm_exams.ex_mathematiques"), labelPh: "" },
  { scope: "serie", titre: tStatic("adm_exams.series_filieres"), description: tStatic("adm_params.serie_desc"), codePh: tStatic("adm_params.serie_code_ph"), labelPh: "" },
];

/** Onglet « Paramètres » du back-office : tables énumératives du référentiel
 * consommées par les formulaires d'épreuve (table `referentiel_options`).
 * Chaque liste permet d'ajouter, renommer (libellé + valeur) et supprimer
 * une option — la suppression d'une valeur encore utilisée par des épreuves
 * est confirmée (compteur `en_usage`) : les épreuves gardent leur valeur,
 * seule la liste change. */
export function ParametresPanel({ token }: { token: string }) {
  const t = useT();
  const { showToast } = useToast();
  const [data, setData] = useState<ReferentielOptions | null>(null);
  const [erreur, setErreur] = useState(false);
  // Formulaire d'ajout par scope (code + libellé optionnel).
  const [ajouts, setAjouts] = useState<Record<string, { code: string; label: string }>>({});
  // Option en cours de renommage — « id » null = aucun.
  const [enEdition, setEnEdition] = useState<{ id: string; code: string; label: string } | null>(null);
  // Suppression en attente de confirmation (avec contexte du scope).
  const [aSupprimer, setASupprimer] = useState<{ scope: ReferentielScope; option: ReferentielOption } | null>(null);

  const load = useCallback(() => {
    setErreur(false);
    api
      .get<ReferentielOptions>("/api/admin/referentiel-options", authHeaders(token))
      .then((all) => {
        setData(all);
        setEnEdition(null);
      })
      .catch((err) => {
        if (!purgerSessionExpiree(err)) setErreur(true);
      });
  }, [token]);

  useEffect(() => {
    load();
  }, [load]);

  function erreurServeur(err: unknown): string {
    if (err instanceof ApiError) {
      const d = err.detail as string | { detail?: string } | null;
      if (typeof d === "string") return d;
      if (d?.detail) return d.detail;
    }
    return "";
  }

  function addSort(scope: ReferentielScope) {
    const form = ajouts[scope] ?? { code: "", label: "" };
    const code = form.code.trim();
    if (!code) return;
    void api
      .post<{ id: string }>(
        "/api/admin/referentiel-options",
        { scope, code, label: form.label.trim() || undefined },
        authHeaders(token)
      )
      .then(() => {
        showToast(t("adm_params.code_ajoute_aux_titre", { code: code, titre: scopesMeta().find((s) => s.scope === scope)?.titre ?? scope }), "success");
        setAjouts((a) => ({ ...a, [scope]: { code: "", label: "" } }));
        load();
      })
      .catch((err) => {
        const m = erreurServeur(err);
        showToast(m || t("adm_params.l_ajout_a_echoue_reessaie"), "error");
      });
  }

  function saveEdition() {
    if (!enEdition) return;
    const code = enEdition.code.trim();
    if (!code) return;
    void api
      .patch<{ id: string; code: string; label: string }>(
        `/api/admin/referentiel-options/${enEdition.id}`,
        { code, label: enEdition.label.trim() || null },
        authHeaders(token)
      )
      .then(() => {
        showToast(t("adm_params.option_mise_a_jour"), "success");
        setEnEdition(null);
        load();
      })
      .catch((err: unknown) => {
        const m = erreurServeur(err);
        showToast(m || t("adm_params.le_renommage_a_echoue_reessaie"), "error");
      });
  }

  function demanderSuppression(scope: ReferentielScope, option: ReferentielOption) {
    setASupprimer({ scope, option });
  }

  function confirmerSuppression() {
    if (!aSupprimer) return;
    void api
      .del<{ ok: boolean }>(`/api/admin/referentiel-options/${aSupprimer.option.id}`, authHeaders(token))
      .then(() => {
        showToast(t("adm_params.label_supprime_de_la_liste", { label: aSupprimer.option.label }), "info");
        setASupprimer(null);
        load();
      })
      .catch(() => {
        setASupprimer(null);
        showToast(t("adm_exams.la_suppression_a_echoue_reessaie"), "error");
      });
  }

  if (erreur)
    return (
      <div
        role="alert"
        className="rounded-lg border border-correction/30 bg-correction-soft p-5 text-sm text-correction"
      >
        <p>{t("adm_params.les_listes_du_referentiel_n")}</p>
        <button type="button" onClick={load} className="mt-2 underline">
          {t("common.retry")}
        </button>
      </div>
    );
  if (!data)
    return (
      <div className="space-y-2 rounded-lg border border-ink-soft/15 bg-paper-raised p-5">
        {Array.from({ length: 6 }).map((_, i) => (
          <Skeleton key={i} className={`h-16 ${i % 2 === 0 ? "w-full" : "w-3/4"}`} />
        ))}
      </div>
    );

  return (
    <div className="space-y-4">
      <div className="flex items-center gap-2">
        <Settings2 size={18} strokeWidth={1.75} aria-hidden="true" className="text-highlight-text" />
        <h2 className="font-serif-brand text-lg">{t("adm_params.parametres_referentiels")}</h2>
        <span className="font-mono-tag text-[10px] text-slate">
          {t("adm_params.listes_proposees_dans_les_formulaires")}
        </span>
      </div>

      <div className="grid grid-cols-[minmax(0,1fr)] gap-4 lg:grid-cols-2">
        {scopesMeta().map((meta) => {
          const options = data[meta.scope] ?? [];
          return (
            <div
              key={meta.scope}
              // Hauteur FIXE : la liste (parfois longue : matières, séries) défile dans la carte, la grille garde
              // des cartes alignées ; titre, description et champ d'ajout restent toujours visibles.
              className="flex h-[26rem] flex-col rounded-lg border border-ink-soft/15 bg-paper-raised p-4"
            >
              <div className="mb-2 flex shrink-0 items-baseline justify-between gap-2">
                <h3 className="font-serif-brand text-base">{meta.titre}</h3>
                <span className="font-mono-tag text-[10px] text-slate">{t("adm_params.length_option_s", { length: options.length })}</span>
              </div>
              <p className="mb-3 shrink-0 text-xs text-slate">{meta.description}</p>

              <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain pr-1" tabIndex={0} role="region" aria-label={meta.titre}>
              {options.length > 0 && (
                <ul className="divide-y divide-ink-soft/10">
                  {options.map((o) => (
                    <li key={o.id} className="py-1.5">
                      {enEdition?.id === o.id ? (
                        <div className="flex flex-wrap items-center gap-1.5">
                          <input
                            value={enEdition.code}
                            onChange={(e) => setEnEdition((ed) => (ed ? { ...ed, code: e.target.value } : ed))}
                            aria-label={t("adm_params.valeur_code_de_l_option")}
                            className="min-h-[44px] w-32 rounded-[2px] border border-ink-soft/25 bg-paper px-2 font-mono text-xs"
                          />
                          <input
                            value={enEdition.label}
                            onChange={(e) => setEnEdition((ed) => (ed ? { ...ed, label: e.target.value } : ed))}
                            aria-label={t("adm_params.libelle_affiche")}
                            placeholder={t("adm_params.libelle")}
                            className="min-h-[44px] flex-1 rounded-[2px] border border-ink-soft/25 bg-paper px-2 text-xs"
                          />
                          <button
                            type="button"
                            onClick={saveEdition}
                            title={t("common.save")}
                            aria-label={t("adm_params.enregistrer_le_renommage")}
                            className="relative flex h-8 w-8 items-center justify-center rounded-full bg-valide text-paper after:absolute after:-inset-1.5 after:rounded-full after:content-['']"
                          >
                            <Check size={14} strokeWidth={2.5} aria-hidden="true" />
                          </button>
                          <button
                            type="button"
                            onClick={() => setEnEdition(null)}
                            title={t("common.cancel")}
                            aria-label={t("adm_params.annuler_le_renommage")}
                            className="relative flex h-8 w-8 items-center justify-center rounded-full border border-ink-soft/25 after:absolute after:-inset-1.5 after:rounded-full after:content-['']"
                          >
                            <X size={14} strokeWidth={2} aria-hidden="true" />
                          </button>
                        </div>
                      ) : (
                        <div className="flex items-center gap-2">
                          <span className="min-w-0 flex-1 truncate text-sm">
                            <span className="font-medium">{o.label || o.code}</span>
                            {o.label !== o.code && (
                              <span className="ml-1.5 font-mono-tag text-[10px] text-slate">{o.code}</span>
                            )}
                          </span>
                          {o.en_usage > 0 && (
                            <span
                              className="rounded-full bg-highlight-soft px-2 py-0.5 font-mono-tag text-[10px] text-highlight-text"
                              title={t("adm_params.en_usage_epreuve_s_utilisent", { en_usage: o.en_usage })}
                            >
                              {t("adm_params.en_usage_ep", { en_usage: o.en_usage })}
                            </span>
                          )}
                          <button
                            type="button"
                            onClick={() => setEnEdition({ id: o.id, code: o.code, label: o.label === o.code ? "" : o.label })}
                            title={t("adm_params.renommer_cette_option")}
                            aria-label={t("adm_params.renommer_option", { label: o.label })}
                            className="relative flex h-7 w-7 items-center justify-center rounded-full text-ink-soft hover:bg-highlight-soft hover:text-highlight-text after:absolute after:-inset-2 after:rounded-full after:content-['']"
                          >
                            <Pencil size={13} strokeWidth={1.75} aria-hidden="true" />
                          </button>
                          <button
                            type="button"
                            onClick={() => demanderSuppression(meta.scope, o)}
                            title={t("adm_params.supprimer_de_la_liste")}
                            aria-label={t("adm_params.supprimer_label_de_la_liste", { label: o.label })}
                            className="relative flex h-7 w-7 items-center justify-center rounded-full text-ink-soft hover:bg-correction-soft hover:text-correction after:absolute after:-inset-2 after:rounded-full after:content-['']"
                          >
                            <Trash2 size={13} strokeWidth={1.75} aria-hidden="true" />
                          </button>
                        </div>
                      )}
                    </li>
                  ))}
                </ul>
              )}
              {options.length === 0 && (
                <p className="mb-2 text-xs text-slate">{t("adm_params.liste_vide_alimentee_des_qu")}</p>
              )}
              </div>

              <div className="mt-2 flex shrink-0 flex-wrap items-center gap-1.5 border-t border-ink-soft/10 pt-2">
                <input
                  value={ajouts[meta.scope]?.code ?? ""}
                  onChange={(e) =>
                    setAjouts((a) => ({ ...a, [meta.scope]: { code: e.target.value, label: a[meta.scope]?.label ?? "" } }))
                  }
                  onKeyDown={(e) => {
                    if (e.key === "Enter") {
                      e.preventDefault();
                      addSort(meta.scope);
                    }
                  }}
                  placeholder={meta.codePh}
                  aria-label={t("adm_params.new_value", { titre: meta.titre })}
                  className="min-h-[44px] w-40 rounded-[2px] border border-ink-soft/25 bg-paper px-2 text-xs"
                />
                {meta.labelPh && (
                  <input
                    value={ajouts[meta.scope]?.label ?? ""}
                    onChange={(e) =>
                      setAjouts((a) => ({ ...a, [meta.scope]: { code: a[meta.scope]?.code ?? "", label: e.target.value } }))
                    }
                    onKeyDown={(e) => {
                      if (e.key === "Enter") {
                        e.preventDefault();
                        addSort(meta.scope);
                      }
                    }}
                    placeholder={meta.labelPh}
                    aria-label={t("adm_params.libelle_affiche_titre", { titre: meta.titre })}
                    className="min-h-[44px] flex-1 rounded-[2px] border border-ink-soft/25 bg-paper px-2 text-xs"
                  />
                )}
                <button
                  type="button"
                  onClick={() => addSort(meta.scope)}
                  className="flex min-h-[44px] items-center gap-1 rounded-full bg-ink px-3 text-xs font-medium text-paper"
                >
                  <Plus size={13} strokeWidth={2.5} aria-hidden="true" />
                  {t("adm_params.ajouter")}
                </button>
              </div>
            </div>
          );
        })}
      </div>

      {aSupprimer && (
        <ConfirmDialog
          tone="danger"
          title={t("adm_params.supprimer_option_titre", { label: aSupprimer.option.label })}
          message={
            aSupprimer.option.en_usage > 0
              ? t("adm_params.en_usage_epreuve_s_utilisent_2", { en_usage: aSupprimer.option.en_usage })
              : t("adm_params.cette_valeur_n_est_utilisee")
          }
          onConfirm={confirmerSuppression}
          onClose={() => setASupprimer(null)}
        />
      )}
    </div>
  );
}