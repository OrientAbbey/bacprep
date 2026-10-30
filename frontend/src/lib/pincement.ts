import { useEffect, useRef } from "react";
import { borner } from "./tailleTexte";

type Point = { clientX: number; clientY: number };

export const distance = (a: Point, b: Point) => Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY);

/** Nouvelle taille du texte quand deux doigts passent de `distDepart` à `distCourante` : proportionnelle, bornée, au dixième. */
export function taillePincee(depart: number, distDepart: number, distCourante: number): number {
  if (!(distDepart > 0) || !Number.isFinite(distCourante)) return depart;
  return borner((depart * distCourante) / distDepart);
}

/** Pincer avec deux doigts SUR l'épreuve change la taille du texte (comme A−/A+), et seulement elle : le zoom du navigateur est
 *  neutralisé dans cette zone (CSS `touch-action`, classe `lecteur-sans-zoom`, + `preventDefault` pour les navigateurs qui
 *  l'ignorent, dont les gestes `gesture*` de Safari). Hors de la zone, le zoom de la page reste disponible (accessibilité). */
export function usePincement(el: HTMLElement | null, taille: number, onChange: (t: number) => void) {
  const courant = useRef({ taille, onChange });
  courant.current = { taille, onChange };

  // `el` est l'élément lui-même (état), pas une référence : la zone n'existe qu'une fois l'épreuve chargée.
  useEffect(() => {
    if (!el) return;
    let depart: { d: number; t: number } | null = null;
    let derniere = NaN;
    const surDebut = (e: TouchEvent) => {
      if (e.touches.length === 2) {
        depart = { d: distance(e.touches[0], e.touches[1]), t: courant.current.taille };
        derniere = depart.t;
      } else if (e.touches.length > 2) {
        depart = null;
      }
    };
    const surMouvement = (e: TouchEvent) => {
      if (!depart || e.touches.length !== 2) return;
      if (e.cancelable) e.preventDefault();
      const t = taillePincee(depart.t, depart.d, distance(e.touches[0], e.touches[1]));
      if (t !== derniere) {
        derniere = t;
        courant.current.onChange(t);
      }
    };
    const surFin = (e: TouchEvent) => {
      if (e.touches.length < 2) depart = null;
    };
    const bloquer = (e: Event) => e.preventDefault(); // Safari : geste de zoom de la page
    el.addEventListener("touchstart", surDebut, { passive: true });
    el.addEventListener("touchmove", surMouvement, { passive: false });
    el.addEventListener("touchend", surFin, { passive: true });
    el.addEventListener("touchcancel", surFin, { passive: true });
    for (const g of ["gesturestart", "gesturechange"]) el.addEventListener(g, bloquer);
    return () => {
      el.removeEventListener("touchstart", surDebut);
      el.removeEventListener("touchmove", surMouvement);
      el.removeEventListener("touchend", surFin);
      el.removeEventListener("touchcancel", surFin);
      for (const g of ["gesturestart", "gesturechange"]) el.removeEventListener(g, bloquer);
    };
  }, [el]);
}
