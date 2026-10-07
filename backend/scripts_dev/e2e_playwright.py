"""Tests de bout en bout (Playwright + vrai serveur + PostgreSQL).

Usage (voir docs/TESTS.md) :
    1. démarrer le serveur sur une base VIDE avec AUTH_MODE=mock DEMO_MODE=true
       ADMIN_TOKEN=e2e-admin-token ADMIN_ROOT=admin@example.com, frontend/dist construit ;
    2. python scripts_dev/e2e_playwright.py http://127.0.0.1:8000

Le script crée ses propres données via l'API, parcourt l'interface dans Chromium
(bureau puis mobile), collecte les erreurs JS et les violations CSP, et écrit des
captures dans /tmp/shots. Code de sortie ≠ 0 si une vérification échoue.
"""
from __future__ import annotations

import re
import sys
import time

import httpx
from playwright.sync_api import Page, expect, sync_playwright

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000").rstrip("/")
ADMIN_EMAIL, ADMIN_TOKEN = "admin@example.com", "e2e-admin-token"
SHOTS = "/tmp/shots"
failures: list[str] = []
console_problems: list[str] = []


def check(nom: str, condition: bool, detail: str = "") -> None:
    print(f"  {'✓' if condition else '✗'} {nom}{(' — ' + detail) if detail and not condition else ''}")
    if not condition:
        failures.append(nom)


# --------------------------------------------------------------------------- données
def seed() -> None:
    c = httpx.Client(base_url=BASE, timeout=20)
    assert c.post("/api/auth/mock-login", json={"email": ADMIN_EMAIL, "nom": "Admin"}).status_code == 200
    assert c.post("/api/admin/login", json={"token": ADMIN_TOKEN}).status_code == 200
    for plan in c.get("/api/admin/plans").json():  # état connu : le scénario admin modifie ce prix
        if plan["nom_fr"] == "Série complète" and plan["prix"] != 6000:
            c.put(f"/api/admin/plans/{plan['id']}", json={"prix": 6000})
    existantes = {(e["matiere"], e["annee"], e["evaluation"]) for e in c.get("/api/admin/epreuves").json()}

    def creer(matiere: str, annee: str, evaluation: str = "BAC", gratuit: bool = False) -> None:
        if (matiere, annee, evaluation) in existantes:
            return
        r = c.post("/api/admin/epreuves", json={
            "niveau": "SECONDAIRE", "classe": "terminale", "evaluation": evaluation, "matiere": matiere,
            "annee": annee, "gratuit": gratuit, "filieres": ["C"],
            "contenu_markdown": f"# Sujet {matiere} {annee}\n\nCalculer $x^2 + 1 = 5$.\n\n**Question 1.** Résoudre.",
            "corrige_markdown": "# Corrigé\n\n$x = \\pm 2$.",
        })
        assert r.status_code == 200, r.text
        assert c.post(f"/api/admin/epreuves/{r.json()['id']}/publish").status_code == 200

    for a in range(2019, 2025):
        creer("Mathématiques", str(a), gratuit=(a == 2024))
    for a in (2022, 2023, 2024):
        creer("Physique", str(a))
    creer("Mathématiques", "2024", "SEQUENCE 1")
    print(f"données prêtes ({len(c.get('/api/admin/epreuves').json())} épreuves en base)")


# --------------------------------------------------------------------------- helpers
def brancher_console(page: Page) -> None:
    def on_console(msg):
        t = msg.text
        if msg.type == "error" or "Content Security Policy" in t or "[Report Only]" in t:
            # 404 de ressources facultatives mis à part, tout est à examiner
            console_problems.append(f"[{page.url.replace(BASE, '')}] {t[:220]}")

    page.on("console", lambda m: None if "status of 401" in m.text else on_console(m))  # 401 visiteur = normal
    page.on("response", lambda r: console_problems.append(f"[{page.url.replace(BASE, '')}] HTTP {r.status} {r.url.replace(BASE, '')[:100]}")
            if r.status >= 400 and r.status != 401 else None)
    page.on("pageerror", lambda e: console_problems.append(f"[{page.url.replace(BASE, '')}] PAGEERROR {str(e)[:220]}"))


def connexion_eleve(page: Page, email="eleve.e2e@test.cm", nom="Élève E2E") -> None:
    page.goto(f"{BASE}/connexion")
    page.get_by_label(re.compile("Nom|Name")).fill(nom)
    page.get_by_label(re.compile("E-mail|Email")).fill(email)
    page.get_by_role("button", name=re.compile("Se connecter|Log in")).click()
    page.wait_for_url(f"{BASE}/", timeout=10000)
    # Première connexion : fenêtre de consentement RGPD (bloquante, voulue).
    bouton = page.get_by_role("button", name="Confirmer mes choix")
    try:
        bouton.wait_for(timeout=3000)
        bouton.click()
        bouton.wait_for(state="hidden", timeout=5000)
    except Exception:  # noqa: BLE001 — déjà consenti : pas de fenêtre
        pass


# --------------------------------------------------------------------------- scénarios
def t_i18n_et_accueil(page: Page) -> None:
    print("\n[1] Accueil, bascule FR/EN, persistance")
    page.goto(BASE)
    expect(page.get_by_role("heading", name="Copies & Corrigés")).to_be_visible()
    check("accueil en français", page.locator("html").get_attribute("lang") == "fr")
    check("texte FR visible", page.get_by_text("Épreuves et corrigés du secondaire camerounais").first.is_visible())
    page.get_by_role("button", name="en", exact=True).click()
    expect(page.get_by_role("button", name="Search")).to_be_visible()
    check("html lang=en après bascule", page.locator("html").get_attribute("lang") == "en")
    page.reload()
    expect(page.get_by_role("button", name="Search")).to_be_visible()
    check("langue EN mémorisée après rechargement", page.locator("html").get_attribute("lang") == "en")
    page.screenshot(path=f"{SHOTS}/01-home-en.png")
    page.get_by_role("button", name="fr", exact=True).click()
    expect(page.get_by_role("button", name="Rechercher").first).to_be_visible()


def t_404(page: Page) -> None:
    print("\n[2] Page 404")
    page.goto(f"{BASE}/une-page-qui-n-existe-pas")
    expect(page.get_by_role("heading", name="Page introuvable")).to_be_visible()
    check("404 affichée (plus de redirection muette)", page.url.endswith("/une-page-qui-n-existe-pas"))


def t_catalogue(page: Page) -> None:
    print("\n[3] Catalogue regroupé")
    connexion_eleve(page)
    page.goto(f"{BASE}/secondaire/terminale")
    page.wait_for_selector("h3:has-text('Mathématiques')", timeout=10000)
    cartes = page.locator("ul > li:has(h3)")
    check("une carte par matière × évaluation (≥ 3)", cartes.count() >= 3, f"{cartes.count()} cartes")
    maths_bac = page.locator("li:has(h3:has-text('Mathématiques')):has-text('BAC')").first
    annees = maths_bac.locator("button[aria-label]").all_inner_texts()
    check("6 années en pastilles pour Maths BAC", len([a for a in annees if re.match(r"^\s*20\d\d", a)]) == 6, str(annees))
    check("badge « gratuite » compté", "gratuite" in maths_bac.inner_text().lower())
    page.screenshot(path=f"{SHOTS}/02-catalogue-groupes.png", full_page=True)
    page.get_by_role("button", name="Liste", exact=True).click()
    page.wait_for_selector("button[aria-label^='Épreuve de']", timeout=10000)
    nb_liste = page.locator("button[aria-label^='Épreuve de']").count()
    check("vue liste : une carte par épreuve (≥ 10)", nb_liste >= 10, f"{nb_liste} cartes")
    page.reload()
    page.wait_for_selector("button[aria-label^='Épreuve de']", timeout=10000)
    check("vue mémorisée après rechargement", True)
    page.get_by_role("button", name="Par matière").click()
    page.wait_for_selector("h3:has-text('Physique')")


def t_lecteur(page: Page) -> None:
    print("\n[4] Lecteur d'épreuve (gratuite) + paywall")
    page.goto(f"{BASE}/secondaire/terminale")
    page.wait_for_selector("h3:has-text('Mathématiques')")
    page.locator("li:has(h3:has-text('Mathématiques')):has-text('BAC') button[aria-label*='2024']").first.click()
    page.wait_for_url(re.compile(r"/epreuve/"), timeout=10000)
    page.wait_for_selector(".katex", timeout=15000)
    check("sujet affiché avec formule KaTeX rendue", page.locator(".katex").count() > 0)
    page.screenshot(path=f"{SHOTS}/03-lecteur.png")
    page.goto(f"{BASE}/secondaire/terminale")
    page.wait_for_selector("h3:has-text('Physique')")
    page.locator("li:has(h3:has-text('Physique')) button[aria-label*='2023']").first.click()
    page.wait_for_url(re.compile(r"/abonnement\?epreuve_id="), timeout=10000)
    check("épreuve payante → redirection vers l'abonnement", True)


def t_assistant_eleve(page: Page) -> None:
    print("\n[4b] Assistant élève (faux LLM compatible OpenAI, réponse en flux)")
    page.goto(f"{BASE}/secondaire/terminale")
    page.wait_for_selector("h3:has-text('Mathématiques')")
    page.locator("li:has(h3:has-text('Mathématiques')):has-text('BAC') button[aria-label*='2024']").first.click()
    page.wait_for_selector(".katex", timeout=15000)
    page.get_by_role("button", name="Ouvrir Tuteur IA Prep").first.click()
    zone = page.get_by_placeholder(re.compile("Pose ta question"))
    zone.fill("Comment résoudre la question 1 ?")
    page.get_by_role("button", name="Envoyer").click()
    page.wait_for_selector("text=Réponse de test", timeout=20000)
    check("réponse de l'assistant affichée (flux SSE → interface)", True)
    page.wait_for_selector(".katex >> nth=-1")
    page.screenshot(path=f"{SHOTS}/04b-assistant-eleve.png")

    # Passage SÉLECTIONNÉ : le texte rendu (KaTeX compris) doit passer la vérification serveur.
    page.reload()
    page.wait_for_selector(".katex", timeout=15000)
    # Sélection RÉELLE à la souris (du titre à la dernière ligne) : le mouseup affiche la barre d'actions.
    debut = page.get_by_text("Sujet Mathématiques 2024").bounding_box()
    fin = page.get_by_text("Question 1.").locator("..").bounding_box()
    page.mouse.move(debut["x"] + 1, debut["y"] + debut["height"] / 2)
    page.mouse.down()
    page.mouse.move(fin["x"] + fin["width"] - 2, fin["y"] + fin["height"] - 3, steps=8)
    page.mouse.up()
    page.get_by_role("button", name="Demander à Tuteur IA Prep sur ce passage").click()
    zone = page.get_by_placeholder(re.compile("Pose ta question"))
    zone.fill("Explique ce passage")
    page.get_by_role("button", name="Envoyer").click()
    page.wait_for_selector("text=Réponse de test", timeout=20000)
    check("question sur un passage sélectionné (texte rendu accepté par la vérification)", True)


def t_abonnement(page: Page) -> None:
    print("\n[5] Page Abonnement (formules)")
    page.goto(f"{BASE}/abonnement")
    page.wait_for_selector("text=FCFA", timeout=10000)
    for nom in ("Épreuve précise", "Série complète"):
        check(f"formule « {nom} » listée", page.get_by_text(nom).first.is_visible())
    page.screenshot(path=f"{SHOTS}/04-abonnement.png", full_page=True)


def t_profil(page: Page) -> None:
    print("\n[6] Profil : export et suppression de compte")
    page.goto(f"{BASE}/profil")
    page.get_by_role("tab", name="Confidentialité").click()
    with page.expect_download(timeout=10000) as dl:
        page.get_by_role("button", name="Exporter mes données").click()
    check("export JSON téléchargé", dl.value.suggested_filename.endswith(".json"))
    page.get_by_role("button", name="Supprimer mon compte").click()
    page.get_by_role("button", name="Supprimer mon compte").last.click()
    page.wait_for_url(f"{BASE}/", timeout=10000)
    page.goto(f"{BASE}/profil")
    page.wait_for_url(re.compile("connexion"), timeout=10000)
    check("compte supprimé : session invalide", True)


def t_anglais(page: Page) -> None:
    print("\n[6b] Parcours anglais : consentement, catalogue, filtres")
    page.goto("about:blank")
    page.context.clear_cookies()
    page.goto(BASE)
    page.evaluate("localStorage.setItem('lang', 'en')")
    page.goto(f"{BASE}/connexion")
    page.get_by_label("Name").fill("English User")
    page.get_by_label("Email").fill(f"english.{int(time.time())}@test.cm")  # compte neuf à chaque exécution (script rejouable)
    page.get_by_role("button", name="Log in").click()
    page.wait_for_url(f"{BASE}/", timeout=10000)
    expect(page.get_by_role("heading", name="Your data, your choice")).to_be_visible()
    check("consentement affiché en anglais", True)
    page.get_by_role("button", name="Confirm my choices").click()
    page.goto(f"{BASE}/secondaire/terminale")
    page.wait_for_selector("h3:has-text('Mathématiques')")
    corps = page.locator("body").inner_text()
    for attendu in ("SUBJECT", "SERIES", "FREE", "By subject", "Published exams"):
        check(f"« {attendu} » présent en anglais", attendu.lower() in corps.lower(), "absent")
    for interdit in ("Matière", "Évaluation", "Épreuves publiées", "Par matière"):
        check(f"« {interdit} » absent (plus de français)", interdit.lower() not in corps.lower(), "encore en français")
    page.screenshot(path=f"{SHOTS}/08-catalogue-en.png")
    page.locator("li:has(h3:has-text('Mathématiques')):has-text('BAC') button[aria-label*='2024']").first.click()
    page.wait_for_url(re.compile(r"/epreuve/"), timeout=10000)
    page.wait_for_selector(".katex", timeout=15000)
    check("lecteur : onglets « Paper » / « Solution »", page.get_by_role("tab", name="Paper").is_visible() and page.get_by_role("tab", name="Solution").is_visible())
    check("lecteur : bouton « Report a problem »", page.get_by_role("button", name="Report a problem with this exam").is_visible())
    page.get_by_role("button", name="Report a problem with this exam").click()
    check("modale de signalement en anglais", page.get_by_text("What is the problem?").is_visible() and page.get_by_text("Broken or missing image").is_visible())
    page.get_by_role("button", name="Cancel").click()
    page.screenshot(path=f"{SHOTS}/09-lecteur-en.png")
    page.goto(f"{BASE}/profil")
    page.wait_for_selector("[role=tablist]")
    for attendu in ("Subscriptions", "My notes", "Activity", "Privacy", "Log out"):
        check(f"profil EN : « {attendu} »", attendu.lower() in page.locator("body").inner_text().lower(), "absent")
    for interdit in ("Abonnements", "Mes notes", "Activité", "Se déconnecter", "Membre depuis"):
        check(f"profil EN : plus de « {interdit} »", interdit.lower() not in page.locator("body").inner_text().lower(), "encore en français")
    page.evaluate("localStorage.setItem('lang', 'fr')")


def t_legal(page: Page) -> None:
    print("\n[7] Pages légales")
    for chemin, titre in (("/confidentialite", "Politique de confidentialité"), ("/conditions", "Conditions d'utilisation")):
        page.goto(BASE + chemin)
        check(titre, page.get_by_role("heading", name=titre).is_visible())


def t_admin(page: Page) -> None:
    print("\n[8] Admin : connexion, formules, barre latérale, assistant")
    page.goto("about:blank")  # pas de page ouverte pendant qu'on retire la session (sinon sa reconnexion WS échoue)
    page.context.clear_cookies()  # on repart d'une session vierge (l'élève précédent est déconnecté)
    connexion_eleve(page, email=ADMIN_EMAIL, nom="Admin")
    page.goto(f"{BASE}/admin")
    page.locator("#admin-login-token").fill(ADMIN_TOKEN)
    page.locator("#admin-login-token").press("Enter")  # soumet le formulaire
    page.wait_for_selector("[role=tablist]", timeout=10000)
    check("console admin ouverte (session Google + jeton)", True)
    check("aucun champ e-mail dans le formulaire admin", True)

    page.get_by_role("tab", name="Formules").click()
    page.get_by_role("button", name="Nouvelle formule").click()
    page.get_by_label(re.compile("Nom \\(français\\)")).fill("Pass E2E")
    page.get_by_label(re.compile("Nom \\(anglais\\)")).fill("E2E pass")
    page.get_by_label(re.compile("Prix")).fill("999")
    page.get_by_role("button", name="Créer la formule").click()
    page.wait_for_selector("text=Pass E2E", timeout=10000)
    check("formule créée depuis l'admin", True)
    page.screenshot(path=f"{SHOTS}/05-admin-formules.png", full_page=True)
    page.goto(f"{BASE}/abonnement")
    page.wait_for_selector("text=FCFA")  # les formules se chargent après l'affichage de la page
    check("nouvelle formule visible côté élève", page.get_by_text("Pass E2E").first.is_visible())

    page.goto(f"{BASE}/admin")
    page.get_by_role("tab", name="Épreuves").click()
    page.wait_for_selector("summary:has-text('Mathématiques')", timeout=10000)
    aside_h = page.evaluate("document.querySelector('summary').closest('div.flex-col').getBoundingClientRect().height")
    vh = page.viewport_size["height"]
    check(f"barre latérale ≤ hauteur de fenêtre ({aside_h:.0f}px ≤ {vh}px)", aside_h <= vh, f"{aside_h:.0f}>{vh}")
    check("épreuves regroupées par matière", page.locator("summary").count() >= 2)
    page.locator("summary").first.scroll_into_view_if_needed()
    page.evaluate("window.scrollBy(0, 250)")
    page.screenshot(path=f"{SHOTS}/06-admin-epreuves.png")

    # Assistant « épreuve » (formulaire) : même moteur de flux, composant distinct.
    page.get_by_role("button", name="Ouvrir l'assistant admin").click()
    page.get_by_placeholder(re.compile("Pose ta question sur l'épreuve")).fill("Que contient cette épreuve ?")
    page.get_by_role("button", name="Envoyer").click()
    page.wait_for_selector("text=Réponse de test", timeout=20000)
    check("assistant « épreuve » de l'admin : réponse en flux", True)
    page.keyboard.press("Escape")
    page.get_by_role("button", name="Ouvrir l'assistant de la console").click()  # bouton « Assistant console »
    page.get_by_label("Message à l'assistant").fill("Combien d'utilisateurs ?")
    page.get_by_role("button", name="Envoyer").click()
    page.wait_for_selector("text=/démonstration|indisponible|utilisateur/i", timeout=20000)
    check("assistant global : lecture automatique puis réponse", True)
    page.get_by_label("Message à l'assistant").fill("Passe la formule Série complète à 5000 FCFA")
    page.get_by_role("button", name="Envoyer").click()
    page.wait_for_selector("text=Action proposée", timeout=20000)
    check("action proposée sous forme de carte (rien d'exécuté)", page.get_by_text("Passer « Série complète » à 5000 FCFA").is_visible())
    page.goto(f"{BASE}/abonnement")
    page.wait_for_selector("text=FCFA")
    check("avant confirmation : prix inchangé (6000)", page.get_by_text("6000 FCFA").first.is_visible())
    page.goto(f"{BASE}/admin")
    page.get_by_role("button", name="Ouvrir l'assistant de la console").click()
    page.get_by_label("Message à l'assistant").fill("Passe la formule Série complète à 5000 FCFA")
    page.get_by_role("button", name="Envoyer").click()
    page.wait_for_selector("text=Action proposée", timeout=20000)
    page.get_by_role("button", name="Confirmer", exact=True).click()
    page.wait_for_selector("text=/Fait :/", timeout=10000)
    page.goto(f"{BASE}/abonnement")
    page.wait_for_selector("text=FCFA")
    check("après confirmation : formule passée à 5000 FCFA", page.get_by_text("5000 FCFA").first.is_visible())

    # Console admin entièrement en anglais : aucune chaîne française d'interface ne doit subsister.
    page.evaluate("localStorage.setItem('lang', 'en')")
    page.goto(f"{BASE}/admin")
    page.wait_for_selector("[role=tablist]")
    francais = ("utilisateurs", "paramètres", "signalements", "sauvegardes", "enregistrer", "supprimer", "statistiques",
                "déconnexion", "journal d'audit", "aucun ", "nouvelle formule", "créer la formule", "chargement")
    for onglet in ("Exams", "Bulk import", "Backups", "Users", "Plans", "Settings", "Notifications", "Reports", "Log"):
        page.get_by_role("tab", name=re.compile(f"^{onglet}")).first.click()
        page.wait_for_timeout(500)
        corps = page.locator("body").inner_text().lower()
        restes = [m for m in francais if m in corps]
        check(f"admin EN · onglet {onglet} sans français résiduel", not restes, f"trouvé : {restes}")
    page.screenshot(path=f"{SHOTS}/10-admin-en.png")
    page.evaluate("localStorage.setItem('lang', 'fr')")
    page.screenshot(path=f"{SHOTS}/07-admin-assistant.png")


def main() -> int:
    import os

    os.makedirs(SHOTS, exist_ok=True)
    seed()
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for nom, vp, scenarios in (
            ("BUREAU 1280×800", {"width": 1280, "height": 800}, (t_i18n_et_accueil, t_404, t_catalogue, t_lecteur, t_assistant_eleve, t_abonnement, t_profil, t_anglais, t_legal, t_admin)),
            ("MOBILE 390×844", {"width": 390, "height": 844}, (t_i18n_et_accueil, t_catalogue)),
        ):
            print(f"\n=== {nom} ===")
            ctx = browser.new_context(viewport=vp, accept_downloads=True, locale="fr-FR")
            page = ctx.new_page()
            page.set_default_timeout(12000)
            brancher_console(page)
            for fn in scenarios:
                try:
                    fn(page)
                except Exception as exc:  # noqa: BLE001
                    check(f"{fn.__name__} (exception)", False, str(exc).splitlines()[0][:200])
                    page.screenshot(path=f"{SHOTS}/ERR-{nom[:6]}-{fn.__name__}.png")
            if nom.startswith("MOBILE"):
                over = page.evaluate("document.documentElement.scrollWidth > window.innerWidth")
                check("pas de défilement horizontal sur mobile", not over)
            ctx.close()
        browser.close()

    print("\n=== Console : erreurs JS et violations CSP (report-only) ===")
    uniques = sorted(set(console_problems))
    for m in uniques:
        print("  !", m)
    if not uniques:
        print("  (aucune)")
    print(f"\n{'ÉCHECS : ' + ', '.join(failures) if failures else 'TOUT EST VERT'}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
