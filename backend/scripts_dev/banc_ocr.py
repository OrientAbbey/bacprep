"""Banc d'essai OCR sur des images ressemblant à des épreuves (texte, scan dégradé, photo dure, tableau, formules, figure).

But : comparer des moteurs OCR (Tesseract, RapidOCR, ou N'IMPORTE QUEL modèle via une commande) sur des cas typiques, avec une vérité
terrain connue, un taux d'erreur de caractères (CER) et le temps. Hors CI : outil d'étude (voir docs/IDEE_NUMERISATION_EPREUVES.md).

  pip install pillow matplotlib numpy rapidocr-onnxruntime      # + apt install tesseract-ocr tesseract-ocr-fra
  python scripts_dev/banc_ocr.py generer  --dossier /tmp/banc_ocr
  python scripts_dev/banc_ocr.py mesurer  --dossier /tmp/banc_ocr --moteur tesseract
  python scripts_dev/banc_ocr.py mesurer  --dossier /tmp/banc_ocr --moteur rapidocr
  # un modèle quelconque (LightOnOCR-2, OvisOCR3, Unlimited-OCR 2, MinerU…) : une commande qui affiche le texte sur la sortie
  # standard ; {image} est remplacé par le chemin de l'image.
  python scripts_dev/banc_ocr.py mesurer  --dossier /tmp/banc_ocr --moteur 'cmd:python mon_ocr.py {image}'
"""
from __future__ import annotations

import argparse
import json
import shlex
import subprocess
import time
from pathlib import Path

LIGNES = [
    "EXERCICE 1 (5 points)",
    "Soit la suite (un) définie par u0 = 1 et, pour tout entier naturel n,",
    "u(n+1) = 2un + 3.",
    "1) Calculer u1, u2 et u3.",
    "2) Démontrer par récurrence que, pour tout n, un = 2^(n+2) − 3.",
    "3) En déduire la limite de la suite (un). Justifier la réponse.",
]
TABLEAU = [["Matière", "Coef.", "Note"], ["Maths", "4", "14,5"], ["Physique", "3", "12"], ["SVT", "2", "16,25"]]
FORMULES = [r"u_{n+1}=\frac{2u_n+1}{u_n+3}", r"\int_0^1 x^2 e^{-x}\,dx", r"\lim_{x\to+\infty}\frac{\ln x}{x}=0"]
ETIQUETTES_FIGURE = ["A", "B", "C", "AB = 3 cm", "AC = 4 cm", "BC = ?"]
# Image -> (type de mesure, référence)
CAS = {
    "texte_propre.png": ("cer", "\n".join(LIGNES)),
    "texte_scan.jpg": ("cer", "\n".join(LIGNES)),
    "texte_dur.jpg": ("cer", "\n".join(LIGNES)),
    "tableau.png": ("contient", [c for ligne in TABLEAU for c in ligne]),
    "formules.png": ("formules", FORMULES),
    "figure.png": ("contient", ETIQUETTES_FIGURE),
}


def generer(dossier: Path) -> None:
    import matplotlib
    import numpy as np

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib import patches
    from PIL import Image, ImageDraw, ImageFilter, ImageFont

    dossier.mkdir(parents=True, exist_ok=True)
    rng = np.random.RandomState(7)
    police = matplotlib.get_data_path() + "/fonts/ttf/DejaVuSans.ttf"
    img = Image.new("RGB", (1500, 80 + 70 * len(LIGNES)), "white")
    d = ImageDraw.Draw(img)
    for i, ligne in enumerate(LIGNES):
        d.text((40, 40 + 70 * i), ligne, font=ImageFont.truetype(police, 34), fill="black")
    img.save(dossier / "texte_propre.png")

    # « photographié » : légère rotation, flou, bruit, contraste réduit, JPEG
    sc = img.rotate(1.6, expand=True, fillcolor=(235, 230, 215)).filter(ImageFilter.GaussianBlur(1.3))
    a = np.asarray(sc).astype(float) * 0.82 + 30 + rng.normal(0, 14, (sc.size[1], sc.size[0], 3))
    Image.fromarray(np.clip(a, 0, 255).astype("uint8")).save(dossier / "texte_scan.jpg", quality=32)
    # mauvaise photo d'un polycopié : image réduite de moitié, rotation 3°, flou, bruit fort, JPEG qualité 18
    dur = img.resize((img.width // 2, img.height // 2)).rotate(3, expand=True, fillcolor=(225, 220, 205)).filter(ImageFilter.GaussianBlur(1.4))
    a = np.asarray(dur).astype(float) * 0.78 + 35 + rng.normal(0, 22, (dur.size[1], dur.size[0], 3))
    Image.fromarray(np.clip(a, 0, 255).astype("uint8")).save(dossier / "texte_dur.jpg", quality=18)

    ti = Image.new("RGB", (900, 420), "white")
    d = ImageDraw.Draw(ti)
    for r in range(5):
        d.line([(40, 40 + 80 * r), (860, 40 + 80 * r)], fill="black", width=3)
    for x in (40, 400, 620, 860):
        d.line([(x, 40), (x, 360)], fill="black", width=3)
    for r, ligne in enumerate(TABLEAU):
        for c, cellule in enumerate(ligne):
            d.text((60 + [0, 360, 580][c], 62 + 80 * r), cellule, font=ImageFont.truetype(police, 34), fill="black")
    ti.save(dossier / "tableau.png")

    fig = plt.figure(figsize=(7, 3.2), dpi=150)
    for i, t in enumerate(FORMULES):
        fig.text(0.06, 0.78 - 0.3 * i, f"${t}$", fontsize=26)
    fig.savefig(dossier / "formules.png")
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(5, 4), dpi=150)
    ax.add_patch(patches.Polygon([(0, 0), (3, 0), (0, 4)], closed=True, fill=False, lw=2))
    ax.add_patch(patches.Rectangle((0, 0), 0.3, 0.3, fill=False, lw=1.5))  # angle droit en A
    for txt, xy, taille in (("A", (-0.25, -0.25), 18), ("B", (3.1, -0.25), 18), ("C", (-0.3, 4.1), 18),
                            ("AB = 3 cm", (1.4, -0.45), 14), ("AC = 4 cm", (-1.55, 2.0), 14), ("BC = ?", (1.8, 2.2), 14)):
        ax.text(*xy, txt, fontsize=taille)
    ax.set_xlim(-2, 4)
    ax.set_ylim(-1, 5)
    ax.axis("off")
    ax.set_aspect("equal")
    fig.savefig(dossier / "figure.png")
    plt.close(fig)
    print(f"{len(CAS)} images dans {dossier}")


def _normaliser(s: str) -> str:
    return " ".join(s.split())


def _levenshtein(a: str, b: str) -> int:
    prec = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cour = [i]
        for j, cb in enumerate(b, 1):
            cour.append(min(prec[j] + 1, cour[j - 1] + 1, prec[j - 1] + (ca != cb)))
        prec = cour
    return prec[-1]


def cer(ref: str, hyp: str) -> float:
    """Taux d'erreur de caractères en % (espaces normalisés, casse et accents comptés)."""
    ref, hyp = _normaliser(ref), _normaliser(hyp)
    return 100 * _levenshtein(ref, hyp) / max(1, len(ref))


def _tesseract(image: Path, psm: int) -> str:
    return subprocess.run(["tesseract", str(image), "stdout", "-l", "fra", "--psm", str(psm)], capture_output=True, text=True, check=False).stdout


_RAPID = None


def _rapidocr(image: Path, _psm: int) -> str:
    global _RAPID
    from rapidocr_onnxruntime import RapidOCR

    _RAPID = _RAPID or RapidOCR()
    res, _ = _RAPID(str(image))
    lignes = sorted(((sum(p[1] for p in box) / 4, min(p[0] for p in box), txt) for box, txt, _sc in (res or [])))
    return "\n".join(ligne[2] for ligne in lignes)


def _commande(modele: str):
    def lancer(image: Path, _psm: int) -> str:
        args = [a.replace("{image}", str(image)) for a in shlex.split(modele)]
        return subprocess.run(args, capture_output=True, text=True, check=False).stdout

    return lancer


def moteur(nom: str):
    if nom == "tesseract":
        return _tesseract
    if nom == "rapidocr":
        return _rapidocr
    if nom.startswith("cmd:"):
        return _commande(nom[4:])
    raise SystemExit(f"moteur inconnu : {nom}")


def mesurer(dossier: Path, nom_moteur: str) -> dict:
    fn = moteur(nom_moteur)
    sortie: dict = {}
    for image, (type_mesure, ref) in CAS.items():
        t0 = time.time()
        texte = fn(dossier / image, 6 if type_mesure == "cer" else 11)
        r: dict = {"temps_s": round(time.time() - t0, 2), "sortie": texte.strip()}
        if type_mesure == "cer":
            r["cer_pct"] = round(cer(ref, texte), 1)
        elif type_mesure == "contient":
            r["retrouves"] = f"{sum(_normaliser(c) in _normaliser(texte) for c in ref)}/{len(ref)}"
        else:  # formules : un OCR classique ne produit pas de LaTeX ; on cherche les marqueurs de structure
            r["marqueurs_latex"] = [m for m in ("\\frac", "\\int", "\\lim", "_{", "^{") if m in texte]
        sortie[image] = r
        details = {k: v for k, v in r.items() if k not in ("sortie", "temps_s")}
        print(f"{image:18} {r['temps_s']:6.2f} s  {details}")
    return sortie


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("action", choices=["generer", "mesurer"])
    p.add_argument("--dossier", default="/tmp/banc_ocr", type=Path)
    p.add_argument("--moteur", default="tesseract")
    p.add_argument("--json", type=Path, help="écrit les résultats détaillés (dont le texte reconnu) dans ce fichier")
    a = p.parse_args()
    if a.action == "generer":
        generer(a.dossier)
    else:
        res = mesurer(a.dossier, a.moteur)
        if a.json:
            a.json.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
