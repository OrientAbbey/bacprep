"""Faux serveur LLM compatible OpenAI (/chat/completions), sans dépendance.

Sert aux tests de bout en bout : le backend le contacte comme Groq
(GROQ_BASE_URL=http://127.0.0.1:9100, GROQ_API_KEY=x). Réponses scriptées selon le prompt :
 - assistant élève  → réponse de test (anglaise si le prompt demande l'anglais) ;
 - assistant admin (console) → lecture (```query) puis réponse, ou action proposée (```action) ;
 - Atelier d'exercices (« ### ÉTAPE : … ») → plan JSON, exercices, situation, corrigé (mots-clés [faux-bareme], [formule-cassee], [probleme] dans le thème) ;
 - assistant admin (épreuve) → blocs d'édition `edit sujet N` (hunks SEARCH/REPLACE) selon un mot-clé [edit-…] de la question.
Usage : python scripts_dev/fake_llm.py [port]
"""
from __future__ import annotations

import json
import re
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer


def _question(prompt: str) -> str:
    m = re.search(r"Question de l'admin : (.*)", prompt)
    return (m.group(1) if m else "").lower()


def _hunk(search: str, replace: str) -> str:
    return f"<<<<<<< SEARCH\n{search}\n=======\n{replace}\n>>>>>>> REPLACE"


def reponse_epreuve(prompt: str) -> str | None:
    """Assistant d'édition d'épreuve : un mot-clé [edit-…] dans la dernière question choisit un scénario scripté."""
    if "assistant du back-office" not in prompt:
        return None
    q = prompt.rsplit("\nAdmin : ", 1)[-1].lower()
    if "[edit-vu]" in q:  # renvoie ce que le prompt contient : nombre de sujets, sujet affiché, titres des sections
        n = re.search(r"(\d+) sujet\(s\)", prompt)
        a = re.search(r"le sujet n°(\d+) est AFFICHÉ", prompt)
        titres = re.findall(r"--- (SUJET \d+[^()]*|CORRIGÉ \d+[^()]*)\(Markdown brut\)", prompt)
        return f"Vu : {n.group(1) if n else '?'} sujets ; affiché : {a.group(1) if a else '?'} ; sections : {' / '.join(t.strip() for t in titres)}."
    if "[edit-faute]" in q:
        return "Je corrige la faute.\n```edit sujet 1\n" + _hunk("fonctoin", "fonction") + "\n```\nC'est fait."
    if "[edit-actif]" in q:  # pas de numéro : le sujet affiché
        return "Je corrige le sujet affiché.\n```edit sujet\n" + _hunk("converge", "CONVERGE") + "\n```"
    if "[edit-s2]" in q:
        return ("Je corrige le sujet 2 et j'écris son corrigé.\n```edit sujet 2\n" + _hunk("ERREUR", "CORRIGÉ") + "\n```\n"
                "```edit corrige 2\n" + _hunk("", "# Corrigé 2\n\nRéponse : 4") + "\n```")
    if "[edit-echec]" in q:
        return ("Voici trois changements.\n```edit sujet 1\n" + _hunk("texte qui n'existe pas", "x") + "\n\n"
                + _hunk("La", "LA") + "\n\n" + _hunk("converge", "diverge") + "\n```")
    if "[edit-rang9]" in q:
        return "Je modifie le sujet 9.\n```edit sujet 9\n" + _hunk("a", "b") + "\n```"
    if "[edit-trunc]" in q:  # réponse interrompue : bloc jamais refermé
        return "Je modifie en deux temps.\n```edit sujet 1\n" + _hunk("fonction", "ZZZ") + "\n<<<<<<< SEARCH\nconverge\n=======\nne converge"
    if "[edit-form]" in q:
        return 'Je corrige le formulaire.\n```modification-form\n{"matiere": "Physique", "gratuit": true}\n```'
    if "[ancien]" in q:  # ancien format : texte COMPLET, jamais appliqué automatiquement
        return "Voici le sujet complet.\n```modification-sujet\n# Sujet réécrit\n\nNouveau texte complet.\n```"
    return None


def reponse_atelier(prompt: str) -> str | None:
    """Atelier d'exercices : les consignes commencent par « ### ÉTAPE : … ». Un mot-clé entre crochets dans le THÈME choisit un scénario :
    [faux-bareme] l'exercice 2 se trompe au premier essai (puis se corrige quand le prompt contient « CORRECTION DEMANDÉE ») ;
    [formule-cassee] l'exercice 1 contient une formule illisible ; [probleme] le corrigé signale un problème du sujet."""
    premiere = prompt.split("\n", 1)[0]
    if not premiere.startswith("### ÉTAPE : "):
        return None
    etape = premiere[len("### ÉTAPE : "):].strip()
    repare = "CORRECTION DEMANDÉE" in prompt
    if etape == "plan":
        n = int(re.search(r"PLAN de (\d+) exercice", prompt).group(1))
        exos = ", ".join(f'{{"titre": "Titre {k}", "notions": "notion {k}"}}' for k in range(1, n + 1))
        return f'{{"exercices": [{exos}], "situation": {{"theme": "marché de Douala"}}}}'
    if etape.startswith("exercice"):
        k = int(etape.split()[1])
        pts = re.search(r"Total de l'exercice : ([\d,]+) points", prompt).group(1)
        if "[faux-bareme]" in prompt and k == 2 and not repare:
            return f"Énoncé {k}.\n\n1. Première question de l'exercice {k}. (0,25 pt)\n2. Seconde question de l'exercice {k}. ({pts} pt)"
        formule = " Montrer que $\\frac{1}{$ est défini." if "[formule-cassee]" in prompt and k == 1 else " Calculer $u_1 = 2 u_0 + 1$."
        manque = " La donnée manquante n'est pas fournie." if "[probleme]" in prompt and k == 1 else ""
        return f"Énoncé de l'exercice {k}.\n\n1. Question unique numéro {k}.{formule}{manque} ({pts} pt)"
    if etape.startswith("situation"):
        return "Aminata vend des arachides au marché de Douala.\n\n1. Estimer sa recette de la semaine. (5 pt)"
    if etape.startswith("corrig"):
        n = len(re.findall(r"^### Exercice \d+", prompt, re.MULTILINE))
        exos = "".join(f"### Exercice {k}\nRéponse de l'exercice {k}.\n\n" for k in range(1, n + 1))
        pb = "⚠ PROBLÈME : la recette dépend d'une donnée absente.\n" if "donnée manquante" in prompt else ""
        return f"## PARTIE A\n\n{exos}## PARTIE B\n\n### Situation\nRéponse de la situation.\n{pb}"
    return None


def reponse(prompt: str) -> str:
    atelier = reponse_atelier(prompt)
    if atelier is not None:
        return atelier
    if "DESCRIPTION DE FIGURE D'ÉPREUVE" in prompt or "EXAM FIGURE DESCRIPTION" in prompt:  # texte alternatif d'une figure (admin)
        return "Schéma de test : un cercle de centre O et de rayon 3 cm, avec un point A [sur] le cercle."
    edition = reponse_epreuve(prompt)
    if edition is not None:
        return edition
    if "console d'administration" in prompt:
        q = _question(prompt)
        lu = "Résultats des lectures" in prompt  # présent seulement au tour qui suit une lecture
        if "formule" in q and "5000" in q:
            if not lu:
                return '```query\n{"outil": "formules", "args": {}}\n```'
            m = re.search(r'"id": "([^"]+)"[^{}]*?"nom_fr": "Série complète"', prompt)
            if not m:
                return "Je ne trouve pas la formule « Série complète »."
            return ("Je te propose cette modification :\n```action\n"
                    + json.dumps({"outil": "formule_modifier", "args": {"id": m.group(1), "prix": 5000},
                                  "resume": "Passer « Série complète » à 5000 FCFA"})
                    + "\n```")
        if "combien" in q:
            if not lu:
                return '```query\n{"outil": "stats", "args": {}}\n```'
            return "Bilan de test : la plateforme compte des utilisateurs, des épreuves publiées et des abonnements."
        return "Je suis le faux modèle de test."
    if "test copie" in prompt:  # texte multi-lignes avec indentations : sert au test du bouton « Copier »
        return "Ligne 1\n\n  - élément indenté\n\tTabulation\nLigne finale"
    if "ANGLAIS" in prompt:
        return "Mock answer in English: solve $x^2 + 1 = 5$, so $x = \\pm 2$."
    return "Réponse de test : on résout $x^2 + 1 = 5$, donc $x = \\pm 2$."


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):  # silencieux
        pass

    def do_POST(self):
        corps = json.loads(self.rfile.read(int(self.headers.get("content-length", 0))) or b"{}")
        contenu = corps["messages"][-1]["content"]
        prompt = contenu if isinstance(contenu, str) else " ".join(p.get("text", "") for p in contenu)
        texte = reponse(prompt)
        if corps.get("stream"):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            for mot in re.findall(r"\S+\s*", texte):
                self.wfile.write(f"data: {json.dumps({'choices': [{'delta': {'content': mot}}]})}\n\n".encode())
            self.wfile.write(b"data: [DONE]\n\n")
            return
        data = json.dumps({"choices": [{"message": {"content": texte}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 9100
    HTTPServer(("127.0.0.1", port), Handler).serve_forever()
