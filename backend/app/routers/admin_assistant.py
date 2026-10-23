"""Route assistant du back-office : `POST /api/admin/assistant/ask` en
Server-Sent Events (SSE), réservée aux sessions admin.

Deux voies (mêmes événements que l'assistant élève) :

- PERSISTÉE : `epreuve_id` présent (id d'une épreuve enregistrée, ou identifiant
  réservé `brouillon-<32 hex>` d'une épreuve pas encore enregistrée). Un admin a
  PLUSIEURS conversations par épreuve, désignées par `conversation_id` (choisi par
  le client : création idempotente) ; sans `conversation_id`, comportement
  historique (la plus récente, ou création). Le message de l'admin est
  écrit IMMÉDIATEMENT (jamais perdu), et l'événement final `done` porte
  l'objet conversation persisté. Chaque tentative renvoie une charge utile
  IDENTIQUE : le serveur réconcilie au préalable les messages persistés
  avec l'`historique` de la charge (le résidu d'une tentative interrompue
  n'est jamais dupliqué) — même convention que l'assistant élève.
- ÉPHÉMÈRE : sans `epreuve_id` — rien n'est persisté, `done` porte `conversation: null`
  (le client actuel fournit toujours un `epreuve_id`).
"""
from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session
from starlette.requests import ClientDisconnect

from ..core.admin_assistant import ask_admin_assistant_stream
from ..core.assistant import FournisseursIndisponiblesError
from ..core.logging_config import get_logger
from ..core.rate_limit import SlidingWindowLimiter, client_ip
from ..core import store
from ..db import get_db, utc_now
from ..db_models import EpreuveORM
from .deps import require_admin

router = APIRouter(prefix="/api/admin/assistant", tags=["admin-assistant"])
log = get_logger("admin_assistant_router")

# Bornes de la charge utile de l'assistant (cf. AdminAskIn). Le serveur
# n'exploite que les 20 derniers messages, mais le corps de la requête est
# intégralement parsé avant cette troncature : sans plafond, un client
# envoyait un tableau arbitrairement grand.
MESSAGE_CONTENT_MAX_CHARS = 20_000
EPREUVE_TEXT_MAX_CHARS = 200_000
MAX_SUJETS = 30

# Plafonne le coût LLM par admin (les APIs appelées sont payantes) —
# comptage mémoire, mono-instance ; partage l'interrupteur
# ASSISTANT_RATE_LIMIT (désactivé en test).
_ask_limiter = SlidingWindowLimiter(
    max_attempts=30,
    window_seconds=300.0,
    message="Trop de demandes à l'assistant — réessaie dans quelques minutes",
    env_switch="ASSISTANT_RATE_LIMIT",
)


class AdminAskIn(BaseModel):
    """Question de l'admin + instantané du formulaire épreuve en cours.

    `epreuve` suit la forme du formulaire d'édition (AdminForm) :
    niveau, classe, evaluation, matiere, annee, duree, coefficient,
    gratuit, statut, filieres, contenu_markdown, corrige_markdown — les clés
    absentes sont tolérées (`build_admin_prompt` retombe sur « ? »).

    `epreuve_id` (id de l'épreuve EN SAVEGARDE) déclenche la persistance de
    la conversation ; absent (épreuve pas encore enregistrée), l'échange est
    éphémère. `historique` = l'état des messages attendu par le client (base
    de réconciliation)."""

    question: str = Field(min_length=1, max_length=8000)
    # Bornes sur l'historique : sans elles, un client pouvait envoyer un
    # tableau arbitrairement grand — entièrement parsé en mémoire AVANT que
    # `_historique_borne` ne le tronque à 20. Le plafond de 100 messages
    # reste très au-dessus de ce qu'envoie le frontend (une conversation
    # d'édition) tout en refusant les charges aberrantes ; `role` et
    # `content` sont bornés pour la même raison (une seule chaîne géante
    # suffit à saturer la mémoire).
    historique: list[dict] = Field(default_factory=list, max_length=store.MAX_MESSAGES_CONVERSATION)
    epreuve: dict = Field(default_factory=dict)
    epreuve_id: str | None = Field(default=None, max_length=64)
    # Conversation à poursuivre (ou à créer : identifiant tiré par le client, 32 hex).
    conversation_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")

    @field_validator("epreuve_id")
    @classmethod
    def epreuve_id_valide(cls, v: str | None) -> str | None:
        # Le préfixe « brouillon- » est RÉSERVÉ aux épreuves non enregistrées : forme stricte exigée.
        if v and v.startswith("brouillon-") and not store.BROUILLON_RE.match(v):
            raise ValueError("identifiant de brouillon invalide")
        return v

    @field_validator("question")
    @classmethod
    def question_non_blanche(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("la question ne peut pas être vide")
        return v

    @field_validator("historique")
    @classmethod
    def historique_borne(cls, v: list[dict]) -> list[dict]:
        for i, message in enumerate(v):
            role = message.get("role")
            content = message.get("content")
            if not isinstance(role, str) or len(role) > 16:
                raise ValueError(f"historique[{i}].role invalide (1 à 16 caractères)")
            if not isinstance(content, str) or len(content) > MESSAGE_CONTENT_MAX_CHARS:
                raise ValueError(
                    f"historique[{i}].content trop long (max {MESSAGE_CONTENT_MAX_CHARS} caractères)"
                )
        return v

    @field_validator("epreuve")
    @classmethod
    def epreuve_bornee(cls, v: dict) -> dict:
        # `contenu_markdown` / `corrige_markdown` sont renvoyés au modèle :
        # une valeur non bornée est à la fois un risque mémoire et un coût
        # LLM contrôlé par le client. 200 000 caractères couvre un sujet
        # d'examen complet très largement.
        for champ in ("contenu_markdown", "corrige_markdown"):
            valeur = v.get(champ)
            if valeur is not None and (
                not isinstance(valeur, str) or len(valeur) > EPREUVE_TEXT_MAX_CHARS
            ):
                raise ValueError(f"epreuve.{champ} trop long (max {EPREUVE_TEXT_MAX_CHARS} caractères)")
        # Tous les sujets sont renvoyés au modèle : même bornes, et nombre limité.
        sujets = v.get("sujets")
        if sujets is not None:
            if not isinstance(sujets, list) or len(sujets) > MAX_SUJETS:
                raise ValueError(f"epreuve.sujets invalide (liste de {MAX_SUJETS} sujets au plus)")
            for i, sujet in enumerate(sujets):
                if not isinstance(sujet, dict):
                    raise ValueError(f"epreuve.sujets[{i}] invalide")
                for champ in ("contenu_markdown", "corrige_markdown"):
                    valeur = sujet.get(champ)
                    if valeur is not None and (not isinstance(valeur, str) or len(valeur) > EPREUVE_TEXT_MAX_CHARS):
                        raise ValueError(f"epreuve.sujets[{i}].{champ} trop long (max {EPREUVE_TEXT_MAX_CHARS} caractères)")
        return v


def _historique_borne(historique: list[dict]) -> list[dict]:
    """Historique borné (20 derniers messages) et réordonné par sécurité."""
    return list(historique)[-20:]


@router.get("/conversation/{epreuve_id}")
def admin_get_conversation(
    epreuve_id: str, db: Session = Depends(get_db), lock=Depends(require_admin)
) -> dict:
    """Charge la conversation roulante de CET admin sur cette épreuve (id
    des messages inclus) pour restaurer le tiroir à la réouverture. Null si
    aucune discussion n'existe encore."""
    conv = store.get_admin_conversation(db, lock.email, epreuve_id)
    return {"conversation": store.admin_conversation_to_dict(conv) if conv else None}


@router.delete("/conversation/{epreuve_id}")
def admin_delete_conversation(
    epreuve_id: str, db: Session = Depends(get_db), lock=Depends(require_admin)
) -> dict:
    """« Nouvelle conversation » : supprime la conversation de cet admin sur
    cette épreuve (le prochain `/ask` la recrée vierge)."""
    conv = store.get_admin_conversation(db, lock.email, epreuve_id)
    if conv:
        store.delete_admin_conversation(db, conv)
    return {"ok": True}


@router.get("/conversations/{epreuve_id}")
def admin_list_conversations(
    epreuve_id: str, db: Session = Depends(get_db), lock=Depends(require_admin)
) -> dict:
    """Toutes les conversations de CET admin sur cette épreuve (ou sur son brouillon), la plus récemment active
    d'abord — sans les messages (voir `GET /conv/{id}`). Les brouillons abandonnés depuis plus de 30 jours sont purgés."""
    if store.BROUILLON_RE.match(epreuve_id):
        store.purge_old_drafts(db, lock.email)
    convs = store.list_admin_conversations(db, lock.email, epreuve_id)
    return {"conversations": [store.admin_conversation_summary(c) for c in convs]}


@router.get("/brouillons")
def admin_list_drafts(db: Session = Depends(get_db), lock=Depends(require_admin)) -> dict:
    """Les conversations de TOUS les brouillons de cet admin (une épreuve pas encore enregistrée a le sien) : de quoi
    retrouver, depuis une nouvelle épreuve, une discussion commencée sur une épreuve abandonnée. Purge des brouillons
    inactifs depuis plus de 30 jours à chaque consultation."""
    store.purge_old_drafts(db, lock.email)
    return {"conversations": [store.admin_conversation_summary(c) for c in store.list_admin_drafts(db, lock.email)]}


@router.get("/conv/{conv_id}")
def admin_get_conversation_by_id(conv_id: str, db: Session = Depends(get_db), lock=Depends(require_admin)) -> dict:
    """Une conversation avec ses messages. Null si elle n'existe pas ou n'appartient pas à cet admin."""
    conv = store.get_admin_conversation_by_id(db, lock.email, conv_id)
    return {"conversation": store.admin_conversation_to_dict(conv) if conv else None}


@router.delete("/conv/{conv_id}")
def admin_delete_conversation_by_id(conv_id: str, db: Session = Depends(get_db), lock=Depends(require_admin)) -> dict:
    """Suppression EXPLICITE d'une conversation (« Nouvelle conversation » ne supprime plus rien). Idempotent."""
    conv = store.get_admin_conversation_by_id(db, lock.email, conv_id)
    if conv:
        store.delete_admin_conversation(db, conv)
    return {"ok": True}


class TransfertIn(BaseModel):
    de: str = Field(pattern=r"^brouillon-[0-9a-f]{32}$")
    vers: str = Field(min_length=1, max_length=64)


@router.post("/conv/transfer")
def admin_transfer_conversations(payload: TransfertIn, db: Session = Depends(get_db), lock=Depends(require_admin)) -> dict:
    """Première sauvegarde d'une épreuve : rattache à celle-ci les conversations de son brouillon. Idempotent
    (une seconde exécution transfère 0 conversation) ; ne touche que les conversations de CET admin."""
    if db.get(EpreuveORM, payload.vers) is None:
        raise HTTPException(404, "Épreuve introuvable.")
    return {"transferred": store.transfer_admin_conversations(db, lock.email, payload.de, payload.vers)}


@router.post("/ask")
async def admin_ask(payload: AdminAskIn, request: Request, lock=Depends(require_admin), db: Session = Depends(get_db)) -> StreamingResponse:
    """Réponse streamée de l'assistant admin (mêmes événements que
    l'assistant élève `/api/assistant/ask/stream`, une ligne
    `data: <json>` par fragment) :

    - `{"type": "chunk", "text": "..."}` — un fragment de texte ;
    - `{"type": "done", "conversation": {...}|null}` — fin normale du flux
      (conversation persistée si `epreuve_id` fourni, sinon null) ;
    - `{"type": "error", "message": "..."}` — échec pendant le flux, la
      connexion se ferme ensuite.

    Rate-limit par admin/IP ; les échanges ne sont écrits en base QUE sur
    la voie persistée (jamais de journal d'audit : les annotations d'une
    épreuve ne se font qu'à sa sauvegarde réelle par l'admin)."""
    _ask_limiter.check(f"{lock.email}|{client_ip(request)}")

    persiste = bool(payload.epreuve_id)
    conv = None
    if persiste:
        # Voie persistée : l'historique est conservé INTÉGRALEMENT (jamais tronqué à 20 comme avant : une longue
        # conversation perdait ses plus anciens messages). Plafond explicite plutôt que perte silencieuse.
        attendus = list(payload.historique)
        if len(attendus) + 2 > store.MAX_MESSAGES_CONVERSATION:
            raise HTTPException(409, "Conversation pleine : commence une nouvelle conversation.")
        if payload.conversation_id:
            conv = store.get_admin_conversation_by_id(db, lock.email, payload.conversation_id)
            if conv is None:
                # Identifiant jamais vu : création. Un identifiant déjà pris par un AUTRE admin n'est pas réutilisable.
                if store.admin_conversation_id_exists(db, payload.conversation_id):
                    raise HTTPException(404, "Conversation introuvable.")
                conv = store.create_admin_conversation(db, lock.email, payload.epreuve_id, conv_id=payload.conversation_id)
            elif conv.epreuve_id != payload.epreuve_id and store.BROUILLON_RE.match(conv.epreuve_id):
                # ADOPTION : poursuivre ici la conversation d'un ANCIEN brouillon la rattache à l'épreuve en cours (elle
                # suivra donc sa première sauvegarde). Une conversation d'une autre épreuve RÉELLE n'est jamais déplacée.
                conv.epreuve_id = payload.epreuve_id
                db.commit()
        else:
            conv = store.get_admin_conversation(db, lock.email, payload.epreuve_id)
            if not conv:
                conv = store.create_admin_conversation(db, lock.email, payload.epreuve_id)
        # Réconciliation : ramène les messages persistés à l'`historique`
        # attendu par le client (base) — le résidu d'une tentative
        # interrompue ne doit pas être dupliqué par une réémission.
        if json.loads(conv.messages_json or "[]") != attendus:
            conv = store.update_admin_conversation(db, conv, attendus)
        messages = attendus + [{"role": "user", "content": payload.question, "ts": utc_now().isoformat()}]
        # Persistance IMMÉDIATE du message de l'admin (avant le streaming)
        # pour ne jamais le perdre si le flux échoue ; la réponse sera
        # écrite à la fin dans event_stream() (la seconde écriture écrase la
        # première avec les deux messages).
        # Le titre de la conversation est le début de sa première question.
        titre = store.libelle_conversation(payload.question) if not attendus and conv.label == store.LABEL_CONVERSATION_DEFAUT else None
        conv = store.update_admin_conversation(db, conv, messages, label=titre)
    else:
        messages = _historique_borne(payload.historique) + [{"role": "user", "content": payload.question}]

    conv_id = conv.id if conv else None

    async def event_stream():
        accumulated = ""
        try:
            async for chunk in ask_admin_assistant_stream(payload.epreuve, payload.question, messages):
                accumulated += chunk
                yield f"data: {json.dumps({'type': 'chunk', 'text': chunk}, ensure_ascii=False)}\n\n"
        except FournisseursIndisponiblesError as exc:
            # Production : jamais de réponse simulée côté admin non plus.
            log.error("Assistant admin : aucun fournisseur LLM disponible (conversation=%s): %s", conv_id, exc)
            yield f"data: {json.dumps({'type': 'error', 'message': str(exc)})}\n\n"
            return
        except ClientDisconnect:
            log.debug("Client disconnect pendant le streaming assistant admin (conversation=%s)", conv_id)
            return
        except Exception as exc:
            log.exception("Erreur pendant le streaming assistant admin: %s", exc)
            yield f"data: {json.dumps({'type': 'error', 'message': 'Une erreur est survenue côté serveur.'})}\n\n"
            return

        if not persiste or conv_id is None:
            yield f"data: {json.dumps({'type': 'done', 'conversation': None})}\n\n"
            return

        # Nouvelle session DB : celle injectée peut déjà être fermée quand le
        # générateur reprend après son dernier `yield` (le corps de la réponse
        # est streamé après le retour de la route).
        from ..db import SessionLocal

        local_db = SessionLocal()
        try:
            fresh_conv = store.get_admin_conversation_by_id(local_db, lock.email, conv_id)
            if fresh_conv is None:
                yield f"data: {json.dumps({'type': 'error', 'message': 'Discussion introuvable (supprimée entre-temps).'})}\n\n"
                return
            final_messages = messages + [{"role": "assistant", "content": accumulated, "ts": utc_now().isoformat()}]
            updated = store.update_admin_conversation(local_db, fresh_conv, final_messages)
            out = store.admin_conversation_to_dict(updated)
            yield f"data: {json.dumps({'type': 'done', 'conversation': out}, ensure_ascii=False)}\n\n"
        finally:
            local_db.close()

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )

# ----------------------------------------------------------------------------
# Assistant GLOBAL (tous les onglets) — voir core/admin_agent.py
# ----------------------------------------------------------------------------
class GlobalAskIn(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    onglet: str = Field(default="", max_length=30)
    historique: list[dict] = Field(default_factory=list, max_length=20)


class ConfirmIn(BaseModel):
    token: str = Field(min_length=10, max_length=4000)


@router.post("/global")
async def ask_global(payload: GlobalAskIn, request: Request, db: Session = Depends(get_db), lock=Depends(require_admin)) -> dict:
    """Question libre de l'admin (lecture automatique, écritures PROPOSÉES)."""
    from fastapi import HTTPException

    from ..core import admin_agent, quota

    _ask_limiter.check(client_ip(request))
    quota.consume(db, f"admin:{lock.email}")
    try:
        return await admin_agent.ask(db, lock, payload.message, payload.onglet, payload.historique)
    except FournisseursIndisponiblesError:
        raise HTTPException(503, "L'assistant IA est momentanément indisponible") from None


@router.post("/confirm")
def confirm_action(payload: ConfirmIn, db: Session = Depends(get_db), lock=Depends(require_admin)) -> dict:
    """Exécute une action proposée par l'assistant, après clic de l'admin."""
    from ..core import admin_agent

    return admin_agent.execute_confirmed(db, lock, payload.token)
