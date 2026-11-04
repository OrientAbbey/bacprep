# Idée (non implémentée) — générer des sujets pour tester et démontrer la pagination

> **Statut : description seulement, rien n'est codé.** Notée ici pour plus tard (demande du 30/10/2026).
> Contexte : le lecteur affiche les épreuves en feuille A4, page par page (voir `CHANGELOG.md`, « Lecteur : feuille A4 »).
> Les sujets du jeu d'essai actuel sont courts ; on veut des sujets réalistes de **6 à 20 pages**, reproductibles, qui couvrent les cas
> limites de la pagination.

> **À ne pas confondre** : ce document vise des sujets *de test* pour la pagination. La génération d'exercices *pour les élèves* (gratuite, avec vérification) est étudiée dans
> `GENERATION_EXERCICES_GRATUITE.md` (04/11/2026).

## Objectif
Obtenir des sujets réalistes de 6 à 20 pages, **reproductibles**, couvrant les cas limites de la pagination.

## 1. Générateur déterministe de jeux d'essai
Script `backend/scripts_dev/generer_sujets.py`, graine fixée.

- **Paramètres** : `--matiere`, `--pages-cibles`, `--formules`, `--tableaux`, `--images`, `--seed`.
- **Banque de gabarits d'énoncés par matière** (suites et fonctions, probabilités, mécanique, SVT, histoire, géographie…) dont les
  valeurs numériques sont tirées de la graine.
- **Assemblage** en parties/questions numérotées, avec formules KaTeX, tableaux, listes imbriquées et images PNG produites par Pillow,
  envoyées par `/api/admin/epreuves/{id}/images`.
- **Longueur** estimée (caractères par ligne × lignes par page, selon la géométrie de la feuille et la taille de police), puis
  **calibrée une fois** par un rendu Playwright qui lit « Page n / N » ; on ajoute des blocs jusqu'à `N ≥ pages-cibles`.
- **Cas limites générés volontairement** : tableau de 40 lignes, formule affichée très large, image haute, paragraphe qui s'étend sur
  plusieurs pages, titre en bas de page, long énoncé suivi d'un corrigé.

## 2. Génération assistée par le LLM
Fonction d'administration, **après validation humaine**.

1. Un **plan JSON** (parties, nombre de questions, barème) demandé en un appel.
2. **Chaque partie générée dans un appel séparé** (contourne la limite de sortie et le plafond de contexte), avec contrainte de format :
   Markdown + KaTeX, numérotation continue, pas d'image réelle (`![schéma à fournir]()`).
3. Le **corrigé généré dans une seconde passe** qui relit le sujet.
4. L'ensemble est placé dans l'éditeur **comme brouillon**, via des blocs `edit` à SEARCH vide (pipeline déjà en place) ; **jamais publié
   automatiquement**.

## 3. Validations automatiques avant d'accepter un sujet généré
- le Markdown se parse ;
- chaque formule passe `katex.renderToString(..., {throwOnError:true})` ;
- numérotation sans trou ;
- longueur estimée dans la fourchette cible ;
- pas de doublon de questions ;
- aucune URL externe ;
- quotas de l'assistant respectés.

## 4. Critères d'acceptation
- nombre de pages cible **± 1** ;
- aucun tableau, formule ou image coupé ;
- sujets **identiques à graine égale** ;
- génération **sans effet sur les épreuves réelles** : matière « Jeu d'essai », statut brouillon, purge en un clic.

## Pistes pour l'implémenter simplement (ajoutées lors de la rédaction)
- Le scénario E2E `t_debordement` (`backend/scripts_dev/e2e_playwright.py`) crée déjà une épreuve de stress (tableau large, lien, code,
  formules) et mesure ce qui dépasse : sa fabrique de contenu peut servir de point de départ au générateur.
- Les mesures `dimensionsFeuille` / `zoneTexte` (`frontend/src/lib/pagination.ts`) donnent la géométrie exacte de la feuille pour
  l'estimation de longueur.
