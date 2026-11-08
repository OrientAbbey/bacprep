# Générer des exercices pour BacPrep, sans payer — étude du 04/11/2026

> **Périmètre** : uniquement du gratuit. **Rien n'est codé**, aucun appel réel n'a été fait (le bac à sable n'atteint aucun de ces services) : tout vient
> de recherches web (articles, dépôts, notices) lues le 04/11/2026. Fiabilité : ● primaire (article ou dépôt lu) · ◐ source secondaire ou à reconfirmer.
> Ce document ne remplace ni l'avis d'un enseignant camerounais sur la qualité pédagogique, ni celui d'un juriste sur les licences.

> **État (04/11/2026)** : l'étape 1 du §6 (« Atelier d'exercices ») est **réalisée** — voir `CHANGELOG.md`. L'étape 3 (gabarits paramétrés) l'est aussi, avec une adaptation : le serveur n'exécute aucun programme, un gabarit est un JSON déclaratif et SymPy ne sert qu'à le vérifier hors serveur (`GABARITS.md`). L'étape 2 (vérification SymPy des corrigés de l'Atelier) ne l'est pas. Le protocole de mesure du §8 est outillé : `MESURE_ATELIER.md`.

## 1. En résumé

1. **Ne pas demander à une IA d'écrire des exercices ET leurs réponses sans filet.** Sur 5 634 questions de maths de collège écrites par GPT-4, des enseignants en ont jugé
   **68,7 % utilisables telles quelles, 19,4 % à corriger, 11,8 % à jeter** (◐ résumé de *Generate-Filter-Edit*, juin 2026). Un autre essai donne ~70 % de questions valides (● *HEDGE*, 14 sur 20).
   Des erreurs de calcul et de raisonnement persistent chez GPT-4o, o1 et DeepSeek (● étude ETS, 2025). C'est acceptable **si un enseignant relit avant publication** — jamais en publication automatique.
2. **Recommandation principale — la voie « hybride » : l'IA rédige, le code calcule.** L'IA écrit une seule fois un *gabarit* (énoncé à trous + petit programme qui calcule la réponse) ; le
   programme fabrique ensuite autant de variantes que voulu, avec des réponses **exactes par construction** et **zéro jeton** par élève. C'est la méthode de MathCAMPS (● SymPy résout, le LLM
   ne fait que mettre en mots, puis on vérifie par aller-retour) et de SymCode (● EACL 2026). Elle convient aux maths, à la physique et à la chimie numériques ; pas à l'histoire, au français ni aux SVT rédactionnelles.
3. **Pour les autres matières et pour les sujets complets : brouillons par IA + relecture humaine**, avec ce que BacPrep a déjà (cascade Groq → Cloudflare → OpenRouter, éditeur, statut « brouillon »),
   un **modèle plus fort que celui du Tuteur** (gpt-oss-120b plutôt que 20b) et des **contrôles automatiques** avant que l'enseignant ne voie le texte.
4. **Épouser le format des épreuves camerounaises** : *Partie A — Évaluation des ressources (15 points)* puis *Partie B — Évaluation des compétences (5 points)* avec une « situation » (◐ extraits de
   sujets OBC de mathématiques, probatoire et bac ; **à vérifier pour les autres matières**). Les consignes de génération doivent imposer ce format et un barème fin (0,25 / 0,5 pt).
5. **Ce qu'il ne faut pas faire** : générer par élève à la demande (≈ 50 à 100 exercices par jour pour toute la plateforme, voir §5) ; copier des banques sous licence « non commerciale » (BacPrep vend des
   abonnements) ; exécuter sur le serveur du code écrit par une IA sans isolation (§6).

## 2. De quoi parle-t-on ? (mon interprétation, à corriger)

| Besoin | Qui | Exemple | Meilleure voie |
|---|---|---|---|
| A. **Entraînement illimité** | l'élève | « encore un exercice sur les suites géométriques, avec correction » | gabarits paramétrés (§4, option D) |
| B. **Brouillons de sujets et d'exercices** | l'équipe (adulte) | « un sujet de probatoire série C sur les dérivées, format OBC, avec corrigé » | IA + relecture (§4, option C) |
| C. **Exercices sur mesure par élève** | l'élève | « un exercice sur ce que j'ai raté » | IA à la demande — **hors gratuit réaliste** (§5) |

Le document `IDEE_GENERATION_SUJETS.md` ne traitait que des sujets *de test* pour la pagination ; ses §2 (plan en appels séparés, corrigé en seconde passe, brouillon jamais publié) et §3 (validations
automatiques) restent valables et sont repris ici.

## 3. Ce que dit la recherche

| Constat | Source | Niveau |
|---|---|---|
| 68,74 % des 5 634 questions de collège de GPT-4 prêtes, 19,42 % à réviser, 11,84 % écartées (pipeline *Générer–Filtrer–Éditer*) | exa.ai, résumé de l'article du 22/06/2026 | ◐ |
| ~70 % des énoncés/réponses générés jugés valides par des enseignants ; erreurs types : faute de calcul, notion mal maîtrisée | arXiv 2405.00864 (HEDGE) | ● |
| Des questions produites par boucle *critique → révision* du LLM ont eu des propriétés psychométriques comparables à celles d'experts (91 cours, ~1 700 étudiants, niveau université) | AAAI 2026, *Assessing the Quality of AI-Generated Exams* | ● |
| Erreurs de calcul et de raisonnement persistantes chez GPT-4o, o1, DeepSeek-V3/R1 en arithmétique, algèbre, théorie des nombres | arXiv 2508.09932 (ETS) | ● |
| Faire écrire à l'IA un **programme SymPy** exécuté pour vérification transforme les erreurs « opaques » en erreurs visibles | arXiv 2510.25975 (SymCode, EACL 2026) | ● |
| Un solveur symbolique calcule la réponse, le LLM met en mots, **un aller-retour (re-traduire l'énoncé en structure et comparer)** élimine la plupart des énoncés infidèles | arXiv 2407.00900 (MathCAMPS, 9 607 problèmes) | ● |

**À retenir** : la qualité vient du *processus* (critique + vérification outillée + relecture), pas du choix du modèle. Les études portent sur le collège ou l'université, en anglais, avec GPT-4 :
**aucune ne mesure le lycée camerounais ni les modèles gratuits actuels** — il faudra mesurer chez nous (§8).

## 4. Les options, évaluées

### A. Un générateur libre existant : MathALÉA (Coopmaths)
- Générateur d'exercices de maths **à données aléatoires, avec corrigés**, du CM à la terminale (programme **français**), sans collecte de données (● dépôt et articles APMEP). Sorties HTML, LaTeX/TikZ, PDF.
- **Code sous licence AGPL** (◐ README d'un ancien dépôt ; le dépôt actuel est sur la forge de l'éducation nationale, **à reconfirmer**). Les cahiers publiés par l'association sont en **CC BY-SA** (● mentions des cahiers).
- **Limites pour BacPrep** : le programme camerounais (séries C, D, E, TI…) n'est pas le programme français ; l'AGPL impose de publier les sources si on l'intègre à un service en ligne ; le CC BY-SA impose
  attribution et même licence pour les œuvres dérivées. **Verdict : excellent modèle d'inspiration** (liste de types d'exercices, façon de paramétrer), **pas une brique à intégrer** sans avis juridique.

### B. Banques d'exercices libres
- **Exo7** : niveau licence (université), notices consultées en **CC BY-NC-SA** (◐) → la clause « non commercial » est **incompatible avec des abonnements payants**.
- **Sésamath** : surtout collège, licences libres (GFDL/CC) (◐), peu de terminale. **OpenStax, Wikiversité** : non étudiés ici. **Verdict : marginal** ; à surveiller pour la physique-chimie et les SVT, où les ressources libres existent mieux.

### C. L'IA seule, relue par un enseignant (besoin B)
- Avec la cascade existante. **Avantage** : toutes matières, rapide. **Inconvénient** : ~1 énoncé sur 3 à corriger ou jeter (§3). **Condition** : critique automatique + relecture humaine.

### D. **Hybride : l'IA écrit le gabarit, le code calcule** (besoin A) — recommandé
- Un gabarit = (1) énoncé avec variables (`{a}`, `{b}`), (2) fonction Python (SymPy) qui tire des valeurs *propres* (pas de division par zéro, résultats « jolis ») et calcule la réponse **et le corrigé étape par étape**,
  (3) barème. L'enseignant valide **un gabarit** et obtient des centaines de variantes sûres. Coût en jetons : une seule génération du gabarit.
- Les maths du secondaire (suites, dérivées, étude de fonctions, probabilités, nombres complexes, équations du second degré, statistiques) s'y prêtent très bien ; la physique aussi (mécanique, électricité :
  formules → valeurs numériques). Les listes de chapitres exactes sont **à valider avec le programme officiel** : je n'ai pas pu le consulter.

### E. Annales existantes comme point de départ
- Les sujets officiels sont protégés ; les sites qui les republient ne donnent pas de licence claire (◐). **Utiliser leur *structure* (parties, barème, types de questions), pas leur texte.** Ce que BacPrep fait déjà
  de ces annales relève d'une question juridique à part, que cette étude ne tranche pas.

## 5. Quel modèle gratuit, et combien d'exercices ?

- **Pour l'équipe (adultes, sans donnée d'élève)**, presque tous les fournisseurs gratuits sont permis (voir `ALTERNATIVES_IA_GRATUITES.md`). Les meilleurs modèles gratuits pour les maths dans les classements consultés
  sont **gpt-oss-120b** (licence Apache 2.0, disponible sur Groq : ~98 % à AIME 2025 avec outils selon l'éditeur) et **GLM-4.6/4.7** (licence MIT, Z.AI : 98,6 % pour le 4.6 dans un classement tiers) — à égalité
  pratique, l'ordre change d'un classement à l'autre (◐ chiffres constructeur ou tiers, pas de mesure maison ; AIME est une compétition en anglais, pas le programme camerounais).
- Le Tuteur utilise `openai/gpt-oss-20b` par défaut : un article de juin 2026 mesure +7,4 points de précision moyenne pour le 120b sur des benchmarks de raisonnement (● arXiv 2606.26108). **Pour générer des sujets, passer à
  120b via `GROQ_MODELS`** (aucun code à changer).
- **Capacité** (mes estimations, non mesurées) : Groq plafonne à 200 000 jetons/jour par modèle (● doc officielle, cf. étude précédente). Une fiche de 4 exercices avec corrigé, raisonnement interne compris, coûte sans doute
  6 000 à 10 000 jetons → **20 à 30 fiches par jour** : très suffisant pour l'équipe. Pour des élèves, un exercice à la demande coûte 2 000 à 4 000 jetons → **50 à 100 exercices par jour pour toute la plateforme** :
  d'où l'intérêt des gabarits (option D), qui ne consomment rien.

## 6. Architecture proposée (par étapes, chacune utile seule)

**Étape 1 — « Atelier d'exercices » pour l'équipe** (le plus rapide, pas de nouvelle infrastructure)
1. Consignes de génération **propres au Cameroun** : Partie A (ressources, 15 pts) + Partie B (situation de vie, 5 pts), barème fin, contexte local, notations françaises, Markdown + KaTeX, numérotation continue.
2. Génération **en appels séparés** (plan JSON → chaque partie → corrigé en seconde passe, qui *résout* le sujet de son côté) ; **passe de critique** par le même modèle (esprit AAAI 2026) : incohérences, données manquantes, barème ≠ 20.
3. **Contrôles automatiques** avant tout affichage : le Markdown se parse, chaque formule passe KaTeX en mode strict, numérotation sans trou, total du barème = 20, aucune URL externe, pas de doublon.
4. Résultat dans l'éditeur **comme brouillon** (pipeline SEARCH/REPLACE déjà en place, statuts `brouillon` / `a_reviser` / `publie` déjà là). **Jamais publié sans relecture.** Mention « généré par IA, relu par … ».

**Étape 2 — Vérification numérique pour les maths et la physique**
- L'IA produit en plus un petit programme SymPy qui recalcule les réponses ; écart avec le corrigé → exercice écarté ou signalé. **Sécurité : ne jamais exécuter ce code dans le serveur de production.** Le faire sur la machine de
  l'administrateur ou dans un conteneur sans réseau, avec délai et mémoire bornés ; un code écrit par une IA doit être traité comme du code non fiable.

**Étape 3 — Gabarits paramétrés pour l'entraînement illimité (besoin A)**
- Format de gabarit stocké en base ou en fichiers versionnés ; **20 gabarits sur les chapitres les plus rentables** pour commencer ; page « Entraînement » : variante tirée à chaque clic, correction détaillée,
  graine mémorisée pour pouvoir signaler une erreur précise. Aucune dépense de jetons ; la seule dépense est le temps de validation par un enseignant.

**À ne pas faire maintenant** : génération par élève sur mesure (besoin C) tant qu'il n'y a pas de budget.

## 7. Garde-fous qualité et droits
- **Rien de généré n'atteint un élève sans relecture.** Un gabarit validé est sûr par construction ; un texte rédigé par IA ne l'est jamais.
- Le bouton de signalement existant sert de filet ; ajouter la graine pour retrouver la variante fautive.
- Données : pour la génération côté équipe, aucune donnée d'élève n'est envoyée ; on peut donc utiliser OpenRouter `:free`, Z.AI, NVIDIA, etc. sans les réserves liées aux mineurs.
- Licences : sortie des modèles gpt-oss (Apache 2.0) sans restriction connue ; vérifier les conditions du fournisseur d'API ; **ne pas importer de contenu CC BY-NC**, et n'importer du CC BY-SA qu'avec attribution et même licence.

## 8. Comment savoir si ça marche (protocole proposé, ~2 heures d'enseignant)
1. Générer **30 exercices** (10 maths, 10 physique-chimie, 10 autre matière) avec l'étape 1.
2. Un enseignant note chacun : *utilisable tel quel / retouches mineures / retouches majeures / à jeter* — comme dans les études citées (référence à comparer : 69 / 19 / 12 %).
3. Mesurer le temps de relecture par exercice : si relire coûte plus que rédiger, la voie C est mauvaise pour cette matière.
4. Pour l'option D, faire valider **3 gabarits** par l'enseignant sur 20 variantes chacun (réponses recalculées à la main).

## 9. Ce qui reste incertain
- Aucun appel réel ; les chiffres de capacité sont des estimations ; les benchmarks viennent des éditeurs ou de classements tiers.
- Qualité en **français**, sur le **programme camerounais** et avec des **modèles gratuits** : non mesurée.
- Licence actuelle du code MathALÉA et des contenus : à reconfirmer sur son dépôt officiel avant toute réutilisation.
- Statut juridique des annales officielles republiées : hors périmètre.

## 10. Sources principales
- Generate–Filter–Edit (22/06/2026) : exa.ai/library/publication/02r85ngdls3s96jkv02tx9tw · HEDGE : arxiv.org/abs/2405.00864 · AAAI 2026 : ojs.aaai.org/index.php/AAAI/article/view/41205
- ETS, erreurs de calcul : arxiv.org/abs/2508.09932 · SymCode : arxiv.org/abs/2510.25975 · MathCAMPS : arxiv.org/abs/2407.00900 · gpt-oss 20b vs 120b : arxiv.org/abs/2606.26108
- MathALÉA : coopmaths.fr · github.com/ErwanMath/MathALEA (ancien dépôt) · publimath.fr (articles APMEP) · Exo7 : enseignementsup-recherche.gouv.fr (notices) · Sésamath : sesamath.net
- Format OBC : extraits de sujets sur sujetexa.com et ecolesaucameroun.com (sites tiers) · classements : onyx.app, datalearner.com, clarifai.com
