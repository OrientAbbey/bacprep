import { Link } from "react-router-dom";
import { useT } from "../i18n/I18nProvider";

/** Page 404 : remplace l'ancienne redirection silencieuse vers l'accueil. */
export function NotFoundPage() {
  const t = useT();
  return (
    <div className="mx-auto mt-16 max-w-md text-center">
      <p className="font-mono-tag text-xs text-slate">404</p>
      <h1 className="mt-2 font-serif-brand text-2xl">{t("notfound.title")}</h1>
      <p className="mt-2 text-sm text-ink-soft">{t("notfound.text")}</p>
      <Link to="/" className="mt-6 inline-block text-sm underline hover:text-ink">
        {t("common.back_home")}
      </Link>
    </div>
  );
}
