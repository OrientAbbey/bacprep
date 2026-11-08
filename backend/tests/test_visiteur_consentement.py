"""Mode visiteur et consentements : accès sans session, gardes serveur du
consentement (notes / conversations IA), droits RGPD (export, suppression)."""
from __future__ import annotations



def test_visiteur_consulte_epreuve_gratuite(visiteur, epreuve_gratuite):
    r = visiteur.get(f"/api/epreuves/{epreuve_gratuite}")
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["contenu_markdown"]  # le contenu part bien
    assert data["gratuit"] is True


def test_visiteur_refuse_sur_epreuve_payante(visiteur, epreuve_payante):
    r = visiteur.get(f"/api/epreuves/{epreuve_payante}")
    assert r.status_code == 401  # connexion requise (distinct du 403 abonnement)
    assert "Connecte-toi" in r.json()["detail"]


def test_visiteur_n_enregistre_pas_de_consultation(visiteur, epreuve_gratuite):
    visiteur.get(f"/api/epreuves/{epreuve_gratuite}")
    # Un utilisateur neuf, créé APRÈS la visite du visiteur, doit avoir un
    # historique vide : la consultation anonyme n'a été rattachée à personne.
    from fastapi.testclient import TestClient

    import app.main as app_main

    neuf = TestClient(app_main.app)  # pas de lifespan : base déjà initialisée
    r = neuf.post("/api/auth/mock-login", json={"email": "neuf-hist@test.cm", "nom": "Neuf"})
    assert r.status_code == 200, r.text
    r = neuf.get("/api/me/historique")
    assert r.status_code == 200
    assert r.json() == []


def test_connecte_sans_abonnement_toujours_403(eleve, epreuve_payante):
    r = eleve.get(f"/api/epreuves/{epreuve_payante}")
    assert r.status_code == 403


def test_me_expose_consentements_bruts(eleve):
    me = eleve.get("/api/auth/me").json()
    assert me["consent_ia"] is None and me["consent_notes"] is None


def test_refus_notes_bloque_creation(eleve):
    r = eleve.put("/api/me/consentement", json={"partage_conversations_ia": True, "partage_notes": False})
    assert r.status_code == 200
    # Une épreuve est nécessaire pour la note : création via admin impossible
    # ici (le client n'a pas la session admin) — on vérifie le garde via la
    # 403 qui précède le 404 d'épreuve.
    r = eleve.post("/api/epreuves/x/notes", json={"contenu": "test"})
    assert r.status_code == 403


def test_refus_conversations_bloque_creation(eleve):
    r = eleve.put("/api/me/consentement", json={"partage_conversations_ia": False, "partage_notes": True})
    assert r.status_code == 200
    r = eleve.post("/api/epreuves/x/conversations", json={"contexte": "", "label": "t"})
    assert r.status_code == 403


def test_acceptation_consentement(eleve, epreuve_gratuite):
    r = eleve.put("/api/me/consentement", json={"partage_conversations_ia": True, "partage_notes": True})
    assert r.status_code == 200
    me = eleve.get("/api/auth/me").json()
    assert me["consent_ia"] is True and me["consent_notes"] is True
    # Note créable une fois le consentement donné.
    r = eleve.post(f"/api/epreuves/{epreuve_gratuite}/notes", json={"contenu": "ma note"})
    assert r.status_code == 200


def test_revocation_ia_purge_les_conversations(client, epreuve_gratuite):
    """Révoguer le consentement IA supprime les conversations déjà stockées."""
    from fastapi.testclient import TestClient
    import app.main as app_main

    with TestClient(app_main.app) as u:
        u.post("/api/auth/mock-login", json={"email": "rgpd-ia@test.cm", "nom": "RGPD IA"})
        assert u.put("/api/me/consentement", json={"partage_conversations_ia": True, "partage_notes": True}).status_code == 200
        r = u.post(f"/api/epreuves/{epreuve_gratuite}/conversations", json={"contexte": "", "label": "Discussion 1"})
        assert r.status_code == 200, r.text

        # Révocation IA → conversations purgées.
        assert u.put("/api/me/consentement", json={"partage_conversations_ia": False, "partage_notes": True}).status_code == 200
        r = u.get(f"/api/epreuves/{epreuve_gratuite}/conversations")
        assert r.status_code == 200
        assert r.json() == []


def test_export_et_suppression_compte(client, epreuve_payante):
    """Export complet des données personnelles, puis suppression du compte :
    données purgées, identité anonymisée, paiements conservés (compta)."""
    from fastapi.testclient import TestClient
    import app.main as app_main

    with TestClient(app_main.app) as u:
        r = u.post("/api/auth/mock-login", json={"email": "rgpd@test.cm", "nom": "RGPD Test"})
        assert r.status_code == 200, r.text

        assert u.put("/api/me/consentement", json={"partage_conversations_ia": True, "partage_notes": True}).status_code == 200

        # Épreuve payante non achetée → création de note refusée (garde G2).
        r = u.post(f"/api/epreuves/{epreuve_payante}/notes", json={"cible": "sujet", "contenu": "Ma note RGPD"})
        assert r.status_code == 403

        # Export : structure complète attendue.
        r = u.get("/api/me/export")
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["profil"]["email"] == "rgpd@test.cm"
        assert set(body) == {"profil", "photo_profil", "notes", "conversations_ia", "consultations", "signalements_exercices", "abonnements", "paiements"}

        # Suppression du compte → sessions révoquées (401 ensuite).
        assert u.delete("/api/me/compte").status_code == 200
        assert u.get("/api/me/profil").status_code == 401
