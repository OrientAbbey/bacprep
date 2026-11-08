import { Menu, Moon, Search, Sun, UserPlus, X } from "lucide-react";
import React, { useEffect, useRef, useState } from "react";
import { Link, Outlet, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../auth/AuthProvider";
import { useTheme } from "../theme/ThemeProvider";
import { LanguageSwitcher } from "../i18n/LanguageSwitcher";
import { definirImmersif } from "../lib/immersif";
import { useT } from "../i18n/I18nProvider";
import { getInitials } from "../lib/initials";
import { UserAvatar } from "./UserAvatar";
import { Logo } from "./Logo";
import { NotificationsBell } from "./NotificationsBell";
import { ConnectivityIndicator } from "./ConnectivityIndicator";
import { InviterModal } from "./InviterModal";

export function Layout({ children }: { children?: React.ReactNode }) {
  const navigate = useNavigate();
  const location = useLocation();
  const { user } = useAuth();
  // Hauteur de l'en-tête collant, exposée en variable CSS (`--header-h`) : les contrôles flottants qui se figent sous
  // lui pendant le défilement (A−/A+, « Pages ») s'y calent sans valeur magique, quelle que soit la taille d'écran.
  const enTeteRef = useRef<HTMLElement>(null);
  // Changer de page quitte toujours le mode immersion (le menu et l'en-tête seraient sinon introuvables).
  useEffect(() => definirImmersif(false), [location.pathname]);
  useEffect(() => {
    const el = enTeteRef.current;
    if (!el) return;
    const maj = () => document.documentElement.style.setProperty("--header-h", `${el.offsetHeight}px`);
    maj();
    const ro = new ResizeObserver(maj);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  const { theme, toggleTheme } = useTheme();
  const t = useT();
  const [query, setQuery] = useState("");
  const [menuOpen, setMenuOpen] = useState(false);
  const [inviteOpen, setInviteOpen] = useState(false);

  function submitSearch(e: React.FormEvent) {
    e.preventDefault();
    const q = query.trim();
    if (q) {
      navigate(`/catalogue?q=${encodeURIComponent(q)}`);
      setQuery("");
    }
  }

  // Navigation ou Échap → le menu mobile se referme toujours.
  useEffect(() => {
    setMenuOpen(false);
  }, [location.pathname]);
  useEffect(() => {
    if (!menuOpen) return;
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape") setMenuOpen(false);
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [menuOpen]);

  return (
    <div className="flex min-h-screen flex-col bg-paper text-ink">
      <header data-chrome ref={enTeteRef} className="sticky top-0 z-30 border-b border-ink-soft/15 bg-paper-raised">
        {/* Motif signature n°1 : bandeau tricolore, uniquement ici (AppBar) */}
        <div className="flex h-[3px] w-full" aria-hidden="true">
          <div className="flex-1 bg-valide" />
          <div className="flex-1 bg-highlight" />
          <div className="flex-1 bg-correction" />
        </div>

        {/* Conteneur PLEINE LARGEUR (plus de max-w-6xl) : le site profite de
            tout l'écran, le contenu n'est limé au centre que par la grille de
            sa propre page. */}
        <div className="flex w-full items-center gap-3 px-4 py-3 md:px-6 lg:px-8">
          <Link to="/" className="flex items-center gap-2">
            <Logo size={32} />
            <span className="whitespace-nowrap font-serif-brand text-lg max-sm:sr-only">{t("nav.brand")}</span>
          </Link>

          <form onSubmit={submitSearch} className="mx-auto hidden max-w-xs flex-1 md:block">
            <div className="relative">
              <Search
                size={16}
                strokeWidth={1.75}
                aria-hidden="true"
                className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-slate"
              />
              <input
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder={t("nav.search_placeholder")}
                aria-label={t("nav.search_label")}
                className="min-h-[44px] w-full rounded-full border border-ink-soft/25 bg-paper px-3 pl-9 text-xs"
              />
            </div>
          </form>

          <nav className="ml-auto flex items-center gap-2 text-sm sm:gap-4">
            {/* Burger MOBILE : regroupe la navigation + compte dans un tiroir */}
            <button
              type="button"
              onClick={() => setMenuOpen(true)}
              aria-label={t("nav.open_menu")}
              aria-expanded={menuOpen}
              className="relative flex h-9 w-9 items-center justify-center rounded-full hover:bg-highlight-soft lg:hidden after:absolute after:-inset-1 after:rounded-full after:content-['']"
            >
              <Menu size={20} strokeWidth={1.75} aria-hidden="true" />
            </button>

            {/* Navigation BUREAU (dès lg : en dessous, l'en-tête d'un compte admin n'y tient pas — le burger prend le relais) */}
            <div className="hidden items-center gap-3 lg:flex xl:gap-4">
              <Link to="/" className="hover:text-ink">{t("nav.home")}</Link>
              <Link to="/entrainement" className="hover:text-ink">{t("nav.training")}</Link>
              <Link to="/abonnement" className="hover:text-ink">{t("nav.subscription")}</Link>
              <Link to="/aide" className="hover:text-ink">{t("nav.help")}</Link>
              <button type="button" onClick={() => setInviteOpen(true)} title={t("invite.open")} className="flex items-center gap-1.5 hover:text-ink">
                <UserPlus size={16} strokeWidth={1.75} aria-hidden="true" />
                {t("invite.label")}
              </button>
              {/* Console admin : réservée aux comptes de la liste blanche
                  (is_admin calculé serveur) — le lien ne s'affiche même pas
                  pour les autres ; la route reste de toute façon protégée par
                  le jeton admin vérifié à chaque appel API. */}
              {user?.is_admin && (
                <Link to="/admin" className="hover:text-ink">{t("nav.admin")}</Link>
              )}

              {user ? (
                <>
                  <NotificationsBell />
                  <Link
                    to="/profil"
                    aria-label={`${getInitials(user.nom)}, ${t("nav.profile_of", { nom: user.nom })}`}
                    title={user.nom}
                    className="relative flex h-9 w-9 items-center justify-center rounded-full after:absolute after:-inset-1 after:rounded-full after:content-['']"
                  >
                    <UserAvatar nom={user.nom} url={user.avatar_url} />
                  </Link>
                </>
              ) : (
                <Link
                  to="/connexion"
                  state={{ from: location }}
                  className="min-h-[44px] rounded-full bg-ink px-4 text-sm font-medium leading-[44px] text-paper hover:opacity-90"
                >{t("nav.login")}</Link>
              )}
            </div>

            <ConnectivityIndicator />
            <LanguageSwitcher />
            <button
              type="button"
              onClick={toggleTheme}
              aria-label={t("nav.toggle_theme")}
              className="relative flex h-9 w-9 items-center justify-center rounded-full hover:bg-highlight-soft after:absolute after:-inset-1 after:rounded-full after:content-['']"
            >
              {theme === "dark" ? (
                <Sun size={20} strokeWidth={1.75} aria-hidden="true" />
              ) : (
                <Moon size={20} strokeWidth={1.75} aria-hidden="true" />
              )}
            </button>
          </nav>
        </div>
      </header>

      {/* Tiroir de navigation MOBILE : Accueil, Abonnement, Admin (si admin),
          recherche et compte — masqué à partir de sm (papillon bureau). */}
      {menuOpen && (
        <div className="fixed inset-0 z-50 lg:hidden" role="dialog" aria-modal="true" aria-label={t("nav.menu")}>
          <div className="absolute inset-0 bg-ink/40" onClick={() => setMenuOpen(false)} aria-hidden="true" />
          <div
            className="absolute inset-y-0 right-0 flex w-72 max-w-[85vw] flex-col overflow-y-auto border-l border-ink-soft/15 bg-paper p-5 shadow-xl"
            // Un lien du tiroir le referme, même s'il mène à la page où l'on se trouve déjà (l'adresse ne change pas : rien d'autre ne le fermerait).
            onClick={(e) => {
              if ((e.target as HTMLElement).closest("a")) setMenuOpen(false);
            }}
          >
            <div className="mb-4 flex items-center justify-between">
              <p className="font-serif-brand text-sm">{t("nav.navigation")}</p>
              <button
                type="button"
                onClick={() => setMenuOpen(false)}
                aria-label={t("nav.close_menu")}
className="relative flex h-9 w-9 items-center justify-center rounded-full hover:bg-highlight-soft after:absolute after:-inset-1 after:rounded-full after:content-['']"
              >
                <X size={18} strokeWidth={1.75} aria-hidden="true" />
              </button>
            </div>

            <form onSubmit={submitSearch} className="relative mb-4">
              <Search
                size={16}
                strokeWidth={1.75}
                aria-hidden="true"
                className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-slate"
              />
              <input
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder={t("nav.search_exam_placeholder")}
                aria-label={t("nav.search_label")}
                autoFocus
                className="min-h-[44px] w-full rounded-full border border-ink-soft/25 bg-paper-raised px-3 pl-9 text-sm"
              />
            </form>

            <nav className="flex flex-col gap-1">
              <Link to="/" className="rounded-lg px-3 py-2.5 hover:bg-highlight-soft">{t("nav.home")}</Link>
              <Link to="/entrainement" className="rounded-lg px-3 py-2.5 hover:bg-highlight-soft">{t("nav.training")}</Link>
              <Link to="/abonnement" className="rounded-lg px-3 py-2.5 hover:bg-highlight-soft">{t("nav.subscription")}</Link>
              <Link to="/aide" className="rounded-lg px-3 py-2.5 hover:bg-highlight-soft">{t("nav.help")}</Link>
              <Link to="/a-propos" className="rounded-lg px-3 py-2.5 hover:bg-highlight-soft">{t("footer.about")}</Link>
              <button
                type="button"
                onClick={() => {
                  setMenuOpen(false);
                  setInviteOpen(true);
                }}
                className="flex items-center gap-2 rounded-lg px-3 py-2.5 text-left hover:bg-highlight-soft"
              >
                <UserPlus size={16} strokeWidth={1.75} aria-hidden="true" />
                {t("invite.open")}
              </button>
              {user?.is_admin && (
                <Link to="/admin" className="rounded-lg px-3 py-2.5 font-medium text-highlight-text hover:bg-highlight-soft">{t("nav.admin")}</Link>
              )}
            </nav>

            <div className="mt-4 border-t border-ink-soft/15 pt-4">
              {user ? (
                <>
                  <div className="mb-3 flex items-center gap-2.5 px-3">
                    <NotificationsBell />
                    <span className="font-mono-tag text-[10px] text-slate">{t("nav.notifications")}</span>
                  </div>
                  <Link to="/profil" className="flex items-center gap-2.5 rounded-lg px-3 py-2.5 hover:bg-highlight-soft">
                    <UserAvatar nom={user.nom} url={user.avatar_url} />
                    <span className="min-w-0">
                      <span className="block truncate text-sm font-medium">{user.nom || user.email}</span>
                      <span className="block font-mono-tag text-[10px] text-slate">{t("nav.my_profile")}</span>
                    </span>
                  </Link>
                </>
              ) : (
                <Link
                  to="/connexion"
                  state={{ from: location }}
                  className="flex min-h-[44px] items-center justify-center rounded-full bg-ink text-sm font-medium text-paper hover:opacity-90"
                >{t("nav.login")}</Link>
              )}
            </div>
          </div>
        </div>
      )}

      <main className="w-full flex-1 px-4 py-6 md:px-6 lg:px-8">{children ?? <Outlet />}</main>

      <footer data-chrome className="border-t border-ink-soft/15 px-4 py-6 text-center text-xs text-slate">
        {t("footer.text")}
        <span className="mt-1 block">
          <Link to="/confidentialite" className="underline">{t("footer.privacy")}</Link>
          {" · "}
          <Link to="/conditions" className="underline">{t("footer.terms")}</Link>
          {" · "}
          <Link to="/a-propos" className="underline">{t("footer.about")}</Link>
          {" · "}
          <Link to="/aide" className="underline">{t("footer.help")}</Link>
          {" · "}
          <button type="button" onClick={() => setInviteOpen(true)} className="underline">{t("invite.open")}</button>
        </span>
      </footer>
      {inviteOpen && <InviterModal onClose={() => setInviteOpen(false)} />}
    </div>
  );
}
