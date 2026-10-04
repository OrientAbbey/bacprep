"""Vérifie que le passage « contexte » envoyé par le client provient bien de
l'épreuve consultée.

Le client envoie le texte *rendu* d'une sélection (formules KaTeX, gras,
tableaux) ou la source Markdown de l'onglet actif : une comparaison exacte
échouerait. On compare donc le VOCABULAIRE : les mots d'au moins 4 lettres
(sans accents ni majuscules, liens et images exclus) du passage doivent, pour
la plupart, exister dans les documents de l'épreuve (sujets et corrigé).

Sans cette garde, le champ `contexte` permettait de faire passer n'importe quel
texte pour un extrait de l'épreuve (injection de consignes, usage du modèle
comme un assistant généraliste)."""
from __future__ import annotations

import re
import unicodedata
from collections import OrderedDict

from fastapi import HTTPException
from sqlalchemy.orm import Session

from ..db_models import EpreuveFileORM
from .epreuve_files import read_document_content

SEUIL = 0.8  # part minimale des mots du passage présents dans l'épreuve
MIN_MOTS = 3  # en dessous, le passage est trop court pour porter une consigne

_LIENS = re.compile(r"!\[[^\]]*\]\([^)]*\)|https?://\S+|/api/files/\S+")
_MOTS = re.compile(r"[a-z]{4,}")

# Vocabulaire par épreuve, invalidé par le checksum de ses documents.
_VOCAB: "OrderedDict[tuple, frozenset[str]]" = OrderedDict()
_VOCAB_MAX = 64


def mots(texte: str) -> set[str]:
    sans_accents = unicodedata.normalize("NFKD", _LIENS.sub(" ", texte)).encode("ascii", "ignore").decode()
    return set(_MOTS.findall(sans_accents.lower()))


def vocabulaire(db: Session, epreuve_id: str) -> frozenset[str]:
    docs = (
        db.query(EpreuveFileORM)
        .filter(EpreuveFileORM.epreuve_id == epreuve_id, EpreuveFileORM.format == "md")
        .order_by(EpreuveFileORM.cible, EpreuveFileORM.sujet_index)
        .all()
    )
    cle = (epreuve_id, tuple((d.cible, d.sujet_index, d.checksum_sha256) for d in docs))
    if cle in _VOCAB:
        _VOCAB.move_to_end(cle)
        return _VOCAB[cle]
    vocab: set[str] = set()
    for d in docs:
        vocab |= mots(read_document_content(db, epreuve_id, d.cible, d.sujet_index))
    _VOCAB[cle] = frozenset(vocab)
    while len(_VOCAB) > _VOCAB_MAX:
        _VOCAB.popitem(last=False)
    return _VOCAB[cle]


def verifier_contexte(db: Session, epreuve_id: str, contexte: str | None) -> None:
    """Lève 422 si `contexte` ne provient pas de l'épreuve. Vide ou très court : accepté."""
    if not contexte:
        return
    m = mots(contexte)
    if len(m) < MIN_MOTS:
        return
    if len(m & vocabulaire(db, epreuve_id)) / len(m) < SEUIL:
        raise HTTPException(422, "Le passage transmis ne correspond pas à cette épreuve.")
