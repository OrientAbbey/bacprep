import { useEffect } from "react";

/** Appelle `onOutside` sur un clic hors de `rootRef`. L'écouteur n'est posé sur le document QUE tant que
 *  `active` est vrai (aucune routine dormante au niveau global). */
export function useClickOutside(rootRef: React.RefObject<HTMLElement | null>, onOutside: () => void, active: boolean) {
  useEffect(() => {
    if (!active) return;
    function onClick(e: MouseEvent) {
      if (rootRef.current && !rootRef.current.contains(e.target as Node)) onOutside();
    }
    document.addEventListener("mousedown", onClick);
    return () => document.removeEventListener("mousedown", onClick);
  }, [rootRef, onOutside, active]);
}
