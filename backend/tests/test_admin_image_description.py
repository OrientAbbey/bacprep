"""Proposition de description d'une figure (texte alternatif) : réservée aux admins, rien n'est écrit, texte sûr pour Markdown."""
from __future__ import annotations

import io

import pytest


def _png() -> bytes:
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (120, 80), (200, 30, 30)).save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture()
def image_id(admin, epreuve_gratuite):
    r = admin.post(
        f"/api/admin/epreuves/{epreuve_gratuite}/images",
        files={"file": ("fig.png", _png(), "image/png")},
        data={"cible": "sujet"},
    )
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _url(eid: str, iid: str) -> str:
    return f"/api/admin/epreuves/{eid}/images/{iid}/description"


def _metadonnees_persistantes(epreuve: dict) -> dict:
    """Ignore les jetons d'URL régénérés à chaque lecture de l'épreuve."""
    resultat = dict(epreuve)
    resultat["assets"] = [
        {cle: valeur for cle, valeur in asset.items() if cle != "url"}
        for asset in epreuve.get("assets", [])
    ]
    return resultat


def _fournisseurs(monkeypatch, gemini=None, groq=None):
    from app.core import assistant

    vus: dict = {"gemini": [], "groq": [], "groq_vision_seulement": []}

    async def _g(prompt, paths):
        vus["gemini"].append((prompt, [p.name for p in paths]))
        return gemini

    async def _q(prompt, paths, vision_seulement=False):
        vus["groq"].append((prompt, [p.name for p in paths]))
        vus["groq_vision_seulement"].append(vision_seulement)
        return groq

    monkeypatch.setattr(assistant, "_call_gemini", _g)
    monkeypatch.setattr(assistant, "_call_groq", _q)
    return vus


def test_reserve_aux_administrateurs(client, eleve, epreuve_gratuite, image_id):
    assert client.post(_url(epreuve_gratuite, image_id)).status_code == 401
    assert eleve.post(_url(epreuve_gratuite, image_id)).status_code == 401


def test_description_proposee_par_gemini_sans_rien_ecrire(admin, epreuve_gratuite, image_id, monkeypatch):
    vus = _fournisseurs(monkeypatch, gemini="Triangle ABC rectangle en A, AB = 3 cm, AC = 4 cm.")
    avant = admin.get(f"/api/admin/epreuves/{epreuve_gratuite}").json()
    r = admin.post(_url(epreuve_gratuite, image_id))
    assert r.status_code == 200, r.text
    assert r.json() == {"description": "Triangle ABC rectangle en A, AB = 3 cm, AC = 4 cm."}
    assert len(vus["gemini"]) == 1 and len(vus["gemini"][0][1]) == 1  # UNE image jointe
    assert "DESCRIPTION DE FIGURE" in vus["gemini"][0][0] and "N'invente rien" in vus["gemini"][0][0]
    assert vus["groq"] == []  # Gemini a répondu : pas de second appel
    apres = admin.get(f"/api/admin/epreuves/{epreuve_gratuite}").json()
    assert _metadonnees_persistantes(apres) == _metadonnees_persistantes(avant)  # la proposition n'écrit RIEN dans l'épreuve


def test_repli_sur_groq_si_gemini_ne_repond_pas(admin, epreuve_gratuite, image_id, monkeypatch):
    vus = _fournisseurs(monkeypatch, gemini=None, groq="Courbe croissante passant par l'origine.")
    r = admin.post(_url(epreuve_gratuite, image_id))
    assert r.json()["description"] == "Courbe croissante passant par l'origine."
    assert len(vus["gemini"]) == 1 and len(vus["groq"]) == 1
    assert vus["groq_vision_seulement"] == [True]  # jamais de modèle texte seul : il inventerait la description


def test_consigne_en_anglais_selon_accept_language(admin, epreuve_gratuite, image_id, monkeypatch):
    vus = _fournisseurs(monkeypatch, gemini="A right triangle.")
    admin.post(_url(epreuve_gratuite, image_id), headers={"Accept-Language": "en"})
    assert "EXAM FIGURE DESCRIPTION" in vus["gemini"][0][0]


def test_texte_sur_pour_markdown(admin, epreuve_gratuite, image_id, monkeypatch):
    _fournisseurs(monkeypatch, gemini="Ligne un\n\nligne [deux]   avec  espaces " + "x" * 700)
    d = admin.post(_url(epreuve_gratuite, image_id)).json()["description"]
    assert "\n" not in d and "[" not in d and "]" not in d and "  " not in d
    assert d.startswith("Ligne un ligne (deux) avec espaces")
    assert len(d) <= 600 and d.endswith("…")


def test_aucun_fournisseur_503_jamais_de_description_simulee(admin, epreuve_gratuite, image_id, monkeypatch):
    _fournisseurs(monkeypatch, gemini=None, groq=None)
    r = admin.post(_url(epreuve_gratuite, image_id))
    assert r.status_code == 503
    r_en = admin.post(_url(epreuve_gratuite, image_id), headers={"Accept-Language": "en"})
    assert r_en.json()["detail"] == "The AI assistant is temporarily unavailable"


def test_reponse_vide_du_modele_503(admin, epreuve_gratuite, image_id, monkeypatch):
    _fournisseurs(monkeypatch, gemini="   \n ")
    assert admin.post(_url(epreuve_gratuite, image_id)).status_code == 503


def test_image_inconnue_ou_d_une_autre_epreuve_404(admin, epreuve_gratuite, epreuve_payante, image_id, monkeypatch):
    _fournisseurs(monkeypatch, gemini="x")
    assert admin.post(_url(epreuve_gratuite, "inexistante")).status_code == 404
    assert admin.post(_url(epreuve_payante, image_id)).status_code == 404  # l'image appartient à l'autre épreuve
