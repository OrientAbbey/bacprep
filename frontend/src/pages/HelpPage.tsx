import { ArrowRight } from "lucide-react";
import { Link } from "react-router-dom";
import { useAuth } from "../auth/AuthProvider";
import { AideSections } from "../components/AideSections";
import { useT } from "../i18n/I18nProvider";
import { AIDE_UTILISATEUR } from "../lib/aide";

/** Aide pour tous les utilisateurs. Les administrateurs y trouvent en plus un lien vers leur propre guide (/aide/admin). */
export function HelpPage() {
  const t = useT();
  const { user } = useAuth();
  return (
    <article className="mx-auto max-w-3xl space-y-6">
      <header>
        <h1 className="font-serif-brand text-2xl">{t("help.title")}</h1>
        <p className="mt-2 text-sm text-ink-soft">{t("help.intro")}</p>
      </header>
      {user?.is_admin && (
        <Link to="/aide/admin" className="flex items-center justify-between gap-3 rounded-lg border border-ink-soft/20 bg-highlight-soft px-4 py-3 text-sm hover:bg-highlight-soft/70">
          <span>
            <span className="block font-medium">{t("help.admin_link")}</span>
            <span className="block text-xs text-ink-soft">{t("help.admin_hint")}</span>
          </span>
          <ArrowRight size={16} strokeWidth={1.75} aria-hidden="true" />
        </Link>
      )}
      <AideSections sections={AIDE_UTILISATEUR} />
      <p className="text-sm">
        <Link to="/a-propos" className="underline">{t("help.about_link")}</Link>
      </p>
    </article>
  );
}
