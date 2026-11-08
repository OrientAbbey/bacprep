# Gabarits d'exercices (page « Entraînement ») — guide

Un **gabarit** est un exercice écrit une fois qui fabrique autant de **variantes** qu'on veut : les valeurs changent à chaque tirage, les réponses sont **calculées** (exactes, en
fractions), et ça ne coûte aucun jeton d'IA. Les élèves les trouvent sur `/entrainement` ; l'équipe les gère dans l'onglet **Exercices types** du back-office.

## Cycle de vie et garde-fous
1. Le gabarit est un fichier JSON dans `backend/app/gabarits/<id>.json` (le nom du fichier est l'id). On l'écrit à la main ou avec l'aide d'une IA, et il passe par une relecture de code comme le reste.
2. **Rien n'est exécuté** : formules, calculs et contraintes sont lus par un évaluateur à **liste blanche** (voir plus bas). Un gabarit écrit par une IA ne peut donc rien exécuter sur le serveur.
3. Un enseignant ouvre l'onglet **Exercices types**, regarde le **contrôle automatique** (100 variantes essayées), ouvre plusieurs **aperçus avec correction**, puis **valide**. Le serveur refuse de valider
   un gabarit dont le contrôle automatique échoue.
4. La validation est enregistrée avec le **hash du contenu** : si le fichier change, le statut passe à « Modifié depuis la validation » et l'exercice **disparaît aussitôt** de la page des élèves jusqu'à une revalidation.
5. Les élèves peuvent **signaler** une variante fautive (compte requis) ; `(gabarit, graine)` retrouve exactement l'énoncé vu. Le signalement apparaît dans le back-office, qui ouvre cette variante en un clic.

La vérification des **maths** est faite à part, par un **recalcul indépendant** (SymPy, énumération) : `python scripts_dev/verif_gabarits.py 400` (SymPy est une dépendance de développement,
jamais de production). Les tests refusent un gabarit sans fonction de vérification. Cela prouve que les calculs sont justes, **pas** que l'énoncé est adapté au programme : c'est le rôle de l'enseignant.

## Format
```json
{
  "id": "derivee-polynome-degre-3",
  "titre": "Dériver un polynôme de degré 3 et trouver une tangente",
  "matiere": "Mathématiques", "classes": ["première", "terminale"], "chapitre": "Dérivation", "difficulte": 1,
  "variables": {"a": {"entier": [1, 4]}, "b": {"entier": [-6, 6]}, "x0": {"entier": [-3, 3], "non_nul": true}},
  "calculs": {"d3": "3*a", "fp0": "3*a*x0**2 + 2*b*x0"},
  "contraintes": ["a != b"],
  "enonce": "Soit $f(x) = {{poly(a, b)}}$ ...",
  "questions": [{"enonce": "Calculer $f'({{x0}})$.", "reponse": "$f'({{x0}}) = {{fp0}}$", "etapes": "...", "points": 1}]
}
```
- **Variables** (tirées dans l'ordre, au plus 16) : `{"entier": [min, max]}` (avec `"sauf": [..]` ou `"non_nul": true`), `{"choix": [valeurs]}`, `{"decimal": [min, max, pas]}`. Noms : minuscule puis minuscules, chiffres, `_`.
- **`calculs`** : grandeurs dérivées, dans l'ordre (une grandeur peut en utiliser une précédente). **Règle d'écriture : tout nombre qui apparaît dans une réponse vient d'un `calcul` nommé**, que `verif_gabarits.py` recalcule.
- **`contraintes`** : expressions qui doivent être vraies ; le tirage est refait (300 essais au plus) si l'une est fausse ou si un calcul divise par zéro.
- **Textes** (`enonce`, `reponse`, `etapes`) : Markdown + LaTeX avec des **`{{ expression }}`** à remplacer. Les accolades de LaTeX restent simples ; évitez `}}` collé (mettre un espace : `\dfrac{ {{a}} }{ {{b}} }`).
- **`points`** : par quarts de point ; le total est la somme des questions.

## Fonctions disponibles dans les expressions
- **Nombres** (fractions exactes) : `+ - * / // % **` (exposant entier de −8 à 8), comparaisons, `and`, `or`, `not`, `abs min max pgcd ppcm reste quotient sgn ent racine est_carre comb fact arrondi`.
- **Mise en forme** (LaTeX) : `tex(x)` (entier ou `\frac`), `par(x)` (parenthèses si négatif), `plus(x)` (`+ 3` / `- 3`), `dec(x, n)` (virgule française, `n` décimales), `poly(a, b, c, "n")`
  (polynôme du plus haut degré au degré 0, coefficients nuls omis), `cplx(a, b)`, `rac(n)`, `si(condition, "texte", "sinon")`.
- **Interdit** : tout le reste (attributs, appels de fonctions inconnues, listes, `lambda`, flottants infinis…) est refusé au chargement. Valeurs bornées à 10¹².

## Ajouter un gabarit
1. Écrire `backend/app/gabarits/<id>.json`, lancer `python -c "from app.core import gabarits as g; print(g.charger_dossier()[1])"` (les fichiers invalides sont listés, et ignorés au démarrage, journalisés).
2. Ajouter sa **vérification indépendante** dans `scripts_dev/verif_gabarits.py` (un bloc `elif gid == "..."` qui recalcule avec SymPy ou par énumération).
3. `pytest tests/test_gabarits_exemples.py` : rendu sans défaut sur 200 graines, variété, vérification indépendante.
4. Déployer, puis faire relire et valider par un enseignant dans l'onglet Exercices types.

## Limites connues
- Les 11 exemples livrés (9 maths, 2 physique-chimie) sont écrits par une IA : leurs **maths sont recalculées** de façon indépendante, mais **leur énoncé, leur chapitre et leur niveau ne sont pas validés
  par rapport au programme camerounais** : ils sont livrés « À valider ».
- Le contexte camerounais (noms, FCFA…) est absent des exemples actuels ; la figure (courbe, schéma) n'est pas gérée (texte seulement).
- Le chargement se fait une fois au démarrage du serveur : modifier un fichier demande un redéploiement.
