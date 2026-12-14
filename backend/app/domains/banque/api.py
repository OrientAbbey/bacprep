"""Génération d'épreuves personnelles depuis la banque V4.10.

Les événements de diagnostic restent en base et ne sont jamais inclus dans
les réponses élève : l'incomplétude et les contraintes relâchées sont muettes.
"""
from __future__ import annotations

import json
import os
import random
import uuid
from datetime import timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field, model_validator
from sqlalchemy.orm import Session

from ...core import referentiel, referentiel_options, store
from ...core.banque_generation import (
    GENERATION,
    MAX_TENTATIVES,
    ClasseMeta,
    ExerciceBanque,
    Parametres,
    SPECIAL_AUCUNE,
    canonique,
    generer,
)
from ...core.logging_config import get_logger
from ...core.rate_limit import SlidingWindowLimiter, client_ip
from ...db import get_db, utc_now
from ...db_models import (
    BanqueClasseMetaORM,
    BanqueImageORM,
    BanqueExerciceORM,
    BanqueGenerationORM,
    BanqueJournalORM,
    ReferentielOptionORM,
)
from ..abonnements import ak
from ..comptes.api_auth import require_user

router = APIRouter(prefix="/api/banque", tags=["banque"])
log = get_logger("banque")
RETENTION = timedelta(days=365)

# Plafond de la liste « Mes épreuves » : l'onglet affiche les plus récentes.
# La rétention (365 j) borne déjà l'historique, mais un élève très actif ne
# doit pas provoquer une réponse de plusieurs milliers de lignes.
LIMITE_LISTE_GENERATIONS = 200

#: Type d'entrée du journal technique à la suppression d'une épreuve. Le
#: journal ne sert qu'à l'exploitation : il ne contient jamais le contenu.
EVENEMENT_SUPPRESSION = "SUPPRESSION_EPREUVE"

# Prix d'une génération payée à l'unité (monnaie AK), quand aucune formule
# d'abonnement ne couvre la matière demandée. Source unique du barème : le
# frontend le reçoit via `GET /api/banque/options` (clé `prix_ak`) plutôt que
# de dupliquer ces montants. Les abonnements « Matière (toutes années) » et
# « Série complète » gardent la génération incluse.
PRIX_AK_GENERATION: dict[str, int] = {
    "Facile": 5,
    "Moyen": 10,
    "Difficile": 15,
}


@router.get("/images/{image_id}")
def image_banque(image_id: str, db: Session = Depends(get_db)) -> Response:
    """Illustration d'un exercice de la Banque (figure, graphique, schéma).

    Les identifiants sont aléatoires et l'URL est publique : l'image doit
    pouvoir s'afficher dans l'épreuve générée, y compris pour un élève qui
    n'a pas de session. Aucune donnée personnelle n'est exposée.
    """
    ligne = db.get(BanqueImageORM, image_id)
    if ligne is None:
        raise HTTPException(404, "Image introuvable")
    from ...core.storage import StorageError, get_storage

    try:
        data = get_storage().get_bytes(ligne.storage_key)
    except StorageError:
        raise HTTPException(404, "Image introuvable")
    return Response(
        content=data,
        media_type=ligne.mime_type or "application/octet-stream",
        headers={"Cache-Control": "public, max-age=86400"},
    )


def _retention_configurable(nom_env: str, defaut_jours: int) -> timedelta | None:
    """Durée de conservation configurable : valeur absente ou invalide = défaut ;
    0 ou négatif = conservation illimitée (l'administration l'assume)."""
    brut = os.getenv(nom_env, "").strip()
    if not brut:
        return timedelta(days=defaut_jours)
    try:
        jours = int(brut)
    except ValueError:
        return timedelta(days=defaut_jours)
    return None if jours <= 0 else timedelta(days=jours)


# Le journal technique contient un identifiant utilisateur et les paramètres de
# génération : sa conservation est bornée (365 jours par défaut, configurable,
# 0 = illimité) et distincte de celle des générations.
JOURNAL_RETENTION = _retention_configurable("BANQUE_JOURNAL_RETENTION_JOURS", 365)
_limiteur = SlidingWindowLimiter(
    max_attempts=30,
    window_seconds=300.0,
    message="Trop de demandes d'épreuves — réessaie dans quelques minutes",
    env_switch="ENTRAINEMENT_RATE_LIMIT",
)


def _json_list(raw: str) -> list[str]:
    try:
        value = json.loads(raw)
        return value if isinstance(value, list) else []
    except (TypeError, json.JSONDecodeError):
        return []


def _parametres_out(parametres: Parametres) -> dict:
    return {
        "matiere": parametres.matiere,
        "classe": parametres.classe,
        "serie": parametres.serie,
        "sequence": parametres.sequence,
        "mode": parametres.mode,
        "difficulte": parametres.difficulte,
        "nb_exercices": parametres.n,
    }


def _parametres_resume(raw: str) -> dict:
    """Relit les paramètres d'une génération en tolérant les lignes anciennes.

    Les générations antérieures à un champ (ou les lignes de test à
    `params_json = "{}"`) ne doivent pas casser la liste « Mes épreuves » :
    on complète avec des valeurs neutres au lieu de lever.
    """
    try:
        data = json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    difficulte = data.get("difficulte")
    nb_exercices = data.get("nb_exercices")
    sequence = data.get("sequence")
    serie = data.get("serie")
    return {
        "matiere": str(data.get("matiere") or ""),
        "classe": str(data.get("classe") or ""),
        "serie": str(serie) if serie else None,
        "sequence": sequence if isinstance(sequence, int) else None,
        "mode": str(data.get("mode") or "sequence"),
        "difficulte": str(difficulte) if difficulte else "Moyen",
        "nb_exercices": nb_exercices if isinstance(nb_exercices, int) else 0,
    }


def _journal(db: Session, user_id: str, generation_id: str, kind: str, params: dict, details: dict | None = None) -> None:
    db.add(
        BanqueJournalORM(
            user_id=user_id,
            generation_id=generation_id,
            type=kind,
            params_json=json.dumps(params, ensure_ascii=False),
            details_json=json.dumps(details or {}, ensure_ascii=False),
        )
    )


def _purger_historique(db: Session, now) -> None:
    """Purge les générations vieilles de 12 mois, en préservant la plus
    récente de chaque élève et en inscrivant chaque purge au journal admin."""
    cutoff = now - RETENTION
    stale_users = [
        row[0]
        for row in db.query(BanqueGenerationORM.user_id)
        .filter(BanqueGenerationORM.created_at < cutoff)
        .distinct()
        .all()
    ]
    for user_id in stale_users:
        latest = (
            db.query(BanqueGenerationORM.id)
            .filter(BanqueGenerationORM.user_id == user_id)
            .order_by(BanqueGenerationORM.created_at.desc(), BanqueGenerationORM.id.desc())
            .first()
        )
        latest_id = latest[0] if latest else None
        q = db.query(BanqueGenerationORM).filter(
            BanqueGenerationORM.user_id == user_id,
            BanqueGenerationORM.created_at < cutoff,
        )
        if latest_id:
            q = q.filter(BanqueGenerationORM.id != latest_id)
        count = q.count()
        if count:
            q.delete(synchronize_session=False)
            _journal(
                db,
                user_id,
                latest_id or "",
                "INFO_HISTORY_PURGED",
                {},
                {"deleted": count},
            )
    if JOURNAL_RETENTION is not None:
        cutoff_journal = now - JOURNAL_RETENTION
        # Les entrées techniques vieilles de plus de la durée de conservation
        # sont supprimées. La trace de la purge est remontée sous un identifiant
        # système, non rattaché à un élève.
        nb_journal = (
            db.query(BanqueJournalORM)
            .filter(BanqueJournalORM.created_at < cutoff_journal)
            .delete(synchronize_session=False)
        )
        if nb_journal:
            _journal(
                db,
                "",
                "",
                "INFO_JOURNAL_PURGED",
                {},
                {"deleted": nb_journal, "retention_jours": JOURNAL_RETENTION.days},
            )


def _history(db: Session, user_id: str) -> set[tuple[str, ...]]:
    """Combinaisons déjà composées pour cet élève (garantie d'unicité 4.i).

    Ne lit que l'empreinte `signature` : relire `exercices_json` faisait
    transiter l'énoncé ET le corrigé de toutes les générations passées à
    chaque nouvelle génération, soit des dizaines de Mo d'egress PostgreSQL
    par élève actif (incident egress Supabase de décembre 2026). Les
    générations antérieures à la colonne n'ont pas d'empreinte : elles sortent
    de l'unicité (règle souple) sans empêcher leur lecture.
    """
    result: set[tuple[str, ...]] = set()
    for (raw,) in (
        db.query(BanqueGenerationORM.signature)
        .filter(
            BanqueGenerationORM.user_id == user_id,
            BanqueGenerationORM.signature.isnot(None),
        )
        .all()
    ):
        try:
            values = json.loads(raw)
        except (TypeError, json.JSONDecodeError):
            continue
        if isinstance(values, list):
            result.add(tuple(values))
    return result


class GenerationIn(BaseModel):
    """Choix de l'élève pour composer une épreuve : matière, classe, série, séquence, mode et difficulté."""
    matiere: str = Field(min_length=1, max_length=120)
    classe: str = Field(min_length=1, max_length=80)
    serie: str | None = Field(default=None, max_length=80)
    sequence: int | None = Field(default=None, ge=1)
    mode: str = "sequence"
    difficulte: str = "Moyen"
    # Consentement explicite au paiement en AK : quand aucun abonnement ne
    # couvre la matière, une génération peut être achetée à l'unité. Sans ce
    # drapeau, le serveur refuse (403) et indique le prix, pour que
    # l'interface puisse demander confirmation avant tout débit.
    paiement_ak: bool = False

    @model_validator(mode="after")
    def sequence_consistency(self):
        """Vérifie que la séquence n'est fournie que pour le mode « séquence » et qu'elle est alors obligatoire."""
        if self.mode == "sequence" and self.sequence is None:
            raise ValueError("Une séquence est requise pour ce mode")
        if self.mode != "sequence" and self.sequence is not None:
            raise ValueError("La séquence ne s'applique qu'au mode séquence")
        return self


def _valider_referentiel(db: Session, payload: GenerationIn) -> tuple[tuple[str, ...], tuple[str, ...]]:
    scopes = {scope: {r.code for r in db.query(ReferentielOptionORM).filter(ReferentielOptionORM.scope == scope).all()}
              for scope in ("matiere", "classe", "serie")}
    if payload.matiere not in scopes["matiere"] or payload.classe not in scopes["classe"]:
        raise HTTPException(422, "Sélection invalide")
    if payload.serie is not None and payload.serie not in scopes["serie"]:
        raise HTTPException(422, "Sélection invalide")
    # Spécialité obligatoire : la métadonnée de classe impose le choix d'une
    # spécialité, même si l'appel contourne l'interface élève.
    meta = db.get(BanqueClasseMetaORM, payload.classe)
    if meta is not None and meta.specialite_obligatoire and payload.serie is None:
        raise HTTPException(422, "Sélection invalide")
    classes = tuple(
        row.code
        for row in db.query(ReferentielOptionORM)
        .filter(ReferentielOptionORM.scope == "classe")
        .order_by(ReferentielOptionORM.position, ReferentielOptionORM.code)
        .all()
    )
    sequences = tuple(f"SEQUENCE {n}" for n in referentiel_options.sequences_du_referentiel(db))
    return classes, sequences


def _series_accessibles(db: Session, user_id: str, parametres: GenerationIn) -> tuple[str, ...]:
    """Séries réelles couvertes par un abonnement matière/classe actif."""
    return tuple(
        filiere
        for filiere in referentiel.SERIES_CONNUES
        if store.scope_already_covered(
            db,
            user_id,
            "matiere",
            filiere=filiere,
            matiere=parametres.matiere,
            classe=parametres.classe,
        )
    )


def _access_granted(db: Session, user_id: str, parametres: GenerationIn) -> bool:
    """Vérifie l'abonnement à la matière dans la spécialité demandée.

    En pratique, la génération est INCLUSE uniquement dans les formules qui
    couvrent toute la matière (« Matière (toutes années) ») ou toute la série
    (« Série complète ») : la requête ne contraint pas l'année, donc le joker
    `annee == "ALL"` est exigé. Les formules « Matière, année précise » et
    « Année (toutes matières) » sont bornées à une année et ne couvrent pas un
    tirage multi-années ; « Épreuve précise » ne couvre que son épreuve.

    Sans spécialité sélectionnée, toute série couverte ouvre la composition,
    mais la banque est ensuite limitée à ces séries (et aux exercices communs).
    L'achat API conserve toujours une filière réelle : aucun joker `ALL` n'est
    créé pour cette portée.
    """
    if parametres.serie is not None:
        return store.scope_already_covered(
            db,
            user_id,
            "matiere",
            filiere=parametres.serie,
            matiere=parametres.matiere,
            classe=parametres.classe,
        )
    return bool(_series_accessibles(db, user_id, parametres))


def _to_exercice(row: Any) -> ExerciceBanque:
    return ExerciceBanque(
        id=row.id,
        partie_id=row.partie_id,
        classes=tuple(_json_list(row.classes_json)),
        matieres=tuple(_json_list(row.matieres_json)),
        series=tuple(_json_list(row.series_json)),
        session=row.session,
        niveau=row.niveau_intrinseque,
        tag_examen=row.tag_examen,
    )


# Métadonnées strictement nécessaires au tirage. Charger l'entité ORM complète
# ramenait `sujet` et `corrige` de TOUTE la banque à chaque génération : ces
# textes étaient ensuite jetés, mais représentaient des dizaines de Mo
# d'egress PostgreSQL par génération (incident egress Supabase de décembre 2026).
_COLONNES_POOL = (
    BanqueExerciceORM.id,
    BanqueExerciceORM.partie_id,
    BanqueExerciceORM.classes_json,
    BanqueExerciceORM.matieres_json,
    BanqueExerciceORM.series_json,
    BanqueExerciceORM.session,
    BanqueExerciceORM.niveau_intrinseque,
    BanqueExerciceORM.tag_examen,
)


def _lignes_pool(db: Session) -> list[Any]:
    """Lignes du pool de tirage, sans le contenu rédactionnel des exercices."""
    return (
        db.query(*_COLONNES_POOL)
        .filter(BanqueExerciceORM.actif.is_(True))
        .all()
    )


def _pool(db: Session) -> list[ExerciceBanque]:
    return [_to_exercice(row) for row in _lignes_pool(db)]


def _generation_response(row: BanqueGenerationORM, db: Session, *, corrige: bool) -> dict:
    try:
        saved = json.loads(row.exercices_json)
        params = json.loads(row.params_json)
    except (TypeError, json.JSONDecodeError):
        raise HTTPException(404, "Épreuve introuvable")
    # Les nouvelles générations contiennent leur snapshot (énoncé/corrigé),
    # les anciennes restent lisibles si elles ne portent que des identifiants.
    if not isinstance(saved, list) or not isinstance(params, dict):
        raise HTTPException(404, "Épreuve introuvable")
    if saved and isinstance(saved[0], str):
        ids = [value for value in saved if isinstance(value, str)]
        rows = {
            r.id: r
            for r in db.query(
                BanqueExerciceORM.id,
                BanqueExerciceORM.sujet,
                BanqueExerciceORM.corrige,
            )
            .filter(BanqueExerciceORM.id.in_(ids))
            .all()
        }
        saved = [{"id": eid, "sujet": rows[eid].sujet, "corrige": rows[eid].corrige} for eid in ids if eid in rows]
    if any(not isinstance(item, dict) or not isinstance(item.get("sujet"), str) or not isinstance(item.get("corrige"), str) for item in saved):
        raise HTTPException(404, "Épreuve introuvable")
    exercises = [
        {"numero": i, "contenu": item["corrige"] if corrige else item["sujet"]}
        for i, item in enumerate(saved, 1)
    ]
    return {"generation_id": row.id, "exercices": exercises, "parametres": params}


@router.get("/options")
def options_generation(
    db: Session = Depends(get_db),
    user=Depends(require_user),
) -> dict:
    """Matières qui ont au moins un exercice actif, sans exposer le contenu."""
    matieres_banque: set[str] = set()
    classes_banque: set[str] = set()
    series_banque: set[str] = set()
    for matieres_raw, classes_raw, series_raw in (
        db.query(
            BanqueExerciceORM.matieres_json,
            BanqueExerciceORM.classes_json,
            BanqueExerciceORM.series_json,
        )
        .filter(BanqueExerciceORM.actif.is_(True))
        .all()
    ):
        matieres_banque.update(_json_list(matieres_raw))
        classes_banque.update(_json_list(classes_raw))
        series_banque.update(_json_list(series_raw))

    def codes_disponibles(scope: str, disponibles: set[str]) -> list[str]:
        """Filtre les options du référentiel selon les codes réellement présents dans la Banque."""
        return [
            row.code
            for row in db.query(ReferentielOptionORM)
            .filter(ReferentielOptionORM.scope == scope)
            .order_by(ReferentielOptionORM.position, ReferentielOptionORM.code)
            .all()
            if row.code in disponibles
        ]

    classes = codes_disponibles("classe", classes_banque)
    return {
        "matieres": codes_disponibles("matiere", matieres_banque),
        "classes": classes,
        "classes_meta": {
            row.classe: {"specialite_obligatoire": row.specialite_obligatoire}
            for row in db.query(BanqueClasseMetaORM).filter(BanqueClasseMetaORM.classe.in_(classes)).all()
        },
        "series": codes_disponibles("serie", series_banque - {SPECIAL_AUCUNE}),
        "sequences": referentiel_options.sequences_du_referentiel(db),
        # Barème AK d'une génération à l'unité : le frontend l'affiche et
        # l'utilise pour la confirmation, sans dupliquer les montants.
        "prix_ak": dict(PRIX_AK_GENERATION),
    }


@router.post("/generer")
def generer_epreuve(
    payload: GenerationIn,
    request: Request,
    db: Session = Depends(get_db),
    user=Depends(require_user),
) -> dict:
    """Compose et enregistre une épreuve, gratuite pour un abonné couvert ou payée en AK.

    Deux voies, jamais cumulées :

    * un abonnement actif qui couvre la matière/série ouvre la génération sans
      débit (voir `_access_granted`) ;
    * sinon, la génération s'achète à l'unité en AK (barème
      `PRIX_AK_GENERATION`) — uniquement avec le consentement explicite
      `paiement_ak=true`. Le débit et l'épreuve sont écrits dans la MÊME
      transaction : un échec annule les deux.
    """
    _limiteur.check(client_ip(request))
    if payload.mode not in ("sequence", "examen", "examen_blanc", "vide") or payload.difficulte not in ("Facile", "Moyen", "Difficile"):
        raise HTTPException(422, "Sélection invalide")
    classes, sequences = _valider_referentiel(db, payload)
    if payload.sequence is not None and f"SEQUENCE {payload.sequence}" not in sequences:
        raise HTTPException(422, "Sélection invalide")

    payant = not _access_granted(db, user.id, payload)
    prix_ak = PRIX_AK_GENERATION[payload.difficulte]
    if payant and not payload.paiement_ak:
        # Refus explicite AVANT tout travail : l'interface affiche le prix et
        # demande confirmation, puis rappelle la route avec `paiement_ak=true`.
        raise HTTPException(
            403,
            detail={
                "code": "abonnement_requis",
                "prix_ak": prix_ak,
                "message": "Cette matière n'est pas incluse dans un abonnement actif.",
            },
        )

    try:
        params = Parametres(
            matiere=payload.matiere,
            classe=payload.classe,
            serie=payload.serie,
            sequence=payload.sequence,
            mode=payload.mode,
            difficulte=payload.difficulte,
            sequences_connues=sequences,
            classes=classes,
            classes_meta={
                row.classe: ClasseMeta(row.a_examen, row.specialite_obligatoire)
                for row in db.query(BanqueClasseMetaORM).all()
            },
        )
    except ValueError as exc:
        raise HTTPException(422, "Sélection invalide") from exc

    now = utc_now()
    _purger_historique(db, now)
    historique = _history(db, user.id)
    pool = _pool(db)
    if params.serie is None:
        series_accessibles = set(_series_accessibles(db, user.id, payload))
        # No selected specialty is not an unrestricted pass: common exercises
        # remain eligible, while specialty-specific content is limited to the
        # student's active subscriptions.
        pool = [
            exercise for exercise in pool
            if not exercise.series
            or SPECIAL_AUCUNE in exercise.series
            or series_accessibles.intersection(exercise.series)
        ]
    tires, events = generer(pool, params, random.Random(), historique, MAX_TENTATIVES)
    generation_id = uuid.uuid4().hex
    ak_debites = 0
    if payant and tires:
        # Jamais facturé pour un tirage vide : l'élève ne paierait rien pour
        # un résultat inutilisable. Le débit partage la transaction de
        # l'enregistrement (commit=False) pour être annulé avec lui.
        solde_avant = int(user.solde_ak or 0)
        if not ak.debiter_ak(
            db,
            user,
            prix_ak,
            "generation_epreuve",
            details={
                "generation_id": generation_id,
                "difficulte": payload.difficulte,
                "matiere": payload.matiere,
                "classe": payload.classe,
            },
            commit=False,
        ):
            db.rollback()
            raise HTTPException(
                402,
                detail={
                    "code": "solde_ak_insuffisant",
                    "prix_ak": prix_ak,
                    "solde_ak": solde_avant,
                    "message": "Solde AK insuffisant",
                },
            )
        ak_debites = prix_ak

    params_json = _parametres_out(params)
    ids_tires = [ex.id for ex in tires]
    contenu_by_id = {
        row.id: row
        for row in db.query(
            BanqueExerciceORM.id,
            BanqueExerciceORM.sujet,
            BanqueExerciceORM.corrige,
        )
        .filter(BanqueExerciceORM.id.in_(ids_tires))
        .all()
    }
    snapshot = [
        {
            "id": ex.id,
            "sujet": contenu_by_id[ex.id].sujet,
            "corrige": contenu_by_id[ex.id].corrige,
        }
        for ex in tires
    ]
    generation = BanqueGenerationORM(
        id=generation_id,
        user_id=user.id,
        params_json=json.dumps(params_json, ensure_ascii=False),
        exercices_json=json.dumps(snapshot, ensure_ascii=False),
        signature=json.dumps(list(canonique(ids_tires)), ensure_ascii=False),
        created_at=now,
    )
    db.add(generation)
    _journal(
        db,
        user.id,
        generation_id,
        GENERATION,
        params_json,
        {"count": len(tires), "expected": params.n, "ak_debites": ak_debites},
    )
    for event in events:
        _journal(db, user.id, generation_id, event, params_json)
    db.commit()
    if ak_debites:
        log.info(
            "Génération payée en AK: user_id=%s generation_id=%s montant=%s difficulte=%s",
            user.id, generation_id, ak_debites, payload.difficulte,
        )
    return {
        "generation_id": generation_id,
        "exercices": [{"numero": i, "sujet": item["sujet"]} for i, item in enumerate(snapshot, 1)],
        "parametres": params_json,
        "ak_debites": ak_debites,
    }


@router.get("/generations")
def lister_generations(
    request: Request,
    db: Session = Depends(get_db),
    user=Depends(require_user),
) -> dict:
    """Liste les épreuves enregistrées par l'élève, sans relire leur contenu.

    Seules les métadonnées sont projetées (`id`, paramètres, date) : relire
    `exercices_json` pour tout un historique reproduirait l'incident d'egress
    Supabase de décembre 2026, qui a motivé la colonne `signature`.
    """
    _limiteur.check(client_ip(request))
    rows = (
        db.query(
            BanqueGenerationORM.id,
            BanqueGenerationORM.params_json,
            BanqueGenerationORM.created_at,
        )
        .filter(BanqueGenerationORM.user_id == user.id)
        .order_by(BanqueGenerationORM.created_at.desc())
        .limit(LIMITE_LISTE_GENERATIONS)
        .all()
    )
    return {
        "generations": [
            {
                "generation_id": row.id,
                "parametres": _parametres_resume(row.params_json),
                "created_at": row.created_at,
            }
            for row in rows
        ]
    }


@router.delete("/generations/{generation_id}", status_code=204)
def supprimer_generation(
    generation_id: str,
    request: Request,
    db: Session = Depends(get_db),
    user=Depends(require_user),
) -> Response:
    """Supprime définitivement une épreuve et son corrigé, sans rembourser d'AK.

    L'épreuve et son corrigé vivent dans le même instantané : effacer la ligne
    `banque_generations` supprime bien les deux. `ak_mouvements` n'est jamais
    touché : l'invariant « solde == somme des mouvements » reste vrai, et une
    épreuve déjà livrée n'est pas remboursable.
    """
    _limiteur.check(client_ip(request))
    row = db.get(BanqueGenerationORM, generation_id)
    if row is None or row.user_id != user.id:
        raise HTTPException(404, "Épreuve introuvable")
    _journal(db, user.id, generation_id, EVENEMENT_SUPPRESSION, _parametres_resume(row.params_json))
    db.delete(row)
    db.commit()
    return Response(status_code=204)


@router.get("/generations/{generation_id}")
def lire_generation(
    generation_id: str,
    request: Request,
    db: Session = Depends(get_db),
    user=Depends(require_user),
) -> dict:
    """Renvoie le sujet d'une épreuve générée, réservée à son propriétaire (404 pour les autres)."""
    _limiteur.check(client_ip(request))
    row = db.get(BanqueGenerationORM, generation_id)
    if row is None or row.user_id != user.id:
        raise HTTPException(404, "Épreuve introuvable")
    return _generation_response(row, db, corrige=False)


@router.get("/generations/{generation_id}/corrige")
def lire_corrige(
    generation_id: str,
    request: Request,
    db: Session = Depends(get_db),
    user=Depends(require_user),
) -> dict:
    """Renvoie le corrigé de la même épreuve, chargé séparément pour ne pas le divulguer avec le sujet."""
    _limiteur.check(client_ip(request))
    row = db.get(BanqueGenerationORM, generation_id)
    if row is None or row.user_id != user.id:
        raise HTTPException(404, "Épreuve introuvable")
    return _generation_response(row, db, corrige=True)
