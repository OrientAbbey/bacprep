"""Filtre de masquage des journaux : e-mails et jetons masqués, SANS coût quadratique sur les entrées hostiles."""
from __future__ import annotations

import logging
import time

from app.core.logging_config import _RedactFilter


def _filtrer(message: str) -> str:
    record = logging.LogRecord("t", logging.WARNING, __file__, 1, message, None, None)
    assert _RedactFilter().filter(record)
    return record.getMessage()


def test_email_et_jeton_masques():
    assert _filtrer("connexion de jean.dupont@gmail.com réussie") == "connexion de j***@gmail.com réussie"
    assert _filtrer("GET /f?token=abc123&x=1") == "GET /f?token=***&x=1"
    assert _filtrer("a@b.cm et marie_k+test@ecole.edu.cm") == "a***@b.cm et m***@ecole.edu.cm"


def test_longue_suite_sans_arobase_ne_gele_pas_le_journal():
    # Régression : 200 000 caractères alphanumériques sans « @ » prenaient des minutes (complexité quadratique).
    hostile = "x" * 300_000
    t0 = time.perf_counter()
    assert _filtrer(f"erreurs={hostile}") == f"erreurs={hostile}"
    assert time.perf_counter() - t0 < 2.0


def test_longue_suite_avec_email_a_la_fin_reste_masquee():
    hostile = "y" * 100_000
    sortie = _filtrer(f"{hostile} contact: admin@example.com")
    assert sortie.endswith("contact: a***@example.com")
