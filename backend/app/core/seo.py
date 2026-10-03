"""SEO et aperçus de partage (WhatsApp, Facebook…) pour une application à
page unique : le navigateur n'exécute pas le JavaScript d'un aperçu de lien,
donc le serveur injecte lui-même le titre et la description dans index.html
pour les pages d'épreuve, et publie robots.txt / sitemap.xml."""
from __future__ import annotations

import html
import os
import re

from fastapi import Request
from sqlalchemy.orm import Session

from ..db_models import EpreuveORM

_TITLE_RE = re.compile(r"<title>.*?</title>", re.S)
_META_RE = {
    "description": re.compile(r'(<meta name="description" content=")[^"]*(")'),
    "og:title": re.compile(r'(<meta property="og:title" content=")[^"]*(")'),
    "og:description": re.compile(r'(<meta property="og:description" content=")[^"]*(")'),
    "og:image": re.compile(r'(<meta property="og:image" content=")[^"]*(")'),
}


def base_url(request: Request) -> str:
    """URL publique du site : PUBLIC_BASE_URL si définie (recommandé derrière
    un proxy), sinon celle de la requête."""
    return (os.getenv("PUBLIC_BASE_URL", "").strip() or str(request.base_url)).rstrip("/")


def _titre(e: EpreuveORM) -> str:
    return f"{e.matiere} {e.annee} — {e.evaluation} ({str(e.classe).replace('_', ' ')})"


def render_index(template: str, request: Request, epreuve: EpreuveORM | None = None) -> str:
    """index.html avec image de partage absolue et, pour une épreuve publiée,
    son titre et sa description."""
    out = _META_RE["og:image"].sub(lambda m: f"{m[1]}{html.escape(base_url(request))}/og-image.png{m[2]}", template)
    if epreuve is None:
        return out
    titre = html.escape(f"{_titre(epreuve)} | Copies & Corrigés")
    desc = html.escape(f"Sujet et corrigé : {_titre(epreuve)}. Épreuves du secondaire camerounais.")
    out = _TITLE_RE.sub(lambda _m: f"<title>{titre}</title>", out, count=1)
    for key, val in (("description", desc), ("og:title", titre), ("og:description", desc)):
        out = _META_RE[key].sub(lambda m, v=val: f"{m[1]}{v}{m[2]}", out)
    return out


def published_epreuve(db: Session, epreuve_id: str) -> EpreuveORM | None:
    return db.query(EpreuveORM).filter(EpreuveORM.id == epreuve_id, EpreuveORM.statut == "publie").one_or_none()


def robots_txt(request: Request) -> str:
    return f"User-agent: *\nAllow: /\nDisallow: /api/\nDisallow: /admin\nSitemap: {base_url(request)}/sitemap.xml\n"


def sitemap_xml(db: Session, request: Request) -> str:
    base = base_url(request)
    urls = [f"{base}/"] + [
        f"{base}/epreuve/{eid}"
        for (eid,) in db.query(EpreuveORM.id).filter(EpreuveORM.statut == "publie").order_by(EpreuveORM.annee.desc()).limit(5000)
    ]
    corps = "".join(f"<url><loc>{html.escape(u)}</loc></url>" for u in urls)
    return f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{corps}</urlset>'
