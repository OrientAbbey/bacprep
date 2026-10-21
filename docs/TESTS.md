# Tests

| Niveau | Commande | Base |
|---|---|---|
| Backend (397 tests) | `cd backend && ENV=dev pytest` | SQLite (défaut) |
| Backend sur **PostgreSQL** | `TEST_DATABASE_URL=postgresql://user:pass@127.0.0.1/bacprep_test pytest` (ajouter `DB_SSLMODE=disable` si le serveur n'a pas SSL) | PostgreSQL (celui de la production) |
| Frontend (vitest, 214 tests) | `cd frontend && npm test` | — |
| **Bout en bout** (Chromium bureau + mobile) | `npm run build` puis `backend/scripts_dev/run_e2e.sh` | PostgreSQL vide |

Le scénario de bout en bout (`backend/scripts_dev/e2e_playwright.py`) crée ses données par l'API puis
parcourt l'interface : bascule FR/EN, catalogue regroupé, lecteur (KaTeX), paywall, abonnement,
profil (export/suppression), pages légales, console admin (formules, barre latérale, assistant).
Il échoue aussi sur toute **erreur JavaScript, réponse HTTP ≥ 400 inattendue ou violation CSP**
(la CSP est en report-only : une violation y est visible avant de passer `CSP_ENFORCE=true`).
Captures écrites dans `/tmp/shots`.

Prérequis E2E : `pip install playwright && playwright install chromium`.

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
démarré, données créées par `e2e_playwright.py`, `npm i axe-core` (variable `AXE_JS`).

## Ce que le bout en bout ne couvre pas
- Seul **Chromium** est testé (Firefox et WebKit ne sont pas installables dans l'environnement de développement).
- Le tactile est exercé par de vrais événements CDP (`Input.dispatchTouchEvent`) dans un contexte `has_touch`, pas sur un
  appareil physique ; l'appui long de sélection sur mobile n'est pas simulé.
- Axe est lancé avec la dernière version d'`axe-core` (4.14 au moment de la rédaction) : des règles peuvent être ajoutées
  par une version ultérieure.
