"""Formules d'abonnement : seed, CRUD admin, checkout par formule,
durée/prix copiés, archivage, localisation."""
from __future__ import annotations

from datetime import timedelta


def _plan(admin, **kw):
    base = {"scope": "epreuve", "nom_fr": "Pass test", "nom_en": "Test pass", "prix": 123, "duree_jours": 30}
    r = admin.post("/api/admin/plans", json={**base, **kw})
    assert r.status_code == 201, r.text
    return r.json()


def test_seed_cinq_formules_par_defaut(client):
    plans = client.get("/api/pricing").json()["plans"]
    assert {p["scope"] for p in plans} >= {"epreuve", "matiere_annee", "matiere", "annee", "filiere"}
    assert next(p for p in plans if p["nom"] == "Épreuve précise")["prix"] == 400


def test_admin_plans_exige_session_admin(visiteur, eleve):
    assert visiteur.get("/api/admin/plans").status_code == 401
    assert eleve.post("/api/admin/plans", json={}).status_code == 401


def test_crud_formule(admin):
    p = _plan(admin)
    assert p["nb_abonnements"] == 0
    r = admin.put(f"/api/admin/plans/{p['id']}", json={"prix": 999, "actif": False})
    assert r.json()["prix"] == 999 and r.json()["actif"] is False
    assert p["id"] not in [x["id"] for x in admin.get("/api/pricing").json()["plans"]]  # inactive : invisible
    assert p["id"] in [x["id"] for x in admin.get("/api/admin/plans").json()]  # mais listée en admin
    assert admin.delete(f"/api/admin/plans/{p['id']}").json() == {"deleted": True, "archived": False}
    assert admin.delete(f"/api/admin/plans/{p['id']}").status_code == 404


def test_validation_formule(admin):
    base = {"scope": "epreuve", "nom_fr": "X", "prix": 100}
    assert admin.post("/api/admin/plans", json={**base, "scope": "nimporte"}).status_code == 422
    assert admin.post("/api/admin/plans", json={**base, "prix": 0}).status_code == 422
    assert admin.post("/api/admin/plans", json={**base, "duree_jours": 0}).status_code == 422
    assert admin.post("/api/admin/plans", json={**base, "nom_fr": ""}).status_code == 422


def test_pricing_localise_et_repli_francais(admin, client):
    p = _plan(admin, nom_en="", description_en="")  # pas de traduction anglaise
    liste = client.get("/api/pricing", headers={"Accept-Language": "en"}).json()["plans"]
    assert next(x for x in liste if x["id"] == p["id"])["nom"] == "Pass test"  # repli FR
    en = next(x for x in liste if x["nom"] == "Single exam")
    assert en["scope"] == "epreuve"
    admin.delete(f"/api/admin/plans/{p['id']}")


def test_checkout_par_formule_copie_prix_et_duree(eleve, admin, epreuve_payante):
    p = _plan(admin, prix=555, duree_jours=10)
    r = eleve.post("/api/subscriptions/checkout", json={"plan_id": p["id"], "epreuve_id": epreuve_payante})
    assert r.status_code == 200, r.text
    assert r.json()["montant"] == 555
    # Modifier la formule ensuite ne change pas le paiement déjà créé.
    admin.put(f"/api/admin/plans/{p['id']}", json={"prix": 9999})
    sub = next(s for s in eleve.get("/api/subscriptions/mine").json() if s["epreuve_id"] == epreuve_payante)
    assert sub["statut"] == "annulee"  # pas encore payé


def test_validite_demarre_au_paiement_et_suit_la_formule(eleve, admin, epreuve_payante, db):
    from app.db_models import SubscriptionORM

    p = _plan(admin, duree_jours=10)
    r = eleve.post("/api/subscriptions/checkout", json={"plan_id": p["id"], "epreuve_id": epreuve_payante}).json()
    sub = db.query(SubscriptionORM).filter(SubscriptionORM.id == r["subscription_id"]).one()
    assert sub.plan_id == p["id"] and sub.end_date - sub.start_date == timedelta(days=10)
    # Checkout ancien de 5 jours : la validité doit courir depuis le paiement.
    sub.start_date -= timedelta(days=5)
    sub.end_date -= timedelta(days=5)
    db.commit()
    assert eleve.post("/api/payments/simulate-webhook", json={"reference_agregateur": r["reference_agregateur"]}).status_code == 200
    db.expire_all()
    sub = db.query(SubscriptionORM).filter(SubscriptionORM.id == r["subscription_id"]).one()
    assert sub.statut == "active" and sub.end_date - sub.start_date == timedelta(days=10)
    assert (sub.end_date - sub.start_date) == timedelta(days=10) and sub.end_date > sub.start_date + timedelta(days=9)


def test_formule_inactive_ou_inconnue_refusee(eleve, admin, epreuve_payante):
    p = _plan(admin, actif=False)
    r = eleve.post("/api/subscriptions/checkout", json={"plan_id": p["id"], "epreuve_id": epreuve_payante})
    assert r.status_code == 400
    assert eleve.post("/api/subscriptions/checkout", json={"plan_id": "zzz", "epreuve_id": epreuve_payante}).status_code == 400
    assert eleve.post("/api/subscriptions/checkout", json={"epreuve_id": epreuve_payante}).status_code == 400  # ni plan ni scope


def test_suppression_archive_si_deja_achetee(eleve, admin, epreuve_payante):
    p = _plan(admin)
    eleve.post("/api/subscriptions/checkout", json={"plan_id": p["id"], "epreuve_id": epreuve_payante})
    assert admin.get("/api/admin/plans").json()
    assert next(x for x in admin.get("/api/admin/plans").json() if x["id"] == p["id"])["nb_abonnements"] == 1
    assert admin.delete(f"/api/admin/plans/{p['id']}").json() == {"deleted": False, "archived": True}
    assert next(x for x in admin.get("/api/admin/plans").json() if x["id"] == p["id"])["actif"] is False
