"""Gemini est OPTIONNEL (désactivé par défaut) ; les images passent par les modèles de vision Groq ; une description d'image n'utilise
que des modèles de vision."""
from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from app.core import assistant

META = {"matiere": "Mathématiques", "classe": "terminale", "niveau": "SECONDAIRE", "evaluation": "BAC", "annee": "2024"}


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    for k in ("GEMINI_API_KEY", "GEMINI_ENABLED", "GROQ_API_KEY", "GROQ_MODELS", "GROQ_VISION_MODELS"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("ENV", "dev")


# ---------- activation ----------
@pytest.mark.parametrize(
    ("cle", "drapeau", "attendu"),
    [("k", None, False), (None, "true", False), ("k", "false", False), ("k", "", False), ("k", "true", True), ("k", "1", True), ("k", "ON", True)],
)
def test_gemini_actif_seulement_si_active_ET_cle(monkeypatch, cle, drapeau, attendu):
    if cle:
        monkeypatch.setenv("GEMINI_API_KEY", cle)
    if drapeau is not None:
        monkeypatch.setenv("GEMINI_ENABLED", drapeau)
    assert assistant.gemini_actif() is attendu


def test_une_cle_gemini_seule_ne_compte_pas_comme_fournisseur(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    assert assistant.cle_ia_configuree() is False
    monkeypatch.setenv("GEMINI_ENABLED", "true")
    assert assistant.cle_ia_configuree() is True
    monkeypatch.delenv("GEMINI_API_KEY")
    monkeypatch.delenv("GEMINI_ENABLED")
    monkeypatch.setenv("GROQ_API_KEY", "g")
    assert assistant.cle_ia_configuree() is True


def _espion(monkeypatch):
    appels: list[tuple[str, list | None]] = []

    async def _faux(nom, message, key_env, models=None):
        appels.append((nom, models))
        return "réponse"

    monkeypatch.setattr(assistant, "_call_provider", _faux)
    return appels


def test_gemini_jamais_appele_par_defaut_meme_avec_une_cle(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    monkeypatch.setenv("GROQ_API_KEY", "g")
    appels = _espion(monkeypatch)
    rep = asyncio.run(assistant.ask_assistant(META, "Énoncé", "Question ?", []))
    assert rep and [n for n, _ in appels] == ["Groq"]


def test_gemini_appele_en_premier_quand_on_l_active(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    monkeypatch.setenv("GEMINI_ENABLED", "true")
    monkeypatch.setenv("GROQ_API_KEY", "g")
    appels = _espion(monkeypatch)
    asyncio.run(assistant.ask_assistant(META, "Énoncé", "Question ?", []))
    assert [n for n, _ in appels] == ["Gemini"]  # a répondu : pas de second appel


def test_flux_sans_gemini_actif_ne_produit_rien_de_gemini(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "k")

    async def _go():
        return [c async for c in assistant._stream_gemini("p", [])]

    assert asyncio.run(_go()) == []


# ---------- images : modèles de vision Groq ----------
def test_les_modeles_de_vision_passent_en_premier_meme_absents_de_GROQ_MODELS(monkeypatch):
    monkeypatch.setenv("GROQ_MODELS", "openai/gpt-oss-20b,openai/gpt-oss-120b")  # AUCUN modèle de vision déclaré
    img = [Path("/tmp/x.png")]
    ordre = assistant._groq_models_ordonnes(img)
    assert ordre[0] == "qwen/qwen3.8-27b"
    assert ordre[1:] == ["openai/gpt-oss-20b", "openai/gpt-oss-120b"]
    assert assistant._groq_models_ordonnes([]) == ["openai/gpt-oss-20b", "openai/gpt-oss-120b"]  # sans image : inchangé


def test_GROQ_VISION_MODELS_choisit_les_modeles_et_leur_ordre(monkeypatch):
    monkeypatch.setenv("GROQ_VISION_MODELS", "vision/b, vision/a")
    ordre = assistant._groq_models_ordonnes([Path("/tmp/x.png")])
    assert ordre[:2] == ["vision/b", "vision/a"]


# ---------- description : vision seulement ----------
def _image_factice(monkeypatch):
    async def _paths(md, user_id):
        return [Path("/tmp/fig.png")]

    monkeypatch.setattr(assistant, "_extract_local_image_paths_async", _paths)
    monkeypatch.setattr(assistant, "_cleanup_image_paths", lambda p: None)


def test_description_n_essaie_que_des_modeles_de_vision(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "g")
    monkeypatch.setenv("GROQ_MODELS", "openai/gpt-oss-20b,qwen/qwen3.8-27b,openai/gpt-oss-120b")
    _image_factice(monkeypatch)
    appels = _espion(monkeypatch)
    assert asyncio.run(assistant.decrire_image("abc")) == "réponse"
    assert appels == [("Groq", ["qwen/qwen3.8-27b"])]  # ni gpt-oss-20b ni gpt-oss-120b : ils ne voient pas l'image


def test_description_sans_modele_de_vision_disponible_echoue_franchement(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "g")
    _image_factice(monkeypatch)
    vus: list = []

    async def _rien(nom, message, key_env, models=None):
        vus.append(models)
        return None  # le modèle de vision est en panne ou limité

    monkeypatch.setattr(assistant, "_call_provider", _rien)
    with pytest.raises(assistant.FournisseursIndisponiblesError):
        asyncio.run(assistant.decrire_image("abc"))
    assert vus == [["qwen/qwen3.8-27b"]]  # aucun repli sur un modèle texte seul qui inventerait la description


def test_description_sans_gemini_actif_utilise_groq_vision(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "k")  # clé présente mais Gemini non activé
    monkeypatch.setenv("GROQ_API_KEY", "g")
    _image_factice(monkeypatch)
    appels = _espion(monkeypatch)
    asyncio.run(assistant.decrire_image("abc"))
    assert [n for n, _ in appels] == ["Groq"]
