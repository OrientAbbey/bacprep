"""Formules d'abonnement : valeurs par défaut (reprises des anciens tarifs
codés en dur), sérialisation localisée et résolution pour le checkout."""
from __future__ import annotations

from sqlalchemy.orm import Session

from ..db_models import PlanORM, SubscriptionORM

SCOPES = ("epreuve", "matiere_annee", "matiere", "annee", "filiere")

# (scope, nom FR, nom EN, description FR, description EN, prix FCFA)
_DEFAULTS = [
    ("epreuve", "Épreuve précise", "Single exam",
     "Le sujet et le corrigé d'une seule épreuve, à ton rythme.",
     "The paper and its solution for a single exam, at your own pace.", 400),
    ("matiere_annee", "Matière, année précise", "One subject, one year",
     "Toutes les épreuves d'une matière pour une année donnée — idéale pour réviser un chapitre précis.",
     "All exams of one subject for a given year — ideal to revise a specific topic.", 800),
    ("matiere", "Matière (toutes années)", "Subject (all years)",
     "Toutes les années d'une même matière, séquences comme examens — pour creuser une discipline.",
     "Every year of one subject, term tests and exams alike — to dig deep into a discipline.", 2000),
    ("annee", "Année (toutes matières)", "Year (all subjects)",
     "Toutes les matières d'une même année d'examen — pour se mettre en condition comme le jour J.",
     "All subjects of one exam year — to practise in real exam conditions.", 3500),
    ("filiere", "Série complète", "Full series",
     "Tout le contenu d'une série pour une classe : chaque matière, chaque année publiée.",
     "Everything for one series in a class: every subject, every published year.", 6000),
]


def seed_plans(db: Session) -> None:
    """Crée les 5 formules d'origine si la table est vide (premier démarrage
    après l'introduction des formules). Idempotent."""
    if db.query(PlanORM).first():
        return
    for i, (scope, nom_fr, nom_en, desc_fr, desc_en, prix) in enumerate(_DEFAULTS):
        db.add(PlanORM(scope=scope, nom_fr=nom_fr, nom_en=nom_en, description_fr=desc_fr,
                       description_en=desc_en, prix=prix, duree_jours=365, actif=True, ordre=i))
    db.commit()


def plan_public(plan: PlanORM, lang: str = "fr") -> dict:
    """Formule vue par l'élève, dans sa langue (repli sur le français)."""
    en = lang == "en"
    return {
        "id": plan.id,
        "scope": plan.scope,
        "nom": (plan.nom_en if en and plan.nom_en else plan.nom_fr),
        "description": (plan.description_en if en and plan.description_en else plan.description_fr),
        "prix": plan.prix,
        "duree_jours": plan.duree_jours,
    }


def plan_admin(db: Session, plan: PlanORM) -> dict:
    """Formule vue par l'admin : tous les champs + nombre d'abonnements."""
    return {
        "id": plan.id,
        "scope": plan.scope,
        "nom_fr": plan.nom_fr,
        "nom_en": plan.nom_en,
        "description_fr": plan.description_fr,
        "description_en": plan.description_en,
        "prix": plan.prix,
        "duree_jours": plan.duree_jours,
        "actif": plan.actif,
        "ordre": plan.ordre,
        "nb_abonnements": db.query(SubscriptionORM).filter(SubscriptionORM.plan_id == plan.id).count(),
    }


def active_plans(db: Session) -> list[PlanORM]:
    return db.query(PlanORM).filter(PlanORM.actif.is_(True)).order_by(PlanORM.ordre, PlanORM.prix).all()


def resolve_plan(db: Session, plan_id: str | None, scope: str | None) -> PlanORM | None:
    """Formule demandée au checkout : par `plan_id`, sinon (anciens clients)
    la première formule ACTIVE de la portée demandée. None si introuvable
    ou inactive."""
    q = db.query(PlanORM).filter(PlanORM.actif.is_(True))
    if plan_id:
        return q.filter(PlanORM.id == plan_id).one_or_none()
    if scope:
        return q.filter(PlanORM.scope == scope).order_by(PlanORM.ordre, PlanORM.prix).first()
    return None
