"""Mesure de la qualité de l'Atelier d'exercices (protocole du §8 de docs/GENERATION_EXERCICES_GRATUITE.md). Hors CI : outil d'étude.

Deux temps, séparés par la relecture d'un ENSEIGNANT du programme :

  1. générer un lot de brouillons (30 par défaut : 10 maths, 10 physique-chimie, 10 autres matières) avec le VRAI modèle ;
     écrit, dans le dossier de sortie : un fichier Markdown par brouillon, `lot.html` (lecture avec formules rendues), `fiche_relecture.csv`
     (à remplir par l'enseignant) et `LISEZ_MOI_RELECTEUR.md` (la consigne de notation).

         cd backend && GROQ_API_KEY=... python scripts_dev/lot_atelier.py generer --sortie /tmp/lot1

     Relançable : un brouillon déjà écrit est sauté et les verdicts déjà saisis dans la fiche sont conservés (utile quand le palier gratuit
     limite les jetons par minute : relancer plus tard reprend là où on s'est arrêté). `--seulement 3` pour un premier essai.

  2. après relecture, analyser la fiche remplie :

         python scripts_dev/lot_atelier.py analyser /tmp/lot1/fiche_relecture.csv

     Répartition des verdicts (à comparer à la référence publiée : 68,7 % prêts / 19,4 % à réviser / 11,8 % écartés), temps de relecture contre temps de
     rédaction estimé (la règle du §8 : si relire coûte plus que rédiger, la voie est mauvaise pour cette matière), et les contrôles automatiques
     du serveur ont-ils repéré les brouillons que l'enseignant a rejetés ?

Les thèmes par défaut sont des EXEMPLES à valider avec le programme officiel : `--plan mon_plan.json` (liste d'objets matiere, classe, filieres,
evaluation, theme) les remplace. Les formules ne sont contrôlées ici que par le décompte des `$` : l'enseignant les voit rendues dans `lot.html`."""
from __future__ import annotations

import argparse
import asyncio
import csv
import html
import json
import re
import statistics
import sys
import unicodedata
from pathlib import Path

VERDICTS = {
    "ok": "utilisable tel quel",
    "mineur": "retouches mineures (moins de 5 minutes : coquille, formulation, barème)",
    "majeur": "retouches majeures (erreur de fond mais récupérable)",
    "jeter": "à jeter (mieux vaut réécrire)",
}
_ALIAS = {
    "ok": "ok", "utilisable": "ok", "tel quel": "ok",
    "mineur": "mineur", "mineure": "mineur", "mineurs": "mineur", "mineures": "mineur",
    "majeur": "majeur", "majeure": "majeur", "majeurs": "majeur", "majeures": "majeur",
    "jeter": "jeter", "a jeter": "jeter", "rejeter": "jeter", "ecarte": "jeter",
}
# Référence publiée (collège, GPT-4, Generate–Filter–Edit, 5 634 questions) : prêtes / à réviser / écartées, en %.
REFERENCE = {"prets": 68.74, "a_reviser": 19.42, "ecartes": 11.84}
GROUPE = {"ok": "prets", "mineur": "a_reviser", "majeur": "a_reviser", "jeter": "ecartes"}

COLONNES = ["id", "matiere", "classe", "theme", "fichier", "controles_erreurs", "controles_a_verifier", "probleme_signale_par_ia",
            "verdict", "minutes_relecture", "minutes_redaction_estimee", "remarques"]
COLONNES_SAISIE = ("verdict", "minutes_relecture", "minutes_redaction_estimee", "remarques")


def _item(matiere: str, classe: str, filiere: str, theme: str, evaluation: str = "SEQUENCE") -> dict:
    return {"matiere": matiere, "classe": classe, "filieres": [filiere], "evaluation": evaluation, "theme": theme}


PLAN_PAR_DEFAUT: list[dict] = (
    [_item("Mathématiques", "terminale", "C", t) for t in (
        "Suites numériques : récurrence, monotonie, limites", "Limites et continuité des fonctions", "Dérivation et étude d'une fonction",
        "Fonction logarithme népérien", "Fonction exponentielle", "Nombres complexes : forme algébrique et trigonométrique")]
    + [_item("Mathématiques", "terminale", "D", t) for t in ("Probabilités et dénombrement", "Calcul intégral : primitives et aire")]
    + [_item("Mathématiques", "première", "C", t) for t in ("Équations et inéquations du second degré", "Produit scalaire et géométrie analytique")]
    + [_item("Physique-Chimie", "terminale", "C", t) for t in (
        "Mouvement d'un projectile dans un champ de pesanteur", "Dipôle RC et dipôle RL", "Lois de Newton et mouvement d'un solide",
        "Énergie mécanique et travail d'une force", "Champ magnétique et force de Laplace")]
    + [_item("Physique-Chimie", "terminale", "D", t) for t in (
        "Acides et bases : pH et constante d'acidité", "Dosage acido-basique", "Cinétique chimique", "Chimie organique : alcools et acides carboxyliques",
        "Oscillations mécaniques libres")]
    + [_item("SVT", "terminale", "D", t) for t in ("Génétique : transmission des caractères héréditaires", "Immunologie : défenses de l'organisme", "Reproduction humaine", "Écologie : relations au sein d'un écosystème")]
    + [_item("Histoire", "terminale", "A", t) for t in ("La décolonisation de l'Afrique", "Le Cameroun sous administration étrangère et l'indépendance")]
    + [_item("Géographie", "terminale", "A", t) for t in ("Les activités économiques du Cameroun", "Les villes d'Afrique : croissance et problèmes")]
    + [_item("Éducation à la citoyenneté", "terminale", "A", t) for t in ("Les droits de l'homme et les libertés", "Les institutions de la République du Cameroun")]
)


def slug(texte: str) -> str:
    brut = unicodedata.normalize("NFKD", texte).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", brut.lower()).strip("-")[:40]


def normaliser_verdict(brut: str) -> str | None:
    cle = unicodedata.normalize("NFKD", (brut or "").strip().lower()).encode("ascii", "ignore").decode()
    return _ALIAS.get(cle)


def nombre(brut: str) -> float | None:
    try:
        return float((brut or "").strip().replace(",", ".")) if (brut or "").strip() else None
    except ValueError:
        return None


# --- Fiche de relecture --------------------------------------------------------------------------------------------------

def lire_fiche(chemin: Path) -> list[dict]:
    if not chemin.exists():
        return []
    with chemin.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f, delimiter=";"))


def ecrire_fiche(chemin: Path, lignes: list[dict]) -> None:
    # utf-8-sig + « ; » : s'ouvre correctement dans Excel / LibreOffice en français
    with chemin.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLONNES, delimiter=";", extrasaction="ignore")
        w.writeheader()
        w.writerows(lignes)


def fusionner(existantes: list[dict], nouvelles: list[dict]) -> list[dict]:
    """Met à jour les colonnes de GÉNÉRATION des lignes nouvelles et CONSERVE ce que l'enseignant a déjà saisi (verdict, minutes, remarques)."""
    par_id = {ligne["id"]: dict(ligne) for ligne in existantes}
    for nv in nouvelles:
        ancien = par_id.get(nv["id"], {})
        fusion = {**nv, **{c: ancien.get(c, "") for c in COLONNES_SAISIE}}
        par_id[nv["id"]] = fusion
    return [par_id[k] for k in sorted(par_id)]


# --- Génération du lot ---------------------------------------------------------------------------------------------------

def lire_plan(chemin: str | None) -> list[dict]:
    if not chemin:
        return PLAN_PAR_DEFAUT
    plan = json.loads(Path(chemin).read_text(encoding="utf-8"))
    for i, p in enumerate(plan, 1):
        manque = [c for c in ("matiere", "classe", "theme") if not p.get(c)]
        if manque:
            raise SystemExit(f"Plan invalide : l'élément {i} n'a pas {', '.join(manque)}.")
        p.setdefault("filieres", [])
        p.setdefault("evaluation", "SEQUENCE")
    return plan


def _fichier(i: int, p: dict) -> str:
    return f"{i:02d}-{slug(p['matiere'])}-{slug(p['theme'])[:30]}.md"


def _comptes(controles: list[dict]) -> tuple[int, int, int]:
    erreurs = sum(1 for c in controles if c["niveau"] == "erreur")
    a_verifier = sum(1 for c in controles if c["niveau"] != "erreur" and c["code"] != "probleme_signale")
    problemes = sum(c["params"].get("n", 0) for c in controles if c["code"] == "probleme_signale")
    return erreurs, a_verifier, problemes


async def generer_lot(plan: list[dict], sortie: Path, nb_exercices: int = 3, pause: float = 25.0, debut: int = 1, seulement: int | None = None,
                      afficher=print) -> list[dict]:
    from app.core import generation_exercices as gen

    sortie.mkdir(parents=True, exist_ok=True)
    nouvelles: list[dict] = []
    brouillons: dict[str, dict] = {}
    cibles = [(i, p) for i, p in enumerate(plan, 1) if i >= debut][: seulement if seulement else None]
    for rang, (i, p) in enumerate(cibles):
        fichier = _fichier(i, p)
        chemin = sortie / fichier
        if chemin.exists():
            afficher(f"[{i:02d}/{len(plan)}] déjà généré, sauté : {fichier}")
            continue
        afficher(f"[{i:02d}/{len(plan)}] {p['matiere']} — {p['theme']}")
        meta = {"matiere": p["matiere"], "classe": p["classe"], "evaluation": p.get("evaluation", ""), "filieres": p.get("filieres", [])}
        ligne = {"id": f"{i:02d}", "matiere": p["matiere"], "classe": p["classe"], "theme": p["theme"], "fichier": fichier,
                 "controles_erreurs": "", "controles_a_verifier": "", "probleme_signale_par_ia": "", **{c: "" for c in COLONNES_SAISIE}}
        resultat = None
        async for ev in gen.generer(meta, p["theme"], "", nb_exercices):
            if ev["type"] == "resultat":
                resultat = ev
            elif ev["type"] == "erreur":
                afficher(f"      ÉCHEC à l'étape {ev['etape']} ({ev['code']}) : relance l'outil plus tard, ce brouillon sera repris.")
        if resultat is None:
            ligne["controles_erreurs"] = "ECHEC_GENERATION"
        else:
            e, v, pb = _comptes(resultat["controles"])
            ligne.update(controles_erreurs=e, controles_a_verifier=v, probleme_signale_par_ia=pb)
            entete = f"<!-- id {i:02d} | {p['matiere']} | {p['theme']} | contrôles : {e} erreur(s), {v} à vérifier, {pb} problème(s) signalé(s) par l'IA -->\n"
            chemin.write_text(f"{entete}# SUJET\n\n{resultat['sujet']}\n\n---\n\n# CORRIGÉ\n\n{resultat['corrige']}", encoding="utf-8")
            brouillons[fichier] = {"sujet": resultat["sujet"], "corrige": resultat["corrige"], "controles": resultat["controles"]}
            afficher(f"      ok — {e} erreur(s) de contrôle, {v} à vérifier, {pb} problème(s) signalé(s) par l'IA")
        nouvelles.append(ligne)
        if rang < len(cibles) - 1 and pause > 0:
            await asyncio.sleep(pause)  # les paliers gratuits limitent les jetons PAR MINUTE
        _ecrire_dossier(sortie, nouvelles)  # à chaque brouillon : une interruption (Ctrl-C, panne) ne perd rien
    _ecrire_dossier(sortie, nouvelles)
    return nouvelles


def _ecrire_dossier(sortie: Path, nouvelles: list[dict]) -> None:
    fiche = sortie / "fiche_relecture.csv"
    ecrire_fiche(fiche, fusionner(lire_fiche(fiche), nouvelles))
    (sortie / "LISEZ_MOI_RELECTEUR.md").write_text(CONSIGNE_RELECTEUR, encoding="utf-8")
    (sortie / "lot.html").write_text(page_html(sortie), encoding="utf-8")


# --- Page de lecture -----------------------------------------------------------------------------------------------------

def page_html(sortie: Path) -> str:
    """Une seule page qui montre tous les brouillons AVEC leurs formules rendues (marked + KaTeX, versions épinglées). Hors connexion, le texte brut
    reste lisible : le rendu n'est qu'un plus."""
    sections = []
    for chemin in sorted(sortie.glob("[0-9][0-9]-*.md")):
        brut = chemin.read_text(encoding="utf-8")
        sections.append(
            f'<section id="b{chemin.name[:2]}"><h2>{html.escape(chemin.name)}</h2>'
            f'<pre class="brut">{html.escape(brut)}</pre><script type="text/markdown" class="md">{brut.replace("</", "<\\/")}</script></section>'
        )
    corps = "\n".join(sections) or "<p>Aucun brouillon.</p>"
    return f"""<!doctype html>
<html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Lot de brouillons à relire</title>
<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/katex@0.16.9/dist/katex.min.css">
<style>body{{font:16px/1.5 system-ui,sans-serif;max-width:52rem;margin:0 auto;padding:1rem}}section{{border-top:2px solid #888;margin-top:2rem;padding-top:.5rem}}
pre.brut{{white-space:pre-wrap}}.rendu table{{border-collapse:collapse}}.rendu td,.rendu th{{border:1px solid #888;padding:.2rem .5rem}}</style></head>
<body><h1>Lot de brouillons à relire</h1><p>Notez chaque brouillon dans <code>fiche_relecture.csv</code> (voir <code>LISEZ_MOI_RELECTEUR.md</code>).</p>
{corps}
<script src="https://cdn.jsdelivr.net/npm/marked@12.0.2/marked.min.js"></script>
<script src="https://cdn.jsdelivr.net/npm/katex@0.16.9/dist/katex.min.js"></script>
<script src="https://cdn.jsdelivr.net/npm/katex@0.16.9/dist/contrib/auto-render.min.js"></script>
<script>
if (window.marked && window.renderMathInElement) {{
  document.querySelectorAll('section').forEach(function (s) {{
    var md = s.querySelector('script.md').textContent;
    var div = document.createElement('div'); div.className = 'rendu';
    // les formules sont protégées avant le Markdown (sinon « _ » et « * » y seraient interprétés), puis rétablies
    var coffre = []; md = md.replace(/\\$\\$[\\s\\S]+?\\$\\$|\\$[^$\\n]+?\\$/g, function (m) {{ coffre.push(m); return 'FORMULE' + (coffre.length - 1) + 'FIN'; }});
    div.innerHTML = marked.parse(md).replace(/FORMULE(\\d+)FIN/g, function (_, i) {{ return coffre[i].replace(/&/g, '&amp;').replace(/</g, '&lt;'); }});
    s.querySelector('pre.brut').replaceWith(div);
    renderMathInElement(div, {{delimiters: [{{left: '$$', right: '$$', display: true}}, {{left: '$', right: '$', display: false}}], throwOnError: false}});
  }});
}}
</script></body></html>
"""


CONSIGNE_RELECTEUR = """# Consigne pour l'enseignant qui relit

Merci de relire ces brouillons d'exercices générés par une IA. Le but : savoir **s'ils font gagner du temps** ou non. Soyez exigeant : on préfère jeter un mauvais brouillon qu'en publier un.

Lisez chaque brouillon dans `lot.html` (formules affichées) puis remplissez, dans `fiche_relecture.csv` (ouvrable avec Excel ou LibreOffice, séparateur « ; »), les colonnes **verdict**, **minutes_relecture**, **minutes_redaction_estimee** et **remarques**.

## À vérifier pour chaque brouillon
- Le programme : les notions sont-elles au programme de la classe et de la série indiquées ?
- Chaque question est-elle claire, complète (toutes les données sont dans l'énoncé) et faisable ?
- Le corrigé : **refaites vous-même au moins une question par exercice** ; les réponses sont-elles justes ? Les unités ?
- Le barème (total 20 : Partie A 15 points, Partie B 5 points) est-il raisonnable ?
- La situation de la Partie B est-elle réaliste et au niveau ?
- La difficulté est-elle comparable à celle d'une épreuve officielle ?

## Colonne « verdict » (une seule valeur par ligne)
- `ok` : utilisable tel quel, sans aucune correction.
- `mineur` : retouches de forme de moins de 5 minutes (coquille, formulation, barème à ajuster).
- `majeur` : erreur de fond (calcul, notion, énoncé incomplet…) mais récupérable avec plus de 5 minutes de travail.
- `jeter` : mieux vaut réécrire entièrement.

## Les temps
- **minutes_relecture** : le temps que vous avez réellement passé sur ce brouillon (lecture, vérification du corrigé, corrections). Chronométrez.
- **minutes_redaction_estimee** : le temps qu'il VOUS aurait fallu pour écrire vous-même un sujet équivalent, avec son corrigé. Estimez AVANT de lire le brouillon.

Les colonnes `controles_*` et `probleme_signale_par_ia` sont remplies par la machine : ne les modifiez pas, et ne les regardez qu'après avoir donné votre verdict, pour ne pas être influencé.
"""


# --- Analyse -------------------------------------------------------------------------------------------------------------

def analyser(lignes: list[dict]) -> dict:
    """Statistiques d'une fiche remplie. Ne juge pas : donne les chiffres et la règle du §8 (relire coûte-t-il plus que rédiger ?)."""
    echecs = [r for r in lignes if r.get("controles_erreurs") == "ECHEC_GENERATION"]
    valides: list[dict] = []
    invalides: list[str] = []
    non_releves = 0
    for r in lignes:
        if r in echecs:
            continue
        if not (r.get("verdict") or "").strip():
            non_releves += 1
            continue
        v = normaliser_verdict(r["verdict"])
        if v is None:
            invalides.append(f"{r['id']} ({r['verdict']!r})")
            continue
        valides.append({**r, "v": v, "rel": nombre(r.get("minutes_relecture", "")), "red": nombre(r.get("minutes_redaction_estimee", "")),
                        "err": int(nombre(str(r.get("controles_erreurs", ""))) or 0), "pb": int(nombre(str(r.get("probleme_signale_par_ia", ""))) or 0)})

    def repartition(items: list[dict]) -> dict:
        n = len(items)
        comptes = {v: sum(1 for x in items if x["v"] == v) for v in VERDICTS}
        groupes = {g: round(100 * sum(c for v, c in comptes.items() if GROUPE[v] == g) / n, 1) if n else 0.0 for g in REFERENCE}
        return {"n": n, "comptes": comptes, "pourcentages_groupes": groupes}

    def temps(items: list[dict]) -> dict:
        avec = [x for x in items if x["rel"] is not None and x["red"] is not None]
        rel, red = sum(x["rel"] for x in avec), sum(x["red"] for x in avec)
        return {"n": len(avec), "relecture_min": rel, "redaction_min": red, "gain_pct": round(100 * (red - rel) / red, 1) if red else None,
                "relecture_mediane": statistics.median([x["rel"] for x in avec]) if avec else None}

    par_matiere = {m: {"repartition": repartition([x for x in valides if x["matiere"] == m]), "temps": temps([x for x in valides if x["matiere"] == m])}
                   for m in sorted({x["matiere"] for x in valides})}

    def rejet(items: list[dict]) -> dict:
        n = len(items)
        return {"n": n, "rejetes_pct": round(100 * sum(1 for x in items if x["v"] in ("majeur", "jeter")) / n, 1) if n else None}

    return {
        "total": len(lignes), "echecs_generation": len(echecs), "non_releves": non_releves, "verdicts_invalides": invalides,
        "global": repartition(valides), "temps": temps(valides), "par_matiere": par_matiere,
        "controles_automatiques": {"avec_erreur": rejet([x for x in valides if x["err"] > 0]), "sans_erreur": rejet([x for x in valides if x["err"] == 0])},
        "probleme_signale_par_ia": {"avec": rejet([x for x in valides if x["pb"] > 0]), "sans": rejet([x for x in valides if x["pb"] == 0])},
    }


def rapport(a: dict) -> str:
    L: list[str] = ["# Bilan de la mesure de l'Atelier d'exercices", ""]
    L.append(f"{a['total']} brouillons dans la fiche : {a['global']['n']} relus et notés, {a['non_releves']} pas encore relus, {a['echecs_generation']} échecs de génération.")
    if a["verdicts_invalides"]:
        L.append(f"**Verdicts non reconnus (à corriger dans la fiche) : {', '.join(a['verdicts_invalides'])}**")
    g = a["global"]
    if not g["n"]:
        return "\n".join(L + ["", "Aucun brouillon noté : rien à analyser."]) + "\n"
    L += ["", "## Répartition des verdicts", "", "| | utilisables | retouches | écartés |", "|---|---|---|---|"]
    ref = REFERENCE
    L.append(f"| Référence publiée (collège, GPT-4) | {ref['prets']} % | {ref['a_reviser']} % | {ref['ecartes']} % |")

    def ligne(nom: str, r: dict) -> str:
        p = r["pourcentages_groupes"]
        return f"| {nom} (n = {r['n']}) | {p['prets']} % | {p['a_reviser']} % | {p['ecartes']} % |"

    L.append(ligne("Ce lot", g))
    L += [ligne(m, d["repartition"]) for m, d in a["par_matiere"].items()]
    c = g["comptes"]
    L += ["", "Détail : " + ", ".join(f"{VERDICTS[v].split(' (')[0]} {c[v]}" for v in VERDICTS) + ".",
          "", "Attention : la référence porte sur des questions de maths de collège en anglais ; ce lot est bien plus petit, la comparaison est indicative."]
    t = a["temps"]
    L += ["", "## Temps : relire coûte-t-il moins que rédiger ?", ""]
    if t["n"]:
        L.append(f"Sur {t['n']} brouillons chronométrés : relecture {t['relecture_min']:.0f} min au total (médiane {t['relecture_mediane']:g} min par brouillon), "
                 f"rédaction estimée {t['redaction_min']:.0f} min. **Gain de temps : {t['gain_pct']} %**.")
        L += ["", "| Matière | n | relecture | rédaction estimée | gain |", "|---|---|---|---|---|"]
        for m, d in a["par_matiere"].items():
            x = d["temps"]
            if x["n"]:
                L.append(f"| {m} | {x['n']} | {x['relecture_min']:.0f} min | {x['redaction_min']:.0f} min | {x['gain_pct']} % |")
        perdants = [m for m, d in a["par_matiere"].items() if d["temps"]["gain_pct"] is not None and d["temps"]["gain_pct"] <= 0]
        L += ["", ("Règle du §8 : pour " + ", ".join(perdants) + ", relire coûte autant ou plus que rédiger — la voie « IA + relecture » n'y fait pas gagner de temps.") if perdants
              else "Règle du §8 : dans toutes les matières mesurées, relire coûte moins que rédiger."]
    else:
        L.append("Aucun temps renseigné (colonnes `minutes_relecture` et `minutes_redaction_estimee`) : impossible d'appliquer la règle du §8.")
    ca, pb = a["controles_automatiques"], a["probleme_signale_par_ia"]

    def pct(x: dict) -> str:
        return "aucun brouillon" if x["rejetes_pct"] is None else f"{x['rejetes_pct']} %"

    L += ["", "## Les contrôles de la machine repèrent-ils les mauvais brouillons ?", "",
          "| Brouillons | n | jugés « majeur » ou « jeter » |", "|---|---|---|",
          f"| avec au moins une erreur de contrôle automatique | {ca['avec_erreur']['n']} | {pct(ca['avec_erreur'])} |",
          f"| sans erreur de contrôle | {ca['sans_erreur']['n']} | {pct(ca['sans_erreur'])} |",
          f"| avec un « ⚠ PROBLÈME » signalé par l'IA en résolvant | {pb['avec']['n']} | {pct(pb['avec'])} |",
          f"| sans problème signalé | {pb['sans']['n']} | {pct(pb['sans'])} |",
          "", "Un contrôle utile fait nettement monter la part de rejets quand il se déclenche ; si les deux lignes se ressemblent, il ne protège pas ou peu "
          "(un petit lot ne permet pas de conclure à moins de grandes différences)."]
    return "\n".join(L) + "\n"


# --- Ligne de commande ---------------------------------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sp = ap.add_subparsers(dest="cmd", required=True)
    g = sp.add_parser("generer", help="générer le lot de brouillons et la fiche de relecture")
    g.add_argument("--sortie", required=True, help="dossier de sortie")
    g.add_argument("--plan", help="fichier JSON remplaçant le plan par défaut")
    g.add_argument("--nb", type=int, default=3, help="exercices en Partie A (1 à 5, défaut 3)")
    g.add_argument("--pause", type=float, default=25.0, help="secondes entre deux brouillons (limites de jetons par minute)")
    g.add_argument("--debut", type=int, default=1, help="numéro du premier brouillon à générer")
    g.add_argument("--seulement", type=int, help="ne générer que ce nombre de brouillons (essai)")
    a = sp.add_parser("analyser", help="analyser la fiche remplie par l'enseignant")
    a.add_argument("fiche")
    a.add_argument("--sortie", help="écrire aussi le bilan dans ce fichier Markdown")
    args = ap.parse_args(argv)

    if args.cmd == "analyser":
        texte = rapport(analyser(lire_fiche(Path(args.fiche))))
        print(texte)
        if args.sortie:
            Path(args.sortie).write_text(texte, encoding="utf-8")
        return 0

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from app.core import assistant

    if not assistant.cle_ia_configuree():
        print("Aucun fournisseur d'IA configuré : définir GROQ_API_KEY (ou CLOUDFLARE_API_KEY + CLOUDFLARE_ACCOUNT_ID, ou OPENROUTER_API_KEY).", file=sys.stderr)
        return 2
    if not 1 <= args.nb <= 5:
        print("--nb doit être compris entre 1 et 5.", file=sys.stderr)
        return 2
    sortie = Path(args.sortie)
    asyncio.run(generer_lot(lire_plan(args.plan), sortie, args.nb, args.pause, args.debut, args.seulement))
    print(f"\nTerminé. Donnez à l'enseignant : {sortie / 'lot.html'}, {sortie / 'fiche_relecture.csv'} et {sortie / 'LISEZ_MOI_RELECTEUR.md'}.")
    print(f"Après relecture : python scripts_dev/lot_atelier.py analyser {sortie / 'fiche_relecture.csv'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
