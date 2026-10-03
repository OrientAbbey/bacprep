"""Onglet « Formules » du back-office : création, modification et
suppression des formules d'abonnement (table `plans`)."""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..core import plans as plans_core
from ..db import get_db
from ..db_models import PlanORM, SubscriptionORM
from .deps import log_admin_event, require_admin

router = APIRouter(prefix="/api/admin", tags=["admin"])


class PlanIn(BaseModel):
    scope: str
    nom_fr: str = Field(min_length=1, max_length=80)
    nom_en: str = Field(default="", max_length=80)
    description_fr: str = Field(default="", max_length=300)
    description_en: str = Field(default="", max_length=300)
    prix: int = Field(ge=1, le=1_000_000)
    duree_jours: int = Field(default=365, ge=1, le=3650)
    actif: bool = True
    ordre: int = Field(default=0, ge=0, le=1000)


class PlanUpdate(BaseModel):
    """Tous les champs sont optionnels ; la portée n'est pas modifiable
    (elle détermine le type de sélection des abonnements déjà vendus)."""

    nom_fr: Optional[str] = Field(default=None, min_length=1, max_length=80)
    nom_en: Optional[str] = Field(default=None, max_length=80)
    description_fr: Optional[str] = Field(default=None, max_length=300)
    description_en: Optional[str] = Field(default=None, max_length=300)
    prix: Optional[int] = Field(default=None, ge=1, le=1_000_000)
    duree_jours: Optional[int] = Field(default=None, ge=1, le=3650)
    actif: Optional[bool] = None
    ordre: Optional[int] = Field(default=None, ge=0, le=1000)


def _get(db: Session, plan_id: str) -> PlanORM:
    plan = db.query(PlanORM).filter(PlanORM.id == plan_id).one_or_none()
    if not plan:
        raise HTTPException(404, "Formule introuvable")
    return plan


@router.get("/plans")
def list_plans(db: Session = Depends(get_db), lock=Depends(require_admin)) -> list[dict]:
    rows = db.query(PlanORM).order_by(PlanORM.ordre, PlanORM.prix).all()
    return [plans_core.plan_admin(db, p) for p in rows]


@router.post("/plans", status_code=201)
def create_plan(payload: PlanIn, db: Session = Depends(get_db), lock=Depends(require_admin)) -> dict:
    if payload.scope not in plans_core.SCOPES:
        raise HTTPException(422, f"Portée inconnue — attendu parmi {', '.join(plans_core.SCOPES)}")
    plan = PlanORM(**payload.model_dump())
    db.add(plan)
    db.commit()
    log_admin_event(db, None, "formule_creee", email=lock.email, details={"id": plan.id, "nom": plan.nom_fr, "prix": plan.prix})
    return plans_core.plan_admin(db, plan)


@router.put("/plans/{plan_id}")
def update_plan(plan_id: str, payload: PlanUpdate, db: Session = Depends(get_db), lock=Depends(require_admin)) -> dict:
    plan = _get(db, plan_id)
    changes = payload.model_dump(exclude_unset=True, exclude_none=True)
    for field, value in changes.items():
        setattr(plan, field, value)
    db.commit()
    log_admin_event(db, None, "formule_modifiee", email=lock.email, details={"id": plan.id, **changes})
    return plans_core.plan_admin(db, plan)


@router.delete("/plans/{plan_id}")
def delete_plan(plan_id: str, db: Session = Depends(get_db), lock=Depends(require_admin)) -> dict:
    """Supprime la formule ; si des abonnements l'ont déjà achetée, elle est
    seulement ARCHIVÉE (désactivée) pour conserver l'historique."""
    plan = _get(db, plan_id)
    if db.query(SubscriptionORM).filter(SubscriptionORM.plan_id == plan.id).count():
        plan.actif = False
        db.commit()
        log_admin_event(db, None, "formule_archivee", email=lock.email, details={"id": plan.id, "nom": plan.nom_fr})
        return {"deleted": False, "archived": True}
    db.delete(plan)
    db.commit()
    log_admin_event(db, None, "formule_supprimee", email=lock.email, details={"id": plan_id, "nom": plan.nom_fr})
    return {"deleted": True, "archived": False}
