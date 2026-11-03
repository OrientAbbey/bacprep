"""Assistant IA du back-office : aide contextuelle à la rédaction des
épreuves (métadonnées + sujet + corrigé saisis dans le formulaire admin).

Le contexte de chaque question est l'instantané du formulaire envoyé par le
client (TOUS les sujets, avec leur rang et le sujet affiché) ; la persistance
des conversations est gérée par le routeur. L'assistant n'écrit pas le
document entier : il propose des modifications ciblées (blocs ``edit`` à
hunks SEARCH/REPLACE) que le client applique directement dans l'éditeur.

Réutilise l'infra LLM du module `assistant` (sémaphore de concurrence,
client httpx partagé, repli Gemini → Groq → mode démonstration) — seul le
prompt diffère : persona back-office, contraintes de format reprises des
règles `$…$`/`$$…$$` de l'assistant élève.
"""
from __future__ import annotations

from collections.abc import AsyncIterator

from . import assistant as assistant_llm


# Plafond de contexte de l'assistant ADMIN : il doit voir les documents qu'il édite (des hunks SEARCH/REPLACE ne
# peuvent viser que du texte qu'il a sous les yeux). Le plafond de l'assistant élève (4 000 caractères) ne convient
# pas : un sujet d'examen en fait 10 000 à 50 000. ≈ 10-13 k jetons.
ADMIN_MAX_CONTEXT_CHARS = 40_000
MAX_SUJETS_CONTEXTE = 30
MARQUEUR_TRONQUE = "[… contenu tronqué : n'y propose AUCUNE modification …]"


def _sujets_du_contexte(meta: dict) -> tuple[list[dict], int]:
    """Sujets de l'épreuve (`[{sujet, corrige}]`, dans l'ordre d'affichage : le rang d'un sujet est sa position
    + 1) et rang du sujet affiché dans l'éditeur. Repli sur les champs à plat (clients antérieurs : un seul sujet)."""
    sujets = []
    brut = meta.get("sujets")
    if isinstance(brut, list):
        for s in brut[:MAX_SUJETS_CONTEXTE]:
            if isinstance(s, dict):
                sujets.append(
                    {"sujet": str(s.get("contenu_markdown") or ""), "corrige": str(s.get("corrige_markdown") or "")}
                )
    if not sujets:
        sujets = [
            {"sujet": str(meta.get("contenu_markdown") or ""), "corrige": str(meta.get("corrige_markdown") or "")}
        ]
    actif = meta.get("sujet_actif")
    rang = actif if isinstance(actif, int) and not isinstance(actif, bool) and 1 <= actif <= len(sujets) else 1
    return sujets, rang


def _contexte_documents(sujets: list[dict], rang_actif: int, plafond: int) -> str:
    """Sections `--- SUJET n … ---` / `--- CORRIGÉ n … ---` dans l'ordre naturel. Le plafond est réparti par
    priorité : le sujet affiché puis son corrigé d'abord (c'est là que l'admin travaille), les autres ensuite ;
    ce qui ne tient pas est tronqué avec un marqueur explicite (jamais en silence)."""
    sections = []  # (clé de tri naturel, priorité, titre, texte)
    for i, s in enumerate(sujets, start=1):
        marque = " — AFFICHÉ" if i == rang_actif else ""
        sections.append((2 * i, 0 if i == rang_actif else 2 * i, f"SUJET {i}{marque}", s["sujet"].strip()))
        sections.append((2 * i + 1, 1 if i == rang_actif else 2 * i + 1, f"CORRIGÉ {i}{marque}", s["corrige"].strip()))
    restant = plafond
    rendus: dict[int, str] = {}
    for ordre, _prio, titre, texte in sorted(sections, key=lambda x: x[1]):
        entete = f"--- {titre} (Markdown brut) ---\n"
        if not texte:
            corps = "(vide)"
        elif len(entete) + len(texte) <= restant:
            corps = texte
        elif restant > len(entete) + 200:
            corps = texte[: restant - len(entete) - len(MARQUEUR_TRONQUE) - 1] + "\n" + MARQUEUR_TRONQUE
        else:
            corps = "(non montré : contexte plein — n'y propose AUCUNE modification)"
        restant = max(0, restant - len(entete) - len(corps))
        rendus[ordre] = entete + corps
    return "\n\n".join(rendus[k] for k in sorted(rendus))


def build_admin_prompt(
    epreuve: dict,
    question: str,
    historique: list[dict],
    max_context_chars: int = ADMIN_MAX_CONTEXT_CHARS,
) -> str:
    """Construit le prompt texte envoyé au LLM : persona « assistant du
    back-office », contexte = métadonnées + Markdown brut sujet/corrigé
    (tronqués ensemble à `max_context_chars`), puis les derniers échanges
    et la question de l'admin.

    `epreuve` est l'instantané du formulaire (voir AdminAssistantPanel) :
    niveau, classe, evaluation, matiere, annee, duree, coefficient,
    gratuit, statut, filieres, contenu_markdown, corrige_markdown — les clés
    absentes sont tolérées (repli sur « ? »).

    `historique` reçu inclut DÉJÀ la question courante en dernier user
    message (ajout côté client) : on l'exclut du tour d'historique pour ne
    pas la présenter deux fois (même convention que `_build_prompt`)."""
    meta = epreuve or {}
    matiere = meta.get("matiere") or "?"
    classe = meta.get("classe") or "?"
    evaluation = meta.get("evaluation") or "?"
    annee = meta.get("annee") or "?"
    filieres = meta.get("filieres") or []
    statut = meta.get("statut") or "?"
    gratuit = meta.get("gratuit")

    sujets, rang_actif = _sujets_du_contexte(meta)
    vide = not any(x["sujet"].strip() or x["corrige"].strip() for x in sujets)
    contenu = _contexte_documents(sujets, rang_actif, max_context_chars)

    lignes = [
        "Tu es l'assistant du back-office de BacPrep (Copies & Corrigés), un expert des "
        "épreuves du secondaire camerounais (6e → Terminale, Baccalauréat général et "
        "technique) : rédaction, relecture et conversion en Markdown.",
        "Tu aides un administrateur à rédiger, corriger ou améliorer le sujet et le corrigé "
        "d'une épreuve. Réponds de façon claire, précise et directement exploitable.",
        "Par défaut, tu préserves le style et la terminologie camerounais (GPC, théorème, "
        "barème en points…). Si le contenu de départ est incomplet ou manifestement faux, "
        "signale-le plutôt que de tout réécrire sans prévenir.",
        f"Épreuve en cours d'édition — {matiere} · {evaluation} {annee}"
        + f" · classe {classe} · séries {', '.join(filieres) if filieres else '?'}",
        f"Statut : {statut}" + (". Épreuve gratuite (consultation sans abonnement)." if gratuit else ". Épreuve payante."),
        "Réponds STRICTEMENT en Markdown : utilise des formules LaTeX pour les expressions "
        "mathématiques, des tableaux Markdown si utile, et des listes à puces pour structurer. "
        "N'utilise jamais de HTML brut.",
        "RÈGLE STRICTE pour les formules mathématiques : délimite-les UNIQUEMENT avec des "
        "signes dollar — $...$ pour une formule dans le texte, $$...$$ pour une formule "
        "isolée. N'utilise JAMAIS \\( \\), \\[ \\] comme délimiteurs (non supportés par le "
        "moteur de rendu). Un environnement comme \\begin{aligned}...\\end{aligned} doit "
        "toujours être placé à l'intérieur de $$...$$, jamais laissé nu. IMPORTANT : place "
        "toujours $$...$$ sur SA PROPRE LIGNE, entourée de lignes vides, jamais au milieu "
        "d'une phrase.",
        "Les images se référencent avec ![Légende](/api/files/{id}#w=300) (fragment #w=NNN "
        "pour la largeur d'affichage — absent = taille pleine). Les ancres `{#id}` servent "
        "aux renvois GPC/Théorique.",
        "MODIFICATIONS DIRECTES DU CONTENU : tes modifications du sujet ou du corrigé sont APPLIQUÉES "
        "AUTOMATIQUEMENT dans l'éditeur (l'admin peut les annuler). N'écris donc JAMAIS le document "
        "entier : propose des modifications CIBLÉES, dans un bloc de code fencé dont la première ligne "
        "est ```edit sujet N ou ```edit corrige N (N = numéro du sujet, tel qu'indiqué dans le contenu "
        "ci-dessous ; sans numéro, c'est le sujet marqué AFFICHÉ). Chaque bloc contient un ou plusieurs "
        "hunks de cette forme exacte :\n"
        "<<<<<<< SEARCH\n(texte EXACT à remplacer, recopié à l'identique)\n=======\n(nouveau texte)\n>>>>>>> REPLACE\n"
        "Règles : SEARCH doit correspondre CARACTÈRE POUR CARACTÈRE au contenu (espaces, retours à la ligne, "
        "formules) et n'apparaître qu'UNE SEULE fois : ajoute des lignes de contexte autour si besoin. Un hunk "
        "qui ne correspond pas, ou qui correspond plusieurs fois, est rejeté. Plusieurs hunks d'un même "
        "bloc sont appliqués dans l'ordre. Pour SUPPRIMER du texte, laisse la partie REPLACE vide ; pour "
        "INSÉRER, répète une ligne existante dans SEARCH et ajoute le nouveau texte dans REPLACE. Si le "
        "sujet (ou le corrigé) visé est VIDE, laisse SEARCH vide et mets tout le texte dans REPLACE. "
        "Si le contenu est marqué tronqué ou non montré, n'y modifie rien. Si le texte à écrire contient "
        "lui-même des triples apostrophes inverses, utilise une clôture plus longue (````). Garde une "
        "explication concise en dehors des blocs et n'écris aucune autre version du contenu.",
        "MODIFICATIONS DU FORMULAIRE : si l'admin te demande de corriger les métadonnées ou "
        "les réglages de l'épreuve (matière, niveau, classe, évaluation, année, durée, "
        "coefficient, séries, statut ou gratuité), fournis le nouvel ensemble complet dans un "
        "bloc de code fencé ```modification-form``` contenant un objet JSON. Inclus TOUTES les "
        "clés que tu modifies — valeur doit être du bon type : `niveau` et `classe` en clair, "
        "`evaluation` une évaluation valide, `annee` en `'AAAA'`, "
        "`duree` en minutes (nombre), `coefficient` en nombre, `filieres` un tableau de codes "
        "de séries, `gratuit` un booléen, `statut` parmi `brouillon`, `a_reviser`, `publie`. "
        "Un seul bloc par réponse ; n'écris aucun autre contenu relevant du formulaire en "
        "dehors du bloc. Ce bloc aussi est appliqué automatiquement.",
        "",
        f"Contenu brut de l'épreuve : {len(sujets)} sujet(s), chacun avec son corrigé ; le sujet n°{rang_actif} "
        "est AFFICHÉ dans l'éditeur (c'est celui que vise une demande sans précision).",
        "(épreuve vide — aucune métadonnée de contenu fournie)" if vide else "",
        contenu,
        "",
    ]

    historique_precedent = historique
    if historique and historique[-1].get("role") == "user" and historique[-1].get("content") == question:
        historique_precedent = historique[:-1]
    for m in historique_precedent[-6:]:
        role = "Admin" if m.get("role") == "user" else "Assistant"
        lignes.append(f"{role} : {m.get('content', '')}")
    lignes.append(f"Admin : {question}")
    return "\n".join(lignes)


def _demo_fallback_admin(epreuve: dict, question: str) -> str:
    """Réponse simulée quand Gemini et Groq sont tous deux indisponibles
    (aucune clé configurée, ou échec des deux) — variante admin de
    `assistant._demo_fallback`."""
    matiere = (epreuve or {}).get("matiere") or "cette épreuve"
    return (
        "**[Mode démonstration]** — aucune clé `GROQ_API_KEY` valide "
        "n'est configurée (Gemini est désactivé par défaut), ou les fournisseurs ont échoué.\n\n"
        f"Voici une réponse simulée à ta question *« {question} »* à propos de "
        f"**{matiere}**. Configure une vraie clé API dans le fichier `.env` du backend "
        "pour obtenir une réponse générée."
    )


async def ask_admin_assistant_stream(
    epreuve: dict, question: str, historique: list[dict]
) -> AsyncIterator[str]:
    """Flux de réponse de l'assistant admin : Gemini → Groq → mode démo.

    Même mécanique que `assistant.ask_assistant_stream`, sans images
    (le contexte est du Markdown brut saisi dans l'éditeur, pas un passage
    sélectionné) et sans paywall : l'admin a accès à tout."""
    prompt = build_admin_prompt(epreuve, question, historique)
    async with assistant_llm._get_semaphore():
        got_any = False
        async for chunk in assistant_llm._stream_gemini(prompt, []):
            got_any = True
            yield chunk
        if got_any:
            return

        async for chunk in assistant_llm.stream_cascade(prompt, []):
            got_any = True
            yield chunk
        if got_any:
            return

    if assistant_llm._est_prod():
        # Même règle que l'assistant élève : jamais de réponse SIMULÉE en
        # production (l'admin verrait une réponse factice pour une vraie
        # question). Le routeur la traduit en évènement SSE error.
        raise assistant_llm.FournisseursIndisponiblesError()
    yield _demo_fallback_admin(epreuve, question)