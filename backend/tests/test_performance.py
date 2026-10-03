"""Optimisations de la phase 4 : cache Markdown, écritures limitées,
recherche échappée, sonde de santé profonde."""
from __future__ import annotations

from datetime import timedelta


def test_health_deep(client):
    r = client.get("/api/health/deep")
    assert r.status_code == 200 and r.json() == {"status": "ok"}


def test_markdown_lu_une_seule_fois_depuis_le_stockage(client, db, epreuve_gratuite, monkeypatch):
    from app.core import epreuve_files as ef
    from app.db_models import EpreuveFileORM

    doc = db.query(EpreuveFileORM).filter(EpreuveFileORM.epreuve_id == epreuve_gratuite, EpreuveFileORM.cible == "sujet").first()
    if not doc.checksum_sha256:  # les documents importés ont un checksum ; on le garantit ici
        doc.checksum_sha256 = "c" * 64
        db.commit()
    ef._DOC_CACHE.clear()
    appels = []
    vrai = ef.get_storage().get_bytes
    monkeypatch.setattr(ef.get_storage(), "get_bytes", lambda k: (appels.append(k), vrai(k))[1], raising=False)
    premier = ef.read_document_content(db, epreuve_gratuite, "sujet")
    second = ef.read_document_content(db, epreuve_gratuite, "sujet")
    assert premier == second != ""
    assert len(appels) == 1  # le second appel vient du cache


def test_cache_markdown_borne_et_lru():
    from app.core import epreuve_files as ef

    ef._DOC_CACHE.clear()
    ef._doc_cache_chars = 0
    ef._cache_put(("a", "1"), "x" * 10)
    ef._cache_put(("b", "1"), "y" * 10)
    assert ef._cache_get(("a", "1")) == "x" * 10  # a devient le plus récent
    ef._cache_put(("gros", "1"), "z" * (ef._DOC_CACHE_MAX_CHARS // 4 + 1))
    assert ef._cache_get(("gros", "1")) is None  # trop gros : jamais mis en cache
    ef._DOC_CACHE.clear()
    ef._doc_cache_chars = 0


def test_me_n_ecrit_pas_a_chaque_appel(eleve, db):
    from app.db_models import UserORM

    eleve.get("/api/auth/me")
    avant = db.query(UserORM).filter(UserORM.email == "eleve@test.cm").one().derniere_connexion
    eleve.get("/api/auth/me")
    db.expire_all()
    apres = db.query(UserORM).filter(UserORM.email == "eleve@test.cm").one().derniere_connexion
    assert avant == apres  # moins d'une heure : aucune réécriture


def test_consultation_limitee_a_une_ecriture_par_minute(eleve, db, epreuve_gratuite):
    from app.db_models import ConsultationORM

    eleve.get(f"/api/epreuves/{epreuve_gratuite}")
    c = db.query(ConsultationORM).filter(ConsultationORM.epreuve_id == epreuve_gratuite).one()
    t1 = c.consulted_at
    eleve.get(f"/api/epreuves/{epreuve_gratuite}")
    db.expire_all()
    assert db.query(ConsultationORM).filter(ConsultationORM.epreuve_id == epreuve_gratuite).one().consulted_at == t1
    c = db.query(ConsultationORM).filter(ConsultationORM.epreuve_id == epreuve_gratuite).one()
    c.consulted_at = t1 - timedelta(minutes=5)
    db.commit()
    eleve.get(f"/api/epreuves/{epreuve_gratuite}")
    db.expire_all()
    assert db.query(ConsultationORM).filter(ConsultationORM.epreuve_id == epreuve_gratuite).one().consulted_at > t1 - timedelta(minutes=1)


def test_recherche_jokers_echappes(eleve, epreuve_gratuite):
    # « % » et « _ » ne sont plus des jokers : ils ne ramènent pas tout le catalogue.
    assert eleve.get("/api/epreuves?q=%25").json() == []
    assert eleve.get("/api/epreuves?q=_").json() == []
    assert eleve.get("/api/epreuves?q=" + "a" * 500).status_code == 200  # longueur bornée
