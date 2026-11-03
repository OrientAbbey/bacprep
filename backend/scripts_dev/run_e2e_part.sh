#!/bin/bash
# Lance UNE partie des tests bout en bout (ou l'audit axe) : base PostgreSQL neuve, faux LLM, serveur, puis Playwright.
# Pour la suite complète, lancer 3 parties EN PARALLÈLE avec des ports et des bases différents (voir docs/TESTS.md).
#
#   run_e2e_part.sh <port> <base> [VAR=valeur ...]
#     E2E_ONLY=t_a,t_b   ne rejoue que ces scénarios        E2E_SKIP=t_a,t_b   rejoue tout sauf ceux-là
#     SCRIPT=a11y_axe.py AXE_SEED=1 AXE_JS=/tmp/axe/node_modules/axe-core/axe.min.js   audit axe sur base neuve
#     KEEPDB=1           ne recrée pas la base
#
# Prérequis : PostgreSQL 16 démarré, rôle `bacprep`/`bacprep` (superuser), `npm run build` fait dans frontend/, Playwright Python
# + Chromium (PLAYWRIGHT_BROWSERS_PATH). Le script suppose l'utilisateur root du bac à sable (`su postgres -c`) : adapter DROP/CREATE sinon.
# NE PAS écrire ici de commande `pkill -f uvicorn…` : le motif se retrouverait dans sa propre ligne de commande.
PORT=$1; DB=$2; shift 2
cd "$(dirname "$0")/.." || exit 1   # dossier backend/
if [ -z "$KEEPDB" ]; then
  su postgres -c "psql -qc 'DROP DATABASE IF EXISTS $DB'" >/dev/null 2>&1
  su postgres -c "createdb -O bacprep $DB"
fi
export ENV=dev AUTH_MODE=mock DEMO_MODE=true STORAGE_BACKEND=local DB_SSLMODE=disable
export DATABASE_URL=postgresql://bacprep:bacprep@127.0.0.1:5432/$DB
export FILE_URL_SECRET=eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee ADMIN_TOKEN=e2e-admin-token ADMIN_ROOT=admin@example.com
export GROQ_API_KEY=fake GROQ_BASE_URL=http://127.0.0.1:$((PORT+1000)) LOGIN_RATE_LIMIT=0 ASSISTANT_RATE_LIMIT=0 CORS_ORIGINS=http://127.0.0.1:$PORT
export STORAGE_LOCAL_DIR=/tmp/storage-$PORT UPLOAD_DIR=/tmp/storage-$PORT
for kv in "$@"; do export "$kv"; done
python scripts_dev/fake_llm.py $((PORT+1000)) >/dev/null 2>&1 & LLM=$!
python -m uvicorn app.main:app --host 127.0.0.1 --port "$PORT" > "/tmp/e2e-server-$PORT.log" 2>&1 & SRV=$!
trap 'kill $SRV $LLM 2>/dev/null' EXIT
for _ in $(seq 1 40); do curl -sf "http://127.0.0.1:$PORT/api/health/deep" >/dev/null && break; sleep 1; done
python "scripts_dev/${SCRIPT:-e2e_playwright.py}" "http://127.0.0.1:$PORT"
