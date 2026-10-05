"""Console admin : utilisateurs (compteurs, bannissement, suppression), activité,
statistiques, détail d'épreuve et journal d'audit."""
from __future__ import annotations



def test_activite_enrichie_contexte(admin, epreuve_gratuite):
    # admin fixture = client élève (eleve@test.cm) + session admin.
    admin.get(f"/api/epreuves/{epreuve_gratuite}")
    items = admin.get("/api/me/activite").json()
    consult = [i for i in items if i["type"] == "consultation"]
    assert consult
    assert "terminale" in consult[0]["libelle"].lower()
    assert consult[0]["details"].startswith("Séries")


def test_stats_comptent_les_admins(admin):
    # La métrique « Utilisateurs » compte TOUS les comptes, administrateurs
    # compris (revue 2026-09-18, demande admin) — la base étant partagée
    # entre tests, on vérifie l'inclusion des admins sans figer un nombre.
    from app.core import admin_session
    from app.db import SessionLocal
    from app.db_models import UserORM

    with SessionLocal() as db:
        admins = set(admin_session.allowed_emails(db))
        total = db.query(UserORM).count()
        nb_admins = sum(1 for (email,) in db.query(UserORM.email).all() if email.lower() in admins)
    stats = admin.get("/api/admin/stats").json()
    assert total >= 1
    assert stats["utilisateurs"] == total
    assert stats["utilisateurs"] >= nb_admins


def test_table_utilisateurs_compteurs(eleve, admin, epreuve_gratuite):
    eleve.get(f"/api/epreuves/{epreuve_gratuite}")
    eleve.post(f"/api/epreuves/{epreuve_gratuite}/notes", json={"contenu": "n1"})
    rows = admin.get("/api/admin/utilisateurs").json()
    u = next(r for r in rows if r["email"] == "eleve@test.cm")
    assert u["notes"] >= 1 and u["consultations"] >= 1
    # Aucune donnée sensible exposée.
    for cle in ("password", "mot_de_passe", "code", "pin"):
        assert cle not in u


def test_bannissement_bloque_session_et_login(client, admin):
    r = client.post("/api/auth/mock-login", json={"email": "banni@test.cm", "nom": "Banni"})
    assert r.status_code == 200
    banni_id = client.get("/api/auth/me").json()["id"]

    r = admin.post(f"/api/admin/utilisateurs/{banni_id}/bannir", json={"motif": "abus"})
    assert r.status_code == 200

    # La session existante est tuée immédiatement.
    assert client.get("/api/auth/me").status_code == 401
    # Le re-login est refusé.
    r = client.post("/api/auth/mock-login", json={"email": "banni@test.cm", "nom": "Banni"})
    assert r.status_code == 403

    # Débannissement → reconnexion normale.
    assert admin.post(f"/api/admin/utilisateurs/{banni_id}/debannir").status_code == 200
    assert client.post("/api/auth/mock-login", json={"email": "banni@test.cm", "nom": "Banni"}).status_code == 200


def test_suppression_utilisateur_efface_donnees(client, admin):
    r = client.post("/api/auth/mock-login", json={"email": "supprime@test.cm", "nom": "Temp"})
    assert r.status_code == 200
    uid = client.get("/api/auth/me").json()["id"]

    assert admin.delete(f"/api/admin/utilisateurs/{uid}").status_code == 200
    emails = [u["email"] for u in admin.get("/api/admin/utilisateurs").json()]
    assert "supprime@test.cm" not in emails
    # Un re-login recrée un compte neuf (comportement attendu).
    assert client.post("/api/auth/mock-login", json={"email": "supprime@test.cm", "nom": "Temp"}).status_code == 200


def test_suppression_utilisateur_avec_paiement_confirme(visiteur, admin, epreuve_payante):
    """Régression : la suppression d'un compte ayant un abonnement PAYÉ
    échouait en `FOREIGN KEY constraint failed` — les paiements référencent
    les abonnements (payments.subscription_id → subscriptions.id), il faut
    donc purger les paiements AVANT les abonnements."""
    r = visiteur.post("/api/auth/mock-login", json={"email": "efface-fk@test.cm", "nom": "FK"})
    assert r.status_code == 200, r.text
    uid = visiteur.get("/api/auth/me").json()["id"]

    # Abonnement créé puis confirmé via le webhook de simulation → une
    # ligne PaymentORM référençant la subscription est créée.
    r = visiteur.post(
        "/api/subscriptions/checkout",
        json={"scope": "epreuve", "epreuve_id": epreuve_payante, "provider": "orange"},
    )
    assert r.status_code == 200, r.text
    ref = r.json()["reference_agregateur"]
    assert (
        visiteur.post("/api/payments/simulate-webhook", json={"reference_agregateur": ref}).status_code
        == 200
    )

    assert admin.delete(f"/api/admin/utilisateurs/{uid}").status_code == 200, "suppression du compte"
    emails = [u["email"] for u in admin.get("/api/admin/utilisateurs").json()]
    assert "efface-fk@test.cm" not in emails


def test_admin_ne_peut_pas_bannir_sa_liste_blanche(admin):
    u = admin.get("/api/auth/me").json()  # eleve@test.cm — pas admin
    # Bannir un email de la liste blanche : créons-le comme user puis tentons.
    from app.core import store
    from app.db import SessionLocal

    with SessionLocal() as db:
        admin_user = store.get_or_create_user(db, "admin@example.com", "Admin Test")
        aid = admin_user.id
    r = admin.post(f"/api/admin/utilisateurs/{aid}/bannir", json={})
    assert r.status_code == 400


def test_admin_detail_separe_images_et_documents(admin, epreuve_gratuite):
    d = admin.get(f"/api/admin/epreuves/{epreuve_gratuite}").json()
    assert d["assets"] == []  # aucune image : les .md n'y apparaissent plus
    docs = d["documents"]
    assert [x["cible"] for x in docs] == ["sujet"]
    assert docs[0]["filename"] == "sujet.md"


def test_journal_audit_trace_les_champs_modifies(admin, epreuve_gratuite):
    r = admin.put(
        f"/api/admin/epreuves/{epreuve_gratuite}",
        json={"matiere": "Mathématiques", "duree": "4h"},
    )
    assert r.status_code == 200
    events = admin.get("/api/admin/events?limit=10").json()
    upd = next(e for e in events if e["action"] == "updated" and e["epreuve_id"] == epreuve_gratuite)
    assert "duree" in upd["details"]["champs"]
    assert "matiere" not in upd["details"]["champs"]  # valeur identique → non tracée
    assert upd["epreuve_resume"]  # résumé lisible de l'épreuve
