"""Aide commune aux recherches textuelles (`ILIKE`) des listes publiques et du back-office."""
from __future__ import annotations

LIKE_ESCAPE = "\\"


def motif_like(texte: str, longueur: int = 60) -> str:
    """Motif `%texte%` sûr : `%`, `_` et `\\` saisis par l'utilisateur sont des caractères ordinaires (pas des
    jokers LIKE) et la longueur est bornée. À utiliser avec `.ilike(motif, escape=LIKE_ESCAPE)`."""
    propre = texte.strip()[:longueur].replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{propre}%"
