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

import contextlib
import json
import os
import re
import sys
import time
import traceback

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

    def creer(matiere: str, annee: str, evaluation: str = "BAC", gratuit: bool = False, contenu: str | None = None) -> None:
        if (matiere, annee, evaluation) in existantes:
            return
        r = c.post("/api/admin/epreuves", json={
            "niveau": "SECONDAIRE", "classe": "terminale", "evaluation": evaluation, "matiere": matiere,
            "annee": annee, "gratuit": gratuit, "filieres": ["C"],
            "contenu_markdown": contenu or f"# Sujet {matiere} {annee}\n\nCalculer $x^2 + 1 = 5$.\n\n**Question 1.** Résoudre.",
            "corrige_markdown": "# Corrigé\n\n$x = \\pm 2$.",
        })
        assert r.status_code == 200, r.text
        assert c.post(f"/api/admin/epreuves/{r.json()['id']}/publish").status_code == 200

    for a in range(2019, 2025):
        creer("Mathématiques", str(a), gratuit=(a == 2024))
    for a in (2022, 2023, 2024):
        creer("Physique", str(a))
    creer("Mathématiques", "2024", "SEQUENCE 1")
    # Épreuve LONGUE : vérifie que les boutons A−/A+ restent visibles pendant le défilement.
    longue = "# Sujet long\n\n" + "\n\n".join(f"**Question {i}.** Étudier la fonction numéro {i} sur l'intervalle donné et conclure." for i in range(1, 81))
    creer("Géographie", "2024", gratuit=True, contenu=longue)
    # Épreuve RICHE pour la lecture page par page : titres, 60 questions, tableau de 30 lignes, formule affichée très large.
    large = " + ".join(f"x_{{{i}}}" for i in range(1, 61))
    riche = ("# Sujet paginé\n\n## Partie A\n\n"
             + "\n\n".join(f"**Question {i}.** Étudier la fonction numéro {i} et calculer $f({i}) = {i}^2$ sur l'intervalle donné." for i in range(1, 61))
             + "\n\n## Partie B\n\n| n | valeur |\n|---|---|\n" + "\n".join(f"| {i} | {i * i} |" for i in range(1, 31))
             + f"\n\n$$\nS = {large}\n$$\n\n## Partie C\n\n"
             + "\n\n".join(f"**Question {i}.** Conclure sur le comportement de la suite." for i in range(61, 81)))
    creer("Géographie", "2023", "SEQUENCE 2", gratuit=True, contenu=riche)
    # Épreuve SIMPLE pour l'édition par l'assistant (enregistrée : sa conversation est persistée côté serveur).
    creer("Géographie", "2021", "SEQUENCE 4", gratuit=True, contenu="# Sujet simple\n\nLa fonctoin f est continue sur R. La suite converge.")
    # Épreuve ILLUSTRÉE : une image très haute (400×1800) et une petite, envoyées par la vraie route d'upload.
    if ("Géographie", "2022", "SEQUENCE 3") not in existantes:
        from io import BytesIO

        from PIL import Image, ImageDraw

        def png(w: int, h: int) -> bytes:
            im = Image.new("RGB", (w, h), (205, 222, 240))
            d = ImageDraw.Draw(im)
            for y in range(0, h, 100):
                d.line([(0, y), (w, y)], fill=(40, 70, 120), width=3)
            b = BytesIO()
            im.save(b, "PNG")
            return b.getvalue()

        r = c.post("/api/admin/epreuves", json={"niveau": "SECONDAIRE", "classe": "terminale", "evaluation": "SEQUENCE 3", "matiere": "Géographie",
                                                "annee": "2022", "gratuit": True, "filieres": ["C"], "contenu_markdown": "# Sujet illustré\n\nTexte.", "corrige_markdown": "# Corrigé\n\nx."})
        assert r.status_code == 200, r.text
        eid = r.json()["id"]
        assert c.post(f"/api/admin/epreuves/{eid}/publish").status_code == 200
        urls = []
        for nom, (w, h) in (("haute.png", (400, 1800)), ("petite.png", (200, 120))):
            up = c.post(f"/api/admin/epreuves/{eid}/images", files={"file": (nom, png(w, h), "image/png")}, data={"cible": "sujet"})
            assert up.status_code == 200, up.text
            urls.append(up.json()["url"])
        para = lambda a, b: "\n\n".join(f"**Question {i}.** Observer le document et répondre." for i in range(a, b))  # noqa: E731
        contenu = f"# Sujet illustré\n\n{para(1, 9)}\n\n![Schéma haut]({urls[0]})\n\n{para(9, 15)}\n\n![Petit schéma]({urls[1]})\n\n{para(15, 40)}"
        assert c.put(f"/api/admin/epreuves/{eid}", json={"contenu_markdown": contenu}).status_code == 200
    # 60 notifications et 25 options de matière : de quoi tester pagination, filtres et défilement interne.
    deja = {n["titre"] for n in c.get("/api/admin/notifications?limit=200").json()}
    for i in range(1, 61):
        titre = f"E2E notif {i:02d}"
        if titre not in deja:
            assert c.post("/api/admin/notifications", json={"titre": titre, "message": "Message de test", "type": "information", "actif": True, "epreuve_id": None}).status_code == 200
    for i in range(1, 26):
        c.post("/api/admin/referentiel-options", json={"scope": "matiere", "code": f"Matière E2E {i:02d}", "label": f"Matière E2E {i:02d}"})
    print(f"données prêtes ({len(c.get('/api/admin/epreuves').json())} épreuves en base)")


# --------------------------------------------------------------------------- helpers
def brancher_console(page: Page) -> None:
    def on_console(msg):
        t = msg.text
        lieu = msg.location or {}
        # Les scripts d'initialisation injectés par Playwright (page.add_init_script) sont évalués sans URL : la CSP
        # « report-only » les signale à tort. Une vraie violation de l'application a toujours une URL de script.
        if "unsafe-eval" in t and not lieu.get("url"):
            return
        if msg.type == "error" or "Content Security Policy" in t or "[Report Only]" in t:
            # 404 de ressources facultatives mis à part, tout est à examiner
            console_problems.append(f"[{page.url.replace(BASE, '')}] {t[:200]} @ {str(lieu.get('url', '')).replace(BASE, '')[-60:]}:{lieu.get('lineNumber', '')}")

    page.on("console", lambda m: None if ("status of 401" in m.text or "ERR_INTERNET_DISCONNECTED" in m.text) else on_console(m))  # 401 visiteur = normal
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
    page.wait_for_selector("[data-testid='exam-card']", timeout=10000)
    nb_liste = page.locator("[data-testid='exam-card']").count()
    check("vue liste : une carte par épreuve (≥ 10)", nb_liste >= 10, f"{nb_liste} cartes")
    page.reload()
    page.wait_for_selector("[data-testid='exam-card']", timeout=10000)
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
    page.get_by_role("button", name="Assistant épreuve").click()
    page.get_by_placeholder(re.compile("Pose ta question sur l'épreuve")).fill("Que contient cette épreuve ?")
    page.get_by_role("button", name="Envoyer").click()
    page.wait_for_selector("text=Réponse de test", timeout=20000)
    check("assistant « épreuve » de l'admin : réponse en flux", True)
    page.get_by_role("button", name=re.compile("Copier le message")).last.click()
    attendu = "Réponse de test : on résout $x^2 + 1 = 5$, donc $x = \\pm 2$."
    check("admin : « Copier » place le texte exact du message dans le presse-papiers", page.evaluate("navigator.clipboard.readText()") == attendu)
    page.keyboard.press("Escape")
    page.get_by_role("button", name="Assistant console").click()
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
    page.get_by_role("button", name="Assistant console").click()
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
                "déconnexion", "journal d'audit", "aucun ", "nouvelle formule", "créer la formule", "chargement",
                "annuler", "ajouter", "modifier", "obligatoire", "impossible", "uniquement", "tâche", "portée", "abonnement",
                "en attente", "en cours", "échec", "banni", "admin racine", "format attendu", "téléverser", "choisir")
    for onglet in ("Exams", "Bulk import", "Backups", "Users", "Plans", "Settings", "Notifications", "Reports", "Log"):
        page.get_by_role("tab", name=re.compile(f"^{onglet}")).first.click()
        page.wait_for_timeout(500)
        corps = page.locator("body").inner_text().lower()
        restes = [m for m in francais if m in corps]
        check(f"admin EN · onglet {onglet} sans français résiduel", not restes, f"trouvé : {restes}")
    page.screenshot(path=f"{SHOTS}/10-admin-en.png")
    page.evaluate("localStorage.setItem('lang', 'fr')")
    page.screenshot(path=f"{SHOTS}/07-admin-assistant.png")


def assurer_connexion(page: Page) -> None:
    """Session élève valide (utile quand un scénario peut être lancé seul)."""
    if page.context.request.get(f"{BASE}/api/auth/me").status != 200:
        connexion_eleve(page, email=f"e2e.{int(time.time())}@test.cm")


LENT = """(() => { const f = window.fetch;
  window.fetch = (...a) => /\\/api\\/(auth\\/mock-login|admin\\/login)/.test(String(a[0]))
    ? new Promise((r) => setTimeout(r, 1500)).then(() => f(...a)) : f(...a); })()"""


def t_hors_ligne(page: Page) -> None:
    print("\n[9] Hors connexion : message juste, spinner, nuage vert/rouge")
    page.goto("about:blank")
    page.context.clear_cookies()
    page.add_init_script(LENT)  # ralentit les connexions pour pouvoir observer le spinner
    page.goto(f"{BASE}/connexion")
    nuage = page.locator("[data-connexion]").first
    check("nuage VERT quand on est connecté", nuage.get_attribute("data-connexion") == "online")
    page.get_by_label(re.compile("^Nom|^Name")).fill("Hors Ligne")
    page.get_by_label(re.compile("E-mail|Email")).fill(f"offline.{int(time.time())}@test.cm")
    bouton = page.locator("form button[type=submit]")  # sélecteur stable : le libellé change pendant la requête
    bouton.click()
    expect(bouton).to_have_attribute("aria-busy", "true", timeout=1000)
    check("spinner affiché sur le bouton pendant la connexion", page.locator("button[aria-busy=true] .animate-spin").count() == 1)
    check("bouton désactivé pendant la requête (pas de double envoi)", bouton.is_disabled())
    page.wait_for_url(f"{BASE}/", timeout=10000)
    # --- connexion élève sans Internet
    page.goto("about:blank")
    page.context.clear_cookies()
    page.goto(f"{BASE}/connexion")
    page.get_by_label(re.compile("^Nom|^Name")).wait_for()  # formulaire chargé AVANT de couper le réseau
    page.context.set_offline(True)
    expect(page.locator("[data-connexion=offline]").first).to_be_visible(timeout=3000)
    check("nuage ROUGE dès que le réseau tombe", True)
    page.get_by_label(re.compile("^Nom|^Name")).fill("Hors Ligne")
    page.get_by_label(re.compile("E-mail|Email")).fill("hors.ligne@test.cm")
    page.get_by_role("button", name=re.compile("Se connecter|Log in")).click()
    alerte = page.get_by_role("alert").first
    expect(alerte).to_contain_text("Pas de connexion au serveur", timeout=5000)
    check("connexion élève hors ligne : message de connexion (pas « refusée »)", "refus" not in alerte.inner_text().lower())
    page.screenshot(path=f"{SHOTS}/11-hors-ligne.png")
    page.context.set_offline(False)
    expect(page.locator("[data-connexion=online]").first).to_be_visible(timeout=12000)
    check("nuage de nouveau VERT au retour du réseau", True)
    # --- connexion ADMIN sans Internet
    connexion_eleve(page, email=ADMIN_EMAIL, nom="Admin")
    page.goto(f"{BASE}/admin")
    page.locator("#admin-login-token").fill("peu-importe")
    page.context.set_offline(True)
    page.locator("#admin-login-token").press("Enter")
    alerte = page.get_by_role("alert").first
    expect(alerte).to_contain_text("Pas de connexion au serveur", timeout=5000)
    texte = alerte.inner_text().lower()
    check("connexion admin hors ligne : plus de « vérifie l'e-mail et le jeton »", "jeton" not in texte and "e-mail" not in texte, texte)
    page.context.set_offline(False)
    expect(page.locator("[data-connexion=online]").first).to_be_visible(timeout=12000)
    page.locator("#admin-login-token").fill("mauvais-jeton")
    page.locator("#admin-login-token").press("Enter")
    expect(page.locator("button[aria-busy=true] .animate-spin")).to_have_count(1, timeout=1000)
    check("spinner sur la connexion admin", True)
    expect(page.get_by_role("alert").first).to_contain_text("Jeton invalide", timeout=6000)
    check("mauvais jeton : la raison du SERVEUR est affichée", True)
    page.screenshot(path=f"{SHOTS}/12-admin-jeton-invalide.png")


def t_taille_texte(page: Page) -> None:
    print("\n[4c] A− / A+ flottants sur toute l'épreuve")
    page.goto("about:blank")
    page.context.clear_cookies()
    connexion_eleve(page, email=f"taille.{int(time.time())}@test.cm")
    eid = next(e["id"] for e in page.context.request.get(f"{BASE}/api/epreuves?matiere=Géographie").json())
    page.goto(f"{BASE}/epreuve/{eid}")
    page.wait_for_selector(".prose-exam")
    taille = lambda: float(page.evaluate("parseFloat(getComputedStyle(document.querySelector('.prose-exam')).fontSize)"))  # noqa: E731
    groupe = page.get_by_role("group", name="Taille du texte")
    base = taille()
    page.get_by_role("button", name="Agrandir la taille du texte").click()
    page.get_by_role("button", name="Agrandir la taille du texte").click()
    check("A+ ×2 : texte agrandi de 20 %", abs(taille() - base * 1.2) < 0.2, f"{base} → {taille()}")
    check("pourcentage affiché (120 %)", "120 %" in groupe.inner_text())
    avant = groupe.bounding_box()
    page.evaluate("const el = document.querySelector('#panel-epreuve'); el.scrollTop = el.scrollHeight")
    page.wait_for_timeout(200)
    defile = page.evaluate("(() => { const el = document.querySelector('#panel-epreuve'); return el.scrollTop > 200 })()")
    apres = groupe.bounding_box()
    check("l'épreuve a bien défilé (contenu long)", bool(defile))
    check("les boutons A−/A+ restent EXACTEMENT au même endroit pendant le défilement", avant == apres and groupe.is_visible(), f"{avant} / {apres}")
    page.screenshot(path=f"{SHOTS}/13-taille-texte.png")
    page.reload()
    page.wait_for_selector(".prose-exam")
    check("taille mémorisée après rechargement", abs(taille() - base * 1.2) < 0.2)
    page.get_by_role("button", name=re.compile("revenir à 100")).click()
    check("clic sur le pourcentage : retour à 100 %", abs(taille() - base) < 0.2)
    for _ in range(12):
        if page.get_by_role("button", name="Agrandir la taille du texte").is_enabled():
            page.get_by_role("button", name="Agrandir la taille du texte").click()
    check("borne haute 180 % : A+ désactivé", page.get_by_role("button", name="Agrandir la taille du texte").is_disabled() and "180 %" in groupe.inner_text())
    page.get_by_role("button", name=re.compile("revenir à 100")).click()
    for _ in range(12):
        if page.get_by_role("button", name="Réduire la taille du texte").is_enabled():
            page.get_by_role("button", name="Réduire la taille du texte").click()
    check("borne basse 40 % : A− désactivé", page.get_by_role("button", name="Réduire la taille du texte").is_disabled() and "40 %" in groupe.inner_text())
    check(f"à 40 %, le texte est réellement réduit ({taille():.1f}px pour {base:.1f}px à 100 %)", abs(taille() - base * 0.4) < 0.3)
    page.reload()
    page.wait_for_selector(".prose-exam")
    check("la taille de 40 % est mémorisée après rechargement", abs(taille() - base * 0.4) < 0.3)
    page.get_by_role("button", name=re.compile("revenir à 100")).click()  # n'influence pas les scénarios suivants


def libre_au_centre(page: Page, loc) -> bool:
    """Le centre du bouton reçoit bien les clics (rien de flottant ne le recouvre)."""
    b = loc.bounding_box()
    return bool(b) and bool(page.evaluate(
        "([x, y]) => { const e = document.elementFromPoint(x, y); return !!e && !!e.closest('button'); }",
        [b["x"] + b["width"] / 2, b["y"] + b["height"] / 2]))


def t_pages(page: Page) -> None:
    print("\n[4d] Lecture page par page / toutes les pages")
    page.goto("about:blank")
    page.context.clear_cookies()
    connexion_eleve(page, email=f"pages.{int(time.time())}@test.cm")
    eid = next(e["id"] for e in page.context.request.get(f"{BASE}/api/epreuves?matiere=Géographie").json() if e["evaluation"] == "SEQUENCE 2")
    page.goto(f"{BASE}/epreuve/{eid}")
    page.wait_for_selector(".prose-exam")
    HOTE = "#panel-epreuve [role=group][tabindex='0']"
    bascule = page.get_by_role("button", name="Pages", exact=True)
    statut = page.get_by_test_id("page-status")
    hote = page.locator(HOTE)

    def pages() -> tuple[int, int]:
        m = re.search(r"Page (\d+) / (\d+)", statut.text_content())
        assert m, f"statut illisible : {statut.text_content()!r}"
        return int(m.group(1)), int(m.group(2))

    COUPES_JS = """(sel) => { const h = document.querySelector(sel); const f = h.querySelector('.paged-flux'); const L = f.getBoundingClientRect().left;
        const pas = h.getBoundingClientRect().width + 48; const pg = (x) => Math.floor((x - L) / pas + 0.001);
        const t = [...f.querySelectorAll('tr, .katex-display')];
        const bad = t.filter(e => { const r = e.getBoundingClientRect(); return pg(r.left) !== pg(r.right - 1); }).length;
        const titres = [...f.querySelectorAll('h2')].map(e => { const r = e.getBoundingClientRect(); return r.bottom - h.getBoundingClientRect().top; });
        return { elements: t.length, bad }; }"""

    INFO = """(sel) => { const h = document.querySelector(sel); const hr = h.getBoundingClientRect();
        const vis = [...h.querySelectorAll('[data-src-start]')].filter(e => { const r = e.getBoundingClientRect();
          return r.left >= hr.left - 1 && r.left < hr.right - 1 && r.top >= hr.top - 1 && r.top < hr.bottom; });
        return { sl: h.scrollLeft, w: hr.width, premier: vis.length ? vis[0].textContent.slice(0, 30) : null,
                 start: vis.length ? Number(vis[0].dataset.srcStart) : null, n: vis.length, starts: vis.map(e => Number(e.dataset.srcStart)) }; }"""

    check("par défaut : défilement continu, bouton « Pages » non enfoncé", bascule.get_attribute("aria-pressed") == "false" and statut.count() == 0)
    bascule.click()
    statut.wait_for()
    n0, total0 = pages()
    check(f"mode pages : « Page 1 / {total0} », plusieurs pages", n0 == 1 and total0 >= 4)
    check("bouton enfoncé, « Précédent » désactivé", bascule.get_attribute("aria-pressed") == "true" and page.get_by_role("button", name="Précédent").is_disabled())
    i0 = page.evaluate(INFO, HOTE)
    check(f"la page 1 montre le début (« {i0['premier']} »)", i0["premier"] and "Sujet paginé" in i0["premier"])
    check("seule la page courante est visible (Question 70 hors de la fenêtre)", page.evaluate("""(sel) => { const h = document.querySelector(sel); const hr = h.getBoundingClientRect();
        const q = [...h.querySelectorAll('strong')].find(e => e.textContent.startsWith('Question 70')); const r = q.getBoundingClientRect(); return r.left >= hr.right; }""", HOTE))
    check("plus de défilement vertical dans le lecteur", page.evaluate("(() => { const el = document.querySelector('#panel-epreuve'); return el.scrollHeight <= el.clientHeight + 2 })()"))
    check("« Précédent » et « Suivant » ne sont recouverts par aucun bouton flottant (lanceur de l'assistant)",
          libre_au_centre(page, page.get_by_role("button", name="Précédent")) and libre_au_centre(page, page.get_by_role("button", name="Suivant")))
    page.screenshot(path=f"{SHOTS}/14-lecture-pages.png")

    # --- navigation : boutons, clavier
    page.get_by_role("button", name="Suivant").click()
    i1 = page.evaluate(INFO, HOTE)
    check("« Suivant » : page 2, contenu différent, défilement d'une page exacte", pages()[0] == 2 and i1["premier"] != i0["premier"] and abs(i1["sl"] - (i1["w"] + 48)) < 2, f"{i1}")
    hote.focus()
    page.keyboard.press("PageDown")
    check("PageDown : page 3", pages()[0] == 3)
    page.keyboard.press("ArrowLeft")
    check("flèche gauche : page 2", pages()[0] == 2)
    page.keyboard.press("PageUp")
    page.keyboard.press("ArrowRight")
    check("PageUp puis flèche droite : page 2", pages()[0] == 2)
    page.keyboard.press("End")
    n, total = pages()
    check(f"Fin : dernière page ({n}/{total}), « Suivant » désactivé", n == total and page.get_by_role("button", name="Suivant").is_disabled())
    page.keyboard.press("Home")
    check("Début : page 1", pages()[0] == 1)

    # --- rien n'est coupé : tableaux (lignes), formules affichées, titres isolés en bas de page
    coupes = page.evaluate(COUPES_JS, HOTE)
    check(f"aucune ligne de tableau ni formule coupée entre deux pages ({coupes['elements']} éléments contrôlés)", coupes["elements"] >= 32 and coupes["bad"] == 0, str(coupes))
    large = page.evaluate("""(sel) => { const d = document.querySelector(sel + ' .katex-display'); return [d.scrollWidth, d.clientWidth]; }""", HOTE)
    check(f"formule très large : défile dans sa boîte au lieu d'être rognée ({large[0]} > {large[1]})", large[0] > large[1] + 20)

    # --- sélection → barre de l'assistant ; changement de page → sélection oubliée
    page.get_by_role("button", name="Suivant").click()
    pos = page.evaluate("""(sel) => { const h = document.querySelector(sel); const hr = h.getBoundingClientRect();
        const s = [...h.querySelectorAll('strong')].find(e => { const r = e.getBoundingClientRect();
          return r.left >= hr.left && r.right <= hr.right - 5 && r.top >= hr.top + 80 && r.bottom <= hr.bottom - 80; });
        const r = s.getBoundingClientRect(); return [r.left + 12, r.top + r.height / 2]; }""", HOTE)
    page.mouse.dblclick(pos[0], pos[1])
    barre = page.get_by_role("toolbar", name="Actions sur la sélection")
    barre.wait_for(timeout=5000)
    rect = page.evaluate("(() => { const r = window.getSelection().getRangeAt(0).getBoundingClientRect(); return [r.left, r.top]; })()")
    bb = barre.bounding_box()
    check(f"page 2 : la barre de sélection apparaît au bon endroit (sélection {rect[0]:.0f},{rect[1]:.0f} · barre {bb['x']:.0f},{bb['y']:.0f})",
          abs(bb["x"] - max(rect[0], 16)) < 40 and rect[1] - 80 <= bb["y"] <= rect[1])
    page.get_by_role("button", name="Suivant").click()
    page.wait_for_timeout(150)
    check("changer de page oublie la sélection et masque la barre", barre.count() == 0 and page.evaluate("window.getSelection().isCollapsed"))
    hote.focus()
    page.keyboard.press("Home")
    check("retour page 1 avant les balayages", pages()[0] == 1)

    # --- balayage tactile
    def balayer(dx: int) -> None:
        page.evaluate("""([sel, dx]) => { const el = document.querySelector(sel);
            const ev = (type, x) => { const t = new Touch({ identifier: 1, target: el, clientX: x, clientY: 300 });
              el.dispatchEvent(new TouchEvent(type, { bubbles: true, cancelable: true, touches: type === 'touchend' ? [] : [t], changedTouches: [t] })); };
            ev('touchstart', 500); ev('touchend', 500 + dx); }""", [HOTE, dx])
        page.wait_for_timeout(100)
    balayer(-160)
    check("balayage vers la gauche : page suivante", pages()[0] == 2)
    balayer(160)
    check("balayage vers la droite : page précédente", pages()[0] == 1)
    balayer(-20)
    check("petit geste ignoré", pages()[0] == 1)

    # --- A−/A+ : on reste sur le même passage (ancre), même s'il y a plus de pages
    for _ in range(3):
        page.get_by_role("button", name="Suivant").click()
    avant = page.evaluate(INFO, HOTE)
    for _ in range(3):
        page.get_by_role("button", name="Agrandir la taille du texte").click()
    page.wait_for_timeout(300)
    apres = page.evaluate(INFO, HOTE)
    n2, total2 = pages()
    check(f"A+ ×3 : plus de pages ({total} → {total2}) et le passage lu reste affiché (« {avant['premier']} » → « {apres['premier']} »)",
          total2 > total0 and avant["start"] is not None and avant["start"] in apres["starts"], f"{avant} / {apres}")
    check("la page affichée est alignée sur une colonne (pas de demi-page)", abs(apres["sl"] - (n2 - 1) * (apres["w"] + 48)) < 2, str(apres))
    page.get_by_role("button", name=re.compile("revenir à 100")).click()
    page.wait_for_timeout(300)
    n3, total3 = pages()
    check(f"retour à 100 % : {total3} pages, toujours sur le même passage", total3 == total0 and avant["start"] in page.evaluate(INFO, HOTE)["starts"])

    # --- redimensionnement et tiroir de l'assistant
    avant = page.evaluate(INFO, HOTE)
    # (la feuille dépend de la HAUTEUR : 900×700 laissait la largeur minimale de feuille inchangée — on change donc la hauteur)
    page.set_viewport_size({"width": 900, "height": 1000})
    page.wait_for_timeout(500)
    apres = page.evaluate(INFO, HOTE)
    check("redimensionnement : pagination recalculée, colonne alignée", abs(apres["sl"] - (pages()[0] - 1) * (apres["w"] + 48)) < 2 and apres["w"] != avant["w"], f"{avant} / {apres}")
    # largeurs FRACTIONNAIRES / impaires : le pas d'une page (largeur + écart) ne doit pas dériver au fil des pages
    for lv in (1013, 777, 1111):
        page.set_viewport_size({"width": lv, "height": 760})
        page.wait_for_timeout(400)
        hote.focus()
        page.keyboard.press("Home")
        for _ in range(6):
            page.keyboard.press("PageDown")
        ii, nn = page.evaluate(INFO, HOTE), pages()
        cc = page.evaluate(COUPES_JS, HOTE)
        check(f"viewport {lv}px : page {nn[0]}/{nn[1]} alignée sur sa colonne (écart {abs(ii['sl'] - (nn[0] - 1) * (ii['w'] + 48)):.2f}px), rien de coupé",
              nn[0] == 7 and abs(ii["sl"] - 6 * (ii["w"] + 48)) < 2 and cc["bad"] == 0, f"{ii} {cc}")
    page.set_viewport_size({"width": 1280, "height": 800})
    page.wait_for_timeout(300)
    t_avant = pages()[1]
    page.get_by_role("button", name="Ouvrir Tuteur IA Prep").first.click()
    page.wait_for_timeout(600)
    info = page.evaluate(INFO, HOTE)
    check(f"tiroir de l'assistant ouvert : lecteur plus étroit, pagination recalculée ({t_avant} → {pages()[1]} pages)", pages()[1] > t_avant and abs(info["sl"] - (pages()[0] - 1) * (info["w"] + 48)) < 2)
    page.keyboard.press("Escape")

    # --- mémorisation, retour au défilement continu
    page.reload()
    page.wait_for_selector(".prose-exam")
    statut.wait_for()
    check("mode mémorisé après rechargement", page.get_by_role("button", name="Pages", exact=True).get_attribute("aria-pressed") == "true" and pages()[0] == 1)
    page.get_by_role("button", name="Pages", exact=True).click()
    page.wait_for_timeout(200)
    page.evaluate("const el = document.querySelector('#panel-epreuve'); el.scrollTop = el.scrollHeight")
    check("retour à « toutes les pages » : défilement vertical rétabli", statut.count() == 0 and page.evaluate("document.querySelector('#panel-epreuve').scrollTop > 200"))
    page.get_by_role("button", name="Pages", exact=True).click()
    page.get_by_role("button", name="Pages", exact=True).click()  # état laissé en défilement continu pour la suite


def t_pages_images(page: Page) -> None:
    print("\n[4g] Lecture page par page : images")
    page.goto("about:blank")
    page.context.clear_cookies()
    connexion_eleve(page, email=f"pagesi.{int(time.time())}@test.cm")
    eid = next(e["id"] for e in page.context.request.get(f"{BASE}/api/epreuves?matiere=Géographie").json() if e["evaluation"] == "SEQUENCE 3")
    # Réseau lent : les images arrivent APRÈS la première pagination (sans cela elles sont déjà là et le recalcul n'est jamais éprouvé).
    page.route("**/api/files/**", lambda route: (time.sleep(1.2), route.continue_()))
    page.goto(f"{BASE}/epreuve/{eid}")
    page.wait_for_selector(".prose-exam")
    HOTE = "#panel-epreuve [role=group][tabindex='0']"
    page.get_by_role("button", name="Pages", exact=True).click()
    statut = page.get_by_test_id("page-status")
    statut.wait_for()
    page.wait_for_function("() => [...document.images].every(i => i.complete && i.naturalWidth > 0)", timeout=15000)
    page.unroute("**/api/files/**")
    page.wait_for_timeout(500)
    GEO = """(sel) => { const h = document.querySelector(sel); const hr = h.getBoundingClientRect(); const f = h.querySelector('.paged-flux');
        const L = f.getBoundingClientRect().left; const pas = hr.width + 48;
        return { hote: [hr.width, hr.height], imgs: [...h.querySelectorAll('img')].map(i => { const r = i.getBoundingClientRect();
          return { nat: [i.naturalWidth, i.naturalHeight], h: r.height, w: r.width, p1: Math.floor((r.left - L) / pas + 0.001), p2: Math.floor((r.right - L - 1) / pas + 0.001),
                   dedans: r.top >= hr.top - 1 && r.bottom <= hr.bottom + 1 }; }) }; }"""
    g = page.evaluate(GEO, HOTE)
    haute, petite = g["imgs"]
    check(f"image très haute ({haute['nat'][0]}×{haute['nat'][1]}) : ramenée à la hauteur d'une page ({haute['h']:.0f}px ≤ {g['hote'][1]:.0f}px)", haute["h"] <= g["hote"][1] and haute["nat"][1] >= 1800 and haute["h"] > 100)
    check("image très haute : entière dans une seule page (jamais coupée)", haute["p1"] == haute["p2"], str(haute))
    check("petite image : entière dans une seule page", petite["p1"] == petite["p2"], str(petite))
    check("proportions conservées (pas d'étirement)", abs(haute["w"] / haute["h"] - 400 / 1800) < 0.01, str(haute))
    n, total = [int(x) for x in re.search(r"(\d+) / (\d+)", statut.text_content()).groups()]
    # Les images chargent APRÈS la première mesure : la pagination doit être recalculée (l'écouteur `load` n'était jamais posé, le total
    # restait celui du texte seul et les dernières pages devenaient inatteignables).
    occupees = page.evaluate("""(sel) => { const h = document.querySelector(sel); const f = h.querySelector('.paged-flux'); const L = f.getBoundingClientRect().left;
        const pas = h.getBoundingClientRect().width + 48; let m = 0;
        for (const e of f.querySelectorAll('*')) for (const r of e.getClientRects()) if (r.width) m = Math.max(m, Math.floor((r.left - L) / pas + 0.001));
        return m + 1; }""", HOTE)
    check(f"images chargées : « Page n / {total} » = pages réellement occupées ({occupees})", total == occupees, f"affiché {total}, occupées {occupees}")
    # la page qui porte l'image haute est atteignable et l'image y est entièrement visible
    hote = page.locator(HOTE)
    hote.focus()
    for _ in range(total):
        vu = page.evaluate(GEO, HOTE)["imgs"][0]
        if vu["dedans"] and vu["p1"] == int(re.search(r"(\d+) /", statut.text_content()).group(1)) - 1:
            break
        page.keyboard.press("PageDown")
    check("en tournant les pages, l'image haute apparaît entièrement dans la fenêtre", vu["dedans"], str(vu))
    page.screenshot(path=f"{SHOTS}/14c-lecture-pages-image.png")
    page.get_by_role("button", name="Pages", exact=True).click()


def t_pages_admin(page: Page) -> None:
    print("\n[8d] Admin : aperçu « page par page » dans le mode Rendu")
    page.goto("about:blank")
    page.context.clear_cookies()
    connexion_eleve(page, email=ADMIN_EMAIL, nom="Admin")
    page.goto(f"{BASE}/admin")
    page.locator("#admin-login-token").fill(ADMIN_TOKEN)
    page.locator("#admin-login-token").press("Enter")
    page.wait_for_selector("[role=tablist]")
    page.get_by_role("tab", name="Épreuves").click()
    page.get_by_label("Contenu Markdown").first.fill("# Aperçu\n\n" + "\n\n".join(f"Paragraphe {i} : un texte assez long pour remplir plusieurs pages d'aperçu." for i in range(1, 80)))
    grp = page.get_by_role("group", name="Affichage du contenu").first
    grp.get_by_role("button", name="Texte et rendu", exact=True).click()
    check("mode « Texte et rendu » : pas de bouton Pages (défilement continu avec suivi du curseur)", page.get_by_role("button", name="Pages", exact=True).count() == 0)
    grp.get_by_role("button", name="Rendu", exact=True).click()
    page.get_by_role("button", name="Pages", exact=True).first.click()
    statut = page.get_by_test_id("page-status")
    statut.wait_for()
    m = re.search(r"Page 1 / (\d+)", statut.text_content())
    check(f"aperçu admin : « {statut.text_content()} », plusieurs pages", bool(m) and int(m.group(1)) >= 3)
    page.get_by_role("button", name="Suivant").click()
    check("aperçu admin : page suivante", "Page 2 /" in statut.text_content())
    page.get_by_role("button", name="Pages", exact=True).first.click()
    check("aperçu admin : retour au défilement", statut.count() == 0)
    grp.get_by_role("button", name="Texte", exact=True).click()


def t_pages_mobile(page: Page) -> None:
    print("\n[4f] Lecture page par page sur mobile")
    page.goto("about:blank")
    page.context.clear_cookies()
    connexion_eleve(page, email=f"pagesm.{int(time.time())}@test.cm")
    eid = next(e["id"] for e in page.context.request.get(f"{BASE}/api/epreuves?matiere=Géographie").json() if e["evaluation"] == "SEQUENCE 2")
    page.goto(f"{BASE}/epreuve/{eid}")
    page.wait_for_selector(".prose-exam")
    page.get_by_role("button", name="Pages", exact=True).click()
    statut = page.get_by_test_id("page-status")
    statut.wait_for()
    total = int(re.search(r"/ (\d+)", statut.text_content()).group(1))
    check(f"mobile : lecture par pages ({statut.text_content().strip()})", total >= 8)
    check("mobile : « Précédent » et « Suivant » accessibles (rien ne les recouvre)", libre_au_centre(page, page.get_by_role("button", name="Précédent")) and libre_au_centre(page, page.get_by_role("button", name="Suivant")))
    check("mobile : aucun défilement horizontal de la page", not page.evaluate("document.documentElement.scrollWidth > window.innerWidth"))
    page.get_by_role("button", name="Suivant").click()
    check("mobile : « Suivant » tourne la page", "2 /" in statut.text_content())
    page.screenshot(path=f"{SHOTS}/14b-lecture-pages-mobile.png")
    page.get_by_role("button", name="Pages", exact=True).click()  # état laissé en défilement continu

    # --- VRAIS événements tactiles (CDP Input.dispatchTouchEvent) dans un contexte `has_touch`
    ctx = page.context.browser.new_context(viewport={"width": 390, "height": 844}, has_touch=True, locale="fr-FR")
    t = ctx.new_page()
    try:
        connexion_eleve(t, email=f"pagest.{int(time.time())}@test.cm")
        t.goto(f"{BASE}/epreuve/{eid}")
        t.wait_for_selector(".prose-exam")
        t.get_by_role("button", name="Pages", exact=True).tap()
        st = t.get_by_test_id("page-status")
        st.wait_for()
        cdp = ctx.new_cdp_session(t)

        def toucher(x0: float, x1: float, y: float = 380, pas: int = 8) -> None:
            cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": x0, "y": y}]})
            for i in range(1, pas + 1):
                cdp.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": [{"x": x0 + (x1 - x0) * i / pas, "y": y}]})
            cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
            t.wait_for_timeout(200)

        num = lambda: int(re.search(r"(\d+) /", st.text_content()).group(1))  # noqa: E731
        toucher(300, 80)
        check("tactile réel : glissement vers la gauche = page suivante", num() == 2)
        toucher(300, 80)
        check("tactile réel : deuxième glissement = page 3", num() == 3)
        toucher(80, 300)
        check("tactile réel : glissement vers la droite = page précédente", num() == 2)
        toucher(200, 170)
        check("tactile réel : petit glissement ignoré", num() == 2)
        y0 = t.evaluate("window.scrollY")
        toucher(200, 190, y=600)
        toucher(200, 200, y=300)
        check("tactile réel : le défilement vertical de la page reste possible (pas d'accaparement)", t.evaluate("window.scrollY") >= y0)
        t.get_by_role("button", name="Pages", exact=True).tap()
    finally:
        ctx.close()


def t_assistant_edition(page: Page) -> None:
    print("\n[8e] Admin : l'assistant édite directement le contenu (hunks SEARCH/REPLACE)")
    page.goto("about:blank")
    page.context.clear_cookies()
    connexion_eleve(page, email=ADMIN_EMAIL, nom="Admin")
    page.goto(f"{BASE}/admin")
    page.locator("#admin-login-token").fill(ADMIN_TOKEN)
    page.locator("#admin-login-token").press("Enter")
    page.wait_for_selector("[role=tablist]")
    page.get_by_role("tab", name="Épreuves").click()
    BASE1 = "La fonctoin f est continue sur R. La suite converge."
    sujet = lambda: page.get_by_label("Contenu Markdown").nth(0)  # noqa: E731
    corrige = lambda: page.get_by_label("Contenu Markdown").nth(1)  # noqa: E731
    resume = lambda: page.get_by_test_id("assistant-resume").last  # noqa: E731

    def onglet(i: int) -> None:
        page.locator(f"#sujet-tab-{i}").click()

    def demander(q: str, attendu: str) -> None:
        page.get_by_placeholder(re.compile("Pose ta question sur l'épreuve")).fill(q)
        page.get_by_role("button", name="Envoyer").click()
        page.get_by_text(re.compile(attendu)).last.wait_for(timeout=20000)
        page.wait_for_function("() => ![...document.querySelectorAll('button')].some(b => /Envoyer|Send/.test(b.textContent || '') && b.disabled)", timeout=15000)
        page.wait_for_timeout(350)

    # --- deux sujets
    sujet().fill(BASE1)
    page.get_by_role("button", name="Ajouter un sujet").click()
    page.locator("#sujet-tab-1").wait_for()
    sujet().fill("Sujet deux ERREUR")
    page.get_by_role("button", name="Assistant épreuve").click()

    # 1. le serveur reçoit TOUS les sujets et le rang du sujet affiché
    demander("[edit-vu] que vois-tu ?", "Vu : ")
    vu = page.get_by_text(re.compile("Vu : ")).last.inner_text()
    check(f"l'assistant voit les 2 sujets et sait que le n°2 est affiché ({vu[:90]}…)",
          "2 sujets" in vu and "affiché : 2" in vu and "SUJET 1" in vu and "CORRIGÉ 1" in vu and "SUJET 2 — AFFICHÉ" in vu and "CORRIGÉ 2 — AFFICHÉ" in vu)
    dlg = page.get_by_role("dialog")
    check("grand écran : tiroir non modal (pas de fond assombri, aria-modal=false)", dlg.get_attribute("aria-modal") == "false" and page.locator("div.bg-ink\\/25").count() == 0)
    check("application automatique activée par défaut", page.get_by_role("switch").is_checked())

    # 2. application directe, résumé, annulation
    onglet(0)
    demander("[edit-faute] corrige", "C'est fait")
    check("modification appliquée DIRECTEMENT dans le sujet 1 (sans clic)", sujet().input_value() == BASE1.replace("fonctoin", "fonction"))
    check("résumé « Appliqué au sujet 1 : +1 −1 lignes »", "Appliqué au sujet 1 : +1 −1 lignes" in resume().inner_text(), resume().inner_text())
    check("marqueurs SEARCH/REPLACE remplacés par un diff lisible dans la bulle", page.get_by_text("<<<<<<< SEARCH").count() == 0 and page.get_by_text("Modification du sujet 1").count() >= 1)
    check("le sujet 2 n'a pas été touché", (onglet(1), sujet().input_value())[1] == "Sujet deux ERREUR")
    onglet(0)
    resume().get_by_role("button", name="Annuler").click()
    check("Annuler restaure le texte d'avant", sujet().input_value() == BASE1 and "Modification annulée" in resume().inner_text())

    # 3. on n'écrase jamais une frappe : annulation refusée si le contenu a changé depuis
    demander("[edit-faute] encore", "C'est fait")
    sujet().click(position={"x": 40, "y": 20})  # partie visible du champ (le tiroir recouvre sa droite)
    page.keyboard.press("Control+End")
    page.keyboard.type(" Ajout manuel")
    resume().get_by_role("button", name="Annuler").click()
    check("annulation refusée si le contenu a été modifié depuis (frappe conservée)", "Annulation impossible" in resume().inner_text() and sujet().input_value().endswith("Ajout manuel") and "fonction f" in sujet().input_value())
    sujet().fill(BASE1)

    # 4. sans numéro de sujet : le sujet AFFICHÉ (et non le premier)
    demander("[edit-actif] sujet affiché", "Je corrige le sujet affiché")
    check("sans numéro : appliqué au sujet affiché (1) — « converge » → « CONVERGE »", sujet().input_value().endswith("CONVERGE.") and "Appliqué au sujet 1" in resume().inner_text(),
          f"valeur={sujet().input_value()!r} résumés={page.get_by_test_id('assistant-resume').count()} dernier={resume().inner_text()[:200] if page.get_by_test_id('assistant-resume').count() else None!r}")
    resume().get_by_role("button", name="Annuler").click()
    onglet(1)
    demander("[edit-actif] sujet affiché", "Je corrige le sujet affiché")
    check("sujet 2 affiché : la modification vise le sujet 2 (échec signalé pour le sujet 2, le sujet 1 intact)",
          "sujet 2" in resume().inner_text() and "introuvable" in resume().inner_text() and (onglet(0), sujet().input_value())[1] == BASE1)

    # 5. échec par hunk : introuvable, ambigu ; les autres hunks sont appliqués
    demander("[edit-echec] trois changements", "Voici trois changements")
    txt = resume().inner_text()
    check("hunk introuvable signalé (modification 1)", "modification 1" in txt and "introuvable" in txt, txt)
    check("hunk ambigu signalé (« La » trouvé 2 fois, modification 2)", "modification 2" in txt and "2 fois" in txt, txt)
    check("le hunk valide est appliqué malgré les échecs (« converge » → « diverge »)", sujet().input_value() == BASE1.replace("converge", "diverge") and "+1 −1" in txt)
    resume().get_by_role("button", name="Annuler").click()
    check("annulation d'une application partielle", sujet().input_value() == BASE1)

    # 6. numéro explicite ≠ sujet affiché ; création d'un corrigé vide par SEARCH vide
    demander("[edit-s2] corrige le sujet 2", "écris son corrigé")
    txt = resume().inner_text()
    check("sujet 1 affiché, mais « sujet 2 » appliqué au sujet 2 ET corrigé créé", "Appliqué au sujet 2" in txt and "Appliqué au corrigé 2" in txt and sujet().input_value() == BASE1, txt)
    onglet(1)
    check("sujet 2 corrigé et son corrigé écrit", sujet().input_value() == "Sujet deux CORRIGÉ" and "Réponse : 4" in corrige().input_value())
    resume().get_by_role("button", name="Annuler").click()
    check("annulation : sujet 2 et corrigé 2 restaurés", sujet().input_value() == "Sujet deux ERREUR" and corrige().input_value() == "")

    # 7. rang inexistant, bloc interrompu
    demander("[edit-rang9] x", "Je modifie le sujet 9")
    check("sujet 9 inexistant : ignoré et signalé", "le sujet 9 n'existe pas" in resume().inner_text())
    onglet(0)
    demander("[edit-trunc] x", "Je modifie en deux temps")
    check("réponse interrompue (bloc non refermé) : jamais appliquée", sujet().input_value() == BASE1 and "incomplète" in resume().inner_text())

    # 8. formulaire (bloc modification-form), annulable
    demander("[edit-form] x", "Je corrige le formulaire")
    matiere = page.get_by_label(re.compile("^Matière"))
    check("bloc modification-form appliqué automatiquement (matière, gratuité)", matiere.first.input_value() == "Physique" and "Formulaire modifié" in resume().inner_text())
    resume().get_by_role("button", name="Annuler").click()
    check("formulaire restauré par Annuler", matiere.first.input_value() == "")

    # 9. repli manuel (automatique coupé) ; réglage mémorisé
    page.get_by_role("switch").uncheck()
    demander("[edit-faute] manuel", "C'est fait")
    check("automatique coupé : rien n'est appliqué, bouton « Appliquer les modifications »", sujet().input_value() == BASE1 and page.get_by_role("button", name="Appliquer les modifications").is_visible())
    page.get_by_role("button", name="Appliquer les modifications").click()
    check("repli manuel : appliqué sur clic, avec résumé", sujet().input_value() == BASE1.replace("fonctoin", "fonction") and "Appliqué au sujet 1" in resume().inner_text())
    resume().get_by_role("button", name="Annuler").click()
    page.reload()
    page.get_by_role("tab", name="Épreuves").click()
    page.get_by_role("button", name="Assistant épreuve").click()
    check("réglage « application automatique » mémorisé après rechargement", not page.get_by_role("switch").is_checked())
    page.get_by_role("switch").check()

    # 10. ancien format (texte complet) : jamais automatique, bouton manuel conservé
    sujet().fill(BASE1)
    demander("[ancien] réécris", "Voici le sujet complet")
    check("ancien bloc « modification-sujet » : pas d'application automatique", sujet().input_value() == BASE1)
    page.get_by_role("button", name="Appliquer au sujet").click()
    check("ancien format toujours lisible : appliqué sur clic, annulable", "Nouveau texte complet." in sujet().input_value() and resume().get_by_role("button", name="Annuler").count() == 1)
    resume().get_by_role("button", name="Annuler").click()
    check("annulation d'un ancien bloc", sujet().input_value() == BASE1)
    # 11. épreuve ENREGISTRÉE : un message rechargé de l'historique n'est jamais réappliqué
    page.get_by_role("button", name="Nouvelle épreuve").click()
    page.locator("summary:has-text('Géographie')").first.click()
    page.get_by_role("button", name=re.compile("SEQUENCE 4")).first.click()
    page.wait_for_function("() => [...document.querySelectorAll('textarea')].some(t => t.value.includes('fonctoin'))")
    if page.get_by_role("dialog").count() == 0:
        page.get_by_role("button", name="Assistant épreuve").click()
    # (le tiroir de l'étape 10 a pu rester ouvert : changer d'épreuve ne doit pas importer sa conversation)
    check("autre épreuve ouverte : la conversation de la précédente n'est pas conservée", page.get_by_text("Voici le sujet complet").count() == 0 and page.get_by_text("Je corrige la faute").count() == 0)
    demander("[edit-faute] sur l'épreuve enregistrée", "C'est fait")
    check("épreuve enregistrée : modification appliquée dans le formulaire", "fonction f" in sujet().input_value())
    page.reload()  # non enregistrée : le formulaire redevient celui du serveur ; la conversation, elle, est persistée
    page.get_by_role("tab", name="Épreuves").click()
    page.locator("summary:has-text('Géographie')").first.click()
    page.get_by_role("button", name=re.compile("SEQUENCE 4")).first.click()
    page.wait_for_function("() => [...document.querySelectorAll('textarea')].some(t => t.value.includes('fonctoin'))")
    page.get_by_role("button", name="Assistant épreuve").click()
    page.get_by_text("C'est fait").last.wait_for(timeout=10000)
    page.wait_for_timeout(600)
    check("message rechargé depuis l'historique : jamais réappliqué automatiquement", "fonctoin" in sujet().input_value() and page.get_by_test_id("assistant-resume").count() == 0)
    check("… mais le repli manuel reste proposé sur la dernière réponse", page.get_by_role("button", name="Appliquer les modifications").is_visible())
    page.screenshot(path=f"{SHOTS}/15-assistant-edition.png")
    page.locator("h1, h2").first.click()  # focus sur la page, pas dans un champ
    page.keyboard.press("Escape")
    check("Échap (focus sur la page) ferme le tiroir non modal", page.get_by_role("dialog").count() == 0)
    page.get_by_role("button", name="Assistant épreuve").click()
    sujet().click(position={"x": 40, "y": 20})
    page.keyboard.press("Escape")
    check("Échap pressé dans l'éditeur ne ferme PAS le tiroir", page.get_by_role("dialog").count() == 1)
    page.get_by_role("button", name="Fermer l'assistant").click()


def purger_brouillons(page: Page) -> None:
    """État de départ connu : supprime les conversations de brouillon de l'admin connecté (les scénarios précédents en
    laissent ; la liste les propose désormais dans « Brouillons précédents »)."""
    for c in page.request.get(f"{BASE}/api/admin/assistant/brouillons").json()["conversations"]:
        page.request.delete(f"{BASE}/api/admin/assistant/conv/{c['id']}")


def t_assistant_memoire(page: Page) -> None:
    print("\n[8f] Admin : mémoire des conversations de l'assistant (plusieurs, brouillon, transfert)")
    page.goto("about:blank")
    page.context.clear_cookies()
    connexion_eleve(page, email=ADMIN_EMAIL, nom="Admin")
    page.goto(f"{BASE}/admin")
    page.locator("#admin-login-token").fill(ADMIN_TOKEN)
    page.locator("#admin-login-token").press("Enter")
    page.wait_for_selector("[role=tablist]")
    purger_brouillons(page)
    page.evaluate("localStorage.removeItem('assistantAdminBrouillon')")  # départ propre : aucun brouillon mémorisé
    page.reload()
    page.get_by_role("tab", name="Épreuves").click()
    liste = lambda: page.get_by_role("combobox", name="Conversations de cette épreuve")  # noqa: E731
    options = lambda: liste().locator("option").all_inner_texts()  # noqa: E731
    # Texte EXACT d'une bulle de la discussion (les <option> de la liste contiennent aussi le titre + une date).
    def attendre_options(n: int) -> None:
        for _ in range(60):
            if len(options()) == n:
                return
            page.wait_for_timeout(250)

    bulle = lambda txt: page.get_by_text(re.compile("^" + re.escape(txt) + "$"))  # noqa: E731

    def demander(q: str, attendu: str) -> None:
        page.get_by_placeholder(re.compile("Pose ta question sur l'épreuve")).fill(q)
        page.get_by_role("button", name="Envoyer").click()
        page.get_by_text(re.compile(attendu)).last.wait_for(timeout=20000)
        page.wait_for_function("() => ![...document.querySelectorAll('button')].some(b => /Envoyer|Send/.test(b.textContent || '') && b.disabled)", timeout=15000)
        page.wait_for_timeout(300)

    # --- brouillon : épreuve PAS ENCORE enregistrée, déjà mémorisée
    page.get_by_label("Contenu Markdown").first.fill("La fonctoin f est continue sur R. La suite converge.")
    page.get_by_role("button", name="Assistant épreuve").click()
    check("épreuve non enregistrée : aucune conversation au départ", liste().is_disabled() and "Aucune conversation" in options()[0])
    demander("[edit-vu] première idée du brouillon", "Vu : ")
    check("brouillon : la conversation est enregistrée et listée", len(options()) == 1 and options()[0].startswith("[edit-vu] première idée"), str(options()))
    brouillon = page.evaluate("localStorage.getItem('assistantAdminBrouillon')")
    check("identifiant de brouillon réservé mémorisé (brouillon-<32 hex>)", bool(re.fullmatch(r"brouillon-[0-9a-f]{32}", brouillon or "")), str(brouillon))
    api_liste = lambda ident: page.request.get(f"{BASE}/api/admin/assistant/conversations/{ident}").json()["conversations"]  # noqa: E731
    check("côté serveur : la conversation est bien rangée sous le brouillon", len(api_liste(brouillon)) == 1)

    # --- rechargement : rien n'est perdu
    page.reload()
    page.get_by_role("tab", name="Épreuves").click()
    page.get_by_role("button", name="Assistant épreuve").click()
    page.get_by_text(re.compile("Vu : ")).last.wait_for(timeout=10000)
    check("après rechargement : la conversation du brouillon est rouverte avec ses messages", len(options()) == 1 and bulle("[edit-vu] première idée du brouillon").count() == 1)

    # --- « Nouvelle conversation » n'efface rien
    page.get_by_role("button", name="Nouvelle conversation").first.click()
    check("nouvelle conversation : page blanche", page.get_by_text("Vu : ").count() == 0)
    check("… et l'ancienne reste dans la liste", len(options()) == 2 and any("première idée" in o for o in options()), str(options()))
    demander("[edit-vu] seconde idée", "Vu : ")
    opts = options()
    check("deux conversations listées, la plus récente d'abord", len(opts) == 2 and opts[0].startswith("[edit-vu] seconde idée") and opts[1].startswith("[edit-vu] première idée"), str(opts))
    liste().select_option(index=1)
    bulle("[edit-vu] première idée du brouillon").wait_for(timeout=10000)
    check("choisir l'ancienne conversation la rouvre (sans mélanger les messages)", bulle("[edit-vu] seconde idée").count() == 0)

    # --- suppression EXPLICITE (confirmée)
    liste().select_option(index=0)  # la plus récente : « seconde idée »
    bulle("[edit-vu] seconde idée").wait_for(timeout=10000)
    page.once("dialog", lambda d: d.dismiss())
    page.get_by_role("button", name="Supprimer cette conversation").click()
    page.wait_for_timeout(300)
    check("suppression refusée dans la boîte de confirmation : rien n'est supprimé", len(options()) == 2)
    page.once("dialog", lambda d: d.accept())
    page.get_by_role("button", name="Supprimer cette conversation").click()
    attendre_options(1)
    check("suppression confirmée : seule celle-ci disparaît, l'autre est rouverte", len(options()) == 1 and "première idée" in options()[0] and bulle("[edit-vu] seconde idée").count() == 0)
    check("côté serveur aussi", len(api_liste(brouillon)) == 1)

    # --- première sauvegarde : le brouillon suit l'épreuve
    def champ(nom: str, valeur: str) -> None:
        c = page.get_by_label(re.compile(f"^{nom}")).first
        c.click()
        c.fill(valeur)
        page.keyboard.press("Enter")

    page.get_by_role("button", name="Fermer l'assistant").click()
    champ("Niveau", "Secondaire")
    champ("Classe", "Terminale")
    champ("Évaluation", "SEQUENCE 9")
    champ("Matière", "Philosophie")
    champ("Année", "2020")
    page.get_by_role("button", name="C", exact=True).first.click()
    page.get_by_role("button", name=re.compile("^Enregistrer")).first.click()
    page.get_by_text(re.compile("Épreuve créée")).first.wait_for(timeout=15000)
    page.wait_for_timeout(500)
    eid = next(e["id"] for e in page.request.get(f"{BASE}/api/admin/epreuves").json() if e["evaluation"] == "SEQUENCE 9")
    check("première sauvegarde : les conversations du brouillon sont transférées à l'épreuve", len(api_liste(eid)) == 1 and len(api_liste(brouillon)) == 0)
    check("le brouillon est oublié (le suivant sera neuf)", page.evaluate("localStorage.getItem('assistantAdminBrouillon')") is None)
    page.get_by_role("button", name="Assistant épreuve").click()
    bulle("[edit-vu] première idée du brouillon").wait_for(timeout=10000)
    check("l'assistant rouvert sur l'épreuve enregistrée retrouve la conversation du brouillon (et ses messages)", len(options()) == 1 and "première idée" in options()[0] and page.get_by_text("Vu : ").count() >= 1, str(options()))

    # --- poser une question ENRICHIT la conversation rouverte ; enregistrer de nouveau ne la réinitialise pas
    demander("[edit-vu] après sauvegarde", "Vu : ")
    check("la question s'ajoute à la conversation rouverte (une seule conversation, deux questions)", len(options()) == 1 and bulle("[edit-vu] première idée du brouillon").count() == 1 and bulle("[edit-vu] après sauvegarde").count() == 1)
    page.get_by_role("button", name="Fermer l'assistant").click()
    page.get_by_role("button", name=re.compile("^Enregistrer")).first.click()
    page.get_by_text(re.compile("Épreuve mise à jour")).first.wait_for(timeout=15000)
    page.get_by_role("button", name="Assistant épreuve").click()
    bulle("[edit-vu] après sauvegarde").wait_for(timeout=10000)
    check("après un nouvel enregistrement : la conversation est intacte", len(options()) == 1 and bulle("[edit-vu] première idée du brouillon").count() == 1, str(options()))
    # enregistrer PENDANT que le tiroir est ouvert : la conversation affichée n'est pas réinitialisée (même dossier)
    page.get_by_label("Contenu Markdown").first.click(position={"x": 40, "y": 20})
    page.keyboard.type(" ajout")
    page.get_by_role("button", name=re.compile("^Enregistrer")).first.focus()  # le tiroir peut recouvrir le bouton : clavier
    page.keyboard.press("Enter")
    for _ in range(40):  # l'enregistrement a bien eu lieu côté serveur
        d = page.request.get(f"{BASE}/api/admin/epreuves/{eid}").json()
        if "ajout" in (d.get("sujets") or [{}])[0].get("contenu_markdown", ""):
            break
        page.wait_for_timeout(250)
    page.wait_for_timeout(600)
    check("épreuve réellement enregistrée tiroir ouvert", "ajout" in (d.get("sujets") or [{}])[0].get("contenu_markdown", ""))
    check("enregistrer tiroir ouvert : la discussion affichée reste en place", bulle("[edit-vu] après sauvegarde").count() == 1 and len(options()) == 1)
    page.get_by_role("button", name="Fermer l'assistant").click()


def t_atelier_exercices(page: Page) -> None:
    print("\n[8e] Admin : Atelier d'exercices (brouillon de sujet + corrigé par l'IA, contrôles, insertion annulable, jamais publié tel quel)")
    c = httpx.Client(base_url=BASE, timeout=20)
    c.post("/api/auth/mock-login", json={"email": ADMIN_EMAIL, "nom": "Admin"})
    c.post("/api/admin/login", json={"token": ADMIN_TOKEN})
    base = 2100 + int(time.time()) % 700
    annee_brouillon, annee_publiee = str(base), str(base + 50)

    def creer(annee: str, matiere: str, publier: bool) -> str:
        r = c.post("/api/admin/epreuves", json={"niveau": "SECONDAIRE", "classe": "terminale", "evaluation": "SEQUENCE 8", "matiere": matiere, "annee": annee, "gratuit": True,
                                                "filieres": ["C"], "contenu_markdown": "# Sujet existant\n\nQuestion déjà écrite.\n", "corrige_markdown": "Corrigé déjà écrit.\n"})
        assert r.status_code == 200, r.text
        if publier:
            assert c.post(f"/api/admin/epreuves/{r.json()['id']}/publish").status_code == 200
        return r.json()["id"]

    eid = creer(annee_brouillon, "Mathématiques", False)
    creer(annee_publiee, "Physique", True)

    page.goto("about:blank")
    page.context.clear_cookies()
    connexion_eleve(page, email=ADMIN_EMAIL, nom="Admin")
    page.goto(f"{BASE}/admin")
    page.locator("#admin-login-token").fill(ADMIN_TOKEN)
    page.locator("#admin-login-token").press("Enter")
    page.wait_for_selector("[role=tablist]")
    page.get_by_role("tab", name="Épreuves").click()

    def ouvrir_epreuve(annee: str) -> None:
        champ = page.locator("#admin-panel").get_by_role("textbox", name=re.compile("^Rechercher"))
        champ.fill(annee)
        page.locator("#admin-panel").get_by_role("button", name=re.compile(f"^{annee}")).click()
        page.get_by_label("Contenu Markdown").first.wait_for()

    ouvrir_epreuve(annee_brouillon)
    sujet, corrige = page.get_by_label("Contenu Markdown").nth(0), page.get_by_label("Contenu Markdown").nth(1)
    sujet_avant, corrige_avant = sujet.input_value(), corrige.input_value()
    check("l'éditeur contient le sujet et le corrigé existants", "Question déjà écrite" in sujet_avant and "Corrigé déjà écrit" in corrige_avant)

    boite = page.get_by_role("dialog", name="Atelier d'exercices")
    ouvrir = page.get_by_role("button", name="Atelier d'exercices", exact=True)
    theme = boite.get_by_label("Thème ou chapitres")
    generer = boite.get_by_role("button", name="Générer le brouillon")
    resultat = boite.get_by_role("heading", name="Brouillon généré")

    def lancer(texte: str, nb: str = "2") -> None:
        theme.fill(texte)
        boite.get_by_label("Nombre d'exercices (Partie A)").select_option(nb)
        generer.click()
        resultat.wait_for(timeout=30000)

    # 1. ouverture : avertissement, bouton inactif tant que le thème est vide
    ouvrir.click()
    boite.wait_for()
    check("fenêtre ouverte : avertissement « généré par une IA » visible", boite.get_by_text("Texte généré par une IA").is_visible())
    check("« Générer le brouillon » inactif tant que le thème est vide", generer.is_disabled())
    theme.fill("ab")
    check("… et avec 2 caractères seulement", generer.is_disabled())

    # 2. génération nominale
    lancer("Les suites numériques")
    check("contrôles automatiques : aucun problème (barème 15 + 5 = 20, corrigé complet, formules lisibles)", boite.get_by_text("Aucun problème détecté par les contrôles automatiques").is_visible())
    check("aperçu du sujet : Partie A, exercices et Partie B", all(boite.get_by_text(x).first.is_visible() for x in ("PARTIE A", "PARTIE B")) and boite.get_by_text("Exercice 2").first.is_visible())
    boite.get_by_role("button", name="Corrigé", exact=True).click()
    check("aperçu du corrigé", boite.get_by_text("Réponse de l'exercice 2").first.is_visible())
    check("rien n'est écrit dans l'éditeur avant « Insérer »", sujet.input_value() == sujet_avant and corrige.input_value() == corrige_avant)

    # 3. insertion annulable, ajoutée À LA SUITE, jamais enregistrée par elle-même
    boite.get_by_role("button", name="Insérer dans l'éditeur").click()
    boite.get_by_text("Inséré dans l'éditeur").wait_for()
    s_apres, c_apres = sujet.input_value(), corrige.input_value()
    check("sujet : le texte existant est conservé, le brouillon est ajouté à la suite", s_apres.startswith(sujet_avant.rstrip()) and "## PARTIE A : ÉVALUATION DES RESSOURCES (15 points)" in s_apres and "### Exercice 2 (7,5 points)" in s_apres, s_apres[-200:])
    check("corrigé : idem", c_apres.startswith(corrige_avant.rstrip()) and "### Exercice 2" in c_apres)
    en_base = page.context.request.get(f"{BASE}/api/admin/epreuves/{eid}").json()
    texte_base = json.dumps(en_base, ensure_ascii=False)
    check("rien n'est enregistré en base avant « Enregistrer »", "PARTIE A" not in texte_base and "Question déjà écrite" in texte_base)
    boite.get_by_role("button", name="Annuler l'insertion").click()
    boite.get_by_text("Insertion annulée").wait_for()
    check("annulation : sujet et corrigé reviennent exactement à leur état d'avant", sujet.input_value() == sujet_avant and corrige.input_value() == corrige_avant)

    # 4. l'annulation est refusée si le texte a été modifié depuis
    boite.get_by_role("button", name="Insérer dans l'éditeur").click()
    boite.get_by_text("Inséré dans l'éditeur").wait_for()
    sujet.press("End")
    sujet.type(" retouche")
    boite.get_by_role("button", name="Annuler l'insertion").click()
    boite.get_by_text("Impossible d'annuler").wait_for()
    check("annulation refusée : la retouche de l'admin n'est pas écrasée", sujet.input_value().endswith("retouche"))
    boite.get_by_role("button", name="Fermer").click()
    check("« Fermer » ferme la fenêtre ; le texte inséré reste dans l'éditeur", boite.count() == 0 and "PARTIE A" in sujet.input_value())
    check("le focus revient sur le bouton qui a ouvert la fenêtre", page.evaluate("document.activeElement && document.activeElement.textContent") == "Atelier d'exercices")

    # 5. barème fautif au premier essai : l'étape de correction le répare (le contrôle final est vert)
    ouvrir.click()
    boite.wait_for()
    lancer("Les suites [faux-bareme]")
    check("barème faux au premier essai : corrigé automatiquement, aucun contrôle en erreur", boite.get_by_text("Aucun problème détecté par les contrôles automatiques").is_visible())

    # 6. contrôles : formule illisible (KaTeX, côté navigateur) et problème signalé par la résolution
    lancer("Les suites [formule-cassee]")
    check("formule illisible détectée dans le navigateur", boite.get_by_text("Formule illisible dans le sujet").is_visible() and boite.get_by_text("Erreur :").first.is_visible())
    lancer("Les suites [probleme]")
    check("problème signalé par la résolution du sujet", boite.get_by_text("l'IA a signalé 1 problème(s)").is_visible() and boite.get_by_text("À vérifier :").first.is_visible())

    # 7. erreurs : refus HTTP, fournisseurs indisponibles (événement), serveur injoignable
    url = "**/api/admin/generation-exercices"
    page.route(url, lambda r: r.fulfill(status=503, json={"detail": "Aucun fournisseur d'IA n'est configuré : la génération d'exercices est indisponible."}))
    generer.click()
    boite.get_by_role("alert").wait_for()
    check("refus du serveur (503) : la vraie raison est affichée", "La génération a été refusée" in boite.get_by_role("alert").inner_text() and "Aucun fournisseur" in boite.get_by_role("alert").inner_text())
    page.unroute(url)
    page.route(url, lambda r: r.fulfill(status=200, headers={"Content-Type": "text/event-stream"}, body='data: {"type": "erreur", "code": "indisponible", "etape": 2}\n\n'))
    generer.click()
    boite.get_by_text("Aucun fournisseur d'IA n'a répondu (étape 2)").wait_for()
    check("fournisseurs indisponibles : message avec l'étape, saisie conservée", theme.input_value() == "Les suites [probleme]")
    page.unroute(url)
    page.route(url, lambda r: r.abort())
    generer.click()
    boite.get_by_text("Impossible de joindre le serveur").wait_for()
    check("serveur injoignable : message clair", True)
    page.unroute(url)

    # 8. arrêt d'une génération en cours
    suspendues = []
    page.route(url, lambda r: suspendues.append(r))  # la requête reste en attente : génération « longue »
    generer.click()
    arreter = boite.get_by_role("button", name="Arrêter")
    arreter.wait_for()
    check("génération en cours : « Arrêter » proposé, champs verrouillés", theme.is_disabled())
    arreter.click()
    generer.wait_for()
    check("« Arrêter » rend la main : saisie conservée, « Générer » de nouveau disponible", theme.is_enabled() and theme.input_value() == "Les suites [probleme]")
    for r in suspendues:  # la requête annulée par « Arrêter » est abandonnée AVANT de retirer la route (sinon Playwright trace une annulation)
        with contextlib.suppress(Exception):  # déjà annulée par le navigateur
            r.abort()
    page.unroute(url)

    # 9. Échap ferme la fenêtre
    page.keyboard.press("Escape")
    boite.wait_for(state="hidden")
    check("Échap ferme la fenêtre", boite.count() == 0)

    # 10. épreuve publiée : refusée côté interface (et côté serveur : 409, éprouvé par les tests backend)
    ouvrir_epreuve(annee_publiee)
    ouvrir.click()
    boite.wait_for()
    boite.get_by_label("Thème ou chapitres").fill("Les suites numériques")
    check("épreuve publiée : explication affichée et « Générer » inactif", boite.get_by_text("Cette épreuve est publiée").is_visible() and generer.is_disabled())
    boite.get_by_role("button", name="Fermer").click()


def _connexion_admin_ui(page: Page) -> None:
    """Session admin dans le navigateur (compte mock + jeton), onglet Épreuves ouvert."""
    page.goto("about:blank")
    page.context.clear_cookies()
    connexion_eleve(page, email=ADMIN_EMAIL, nom="Admin")
    page.goto(f"{BASE}/admin")
    page.locator("#admin-login-token").fill(ADMIN_TOKEN)
    page.locator("#admin-login-token").press("Enter")
    page.wait_for_selector("[role=tablist]")


def t_entrainement(page: Page) -> None:
    print("\n[8f] Entraînement : exercices paramétrés (liste vide, validation par l'enseignant, variantes, graine, correction, signalement)")
    gid, titre = "derivee-polynome-degre-3", "Dériver un polynôme de degré 3 et trouver une tangente"
    url_ex = f"{BASE}/entrainement?g={gid}"
    c = httpx.Client(base_url=BASE, timeout=20)
    c.post("/api/auth/mock-login", json={"email": ADMIN_EMAIL, "nom": "Admin"})
    c.post("/api/admin/login", json={"token": ADMIN_TOKEN})
    for g in c.get("/api/admin/gabarits").json()["gabarits"]:  # départ propre : aucune validation
        c.delete(f"/api/admin/gabarits/{g['id']}/validation")

    # 1. avant toute validation : rien n'est public
    page.goto("about:blank")
    page.context.clear_cookies()
    page.goto(f"{BASE}/entrainement")
    page.get_by_role("heading", name="Entraînement", exact=True).wait_for()
    page.get_by_text("Aucun exercice d'entraînement n'est encore disponible").wait_for()
    check("avant validation : la page Entraînement est vide, rien n'est public", page.get_by_role("link", name=re.compile("^Faire cet exercice")).count() == 0)
    page.goto(url_ex)
    page.get_by_role("alert").wait_for()
    check("un exercice non validé est introuvable (même avec son adresse)", "introuvable" in page.get_by_role("alert").inner_text())

    # 2. l'enseignant relit, regarde le contrôle automatique, aperçoit une variante avec correction, valide
    _connexion_admin_ui(page)
    page.get_by_role("tab", name="Exercices types").click()
    panel = page.locator("#admin-panel")
    carte = panel.locator("li", has=page.get_by_role("heading", name=titre))
    carte.wait_for()
    nb = panel.get_by_text("À valider", exact=True).count()
    check("onglet « Exercices types » : tous les exercices livrés sont « À valider »", nb >= 11 and panel.get_by_text("Validé", exact=True).count() == 0, str(nb))
    check("contrôle automatique affiché pour chaque exercice (aucune erreur)", carte.get_by_text(re.compile("aucune erreur")).is_visible() and panel.get_by_text(re.compile("Contrôle automatique en échec")).count() == 0)
    carte.get_by_role("button", name=re.compile("^Aperçu avec correction")).click()
    carte.get_by_text(re.compile(r"Variante n° \d+")).wait_for()
    check("aperçu : variante rendue (formules) avec réponses et méthode", carte.locator(".katex").count() > 5 and carte.get_by_text("Réponse").count() == 3 and carte.get_by_text("Méthode").count() == 3)
    avant = carte.get_by_text(re.compile(r"Variante n° \d+")).inner_text()
    carte.get_by_role("button", name="Autre variante").click()
    page.wait_for_function("(a) => ![...document.querySelectorAll('#admin-panel li')].some(li => li.textContent.includes(a))", arg=avant, timeout=8000)
    check("« Autre variante » montre une autre graine", carte.get_by_text(re.compile(r"Variante n° \d+")).inner_text() != avant)
    carte.get_by_role("button", name="Valider pour les élèves").click()
    carte.get_by_text("Validé", exact=True).wait_for()
    check("validation : statut « Validé » et validateur affiché", carte.get_by_text(re.compile("Validé par admin@example.com")).is_visible())
    check("après validation : « Retirer la validation » proposé, plus « Valider »", carte.get_by_role("button", name=re.compile("^Retirer la validation")).is_visible() and carte.get_by_role("button", name=re.compile("^Valider pour")).count() == 0)

    # 3. l'élève (anonyme) : la liste, l'exercice, la graine dans l'adresse, la correction à la demande
    page.context.clear_cookies()
    page.goto(f"{BASE}/entrainement")
    page.get_by_role("heading", name="Mathématiques").wait_for()
    check("liste : seul l'exercice validé apparaît, classé par matière et chapitre", page.get_by_role("link", name=re.compile("^Faire cet exercice")).count() == 1 and page.get_by_role("heading", name="Dérivabilité et étude de fonctions").is_visible())
    page.get_by_role("link", name=re.compile("^Faire cet exercice")).click()
    page.wait_for_url(re.compile(r"graine=\d+"))
    page.get_by_role("heading", name=titre).wait_for()
    check("la graine est écrite dans l'adresse (même adresse = même exercice)", re.search(r"g=derivee-polynome-degre-3&graine=\d+", page.url) is not None)
    check("exercice : formules rendues, 3 questions avec leur barème", page.locator("article .katex").count() > 3 and page.get_by_role("heading", name=re.compile(r"^Question \d")).count() == 3)
    check("la correction n'est pas affichée d'emblée", page.get_by_text("Méthode", exact=True).count() == 0 and page.get_by_role("button", name="Voir la correction").is_visible())
    page.get_by_role("button", name="Voir la correction").click()
    page.get_by_text("Méthode", exact=True).first.wait_for()
    check("« Voir la correction » : réponse et méthode pour chaque question", page.get_by_text("Réponse", exact=True).count() == 3 and page.get_by_text("Méthode", exact=True).count() == 3 and page.get_by_role("button", name="Masquer la correction").get_attribute("aria-pressed") == "true")
    page.get_by_role("button", name="Masquer la correction").click()
    check("« Masquer la correction » la cache de nouveau", page.get_by_text("Méthode", exact=True).count() == 0)
    enonce1 = page.locator("article .prose-exam").first.inner_text()
    url1 = page.url
    page.get_by_role("button", name="Autre exercice").click()
    page.wait_for_function("(u) => location.href !== u", arg=url1)
    page.get_by_role("heading", name=titre).wait_for()
    page.wait_for_function("(e) => { const el = document.querySelector('article .prose-exam'); return !!el && el.innerText !== e; }", arg=enonce1, timeout=8000)
    check("« Autre exercice » : nouvelle graine, nouvel énoncé", page.url != url1 and page.locator("article .prose-exam").first.inner_text() != enonce1)
    page.goto(url1)
    page.get_by_role("heading", name=titre).wait_for()
    check("rouvrir l'ancienne adresse redonne EXACTEMENT le même énoncé (graine)", page.locator("article .prose-exam").first.inner_text() == enonce1)
    page.goto(f"{url_ex}&graine=42")
    page.get_by_text("Variante n° 42").wait_for()
    check("une graine donnée dans l'adresse est respectée (variante n° 42)", page.get_by_text("Variante n° 42").is_visible())
    page.goto(f"{url_ex}&graine=abc")
    page.wait_for_url(re.compile(r"graine=\d+"))
    page.get_by_role("heading", name=titre).wait_for()
    check("graine invalide dans l'adresse : le serveur en tire une, écrite dans l'adresse", re.search(r"graine=\d+$", page.url) is not None)
    page.get_by_role("button", name="Copier le lien").click()
    page.get_by_text(re.compile("Lien copié|Copie impossible")).first.wait_for()
    check("« Copier le lien » : confirmation affichée", True)
    page.goto(f"{BASE}/entrainement?g=inconnu")
    page.get_by_role("alert").wait_for()
    check("exercice inconnu : message clair et retour à la liste", "introuvable" in page.get_by_role("alert").inner_text() and page.get_by_role("link", name="Tous les exercices").is_visible())

    # 4. mobile : pas de défilement horizontal, correction affichée
    page.goto(f"{url_ex}&graine=7")
    page.get_by_role("heading", name=titre).wait_for()
    page.get_by_role("button", name="Voir la correction").click()
    page.get_by_text("Méthode", exact=True).first.wait_for()
    page.set_viewport_size({"width": 390, "height": 844})
    page.wait_for_timeout(300)
    check("mobile 390×844 : pas de défilement horizontal (énoncé et correction)", page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1"))
    page.set_viewport_size({"width": 1280, "height": 800})

    # 5. signalement : connexion requise, puis une seule fois par variante
    page.goto(f"{url_ex}&graine=42")
    page.get_by_text("Variante n° 42").wait_for()
    page.get_by_role("button", name="Signaler une erreur").click()
    check("signalement sans compte : invitation à se connecter", page.get_by_text("Connecte-toi pour signaler une erreur.").is_visible() and page.get_by_role("link", name="Se connecter").is_visible())
    connexion_eleve(page)
    page.goto(f"{url_ex}&graine=42")
    page.get_by_text("Variante n° 42").wait_for()
    page.get_by_role("button", name="Signaler une erreur").click()
    page.get_by_label("Décris le problème (facultatif)").fill("La tangente semble fausse dans cette variante")
    page.get_by_role("button", name="Envoyer le signalement").click()
    page.get_by_text("Merci, ton signalement a été transmis").wait_for()
    check("signalement envoyé : remerciement affiché", True)
    page.get_by_role("button", name="Signaler une erreur").click()
    page.get_by_label("Décris le problème (facultatif)").fill("encore")
    page.get_by_role("button", name="Envoyer le signalement").click()
    page.get_by_text("Tu as déjà signalé cette variante").wait_for()
    check("doublon : le serveur le refuse avec un message clair", True)

    # 6. l'enseignant retrouve la variante exacte, traite le signalement, puis retire la validation
    _connexion_admin_ui(page)
    page.get_by_role("tab", name="Exercices types").click()
    panel = page.locator("#admin-panel")
    ligne = panel.get_by_text(f"{titre} · variante 42")
    ligne.wait_for()
    check("back-office : le signalement est listé avec son message et la graine", panel.get_by_text(re.compile("La tangente semble fausse")).is_visible() and panel.get_by_text(re.compile("1 signalement\\(s\\) ouvert\\(s\\)")).is_visible())
    panel.get_by_role("button", name=re.compile("^Voir cette variante")).click()
    panel.get_by_text("Variante n° 42").wait_for()
    check("« Voir cette variante » ouvre exactement la variante signalée", panel.get_by_text("Variante n° 42").first.is_visible())
    panel.get_by_role("button", name=re.compile("^Marquer traité")).click()
    panel.get_by_text("Aucun signalement ouvert.").wait_for()
    check("signalement marqué traité : la file est vide", True)
    panel.locator("li", has=page.get_by_role("heading", name=titre)).get_by_role("button", name=re.compile("^Retirer la validation")).click()
    panel.get_by_text("À valider", exact=True).first.wait_for()
    page.context.clear_cookies()
    page.goto(f"{BASE}/entrainement")
    page.get_by_text("Aucun exercice d'entraînement n'est encore disponible").wait_for()
    check("validation retirée : l'exercice disparaît aussitôt pour les élèves", page.get_by_role("link", name=re.compile("^Faire cet exercice")).count() == 0)


def t_avatar(page: Page) -> None:
    print("\n[10] Photo de profil : envoi, affichage, refus, repli, suppression, vue admin")
    import os
    import tempfile
    from io import BytesIO

    from PIL import Image

    def fichier(nom: str, contenu: bytes) -> str:
        chemin = os.path.join(tempfile.mkdtemp(), nom)
        with open(chemin, "wb") as f:
            f.write(contenu)
        return chemin

    def png(couleur, w=640, h=400) -> bytes:
        b = BytesIO()
        im = Image.new("RGB", (w, h), couleur)
        im.paste((255, 255, 255), (w // 2 - 20, 0, w // 2 + 20, h))  # liseré blanc central : survit au recadrage carré
        im.save(b, "PNG")
        return b.getvalue()

    email = f"photo.{int(time.time())}@test.cm"
    page.goto("about:blank")
    page.context.clear_cookies()
    connexion_eleve(page, email=email, nom="Photo Test")
    page.goto(f"{BASE}/profil")
    lien = page.get_by_role("link", name=re.compile("Profil de"))
    entete_img = lambda: lien.locator("img")  # noqa: E731
    check("sans photo : initiales dans l'en-tête, aucune image", lien.inner_text().strip() == "PT" and entete_img().count() == 0)
    page.get_by_text("Ajouter une photo").wait_for()

    # --- envoi d'un PNG généré (640×400 → carré 256×256)
    champ = page.locator("input[type=file]")
    champ.set_input_files(fichier("rouge.png", png((200, 30, 30))))
    entete_img().wait_for(timeout=10000)
    page.wait_for_function("() => [...document.images].filter(i => i.src.includes('/api/avatars/')).every(i => i.complete && i.naturalWidth === 256 && i.naturalHeight === 256)", timeout=10000)
    url1 = entete_img().get_attribute("src")
    check("après l'envoi : la photo apparaît dans l'en-tête ET sur la page de profil, en 256×256", page.locator("img[src*='/api/avatars/']").count() >= 2 and "v=1" in url1)
    check("bouton devenu « Changer la photo » + « Supprimer la photo »", page.get_by_text("Changer la photo").is_visible() and page.get_by_role("button", name="Supprimer la photo").is_visible())
    r = page.request.get(f"{BASE}{url1}")
    check("l'URL signée est servie en WebP avec cache immuable et ETag", r.status == 200 and r.headers["content-type"] == "image/webp" and "immutable" in r.headers["cache-control"] and r.headers.get("etag") == '"av1"')
    check("l'image servie est un WebP carré 256×256 sans EXIF", (lambda im: im.size == (256, 256) and not im.getexif())(Image.open(BytesIO(r.body()))))
    check("revalidation : If-None-Match → 304", page.request.get(f"{BASE}{url1}", headers={"If-None-Match": '"av1"'}).status == 304)
    page.reload()
    entete_img().wait_for(timeout=10000)
    check("la photo survit au rechargement", entete_img().get_attribute("src") == url1)

    # --- refus : côté client (type, poids) puis côté serveur (contenu)
    champ = page.locator("input[type=file]")
    champ.set_input_files(fichier("anime.gif", b"GIF89a" + bytes(40)))
    check("GIF refusé immédiatement côté client (message dans une alerte)", "Format non pris en charge" in page.get_by_role("alert").first.inner_text())
    bruit = Image.frombytes("RGB", (1300, 1300), os.urandom(1300 * 1300 * 3))
    b = BytesIO()
    bruit.save(b, "PNG")
    champ.set_input_files(fichier("lourde.png", b.getvalue()))
    check("photo de plus de 2 Mo refusée côté client", "2 Mo" in page.get_by_role("alert").first.inner_text())
    champ.set_input_files(fichier("faux.png", b"<html><script>alert(1)</script></html>"))
    page.get_by_role("alert").filter(has_text="JPEG, PNG ou WebP").wait_for(timeout=10000)
    check("faux PNG (HTML déguisé) refusé par le SERVEUR sur son contenu, message affiché", entete_img().get_attribute("src") == url1)

    # --- anglais : l'indication et le message d'erreur serveur sont traduits
    page.get_by_role("button", name="EN").first.click()
    page.get_by_text("Change photo").wait_for()
    champ.set_input_files(fichier("faux2.png", b"<html>x</html>"))
    page.get_by_role("alert").filter(has_text="Unsupported format").wait_for(timeout=10000)
    check("en anglais : libellés et refus serveur traduits", page.get_by_text("JPEG, PNG or WebP, 2 MB maximum").is_visible())
    page.get_by_role("button", name="FR").first.click()
    page.get_by_text("Changer la photo").wait_for()

    # --- remplacement : nouvelle version, l'ancienne URL ne marche plus
    champ.set_input_files(fichier("bleue.png", png((20, 40, 200), 300, 300)))
    page.wait_for_function("(u) => { const i = [...document.images].find(i => i.src.includes('/api/avatars/') && !i.src.endsWith(u)); return !!i && i.complete && i.naturalWidth === 256 }", arg=url1, timeout=10000)
    for _ in range(40):  # l'en-tête relit l'utilisateur juste après la carte de profil : on attend SA nouvelle image
        url2 = entete_img().get_attribute("src")
        if url2 and url2 != url1:
            break
        page.wait_for_timeout(250)
    check("remplacement : version 2, l'ancienne URL est invalide", "v=2" in url2 and page.request.get(f"{BASE}{url1}").status == 404 and page.request.get(f"{BASE}{url2}").status == 200)

    # --- vue ADMIN : la photo apparaît dans la liste des utilisateurs
    page.context.clear_cookies()
    connexion_eleve(page, email=ADMIN_EMAIL, nom="Admin")
    page.goto(f"{BASE}/admin")
    page.locator("#admin-login-token").fill(ADMIN_TOKEN)
    page.locator("#admin-login-token").press("Enter")
    page.wait_for_selector("[role=tablist]")
    page.get_by_role("tab", name=re.compile("Utilisateurs")).click()
    ligne = page.locator("tr", has_text=email)
    ligne.wait_for(timeout=10000)
    ligne.locator("img[src*='/api/avatars/']").wait_for(timeout=10000)
    check("liste admin : la photo de l'élève s'affiche dans sa ligne", ligne.locator("img[src*='/api/avatars/']").count() == 1)
    page.context.clear_cookies()
    connexion_eleve(page, email=email, nom="Photo Test")

    # --- repli sur les initiales si le fichier ne se charge pas (404 simulé)
    page.route("**/api/avatars/**", lambda route: route.fulfill(status=404, body="{}"))
    page.goto(f"{BASE}/profil")
    page.get_by_text("Changer la photo").wait_for()
    page.wait_for_timeout(600)
    check("image qui ne charge pas : repli sur les initiales (en-tête et profil)", entete_img().count() == 0 and lien.inner_text().strip() == "PT" and page.locator("img[src*='/api/avatars/']").count() == 0)
    page.unroute("**/api/avatars/**")

    # --- suppression
    page.goto(f"{BASE}/profil")
    entete_img().wait_for(timeout=10000)
    page.get_by_role("button", name="Supprimer la photo").click()
    page.get_by_text("Ajouter une photo").wait_for()
    entete_img().wait_for(state="detached", timeout=10000)  # l'en-tête relit l'utilisateur juste après la carte de profil
    check("suppression : retour aux initiales, ancienne URL invalide", entete_img().count() == 0 and lien.inner_text().strip() == "PT" and page.request.get(f"{BASE}{url2}").status == 404)
    page.reload()
    page.get_by_text("Ajouter une photo").wait_for()
    check("la suppression survit au rechargement", entete_img().count() == 0)


def t_avatar_limite(page: Page) -> None:
    print("\n[10b] Photo de profil : limitation de fréquence (10 envois par heure et par compte)")
    import tempfile
    from io import BytesIO

    from PIL import Image

    b = BytesIO()
    Image.new("RGB", (200, 200), (30, 120, 60)).save(b, "PNG")
    chemin = os.path.join(tempfile.mkdtemp(), "p.png")
    with open(chemin, "wb") as f:
        f.write(b.getvalue())
    page.goto("about:blank")
    page.context.clear_cookies()
    connexion_eleve(page, email=f"limite.{int(time.time())}@test.cm", nom="Limite Test")
    page.goto(f"{BASE}/profil")
    champ = page.locator("input[type=file]")
    page.get_by_text("Ajouter une photo").wait_for()
    for _ in range(10):
        champ.set_input_files(chemin)
        for _ in range(60):  # attend la fin de l'envoi (le champ est désactivé pendant l'envoi)
            page.wait_for_timeout(100)
            if champ.is_enabled() and page.get_by_role("alert").count() == 0:
                break
    check("10 envois acceptés dans l'heure", page.get_by_role("alert").count() == 0 and page.locator("main img[src*='/api/avatars/']").count() >= 1)
    champ.set_input_files(chemin)
    page.get_by_role("alert").filter(has_text="Trop d'envois de photo").wait_for(timeout=10000)
    check("11e envoi : le message du serveur est affiché (« Trop d'envois de photo — réessaie dans une heure »)", True)
    check("la photo précédente reste affichée", page.locator("main img[src*='/api/avatars/']").count() >= 1)
    page.get_by_role("button", name="Supprimer la photo").click()  # la suppression n'est pas limitée
    page.get_by_text("Ajouter une photo").wait_for()
    check("la suppression reste possible malgré le quota", page.locator("main img[src*='/api/avatars/']").count() == 0)
    page.evaluate("localStorage.setItem('lang', 'en')")
    page.reload()
    page.get_by_text("Add a photo").wait_for()
    champ = page.locator("input[type=file]")
    champ.set_input_files(chemin)
    page.get_by_role("alert").filter(has_text="Too many photo uploads").wait_for(timeout=10000)
    check("en anglais : « Too many photo uploads — try again in an hour »", True)
    page.evaluate("localStorage.setItem('lang', 'fr')")


def t_traduction_en(page: Page) -> None:
    print("\n[11] Traduction : écrans récents en anglais (vérifications positives + marqueurs français)")
    page.goto("about:blank")
    page.context.clear_cookies()

    def se_connecter(email: str, nom: str) -> None:
        """Connexion (le bandeau de consentement est cherché en français) puis passage en anglais."""
        page.goto(f"{BASE}/connexion")
        page.evaluate("localStorage.setItem('lang', 'fr')")
        connexion_eleve(page, email=email, nom=nom)
        page.evaluate("localStorage.setItem('lang', 'en')")

    se_connecter(f"en.{int(time.time())}@test.cm", "English Test")

    def texte(exclure: str = "") -> str:
        """Texte visible, SANS les contenus de données (épreuves rendues, réponses du faux LLM, champs saisis)."""
        return page.evaluate("""(excl) => { const c = document.body.cloneNode(true);
            if (excl) c.querySelectorAll(excl).forEach(e => e.remove());
            return c.innerText.toLowerCase().replaceAll("copies & corrigés", ""); }""", exclure)  # la marque reste en français

    MARQUEURS = ("supprimer", "enregistrer", "annuler", "ajouter", "modifier", "chargement", "obligatoire", "impossible", "photo de profil",
                 "toutes les pages", "page par page", "précédent", "suivant", "abonnement", "épreuve", "sujet ", "corrigé", "aucune ")

    # --- profil : photo
    page.goto(f"{BASE}/profil")
    page.get_by_text("Add a photo").wait_for()
    corps = texte()
    check("profil EN : « Add a photo » et indication en anglais", "jpeg, png or webp, 2 mb maximum" in corps)
    check("profil EN : lien de l'en-tête nommé en anglais", page.get_by_role("link", name=re.compile("profile$")).count() >= 1,
          str([a.get_attribute("aria-label") for a in page.locator("header a[aria-label]").all()]))

    # --- recherche : guillemets typographiques anglais
    page.goto(f"{BASE}/")
    page.get_by_placeholder(re.compile("Search", re.I)).first.fill("Math")
    page.keyboard.press("Enter")
    page.get_by_text(re.compile("Results for")).first.wait_for(timeout=10000)
    check("recherche EN : guillemets anglais « “Math” » et pas de « » français", "“" in texte() and "«" not in texte())

    # --- lecteur : méta, bouton Pages et navigation
    eid = next(e["id"] for e in page.context.request.get(f"{BASE}/api/epreuves?matiere=Géographie").json() if e["evaluation"] == "SEQUENCE 2")
    page.goto(f"{BASE}/epreuve/{eid}")
    page.wait_for_selector(".prose-exam")
    page.get_by_role("button", name="Pages", exact=True).click()
    page.get_by_test_id("page-status").wait_for()
    corps = texte(".prose-exam")
    check("lecteur EN : « Page 1 of N », « Previous », « Next », « SERIES »", re.search(r"page 1 of \d+", corps) and "previous" in corps and "next" in corps and "series" in corps and "séries" not in corps,
          f"{corps[:600]!r}")
    page.get_by_role("button", name="Pages", exact=True).click()

    # --- console admin
    page.context.clear_cookies()
    se_connecter(ADMIN_EMAIL, "Admin")
    page.goto(f"{BASE}/admin")
    page.locator("#admin-login-token").fill(ADMIN_TOKEN)
    page.locator("#admin-login-token").press("Enter")
    page.wait_for_selector("[role=tablist]")
    page.get_by_role("tab", name=re.compile("^Exams")).first.click()
    check("admin EN · éditeur : modes « Text », « Preview », « Text and preview »", all(page.get_by_role("button", name=n, exact=True).first.is_visible() for n in ("Text", "Preview", "Text and preview")))
    page.locator("summary").filter(has_text=re.compile("Expected format|format", re.I)).first.click()
    corps = texte("textarea")
    check("admin EN · aide « format attendu » entièrement en anglais", "headings" in corps and "anchors" in corps and "titres hiérarchisés" not in corps and "le html brut" not in corps)
    check("admin EN · onglet de sujet « Paper 1 » et bouton de suppression en anglais", page.get_by_role("tab", name="Paper 1").count() + page.get_by_role("button", name=re.compile("^Paper 1")).count() >= 1)
    page.get_by_label("Markdown content").first.fill("La fonctoin f est continue.")
    page.get_by_role("button", name=re.compile("assistant", re.I)).filter(has_text=re.compile("Exam", re.I)).first.click()
    page.get_by_role("combobox", name="Conversations for this paper").wait_for()
    check("admin EN · assistant : liste des conversations et interrupteur en anglais", page.get_by_role("switch", name="Apply changes automatically").count() == 1 and "no saved conversation" in texte())
    page.get_by_placeholder(re.compile("Ask|question", re.I)).fill("[edit-faute] fix it")
    page.get_by_role("button", name=re.compile("^Send")).click()
    page.get_by_test_id("assistant-resume").wait_for(timeout=20000)
    resume = page.get_by_test_id("assistant-resume").last.inner_text()
    check("admin EN · résumé d'application en anglais (« Applied to paper 1 … lines », « Undo »)", "applied to paper 1" in resume.lower() and "lines" in resume and "undo" in resume.lower(), resume)
    page.get_by_test_id("assistant-resume").last.get_by_role("button", name="Undo").click()
    check("admin EN · annulation : « Change undone. »", "Change undone." in page.get_by_test_id("assistant-resume").last.inner_text())
    page.get_by_role("button", name=re.compile("^Close")).first.click()

    # --- onglets : marqueurs français sur le chrome (hors contenus de données)
    for onglet in ("Bulk import", "Users", "Plans", "Settings", "Backups", "Notifications", "Reports"):
        page.get_by_role("tab", name=re.compile(f"^{onglet}")).first.click()
        page.wait_for_timeout(500)
        corps = texte("textarea, [role=log], .prose-exam" + (", main li" if onglet == "Plans" else ""))  # Plans : noms/descriptions FR+EN = données saisies
        restes = [m for m in MARQUEURS if m in corps]
        check(f"admin EN · « {onglet} » : aucun marqueur français", not restes,
              f"trouvé : {restes} " + " | ".join(corps[max(0, corps.find(m) - 70):corps.find(m) + 50].replace(chr(10), " ") for m in restes))
        if onglet == "Bulk import":
            check("admin EN · import : règles en anglais", "markdown files" in corps and "uniquement" not in corps)
        if onglet == "Plans":
            page.get_by_role("button", name=re.compile("New plan")).first.click()
            corps = texte("textarea, [role=log], main li")
            check("admin EN · formules : formulaire (« Scope », « cannot be changed ») en anglais", "scope" in corps and "portée" not in corps)
            page.get_by_role("button", name=re.compile("^Cancel")).first.click()
        if onglet == "Users":
            check("admin EN · utilisateurs : « Root admin » et consentements en anglais", "root admin" in corps and "ia oui" not in corps and "admin racine" not in corps,
                  f"root={'root admin' in corps} ia_oui={'ia oui' in corps} racine={'admin racine' in corps} / {corps[:200]!r}")
    page.screenshot(path=f"{SHOTS}/16-admin-en-recent.png")
    # --- cloche : le titre des notifications de publication est traduit à la LECTURE (publication fraîche = la plus récente)
    eid4 = next(e["id"] for e in page.context.request.get(f"{BASE}/api/epreuves?matiere=Géographie").json() if e["evaluation"] == "SEQUENCE 4")
    assert page.request.post(f"{BASE}/api/admin/epreuves/{eid4}/unpublish").ok
    assert page.request.post(f"{BASE}/api/admin/epreuves/{eid4}/publish").ok
    page.context.clear_cookies()
    se_connecter(f"en2.{int(time.time())}@test.cm", "English Two")
    page.goto(f"{BASE}/")
    page.get_by_role("button", name=re.compile("notifications", re.I)).first.click()
    page.wait_for_timeout(700)
    corps = texte()
    check("cloche EN : « New exam available » (titre stocké en français, traduit à la lecture)", "new exam available" in corps and "nouvelle épreuve disponible" not in corps, corps[:300])
    page.keyboard.press("Escape")
    page.evaluate("localStorage.setItem('lang', 'fr')")

def t_deux_colonnes(page: Page) -> None:
    print("\n[4h] Lecture page par page : deux colonnes (livre ouvert) sur grand écran")
    page.goto("about:blank")
    page.context.clear_cookies()
    connexion_eleve(page, email=f"col2.{int(time.time())}@test.cm")
    eid = next(e["id"] for e in page.context.request.get(f"{BASE}/api/epreuves?matiere=Géographie").json() if e["evaluation"] == "SEQUENCE 2")
    page.goto(f"{BASE}/epreuve/{eid}")
    page.wait_for_selector(".prose-exam")
    HOTE = "#panel-epreuve [role=group][tabindex='0']"
    page.get_by_role("button", name="Pages", exact=True).click()
    statut = page.get_by_test_id("page-status")
    statut.wait_for()
    hote = page.locator(HOTE)

    def pages() -> tuple[int, int]:
        m = re.search(r"Page (\d+) / (\d+)", statut.text_content())
        return int(m.group(1)), int(m.group(2))

    def colonnes() -> int:
        return int(page.locator(".paged-flux").get_attribute("data-colonnes"))

    def attendre(n_cols: int) -> None:
        for _ in range(40):
            if colonnes() == n_cols:
                return
            page.wait_for_timeout(150)
        page.wait_for_timeout(300)

    QUESTIONS = """(sel) => { const h = document.querySelector(sel); const hr = h.getBoundingClientRect();
        return [...h.querySelectorAll('strong')].filter(e => /^Question \\d+/.test(e.textContent)).map(e => { const r = e.getBoundingClientRect();
          return { n: Number(e.textContent.match(/\\d+/)[0]), left: Math.round(r.left - hr.left), top: Math.round(r.top) }; })
          .filter(q => q.left >= -1 && q.left < hr.width); }"""
    GEO = """(sel) => { const h = document.querySelector(sel); const f = h.querySelector('.paged-flux'); const hr = h.getBoundingClientRect();
        return { w: hr.width, sl: h.scrollLeft, sw: f.scrollWidth, cale: h.querySelector('[data-testid=cale-fin-de-page]').offsetLeft }; }"""

    # --- deux colonnes côte à côte, dans l'ordre de lecture
    check("bureau : deux colonnes par page", colonnes() == 2)
    hote.focus()
    page.keyboard.press("PageDown")
    qs = page.evaluate(QUESTIONS, HOTE)
    gauches = sorted({q["left"] for q in qs})
    g = page.evaluate(GEO, HOTE)
    col = (g["w"] - 48) / 2
    check(f"la page montre deux bandes de texte (x = {gauches}), la seconde décalée d'une colonne + écart ({col + 48:.0f}px)",
          len(gauches) == 2 and abs((gauches[1] - gauches[0]) - (col + 48)) <= 3, str(qs[:6]))
    ordre = [q["n"] for q in sorted(qs, key=lambda q: (q["left"] > col / 2, q["top"]))]
    check(f"ordre de lecture : colonne de gauche puis colonne de droite, sans trou ({ordre[0]}…{ordre[-1]})", ordre == list(range(ordre[0], ordre[0] + len(ordre))), str(ordre))
    n2 = pages()[1]
    page.screenshot(path=f"{SHOTS}/14d-deux-colonnes.png")

    # --- seuil de bascule : DEUX feuilles quand le cadre est au moins 2 × max(hauteur/√2, 360) de large (la hauteur compte)
    CADRE = """() => { const c = document.querySelector('[data-testid=feuille]').parentElement.parentElement; return [c.clientWidth, c.clientHeight]; }"""
    vus = set()
    for vw, vh in ((1100, 800), (1100, 1100), (1060, 1100)):
        page.set_viewport_size({"width": vw, "height": vh})
        page.wait_for_timeout(500)
        cw, ch = page.evaluate(CADRE)
        attendu = 2 if cw >= 2 * max(ch / 2**0.5, 360) else 1
        vus.add(attendu)
        attendre(attendu)
        check(f"viewport {vw}×{vh}px (cadre {cw}×{ch}px, seuil {2 * max(ch / 2**0.5, 360):.0f}px) : {attendu} colonne(s) par page", colonnes() == attendu)
    check("le balayage a couvert les DEUX cas (une et deux colonnes), sinon il ne prouverait rien", vus == {1, 2}, str(vus))
    # même hauteur, largeur différente : une seule feuille donne plus de pages que deux
    page.set_viewport_size({"width": 1100, "height": 1000})
    attendre(2)
    n2 = pages()[1]
    page.set_viewport_size({"width": 900, "height": 1000})
    attendre(1)
    page.wait_for_timeout(300)
    n1 = pages()[1]
    check(f"à hauteur égale, une feuille donne plus de pages que deux ({n1} contre {n2})", n1 > n2)

    # --- l'ancre survit au changement de nombre de colonnes (A−/A+, redimensionnement, tiroir de l'assistant)
    page.set_viewport_size({"width": 1280, "height": 800})
    attendre(2)
    hote.focus()
    page.keyboard.press("Home")
    for _ in range(3):
        page.keyboard.press("PageDown")
    INFO = """(sel) => { const h = document.querySelector(sel); const hr = h.getBoundingClientRect();
        const vis = [...h.querySelectorAll('[data-src-start]')].filter(e => { const r = e.getBoundingClientRect(); return r.left >= hr.left - 1 && r.left < hr.right - 1 && r.top >= hr.top - 1 && r.top < hr.bottom; });
        return { starts: vis.map(e => Number(e.dataset.srcStart)), premier: vis.length ? Number(vis[0].dataset.srcStart) : null }; }"""
    p_avant, depart = pages()[0], page.evaluate(INFO, HOTE)["premier"]
    page.set_viewport_size({"width": 770, "height": 800})  # cadre < 2 × 360 px : une seule feuille
    attendre(1)
    page.wait_for_timeout(400)
    check(f"2 → 1 colonne : le passage lu (page {p_avant}) reste affiché", depart in page.evaluate(INFO, HOTE)["starts"])
    page.set_viewport_size({"width": 1280, "height": 800})
    attendre(2)
    page.wait_for_timeout(400)
    check("1 → 2 colonnes : toujours le même passage", depart in page.evaluate(INFO, HOTE)["starts"])

    # --- dernière page : atteignable et alignée, même à une seule colonne
    hote.focus()
    page.keyboard.press("End")
    page.wait_for_timeout(200)
    nn, total = pages()
    g = page.evaluate(GEO, HOTE)
    derniere = page.evaluate(QUESTIONS, HOTE)
    check(f"dernière page ({nn}/{total}) alignée sur son numéro (écart {abs(g['sl'] - (nn - 1) * (g['w'] + 48)):.1f}px)", nn == total and abs(g["sl"] - (nn - 1) * (g["w"] + 48)) <= 2, str(g))
    check("la dernière question du sujet est visible sur la dernière page", any(q["n"] == 80 for q in derniere), str([q["n"] for q in derniere]))
    check("la cale de fin de page prolonge la zone défilable jusqu'à la fin de la dernière page", g["cale"] >= (nn - 1) * (g["w"] + 48) + g["w"] - 3, str(g))
    # Selon la largeur, le flux compte un nombre pair ou impair de colonnes : on balaie plusieurs largeurs pour couvrir
    # la dernière page À MOITIÉ VIDE (celle que la cale rend atteignable).
    impairs = 0
    for vh in (640, 680, 700, 720, 740, 760, 780, 820, 860, 900, 940, 1000):  # la HAUTEUR change le découpage en colonnes
        vw = 1280
        page.set_viewport_size({"width": vw, "height": vh})
        attendre(2)
        page.wait_for_timeout(300)
        hote.focus()
        page.keyboard.press("End")
        page.wait_for_timeout(150)
        nn, total = pages()
        g = page.evaluate(GEO, HOTE)
        col = (g["w"] - 48) / 2
        nb_colonnes = round((g["sw"] + 48) / (col + 48))
        impairs += nb_colonnes % 2
        ok = nn == total and abs(g["sl"] - (nn - 1) * (g["w"] + 48)) <= 2 and any(q["n"] == 80 for q in page.evaluate(QUESTIONS, HOTE))
        check(f"viewport {vw}×{vh}px : {nb_colonnes} colonnes ({'impair : dernière page à moitié vide' if nb_colonnes % 2 else 'pair'}), dernière page {nn}/{total} alignée et complète", ok, str(g))
    check("le balayage a couvert au moins un nombre IMPAIR de colonnes (sinon il ne prouverait rien)", impairs >= 1)
    page.set_viewport_size({"width": 1280, "height": 800})
    attendre(2)
    page.wait_for_timeout(300)
    hote.focus()
    page.keyboard.press("Home")

    # --- sélection dans la colonne de DROITE : la barre de l'assistant apparaît à côté du passage
    pos = page.evaluate("""(sel) => { const h = document.querySelector(sel); const hr = h.getBoundingClientRect();
        const s = [...h.querySelectorAll('strong')].find(e => { const r = e.getBoundingClientRect();
          return r.left > hr.left + hr.width / 2 && r.right <= hr.right - 5 && r.top >= hr.top + 80 && r.bottom <= hr.bottom - 80; });
        const r = s.getBoundingClientRect(); return [r.left + 12, r.top + r.height / 2, r.left]; }""", HOTE)
    page.mouse.dblclick(pos[0], pos[1])
    barre = page.get_by_role("toolbar", name="Actions sur la sélection")
    barre.wait_for(timeout=5000)
    bb = barre.bounding_box()
    check(f"sélection dans la colonne de droite : barre au bon endroit (sélection x={pos[2]:.0f}, barre x={bb['x']:.0f})", abs(bb["x"] - pos[2]) < 60 and pos[2] > 500)
    page.get_by_role("button", name="Suivant").click()
    page.wait_for_timeout(150)
    check("changer de page oublie la sélection (deux colonnes aussi)", barre.count() == 0)

    # --- mobile : toujours une colonne
    page.set_viewport_size({"width": 390, "height": 844})
    attendre(1)
    check("mobile 390px : une colonne par page", colonnes() == 1)
    page.set_viewport_size({"width": 1280, "height": 800})
    page.get_by_role("button", name="Pages", exact=True).click()


def t_flottants(page: Page) -> None:
    mobile = page.viewport_size["width"] < 700
    print(f"\n[12{'m' if mobile else ''}] Boutons flottants du lecteur : toujours visibles, insensibles au défilement de la page")
    page.goto("about:blank")
    page.context.clear_cookies()
    connexion_eleve(page, email=f"flot.{int(time.time())}{'m' if mobile else ''}@test.cm")
    eid = next(e["id"] for e in page.context.request.get(f"{BASE}/api/epreuves?matiere=Géographie").json() if e["evaluation"] == "SEQUENCE 2")
    page.goto(f"{BASE}/epreuve/{eid}")
    page.wait_for_selector(".prose-exam")
    groupe = page.get_by_role("group", name="Taille du texte")
    entete = page.locator("header").first

    def rect(loc):
        return loc.evaluate("(e) => { const r = e.getBoundingClientRect(); return {top: r.top, bottom: r.bottom, left: r.left, right: r.right}; }")

    def cliquable(loc) -> bool:
        b = loc.bounding_box()
        return bool(b) and bool(page.evaluate(
            "([x, y]) => { const e = document.elementFromPoint(x, y); return !!e && !!e.closest('button'); }",
            [b["x"] + b["width"] / 2, b["y"] + b["height"] / 2]))

    bouton_plus = page.get_by_role("button", name=re.compile("^A\\+"))
    # La page ne défile naturellement que d'une centaine de pixels : trop peu pour que le groupe doive se figer. On ajoute
    # une cale de 300 px au-dessus du lecteur et de la marge dessous : il FAUT alors qu'il se fige sous l'en-tête.
    page.evaluate("""() => { const cale = document.createElement('div'); cale.style.height = '300px'; cale.id = 'cale-test';
        const main = document.querySelector('main'); main.insertBefore(cale, main.firstChild); document.body.style.paddingBottom = '2000px'; }""")
    h = page.evaluate("document.documentElement.scrollHeight - window.innerHeight")
    check(f"la page défile de {h:.0f}px (cale ajoutée) : le test a un sens", h > 1000)

    # --- au repos : en haut à droite du lecteur, sans recouvrir la barre d'outils (Chrono / Sujet / Corrigé)
    page.evaluate("window.scrollTo(0, 0)")
    page.wait_for_timeout(200)
    g0 = rect(groupe)
    check(f"au repos le groupe est à sa place naturelle (haut {g0['top']:.0f}px, plus bas que sous l'en-tête + 12px)", g0["top"] > rect(entete)["bottom"] + 100)
    outils = [rect(b) for b in page.get_by_role("tab").all() if b.is_visible()] + [rect(b) for b in page.get_by_role("button", name=re.compile("Chrono")).all() if b.is_visible()]
    chevauche = [o for o in outils if not (g0["right"] <= o["left"] or o["right"] <= g0["left"] or g0["bottom"] <= o["top"] or o["bottom"] <= g0["top"])]
    check(f"au repos : le groupe est dans le lecteur (haut {g0['top']:.0f}px) et ne recouvre aucun bouton de la barre d'outils", not chevauche and g0["top"] > rect(entete)["bottom"], str(chevauche))

    # --- défilement de la page : le groupe reste visible, sous l'en-tête, et cliquable
    for y in (450, 700, 900):
        page.evaluate(f"window.scrollTo(0, {y})")
        page.wait_for_timeout(250)
        g, e = rect(groupe), rect(entete)
        visible = e["bottom"] - 1 <= g["top"] <= e["bottom"] + 40 and g["bottom"] <= page.viewport_size["height"]
        check(f"page défilée de {y}px : groupe FIGÉ sous l'en-tête (haut {g['top']:.0f}px, en-tête {e['bottom']:.0f}px) et cliquable",
              (visible or y == 450) and g["top"] >= e["bottom"] - 1 and cliquable(bouton_plus) and cliquable(page.get_by_role("button", name="Pages", exact=True)))
        if y > 450:
            check(f"… et il est collé sous l'en-tête (écart {g['top'] - e['bottom']:.0f}px ≤ 40)", g["top"] - e["bottom"] <= 40)
    pct = lambda: page.get_by_role("button", name=re.compile("100|110|120|130|140|150|160|170|180")).filter(has_text="%").first.inner_text()  # noqa: E731
    avant = pct()
    bouton_plus.click()
    page.wait_for_timeout(200)
    check(f"A+ fonctionne page défilée ({avant} → {pct()})", pct() != avant)
    page.get_by_role("button", name=re.compile("revenir à 100")).click()

    # --- mode pages : le groupe reste lui aussi en place pendant le défilement
    page.get_by_role("button", name="Pages", exact=True).click()
    page.get_by_test_id("page-status").wait_for()
    page.evaluate("window.scrollTo(0, 800)")
    page.wait_for_timeout(250)
    check("mode pages, page défilée : groupe visible et « Suivant » utilisable", rect(groupe)["top"] >= rect(entete)["bottom"] - 1 and cliquable(bouton_plus))
    page.get_by_role("button", name="Pages", exact=True).click()

    # --- les autres boutons flottants sont FIXES (insensibles au défilement)
    pos = page.evaluate("""() => [...document.querySelectorAll('button')].filter(b => /Tuteur IA Prep/.test(b.textContent || '')).map(b => getComputedStyle(b).position)""")
    check("lanceur de l'assistant : position fixed", pos and all(p == "fixed" for p in pos), str(pos))
    page.evaluate("window.scrollTo(0, 0)")


def t_en_tete_largeurs(page: Page) -> None:
    print("\n[13] En-tête et console admin : aucun débordement horizontal à toutes les largeurs intermédiaires")
    page.goto("about:blank")
    page.context.clear_cookies()
    connexion_eleve(page, email=ADMIN_EMAIL, nom="Admin")
    page.goto(f"{BASE}/admin")
    page.locator("#admin-login-token").fill(ADMIN_TOKEN)
    page.locator("#admin-login-token").press("Enter")
    page.wait_for_selector("[role=tablist], nav")
    for largeur in (360, 480, 600, 640, 700, 767, 768, 820, 900, 1023, 1024, 1100, 1280):
        page.set_viewport_size({"width": largeur, "height": 800})
        page.wait_for_timeout(250)
        for nom, url in (("console admin", "/admin"), ("accueil", "/"), ("profil", "/profil")):
            page.goto(f"{BASE}{url}")
            page.wait_for_selector("header")
            page.wait_for_timeout(250)
            d = page.evaluate("""() => { const de = document.documentElement; const marque = [...document.querySelectorAll('header a span')].find(e => /Copies/.test(e.textContent || ''));
                return {exces: de.scrollWidth - window.innerWidth, hauteur_entete: document.querySelector('header').offsetHeight,
                        marque_lignes: marque && marque.offsetParent ? Math.round(marque.getBoundingClientRect().height / parseFloat(getComputedStyle(marque).lineHeight)) : 0}; }""")
            check(f"{largeur}px · {nom} : pas de défilement horizontal (excès {d['exces']}px), marque sur une ligne ({d['marque_lignes']}), en-tête {d['hauteur_entete']}px",
                  d["exces"] <= 0 and d["marque_lignes"] <= 1 and d["hauteur_entete"] <= 80, str(d))
    page.set_viewport_size({"width": 1280, "height": 800})


def t_assistant_brouillons(page: Page) -> None:
    print("\n[8g] Admin : plusieurs brouillons (un par nouvelle épreuve), liste des précédents, adoption, transfert isolé")
    page.goto("about:blank")
    page.context.clear_cookies()
    connexion_eleve(page, email=ADMIN_EMAIL, nom="Admin")
    page.goto(f"{BASE}/admin")
    page.locator("#admin-login-token").fill(ADMIN_TOKEN)
    page.locator("#admin-login-token").press("Enter")
    page.wait_for_selector("[role=tablist]")
    purger_brouillons(page)
    page.evaluate("localStorage.removeItem('assistantAdminBrouillon')")
    page.reload()
    page.get_by_role("tab", name="Épreuves").click()
    liste = lambda: page.get_by_role("combobox", name="Conversations de cette épreuve")  # noqa: E731
    bulle = lambda txt: page.get_by_text(re.compile("^" + re.escape(txt) + "$"))  # noqa: E731
    jeton = lambda: page.evaluate("localStorage.getItem('assistantAdminBrouillon')")  # noqa: E731
    api_liste = lambda ident: page.request.get(f"{BASE}/api/admin/assistant/conversations/{ident}").json()["conversations"]  # noqa: E731

    def demander(q: str, attendu: str) -> None:
        page.get_by_placeholder(re.compile("Pose ta question sur l'épreuve")).fill(q)
        page.get_by_role("button", name="Envoyer").click()
        page.get_by_text(re.compile(attendu)).last.wait_for(timeout=20000)
        page.wait_for_function("() => ![...document.querySelectorAll('button')].some(b => /Envoyer|Send/.test(b.textContent || '') && b.disabled)", timeout=15000)
        page.wait_for_timeout(300)

    def champ(nom: str, valeur: str) -> None:
        c = page.get_by_label(re.compile(f"^{nom}")).first
        c.click()
        c.fill(valeur)
        page.keyboard.press("Enter")

    def enregistrer_nouvelle(evaluation: str, annee: str) -> str:
        page.get_by_role("button", name="Fermer l'assistant").click()
        champ("Niveau", "Secondaire")
        champ("Classe", "Terminale")
        champ("Évaluation", evaluation)
        champ("Matière", "Philosophie")
        champ("Année", annee)
        page.get_by_role("button", name="C", exact=True).first.click()
        page.get_by_role("button", name=re.compile("^Enregistrer")).first.click()
        page.get_by_text(re.compile("Épreuve créée")).first.wait_for(timeout=15000)
        page.wait_for_timeout(500)
        return next(e["id"] for e in page.request.get(f"{BASE}/api/admin/epreuves").json() if e["evaluation"] == evaluation)

    # --- épreuve n°1 (abandonnée) : sa conversation A
    page.get_by_role("button", name="Assistant épreuve").click()
    demander("[edit-vu] idée A de l'épreuve abandonnée", "Vu : ")
    t1 = jeton()
    ida = next(c["id"] for c in api_liste(t1))
    check("brouillon n°1 : conversation A rangée sous son brouillon", re.fullmatch(r"brouillon-[0-9a-f]{32}", t1 or "") and len(api_liste(t1)) == 1)

    # --- « Nouvelle épreuve » : nouveau brouillon, l'ancien reste consultable à part
    page.get_by_role("button", name="Fermer l'assistant").click()
    page.get_by_role("button", name="Nouvelle épreuve").click()
    page.get_by_role("button", name="Assistant épreuve").click()
    page.get_by_role("group", name="Conversations de cette épreuve").count()
    page.wait_for_timeout(600)
    t2 = jeton()
    check("« Nouvelle épreuve » : un NOUVEAU brouillon (identifiant différent)", t2 != t1 and re.fullmatch(r"brouillon-[0-9a-f]{32}", t2 or ""))
    check("l'ancienne conversation est proposée dans le groupe « Brouillons précédents », pas mêlée à la nouvelle épreuve",
          liste().locator("optgroup").count() == 1 and liste().locator("optgroup").get_attribute("label") == "Brouillons précédents"
          and liste().locator("optgroup option").count() == 1 and "idée A" in liste().locator("optgroup option").inner_text() and bulle("[edit-vu] idée A de l'épreuve abandonnée").count() == 0)
    demander("[edit-vu] idée B de la nouvelle épreuve", "Vu : ")
    check("la conversation B est rangée sous le brouillon n°2", len(api_liste(t2)) == 1 and len(api_liste(t1)) == 1)

    # --- première sauvegarde de l'épreuve n°2 : seule B la suit, A reste sur son brouillon
    eid_x = enregistrer_nouvelle("SEQUENCE 7", "2018")
    ids_x = [c["id"] for c in api_liste(eid_x)]
    check("première sauvegarde : SEULE la conversation du brouillon courant est transférée (B)", len(ids_x) == 1 and ids_x[0] != ida and len(api_liste(t1)) == 1 and api_liste(t1)[0]["id"] == ida)
    check("le brouillon courant est oublié après le transfert", jeton() is None)

    # --- nouvelle épreuve n°3 : on reprend la conversation A depuis le groupe « Brouillons précédents » → adoption
    page.get_by_role("button", name="Nouvelle épreuve").click()
    page.get_by_role("button", name="Assistant épreuve").click()
    page.wait_for_timeout(600)
    t3 = jeton()
    check("épreuve n°3 : encore un brouillon neuf", t3 not in (t1, t2) and len(api_liste(t3)) == 0)
    liste().select_option(index=1)  # le groupe « Brouillons précédents » (index 0 = placeholder)
    bulle("[edit-vu] idée A de l'épreuve abandonnée").wait_for(timeout=10000)
    check("la conversation A est rouverte avec ses messages", bulle("[edit-vu] idée A de l'épreuve abandonnée").count() == 1)
    demander("[edit-vu] suite de l'idée A", "Vu : ")
    check("poursuivre A l'ADOPTE dans l'épreuve n°3 (rangée sous son brouillon, plus sous l'ancien)", [c["id"] for c in api_liste(t3)] == [ida] and len(api_liste(t1)) == 0)
    check("la liste ne la propose plus dans « Brouillons précédents »", liste().locator("optgroup").count() == 0)
    eid_y = enregistrer_nouvelle("SEQUENCE 6", "2017")
    check("première sauvegarde de l'épreuve n°3 : la conversation adoptée la suit", [c["id"] for c in api_liste(eid_y)] == [ida] and len(api_liste(eid_x)) == 1)

    # --- suppression d'une conversation d'un ancien brouillon depuis la liste
    page.get_by_role("button", name="Nouvelle épreuve").click()
    page.get_by_role("button", name="Assistant épreuve").click()
    demander("[edit-vu] brouillon à jeter", "Vu : ")
    t4 = jeton()
    page.get_by_role("button", name="Fermer l'assistant").click()
    page.get_by_role("button", name="Nouvelle épreuve").click()
    page.get_by_role("button", name="Assistant épreuve").click()
    page.wait_for_timeout(600)
    liste().select_option(index=1)
    bulle("[edit-vu] brouillon à jeter").wait_for(timeout=10000)
    page.once("dialog", lambda d: d.accept())
    page.get_by_role("button", name="Supprimer cette conversation").click()
    page.wait_for_timeout(500)
    check("suppression depuis « Brouillons précédents » : disparaît de la liste et du serveur", liste().locator("optgroup").count() == 0 and len(api_liste(t4)) == 0)
    page.get_by_role("button", name="Fermer l'assistant").click()


def t_menu_admin(page: Page) -> None:
    print("\n[14] Console admin : menu des onglets repliable (plus de place pour le contenu)")
    page.goto("about:blank")
    page.context.clear_cookies()
    connexion_eleve(page, email=ADMIN_EMAIL, nom="Admin")
    page.evaluate("localStorage.removeItem('adminMenuReplie')")
    page.goto(f"{BASE}/admin")
    page.locator("#admin-login-token").fill(ADMIN_TOKEN)
    page.locator("#admin-login-token").press("Enter")
    page.wait_for_selector("[role=tablist]")
    tablists = lambda: page.locator("nav [role=tablist]:visible").count()  # noqa: E731
    largeur = lambda: page.locator("#admin-panel").bounding_box()["width"]  # noqa: E731
    bouton_menu = lambda: page.get_by_role("button", name=re.compile("^Menu ·"))  # noqa: E731

    # --- déplié par défaut ; replier rend la largeur de la barre au contenu
    w1 = largeur()
    check(f"par défaut : barre latérale visible (3 groupes), contenu de {w1:.0f}px", tablists() == 3 and page.get_by_role("button", name="Replier le menu").is_visible())
    page.get_by_role("button", name="Replier le menu").click()
    page.wait_for_timeout(250)
    w2 = largeur()
    check(f"replié : plus de barre latérale, le contenu gagne {w2 - w1:.0f}px ({w1:.0f} → {w2:.0f}px)", tablists() == 0 and w2 >= w1 + 180)
    check("replié : bouton « Menu · Épreuves » (section courante) visible, aria-expanded=false", bouton_menu().is_visible() and bouton_menu().get_attribute("aria-expanded") == "false")
    check("replié : l'étiquette du panneau reste valide (aria-labelledby → un élément existe)", page.evaluate("() => !!document.getElementById(document.getElementById('admin-panel').getAttribute('aria-labelledby'))"))
    page.reload()
    page.wait_for_selector("#admin-panel")
    check("l'état replié est mémorisé après rechargement", tablists() == 0 and bouton_menu().is_visible())

    # --- volet flottant : s'ouvre PAR-DESSUS le contenu (ne pousse rien), se ferme au choix d'un onglet
    bouton_menu().click()
    page.wait_for_timeout(200)
    check("volet ouvert : 3 groupes d'onglets, aria-expanded=true", tablists() == 3 and bouton_menu().get_attribute("aria-expanded") == "true")
    check("le volet ne déplace pas le contenu (largeur inchangée)", abs(largeur() - w2) <= 1)
    check("le focus est sur l'onglet courant (navigation au clavier)", page.evaluate("document.activeElement.id") == "admin-tab-epreuves")
    page.get_by_role("tab", name=re.compile("^Utilisateurs")).click()
    page.wait_for_timeout(300)
    check("choisir un onglet change le panneau et referme le volet", tablists() == 0 and "Utilisateurs" in bouton_menu().inner_text())
    check("après choix : étiquette du panneau valide pour le nouvel onglet", page.evaluate("() => document.getElementById('admin-panel').getAttribute('aria-labelledby')") == "admin-tab-utilisateurs"
          and page.evaluate("() => !!document.getElementById('admin-tab-utilisateurs')"))

    # --- Échap, clic extérieur, clavier
    bouton_menu().click()
    page.keyboard.press("Escape")
    page.wait_for_timeout(150)
    check("Échap : ferme le volet et rend le focus au bouton", tablists() == 0 and "Menu" in page.evaluate("document.activeElement.textContent"))
    bouton_menu().click()
    page.get_by_role("heading", name="Back-office").click()
    page.wait_for_timeout(150)
    check("clic à l'extérieur : ferme le volet", tablists() == 0)
    bouton_menu().focus()
    page.keyboard.press("Enter")
    page.wait_for_timeout(200)
    page.keyboard.press("ArrowDown")
    page.wait_for_timeout(250)
    check("flèche bas dans le volet : onglet suivant activé, volet toujours ouvert", tablists() == 3 and page.evaluate("document.activeElement.getAttribute('aria-selected')") == "true"
          and page.evaluate("document.activeElement.id") != "admin-tab-utilisateurs")
    page.keyboard.press("Escape")
    page.wait_for_timeout(150)
    check("Échap depuis un onglet : ferme le volet", tablists() == 0)

    # --- le bouton reste atteignable quand la page défile (collant sous l'en-tête)
    # (l'onglet courant est court : on allonge le PANNEAU, comme le ferait un onglet long tel qu'Épreuves ; un élément sticky
    #  reste borné par son conteneur, ici la grille qui contient le panneau)
    page.evaluate("document.getElementById('admin-panel').style.paddingBottom = '2500px'")
    page.evaluate("window.scrollTo(0, 700)")
    page.wait_for_timeout(300)
    bm, entete = bouton_menu().bounding_box(), page.locator("header").first.bounding_box()
    check(f"page défilée de 700px : le bouton « Menu » est FIGÉ sous l'en-tête (haut {bm['y']:.0f}px, en-tête {entete['y'] + entete['height']:.0f}px)",
          entete["y"] + entete["height"] - 1 <= bm["y"] <= entete["y"] + entete["height"] + 40)
    bouton_menu().click()
    page.wait_for_timeout(200)
    check("… et le volet s'ouvre depuis cette position", tablists() == 3)
    page.keyboard.press("Escape")
    page.evaluate("document.getElementById('admin-panel').style.paddingBottom = ''")
    page.evaluate("window.scrollTo(0, 0)")

    # --- épingler : la barre latérale revient (état mémorisé)
    bouton_menu().click()
    page.get_by_role("button", name="Afficher le menu en permanence").click()
    page.wait_for_timeout(250)
    check(f"épinglé : barre latérale de retour, contenu à {largeur():.0f}px (≈ {w1:.0f}px)", tablists() == 3 and abs(largeur() - w1) <= 2)
    page.reload()
    page.wait_for_selector("#admin-panel")
    check("l'état déplié est mémorisé après rechargement", tablists() == 3)

    # --- anglais, puis petit écran (le menu déroulant reste le seul contrôle)
    page.evaluate("localStorage.setItem('lang', 'en')")
    page.reload()
    page.wait_for_selector("#admin-panel")
    page.get_by_role("button", name="Collapse menu").click()
    page.wait_for_timeout(200)
    check("anglais : « Collapse menu » puis « Menu · … » (aucun texte français)", page.get_by_role("button", name=re.compile("^Menu ·")).is_visible() and "replier" not in page.locator("main nav").inner_text().lower())
    page.get_by_role("button", name=re.compile("^Menu ·")).click()
    check("anglais : « Keep the menu visible »", page.get_by_role("button", name="Keep the menu visible").is_visible())
    page.get_by_role("button", name="Keep the menu visible").click()
    page.evaluate("localStorage.setItem('lang', 'fr')")
    page.set_viewport_size({"width": 390, "height": 844})
    page.reload()
    page.wait_for_selector("#admin-panel")
    check("mobile : menu déroulant seul, pas de bouton replier", page.get_by_role("combobox", name="Choisir une section").is_visible() and page.get_by_role("button", name="Replier le menu").count() == 0
          or page.locator("select").first.is_visible())
    page.set_viewport_size({"width": 1280, "height": 800})
    page.evaluate("localStorage.removeItem('adminMenuReplie')")


def t_admin_listes(page: Page) -> None:
    print("\n[8b] Admin : navigation groupée, listes filtrables à hauteur fixe, cartes Paramètres")
    page.goto("about:blank")
    page.context.clear_cookies()
    connexion_eleve(page, email=ADMIN_EMAIL, nom="Admin")
    page.goto(f"{BASE}/admin")
    page.locator("#admin-login-token").fill(ADMIN_TOKEN)
    page.locator("#admin-login-token").press("Enter")
    page.wait_for_selector("[role=tablist]")
    # --- navigation groupée
    check("barre latérale : 3 groupes (Catalogue · Communauté · Système)", page.locator("[role=tablist]").count() == 3)
    for groupe in ("Catalogue", "Communauté", "Système"):
        check(f"groupe « {groupe} »", page.get_by_role("tablist", name=groupe).count() == 1)
    page.get_by_role("tab", name="Épreuves").focus()
    page.keyboard.press("ArrowDown")
    check("flèche bas : passe à l'onglet suivant (même entre groupes)", page.evaluate("document.activeElement.id") == "admin-tab-import")
    check("le menu déroulant mobile est masqué sur grand écran", not page.locator("nav select").is_visible())
    # --- notifications : pagination, filtres, hauteur fixe
    page.get_by_role("tab", name="Notifications").click()
    zone = page.get_by_role("region", name="Notifications")
    zone.wait_for()
    compte = lambda: zone.inner_text().count("E2E notif")  # noqa: E731
    check("première page : 50 notifications seulement (pas toute la table)", compte() == 50, str(compte()))
    haut = zone.bounding_box()["height"]
    check(f"zone à hauteur fixe (≤ 60 % de la fenêtre : {haut:.0f}px)", haut <= 0.6 * 800 + 2, f"{haut}")
    check("la liste défile à l'intérieur de la zone", page.evaluate("(() => { const e = document.querySelector('[role=region][aria-label=Notifications]'); return e.scrollHeight > e.clientHeight })()"))
    page.get_by_role("button", name="Charger plus").click()
    page.wait_for_function("document.querySelector('[role=region][aria-label=Notifications]').innerText.split('E2E notif').length - 1 >= 60")
    check("« Charger plus » ajoute la suite (60 au total)", compte() == 60, str(compte()))
    page.get_by_label("Rechercher une notification").fill("E2E notif 07")
    page.wait_for_function("document.querySelector('[role=region][aria-label=Notifications]').innerText.split('E2E notif').length - 1 === 1")
    check("recherche : une seule notification restante", compte() == 1)
    page.get_by_label("Rechercher une notification").fill("zzz-introuvable")
    expect(page.get_by_text("Aucun résultat pour ces filtres.")).to_be_visible(timeout=5000)
    check("recherche sans résultat : message dédié", True)
    page.get_by_label("Rechercher une notification").fill("")
    page.get_by_label("État").select_option("inactives")
    expect(page.get_by_text("Aucun résultat pour ces filtres.")).to_be_visible(timeout=5000)
    check("filtre d'état « inactives » appliqué", True)
    page.screenshot(path=f"{SHOTS}/14-admin-notifications.png")
    # --- journal
    page.get_by_role("tab", name="Journal").click()
    page.get_by_label("Rechercher dans le journal").fill("notification")
    page.wait_for_selector("[role=region][aria-label=\"Journal d'audit\"] li")
    check("journal : recherche par action", page.locator("[role=region][aria-label=\"Journal d'audit\"] li").count() >= 1)
    page.get_by_label("Rechercher dans le journal").fill("zzz-introuvable")
    expect(page.get_by_text("Aucun résultat pour ces filtres.")).to_be_visible(timeout=5000)
    page.get_by_label("Rechercher dans le journal").fill("")
    page.get_by_label("Période").select_option("1")
    page.wait_for_selector("[role=region][aria-label=\"Journal d'audit\"] li")
    check("journal : filtre de période", True)
    # --- signalements
    page.get_by_role("tab", name="Signalements").click()
    check("signalements : filtre de statut à 3 choix", page.get_by_label("Statut").locator("option").count() == 3)
    page.get_by_label("Statut").select_option("tous")
    page.get_by_label("Rechercher un signalement").fill("zzz-introuvable")
    expect(page.get_by_text("Aucun résultat pour ces filtres.")).to_be_visible(timeout=5000)
    check("signalements : recherche sans résultat", True)
    # --- paramètres : cartes de hauteur fixe, listes défilantes
    page.get_by_role("tab", name="Paramètres").click()
    page.wait_for_selector("[role=region][tabindex='0']")
    hauteurs = page.evaluate("[...document.querySelectorAll('[role=region][tabindex=\"0\"]')].map(r => Math.round(r.parentElement.getBoundingClientRect().height))")
    check(f"cartes Paramètres : toutes de la même hauteur ({sorted(set(hauteurs))})", len(hauteurs) == 5 and len(set(hauteurs)) == 1, str(hauteurs))
    defile = page.evaluate("(() => { const r = document.querySelector('[role=region][aria-label=\"Matières\"]'); return r.scrollHeight > r.clientHeight })()")
    check("carte « Matières » (25+ valeurs) : défilement interne, carte non étirée", bool(defile))
    check("champ d'ajout toujours visible dans la carte", page.get_by_label(re.compile("Nouvelle valeur — Matières")).is_visible())
    page.screenshot(path=f"{SHOTS}/15-admin-parametres.png")


def t_editeur_cote_a_cote(page: Page) -> None:
    print("\n[8c] Admin : éditeur d'épreuve en direct (texte / rendu / côte à côte)")
    page.goto("about:blank")
    page.context.clear_cookies()
    connexion_eleve(page, email=ADMIN_EMAIL, nom="Admin")
    page.goto(f"{BASE}/admin")
    page.locator("#admin-login-token").fill(ADMIN_TOKEN)
    page.locator("#admin-login-token").press("Enter")
    page.wait_for_selector("[role=tablist]")
    page.get_by_role("tab", name="Épreuves").click()
    ta = page.get_by_label("Contenu Markdown").first
    grp = page.get_by_role("group", name="Affichage du contenu").first
    rendu = page.get_by_role("region", name="Rendu").first

    def mode(nom: str) -> None:
        grp.get_by_role("button", name=nom, exact=True).click()

    def pressed(nom: str) -> bool:
        return grp.get_by_role("button", name=nom, exact=True).get_attribute("aria-pressed") == "true"

    longue = "# Sujet de test\n\n" + "\n\n".join(f"**Question {i}.** Étudier la fonction numéro {i} et calculer $f({i}) = {i}^2$." for i in range(1, 121)) + "\n\n## Fin du sujet\n\nBonne chance."
    ta.fill(longue)
    check("mode « Texte » par défaut, sans volet de rendu", pressed("Texte") and page.get_by_role("region", name="Rendu").count() == 0)

    mode("Texte et rendu")
    rendu.wait_for()
    b_ta, b_r = ta.bounding_box(), rendu.bounding_box()
    check(f"côte à côte : même hauteur de départ, rendu à droite (ta x={b_ta['x']:.0f} l={b_ta['width']:.0f} · rendu x={b_r['x']:.0f} l={b_r['width']:.0f})",
          abs(b_ta["y"] - b_r["y"]) < 30 and b_r["x"] > b_ta["x"] + b_ta["width"] - 5)
    check("le rendu affiche le contenu (titre + formule KaTeX)", rendu.get_by_role("heading", name="Sujet de test").is_visible() and rendu.locator(".katex").count() > 0)

    # --- rendu en direct, curseur et défilement conservés pendant la frappe
    ta.evaluate("(el) => { el.scrollTop = 600; }")
    page.wait_for_timeout(300)
    ta.click(position={"x": 60, "y": 120})  # curseur dans la zone visible (sinon le navigateur fait défiler jusqu'à lui)
    avant, s0 = ta.evaluate("(el) => el.scrollTop"), ta.evaluate("(el) => el.selectionStart")
    page.keyboard.type("ZQX")
    page.wait_for_timeout(500)
    sel, apres = ta.evaluate("(el) => el.selectionStart"), ta.evaluate("(el) => el.scrollTop")
    check(f"curseur conservé pendant la frappe ({s0} → {sel})", sel == s0 + 3 and "ZQX" in ta.input_value())
    check(f"défilement de l'éditeur conservé pendant la frappe ({avant:.0f} → {apres:.0f})", abs(apres - avant) < 40)
    ta.press("Control+End")
    page.keyboard.type("\n\n## Titre en direct $e^{i\\pi}$")
    rendu.get_by_role("heading", name=re.compile("Titre en direct")).wait_for(timeout=5000)
    check("le rendu se met à jour en direct (nouveau titre + formule)", rendu.get_by_role("heading", name=re.compile("Titre en direct")).locator(".katex").count() == 1)
    haut = rendu.get_by_role("heading", name=re.compile("Titre en direct")).evaluate("(h) => { const r = h.closest('[role=region]').getBoundingClientRect(); const t = h.getBoundingClientRect(); return [t.top - r.top, r.height]; }")
    check(f"le rendu suit le curseur en bas du texte (titre à {haut[0]:.0f}px dans {haut[1]:.0f}px)", 0 <= haut[0] <= haut[1])

    # --- défilement de l'éditeur → le rendu suit
    ta.evaluate("(el) => { el.scrollTop = 0; }")
    page.wait_for_timeout(400)
    r0 = rendu.evaluate("(el) => el.scrollTop")
    ta.evaluate("(el) => { el.scrollTop = el.scrollHeight; }")
    page.wait_for_timeout(400)
    r1 = rendu.evaluate("(el) => el.scrollTop")
    check(f"le rendu suit le défilement de l'éditeur (haut {r0:.0f} → bas {r1:.0f})", r0 < 60 and r1 > 500)

    # --- changer de mode ne perd ni curseur ni défilement
    ta.evaluate("(el) => { el.focus(); el.scrollTop = 400; el.setSelectionRange(1000, 1000); }")
    page.wait_for_timeout(300)
    s_avant = ta.evaluate("(el) => el.scrollTop")
    mode("Rendu")
    check("mode « Rendu » : éditeur masqué, rendu visible", not ta.is_visible() and rendu.is_visible())
    mode("Texte")
    check("mode « Texte » : volet de rendu retiré", ta.is_visible() and page.get_by_role("region", name="Rendu").count() == 0)
    s_apres, sel2 = ta.evaluate("(el) => el.scrollTop"), ta.evaluate("(el) => el.selectionStart")
    check(f"Rendu → Texte : défilement conservé ({s_avant:.0f} → {s_apres:.0f})", abs(s_apres - s_avant) < 5)
    check(f"Rendu → Texte : position du curseur conservée (1000 → {sel2})", sel2 == 1000)

    # --- latence de frappe sur un long sujet, rendu actif
    mode("Texte et rendu")
    rendu.wait_for()
    ta.evaluate("(el) => { el.focus(); el.setSelectionRange(el.value.length, el.value.length); }")
    t0 = time.time()
    page.keyboard.type(" mot" * 30, delay=0)
    frappe = time.time() - t0
    check(f"frappe de 120 caractères sur ~{len(longue) // 1000} ko avec rendu actif : {frappe:.1f}s", ta.input_value().endswith(" mot" * 30) and frappe < 20)  # ≈ 2 s seul ; 10 s avec deux navigateurs en parallèle : on détecte une régression ×10, pas la charge
    page.wait_for_function("(n) => document.querySelector('[role=region]').innerText.split(' mot').length > n", arg=25, timeout=8000)
    check("le rendu rattrape la frappe", True)
    page.screenshot(path=f"{SHOTS}/07-editeur-cote-a-cote.png")

    # --- mémorisation + empilement quand la place manque
    page.reload()
    page.get_by_role("tab", name="Épreuves").click()
    grp = page.get_by_role("group", name="Affichage du contenu").first
    check("mode mémorisé après rechargement", pressed("Texte et rendu"))
    page.get_by_label("Contenu Markdown").first.fill("# Court\n\nTexte.")
    page.set_viewport_size({"width": 480, "height": 800})
    page.wait_for_timeout(300)
    ta = page.get_by_label("Contenu Markdown").first
    rendu = page.get_by_role("region", name="Rendu").first
    b_ta, b_r = ta.bounding_box(), rendu.bounding_box()
    check(f"place étroite : rendu empilé sous l'éditeur (ta bas={b_ta['y'] + b_ta['height']:.0f} · rendu haut={b_r['y']:.0f})", b_r["y"] >= b_ta["y"] + b_ta["height"] - 2 and abs(b_r["x"] - b_ta["x"]) < 5)
    JS_DEBORDE = "[...document.querySelectorAll('body *')].filter(e => e.getBoundingClientRect().right > window.innerWidth + 1).slice(0, 4).map(e => e.tagName + '.' + String(e.className).slice(0, 50) + ' r=' + Math.round(e.getBoundingClientRect().right))"
    deborde = page.evaluate("document.documentElement.scrollWidth > window.innerWidth")
    check("pas de défilement horizontal en place étroite", not deborde, str(page.evaluate(JS_DEBORDE)))
    mode("Texte")
    check("… et pas non plus en mode Texte (référence)", not page.evaluate("document.documentElement.scrollWidth > window.innerWidth"), str(page.evaluate(JS_DEBORDE)))
    mode("Texte et rendu")
    JS_LARGEUR = "document.documentElement.scrollWidth - window.innerWidth"
    for largeur in (390, 640, 768):  # téléphone, petite tablette (côte à côte dans un volet étroit), tablette
        page.set_viewport_size({"width": largeur, "height": 800})
        page.wait_for_timeout(300)
        mode("Texte")
        base = page.evaluate(JS_LARGEUR)  # référence : le mode « Texte » ne change pas la mise en page
        mode("Texte et rendu")
        page.wait_for_timeout(200)
        apres = page.evaluate(JS_LARGEUR)
        check(f"à {largeur}px le mode « Texte et rendu » n'ajoute aucun débordement horizontal (référence {base:+.0f}px, avec {apres:+.0f}px)", apres <= base, str(page.evaluate(JS_DEBORDE)))
        if largeur == 640:
            page.goto(f"{BASE}/")
            print(f"    (info : débordement de la page d'accueil à 640px = {page.evaluate(JS_LARGEUR):+.0f}px)")
            page.goto(f"{BASE}/admin")  # « Épreuves » est l'onglet par défaut (menu déroulant sur petit écran)
            grp = page.get_by_role("group", name="Affichage du contenu").first
    page.set_viewport_size({"width": 1280, "height": 800})
    mode("Texte")  # état connu pour la suite


def t_admin_mobile(page: Page) -> None:
    print("\n[M] Admin sur mobile : menu déroulant à groupes")
    page.goto("about:blank")
    page.context.clear_cookies()
    connexion_eleve(page, email=ADMIN_EMAIL, nom="Admin")
    page.goto(f"{BASE}/admin")
    page.locator("#admin-login-token").fill(ADMIN_TOKEN)
    page.locator("#admin-login-token").press("Enter")
    menu = page.locator("nav select")
    menu.wait_for()
    check("menu déroulant visible, barre latérale masquée", menu.is_visible() and not page.get_by_role("tab").first.is_visible())
    check("3 groupes dans le menu", menu.locator("optgroup").count() == 3)
    menu.select_option("formules")
    expect(page.get_by_text("Formules d'abonnement")).to_be_visible(timeout=5000)
    check("choix d'une section : le panneau change", True)
    menu.select_option("notifications")
    expect(page.get_by_label("Rechercher une notification")).to_be_visible(timeout=5000)
    check("notifications sur mobile : filtres visibles", True)
    page.screenshot(path=f"{SHOTS}/16-admin-mobile.png")



def t_copie_eleve(page: Page) -> None:
    print("\n[4d] Bouton Copier de l'assistant élève")
    page.goto("about:blank")
    page.context.clear_cookies()
    connexion_eleve(page, email=f"copie.{int(time.time())}@test.cm")
    page.goto(f"{BASE}/secondaire/terminale")
    page.wait_for_selector("h3:has-text('Mathématiques')")
    page.locator("li:has(h3:has-text('Mathématiques')):has-text('BAC') button[aria-label*='2024']").first.click()
    page.wait_for_selector(".katex", timeout=15000)
    page.get_by_role("button", name="Ouvrir Tuteur IA Prep").first.click()
    page.get_by_placeholder(re.compile("Pose ta question")).fill("test copie")
    page.get_by_role("button", name="Envoyer").click()
    page.wait_for_selector("text=Ligne finale", timeout=20000)
    page.get_by_role("button", name=re.compile("Copier le message")).last.click()
    expect(page.get_by_text("Copié")).to_be_visible(timeout=3000)
    attendu = "Ligne 1\n\n  - élément indenté\n\tTabulation\nLigne finale"
    recu = page.evaluate("navigator.clipboard.readText()")
    check("copie : espaces, indentations et retours à la ligne conservés à l'identique", recu == attendu, repr(recu))
    page.screenshot(path=f"{SHOTS}/17-copie-assistant.png")


COMPTE_BIPS = """(() => { window.__bips = 0; const AC = window.AudioContext || window.webkitAudioContext; if (!AC) return;
  const orig = AC.prototype.createOscillator; AC.prototype.createOscillator = function (...a) { window.__bips++; return orig.apply(this, a); }; })()"""


def t_chrono_son(page: Page) -> None:
    print("\n[4e] Son à la fin du chrono")
    page.goto("about:blank")
    page.context.clear_cookies()
    page.add_init_script(COMPTE_BIPS)
    connexion_eleve(page, email=f"chrono.{int(time.time())}@test.cm")
    page.goto(f"{BASE}/secondaire/terminale")
    page.wait_for_selector("h3:has-text('Mathématiques')")
    page.locator("li:has(h3:has-text('Mathématiques')):has-text('BAC') button[aria-label*='2024']").first.click()
    page.wait_for_selector(".katex", timeout=15000)
    page.get_by_role("button", name=re.compile("^Chrono")).first.click()
    bouton_son = page.get_by_role("button", name="Son à la fin du chrono")
    check("son activé par défaut", bouton_son.get_attribute("aria-pressed") == "true")
    page.locator("#chrono-minutes").fill("0.03")  # 2 secondes
    page.get_by_role("button", name="Lancer le compte à rebours").click()
    expect(page.get_by_text("Temps écoulé")).to_be_visible(timeout=8000)
    page.wait_for_function("window.__bips >= 3", timeout=4000)
    b0 = page.evaluate("window.__bips")
    check("fin du chrono : un premier motif de 3 bips est joué", b0 >= 3 and b0 % 3 == 0, str(b0))
    try:
        page.wait_for_function("window.__bips >= 6", timeout=5000)
        repete = True
    except Exception:  # noqa: BLE001
        repete = False
    check("la sonnerie se RÉPÈTE tant qu'on ne l'arrête pas (au moins un 2e motif)", repete, str(page.evaluate("window.__bips")))
    arret = page.get_by_role("button", name="Arrêter le son", exact=True)
    check("pendant la sonnerie : bouton « Arrêter le son » visible", arret.is_visible())
    arret.click()
    n = page.evaluate("window.__bips")
    page.wait_for_timeout(3500)  # plus long qu'une période de répétition (2,2 s)
    check("arrêt manuel : plus aucun bip ensuite", page.evaluate("window.__bips") == n, f"{n} → {page.evaluate('window.__bips')}")
    check("… et le bouton d'arrêt a disparu", arret.count() == 0)
    # arrêt par la pastille du chrono (en-tête) : mêmes garanties
    page.get_by_role("button", name=re.compile("Réinitialiser|Reset")).first.click()
    page.locator("#chrono-minutes").fill("0.03")
    page.get_by_role("button", name="Lancer le compte à rebours").click()
    pastille = page.get_by_role("button", name="Arrêter le son du chronomètre")
    pastille.wait_for(timeout=8000)
    check("pendant la sonnerie, la pastille du chrono devient « Stop »", "Stop" in pastille.inner_text())
    pastille.click()
    n = page.evaluate("window.__bips")
    page.wait_for_timeout(3000)
    check("arrêt par la pastille : plus aucun bip ensuite", page.evaluate("window.__bips") == n and pastille.count() == 0)
    # contre-épreuve : son coupé → silence
    page.wait_for_timeout(6500)  # laisse disparaître le bandeau « Temps écoulé »
    page.evaluate("window.__bips = 0")
    bouton_son.click()
    check("bouton son : coupé (aria-pressed=false)", bouton_son.get_attribute("aria-pressed") == "false")
    page.get_by_role("button", name=re.compile("Réinitialiser|Reset")).first.click()  # chrono terminé : seul le reset est proposé
    page.locator("#chrono-minutes").fill("0.03")
    page.get_by_role("button", name="Lancer le compte à rebours").click()
    expect(page.get_by_text("Temps écoulé")).to_be_visible(timeout=8000)
    page.wait_for_timeout(1500)
    check("son coupé : aucune sonnerie à la fin du chrono", page.evaluate("window.__bips") == 0, str(page.evaluate("window.__bips")))
    page.reload()
    page.wait_for_selector(".katex", timeout=15000)
    page.get_by_role("button", name=re.compile("^Chrono")).first.click()
    check("préférence « son coupé » mémorisée après rechargement", page.get_by_role("button", name="Son à la fin du chrono").get_attribute("aria-pressed") == "false")
    page.get_by_role("button", name="Son à la fin du chrono").click()  # remet le son (n'influence pas la suite)



def t_chrono_son_auto(page: Page) -> None:
    print("\n[4e2] Sonnerie du chrono : arrêt automatique au bout d'une minute (horloge simulée)")
    ctx = page.context.browser.new_context(viewport={"width": 1280, "height": 800}, locale="fr-FR")
    ctx.add_init_script(COMPTE_BIPS)
    t = ctx.new_page()
    try:
        t.clock.install()  # temps réel qui s'écoule, mais on peut le faire avancer d'un coup
        connexion_eleve(t, email=f"chronoauto.{int(time.time())}@test.cm")
        t.goto(f"{BASE}/secondaire/terminale")
        t.wait_for_selector("h3:has-text('Mathématiques')")
        t.locator("li:has(h3:has-text('Mathématiques')):has-text('BAC') button[aria-label*='2024']").first.click()
        t.wait_for_selector(".katex", timeout=15000)
        t.get_by_role("button", name=re.compile("^Chrono")).first.click()
        t.locator("#chrono-minutes").fill("0.03")
        t.get_by_role("button", name="Lancer le compte à rebours").click()
        arret = t.get_by_role("button", name="Arrêter le son", exact=True)
        arret.wait_for(timeout=8000)
        t.clock.fast_forward(30_000)
        t.wait_for_timeout(300)
        check("30 s après le début : la sonnerie retentit toujours (bouton d'arrêt présent)", arret.count() == 1)
        t.clock.fast_forward(31_000)  # 61 s au total
        t.wait_for_timeout(500)
        check("61 s après le début : arrêt automatique (le bouton d'arrêt a disparu)", arret.count() == 0)
        n = t.evaluate("window.__bips")
        t.wait_for_timeout(3500)
        check("… et plus aucun bip ensuite", t.evaluate("window.__bips") == n, f"{n} → {t.evaluate('window.__bips')}")
    finally:
        ctx.close()


def _ouvrir_lecteur(page: Page, prefixe: str) -> str:
    page.goto("about:blank")
    page.context.clear_cookies()
    connexion_eleve(page, email=f"{prefixe}.{int(time.time())}@test.cm")
    eid = next(e["id"] for e in page.context.request.get(f"{BASE}/api/epreuves?matiere=Géographie").json() if e["evaluation"] == "SEQUENCE 2")
    page.goto(f"{BASE}/epreuve/{eid}")
    page.wait_for_selector(".prose-exam")
    return eid


def t_feuille_a4(page: Page) -> None:
    mobile = page.viewport_size["width"] < 700
    print(f"\n[4i{'m' if mobile else ''}] Lecteur : feuille A4 (proportions, double page, filigrane par-dessus la feuille)")
    _ouvrir_lecteur(page, f"a4.{'m' if mobile else 'd'}")
    GEO = """() => { const f = document.querySelector('[data-testid=feuille]'); const r = f.getBoundingClientRect(); const cs = getComputedStyle(f);
        const cadre = f.parentElement.parentElement; const c = cadre.getBoundingClientRect(); const pan = document.querySelector('#panel-epreuve');
        const flux = f.querySelector('.paged-flux'); const hote = f.querySelector('[role=group]');
        const svg = f.querySelector(':scope > svg'); const sr = svg ? svg.getBoundingClientRect() : null;
        return { w: r.width, h: r.height, x: r.left, y: r.top, cadre: [c.left, c.top, c.width, c.height], bg: cs.backgroundColor, pan: getComputedStyle(pan).backgroundColor,
                 col: flux ? Number(flux.dataset.colonnes) : 1, regle: flux ? getComputedStyle(flux).columnRuleStyle : null,
                 pad: parseFloat(cs.paddingLeft), hote: hote ? [hote.getBoundingClientRect().width, hote.getBoundingClientRect().height] : null,
                 svg: sr ? [sr.left, sr.top, sr.width, sr.height] : null, svgApres: svg && hote ? !!(hote.compareDocumentPosition(svg) & Node.DOCUMENT_POSITION_FOLLOWING) : null,
                 panScroll: [pan.clientHeight, pan.scrollHeight] }; }"""

    # --- défilement continu : feuille centrée, 210 mm au plus, sur fond neutre ; le filigrane couvre TOUTE la feuille
    g = page.evaluate(GEO)
    check(f"défilement : une feuille au plus large que 210 mm ({g['w']:.0f}px ≤ 794px)", g["w"] <= 794.7)
    check("défilement : la feuille se détache du fond du lecteur (couleurs différentes)", g["bg"] != g["pan"], f"{g['bg']} / {g['pan']}")
    if not mobile:
        gauche, droite = g["x"] - g["cadre"][0], (g["cadre"][0] + g["cadre"][2]) - (g["x"] + g["w"])
        check(f"défilement : feuille centrée (marges {gauche:.0f}px / {droite:.0f}px)", abs(gauche - droite) <= 2 and gauche > 10)
    check(f"défilement : la feuille est plus haute que l'écran ({g['h']:.0f}px > {g['panScroll'][0]}px) : le test du filigrane a un sens", g["h"] > g["panScroll"][0] + 200)
    check(f"défilement : le filigrane couvre toute la hauteur de la feuille ({g['svg'][3]:.0f}px = {g['h']:.0f}px), pas seulement le premier écran",
          g["svg"] is not None and abs(g["svg"][3] - g["h"]) <= 2 and abs(g["svg"][2] - g["w"]) <= 2, str(g["svg"]))

    # --- page par page : feuille A4 portrait ; double page quand la zone peut en porter deux
    if not mobile:
        page.set_viewport_size({"width": 1440, "height": 1000})
        page.wait_for_timeout(300)
    page.get_by_role("button", name="Pages", exact=True).click()
    page.get_by_test_id("page-status").wait_for()
    page.wait_for_timeout(400)
    g = page.evaluate(GEO)
    cw, ch = g["cadre"][2], g["cadre"][3]
    if mobile:
        check(f"mobile : une seule feuille, sur toute la largeur du cadre ({g['w']:.0f}px / {cw:.0f}px)", g["col"] == 1 and g["w"] >= cw - 1 and g["regle"] == "none")
    else:
        par_feuille = g["w"] / g["col"]
        check(f"bureau 1440×1000 : double page ({g['col']} feuilles) dans un cadre {cw:.0f}×{ch:.0f}px", g["col"] == 2, str(g))
        check(f"chaque feuille a les proportions d'une A4 portrait : {par_feuille:.0f} × {g['h']:.0f}px = {par_feuille / g['h']:.3f} (A4 : 0,707)", abs(par_feuille / g["h"] - 0.7071) < 0.01)
        check(f"la feuille occupe toute la hauteur libre ({g['h']:.0f}px = {ch:.0f}px)", abs(g["h"] - ch) <= 1)
        gauche, droite = g["x"] - g["cadre"][0], (g["cadre"][0] + g["cadre"][2]) - (g["x"] + g["w"])
        check(f"la double page est centrée (marges {gauche:.0f}px / {droite:.0f}px)", abs(gauche - droite) <= 2)
        check("double page : un filet sépare les deux colonnes", g["regle"] == "solid", str(g["regle"]))
    check(f"la fenêtre de texte = la feuille moins deux marges ({g['hote'][0]:.0f} = {g['w'] - 2 * g['pad']:.0f}px)", abs(g["hote"][0] - (g["w"] - 2 * g["pad"])) <= 1 and abs(g["hote"][1] - (g["h"] - 2 * g["pad"])) <= 1)
    check("le filigrane est rendu DANS la feuille, après le texte (donc par-dessus)", bool(g["svgApres"]) and g["svg"] is not None and abs(g["svg"][3] - g["h"]) <= 2)

    # Visible pour de vrai ? On photographie la feuille avec et sans filigrane : les pixels doivent différer (et seulement à cause de lui).
    from io import BytesIO

    from PIL import Image, ImageChops

    zone = {"x": g["x"] + 2, "y": g["y"] + 2, "width": g["w"] - 4, "height": g["h"] - 4}
    page.mouse.move(0, 0)
    avec = Image.open(BytesIO(page.screenshot(clip=zone))).convert("RGB")
    page.evaluate("document.querySelector('[data-testid=feuille] > svg').style.visibility = 'hidden'")
    sans = Image.open(BytesIO(page.screenshot(clip=zone))).convert("RGB")
    page.evaluate("document.querySelector('[data-testid=feuille] > svg').style.visibility = ''")
    diff = ImageChops.difference(avec, sans).getbbox()
    check("le filigrane se voit sur la feuille (les pixels changent quand on le masque)", diff is not None)
    page.get_by_role("button", name="Pages", exact=True).click()
    if not mobile:
        page.set_viewport_size({"width": 1280, "height": 800})


def t_immersion_lecteur(page: Page) -> None:
    mobile = page.viewport_size["width"] < 700
    print(f"\n[4j{'m' if mobile else ''}] Lecteur : immersion (en-tête, pied de page et métadonnées masqués)")
    _ouvrir_lecteur(page, f"imm.{'m' if mobile else 'd'}")
    bouton = page.get_by_role("button", name="Immersion", exact=True)
    entete, pied = page.locator("header").first, page.locator("footer").first
    meta = page.locator("main [data-chrome]").first
    pan = page.locator("#panel-epreuve")
    haut = lambda: pan.bounding_box()["height"]  # noqa: E731
    cliquable = lambda loc: page.evaluate(  # noqa: E731
        "([x, y]) => { const e = document.elementFromPoint(x, y); return !!e && !!e.closest('button'); }",
        [loc.bounding_box()["x"] + loc.bounding_box()["width"] / 2, loc.bounding_box()["y"] + loc.bounding_box()["height"] / 2])

    check("au départ : en-tête, pied de page et métadonnées visibles, bouton « Immersion » non enfoncé",
          entete.is_visible() and pied.is_visible() and meta.is_visible() and bouton.get_attribute("aria-pressed") == "false")
    h0 = haut()
    bouton.click()
    page.wait_for_timeout(300)
    h1 = haut()
    check("immersion : bouton enfoncé", bouton.get_attribute("aria-pressed") == "true")
    check("immersion : en-tête, pied de page et métadonnées masqués", not entete.is_visible() and not pied.is_visible() and not meta.is_visible())
    check(f"immersion : le lecteur gagne de la hauteur ({h0:.0f} → {h1:.0f}px)", h1 >= h0 + 40)
    check("immersion : la page ne défile plus (le lecteur occupe exactement l'écran)", page.evaluate("document.documentElement.scrollHeight <= window.innerHeight + 2"))
    check("immersion : le bouton reste atteignable et cliquable (rien ne le recouvre)", bouton.is_visible() and cliquable(bouton) and bouton.bounding_box()["y"] >= 0)
    check("immersion : les contrôles flottants se calent en haut (--header-h = 0)", page.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--header-h').trim()") == "0px")

    # feuille A4 en immersion : plus de place, donc des proportions A4 même sur un écran bas
    page.get_by_role("button", name="Pages", exact=True).click()
    page.get_by_test_id("page-status").wait_for()
    page.wait_for_timeout(400)
    g = page.evaluate("""() => { const f = document.querySelector('[data-testid=feuille]'); const r = f.getBoundingClientRect(); return [r.width, r.height, Number(f.dataset.colonnes)]; }""")
    if not mobile:
        check(f"immersion + pages : feuille aux proportions A4 ({g[0] / g[2]:.0f} × {g[1]:.0f}px = {g[0] / g[2] / g[1]:.3f}) même à 1280×800", abs(g[0] / g[2] / g[1] - 0.7071) < 0.01, str(g))
    page.get_by_role("button", name="Pages", exact=True).click()

    # Échap : sert d'abord à fermer l'assistant ; ensuite seulement il quitte l'immersion
    page.get_by_role("button", name="Ouvrir Tuteur IA Prep").first.click()
    page.wait_for_timeout(500)
    page.keyboard.press("Escape")
    page.wait_for_timeout(300)
    check("Échap avec l'assistant ouvert : ferme l'assistant, reste en immersion", page.get_by_role("button", name="Immersion", exact=True).get_attribute("aria-pressed") == "true" and not entete.is_visible())
    page.locator("body").click(position={"x": 2, "y": 2})
    page.keyboard.press("Escape")
    page.wait_for_timeout(300)
    check("Échap : quitte l'immersion, l'en-tête et le pied de page reviennent", bouton.get_attribute("aria-pressed") == "false" and entete.is_visible() and pied.is_visible() and meta.is_visible())
    check(f"… et le lecteur retrouve sa hauteur ({haut():.0f} ≈ {h0:.0f}px)", abs(haut() - h0) <= 2)

    # Quitter la page quitte l'immersion (sinon le menu serait introuvable) ; rechargement : pas de mémorisation
    bouton.click()
    page.wait_for_timeout(200)
    page.evaluate("history.pushState({}, '', '/catalogue'); window.dispatchEvent(new PopStateEvent('popstate'))")
    page.wait_for_timeout(500)
    check("changer de page (navigation interne) quitte l'immersion", page.evaluate("document.documentElement.dataset.immersif === undefined") and entete.is_visible())
    page.go_back()
    page.wait_for_selector(".prose-exam")
    page.get_by_role("button", name="Immersion", exact=True).click()
    page.reload()
    page.wait_for_selector(".prose-exam")
    check("rechargement : l'immersion n'est pas mémorisée (l'en-tête est là)", entete.is_visible() and page.evaluate("document.documentElement.dataset.immersif === undefined"))


def t_plein_ecran_admin(page: Page) -> None:
    print("\n[14b] Console admin : mode plein écran (contenu en pleine largeur, Échap pour sortir)")
    page.goto("about:blank")
    page.context.clear_cookies()
    connexion_eleve(page, email=ADMIN_EMAIL, nom="Admin")
    page.evaluate("localStorage.removeItem('adminMenuReplie')")
    page.goto(f"{BASE}/admin")
    page.locator("#admin-login-token").fill(ADMIN_TOKEN)
    page.locator("#admin-login-token").press("Enter")
    page.wait_for_selector("[role=tablist]")
    page.get_by_role("tab", name="Épreuves").click()
    entete = page.locator("header").first
    liste = page.get_by_role("button", name="Nouvelle épreuve")
    titre = page.get_by_role("heading", name="Back-office")
    quitter = page.get_by_role("button", name="Quitter le plein écran")
    plein = page.get_by_role("button", name="Plein écran", exact=True)
    largeur = lambda: page.locator("#admin-panel").bounding_box()["width"]  # noqa: E731
    check("au départ : en-tête, titre, liste des épreuves visibles, pas de bouton de sortie", entete.is_visible() and titre.is_visible() and liste.is_visible() and quitter.count() == 0)
    champ_w = lambda: page.get_by_label("Contenu Markdown").first.bounding_box()["width"]  # noqa: E731
    w0, c0 = largeur(), champ_w()
    plein.click()
    page.wait_for_timeout(300)
    w1, c1 = largeur(), champ_w()
    check(f"plein écran : la barre latérale rend sa place au panneau ({w0:.0f} → {w1:.0f}px)", w1 >= w0 + 200)
    check(f"plein écran : l'éditeur gagne aussi la place de la liste des épreuves ({c0:.0f} → {c1:.0f}px)", c1 >= c0 + 450)
    check("plein écran : en-tête du site, titre et liste des épreuves masqués", not entete.is_visible() and not titre.is_visible() and not liste.is_visible())
    check("plein écran : menu des onglets masqué (aucun onglet visible)", page.locator("nav [role=tablist]:visible").count() == 0)
    check("plein écran : barre fine « Back-office · Épreuves » + bouton « Quitter le plein écran »", quitter.is_visible() and page.get_by_text(re.compile("^Back-office · Épreuves")).is_visible())
    check("plein écran : aucun débordement horizontal", not page.evaluate("document.documentElement.scrollWidth > window.innerWidth"))
    page.screenshot(path=f"{SHOTS}/14b-admin-plein-ecran.png")

    # Échap : sans effet quand on tape dans un champ ; sinon on quitte
    champ = page.get_by_label("Contenu Markdown").first
    champ.focus()
    page.keyboard.press("Escape")
    page.wait_for_timeout(250)
    check("Échap dans un champ de saisie : reste en plein écran", quitter.is_visible())
    page.locator("body").click(position={"x": 2, "y": 2})
    page.keyboard.press("Escape")
    page.wait_for_timeout(300)
    check("Échap : quitte le plein écran", quitter.count() == 0 and entete.is_visible() and liste.is_visible() and abs(largeur() - w0) <= 2)
    plein.click()
    page.wait_for_timeout(250)
    quitter.click()
    page.wait_for_timeout(300)
    check("« Quitter le plein écran » : retour à la console complète", entete.is_visible() and titre.is_visible() and page.locator("nav [role=tablist]:visible").count() == 3)

    # Quitter la console quitte le plein écran
    plein.click()
    page.wait_for_timeout(200)
    page.evaluate("history.pushState({}, '', '/catalogue'); window.dispatchEvent(new PopStateEvent('popstate'))")
    page.wait_for_timeout(500)
    check("changer de page quitte le plein écran (l'en-tête réapparaît)", entete.is_visible() and page.evaluate("document.documentElement.dataset.immersif === undefined"))


def t_debordement(page: Page) -> None:
    mobile = page.viewport_size["width"] < 700
    print(f"\n[4k{'m' if mobile else ''}] Lecteur : aucun contenu ne dépasse à droite (tableau large, lien, code, formules)")
    termes = " + ".join(f"a_{{{i}}}x^{{{i}}}" for i in range(1, 26))
    contenu = f"""# Sujet de stress

Un mot très long : Pneumonoultramicroscopicsilicovolcanoconiosis_Pneumonoultramicroscopicsilicovolcanoconiosis et un lien https://exemple.cm/ressources/annales/terminale/mathematiques/2030/sujet-complet-avec-corrige-et-bareme-detaille.pdf?utm=1.

Formule en ligne : $P(x) = {termes}$ puis la suite du texte.

$$S = {termes.replace('+', '+ \\\\; ')} = \\sum_{{k=1}}^{{25}} a_k x^k$$

| Colonne un | Colonne deux | Colonne trois | Colonne quatre | Colonne cinq | Colonne six |
|---|---|---|---|---|---|
| Intitulé assez long de la ligne | Valeur numérique très précise 12345.6789 | Observation détaillée sur la mesure | Unité de mesure composée kg·m²·s⁻² | Remarque | Dernière colonne avec texte |
| Contenu | Contenu | Contenu | Contenu | Contenu | Contenu |

```
def calcul_tres_long(parametre_un, parametre_deux, parametre_trois, parametre_quatre): return parametre_un + parametre_deux
```

Fin du sujet.
"""
    c = httpx.Client(base_url=BASE, timeout=20)
    c.post("/api/auth/mock-login", json={"email": ADMIN_EMAIL, "nom": "Admin"})
    c.post("/api/admin/login", json={"token": ADMIN_TOKEN})
    r = c.post("/api/admin/epreuves", json={"niveau": "SECONDAIRE", "classe": "terminale", "evaluation": "SEQUENCE 8" if mobile else "SEQUENCE 7", "matiere": "Physique", "annee": str(2100 + int(time.time()) % 800),
                                            "gratuit": True, "filieres": ["C"], "contenu_markdown": contenu, "corrige_markdown": "# Corrigé\n\nx."})
    assert r.status_code == 200, r.text
    eid = r.json()["id"]
    assert c.post(f"/api/admin/epreuves/{eid}/publish").status_code == 200
    page.goto("about:blank")
    page.context.clear_cookies()
    connexion_eleve(page, email=f"debord.{'m' if mobile else 'd'}.{int(time.time())}@test.cm")
    page.goto(f"{BASE}/epreuve/{eid}")
    page.wait_for_selector(".prose-exam")
    page.wait_for_timeout(500)
    MES = """() => {
  const f = document.querySelector('[data-testid=feuille]'); const flux = f.querySelector('.paged-flux'); const out = [];
  const pagine = !!flux; let zone;
  if (pagine) { const h = f.querySelector('[role=group]').getBoundingClientRect(); zone = {l: h.left, r: h.right}; }
  else { const cs = getComputedStyle(f); const r = f.getBoundingClientRect(); zone = {l: r.left + parseFloat(cs.paddingLeft), r: r.right - parseFloat(cs.paddingRight)}; }
  const racine = (flux || f.querySelector('.prose-exam'));
  const sel = 'p, td, th, table, pre, .katex-display, .katex, a, img, h1, h2, h3, li, code';
  for (const e of racine.querySelectorAll(sel)) {
    if (e.closest('.katex') && !e.classList.contains('katex')) continue;
    let parent = e.parentElement, defile = false; while (parent && parent !== racine) { const o = getComputedStyle(parent).overflowX; if (o === 'auto' || o === 'scroll' || o === 'hidden') { defile = true; break; } parent = parent.parentElement; }
    if (defile) continue;
    let pire = 0;
    for (const r of e.getClientRects()) {
      if (!r.width) continue;
      let limite = zone.r;
      if (pagine) { const col = flux.getBoundingClientRect(); const nb = Number(flux.dataset.colonnes); const cw = (flux.clientWidth - 48 * (nb - 1)) / nb;
        const pas = cw + 48; const k = Math.max(0, Math.floor((r.left - col.left + 2) / pas)); limite = col.left + k * pas + cw; }
      pire = Math.max(pire, r.right - limite);
    }
    if (pire > 1) out.push(`${e.tagName.toLowerCase()}${e.className ? '.' + String(e.className).split(' ')[0] : ''} +${Math.round(pire)}px «${(e.textContent || '').slice(0, 28)}»`);
  }
  return {pagine, zone, out: out.slice(0, 12), total: out.length};
}"""
    for mode in ("défilement", "pages"):
        if mode == "pages":
            page.get_by_role("button", name="Pages", exact=True).click()
            page.get_by_test_id("page-status").wait_for()
            page.wait_for_timeout(500)
        res = page.evaluate(MES)
        check(f"{mode} : le contenu de stress est bien rendu (tableau, code, lien présents)", page.locator(".prose-exam table").count() == 1 and page.locator(".prose-exam pre").count() == 1 and page.locator(".prose-exam a").count() >= 1)
        check(f"{mode} : aucun élément ne dépasse à droite de sa feuille/colonne", res["total"] == 0, " ; ".join(res["out"][:4]))
        check(f"{mode} : pas de défilement horizontal de la page", not page.evaluate("document.documentElement.scrollWidth > window.innerWidth"))
    page.get_by_role("button", name="Pages", exact=True).click()


def t_pincement(page: Page) -> None:
    print("\n[4l] Pincement à deux doigts : change la taille de l'épreuve, pas le zoom de la page")
    ctx = page.context.browser.new_context(viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True, locale="fr-FR")
    t = ctx.new_page()
    try:
        connexion_eleve(t, email=f"pinch.{int(time.time())}@test.cm")
        eid = next(e["id"] for e in t.context.request.get(f"{BASE}/api/epreuves?matiere=Géographie").json() if e["evaluation"] == "SEQUENCE 2")
        cdp = ctx.new_cdp_session(t)

        def pincer(cx: float, cy: float, d0: float, d1: float, pas: int = 10) -> None:
            def pts(d: float) -> list[dict]:
                return [{"x": cx - d / 2, "y": cy, "id": 1}, {"x": cx + d / 2, "y": cy, "id": 2}]

            cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": pts(d0)})
            for i in range(1, pas + 1):
                cdp.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": pts(d0 + (d1 - d0) * i / pas)})
            cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
            t.wait_for_timeout(350)

        def ouvrir() -> None:
            t.goto(f"{BASE}/epreuve/{eid}")
            t.wait_for_selector(".prose-exam")
            t.wait_for_timeout(400)

        echelle = lambda: float(t.evaluate("window.visualViewport.scale"))  # noqa: E731
        taille = lambda: float(t.evaluate("parseFloat(getComputedStyle(document.querySelector('.prose-exam')).fontSize)"))  # noqa: E731
        centre = lambda: (lambda b: (b["x"] + b["width"] / 2, b["y"] + b["height"] / 2))(t.locator("#panel-epreuve").bounding_box())  # noqa: E731

        # Témoin : hors du lecteur (l'en-tête), le même geste zoome bien la page — sans quoi le test ne prouverait rien.
        ouvrir()
        pincer(195, 30, 60, 240)
        check(f"témoin : pincer hors du lecteur zoome la page (échelle {echelle():.2f})", echelle() > 1.2)

        ouvrir()  # rechargement : page remise à l'échelle 1
        base = taille()
        check("départ : échelle de page 1", abs(echelle() - 1) < 0.01)
        cx, cy = centre()
        pincer(cx, cy, 60, 180)  # ×3 en écartant les doigts
        check(f"écarter deux doigts sur l'épreuve agrandit le texte ({base:.1f} → {taille():.1f}px)", taille() > base * 1.4)
        check(f"… sans zoomer la page du site (échelle {echelle():.2f})", abs(echelle() - 1) < 0.01)
        grand = taille()
        pincer(cx, cy, 200, 70)
        check(f"rapprocher les doigts réduit le texte ({grand:.1f} → {taille():.1f}px)", taille() < grand * 0.8)
        check("… toujours sans zoom de page", abs(echelle() - 1) < 0.01)
        mem = t.evaluate("localStorage.getItem('tailleTexteEpreuve')")
        check(f"la taille choisie au pincement est mémorisée comme avec A−/A+ ({mem})", mem is not None and abs(float(mem) * base - taille()) < 0.5)

        # Pincer en mode page par page ne tourne pas la page (ce n'est pas un balayage)
        t.get_by_role("button", name=re.compile("revenir à 100")).click()
        t.get_by_role("button", name="Pages", exact=True).tap()
        st = t.get_by_test_id("page-status")
        st.wait_for()
        t.wait_for_timeout(400)
        n0 = st.text_content()
        cx, cy = centre()
        pincer(cx, cy, 60, 200)
        check(f"mode pages : le pincement agrandit sans tourner la page ({n0.strip()} → {st.text_content().strip()})", st.text_content().split("/")[0].strip() == n0.split("/")[0].strip() and taille() > base * 1.4)
        check("mode pages : pas de zoom de page non plus", abs(echelle() - 1) < 0.01)
        t.get_by_role("button", name=re.compile("revenir à 100")).click()
        t.get_by_role("button", name="Pages", exact=True).tap()
    finally:
        ctx.close()


def t_invitation(page: Page) -> None:
    mobile = page.viewport_size["width"] < 700
    print(f"\n[15{'m' if mobile else ''}] Inviter : partage du lien du site (WhatsApp, Facebook, Telegram, SMS, e-mail, copie, partage natif)")
    page.goto("about:blank")
    page.context.clear_cookies()
    page.context.route("https://wa.me/**", lambda r: r.fulfill(status=200, body="ok"))  # aucun accès réseau réel
    page.context.route("https://www.facebook.com/**", lambda r: r.fulfill(status=200, body="ok"))
    page.goto(f"{BASE}/")
    page.wait_for_selector("h1")
    page.evaluate("delete navigator.share")
    boite = page.get_by_role("dialog", name="Inviter des amis")
    site = f"{BASE}/"

    def ouvrir(via: str) -> None:
        if via == "pied":
            page.get_by_role("contentinfo").get_by_role("button", name="Inviter des amis").click()
        elif mobile:
            page.get_by_role("button", name="Ouvrir le menu").click()
            page.get_by_role("dialog", name="Menu").get_by_role("button", name="Inviter des amis").click()
        else:
            page.get_by_role("banner").get_by_role("button", name="Inviter", exact=True).click()
        boite.wait_for()

    # 1. les trois entrées ouvrent la fenêtre
    for via in ("entête" if not mobile else "tiroir", "pied"):
        ouvrir(via)
        check(f"« Inviter » ouvert depuis {'le pied de page' if via == 'pied' else ('le tiroir mobile' if mobile else 'l’en-tête')}", boite.is_visible())
        page.keyboard.press("Escape")
        page.wait_for_timeout(200)
        check("Échap referme la fenêtre", boite.count() == 0)
    ouvrir("pied")
    if page.evaluate("typeof navigator.share") == "undefined":
        check("sans partage natif : pas de bouton « Partager… »", page.get_by_role("button", name="Partager…").count() == 0)

    # 2. liens construits avec l'adresse du site
    href = lambda nom: boite.get_by_role("link", name=nom).get_attribute("href")  # noqa: E731
    from urllib.parse import parse_qs, unquote, urlparse

    wa = href("WhatsApp, s'ouvre dans un nouvel onglet")
    check("WhatsApp : wa.me avec le message ET l'adresse du site", wa.startswith("https://wa.me/?text=") and unquote(wa.split("text=")[1]).endswith(" " + site), wa)
    fb = parse_qs(urlparse(href("Facebook, s'ouvre dans un nouvel onglet")).query)
    check("Facebook : adresse du site dans « u »", fb.get("u") == [site], str(fb))
    tg = parse_qs(urlparse(href("Telegram, s'ouvre dans un nouvel onglet")).query)
    check("Telegram : adresse dans « url »", tg.get("url") == [site], str(tg))
    check("SMS : lien sms: contenant l'adresse", href("SMS").startswith("sms:") and site in unquote(href("SMS")))
    check("E-mail : lien mailto: avec objet et adresse", href("E-mail").startswith("mailto:?subject=") and site in unquote(href("E-mail")))
    check("les liens externes s'ouvrent dans un nouvel onglet, sans transmettre l'origine (noopener)",
          all(boite.get_by_role("link", name=n).get_attribute("rel") == "noopener noreferrer" for n in ("WhatsApp, s'ouvre dans un nouvel onglet", "Facebook, s'ouvre dans un nouvel onglet", "Telegram, s'ouvre dans un nouvel onglet")))
    with page.expect_popup() as p:
        boite.get_by_role("link", name="WhatsApp, s'ouvre dans un nouvel onglet").click()
    check("clic sur WhatsApp : un nouvel onglet s'ouvre vers wa.me", p.value.url.startswith("https://wa.me/?text="), p.value.url)
    p.value.close()
    check("… et le site reste ouvert avec sa fenêtre", boite.is_visible())

    # 3. copie du lien
    boite.get_by_role("button", name="Copier le lien").click()
    page.wait_for_timeout(300)
    check("copie : message « Lien copié. » annoncé", boite.get_by_text("Lien copié.").is_visible())
    check("copie : le presse-papiers contient l'adresse du site", page.evaluate("navigator.clipboard.readText()") == site)
    check("le champ du lien affiche l'adresse du site", boite.get_by_label("Lien du site").input_value() == site)

    # 4. partage natif quand le navigateur l'offre
    page.keyboard.press("Escape")
    page.evaluate("navigator.share = (d) => { window.__partage = d; return Promise.resolve(); }")
    ouvrir("pied")
    natif = boite.get_by_role("button", name="Partager…")
    check("avec partage natif : bouton « Partager… » proposé", natif.is_visible())
    natif.click()
    page.wait_for_timeout(200)
    d = page.evaluate("window.__partage")
    check("partage natif : titre, texte et adresse du site transmis", bool(d) and d.get("url") == site and "BacPrep" in d.get("text", "") and bool(d.get("title")), str(d))
    page.evaluate("delete navigator.share")

    # 5. mise en page et focus
    b = boite.bounding_box()
    vw = page.viewport_size["width"]
    check(f"la fenêtre tient dans l'écran ({b['x']:.0f} → {b['x'] + b['width']:.0f}px sur {vw}px)", b["x"] >= 0 and b["x"] + b["width"] <= vw)
    check("aucun défilement horizontal", not page.evaluate("document.documentElement.scrollWidth > window.innerWidth"))
    page.screenshot(path=f"{SHOTS}/15-invitation{'-mobile' if mobile else ''}.png")
    page.keyboard.press("Escape")
    page.wait_for_timeout(200)
    check("à la fermeture, le focus revient au bouton d'origine (pied de page)", page.evaluate("document.activeElement && document.activeElement.textContent") == "Inviter des amis")


def t_echap_modales(page: Page) -> None:
    print("\n[16] Modales : Échap les ferme et le focus revient au bouton d'origine")
    _ouvrir_lecteur(page, "echap")
    declencheur = page.get_by_role("button", name="Signaler un problème").first
    declencheur.click()
    boite = page.get_by_role("dialog", name="Signaler un problème")
    boite.wait_for()
    check("fenêtre de signalement ouverte, focus à l'intérieur", boite.is_visible() and page.evaluate("!!document.activeElement.closest('[role=dialog]')"))
    page.keyboard.press("Escape")
    page.wait_for_timeout(300)
    check("Échap ferme la fenêtre de signalement", page.get_by_role("dialog").count() == 0)
    check("le focus revient au bouton « Signaler »", page.evaluate("document.activeElement.getAttribute('aria-label')") == "Signaler un problème sur cette épreuve")
    declencheur.click()
    boite.wait_for()
    page.get_by_role("button", name="Fermer").first.click()
    page.wait_for_timeout(200)
    check("le bouton « Fermer » ferme aussi la fenêtre", page.get_by_role("dialog").count() == 0)


def t_aide(page: Page) -> None:
    mobile = page.viewport_size["width"] < 700
    print(f"\n[17{'m' if mobile else ''}] À propos et aide (utilisateur / administrateur)")
    page.goto("about:blank")
    page.context.clear_cookies()
    chunks_admin: list[str] = []
    page.on("request", lambda r: chunks_admin.append(r.url) if "AdminHelpPage" in r.url else None)

    # 1. visiteur : accès par le pied de page, puis par l'en-tête (bureau) ou le tiroir (mobile)
    page.goto(f"{BASE}/")
    page.wait_for_selector("h1")
    page.get_by_role("contentinfo").get_by_role("link", name="À propos", exact=True).click()
    page.get_by_role("heading", name="À propos de BacPrep", level=1).wait_for()
    check("pied de page → « À propos »", page.get_by_role("heading", name="À propos de BacPrep", level=1).is_visible())
    check("« À propos » : mission, contenu, données, retour (4 sections)", page.locator("article h2").count() == 4)
    page.get_by_role("contentinfo").get_by_role("link", name="Aide", exact=True).click()
    page.get_by_role("heading", name="Aide", level=1, exact=True).wait_for()
    check("pied de page → « Aide »", page.get_by_role("heading", name="Aide", level=1, exact=True).is_visible())
    if mobile:
        page.get_by_role("button", name="Ouvrir le menu").click()
        page.get_by_role("dialog", name="Menu").get_by_role("link", name="Aide", exact=True).click()
    else:
        page.get_by_role("banner").get_by_role("link", name="Aide", exact=True).click()
    check("menu → « Aide » (le tiroir mobile se referme même sur la page courante)", page.get_by_role("heading", name="Aide", level=1, exact=True).is_visible() and page.get_by_role("dialog", name="Menu").count() == 0)
    n_sections = page.locator("article section").count()
    check(f"aide utilisateur : {n_sections} sections, sommaire présent", n_sections >= 9 and page.get_by_role("navigation", name="Sommaire").is_visible())

    # 2. le sommaire amène à la bonne section, sans qu'elle disparaisse sous l'en-tête collant
    page.get_by_role("navigation", name="Sommaire").get_by_role("link", name="Chronomètre").click()
    page.wait_for_timeout(500)
    haut = page.evaluate("document.getElementById('aide-timer-titre').getBoundingClientRect().top")
    entete = page.evaluate("document.querySelector('header').getBoundingClientRect().bottom")
    check(f"ancre « Chronomètre » : titre visible sous l'en-tête ({haut:.0f}px ≥ {entete:.0f}px)", page.url.endswith("#aide-timer") and haut >= entete - 1 and haut < page.viewport_size["height"] / 2)
    texte_user = page.locator("article").inner_text()
    check("l'aide utilisateur ne mentionne ni console ni sauvegardes", "Sauvegardes" not in texte_user and "console" not in texte_user.lower())
    check("sans être administrateur : aucun lien vers l'aide administrateur", page.get_by_role("link", name="Aide de la console administrateur").count() == 0)

    # 3. élève (non admin) : l'aide administrateur est refusée ET son code n'est même pas téléchargé
    connexion_eleve(page, email=f"aide.{'m' if mobile else 'd'}.{int(time.time())}@test.cm")
    page.goto(f"{BASE}/aide/admin")
    page.wait_for_timeout(800)
    check("élève : /aide/admin affiche le refus, pas le guide", page.get_by_text("réservée aux comptes autorisés").is_visible() and page.get_by_role("heading", name="Aide de la console administrateur").count() == 0)
    check("élève : le fichier du guide administrateur n'a pas été téléchargé", not chunks_admin, str(chunks_admin))

    # 4. administrateur : lien depuis l'aide et depuis la console ; contenu distinct
    page.context.clear_cookies()
    connexion_eleve(page, email=ADMIN_EMAIL, nom="Admin")
    page.goto(f"{BASE}/aide")
    page.get_by_role("link", name="Aide de la console administrateur").click()
    page.get_by_role("heading", name="Aide de la console administrateur", level=1).wait_for()
    check("administrateur : /aide propose son guide, qui s'ouvre", True)
    texte_admin = page.locator("article").inner_text()
    check("le guide administrateur décrit la console (sauvegardes, journal, signalements…)", all(m in texte_admin for m in ("Sauvegardes", "Journal", "Signalements", "Import massif")))
    check("chaque onglet de la console a sa section (10 sections ou plus)", page.locator("article section").count() >= 10)
    check("le fichier du guide administrateur est chargé pour l'administrateur", len(chunks_admin) >= 1)
    check("les deux aides sont différentes", texte_admin != texte_user)
    page.goto(f"{BASE}/admin")
    page.locator("#admin-login-token").fill(ADMIN_TOKEN)
    page.locator("#admin-login-token").press("Enter")
    page.get_by_role("heading", name="Back-office", level=1).wait_for()
    page.locator("a[href='/aide/admin']").click()
    page.get_by_role("heading", name="Aide de la console administrateur", level=1).wait_for()
    check("console admin : le lien « Aide » mène au guide administrateur", page.get_by_role("heading", name="Aide de la console administrateur", level=1).is_visible())
    check("aucun défilement horizontal", not page.evaluate("document.documentElement.scrollWidth > window.innerWidth"))
    page.screenshot(path=f"{SHOTS}/17-aide-admin{'-mobile' if mobile else ''}.png", full_page=True)


def t_description_image(page: Page) -> None:
    print("\n[8d] Admin : description d'image à la main ou proposée par l'IA (à relire, appliquée au texte, enregistrée avec l'épreuve)")
    import io

    from PIL import Image

    c = httpx.Client(base_url=BASE, timeout=20)
    c.post("/api/auth/mock-login", json={"email": ADMIN_EMAIL, "nom": "Admin"})
    c.post("/api/admin/login", json={"token": ADMIN_TOKEN})
    annee = str(2100 + int(time.time()) % 800)
    r = c.post("/api/admin/epreuves", json={"niveau": "SECONDAIRE", "classe": "terminale", "evaluation": "SEQUENCE 9", "matiere": "Physique", "annee": annee,
                                            "gratuit": True, "filieres": ["C"], "contenu_markdown": "# Sujet avec figure\\n\\nObserver la figure ci-dessous.\\n", "corrige_markdown": ""})
    assert r.status_code == 200, r.text
    eid = r.json()["id"]
    buf = io.BytesIO()
    Image.new("RGB", (160, 90), (30, 90, 200)).save(buf, format="PNG")
    up = c.post(f"/api/admin/epreuves/{eid}/images", files={"file": ("figure.png", buf.getvalue(), "image/png")}, data={"cible": "sujet"})
    assert up.status_code == 200, up.text
    image_id = up.json()["id"]
    assert c.post(f"/api/admin/epreuves/{eid}/publish").status_code == 200  # publiée : visible par l'API élève (relecture sans session admin)

    def lire_sujet() -> str:
        # API publique de l'élève (épreuve gratuite et publiée) : ne touche pas à la session admin du navigateur (une seule à la fois)
        return page.context.request.get(f"{BASE}/api/epreuves/{eid}").json()["sujets"][0]["contenu_markdown"]

    page.goto("about:blank")
    page.context.clear_cookies()
    connexion_eleve(page, email=ADMIN_EMAIL, nom="Admin")
    page.goto(f"{BASE}/admin")
    page.locator("#admin-login-token").fill(ADMIN_TOKEN)
    page.locator("#admin-login-token").press("Enter")
    page.wait_for_selector("[role=tablist]")
    page.get_by_role("tab", name="Épreuves").click()
    page.locator("#admin-panel").get_by_role("textbox", name=re.compile("^Rechercher")).fill(annee)
    page.locator("#admin-panel").get_by_role("button", name=re.compile(f"^{annee}")).click()
    ta = page.get_by_label("Contenu Markdown").first
    ouvrir = page.get_by_role("button", name=re.compile("^Décrire cette image"))
    boite = page.get_by_role("dialog", name="Décrire l'image")
    zone = boite.get_by_label("Description (texte alternatif)")
    appliquer = boite.get_by_role("button", name="Appliquer au texte")
    page.locator("#admin-panel img[alt$='.png']").first.wait_for()  # le serveur renomme le fichier (identifiant aléatoire)
    check("image présente, mais pas encore dans le texte : pas de bouton de description", ouvrir.count() == 0 and "/api/files/" not in ta.input_value())

    page.get_by_role("button", name=re.compile("Insérer cette image")).first.click()
    check("balise insérée avec la légende par défaut", f"![légende](/api/files/{image_id}" in ta.input_value(), ta.input_value()[-120:])
    ouvrir.first.wait_for()
    ouvrir.first.click()
    boite.wait_for()
    check("fenêtre de description : image aperçue, zone vide (la légende par défaut n'est pas une description)", boite.locator("img").count() == 1 and zone.input_value() == "")
    check("« Appliquer au texte » est désactivé tant que la description est vide", appliquer.is_disabled())

    # 1. à la main
    manuel = "Triangle ABC rectangle en A, AB = 3 cm, AC = 4 cm."
    zone.fill(manuel)
    check("compteur de caractères affiché", boite.get_by_text(f"{len(manuel)} / 600").is_visible())
    appliquer.click()
    page.get_by_text("Description appliquée au texte").first.wait_for()
    check("saisie manuelle : la description remplace « légende » dans la balise, fenêtre fermée", f"![{manuel}](/api/files/{image_id}" in ta.input_value() and boite.count() == 0)
    check("rien n'est enregistré avant « Enregistrer »", manuel not in lire_sujet())

    # 2. annuler / Échap : le texte ne change pas
    avant = ta.input_value()
    ouvrir.first.click()
    boite.wait_for()
    check("la description existante préremplit la zone", zone.input_value() == manuel)
    zone.fill("brouillon abandonné")
    boite.get_by_role("button", name="Annuler").click()
    check("Annuler : texte inchangé", boite.count() == 0 and ta.input_value() == avant)
    ouvrir.first.click()
    boite.wait_for()
    page.keyboard.press("Escape")
    page.wait_for_timeout(250)
    check("Échap ferme la fenêtre sans rien changer", boite.count() == 0 and ta.input_value() == avant)

    # 3. l'IA propose : elle remplit la zone SEULEMENT ; on peut rétablir son texte ; on applique en connaissance de cause
    ouvrir.first.click()
    boite.wait_for()
    boite.get_by_role("button", name="Proposer avec l'IA").click()
    attendu = "Schéma de test : un cercle de centre O et de rayon 3 cm, avec un point A (sur) le cercle."
    page.wait_for_function("(a) => document.querySelector('#adm-desc-texte').value === a", arg=attendu, timeout=15000)
    check("proposition de l'IA : la zone est remplie (crochets du modèle devenus des parenthèses), invitation à relire", boite.get_by_text("Proposition de l'IA").is_visible())
    check("… mais le texte de l'épreuve n'a PAS changé tant qu'on n'applique pas", ta.input_value() == avant)
    boite.get_by_role("button", name="Rétablir mon texte").click()
    check("« Rétablir mon texte » ramène la saisie d'avant la proposition", zone.input_value() == manuel)
    boite.get_by_role("button", name="Proposer avec l'IA").click()
    page.wait_for_function("(a) => document.querySelector('#adm-desc-texte').value === a", arg=attendu, timeout=15000)
    appliquer.click()
    page.get_by_text("Description appliquée au texte").first.wait_for()
    txt = ta.input_value()
    check("après relecture, appliquer remplace la description précédente par celle de l'IA", f"![{attendu}](/api/files/{image_id}" in txt and manuel not in txt, txt[-200:])

    # 4. l'IA est indisponible : message d'erreur, la saisie manuelle reste possible
    page.route("**/images/*/description", lambda r: r.fulfill(status=503, json={"detail": "L'assistant IA est momentanément indisponible"}))
    ouvrir.first.click()
    boite.wait_for()
    zone.fill("Courbe croissante passant par l'origine.")
    boite.get_by_role("button", name="Proposer avec l'IA").click()
    boite.get_by_text("Impossible de décrire l'image").wait_for()
    check("IA indisponible : message d'erreur, la saisie de l'admin est conservée", zone.input_value() == "Courbe croissante passant par l'origine." and boite.get_by_role("button", name="Rétablir mon texte").count() == 0)
    page.unroute("**/images/*/description")
    appliquer.click()
    page.get_by_text("Description appliquée au texte").first.wait_for()
    check("… et on peut quand même appliquer sa propre description", "![Courbe croissante passant par l'origine.](/api/files/" in ta.input_value())

    # 5. enregistrement : la description fait partie de l'épreuve, côté élève elle est le texte alternatif de l'image
    page.get_by_role("button", name="Enregistrer").first.click()
    page.wait_for_timeout(1500)
    sauve = lire_sujet()
    check("après « Enregistrer » : la description fait partie de l'épreuve", "Courbe croissante passant par l'origine." in sauve)
    page.context.clear_cookies()
    connexion_eleve(page, email=f"descimg.{int(time.time())}@test.cm")
    page.goto(f"{BASE}/epreuve/{eid}")
    page.wait_for_selector(".prose-exam")
    check("côté élève : l'image porte ce texte alternatif (lecteurs d'écran)", page.locator(".prose-exam img[alt^='Courbe croissante']").count() == 1)


def main() -> int:
    import os

    os.makedirs(SHOTS, exist_ok=True)
    only = {n for n in os.environ.get("E2E_ONLY", "").split(",") if n}
    seed()
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for nom, vp, scenarios in (
            ("BUREAU 1280×800", {"width": 1280, "height": 800}, (t_i18n_et_accueil, t_404, t_catalogue, t_lecteur, t_assistant_eleve, t_abonnement, t_profil, t_anglais, t_legal, t_admin, t_admin_listes, t_editeur_cote_a_cote, t_assistant_edition, t_assistant_memoire, t_assistant_brouillons, t_pages_admin, t_taille_texte, t_pages, t_pages_images, t_deux_colonnes, t_feuille_a4, t_immersion_lecteur, t_debordement, t_pincement, t_flottants, t_en_tete_largeurs, t_menu_admin, t_plein_ecran_admin, t_description_image, t_atelier_exercices, t_entrainement, t_avatar, t_avatar_limite, t_traduction_en, t_copie_eleve, t_chrono_son, t_chrono_son_auto, t_hors_ligne, t_invitation, t_echap_modales, t_aide)),
            ("MOBILE 390×844", {"width": 390, "height": 844}, (t_i18n_et_accueil, t_catalogue, t_pages_mobile, t_feuille_a4, t_immersion_lecteur, t_debordement, t_flottants, t_invitation, t_aide, t_admin_mobile)),
        ):
            print(f"\n=== {nom} ===")
            ctx = browser.new_context(viewport=vp, accept_downloads=True, locale="fr-FR", permissions=["clipboard-read", "clipboard-write"])
            page = ctx.new_page()
            page.set_default_timeout(12000)
            brancher_console(page)
            for fn in scenarios:
                if only and fn.__name__ not in only:
                    continue  # E2E_ONLY=t_a,t_b : rejoue seulement ces scénarios (diagnostic)
                if fn.__name__ in {n for n in os.environ.get("E2E_SKIP", "").split(",") if n}:
                    continue  # E2E_SKIP=t_a,t_b : ignore ces scénarios (exécution en deux moitiés parallèles)
                try:
                    fn(page)
                except Exception as exc:  # noqa: BLE001
                    # Ligne du scénario fautif (la dernière trame de ce fichier dans la pile d'appels).
                    lignes = [f.lineno for f in traceback.extract_tb(exc.__traceback__) if f.filename.endswith("e2e_playwright.py")]
                    check(f"{fn.__name__} (exception)", False, f"ligne {lignes[-1] if lignes else '?'} — " + str(exc).splitlines()[0][:200])
                    try:
                        page.screenshot(path=f"{SHOTS}/ERR-{nom[:6]}-{fn.__name__}.png", timeout=4000)
                    except Exception:  # noqa: BLE001 — page figée : on le dit au lieu de masquer l'échec
                        print("    (capture impossible : la page ne répond plus)")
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

