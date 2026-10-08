"""Garde-fou de dérive : toute variable documentée dans backend/.env.example
doit aussi figurer dans render.yaml (et réciproquement, hors PYTHON_VERSION,
propre à Render)."""
from __future__ import annotations

import re
from pathlib import Path

RACINE = Path(__file__).resolve().parents[2]


def _variables_env_example() -> set[str]:
    texte = (RACINE / "backend" / ".env.example").read_text(encoding="utf-8")
    # `NOM=…` ou variable optionnelle commentée `# NOM=…` (majuscules, au moins 3 caractères)
    return set(re.findall(r"^\s*#?\s*([A-Z][A-Z0-9_]{2,})=", texte, flags=re.M))


def _variables_render() -> set[str]:
    texte = (RACINE / "render.yaml").read_text(encoding="utf-8")
    return set(re.findall(r"-\s*key:\s*([A-Z0-9_]+)", texte))


def test_toutes_les_variables_de_env_example_sont_dans_render_yaml():
    manquantes = _variables_env_example() - _variables_render()
    assert not manquantes, f"Variables de .env.example absentes de render.yaml : {sorted(manquantes)}"


def test_render_yaml_sans_variable_inconnue():
    inconnues = _variables_render() - _variables_env_example() - {"PYTHON_VERSION"}
    assert not inconnues, f"Variables de render.yaml non documentées dans .env.example : {sorted(inconnues)}"


def test_ci_definit_les_variables_indispensables():
    """Le workflow CI doit définir lui-même ADMIN_ROOT & co (aucun .env dans le dépôt) et désactiver
    le SSL pour ses conteneurs PostgreSQL."""
    ci = (RACINE / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    haut = ci.split("\njobs:")[0]
    for variable in ("ENV", "ADMIN_ROOT", "ADMIN_TOKEN", "FILE_URL_SECRET", "PAYMENT_WEBHOOK_SECRET"):
        assert re.search(rf"^\s+{variable}:", haut, flags=re.M), f"{variable} absent de l'env global de ci.yml"
    assert ci.count("image: postgres:16") == ci.count("DB_SSLMODE: disable"), "chaque job PostgreSQL doit poser DB_SSLMODE: disable"
