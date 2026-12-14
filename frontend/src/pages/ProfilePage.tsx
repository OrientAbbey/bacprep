import {
  Activity,
  Bot,
  BookOpen,
  Calendar,
  CheckCircle2,
  Coins,
  Copy,
  CreditCard,
  Database,
  Edit3,
  FileText,
  GraduationCap,
  LogIn,
  Pencil,
  Plus,
  ShieldCheck,
  StickyNote,
  Trash2,
} from "lucide-react";
import type { ComponentType, ReactNode } from "react";
import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import type { ActiviteItem, BanqueGenerationResume, Note, SubscriptionOut } from "../api/types";
import { useAuth, type User } from "../shared/auth/AuthProvider";
import { ChangerPhoto } from "../features/compte/ui/ChangerPhoto";
import { ConfirmDialog } from "../shared/ui/ConfirmDialog";
import { NoteEditor } from "../shared/ui/NoteEditor";
import { PhotoProfil } from "../shared/ui/PhotoProfil";
import { libelleActivite } from "../features/compte/lib/activite";
import { gainProchaineConnexion, libelleMouvementAK, type MouvementAK } from "../features/abonnements/lib/ak";
import {
  DIMENSIONS_EPREUVE,
  FILTRES_VIDES,
  filtrerEpreuves,
  nbFiltresActifs,
  optionsFiltres,
  type DimensionEpreuve,
  type FiltresEpreuves,
} from "../features/entrainement";
import { copierTexte } from "../shared/lib/pressePapiers";
import { Skeleton } from "../shared/ui/Skeleton";
import { useToast } from "../shared/ui/Toast";
import { CLASSES_SECONDAIRE, NIVEAUX, classeLabel } from "../shared/lib/referentiel";
import { formatRelativeTime } from "../shared/lib/time";
import { locale, t, tDynamique } from "../i18n";

interface Profil {
  email: string;
  nom: string;
  /** Identifiant public dictable (« CC-26-A7K3M9 »), `null` sur les comptes
   * antérieurs à la migration de novembre 2026 non encore rétrofillés. */
  matricule: string | null;
  niveau: string | null;
  classe: string | null;
  etablissement: string | null;
  membre_depuis: string;
  abonnements: SubscriptionOut[];
  total_depense_fcfa: number;
  /** Monnaie interne : solde (cache d'affichage), série de connexions et
   * derniers mouvements (le journal fait foi côté serveur). */
  solde_ak: number;
  ak_serie_jours: number;
  ak_dernier_jour: string | null;
  ak_mouvements: MouvementAK[];
}

/** Le profil peut arriver SANS certains tableaux (réponse encore servie par
 * le cache du service worker d'une version antérieure du serveur) : on
 * normalise une fois, à l'entrée, pour qu'aucun écran ne casse sur
 * `undefined.length`. */
function normaliserProfil(p: Profil): Profil {
  return {
    ...p,
    abonnements: Array.isArray(p.abonnements) ? p.abonnements : [],
    ak_mouvements: Array.isArray(p.ak_mouvements) ? p.ak_mouvements : [],
  };
}

const ICONE_ACTIVITE: Record<string, typeof Activity> = {
  connexion: LogIn,
  consultation: GraduationCap,
  abonnement: Plus,
  paiement: CreditCard,
  note: StickyNote,
  discussion_ia: Bot,
};

type OngletProfil = "abonnements" | "epreuves" | "notes" | "activite" | "donnees";

const ONGLETS_PROFIL: [OngletProfil, string][] = [
  ["abonnements", t("Abonnements")],
  ["epreuves", t("Mes épreuves")],
  ["notes", t("Mes notes")],
  ["activite", t("Activité")],
  ["donnees", t("Confidentialité")],
];

/** Profil de l'utilisateur : identité, abonnements, activité et export/suppression de compte. */
export function ProfilePage() {
  const [profil, setProfil] = useState<Profil | null>(null);
  const [notes, setNotes] = useState<Note[]>([]);
  const [activite, setActivite] = useState<ActiviteItem[]>([]);
  // « Mes épreuves » : métadonnées seules (jamais le sujet ni le corrigé),
  // filtrées localement par classe, spécialité, matière et difficulté.
  const [epreuves, setEpreuves] = useState<BanqueGenerationResume[]>([]);
  const [filtresEpreuves, setFiltresEpreuves] = useState<FiltresEpreuves>(FILTRES_VIDES);
  const [onglet, setOnglet] = useState<OngletProfil>("abonnements");
  const [noteEdition, setNoteEdition] = useState<Note | null>(null);
  const [erreurChargement, setErreurChargement] = useState(false);
  // Confirmation en attente : annule l'abonnement ou supprime une note.
  // Le `tone` voyage AVEC la confirmation : un drapeau global était
  // obligatoire parce que les deux confirmations le partageaient, et il
  // restait figé à `true` après le premier usage — la branche « default »
  // était morte et une confirmation non destructive aurait été peinte en
  // rouge. Chaque confirmation choisit désormais sa propre couleur.
  const [confirmation, setConfirmation] = useState<{
    titre: string;
    message: string;
    tone: "default" | "danger";
    action: () => void | Promise<void>;
  } | null>(null);
  // Formulaire d'infos étendues (édition locale, sauvegarde explicite).
  const [form, setForm] = useState({ nom: "", niveau: "", classe: "", etablissement: "" });
  const [formOuvert, setFormOuvert] = useState(false);
  const [savingProfil, setSavingProfil] = useState(false);
  const { logout, user, refreshUser } = useAuth();
  const { showToast } = useToast();
  // Consentement : réglages locaux, synchronisés au compte (révocables à
  // tout moment — pratique RGPD).
  const [consentIa, setConsentIa] = useState<boolean>(user?.consent_ia !== false);
  const [consentNotes, setConsentNotes] = useState<boolean>(user?.consent_notes !== false);
  const [savingConsent, setSavingConsent] = useState(false);
  const tabRefs = useRef<Map<OngletProfil, HTMLButtonElement>>(new Map());

  // Navigation clavier des onglets (WAI-ARIA) : flèches, Home/End.
  function onTabKeyDown(e: KeyboardEvent<HTMLButtonElement>) {
    const index = ONGLETS_PROFIL.findIndex(([v]) => v === onglet);
    let nextIndex: number;
    if (e.key === "ArrowRight") nextIndex = (index + 1) % ONGLETS_PROFIL.length;
    else if (e.key === "ArrowLeft") nextIndex = (index - 1 + ONGLETS_PROFIL.length) % ONGLETS_PROFIL.length;
    else if (e.key === "Home") nextIndex = 0;
    else if (e.key === "End") nextIndex = ONGLETS_PROFIL.length - 1;
    else return;
    e.preventDefault();
    const [valeur] = ONGLETS_PROFIL[nextIndex];
    setOnglet(valeur);
    tabRefs.current.get(valeur)?.focus();
  }

  function applyProfil(p: Profil) {
    setProfil(normaliserProfil(p));
    setForm({
      nom: p.nom ?? "",
      niveau: p.niveau ?? "",
      classe: p.classe ?? "",
      etablissement: p.etablissement ?? "",
    });
  }

  async function refresh() {
    try {
      applyProfil(await api.get<Profil>("/api/me/profil"));
      if (onglet === "epreuves") setEpreuves(await chargerEpreuves());
      if (onglet === "notes") setNotes(await api.get<Note[]>("/api/me/notes"));
      if (onglet === "activite") setActivite(await api.get<ActiviteItem[]>("/api/me/activite"));
      setErreurChargement(false);
    } catch {
      setErreurChargement(true);
    }
  }

  async function chargerEpreuves(): Promise<BanqueGenerationResume[]> {
    const r = await api.get<{ generations: BanqueGenerationResume[] }>("/api/banque/generations");
    return Array.isArray(r.generations) ? r.generations : [];
  }

  // Charge le profil au montage, et notes/activité à chaque changement
  // d'onglet. AbortController : un onglet changé (ou un démontage) pendant
  // un aller-retour annule la requête — pas de setState sur composant
  // sorti de l'arbre (É23).
  useEffect(() => {
    const ac = new AbortController();
    api
      .get<Profil>("/api/me/profil", undefined, ac.signal)
      .then(applyProfil)
      .catch(() => {
        if (!ac.signal.aborted) setErreurChargement(true);
      });
    return () => ac.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    const ac = new AbortController();
    if (onglet === "epreuves")
      api
        .get<{ generations: BanqueGenerationResume[] }>("/api/banque/generations", undefined, ac.signal)
        .then((r) => setEpreuves(Array.isArray(r.generations) ? r.generations : []))
        .then(() => setErreurChargement(false))
        .catch(() => {
          if (!ac.signal.aborted) setErreurChargement(true);
        });
    if (onglet === "notes")
      api
        .get<Note[]>("/api/me/notes", undefined, ac.signal)
        .then(setNotes)
        .then(() => setErreurChargement(false))
        .catch(() => {
          if (!ac.signal.aborted) setErreurChargement(true);
        });
    if (onglet === "activite")
      api
        .get<ActiviteItem[]>("/api/me/activite", undefined, ac.signal)
        .then(setActivite)
        .then(() => setErreurChargement(false))
        .catch(() => {
          if (!ac.signal.aborted) setErreurChargement(true);
        });
    return () => ac.abort();
  }, [onglet]);

  async function saveProfil() {
    setSavingProfil(true);
    try {
      await api.put("/api/me/profil", form);
      setFormOuvert(false);
      await api
        .get<Profil>("/api/me/profil")
        .then(applyProfil)
        .catch(() => setErreurChargement(true));
    } catch {
      // Avant : try/finally sans catch — un échec laissait la modale
      // ouverte sans aucun retour.
      showToast(t("Le profil n'a pas pu être enregistré — réessaie."), "error");
    } finally {
      setSavingProfil(false);
    }
  }

  function cancel(subId: string) {
    setConfirmation({
      titre: t("Annuler cet abonnement ?"),
      message: t("L'accès sera révoqué immédiatement."),
      tone: "danger",
      action: async () => {
        try {
          await api.post(`/api/subscriptions/${subId}/cancel`);
          await refresh();
        } catch {
          showToast(t("L'annulation a échoué — réessaie."), "error");
        }
      },
    });
  }

  function deleteNote(id: string) {
    setConfirmation({
      titre: t("Supprimer cette note ?"),
      message: t("Supprimer définitivement cette note ?"),
      tone: "danger",
      action: async () => {
        try {
          await api.del(`/api/me/notes/${id}`);
          setNotes((prev) => prev.filter((n) => n.id !== id));
        } catch {
          showToast(t("La note n'a pas pu être supprimée — réessaie."), "error");
        }
      },
    });
  }

  function deleteEpreuve(id: string) {
    setConfirmation({
      titre: t("Supprimer cette épreuve ?"),
      message: t(
        "L'épreuve et son corrigé seront supprimés définitivement. Les AK dépensés ne sont pas remboursés.",
      ),
      tone: "danger",
      action: async () => {
        try {
          await api.del(`/api/banque/generations/${id}`);
          setEpreuves((prev) => prev.filter((e) => e.generation_id !== id));
          showToast(t("Épreuve supprimée."), "success");
        } catch {
          showToast(t("L'épreuve n'a pas pu être supprimée — réessaie."), "error");
        }
      },
    });
  }

  async function saveConsentement(ia: boolean, notesOk: boolean) {
    setSavingConsent(true);
    try {
      await api.put("/api/me/consentement", { partage_conversations_ia: ia, partage_notes: notesOk });
      await refreshUser();
      showToast(t("Choix de confidentialité mis à jour."), "success");
    } catch {
      showToast(t("Le choix n'a pas pu être enregistré — réessaie."), "error");
    } finally {
      setSavingConsent(false);
    }
  }

  if (!profil)
    return erreurChargement ? (
      <div className="space-y-6">
        <ErreurChargement onReessayer={refresh} />
      </div>
    ) : (
      <div role="status" aria-busy="true" className="grid grid-cols-1 gap-6 lg:grid-cols-[300px_1fr]">
        <div className="space-y-4">
          <div className="rounded-lg border border-ink-soft/15 bg-paper-raised p-6">
            <div className="flex items-center gap-4">
              <Skeleton className="h-14 w-14 rounded-full" />
              <div className="flex-1 space-y-2">
                <Skeleton className="h-6 w-1/2" />
                <Skeleton className="h-3 w-2/3" />
              </div>
            </div>
            <Skeleton className="mt-3 h-3 w-1/3" />
          </div>
        </div>
        <div className="space-y-3">
          <Skeleton className="h-10 w-48 rounded-full" />
          <div className="h-28 rounded-lg border border-ink-soft/15 bg-paper-raised" />
        </div>
      </div>
    );

  return (
    <div className="grid grid-cols-1 gap-6 lg:grid-cols-[300px_1fr]">
      {/* Colonne identité/résumé (sticky sur lg) : avatar, nom, classe,
          statut d'abonnement, dépense — et infos étendues. */}
      <aside className="h-fit lg:sticky lg:top-24">
      <div className="rounded-lg border border-ink-soft/15 bg-paper-raised p-6">
        <div className="flex items-center gap-4">
          <div
            aria-hidden="true"
            className="flex h-14 w-14 shrink-0 items-center justify-center rounded-full bg-ink font-mono-tag text-lg font-semibold text-paper"
          >
            <PhotoProfil nom={profil.nom} version={user?.avatar_version} />
          </div>
          <div className="min-w-0">
            <h1 className="font-serif-brand text-2xl">{profil.nom}</h1>
            <p className="text-sm text-ink-soft">{profil.email}</p>
          </div>
        </div>
        <ChangerPhoto avecPhoto={!!user?.avatar_version} onChange={refreshUser} />
        {profil.matricule ? (
          <p className="mt-3 flex items-center gap-2 text-sm text-slate">
            <span className="font-mono-tag text-[10px] uppercase text-ink-soft">{t("Matricule")}</span>
            <span className="font-mono-tag text-sm text-ink">{profil.matricule}</span>
            <button
              type="button"
              onClick={async () => {
                const ok = await copierTexte(profil.matricule ?? "");
                showToast(ok ? t("Copié ✓") : t("Échec de la copie"), ok ? "success" : "error");
              }}
              aria-label={t("Copier le matricule")}
              title={t("Copier le matricule")}
              className="relative p-1 text-ink-soft hover:text-ink after:absolute after:-inset-[9px] after:rounded-full after:content-['']"
            >
              <Copy size={13} strokeWidth={1.75} aria-hidden="true" />
            </button>
          </p>
        ) : null}
        {profil.abonnements.length > 0 ? (
          <span className="mt-3 inline-flex items-center gap-1.5 rounded-full bg-valide px-3 py-1 font-mono-tag text-[10px] text-paper">
            <CheckCircle2 size={11} strokeWidth={2} aria-hidden="true" />
            {profil.abonnements.length > 1
              ? t("{n} abonnements actifs", { n: profil.abonnements.length })
              : t("{n} abonnement actif", { n: profil.abonnements.length })}
          </span>
        ) : null}
        <p className="mt-3 text-sm text-slate">
          {t("Membre depuis le {d}", { d: new Date(profil.membre_depuis).toLocaleDateString(locale()) })}
        </p>
        <p className="mt-1 text-sm text-slate">
          {t("Total dépensé : {n} FCFA", { n: profil.total_depense_fcfa })}
        </p>

        {/* Infos étendues (optionnelles) : niveau, classe, établissement. */}
        {formOuvert ? (
          <form
            onSubmit={(e) => {
              e.preventDefault();
              saveProfil();
            }}
            className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2"
          >
            <label className="block">
              <span className="mb-1 block font-mono-tag text-[10px] text-ink-soft">{t("Nom")}</span>
              <input
                value={form.nom}
                onChange={(e) => setForm((f) => ({ ...f, nom: e.target.value }))}
                className="min-h-[44px] w-full rounded-[2px] border border-ink-soft/25 bg-paper-raised px-3 text-sm"
              />
            </label>
            <label className="block">
              <span className="mb-1 block font-mono-tag text-[10px] text-ink-soft">{t("Établissement")}</span>
              <input
                value={form.etablissement}
                onChange={(e) => setForm((f) => ({ ...f, etablissement: e.target.value }))}
                placeholder={t("ex. Collège/CUSS de Yaoundé")}
                className="min-h-[44px] w-full rounded-[2px] border border-ink-soft/25 bg-paper-raised px-3 text-sm"
              />
            </label>
            <label className="block">
              <span className="mb-1 block font-mono-tag text-[10px] text-ink-soft">{t("Niveau")}</span>
              <select
                value={form.niveau}
                onChange={(e) => setForm((f) => ({ ...f, niveau: e.target.value }))}
                className="min-h-[44px] w-full rounded-[2px] border border-ink-soft/25 bg-paper-raised px-3 text-sm"
              >
                <option value="">—</option>
                {NIVEAUX.map((n) => (
                  <option key={n.code} value={n.code}>
                    {n.label}
                  </option>
                ))}
              </select>
            </label>
            <label className="block">
              <span className="mb-1 block font-mono-tag text-[10px] text-ink-soft">{t("Classe")}</span>
              <select
                value={form.classe}
                onChange={(e) => setForm((f) => ({ ...f, classe: e.target.value }))}
                className="min-h-[44px] w-full rounded-[2px] border border-ink-soft/25 bg-paper-raised px-3 text-sm"
              >
                <option value="">—</option>
                {CLASSES_SECONDAIRE.map((c) => (
                  <option key={c.code} value={c.code}>
                    {c.label}
                  </option>
                ))}
              </select>
            </label>
            <div className="col-span-2 flex gap-2">
              <button
                type="submit"
                disabled={savingProfil}
                className="min-h-[44px] rounded-full bg-ink px-5 text-sm font-medium text-paper disabled:opacity-50"
              >
                {savingProfil ? t("Enregistrement…") : t("Enregistrer")}
              </button>
              <button
                type="button"
                onClick={() => setFormOuvert(false)}
                className="min-h-[44px] rounded-full border border-ink-soft/25 px-4 text-sm text-ink-soft"
              >
                {t("Annuler")}
              </button>
            </div>
          </form>
        ) : (
          <div className="mt-3 flex flex-wrap items-center gap-2 text-sm">
            {profil.niveau && <span className="font-mono-tag text-[10px] text-slate">{t("NIVEAU {n}", { n: profil.niveau })}</span>}
            {profil.classe && (
              <span className="rounded-full border border-ink-soft/25 px-2.5 py-1 text-xs">
                {classeLabel(profil.classe)}
              </span>
            )}
            {profil.etablissement && <span className="text-xs text-ink-soft">{profil.etablissement}</span>}
            <button
              type="button"
              onClick={() => setFormOuvert(true)}
              className="ml-auto flex min-h-[44px] items-center gap-1.5 rounded-full border border-ink-soft/25 px-3 text-xs text-ink-soft hover:border-highlight/50"
            >
              <Pencil size={12} strokeWidth={1.75} aria-hidden="true" />
              {profil.classe || profil.etablissement ? "Modifier" : t("Compléter mes infos")}
            </button>
          </div>
        )}

        <button
          onClick={logout}
          className="mt-4 min-h-[44px] rounded-full border border-correction/40 px-5 text-sm font-medium text-correction"
        >
          {t("Se déconnecter")}
        </button>
      </div>

      {/* Carte « Solde AK » : monnaie interne gagnée en revenant chaque jour,
          dépensée sur les formules. Le journal (10 derniers mouvements) est
          la contrepartie visible de la source de vérité côté serveur. */}
      <CarteSoldeAK
        solde={profil.solde_ak}
        serie={profil.ak_serie_jours}
        dernierJour={profil.ak_dernier_jour}
        mouvements={profil.ak_mouvements}
      />
      </aside>

      {/* Colonne principale : onglets abonnements / notes / activité /
          confidentialité, puis le panneau correspondant. */}
      <section className="min-w-0 space-y-6">
      {/* Onglets : abonnements / notes / activité / confidentialité */}
      {erreurChargement && <ErreurChargement onReessayer={refresh} />}
      <div
        role="tablist"
        aria-label={t("Sections du profil")}
        className="flex w-fit flex-wrap gap-1 rounded-full border border-ink-soft/20 p-1 font-mono-tag text-[10px]"
      >
        {ONGLETS_PROFIL.map(([v, label]) => (
          <button
            key={v}
            id={`onglet-${v}`}
            type="button"
            role="tab"
            aria-selected={onglet === v}
            aria-controls={`panneau-${v}`}
            tabIndex={onglet === v ? 0 : -1}
            ref={(el) => {
              if (el) tabRefs.current.set(v, el);
              else tabRefs.current.delete(v);
            }}
            onClick={() => setOnglet(v)}
            onKeyDown={onTabKeyDown}
            className={`min-h-[44px] rounded-full px-4 py-1.5 ${onglet === v ? "bg-ink text-paper" : "text-ink-soft"}`}
          >
            {label}
          </button>
        ))}
      </div>

      <div
        key={onglet}
        id={`panneau-${onglet}`}
        role="tabpanel"
        aria-labelledby={`onglet-${onglet}`}
      >

      {onglet === "abonnements" && <PanneauAbonnements abonnements={profil.abonnements} onAnnuler={cancel} />}

      {onglet === "epreuves" && (
        <PanneauEpreuves
          epreuves={epreuves}
          filtres={filtresEpreuves}
          onFiltres={setFiltresEpreuves}
          onSupprimer={deleteEpreuve}
        />
      )}

      {onglet === "notes" && (
        <PanneauNotes notes={notes} onEditer={setNoteEdition} onSupprimer={deleteNote} />
      )}

      {onglet === "activite" && <PanneauActivite activite={activite} />}

      {onglet === "donnees" && user && (
        <PanneauDonnees
          user={user}
          consentIa={consentIa}
          consentNotes={consentNotes}
          onConsentIa={setConsentIa}
          onConsentNotes={setConsentNotes}
          savingConsent={savingConsent}
          onSauver={() => saveConsentement(consentIa, consentNotes)}
        />
      )}
      </div>
      </section>

      {noteEdition && (
        <NoteEditor
          epreuveId={noteEdition.epreuve_id}
          note={noteEdition}
          onClose={() => setNoteEdition(null)}
          onSaved={() =>
            api
              .get<Note[]>("/api/me/notes")
              .then(setNotes)
              .catch(() => setErreurChargement(true))
          }
        />
      )}

      {confirmation && (
        <ConfirmDialog
          tone={confirmation.tone}
          title={confirmation.titre}
          message={confirmation.message}
          onConfirm={confirmation.action}
          onClose={() => setConfirmation(null)}
        />
      )}
    </div>
  );
}

/** Pastille de portée d'un abonnement : icône + libellé + valeur couverte. */
function PuceAbonnement({
  icone: Icon,
  label,
  valeur,
}: {
  icone: ComponentType<{ size?: number; strokeWidth?: number; className?: string }>;
  label: string;
  valeur: string;
}) {
  return (
    <span
      title={t("{label} : {valeur}", { label, valeur })}
      className="flex items-center gap-1.5 rounded-full border border-ink-soft/20 bg-paper px-2.5 py-1 text-xs text-ink-soft"
    >
      <Icon size={12} strokeWidth={1.75} aria-hidden="true" className="shrink-0 text-highlight-text" />
      <span className="font-mono-tag text-[10px] text-slate">{label.toUpperCase()}</span>
      <span className="max-w-[180px] truncate font-medium text-ink">{valeur}</span>
    </span>
  );
}

/** Bandeau d'erreur de chargement, avec bouton Réessayer. */
function ErreurChargement({ onReessayer }: { onReessayer: () => void }) {
  return (
    <div
      role="alert"
      className="rounded-lg border border-correction/30 bg-correction-soft/40 p-4 text-sm"
    >
      <p className="font-medium text-ink">{t("Le chargement a échoué.")}</p>
      <p className="mt-1 text-ink-soft">{t("Vérifie ta connexion puis réessaie.")}</p>
      <button
        type="button"
        onClick={onReessayer}
        className="mt-3 min-h-[44px] rounded-full border border-correction/40 px-5 text-sm font-medium text-correction hover:bg-correction-soft/40"
      >
        {t("Réessayer")}
      </button>
    </div>
  );
}

/** Carte « Solde AK » du profil : solde, série de connexions en cours, gain
 * annoncé pour la prochaine visite et les 10 derniers mouvements. Le journal
 * est la source de vérité comptable côté serveur (`ak_mouvements`) : le solde
 * affiché n'est qu'un cache, on montre donc d'où il vient. */
function CarteSoldeAK({
  solde,
  serie,
  dernierJour,
  mouvements = [],
}: {
  solde: number;
  serie: number;
  dernierJour: string | null;
  mouvements?: MouvementAK[];
}) {
  const prochainGain = gainProchaineConnexion(serie, dernierJour);
  return (
    <div className="mt-4 rounded-lg border border-ink-soft/15 bg-paper-raised p-6">
      <div className="flex items-center gap-2">
        <Coins size={14} strokeWidth={1.75} aria-hidden="true" className="text-highlight-text" />
        <h2 className="font-mono-tag text-[10px] uppercase text-ink-soft">{t("Solde AK")}</h2>
      </div>
      <p className="mt-2 font-serif-brand text-3xl text-ink">
        {t("{n} AK", { n: solde })}
      </p>
      <p className="mt-1 text-sm text-slate">
        {serie > 1 ? t("Série de connexion : {n} jours", { n: serie }) : t("Série de connexion : {n} jour", { n: serie })}
      </p>
      <p className="text-xs text-ink-soft">{t("Prochaine connexion : +{n} AK", { n: prochainGain })}</p>
      <p className="mt-1 text-xs text-ink-soft">{t("Un jour manqué remet la série au jour 1.")}</p>

      <h3 className="mt-4 font-mono-tag text-[10px] uppercase text-ink-soft">{t("Derniers mouvements AK")}</h3>
      {mouvements.length === 0 ? (
        <p className="mt-2 text-sm text-slate">{t("Aucun mouvement pour l'instant")}</p>
      ) : (
        <ul className="mt-2 space-y-1.5">
          {mouvements.slice(0, 10).map((m) => (
            <li key={m.id} className="flex items-baseline justify-between gap-2 text-xs">
              <span className="min-w-0 truncate text-ink-soft">{libelleMouvementAK(m.motif)}</span>
              <span className="shrink-0 font-mono-tag text-ink">
                {m.montant > 0 ? `+${m.montant}` : m.montant} AK
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/** Panneau « Abonnements » : liste des abonnements actifs avec fenêtre de
 * validité et portée. Extrait de ProfilePage (É20) — pur affichage,
 * l'annulation (bouton en bas de carte) reste gérée par la page via
 * `onAnnuler` (ConfirmDialog). */
function PanneauAbonnements({
  abonnements,
  onAnnuler,
}: {
  abonnements: SubscriptionOut[];
  onAnnuler: (id: string) => void;
}) {
  if (abonnements.length === 0) {
    return (
      <div className="rounded-lg border border-dashed border-ink-soft/25 bg-paper-raised p-6 text-center">
        <p className="text-sm text-ink-soft">{t("Aucun abonnement actif pour l'instant.")}</p>
        <Link
          to="/abonnement"
          className="mt-3 inline-flex min-h-[44px] items-center rounded-full bg-ink px-5 text-sm font-medium text-paper hover:opacity-90"
        >
          {t("Découvrir les forfaits")}
        </Link>
      </div>
    );
  }
  return (
    <div className="space-y-4">
      {abonnements.map((s) => {
        // Fenêtre de validité : jours restants + progression (bornée 0-100).
        const debut = new Date(s.start_date).getTime();
        const fin = new Date(s.end_date).getTime();
        const maintenant = Date.now();
        const joursRestants = Math.max(0, Math.ceil((fin - maintenant) / 86_400_000));
        const progression = Math.min(100, Math.max(0, ((maintenant - debut) / Math.max(1, fin - debut)) * 100));
        const expireBientot = joursRestants <= 14;
        return (
          <div key={s.id} className="overflow-hidden rounded-lg border border-ink-soft/15 bg-paper-raised shadow-sm">
            {/* Bandeau : portée + statut */}
            <div className="flex flex-wrap items-center justify-between gap-2 bg-highlight-soft/60 px-4 py-3">
              <div className="min-w-0">
                <p className="font-mono-tag text-[10px] text-ink-soft">{t("ABONNEMENT ACTIF")}</p>
                <p className="truncate font-serif-brand text-lg leading-tight">{tDynamique(s.scope_label)}</p>
              </div>
              <span className="flex shrink-0 items-center gap-1 rounded-full bg-valide px-2.5 py-1 font-mono-tag text-[10px] text-paper">
                <CheckCircle2 size={11} strokeWidth={2} aria-hidden="true" />
                {t("Active")}
              </span>
            </div>

            <div className="p-4">
              {/* Validité : jours restants + barre de progression de la période */}
              <div>
                <div className="flex items-baseline justify-between text-xs">
                  <span className={expireBientot ? "font-medium text-correction" : "font-medium text-ink"}>
                    {joursRestants > 0 ? `${joursRestants} jour${joursRestants > 1 ? "s" : ""} restant${joursRestants > 1 ? "s" : ""}` : "Expire aujourd'hui"}
                  </span>
                  <span className="text-slate">{t("jusqu'au {d}", { d: new Date(s.end_date).toLocaleDateString(locale()) })}</span>
                </div>
                <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-ink-soft/15" role="presentation">
                  <div
                    className={`h-full rounded-full ${expireBientot ? "bg-correction" : "bg-valide"}`}
                    style={{ width: `${progression}%` }}
                  />
                </div>
              </div>

              {/* Portée en pastilles : chaque dimension couverte, lisible d'un coup d'œil */}
              <div className="mt-3 flex flex-wrap gap-1.5">
                {s.epreuve_label ? (
                  <PuceAbonnement icone={FileText} label={t("Épreuve")} valeur={s.epreuve_label} />
                ) : (
                  <>
                    <PuceAbonnement icone={GraduationCap} label={t("Classe")} valeur={classeLabel(s.classe)} />
                    <PuceAbonnement icone={GraduationCap} label={t("Série")} valeur={s.filiere} />
                    {s.matiere !== "ALL" && <PuceAbonnement icone={BookOpen} label={t("Matière")} valeur={s.matiere} />}
                    {s.annee !== "ALL" && <PuceAbonnement icone={Calendar} label={t("Année")} valeur={s.annee} />}
                  </>
                )}
              </div>

              {/* Ce que ça débloque, mis en avant */}
              <div className="mt-3 flex items-center gap-3 rounded-lg bg-paper px-4 py-3">
                <span className="font-serif-brand text-3xl text-ink">{s.epreuves_couvertes}</span>
                <span className="text-xs text-ink-soft">
                  {s.epreuves_couvertes > 1 ? t("épreuves débloquées dans le catalogue") : t("épreuve débloquée dans le catalogue")}
                </span>
              </div>

              <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-dashed border-ink-soft/20 pt-3">
                <p className="font-mono-tag text-[10px] text-slate">
                  {t("Souscrite le {d}", { d: new Date(s.start_date).toLocaleDateString(locale()) })}
                </p>
                <button
                  onClick={() => onAnnuler(s.id)}
                  className="min-h-[44px] rounded-full border border-correction/40 px-4 text-xs font-medium text-correction hover:bg-correction-soft/40"
                >
                  {t("Annuler cet abonnement")}
                </button>
              </div>
            </div>
          </div>
        );
      })}
    </div>
  );
}

/** Panneau « Mes épreuves » : historique des épreuves générées par l'élève
 * (et de leurs corrigés, stockés dans le même instantané). Classement par
 * classe, spécialité, matière et difficulté via des filtres dérivés de la
 * liste. Aucun téléchargement ni partage : l'épreuve s'ouvre dans
 * l'application, et seule la suppression est proposée. */
function PanneauEpreuves({
  epreuves,
  filtres,
  onFiltres,
  onSupprimer,
}: {
  epreuves: BanqueGenerationResume[];
  filtres: FiltresEpreuves;
  onFiltres: (f: FiltresEpreuves) => void;
  onSupprimer: (id: string) => void;
}) {
  const libelles: Record<DimensionEpreuve, string> = {
    classe: t("Classe"),
    serie: t("Spécialité"),
    matiere: t("Matière"),
    difficulte: t("Difficulté"),
  };
  const tous: Record<DimensionEpreuve, string> = {
    classe: t("Toutes les classes"),
    serie: t("Toutes les spécialités"),
    matiere: t("Toutes les matières"),
    difficulte: t("Toutes les difficultés"),
  };

  if (epreuves.length === 0) {
    return (
      <div className="rounded-lg border border-dashed border-ink-soft/25 bg-paper-raised p-6 text-center">
        <p className="text-sm text-ink-soft">{t("Aucune épreuve pour l'instant.")}</p>
        <Link
          to="/entrainement"
          className="mt-3 inline-flex min-h-[44px] items-center rounded-full bg-ink px-5 text-sm font-medium text-paper hover:opacity-90"
        >
          {t("Générer une épreuve")}
        </Link>
      </div>
    );
  }

  const options = optionsFiltres(epreuves);
  const visibles = filtrerEpreuves(epreuves, filtres);
  const actifs = nbFiltresActifs(filtres);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end gap-2">
        {DIMENSIONS_EPREUVE.map((dimension) => (
          <label key={dimension} className="block">
            <span className="mb-1 block font-mono-tag text-[10px] text-ink-soft">{libelles[dimension]}</span>
            <select
              value={filtres[dimension]}
              onChange={(e) => onFiltres({ ...filtres, [dimension]: e.target.value })}
              aria-label={libelles[dimension]}
              className="min-h-[44px] rounded-[2px] border border-ink-soft/25 bg-paper-raised px-3 text-sm"
            >
              <option value="">{tous[dimension]}</option>
              {options[dimension].map((valeur) => (
                <option key={valeur} value={valeur}>
                  {dimension === "classe" ? classeLabel(valeur) : valeur}
                </option>
              ))}
            </select>
          </label>
        ))}
        {actifs > 0 && (
          <button
            type="button"
            onClick={() => onFiltres(FILTRES_VIDES)}
            className="min-h-[44px] rounded-full border border-ink-soft/25 px-4 text-sm text-ink-soft hover:border-highlight/50"
          >
            {t("Tout effacer")}
          </button>
        )}
      </div>

      <p className="font-mono-tag text-[10px] uppercase text-slate" role="status">
        {actifs > 0
          ? t("{n} épreuves sur {total}", { n: visibles.length, total: epreuves.length })
          : t("{n} épreuves", { n: epreuves.length })}
      </p>

      {visibles.length === 0 ? (
        <p className="text-sm text-slate">{t("Aucune épreuve ne correspond à ces filtres.")}</p>
      ) : (
        <div className="space-y-3">
          {visibles.map((epreuve) => {
            const p = epreuve.parametres;
            const serie = !p.serie || p.serie === "SPECIAL:Aucune" ? null : p.serie;
            return (
              <div
                key={epreuve.generation_id}
                className="rounded-lg border border-ink-soft/15 bg-paper-raised p-4"
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <p className="truncate font-serif-brand text-base">
                      {p.matiere || t("Épreuve personnalisée")}
                    </p>
                    <p className="mt-0.5 font-mono-tag text-[10px] text-slate">
                      {formatRelativeTime(epreuve.created_at)}
                    </p>
                  </div>
                  <div className="flex shrink-0 items-center gap-1">
                    <Link
                      to={`/entrainement?gen=${encodeURIComponent(epreuve.generation_id)}`}
                      className="flex min-h-[44px] items-center rounded-full border border-ink-soft/25 px-4 text-xs text-ink-soft hover:border-highlight/50"
                    >
                      {t("Ouvrir")}
                    </Link>
                    <button
                      type="button"
                      onClick={() => onSupprimer(epreuve.generation_id)}
                      aria-label={t("Supprimer l'épreuve")}
                      title={t("Supprimer")}
                      className="relative p-1.5 text-ink-soft after:absolute after:-inset-[9px] after:rounded-full after:content-[''] hover:text-correction"
                    >
                      <Trash2 size={15} strokeWidth={1.75} aria-hidden="true" />
                    </button>
                  </div>
                </div>
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {p.classe && <EtiquetteEpreuve>{classeLabel(p.classe)}</EtiquetteEpreuve>}
                  <EtiquetteEpreuve>{serie ?? t("Sans spécialité")}</EtiquetteEpreuve>
                  <EtiquetteEpreuve>{p.difficulte}</EtiquetteEpreuve>
                  <EtiquetteEpreuve>
                    {p.nb_exercices > 1
                      ? t("{n} exercices", { n: p.nb_exercices })
                      : t("{n} exercice", { n: p.nb_exercices })}
                  </EtiquetteEpreuve>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}

/** Petite étiquette de métadonnée d'une épreuve (classe, spécialité…). */
function EtiquetteEpreuve({ children }: { children: ReactNode }) {
  return (
    <span className="rounded-full border border-ink-soft/20 bg-paper px-2.5 py-1 text-xs text-ink-soft">
      {children}
    </span>
  );
}

/** Panneau « Mes notes » : liste des notes personnelles + actions
 * modifier/supprimer. Extrait de ProfilePage (É20) — `onEditer` ouvre le
 * NoteEditor, `onSupprimer` passe par la confirmation de la page. */
function PanneauNotes({
  notes,
  onEditer,
  onSupprimer,
}: {
  notes: Note[];
  onEditer: (n: Note) => void;
  onSupprimer: (id: string) => void;
}) {
  if (notes.length === 0) {
    return (
      <p className="text-sm text-slate">
        {t("Aucune note pour l'instant — sélectionne un passage dans une épreuve et clique « Prendre une note ».")}
      </p>
    );
  }
  return (
    <div className="space-y-3">
      {notes.map((n) => (
        <div key={n.id} className="rounded-lg border border-ink-soft/15 bg-paper-raised p-4">
          <div className="flex items-center justify-between gap-2">
            <p className="font-serif-brand text-base">
              {n.matiere ? `${n.matiere} — ${n.evaluation} ${n.annee}` : t("Note personnelle")}
            </p>
            <div className="flex shrink-0 items-center gap-1">
              <button
                type="button"
                onClick={() => onEditer(n)}
                aria-label={t("Modifier la note")}
                title={t("Modifier")}
                className="relative p-1.5 text-ink-soft hover:text-ink after:absolute after:-inset-[9px] after:rounded-full after:content-['']"
              >
                <Edit3 size={15} strokeWidth={1.75} aria-hidden="true" />
              </button>
              <button
                type="button"
                onClick={() => onSupprimer(n.id)}
                aria-label={t("Supprimer la note")}
                title={t("Supprimer")}
                className="relative p-1.5 text-ink-soft hover:text-correction after:absolute after:-inset-[9px] after:rounded-full after:content-['']"
              >
                <Trash2 size={15} strokeWidth={1.75} aria-hidden="true" />
              </button>
            </div>
          </div>
          {n.contexte_extrait.trim() && (
            <p className="mt-1 line-clamp-2 rounded border-l-4 border-highlight bg-highlight-soft/40 px-2 py-1 text-xs text-ink-soft">
              {n.contexte_extrait.replace(/\s+/g, " ")}
            </p>
          )}
          <p className="mt-2 line-clamp-3 text-sm text-ink-soft">{n.contenu.replace(/\s+/g, " ")}</p>
          <p className="mt-2 font-mono-tag text-[10px] text-slate">
            {t("Modifiée {quand}", { quand: formatRelativeTime(n.updated_at) })}
            {n.epreuve_id && (
              <>
                {" · "}
                <Link to={`/epreuve/${n.epreuve_id}`} className="underline hover:text-ink">
                  {t("ouvrir l'épreuve")}
                </Link>
              </>
            )}
          </p>
        </div>
      ))}
    </div>
  );
}

/** Panneau « Activité » : journal chronologique des actions (consultations,
 * abonnements, discussions IA…). Les items reliés à une épreuve ouvrent le
 * lecteur (et l'onglet de discussion le cas échéant). Extrait de
 * ProfilePage (É20). */
function PanneauActivite({ activite }: { activite: ActiviteItem[] }) {
  if (activite.length === 0) {
    return <p className="text-sm text-slate">{t("Aucune activité enregistrée.")}</p>;
  }
  return (
    <div className="space-y-1">
      {activite.map((a, i) => {
        const Icone = ICONE_ACTIVITE[a.type] ?? Activity;
        // Les items reliés à une épreuve ouvrent le lecteur ; une
        // discussion IA rouvre en plus SON onglet (?conv=).
        const contenu = (
          <>
            <Icone size={16} strokeWidth={1.75} aria-hidden="true" className="shrink-0 text-ink-soft" />
            <p className="min-w-0 flex-1 truncate text-sm">{libelleActivite(a)}</p>
            <p className="shrink-0 font-mono-tag text-[10px] text-slate">{formatRelativeTime(a.date)}</p>
          </>
        );
        const base = "flex items-center gap-3 rounded-lg border border-ink-soft/10 bg-paper-raised px-3 py-2";
        if (a.epreuve_id) {
          const cible = a.conversation_id
            ? `/epreuve/${a.epreuve_id}?conv=${a.conversation_id}`
            : `/epreuve/${a.epreuve_id}`;
          return (
            <Link key={i} to={cible} className={`${base} transition-colors hover:border-highlight/50 hover:bg-highlight-soft/40 focus-visible:border-highlight/50`}>
              {contenu}
            </Link>
          );
        }
        return (
          <div key={i} className={base}>
            {contenu}
          </div>
        );
      })}
    </div>
  );
}

/** Panneau « Confidentialité » : réglages de stockage (IA, notes) avec
 * sauvegarde explicite. Les choix restent locaux jusqu'au clic
 * « Enregistrer mes choix » — la page orchestre la mise à jour compte. */
function PanneauDonnees({
  user,
  consentIa,
  consentNotes,
  onConsentIa,
  onConsentNotes,
  savingConsent,
  onSauver,
}: {
  user: User;
  consentIa: boolean;
  consentNotes: boolean;
  onConsentIa: (v: boolean) => void;
  onConsentNotes: (v: boolean) => void;
  savingConsent: boolean;
  onSauver: () => void;
}) {
  const choixModifies =
    consentIa !== (user.consent_ia !== false) || consentNotes !== (user.consent_notes !== false);
  return (
    <div className="space-y-3">
      <div className="rounded-lg border border-ink-soft/15 bg-paper-raised p-4">
        <p className="flex items-center gap-2 font-serif-brand text-base">
          <Database size={16} strokeWidth={1.75} aria-hidden="true" className="text-highlight-text" />
          {t("Mes données et confidentialité")}
        </p>
        <p className="mt-1 text-xs text-ink-soft">
          {t("Tu décides de ce qui est conservé sur nos serveurs. Un refus est effectif immédiatement ; tu peux changer d'avis ici à tout moment.")}
        </p>
        <div className="mt-3 space-y-2">
          <label className="flex cursor-pointer items-center gap-3 text-sm">
            <input
              type="checkbox"
              checked={consentIa}
              onChange={(e) => onConsentIa(e.target.checked)}
              className="h-4 w-4 accent-[var(--color-highlight)]"
            />
            {t("Stocker mes conversations IA (refus = discussions éphémères, rien n'est enregistré)")}
          </label>
          <label className="flex cursor-pointer items-center gap-3 text-sm">
            <input
              type="checkbox"
              checked={consentNotes}
              onChange={(e) => onConsentNotes(e.target.checked)}
              className="h-4 w-4 accent-[var(--color-highlight)]"
            />
            {t("Stocker mes notes personnelles (refus = la prise de note est masquée)")}
          </label>
        </div>
        {choixModifies && (
          <button
            type="button"
            disabled={savingConsent}
            onClick={onSauver}
            className="mt-3 min-h-[44px] rounded-full bg-ink px-4 text-xs font-medium text-paper disabled:opacity-50"
          >
            {savingConsent ? t("Enregistrement…") : t("Enregistrer mes choix")}
          </button>
        )}
      </div>
      <MesDroits />
    </div>
  );
}

/** Droits d'accès/portabilité (export JSON) et d'effacement (suppression du
 *  compte) en libre-service : les routes `/api/me/export` et
 *  `/api/me/compte` existent côté serveur, l'élève n'a donc pas à écrire à
 *  l'équipe. La suppression est irréversible : confirmation explicite, puis
 *  rechargement complet (la session n'existe plus). */
function MesDroits() {
  const { showToast } = useToast();
  const [confirmer, setConfirmer] = useState(false);
  const [exportEnCours, setExportEnCours] = useState(false);

  async function exporter() {
    setExportEnCours(true);
    try {
      const donnees = await api.get<unknown>("/api/me/export");
      const blob = new Blob([JSON.stringify(donnees, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const lien = document.createElement("a");
      lien.href = url;
      lien.download = "mes-donnees-copies-corriges.json";
      lien.click();
      URL.revokeObjectURL(url);
      showToast(t("Ton export est prêt à être téléchargé."), "success");
    } catch {
      showToast(t("L'export a échoué — réessaie dans un instant."), "error");
    } finally {
      setExportEnCours(false);
    }
  }

  async function supprimerCompte() {
    try {
      await api.del("/api/me/compte");
      window.location.assign("/");
    } catch {
      showToast(t("La suppression a échoué — réessaie dans un instant."), "error");
    }
  }

  return (
    <div className="rounded-lg border border-ink-soft/15 bg-paper-raised p-4">
      <p className="flex items-center gap-2 font-serif-brand text-base">
        <ShieldCheck size={16} strokeWidth={1.75} aria-hidden="true" className="text-highlight-text" />
        {t("Mes droits sur mes données")}
      </p>
      <p className="mt-1 text-xs text-ink-soft">
        {t("Télécharge une copie de tout ce qui est conservé sur toi, ou supprime ton compte et ce qui s'y rattache.")}
      </p>
      <div className="mt-3 flex flex-wrap gap-2">
        <button
          type="button"
          onClick={() => void exporter()}
          disabled={exportEnCours}
          className="min-h-[44px] rounded-full border border-ink-soft/25 px-4 text-xs font-medium hover:bg-highlight-soft disabled:opacity-50"
        >
          {exportEnCours ? t("Préparation…") : t("Exporter mes données")}
        </button>
        <button
          type="button"
          onClick={() => setConfirmer(true)}
          className="min-h-[44px] rounded-full border border-correction/40 px-4 text-xs font-medium text-correction hover:bg-correction/10"
        >
          {t("Supprimer mon compte")}
        </button>
      </div>
      <p className="mt-3 text-xs text-slate">
        <Link to="/confidentialite" className="underline hover:text-ink">
          {t("Politique de confidentialité")}
        </Link>
      </p>
      {confirmer && (
        <ConfirmDialog
          tone="danger"
          title={t("Supprimer définitivement ton compte ?")}
          message={t("Tes notes, conversations, abonnements et paiements seront effacés. Cette action est irréversible.")}
          confirmLabel={t("Supprimer mon compte")}
          onConfirm={supprimerCompte}
          onClose={() => setConfirmer(false)}
        />
      )}
    </div>
  );
}
