"""Le texte du prompt et les images jointes viennent du MÊME contexte borné (MAX_CONTEXT_CHARS)."""
from __future__ import annotations

import asyncio

META = {"matiere": "Mathématiques", "classe": "terminale", "niveau": "SECONDAIRE", "evaluation": "BAC", "annee": "2024"}


def _lancer(monkeypatch, contexte: str, flux: bool) -> list[str]:
    from app.core import assistant

    vus: list[str] = []
    monkeypatch.setattr(assistant, "_extract_local_image_paths", lambda md, user_id=None: vus.append(md) or [])
    for cle in ("GEMINI_API_KEY", "GROQ_API_KEY"):
        monkeypatch.delenv(cle, raising=False)
    monkeypatch.setenv("ENV", "dev")

    async def _go():
        if flux:
            return [c async for c in assistant.ask_assistant_stream(META, contexte, "Que représente la figure ?", [])]
        return await assistant.ask_assistant(META, contexte, "Que représente la figure ?", [])

    asyncio.run(_go())
    return vus


def _contexte_long() -> str:
    from app.core.assistant import MAX_CONTEXT_CHARS

    avant = "x" * (MAX_CONTEXT_CHARS - 80)
    return f"{avant} ![figure conservée](/api/files/aaaa1111) {'y' * 200} ![figure coupée](/api/files/bbbb2222)"


def test_les_images_viennent_du_contexte_conserve_reponse_complete(monkeypatch):
    from app.core.assistant import MAX_CONTEXT_CHARS

    vus = _lancer(monkeypatch, _contexte_long(), flux=False)
    assert len(vus) == 1
    assert len(vus[0]) <= MAX_CONTEXT_CHARS
    assert "aaaa1111" in vus[0]
    assert "bbbb2222" not in vus[0]


def test_les_images_viennent_du_contexte_conserve_flux(monkeypatch):
    vus = _lancer(monkeypatch, _contexte_long(), flux=True)
    assert len(vus) == 1
    assert "aaaa1111" in vus[0] and "bbbb2222" not in vus[0]


def test_contexte_court_inchange(monkeypatch):
    court = "Énoncé ![schéma](/api/files/cccc3333) fin"
    assert _lancer(monkeypatch, court, flux=False) == [court]
