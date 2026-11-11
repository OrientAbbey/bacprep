# Tests

| Niveau | Commande | Base |
|---|---|---|
| Backend (942 tests) | `cd backend && ENV=dev pytest` | SQLite (défaut) |
| Backend sur **PostgreSQL** | `TEST_DATABASE_URL=postgresql://user:pass@127.0.0.1/bacprep_test pytest` (ajouter `DB_SSLMODE=disable` si le serveur n'a pas SSL) | PostgreSQL (celui de la production) |
| Frontend (vitest, 280 tests) | `cd frontend && npm test` | — |
| **Bout en bout** (Chromium bureau + mobile, 652 contrôles) | `npm run build` puis `backend/scripts_dev/run_e2e.sh` | PostgreSQL vide |

Le scénario de bout en bout (`backend/scripts_dev/e2e_playwright.py`) crée ses données par l'API puis
parcourt l'interface : bascule FR/EN, catalogue regroupé, lecteur (KaTeX), paywall, abonnement,
profil (export/suppression), pages légales, console admin (formules, barre latérale, assistant).
Il échoue aussi sur toute **erreur JavaScript, réponse HTTP ≥ 400 inattendue ou violation CSP**
(la CSP est en report-only : une violation y est visible avant de passer `CSP_ENFORCE=true`).
Captures écrites dans `/tmp/shots`.

Prérequis E2E : `pip install playwright && playwright install chromium`.

### Exécution en trois parties parallèles
Le scénario complet dépasse maintenant 10 minutes : on le coupe en **trois** processus, chacun avec **son serveur, son port et sa base**
(le scénario `seed()` crée ses données, deux processus sur la même base se marcheraient dessus) :
- `E2E_ONLY=t_a,t_b` : ne rejoue que ces scénarios (aussi pour le diagnostic) ;
- `E2E_SKIP=t_a,t_b` : rejoue tout sauf ceux-là.

**Typage** : `cd frontend && npx tsc -b` (ou `npm run build`, qui le lance). Attention : le `tsconfig.json` racine déclare `"files": []` et ne fait que référencer `tsconfig.app.json` ; `npx tsc --noEmit` seul ne vérifie RIEN.

Lanceur d'une partie : `backend/scripts_dev/run_e2e_part.sh <port> <base> E2E_ONLY=…` (base neuve, faux LLM, serveur, Playwright ; voir son en-tête).
Exemple (trois parties en parallèle, ports et bases distincts) :
`(timeout 266 run_e2e_part.sh 8500 base1 E2E_ONLY=$P1 > p1.log &) ; (timeout 266 run_e2e_part.sh 8600 base2 E2E_ONLY=$P2 > p2.log &) ; (timeout 266 run_e2e_part.sh 8700 base3 E2E_ONLY=$P3 > p3.log &)`.
Pagination : `run_e2e_part.sh 8900 base5 SCRIPT=probe_pagination.py` (variables `SONDE_ECRANS="1280×800,390×844"` pour limiter les écrans ; `SONDE_MUTATION=decalage|page-fantome` injecte
un défaut pour vérifier que la sonde le détecte). Elle crée un sujet LONG (≈ 32 000 caractères : formules, tableau de 45 lignes, code de 70 lignes, citation haute, images haute et large)
et, pour 6 tailles d'écran × 3 tailles de texte, vérifie en mode « Pages » : aucune ligne ni image hors de sa colonne, « Page n / N » = pages réellement occupées (y compris après le chargement
des images), aucune page vide, Fin/Début, dérive du défilement. À rejouer après toute modification de `PagedContent.tsx` ou du CSS `.paged-flux`.
Fiche de relecture pour l'enseignant : `python scripts_dev/fiche_gabarits.py fiche.csv` (voir `docs/RELECTURE_GABARITS.md`).
Gabarits d'entraînement : `python scripts_dev/verif_gabarits.py 400` recalcule chaque réponse par SymPy ou énumération (dépendance de développement `sympy`) ; guide dans `docs/GABARITS.md`.
Mesure de l'Atelier (hors CI, avec un vrai modèle et un enseignant) : `backend/scripts_dev/lot_atelier.py`, mode d'emploi dans `docs/MESURE_ATELIER.md`.
Axe : `run_e2e_part.sh 8800 base4 SCRIPT=a11y_axe.py AXE_SEED=1 AXE_JS=/tmp/axe/node_modules/axe-core/axe.min.js`.
Un appel d'outil est limité à 300 s : lancer les trois parties dans le MÊME appel, avec `timeout 268` chacune. Un `timeout` trop court
coupe silencieusement la fin d'une partie (vérifier la ligne finale « TOUT EST VERT »). Un port encore occupé par un serveur resté d'un
appel interrompu donne `ConnectError` : changer de port.

- **Partie 1** (180 contrôles) : `t_i18n_et_accueil, t_404, t_catalogue, t_lecteur, t_assistant_eleve, t_abonnement, t_profil, t_anglais, t_legal, t_admin, t_admin_listes, t_editeur_cote_a_cote, t_assistant_edition, t_assistant_memoire, t_assistant_brouillons`
- **Partie 2** (218 contrôles) : `t_pages_admin, t_taille_texte, t_pages, t_pages_images, t_deux_colonnes, t_feuille_a4, t_immersion_lecteur, t_debordement, t_pincement, t_pages_mobile, t_flottants, t_en_tete_largeurs`
- **Partie 3** (254 contrôles) : `t_menu_admin, t_plein_ecran_admin, t_description_image, t_atelier_exercices, t_entrainement, t_avatar, t_avatar_limite, t_traduction_en, t_copie_eleve, t_chrono_son, t_chrono_son_auto, t_hors_ligne, t_invitation, t_echap_modales, t_aide, t_admin_mobile`

Total : **652**. Attention : certains scénarios dépendent de l'état laissé par le précédent (session connectée, page ouverte) ; ne pas les
enchaîner dans un ordre différent de celui du fichier. La ligne fautive de chaque exception est affichée ; captures d'erreur dans
`/tmp/shots/ERR-*.png`.

Les scénarios partagent la base : chacun crée ses propres utilisateurs/épreuves (jamais de compteur absolu ni de compte global).
Ils laissent des brouillons de conversation : `purger_brouillons(page)` les compte en début de scénario concerné.

`run_e2e.sh` démarre aussi un **faux serveur LLM** (`scripts_dev/fake_llm.py`, compatible OpenAI,
branché via `GROQ_BASE_URL`) : l'assistant élève (réponse en flux) et l'assistant admin
(lecture, proposition d'action, confirmation, modification effective du prix d'une formule)
sont ainsi testés de bout en bout, sans clé réelle. Seule la *qualité* des réponses d'un vrai modèle
(respect du format des blocs ```query/```action) reste à vérifier avec une vraie clé.

## Migration d'une ancienne base
Les migrations sont minimales et idempotentes (`main.py`). Pour vérifier sur une base issue d'une
version antérieure : créer la base avec l'ancien code, y ajouter des données, puis démarrer le
nouveau code dessus (`tests/test_migration.py` couvre le cas de la colonne `plan_id` et des index).

## Accessibilité (axe-core)
`backend/scripts_dev/a11y_axe.py` audite les écrans principaux (accueil, connexion, catalogue, lecteur,
abonnement, profil, 5 onglets admin, éditeur « Texte et rendu », lecteur en mode pages, assistant d'épreuve, profil avec photo) en bureau et mobile et échoue sur toute violation d'impact
« serious » ou « critical » (contraste, rôles ARIA, noms accessibles). Prérequis : serveur de test
démarré, `npm i axe-core` (variable `AXE_JS`), et des données d'essai : celles de `e2e_playwright.py`, ou, sur une base **neuve**,
`AXE_SEED=1` (le script les crée lui-même ; sans elles l'audit s'arrête au catalogue). Résultat actuel : **72/72** états sans violation grave
(dont lecteur en immersion, console admin en plein écran, fenêtre d'invitation, pages À propos et Aide, guide administrateur).

## Ce que le bout en bout ne couvre pas
- Seul **Chromium** est testé (Firefox et WebKit ne sont pas installables dans l'environnement de développement).
- Le tactile est exercé par de vrais événements CDP (`Input.dispatchTouchEvent`) dans un contexte `has_touch`, pas sur un
  appareil physique ; l'appui long de sélection sur mobile n'est pas simulé.
- Axe est lancé avec la dernière version d'`axe-core` (4.14 au moment de la rédaction) : des règles peuvent être ajoutées
  par une version ultérieure.
- La feuille A4 respecte une largeur minimale (360 px) : sur un écran bas (ex. 1280×800 en lecture normale, zone libre ≈ 450 px de haut)
  la double page est plus large qu'une A4 ; les proportions exactes (0,707 par feuille) sont testées à 1440×1000 et en immersion.
  Le rendu sur un vrai appareil (densités de pixels, barres d'adresse mobiles, `dvh`) n'est pas couvert.
- Le filigrane est vérifié par comparaison de pixels (avec / sans) sur Chromium ; son opacité (0,04) le rend discret à l'œil,
  l'appréciation visuelle reste manuelle.
- L'assistant est testé avec le **faux LLM** uniquement : un vrai modèle peut rater la syntaxe SEARCH/REPLACE, et le contexte porté à
  40 000 caractères peut être refusé par le palier gratuit de Groq.
- Le limiteur d'envoi de photos est **en mémoire** : il est testé sur un seul processus ; un corps de requête sans `Content-Length`
  n'est pas plafonné avant lecture.
- Les noms de classes/évaluations et les journaux d'import ne sont pas traduits ; le balayage de traduction (AST) ne voit pas les textes
  construits dynamiquement.
- **Pincement à deux doigts** : simulé par des événements tactiles CDP (contexte mobile Chromium) avec un témoin qui prouve que la page
  zoomerait sans la protection. Les vrais gestes d'un téléphone (Safari iOS en particulier, qui ignore parfois `touch-action` et
  `preventDefault`) ne sont pas testés.
- **Sonnerie du chronomètre** : le son lui-même n'est pas entendu ; on compte les oscillateurs WebAudio créés (script injecté) et on
  avance l'horloge de Playwright pour l'arrêt automatique à 60 s.
- **Fenêtre « Inviter »** : l'ouverture des sites WhatsApp/Facebook est simulée (réseau intercepté) ; on vérifie l'adresse construite et
  l'ouverture d'un nouvel onglet, pas l'application installée sur le téléphone.
- **Description d'image (à la main ou avec l'IA)** : testée avec le **faux LLM** (réponse fixe) et des fournisseurs simulés côté backend ; la qualité
  réelle des descriptions (figures manuscrites, scans) n'est pas évaluée, d'où la relecture obligatoire par l'administrateur. **Gemini n'est plus
  appelé par défaut** (`GEMINI_ENABLED`) : aucun test ne l'appelle pour de vrai (fournisseurs simulés), et les modèles de vision Groq ne sont
  testés que contre le faux LLM — jamais un vrai modèle.
- **OCR** : `backend/scripts_dev/banc_ocr.py` (hors CI) compare Tesseract, RapidOCR ou une commande externe sur des images imitant des épreuves ;
  les modèles LightOnOCR-2, OvisOCR3, Unlimited-OCR 2 et MinerU n'ont **pas** été exécutés (pas de GPU ni d'accès aux poids dans le bac à sable).
