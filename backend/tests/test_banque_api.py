"""Tests d'intégration des routes élève et de leur silence V4.10."""
from __future__ import annotations

import json
import uuid
from datetime import timedelta

from app.db import utc_now
from app.db_models import (
    AKMouvementORM,
    BanqueExerciceORM,
    BanqueGenerationORM,
    BanqueJournalORM,
    BanquePartieORM,
    ReferentielOptionORM,
    SubscriptionORM,
    UserORM,
)


def _ensure_option(db, scope: str, code: str) -> None:
    if db.query(ReferentielOptionORM).filter_by(scope=scope, code=code).first() is None:
        db.add(ReferentielOptionORM(scope=scope, code=code, position=1000))
        db.flush()


def _setup_banque(db, user, *, abonnement: bool = True):
    subject = f"API Banque Math {uuid.uuid4().hex}"
    _ensure_option(db, "matiere", subject)
    _ensure_option(db, "classe", "terminale")
    now = utc_now()
    if abonnement:
        db.add(SubscriptionORM(
            user_id=user.id, evaluation="ALL", classe="terminale", filiere="A",
            matiere=subject, annee="ALL", start_date=now, end_date=now + timedelta(days=30), statut="active",
        ))
    part_ids = []
    for i in range(8):
        part = BanquePartieORM(matiere=subject, nom=f"Partie {i}", ordre=i)
        db.add(part)
        db.flush()
        part_ids.append(part.id)
        db.add(BanqueExerciceORM(
            sujet=f"Sujet {i}", corrige=f"Corrigé {i}", partie_id=part.id,
            session=1, niveau_intrinseque="Moyen", tag_examen=True, actif=True,
            matieres_json=json.dumps([subject]), classes_json='["terminale"]', series_json='["SPECIAL:Aucune"]',
        ))
    _ensure_option(db, "evaluation", "unused")
    db.commit()
    return subject


def test_options_eleve_refletent_la_banque_active_sans_contenu(eleve, db):
    user = db.query(UserORM).filter_by(email="eleve@test.cm").one()
    subject = _setup_banque(db, user)

    response = eleve.get("/api/banque/options")

    assert response.status_code == 200, response.text
    options = response.json()
    assert subject in options["matieres"]
    assert "terminale" in options["classes"]
    assert options["series"] == []
    assert options["sequences"] == [1, 2, 3]
    assert set(options) == {"matieres", "classes", "classes_meta", "series", "sequences", "prix_ak"}
    assert options["prix_ak"] == {"Facile": 5, "Moyen": 10, "Difficile": 15}
    assert "sujet" not in response.text and "corrige" not in response.text


def test_sequence_configuree_dans_parametres_disponible_a_la_generation(eleve, db):
    user = db.query(UserORM).filter_by(email="eleve@test.cm").one()
    subject = _setup_banque(db, user)
    db.query(ReferentielOptionORM).filter_by(scope="evaluation", code="SEQUENCE 4").delete()
    db.commit()
    sequence = ReferentielOptionORM(scope="evaluation", code="SEQUENCE 4", position=1000)
    db.add(sequence)
    db.commit()
    try:
        options = eleve.get("/api/banque/options").json()
        assert options["sequences"] == [1, 2, 3, 4]
        from app.routers.banque import GenerationIn, _valider_referentiel

        payload = GenerationIn(
            matiere=subject, classe="terminale", sequence=4,
            mode="sequence", difficulte="Moyen",
        )
        assert "SEQUENCE 4" in _valider_referentiel(db, payload)[1]
        response = eleve.post("/api/banque/generer", json={
            "matiere": subject, "classe": "terminale", "sequence": 4,
            "mode": "sequence", "difficulte": "Moyen",
        })
        assert response.status_code == 200, response.text
    finally:
        db.query(ReferentielOptionORM).filter_by(scope="evaluation", code="SEQUENCE 4").delete()
        db.commit()


def test_generation_complete_et_corrige_aligne(eleve, db):
    user = db.query(UserORM).filter_by(email="eleve@test.cm").one()
    subject = _setup_banque(db, user)
    response = eleve.post("/api/banque/generer", json={
        "matiere": subject, "classe": "terminale", "sequence": 1, "mode": "sequence", "difficulte": "Moyen",
    })
    assert response.status_code == 200, response.text
    data = response.json()
    assert len(data["exercices"]) == 4
    assert set(data) == {"generation_id", "exercices", "parametres", "ak_debites"}
    assert data["ak_debites"] == 0
    correction = eleve.get(f"/api/banque/generations/{data['generation_id']}/corrige")
    assert correction.status_code == 200
    assert [x["numero"] for x in correction.json()["exercices"]] == [1, 2, 3, 4]
    assert all(x["contenu"].startswith("Corrigé") for x in correction.json()["exercices"])
    rendered = eleve.get(f"/api/banque/generations/{data['generation_id']}").json()
    assert [x["numero"] for x in rendered["exercices"]] == [1, 2, 3, 4]


def test_generation_incomplete_is_silent_and_journalisee(eleve, db):
    user = db.query(UserORM).filter_by(email="eleve@test.cm").one()
    subject = _setup_banque(db, user)
    # Pour un pool d'un exercice, la phase de composition ne peut produire qu'un résultat partiel.
    db.query(BanqueExerciceORM).filter(BanqueExerciceORM.matieres_json.contains(subject)).delete(synchronize_session=False)
    part = BanquePartieORM(matiere=subject, nom="Unique", ordre=0)
    db.add(part)
    db.flush()
    db.add(BanqueExerciceORM(
        sujet="Unique sujet", corrige="Unique corrigé", partie_id=part.id, session=1,
        niveau_intrinseque="Moyen", tag_examen=True, actif=True,
        matieres_json=json.dumps([subject]), classes_json='["terminale"]', series_json='["SPECIAL:Aucune"]',
    ))
    db.commit()
    response = eleve.post("/api/banque/generer", json={
        "matiere": subject, "classe": "terminale", "sequence": 1, "mode": "sequence", "difficulte": "Moyen",
    })
    assert response.status_code == 200, response.text
    data = response.json()
    assert len(data["exercices"]) < 4
    assert "message" not in data and "warning" not in data and "incomplete" not in data
    journal = db.query(BanqueJournalORM).filter_by(generation_id=data["generation_id"]).all()
    assert any(row.type == "INCOMPLETE_EXAM" for row in journal)
    assert any(row.type == "GENERATION" for row in journal)


def test_gating_refuse_matiere_non_abonnee(eleve, db):
    subject = "No Subscription Subject"
    _ensure_option(db, "matiere", subject)
    db.commit()
    response = eleve.post("/api/banque/generer", json={
        "matiere": subject, "classe": "terminale", "sequence": 1, "mode": "sequence", "difficulte": "Facile",
    })
    assert response.status_code == 403
    detail = response.json()["detail"]
    assert detail["code"] == "abonnement_requis"
    assert detail["prix_ak"] == 5


def _connecter_nouvel_eleve(visiteur, prefixe: str) -> dict:
    r = visiteur.post(
        "/api/auth/mock-login",
        json={"email": f"{prefixe}-{uuid.uuid4().hex}@test.cm", "nom": "Test AK"},
    )
    assert r.status_code == 200, r.text
    return r.json()


def test_generation_payante_en_ak_debite_le_bareme(visiteur, db):
    from app.core import ak as ak_module

    donnees = _connecter_nouvel_eleve(visiteur, "ak-generation")
    user = db.query(UserORM).filter_by(id=donnees["id"]).one()
    subject = _setup_banque(db, user, abonnement=False)
    ak_module.crediter_ak(db, user, 20, "ajustement_admin")
    db.expire_all()
    solde_avant = db.query(UserORM).filter_by(id=user.id).one().solde_ak

    response = visiteur.post("/api/banque/generer", json={
        "matiere": subject, "classe": "terminale", "sequence": 1,
        "mode": "sequence", "difficulte": "Moyen", "paiement_ak": True,
    })
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["ak_debites"] == 10

    db.expire_all()
    assert db.query(UserORM).filter_by(id=user.id).one().solde_ak == solde_avant - 10
    mouvement = db.query(AKMouvementORM).filter_by(
        user_id=user.id, motif="generation_epreuve"
    ).one()
    assert mouvement.montant == -10
    assert json.loads(mouvement.details_json)["generation_id"] == data["generation_id"]
    assert db.query(BanqueGenerationORM).filter_by(id=data["generation_id"]).count() == 1


def test_generation_payante_ak_refusee_si_solde_insuffisant(visiteur, db):
    donnees = _connecter_nouvel_eleve(visiteur, "ak-pauvre-generation")
    user = db.query(UserORM).filter_by(id=donnees["id"]).one()
    subject = _setup_banque(db, user, abonnement=False)
    db.expire_all()
    solde_avant = db.query(UserORM).filter_by(id=user.id).one().solde_ak
    assert solde_avant < 15

    response = visiteur.post("/api/banque/generer", json={
        "matiere": subject, "classe": "terminale", "sequence": 1,
        "mode": "sequence", "difficulte": "Difficile", "paiement_ak": True,
    })
    assert response.status_code == 402
    detail = response.json()["detail"]
    assert detail["code"] == "solde_ak_insuffisant"
    assert detail["prix_ak"] == 15
    assert detail["solde_ak"] == solde_avant

    db.expire_all()
    assert db.query(UserORM).filter_by(id=user.id).one().solde_ak == solde_avant
    assert db.query(BanqueGenerationORM).filter_by(user_id=user.id).count() == 0
    assert db.query(AKMouvementORM).filter_by(
        user_id=user.id, motif="generation_epreuve"
    ).count() == 0


def test_generation_payante_sans_exercice_ne_debite_rien(visiteur, db):
    from app.core import ak as ak_module

    donnees = _connecter_nouvel_eleve(visiteur, "ak-generation-vide")
    user = db.query(UserORM).filter_by(id=donnees["id"]).one()
    subject = f"Matière vide {uuid.uuid4().hex}"
    _ensure_option(db, "matiere", subject)
    _ensure_option(db, "classe", "terminale")
    db.commit()
    ak_module.crediter_ak(db, user, 20, "ajustement_admin")
    db.expire_all()
    solde_avant = db.query(UserORM).filter_by(id=user.id).one().solde_ak

    response = visiteur.post("/api/banque/generer", json={
        "matiere": subject, "classe": "terminale", "sequence": 1,
        "mode": "sequence", "difficulte": "Facile", "paiement_ak": True,
    })
    assert response.status_code == 200, response.text
    assert response.json()["exercices"] == []
    assert response.json()["ak_debites"] == 0

    db.expire_all()
    assert db.query(UserORM).filter_by(id=user.id).one().solde_ak == solde_avant
    assert db.query(AKMouvementORM).filter_by(
        user_id=user.id, motif="generation_epreuve"
    ).count() == 0


def test_abonne_ne_paie_pas_en_ak_meme_si_demande(eleve, db):
    user = db.query(UserORM).filter_by(email="eleve@test.cm").one()
    subject = _setup_banque(db, user)
    db.expire_all()
    solde_avant = db.query(UserORM).filter_by(id=user.id).one().solde_ak

    response = eleve.post("/api/banque/generer", json={
        "matiere": subject, "classe": "terminale", "sequence": 1,
        "mode": "sequence", "difficulte": "Moyen", "paiement_ak": True,
    })
    assert response.status_code == 200, response.text
    assert response.json()["ak_debites"] == 0

    db.expire_all()
    assert db.query(UserORM).filter_by(id=user.id).one().solde_ak == solde_avant


def test_specialite_omise_limitee_aux_series_abonnees(eleve, db):
    user = db.query(UserORM).filter_by(email="eleve@test.cm").one()
    subject = _setup_banque(db, user)
    _ensure_option(db, "serie", "C")
    part = BanquePartieORM(matiere=subject, nom="Partie série C", ordre=20)
    db.add(part)
    db.flush()
    db.add(BanqueExerciceORM(
        sujet="Contenu réservé à C", corrige="Corrigé réservé à C", partie_id=part.id,
        session=1, niveau_intrinseque="Facile", tag_examen=True, actif=True,
        matieres_json=json.dumps([subject]), classes_json='["terminale"]', series_json='["C"]',
    ))
    db.commit()

    response = eleve.post("/api/banque/generer", json={
        "matiere": subject, "classe": "terminale", "sequence": 1, "mode": "sequence", "difficulte": "Facile",
    })
    assert response.status_code == 200, response.text
    generation = eleve.get(f"/api/banque/generations/{response.json()['generation_id']}").json()
    assert all("réservé à C" not in exercise["contenu"] for exercise in generation["exercices"])

    denied = eleve.post("/api/banque/generer", json={
        "matiere": subject, "classe": "terminale", "serie": "C", "sequence": 1,
        "mode": "sequence", "difficulte": "Facile",
    })
    assert denied.status_code == 403


def test_generation_et_corrige_reserves_au_proprietaire(eleve, visiteur, db):
    user = db.query(UserORM).filter_by(email="eleve@test.cm").one()
    subject = _setup_banque(db, user)
    created = eleve.post("/api/banque/generer", json={
        "matiere": subject, "classe": "terminale", "sequence": 1, "mode": "sequence", "difficulte": "Facile",
    })
    assert created.status_code == 200, created.text
    generation_id = created.json()["generation_id"]
    assert visiteur.get(f"/api/banque/generations/{generation_id}").status_code in (401, 403)
    assert visiteur.get(f"/api/banque/generations/{generation_id}/corrige").status_code in (401, 403)
    autre = visiteur.post("/api/auth/mock-login", json={"email": "autre-banque@test.cm", "nom": "Autre"})
    assert autre.status_code == 200
    assert visiteur.get(f"/api/banque/generations/{generation_id}").status_code == 404
    assert visiteur.get(f"/api/banque/generations/{generation_id}/corrige").status_code == 404
    assert eleve.get(f"/api/banque/generations/{generation_id}/corrige").status_code == 200


def test_historique_expire_preserve_generation_la_plus_recente(eleve, db):
    user_id = uuid.uuid4().hex
    now = utc_now()
    stale_ids = []
    for day in (400, 500):
        row = BanqueGenerationORM(
            user_id=user_id,
            params_json="{}",
            exercices_json="[]",
            created_at=now - timedelta(days=day),
        )
        db.add(row)
        db.flush()
        stale_ids.append(row.id)
    latest = BanqueGenerationORM(
        user_id=user_id,
        params_json="{}",
        exercices_json="[]",
        created_at=now - timedelta(days=380),
    )
    db.add(latest)
    db.flush()
    latest_id = latest.id
    db.commit()

    # La génération la plus récente est définie par created_at, même si elle
    # a elle-même plus de 12 mois ; elle doit survivre à chaque purge.
    from app.routers.banque import _purger_historique
    _purger_historique(db, now)
    db.commit()

    remaining = {row.id for row in db.query(BanqueGenerationORM).filter_by(user_id=user_id).all()}
    assert latest_id in remaining
    assert set(stale_ids).isdisjoint(remaining)
    assert db.query(BanqueJournalORM).filter_by(type="INFO_HISTORY_PURGED", user_id=user_id).count() == 1


def test_journal_technique_purge_apres_retention(eleve, db):
    """Le journal technique (identifiant utilisateur + paramètres) est purgé au-
    delà de la durée de conservation ; les entrées récentes survivent."""
    now = utc_now()
    ancien = BanqueJournalORM(
        user_id="u-journal-ancien", generation_id="g-1", type="GENERATION",
        params_json="{}", details_json="{}", created_at=now - timedelta(days=400),
    )
    recent = BanqueJournalORM(
        user_id="u-journal-recent", generation_id="g-2", type="GENERATION",
        params_json="{}", details_json="{}", created_at=now - timedelta(days=10),
    )
    db.add_all([ancien, recent])
    db.commit()
    ancien_id, recent_id = ancien.id, recent.id

    from app.routers.banque import _purger_historique
    _purger_historique(db, now)
    db.commit()
    db.expire_all()

    assert db.get(BanqueJournalORM, ancien_id) is None
    assert db.get(BanqueJournalORM, recent_id) is not None


def test_suppression_compte_preserve_journal_technique(eleve, db):
    user = db.query(UserORM).filter_by(email="eleve@test.cm").one()
    journal = BanqueJournalORM(
        user_id=user.id, generation_id="generation-effacee", type="GENERATION",
        params_json="{}", details_json="{}",
    )
    db.add(journal)
    db.commit()
    user_id = user.id
    journal_id = journal.id

    response = eleve.delete("/api/me/compte")
    assert response.status_code == 200, response.text
    db.expire_all()
    assert db.get(UserORM, user_id) is None
    assert db.query(BanqueJournalORM).filter_by(id=journal_id).count() == 1


def _setup_classe(db, user, *, classe: str, serie: str | None = None, obligation: bool = False):
    """Banque minimaliste sur une classe fraîche, avec abonnement matière/série."""
    subject = f"API Banque Spe {uuid.uuid4().hex}"
    _ensure_option(db, "matiere", subject)
    _ensure_option(db, "classe", classe)
    if serie:
        _ensure_option(db, "serie", serie)
    now = utc_now()
    db.add(SubscriptionORM(
        user_id=user.id, evaluation="ALL", classe=classe, filiere=serie or "A",
        matiere=subject, annee="ALL", start_date=now, end_date=now + timedelta(days=30), statut="active",
    ))
    part = BanquePartieORM(matiere=subject, nom="P", ordre=0)
    db.add(part)
    db.flush()
    series = [serie, "SPECIAL:Aucune"] if serie else ["SPECIAL:Aucune"]
    db.add(BanqueExerciceORM(
        sujet="Sujet spe", corrige="Corrigé spe", partie_id=part.id, session=1,
        niveau_intrinseque="Moyen", tag_examen=True, actif=True,
        matieres_json=json.dumps([subject]), classes_json=json.dumps([classe]),
        series_json=json.dumps(series),
    ))
    db.commit()
    return subject


def test_specialite_obligatoire_serveur_et_options(eleve, admin, db):
    """La métadonnée de classe est exposée et imposée côté serveur, même sans
    passer par l'interface."""
    user = db.query(UserORM).filter_by(email="eleve@test.cm").one()
    classe = "premiere-spe"
    subject = _setup_classe(db, user, classe=classe, serie="A")
    r = admin.put(f"/api/admin/banque/classes/{classe}", json={"a_examen": True, "specialite_obligatoire": True})
    assert r.status_code == 200, r.text

    options = eleve.get("/api/banque/options").json()
    assert options["classes_meta"][classe]["specialite_obligatoire"] is True

    denied = eleve.post("/api/banque/generer", json={
        "matiere": subject, "classe": classe, "sequence": 1, "mode": "sequence", "difficulte": "Moyen",
    })
    assert denied.status_code == 422

    ok = eleve.post("/api/banque/generer", json={
        "matiere": subject, "classe": classe, "serie": "A", "sequence": 1, "mode": "sequence", "difficulte": "Moyen",
    })
    assert ok.status_code == 200, ok.text


def test_specialite_facultative_accepte_absence(eleve, db):
    """Sans obligation, l'absence de spécialité reste acceptée (comportement
    historique)."""
    user = db.query(UserORM).filter_by(email="eleve@test.cm").one()
    classe = "seconde-spe"
    subject = _setup_classe(db, user, classe=classe)
    response = eleve.post("/api/banque/generer", json={
        "matiere": subject, "classe": classe, "sequence": 1, "mode": "sequence", "difficulte": "Moyen",
    })
    assert response.status_code == 200, response.text


def test_pool_ne_charge_pas_le_contenu_des_exercices(db):
    """Régression egress (incident Supabase, décembre 2026) : le tirage ne doit
    lire que les métadonnées du pool, jamais l'énoncé ni le corrigé de toute la
    banque à chaque génération."""
    from app.domains.banque.api import _lignes_pool, _pool

    user = db.query(UserORM).filter_by(email="eleve@test.cm").one()
    subject = _setup_banque(db, user)

    lignes = _lignes_pool(db)
    assert lignes, "le pool doit contenir les exercices actifs"
    colonnes = set(lignes[0]._mapping)
    assert {"id", "partie_id", "session", "niveau_intrinseque", "tag_examen"} <= colonnes
    assert "sujet" not in colonnes
    assert "corrige" not in colonnes

    pool = _pool(db)
    assert any(subject in exercice.matieres for exercice in pool)


def test_generation_ancienne_lisible_avec_seulement_les_identifiants(eleve, db):
    """Les générations antérieures à l'instantané ne stockent que des
    identifiants : la lecture ne doit ramener que `sujet`/`corrige` des
    exercices concernés, pas l'entité complète."""
    user = db.query(UserORM).filter_by(email="eleve@test.cm").one()
    subject = _setup_banque(db, user)
    rows = (
        db.query(BanqueExerciceORM.id)
        .filter(BanqueExerciceORM.matieres_json.contains(subject))
        .order_by(BanqueExerciceORM.id)
        .limit(2)
        .all()
    )
    ids = [row.id for row in rows]
    generation = BanqueGenerationORM(
        user_id=user.id,
        params_json="{}",
        exercices_json=json.dumps(ids),
    )
    db.add(generation)
    db.commit()

    response = eleve.get(f"/api/banque/generations/{generation.id}")
    assert response.status_code == 200, response.text
    contenus = [item["contenu"] for item in response.json()["exercices"]]
    assert len(contenus) == len(ids)
    assert all(contenu.startswith("Sujet") for contenu in contenus)


def test_generation_stocke_une_empreinte_au_lieu_de_relire_l_historique(eleve, db):
    """L'unicité (4.i) s'appuie sur `signature` : relire `exercices_json` de
    tout l'historique ferait transiter le texte complet des épreuves passées à
    chaque génération."""
    from app.domains.banque.api import _history
    from app.domains.banque.generation import canonique

    user = db.query(UserORM).filter_by(email="eleve@test.cm").one()
    subject = _setup_banque(db, user)

    response = eleve.post("/api/banque/generer", json={
        "matiere": subject, "classe": "terminale", "sequence": 1, "mode": "sequence", "difficulte": "Moyen",
    })
    assert response.status_code == 200, response.text

    generation = db.get(BanqueGenerationORM, response.json()["generation_id"])
    tires = [item["id"] for item in json.loads(generation.exercices_json)]
    assert tuple(json.loads(generation.signature)) == canonique(tires)
    assert canonique(tires) in _history(db, user.id)


def test_mes_epreuves_liste_les_metadonnees_du_proprietaire(eleve, db):
    """« Mes épreuves » renvoie les épreuves de l'élève, les plus récentes
    d'abord, avec leurs paramètres de tirage — sans le contenu."""
    user = db.query(UserORM).filter_by(email="eleve@test.cm").one()
    subject = _setup_banque(db, user)
    created = eleve.post("/api/banque/generer", json={
        "matiere": subject, "classe": "terminale", "sequence": 1, "mode": "sequence", "difficulte": "Moyen",
    })
    assert created.status_code == 200, created.text
    generation_id = created.json()["generation_id"]

    # Une épreuve appartenant à quelqu'un d'autre ne doit jamais apparaître.
    autre = BanqueGenerationORM(user_id="autre-eleve", params_json="{}", exercices_json="[]")
    db.add(autre)
    db.commit()

    response = eleve.get("/api/banque/generations")

    assert response.status_code == 200, response.text
    corps = response.json()
    ids = [g["generation_id"] for g in corps["generations"]]
    assert generation_id in ids
    assert autre.id not in ids
    epreuve = next(g for g in corps["generations"] if g["generation_id"] == generation_id)
    assert epreuve["created_at"]
    assert epreuve["parametres"]["matiere"] == subject
    assert epreuve["parametres"]["classe"] == "terminale"
    assert epreuve["parametres"]["serie"] is None
    assert epreuve["parametres"]["difficulte"] == "Moyen"
    assert epreuve["parametres"]["nb_exercices"] >= 1
    # Le sujet et le corrigé vivent dans `exercices_json` : la liste ne les sert pas.
    assert "exercices" not in epreuve
    assert "corrige" not in json.dumps(corps)


def test_mes_epreuves_trie_de_la_plus_recente_a_la_plus_ancienne(eleve, db):
    user = db.query(UserORM).filter_by(email="eleve@test.cm").one()
    now = utc_now()
    for anciennete, marqueur in ((timedelta(minutes=2), "ancienne"), (timedelta(minutes=1), "recente")):
        db.add(BanqueGenerationORM(
            user_id=user.id,
            params_json=json.dumps({
                "matiere": marqueur, "classe": "terminale", "difficulte": "Facile",
                "mode": "sequence", "nb_exercices": 3,
            }),
            exercices_json="[]",
            created_at=now - anciennete,
        ))
    db.commit()

    response = eleve.get("/api/banque/generations")

    assert response.status_code == 200, response.text
    # La base de test est partagée : on vérifie l'ordre RELATIF des deux lignes
    # créées ici, pas la position absolue dans la liste.
    marqueurs = [g["parametres"]["matiere"] for g in response.json()["generations"]]
    assert marqueurs.index("recente") < marqueurs.index("ancienne")


def test_mes_epreuves_ne_relit_pas_le_contenu_des_epreuves(eleve, db):
    """Régression egress : la liste ne doit jamais sélectionner `exercices_json`
    (même incident Supabase que le pool, décembre 2026)."""
    from sqlalchemy import event

    from app.db import engine

    user = db.query(UserORM).filter_by(email="eleve@test.cm").one()
    subject = _setup_banque(db, user)
    created = eleve.post("/api/banque/generer", json={
        "matiere": subject, "classe": "terminale", "sequence": 1, "mode": "sequence", "difficulte": "Moyen",
    })
    assert created.status_code == 200, created.text

    requetes: list[str] = []

    def capturer(conn, cursor, statement, parameters, context, executemany):
        requetes.append(statement)

    event.listen(engine, "before_cursor_execute", capturer)
    try:
        response = eleve.get("/api/banque/generations")
    finally:
        event.remove(engine, "before_cursor_execute", capturer)

    assert response.status_code == 200, response.text
    lectures = [
        q for q in requetes
        if "banque_generations" in q and q.lstrip().upper().startswith("SELECT")
    ]
    assert lectures, "la liste doit interroger banque_generations"
    assert all("exercices_json" not in q for q in lectures)


def test_suppression_epreuve_efface_sujet_et_corrige(eleve, db):
    """Supprimer une épreuve efface l'épreuve ET son corrigé (même instantané),
    sans toucher aux mouvements AK ni au solde."""
    user = db.query(UserORM).filter_by(email="eleve@test.cm").one()
    subject = _setup_banque(db, user)
    created = eleve.post("/api/banque/generer", json={
        "matiere": subject, "classe": "terminale", "sequence": 1, "mode": "sequence", "difficulte": "Moyen",
    })
    assert created.status_code == 200, created.text
    generation_id = created.json()["generation_id"]
    solde_avant = user.solde_ak
    mouvements_avant = db.query(AKMouvementORM).filter_by(user_id=user.id).count()

    response = eleve.delete(f"/api/banque/generations/{generation_id}")

    assert response.status_code == 204, response.text
    assert eleve.get(f"/api/banque/generations/{generation_id}").status_code == 404
    assert eleve.get(f"/api/banque/generations/{generation_id}/corrige").status_code == 404
    db.expire_all()
    assert db.get(BanqueGenerationORM, generation_id) is None
    assert db.query(UserORM).filter_by(email="eleve@test.cm").one().solde_ak == solde_avant
    assert db.query(AKMouvementORM).filter_by(user_id=user.id).count() == mouvements_avant


def test_suppression_epreuve_reservee_au_proprietaire(eleve, visiteur, db):
    user = db.query(UserORM).filter_by(email="eleve@test.cm").one()
    subject = _setup_banque(db, user)
    created = eleve.post("/api/banque/generer", json={
        "matiere": subject, "classe": "terminale", "sequence": 1, "mode": "sequence", "difficulte": "Moyen",
    })
    assert created.status_code == 200, created.text
    generation_id = created.json()["generation_id"]

    assert visiteur.delete(f"/api/banque/generations/{generation_id}").status_code in (401, 403)
    autre = visiteur.post("/api/auth/mock-login", json={"email": "autre-suppression@test.cm", "nom": "Autre"})
    assert autre.status_code == 200
    assert visiteur.delete(f"/api/banque/generations/{generation_id}").status_code == 404
    assert eleve.get(f"/api/banque/generations/{generation_id}").status_code == 200
