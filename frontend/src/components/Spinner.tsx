/** Petit cercle de chargement qui hérite de la couleur du texte (`border-current`) : lisible sur un bouton
 *  sombre comme sur un fond clair. Décoratif par défaut (`aria-hidden`) — le libellé du bouton ou une région
 *  `role="status"` annonce l'état. Immobile si l'utilisateur demande moins d'animations. */
export function Spinner({ className = "" }: { className?: string }) {
  return (
    <span
      aria-hidden="true"
      className={`inline-block h-4 w-4 shrink-0 animate-spin rounded-full border-2 border-current border-t-transparent motion-reduce:animate-none ${className}`}
    />
  );
}
