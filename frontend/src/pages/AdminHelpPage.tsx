import { Link } from "react-router-dom";
import { AideSections } from "../components/AideSections";
import { useT } from "../i18n/I18nProvider";
import { AIDE_ADMIN } from "../lib/aide";

/** Guide de la console, réservé aux administrateurs (route sous RequireAdmin, chargée à la demande : les élèves ne la téléchargent pas). */
export function AdminHelpPage() {
  const t = useT();
  return (
    <article className="mx-auto max-w-3xl space-y-6">
      <header>
        <h1 className="font-serif-brand text-2xl">{t("helpadm.title")}</h1>
        <p className="mt-2 text-sm text-ink-soft">{t("helpadm.intro")}</p>
      </header>
      <AideSections sections={AIDE_ADMIN} />
      <p className="flex flex-wrap gap-x-4 gap-y-1 text-sm">
        <Link to="/admin" className="underline">{t("adm.back_office")}</Link>
        <Link to="/aide" className="underline">{t("help.user_link")}</Link>
      </p>
    </article>
  );
}
