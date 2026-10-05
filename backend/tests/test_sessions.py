"""Sessions : fenêtre d'inactivité et durée absolue de la session admin, jeton haché,
heartbeat, TTL glissant des sessions élèves."""
from __future__ import annotations

from datetime import timedelta


def test_fenetre_inactivite_admin_parametrable(monkeypatch):
    from app.core import admin_session

    monkeypatch.delenv("ADMIN_SESSION_TIMEOUT_MINUTES", raising=False)
    assert admin_session.session_timeout() == timedelta(minutes=3)  # défaut
    monkeypatch.setenv("ADMIN_SESSION_TIMEOUT_MINUTES", "7")
    assert admin_session.session_timeout() == timedelta(minutes=7)


def test_duree_absolue_admin_parametrable(monkeypatch):
    """La borne absolue (ADMIN_SESSION_MAX_MINUTES) est distincte de la
    fenêtre d'inactivité et borne le temps de vie même d'une session
    activement rafraîchie."""
    from app.core import admin_session

    monkeypatch.delenv("ADMIN_SESSION_MAX_MINUTES", raising=False)
    assert admin_session.session_max_duration() == timedelta(minutes=480)  # 8 h
    monkeypatch.setenv("ADMIN_SESSION_MAX_MINUTES", "30")
    assert admin_session.session_max_duration() == timedelta(minutes=30)
    # Une valeur absurde est ramenée au plancher plutôt que d'ouvrir une
    # session qui expire immédiatement (division par zéro, 401 en boucle).
    monkeypatch.setenv("ADMIN_SESSION_MAX_MINUTES", "0")
    assert admin_session.session_max_duration() == timedelta(minutes=1)
    monkeypatch.setenv("ADMIN_SESSION_MAX_MINUTES", "n'importe-quoi")
    assert admin_session.session_max_duration() == timedelta(minutes=480)


def test_jeton_admin_hache_en_base(admin):
    """La base ne doit conserver que l'empreinte du jeton : une fuite de la
    table `admin_lock` ne permet pas de rejouer la session. Le cookie, lui,
    porte le jeton brut."""
    from app.core import admin_session
    from app.db import SessionLocal
    from app.db_models import AdminLockORM

    cookie_brut = admin.cookies.get("admin_session")
    assert cookie_brut, "le login doit poser un cookie admin_session"

    with SessionLocal() as db:
        lock = db.query(AdminLockORM).filter(AdminLockORM.id == admin_session.LOCK_ID).one()
        stocke = lock.token

    assert stocke != cookie_brut, "le jeton brut ne doit jamais être stocké"
    assert stocke == admin_session.hash_token(cookie_brut)
    # SHA-256 déterministe : vérifie bien que c'est l'empreinte du cookie.
    assert len(stocke) == 64
    # Et le cookie brut reste le seul moyen de s'authentifier.
    assert admin.get("/api/admin/stats").status_code == 200


def test_duree_absolue_admin_independante_de_l_activite(admin):
    """Une session dont `last_activity` vient d'être rafraîchit doit malgré
    tout expirer si `since` dépasse la durée absolue : c'est ce qui empêche
    un jeton volé de survivre indéfiniment grâce aux heartbeats."""
    from app.core import admin_session
    from app.db import SessionLocal, utc_now
    from app.db_models import AdminLockORM

    def _depuis_inception(delta):
        with SessionLocal() as db:
            lock = db.query(AdminLockORM).filter(AdminLockORM.id == admin_session.LOCK_ID).one()
            lock.since = utc_now() - delta
            lock.last_activity = utc_now()  # activité fraîche : seule la borne absolue joue
            db.commit()

    # Session ouverte il y a 9 h (> 8 h) mais active à l'instant → 401.
    _depuis_inception(timedelta(hours=9))
    r = admin.get("/api/admin/stats")
    assert r.status_code == 401

    # Re-login, ouverte il y a 1 h et active → 200.
    admin.post("/api/admin/login", json={"token": "test-admin-token"})
    _depuis_inception(timedelta(hours=1))
    assert admin.get("/api/admin/stats").status_code == 200


def test_heartbeat_renouvelle_le_cookie_brut(admin):
    """Le heartbeat rallonge le cookie httpOnly : il doit le réécrire avec le
    MÊME jeton brut (lu dans la requête), pas avec l'empreinte stockée en
    base — sinon le cookie deviendrait inauthentifiable au 2e battement."""
    avant = admin.cookies.get("admin_session")
    r = admin.post("/api/admin/heartbeat")
    assert r.status_code == 200
    assert admin.cookies.get("admin_session") == avant
    # Le cookie réémis reste valide sur les routes admin.
    assert admin.get("/api/admin/stats").status_code == 200
    # Deux heartbeats d'affilée ne cassent rien.
    assert admin.post("/api/admin/heartbeat").status_code == 200
    assert admin.get("/api/admin/stats").status_code == 200


def test_heartbeat_admin_rafraichit_le_verrou(admin):
    # Le battement de cœur maintient la session tant que la console est
    # ouverte : 200 avec le délai configuré, 401 avec un mauvais jeton.
    r = admin.post("/api/admin/heartbeat")
    assert r.status_code == 200 and r.json()["ok"] is True
    assert "timeout_minutes" in r.json()
    r = admin.post("/api/admin/heartbeat", headers={"X-Admin-Session": "jeton-invalide"})
    assert r.status_code == 401


def test_derniere_connexion_survit_a_la_deconnexion(client, admin):
    # L'élève se connecte (horodatage posé), se déconnecte (session purgée) :
    # la table admin des utilisateurs doit TOUJOURS afficher sa dernière
    # connexion — elle ne repose pas sur la table `sessions`.
    r = client.post("/api/auth/mock-login", json={"email": "connex@test.cm", "nom": "Connex"})
    assert r.status_code == 200
    r = client.post("/api/auth/logout")
    assert r.status_code == 200

    rows = admin.get("/api/admin/utilisateurs").json()
    u = next(r2 for r2 in rows if r2["email"] == "connex@test.cm")
    assert u["derniere_connexion"] is not None


def test_session_ttl_glissant_et_maximum(client):
    """Expiration en deux temps : 7 jours sans activité → purgée ; au-delà
    de 14 jours même AVEC activité → purgée ; session récente et active →
    conservée (et last_seen rafraîchi)."""
    from datetime import timedelta

    from app.db import SessionLocal, utc_now
    from app.db_models import SessionORM, UserORM

    assert client.post("/api/auth/mock-login", json={"email": "ttl@test.cm", "nom": "TTL"}).status_code == 200

    def _forcer(user_email, issued_minus, last_seen_minus):
        # Manipule directement la ligne de session pour simuler le temps.
        with SessionLocal() as db:
            uid = db.query(UserORM).filter(UserORM.email == user_email).one().id
            s = db.query(SessionORM).filter(SessionORM.user_id == uid).one()
            s.issued_at = utc_now() - issued_minus
            s.last_seen = utc_now() - last_seen_minus
            db.commit()

    def _etat():
        with SessionLocal() as db:
            uid = db.query(UserORM).filter(UserORM.email == "ttl@test.cm").one().id
            return db.query(SessionORM).filter(SessionORM.user_id == uid).one()

    # 1) Active et récente → conservée.
    client.get("/api/auth/me")
    assert _etat() is not None
    # 2) Inactive depuis 8 jours (> glissant 7 j) → purgée.
    s = _etat()
    _forcer("ttl@test.cm", timedelta(days=2), timedelta(days=8))
    assert client.get("/api/auth/me").status_code == 401
    # 3) Re-login, puis émise il y a 15 jours MAIS active il y a 1 h →
    #    purgée par la borne maximale (14 j).
    client.post("/api/auth/mock-login", json={"email": "ttl@test.cm", "nom": "TTL"})
    _forcer("ttl@test.cm", timedelta(days=15), timedelta(hours=1))
    assert client.get("/api/auth/me").status_code == 401
    # 4) Re-login, émise il y a 5 jours, active il y a 2 h (> granularité
    #    1 h) → conservée ET last_seen rafraîchi à maintenant.
    client.post("/api/auth/mock-login", json={"email": "ttl@test.cm", "nom": "TTL"})
    _forcer("ttl@test.cm", timedelta(days=5), timedelta(hours=2))
    assert client.get("/api/auth/me").status_code == 200
    assert utc_now() - _etat().last_seen < timedelta(minutes=5)


def test_login_admin_inclut_is_admin(eleve):
    me = eleve.get("/api/auth/me").json()
    assert me["is_admin"] is False  # eleve@test.cm n'est ni ROOT ni promu
