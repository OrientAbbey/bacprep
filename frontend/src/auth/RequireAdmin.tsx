import React from "react";
import { Link } from "react-router-dom";
import { useT } from "../i18n/I18nProvider";
import { useAuth } from "./AuthProvider";
import { RequireAuth } from "./RequireAuth";

/**
 * Garde de la route /admin : réserve la page aux utilisateurs CONNECTÉS dont l'email est dans la liste
 * blanche admin (is_admin calculé serveur). C'est une commodité d'affichage — le back-office reste
 * réellement protégé par la session + le jeton admin vérifiés à CHAQUE appel API (cacher le bouton
 * n'est pas une sécurité).
 */
export function RequireAdmin({ children }: { children: React.ReactNode }) {
  const { user } = useAuth();
  const t = useT();
  return (
    <RequireAuth>
      {user && !user.is_admin ? (
        <div className="mx-auto mt-10 max-w-md rounded-lg border border-correction/30 bg-correction-soft p-6 text-center text-correction">
          <p className="text-sm">{t("admin.forbidden")}</p>
          <Link to="/" className="mt-3 inline-block text-sm underline hover:opacity-80">
            {t("common.back_home_plain")}
          </Link>
        </div>
      ) : (
        children
      )}
    </RequireAuth>
  );
}
