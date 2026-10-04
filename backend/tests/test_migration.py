"""Migration d'une base créée AVANT les formules d'abonnement (schéma ancien)."""
from __future__ import annotations

from sqlalchemy import create_engine, inspect, text


def test_migration_depuis_schema_ancien(tmp_path, monkeypatch):
    """Une table `subscriptions` sans `plan_id` reçoit la colonne et les index,
    sans perdre les lignes existantes ; la migration est rejouable."""
    from app import main

    eng = create_engine(f"sqlite:///{tmp_path}/legacy.db")
    with eng.begin() as c:
        c.execute(text("CREATE TABLE subscriptions (id VARCHAR PRIMARY KEY, user_id VARCHAR, statut VARCHAR, end_date DATETIME)"))
        c.execute(text("CREATE TABLE epreuves (id VARCHAR PRIMARY KEY, statut VARCHAR, classe VARCHAR, matiere VARCHAR, annee VARCHAR)"))
        c.execute(text("INSERT INTO subscriptions VALUES ('s1', 'u1', 'active', '2030-01-01')"))
    monkeypatch.setattr(main, "engine", eng)
    for _ in range(2):  # rejouable
        main._ensure_subscriptions_plan_id()
        main._ensure_indexes()
    insp = inspect(eng)
    assert "plan_id" in {c["name"] for c in insp.get_columns("subscriptions")}
    assert {"ix_subscriptions_user_statut_end"} <= {i["name"] for i in insp.get_indexes("subscriptions")}
    assert {"ix_epreuves_catalogue"} <= {i["name"] for i in insp.get_indexes("epreuves")}
    with eng.connect() as c:
        assert c.execute(text("SELECT id, plan_id FROM subscriptions")).all() == [("s1", None)]
