"""Photo de profil : validation stricte, recadrage carré, nettoyage des métadonnées, URL signée.

Sécurité (même esprit que `core/images.py`) : tout se décide sur le CONTENU décodé par Pillow, jamais sur le
Content-Type déclaré (forgeable). Formats acceptés : JPEG, PNG, WebP. Refusés : SVG (XSS stocké possible, et
Pillow ne le décode pas), GIF, et toute image animée (WebP animé, APNG). L'image stockée est RECONSTRUITE de
zéro (pixels seuls) : ni EXIF (position GPS, appareil, date…), ni profil ICC, ni commentaire ne survivent.
"""
from __future__ import annotations

import hashlib
import hmac
from io import BytesIO

from .logging_config import get_logger

log = get_logger("avatars")

MAX_AVATAR_BYTES = 2 * 1024 * 1024  # poids du fichier envoyé
MAX_AVATAR_SIDE = 4096  # côté maximal (px)
MAX_AVATAR_PIXELS = 16_000_000  # anti « decompression bomb » : mesuré sur l'en-tête, AVANT tout décodage
MIN_AVATAR_SIDE = 64  # en dessous, l'agrandissement à 256 px serait flou
AVATAR_SIZE = 256  # côté de l'image stockée (carré)
ALLOWED_AVATAR_FORMATS = {"JPEG", "PNG", "WEBP"}
AVATAR_MIME = "image/webp"


class AvatarError(ValueError):
    """Photo refusée. `code` : trop_lourde | format | anime | trop_grande | trop_petite (le routeur le traduit en
    message d'erreur HTTP)."""

    def __init__(self, code: str, detail: str = ""):
        super().__init__(detail or code)
        self.code = code


def avatar_key(user_id: str) -> str:
    """Clé de stockage : un seul objet par utilisateur (la version est dans l'URL, pas dans la clé)."""
    return f"avatars/{user_id}.webp"


def process_avatar(raw: bytes) -> bytes:
    """Valide puis transforme une photo envoyée : carré 256×256 centré, orientation EXIF appliquée puis métadonnées
    supprimées, transparence aplatie sur fond blanc, encodage WebP. Lève `AvatarError`."""
    from PIL import Image, ImageOps

    if len(raw) > MAX_AVATAR_BYTES:
        raise AvatarError("trop_lourde")
    try:
        with Image.open(BytesIO(raw)) as sonde:  # n'ouvre que l'en-tête : dimensions connues avant tout décodage
            fmt = (sonde.format or "").upper()
            largeur, hauteur = sonde.size
            images = getattr(sonde, "n_frames", 1)
    except Exception as exc:  # non décodable : texte, SVG, HTML déguisé, fichier tronqué…
        raise AvatarError("format", f"non décodable : {exc}") from exc
    if fmt not in ALLOWED_AVATAR_FORMATS:
        raise AvatarError("format", f"format non autorisé : {fmt or 'inconnu'}")
    if images > 1:
        raise AvatarError("anime")
    if largeur > MAX_AVATAR_SIDE or hauteur > MAX_AVATAR_SIDE or largeur * hauteur > MAX_AVATAR_PIXELS:
        raise AvatarError("trop_grande")
    if min(largeur, hauteur) < MIN_AVATAR_SIDE:
        raise AvatarError("trop_petite")
    try:
        with Image.open(BytesIO(raw)) as img:
            img.load()  # décodage complet : un fichier tronqué ou corrompu échoue ICI
            img = ImageOps.exif_transpose(img)  # applique l'orientation de l'appareil photo
            if img.mode in ("RGBA", "LA", "PA") or "transparency" in img.info:
                rgba = img.convert("RGBA")
                fond = Image.new("RGB", rgba.size, (255, 255, 255))
                fond.paste(rgba, mask=rgba.getchannel("A"))
                img = fond
            carre = ImageOps.fit(img.convert("RGB"), (AVATAR_SIZE, AVATAR_SIZE), method=Image.Resampling.LANCZOS)
            propre = Image.frombytes("RGB", carre.size, carre.tobytes())  # pixels seuls : aucune métadonnée héritée
            sortie = BytesIO()
            propre.save(sortie, "WEBP", quality=85, method=4)
            return sortie.getvalue()
    except AvatarError:
        raise
    except Exception as exc:
        raise AvatarError("format", f"décodage impossible : {exc}") from exc


# ---------------------------------------------------------------- URL signée

def _signature(user_id: str, version: int) -> str:
    from .signing import _secret

    # Préfixe de domaine « avatar. » : un jeton de fichier d'épreuve ne peut pas servir ici, ni l'inverse.
    return hmac.new(_secret(), f"avatar.{user_id}.{version}".encode(), hashlib.sha256).hexdigest()[:32]


def verify_avatar_signature(user_id: str, version: int, sig: str) -> bool:
    return hmac.compare_digest(_signature(user_id, version), sig or "")


def avatar_url(user) -> str | None:
    """URL de la photo (signée, liée à la version : changer ou supprimer la photo invalide l'ancienne URL), ou None.
    Le navigateur peut donc la garder en cache « pour toujours » (`immutable`)."""
    version = int(getattr(user, "avatar_version", 0) or 0)
    if version <= 0:
        return None
    return f"/api/avatars/{user.id}?v={version}&sig={_signature(user.id, version)}"


def purger_avatar(user) -> None:
    """Efface l'objet stocké (suppression de photo ou de compte). Un échec de stockage est journalisé sans bloquer :
    l'effacement d'un compte ne doit jamais échouer à cause d'un bucket, et une version remise à 0 (ou la ligne
    supprimée) rend de toute façon l'URL invalide."""
    from .storage import StorageError, get_storage

    if (getattr(user, "avatar_version", 0) or 0) <= 0:
        return
    try:
        get_storage().delete(avatar_key(user.id))
    except StorageError as exc:
        log.warning("Photo de %s non effacée du stockage : %s", user.id, exc)
