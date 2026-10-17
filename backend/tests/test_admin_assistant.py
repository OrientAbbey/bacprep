"""Tests du tiroir assistant admin : protection admin, forme du flux SSE,
prompt avec contexte d'épreuve (troncature), comportement sans clé (mode
démonstration) et non-persistance des conversations."""
from __future__ import annotations

from conftest import evenements_sse


def _flux(client, payload: dict) -> list[dict]:
    return evenements_sse(client.post("/api/admin/assistant/ask", json=payload))


# ---------- Protection admin ----------

def test_requires_admin_session(client):
    """Sans session admin : 401 (visiteur et élève simple confondus)."""
    r = client.post("/api/admin/assistant/ask", json={"question": "Relis ce sujet"})
    assert r.status_code == 401


def test_requires_admin_session_non_admin(eleve):
    r = eleve.post("/api/admin/assistant/ask", json={"question": "Relis ce sujet"})
    assert r.status_code == 401


# ---------- Flux SSE ----------

def test_flux_sse_chunks_puis_done_sans_persistance(admin, monkeypatch):
    """Sans clé LLM configurée, le flux cède un fragment « mode
    démonstration » puis `done` avec `conversation: null` (éphémère : rien
    n'est persisté — la réponse ne contient jamais d'objet conversation)."""
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    events = _flux(admin, {"question": "Relis ce sujet", "epreuve": {"matiere": "Mathématiques"}})
    assert any(e["type"] == "chunk" and "Mode démonstration" in e["text"] for e in events), events
    done = [e for e in events if e["type"] == "done"]
    assert len(done) == 1
    assert done[0]["conversation"] is None
    assert not any(e["type"] == "error" for e in events)


def test_flux_refuse_question_vide(admin):
    r = admin.post("/api/admin/assistant/ask", json={"question": "   "})
    assert r.status_code == 422


# ---------- Prompt avec contexte d'épreuve ----------

def test_build_admin_prompt_contient_meta_et_contenu():
    from app.core.admin_assistant import build_admin_prompt

    prompt = build_admin_prompt(
        {
            "matiere": "Mathématiques",
            "classe": "terminale",
            "evaluation": "BAC",
            "annee": "2024",
            "filieres": ["C", "D"],
            "statut": "publie",
            "gratuit": True,
            "contenu_markdown": "# Sujet\n\nRésoudre $x^2 = 4$.",
            "corrige_markdown": "# Corrigé\n\n$x = \\pm 2$.",
        },
        "Peux-tu reformuler ?",
        [{"role": "user", "content": "Peux-tu reformuler ?"}],
    )
    assert "assistant du back-office" in prompt
    assert "Mathématiques" in prompt and "terminale" in prompt
    assert "BAC 2024" in prompt
    assert "SUJET 1 — AFFICHÉ (Markdown brut)" in prompt
    assert "CORRIGÉ 1 — AFFICHÉ (Markdown brut)" in prompt
    assert "$x^2 = 4$" in prompt
    # La question finale n'est pas dupliquée dans l'historique.
    assert prompt.count("Peux-tu reformuler ?") == 1
    # Règle strictes de format présentes (héritées de l'assistant élève).
    assert "$...$" in prompt and "$$...$$" in prompt


def test_build_admin_prompt_tronque_le_contenu():
    from app.core.admin_assistant import build_admin_prompt

    long = "# Sujet\n\n" + ("paragraphe de contrôle " * 2000)
    prompt = build_admin_prompt(
        {"matiere": "M", "annee": "2024", "contenu_markdown": long},
        "Ta question ?",
        [{"role": "user", "content": "Ta question ?"}],
        max_context_chars=500,
    )
    # Le contenu tronqué (en-tête, marqueur compris) respecte le plafond (500).
    debut = prompt.index("--- SUJET 1 — AFFICHÉ (Markdown brut) ---")
    section = prompt[debut:].split("\n\n--- CORRIGÉ 1")[0]
    assert len(section) <= 500
    assert "tronqué" in section


def test_build_admin_prompt_epreuve_vide_et_sans_historique():
    from app.core.admin_assistant import build_admin_prompt

    prompt = build_admin_prompt({}, "Reformule", [])
    assert "(épreuve vide" in prompt
    assert prompt.strip().endswith("Admin : Reformule")


# ---------- Mode démo (aucune clé) ----------

def test_mode_demo_sans_cle(admin, monkeypatch):
    """Sans GEMINI_API_KEY ni GROQ_API_KEY (et avec le LLM mocké), le flux
    retombe sur le mode démonstration — l'endpoint reste sain et termine."""
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    events = _flux(admin, {"question": "Reformule", "epreuve": {"matiere": "Physique"}})
    assert any(e["type"] == "chunk" and "Mode démonstration" in e["text"] for e in events)
    assert events[-1]["type"] == "done"

# ---------- Édition directe : tous les sujets, plafond admin, consignes `edit` ----------

def _ep(**kw):
    base = {"matiere": "M", "annee": "2024", "classe": "terminale", "evaluation": "BAC"}
    base.update(kw)
    return base


def test_prompt_expose_tous_les_sujets_avec_rang_et_sujet_affiche():
    from app.core.admin_assistant import build_admin_prompt

    prompt = build_admin_prompt(
        _ep(
            sujets=[
                {"index": 0, "contenu_markdown": "PREMIER sujet", "corrige_markdown": "corrigé un"},
                {"index": 5, "contenu_markdown": "SECOND sujet", "corrige_markdown": ""},
                {"index": 7, "contenu_markdown": "TROISIÈME sujet", "corrige_markdown": "corrigé trois"},
            ],
            sujet_actif=2,
            # champs à plat : sujet principal ; ils ne doivent PAS masquer `sujets`
            contenu_markdown="PREMIER sujet",
        ),
        "Corrige",
        [],
    )
    assert "3 sujet(s)" in prompt and "le sujet n°2 est AFFICHÉ" in prompt
    for titre in ("SUJET 1 (Markdown brut)", "SUJET 2 — AFFICHÉ (Markdown brut)", "SUJET 3 (Markdown brut)", "CORRIGÉ 3 (Markdown brut)"):
        assert f"--- {titre} ---" in prompt
    assert "SECOND sujet" in prompt and "TROISIÈME sujet" in prompt and "corrigé trois" in prompt
    # corrigé vide du sujet 2 : signalé comme vide (l'assistant peut le remplir avec un SEARCH vide)
    assert "--- CORRIGÉ 2 — AFFICHÉ (Markdown brut) ---\n(vide)" in prompt
    # ordre naturel dans le prompt
    assert prompt.index("SUJET 1 (") < prompt.index("CORRIGÉ 1 (") < prompt.index("SUJET 2 —") < prompt.index("SUJET 3 (")


def test_prompt_repli_champs_a_plat_et_sujet_actif_invalide():
    from app.core.admin_assistant import build_admin_prompt

    prompt = build_admin_prompt(_ep(contenu_markdown="A PLAT", corrige_markdown="CORR PLAT", sujet_actif=99), "Q", [])
    assert "1 sujet(s)" in prompt and "SUJET 1 — AFFICHÉ" in prompt and "A PLAT" in prompt and "CORR PLAT" in prompt
    prompt = build_admin_prompt(_ep(sujets=[{"contenu_markdown": "x"}], sujet_actif=True), "Q", [])
    assert "SUJET 1 — AFFICHÉ" in prompt  # un booléen n'est pas un rang


def test_prompt_plafond_admin_depasse_largement_celui_de_l_eleve():
    from app.core.admin_assistant import ADMIN_MAX_CONTEXT_CHARS, build_admin_prompt
    from app.core.assistant import MAX_CONTEXT_CHARS

    assert ADMIN_MAX_CONTEXT_CHARS >= 10 * MAX_CONTEXT_CHARS
    texte = "ligne de sujet numéro 1234\n" * 1000  # ≈ 28 000 caractères
    prompt = build_admin_prompt(_ep(contenu_markdown=texte), "Q", [])
    assert prompt.count("ligne de sujet numéro 1234") == 1000  # entier : aucune troncature
    assert "tronqué : n'y propose" not in prompt.split("Contenu brut de l'épreuve")[1]


def test_prompt_troncature_priorite_sujet_affiche_et_marqueur_explicite():
    from app.core.admin_assistant import build_admin_prompt

    gros = "mot " * 400  # 1 600 caractères
    prompt = build_admin_prompt(
        _ep(
            sujets=[
                {"contenu_markdown": "SUJET-UN " + gros, "corrige_markdown": ""},
                {"contenu_markdown": "SUJET-DEUX " + gros, "corrige_markdown": "CORRIGE-DEUX " + gros},
            ],
            sujet_actif=2,
        ),
        "Q",
        [],
        max_context_chars=2500,
    )
    corps = prompt.split("Contenu brut de l'épreuve")[1]
    assert "SUJET-DEUX" in corps and "CORRIGE-DEUX" in corps  # l'affiché et son corrigé d'abord
    assert "SUJET-UN" not in corps or "tronqué" in corps or "non montré" in corps
    assert "tronqué" in corps or "non montré" in corps  # jamais de coupe silencieuse


def test_prompt_consignes_edit_hunks_et_formulaire_auto():
    from app.core.admin_assistant import build_admin_prompt

    prompt = build_admin_prompt(_ep(), "Q", [])
    assert "```edit sujet N" in prompt and "```edit corrige N" in prompt
    for marque in ("<<<<<<< SEARCH", "=======", ">>>>>>> REPLACE"):
        assert marque in prompt
    assert "N'écris donc JAMAIS le document entier" in prompt
    assert "UNE SEULE fois" in prompt and "VIDE" in prompt
    assert "```modification-form```" in prompt
    assert "modification-sujet" not in prompt  # l'ancien format n'est plus demandé (seulement relu côté client)


def test_validation_sujets_bornes(admin):
    corps = {"question": "Q", "epreuve": {"sujets": [{"contenu_markdown": "x"}] * 31}}
    assert admin.post("/api/admin/assistant/ask", json=corps).status_code == 422
    corps = {"question": "Q", "epreuve": {"sujets": [{"contenu_markdown": "x" * 200_001}]}}
    assert admin.post("/api/admin/assistant/ask", json=corps).status_code == 422
    corps = {"question": "Q", "epreuve": {"sujets": ["pas un objet"]}}
    assert admin.post("/api/admin/assistant/ask", json=corps).status_code == 422
    corps = {"question": "Q", "epreuve": {"sujets": "pas une liste"}}
    assert admin.post("/api/admin/assistant/ask", json=corps).status_code == 422
