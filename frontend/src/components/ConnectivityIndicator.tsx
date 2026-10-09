import { Cloud, CloudOff } from "lucide-react";
import { useT } from "../i18n/I18nProvider";
import { useConnectivity } from "../lib/connectivity";

/** Nuage vert = connecté à Internet, nuage rouge barré = hors connexion. Annoncé aux lecteurs d'écran
 *  (`role="status"`) et jamais seulement par la couleur : l'icône change aussi de forme. */
export function ConnectivityIndicator({ className = "" }: { className?: string }) {
  const t = useT();
  const enLigne = useConnectivity() === "online";
  const libelle = enLigne ? t("net.online") : t("net.offline");
  return (
    <span
      role="status"
      title={libelle}
      data-connexion={enLigne ? "online" : "offline"}
      className={`inline-flex h-9 w-9 items-center justify-center rounded-full ${enLigne ? "text-valide" : "text-correction"} ${className}`}
    >
      {enLigne ? <Cloud size={18} strokeWidth={1.75} aria-hidden="true" /> : <CloudOff size={18} strokeWidth={1.75} aria-hidden="true" />}
      <span className="sr-only">{libelle}</span>
    </span>
  );
}
