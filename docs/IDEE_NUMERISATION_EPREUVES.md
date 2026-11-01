# Numériser les épreuves avec un modèle d'OCR — étude du 01/11/2026 (aucun code de production)

> **Statut : étude + banc d'essai (`backend/scripts_dev/banc_ocr.py`). Rien n'est branché dans l'application.**
> Les modèles cités ci-dessous n'ont **pas** pu être exécutés ici : le bac à sable n'a ni GPU (1 CPU, 3 Go de RAM) ni accès à
> Hugging Face / ModelScope. Les chiffres de modèles sont ceux de leurs auteurs ; les seuls chiffres mesurés par nous sont ceux de
> Tesseract et RapidOCR (section « Ce que nous avons mesuré »).

## Ce que ces outils pourraient apporter à BacPrep
1. **Numériser les épreuves anciennes (le gros gain).** Aujourd'hui un administrateur retape l'énoncé en Markdown, formules comprises.
   Un OCR « document » transforme une page (PDF ou photo) en Markdown avec formules en LaTeX et tableaux : l'admin relit dans
   l'éditeur existant (mode « Texte et rendu » côte à côte) puis publie. Les fichiers produits peuvent alimenter l'**import massif** (ZIP de `.md`).
2. **Extraire les figures d'un PDF** (MinerU découpe images, légendes, tableaux) pour les téléverser comme images d'épreuve.
3. **Transcrire fidèlement le texte contenu dans une image** (tableau, formules photographiés) : complète la description de figure.
4. Indexer des PDF scannés pour la recherche (secondaire).

Ce qu'un OCR **ne** fait **pas** : comprendre une figure (relations géométriques, sens d'un schéma). Voir nos mesures.

## Les candidats (informations des auteurs et de sources secondaires, à vérifier)
| Modèle | Taille | Licence | Points forts annoncés | Réserves pour BacPrep |
|---|---|---|---|---|
| **LightOnOCR-2-1B** (LightOn) | 1 Md | Apache-2.0 | meilleur score olmOCR-Bench à sa sortie (83,2) ; français, scans, mathématiques et LaTeX mieux couverts ; 5,7 pages/s sur H100 | GPU pour la vitesse ; évalué sur documents EN/FR généraux, pas sur épreuves camerounaises |
| **OvisOCR3** (ATH-MaaS, ex-équipe Ovis d'Alibaba) | 0,8 Md | Apache-2.0 | 96,74 sur OmniDocBench v1.6 ; 93,63 sur Real5 (scans, déformations, photos d'écran, éclairage, inclinaison) ; **légendage de figures** ; conversion GGUF non officielle pour llama.cpp | publié il y a quelques jours : peu de recul ; légendage évalué sur un banc interne et des figures de documents (graphiques, organigrammes), pas de géométrie scolaire |
| **Unlimited-OCR 2** (Baidu, 27/10/2026) | 3 Md MoE (≈0,5 Md actifs) | MIT | lit de très longs documents en une passe (100 pages) | l'intérêt (longueur) compte peu pour une épreuve de quelques pages ; scores annoncés par Baidu lui-même ; service via SGLang/vLLM (GPU) |
| **MinerU** (OpenDataLab) | pipeline CPU ou VLM 1,2 Md | **AGPL-3.0** (historique de licence confus : vérifier la version) | formules en LaTeX, tableaux en HTML, extraction d'images et légendes ; mode CPU possible | 16 Go de RAM minimum recommandés ; l'AGPL impose des obligations si on l'expose comme service réseau |

Sources : fiches Hugging Face `lightonai/LightOnOCR-2-1B`, `ATH-MaaS/OvisOCR3` (+ rapport arXiv 2610.33066), `baidu/Unlimited-OCR-2`, dépôt
`opendatalab/MinerU`, comparatif docsumo (septembre 2026).

## Ce que nous avons mesuré (banc `banc_ocr.py`, 1 CPU, aucune GPU)
Images générées imitant une épreuve (texte français accentué, même texte « photographié », tableau, 3 formules, figure de géométrie).
CER = taux d'erreur de caractères.

| Cas | Tesseract 5.3 (fra) | RapidOCR (PP-OCR) |
|---|---|---|
| Texte propre | **1,5 %** | 2,3 % |
| Texte « scanné » (rotation 1,6°, flou, bruit, JPEG 32) | **1,9 %** | 12,5 % (accents et espaces perdus) |
| Mauvaise photo (réduction, rotation 3°, bruit fort, JPEG 18) | 41–57 % selon le bruit (moy. 49 %) | 43 % |
| Tableau 4×3 (12 cellules) | 0/12 (5/12 au mieux) | 11/12 mais **structure perdue** (ordre des cellules mélangé) |
| 3 formules (fraction, intégrale, limite) | structure détruite, aucun LaTeX | structure détruite, aucun LaTeX |
| Figure (6 étiquettes, angle droit en A) | 3/6 étiquettes, **rien sur les relations** | 4/6 étiquettes, **rien sur les relations** |
| Temps par page | < 1 s | 1–6 s |

Lecture : un OCR classique suffit pour du texte propre, **échoue sur formules, tableaux et mauvaises photos**, et ne dit rien d'une figure. C'est
exactement ce que les modèles ci-dessus prétendent faire mieux ; **nous ne l'avons pas vérifié**. Un prétraitement simple (agrandir,
seuiller) a même *aggravé* le cas de la mauvaise photo (57 % → 70 %).

## Plan proposé (simple, sans coût d'hébergement)
1. **Pilote d'une journée, hors serveur** (GPU gratuit : Colab/Kaggle, ou machine de l'admin) : 20 pages réelles (10 PDF propres, 10 photos),
   2 à 3 modèles (LightOnOCR-2, OvisOCR3, MinerU en mode pipeline). Mesurer le **temps de correction par page** comparé à la retape,
   et la validité des formules (rendu KaTeX sans erreur). Le banc accepte n'importe quel modèle : `--moteur 'cmd:python mon_ocr.py {image}'`.
2. Si le pilote réduit nettement le temps de saisie : un script d'administration `numeriser_epreuve.py` (PDF/photos → `.md` au format de
   l'import massif + images extraites). L'admin relit dans l'éditeur ; **jamais de publication automatique**.
3. Les figures restent décrites par un modèle de vision **relu par l'admin** (fenêtre « Décrire l'image » déjà en place).

À ne **pas** faire pour l'instant : OCR sur le serveur Render gratuit (pas de GPU, mémoire insuffisante) ; envoi de photos d'élèves à un
service d'OCR (mineurs, données personnelles) ; dépendre de Gemini (conditions d'usage, voir `DEPLOIEMENT_REVISION.md`).
Exécuter les modèles chez l'admin règle aussi la question des mineurs : le contenu traité est celui des épreuves, manipulé par un adulte.

## À vérifier avant de choisir
- Licence exacte de la version de MinerU utilisée (AGPL-3.0 ou autre) et obligations si le résultat est servi en ligne.
- Droits sur les épreuves numérisées (sources officielles, établissements) : question juridique, hors périmètre technique.
- Tenue réelle des modèles sur des scans camerounais (polycopiés, photos de téléphone, écriture manuscrite) : aucun banc public ne les couvre.
