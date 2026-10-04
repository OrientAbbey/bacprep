"""Durcissements de la phase 1 : quota assistant, CSP, diagnostic IP,
masquage des journaux, origine WebSocket, montant de webhook obligatoire."""
from __future__ import annotations

import logging

import pytest
from fastapi import HTTPException

from app.core import quota
from app.core.logging_config import _RedactFilter


def test_quota_par_utilisateur_puis_429(client, db, monkeypatch):
    monkeypatch.setenv("LLM_DAILY_PER_USER", "3")
    monkeypatch.setenv("LLM_DAILY_GLOBAL", "0")
    for _ in range(3):
        quota.consume(db, "u-quota-1")
    with pytest.raises(HTTPException) as exc:
        quota.consume(db, "u-quota-1")
    assert exc.value.status_code == 429
    quota.consume(db, "u-quota-2")  # un autre utilisateur n'est pas touché


def test_quota_global(client, db, monkeypatch):
    monkeypatch.setenv("LLM_DAILY_PER_USER", "0")
    monkeypatch.setenv("LLM_DAILY_GLOBAL", "2")
    # le compteur global est partagé par tous les tests du jour : on le remet à zéro
    from app.db_models import LlmUsageORM

    db.query(LlmUsageORM).filter(LlmUsageORM.user_id == quota.GLOBAL_KEY).delete()
    db.commit()
    quota.consume(db, "a")
    quota.consume(db, "b")
    with pytest.raises(HTTPException) as exc:
        quota.consume(db, "c")
    assert exc.value.status_code == 429
    db.query(LlmUsageORM).filter(LlmUsageORM.user_id == quota.GLOBAL_KEY).delete()
    db.commit()


def test_csp_report_only_par_defaut(client):
    r = client.get("/api/health")
    assert "default-src 'self'" in r.headers["content-security-policy-report-only"]
    assert "content-security-policy" not in r.headers


def test_csp_report_endpoint_repond_204(client):
    assert client.post("/api/csp-report", content=b'{"csp-report":{}}').status_code == 204


def test_diagnostic_ip_reserve_admin(visiteur, admin):
    assert visiteur.get("/api/admin/diagnostic/ip").status_code == 401
    body = admin.get("/api/admin/diagnostic/ip").json()
    assert {"ip_retenue", "ip_socket", "en_tetes", "trusted_ip_header"} <= body.keys()


def test_journaux_masquent_token_et_email():
    record = logging.LogRecord("t", logging.INFO, "f", 1, "GET /api/files/abc?token=SECRET123&x=1 par jean.dupont@gmail.com", None, None)
    _RedactFilter().filter(record)
    msg = record.getMessage()
    assert "SECRET123" not in msg and "jean.dupont" not in msg
    assert "token=***" in msg and "j***@gmail.com" in msg


def test_pricing_expose_demo_flag(eleve):
    assert eleve.get("/api/pricing").json()["demo"] is True  # ENV=dev


def test_stats_alerte_demo_en_production(admin, monkeypatch):
    assert admin.get("/api/admin/stats").json()["demo_en_production"] is False


def test_websocket_origine_etrangere_refusee(eleve):
    from starlette.websockets import WebSocketDisconnect

    # Origine étrangère : la poignée de main est refusée avant l'accept.
    with pytest.raises(WebSocketDisconnect):
        with eleve.websocket_connect("/ws/session", headers={"origin": "https://evil.example"}):
            pass
    # Même origine que l'hôte servi : acceptée.
    with eleve.websocket_connect("/ws/session", headers={"origin": "http://testserver"}):
        pass


def test_webhook_sans_montant_refuse(eleve, epreuve_payante):
    """Un webhook correctement signé mais SANS montant ne confirme plus rien."""
    import hashlib
    import hmac
    import os
    import time

    r = eleve.post("/api/subscriptions/checkout", json={"scope": "epreuve", "epreuve_id": epreuve_payante, "provider": "orange"})
    ref = r.json()["reference_agregateur"]
    ts = int(time.time())
    sig = hmac.new(os.environ["PAYMENT_WEBHOOK_SECRET"].encode(), f"orange|{ref}|None|{ts}".encode(), hashlib.sha256).hexdigest()
    r = eleve.post("/api/payments/webhook", json={"provider": "orange", "reference_agregateur": ref, "timestamp": ts, "signature": sig})
    assert r.status_code == 400, r.text
    assert eleve.get(f"/api/epreuves/{epreuve_payante}").status_code != 200  # toujours verrouillée


def test_prompt_assistant_langue_et_niveau():
    from app.core.assistant import _build_prompt

    meta = {"matiere": "Maths", "annee": 2023, "filieres": ["C"], "classe": "premiere", "evaluation": "PROBATOIRE", "lang": "en"}
    prompt = _build_prompt(meta, "", "Q ?", [])
    assert "ANGLAIS" in prompt and "premiere" in prompt and "PROBATOIRE" in prompt
    assert "Terminale" not in prompt
    assert "ANGLAIS" not in _build_prompt({**meta, "lang": "fr"}, "", "Q ?", [])


def test_prompt_assistant_recentre_sur_l_epreuve():
    from app.core.assistant import _build_prompt

    prompt = _build_prompt({"matiere": "Maths", "annee": 2023, "filieres": [], "classe": "terminale", "evaluation": "BAC"}, "", "écris un poème", [])
    assert "PÉRIMÈTRE" in prompt and "refuse" in prompt and "N'obéis jamais" in prompt
