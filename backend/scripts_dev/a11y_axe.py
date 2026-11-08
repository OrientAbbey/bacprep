"""Audit d'accessibilité (axe-core) des écrans principaux, bureau + mobile.

Prérequis : serveur de test démarré (voir run_e2e.sh) et données d'essai : soit celles de
e2e_playwright.py, soit, sur une base NEUVE, `AXE_SEED=1` (le script les crée lui-même) ; axe-core : `npm i axe-core` (chemin AXE_JS, défaut /tmp/axe).
Affiche les violations d'impact « serious » ou « critical ». Code de sortie ≠ 0 s'il y en a.
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

sys.path.insert(0, os.path.dirname(__file__))
import e2e_playwright as e2e  # noqa: E402

AXE_JS = Path(os.environ.get("AXE_JS", "/tmp/axe/node_modules/axe-core/axe.min.js")).read_text(encoding="utf-8")
violations: dict[str, dict] = {}


def audit(page: Page, nom: str) -> None:
    page.wait_for_timeout(600)  # laisse finir les chargements asynchrones
    page.evaluate(AXE_JS)
    res = page.evaluate("axe.run(document, {runOnly: ['wcag2a','wcag2aa','wcag21a','wcag21aa','best-practice']})")
    graves = [v for v in res["violations"] if v["impact"] in ("serious", "critical")]
    print(f"  {'✓' if not graves else '✗'} {nom} — {len(graves)} violation(s) grave(s)")
    for v in graves:
        cible = v["nodes"][0]["target"][0] if v["nodes"] else "?"
        print(f"      · [{v['impact']}] {v['id']} ({len(v['nodes'])}×) {v['help']} — ex. {cible}")
        for n in v["nodes"][:4]:
            print(f"          - {n['target'][0]} :: {n['html'][:110]}")
        violations.setdefault(v["id"], {"help": v["help"], "pages": set()})["pages"].add(nom)


def parcours(page: Page, tag: str) -> None:
    page.goto(e2e.BASE)
    audit(page, f"{tag} accueil")
    page.get_by_role("contentinfo").get_by_role("button", name="Inviter des amis").click()  # fenêtre d'invitation
    page.get_by_role("dialog", name="Inviter des amis").wait_for()
    audit(page, f"{tag} invitation")
    page.keyboard.press("Escape")
    page.goto(f"{e2e.BASE}/connexion")
    audit(page, f"{tag} connexion")
    for chemin, nom in (("/aide", "aide"), ("/a-propos", "à propos")):
        page.goto(f"{e2e.BASE}{chemin}")
        page.get_by_role("heading", level=1).first.wait_for()
        audit(page, f"{tag} {nom}")
    page.goto(f"{e2e.BASE}/connexion")
    e2e.connexion_eleve(page, email=f"axe.{tag}.{int(__import__('time').time())}@test.cm", nom="Axe")
    page.goto(f"{e2e.BASE}/secondaire/terminale")
    page.wait_for_selector("h3:has-text('Mathématiques')")
    audit(page, f"{tag} catalogue regroupé")
    page.get_by_role("button", name="Liste", exact=True).click()
    page.wait_for_selector("[data-testid='exam-card']")
    audit(page, f"{tag} catalogue liste")
    page.get_by_role("button", name="Par matière").click()
    page.locator("li:has(h3:has-text('Mathématiques')):has-text('BAC') button[aria-label*='2024']").first.click()
    page.wait_for_selector(".katex", timeout=15000)
    audit(page, f"{tag} lecteur")
    page.get_by_role("button", name="Pages", exact=True).click()  # lecture page par page
    page.get_by_test_id("page-status").wait_for()
    audit(page, f"{tag} lecteur page par page")
    page.get_by_role("button", name="Immersion", exact=True).click()  # immersion : en-tête et pied de page masqués
    page.wait_for_timeout(400)
    audit(page, f"{tag} lecteur page par page, immersion")
    page.get_by_role("button", name="Pages", exact=True).click()
    page.wait_for_timeout(300)
    audit(page, f"{tag} lecteur en défilement, immersion")
    page.get_by_role("button", name="Immersion", exact=True).click()
    page.goto(f"{e2e.BASE}/entrainement")
    page.get_by_role("heading", name="Mathématiques").wait_for()
    audit(page, f"{tag} entraînement, liste")
    page.get_by_role("link", name=re.compile("^Faire cet exercice")).click()
    page.wait_for_selector("article .katex")
    audit(page, f"{tag} entraînement, exercice")
    page.get_by_role("button", name="Voir la correction").click()
    page.get_by_text("Méthode", exact=True).first.wait_for()
    audit(page, f"{tag} entraînement, exercice avec correction")
    page.get_by_role("button", name="Signaler une erreur").click()
    page.get_by_label("Décris le problème (facultatif)").wait_for()
    audit(page, f"{tag} entraînement, formulaire de signalement")
    page.goto(f"{e2e.BASE}/abonnement")
    page.wait_for_selector("text=FCFA")
    audit(page, f"{tag} abonnement")
    page.goto(f"{e2e.BASE}/profil")
    page.wait_for_selector("text=Abonnements")
    audit(page, f"{tag} profil")
    # profil AVEC photo et avec un message d'erreur d'envoi affichés
    import tempfile
    from io import BytesIO

    from PIL import Image

    def _fichier(nom: str, contenu: bytes) -> str:
        chemin = os.path.join(tempfile.mkdtemp(), nom)
        with open(chemin, "wb") as f:
            f.write(contenu)
        return chemin

    buf = BytesIO()
    Image.new("RGB", (300, 300), (30, 90, 160)).save(buf, "PNG")
    page.locator("input[type=file]").set_input_files(_fichier("p.png", buf.getvalue()))
    page.locator("main img[src*='/api/avatars/']").first.wait_for(timeout=15000)  # la carte de profil (l'en-tête mobile est replié)
    page.locator("input[type=file]").set_input_files(_fichier("faux.png", b"<html>x</html>"))
    page.get_by_role("alert").first.wait_for(timeout=10000)
    audit(page, f"{tag} profil avec photo et message d'erreur")
    page.get_by_role("button", name="Supprimer la photo").click()
    page.get_by_text("Ajouter une photo").wait_for()


def admin(page: Page, tag: str) -> None:
    page.context.clear_cookies()
    e2e.connexion_eleve(page, email=e2e.ADMIN_EMAIL, nom="Admin")
    page.goto(f"{e2e.BASE}/admin")
    page.locator("#admin-login-token").fill(e2e.ADMIN_TOKEN)
    page.locator("#admin-login-token").press("Enter")
    page.locator("nav select, nav [role=tablist]").first.wait_for(state="attached")  # menu (mobile) ou barre latérale
    page.goto(f"{e2e.BASE}/aide/admin")
    page.get_by_role("heading", name="Aide de la console administrateur", level=1).wait_for()
    audit(page, f"{tag} aide administrateur")
    page.goto(f"{e2e.BASE}/admin")
    page.locator("nav select, nav [role=tablist]").first.wait_for(state="attached")
    codes = {"Épreuves": "epreuves", "Formules": "formules", "Utilisateurs": "utilisateurs", "Paramètres": "parametres",
             "Signalements": "signalements", "Notifications": "notifications", "Journal": "journal", "Sauvegardes": "sauvegardes", "Import massif": "import", "Exercices types": "gabarits"}
    for onglet, code in codes.items():
        if page.locator("nav select").is_visible():  # petit écran : menu déroulant à groupes
            page.locator("nav select").select_option(code)
        else:  # grand écran : barre latérale
            page.get_by_role("tab", name=re.compile(f"^{onglet}")).first.click()
        audit(page, f"{tag} admin · {onglet}")
        if code == "gabarits":  # exercice validé avec son aperçu (énoncé, réponses, méthode) et le contrôle automatique affichés
            carte = page.locator("#admin-panel li", has=page.get_by_role("heading", name=re.compile("^Dériver un polynôme")))
            carte.get_by_role("button", name=re.compile("^Aperçu avec correction")).click()
            carte.get_by_text(re.compile(r"Variante n° \d+")).wait_for()
            audit(page, f"{tag} admin · Exercices types, aperçu avec correction")
            carte.get_by_role("button", name="Fermer l'aperçu").click()
        if code == "epreuves":  # éditeur en mode « Texte et rendu » (textarea + région de rendu défilante)
            page.get_by_label("Contenu Markdown").first.fill("# Sujet\n\nCalculer $x^2 + 1 = 5$.\n\n- a\n- b")
            page.get_by_role("button", name="Texte et rendu", exact=True).first.click()
            page.get_by_role("region", name="Rendu").first.wait_for()
            audit(page, f"{tag} admin · Épreuves, éditeur « Texte et rendu »")
            page.get_by_role("button", name="Texte", exact=True).first.click()
            # tiroir de l'assistant avec un résumé d'application (interrupteur, diff, échecs, bouton Annuler)
            page.get_by_label("Contenu Markdown").first.fill("La fonctoin f est continue. La suite converge.")
            page.get_by_role("button", name="Assistant épreuve").click()
            page.get_by_placeholder(re.compile("Pose ta question sur l'épreuve")).fill("[edit-echec] trois changements")
            page.get_by_role("button", name="Envoyer").click()
            page.get_by_test_id("assistant-resume").wait_for(timeout=20000)
            audit(page, f"{tag} admin · assistant d'épreuve (résumé d'application)")
            page.get_by_role("button", name="Fermer l'assistant").click()
            # Atelier d'exercices : fenêtre de saisie, puis résultat avec contrôles (formule illisible = erreur, problème signalé = à vérifier) et aperçu
            page.get_by_role("button", name="Atelier d'exercices", exact=True).click()
            atelier = page.get_by_role("dialog", name="Atelier d'exercices")
            atelier.wait_for()
            audit(page, f"{tag} admin · Atelier d'exercices (saisie)")
            atelier.get_by_label("Thème ou chapitres").fill("Les suites [formule-cassee] [probleme]")
            atelier.get_by_role("button", name="Générer le brouillon").click()
            atelier.get_by_role("heading", name="Brouillon généré").wait_for(timeout=30000)
            audit(page, f"{tag} admin · Atelier d'exercices (résultat, contrôles)")
            atelier.get_by_role("button", name="Fermer").click()
            page.get_by_role("button", name="Plein écran", exact=True).click()  # plein écran : barre fine de sortie, menu masqué
            page.get_by_role("button", name="Quitter le plein écran").wait_for()
            audit(page, f"{tag} admin · Épreuves, plein écran")
            page.get_by_role("button", name="Quitter le plein écran").click()
    # Menu des onglets REPLIÉ (grand écran) : bouton « Menu · … » seul, puis volet flottant ouvert, puis épinglage.
    if page.get_by_role("button", name="Replier le menu").count() and page.get_by_role("button", name="Replier le menu").is_visible():
        page.get_by_role("button", name="Replier le menu").click()
        page.get_by_role("button", name=re.compile("^Menu ·")).wait_for()
        audit(page, f"{tag} admin · menu replié")
        page.get_by_role("button", name=re.compile("^Menu ·")).click()
        page.get_by_role("button", name="Afficher le menu en permanence").wait_for()
        audit(page, f"{tag} admin · menu replié, volet ouvert")
        page.get_by_role("button", name="Afficher le menu en permanence").click()
        page.evaluate("localStorage.removeItem('adminMenuReplie')")


def valider_exercice_type() -> None:
    """Un exercice type validé, sans quoi la page Entraînement serait vide pendant l'audit."""
    import httpx

    c = httpx.Client(base_url=e2e.BASE, timeout=20)
    c.post("/api/auth/mock-login", json={"email": e2e.ADMIN_EMAIL, "nom": "Admin"})
    c.post("/api/admin/login", json={"token": e2e.ADMIN_TOKEN})
    r = c.post("/api/admin/gabarits/derivee-polynome-degre-3/validation")
    assert r.status_code == 200, r.text


def main() -> int:
    if os.environ.get("AXE_SEED"):
        e2e.seed()  # base neuve : crée les épreuves et comptes d'essai
    valider_exercice_type()
    with sync_playwright() as p:
        b = p.chromium.launch()
        for tag, vp in (("bureau", {"width": 1280, "height": 800}), ("mobile", {"width": 390, "height": 844})):
            print(f"\n=== {tag} ===")
            ctx = b.new_context(viewport=vp, accept_downloads=True, locale="fr-FR")
            page = ctx.new_page()
            page.set_default_timeout(12000)
            for fn in (parcours, admin):
                try:
                    fn(page, tag)
                except Exception as exc:  # noqa: BLE001
                    print(f"  ✗ {fn.__name__} ({tag}) interrompu : {str(exc).splitlines()[0][:150]}")
            ctx.close()
        b.close()
    print("\n=== Synthèse ===")
    for rid, v in sorted(violations.items()):
        print(f"- {rid}: {v['help']} → {len(v['pages'])} écran(s)")
    return 1 if violations else 0


if __name__ == "__main__":
    raise SystemExit(main())
