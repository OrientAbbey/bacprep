"""Sonde de la pagination automatique du lecteur sur un LONG sujet (≈ 15 à 20 pages) : contenu mêlé (formules, tableaux hauts,
code long, citation haute, images haute/large, mot interminable), plusieurs tailles d'écran et de texte.

Invariants vérifiés pour chaque combinaison (écran × taille du texte), en mode « Pages » :
  1. COUPE   : aucune ligne de texte ni image ne déborde de sa colonne (gauche, droite, haut, bas) ;
  2. TOTAL   : le « Page n / N » affiché = le nombre de pages réellement occupées (ni page fantôme à la fin, ni contenu hors d'atteinte) ;
  3. VIDE    : aucune page du milieu n'est vide ;
  4. FIN     : la touche Fin mène à la dernière page et la dernière phrase du sujet y est visible ; Début revient à la page 1 ;
  5. COMPLET : chaque bloc du texte source commence sur une page atteignable.
Rapporte aussi (information, pas un défaut) le remplissage des pages : les « trous » laissés par un bloc insécable.

Usage : run_e2e_part.sh <port> <base> SCRIPT=probe_pagination.py   (ou : python probe_pagination.py http://127.0.0.1:8000)"""
from __future__ import annotations

import os
import re
import sys
import time
from io import BytesIO

import httpx
from PIL import Image, ImageDraw
from playwright.sync_api import Page, sync_playwright

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000").rstrip("/")
ADMIN_EMAIL, ADMIN_TOKEN = "admin@example.com", "e2e-admin-token"
HOTE = "#panel-epreuve [role=group][tabindex='0']"
FIN_DU_SUJET = "FINDUSUJETTERMINE"

ECRANS = [("1920×1080", 1920, 1080), ("1280×800", 1280, 800), ("1024×600", 1024, 600), ("768×1024", 768, 1024), ("390×844", 390, 844), ("360×640", 360, 640)]
TAILLES = [("A−A−", -2), ("100 %", 0), ("A+×3", 3)]


def png(w: int, h: int) -> bytes:
    im = Image.new("RGB", (w, h), (205, 222, 240))
    d = ImageDraw.Draw(im)
    for y in range(0, h, 100):
        d.line([(0, y), (w, y)], fill=(40, 70, 120), width=3)
    b = BytesIO()
    im.save(b, "PNG")
    return b.getvalue()


def long_sujet(c: httpx.Client, eid: str) -> str:
    urls = {}
    for nom, (w, h) in (("haute", (400, 1800)), ("large", (1600, 300)), ("moyenne", (600, 400))):
        up = c.post(f"/api/admin/epreuves/{eid}/images", files={"file": (f"{nom}.png", png(w, h), "image/png")}, data={"cible": "sujet"})
        assert up.status_code == 200, up.text
        urls[nom] = up.json()["url"]
    termes = " + ".join(f"a_{{{i}}}x^{{{i}}}" for i in range(1, 26))
    blocs = ["# Sujet long de contrôle de la pagination\n"]
    for k in range(1, 19):
        blocs.append(f"## Exercice {k}\n")
        blocs.append(
            f"Soit la fonction $f_{k}(x) = x^{{{k % 5 + 2}}} - {k}x + 1$ définie sur $\\mathbb{{R}}$. Étudier ses variations, préciser les limites aux bornes et dresser "
            f"le tableau de variations complet. On rappelle que la dérivée d'un polynôme se calcule terme à terme et que le signe de la dérivée donne le sens de variation. "
            f"Rédiger soigneusement chaque étape en justifiant les résultats utilisés, car la clarté de la copie compte dans le barème de l'épreuve.\n"
        )
        blocs.append("\n".join(f"{i}. Question {i} de l'exercice {k} : calculer, justifier et conclure en une phrase. Indication : penser à factoriser avant de dériver." for i in range(1, 7)) + "\n")
        blocs.append(f"$$\\int_0^{k} f_{k}(t)\\,dt = \\left[\\frac{{t^{{{k % 5 + 3}}}}}{{{k % 5 + 3}}} - \\frac{{{k}t^2}}{{2}} + t\\right]_0^{k}$$\n")
        if k == 3:
            blocs.append(f"$$S = {termes.replace('+', '+ \\\\; ')} = \\sum_{{k=1}}^{{25}} a_k x^k$$\n")
            blocs.append("Mot interminable : Pneumonoultramicroscopicsilicovolcanoconiosis_Pneumonoultramicroscopicsilicovolcanoconiosis_Pneumonoultramicroscopicsilicovolcanoconiosis et lien https://exemple.cm/ressources/annales/terminale/mathematiques/2030/sujet-complet-avec-corrige-et-bareme-detaille.pdf?utm=1.\n")
        if k in (2, 8, 14):
            lignes = ["| Ligne | Valeur | Observation | Unité |", "|---|---|---|---|"] + [f"| {i} | {i * 3.14159:.4f} | Mesure numéro {i} de la série | kg·m²·s⁻² |" for i in range(1, 6)]
            blocs.append("\n".join(lignes) + "\n")
        if k == 5:
            lignes = ["| N° | Valeur | Observation |", "|---|---|---|"] + [f"| {i} | {i * 2.71828:.3f} | Relevé {i} |" for i in range(1, 46)]
            blocs.append("**Tableau haut (45 lignes) :**\n\n" + "\n".join(lignes) + "\n")
        if k == 7:
            blocs.append("```python\n" + "\n".join(f"def etape_{i}(x):\n    return x * {i} + {i}" for i in range(1, 36)) + "\n```\n")
        if k == 10:
            blocs.append("> " + "\n> ".join(f"Extrait du document {i} : une longue citation qui occupe plusieurs lignes pour dépasser la hauteur d'une page entière." for i in range(1, 31)) + "\n")
        if k == 4:
            blocs.append(f"![Schéma haut]({urls['haute']})\n")
        if k == 6:
            blocs.append(f"![Schéma large]({urls['large']})\n")
        if k in (9, 12, 16):
            blocs.append(f"![Document {k}]({urls['moyenne']})\n")
    blocs.append(f"\n**{FIN_DU_SUJET}**\n")
    return "\n".join(blocs)


def creer_epreuve() -> str:
    c = httpx.Client(base_url=BASE, timeout=30)
    assert c.post("/api/auth/mock-login", json={"email": ADMIN_EMAIL, "nom": "Admin"}).status_code == 200
    assert c.post("/api/admin/login", json={"token": ADMIN_TOKEN}).status_code == 200
    r = c.post("/api/admin/epreuves", json={"niveau": "SECONDAIRE", "classe": "terminale", "evaluation": "SEQUENCE 6", "matiere": "Sonde pagination", "annee": str(2100 + int(time.time()) % 800),
                                            "gratuit": True, "filieres": ["C"], "contenu_markdown": "# x", "corrige_markdown": "# Corrigé\n\nx."})
    assert r.status_code == 200, r.text
    eid = r.json()["id"]
    assert c.post(f"/api/admin/epreuves/{eid}/publish").status_code == 200
    contenu = long_sujet(c, eid)
    assert c.put(f"/api/admin/epreuves/{eid}", json={"contenu_markdown": contenu}).status_code == 200
    print(f"sujet créé : {len(contenu)} caractères")
    return eid


def connexion_eleve(page: Page) -> None:
    page.goto(f"{BASE}/connexion")
    page.get_by_label(re.compile("Nom|Name")).fill("Sonde")
    page.get_by_label(re.compile("E-mail|Email")).fill(f"sonde.{int(time.time())}@test.cm")
    page.get_by_role("button", name=re.compile("Se connecter|Log in")).click()
    page.wait_for_url(f"{BASE}/", timeout=10000)
    fermer_consentement(page)


def fermer_consentement(page: Page) -> None:
    """Fenêtre RGPD bloquante à la première connexion : elle peut tarder à apparaître, on la laisse venir."""
    bouton = page.get_by_role("button", name="Confirmer mes choix")
    try:
        bouton.wait_for(timeout=8000)
        bouton.click()
        bouton.wait_for(state="hidden", timeout=5000)
    except Exception:  # noqa: BLE001 — déjà consenti
        pass


# Géométrie de la page courante du DOM : tout est calculé à partir des colonnes CSS réelles.
GEOMETRIE = """() => {
  const h = document.querySelector("#panel-epreuve [role=group][tabindex='0']"); const flux = h.querySelector('.paged-flux');
  const cols = Number(flux.dataset.colonnes); const hr = h.getBoundingClientRect(); const fr = flux.getBoundingClientRect();
  const ecart = 48, pas = hr.width + ecart, col = (hr.width - (cols - 1) * ecart) / cols, L = fr.left, T = fr.top, H = hr.height;
  const defile = (e) => { let p = e.parentElement; while (p && p !== flux) { const o = getComputedStyle(p).overflowX; if (o === 'auto' || o === 'scroll' || o === 'hidden') return true; p = p.parentElement; } return false; };
  const sel = 'p, li, td, th, h1, h2, h3, h4, pre, blockquote, img, .katex-display, .katex, a, code, strong, em';
  const viol = []; const pagesVues = new Set(); const parPage = {}; let nbRects = 0;
  for (const e of flux.querySelectorAll(sel)) {
    if (e.closest('.katex') && !e.classList.contains('katex')) continue;
    if (e.classList.contains('katex') && e.closest('.katex-display')) continue;
    if (defile(e)) continue;
    for (const r of e.getClientRects()) {
      if (!r.width || !r.height) continue;
      nbRects++;
      const p = Math.floor((r.left - L) / pas + 0.001); const dans = r.left - L - p * pas; const ci = Math.floor((dans + 0.001) / (col + ecart));
      const gauche = L + p * pas + ci * (col + ecart), droite = gauche + col;
      let kind = null;
      if (ci >= cols) kind = 'colonne-inexistante';
      else if (r.left < gauche - 1.5) kind = 'gauche';
      else if (r.right > droite + 1.5) kind = 'droite';
      else if (r.top < T - 1.5) kind = 'haut';
      else if (r.bottom > T + H + 1.5) kind = 'bas';
      if (kind && viol.length < 8) viol.push({ kind, tag: e.tagName.toLowerCase(), txt: (e.textContent || '').slice(0, 40), p, ci, l: Math.round(r.left - gauche), r: Math.round(r.right - droite), t: Math.round(r.top - T), b: Math.round(r.bottom - T - H) });
      else if (kind) viol.push(null);
      pagesVues.add(p); (parPage[p] = parPage[p] || []).push(r.bottom - T);
    }
  }
  const nbViol = viol.length; const exemples = viol.filter(Boolean);
  const pagesOccupees = pagesVues.size ? Math.max(...pagesVues) + 1 : 0;
  const vides = []; for (let p = 0; p < pagesOccupees; p++) if (!parPage[p]) vides.push(p + 1);
  const remplissage = []; for (let p = 0; p < pagesOccupees; p++) remplissage.push(parPage[p] ? Math.round(100 * Math.max(...parPage[p]) / H) : 0);
  const starts = [...flux.querySelectorAll('[data-src-start]')].filter(e => { const r = e.getBoundingClientRect(); return r.width || r.height; }).map(e => Math.floor((e.getBoundingClientRect().left - L) / pas + 0.001));
  return { cols, pas, w: hr.width, h: H, nbRects, nbViol, exemples, pagesOccupees, vides, remplissage, blocs: starts.length, blocsHorsPages: starts.filter(p => p < 0).length };
}"""

FENETRE = """(fin) => {
  const h = document.querySelector("#panel-epreuve [role=group][tabindex='0']"); const hr = h.getBoundingClientRect();
  const el = [...h.querySelectorAll('strong')].find(e => e.textContent.includes(fin)); if (!el) return { trouve: false };
  const r = el.getBoundingClientRect();
  return { trouve: true, visible: r.left >= hr.left - 1 && r.right <= hr.right + 1 && r.top >= hr.top - 1 && r.bottom <= hr.bottom + 1, sl: h.scrollLeft };
}"""


def statut(page: Page) -> tuple[int, int]:
    m = re.search(r"Page (\d+) / (\d+)", page.get_by_test_id("page-status").text_content())
    assert m, "statut illisible"
    return int(m.group(1)), int(m.group(2))


def regler_taille(page: Page, crans: int) -> None:
    for _ in range(12):  # retour au minimum puis montée : état connu quel que soit le précédent
        b = page.get_by_role("button", name="Réduire la taille du texte")
        if b.is_disabled():
            break
        b.click()
    # 100 % = 3 crans au-dessus du minimum ? on lit le pourcentage plutôt que de supposer
    cible = {-2: 80, 0: 100, 3: 130}[crans]
    for _ in range(30):
        txt = page.get_by_role("group", name="Taille du texte").inner_text()
        m = re.search(r"(\d+) %", txt)
        if m and int(m.group(1)) >= cible:
            break
        page.get_by_role("button", name="Agrandir la taille du texte").click()
    page.wait_for_timeout(400)


def sonder(page: Page, eid: str, ecran: str, w: int, h: int, taille: str, crans: int, rapport: list) -> None:
    page.set_viewport_size({"width": w, "height": h})
    page.goto(f"{BASE}/epreuve/{eid}")
    page.wait_for_selector(".prose-exam")
    if page.get_by_role("dialog").count():
        fermer_consentement(page)
    pages = page.get_by_role("button", name="Pages", exact=True)
    if pages.get_attribute("aria-pressed") != "true":
        pages.click()
    t0 = time.time()
    page.get_by_test_id("page-status").wait_for()
    page.wait_for_timeout(800)
    total_avant_images = statut(page)[1]
    # Les images sont en `loading="lazy"` : celles des pages lointaines n'ont aucune taille (0×0) tant qu'on n'en approche pas. On les
    # charge toutes pour mesurer l'état STABLE, et on note si le total de pages en dépendait (instabilité de la numérotation).
    mutation = os.environ.get("SONDE_MUTATION")  # vérification de la sonde elle-même : un défaut INJECTÉ doit être détecté
    if mutation == "decalage":
        page.add_style_tag(content=".paged-flux p { position: relative; left: 40px; }")
    elif mutation == "page-fantome":
        page.add_style_tag(content=".paged-flux::after { content: ''; display: block; height: 4000px; }")
    page.evaluate("() => document.querySelectorAll('.paged-flux img').forEach(i => { i.loading = 'eager'; })")
    page.wait_for_function("() => [...document.querySelectorAll('.paged-flux img')].every(i => i.complete && i.naturalWidth > 0)", timeout=15000)
    page.wait_for_timeout(600)
    total_apres_images = statut(page)[1]
    # Le total affiché doit suivre le contenu SANS autre action (un changement de taille du texte, lui, recalcule toujours : il masquerait
    # un total périmé). Défaut réel trouvé ici : l'écouteur `load` des images n'était jamais posé, les dernières pages devenaient inatteignables.
    occupees_apres_images = page.evaluate(GEOMETRIE)["pagesOccupees"]
    regler_taille(page, crans)
    page.wait_for_timeout(600)
    ms = int((time.time() - t0) * 1000)
    g = page.evaluate(GEOMETRIE)
    n0, total = statut(page)
    defauts = []
    if g["nbViol"]:
        defauts.append(f"COUPE {g['nbViol']} ligne(s)/image(s) hors colonne : {g['exemples'][:3]}")
    if total != g["pagesOccupees"]:
        defauts.append(f"TOTAL affiché {total} ≠ pages occupées {g['pagesOccupees']}")
    if g["vides"]:
        defauts.append(f"VIDE pages sans contenu : {g['vides']}")
    # navigation : Fin puis Début
    page.locator(HOTE).focus()
    page.keyboard.press("End")
    page.wait_for_timeout(250)
    n_fin, _ = statut(page)
    fin = page.evaluate(FENETRE, FIN_DU_SUJET)
    if n_fin != total:
        defauts.append(f"FIN : « Fin » mène à la page {n_fin}/{total}")
    if not fin.get("trouve") or not fin.get("visible"):
        defauts.append(f"FIN : dernière phrase non visible sur la dernière page ({fin})")
    page.keyboard.press("Home")
    page.wait_for_timeout(250)
    if statut(page)[0] != 1:
        defauts.append("FIN : « Début » ne ramène pas à la page 1")
    # parcours page par page : la fenêtre doit suivre exactement
    deriv = 0
    for i in range(1, total):
        page.keyboard.press("PageDown")
        sl = page.evaluate("() => document.querySelector(\"#panel-epreuve [role=group][tabindex='0']\").scrollLeft")
        if abs(sl - i * g["pas"]) > 1.5:
            deriv += 1
    if deriv:
        defauts.append(f"DÉRIVE : {deriv} page(s) où scrollLeft ≠ n × pas")
    if g["blocsHorsPages"]:
        defauts.append(f"COMPLET : {g['blocsHorsPages']} bloc(s) hors des pages")
    vides_pct = [f"p{i + 1}:{v}%" for i, v in enumerate(g["remplissage"][:-1]) if v < 60]
    if total_apres_images != occupees_apres_images:
        defauts.append(f"PÉRIMÉ : après chargement des images, affiché {total_apres_images} pages mais {occupees_apres_images} occupées")
    if total_avant_images != total_apres_images:
        print(f"      · numérotation : {total_avant_images} pages avant le chargement des images, {total_apres_images} après (mise à jour automatique)")
    rapport.append({"ecran": ecran, "taille": taille, "pages": total, "cols": g["cols"], "ms": ms, "defauts": defauts, "creux": vides_pct, "rects": g["nbRects"]})
    marque = "✓" if not defauts else "✗"
    print(f"  {marque} {ecran:>10} {taille:>6} · {total:>3} pages ({g['cols']} col.) · {g['nbRects']} lignes contrôlées · {ms} ms" + (f" · pages peu remplies : {', '.join(vides_pct)}" if vides_pct else ""))
    for d in defauts:
        print(f"      ! {d}")


def main() -> int:
    eid = creer_epreuve()
    rapport: list = []
    with sync_playwright() as p:
        nav = p.chromium.launch()
        ctx = nav.new_context(viewport={"width": 1280, "height": 800}, locale="fr-FR")
        page = ctx.new_page()
        erreurs: list[str] = []
        page.on("pageerror", lambda e: erreurs.append(str(e)))
        connexion_eleve(page)
        filtre = os.environ.get("SONDE_ECRANS")
        for ecran, w, h in ECRANS:
            if filtre and ecran not in filtre.split(","):
                continue
            for taille, crans in TAILLES:
                sonder(page, eid, ecran, w, h, taille, crans, rapport)
        nav.close()
    mauvais = [r for r in rapport if r["defauts"]]
    print(f"\n{len(rapport) - len(mauvais)}/{len(rapport)} combinaisons sans défaut" + (f" · erreurs JS : {erreurs}" if erreurs else ""))
    return 1 if mauvais or erreurs else 0


if __name__ == "__main__":
    sys.exit(main())
