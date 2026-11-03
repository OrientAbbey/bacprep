"""Cascade des fournisseurs d'IA compatibles OpenAI : Groq → Cloudflare Workers AI → OpenRouter.

Chaque test branche un faux réseau (`httpx.MockTransport`) qui répond selon l'hôte appelé : on vérifie les VRAIES requêtes
construites (adresse, en-tête, modèle, corps), l'ordre d'essai et le repli. Aucun appel réel : qualité des réponses, latence et
disponibilité des modèles gratuits restent à vérifier avec de vrais comptes (docs/DEPLOIEMENT_REVISION.md)."""
from __future__ import annotations

import asyncio
import base64
import json
from pathlib import Path

import httpx
import pytest

PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
HOTES = {"api.groq.com": "Groq", "api.cloudflare.com": "Cloudflare", "openrouter.ai": "OpenRouter"}


@pytest.fixture(autouse=True)
def _env_propre(monkeypatch):
    for var in (
        "GROQ_API_KEY", "GROQ_MODELS", "GROQ_VISION_MODELS", "GROQ_BASE_URL",
        "CLOUDFLARE_API_KEY", "CLOUDFLARE_ACCOUNT_ID", "CLOUDFLARE_MODELS", "CLOUDFLARE_VISION_MODELS", "CLOUDFLARE_BASE_URL",
        "OPENROUTER_API_KEY", "OPENROUTER_MODELS", "OPENROUTER_VISION_MODELS", "OPENROUTER_BASE_URL",
        "GEMINI_ENABLED", "GEMINI_API_KEY",
    ):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("ENV", "dev")


def _tous_configures(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "k-groq")
    monkeypatch.setenv("CLOUDFLARE_API_KEY", "k-cf")
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "compte42")
    monkeypatch.setenv("OPENROUTER_API_KEY", "k-or")


def _reseau(monkeypatch, comportements: dict[str, object]):
    """`comportements[nom]` : un texte (réponse 200 ; flux SSE si `stream`), ou un entier (code d'erreur). Rend la liste des appels."""
    from app.core import assistant

    appels: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        nom = HOTES[request.url.host]
        corps = json.loads(request.content.decode())
        appels.append({
            "nom": nom, "url": str(request.url), "auth": request.headers.get("authorization"),
            "modele": corps["model"], "corps": corps,
        })
        action = comportements.get(nom, 500)
        if isinstance(action, int):
            return httpx.Response(action, json={"error": "indisponible"})
        if corps.get("stream"):
            data = json.dumps({"choices": [{"delta": {"content": action}}]})
            return httpx.Response(200, content=f"data: {data}\n\ndata: [DONE]\n\n".encode())
        return httpx.Response(200, json={"choices": [{"message": {"content": action}}]})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    monkeypatch.setattr(assistant, "_get_http_client", lambda: client)
    return appels


def _image(tmp_path: Path) -> Path:
    p = tmp_path / "figure.png"
    p.write_bytes(base64.b64decode(PNG))
    return p


def _flux(agen) -> list[str]:
    morceaux: list[str] = []

    async def _inner():
        async for c in agen:
            morceaux.append(c)

    asyncio.run(_inner())
    return morceaux


# --- Configuration ---------------------------------------------------------

def test_aucun_fournisseur_configure():
    from app.core import assistant

    assert assistant.cle_ia_configuree() is False
    assert not any(assistant.fournisseur_configure(n) for n in assistant.ORDRE_CASCADE)


def test_cloudflare_exige_la_cle_ET_le_compte(monkeypatch):
    from app.core import assistant

    monkeypatch.setenv("CLOUDFLARE_API_KEY", "k")
    assert assistant.fournisseur_configure("Cloudflare") is False  # pas de compte : adresse introuvable
    assert assistant.cle_ia_configuree() is False
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "abc")
    assert assistant.fournisseur_configure("Cloudflare") is True
    assert assistant.cle_ia_configuree() is True


def test_openrouter_seul_suffit(monkeypatch):
    from app.core import assistant

    monkeypatch.setenv("OPENROUTER_API_KEY", "k")
    assert assistant.cle_ia_configuree() is True


def test_adresse_cloudflare_surchargeable(monkeypatch):
    from app.core import assistant

    monkeypatch.setenv("CLOUDFLARE_API_KEY", "k")
    monkeypatch.setenv("CLOUDFLARE_BASE_URL", "http://127.0.0.1:9100")
    assert assistant.fournisseur_configure("Cloudflare") is True  # le serveur de test n'a pas besoin de compte


# --- Cascade non-streaming -------------------------------------------------

def test_groq_repond_les_autres_ne_sont_pas_appeles(monkeypatch):
    from app.core import assistant

    _tous_configures(monkeypatch)
    appels = _reseau(monkeypatch, {"Groq": "réponse Groq"})
    assert asyncio.run(assistant.call_cascade("salut", [])) == "réponse Groq"
    assert [a["nom"] for a in appels] == ["Groq"]


def test_groq_en_panne_cloudflare_prend_le_relais(monkeypatch):
    from app.core import assistant

    _tous_configures(monkeypatch)
    appels = _reseau(monkeypatch, {"Groq": 500, "Cloudflare": "réponse CF"})
    assert asyncio.run(assistant.call_cascade("salut", [])) == "réponse CF"
    cf = [a for a in appels if a["nom"] == "Cloudflare"]
    assert cf and cf[0]["url"] == "https://api.cloudflare.com/client/v4/accounts/compte42/ai/v1/chat/completions"
    assert cf[0]["auth"] == "Bearer k-cf"
    assert cf[0]["modele"] == "@cf/openai/gpt-oss-20b"
    assert "OpenRouter" not in {a["nom"] for a in appels}


def test_openrouter_en_dernier_et_refuse_les_hotes_qui_collectent(monkeypatch):
    from app.core import assistant

    _tous_configures(monkeypatch)
    appels = _reseau(monkeypatch, {"Groq": 500, "Cloudflare": 500, "OpenRouter": "réponse OR"})
    assert asyncio.run(assistant.call_cascade("salut", [])) == "réponse OR"
    assert [a["nom"] for a in appels][-1] == "OpenRouter"
    assert appels[-1]["url"] == "https://openrouter.ai/api/v1/chat/completions"
    assert appels[-1]["corps"]["provider"] == {"data_collection": "deny"}
    # le réglage de confidentialité n'est envoyé qu'à OpenRouter
    assert all("provider" not in a["corps"] for a in appels if a["nom"] != "OpenRouter")


def test_fournisseurs_non_configures_ignores_sans_requete(monkeypatch):
    from app.core import assistant

    monkeypatch.setenv("OPENROUTER_API_KEY", "k-or")  # seul celui-là
    appels = _reseau(monkeypatch, {"OpenRouter": "seul"})
    assert asyncio.run(assistant.call_cascade("salut", [])) == "seul"
    assert [a["nom"] for a in appels] == ["OpenRouter"]


def test_tous_en_panne_rend_none(monkeypatch):
    from app.core import assistant

    _tous_configures(monkeypatch)
    _reseau(monkeypatch, {})  # tout répond 500
    assert asyncio.run(assistant.call_cascade("salut", [])) is None


def test_modeles_surchargeables_par_fournisseur(monkeypatch):
    from app.core import assistant

    _tous_configures(monkeypatch)
    monkeypatch.setenv("CLOUDFLARE_MODELS", "@cf/a/un,@cf/b/deux")
    appels = _reseau(monkeypatch, {"Groq": 500, "Cloudflare": 500})
    asyncio.run(assistant.call_cascade("salut", []))
    assert [a["modele"] for a in appels if a["nom"] == "Cloudflare"] == ["@cf/a/un", "@cf/b/deux"]


# --- Images ----------------------------------------------------------------

def test_cloudflare_vision_recoit_l_image_en_data_uri(monkeypatch, tmp_path):
    from app.core import assistant

    _tous_configures(monkeypatch)
    appels = _reseau(monkeypatch, {"Groq": 500, "Cloudflare": "vu"})
    assert asyncio.run(assistant.call_cascade("Décris", [_image(tmp_path)])) == "vu"
    cf = [a for a in appels if a["nom"] == "Cloudflare"][0]
    assert cf["modele"] == "@cf/meta/llama-3.2-11b-vision-instruct"  # le modèle de vision passe en premier
    contenu = cf["corps"]["messages"][0]["content"]
    assert isinstance(contenu, list) and contenu[1]["image_url"]["url"].startswith("data:image/png;base64,")


def test_openrouter_sans_modele_de_vision_recoit_la_note_pas_l_image(monkeypatch, tmp_path):
    from app.core import assistant

    monkeypatch.setenv("OPENROUTER_API_KEY", "k")
    appels = _reseau(monkeypatch, {"OpenRouter": "texte"})
    asyncio.run(assistant.call_cascade("Décris", [_image(tmp_path)]))
    contenu = appels[0]["corps"]["messages"][0]["content"]
    assert isinstance(contenu, str) and "images" in contenu and "Décris" in contenu


def test_openrouter_vision_declaree_par_la_configuration(monkeypatch, tmp_path):
    from app.core import assistant

    monkeypatch.setenv("OPENROUTER_API_KEY", "k")
    monkeypatch.setenv("OPENROUTER_VISION_MODELS", "vendeur/modele-vision:free")
    appels = _reseau(monkeypatch, {"OpenRouter": "vu"})
    asyncio.run(assistant.call_cascade("Décris", [_image(tmp_path)]))
    assert appels[0]["modele"] == "vendeur/modele-vision:free"
    assert isinstance(appels[0]["corps"]["messages"][0]["content"], list)


def test_description_de_figure_n_essaie_jamais_un_modele_texte_seul(monkeypatch, tmp_path):
    """`vision_seulement` : OpenRouter n'a pas de modèle de vision par défaut → aucune requête (une description inventée serait pire)."""
    from app.core import assistant

    monkeypatch.setenv("OPENROUTER_API_KEY", "k")
    appels = _reseau(monkeypatch, {"OpenRouter": "inventé"})
    assert asyncio.run(assistant.call_cascade("Décris", [_image(tmp_path)], vision_seulement=True)) is None
    assert appels == []


# --- Streaming -------------------------------------------------------------

def test_flux_groq_en_panne_cloudflare_cede_le_flux(monkeypatch):
    from app.core import assistant

    _tous_configures(monkeypatch)
    appels = _reseau(monkeypatch, {"Groq": 500, "Cloudflare": "bonjour"})
    assert _flux(assistant.stream_cascade("salut", [])) == ["bonjour"]
    assert [a["nom"] for a in appels] == ["Groq", "Cloudflare"]
    assert appels[-1]["corps"]["stream"] is True


def test_flux_openrouter_en_dernier_recours(monkeypatch):
    from app.core import assistant

    _tous_configures(monkeypatch)
    appels = _reseau(monkeypatch, {"OpenRouter": "dernier"})
    assert _flux(assistant.stream_cascade("salut", [])) == ["dernier"]
    assert [a["nom"] for a in appels][-1] == "OpenRouter"


# --- De bout en bout dans l'assistant (ask_assistant / flux) ---------------

def test_ask_assistant_utilise_la_cascade(monkeypatch):
    from app.core import assistant

    _tous_configures(monkeypatch)
    _reseau(monkeypatch, {"Groq": 500, "Cloudflare": 500, "OpenRouter": "secours"})
    rep = asyncio.run(assistant.ask_assistant({"matiere": "Maths"}, "", "2+2 ?", []))
    assert rep == "secours"


def test_ask_assistant_stream_utilise_la_cascade(monkeypatch):
    from app.core import assistant

    _tous_configures(monkeypatch)
    _reseau(monkeypatch, {"Groq": 500, "Cloudflare": "en flux"})
    assert "".join(_flux(assistant.ask_assistant_stream({"matiere": "Maths"}, "", "2+2 ?", []))) == "en flux"


def test_prod_tous_en_panne_erreur_franche(monkeypatch):
    from app.core import assistant

    monkeypatch.setenv("ENV", "prod")
    _tous_configures(monkeypatch)
    _reseau(monkeypatch, {})
    with pytest.raises(assistant.FournisseursIndisponiblesError):
        asyncio.run(assistant.ask_assistant({"matiere": "Maths"}, "", "2+2 ?", []))


def test_assistant_admin_utilise_la_cascade(monkeypatch):
    from app.core import admin_agent

    _tous_configures(monkeypatch)
    _reseau(monkeypatch, {"Groq": 500, "Cloudflare": 500, "OpenRouter": "admin ok"})
    assert asyncio.run(admin_agent.complete_text("bonjour")) == "admin ok"
