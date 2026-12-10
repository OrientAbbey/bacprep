import { BookOpen, Calendar, CheckCircle2, Coins, GraduationCap, Layers } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { ComponentType, KeyboardEvent as ReactKeyboardEvent } from "react";
import { Link, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { api } from "../api/client";
import { EpreuveListItem, Filtres } from "../api/types";
import { useAuth } from "../shared/auth/AuthProvider";
import { Combobox } from "../shared/ui/Combobox";
import { Skeleton } from "../shared/ui/Skeleton";
import { CLASSES_SECONDAIRE, classeLabel } from "../shared/lib/referentiel";
import { detailServeur } from "../shared/lib/detailServeur";
import { getLang, t } from "../i18n";

/** Fait défiler doucement un élément nouvellement apparu dans le champ de
 * vision (respecte prefers-reduced-motion : déplacement instantané). */
function scrollIntoViewDoucement(el: HTMLElement | null) {
  if (!el) return;
  const reduced =
    typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  el.scrollIntoView({ behavior: reduced ? "auto" : "smooth", block: "nearest" });
}

type Scope = "epreuve" | "matiere_annee" | "matiere" | "annee" | "filiere";

/** Formule d'abonnement (table `plans`, éditable dans l'admin). */
interface Plan {
  id: string;
  scope: Scope;
  libelle: string;
  libelle_en: string;
  description: string;
  description_en: string;
  prix: number;
  /** Prix en AK (monnaie interne) ; `null` = formule non payable en AK. */
  prix_ak: number | null;
  duree_jours: number;
}

interface Pricing {
  plans: Plan[];
}

/** Champs de sélection requis par scope, et leur traduction en paramètre
 * API — SOURCE DE VÉRITÉ UNIQUE pour le garde anti-course du compte
 * d'épreuves ET la complétude de la sélection (ajouter un scope ou un
 * champ ne se fait plus qu'à un seul endroit). La portée "epreuve" transmet
 * `epreuve_id` au lieu de classe/série (toute portée large est achetée
 * DANS LE CADRE D'UNE CLASSE). */
const CHAMPS_PAR_SCOPE: Record<Scope, Record<string, string>> = {
  epreuve: { epreuveId: "epreuve_id" },
  matiere_annee: { classe: "classe", filiere: "filiere", matiere: "matiere", annee: "annee" },
  matiere: { classe: "classe", filiere: "filiere", matiere: "matiere" },
  annee: { classe: "classe", filiere: "filiere", annee: "annee" },
  filiere: { classe: "classe", filiere: "filiere" },
};
const PROVIDERS = [
  { value: "orange", label: "Orange Money" },
  { value: "mtn", label: "MTN Mobile Money" },
];

/**
 * Page de souscription. Le type d'abonnement (scope) se choisit en
 * premier (grille de cartes : libellé, prix, description) ; la classe
 * (requise pour toute portée autre que "épreuve précise" — un abonnement
 * est acheté dans le cadre d'une classe), la série, et le cas échéant
 * matière/année en découlent.
 *
 * La page est PUBLIQUE (pattern Stripe/Notion : on présente l'offre à
 * tout le monde) ; seule la souscription exige un compte — le visiteur
 * est renvoyé vers la connexion avec retour automatique.
 *
 * Deux garde-fous empêchent de proposer un paiement pour un contenu déjà
 * accessible :
 * - les épreuves déjà gratuites sont retirées de la liste "Épreuve
 *   précise" (s'y abonner n'apporterait rien) ;
 * - à chaque changement de sélection, `GET /api/subscriptions/deja-couvert`
 *   est interrogé ; s'il répond `true`, le moyen de paiement est masqué et
 *   remplacé par un message explicite (garde-fou dupliqué côté serveur).
 */
/** Page d'abonnement : formules disponibles et simulation de paiement. */
export function SubscribePage() {
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const location = useLocation();
  const { user, refreshUser } = useAuth();
  const [pricing, setPricing] = useState<Pricing | null>(null);
  const [filtres, setFiltres] = useState<Filtres>({ filieres: [], matieres: [], annees: [], evaluations: [] });
  const [epreuves, setEpreuves] = useState<EpreuveListItem[]>([]);

  const [scope, setScope] = useState<Scope>("epreuve");
  const [planId, setPlanId] = useState<string | null>(null);
  const [classe, setClasse] = useState("");
  const [filiere, setFiliere] = useState("");
  const [matiere, setMatiere] = useState("");
  const [annee, setAnnee] = useState("");
  const [epreuveId, setEpreuveId] = useState("");
  const [provider, setProvider] = useState("orange");
  const [count, setCount] = useState<number | null>(null);
  const [dejaCouvert, setDejaCouvert] = useState(false);
  const [step, setStep] = useState<"form" | "pending" | "confirmed">("form");
  const [reference, setReference] = useState<string | null>(null);
  const [erreur, setErreur] = useState<string | null>(null);
  const [erreurPricing, setErreurPricing] = useState(false);
  // Formule choisie ; à défaut, la première formule de la portée courante.
  const plan = pricing?.plans.find((p) => p.id === planId && p.scope === scope) ?? pricing?.plans.find((p) => p.scope === scope);

  // Primitive (et non l'identité de `searchParams`, qui peut changer à
  // chaque rendu du routeur) : évite de relancer les requêtes inutilement.
  const epreuveIdPre = searchParams.get("epreuve_id") ?? "";

  const chargerTarifs = useCallback(async () => {
    setErreurPricing(false);
    // Une relance automatique avant l'état d'erreur : un échec transitoire
    // (cold start, requête interrompue, service worker obsolète) ne doit pas
    // condamner la page. Le bouton « Réessayer » reste disponible ensuite.
    for (let essai = 0; essai < 2; essai += 1) {
      if (essai > 0) await new Promise((resolve) => setTimeout(resolve, 600));
      try {
        const res = await api.get<Pricing>("/api/pricing");
        // Garde de forme : sans tableau `plans`, la page planterait plus loin.
        if (res && Array.isArray(res.plans)) {
          setPricing(res);
          return;
        }
      } catch {
        // Nouvelle tentative (une seule) ; l'erreur n'est signalée qu'à la fin.
      }
    }
    setErreurPricing(true);
  }, []);

  useEffect(() => {
    chargerTarifs();
    // limit=100 (plafond serveur) : la page n'a besoin que du libellé des
    // épreuves proposables — charger TOUT le catalogue était incohérent
    // avec le catalogue paginé à 24.
    api.get<EpreuveListItem[]>("/api/epreuves?limit=100").then(setEpreuves).catch(() => {});

    // Préremplissage depuis le catalogue (clic sur une épreuve verrouillée)
    if (epreuveIdPre) {
      setScope("epreuve");
      setEpreuveId(epreuveIdPre);
    }
  }, [epreuveIdPre, chargerTarifs]);

  // Filtres dynamiques dans le cadre de la classe choisie.
  useEffect(() => {
    const params = classe ? `?classe=${encodeURIComponent(classe)}` : "";
    // Silence volontaire : filtres secondaires, la page reste utilisable
    // avec des listes vides (message explicite déjà en place côté UI).
    api.get<Filtres>(`/api/epreuves/filtres${params}`).then(setFiltres).catch(() => {});
  }, [classe]);

  const selectedEpreuve = epreuves.find((e) => e.id === epreuveId);

  /** Épreuves proposables à l'abonnement "épreuve précise" : on retire
   * celles déjà gratuites (s'y abonner ne débloquerait rien de plus). */
  const epreuvesFiltrees = useMemo(() => epreuves.filter((e) => !e.gratuit), [epreuves]);

  // Valeurs courantes des champs de sélection, indexables par nom de champ
  // (cf. CHAMPS_PAR_SCOPE) — redériver des états listés dans les deps.
  const selection: Record<string, string> = { epreuveId, classe, filiere, matiere, annee };

  useEffect(() => {
    // Garde anti-course : les deux requêtes s'enchaînent en await — changer
    // de scope/classe/filière entre-temps ne doit pas afficher le
    // count/dejaCouvert d'une sélection antérieure (page de paiement !).
    let stale = false;
    async function refresh() {
      const complete = Object.keys(CHAMPS_PAR_SCOPE[scope]).every((champ) => Boolean(selection[champ]));
      if (!complete) {
        setCount(null);
        setDejaCouvert(false);
        return;
      }
      const baseParams: Record<string, string> = {};
      for (const [champ, param] of Object.entries(CHAMPS_PAR_SCOPE[scope])) {
        baseParams[param] = selection[champ];
      }

      const countParams = new URLSearchParams(baseParams);
      const countRes = await api.get<{ count: number }>(`/api/epreuves/count?${countParams.toString()}`);
      if (stale) return;
      setCount(countRes.count);

      const couvertParams = new URLSearchParams({ scope, ...baseParams });
      const couvertRes = await api.get<{ deja_couvert: boolean }>(
        `/api/subscriptions/deja-couvert?${couvertParams.toString()}`
      );
      if (stale) return;
      setDejaCouvert(couvertRes.deja_couvert);
    }
    // Silence volontaire : count/dejaCouvert sont des indications
    // secondaires d'interface — le checkout re-vérifie côté serveur.
    refresh().catch(() => {});
    return () => {
      stale = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [scope, classe, filiere, matiere, annee, epreuveId]);

  const selectionComplete = Object.keys(CHAMPS_PAR_SCOPE[scope]).every((champ) => Boolean(selection[champ]));

  // Quand la carte récapitulative apparaît (sélection devenue complète) ou
  // grandit au fil des choix, on l'amène doucement dans le champ de vision —
  // sans ça, elle naissait SOUS le pli et l'élève devait chercher le scroll.
  const recapRef = useRef<HTMLDivElement>(null);
  const scopeGroupRef = useRef<HTMLDivElement>(null);
  const pendingTitleRef = useRef<HTMLParagraphElement>(null);
  const confirmedRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (selectionComplete) scrollIntoViewDoucement(recapRef.current);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectionComplete, scope, classe, filiere, matiere, annee, epreuveId]);

  // Navigation clavier du radiogroup (WAI-ARIA) : flèches et Home/End
  // déplacent sélection ET focus ; seul le bouton sélectionné reste dans
  // l'ordre de tabulation (roving tabIndex).
  function handleScopeKeyDown(e: ReactKeyboardEvent<HTMLDivElement>) {
    const radios = Array.from(
      scopeGroupRef.current?.querySelectorAll<HTMLButtonElement>('[role="radio"]') ?? []
    );
    const index = radios.findIndex((el) => el === document.activeElement);
    if (index === -1) return;
    let next = index;
    switch (e.key) {
      case "ArrowDown":
      case "ArrowRight":
        next = (index + 1) % radios.length;
        break;
      case "ArrowUp":
      case "ArrowLeft":
        next = (index - 1 + radios.length) % radios.length;
        break;
      case "Home":
        next = 0;
        break;
      case "End":
        next = radios.length - 1;
        break;
      default:
        return;
    }
    e.preventDefault();
    const cible = pricing?.plans[next];
    if (cible) {
      setScope(cible.scope);
      setPlanId(cible.id);
    }
    radios[next]?.focus();
  }

  // Quand on change d'étape, l'ancien panneau (et son déclencheur dispa-
  // raissant) retirait le focus, qui retombait au body : on le ramène sur
  // le panneau nouvellement rendu.
  useEffect(() => {
    const raf = requestAnimationFrame(() => {
      if (step === "pending") pendingTitleRef.current?.focus({ preventScroll: true });
      else if (step === "confirmed") confirmedRef.current?.focus({ preventScroll: true });
    });
    return () => cancelAnimationFrame(raf);
  }, [step]);

  /** Phrase de synthèse en langage naturel décrivant ce que la sélection
   * courante débloque — accompagne (sans le remplacer) le détail en
   * tuiles ci-dessous. */
  function summarySentence(): string {
    const m = matiere || "…";
    const an = annee || "…";
    const f = filiere || "…";
    if (scope === "epreuve" && selectedEpreuve) {
      const corr = selectedEpreuve.corrige_disponible ? ` ${t("et le corrigé")}` : "";
      return t("Débloque le sujet{corr} de {matiere} — {annee}.", { corr, matiere: selectedEpreuve.matiere, annee: selectedEpreuve.annee });
    }
    const ctx = classe ? ` (${classeLabel(classe)})` : "";
    if (scope === "matiere_annee") return t("Débloque toutes les épreuves de {matiere} pour l'année {annee}, série {filiere}{ctx}.", { matiere: m, annee: an, filiere: f, ctx });
    if (scope === "matiere") return t("Débloque toutes les épreuves de {matiere} (toutes années), série {filiere}{ctx}.", { matiere: m, filiere: f, ctx });
    if (scope === "annee") return t("Débloque toutes les épreuves de l'année {annee} (toutes matières), série {filiere}{ctx}.", { annee: an, filiere: f, ctx });
    return t("Débloque tout le contenu de la série {filiere} en {classe} — toutes matières, toutes années.", { filiere: f, classe: classe ? classeLabel(classe) : "…" });
  }

  /** Lance le paiement simulé pour la sélection courante. Le backend
   * refuse (409) si la sélection est en réalité déjà couverte. */
  async function startCheckout() {
    setErreur(null);
    try {
      const res = await api.post<{ reference_agregateur: string }>("/api/subscriptions/checkout", {
        scope,
        classe: scope === "epreuve" ? undefined : classe,
        filiere: scope === "epreuve" ? undefined : filiere,
        matiere: ["matiere_annee", "matiere"].includes(scope) ? matiere : undefined,
        annee: ["matiere_annee", "annee"].includes(scope) ? annee : undefined,
        epreuve_id: scope === "epreuve" ? epreuveId : undefined,
        plan_id: plan?.id,
        provider,
      });
      setReference(res.reference_agregateur);
      setStep("pending");
    } catch (err) {
      setErreur(detailServeur(err) ?? t("Cette sélection est déjà accessible, ou une erreur est survenue — réessaie."));
    }
  }

  /** Achat réglé en AK : débit immédiat du solde interne, abonnement actif
   * sans passer par un agrégateur (donc sans étape « en attente »). Le
   * serveur re-vérifie tout (solde, couverture, prix) : on n'affiche que son
   * verdict — 402 « Solde AK insuffisant » compris. */
  async function acheterEnAK() {
    setErreur(null);
    try {
      await api.post("/api/subscriptions/checkout-ak", {
        scope,
        classe: scope === "epreuve" ? undefined : classe,
        filiere: scope === "epreuve" ? undefined : filiere,
        matiere: ["matiere_annee", "matiere"].includes(scope) ? matiere : undefined,
        annee: ["matiere_annee", "annee"].includes(scope) ? annee : undefined,
        epreuve_id: scope === "epreuve" ? epreuveId : undefined,
        plan_id: plan?.id,
      });
      // Le solde a changé côté serveur : on relit l'utilisateur pour que la
      // pastille d'en-tête et le profil affichent le bon montant.
      await refreshUser();
      setStep("confirmed");
    } catch (err) {
      setErreur(
        detailServeur(err) ??
          t("Solde insuffisant pour payer en AK — gagne des AK en te connectant chaque jour."),
      );
    }
  }

  async function simulatePayment() {
    if (!reference) return;
    try {
      await api.post("/api/payments/simulate-webhook", { reference_agregateur: reference });
      setStep("confirmed");
    } catch {
      setErreur(t("La confirmation du paiement a échoué — réessaie."));
    }
  }

  if (erreurPricing) {
    return (
<div
        role="alert"
        className="rounded-lg border border-correction/30 bg-correction-soft p-6 text-correction"
      >
        {t("La grille tarifaire n'a pas pu être chargée.")}{" "}
        <button type="button" onClick={chargerTarifs} className="underline">
          {t("Réessayer")}
        </button>
      </div>
    );
  }

  if (!pricing)
    return (
      <div className="space-y-6" aria-busy="true">
        <Skeleton className="h-8 w-40" />
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-5" aria-busy="true">
          {Array.from({ length: 5 }).map((_, i) => (
            <div key={i} className="space-y-2 rounded-lg border border-ink-soft/15 bg-paper-raised p-4">
              <Skeleton className="h-5 w-2/3" />
              <Skeleton className="h-4 w-1/3" />
              <Skeleton className="h-3 w-full" />
            </div>
          ))}
        </div>
        <div className="space-y-3 rounded-lg border border-ink-soft/15 bg-paper-raised p-5">
          <Skeleton className="h-10 w-2/3" />
          <Skeleton className="h-4 w-full" />
          <Skeleton className="h-4 w-5/6" />
        </div>
      </div>
    );

  return (
    <div className="space-y-6">
      <h1 className="font-serif-brand text-2xl">{t("S'abonner")}</h1>

      {step === "confirmed" ? (
        <div
          ref={confirmedRef}
          tabIndex={-1}
          className="space-y-4 rounded-lg border border-valide/30 bg-valide-soft p-6 text-valide"
        >
          <p className="font-medium">{t("Paiement confirmé — ton abonnement est actif.")}</p>
          <div className="flex flex-wrap gap-2">
            {scope === "epreuve" && epreuveId ? (
              <Link
                to={`/epreuve/${epreuveId}`}
                className="min-h-[44px] rounded-full bg-valide px-4 py-2 text-sm font-medium text-paper"
              >
                {t("Ouvrir l'épreuve")}
              </Link>
            ) : (
              <Link
                to="/catalogue"
                className="min-h-[44px] rounded-full bg-valide px-4 py-2 text-sm font-medium text-paper"
              >
                {t("Voir le catalogue")}
              </Link>
            )}
            <Link
              to="/profil"
              className="min-h-[44px] rounded-full border border-valide/40 px-4 py-2 text-sm font-medium text-valide"
            >
              {t("Aller à mon profil")}
            </Link>
          </div>
        </div>
      ) : step === "pending" ? (
        // text-ink (pas text-highlight-ink) : highlight-ink est un token
        // FIXE pensé pour du texte sur le fond `highlight` (jaune vif) qui
        // ne change pas de teinte — posé ici sur `highlight-soft` (qui,
        // lui, s'assombrit fortement en mode sombre), il devenait
        // quasiment illisible (texte très sombre sur fond très sombre).
        <div className="space-y-4 rounded-lg border border-highlight/30 bg-highlight-soft p-6">
          <p ref={pendingTitleRef} tabIndex={-1} className="text-ink">
            {t("Paiement en attente — référence")} <span className="font-mono-tag">{reference}</span>.{" "}
            {t("Dans une vraie intégration, tu confirmerais via Orange Money / MTN MoMo. Ici, simule la confirmation :")}
          </p>
          <button
            onClick={simulatePayment}
            className="min-h-[44px] rounded-full bg-ink px-5 text-sm font-medium text-paper"
          >
            {t("Simuler la confirmation du paiement")}
          </button>
        </div>
      ) : (
        // Deux colonnes sur lg : sélecteur de plans à gauche, récap de
        // commande (prix + moyens de paiement) à droite, sticky — le
        // récap suit l'élève pendant qu'il affine sa sélection.
        <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,340px)]">
          <div className="min-w-0 space-y-6">
          {/* Le type d'abonnement se choisit dans une grille de cartes :
              libellé + prix + description (le tarif le plus lisible en
              un coup d'œil, au lieu de pills compactes). */}
          <div
            ref={scopeGroupRef}
            role="radiogroup"
            aria-label={t("Type d'abonnement")}
            onKeyDown={handleScopeKeyDown}
            className="grid grid-cols-1 gap-3 sm:grid-cols-2"
          >
            {pricing.plans.map((p) => {
              const actif = plan?.id === p.id;
              return (
                <button
                  key={p.id}
                  type="button"
                  role="radio"
                  aria-checked={actif}
                  tabIndex={actif ? 0 : -1}
                  onClick={() => {
                    setScope(p.scope);
                    setPlanId(p.id);
                  }}
                  className={`flex flex-col rounded-lg border p-4 text-left transition-colors ${
                    actif
                      ? "border-highlight bg-highlight-soft/40"
                      : "border-ink-soft/20 bg-paper-raised hover:border-highlight/50"
                  } focus-visible:border-highlight`}
                >
                  <span className="flex items-center justify-between gap-2">
                    <span className="font-serif-brand text-base">{(getLang() === "en" && p.libelle_en) || p.libelle}</span>
                    {actif && <CheckCircle2 size={16} strokeWidth={2} aria-hidden="true" className="text-highlight-text" />}
                  </span>
                  <span className={`mt-1 font-mono-tag text-sm ${actif ? "text-ink" : "text-ink-soft"}`}>
                    {p.prix} {t("FCFA")}
                    <span className="text-[10px] text-slate"> {t("/ {n} j", { n: p.duree_jours })}</span>
                  </span>
                  {p.prix_ak != null && (
                    <span className="mt-0.5 font-mono-tag text-[10px] text-slate">
                      {t("ou {n} AK", { n: p.prix_ak })}
                    </span>
                  )}
                  <span className="mt-1.5 text-xs text-slate">{(getLang() === "en" && p.description_en) || p.description}</span>
                  {(p.scope === "matiere" || p.scope === "filiere") && (
                    <span className="mt-1.5 inline-flex w-fit rounded-full bg-valide/10 px-2 py-0.5 font-mono-tag text-[10px] text-valide">
                      {t("Génération d'épreuves incluse")}
                    </span>
                  )}
                </button>
              );
            })}
          </div>

          {scope === "epreuve" ? (
            <Combobox
              label={t("Épreuve")}
              value={epreuveId}
              onChange={setEpreuveId}
              options={epreuvesFiltrees.map((e) => ({
                value: e.id,
                label: `${e.matiere} — ${e.annee} (${e.filieres.join(", ")})`,
              }))}
            />
          ) : (
            <div className="flex flex-wrap gap-4">
              <Combobox
                label={t("Classe")}
                value={classe}
                onChange={setClasse}
                options={CLASSES_SECONDAIRE.map((c) => ({ value: c.code, label: c.label }))}
              />
              <Combobox
                label={t("Série")}
                value={filiere}
                onChange={setFiliere}
                options={filtres.filieres.map((f) => ({ value: f, label: f }))}
              />
              {["matiere_annee", "matiere"].includes(scope) && (
                <Combobox
                  label={t("Matière")}
                  value={matiere}
                  onChange={setMatiere}
                  options={filtres.matieres.map((m) => ({ value: m, label: m }))}
                />
              )}
              {["matiere_annee", "annee"].includes(scope) && (
                <Combobox
                  label={t("Année")}
                  value={annee}
                  onChange={setAnnee}
                  options={filtres.annees.map((a) => ({ value: a, label: a }))}
                />
              )}
            </div>
          )}
          </div>

          {/* Colonne récapitulative : sticky, elle suit la sélection. */}
          <aside className="min-w-0 space-y-6 lg:sticky lg:top-24">
          {/* Carte récapitulative : bandeau prix mis en avant, phrase de
              synthèse, puis le détail en tuiles à icônes. Elle est amenée
              dans le champ de vision dès qu'elle apparaît (voir effet
              `recapRef` ci-dessus). */}
          {selectionComplete && (
            <div ref={recapRef} className="overflow-hidden rounded-lg border border-ink-soft/15 bg-paper-raised shadow-sm">
              <div className="bg-highlight-soft px-6 py-5 text-center">
                <p className="font-mono-tag text-[10px] text-ink-soft">{t("Prix de l'abonnement")}</p>
                <p className="font-serif-brand text-4xl text-ink">
                  {plan?.prix} <span className="text-lg font-sans font-normal text-ink-soft">{t("FCFA")}</span>
                </p>
                <p className="text-xs text-ink-soft">{t("valable {n} jours", { n: plan?.duree_jours ?? "" })}</p>
                {/* Description lisible de la portée choisie (2 lignes max),
                    fournie par le backend — même vocabulaire partout. */}
                {plan?.description && <p className="mx-auto mt-2 max-w-sm text-xs text-ink-soft">{(getLang() === "en" && plan.description_en) || plan.description}</p>}
              </div>

              <div className="space-y-4 p-5">
                <p className="text-sm text-ink-soft">{summarySentence()}</p>

                <div className="grid grid-cols-2 gap-3">
                  {scope !== "epreuve" && <InfoTile icon={GraduationCap} label={t("Classe")} value={classe ? classeLabel(classe) : "—"} />}
                  {scope !== "epreuve" && <InfoTile icon={GraduationCap} label={t("Série")} value={filiere || "—"} />}
                  {scope === "epreuve" && selectedEpreuve && (
                    <InfoTile icon={GraduationCap} label={t("Séries")} value={selectedEpreuve.filieres.join(", ")} />
                  )}
                  {["matiere_annee", "matiere"].includes(scope) && (
                    <InfoTile icon={BookOpen} label={t("Matière")} value={matiere || "—"} />
                  )}
                  {scope === "epreuve" && selectedEpreuve && (
                    <InfoTile icon={BookOpen} label={t("Matière")} value={selectedEpreuve.matiere} />
                  )}
                  {["matiere_annee", "annee"].includes(scope) && (
                    <InfoTile icon={Calendar} label={t("Année")} value={annee || "—"} />
                  )}
                  {scope === "epreuve" && selectedEpreuve && (
                    <InfoTile icon={Calendar} label={t("Année")} value={selectedEpreuve.annee} />
                  )}
                  <InfoTile icon={Layers} label={t("Épreuves couvertes")} value={String(count ?? "…")} />
                </div>

                {erreur && (
                  <p role="alert" className="text-sm text-correction">
                    {erreur}
                  </p>
                )}

                {/* Révélation progressive : moyen de paiement uniquement si
                    la sélection couvre au moins une épreuve ET n'est pas
                    déjà entièrement accessible (gratuite ou déjà abonnée).
                    Visiteur : la souscription exige un compte — CTA de
                    connexion avec retour automatique vers cette page. */}
                {count !== null && count > 0 && !dejaCouvert ? (
                  !user ? (
                    <div className="space-y-3 border-t border-dashed border-ink-soft/20 pt-4">
                      <p className="text-sm text-ink-soft">
                        {t("La souscription nécessite un compte — tes abonnements suivent ton profil.")}
                      </p>
                      <button
                        type="button"
                        onClick={() => navigate("/connexion", { state: { from: location } })}
                        className="min-h-[44px] w-full rounded-full bg-ink text-sm font-medium text-paper hover:opacity-90"
                      >
                        {t("Se connecter pour souscrire")}
                      </button>
                    </div>
                  ) : (
                    <div className="space-y-3 border-t border-dashed border-ink-soft/20 pt-4">
                      <div className="flex gap-2">
                        {PROVIDERS.map((p) => (
                          <button
                            key={p.value}
                            onClick={() => setProvider(p.value)}
                            aria-pressed={provider === p.value}
                            className={`flex items-center gap-2 rounded-full border px-3 py-2 text-sm transition-colors ${
                              provider === p.value
                                ? "border-ink"
                                : "border-ink-soft/20 text-ink-soft hover:border-ink-soft/50"
                            }`}
                          >
                            <span
                              className={`h-2.5 w-2.5 rounded-full ${p.value === "orange" ? "bg-highlight" : "bg-valide"}`}
                            />
                            {p.label}
                          </button>
                        ))}
                      </div>
                      <button
                        onClick={startCheckout}
                        className="min-h-[44px] w-full rounded-full bg-ink text-sm font-medium text-paper"
                      >
                        {t("Continuer vers le paiement")}
                      </button>

                      {/* Seconde voie de règlement : la monnaie interne.
                          Le débit est immédiat (pas d'agrégateur, pas
                          d'étape « en attente ») — le serveur re-vérifie le
                          solde et renvoie 402 s'il manque des AK. */}
                      {plan?.prix_ak != null && (
                        <div className="space-y-2 border-t border-dashed border-ink-soft/20 pt-4">
                          <p className="text-sm text-ink-soft">
                            {t("Ou paie avec ton solde : {n} AK", { n: plan.prix_ak })}
                          </p>
                          <p className="font-mono-tag text-[10px] text-slate">
                            {t("Ton solde : {n} AK", { n: user.solde_ak ?? 0 })}
                          </p>
                          <button
                            onClick={acheterEnAK}
                            disabled={(user.solde_ak ?? 0) < plan.prix_ak}
                            className="flex min-h-[44px] w-full items-center justify-center gap-2 rounded-full border border-highlight/60 text-sm font-medium text-ink disabled:cursor-not-allowed disabled:opacity-50"
                          >
                            <Coins size={15} strokeWidth={1.75} aria-hidden="true" className="text-highlight-text" />
                            {t("Payer avec mes AK")}
                          </button>
                        </div>
                      )}
                    </div>
                  )
                ) : count !== null && dejaCouvert ? (
                  <p className="border-t border-dashed border-ink-soft/20 pt-4 text-sm text-valide">
                    {t("Tu as déjà accès à ce contenu (gratuit ou déjà couvert par un abonnement actif) — aucun paiement nécessaire.")}
                  </p>
                ) : (
                  count !== null && (
                    <p className="border-t border-dashed border-ink-soft/20 pt-4 text-sm text-correction">
                      {t("Cette combinaison ne couvre aucune épreuve publiée pour l'instant — ajuste ta sélection.")}
                    </p>
                  )
                )}
              </div>
            </div>
          )}
          </aside>
          </div>
      )}
    </div>
  );
}

/** Tuile icône + libellé + valeur du récapitulatif d'abonnement — remplace
 * l'ancien tableau à deux colonnes, trop dense et peu visuel. */
function InfoTile({
  icon: Icon,
  label,
  value,
}: {
  icon: ComponentType<{ size?: number; strokeWidth?: number; className?: string }>;
  label: string;
  value: string;
}) {
  return (
    <div className="flex items-start gap-2.5 rounded-lg border border-ink-soft/15 bg-paper p-3">
      <Icon size={16} strokeWidth={1.75} className="mt-0.5 shrink-0 text-highlight-text" />
      <div className="min-w-0">
        <p className="font-mono-tag text-[10px] text-ink-soft">{label}</p>
        <p className="truncate text-sm font-medium text-ink">{value}</p>
      </div>
    </div>
  );
}
