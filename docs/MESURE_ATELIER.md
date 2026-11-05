# Mesurer la qualité de l'Atelier d'exercices — mode d'emploi

But : savoir, avec un **vrai modèle** et un **enseignant du programme**, si l'Atelier fait **gagner du temps** (protocole du §8 de `GENERATION_EXERCICES_GRATUITE.md`).
Aucune de ces étapes n'a pu être jouée avec un vrai modèle depuis le bac à sable : l'outil est éprouvé avec un faux fournisseur (tests) et la page de lecture dans Chromium,
mais **les chiffres que vous obtiendrez seront les premiers**.

## Ce qu'il faut
- Un poste avec Python 3.12 et les dépendances du backend (`pip install -r backend/requirements.txt`), et **une clé Groq gratuite** (`GROQ_API_KEY`).
- Un enseignant du programme concerné, environ **2 heures** pour 30 brouillons (à ajuster : 10 brouillons = environ 40 minutes).

## 1. Générer le lot
```
cd backend
GROQ_API_KEY=gsk_... GENERATION_GROQ_MODELS=openai/gpt-oss-120b python scripts_dev/lot_atelier.py generer --sortie /tmp/lot1 --seulement 3
```
- **Commencez par `--seulement 3`** (3 brouillons) pour vérifier que tout fonctionne et regarder à quoi ressemblent les résultats, puis relancez **sans** `--seulement` : les brouillons déjà écrits sont sautés.
- **Un seul modèle pour toute la mesure** : `GENERATION_GROQ_MODELS=openai/gpt-oss-120b` empêche le repli sur le 20b (plus faible), qui fausserait le résultat. Conséquence : quand le quota quotidien
  du 120b (≈ 200 000 jetons chez Groq, chiffre de l'étude précédente) est épuisé, la génération échoue avec un message « étape N » : **relancez le lendemain**, l'outil reprend là où il s'est arrêté. Un lot complet
  peut demander **2 à 3 jours** (estimation : 6 à 10 000 jetons par brouillon, non mesurée).
- Les thèmes par défaut (10 maths, 10 physique-chimie, 10 autres matières) sont des **exemples à valider avec le programme officiel**. Pour les remplacer : `--plan mon_plan.json`, une liste d'objets
  `{"matiere": "...", "classe": "...", "filieres": ["C"], "evaluation": "SEQUENCE", "theme": "..."}`.
- Options : `--nb 3` (exercices en Partie A, 1 à 5), `--pause 25` (secondes entre deux brouillons : les paliers gratuits limitent les jetons **par minute**), `--debut N`.

Le dossier de sortie contient : un fichier Markdown par brouillon (sujet puis corrigé), **`lot.html`** (tous les brouillons avec formules affichées ; nécessite internet pour KaTeX et marked, sinon le texte brut reste lisible),
**`fiche_relecture.csv`** (à remplir) et **`LISEZ_MOI_RELECTEUR.md`** (la consigne de notation à donner à l'enseignant).

## 2. La relecture (par l'enseignant)
Donner `lot.html`, `fiche_relecture.csv` et `LISEZ_MOI_RELECTEUR.md`. Pour chaque brouillon : estimer d'abord le temps qu'il aurait fallu pour écrire un sujet équivalent, lire et vérifier
(refaire au moins une question par exercice), chronométrer, puis noter `ok` / `mineur` / `majeur` / `jeter`. Le fichier CSV s'ouvre dans Excel ou LibreOffice (séparateur « ; »).
**Ne pas regarder les colonnes `controles_*` avant de donner son verdict.**

## 3. Analyser
```
cd backend && python scripts_dev/lot_atelier.py analyser /tmp/lot1/fiche_relecture.csv --sortie /tmp/lot1/bilan.md
```
Le bilan donne : la répartition des verdicts **comparée à la référence publiée** (68,7 % prêts / 19,4 % à réviser / 11,8 % écartés — collège, GPT-4, en anglais : indicatif seulement) ; **le temps de relecture
contre le temps de rédaction estimé**, par matière (règle du §8 : si relire coûte autant ou plus que rédiger, la voie « IA + relecture » ne vaut rien pour cette matière) ; et si les **contrôles automatiques**
du serveur et les « ⚠ PROBLÈME » de l'IA ont bien repéré les brouillons rejetés.

## Comment lire les résultats
- Un lot de 30 est **petit** : une différence de quelques points entre deux matières n'est pas significative. Cherchez les grands écarts.
- Un gain de temps négatif dans une matière veut dire : y renoncer, ou ne l'utiliser que pour une aide (plan, situations) plutôt que pour rédiger.
- Si les contrôles automatiques ne se déclenchent presque jamais sur les brouillons jetés, ils ne protègent pas : les durcir est la priorité avant tout usage large.
- Cette mesure ne dit rien de la **valeur pédagogique** au-delà du jugement d'un enseignant, ni de la qualité en dehors des thèmes testés.
