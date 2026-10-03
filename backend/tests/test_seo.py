"""SEO : aperçus de partage injectés côté serveur, robots.txt, sitemap.xml."""
from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import main as app_main

INDEX = (
    '<html><head><title>Copies &amp; Corrigés — BacPrep Cameroun</title>'
    '<meta name="description" content="x" />'
    '<meta property="og:title" content="x" /><meta property="og:description" content="x" />'
    '<meta property="og:image" content="/og-image.png" /></head><body></body></html>'
)


@pytest.fixture()
def seo_client(client, tmp_path, monkeypatch):
    """Client sur une application qui sert un faux frontend/dist : on teste
    les fonctions SEO directement avec une vraie requête Starlette."""
    from starlette.requests import Request

    def make(path="/", host="bacprep.test"):
        return Request({"type": "http", "method": "GET", "path": path, "headers": [(b"host", host.encode())],
                        "scheme": "https", "server": (host, 443), "query_string": b""})
    return make


def test_index_image_partage_absolue(seo_client):
    from app.core import seo

    html = seo.render_index(INDEX, seo_client())
    assert 'content="https://bacprep.test/og-image.png"' in html


def test_index_epreuve_titre_et_description(seo_client, db, epreuve_gratuite):
    from app.core import seo

    e = seo.published_epreuve(db, epreuve_gratuite)
    assert e is not None
    html = seo.render_index(INDEX, seo_client(), e)
    assert f"<title>{e.matiere} {e.annee}" in html and "Copies &amp; Corrigés" in html
    assert "Sujet et corrigé" in html


def test_epreuve_non_publiee_ou_inconnue_pas_de_meta(db, client):
    from app.core import seo

    assert seo.published_epreuve(db, "inexistante") is None


def test_robots_et_sitemap(seo_client, db, epreuve_gratuite, monkeypatch):
    from app.core import seo

    r = seo.robots_txt(seo_client())
    assert "Disallow: /api/" in r and "https://bacprep.test/sitemap.xml" in r
    xml = seo.sitemap_xml(db, seo_client())
    assert f"https://bacprep.test/epreuve/{epreuve_gratuite}" in xml and xml.startswith("<?xml")
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://exemple.cm/")
    assert "https://exemple.cm/sitemap.xml" in seo.robots_txt(seo_client())


def test_html_echappe(seo_client, db, epreuve_gratuite):
    from app.core import seo

    e = seo.published_epreuve(db, epreuve_gratuite)
    e.matiere = '<script>alert(1)</script>'
    html = seo.render_index(INDEX, seo_client(), e)
    assert "<script>alert(1)</script>" not in html and "&lt;script&gt;" in html
    db.rollback()
