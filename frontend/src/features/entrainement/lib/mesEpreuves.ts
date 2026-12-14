/**
 * Onglet « Mes épreuves » : filtrage local de l'historique de générations.
 *
 * La liste vient déjà triée (plus récente d'abord) et réduite aux
 * métadonnées : aucun exercice, aucun corrigé. Le classement demandé est
 * classe → spécialité → matière → difficulté ; il est présenté en filtres
 * plutôt qu'en arbre pour rester lisible quand l'historique grandit.
 */
import type { BanqueGenerationResume } from "../../../api/types";

/** Une dimension de classement, dans l'ordre d'affichage demandé. */
export type DimensionEpreuve = "classe" | "serie" | "matiere" | "difficulte";

export const DIMENSIONS_EPREUVE: DimensionEpreuve[] = ["classe", "serie", "matiere", "difficulte"];

export type FiltresEpreuves = Record<DimensionEpreuve, string>;

/** Aucun filtre : chaîne vide = « tout » pour chaque dimension. */
export const FILTRES_VIDES: FiltresEpreuves = {
  classe: "",
  serie: "",
  matiere: "",
  difficulte: "",
};

/** Valeur d'une dimension pour une épreuve ; la spécialité peut manquer
 * (épreuves générées sans spécialité ou antérieures à ce champ). */
export function valeurEpreuve(epreuve: BanqueGenerationResume, dimension: DimensionEpreuve): string {
  const valeur = epreuve.parametres[dimension];
  return valeur == null ? "" : String(valeur);
}

/** Valeurs distinctes et triées proposées pour chaque filtre, dérivées de la
 * liste chargée : aucun référentiel à recharger, aucun contenu payant relu. */
export function optionsFiltres(epreuves: BanqueGenerationResume[]): Record<DimensionEpreuve, string[]> {
  const options = {} as Record<DimensionEpreuve, string[]>;
  for (const dimension of DIMENSIONS_EPREUVE) {
    const valeurs = new Set<string>();
    for (const epreuve of epreuves) {
      const valeur = valeurEpreuve(epreuve, dimension);
      if (valeur) valeurs.add(valeur);
    }
    options[dimension] = [...valeurs].sort((a, b) => a.localeCompare(b, "fr"));
  }
  return options;
}

/** Garde les épreuves qui correspondent à TOUS les filtres actifs. Une
 * épreuve sans spécialité n'apparaît que si le filtre spécialité est vide. */
export function filtrerEpreuves(
  epreuves: BanqueGenerationResume[],
  filtres: FiltresEpreuves,
): BanqueGenerationResume[] {
  return epreuves.filter((epreuve) =>
    DIMENSIONS_EPREUVE.every((dimension) => {
      const attendu = filtres[dimension];
      return !attendu || valeurEpreuve(epreuve, dimension) === attendu;
    }),
  );
}

/** Nombre de filtres actifs (pour le bouton « Tout effacer »). */
export function nbFiltresActifs(filtres: FiltresEpreuves): number {
  return DIMENSIONS_EPREUVE.filter((dimension) => filtres[dimension]).length;
}
