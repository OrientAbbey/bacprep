# Tests

| Niveau | Commande | Base |
|---|---|---|
| Backend (310 tests) | `cd backend && ENV=dev pytest` | SQLite (défaut) |
| Backend sur **PostgreSQL** | `TEST_DATABASE_URL=postgresql://user:pass@127.0.0.1/bacprep_test pytest` | PostgreSQL (celui de la production) |
| Frontend | `cd frontend && npm test` | — |
| **Bout en bout** (Chromium bureau + mobile) | `npm run build` puis `backend/scripts_dev/run_e2e.sh` | PostgreSQL vide |

Le scénario de bout en bout (`backend/scripts_dev/e2e_playwright.py`) crée ses données par l'API puis
parcourt l'interface : bascule FR/EN, catalogue regroupé, lecteur (KaTeX), paywall, abonnement,
profil (export/suppression), pages légales, console admin (formules, barre latérale, assistant).
Il échoue aussi sur toute **erreur JavaScript, réponse HTTP ≥ 400 inattendue ou violation CSP**
(la CSP est en report-only : une violation y est visible avant de passer `CSP_ENFORCE=true`).
Captures écrites dans `/tmp/shots`.

Prérequis E2E : `pip install playwright && playwright install chromium`.

## Migration d'une ancienne base
Les migrations sont minimales et idempotentes (`main.py`). Pour vérifier sur une base issue d'une
version antérieure : créer la base avec l'ancien code, y ajouter des données, puis démarrer le
nouveau code dessus (`tests/test_migration.py` couvre le cas de la colonne `plan_id` et des index).

## Accessibilité (axe-core)
`backend/scripts_dev/a11y_axe.py` audite les écrans principaux (accueil, connexion, catalogue, lecteur,
abonnement, profil, 5 onglets admin) en bureau et mobile et échoue sur toute violation d'impact
« serious » ou « critical » (contraste, rôles ARIA, noms accessibles). Prérequis : serveur de test
démarré, données créées par `e2e_playwright.py`, `npm i axe-core` (variable `AXE_JS`).
