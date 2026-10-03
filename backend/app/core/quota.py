"""Plafonds quotidiens d'usage de l'assistant IA (protège les quotas gratuits
Gemini/Groq contre l'usage abusif). Simple : un compteur par (jour, utilisateur)
plus un compteur global."""
from __future__ import annotations

import os

from fastapi import HTTPException
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..db import utc_now
from ..db_models import LlmUsageORM

GLOBAL_KEY = "*"


def _limit(env: str, default: int) -> int:
    try:
        return int(os.getenv(env, "").strip() or default)
    except ValueError:
        return default


def _incrementer(db: Session, day: str, user_id: str) -> int:
    """+1 atomique sur la ligne (jour, clé) — la crée si besoin. Retourne la
    nouvelle valeur."""
    for _ in range(2):
        changed = db.execute(
            update(LlmUsageORM).where(LlmUsageORM.day == day, LlmUsageORM.user_id == user_id).values(n=LlmUsageORM.n + 1)
        ).rowcount
        if changed:
            break
        try:
            db.add(LlmUsageORM(day=day, user_id=user_id, n=1))
            db.flush()
            return 1
        except IntegrityError:  # course : la ligne vient d'être créée ailleurs
            db.rollback()
    row = db.query(LlmUsageORM).filter(LlmUsageORM.day == day, LlmUsageORM.user_id == user_id).one()
    return row.n


def consume(db: Session, user_id: str) -> None:
    """Décompte une question de l'assistant ; lève 429 si le plafond du jour
    de l'utilisateur (LLM_DAILY_PER_USER, défaut 60) ou le plafond global
    (LLM_DAILY_GLOBAL, défaut 1500 ; 0 = illimité) est atteint."""
    day = utc_now().strftime("%Y-%m-%d")
    par_user, global_ = _limit("LLM_DAILY_PER_USER", 60), _limit("LLM_DAILY_GLOBAL", 1500)
    if par_user and _incrementer(db, day, user_id) > par_user:
        db.commit()
        raise HTTPException(429, "Limite quotidienne de questions à l'assistant atteinte — reviens demain.")
    if global_ and _incrementer(db, day, GLOBAL_KEY) > global_:
        db.commit()
        raise HTTPException(429, "L'assistant est très sollicité aujourd'hui — réessaie demain.")
    db.commit()
