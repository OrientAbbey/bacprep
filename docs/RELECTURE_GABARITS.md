# Relire et valider les exercices d'entraînement — guide pour l'enseignant

**À qui s'adresse ce guide ?** À l'enseignant (ou à l'équipe pédagogique) qui décide si les exercices de la page **Entraînement** peuvent être montrés aux élèves. Aucune connaissance
informatique n'est nécessaire.

## En deux mots
La page **Entraînement** propose des exercices dont **les nombres changent à chaque fois** (c'est une « variante »), avec une correction détaillée. Chaque exercice est écrit une seule fois ; l'ordinateur en
fabrique autant de variantes que l'on veut et **calcule les réponses**. Les exercices actuels ont été écrits avec l'aide d'une IA. Les calculs ont été **recalculés de façon indépendante** par un autre programme
et sont justes. **Ce que l'ordinateur ne peut pas juger, c'est vous qui le jugez** : est-ce au programme ? l'énoncé est-il bien rédigé ? le niveau est-il adapté ? la correction est-elle présentée comme vous l'enseignez ?

**Aucun exercice n'est visible des élèves tant que vous ne l'avez pas validé.**

## Ce que vous allez faire (estimation non mesurée : 10 à 15 minutes par exercice, soit 3 à 5 heures pour les 19 exercices ; vous pouvez faire une partie seulement)
1. Ouvrir le **back-office** (page d'administration), puis l'onglet **Exercices types**.
2. Pour chaque exercice :
   1. Lire la ligne **« Contrôle automatique »** : elle doit dire qu'il n'y a **aucune erreur**.
   2. Cliquer sur **« Aperçu avec correction »**. Lire l'énoncé, chaque question, la **réponse** et la **méthode**.
   3. Cliquer sur **« Autre variante »** et recommencer, **au moins 3 variantes** (les nombres changent : une variante peut poser un problème que les autres n'ont pas).
   4. Remplir la ligne de l'exercice dans la **fiche** (fichier `fiche_validation_gabarits.csv`, à ouvrir avec Excel ou LibreOffice).
   5. Si tout est bon : cliquer sur **« Valider pour les élèves »**. **L'exercice devient visible immédiatement.**
   6. Sinon : ne **pas** valider, et noter dans la fiche ce qu'il faut changer (colonne `remarques`, avec le numéro de la variante en cause).
3. Renvoyer la fiche remplie.

Vous pouvez à tout moment **retirer la validation** d'un exercice (bouton « Retirer la validation ») : il disparaît aussitôt pour les élèves. Les élèves connectés peuvent aussi **vous signaler** une variante fautive :
ces signalements apparaissent en bas de l'onglet, avec le numéro de la variante pour la retrouver en un clic.

## Les colonnes de la fiche
| Colonne | Ce qu'il faut répondre |
|---|---|
| `variantes_relues` | Combien de variantes avez-vous ouvertes ? (au moins 3) |
| `programme` | La notion est-elle au programme de la classe indiquée ? **oui / non / autre classe (laquelle ?)** |
| `enonce` | L'énoncé est-il clair, correct, sans ambiguïté, bien rédigé ? **oui / non (que changer ?)** |
| `niveau` | Le niveau est-il adapté à la classe ? **oui / trop facile / trop difficile** |
| `correction` | La correction est-elle **juste** et **présentée comme on l'enseigne** (notation, méthode, rédaction) ? **oui / non (quoi ?)** |
| `decision` | **valider / modifier / écarter** |
| `remarques` | Tout ce qui est utile : notation à changer, contexte à adapter, variante qui pose problème… |

## Ce que la machine a déjà vérifié, et ce qu'elle ne peut pas vérifier
- **Vérifié** : les calculs (dérivées, discriminants, sommes, probabilités, concentrations…) sont recalculés par un autre programme sur 400 variantes de chaque exercice ; les énoncés et corrections se
  produisent sans erreur d'affichage ; aucune réponse n'apparaît dans l'énoncé.
- **Non vérifié, à vous de juger** : le programme officiel (les noms de chapitres et les classes visées sont **des propositions**, le programme camerounais officiel n'a pas pu être consulté) ; la clarté et la
  rédaction ; les conventions de notation de votre établissement ; le niveau ; le réalisme des situations (prix, tarifs et montants sont des **exemples**) ; la pertinence pédagogique.

## Les exercices actuels (couverture)
| Matière | Chapitre | Exercices | Classes visées |
|---|---|---|---|
| Mathématiques | Calcul intégral | 1 | terminale |
| Mathématiques | Dérivabilité et étude de fonctions | 2 | 1ere, terminale |
| Mathématiques | Géométrie analytique | 1 | 1ere, 2nde |
| Mathématiques | Limites de fonctions | 1 | terminale |
| Mathématiques | Nombres complexes | 1 | terminale |
| Mathématiques | Probabilités et dénombrement | 2 | 1ere, terminale |
| Mathématiques | Statistiques | 1 | 1ere, 2nde, 3e |
| Mathématiques | Suites numériques | 4 | 1ere, terminale |
| Mathématiques | Équations du second degré | 1 | 1ere, terminale |
| Physique-Chimie | Chute libre | 1 | 1ere, terminale |
| Physique-Chimie | Cinématique | 1 | 1ere, terminale |
| Physique-Chimie | Solutions aqueuses | 1 | 1ere, 2nde |
| Physique-Chimie | Électricité | 1 | 1ere, terminale |
| Physique-Chimie | Énergie électrique | 1 | 2nde, 3e |

*Tableau généré depuis les fichiers des exercices ; un même exercice peut viser plusieurs classes. Les classes sont écrites avec les codes de l'application : `2nde`, `1ere`, `terminale`, `3e`.*

## Questions pour vous
**Le programme**
1. Pouvez-vous nous donner le **programme officiel** de mathématiques et de physique-chimie, **par classe et par série** (A, C, D, E, TI…) ? Les chapitres ci-dessus sont-ils les bons, avec les bons noms ?
2. Pour chaque exercice, est-ce la bonne classe ? Faut-il en **déplacer** vers une autre classe ou une autre série ?

**Les chapitres à ajouter** (liste **indicative**, à corriger et à classer par vous)
- Mathématiques : raisonnement par récurrence, nombres complexes et géométrie, fonction logarithme népérien, fonction exponentielle, primitives, équations différentielles, statistiques à deux variables, dénombrement, géométrie dans l'espace.
- Physique-chimie : dipôles RC et RL, champ magnétique, oscillations, optique, noyau atomique ; acides et bases, dosages, cinétique, chimie organique.
3. Sur quels **5 chapitres** les élèves ont-ils le plus besoin de s'entraîner à refaire des exercices du même type ?

**La présentation**
4. Quelles **conventions de notation** faut-il respecter (intervalles `[a ; b]` ou `[a, b]`, logarithme, vecteurs, ensembles de nombres, virgule décimale, unités, notation des suites, façon de rédiger une réponse) ?
5. Quel **barème** et quelle **présentation de la correction** (méthode d'abord ? réponse d'abord ?) correspondent aux épreuves officielles ? Faut-il reprendre le format des épreuves (partie « ressources » puis partie « compétences » avec une situation) ?
6. Quels **contextes camerounais** sont parlants pour les élèves (marchés, transport, énergie, agriculture, sport, argent) et lesquels sont à éviter ?

**Les figures**
7. Quels exercices ont **absolument besoin d'une figure** (courbe, schéma de circuit, repère, tableau de variations) ? Ces exercices ne sont pas encore possibles.

## Après votre relecture
Renvoyez la fiche. Les exercices validés sont déjà visibles ; les exercices à modifier seront corrigés selon vos remarques (le contenu change → la validation est automatiquement retirée → vous revalidez après relecture) ; les chapitres manquants seront écrits dans l'ordre de vos priorités.
