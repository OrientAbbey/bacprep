import { definirImmersif, echapQuitteImmersion, useImmersif } from "../lib/immersif";
import { HelpCircle, Maximize2, Minimize2 } from "lucide-react";
import { Link } from "react-router-dom";
import { ecrireMenuReplie, lireMenuReplie } from "../lib/adminMenu";
import { Rich } from "../components/Rich";
import { useEffect, useState } from "react";
import { Eye, EyeOff } from "lucide-react";
import { api, ApiError } from "../api/client";
import { AdminStats } from "../api/types";
import { useToast } from "../components/Toast";
import { useAuth } from "../auth/AuthProvider";
import { EpreuvesPanel } from "./admin/EpreuvesPanel";
import { GabaritsPanel } from "./admin/GabaritsPanel";
import { ImportPanel } from "./admin/ImportPanel";
import { JournalPanel } from "./admin/JournalPanel";
import { NotificationsPanel } from "./admin/NotificationsPanel";
import { AdminAgentDock } from "./admin/AdminAgentDock";
import { AdminNav, ONGLETS, type OngletAdmin } from "./admin/AdminNav";
import type { TranslationKey } from "../i18n/fr";
import { ParametresPanel } from "./admin/ParametresPanel";
import { PlansPanel } from "./admin/PlansPanel";
import { SauvegardesPanel } from "./admin/SauvegardesPanel";
import { SignalementsPanel } from "./admin/SignalementsPanel";
import { StatsPanel } from "./admin/StatsPanel";
import { UtilisateursPanel } from "./admin/UtilisateursPanel";
import { authHeaders } from "./admin/shared";
import { useT } from "../i18n/I18nProvider";
import { Spinner } from "../components/Spinner";
import { messageErreur } from "../lib/erreurs";

type Onglet = OngletAdmin;

/** Coquille du back-office : connexion admin, onglets, statistiques et
 * battement de cœur du verrou. Chaque onglet vit dans son propre panneau
 * (pages/admin/*) — ce fichier ne fait que le routage interne. */
export function AdminPage() {
  const t = useT();
  const { showToast } = useToast();
  const { user } = useAuth();
  const email = user?.email ?? "";
  const [token, setToken] = useState("");
  const [loginToken, setLoginToken] = useState("");
  const [loginBusy, setLoginBusy] = useState(false);
  const [showToken, setShowToken] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [blocker, setBlocker] = useState<{ message: string; active_email: string } | null>(null);

  // Onglet initial lisible depuis l'URL (/admin?tab=utilisateurs) : lien
  // profond depuis le journal d'audit ou un signet — les onglets restent
  // ensuite pilotés par les boutons (pas de synchronisation bidirectionnelle
  // volontaire pour garder l'URL stable).
  // Incrémenté après une action confirmée dans l'assistant : remonte les
  // panneaux (hors Épreuves, dont le formulaire en cours est préservé).
  const [refreshKey, setRefreshKey] = useState(0);
  const [tab, setTab] = useState<Onglet>(() => {
    const t = new URLSearchParams(window.location.search).get("tab");
    return (ONGLETS as readonly string[]).includes(t as string)
      ? (t as Onglet)
      : "epreuves";
  });

  const [stats, setStats] = useState<AdminStats | null>(null);
  // Vérification de la session en cours de sondage à l'ouverture : évite le
  // FLASH du formulaire de connexion pendant que /stats répond (la session
  // vit dans un cookie httpOnly illisible par le JS — voir commentaire du
  // sondage ci-dessous). Un écran de vérification (spinner) tient lieu de
  // formulaire jusqu'à la réponse.
  const [verification, setVerification] = useState(true);
  // Épreuve demandée depuis le journal d'audit (lien cliquable) : le shell
  // bascule sur l'onglet Épreuves et EpreuvesPanel précharge son détail.
  const [detailAOpenir, setDetailAOpenir] = useState<string | null>(null);

  // Navigation clavier des onglets (pattern WAI-ARIA) : flèches droite/
  // gauche, Origine (Home) et Fin circulent dans l'ordre visuel affiché.
  // Menu des onglets replié (préférence mémorisée) : le contenu récupère la largeur de la barre latérale.
  /** Étiquette d'un onglet (avec les compteurs d'utilisateurs et de signalements ouverts). */
  const libelleOnglet = (o: Onglet): string => {
    if (o === "utilisateurs") return `${t("adm_users.utilisateurs")}${stats?.utilisateurs ? ` (${stats.utilisateurs})` : ""}`;
    if (o === "signalements") return `${t("adm_reports.signalements")}${stats?.signalements_ouverts ? ` (${stats.signalements_ouverts})` : ""}`;
    const noms: Record<string, TranslationKey> = {
      epreuves: "adm.tab_exams",
      import: "adm.tab_import",
      gabarits: "adm.tab_gabarits",
      sauvegardes: "adm_backup.sauvegardes",
      formules: "adm.tab_plans",
      parametres: "adm.parametres",
      notifications: "nav.notifications",
      journal: "adm.tab_log",
    };
    return t(noms[o]);
  };

  const [immersif, setImmersif] = useImmersif();
  // Quitter la page quitte le plein écran ; Échap aussi (sauf dans un champ de saisie ou une boîte de dialogue).
  useEffect(() => () => definirImmersif(false), []);
  useEffect(() => {
    if (!immersif) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape" && echapQuitteImmersion(e.target as HTMLElement | null)) setImmersif(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [immersif, setImmersif]);
  const [menuReplie, setMenuReplie] = useState(lireMenuReplie);
  const changerMenuReplie = (replie: boolean) => {
    setMenuReplie(replie);
    ecrireMenuReplie(replie);
  };

  function onTabsKeyDown(e: React.KeyboardEvent, current: Onglet) {
    const order = ONGLETS;
    const idx = order.indexOf(current);
    let next: Onglet | null = null;
    if (e.key === "ArrowRight" || e.key === "ArrowDown") next = order[(idx + 1) % order.length];
    else if (e.key === "ArrowLeft" || e.key === "ArrowUp") next = order[(idx - 1 + order.length) % order.length];
    else if (e.key === "Home") next = order[0];
    else if (e.key === "End") next = order[order.length - 1];
    if (!next) return;
    e.preventDefault();
    setTab(next);
    document.getElementById(`admin-tab-${next}`)?.focus();
  }

  /** Session admin expirée côté serveur (401) : repasse par le formulaire
   * de connexion avec un champ jeton VIDÉ (le jeton de la session précédente
   * ne doit pas rester lisible sur un poste partagé). Retourne vrai si c'était
   * un 401 — les autres erreurs restent à la charge de l'appelant. */
  function handle401(err: unknown): boolean {
    if (!(err instanceof ApiError && err.status === 401)) return false;
    setToken("");
    setLoginToken("");
    setShowToken(false);
    setError(null);
    setBlocker(null);
    return true;
  }

  // Même purge, sans valeur de retour — à passer aux panneaux qui n'ont pas
  // accès à setToken (EpreuvesPanel gère ses 401 localement).
  function onSessionExpiree() {
    handle401(new ApiError(401, t("adm.expiree")));
  }

  // 401 signalé par un panneau distant (purgerSessionExpiree) : le shell
  // purge sa session — la page repasse par le formulaire SANS rechargement.
  useEffect(() => {
    const handler = () => handle401(new ApiError(401, t("adm.expiree")));
    window.addEventListener("admin:session-expiree", handler);
    return () => window.removeEventListener("admin:session-expiree", handler);
  }, []);

  async function loadStats(t: string): Promise<boolean> {
    try {
      const s = await api.get<AdminStats>("/api/admin/stats", authHeaders(t));
      setStats(s);
      return true;
    } catch (err) {
      handle401(err);
      return false;
    }
  }

  // À l'ouverture de la page, le jeton de session (cookie httpOnly) n'est
  // pas lisible par le JavaScript : on sonde le verrou via /stats —
  // succès = la session a survécu au rechargement, 401 = formulaire de
  // connexion. Chargement des stats initié ici UNIQUEMENT (pas d'effet
  // [token], qui rechargerait deux fois à l'ouverture).
  useEffect(() => {
    let alive = true;
    loadStats("actif").then((ok) => {
      if (!alive) return;
      setVerification(false);
      if (ok) setToken("actif");
    });
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Battement de cœur : tant que la console est ouverte, signale au serveur
  // que l'admin est actif (l'endpoint rafraîchit le verrou). Sans lui,
  // rester immobile sur une page (tableau utilisateurs, journal) laissait
  // expirer le verrou au bout du délai configuré et les chargements
  // suivants répondaient 401 — affichés à tort comme des « listes vides ».
  // QUITTER /admin arrête les battements : le verrou expire alors après
  // ADMIN_SESSION_TIMEOUT_MINUTES (défaut 3 min), conformément au
  // comportement attendu.
  useEffect(() => {
    if (!token) return;
    // Garde anti-recouvrement : sans elle, un serveur qui met plus de 30 s à
    // répondre voit les battements s'empiler (plusieurs requêtes ouvertes en
    // parallèle) et, à l'expiration, appeler handle401 autant de fois.
    let enVol = false;
    const battement = setInterval(async () => {
      if (enVol) return;
      enVol = true;
      try {
        await api.post("/api/admin/heartbeat", undefined, authHeaders(token));
      } catch (err) {
        handle401(err);
      } finally {
        enVol = false;
      }
    }, 30_000);
    return () => clearInterval(battement);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token]);

  async function login(force = false) {
    if (loginBusy) return;
    setError(null);
    setBlocker(null);
    setLoginBusy(true);
    try {
      await api.post<{ email: string }>("/api/admin/login", {
        token: loginToken,
        force,
      });
      // Le serveur a posé le cookie httpOnly : la session est active, mais
      // le jeton reste invisible pour le JS — `token` n'est qu'un drapeau.
      setToken("actif");
      // Le cookie est déjà posé : charge les stats immédiatement au lieu de
      // laisser le tableau de bord sans compteurs jusqu'à un rafraîchissement.
      void loadStats("actif");
      showToast(t("adm.connecte_en_tant_que_email", { email: email }), "success");
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        setBlocker(err.detail as { message: string; active_email: string });
      } else {
        // Dit la VRAIE cause : hors connexion, délai, trop de tentatives, erreur serveur — et seulement pour un
        // refus (401/403) la raison donnée par le serveur (jeton invalide, compte non autorisé…).
        setError(messageErreur(err, t, "adm.connexion_refusee_verifie_le_jeton"));
      }
    } finally {
      setLoginBusy(false);
    }
  }

  function onLoginSubmit(e: React.FormEvent) {
    e.preventDefault();
    login(false);
  }

  async function logoutAdmin() {
    try {
      // La session part par le cookie httpOnly ; le serveur l'efface.
      await api.post("/api/admin/logout", undefined, authHeaders(token));
    } catch {
      // ÉCHEC : on ne vide PAS l'état. Le cookie de session reste valide
      // côté serveur, donc afficher l'écran de connexion ferait croire à une
      // déconnexion alors que la session est toujours active — le prochain
      // appel du navigateur repartirait avec le cookie. Prévenir l'admin et
      // le laisser réessayer.
      setError(t("adm.deconnexion_impossible_la_session_reste"));
      return;
    }
    // Reset complet du formulaire : sans lui, les identifiants de la
    // session précédente restaient affichés au retour à l'écran de
    // connexion (risque sur poste partagé).
    setToken("");
    setLoginToken("");
    setError(null);
    setBlocker(null);
    showToast(t("adm.deconnexion_admin_reussie"), "info");
  }

  if (verification) {
    return (
      <div role="status" aria-live="polite" className="flex items-center gap-3 text-sm text-slate">
        <span
          aria-hidden="true"
          className="h-4 w-4 animate-spin rounded-full border-2 border-ink-soft/25 border-t-ink motion-reduce:animate-none"
        />
        {t("adm.verification_de_la_session_administrateur")}
      </div>
    );
  }

  if (!token) {
    return (
      <form
        onSubmit={onLoginSubmit}
        className="mx-auto max-w-sm space-y-4 rounded-lg border border-ink-soft/15 bg-paper-raised p-6"
      >
        <h1 className="font-serif-brand text-xl">{t("adm.connexion_administrateur")}</h1>
        <p className="text-sm text-ink-soft">
          {t("adm.compte")} <span className="font-medium text-ink">{email}</span>
        </p>
        <div>
          <label htmlFor="admin-login-token" className="mb-1 block font-mono-tag text-[10px] text-ink-soft">
            {t("adm.jeton_d_acces")}
          </label>
          <div className="relative">
            <input
              id="admin-login-token"
              type={showToken ? "text" : "password"}
              placeholder={t("adm.jeton_d_acces_voir_admin")}
              value={loginToken}
              onChange={(e) => setLoginToken(e.target.value)}
              autoComplete="current-password"
              required
              aria-invalid={error ? true : undefined}
              aria-describedby={error ? "admin-login-error" : undefined}
              className="min-h-[44px] w-full rounded-[2px] border border-ink-soft/25 bg-paper-raised px-3 pr-10 text-sm"
            />
            <button
              type="button"
              onClick={() => setShowToken((v) => !v)}
              aria-label={showToken ? t("adm.masquer_le_jeton") : t("adm.afficher_le_jeton")}
              className="absolute right-1 top-1/2 flex h-8 w-8 -translate-y-1/2 items-center justify-center rounded-full hover:bg-highlight-soft after:absolute after:-inset-1.5 after:rounded-full after:content-['']"
            >
              {showToken ? (
                <EyeOff size={16} strokeWidth={1.75} aria-hidden="true" />
              ) : (
                <Eye size={16} strokeWidth={1.75} aria-hidden="true" />
              )}
            </button>
          </div>
        </div>
        {error && (
          <p id="admin-login-error" role="alert" className="text-sm text-correction">
            {error}
          </p>
        )}
        {blocker && (
          <div className="space-y-2 rounded-md border border-correction/30 bg-correction-soft p-3 text-sm text-correction">
            <p>{blocker.message}</p>
            <button
              type="button"
              onClick={() => login(true)}
              disabled={loginBusy}
              className="flex min-h-[44px] items-center gap-2 rounded-full bg-correction px-4 text-xs font-medium text-paper disabled:opacity-70"
            >
              {loginBusy && <Spinner />}
              {t("adm.forcer_la_connexion")}
            </button>
          </div>
        )}
        <button
          type="submit"
          disabled={loginBusy}
          aria-busy={loginBusy}
          className="flex min-h-[44px] w-full items-center justify-center gap-2 rounded-full bg-ink text-sm font-medium text-paper disabled:opacity-70"
        >
          {loginBusy && <Spinner />}
          {loginBusy ? t("login.signing_in") : t("login.submit")}
        </button>
      </form>
    );
  }

  return (
    <div className={immersif ? "space-y-3" : "space-y-8"}>
      {/* Plein écran : tout le « chrome » du back-office disparaît ; il ne reste qu'une barre fine pour en sortir. */}
      {immersif && (
        <div className="flex items-center justify-between gap-2">
          <p className="truncate font-mono-tag text-xs text-slate">
            {t("adm.back_office")} · {libelleOnglet(tab)}
          </p>
          <button
            type="button"
            onClick={() => setImmersif(false)}
            className="flex min-h-[40px] shrink-0 items-center gap-1.5 rounded-full border border-ink-soft/25 px-3 text-sm hover:bg-highlight-soft"
          >
            <Minimize2 size={14} strokeWidth={1.75} aria-hidden="true" />
            {t("adm.quitter_plein_ecran")}
          </button>
        </div>
      )}
      <div data-chrome className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="font-serif-brand text-2xl">{t("adm.back_office")}</h1>
        <div className="flex flex-wrap items-center gap-2">
          <Link
            to="/aide/admin"
            className="flex min-h-[40px] items-center gap-1.5 rounded-full border border-ink-soft/25 px-3 text-sm hover:bg-highlight-soft"
          >
            <HelpCircle size={14} strokeWidth={1.75} aria-hidden="true" />
            {t("adm.help_link")}
          </Link>
          <button
            type="button"
            onClick={() => setImmersif(true)}
            title={t("adm.plein_ecran_aide")}
            className="flex min-h-[40px] items-center gap-1.5 rounded-full border border-ink-soft/25 px-3 text-sm hover:bg-highlight-soft"
          >
            <Maximize2 size={14} strokeWidth={1.75} aria-hidden="true" />
            {t("adm.plein_ecran")}
          </button>
          <button
            onClick={logoutAdmin}
            className="min-h-[40px] rounded-full border border-correction/40 px-4 text-sm text-correction"
          >
            {t("adm.deconnexion_admin")}
          </button>
        </div>
      </div>

      {stats?.demo_en_production && (
        <div data-chrome role="alert" className="rounded-lg border border-correction/40 bg-correction-soft p-3 text-sm text-correction">
          <Rich text={t("adm.demo_alert")} />
        </div>
      )}
      {stats && (
        <div data-chrome>
          <StatsPanel stats={stats} />
        </div>
      )}

      <div className={`lg:grid lg:items-start ${menuReplie || immersif ? "lg:grid-cols-[minmax(0,1fr)] lg:gap-3" : "lg:grid-cols-[12.5rem_minmax(0,1fr)] lg:gap-8"}`}>
      <AdminNav
        tab={tab}
        replie={menuReplie}
        onChangerReplie={changerMenuReplie}
        onSelect={setTab}
        onKeyDown={onTabsKeyDown}
        libelle={libelleOnglet}
      />

      <div role="tabpanel" id="admin-panel" aria-labelledby={`admin-tab-${tab}`}>
        {/* EpreuvesPanel reste MONTÉ et simplement masqué quand on quitte
            l'onglet : son état (formulaire en cours, brouillon, assistant
            admin ouvert) survit à la navigation. La version précédente le
            démontait et perdait TOUTE modification non sauvegardée au
            changement d'onglet.
            `display:none` masque aussi le bouton flottant fixe de
            l'assistant, qui n'apparaît que sur l'onglet Épreuves. */}
        <div hidden={tab !== "epreuves"}>
          <EpreuvesPanel
            token={token}
            onSessionExpiree={onSessionExpiree}
            detailAOpenir={detailAOpenir}
            onDetailOuvert={() => setDetailAOpenir(null)}
            onEpreuvesChange={() => loadStats(token)}
          />
        </div>
        {tab === "import" ? (
          <ImportPanel key={refreshKey} token={token} />
        ) : tab === "sauvegardes" ? (
          <SauvegardesPanel key={refreshKey} token={token} />
        ) : tab === "utilisateurs" ? (
          <UtilisateursPanel key={refreshKey} token={token} />
        ) : tab === "parametres" ? (
          <ParametresPanel key={refreshKey} token={token} />
        ) : tab === "formules" ? (
          <PlansPanel key={refreshKey} token={token} />
        ) : tab === "notifications" ? (
          <NotificationsPanel key={refreshKey} token={token} />
        ) : tab === "gabarits" ? (
          <GabaritsPanel key={refreshKey} token={token} />
        ) : tab === "signalements" ? (
          <SignalementsPanel key={refreshKey} token={token} />
        ) : tab === "journal" ? (
          <JournalPanel key={refreshKey}
            token={token}
            onOuvrirEpreuve={(id) => {
              setDetailAOpenir(id);
              setTab("epreuves");
            }}
          />
        ) : (
          // Onglet « épreuves » : contenu déjà rendu (et conservé monté)
          // dans la div masquée ci-dessus — rien d'autre à afficher ici.
          null
        )}
      </div>
      </div>
      <AdminAgentDock
        token={token}
        onglet={tab}
        onNaviguer={(o) => (ONGLETS as readonly string[]).includes(o) && setTab(o as Onglet)}
        onActionFaite={() => {
          setRefreshKey((k) => k + 1);
          loadStats(token);
        }}
      />
    </div>
  );
}