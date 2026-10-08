#!/bin/bash
# Lance le serveur sur une base PostgreSQL VIDE puis le scénario Playwright.
# Prérequis : PostgreSQL accessible, frontend/dist construit, `pip install playwright`
# + `playwright install chromium`. Variable : E2E_DATABASE_URL (défaut ci-dessous).
set -e
cd "$(dirname "$0")/.."
export E2E_DATABASE_URL="${E2E_DATABASE_URL:-postgresql://bacprep:bacprep@127.0.0.1:5432/bacprep_e2e}"
export ENV=dev AUTH_MODE=mock DEMO_MODE=true STORAGE_BACKEND=local DATABASE_URL="$E2E_DATABASE_URL"
# PostgreSQL local/CI sans SSL (l'application impose sslmode=require par défaut)
export DB_SSLMODE="${DB_SSLMODE:-disable}"
export FILE_URL_SECRET=eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee ADMIN_TOKEN=e2e-admin-token ADMIN_ROOT=admin@example.com
# Faux LLM compatible OpenAI : tests de l'assistant sans clé réelle
export GROQ_API_KEY=fake GROQ_BASE_URL=http://127.0.0.1:9100
export LOGIN_RATE_LIMIT=0 ASSISTANT_RATE_LIMIT=0 CORS_ORIGINS=http://127.0.0.1:8000
python scripts_dev/fake_llm.py 9100 &
LLM=$!
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 > /tmp/e2e-server.log 2>&1 &
SRV=$!
trap 'kill $SRV $LLM 2>/dev/null' EXIT
for _ in $(seq 1 40); do curl -sf http://127.0.0.1:8000/api/health/deep >/dev/null && break; sleep 1; done
python scripts_dev/e2e_playwright.py http://127.0.0.1:8000
