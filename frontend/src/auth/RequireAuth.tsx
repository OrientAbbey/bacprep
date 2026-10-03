import React, { useEffect, useState } from "react";
import { Navigate, useLocation } from "react-router-dom";
import { useT } from "../i18n/I18nProvider";
import { useAuth } from "./AuthProvider";

/** Écran de chargement. L'hébergement gratuit met le serveur en veille après
 *  une période d'inactivité : si la réponse tarde (> 4 s), on explique
 *  l'attente au lieu de laisser un écran muet. */
export function LoadingScreen() {
  const t = useT();
  const [lent, setLent] = useState(false);
  useEffect(() => {
    const id = window.setTimeout(() => setLent(true), 4000);
    return () => window.clearTimeout(id);
  }, []);
  return (
    <div
      role="status"
      className="flex h-screen flex-col items-center justify-center gap-2 bg-paper px-6 text-center font-mono-tag text-sm text-ink-soft"
    >
      <span>{t("common.loading")}</span>
      {lent && <span className="max-w-xs text-xs text-slate">{t("common.waking")}</span>}
    </div>
  );
}

export function RequireAuth({ children }: { children: React.ReactNode }) {
  const { user, loading } = useAuth();
  const location = useLocation();

  if (loading) {
    return <LoadingScreen />;
  }

  if (!user) {
    return <Navigate to="/connexion" replace state={{ from: location }} />;
  }

  return <>{children}</>;
}
