import { ArrowLeft, BookOpen, ChevronRight, GraduationCap, Lock, Search } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../api/client";
import { Consultation, NavigationOut, NiveauNav } from "../api/types";
import { useAuth } from "../auth/AuthProvider";
import { classeLabel } from "../lib/referentiel";
import { formatRelativeTime } from "../lib/time";
import { Logo } from "../components/Logo";
import { useT } from "../i18n/I18nProvider";

/**
 * Accueil public, organisé en DECK séquentiel (pas tout en même temps) :
 * l'élève choisit d'abord un NIVEAU parmi des cartes toutes entièrement
 * visibles (le niveau inactif — Primaire — reste visible mais verrouillé),
 * puis la sélection des CLASSES de ce niveau apparaît. Un fil d'Ariane et
 * le bouton retour permettent de remonter à tout moment. La recherche
 * globale reste accessible en permanence (prompt d'amélioration §3).
 */

/** Descriptif affiché sous le libellé de chaque niveau. */
const NIVEAU_DESCRIPTIONS: Record<string, string> = {
  SECONDAIRE: "6e → Terminale",
  PRIMAIRE: "SIL → CM2",
};

export function HomePage() {
  const t = useT();
  const navigate = useNavigate();
  const { user } = useAuth();
  const [nav, setNav] = useState<NavigationOut | null>(null);
  const [navErreur, setNavErreur] = useState(false);
  const [query, setQuery] = useState("");
  const [niveauActif, setNiveauActif] = useState<NiveauNav | null>(null);
  // « Consultées récemment » : réservé aux comptes connectés (l'historique
  // est une fonctionnalité de compte — le visiteur n'en génère pas).
  const [historique, setHistorique] = useState<Consultation[]>([]);

  const chargerNav = useCallback(() => {
    setNavErreur(false);
    api
      .get<NavigationOut>("/api/epreuves/navigation")
      .then(setNav)
      .catch(() => setNavErreur(true));
  }, []);

  useEffect(() => {
    chargerNav();
  }, [chargerNav]);

  useEffect(() => {
    if (!user) {
      setHistorique([]);
      return;
    }
    // Silence volontaire : l'historique est secondaire, et les visiteurs
    // non connectés reçoivent un 401 inoffensif (catalogue public).
    api.get<Consultation[]>("/api/me/historique").then(setHistorique).catch(() => {});
  }, [user]);

  function submitSearch(e: React.FormEvent) {
    e.preventDefault();
    const q = query.trim();
    if (q) navigate(`/catalogue?q=${encodeURIComponent(q)}`);
  }

  return (
    <div className="space-y-10">
      <section className="pt-6 text-center">
        <div className="mb-4 flex justify-center">
          <Logo size={56} />
        </div>
        <h1 className="font-serif-brand text-3xl">{t("nav.brand")}</h1>
        <p className="mx-auto mt-2 max-w-xl text-sm text-ink-soft">
          {t("home.tagline")}
        </p>

        <form onSubmit={submitSearch} className="mx-auto mt-6 flex max-w-xl gap-2">
          <div className="relative flex-1">
            <Search
              size={18}
              strokeWidth={1.75}
              aria-hidden="true"
              className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-slate"
            />
            <input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder={t("home.search_placeholder")}
              aria-label={t("nav.search_label")}
              className="min-h-[44px] w-full rounded-[2px] border border-ink-soft/25 bg-paper-raised pl-10 pr-4 text-sm"
            />
          </div>
          <button
            type="submit"
            className="min-h-[44px] rounded-full bg-ink px-5 text-sm font-medium text-paper"
          >
            {t("home.search_button")}
          </button>
        </form>

        {!user && (
          <p className="mt-3 text-xs text-slate">
            {t("home.guest_hint_before")}{" "}
            <Link to="/connexion" className="underline hover:text-ink">
              {t("home.guest_hint_link")}
            </Link>{" "}
            {t("home.guest_hint_after")}
          </p>
        )}
      </section>

      {user && historique.length > 0 && (
        <section aria-label={t("home.recent")}>
          <div className="mb-2 flex items-center justify-between">
            <h2 className="font-mono-tag text-xs text-ink-soft uppercase">{t("home.recent")}</h2>
            <Link to="/profil" className="text-xs text-ink-soft underline-offset-2 hover:text-ink hover:underline">
              {t("home.recent_all")}
            </Link>
          </div>
          <div className="scrollbar-hide flex gap-3 overflow-x-auto pb-2">
            {historique.map((h) => (
              <Link
                key={h.epreuve_id}
                to={`/epreuve/${h.epreuve_id}`}
                className="min-w-[180px] shrink-0 rounded-lg border border-ink-soft/15 bg-paper-raised p-3 text-left transition-colors hover:border-highlight/50 hover:bg-highlight-soft/40 focus-visible:border-highlight/50"
              >
                <p className="font-serif-brand text-sm">{h.matiere}</p>
                <p className="font-mono-tag text-[10px] text-slate">
                  {h.classe ? `${classeLabel(h.classe)} · ` : ""}
                  {h.filieres.join(",")} · {h.annee}
                </p>
                <p className="mt-0.5 text-xs text-slate">{formatRelativeTime(h.consulted_at)}</p>
              </Link>
            ))}
          </div>
        </section>
      )}

      <section>
        <div className="mb-4 flex items-center justify-between gap-3">
          {niveauActif ? (
            <nav aria-label={t("homepage.fil_d_ariane")} className="flex min-w-0 items-center gap-1 font-mono-tag text-xs">
              <button
                type="button"
                onClick={() => setNiveauActif(null)}
                className="shrink-0 text-ink-soft underline-offset-2 hover:text-ink hover:underline focus-visible:text-ink"
              >
                {t("home.levels")}
              </button>
              <ChevronRight size={12} strokeWidth={2} aria-hidden="true" className="shrink-0 text-slate" />
              <span aria-current="page" className="truncate text-ink-soft">
                {t("home.level_pick_class", { niveau: niveauActif.label }).toUpperCase()}
              </span>
            </nav>
          ) : (
            <h2 className="font-mono-tag text-xs text-ink-soft uppercase">{t("home.what_to_browse")}</h2>
          )}
          {niveauActif && (
            <button
              type="button"
              onClick={() => setNiveauActif(null)}
              aria-label={t("home.back_to_levels")}
              className="flex min-h-[44px] shrink-0 items-center gap-1.5 rounded-full border border-ink-soft/25 px-3 text-xs text-ink-soft hover:border-highlight/50 hover:bg-highlight-soft/40"
            >
              <ArrowLeft size={14} strokeWidth={1.75} aria-hidden="true" />
              {t("home.levels")}
            </button>
          )}
        </div>

        {navErreur && (
          <div role="alert" className="mx-auto max-w-md rounded-lg border border-correction/30 bg-correction-soft p-5 text-center">
            <p className="text-sm text-correction">
              {t("home.levels_error")}
            </p>
            <button
              type="button"
              onClick={chargerNav}
              className="mt-3 min-h-[44px] rounded-full border border-correction/40 px-4 text-xs font-medium text-correction hover:bg-correction hover:text-paper"
            >
              {t("common.retry")}
            </button>
          </div>
        )}

        {!nav && !navErreur && <DeckSkeleton />}
        {nav && !niveauActif && (
          <NiveauGrid niveaux={nav.niveaux} onChoose={(n) => setNiveauActif(n)} />
        )}
        {nav && niveauActif && (
          <div className="fade-in grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-7">
            {(niveauActif.classes ?? []).map((c) => {
              const total = c.epreuves;
              return c.actif ? (
                <Link
                  key={c.code}
                  to={`/secondaire/${c.code}`}
                  className="flex min-h-[104px] flex-col justify-between rounded-lg border border-ink-soft/15 bg-paper-raised p-4 text-left transition-colors hover:border-highlight/50 hover:bg-highlight-soft/40 focus-visible:border-highlight/50"
                >
                  <span className="font-serif-brand text-xl">{c.label}</span>
                  <span className="font-mono-tag text-[10px] text-slate">
                    {t("home.exam_count", { n: total })}
                  </span>
                </Link>
              ) : (
                <div
                  key={c.code}
                  title={t("home.no_exam_class")}
                  className="flex min-h-[104px] cursor-not-allowed flex-col justify-between rounded-lg border border-ink-soft/10 bg-paper-raised/50 p-4 opacity-45"
                >
                  <span className="font-serif-brand text-xl">{c.label}</span>
                  <span className="flex items-center gap-1 font-mono-tag text-[10px] text-slate">
                    <Lock size={11} strokeWidth={2} aria-hidden="true" />
                    {t("home.soon")}
                  </span>
                </div>
              );
            })}
          </div>
        )}
      </section>
    </div>
  );
}

/**
 * Sélection de niveaux : toutes les cartes sont entièrement visibles, sans
 * superposition. Une carte active (Secondaire) est cliquable ; un niveau
 * inactif (Primaire) reste visible mais verrouillé.
 */
function NiveauGrid({ niveaux, onChoose }: { niveaux: NiveauNav[]; onChoose: (n: NiveauNav) => void }) {
  const t = useT();
  return (
    <div className="fade-in mx-auto grid max-w-2xl gap-4 sm:grid-cols-2">
      {niveaux.map((n) => {
        const description = NIVEAU_DESCRIPTIONS[n.code];
        if (!n.actif) {
          return (
            <div
              key={n.code}
              title={t("home.level_unavailable")}
              className="flex min-h-[140px] cursor-not-allowed flex-col justify-between rounded-lg border border-ink-soft/10 bg-paper p-5"
            >
              <div className="flex items-center gap-3">
                <BookOpen size={24} strokeWidth={1.5} aria-hidden="true" className="text-ink-soft" />
                <div>
                  <h3 className="font-serif-brand text-lg text-ink-soft">{n.label}</h3>
                  <p className="text-xs text-slate">{t("home.soon_available")}</p>
                </div>
                <Lock size={14} strokeWidth={2} aria-hidden="true" className="ml-auto text-slate" />
              </div>
              <span className="font-mono-tag text-[10px] text-slate">
                {t("home.published_count", { n: n.classes.reduce((acc, c) => acc + c.epreuves, 0) })}
              </span>
            </div>
          );
        }
        return (
          <button
            key={n.code}
            type="button"
            onClick={() => onChoose(n)}
            aria-label={t("home.open_level", { niveau: n.label })}
            className="flex min-h-[140px] w-full flex-col justify-between rounded-lg border border-ink-soft/20 bg-paper-raised p-5 text-left transition-colors hover:border-highlight/60 hover:bg-highlight-soft/40 focus-visible:border-highlight/60"
          >
            <span className="flex items-center gap-3">
              <GraduationCap size={24} strokeWidth={1.5} aria-hidden="true" className="text-highlight-text" />
              <span className="block">
                <span className="block font-serif-brand text-lg">{n.label}</span>
                <span className="block text-xs text-slate">{description ?? `${n.classes.length} classes`}</span>
              </span>
            </span>
            <span className="font-mono-tag text-[10px] text-slate">
              {t("home.published_count", { n: n.classes.reduce((acc, c) => acc + c.epreuves, 0) })}
            </span>
          </button>
        );
      })}
    </div>
  );
}

function DeckSkeleton() {
  return (
    <div className="mx-auto grid max-w-2xl gap-4 sm:grid-cols-2">
      <div className="skeleton h-[140px] w-full rounded-lg" />
      <div className="skeleton h-[140px] w-full rounded-lg opacity-70" />
    </div>
  );
}
