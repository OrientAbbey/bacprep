"""Messages d'erreur HTTP : traduits selon Accept-Language, sans en oublier."""
from __future__ import annotations

import glob
import json
import re
from pathlib import Path

from app.core.messages import EN, traduire

APP = Path(__file__).resolve().parents[1] / "app"


def _messages_statiques() -> set[str]:
    """Tous les détails statiques de `HTTPException(code, "texte")` des routeurs et du coeur, ainsi que les messages des
    limiteurs (`SlidingWindowLimiter(message="…")` et sa valeur par défaut) : ils finissent eux aussi dans un `detail` 429
    que le gestionnaire d'erreurs traduit selon Accept-Language."""
    trouves: set[str] = set()
    for f in glob.glob(str(APP / "routers" / "*.py")) + glob.glob(str(APP / "core" / "*.py")):
        source = Path(f).read_text(encoding="utf-8")
        for m in re.finditer(r'\bmessage(?::\s*str)?\s*=\s*"((?:[^"\\\n]|\\.)*)"', source):
            trouves.add(json.loads('"' + m.group(1) + '"'))
        for m in re.finditer(r'HTTPException\(\s*(?:status_code=)?\d{3},\s*(?:detail=)?\(?\s*("(?:[^"\\\n]|\\.)*"(?:\s*\n\s*"(?:[^"\\\n]|\\.)*")*)', source):
            parts = re.findall(r'"((?:[^"\\\n]|\\.)*)"', m.group(1))
            trouves.add("".join(json.loads('"' + p + '"') for p in parts))
    return trouves


def test_aucun_message_statique_sans_traduction():
    manquants = sorted(_messages_statiques() - set(EN))
    assert not manquants, f"Messages sans version anglaise dans core/messages.py : {manquants}"


def test_aucune_entree_orpheline():
    orphelines = sorted(set(EN) - _messages_statiques())
    assert not orphelines, f"Entrées de core/messages.py qui ne correspondent à aucun message du code : {orphelines}"


def test_traduire():
    assert traduire("Épreuve introuvable", "en") == "Exam not found"
    assert traduire("Épreuve introuvable", "en-GB,en;q=0.9") == "Exam not found"
    assert traduire("Épreuve introuvable", "fr") == "Épreuve introuvable"
    assert traduire("Épreuve introuvable", None) == "Épreuve introuvable"
    assert traduire("message inconnu", "en") == "message inconnu"


def test_reponse_http_selon_la_langue(visiteur):
    fr = visiteur.get("/api/epreuves/inexistante")
    en = visiteur.get("/api/epreuves/inexistante", headers={"Accept-Language": "en"})
    assert fr.status_code == en.status_code == 404
    assert fr.json() == {"detail": "Épreuve introuvable"}
    assert en.json() == {"detail": "Exam not found"}


def test_en_tetes_et_statut_conserves(visiteur):
    # 401 : le gestionnaire ne doit pas perdre le statut ni transformer le corps
    r = visiteur.get("/api/auth/me", headers={"Accept-Language": "en"})
    assert r.status_code == 401 and r.json() == {"detail": "Not authenticated"}
