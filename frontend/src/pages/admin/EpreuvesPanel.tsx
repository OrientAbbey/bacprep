import { AtelierExercicesModal } from "../../components/AtelierExercicesModal";
import { DescriptionImageModal } from "../../components/DescriptionImageModal";
import { appliquerDescription, descriptionExistante } from "../../lib/descriptionImage";
import { useImmersif } from "../../lib/immersif";
import { useEffect, useRef, useState } from "react";
import { Bot, Check, Loader2, Plus, Search, X } from "lucide-react";
import { api, ApiError, ensureReferentielOption } from "../../api/client";
import { AdminEpreuveCounts, EpreuveDetail, ReferentielOptions } from "../../api/types";
import { ConfirmDialog } from "../../components/ConfirmDialog";
import { Skeleton } from "../../components/Skeleton";
import { useToast } from "../../components/Toast";
import { CLASSES_SECONDAIRE, EVALUATIONS, NIVEAUX, SERIES_CONNUES, classeLabel } from "../../lib/referentiel";
import { AdminAssistantPanel } from "./AdminAssistantPanel";
import { brouillonExistant, lireBrouillon, oublierBrouillon, type ModificationFormulaire, type ModificationsEpreuve } from "../../lib/adminAssistant";
import { ajouterALaSuite } from "../../lib/atelier";
import { appliquerEdits, statsLignes, type BlocEdit, type CibleEdit, type EditAppliquee, type PlanEdits, type ResultatApplication } from "../../lib/editsAssistant";
import { ecrireMode, lireMode, ModeEditeur } from "../../lib/modeEditeur";
import { authHeaders, Asset, ContentBlock, DocumentFile, EditableSelect, EMPTY_FORM, EpreuveForm, erreurDetail, escapeRegExp, extraireBaliseImage, Field, remplacerLargeur } from "./shared";
import { useT } from "../../i18n/I18nProvider";

interface AdminEpreuveSummary {
  id: string;
  matiere: string;
  annee: string;
  classe: string;
  evaluation: string;
  filieres: string[];
  statut: string;
  gratuit: boolean;
  corrige_disponible: boolean;
}

const SIDEBAR_LIMIT = 30;

/** Années proposées dans la liste déroulante du champ « Année » : de
 * l'année courante jusqu'à 15 ans en arrière (bornes raisonnables d'une
 * épreuve d'examen) — la saisie libre reste possible (EditableSelect). */
function anneesProposees(): string[] {
  const courante = new Date().getFullYear();
  return Array.from({ length: 16 }, (_, i) => String(courante - i));
}

/** Retire la première occurrence d'une balise `![...](url)` référençant
 * cette URL précise, quel que soit le texte de légende (l'admin a pu le
 * modifier depuis l'insertion automatique) et un éventuel fragment de
 * taille d'affichage (`#w=NNN`) — utilisé quand une image est supprimée,
 * pour garder le Markdown cohérent avec les fichiers restants. */
function removeImageTag(markdown: string, url: string): string {
  // Matching sur l'URL SANS jeton : la balise du texte peut porter un jeton
  // différent de `assets[].url` (re-signé à chaque GET) — sans cela la
  // balise resterait après la suppression du fichier (lien mort).
  const base = escapeRegExp(url.split("?")[0].split("#")[0]);
  const re = new RegExp(`!\\[[^\\]]*\\]\\(${base}(?:\\?[^#)]*)?(?:#w=\\d+)?\\)\\n?`, "g");
  return markdown.replace(re, "");
}

/** Liste + éditeur des épreuves. L'état vit ICI (liste, recherche, formulaire,
 * confirmations) et non dans le shell `/admin` : les autres panneaux n'en ont
 * pas besoin. */
/** Regroupe les épreuves par matière en conservant l'ordre d'arrivée
 *  (plus récentes d'abord) : [["Mathématiques", [...]], ...]. */
function groupesParMatiere<T extends { matiere: string }>(items: T[]): [string, T[]][] {
  const map = new Map<string, T[]>();
  for (const e of items) {
    const g = map.get(e.matiere);
    if (g) g.push(e);
    else map.set(e.matiere, [e]);
  }
  return [...map.entries()];
}

export function EpreuvesPanel({
  token,
  onSessionExpiree,
  detailAOpenir,
  onDetailOuvert,
  onEpreuvesChange,
}: {
  token: string;
  onSessionExpiree: () => void;
  detailAOpenir?: string | null;
  onDetailOuvert?: () => void;
  onEpreuvesChange?: () => void;
}) {
  const t = useT();
  const { showToast } = useToast();
  const [epreuves, setEpreuves] = useState<AdminEpreuveSummary[]>([]);
  const [search, setSearch] = useState("");
  const [statutFiltre, setStatutFiltre] = useState<string>("");
  const [counts, setCounts] = useState<AdminEpreuveCounts | null>(null);
  const [form, setForm] = useState<EpreuveForm>(EMPTY_FORM);
  // Change quand le formulaire est REMPLACÉ par une autre épreuve (ouverture, nouvelle, suppression) — pas à la
  // première sauvegarde, qui ne fait qu'attribuer un identifiant : l'assistant en déduit s'il doit repartir à zéro.
  const [dossier, setDossier] = useState(0);
  const [nouvelleSerie, setNouvelleSerie] = useState("");
  // Sujet en cours d'édition : la rangée d'onglets (Sujet 1, Sujet 2…)
  // passe de l'un à l'autre. Chaque sujet garde son propre état d'aperçu
  // (texte/rendu) pour le sujet et pour le corrigé.
  const [sujetActif, setSujetActif] = useState(0);
  // Plein écran (voir AdminPage) : la liste des épreuves est masquée, l'éditeur prend toute la largeur.
  const [immersif] = useImmersif();
  // Un seul mode (texte / rendu / les deux) pour le sujet et le corrigé, mémorisé d'une visite à l'autre.
  const [modeEditeur, setModeEditeur] = useState<ModeEditeur>(lireMode);
  const changerMode = (m: ModeEditeur) => {
    setModeEditeur(m);
    ecrireMode(m);
  };
  const [listeChargement, setListeChargement] = useState(true);
  const [listeErreur, setListeErreur] = useState(false);
  // Confirmation en attente pour les actions irréversibles (suppression
  // épreuve, image ou document) — remplace window.confirm.
  const [confirmation, setConfirmation] = useState<{
    titre: string;
    message: string;
    action: () => void | Promise<void>;
  } | null>(null);
  // Options du référentiel (table `referentiel_options`, onglet Paramètres)
  // : alimentent les listes du formulaire. `null` avant le premier
  // chargement — les constantes `lib/referentiel.ts` servent alors de repli.
  const [referentiel, setReferentiel] = useState<ReferentielOptions | null>(null);
  // Statut de l'épreuve en cours d'édition (pour le snapshot envoyé à
  // l'assistant admin) — dérivé du détail chargé par `fetchDetail`, mis à
  // jour après publication/dépublication, et remis à "brouillon" quand on
  // passe en mode « Nouvelle épreuve ».
  const [statutForm, setStatutForm] = useState("brouillon");
  // État du tiroir droit de l'assistant admin.
  const [assistantOuvert, setAssistantOuvert] = useState(false);
  const [atelierOuvert, setAtelierOuvert] = useState(false);
  // Opération longue en cours : désactive les boutons d'action et affiche
  // un indicateur sur celui concerné — « charge le détail d'une épreuve,
  // enregistre, publie, dépublie » (les suppressions passent par la modale
  // de confirmation, qui affiche déjà « En cours… »).
  const [descImage, setDescImage] = useState<{ asset: Asset; initial: string } | null>(null);
  const [enCours, setEnCours] = useState<"detail" | "save" | "publish" | "unpublish" | null>(null);

/** Recharge les listes du référentiel — aussi après une sauvegarde (le
 * serveur auto-ajoute matières/séries saisies hors liste). Échec
 * silencieux : le formulaire retombe sur les constantes. */
  function refreshReferentiel() {
    api
      .get<ReferentielOptions>("/api/admin/referentiel-options", authHeaders(token))
      .then(setReferentiel)
      .catch(() => undefined);
  }

  useEffect(() => {
    refreshReferentiel();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token]);

  /** Session admin expirée côté serveur (401) : purge le jeton local pour
   * repasser par le formulaire de connexion. Retourne vrai si c'était un
   * 401 — les autres erreurs restent à la charge de l'appelant. */
  function handle401(err: unknown): boolean {
    if (!(err instanceof ApiError && err.status === 401)) return false;
    onSessionExpiree();
    return true;
  }

  /**
   * Charge la liste des épreuves (limitée à SIDEBAR_LIMIT, filtrable par
   * recherche — voir `search`) ainsi que les compteurs par statut.
   */
  async function loadAll(t: string, searchTerm: string, statut = "") {
    setListeChargement(true);
    setListeErreur(false);
    try {
      const params = new URLSearchParams({ limit: String(SIDEBAR_LIMIT) });
      if (searchTerm.trim()) params.set("q", searchTerm.trim());
      if (statut) params.set("statut", statut);
      const list = await api.get<AdminEpreuveSummary[]>(`/api/admin/epreuves?${params}`, authHeaders(t));
      setEpreuves(list);
      const cnt = await api.get<AdminEpreuveCounts>("/api/admin/epreuves/counts", authHeaders(t));
      setCounts(cnt);
    } catch (err) {
      if (!handle401(err)) setListeErreur(true);
    } finally {
      setListeChargement(false);
    }
  }

  // Recharge la liste à chaque frappe dans la recherche ou changement de
  // puces de statut (avec un léger anti-rebond pour ne pas spammer l'API).
  useEffect(() => {
    const timer = setTimeout(() => loadAll(token, search, statutFiltre), 250);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token, search, statutFiltre]);

  // Ouverture d'une épreuve depuis le journal d'audit (lien cliquable du
  // panneau Journal) : précharge le détail et signale au shell que le lien
  // a été consommé (sinon l'effet repartirait à chaque re-rendu).
  useEffect(() => {
    if (detailAOpenir) {
      fetchDetail(detailAOpenir);
      onDetailOuvert?.();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [detailAOpenir]);

  /** Charge le détail complet d'une épreuve (métadonnées + contenu chargé
   * depuis le stockage + fichiers) dans le formulaire d'édition. Les
   * valeurs vides d'un épreuve restent AFFICHÉES vides — aucun champ n'est
   * pré-rempli à la volée (le serveur normalise au besoin à
   * l'enregistrement, jamais l'interface). `silencieux`
   * désactive l'indicateur de chargement (rappel interne après avoir
   * enregistré — l'indicateur du bouton couvre déjà cette attente et le
   * remplacement du formulaire ferait clignoter la page). */
  async function fetchDetail(id: string, silencieux = false) {
    if (!silencieux) setEnCours("detail");
    try {
      const detail = await api.get<EpreuveDetail>(
        `/api/admin/epreuves/${id}`,
        authHeaders(token)
      );
      // Rechargement SILENCIEUX de la même épreuve après un enregistrement : même dossier (la conversation de
      // l'assistant continue). Une AUTRE épreuve ouvre un nouveau dossier.
      if (formRef.current.id !== detail.id) setDossier((d) => d + 1);
      setForm({
        id: detail.id,
        niveau: detail.niveau,
        classe: detail.classe,
        evaluation: detail.evaluation,
        matiere: detail.matiere || "",
        annee: detail.annee || "",
        duree: detail.duree || "",
        coefficient: detail.coefficient || "",
        gratuit: Boolean(detail.gratuit),
        filieres: detail.filieres || [],
        // Les sujets de l'épreuve (chacun avec son corrigé optionnel) —
        // repli sur l'index 0 à plat pour les épreuves sans tableau
        // `sujets`.
        sujets:
          detail.sujets && detail.sujets.length > 0
            ? detail.sujets
            : [
                {
                  index: 0,
                  contenu_markdown: detail.contenu_markdown || "",
                  corrige_markdown: detail.corrige_markdown || "",
                },
              ],
        assets: detail.assets || [],
        documents: (detail as unknown as { documents?: DocumentFile[] }).documents || [],
      });
      setSujetActif(0);
      setStatutForm(detail.statut || "brouillon");
    } catch (err) {
      if (!handle401(err)) {
        showToast(t("adm_exams.le_detail_de_l_epreuve"), "error");
      }
    } finally {
      if (!silencieux) setEnCours(null);
    }
  }

  function toggleSerie(serie: string) {
    setForm((f) => ({
      ...f,
      filieres: f.filieres.includes(serie)
        ? f.filieres.filter((s) => s !== serie)
        : [...f.filieres, serie],
    }));
  }

  /** Options d'un scope : celles de la table (onglet « Paramètres »)
   * fusionnées avec les constantes `lib/referentiel.ts` — une valeur héritée
   * reste proposable même si la table est vidée ou incomplète. */
  function scopeOptions(scope: "niveau" | "classe" | "evaluation" | "serie"): { value: string; label: string }[] {
    const ref = (referentiel?.[scope] ?? []).map((o) => ({ value: o.code, label: o.label || o.code }));
    const chute: { value: string; label: string }[] =
      scope === "niveau"
        ? NIVEAUX.map((n) => ({ value: n.code, label: t(n.cle) }))
        : scope === "classe"
          ? CLASSES_SECONDAIRE.map((c) => ({ value: c.code, label: c.label }))
          : scope === "evaluation"
            ? EVALUATIONS.map((ev) => ({ value: ev, label: ev }))
            : SERIES_CONNUES.map((s) => ({ value: s, label: s }));
    const vus = new Set(ref.map((o) => o.value));
    return [...ref, ...chute.filter((c) => !vus.has(c.value))];
  }

  /** Persiste l'épreuve (création ou mise à jour) puis re-synchronise le
   * formulaire sur l'état serveur (fichiers, URLs signées), la liste et le
   * référentiel. Aucun toast : `save` et `publish` l'encadrent chacun avec
   * leurs messages et leur traitement d'erreur propres. Retourne vrai si
   * l'épreuve vient d'être CRÉÉE. */
  async function persister(): Promise<boolean> {
    const cree = !form.id;
    const payload = {
      niveau: form.niveau,
      classe: form.classe,
      evaluation: form.evaluation,
      matiere: form.matiere,
      annee: form.annee,
      duree: form.duree || null,
      coefficient: form.coefficient || null,
      gratuit: form.gratuit,
      filieres: form.filieres,
      // L'ensemble des sujets (chacun avec son corrigé optionnel) — le
      // serveur remplace la collection complète.
      sujets: form.sujets.map((s) => ({
        index: s.index,
        contenu_markdown: s.contenu_markdown,
        corrige_markdown: s.corrige_markdown,
      })),
    };
    let id: string;
    if (cree) {
      const res = await api.post<{ id: string }>("/api/admin/epreuves", payload, authHeaders(token));
      id = res.id;
      // Première sauvegarde : les conversations tenues avec l'assistant sur le brouillon suivent l'épreuve.
      const brouillon = brouillonExistant();
      if (brouillon) {
        try {
          await api.post("/api/admin/assistant/conv/transfer", { de: brouillon, vers: res.id }, authHeaders(token));
          oublierBrouillon();
        } catch {
          /* le transfert sera retenté à la prochaine création ; les conversations restent sur le brouillon */
        }
      }
      setForm((f) => ({ ...f, id: res.id }));
    } else {
      await api.put(`/api/admin/epreuves/${form.id}`, payload, authHeaders(token));
      id = form.id!;
    }
    // Recharger le détail APRÈS l'enregistrement : la liste `documents`
    // et les URLs signées (`assets[].url`) doivent refléter l'état
    // serveur — sans ce refetch, la liste affiche d'anciens ids (la
    // collection n'a pas été recréée mais elle a pu changer) et la
    // suppression d'un document part en 404.
    // Rechargement SILENCIEUX : l'indicateur d'opération du bouton
    // (enregistrement/publication) couvre déjà cette attente et le
    // formulaire ne doit pas clignoter.
    const indexAvant = sujetActif;
    await fetchDetail(id!, true);
    setSujetActif(indexAvant);
    loadAll(token, search, statutFiltre);
    onEpreuvesChange?.();
    refreshReferentiel();
    return cree;
  }

  /** Champs obligatoires du formulaire (libellés en clair pour le message
   * d'erreur) : niveau, classe, évaluation, matière, année et au moins une
   * série/filière — le reste (durée, coefficient, gratuit) peut rester
   * vide. Le serveur accepte une épreuve incomplète en brouillon direct
   * via l'API, mais l'interface refuse ENREGISTRER tant qu'un champ requis
   * est vide : aucune valeur n'est pré-remplie à la place. */
  function obligatoiresManquants(): string[] {
    const manquants: string[] = [];
    if (!form.niveau.trim()) manquants.push(t("profile.niveau"));
    if (!form.classe.trim()) manquants.push(t("profile.classe"));
    if (!form.evaluation.trim()) manquants.push(t("catalogue.f_eval"));
    if (!form.matiere.trim()) manquants.push(t("catalogue.f_subject"));
    if (!form.annee.trim()) manquants.push(t("catalogue.f_year"));
    if (form.filieres.length === 0) manquants.push(t("adm_exams.series_filieres"));
    return manquants;
  }

  async function save() {
    const manquants = obligatoiresManquants();
    if (manquants.length > 0) {
      showToast(`Champs obligatoires manquants : ${manquants.join(", ")}.`, "error");
      return;
    }
    setEnCours("save");
    try {
      const cree = await persister();
      showToast(cree ? t("adm_exams.epreuve_creee_brouillon") : t("adm_exams.epreuve_mise_a_jour"), "success");
    } catch (err) {
      // Le serveur sait souvent dire exactement ce qui coince (validation,
      // contenu manquant…) : on affiche son message au lieu du libellé
      // générique, qui laissait croire à un échec « aléatoire ».
      if (!handle401(err)) {
        showToast(erreurDetail(err, t("adm_exams.echec_de_l_enregistrement_verifie")), "error");
      }
    } finally {
      setEnCours(null);
    }
  }

  function onEditFormSubmit(e: React.FormEvent) {
    e.preventDefault();
    save();
  }

  async function publish() {
    if (!form.id) return;
    const manquants = obligatoiresManquants();
    if (manquants.length > 0) {
      showToast(`Champs obligatoires manquants : ${manquants.join(", ")}.`, "error");
      return;
    }
    setEnCours("publish");
    try {
      // La publication vérifie côté serveur un sujet ET des séries
      // PERSISTÉS en base : on enregistre donc d'abord le formulaire en
      // cours. Publier juste après avoir saisi/édité du contenu (sujet,
      // puces de séries) sans cliquer « Enregistrer » se soldait par un
      // refus « sujet et au moins une série sont requis » alors que le
      // formulaire affichait tout.
      await persister();
      await api.post(`/api/admin/epreuves/${form.id}/publish`, undefined, authHeaders(token));
      setStatutForm("publie");
      showToast(t("adm_exams.epreuve_publiee"), "success");
      loadAll(token, search, statutFiltre);
      onEpreuvesChange?.();
    } catch (err) {
      if (!handle401(err)) {
        showToast(erreurDetail(err, t("adm_exams.publication_refusee_un_sujet_et")), "error");
      }
    } finally {
      setEnCours(null);
    }
  }

  async function unpublish() {
    if (!form.id) return;
    setEnCours("unpublish");
    try {
      await api.post(`/api/admin/epreuves/${form.id}/unpublish`, undefined, authHeaders(token));
      setStatutForm("a_reviser");
      showToast(t("adm_exams.epreuve_depubliee"), "info");
      loadAll(token, search, statutFiltre);
      onEpreuvesChange?.();
    } catch (err) {
      if (!handle401(err)) {
        showToast(t("adm_exams.la_depublication_a_echoue_reessaie"), "error");
      }
    } finally {
      setEnCours(null);
    }
  }

  async function remove(id: string) {
    setConfirmation({
      titre: t("adm_exams.supprimer_cette_epreuve"),
      message: t("adm_exams.supprimer_definitivement_cette_epreuve_et"),
      action: async () => {
        try {
          await api.del(`/api/admin/epreuves/${id}`, authHeaders(token));
          oublierBrouillon(); // épreuve supprimée : le prochain brouillon sera neuf
          setDossier((d) => d + 1);
          setForm(EMPTY_FORM);
          setStatutForm("brouillon");
          showToast(t("adm_exams.epreuve_supprimee"), "info");
          loadAll(token, search, statutFiltre);
          onEpreuvesChange?.();
        } catch (err) {
          if (!handle401(err)) {
            showToast(t("adm_exams.la_suppression_a_echoue_reessaie"), "error");
          }
        }
      },
    });
  }

  async function uploadImage(file: File, cible: "sujet" | "corrige") {
    if (!form.id) {
      showToast(t("adm_exams.enregistre_d_abord_l_epreuve"), "error");
      return;
    }
    const fd = new FormData();
    fd.append("file", file);
    fd.append("cible", cible);
    try {
      const asset = await api.upload<Asset>(`/api/admin/epreuves/${form.id}/images`, fd, authHeaders(token));
      if (asset.doublon_de) {
        showToast(t("adm_exams.image_identique_deja_presente_sur", { doublon_de: asset.doublon_de }), "info");
      }
      const tag = `![légende](${asset.url})`;
      setForm((f) => ({
        ...f,
        assets: [...f.assets, asset],
        // La balise rejoint le SUJET EN COURS d'édition (les images restent
        // rattachées à leur cible sujet/corrigé, pas à un index précis).
        sujets: f.sujets.map((s) =>
          s.index === sujetActif
            ? cible === "sujet"
              ? { ...s, contenu_markdown: s.contenu_markdown + "\n" + tag }
              : { ...s, corrige_markdown: s.corrige_markdown + "\n" + tag }
            : s
        ),
      }));
      showToast(t("adm_exams.image_televersee_et_inseree"), "success");
    } catch {
      showToast(t("adm_exams.echec_de_l_upload_d"), "error");
    }
  }

  /** Bouton « décrire » d'une vignette : ouvre la fenêtre de description (à la main, ou proposition de l'IA à relire). */
  function ouvrirDescription(asset: Asset) {
    const cle = asset.cible === "sujet" ? "contenu_markdown" : "corrige_markdown";
    setDescImage({ asset, initial: descriptionExistante(form.sujets.map((s) => s[cle]), asset.id) });
  }

  /** Demande une proposition à l'IA : elle REMPLIT seulement la zone de texte de la fenêtre (rien n'est appliqué ici). */
  async function proposerDescription(asset: Asset): Promise<string> {
    if (!form.id) throw new Error("épreuve non enregistrée");
    try {
      const { description } = await api.post<{ description: string }>(
        `/api/admin/epreuves/${form.id}/images/${asset.id}/description`,
        {},
        authHeaders(token)
      );
      return description;
    } catch (err) {
      handle401(err);
      throw err;
    }
  }

  /** « Appliquer au texte » : remplace le texte alternatif de TOUTES les balises de l'image (choix explicite de l'admin, qui voit la
   * description actuelle dans la fenêtre) ; l'épreuve n'est enregistrée qu'avec « Enregistrer ». */
  function appliquerDescriptionImage(asset: Asset, description: string) {
    const cle = asset.cible === "sujet" ? "contenu_markdown" : "corrige_markdown";
    let remplacees = 0;
    for (const s of form.sujets) remplacees += appliquerDescription(s[cle], asset.id, description, true).remplacees;
    setForm((f) => ({
      ...f,
      sujets: f.sujets.map((s) => {
        const r = appliquerDescription(s[cle], asset.id, description, true);
        return r.remplacees > 0 ? { ...s, [cle]: r.markdown } : s;
      }),
    }));
    setDescImage(null);
    showToast(remplacees > 0 ? t("adm_exams.description_appliquee") : t("adm_exams.description_image_absente"), remplacees > 0 ? "success" : "info");
  }

  /** Bouton "x" sur une vignette : supprime le fichier côté serveur ET
   * retire la balise Markdown correspondante du texte, pour ne pas
   * laisser un lien mort dans le sujet/corrigé. */
  async function deleteImage(asset: Asset) {
    setConfirmation({
      titre: t("adm_exams.retirer_cette_image"),
      message: t("adm_exams.retirer_cette_image_des_fichiers"),
      action: async () => {
        try {
          await api.del(`/api/admin/files/${asset.id}`, authHeaders(token));
          setForm((f) => ({
            ...f,
            assets: f.assets.filter((a) => a.id !== asset.id),
            // La balise de l'image est retirée de TOUS les sujets dont elle
            // apparaît dans le texte de la cible correspondante (une image
            // peut avoir été insérée dans plusieurs sujets).
            sujets: f.sujets.map((s) => ({
              ...s,
              contenu_markdown:
                asset.cible === "sujet" ? removeImageTag(s.contenu_markdown, asset.url) : s.contenu_markdown,
              corrige_markdown:
                asset.cible === "corrige" ? removeImageTag(s.corrige_markdown, asset.url) : s.corrige_markdown,
            })),
          }));
          showToast(t("adm_exams.image_retiree"), "success");
        } catch {
          showToast(t("adm_exams.echec_de_la_suppression_de"), "error");
        }
      },
    });
  }

  /** Supprime un DOCUMENT (sujet.md/corrige.md) de la liste — le contenu
   * de la cible est perdu, confirmation explicite. */
  async function deleteDocument(doc: DocumentFile) {
    setConfirmation({
      titre: t("adm_exams.supprimer_ce_document"),
      message: t("adm_exams.supprimer_le_document_filename_cible", { filename: doc.filename, cible: doc.cible }),
      action: async () => {
        try {
          await api.del(`/api/admin/files/${doc.id}`, authHeaders(token));
          setForm((f) => ({ ...f, documents: f.documents.filter((d) => d.id !== doc.id) }));
          showToast(t("adm_exams.document_supprime"), "success");
        } catch {
          showToast(t("adm_exams.echec_de_la_suppression_du"), "error");
        }
      },
    });
  }

  /** Bouton "+" sur une vignette : insère la balise Markdown de cette image
   * dans le texte correspondant (une seule rangée — jamais de doublon ; si
   * la balise y est déjà, la taille d'affichage ci-dessous redimensionne).
   * Une largeur d'affichage (`#w=NNN`)
   * est accolée à l'URL si demandée — elle est ensuite respectée par le
   * rendu de l'éditeur ET du lecteur. */
  function insertImageTag(asset: Asset, width?: number) {
    const sujet = form.sujets.find((s) => s.index === sujetActif);
    if (!sujet) return;
    const zone = asset.cible === "sujet" ? sujet.contenu_markdown : sujet.corrige_markdown;
    if (extraireBaliseImage(zone, asset.url).presente) {
      showToast(t("adm_exams.cette_image_est_deja_dans"), "info");
      return;
    }
    const taille = width && width > 0 ? `#w=${width}` : "";
    const tag = `![légende](${asset.url}${taille})`;
    setForm((f) => ({
      ...f,
      // Insérée dans le SUJET EN COURS d'édition — la cible (sujet/corrigé)
      // de l'image détermine la zone touchée.
      sujets: f.sujets.map((s) =>
        s.index === sujetActif
          ? asset.cible === "sujet"
            ? { ...s, contenu_markdown: s.contenu_markdown + "\n" + tag }
            : { ...s, corrige_markdown: s.corrige_markdown + "\n" + tag }
          : s
      ),
    }));
    showToast(t("adm_exams.balise_image_inseree_dans_le"), "success");
  }

  /** Sélecteur « Taille d'affichage » : réécrit la largeur `#w=NNN` de la
   * balise DÉJÀ insérée dans le texte du sujet en cours (la balise absente
   * est insérée avec la largeur choisie). Contrairement à l'ancien
   * comportement (largeur mémorisée puis balise insérée par « + »), le
   * redimensionnement agit À LA VOLÉE et sans jamais dupliquer l'image. */
  function resizeImage(asset: Asset, width: number) {
    const sujet = form.sujets.find((s) => s.index === sujetActif);
    if (!sujet) return;
    const zone = asset.cible === "sujet" ? sujet.contenu_markdown : sujet.corrige_markdown;
    if (extraireBaliseImage(zone, asset.url).presente) {
      setForm((f) => ({
        ...f,
        sujets: f.sujets.map((s) =>
          s.index === sujetActif
            ? {
                ...s,
                contenu_markdown:
                  asset.cible === "sujet" ? remplacerLargeur(s.contenu_markdown, asset.url, width) : s.contenu_markdown,
                corrige_markdown:
                  asset.cible === "corrige" ? remplacerLargeur(s.corrige_markdown, asset.url, width) : s.corrige_markdown,
              }
            : s
        ),
      }));
    } else {
      insertImageTag(asset, width || undefined);
    }
  }

  /** Met à jour un champ (sujet ou corrigé) d'un sujet précis. */
  function updateSujet(index: number, champ: "contenu_markdown" | "corrige_markdown", valeur: string) {
    setForm((f) => ({
      ...f,
      sujets: f.sujets.map((s) => (s.index === index ? { ...s, [champ]: valeur } : s)),
    }));
  }

  /** Bouton « + » de la rangée d'onglets : ajoute un nouveau sujet à
   * l'épreuve (index suivant, texte vide) et bascule dessus. */
  function addSujet() {
    const maxIndex = form.sujets.reduce((m, s) => Math.max(m, s.index), -1);
    const nouvelIndex = maxIndex + 1;
    setForm((f) => ({
      ...f,
      sujets: [...f.sujets, { index: nouvelIndex, contenu_markdown: "", corrige_markdown: "" }],
    }));
    setSujetActif(nouvelIndex);
  }

  /** Bouton « x » d'un onglet : retire un sujet (et son corrigé éventuel)
   * de l'édition — le contenu marqué pour suppression n'est réellement
   * effacé que lorsque l'admin confirme. On ne supprime jamais le dernier
   * sujet (une épreuve garde au moins un sujet). */
  function removeSujet(index: number) {
    if (form.sujets.length <= 1) {
      showToast(t("adm_exams.une_epreuve_garde_au_moins"), "info");
      return;
    }
    const rang = form.sujets.findIndex((s) => s.index === index) + 1;
    setConfirmation({
      titre: t("adm_exams.supprimer_ce_sujet"),
      message: t("adm_exams.le_sujet_n_rang_et", { rang: rang }),
      action: async () => {
        const restants = form.sujets.filter((s) => s.index !== index);
        setForm((f) => ({ ...f, sujets: restants }));
        if (sujetActif === index) {
          setSujetActif(restants[0]?.index ?? 0);
        }
        showToast(t("adm_exams.sujet_retire"), "info");
      },
    });
  }

  /** Import d'un fichier `.md` fourni par un collègue : le contenu est
   * recopié dans la zone de texte de la cible (l'admin garde la main,
   * rien n'est envoyé au serveur à part le Markdown déjà enregistré avec
   * l'épreuve). Écrasement confirmé si la zone n'est pas vide. */
  function importMarkdown(text: string, cible: "sujet" | "corrige") {
    const sujet = form.sujets.find((s) => s.index === sujetActif);
    const current = cible === "sujet" ? sujet?.contenu_markdown || "" : sujet?.corrige_markdown || "";
    const appliquer = () => {
      const clean = text.replace(/^\uFEFF/, "");
      setForm((f) => ({
        ...f,
        // Import dans le SUJET EN COURS d'édition.
        sujets: f.sujets.map((s) =>
          s.index === sujetActif
            ? cible === "sujet"
              ? { ...s, contenu_markdown: clean }
              : { ...s, corrige_markdown: clean }
            : s
        ),
      }));
      showToast(t("adm_exams.fichier_importe_dans_la_zone"), "success");
    };
    if (current.trim()) {
      setConfirmation({
        titre: t("adm_exams.remplacer_le_contenu"),
        message: t(cible === "sujet" ? "adm_exams.replace_paper_text" : "adm_exams.replace_solution_text"),
        action: appliquer,
      });
    } else {
      appliquer();
    }
  }

  // ---- Modifications de l'assistant : application directe + pile d'annulation --------------------------------
  // Les textes sont lus dans des refs (valeur COURANTE du formulaire au moment de l'application, qui a lieu à la fin
  // d'un flux asynchrone), jamais dans une closure figée.
  const formRef = useRef(form);
  formRef.current = form;
  const statutRef = useRef(statutForm);
  statutRef.current = statutForm;
  const compteurApplications = useRef(0);
  type Enregistrement = {
    id: string;
    edits: { index: number; cible: CibleEdit; avant: string; apres: string }[];
    champs: { nom: keyof EpreuveForm; avant: unknown; apres: unknown }[];
    statut: { avant: string; apres: string } | null;
  };
  const pileAnnulation = useRef<Enregistrement[]>([]);
  const STATUTS_FORM = ["brouillon", "a_reviser", "publie"];
  const champTexte = (cible: CibleEdit) => (cible === "sujet" ? "contenu_markdown" : "corrige_markdown") as "contenu_markdown" | "corrige_markdown";
  const memes = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);

  /** Champs du formulaire que `modif` change réellement (types vérifiés ; valeurs numériques JSON ramenées en chaîne). */
  function changementsFormulaire(f: EpreuveForm, m: ModificationFormulaire): Partial<EpreuveForm> {
    const apres: Partial<EpreuveForm> = {};
    for (const k of ["niveau", "classe", "evaluation", "matiere", "annee"] as const) {
      if (typeof m[k] === "string" && m[k] !== f[k]) apres[k] = m[k];
    }
    for (const k of ["duree", "coefficient"] as const) {
      if (m[k] !== undefined && m[k] !== null && String(m[k]) !== f[k]) apres[k] = String(m[k]);
    }
    if (typeof m.gratuit === "boolean" && m.gratuit !== f.gratuit) apres.gratuit = m.gratuit;
    if (Array.isArray(m.filieres) && m.filieres.every((x) => typeof x === "string") && !memes(m.filieres, f.filieres)) apres.filieres = m.filieres;
    return apres;
  }

  /** Écrit dans le formulaire ce que l'assistant propose et mémorise de quoi l'annuler. */
  function appliquerAuFormulaire(edits: EditAppliquee[], ignores: PlanEdits["ignores"], modifForm?: ModificationFormulaire): ResultatApplication {
    const f = formRef.current;
    const modifies = edits.filter((e) => e.apres !== e.avant);
    const champsApres = modifForm ? changementsFormulaire(f, modifForm) : {};
    const noms = Object.keys(champsApres) as (keyof EpreuveForm)[];
    const statutApres = modifForm?.statut && STATUTS_FORM.includes(modifForm.statut) && modifForm.statut !== statutRef.current ? modifForm.statut : null;
    const id = `application-${++compteurApplications.current}`;
    const modifie = modifies.length > 0 || noms.length > 0 || statutApres !== null;
    if (modifie) {
      setForm((cur) => ({
        ...cur,
        ...champsApres,
        sujets: cur.sujets.map((s) => modifies.filter((e) => e.index === s.index).reduce((acc, e) => ({ ...acc, [champTexte(e.cible)]: e.apres }), s)),
      }));
      if (statutApres) setStatutForm(statutApres);
      pileAnnulation.current.push({
        id,
        edits: modifies.map((e) => ({ index: e.index, cible: e.cible, avant: e.avant, apres: e.apres })),
        champs: noms.map((nom) => ({ nom, avant: f[nom], apres: champsApres[nom] })),
        statut: statutApres ? { avant: statutRef.current, apres: statutApres } : null,
      });
    }
    return { id, edits, ignores, champs: [...noms, ...(statutApres ? ["statut"] : [])], modifie };
  }

  /** Atelier d'exercices : AJOUTE le brouillon généré à la suite du sujet et du corrigé affichés (annulable comme les modifications de l'assistant).
   * L'épreuve elle-même ne change qu'avec « Enregistrer ». Rend l'identifiant d'annulation. */
  function insererAtelier(sujet: string, corrige: string): string | null {
    const f = formRef.current;
    const courant = f.sujets.find((s) => s.index === sujetActif) ?? f.sujets[0];
    if (!courant) return null;
    const rang = f.sujets.indexOf(courant) + 1;
    const edit = (cible: CibleEdit, avant: string, ajout: string): EditAppliquee => {
      const apres = ajouterALaSuite(avant, ajout);
      return { cible, rang, index: courant.index, avant, apres, plus: ajout.split("\n").length, moins: 0, hunksOk: 1, hunksTotal: 1, echecs: [] };
    };
    const res = appliquerAuFormulaire([edit("sujet", courant.contenu_markdown, sujet), edit("corrige", courant.corrige_markdown, corrige)], []);
    return res.modifie ? res.id : null;
  }

  /** Blocs `edit …` (hunks SEARCH/REPLACE) + éventuel bloc `modification-form` de l'assistant. */
  function appliquerEditsAssistant(blocs: BlocEdit[], modifForm?: ModificationFormulaire): ResultatApplication {
    const plan = appliquerEdits(formRef.current.sujets, sujetActif, blocs);
    return appliquerAuFormulaire(plan.edits, plan.ignores, modifForm);
  }

  /** Annule une application : restaure les textes d'avant, SAUF si le contenu a été modifié depuis (on n'écrase
   * jamais une frappe de l'admin). */
  function annulerApplication(id: string): "ok" | "modifie" | "inconnu" {
    const i = pileAnnulation.current.findIndex((r) => r.id === id);
    if (i < 0) return "inconnu";
    const r = pileAnnulation.current[i];
    const f = formRef.current;
    const actuel = (index: number, cible: CibleEdit) => f.sujets.find((s) => s.index === index)?.[champTexte(cible)];
    if (r.edits.some((e) => actuel(e.index, e.cible) !== e.apres)) return "modifie";
    if (r.champs.some((c) => !memes(f[c.nom], c.apres))) return "modifie";
    if (r.statut && statutRef.current !== r.statut.apres) return "modifie";
    setForm((cur) => ({
      ...cur,
      ...Object.fromEntries(r.champs.map((c) => [c.nom, c.avant])),
      sujets: cur.sujets.map((s) => r.edits.filter((e) => e.index === s.index).reduce((acc, e) => ({ ...acc, [champTexte(e.cible)]: e.avant }), s)),
    }));
    if (r.statut) setStatutForm(r.statut.avant);
    pileAnnulation.current.splice(i, 1);
    showToast(t("adm_exams.modification_annulee"), "info");
    return "ok";
  }

  /** Ancien format (blocs `modification-sujet` / `-corrige` / `-form`, texte COMPLET) : appliqué au sujet affiché,
   * seulement sur clic (jamais automatiquement). Annulable comme le reste. */
  function appliquerModifications(modifications: ModificationsEpreuve): ResultatApplication | null {
    const { sujet, corrige, form: modifForm } = modifications;
    if (!sujet && !corrige && !modifForm) return null;
    const cible = formRef.current.sujets.find((s) => s.index === sujetActif);
    const rang = Math.max(1, formRef.current.sujets.findIndex((s) => s.index === sujetActif) + 1);
    const complet = (c: CibleEdit, apres: string | undefined): EditAppliquee[] => {
      if (!cible || !apres) return [];
      const avant = cible[champTexte(c)];
      const st = statsLignes(avant, apres);
      return [{ cible: c, rang, index: cible.index, avant, apres, plus: st.plus, moins: st.moins, hunksOk: 1, hunksTotal: 1, echecs: [] }];
    };
    const resultat = appliquerAuFormulaire([...complet("sujet", sujet), ...complet("corrige", corrige)], [], modifForm);
    showToast(t("adm_exams.modification_de_l_assistant_appliquee"), "success");
    return resultat;
  }

  // Sujet actuellement affiché dans les zones d'édition (onglet actif).
  const sujetActifData = form.sujets.find((s) => s.index === sujetActif) ?? form.sujets[0];
  const rangSujetActif = form.sujets.findIndex((s) => s.index === sujetActifData.index) + 1;

  return (
    <>
      <div className={`grid grid-cols-[minmax(0,1fr)] gap-6 ${immersif ? "" : "lg:grid-cols-[280px_minmax(0,1fr)]"}`}>
        {/* Colonne gauche : sur grand écran elle reste visible (sticky) et sa
            hauteur est plafonnée à celle de la fenêtre ; seule la liste défile.
            Sans cela, la colonne s'allongeait avec le nombre d'épreuves et
            devenait démesurée face au formulaire. */}
        <div data-chrome className="flex min-w-0 flex-col gap-2 lg:sticky lg:top-4 lg:max-h-[calc(100vh-2rem)] lg:self-start">
          <button
            onClick={() => { oublierBrouillon(); setDossier((d) => d + 1); setForm(EMPTY_FORM); setStatutForm("brouillon"); }}
            disabled={enCours !== null}
            className="min-h-[44px] w-full rounded-full border border-ink-soft/25 text-sm disabled:opacity-60"
          >
            {t("adm_exams.nouvelle_epreuve")}
          </button>

          {/* Puces de statut avec compteurs : cadrent la liste sans tout
              charger (« Tous (180) », « Brouillon (50) »...). */}
          {counts && (
            <div className="flex flex-wrap gap-1.5">
              {(
                [
                  ["", t("catalogue.all"), counts.tous],
                  ["publie", t("adm_exams.publiees"), counts.publie],
                  ["a_reviser", t("adm_exams.a_reviser"), counts.a_reviser],
                  ["brouillon", "Brouillons", counts.brouillon],
                ] as [string, string, number][]
              ).map(([value, label, count]) => (
                <button
                  key={value || "tous"}
                  type="button"
                  onClick={() => setStatutFiltre(value)}
                  aria-pressed={statutFiltre === value}
                  className={`rounded-full border px-2.5 py-1 font-mono-tag text-[10px] transition-colors ${
                    statutFiltre === value
                      ? "border-ink bg-ink text-paper"
                      : "border-ink-soft/20 text-ink-soft hover:border-highlight/50"
                  }`}
                >
                  {label} ({count})
                </button>
              ))}
            </div>
          )}

          <div className="relative">
            <Search
              size={15}
              strokeWidth={1.75}
              className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-slate"
              aria-hidden="true"
            />
            <input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder={t("nav.search_exam_placeholder")}
              aria-label={t("adm_exams.rechercher_une_epreuve_par_matiere")}
              className="min-h-[44px] w-full rounded-full border border-ink-soft/25 bg-paper-raised pl-9 pr-3 text-sm"
            />
          </div>

          <div className="max-h-[45vh] min-h-0 space-y-2 overflow-y-auto pr-1 lg:max-h-none lg:flex-1">
          {listeChargement && epreuves.length === 0 ? (
            <div role="status" aria-label={t("adm_exams.chargement_de_la_liste_des")} className="space-y-2">
              {Array.from({ length: 5 }).map((_, i) => (
                <Skeleton key={i} className="h-14 w-full rounded-lg" />
              ))}
            </div>
          ) : listeErreur ? (
            <div
              role="alert"
              className="rounded-lg border border-correction/30 bg-correction-soft p-4 text-sm text-correction"
            >
              <p>{t("adm_exams.la_liste_des_epreuves_n")}</p>
              <button type="button" onClick={() => loadAll(token, search, statutFiltre)} className="mt-2 underline">
                {t("common.retry")}
              </button>
            </div>
          ) : epreuves.length === 0 ? (
            <p className="px-1 text-sm text-slate">{t("adm_exams.aucune_epreuve_publiee")}</p>
          ) : (
            groupesParMatiere(epreuves).map(([matiere, items]) => (
              // Une rubrique repliable par matière : 180 épreuves deviennent
              // ~15 lignes ; la rubrique de l'épreuve ouverte (ou toutes,
              // pendant une recherche) est dépliée.
              <details key={matiere} open={search.trim() !== "" || items.some((e) => e.id === form.id)} className="rounded-lg border border-ink-soft/15 bg-paper-raised">
                <summary className="flex cursor-pointer select-none items-center justify-between gap-2 px-3 py-2 text-sm font-medium">
                  <span className="truncate">{matiere}</span>
                  <span className="font-mono-tag text-[10px] text-slate">{items.length}</span>
                </summary>
                <ul className="space-y-1 border-t border-ink-soft/10 p-1.5">
                  {items.map((e) => {
                    const selected = form.id === e.id;
                    return (
                      <li key={e.id}>
                        <button
                          onClick={() => fetchDetail(e.id)}
                          disabled={enCours !== null}
                          aria-current={selected}
                          className={`block w-full rounded-md border px-2.5 py-1.5 text-left text-sm transition-colors disabled:cursor-not-allowed disabled:opacity-70 ${
                            selected
                              ? "border-highlight bg-highlight-soft"
                              : "border-transparent hover:border-highlight/50 hover:bg-highlight-soft/40"
                          }`}
                        >
                          <span className="font-medium">{e.annee}</span>{" "}
                          <span className="font-mono-tag text-[10px] text-slate">
                            {e.evaluation} · {classeLabel(e.classe)} · {e.statut}
                            {e.filieres.length > 0 && ` · ${e.filieres.join(",")}`}
                          </span>
                        </button>
                      </li>
                    );
                  })}
                </ul>
              </details>
            ))
          )}
          {epreuves.length === SIDEBAR_LIMIT && (
            <p className="px-1 text-xs text-slate">
              {t("adm_exams.affichage_limite_aux_v1_epreuves", { v1: SIDEBAR_LIMIT })}
            </p>
          )}
          </div>
        </div>

        {enCours === "detail" ? (
          <div
            role="status"
            aria-label={t("adm_exams.chargement_de_l_epreuve_en")}
            className="flex min-h-[280px] items-center justify-center gap-2 rounded-lg border border-ink-soft/15 bg-paper-raised p-5 text-sm text-ink-soft"
          >
            <Loader2 size={16} strokeWidth={1.75} className="animate-spin" aria-hidden="true" />
            {t("adm_exams.chargement_de_l_epreuve")}
          </div>
        ) : (
          <form
            onSubmit={onEditFormSubmit}
            className="space-y-4 rounded-lg border border-ink-soft/15 bg-paper-raised p-5"
          >
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <EditableSelect
                label={t("profile.niveau")}
                obligatoire
                value={form.niveau}
                onChange={(v) => setForm((f) => ({ ...f, niveau: v }))}
                options={scopeOptions("niveau")}
                placeholder={t("adm_exams.ex_secondaire")}
              />
              <EditableSelect
                label={t("profile.classe")}
                obligatoire
                value={form.classe}
                onChange={(v) => setForm((f) => ({ ...f, classe: v }))}
                options={scopeOptions("classe")}
                placeholder={t("adm_exams.ex_terminale")}
              />
              <EditableSelect
                label={t("catalogue.f_eval")}
                obligatoire
                value={form.evaluation}
                onChange={(v) => setForm((f) => ({ ...f, evaluation: v }))}
                options={scopeOptions("evaluation")}
                placeholder={t("adm_exams.ex_baccalaureat")}
              />
              <EditableSelect
                label={t("catalogue.f_year")}
                obligatoire
                value={form.annee}
                onChange={(v) => setForm((f) => ({ ...f, annee: v }))}
                placeholder={t("adm_exams.ex_2024")}
                options={anneesProposees().map((a) => ({ value: a, label: a }))}
              />
              {/* Matière : saisie libre (champ + liste de suggestions),
                  valeurs déjà connues du référentiel proposées — toute
                  valeur hors liste est mémorisée par le serveur à
                  l'enregistrement. */}
              <EditableSelect
                label={t("catalogue.f_subject")}
                obligatoire
                value={form.matiere}
                onChange={(v) => setForm((f) => ({ ...f, matiere: v }))}
                placeholder={t("adm_exams.ex_mathematiques")}
                options={(referentiel?.matiere ?? []).map((o) => ({ value: o.label || o.code, label: o.label || o.code }))}
              />
              <Field
                label={t("adm_exams.duree")}
                value={form.duree}
                onChange={(v) => setForm((f) => ({ ...f, duree: v }))}
                placeholder={t("adm_exams.ex_4h")}
              />
              <Field
                label={t("adm_exams.coefficient")}
                value={form.coefficient}
                onChange={(v) => setForm((f) => ({ ...f, coefficient: v }))}
                placeholder={t("adm_exams.ex_5")}
              />
            </div>

          {/* Séries : sélection multiple par puces (une épreuve peut couvrir
              PLUSIEURS séries) + champ libre pour une série hors référentiel.
              Les puces viennent de la table `referentiel_options` (onglet
              Paramètres), et toute nouvelle série saisie y est mémorisée
              (best-effort). */}
          <div>
            <p className="mb-1 font-mono-tag text-[10px] text-ink-soft">
              {t("adm_exams.series_filieres")} <span className="text-correction">*</span>
            </p>
            <div className="flex flex-wrap gap-1.5">
              {scopeOptions("serie").map(({ value: s, label }) => {
                const active = form.filieres.includes(s);
                return (
                  <button
                    key={s}
                    type="button"
                    onClick={() => toggleSerie(s)}
                    aria-pressed={active}
                    className={`flex items-center gap-1 rounded-full border px-3 py-1.5 text-xs transition-colors ${
                      active
                        ? "border-ink bg-ink text-paper"
                        : "border-ink-soft/25 text-ink-soft hover:border-highlight/50"
                    }`}
                  >
                    {active && <Check size={12} strokeWidth={2.5} aria-hidden="true" />}
                    {label}
                  </button>
                );
              })}
              {form.filieres
                .filter((s) => !scopeOptions("serie").some((o) => o.value === s))
                .map((s) => (
                  <button
                    key={s}
                    type="button"
                    onClick={() => toggleSerie(s)}
                    aria-pressed
                    className="flex min-h-[44px] items-center gap-1 rounded-full border border-ink bg-ink px-3 text-xs text-paper"
                  >
                    <Check size={12} strokeWidth={2.5} aria-hidden="true" />
                    {s}
                  </button>
                ))}
            </div>
            <input
              value={nouvelleSerie}
              onChange={(e) => setNouvelleSerie(e.target.value)}
              onKeyDown={(e) => {
                // Bug corrigé : l'input était contrôlé avec value="" —
                // chaque caractère tapé était ajouté comme série (taper
                // "ESP" créait "E", "S", "P") et le placeholder promettait
                // Entrée sans la gérer.
                if (e.key === "Enter") {
                  e.preventDefault();
                  const v = nouvelleSerie.trim();
                  if (v && !form.filieres.includes(v)) {
                    setForm((f) => ({ ...f, filieres: [...f.filieres, v] }));
                    // Mémorise la valeur hors liste dans le référentiel
                    // (best-effort, jamais bloquant) puis rafraîchit pour
                    // qu'elle apparaisse dans les puces.
                    void ensureReferentielOption("serie", v, authHeaders(token)).then(() =>
                      refreshReferentiel()
                    );
                  }
                  setNouvelleSerie("");
                }
              }}
              placeholder={t("adm_exams.ajouter_une_serie_hors_referentiel")}
              className="mt-2 min-h-[44px] w-full rounded-[2px] border border-ink-soft/25 bg-paper-raised px-3 text-xs"
            />
          </div>

          <label className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              checked={form.gratuit}
              onChange={(e) => setForm((f) => ({ ...f, gratuit: e.target.checked }))}
            />
            {t("catalogue.free_tip")}
          </label>

          {/* Rangée d'onglets des sujets : un onglet par sujet (Sujet 1,
              Sujet 2…) + bouton « + » pour en ajouter. Le sujet affiché
              ci-dessous suit l'onglet actif — chaque sujet garde son
              corrigé optionnel. */}
          <div role="group" aria-label={t("viewer.subjects_aria")} className="flex flex-wrap items-center gap-1.5">
            {form.sujets.map((s, i) => {
              const actif = s.index === sujetActifData.index;
              const label = t("adm_exams.sujet_n", { n: i + 1 });
              return (
                <div
                  key={s.index}
                  className={`flex items-center rounded-full border transition-colors ${
                    actif ? "border-ink bg-ink text-paper" : "border-ink-soft/20 text-ink-soft"
                  }`}
                >
                  <button
                    type="button"
                    id={`sujet-tab-${s.index}`}
                    aria-pressed={actif}
                    onClick={() => setSujetActif(s.index)}
                    onKeyDown={(e) => {
                      // Navigation clavier ←/→ entre les sujets.
                      const dir = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
                      if (!dir || form.sujets.length <= 1) return;
                      e.preventDefault();
                      const suivant = (i + dir + form.sujets.length) % form.sujets.length;
                      setSujetActif(form.sujets[suivant].index);
                    }}
                    className="min-h-[44px] rounded-full px-4 py-1.5 text-sm"
                  >
                    {label}
                  </button>
                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      removeSujet(s.index);
                    }}
                    aria-label={t("adm_exams.supprimer_sujet_n", { n: i + 1 })}
                    title={t("adm_exams.supprimer_sujet_n", { n: i + 1 })}
                    data-no-activate="true"
                    className={`min-h-[44px] self-stretch px-2 text-paper/60 hover:text-correction ${
                      actif ? "" : "text-ink-soft/60 hover:text-correction"
                    }`}
                  >
                    <X size={12} strokeWidth={2.5} aria-hidden="true" />
                  </button>
                </div>
              );
            })}
            <button
              type="button"
              onClick={addSujet}
              title={t("adm_exams.ajouter_un_sujet_a_cette")}
              aria-label={t("adm_exams.ajouter_un_sujet")}
              className="flex min-h-[44px] items-center gap-1 rounded-full border border-ink-soft/20 px-3 text-sm text-ink-soft transition-colors hover:border-highlight/50"
            >
              <Plus size={13} strokeWidth={2.5} aria-hidden="true" />
              {t("viewer.subject")}
            </button>
          </div>

          <div role="group" id="panel-sujets" aria-labelledby={`sujet-tab-${sujetActifData.index}`} className="space-y-4">
            <ContentBlock
              title={rangSujetActif === 1 ? t("viewer.subject") : t("adm_exams.paper_n", { n: rangSujetActif })}
              required={sujetActifData.index === 0}
              markdown={sujetActifData.contenu_markdown}
              mode={modeEditeur}
              onModeChange={changerMode}
              onChange={(v) => updateSujet(sujetActifData.index, "contenu_markdown", v)}
              onUpload={(file) => uploadImage(file, "sujet")}
              onImportMarkdown={(text) => importMarkdown(text, "sujet")}
              assets={form.assets.filter((a) => a.cible === "sujet")}
              documents={form.documents.filter((d) => d.cible === "sujet")}
              onDeleteImage={deleteImage}
              onDescribeImage={ouvrirDescription}
              onInsertImage={insertImageTag}
              onResizeImage={resizeImage}
              onDeleteDocument={deleteDocument}
            />

            <ContentBlock
              title={rangSujetActif === 1 ? t("adm_exams.corrige_optionnel") : t("adm_exams.corrige_n_rangsujetactif_optionnel", { rangSujetActif: rangSujetActif })}
              required={false}
              markdown={sujetActifData.corrige_markdown}
              mode={modeEditeur}
              onModeChange={changerMode}
              onChange={(v) => updateSujet(sujetActifData.index, "corrige_markdown", v)}
              onUpload={(file) => uploadImage(file, "corrige")}
              onImportMarkdown={(text) => importMarkdown(text, "corrige")}
              assets={form.assets.filter((a) => a.cible === "corrige")}
              documents={form.documents.filter((d) => d.cible === "corrige")}
              onDeleteImage={deleteImage}
              onDescribeImage={ouvrirDescription}
              onInsertImage={insertImageTag}
              onResizeImage={resizeImage}
              onDeleteDocument={deleteDocument}
            />
          </div>

          <div className="flex flex-wrap gap-2 border-t border-ink-soft/10 pt-4">
            <button
              type="submit"
              disabled={enCours !== null}
              className="min-h-[44px] rounded-full bg-ink px-5 text-sm text-paper disabled:opacity-60"
            >
              {enCours === "save" && (
                <Loader2 size={14} strokeWidth={2} className="mr-2 inline animate-spin" aria-hidden="true" />
              )}
              {enCours === "save" ? t("common.saving") : t("common.save")}
            </button>
            <button
              type="button"
              onClick={() => setAtelierOuvert(true)}
              className="min-h-[44px] rounded-full border border-ink-soft/25 px-5 text-sm"
            >
              {t("atelier.ouvrir")}
            </button>
            {form.id && (
              <>
                <button
                  type="button"
                  onClick={publish}
                  disabled={enCours !== null}
                  className="min-h-[44px] rounded-full bg-valide px-5 text-sm text-paper disabled:opacity-60"
                >
                  {enCours === "publish" && (
                    <Loader2 size={14} strokeWidth={2} className="mr-2 inline animate-spin" aria-hidden="true" />
                  )}
                  {enCours === "publish" ? t("adm_exams.publishing") : t("adm_exams.publish")}
                </button>
                <button
                  type="button"
                  onClick={unpublish}
                  disabled={enCours !== null}
                  className="min-h-[44px] rounded-full border border-ink-soft/25 px-5 text-sm disabled:opacity-60"
                >
                  {enCours === "unpublish" && (
                    <Loader2 size={14} strokeWidth={2} className="mr-2 inline animate-spin" aria-hidden="true" />
                  )}
                  {enCours === "unpublish" ? t("adm_exams.depublication") : t("adm_exams.depublier")}
                </button>
                <button
                  type="button"
                  onClick={() => remove(form.id!)}
                  disabled={enCours !== null}
                  className="min-h-[44px] rounded-full border border-correction/40 px-5 text-sm text-correction disabled:opacity-60"
                >
                  {t("profile.supprimer")}
                </button>
              </>
            )}
          </div>
          </form>
        )}
      </div>

      {/* Bouton flottant de l'assistant admin : fixé en bas à droite, il
          reste accessible pendant toute l'édition ; le tiroir s'ouvre
          par-dessus (arrière-plan assombri). */}
      <button
        type="button"
        onClick={() => setAssistantOuvert(true)}
        title={t("adm_exams.poser_une_question_a_l")}
        className="fixed bottom-6 right-6 z-30 flex min-h-[48px] items-center gap-2 rounded-full bg-ink px-5 text-sm font-medium text-paper shadow-lg"
      >
        <Bot size={18} strokeWidth={1.75} aria-hidden="true" />
        {t("adm_exams.assistant_epreuve")}
      </button>

      {/* Tiroir assistant admin : conversation persistée si l'épreuve est
          déjà enregistrée (`epreuveId`), sinon éphémère ; contexte =
          formulaire d'édition courant. */}
      {assistantOuvert && (
        <AdminAssistantPanel
          form={form}
          statut={statutForm}
          contexteId={form.id ?? lireBrouillon()}
          dossier={dossier}
          sujetActif={sujetActif}
          onClose={() => setAssistantOuvert(false)}
          onAppliquer={appliquerModifications}
          onAppliquerEdits={appliquerEditsAssistant}
          onAnnuler={annulerApplication}
        />
      )}

      {atelierOuvert && (
        <AtelierExercicesModal
          meta={{ matiere: form.matiere, classe: form.classe, evaluation: form.evaluation, filieres: form.filieres }}
          epreuveId={form.id}
          publiee={statutForm === "publie"}
          onInserer={insererAtelier}
          onAnnuler={annulerApplication}
          onClose={() => setAtelierOuvert(false)}
        />
      )}

      {descImage && (
        <DescriptionImageModal
          imageUrl={descImage.asset.url}
          initial={descImage.initial}
          onProposer={() => proposerDescription(descImage.asset)}
          onAppliquer={(d) => appliquerDescriptionImage(descImage.asset, d)}
          onClose={() => setDescImage(null)}
        />
      )}

      {confirmation && (
        <ConfirmDialog
          tone="danger"
          title={confirmation.titre}
          message={confirmation.message}
          onConfirm={confirmation.action}
          onClose={() => setConfirmation(null)}
        />
      )}
    </>
  );
}