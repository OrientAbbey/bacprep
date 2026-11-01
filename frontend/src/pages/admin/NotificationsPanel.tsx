import { useState } from "react";
import { Bell, Plus, Trash2, X } from "lucide-react";
import { api } from "../../api/client";
import { NotificationAdmin } from "../../api/types";
import { useToast } from "../../components/Toast";
import { formatRelativeTime } from "../../lib/time";
import { authHeaders, EditableSelect, Field, Select } from "./shared";
import { BarreFiltres, FiltreSelect, ListeSqueleton, PiedListe, useListePaginee, ZoneDefilante } from "./listes";
import { tStatic, useT } from "../../i18n/I18nProvider";

/** Titre stocké par le serveur pour la notification posée à la publication d'une épreuve (messages.TITRE_PUBLICATION). */
const TITRE_PUBLICATION_STOCKE = "Nouvelle épreuve disponible";

/** Types proposés pour une notification — libellés d'interface, codes
 * stockés côté serveur. `nouvelle_epreuve` est aussi posé automatiquement
 * à la publication d'épreuve. Le champ reste une SAISIE LIBRE (EditableSelect)
 * : l'admin peut taper un type hors liste, qui sera mémorisé en base. */
const types = () => [
  { value: "information", label: tStatic("adm_notif.type_information") },
  { value: "nouvelle_epreuve", label: tStatic("adm_notif.type_nouvelle_epreuve") },
  { value: "modification", label: tStatic("adm_notif.type_modification") },
  { value: "maintenance", label: tStatic("adm_notif.type_maintenance") },
];

const typeLabel = (value: string) => types().find((x) => x.value === value)?.label ?? value;

interface Formulaire {
  titre: string;
  message: string;
  type: string;
  actif: boolean;
}

const FORMULAIRE_VIDE: Formulaire = { titre: "", message: "", type: "information", actif: true };

/** Notifications diffusées à tous les utilisateurs : création, modification,
 *  activation/désactivation et suppression. Le lien d'épreuve (optionnel)
 *  propose un « aller à l'épreuve » dans la cloche des élèves. */
export function NotificationsPanel({ token }: { token: string }) {
  const t = useT();
  const { showToast } = useToast();
  const [q, setQ] = useState("");
  const [typeFiltre, setTypeFiltre] = useState("");
  const [etat, setEtat] = useState("");
  const liste = useListePaginee<NotificationAdmin>({
    chemin: "/api/admin/notifications",
    params: { q: q.trim(), type: typeFiltre || undefined, actif: etat === "" ? undefined : etat === "actives" },
    token,
  });
  const notif = liste.items;
  const filtre = q.trim() !== "" || typeFiltre !== "" || etat !== "";
  const [edition, setEdition] = useState<{ id: string | null; form: Formulaire } | null>(null);

  const load = () => void liste.recharger();

  async function sauvegarder(id: string | null, form: Formulaire) {
    try {
      if (id === null) {
        await api.post("/api/admin/notifications", { ...form }, authHeaders(token));
        showToast(t("adm_notif.notification_creee"), "success");
      } else {
        await api.put(`/api/admin/notifications/${id}`, { ...form }, authHeaders(token));
        showToast(t("adm_notif.notification_mise_a_jour"), "success");
      }
      setEdition(null);
      load();
    } catch {
      showToast(t("adm_notif.echec_de_l_enregistrement_de"), "error");
    }
  }

  async function basculer(n: NotificationAdmin) {
    try {
      await api.post(`/api/admin/notifications/${n.id}/toggle`, undefined, authHeaders(token));
      showToast(n.actif ? t("adm_notif.notification_desactivee") : t("adm_notif.notification_activee"), "success");
      load();
    } catch {
      showToast(t("adm_notif.echec_de_l_activation_de"), "error");
    }
  }

  async function supprimer(n: NotificationAdmin) {
    try {
      await api.del(`/api/admin/notifications/${n.id}`, authHeaders(token));
      showToast(t("adm_notif.notification_supprimee"), "success");
      load();
    } catch {
      showToast(t("adm_notif.echec_de_la_suppression_de"), "error");
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-serif-brand text-lg">{t("nav.notifications")}</h2>
        <button
          type="button"
          onClick={() => setEdition(edition === null ? { id: null, form: FORMULAIRE_VIDE } : null)}
          className="flex min-h-[40px] items-center gap-1.5 rounded-full border border-ink-soft/25 px-4 text-sm"
        >
          {edition === null ? (
            <>
              <Plus size={15} strokeWidth={1.75} aria-hidden="true" />
              {t("adm_notif.nouvelle_notification")}
            </>
          ) : (
            <>
              <X size={15} strokeWidth={1.75} aria-hidden="true" />
              {t("common.cancel")}
            </>
          )}
        </button>
      </div>

      {edition && (
        <FormulaireNotification
          form={edition.form}
          onFormChange={(form) => setEdition({ ...edition, form })}
          onSave={() => sauvegarder(edition.id, edition.form)}
          optionTypes={typesProposables(notif)}
        />
      )}

      <BarreFiltres
        q={q}
        onQ={setQ}
        etiquette={t("adm_notif.search")}
        resume={notif ? t("adm_list.shown", { n: notif.length }) : undefined}
      >
        <FiltreSelect
          etiquette={t("adm_notif.type")}
          valeur={typeFiltre}
          onChange={setTypeFiltre}
          options={[{ value: "", label: t("adm_notif.all_types") }, ...typesProposables(notif)]}
        />
        <FiltreSelect
          etiquette={t("adm_notif.etat")}
          valeur={etat}
          onChange={setEtat}
          options={[
            { value: "", label: t("adm_notif.all_states") },
            { value: "actives", label: t("profile.active") },
            { value: "inactives", label: t("adm_notif.inactive") },
          ]}
        />
      </BarreFiltres>

      {liste.erreur && (
        <div role="alert" className="rounded-lg border border-correction/30 bg-correction-soft p-5 text-sm text-correction">
          <p>{t("adm_notif.les_notifications_n_ont_pas")}</p>
          <button type="button" onClick={load} className="mt-2 underline">
            {t("common.retry")}
          </button>
        </div>
      )}
      {!notif && !liste.erreur && <ListeSqueleton />}
      {notif && notif.length === 0 && edition === null && (
        <div className="rounded-lg border border-ink-soft/15 bg-paper-raised p-5 text-sm text-slate">
          {filtre ? t("adm_list.none_filtered") : t("adm_notif.aucune_notification_creez_la_premiere")}
        </div>
      )}
      {notif && notif.length > 0 && (
        <ZoneDefilante etiquette={t("nav.notifications")}>
          {notif.map((n) => (
            <div
              key={n.id}
              className={`rounded-lg border bg-paper-raised p-4 ${
                n.actif ? "border-ink-soft/15" : "border-ink-soft/15 opacity-60"
              }`}
            >
              <div className="flex flex-wrap items-center gap-2">
                <Bell size={15} strokeWidth={1.75} aria-hidden="true" className="text-ink-soft" />
                {/* Affichage seulement : le titre de la notification AUTOMATIQUE de publication est stocké en français (côté élève il est
                    traduit à la lecture) ; le formulaire de modification garde la valeur stockée. */}
                <p className="font-medium">{n.titre === TITRE_PUBLICATION_STOCKE ? t("adm_notif.titre_publication") : n.titre}</p>
                <span
                  className={`rounded-full px-2.5 py-0.5 font-mono-tag text-[10px] ${
                    n.actif ? "bg-valide-soft text-valide" : "bg-correction-soft text-correction"
                  }`}
                >
                  {n.actif ? t("profile.active") : t("adm_notif.inactive")}
                </span>
                <span className="rounded-full bg-highlight-soft px-2.5 py-0.5 font-mono-tag text-[10px] text-highlight-text">
                  {typeLabel(n.type)}
                </span>
              </div>
              {n.message && <p className="mt-2 text-sm text-ink-soft">{t("typo.open_quote")}{n.message}{t("typo.close_quote")}</p>}
              <p className="mt-2 font-mono-tag text-[10px] text-slate">
                {n.epreuve_id ? t("adm_notif.epreuve_liee") : ""}
                {formatRelativeTime(n.created_at)}
              </p>
              <div className="mt-3 flex flex-wrap gap-2">
                <button
                  type="button"
                  onClick={() =>
                    setEdition({ id: n.id, form: { titre: n.titre, message: n.message, type: n.type, actif: n.actif } })
                  }
                  className="min-h-[40px] rounded-full border border-ink-soft/25 px-4 text-xs"
                >
                  {t("profile.modifier")}
                </button>
                <button
                  type="button"
                  onClick={() => basculer(n)}
                  className={`min-h-[40px] rounded-full border px-4 text-xs font-medium ${
                    n.actif
                      ? "border-correction/40 text-correction hover:bg-correction-soft/40"
                      : "border-valide/40 text-valide hover:bg-valide-soft/40"
                  }`}
                >
                  {n.actif ? t("adm_notif.desactiver") : t("adm_notif.activate")}
                </button>
                <button
                  type="button"
                  onClick={() => supprimer(n)}
                  className="flex min-h-[40px] items-center gap-1.5 rounded-full border border-correction/40 px-4 text-xs text-correction hover:bg-correction-soft/40"
                >
                  <Trash2 size={13} strokeWidth={1.75} aria-hidden="true" />
                  {t("profile.supprimer")}
                </button>
              </div>
            </div>
          ))}
          <PiedListe aSuite={liste.aSuite} enCours={liste.enCours} onPlus={() => void liste.chargerPlus()} />
        </ZoneDefilante>
      )}
    </div>
  );
}

/** Types proposés dans la liste déroulante : les usuels + ceux déjà
 * utilisés par des notifications existantes (un type saisi librement
 * précédemment reste proposé la fois suivante). */
function typesProposables(notif: NotificationAdmin[] | null): { value: string; label: string }[] {
  const vus = new Set<string>(types().map((t) => t.value));
  const extra = new Set<string>();
  for (const n of notif ?? []) {
    if (n.type && !vus.has(n.type)) extra.add(n.type);
  }
  return [...types(), ...[...extra].map((t) => ({ value: t, label: t }))];
}

/** Formulaire de création / modification d'une notification. */
function FormulaireNotification({
  form,
  onFormChange,
  onSave,
  optionTypes,
}: {
  form: Formulaire;
  onFormChange: (f: Formulaire) => void;
  onSave: () => void;
  optionTypes: { value: string; label: string }[];
}) {
  const t = useT();
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        if (form.titre.trim()) onSave();
      }}
      className="space-y-3 rounded-lg border border-ink-soft/20 bg-paper-raised p-4"
    >
      <Field
        label={t("adm_notif.titre_obligatoire")}
        value={form.titre}
        onChange={(titre) => onFormChange({ ...form, titre })}
        placeholder={t("adm_notif.ex_nouvelle_epreuve_disponible")}
      />
      <div>
        <label htmlFor="notification-message" className="mb-1 block font-mono-tag text-[10px] text-ink-soft">
          {t("adm_notif.message")}
        </label>
        <textarea
          id="notification-message"
          rows={3}
          value={form.message}
          onChange={(e) => onFormChange({ ...form, message: e.target.value })}
          placeholder={t("adm_notif.detail_de_la_notification_optionnel")}
          className="w-full rounded-[2px] border border-ink-soft/25 bg-paper p-3 text-sm"
        />
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        <EditableSelect
          label={t("adm_notif.type")}
          value={form.type}
          onChange={(type) => onFormChange({ ...form, type })}
          options={optionTypes}
        />
        <Select
          label={t("adm_notif.etat")}
          value={form.actif ? "oui" : "non"}
          onChange={(v) => onFormChange({ ...form, actif: v === "oui" })}
          options={[
            { value: "oui", label: t("adm_notif.active_visible") },
            { value: "non", label: t("adm_notif.inactive_masquee") },
          ]}
        />
      </div>
      <button
        type="submit"
        disabled={!form.titre.trim()}
        className="min-h-[44px] rounded-full bg-ink px-5 text-sm font-medium text-paper disabled:opacity-40"
      >
        {t("common.save")}
      </button>
    </form>
  );
}