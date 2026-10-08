"""Listes du back-office : filtres et pagination (notifications, signalements, journal)."""
from __future__ import annotations


def _notif(admin, titre, type_="information", actif=True, message="Détail"):
    r = admin.post("/api/admin/notifications", json={"titre": titre, "message": message, "type": type_, "actif": actif, "epreuve_id": None})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _titres(r):
    assert r.status_code == 200, r.text
    return [n["titre"] for n in r.json()]


def test_notifications_filtres(admin):
    _notif(admin, "Alpha maintenance", "maintenance", message="Coupure prévue")
    _notif(admin, "Beta info", "information", message="Nouveauté")
    _notif(admin, "Gamma inactive", "information", actif=False)
    assert _titres(admin.get("/api/admin/notifications?q=alpha")) == ["Alpha maintenance"]
    assert _titres(admin.get("/api/admin/notifications?q=coupure")) == ["Alpha maintenance"]  # cherche aussi dans le message
    assert "Alpha maintenance" in _titres(admin.get("/api/admin/notifications?type=maintenance"))
    assert "Beta info" not in _titres(admin.get("/api/admin/notifications?type=maintenance"))
    inactives = _titres(admin.get("/api/admin/notifications?actif=false"))
    assert "Gamma inactive" in inactives and "Beta info" not in inactives
    actives = _titres(admin.get("/api/admin/notifications?actif=true"))
    assert "Beta info" in actives and "Gamma inactive" not in actives


def test_notifications_jokers_echappes_et_pagination(admin):
    for i in range(5):
        _notif(admin, f"Pagination {i}")
    assert admin.get("/api/admin/notifications?q=%25").json() == []  # « % » n'est pas un joker
    tout = _titres(admin.get("/api/admin/notifications?q=Pagination&limit=200"))
    page1 = _titres(admin.get("/api/admin/notifications?q=Pagination&limit=2&offset=0"))
    page2 = _titres(admin.get("/api/admin/notifications?q=Pagination&limit=2&offset=2"))
    assert len(tout) == 5 and page1 + page2 == tout[:4] and not set(page1) & set(page2)
    assert admin.get("/api/admin/notifications?limit=1").json().__len__() == 1


def test_signalements_filtres_et_pagination(admin, eleve, epreuve_gratuite):
    for motif, msg in (("image_cassee", "figure absente"), ("autre", "faute de frappe")):
        r = eleve.post(f"/api/epreuves/{epreuve_gratuite}/signalements", json={"motif": motif, "message": msg})
        assert r.status_code in (200, 201), r.text
    assert len(admin.get("/api/admin/signalements?q=figure").json()) == 1
    assert admin.get("/api/admin/signalements?q=faute").json()[0]["motif"] == "autre"
    assert admin.get("/api/admin/signalements?q=Mathématiques").json()  # recherche par matière de l'épreuve
    assert admin.get("/api/admin/signalements?q=eleve@test.cm").json()  # ... et par e-mail de l'auteur
    assert admin.get("/api/admin/signalements?q=introuvable-xyz").json() == []
    assert admin.get("/api/admin/signalements?q=%25").json() == []
    assert len(admin.get("/api/admin/signalements?limit=1").json()) == 1
    assert len(admin.get("/api/admin/signalements?limit=1&offset=1").json()) == 1
    assert admin.get("/api/admin/signalements?limit=1&offset=50").json() == []
    sid = admin.get("/api/admin/signalements?q=figure").json()[0]["id"]
    admin.post(f"/api/admin/signalements/{sid}/resoudre")
    assert all(s["statut"] == "ouvert" for s in admin.get("/api/admin/signalements?statut=ouvert").json())
    assert any(s["id"] == sid for s in admin.get("/api/admin/signalements?statut=resolu").json())


def test_journal_filtres_et_pagination(admin):
    _notif(admin, "Evenement journal unique")  # génère une entrée d'audit identifiable
    assert admin.get("/api/admin/events?q=notification").json(), "recherche par action"
    assert admin.get("/api/admin/events?q=admin@example.com").json(), "recherche par auteur"
    assert admin.get("/api/admin/events?q=zzz-aucun-evenement").json() == []
    assert admin.get("/api/admin/events?q=%25").json() == []
    recents = admin.get("/api/admin/events?jours=1").json()
    assert recents and len(admin.get("/api/admin/events?jours=1&limit=1").json()) == 1
    assert len(admin.get("/api/admin/events?limit=1&offset=1").json()) <= 1
    p1 = [e["id"] for e in admin.get("/api/admin/events?limit=2&offset=0").json()]
    p2 = [e["id"] for e in admin.get("/api/admin/events?limit=2&offset=2").json()]
    assert not set(p1) & set(p2)
