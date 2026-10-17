"""Rotating file + console logging, set up once at startup."""
from __future__ import annotations

import logging
import re
from logging.handlers import RotatingFileHandler

from ..db import LOGS_DIR

_CONFIGURED = False

MAX_BYTES = 5 * 1024 * 1024  # 5 Mo
BACKUP_COUNT = 5


_TOKEN_RE = re.compile(r"(token=)[^&\s\"']+")
# `(?<![A-Za-z0-9._%+-])` : une adresse ne peut commencer qu'en tête d'une suite de caractères d'adresse. Sans cette
# ancre, chaque position d'une longue suite alphanumérique SANS « @ » rescannait la suite jusqu'au bout (complexité
# quadratique : 200 000 caractères suffisaient à geler la boucle d'événements via le journal d'une erreur 422).
_EMAIL_RE = re.compile(r"(?<![A-Za-z0-9._%+-])([A-Za-z0-9._%+-])[A-Za-z0-9._%+-]*@([A-Za-z0-9.-]+\.[A-Za-z]{2,})")


class _RedactFilter(logging.Filter):
    """Masque les URLs signées (``?token=…``) et les adresses e-mail dans les
    journaux (hébergés chez un tiers) : ``jean.dupont@gmail.com`` devient
    ``j***@gmail.com``. Le journal d'audit admin en base, lui, reste complet."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:
            return True
        redacted = _EMAIL_RE.sub(r"\1***@\2", _TOKEN_RE.sub(r"\1***", message))
        if redacted != message:
            record.msg, record.args = redacted, None
        return True


class _AccessQuietFilter(logging.Filter):
    """Filtre les lignes d'accès bruyantes émises par le serveur ASGI
    (uvicorn.access), sans perdre le reste des accès API :
      - le battement de cœur admin (POST /api/admin/heartbeat toutes les
        30 s tant que la console /admin est ouverte).
    On se fie au message rendu (méthode + chemin), pas aux positions des
    arguments du format d'uvicorn (version sensible)."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:
            return True
        return "/api/admin/heartbeat" not in message


def setup_logging() -> None:
    """Initialise les 3 handlers (app.log, errors.log, console) une seule
    fois — appelé au démarrage de main.py, sans effet si déjà appelé."""
    global _CONFIGURED
    if _CONFIGURED:
        return

    root = logging.getLogger("bacprep")
    root.setLevel(logging.INFO)
    root.propagate = False

    fmt = logging.Formatter(
        "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"
    )

    app_handler = RotatingFileHandler(
        LOGS_DIR / "app.log", maxBytes=MAX_BYTES, backupCount=BACKUP_COUNT, encoding="utf-8"
    )
    app_handler.setLevel(logging.INFO)
    app_handler.setFormatter(fmt)

    error_handler = RotatingFileHandler(
        LOGS_DIR / "errors.log", maxBytes=MAX_BYTES, backupCount=BACKUP_COUNT, encoding="utf-8"
    )
    error_handler.setLevel(logging.WARNING)
    error_handler.setFormatter(fmt)

    console_handler = logging.StreamHandler()
    console_handler.setLevel(logging.INFO)
    console_handler.setFormatter(fmt)

    root.addHandler(app_handler)
    root.addHandler(error_handler)
    root.addHandler(console_handler)

    # Diminue le bruit de journal du serveur ASGI : battement de cœur admin
    # (heartbeat toutes les 30 s). uvicorn configure ses handlers après nous
    # (dictConfig), mais les niveaux et filtres posés sur le logger sont
    # conservés — le filtre s'applique donc aussi à la sortie console par
    # défaut (`python -m uvicorn app.main:app`).
    for handler in (app_handler, error_handler, console_handler):
        handler.addFilter(_RedactFilter())
    _quiet = _AccessQuietFilter()
    _redact = _RedactFilter()
    for _name in ("uvicorn", "uvicorn.access"):
        logging.getLogger(_name).addFilter(_quiet)
        logging.getLogger(_name).addFilter(_redact)

    _CONFIGURED = True


def get_logger(name: str) -> logging.Logger:
    """Logger nommé `bacprep.<name>`, héritant des handlers configurés par
    `setup_logging`."""
    return logging.getLogger(f"bacprep.{name}")
