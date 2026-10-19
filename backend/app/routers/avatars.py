"""Service des photos de profil : `GET /api/avatars/{user_id}?v=<version>&sig=<signature>`.

L'URL est une capacité signée (HMAC, voir `core/avatars.py`) : un `<img>` ne transporte pas toujours le cookie de
session (cross-origin), et la signature liée à la VERSION rend l'URL invalide dès que la photo change ou est supprimée.
Réponse : `ETag` + `Cache-Control: private, immutable` (la version fait partie de l'URL : un changement de photo
change l'URL, il n'y a donc jamais de copie périmée en cache). Toute URL refusée donne le même 404 — aucune
information sur l'existence d'un compte ou d'une photo.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from sqlalchemy.orm import Session

from ..core.avatars import AVATAR_MIME, avatar_key, verify_avatar_signature
from ..core.logging_config import get_logger
from ..core.storage import StorageError, get_storage
from ..db import get_db
from ..db_models import UserORM

router = APIRouter(prefix="/api/avatars", tags=["avatars"])
log = get_logger("avatars")

_CACHE = "private, max-age=31536000, immutable"


@router.get("/{user_id}")
def get_avatar(
    user_id: str,
    request: Request,
    v: int = Query(default=0),
    sig: str = Query(default=""),
    db: Session = Depends(get_db),
):
    # Signature d'abord (peu coûteux, aucun accès base pour une URL forgée), puis version courante.
    if v <= 0 or not verify_avatar_signature(user_id, v, sig):
        raise HTTPException(404, "Photo introuvable")
    user = db.get(UserORM, user_id)
    if user is None or user.avatar_version != v:
        raise HTTPException(404, "Photo introuvable")
    etag = f'"av{v}"'
    entetes = {"ETag": etag, "Cache-Control": _CACHE, "X-Content-Type-Options": "nosniff"}
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=entetes)
    try:
        data = get_storage().get_bytes(avatar_key(user_id))
    except (StorageError, FileNotFoundError, KeyError):
        raise HTTPException(404, "Photo introuvable") from None
    return Response(content=data, media_type=AVATAR_MIME, headers=entetes)
