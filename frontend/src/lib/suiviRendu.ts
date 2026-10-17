/** Fait suivre le rendu (volet de droite) à la position d'édition, grâce aux attributs `data-src-start` /
 *  `data-src-end` posés par `rehypeSourceOffsets` (offsets dans le Markdown d'origine, donc dans le <textarea>). */
export type Bloc = { start: number; end: number };

/** Index du bloc le plus précis (plus petite plage) contenant `offset`. Entre deux blocs (ligne vide), on retient
 *  celui qui se termine le plus près avant `offset` (à égalité, le plus englobant) ; avant le premier bloc, le premier.
 *  -1 si la liste est vide. */
export function choisirBloc(blocs: readonly Bloc[], offset: number): number {
  let meilleur = -1;
  let taille = Infinity;
  blocs.forEach((b, i) => {
    if (b.start <= offset && offset <= b.end && b.end - b.start <= taille) {
      meilleur = i;
      taille = b.end - b.start;
    }
  });
  if (meilleur >= 0) return meilleur;
  let precedent = -1;
  blocs.forEach((b, i) => {
    if (b.end < offset && (precedent < 0 || b.end > blocs[precedent].end || (b.end === blocs[precedent].end && b.start < blocs[precedent].start))) {
      precedent = i;
    }
  });
  if (precedent >= 0) return precedent;
  let premier = -1;
  blocs.forEach((b, i) => {
    if (premier < 0 || b.start < blocs[premier].start) premier = i;
  });
  return premier;
}

const MARGE_PX = 16;

/** Fait défiler `rendu` pour montrer l'élément correspondant à `offset`. `forcer` : aligne toujours le haut de
 *  l'élément (défilement de l'éditeur) ; sinon, ne bouge que s'il n'est pas déjà visible (frappe, clic). */
export function montrerOffset(rendu: HTMLElement, offset: number, forcer: boolean): void {
  const elements = Array.from(rendu.querySelectorAll<HTMLElement>("[data-src-start]"));
  const i = choisirBloc(
    elements.map((el) => ({ start: Number(el.dataset.srcStart), end: Number(el.dataset.srcEnd) })),
    offset
  );
  if (i < 0) return;
  const haut = elements[i].getBoundingClientRect().top - rendu.getBoundingClientRect().top;
  const visible = haut >= 0 && haut <= rendu.clientHeight - 2 * MARGE_PX;
  if (forcer || !visible) rendu.scrollTop += haut - MARGE_PX;
}
