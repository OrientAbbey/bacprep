"""Normalisation de DATABASE_URL pour psycopg 3."""
from __future__ import annotations

import pytest

from app.db import _normaliser_url


@pytest.mark.parametrize(
    ("entree", "attendu"),
    [
        ("postgres://u:p@h:5432/d", "postgresql+psycopg://u:p@h:5432/d"),
        ("postgresql://u:p@h/d?sslmode=require", "postgresql+psycopg://u:p@h/d?sslmode=require"),
        ("postgresql+psycopg://u:p@h/d", "postgresql+psycopg://u:p@h/d"),  # déjà explicite : inchangé
        ("postgresql+psycopg2://u:p@h/d", "postgresql+psycopg2://u:p@h/d"),  # pilote choisi par l'opérateur : respecté
        ("sqlite:///x.db", "sqlite:///x.db"),
    ],
)
def test_normaliser_url(entree, attendu):
    assert _normaliser_url(entree) == attendu
