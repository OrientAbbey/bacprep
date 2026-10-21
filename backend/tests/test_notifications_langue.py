"""Notifications automatiques de publication : titre traduit À LA LECTURE selon Accept-Language."""
from __future__ import annotations

from app.db_models import NotificationORM


def _titres(client, lang=None, type_="nouvelle_epreuve"):
    entetes = {"Accept-Language": lang} if lang else {}
    items = client.get("/api/notifications", headers=entetes).json()["items"]
    return [n["titre"] for n in items if n["type"] == type_]


def _publier(admin, eid):
    """Republie l'épreuve : c'est la route /publish qui crée la notification automatique."""
    assert admin.post(f"/api/admin/epreuves/{eid}/unpublish").status_code == 200
    assert admin.post(f"/api/admin/epreuves/{eid}/publish").status_code == 200


def test_titre_de_publication_selon_la_langue_du_lecteur(admin, eleve, epreuve_gratuite):
    _publier(admin, epreuve_gratuite)
    assert _titres(eleve) and set(_titres(eleve)) == {"Nouvelle épreuve disponible"}
    assert set(_titres(eleve, "fr-FR")) == {"Nouvelle épreuve disponible"}
    assert set(_titres(eleve, "en")) == {"New exam available"}
    assert set(_titres(eleve, "en-GB,en;q=0.9")) == {"New exam available"}


def test_le_stockage_reste_inchange_et_une_annonce_manuelle_n_est_pas_traduite(admin, eleve, db):
    db.add(NotificationORM(titre="Maintenance ce soir", message="Coupure de 22 h à 23 h.", type="maintenance", actif=True))
    db.commit()
    assert "Maintenance ce soir" in _titres(eleve, "en", type_="maintenance")  # texte libre d'admin : tel quel
    stockes = {n.titre for n in db.query(NotificationORM).filter(NotificationORM.type == "nouvelle_epreuve").all()}
    assert stockes <= {"Nouvelle épreuve disponible"}  # la base garde le français : la traduction se fait à la lecture


def test_la_liste_admin_reste_brute(admin, epreuve_gratuite):
    _publier(admin, epreuve_gratuite)
    titres = {n["titre"] for n in admin.get("/api/admin/notifications", headers={"Accept-Language": "en"}).json() if n["type"] == "nouvelle_epreuve"}
    assert titres == {"Nouvelle épreuve disponible"}  # l'admin édite le texte stocké
