"""Frugalité en jetons : images plafonnées, mesure de la consommation, cache des réponses, plafond de jetons par élève.

Faux réseau (`httpx.MockTransport`) : aucun appel réel. Ce que ces tests ne disent PAS : combien de jetons un vrai fournisseur déclare
(les formes `usage` / `x_groq.usage` / `usageMetadata` viennent de leur documentation, non d'un appel), ni la qualité d'une réponse rejouée."""
from __future__ import annotations

import asyncio
import base64
import json
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from fastapi import HTTPException

PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
META = {"matiere": "Maths", "annee": 2024, "filieres": ["C"], "classe": "terminale", "evaluation": "BAC", "lang": "fr"}


@pytest.fixture(autouse=True)
def _env_propre(monkeypatch):
    for var in (
        "GROQ_API_KEY", "GROQ_MODELS", "GROQ_VISION_MODELS", "GROQ_BASE_URL", "CLOUDFLARE_API_KEY", "CLOUDFLARE_ACCOUNT_ID",
        "OPENROUTER_API_KEY", "GEMINI_ENABLED", "GEMINI_API_KEY", "LLM_MAX_IMAGES", "LLM_CACHE_TTL_SECONDS", "LLM_DAILY_TOKENS_PER_USER",
    ):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("ENV", "dev")
    monkeypatch.setenv("GROQ_API_KEY", "k")


def _reseau(monkeypatch, texte="réponse", usage=None, flux_usage=None, flux_coupe=False):
    """Faux Groq. `usage` : dict `usage` d'une réponse complète. `flux_usage` : fragment final d'un flux (clé `usage` ou `x_groq`).
    `flux_coupe` : le flux envoie un fragment puis s'interrompt (ReadError). Rend la liste des corps reçus."""
    from app.core import assistant

    appels: list[dict] = []

    class Coupe(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield ("data: " + json.dumps({"choices": [{"delta": {"content": texte[:3]}}]}) + "\n\n").encode()
            raise httpx.ReadError("coupé")

    def handler(request: httpx.Request) -> httpx.Response:
        corps = json.loads(request.content.decode())
        appels.append(corps)
        if corps.get("stream"):
            if flux_coupe:
                return httpx.Response(200, stream=Coupe())
            lignes = ["data: " + json.dumps({"choices": [{"delta": {"content": texte}}]})]
            if flux_usage:
                lignes.append("data: " + json.dumps(flux_usage))
            return httpx.Response(200, content=("\n\n".join(lignes) + "\n\ndata: [DONE]\n\n").encode())
        data = {"choices": [{"message": {"content": texte}}]}
        if usage:
            data["usage"] = usage
        return httpx.Response(200, json=data)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    monkeypatch.setattr(assistant, "_get_http_client", lambda: client)
    return appels


def _ecritures(monkeypatch) -> list[tuple[str, int]]:
    """Capte ce que la mesure écrirait en base."""
    from app.core import quota

    vues: list[tuple[str, int]] = []
    monkeypatch.setattr(quota, "ajouter", lambda ecritures: vues.extend(ecritures))
    return vues


def _flux(agen) -> list[str]:
    morceaux: list[str] = []

    async def _inner():
        async for c in agen:
            morceaux.append(c)

    asyncio.run(_inner())
    return morceaux


def _demander(question="Comment faire ?", contexte="Exercice 1", historique=None, user="u1"):
    from app.core import assistant

    hist = historique if historique is not None else [{"role": "user", "content": question}]
    return asyncio.run(assistant.ask_assistant(dict(META), contexte, question, hist, user_id=user))


def _demander_flux(question="Comment faire ?", contexte="Exercice 1", user="u1"):
    from app.core import assistant

    return _flux(assistant.ask_assistant_stream(dict(META), contexte, question, [{"role": "user", "content": question}], user_id=user))


# --- Images ----------------------------------------------------------------

def _trois_images(monkeypatch):
    from app.core import assistant

    class Stockage:
        lus: list[str] = []

        def get_bytes(self, cle):
            Stockage.lus.append(cle)
            return base64.b64decode(PNG)

    monkeypatch.setattr(assistant, "_fetch_image_row", lambda fid, uid=None: SimpleNamespace(storage_key=f"cle-{fid}", mime_type="image/png"))
    monkeypatch.setattr(assistant, "get_storage", lambda: Stockage())
    Stockage.lus = []
    md = "Voir ![a](/api/files/imga) puis ![b](/api/files/imgb) et ![c](/api/files/imgc)"
    return md, Stockage


def test_une_seule_image_par_defaut_la_premiere_du_texte(monkeypatch):
    from app.core import assistant

    md, _ = _trois_images(monkeypatch)
    paths = assistant._extract_local_image_paths(md)
    try:
        assert [p.stem for p in paths] == ["imga"]
    finally:
        assistant._cleanup_image_paths(paths)


@pytest.mark.parametrize("valeur,attendu", [("3", 3), ("2", 2), ("0", 0), ("n'importe quoi", 1), ("-4", 0)])
def test_plafond_d_images_reglable(monkeypatch, valeur, attendu):
    from app.core import assistant

    md, _ = _trois_images(monkeypatch)
    monkeypatch.setenv("LLM_MAX_IMAGES", valeur)
    paths = assistant._extract_local_image_paths(md)
    try:
        assert len(paths) == attendu
    finally:
        assistant._cleanup_image_paths(paths)


def test_zero_image_ne_lit_meme_pas_le_stockage(monkeypatch):
    from app.core import assistant

    md, stockage = _trois_images(monkeypatch)
    monkeypatch.setenv("LLM_MAX_IMAGES", "0")
    assert assistant._extract_local_image_paths(md) == []
    assert stockage.lus == []


# --- Mesure ----------------------------------------------------------------

def test_jetons_declares_par_le_fournisseur_reponse_complete(monkeypatch):
    vues = _ecritures(monkeypatch)
    _reseau(monkeypatch, usage={"total_tokens": 321})
    _demander(user="eleve9")
    assert ("tok:Groq", 321) in vues
    assert ("tok:u:eleve9", 321) in vues
    assert not [k for k, _ in vues if k.startswith("tokest:")]


def test_jetons_declares_en_fin_de_flux_forme_groq(monkeypatch):
    vues = _ecritures(monkeypatch)
    _reseau(monkeypatch, flux_usage={"choices": [{"delta": {}}], "x_groq": {"usage": {"total_tokens": 77}}})
    assert _demander_flux() == ["réponse"]
    assert ("tok:Groq", 77) in vues


def test_fragment_d_usage_sans_choix_forme_openrouter(monkeypatch):
    vues = _ecritures(monkeypatch)
    _reseau(monkeypatch, flux_usage={"choices": [], "usage": {"total_tokens": 55}})
    assert _demander_flux() == ["réponse"]  # le fragment sans `choices` ne casse pas le flux
    assert ("tok:Groq", 55) in vues


def test_estimation_quand_le_fournisseur_ne_declare_rien(monkeypatch):
    vues = _ecritures(monkeypatch)
    _reseau(monkeypatch, texte="x" * 400)
    _demander()
    estimes = dict(v for v in vues if v[0] == "tokest:Groq")
    assert estimes["tokest:Groq"] >= 100  # au moins les 400 caractères de réponse / 4
    assert not [k for k, _ in vues if k == "tok:Groq"]  # jamais mélangé aux jetons déclarés


def test_mesure_ecrite_en_base_pour_de_vrai(client, db, monkeypatch):
    """Sans capter `quota.ajouter` : les compteurs arrivent bien dans `llm_usage`, et s'additionnent."""
    from app.core.quota import jetons_du_jour
    from app.db import utc_now
    from app.db_models import LlmUsageORM

    _reseau(monkeypatch, usage={"total_tokens": 100})
    _demander(question="Première ?", user="reel1")
    _demander(question="Seconde ?", user="reel1")
    jour = utc_now().strftime("%Y-%m-%d")
    ligne = db.query(LlmUsageORM).filter(LlmUsageORM.day == jour, LlmUsageORM.user_id == "tok:u:reel1").one()
    assert ligne.n == 200
    assert jetons_du_jour(db, "reel1") == 200


def test_une_panne_de_la_mesure_ne_casse_pas_la_reponse(monkeypatch):
    from app.core import quota

    def casse(_):
        raise RuntimeError("base indisponible")

    monkeypatch.setattr(quota, "ajouter", casse)
    _reseau(monkeypatch, usage={"total_tokens": 5})
    assert _demander() == "réponse"


# --- Cache -----------------------------------------------------------------

def test_meme_premiere_question_servie_par_le_cache(monkeypatch):
    vues = _ecritures(monkeypatch)
    appels = _reseau(monkeypatch, texte="une seule fois")
    assert _demander() == "une seule fois"
    assert _demander() == "une seule fois"
    assert len(appels) == 1
    assert ("cache:miss", 1) in vues and ("cache:hit", 1) in vues


def test_la_question_est_normalisee(monkeypatch):
    appels = _reseau(monkeypatch)
    _demander(question="Comment  FAIRE ?")
    _demander(question="  comment faire ?  ")
    assert len(appels) == 1


def test_passage_ou_classe_differents_pas_de_cache_croise(monkeypatch):
    appels = _reseau(monkeypatch)
    _demander(contexte="Exercice 1")
    _demander(contexte="Exercice 2")
    assert len(appels) == 2


def test_une_question_de_suivi_n_est_jamais_mise_en_cache(monkeypatch):
    """Avec historique, la réponse dépend de la conversation : ni lue ni écrite."""
    appels = _reseau(monkeypatch)
    hist = [{"role": "user", "content": "avant"}, {"role": "assistant", "content": "ok"}, {"role": "user", "content": "et ensuite ?"}]
    _demander(question="et ensuite ?", historique=hist)
    _demander(question="et ensuite ?", historique=hist)
    assert len(appels) == 2


def test_cache_desactivable(monkeypatch):
    monkeypatch.setenv("LLM_CACHE_TTL_SECONDS", "0")
    appels = _reseau(monkeypatch)
    _demander()
    _demander()
    assert len(appels) == 2


def test_cache_expire(monkeypatch):
    from app.core import assistant

    appels = _reseau(monkeypatch)
    monkeypatch.setenv("LLM_CACHE_TTL_SECONDS", "100")
    horloge = {"t": 1000.0}
    monkeypatch.setattr(assistant.time, "monotonic", lambda: horloge["t"])
    _demander()
    horloge["t"] += 99
    _demander()
    assert len(appels) == 1
    horloge["t"] += 2  # 101 s après l'écriture
    _demander()
    assert len(appels) == 2


def test_cache_borne_en_taille(monkeypatch):
    from app.core import assistant

    monkeypatch.setattr(assistant, "CACHE_MAX_ENTREES", 2)
    _reseau(monkeypatch)
    for i in range(5):
        _demander(question=f"question {i}")
    assert len(assistant._cache) == 2


def test_la_cle_depend_des_images_reellement_transmises():
    """Un élève sans accès à une figure (retirée par le paywall) ne doit pas recevoir une réponse calculée avec elle."""
    from app.core import assistant

    avec = assistant._cle_cache(META, "ctx", "q", [{"role": "user"}], [Path("/tmp/figA.png")])
    sans = assistant._cle_cache(META, "ctx", "q", [{"role": "user"}], [])
    autre = assistant._cle_cache(META, "ctx", "q", [{"role": "user"}], [Path("/tmp/figB.png")])
    assert len({avec, sans, autre}) == 3


def test_pas_de_reponse_simulee_dans_le_cache(monkeypatch):
    from app.core import assistant

    monkeypatch.delenv("GROQ_API_KEY")  # aucun fournisseur : mode démonstration (hors production)
    _reseau(monkeypatch)
    assert "Mode démonstration" in _demander()
    assert len(assistant._cache) == 0


def test_flux_complet_puis_rejoue_en_un_fragment(monkeypatch):
    appels = _reseau(monkeypatch, texte="réponse en flux")
    assert _demander_flux() == ["réponse en flux"]
    assert _demander_flux() == ["réponse en flux"]
    assert len(appels) == 1


def test_flux_interrompu_n_est_jamais_rejoue(monkeypatch):
    from app.core import assistant

    appels = _reseau(monkeypatch, texte="abcdef", flux_coupe=True)
    premier = _demander_flux()
    assert premier == ["abc"]  # réponse partielle cédée telle quelle (compromis connu)
    assert len(assistant._cache) == 0
    _demander_flux()
    assert len(appels) == 2  # la 2e question refait un vrai appel


def test_le_cache_est_partage_entre_flux_et_reponse_complete(monkeypatch):
    appels = _reseau(monkeypatch, texte="partagée")
    _demander_flux()
    assert _demander() == "partagée"
    assert len(appels) == 1


# --- Plafond de jetons par élève -------------------------------------------

def test_plafond_de_jetons_refuse_apres_depassement(client, db, monkeypatch):
    from app.core import quota

    monkeypatch.setenv("LLM_DAILY_TOKENS_PER_USER", "1000")
    quota.consume(db, "gros")  # rien consommé : passe
    quota.ajouter([("tok:u:gros", 1500)])
    with pytest.raises(HTTPException) as exc:
        quota.consume(db, "gros")
    assert exc.value.status_code == 429
    quota.consume(db, "autre")  # un autre élève n'est pas concerné


def test_plafond_de_jetons_desactive_par_defaut(client, db):
    from app.core import quota

    quota.ajouter([("tok:u:inf", 10**9)])
    quota.consume(db, "inf")


def test_question_refusee_par_le_plafond_de_jetons_ne_consomme_pas_de_question(client, db, monkeypatch):
    from app.core import quota
    from app.db import utc_now
    from app.db_models import LlmUsageORM

    monkeypatch.setenv("LLM_DAILY_TOKENS_PER_USER", "10")
    quota.ajouter([("tok:u:q1", 50)])
    with pytest.raises(HTTPException):
        quota.consume(db, "q1")
    ligne = db.query(LlmUsageORM).filter(LlmUsageORM.day == utc_now().strftime("%Y-%m-%d"), LlmUsageORM.user_id == "q1").one_or_none()
    assert ligne is None


def test_message_du_plafond_de_jetons_a_sa_version_anglaise():
    from app.core.messages import traduire

    fr = "Tu as atteint ta limite quotidienne d'utilisation de l'assistant — reviens demain."
    assert traduire(fr, "en") != fr
    assert "daily" in traduire(fr, "en")


# --- Diagnostic admin ------------------------------------------------------

def test_diagnostic_ia_reserve_aux_administrateurs(client, eleve):
    assert client.get("/api/admin/diagnostic/ia").status_code == 401
    assert eleve.get("/api/admin/diagnostic/ia").status_code == 401


def test_diagnostic_ia_montre_la_consommation_du_jour(admin, monkeypatch):
    from app.core import quota

    quota.ajouter([("tok:Groq", 1200), ("tok:Cloudflare", 300), ("tokest:OpenRouter", 80), ("tok:u:x", 999), ("cache:hit", 3), ("cache:miss", 7)])
    monkeypatch.setenv("LLM_MAX_IMAGES", "2")
    monkeypatch.setenv("GROQ_API_KEY", "k")
    corps = admin.get("/api/admin/diagnostic/ia").json()
    assert corps["jetons_declares_par_fournisseur"]["Groq"] >= 1200
    assert corps["jetons_declares_par_fournisseur"]["Cloudflare"] >= 300
    assert "u:x" not in corps["jetons_declares_par_fournisseur"]  # les compteurs par élève ne sont pas listés comme un fournisseur
    assert corps["jetons_estimes_par_fournisseur"]["OpenRouter"] >= 80
    assert corps["cache"]["succes"] >= 3 and corps["cache"]["echecs"] >= 7
    assert corps["reglages"]["images_max_par_question"] == 2
    assert corps["reglages"]["fournisseurs_configures"] == ["Groq"]
