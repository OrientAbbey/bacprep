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
