"""Outil de mesure de l'Atelier (scripts_dev/lot_atelier.py) : lot, fiche de relecture, reprise, analyse. Faux réseau, aucun appel réel.

Ce que ces tests ne disent PAS : ce que produira le vrai modèle sur ces 30 thèmes, ni si les thèmes par défaut sont au programme — c'est précisément ce que
la relecture par un enseignant doit mesurer."""
from __future__ import annotations

import asyncio
import importlib.util
import sys
from pathlib import Path

import pytest

from tests.test_generation_exercices import Faux

_SPEC = importlib.util.spec_from_file_location("lot_atelier", Path(__file__).resolve().parent.parent / "scripts_dev" / "lot_atelier.py")
lot = importlib.util.module_from_spec(_SPEC)
sys.modules["lot_atelier"] = lot
_SPEC.loader.exec_module(lot)

PLAN2 = [
    {"matiere": "Mathématiques", "classe": "terminale", "filieres": ["C"], "evaluation": "SEQUENCE", "theme": "Les suites"},
    {"matiere": "SVT", "classe": "terminale", "filieres": ["D"], "evaluation": "SEQUENCE", "theme": "La génétique"},
]


def _lot(tmp_path, plan=PLAN2, **kw):
    sortie = tmp_path / "lot"
    msgs: list[str] = []
    res = asyncio.run(lot.generer_lot(plan, sortie, nb_exercices=kw.pop("nb", 2), pause=0, afficher=msgs.append, **kw))
    return sortie, res, msgs


# --- Plan et petites fonctions ---------------------------------------------------------------------------------------------

def test_plan_par_defaut_30_brouillons_repartis():
    p = lot.PLAN_PAR_DEFAUT
    assert len(p) == 30
    assert sum(x["matiere"] == "Mathématiques" for x in p) == 10 and sum(x["matiere"] == "Physique-Chimie" for x in p) == 10
    assert sum(x["matiere"] not in ("Mathématiques", "Physique-Chimie") for x in p) == 10
    assert len({x["theme"] for x in p}) == 30
    assert all(x["classe"] and x["theme"] and x["filieres"] for x in p)


def test_slug_et_verdicts_et_nombres():
    assert lot.slug("Dérivation et étude d'une fonction") == "derivation-et-etude-d-une-fonction"
    assert [lot.normaliser_verdict(x) for x in ("OK", " Mineure ", "majeures", "À jeter", "écarté", "peut-être", "")] == ["ok", "mineur", "majeur", "jeter", "jeter", None, None]
    assert [lot.nombre(x) for x in ("12", "7,5", " 3.25 ", "", "abc")] == [12.0, 7.5, 3.25, None, None]


def test_plan_personnalise_valide(tmp_path):
    f = tmp_path / "plan.json"
    f.write_text('[{"matiere": "Maths", "classe": "3e", "theme": "Thalès"}]', encoding="utf-8")
    p = lot.lire_plan(str(f))
    assert p[0]["filieres"] == [] and p[0]["evaluation"] == "SEQUENCE"
    f.write_text('[{"matiere": "Maths", "theme": "Thalès"}]', encoding="utf-8")
    with pytest.raises(SystemExit):
        lot.lire_plan(str(f))


def test_fusion_conserve_la_saisie_de_l_enseignant():
    ancien = [{"id": "01", "theme": "a", "verdict": "ok", "minutes_relecture": "9", "remarques": "bien", "controles_erreurs": 0}]
    nouveau = [{"id": "01", "theme": "a", "controles_erreurs": 2, "verdict": "", "minutes_relecture": "", "remarques": ""}, {"id": "02", "theme": "b", "controles_erreurs": 0}]
    fus = lot.fusionner(ancien, nouveau)
    assert [r["id"] for r in fus] == ["01", "02"]
    assert fus[0]["verdict"] == "ok" and fus[0]["minutes_relecture"] == "9" and fus[0]["remarques"] == "bien" and fus[0]["controles_erreurs"] == 2
    assert fus[1]["verdict"] == ""


# --- Génération du lot (faux réseau) ----------------------------------------------------------------------------------------

def test_lot_complet(monkeypatch, tmp_path):
    Faux(monkeypatch, nb=2)
    sortie, _, _ = _lot(tmp_path)
    fichiers = sorted(p.name for p in sortie.glob("[0-9][0-9]-*.md"))
    assert fichiers == ["01-mathematiques-les-suites.md", "02-svt-la-genetique.md"]
    texte = (sortie / fichiers[0]).read_text(encoding="utf-8")
    assert "# SUJET" in texte and "# CORRIGÉ" in texte and "## PARTIE A" in texte and "contrôles : 0 erreur(s)" in texte
    fiche = lot.lire_fiche(sortie / "fiche_relecture.csv")
    assert list(fiche[0].keys()) == lot.COLONNES
    assert [r["id"] for r in fiche] == ["01", "02"] and fiche[0]["controles_erreurs"] == "0" and fiche[0]["verdict"] == ""
    assert (sortie / "LISEZ_MOI_RELECTEUR.md").read_text(encoding="utf-8").count("verdict") >= 3
    page = (sortie / "lot.html").read_text(encoding="utf-8")
    assert page.count("<section") == 2 and "katex@0.16.9" in page and "marked@12.0.2" in page


def test_la_fiche_s_ouvre_dans_excel_en_francais(monkeypatch, tmp_path):
    Faux(monkeypatch, nb=1)
    sortie, _, _ = _lot(tmp_path, plan=PLAN2[:1], nb=1)
    brut = (sortie / "fiche_relecture.csv").read_bytes()
    assert brut.startswith(b"\xef\xbb\xbf") and b";" in brut.split(b"\n")[0]  # BOM UTF-8 + séparateur « ; »


def test_reprise_saute_le_deja_fait_et_garde_les_verdicts(monkeypatch, tmp_path):
    faux = Faux(monkeypatch, nb=2)
    sortie, _, _ = _lot(tmp_path)
    appels = len(faux.appels)
    fiche = lot.lire_fiche(sortie / "fiche_relecture.csv")
    fiche[0].update(verdict="mineur", minutes_relecture="8", remarques="barème à ajuster")
    lot.ecrire_fiche(sortie / "fiche_relecture.csv", fiche)
    _, _, msgs = _lot(tmp_path)
    assert len(faux.appels) == appels  # rien n'a été regénéré
    assert sum("déjà généré" in m for m in msgs) == 2
    apres = lot.lire_fiche(sortie / "fiche_relecture.csv")
    assert apres[0]["verdict"] == "mineur" and apres[0]["remarques"] == "barème à ajuster"


def test_echec_de_generation_est_note_puis_repris(monkeypatch, tmp_path):
    faux = Faux(monkeypatch, nb=2, pannes=10**6)
    sortie, res, msgs = _lot(tmp_path, plan=PLAN2[:1])
    assert res[0]["controles_erreurs"] == "ECHEC_GENERATION" and not list(sortie.glob("[0-9][0-9]-*.md"))
    assert any("ÉCHEC" in m for m in msgs)
    faux.pannes = 0  # le fournisseur est revenu
    sortie, _, _ = _lot(tmp_path, plan=PLAN2[:1])
    fiche = lot.lire_fiche(sortie / "fiche_relecture.csv")
    assert fiche[0]["controles_erreurs"] == "0" and (sortie / "01-mathematiques-les-suites.md").exists()


def test_controles_comptes_dans_la_fiche(monkeypatch, tmp_path):
    Faux(monkeypatch, nb=2, exercice_faux={2: 9}, probleme=True)
    sortie, _, _ = _lot(tmp_path, plan=PLAN2[:1])
    r = lot.lire_fiche(sortie / "fiche_relecture.csv")[0]
    assert int(r["controles_erreurs"]) >= 3 and r["probleme_signale_par_ia"] == "1"


def test_seulement_et_debut(monkeypatch, tmp_path):
    Faux(monkeypatch, nb=1)
    sortie, _, _ = _lot(tmp_path, nb=1, seulement=1)
    assert [p.name[:2] for p in sortie.glob("[0-9][0-9]-*.md")] == ["01"]
    sortie, _, _ = _lot(tmp_path, nb=1, debut=2)
    assert sorted(p.name[:2] for p in sortie.glob("[0-9][0-9]-*.md")) == ["01", "02"]


def test_html_ne_se_laisse_pas_casser_par_le_contenu(tmp_path):
    (tmp_path / "01-x.md").write_text("Texte </script><script>alert(1)</script> et $a<b$", encoding="utf-8")
    page = lot.page_html(tmp_path)
    assert "</script><script>alert(1)" not in page and "&lt;/script&gt;" in page  # ni dans le bloc brut, ni dans le bloc Markdown


# --- Analyse --------------------------------------------------------------------------------------------------------------

def _ligne(i, matiere, verdict, rel="", red="", err="0", pb="0"):
    return {"id": f"{i:02d}", "matiere": matiere, "verdict": verdict, "minutes_relecture": rel, "minutes_redaction_estimee": red,
            "controles_erreurs": err, "probleme_signale_par_ia": pb}


FICHE = [
    _ligne(1, "Maths", "ok", "5", "40"), _ligne(2, "Maths", "mineur", "10", "40"), _ligne(3, "Maths", "majeur", "30", "40", err="2"),
    _ligne(4, "Maths", "jeter", "20", "30", err="1", pb="1"), _ligne(5, "SVT", "ok", "20", "15"), _ligne(6, "SVT", "OK", "25", "20"),
    _ligne(7, "SVT", "peut-être"), _ligne(8, "SVT", ""), _ligne(9, "SVT", "", err="ECHEC_GENERATION"),
]


def test_analyse_repartition_et_comptes():
    a = lot.analyser(FICHE)
    assert (a["total"], a["echecs_generation"], a["non_releves"], a["global"]["n"]) == (9, 1, 1, 6)
    assert a["verdicts_invalides"] == ["07 ('peut-être')"]
    assert a["global"]["comptes"] == {"ok": 3, "mineur": 1, "majeur": 1, "jeter": 1}
    assert a["global"]["pourcentages_groupes"] == {"prets": 50.0, "a_reviser": 33.3, "ecartes": 16.7}
    assert a["par_matiere"]["Maths"]["repartition"]["pourcentages_groupes"]["ecartes"] == 25.0


def test_analyse_temps_et_regle_du_paragraphe_8():
    t = lot.analyser(FICHE)
    assert t["temps"]["relecture_min"] == 110 and t["temps"]["redaction_min"] == 185 and t["temps"]["gain_pct"] == 40.5
    assert t["par_matiere"]["Maths"]["temps"]["gain_pct"] == 56.7  # relecture 5+10+30+20 = 65 min, rédaction 40+40+40+30 = 150 min
    assert t["par_matiere"]["SVT"]["temps"]["gain_pct"] < 0  # relire (45) coûte plus que rédiger (35)


def test_analyse_controles_automatiques_contre_verdicts():
    a = lot.analyser(FICHE)
    assert a["controles_automatiques"]["avec_erreur"] == {"n": 2, "rejetes_pct": 100.0}
    assert a["controles_automatiques"]["sans_erreur"] == {"n": 4, "rejetes_pct": 0.0}
    assert a["probleme_signale_par_ia"]["avec"] == {"n": 1, "rejetes_pct": 100.0}


def test_rapport_contient_les_chiffres_cles():
    r = lot.rapport(lot.analyser(FICHE))
    assert "68.74 %" in r and "19.42 %" in r and "11.84 %" in r  # la référence publiée
    assert "pour SVT, relire coûte autant ou plus que rédiger" in r
    assert "Verdicts non reconnus" in r and "07 ('peut-être')" in r
    assert "1 échecs de génération" in r


def test_rapport_n_affiche_jamais_none():
    """Aucun brouillon avec erreur de contrôle (ou avec problème signalé) : « aucun brouillon », pas « None % »."""
    r = lot.rapport(lot.analyser([_ligne(1, "Maths", "ok", "5", "30"), _ligne(2, "Maths", "jeter", "9", "30")]))
    assert "None" not in r and "aucun brouillon" in r


def test_rapport_sans_aucun_verdict():
    assert "Aucun brouillon noté" in lot.rapport(lot.analyser([_ligne(1, "Maths", "")]))


def test_rapport_sans_temps():
    r = lot.rapport(lot.analyser([_ligne(1, "Maths", "ok"), _ligne(2, "Maths", "jeter")]))
    assert "Aucun temps renseigné" in r


def test_decimales_francaises_dans_les_minutes():
    a = lot.analyser([_ligne(1, "Maths", "ok", "7,5", "30")])
    assert a["temps"]["relecture_min"] == 7.5 and a["temps"]["gain_pct"] == 75.0


# --- Ligne de commande ----------------------------------------------------------------------------------------------------

def test_cli_analyser_ecrit_le_bilan(tmp_path, capsys):
    fiche = tmp_path / "fiche.csv"
    lot.ecrire_fiche(fiche, [{**{c: "" for c in lot.COLONNES}, **r} for r in FICHE])
    assert lot.main(["analyser", str(fiche), "--sortie", str(tmp_path / "bilan.md")]) == 0
    assert "Bilan de la mesure" in capsys.readouterr().out and "Gain de temps" in (tmp_path / "bilan.md").read_text(encoding="utf-8")


def test_cli_generer_sans_cle_refuse(tmp_path, monkeypatch, capsys):
    for v in ("GROQ_API_KEY", "CLOUDFLARE_API_KEY", "OPENROUTER_API_KEY", "GEMINI_API_KEY"):
        monkeypatch.delenv(v, raising=False)
    assert lot.main(["generer", "--sortie", str(tmp_path / "x")]) == 2
    assert "GROQ_API_KEY" in capsys.readouterr().err
    monkeypatch.setenv("GROQ_API_KEY", "k")
    assert lot.main(["generer", "--sortie", str(tmp_path / "x"), "--nb", "9"]) == 2
