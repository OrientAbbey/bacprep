import { useEffect, useState } from "react";
import { resolveMediaUrl } from "../api/client";
import { getInitials } from "../lib/initials";

/** Photo de profil, ou les initiales (repli : pas de photo, ou image qui ne charge pas — fichier absent du stockage,
 *  URL périmée, réseau). L'image est décorative (`alt=""`) : le nom de la personne est toujours donné à côté ou par
 *  l'étiquette du lien qui la contient. `className` porte la taille (ex. « h-9 w-9 ») et la police des initiales. */
export function UserAvatar({ nom, url, className = "h-9 w-9 text-[11px]" }: { nom: string; url?: string | null; className?: string }) {
  const [enErreur, setEnErreur] = useState(false);
  useEffect(() => setEnErreur(false), [url]); // nouvelle photo : on réessaie
  return (
    <span
      aria-hidden="true"
      className={`relative inline-flex shrink-0 items-center justify-center overflow-hidden rounded-full bg-ink font-mono-tag font-semibold text-paper ${className}`}
    >
      {url && !enErreur ? (
        <img
          src={resolveMediaUrl(url)}
          alt=""
          width={256}
          height={256}
          decoding="async"
          draggable={false}
          onError={() => setEnErreur(true)}
          className="h-full w-full object-cover"
        />
      ) : (
        getInitials(nom)
      )}
    </span>
  );
}
